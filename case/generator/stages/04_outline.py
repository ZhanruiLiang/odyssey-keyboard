"""Stage 04: the outline of the case, seen from above.

A hexagon with rounded corners, around the openings:
  pinky side    straight
  back          two lines that meet at a shallow angle. The little finger's columns sit farther
                forward, so a single line would leave a thick strip behind them.
  inner side    straight beside the shelf, then slanted along the thumbs to the front
  front         straight

Takes:    the openings; the keys; the controller's box.
Provides: case_outline                       the outline
          sharp_outline                      the same with sharp corners
          pinky_side_x, palm_front_y         x of the pinky side; y of the front
          WELL_WALL                          least material kept around the openings
          OUTER_ROUND, OPENING_ROUND         radii of the rounded outer edge and opening lips
          least_wall                         least case kept beside the openings: WELL_WALL, or more
                                             where both rounds need more
          back_pinky_y                       y of the sharp back pinky corner
          thumb_back_y                       y of the thumbs' back outer corner
          thumb_side_dir, thumb_side_normal  direction of the thumbs' outer edge (toward the back);
                                             its outward normal
          points_around, unit                evenly spaced points along a polygon's boundary; a unit
                                             vector
"""

from edgeband import roll

BACK_CORNER_R = setting('CORNER', 20)  # radius of the two back corners
FRONT_PINKY_R = setting('RFL', 25.0)  # radius of the front pinky corner
FRONT_INNER_R = setting('RFR', 1.25 * FRONT_PINKY_R)  # radius of the front inner corner
BACK_BEND_R = setting('RBEND', 100.0)  # radius of the bend in the back
# where the corner beside the thumbs starts to curve, from the corner's tip
THUMB_BEND_TANGENT = setting('BENDT', 12.0)
INNER_STRAIGHT = 1.0  # least straight piece of the inner side, between its rounded corners
CONTROLLER_MARGIN = setting('BPM', 3.0)  # least distance from the controller to the outline
MIN_BACK_STRIP = setting('BACKM', 9.0)  # least distance from a cap to the back
THINNEST_BACK_KEY = SETTINGS.get('BACKKEY', 'c3r0')  # the key with exactly that distance, on the inner line ...
THINNEST_PINKY_KEY = SETTINGS.get('BACKKEYP', 'c0r0')  # ... and on the pinky line
ARC_SAMPLING = 0.5
PINKY_MARGIN = setting('WALL', 11)  # from the keys' opening to the pinky side ...
THUMB_MARGIN = setting('THOFF', 10)  # ... and to the slanted inner side
WELL_WALL = setting('HWALL', 2.5)  # least material kept around the openings
OPENING_ROUND = setting('RL', 1.5)  # radius of the rounded opening lips
OUTER_ROUND = setting('RB', 2.5)  # radius of the rounded outer edge
MAX_RIDGE_SINK = 0.4  # where the two rounds meet on a narrow strip, they may lower its ridge by this much

for option, value, least in (
    ('pinky_margin', PINKY_MARGIN, WELL_WALL),
    ('thumb_margin', THUMB_MARGIN, WELL_WALL),
    ('corner_radius', BACK_CORNER_R, 1.0),
    ('palm_corner_radius', FRONT_PINKY_R, 1.0),
):
    if value < least:
        sys.exit('%s = %g is too small: it must be at least %g mm' % (option, value, least))


# ---------------------------------------------------------------- helpers
def rounds_width():
    """The narrowest strip between an opening and the outline that holds both rounds."""

    def ridge_sink(width):
        across = np.linspace(0, width, 400)
        return (roll(across, OUTER_ROUND) + roll(width - across, OPENING_ROUND)).min()

    low, high = 0.0, OUTER_ROUND + OPENING_ROUND
    for _ in range(40):
        middle = 0.5 * (low + high)
        if ridge_sink(middle) > MAX_RIDGE_SINK:
            low = middle
        else:
            high = middle
    return high


# The case beside the openings keeps the least material, or the width both rounds need if that is more.
least_wall = max(WELL_WALL, rounds_width())


def points_around(poly, step):
    """Evenly spaced points along a polygon's boundary."""
    line = poly.exterior
    n = max(16, int(line.length / step))
    return np.array([line.interpolate(i * line.length / n).coords[0] for i in range(n)])


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def smallest_passing(passes, start, step, limit, bisections, failure):
    """The smallest value, from start up, that passes a test. All larger values must pass it too. Past the limit:
    stop with the failure message, or None without one.
    """
    low = high = start
    while high <= limit and not passes(high):
        low, high = high, high + step
    if high > limit:
        if failure:
            sys.exit(failure)
        result = None
    else:
        for _ in range(bisections):
            middle = 0.5 * (low + high)
            if passes(middle):
                high = middle
            else:
                low = middle
        result = high
    return result


# ---------------------------------------------------------------- rounded corners
# A corner is given by its position and two unit vectors, along the edges that leave it.
def arc_corner(vertex, to_prev, to_next, radius):
    """Round a corner with an arc. Returns its points, and how far from the corner it starts."""
    angle = np.arccos(np.clip(to_prev @ to_next, -1, 1))
    tangent = radius / np.tan(angle / 2)
    centre = vertex + unit(to_prev + to_next) * radius / np.sin(angle / 2)
    start, end = vertex + to_prev * tangent - centre, vertex + to_next * tangent - centre
    start_angle = np.arctan2(start[1], start[0])
    turn = (np.arctan2(end[1], end[0]) - start_angle + np.pi) % (2 * np.pi) - np.pi
    n = max(2, int(np.ceil(abs(turn) * radius / ARC_SAMPLING)))
    angles = start_angle + turn * np.linspace(0, 1, n + 1)
    return centre + radius * np.c_[np.cos(angles), np.sin(angles)], tangent


def blend_corner(vertex, to_prev, to_next, tangent):
    """Round a corner so gently that no line shows where the curve begins.

    The curvature rises from zero and falls back to zero as a smooth bump (1 - cos). A plain arc on
    the thumb bend, which turns only about 11 degrees, would be a few mm long and show as a crease
    down the side wall.
    """
    heading0 = -to_prev
    turn = np.arctan2(heading0[0] * to_next[1] - heading0[1] * to_next[0], heading0 @ to_next)
    # walk along the blend in 4000 steps (u: the share done), at each heading where the curvature
    # has turned us by then; the sum of the steps is the path
    u = np.linspace(0, 1, 4001)
    heading = turn * (u - np.sin(2 * np.pi * u) / (2 * np.pi))
    c, s = np.cos(heading), np.sin(heading)
    path = np.c_[
        np.r_[0, np.cumsum(0.5 * (c[1:] + c[:-1]))],
        np.r_[0, np.cumsum(0.5 * (s[1:] + s[:-1]))],
    ] / (len(u) - 1)
    length = np.linalg.norm(to_next - to_prev) * tangent / np.linalg.norm(path[-1])
    rotation = np.array([[heading0[0], -heading0[1]], [heading0[1], heading0[0]]])
    n = max(4, int(np.ceil(length / ARC_SAMPLING)))
    picked = np.round(np.linspace(0, len(u) - 1, n + 1)).astype(int)
    return vertex + to_prev * tangent + length * path[picked] @ rotation.T


# the sides of the outline, counted from the one that starts at the bend beside the thumbs, and what
# to change when a side is too short for its rounded corners
SHORT_SIDE = {
    -3: ('back', 'a smaller corner_radius or back_margin'),
    -2: ('back', 'a smaller corner_radius or back_margin'),
    -1: ('inner side', 'a larger thumb_margin or back_margin'),
    0: ('thumb side', 'a smaller palm_corner_radius or a larger palm_length'),
    1: ('front', 'a smaller palm_corner_radius'),
    2: ('pinky side', 'a smaller corner_radius or palm_corner_radius'),
}


def edge_directions(vertices, i):
    vertex = vertices[i]
    following = vertices[(i + 1) % len(vertices)]
    return unit(vertices[i - 1] - vertex), unit(following - vertex)


def round_corners(vertices, radii, blended, strict=True):
    """Round the corners of a polygon, with arcs of these radii. The corner `blended` gets the gentle
    curve instead. A side too short for its corners stops the build, or gives None when not strict.
    """
    vertices = np.asarray(vertices, float)
    n = len(vertices)
    points, tangents = [], []
    for i, vertex in enumerate(vertices):
        to_prev, to_next = edge_directions(vertices, i)
        if i == blended:
            corner, tangent = (
                blend_corner(vertex, to_prev, to_next, THUMB_BEND_TANGENT),
                THUMB_BEND_TANGENT,
            )
        else:
            corner, tangent = arc_corner(vertex, to_prev, to_next, radii[i])
        points += list(corner)
        tangents.append(tangent)
    fits = True
    for i in range(n):
        edge_length = np.linalg.norm(vertices[(i + 1) % n] - vertices[i])
        taken = tangents[i] + tangents[(i + 1) % n]
        if taken > edge_length - 1e-6 and strict:
            side, remedy = SHORT_SIDE[i - blended]
            sys.exit(
                "the case's %s is %.1f mm long, but its rounded corners take %.1f mm: use %s"
                % (side, edge_length, taken, remedy)
            )
        fits = fits and taken <= edge_length - 1e-6
    return orient(Polygon(points), 1.0) if fits else None


# ---------------------------------------------------------------- sides and front
def thumb_outer_edge():
    """The back and front end of the thumb cluster's outer edge."""
    hull = merge_straight_runs(
        unary_union([CAP_OUTLINES[i] for i in CAP_OUTLINES if i in THUMB_IDS]).convex_hull
    )
    corners = np.asarray(hull.exterior.coords)
    edges = list(zip(corners[:-1], corners[1:]))
    # The hull runs counter-clockwise, so its outer side runs toward the back. The short edges are the corners of
    # tilted caps.
    side = [(a, b) for a, b in edges if unit(b - a)[1] > 0.7 and np.linalg.norm(b - a) > 10]
    ends = np.array([end for edge in side for end in edge])
    return ends[np.argmax(ends[:, 1])], ends[np.argmin(ends[:, 1])]


pinky_side_x = main_opening.bounds[0] - max(PINKY_MARGIN, least_wall)
if PINKY_MARGIN < least_wall:
    print(
        'top_edge_round = %g and opening_edge_round = %g need %.1f mm of case beside the keys: the pinky side is'
        ' made that far out instead of pinky_margin = %g' % (OUTER_ROUND, OPENING_ROUND, least_wall, PINKY_MARGIN)
    )
thumb_back, thumb_front = thumb_outer_edge()
thumb_side_dir = unit(thumb_back - thumb_front)
thumb_side_normal = np.array([thumb_side_dir[1], -thumb_side_dir[0]])
# the slanted inner side is the line of points p where p @ thumb_side_normal = side_offset
side_offset = max(np.asarray(thumb_opening.exterior.coords) @ thumb_side_normal) + THUMB_MARGIN


def thumb_side_x(y):
    return (side_offset - y * thumb_side_normal[1]) / thumb_side_normal[0]


thumb_back_y = thumb_back[1] + setting('BEND', 0.0)
shelf_side_x = main_opening.bounds[2] + setting('SHELFW', 40.61)
# The thumb board reaches out past the thumbs' openings: the inner side keeps the outer wall and the board's
# clearance beside it, farther out than the shelf and the thumbs if it must.
board_side_x = FLEX_CLEARANCE + setting('WALLT', 3.0) + max(
    mesh_from_solid(board_slab(kid, piece_to_local(kid, flat_pieces[kid]), -BOARD_HALF, BOARD_HALF)).vertices[:, 0].max()
    for kid in THUMB_IDS
)
if board_side_x > max(shelf_side_x, thumb_side_x(thumb_back_y)):
    print(
        'the thumb board reaches into the outer wall beside the display shelf: the inner side is moved out %.1f mm'
        % (board_side_x - max(shelf_side_x, thumb_side_x(thumb_back_y)))
    )
    shelf_side_x = board_side_x
if thumb_side_x(thumb_back_y) >= shelf_side_x:
    # the thumbs reach farther out than the shelf
    inner_side_x, bend_y = (thumb_side_x(thumb_back_y), thumb_back_y)
elif thumb_side_normal[1] < -1e-9:
    inner_side_x, bend_y = (
        shelf_side_x,
        (side_offset - shelf_side_x * thumb_side_normal[0]) / thumb_side_normal[1],
    )
else:
    sys.exit(
        'thumb_margin = %g is too small: the thumb side never reaches the side of the display shelf'
        % THUMB_MARGIN
    )
PALM_LENGTH = setting('PALM', 85)
palm_front_y = min(KEY[i]['M'][1, 3] for i in FRONT_IDS | THUMB_IDS) - PALM_LENGTH
palm_front_inner_x = thumb_side_x(palm_front_y)
FRONT_CORNERS = [
    (inner_side_x, bend_y),
    (palm_front_inner_x, palm_front_y),
    (pinky_side_x, palm_front_y),
]  # thumb bend, front inner, front pinky

# ---------------------------------------------------------------- the back, inner line
# The line is y = slope * x + offset. It slopes as much as it can toward the shelf, while
# THINNEST_BACK_KEY stays the key nearest to it.
CAP_BACK = {  # the middle of each cap's back edge, seen from above
    i: key_to_world(KEY[i], np.array([[0.0, (19 * KEY[i]['u'] - 1) / 2, 0.0]]))[0, :2]
    for i in KEY
    if i not in THUMB_IDS
}


def back_offset(slope):
    """The offset that puts a line of this slope MIN_BACK_STRIP behind the nearest cap."""
    return max(float(xy[1] - slope * xy[0]) for xy in CAP_BACK.values()) + MIN_BACK_STRIP


def strip_behind(i, slope):
    """Distance in y from a cap to that line."""
    x, y = CAP_BACK[i]
    return float(slope * x + back_offset(slope) - y)


def is_thinnest_at_back_key(slope):
    return strip_behind(THINNEST_BACK_KEY, slope) <= MIN_BACK_STRIP + 1e-6


def clears_controller(outline):
    return (
        outline is not None
        and outline.contains(controller_box)
        and outline.exterior.distance(controller_box) >= CONTROLLER_MARGIN
    )


def inner_corner_radius(corner, slope, radius):
    """The radius of the inner back corner: the given one, or less if the inner side is too short for it beside the
    curve of the thumb bend. A straight piece of at least INNER_STRAIGHT is left between them.
    """
    room = corner[1] - bend_y - THUMB_BEND_TANGENT - INNER_STRAIGHT
    angle = np.arccos(np.clip(unit([-1.0, -slope]) @ np.array([0.0, -1.0]), -1, 1))
    return float(min(radius, room * np.tan(angle / 2))) if room > 0 else radius


def single_line_outline(slope, radius=None):
    radius = inner_back_r if radius is None else radius
    offset = back_offset(slope)
    back_corners = [
        (pinky_side_x, slope * pinky_side_x + offset),
        (inner_side_x, slope * inner_side_x + offset),
    ]
    radii = [radius, inner_corner_radius(back_corners[1], slope, radius), None, FRONT_INNER_R, FRONT_PINKY_R]
    # a trial outline: a side too short for its corners only rules out this slope, as one too near the controller does
    return round_corners(back_corners + FRONT_CORNERS, radii, blended=2, strict=False)


slopes = np.arange(-0.6, 0.6, 1e-4)
slopes = slopes[[is_thinnest_at_back_key(slope) for slope in slopes]]
if not len(slopes):
    sys.exit('no straight back line has its thinnest strip at %s' % THINNEST_BACK_KEY)
# The inner back corner: corner_radius, or the largest radius that leaves the controller room when it doesn't.
inner_back_r = BACK_CORNER_R
if not clears_controller(single_line_outline(slopes.max())):
    fitting = [
        radius
        for radius in np.arange(1, BACK_CORNER_R, 0.5)
        if clears_controller(single_line_outline(slopes.max(), radius))
    ]
    if not fitting:
        sys.exit('back_margin = %g is too small. The controller has no room in the back corner.' % MIN_BACK_STRIP)
    inner_back_r = float(max(fitting))
    print(
        'corner_radius = %g leaves the controller no room in the back corner: the inner back corner is made %g'
        ' instead' % (BACK_CORNER_R, inner_back_r)
    )
# more slope, if the controller needs it
inner_slope = smallest_passing(
    lambda slope: clears_controller(single_line_outline(slope)),
    start=float(slopes.min()),
    step=0.01,
    limit=0.6,
    bisections=40,
    failure='no back line clears the controller',
)
inner_offset = back_offset(inner_slope)

# ---------------------------------------------------------------- back, pinky line
# This line is as low as the keys allow, but turns at most BTURN degrees from the inner line. Rounding
# the bend between the two cuts into the strip behind the keys, so the line is then raised again.
pinky_start = CAP_BACK[THINNEST_PINKY_KEY] + np.array([0.0, MIN_BACK_STRIP])
pinky_slope = max(
    (xy[1] + MIN_BACK_STRIP - pinky_start[1]) / (xy[0] - pinky_start[0])
    for xy in CAP_BACK.values()
    if pinky_start[0] + 1 < xy[0] <= CAP_BACK[THINNEST_BACK_KEY][0] + 1e-6
)
max_turn = np.radians(setting('BTURN', 16.0))
pinky_slope = min(pinky_slope, np.tan(np.arctan(inner_slope) + max_turn))

# Keys turned on their columns reach behind the middles of their caps, which back_margin is measured from: the inner
# line is raised, when it must be, to keep the wall behind their openings. Raising the pinky line moves the bend
# toward the pinky side, so the inner line keeps it behind every key the pinky line is fitted to.
opening_points = np.asarray(joined_opening.exterior.coords)
opening_points = opening_points[opening_points[:, 0] > pinky_start[0] + 1]
wall_offset = float(max(opening_points[:, 1] - inner_slope * opening_points[:, 0]))
wall_offset += least_wall * np.hypot(1, inner_slope)
if wall_offset > inner_offset:
    print(
        'back_margin = %g leaves less than %.1f mm of case behind the keys: the back is moved out %.1f mm more'
        % (MIN_BACK_STRIP, least_wall, wall_offset - inner_offset)
    )
    inner_offset = wall_offset


def hexagon_corners(lift):
    """The corners of the hexagon, with the pinky line raised by `lift`."""
    pinky_offset = pinky_start[1] + lift - pinky_slope * pinky_start[0]
    bend_x = (inner_offset - pinky_offset) / (pinky_slope - inner_slope)
    return [
        (pinky_side_x, pinky_slope * pinky_side_x + pinky_offset),
        (bend_x, inner_slope * bend_x + inner_offset),
        (inner_side_x, inner_slope * inner_side_x + inner_offset),
    ] + FRONT_CORNERS


def hexagon_outline(lift, pinky_radius=BACK_CORNER_R, strict=True):
    corners = hexagon_corners(lift)
    inner_radius = inner_corner_radius(corners[2], inner_slope, inner_back_r)
    radii = [pinky_radius, BACK_BEND_R, inner_radius, None, FRONT_INNER_R, FRONT_PINKY_R]
    return round_corners(corners, radii, blended=3, strict=strict)


def strip_to_outline(outline, i):
    """Distance in y from a cap to the rounded outline; 0 if the cap is outside it."""
    x, y = CAP_BACK[i]
    if outline.contains(Point(x, y)):
        crossing = outline.exterior.intersection(LineString([(x, y), (x, y + 300)]))
        strip = float(min(point.y for point in getattr(crossing, 'geoms', [crossing])) - y)
    else:
        strip = 0.0
    return strip


def keeps_strips(outline):
    return min(strip_to_outline(outline, i) for i in NUMBER_ROW_IDS) >= MIN_BACK_STRIP - 1e-3


def back_lift(pinky_radius):
    """How far the pinky line must be raised to keep MIN_BACK_STRIP behind every number-row cap."""
    return smallest_passing(
        lambda lift: keeps_strips(hexagon_outline(lift, pinky_radius)),
        start=0.0,
        step=0.25,
        limit=50,
        bisections=30,
        failure='back_margin = %g: no back of the case keeps this distance from every key' % MIN_BACK_STRIP,
    )


def keeps_well_wall(outline):
    return (
        outline is not None
        and outline.contains(joined_opening)
        and outline.exterior.distance(joined_opening) >= least_wall - 1e-6
    )


# The back pinky corner is rounded across the corner of the pinky column's opening. A large corner_radius
# with a small pinky_margin would cut into the wall around it: the corner is then made just small enough
# to keep that wall, if one is.
pinky_corner_r = BACK_CORNER_R
lift = back_lift(pinky_corner_r)
if not keeps_well_wall(hexagon_outline(lift, pinky_corner_r)) and keeps_well_wall(
    hexagon_outline(back_lift(1.0), 1.0)
):
    low, high = 1.0, BACK_CORNER_R
    for _ in range(20):
        middle = 0.5 * (low + high)
        if keeps_well_wall(hexagon_outline(back_lift(middle), middle)):
            low = middle
        else:
            high = middle
    pinky_corner_r = low
    lift = back_lift(pinky_corner_r)
    print(
        'corner_radius = %g leaves less than %.1f mm of case beside the pinky keys with pinky_margin = %g:'
        ' the back pinky corner is made %.1f instead' % (BACK_CORNER_R, least_wall, PINKY_MARGIN, pinky_corner_r)
    )


# Keys turned on their columns reach behind the middles of their caps, which back_margin is measured from: the
# pinky line is then raised until the wall behind them is kept. Raising it shortens it, so the back pinky corner
# is made smaller when it no longer fits.
def wall_lift(radius):
    """The least lift of the pinky line that keeps the wall beside the keys with this back pinky corner, or None."""
    start = back_lift(radius)
    return smallest_passing(
        lambda raised: keeps_well_wall(hexagon_outline(raised, radius, strict=False)),
        start=start,
        step=0.25,
        limit=start + 20,
        bisections=30,
        failure=None,
    )


if not keeps_well_wall(hexagon_outline(lift, pinky_corner_r)):
    strip_lift = lift
    if wall_lift(pinky_corner_r) is None:
        if wall_lift(1.0) is None:
            sys.exit(
                'back_margin = %g, pinky_margin = %g and corner_radius = %g leave less than %.1f mm of case beside'
                ' the keys' % (MIN_BACK_STRIP, PINKY_MARGIN, BACK_CORNER_R, least_wall)
            )
        low, high = 1.0, pinky_corner_r
        for _ in range(12):
            middle = 0.5 * (low + high)
            if wall_lift(middle) is None:
                high = middle
            else:
                low = middle
        pinky_corner_r = low
        strip_lift = back_lift(pinky_corner_r)
        print(
            'corner_radius = %g does not fit on the raised back: the back pinky corner is made %.1f instead'
            % (BACK_CORNER_R, pinky_corner_r)
        )
    lift = wall_lift(pinky_corner_r)
    print(
        'back_margin = %g leaves less than %.1f mm of case behind the keys: the back on the pinky side is moved'
        ' out %.1f mm more' % (MIN_BACK_STRIP, least_wall, lift - strip_lift)
    )

# ---------------------------------------------------------------- the outline
case_outline = hexagon_outline(lift, pinky_corner_r)
outline_corners = hexagon_corners(lift)
inner_corner_r = inner_corner_radius(outline_corners[2], inner_slope, inner_back_r)
if inner_corner_r < inner_back_r:
    print(
        "corner_radius = %g does not fit on the case's inner side beside the thumbs: the inner back corner is made"
        ' %.1f instead' % (BACK_CORNER_R, inner_corner_r)
    )
sharp_outline = Polygon(outline_corners)
back_pinky_y = outline_corners[0][1]
controller_margin = case_outline.exterior.distance(controller_box)
if not (case_outline.contains(controller_box) and controller_margin >= CONTROLLER_MARGIN - 1e-6):
    sys.exit('back_margin = %g leaves no room for the controller' % MIN_BACK_STRIP)
opening_margin = case_outline.exterior.distance(joined_opening)
if not (case_outline.contains(joined_opening) and opening_margin >= least_wall - 1e-6):
    y = shapely.ops.nearest_points(case_outline.exterior, joined_opening)[0].y
    if y > thumb_back_y:
        problem = 'pinky_margin = %g or back_margin = %g is too small, or corner_radius = %g too large' % (
            PINKY_MARGIN,
            MIN_BACK_STRIP,
            BACK_CORNER_R,
        )
    else:
        problem = 'palm_length = %g is too small, or palm_corner_radius = %g too large' % (
            PALM_LENGTH,
            FRONT_PINKY_R,
        )
    if least_wall > WELL_WALL:
        problem += ' (or top_edge_round = %g and opening_edge_round = %g, which need it, too large)' % (
            OUTER_ROUND,
            OPENING_ROUND,
        )
    sys.exit(
        '%s: only %.1f mm of case is left beside the keys, and it must be at least %.1f'
        % (problem, opening_margin, least_wall)
    )
