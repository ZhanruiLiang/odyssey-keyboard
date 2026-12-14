"""Stage 06: the palm rest's surface, the height of the whole rim, and the height of the outline.

The palm rest is a low hill of three soft slopes. They fall from its highest point, the apex, which
is near the main thumb key:
  ridge    the line at x = APEX_X, from the apex down to the front. Behind the apex it is level.
  pinky    the slope on the little finger's side of the ridge
  inner    the slope on the other side
The palm rolls down at its front and sides. Where the edge of the thumb opening stands higher than
the palm, that extra height fades out toward the front. With default settings that is all. The three
height settings then move the apex, the front and the front pinky corner up or down from there, and
the slope setting tilts the inner side.

The deck is the surface around the thumb keys: the higher of shelf and palm, blended. The thumbs
have no raised lip; the edge of their opening is level with the deck.

The rim is the edge of the main well and the thumb opening together. It takes the height of the lip
(stage 05) along the main well and of the deck along the thumbs. Where the two openings face each
other, it dips to the level of the keys.

The flank is the strip of the top beside the thumbs. It is one straight slope that runs out into the
palm.

Last, the left and right sides are raised by RIM_LIFT, and the shelf is tilted up to match.

The fill is the part of the palm in front of the thumbs. The rules above all meet there, and adding
them up would make it bumpy. So it is instead the smoothest surface that joins what is around it.

Takes:    the outline (04); the openings; the lip rings, the shelf and the palm's peak (05).
Provides: rim_points, rim_z, rim_tree  the rim: points every rim_step, heights, search tree
          on_main_edge                 which of them are on the main well's own edge
          main_segments                the segments of the main well's ring, with its front corners
                                       lifted onto the palm
          outline_points, outline_z    points along the outline, and the top's height there
          palm_height(x, y)            the palm's height
          pinky_bridge_z(x, y)         the height of the pinky bridge's top (stage 03)
          SHELF_PLANE                  the shelf's plane, raised beside high upper thumb keys, now with the tilt of the
                                       raised sides
          palm_spots                   x, y of the three points whose heights are settings
          CREST_Y                      y of the palm's crest: the palm is in front of it
          FACING_Y                     the main well's lip faces the palm in front of this y
          fill_region                  plan of the inner front
          c6_back_corner_x             x of the inner back corner of c6r0
          soft_min, soft_minimum       a minimum with a rounded crease: by width / by height
          smoothstep                   helper
"""

from scipy.interpolate import BSpline, CubicHermiteSpline
from scipy.optimize import brentq

# ---- the finished palm's heights (the settings). The apex is measured from the edge of the thumb opening in front of
# it (apex_height). The front heights are from the desk with the keys not lifted, so they rise with the keys by
# KEY_LIFT (stage 00).
APEX_ABOVE_EDGE = setting('PALM_ZA', 1.4)  # near the apex
PALM_FRONT_HEIGHT = setting('PALM_ZFT', 28.7) + KEY_LIFT  # at the front end of the ridge
PALM_PINKY_HEIGHT = setting('PALM_ZLOW', 20.4) + KEY_LIFT  # at the front pinky corner
PALM_INNER_SLOPE = setting('PALM_IN', 8)  # degrees: how steeply it falls to the inner side

# ---- the palm triangle, before the thumbs' edge raises it: heights in mm, angles in degrees
DEFAULT_APEX_OFFSET = -9.5
APEX_OFFSET = setting('PALM_DX', DEFAULT_APEX_OFFSET)
APEX_X = peak_x + APEX_OFFSET  # the apex: x,
CREST_Y = peak_y  # y,
APEX_Z = 30.0 + KEY_LIFT  # and height
CREST_ROUND = setting('PALM_CRW', 8)  # length of the round where the level crest starts to fall
RIDGE_CROWN = setting('PALM_CROWN', 0.5)  # how much the ridge bulges halfway down
FRONT_PINKY_Z = 11.5 + KEY_LIFT  # height near the front pinky corner
RIDGE_FRONT_Z = 18.0 + KEY_LIFT  # height at the front end of the ridge
INNER_FALL = np.tan(np.radians(10))
PINKY_BACK_Z = setting('PALM_ZB0', 27.4) + KEY_LIFT  # the line across the palm's back, on the pinky side: its height at the start,
KNEE_X = setting('PALM_XK', -30)  # the x where it gets steeper,
KNEE_ROUND = setting('PALM_KRW', 15)  # the length of the round there,
BACK_RISE = np.tan(np.radians(setting('PALM_SXB', 1.5)))  # and its slope before that
RIDGE_ROUND = setting('PRW', 20)
SLOPE_FADE = setting('PALM_INF', 40.0)  # palm_inner_slope counts fully from this distance to the thumbs' edge
EDGE_ROLL_WIDTH = setting('PROLLW', 12)  # how far the palm's edges roll down, and over what width
EDGE_ROLL_DROP = setting('PROLLD', 3)
# the extra height in front of the thumbs: how steeply it fades, and the round where it ends
EXCESS_FALL = np.tan(np.radians(setting('PTSL', 4.5)))
EXCESS_ROUND = setting('PTK', 2.0)
MIN_THUMB_EDGE = setting('DECKMIN', 1.5)  # least height of the thumbs' edge above their plates

# These heights are 3 mm inside the front and the pinky side.
anchor_x, anchor_y = pinky_side_x + 3, palm_front_y + 3
palm_depth = CREST_Y - anchor_y
anchor_z = FRONT_PINKY_Z + EDGE_ROLL_DROP * (1 - 3 / EDGE_ROLL_WIDTH) ** 2  # without the roll at the edge
# The main well's lip faces the palm in front of this y: at least its frontmost part does
FACING_Y = max(CREST_Y + 2, main_opening.bounds[1] + 1)
well_front_x = min(p[0] for p, *_ in main_corners if p[1] < FACING_Y and p[0] < APEX_X)
# slope of that line after KNEE_X
knee_rise = (APEX_Z - (PINKY_BACK_Z + BACK_RISE * (KNEE_X - well_front_x))) / (APEX_X - KNEE_X)
front_rise = (RIDGE_FRONT_Z - anchor_z) / (APEX_X - anchor_x)


# ---------------------------------------------------------------- helpers
def smoothstep(t):
    """A smooth curve from 0 to 1 for t from 0 to 1, flat at both ends."""
    return t * t * (3 - 2 * t)


def soft_min(a, b, width):
    """Minimum of a and b, rounded where they differ by less than width."""
    overlap = np.maximum(width - np.abs(a - b), 0) / width
    return np.minimum(a, b) - overlap * overlap * width / 4


def soft_minimum(a, b, height):
    """The smaller of a and b, with a smooth change from one to the other."""
    return a - hinge(a - b, height / 2)


# ---------------------------------------------------------------- palm and deck
def palm_triangle(x, y):
    """Height of the palm's hill alone: the three slopes, without the rules at its edges."""
    x = np.asarray(x, float)
    # 0 at the crest, 1 at the front
    forward = hinge(CREST_Y - np.asarray(y, float), CREST_ROUND / 2) / palm_depth
    crown = RIDGE_CROWN * 4 * forward * (1 - forward)
    back_line = (
        PINKY_BACK_Z
        + BACK_RISE * (x - well_front_x)
        + (knee_rise - BACK_RISE) * hinge(x - KNEE_X, KNEE_ROUND / 2)
    )
    front_line = anchor_z + (RIDGE_FRONT_Z - anchor_z) * (x - anchor_x) / (APEX_X - anchor_x)
    pinky = back_line + (front_line - back_line) * forward + crown
    inner = APEX_Z + (RIDGE_FRONT_Z - APEX_Z) * forward + crown - INNER_FALL * (x - APEX_X)
    round_height = RIDGE_ROUND * (0.5 * (knee_rise + front_rise) + INNER_FALL)
    return soft_minimum(pinky, inner, round_height)


def thumb_rim_excess(x, y):
    """How much the palm is raised in front of the thumbs, to meet the edge of their opening.

    With the apex far to the inner side, the edge needs more raise at its two ends than in between. The raises of both
    parts then meet in a valley. It is rounded, as much as it can be without raising the edge's end.
    """
    excess = front_rim_z - palm_triangle(*front_rim.T)

    def raise_of(part, px, py):
        raised = np.full(len(px), -1e9)
        chunk = 4000
        for i in range(0, len(px), chunk):
            near = slice(i, i + chunk)
            distance = np.hypot(px[near, None] - front_rim[None, part, 0], py[near, None] - front_rim[None, part, 1])
            raised[near] = (excess[None, part] - EXCESS_FALL * distance).max(1)
        return raised

    pinky_part = front_rim[:, 0] <= front_rim[np.argmin(excess), 0]
    inner_part = ~pinky_part
    end = front_rim[pinky_part][np.argmax(excess[pinky_part])][None]
    valley = float((raise_of(pinky_part, *end.T) - raise_of(inner_part, *end.T))[0])
    if valley > 0:
        raised = raise_of(pinky_part, x, y)
        raised = raised + hinge(raise_of(inner_part, x, y) - raised, valley)
    else:
        raised = raise_of(slice(None), x, y)
    return hinge(raised, EXCESS_ROUND / 2)


def edge_roll(x, y):
    """How far the palm rolls down at its front and sides."""
    distance = shapely.distance(case_outline.exterior, shapely.points(x, y))
    t = np.clip(1 - distance / EDGE_ROLL_WIDTH, 0, 1)
    fade = smoothstep(np.clip((CREST_Y - y) / 6.0, 0, 1))
    return EDGE_ROLL_DROP * t * t * fade


def fill_edge_roll(x, y):
    """The same for the fill."""
    g = np.clip((flank_front_y - np.asarray(y, float)) / FILL_ROLL_FADE, 0, 1)
    return edge_roll(x, y) * g * g * (3 - 2 * g)


def palm_height(x, y, plain=False):
    """The palm's height. plain: without the flank and the fill."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    shape = np.shape(x * y)
    x, y = np.broadcast_to(x, shape).ravel(), np.broadcast_to(y, shape).ravel()
    roll_drop = edge_roll(x, y)
    z = palm_triangle(x, y) + thumb_rim_excess(x, y) + palm_change(x, y) - roll_drop
    if not plain:
        z = flank(np.c_[x, y], z)
        share = fill_share(x, y)
        k = share > 0
        if k.any():
            fill = fill_spline.ev(y[k], x[k]) - fill_edge_roll(x[k], y[k])
            z[k] = z[k] + share[k] * (fill - z[k])
    return z.reshape(shape)


def deck(x, y):
    """The height of the surface around the thumbs: the higher of shelf and palm, blended."""
    a, b = shelf(x, y), palm_triangle(x, y)
    top = np.maximum(a, b)
    return top + DECK_BLEND * np.log(
        np.exp((a - top) / DECK_BLEND) + np.exp((b - top) / DECK_BLEND)
    )


# ---------------------------------------------------------------- the thumbs' edge
def thumb_plate(points):
    """Height of the nearest thumb key's plate."""
    return np.array([plate_z(nearest(THUMB_KEYS, p), p) for p in points])


def thumb_cap_limit(points):
    """The highest the edge may be beside the thumbs' keycaps."""
    plates = []
    for p in points:
        beside = [
            key
            for key in THUMB_KEYS
            if CAP_OUTLINES[key['id']].distance(Point(p)) < BESIDE_DISTANCE
        ]
        plates.append(min(plate_z(key, p) for key in beside or [nearest(THUMB_KEYS, p)]))
    return np.array(plates) + CAP_SKIRT - DECK_SKIRT_GAP


def thumb_edge_height(points):
    z = deck(points[:, 0], points[:, 1])
    return np.minimum(np.maximum(z, thumb_plate(points) + MIN_THUMB_EDGE), thumb_cap_limit(points))


# ---------------------------------------------------------------- the rim, and the shelf beside the thumbs
def points_along(line):
    n = int(np.ceil(line.length / LIP_SAMPLING))
    points = shapely.line_interpolate_point(line, np.arange(n) * line.length / n)
    return shapely.get_coordinates(points), line.length / n


rim_points, rim_step = points_along(joined_opening.exterior)
rim_tree = cKDTree(rim_points)
ring_points = shapely.points(rim_points[:, 0], rim_points[:, 1])
on_main_edge = shapely.distance(main_opening.exterior, ring_points) < 0.02
# The thumb flank (below) starts at the back of the thumbs' outer edge, at least FLANK_ROUND / 2 above the least
# height of that edge. Starting more than FLANK_ABOVE_SHELF above the shelf, it would leave a trough at the shelf's
# front edge. Upper thumb keys that high above the shelf raise the shelf instead.
FLANK_ROUND = setting('FLK', 1.0)  # round where the flank rises above the surface around it
FLANK_ABOVE_SHELF = 4.0
# the thumbs' outer edge: p @ thumb_side_normal
outer_edge = float(max(np.asarray(thumb_opening.exterior.coords) @ thumb_side_normal))
edge_points = rim_points[(rim_points @ thumb_side_normal > outer_edge - 1.0) & ~on_main_edge]
flank_front_y, flank_back_y = edge_points[:, 1].min(), edge_points[:, 1].max()
edge_floor = thumb_plate(edge_points) + MIN_THUMB_EDGE
forward = flank_back_y - edge_points[:, 1]


def lowest_flank_top(slope):
    """The lowest start from which a flank of this slope stays above the least height of the edge."""
    k = forward > 1.0
    return float(np.max(edge_floor[k] + FLANK_ROUND / 2 + slope * forward[k]))


shelf_raise = lowest_flank_top(0) - FLANK_ABOVE_SHELF - float(
    shelf((outer_edge - flank_back_y * thumb_side_normal[1]) / thumb_side_normal[0], flank_back_y)
)
if shelf_raise > 0:
    print('the upper thumb keys stand high beside the display shelf: the shelf is raised %.1f mm' % shelf_raise)
    SHELF_PLANE = SHELF_PLANE + np.array([shelf_raise, 0, 0])


# ---------------------------------------------------------------- the main well's lip
def lifted_onto_palm(p, z):
    """A corner's height, raised to the palm if it is in front of the little finger's columns."""
    in_front_of_pinky = p[1] < FACING_Y and p[0] < KNEE_X
    return max(z, float(palm_triangle(*p))) if in_front_of_pinky else z


main_lip_points, main_lip_z, main_lip_segment, main_segments, _ = build_ring(
    main_opening, True, change_corner=lifted_onto_palm
)
check_segments(main_segments, True)

# The rules of stage 05 would make c6's inner lip rise in stairs and meet the back lip in a peak.
# Instead its height is one smooth curve, as close to those rules as it can be. Its meeting with the
# back lip is rounded.
C6_KNOT_SPACING = setting('C6ZKNOT', 20.0)  # spacing of the curve's knots
C6_CORNER_ROUND = setting('C6ZRND', 3.5)  # depth of the round at the back corner


def fit_fair_curve(s, z, slope0, slope1):
    """A smooth curve (cubic spline) through the points' ends and near the rest, with these slopes.
    """
    length = s[-1]
    spans = max(int(round(length / C6_KNOT_SPACING)), 1)
    knots = np.r_[[0.0] * 4, np.linspace(0, length, spans + 1)[1:-1], [length] * 4]
    basis = BSpline.design_matrix(s, knots, 3).toarray()
    n = basis.shape[1]
    unit_vectors = np.eye(n)
    conditions = ((0.0, 0), (0.0, 1), (length, 0), (length, 1))  # (position, derivative)
    constraints = np.array(
        [
            [BSpline(knots, unit_vectors[i], 3)(position, nu) for i in range(n)]
            for position, nu in conditions
        ]
    )
    system = np.block([[2 * basis.T @ basis, constraints.T], [constraints, np.zeros((4, 4))]])
    target = np.r_[2 * basis.T @ z, z[0], slope0, z[-1], slope1]
    return BSpline(knots, np.linalg.solve(system, target)[:n], 3)


def cubic_soft_min(a, b, width):
    overlap = np.maximum(width - np.abs(a - b), 0) / width
    return np.minimum(a, b) - overlap**3 * width / 6


def fair_c6_lip(heights):
    """The main lip's heights, with the smooth curve along c6."""
    n_segments = len(main_segments)
    # the run: c6's inner segments; before and behind it, the front and the back lip
    run = [j for j, s in enumerate(main_segments) if 6 in s['own'] and s['normal'][0] > 0.3]
    before, behind = (run[0] - 1) % n_segments, (run[-1] + 1) % n_segments

    def point_ranges(segments):
        """The first and last point of each of the four parts: the front lip, the run's ends and the back lip."""
        ends = [np.nonzero(segments == j)[0][[0, -1]] for j in (before, run[0], run[-1], behind)]
        return int(ends[0][0]), int(ends[1][0]), int(ends[2][1]), int(ends[3][0]), int(ends[3][1])

    # The ring starts at one of its points. If the part changed here runs over that start, it is counted from the
    # point after the back lip instead, and turned back at the end.
    front_start, start, end, back_start, back_end = point_ranges(main_lip_segment)
    in_order = front_start < start < end < back_start < back_end
    shift = 0 if in_order else (back_end + 1) % len(main_lip_points)
    points, segments, z = (np.roll(a, -shift, axis=0) for a in (main_lip_points, main_lip_segment, heights))
    front_start, start, end, back_start, back_end = point_ranges(segments)
    if not front_start < start < end < back_start < back_end:
        sys.exit('C6 FAIR RIM: c6 run wraps the ring start')
    # travelled: distance along the lip of each of its points
    travelled = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]

    # start from the heights that the rules give for the opening as it was, at the nearest points
    rule_points, rule_z, *_ = build_hull_ring(change_corner=lifted_onto_palm)
    changed = slice(front_start, back_end + 1)
    z[changed] = rule_z[cKDTree(rule_points).query(points[changed])[1]]

    # a smooth curve along the run, which leaves it at both ends as steep as the run did
    one_mm = int(1.0 / LIP_SAMPLING)
    s, run_z = travelled[start : end + 1] - travelled[start], z[start : end + 1]
    length = s[-1]
    slope0 = float(np.median(np.gradient(run_z[:one_mm], s[:one_mm])))
    slope1 = float(np.median(np.gradient(run_z[-one_mm:], s[-one_mm:])))
    curve = fit_fair_curve(s, run_z, slope0, slope1)

    # extend the curve past the corner, and the back lip the other way, to round where they cross
    ring_s = travelled[start : back_end + 1]
    t = ring_s - travelled[start]
    end_z, end_slope = float(curve(length)), float(curve(length, 1))
    inner_line = np.where(
        t <= length, curve(np.minimum(t, length)), end_z + end_slope * (t - length)
    )
    back_s = travelled[back_start]
    corner = slice(back_start, back_start + one_mm)
    back_slope = float(np.median(np.gradient(z[corner], travelled[corner])))
    back_line = np.where(
        ring_s < back_s, z[back_start] + back_slope * (ring_s - back_s), z[start : back_end + 1]
    )
    # the round ends where the lines are far enough apart
    parted = np.nonzero((ring_s > back_s) & (inner_line - back_line > C6_CORNER_ROUND))[0]
    if not len(parted):
        sys.exit('C6 FAIR RIM: back corner round does not end on the back edge')
    count = int(parted[0])
    faired = slice(start, start + count)
    old = z[faired].copy()
    shelf_z = shelf(points[faired, 0], points[faired, 1])
    new = cubic_soft_min(inner_line, back_line, C6_CORNER_ROUND)[:count]
    new = np.minimum(new, np.maximum(shelf_z, old))  # not above the shelf, unless it was before
    z[faired] = new
    return np.roll(z, shift)


main_lip_z = fair_c6_lip(main_lip_z)


# ---------------------------------------------------------------- the rim of the joined opening
# The two openings are now one. Near where they join, the heights of the main lip and of the deck
# blend, depending on how far a point is from each opening.
JOIN_FADE = setting('JFADE', 12.0)


on_thumb_edge = ~on_main_edge & (shapely.distance(thumb_opening.exterior, ring_points) < 0.02)
on_new_edge = ~on_main_edge & ~on_thumb_edge
to_hull, to_well = shapely.distance(thumb_hull_opening, ring_points), shapely.distance(
    main_opening, ring_points
)
thumb_share = smoothstep(np.clip(0.5 + (to_well - to_hull) / (2 * JOIN_FADE), 0, 1))
blended = (thumb_share > 0) & (thumb_share < 1)


def main_rim_heights(thumb_z):
    """The main lip's height, extended to the thumbs' edges: from the nearest main lip point, it
    follows the tilt of the nearest main key, but stays below the deck.
    """
    z = main_lip_z[cKDTree(main_lip_points).query(rim_points)[1]]
    nearest_main = np.nonzero(on_main_edge)[0][
        cKDTree(rim_points[on_main_edge]).query(rim_points)[1]
    ]
    off_edge = np.nonzero(~on_main_edge & (thumb_share < 1))[0]
    main_keys = [KEY[i] for i in MAIN_IDS]
    for j in off_edge:
        key, foot = nearest(main_keys, rim_points[j]), nearest_main[j]
        z[j] = plate_z(key, rim_points[j]) + (z[foot] - plate_z(key, rim_points[foot]))
    limit = np.where(thumb_share[off_edge] > 0, thumb_z[off_edge], np.inf)
    z[off_edge] = np.minimum(z[off_edge], limit)
    return z


thumb_z = np.zeros(len(rim_points))
thumb_z[thumb_share > 0] = thumb_edge_height(rim_points[thumb_share > 0])
main_z = main_rim_heights(thumb_z)
rim_z_by_rule = main_z + thumb_share * (thumb_z - main_z)
# the least height of the thumbs' edge, blended the same way
floor_z = thumb_plate(rim_points[blended]) + MIN_THUMB_EDGE
rim_z_by_rule[blended] += thumb_share[blended] * np.maximum(floor_z - rim_z_by_rule[blended], 0)

# ---------------------------------------------------------------- the rim between the openings
# Where the two openings are less than DIP_HOLD apart, the rim dips to the level of the keys. At
# both ends of the dip, a ramp leads back up.
DIP_HOLD = setting('JHOLD', 15.0)
DIP_RAMP = setting('JRAMP', 8.0)  # length of the ramp
DIP_RAMP_ROUND = setting('JRND', 0.25)  # share of the ramp that is rounded, at each end


def ramp_down(t):
    """Goes from 1 at t = 0 to 0 at t = 1, with rounded ends."""
    t = np.clip(t, 0, 1)
    c = 1.0 / (2 * DIP_RAMP_ROUND * (1 - DIP_RAMP_ROUND))
    straight = (t - DIP_RAMP_ROUND / 2) / (1 - DIP_RAMP_ROUND)
    return 1 - np.where(
        t < DIP_RAMP_ROUND,
        c * t * t,
        np.where(t > 1 - DIP_RAMP_ROUND, 1 - c * (1 - t) ** 2, straight),
    )


def key_plane(points):
    """The level of the keys around a point, plus MIN_THUMB_EDGE.

    That is the average plate of the near main keys, or of the near thumb keys: the lower one close
    to the keys, the higher one farther away.
    """
    xy = shapely.points(points[:, 0], points[:, 1])
    distance = np.array([shapely.distance(CAP_OUTLINES[key['id']], xy) for key in KEYS])
    # an edge may be this far off and still be next to the key
    distance = np.maximum(distance - MERGE_TOLERANCE, 0)
    plates = np.array([plate_z(key, points.T) for key in KEYS])
    weight = (1 + distance) ** -setting('JPOW', 4.0)

    def group(mask):
        mean = (weight[mask] * plates[mask]).sum(0) / weight[mask].sum(0)
        return mean, distance[mask].min(0)

    is_thumb = np.array([key['id'] in THUMB_IDS for key in KEYS])
    main_plane, to_main = group(~is_thumb)
    thumb_plane, to_thumbs = group(is_thumb)
    main_lower = main_plane < thumb_plane
    lower = np.where(main_lower, main_plane, thumb_plane)
    higher = np.where(main_lower, thumb_plane, main_plane)
    to_lower = np.where(main_lower, to_main, to_thumbs)
    u = np.clip((to_lower - setting('JNEAR', 4.5)) / setting('JBL', 6.0), 0, 1)
    return lower + smoothstep(u) * (higher - lower) + MIN_THUMB_EDGE


def carry_dip_onto_ramps(dip, dip_share):
    """On the ramps, use the dip of the nearest point that dips fully. Changes the dip in place."""
    n = len(rim_points)
    held = np.nonzero(dip_share >= 1)[0]
    ramp = np.nonzero((dip_share > 0) & (dip_share < 1))[0]
    if len(held) and len(ramp):
        k = np.searchsorted(held, ramp) % len(held)
        after, before = held[k], held[k - 1]
        is_after_nearer = (after - ramp) % n < (ramp - before) % n
        dip[ramp] = dip[np.where(is_after_nearer, after, before)]


dip_share = ramp_down((np.maximum(to_well, to_hull) - DIP_HOLD) / DIP_RAMP)
dipped = dip_share > 0
dip = np.zeros(len(rim_points))
dip[dipped] = rim_z_by_rule[dipped] - key_plane(rim_points[dipped])
carry_dip_onto_ramps(dip, dip_share)
rim_z_by_rule[dipped] -= dip_share[dipped] * dip[dipped]

# the thumbs' edge that faces the palm, for thumb_rim_excess
faces_palm = (on_thumb_edge | on_new_edge) & (rim_points[:, 1] < -28)
front_rim, front_rim_z = rim_points[faces_palm][::10], rim_z_by_rule[faces_palm][::10]

# ---------------------------------------------------------------- the palm's heights
# The settings are the heights of the finished palm. The hill above doesn't have those heights: the thumbs' edge raises
# all of it. So its heights are measured, and palm_change adds what is missing. Changing the hill itself instead would
# change the raise too, and move the rest of the palm the other way.


def find_palm_spots():
    """Where the heights are measured: near the apex, and 3 mm inside the front and the front pinky corner."""
    ridge = LineString([(APEX_X, -1e3), (APEX_X, CREST_Y)])
    front_y = case_outline.intersection(ridge).bounds[1]
    edge, sharp_corner = case_outline.exterior, np.array(case_outline.bounds[:2])
    corner = edge.interpolate(edge.project(Point(sharp_corner)))
    inward = np.array([corner.x, corner.y]) - sharp_corner
    inward = inward / max(np.linalg.norm(inward), 1e-9)
    return {
        'apex': (APEX_X, CREST_Y - 4),
        'front': (APEX_X, front_y + 3),
        'pinky': (corner.x + 3 * inward[0], corner.y + 3 * inward[1]),
    }


palm_spots = find_palm_spots()
apex_spot, front_spot, pinky_spot = palm_spots.values()
apex_change = front_change = pinky_change = extra_fall = 0.0  # until the hill has been measured


def forward_share(y):
    """0 at the apex, 1 at the front."""
    fallen, start, end = (
        hinge(CREST_Y - np.asarray(v, float), CREST_ROUND / 2) for v in (y, apex_spot[1], front_spot[1])
    )
    return (fallen - start) / (end - start)


def palm_change(x, y):
    """How much the height settings raise the palm. At the crest that is most at the apex and nothing at both sides. At
    the front it goes smoothly from that of the pinky corner to that of the ridge.
    """

    def across(a, b):
        return smoothstep(np.clip((np.asarray(x, float) - a) / (b - a), 0, 1))

    at_crest = apex_change * across(well_front_x, APEX_X) * (1 - across(APEX_X, thumb_opening.bounds[2]))
    at_front = pinky_change + (front_change - pinky_change) * across(pinky_spot[0], APEX_X)
    return at_crest + (at_front - at_crest) * forward_share(y) - slope_change(x, y)


def slope_change(x, y):
    """How much lower palm_inner_slope makes the palm. At the thumbs' edge that is nothing: the palm must meet it."""
    from_thumbs = shapely.distance(thumb_opening, shapely.points(x, y))
    share = smoothstep(np.clip(from_thumbs / SLOPE_FADE, 0, 1))
    return extra_fall * share * hinge(np.asarray(x, float) - APEX_X - RIDGE_ROUND / 2, RIDGE_ROUND / 2)


def missing_fall():
    """How much steeper the inner side must be. Its slope now is rounded to 0.1 degrees, like the setting's default."""
    x, y = APEX_X + RIDGE_ROUND, apex_spot[1] + 0.65 * (front_spot[1] - apex_spot[1])
    fall = float(palm_height(x - 1, y, plain=True) - palm_height(x + 1, y, plain=True)) / 2
    slope = round(np.degrees(np.arctan(fall)), 1)
    return np.tan(np.radians(PALM_INNER_SLOPE)) - np.tan(np.radians(slope))


def missing_height(spot, wanted):
    """How much higher a spot must be. Its height now is rounded to 0.1 mm, like the settings' defaults (which don't
    count KEY_LIFT)."""
    return wanted - KEY_LIFT - round(float(palm_height(*spot, plain=True)) - KEY_LIFT, 1)


def apex_height():
    """The apex's height: APEX_ABOVE_EDGE above the thumbs' edge right behind it. Lower, that edge would be a ridge.
    Higher than the thumbs' keycaps begin, the apex would be in the thumb's way: it stops there, and says so.
    """
    edge = rim_points[rim_tree.query([APEX_X, CREST_Y])[1]][None]
    low = np.ceil(round((thumb_edge_height(edge)[0] - KEY_LIFT) * 10, 6)) / 10  # to 0.1 mm, without the lift
    high = max(np.floor(round((thumb_cap_limit(edge)[0] - KEY_LIFT) * 10, 6)) / 10, low)
    wanted = round(low + APEX_ABOVE_EDGE, 6)
    if wanted > high:
        print(
            'palm_apex_height %g: the thumb keycaps begin %.1f mm above the edge in front of them, so the apex is'
            ' there' % (APEX_ABOVE_EDGE, high - low)
        )
    return min(wanted, high) + KEY_LIFT


apex_change, front_change, pinky_change = (
    missing_height(apex_spot, apex_height()),
    missing_height(front_spot, PALM_FRONT_HEIGHT),
    missing_height(pinky_spot, PALM_PINKY_HEIGHT) / forward_share(pinky_spot[1]),
)
extra_fall = missing_fall()

# ---------------------------------------------------------------- the thumb flank
# The flank starts at the back of the thumbs, at the shelf's height or a little below the keycaps.
# It falls forward as steeply as it can without going below the least height of the edge. It can
# only raise the surface, and that raise fades out in front of the thumbs and inside their opening.
FLANK_CAP_GAP = setting('FLANKM', 0.3)
FLANK_LEAST_SLOPE = 0.08
FLANK_FADE_FRONT = setting('FLANKF', 30.0)
FLANK_FADE_INSIDE = setting('FLANKX', 12.0)
FLANK_FADE_START = setting('FLTR', 0.25)  # share of FLANK_FADE_FRONT in which the fade begins
edge_cap_limit = thumb_cap_limit(edge_points)
back_cap_limit = float(edge_cap_limit[np.argmax(edge_points[:, 1])])
back_shelf_z = shelf(
    (outer_edge - flank_back_y * thumb_side_normal[1]) / thumb_side_normal[0], flank_back_y
)


# Upper keys far above the lower ones need a higher start, or the flank would not fall enough to pass the lower ones.
flank_top = setting(
    'FLZT',
    max(
        min(max(float(back_shelf_z), lowest_flank_top(FLANK_LEAST_SLOPE)), back_cap_limit - FLANK_CAP_GAP),
        lowest_flank_top(0),
    ),
)


def steepest_flank():
    k = forward > 1.0
    return float(np.min((flank_top - edge_floor[k] - FLANK_ROUND / 2) / forward[k]))


flank_slope = setting('FLG', steepest_flank())


def flank_height(y):
    return flank_top + flank_slope * (np.asarray(y, float) - flank_back_y)


def front_fade(distance):
    """How much of the flank is left at a distance in front of the thumbs, from 1 down to 0.

    Not a smoothstep: that starts slowly, and the flank would stick out where the palm already
    falls.
    """
    s = np.clip(distance / FLANK_FADE_FRONT, 0, 1)
    u = np.where(s < FLANK_FADE_START, s * s / (2 * FLANK_FADE_START), s - FLANK_FADE_START / 2) / (
        1 - FLANK_FADE_START / 2
    )
    return (1 - u) ** 2


def flank(points, z):
    """Heights at some points, raised to the flank where it is higher."""
    points, z = np.atleast_2d(points), np.asarray(z, float)
    outward = np.clip(
        (points @ thumb_side_normal - (outer_edge - 1.0 - FLANK_FADE_INSIDE)) / FLANK_FADE_INSIDE,
        0,
        1,
    )
    weight = smoothstep(outward) * front_fade(flank_front_y - points[:, 1])
    return z + weight * hinge(flank_height(points[:, 1]) - z, FLANK_ROUND / 2)


rim_z = flank(rim_points, rim_z_by_rule)


# ---------------------------------------------------------------- the pinky bridge's heights
# With the pinky bridge (stage 03) the bridge's top is one height, pinky_bridge_z: its lips (here) and its top (held,
# stage 07) take it. Along each pinky column it is the column's arc (stage 03), from r1's lip to where it ends under
# r0's cap. Between the centres of c0 and c1 it goes from c0's arc to c1's, its knots there rounded as a lip's. Across
# the gap the lip along c0's outer side is the bridge. In front of and behind the gap it keeps its own heights, raised
# (or lowered) by its step to the bridge at the gap's end, the step fading out smoothly over the length of r0's side.
def arc_z(arc, x, at_y):
    """Column arc's height at (x, y): its ends follow r1's and r0's plates across x, the same arc between them."""
    shift_a = plate_z(arc['r1'], np.array([x, np.full_like(x, arc['y_a'])])) - plate_z(arc['r1'], (arc['x'], arc['y_a']))
    shift_b = plate_edge_z(arc['r0'], -(19 * arc['r0']['u'] - 1) / 2, x) - plate_edge_z(
        arc['r0'], -(19 * arc['r0']['u'] - 1) / 2, arc['x']
    )
    t = np.clip((at_y - arc['y_a']) / (arc['y_b'] - arc['y_a']), 0, 1)
    y = arc['y_a'] + t * (arc['y_b'] - arc['y_a'])
    z = arc['centre'][1] - np.sqrt(arc['radius'] ** 2 - (y - arc['centre'][0]) ** 2)
    return z + shift_a + t * (shift_b - shift_a)


def pinky_bridge_z(x, at_y):
    """Height of the bridge's top."""
    x, at_y = np.broadcast_arrays(np.asarray(x, float), np.asarray(at_y, float))
    c0, c1 = PINKY_ARCS
    share = (
        smoothstep_integral(x, c0['x'] - KNOT_ROUND, 2 * KNOT_ROUND)
        - smoothstep_integral(x, c1['x'] - KNOT_ROUND, 2 * KNOT_ROUND)
    ) / (c1['x'] - c0['x'])
    return arc_z(c0, x, at_y) + share * (arc_z(c1, x, at_y) - arc_z(c0, x, at_y))


def pinky_side():
    """The gap that the bridge makes in the lip along c0's outer side, and that lip's heights in front of and behind
    it, eased onto the bridge's.
    """
    on_bridge = shapely.distance(PINKY_BRIDGE.boundary, shapely.points(rim_points)) < 0.5
    along_side = (rim_points[:, 0] < main_opening.bounds[0] + 1.5) & ~on_bridge
    side = np.nonzero(along_side)[0]
    side = side[np.argsort(rim_points[side, 1])]
    y, z = rim_points[side, 1], rim_z[side]
    gap = int(np.argmax(np.diff(y)))
    gap_y0, gap_y1, fade = y[gap], y[gap + 1], y[-1] - y[gap + 1]
    outer_x = PINKY_BRIDGE.bounds[0]
    to_front = float(pinky_bridge_z(outer_x, gap_y0)) - z[gap]
    to_back = float(pinky_bridge_z(outer_x, gap_y1)) - z[gap + 1]
    at_y = rim_points[:, 1]
    step = np.where(at_y < (gap_y0 + gap_y1) / 2, to_front, to_back)
    eased = rim_z + step * (1 - smoothstep(np.clip(np.maximum(gap_y0 - at_y, at_y - gap_y1) / fade, 0, 1)))
    return on_bridge, gap_y0, gap_y1, np.where(along_side, eased, rim_z)


if PINKY_BRIDGE is not None:
    on_bridge, pinky_gap_y0, pinky_gap_y1, rim_z = pinky_side()
    rim_z = np.where(on_bridge, pinky_bridge_z(*rim_points.T), rim_z)


# ---------------------------------------------------------------- the inner front: the fill
# The fill is solved on a grid. Around it, heights are fixed to those of the palm. Inside the thumb
# opening, where there is no palm, they are the palm's mirrored across the edge. At the outline
# nothing is fixed: the grid goes on FILL_EXTEND past it.
# the region starts at this x: the same distance from the ridge wherever that is, but not in front of the main well
FILL_X = max(setting('IPXW', 44.0) + APEX_OFFSET - DEFAULT_APEX_OFFSET, thumb_opening.bounds[0])
FILL_GRID = setting('IPH', 0.5)
# the fill blends into the palm over this width
FILL_MARGIN = setting('IPM', 2.0)
FILL_EXTEND = setting('IPEXT', 3.0)
FILL_ROLL_FADE = setting('IPRF', 36.0)


def fill_region_within(area):
    """The part of an area in front of the thumb opening."""
    edge_point = (outer_edge - 1.0) * thumb_side_normal
    inside_edge = Polygon(
        [
            edge_point + 1e3 * thumb_side_dir,
            edge_point - 1e3 * thumb_side_dir,
            edge_point - 1e3 * thumb_side_dir - 1e3 * thumb_side_normal,
            edge_point + 1e3 * thumb_side_dir - 1e3 * thumb_side_normal,
        ]
    )
    in_front_of_flank = shapely.box(-1e3, -1e3, 1e3, flank_front_y)
    inner_front = area.difference(joined_opening).intersection(
        shapely.box(FILL_X, -1e3, 1e3, -30.0)
    )
    return inner_front.intersection(unary_union([in_front_of_flank, inside_edge]))


fill_region = fill_region_within(case_outline)


def fill_share(x, y):
    """How much the fill counts at a point: 1 inside its region, falling to 0 within FILL_MARGIN."""
    distance = shapely.distance(fill_region, shapely.points(x, y))
    return smoothstep(np.clip(1 - distance / FILL_MARGIN, 0, 1))


def unrolled_palm(x, y):
    """The palm's height around the fill."""
    rule = palm_triangle(x, y) + thumb_rim_excess(x, y) + palm_change(x, y) - edge_roll(x, y)
    return flank(np.c_[x, y], rule) + fill_edge_roll(x, y)


def reflected_palm(points):
    """The palm's height for points inside the opening, mirrored across its edge."""
    edge, xy = joined_opening.exterior, shapely.points(points[:, 0], points[:, 1])
    foot = shapely.line_interpolate_point(edge, shapely.line_locate_point(edge, xy))
    foot = np.c_[shapely.get_x(foot), shapely.get_y(foot)]
    mirrored = 2 * foot - points
    return 2 * unrolled_palm(foot[:, 0], foot[:, 1]) - unrolled_palm(mirrored[:, 0], mirrored[:, 1])


def fill_bending_matrix(in_domain):
    """Equations that measure how much the surface bends at each grid point. Solving for the least
    sum of their squares gives the smoothest surface.
    """
    everything, first, middle, last = slice(None), slice(0, -2), slice(1, -1), slice(2, None)
    here, following = slice(0, -1), slice(1, None)
    r2 = np.sqrt(2)
    stencils = (
        (((everything, first), 1.0), ((everything, middle), -2.0), ((everything, last), 1.0)),
        (((first, everything), 1.0), ((middle, everything), -2.0), ((last, everything), 1.0)),
        (
            ((here, here), r2),
            ((here, following), -r2),
            ((following, here), -r2),
            ((following, following), r2),
        ),
    )
    index = np.arange(in_domain.size).reshape(in_domain.shape)
    rows, columns, values = [], [], []
    row_count = 0
    for stencil in stencils:
        complete = np.logical_and.reduce([in_domain[nodes] for nodes, _ in stencil])
        n = int(complete.sum())
        for nodes, coefficient in stencil:
            rows.append(row_count + np.arange(n))
            columns.append(index[nodes][complete])
            values.append(np.full(n, coefficient))
        row_count += n
    entries = np.concatenate(values), (np.concatenate(rows), np.concatenate(columns))
    return sparse.csr_matrix(entries, shape=(row_count, in_domain.size))


def solve_fill():
    """The fill as a spline."""
    xs = np.arange(FILL_X - 6, case_outline.bounds[2] + 3, FILL_GRID)
    ys = np.arange(case_outline.bounds[1] - 3, -24.0, FILL_GRID)
    grid_x, grid_y = np.meshgrid(xs, ys)
    x, y = grid_x.ravel(), grid_y.ravel()
    nodes = shapely.points(x, y)
    extended = case_outline.buffer(FILL_EXTEND, quad_segs=32)
    in_opening = shapely.contains(joined_opening, nodes)
    edge_row = in_opening & (shapely.distance(joined_opening.exterior, nodes) <= 2.5 * FILL_GRID)
    in_domain = shapely.contains(extended, nodes) & (~in_opening | edge_row)
    free = in_domain & shapely.contains(fill_region_within(extended), nodes)
    fixed = in_domain & ~free

    rule = unrolled_palm(x, y)
    rule[edge_row] = reflected_palm(np.c_[x, y][edge_row])
    bending = fill_bending_matrix(in_domain.reshape(grid_x.shape))
    a_free, a_fixed = bending[:, free], bending[:, fixed]
    z = rule.copy()
    z[free] = spsolve((a_free.T @ a_free).tocsc(), -(a_free.T @ (a_fixed @ rule[fixed])))

    return RectBivariateSpline(ys, xs, z.reshape(grid_x.shape), kx=3, ky=3)


fill_spline = solve_fill()


# ---------------------------------------------------------------- heights along the outline
# The height at the back comes from the back lip, at the inner side from the deck, in front from the
# palm, and on the pinky side it is a little below the rim. These blend at the corners.
PINKY_BLEND = setting('PBLEND', 20)
c6_back_corner_x = max(p[0] for p, _ in c6_lip_points if p[1] > shelf_level_y - 1)


def back_outline_height(x, y):
    """Height of the back edge: the back lip's line, continued with the same slope until the shelf
    is lower.
    """
    lip = np.where(
        x > back_lip_end_x,
        back_lip_end_z + back_lip_end_slope * (x - back_lip_end_x),
        back_lip_z(x),
    )
    shelf_z = shelf(x, np.maximum(y, shelf_level_y - SHELF_LEVEL_ROUND))
    # the blend between the two is SHRAMP mm long
    width = 0.5 * setting('SHRAMP', 8) * max(back_lip_end_slope - SHELF_PLANE[1], 1e-3)
    return soft_min(lip, shelf_z, width)


def pinky_outline_height(points, palm):
    """Height of the pinky side: a little below the rim, then blending into the palm. The blend must
    end at the palm's crest, or the edge would be lower than the palm there.
    """
    y = points[:, 1]
    fade = np.clip((back_pinky_y - y) / setting('DROPFADE', 25), 0, 1)
    rim = rim_z[rim_tree.query(points)[1]]
    if PINKY_BRIDGE is not None:  # beside the bridge, its height at its outer end
        rim = np.where((y > pinky_gap_y0) & (y < pinky_gap_y1), pinky_bridge_z(PINKY_BRIDGE.bounds[0], y), rim)
    rim = rim - setting('DROP', 6) * fade**2 * (3 - 2 * fade)
    palm_share = smoothstep(np.clip((CREST_Y + PINKY_BLEND - y) / PINKY_BLEND, 0, 1))
    return rim + palm_share * (palm - rim)


def outline_heights(points):
    """Height of the case's top edge at points on the outline.

    Each of the six sides has a rule of its own. At a point, all are averaged, each side weighted by
    how near it is, so that the height passes smoothly from one rule to the next at the corners.
    """
    x, y = points[:, 0], points[:, 1]
    corners = list(sharp_outline.exterior.coords)[:6]
    sides = [LineString([corners[i], corners[(i + 1) % 6]]) for i in range(6)]
    xy = shapely.points(x, y)
    distance = np.array([shapely.distance(side, xy) for side in sides])
    deck_z, palm = deck(x, y), palm_height(x, y, plain=True)
    back = back_outline_height(x, y)
    diagonal_share = smoothstep(np.clip((thumb_back_y - y) / setting('PDIAGF', 30), 0, 1))
    diagonal = deck_z + (palm - deck_z) * diagonal_share
    pinky = pinky_outline_height(points, palm)
    rules = np.array([back, back, deck_z, diagonal, palm, pinky])  # one per side, in order
    weight = np.exp(-((distance / setting('CBLEND', 8)) ** 2)) + 1e-12
    z = (weight * rules).sum(0) / weight.sum(0)
    z = gaussian_filter1d(z, 6.0, mode='wrap')
    # the smoothing also blurred the back's own shape: restore it
    back_share = (weight[0] + weight[1]) / weight.sum(0)
    z = z + back_share * (back - gaussian_filter1d(back, 6.0, mode='wrap'))
    z = flank(points, z)
    return z + fill_share(x, y) * (palm_height(x, y) - z)


outline_points = points_around(case_outline, 1.0)
outline_z = outline_heights(outline_points)


# ---------------------------------------------------------------- the raised sides
# RIM_LIFT raises the case at the left and right of the keys, to hide more of the switches. The back, the palm and
# the edges in front of the keys stay as they are.
#
# On the left, the lip beside the little finger becomes one arch, which starts and ends as the lip did. It is as
# close as it can be to the lip raised by PINKY_LIFT. The outline rises with it. On the right, the edge becomes one
# smooth slope: the shelf tilts up about its back, and from its front a single curve runs past the thumbs down to
# the palm's edge. The tilt is such that the edge rises by RIM_LIFT where it rises most, or 0 if the curve alone rises
# more. RIM_LIFT = 0 turns all of this off.
RIM_LIFT = setting('RIM_LIFT', 2.0)
PINKY_LIFT = setting('PINKY_LIFT', RIM_LIFT)  # the same for the arch: the less, the deeper it dips
LIFT_FADE_FRONT = setting('LIFTFF', 30.0)  # lengths of the fades: behind the palm's crest,
LIFT_FADE_BACK = setting('LIFTFB', 24.0)  # at the back corners of the main well,
LIFT_FADE_SLOPE = setting('LIFTFS', 24.0)  # from the slope beside B (stage 07), which can't rise,
LIFT_FADE_THUMBS = setting('LIFTFT', 12.0)  # from the thumbs' outer edge inward, and beside them from the crest
LIFT_MOST_TILT = 0.04  # the shelf can be tilted at least this much
LIFT_REACH_FRONT = setting('LIFTRF', 6.0)  # the slope on the right ends at most this far in front of the thumbs
lift_slope_corner = key_to_world(SLOPE_U2, np.array([[-9.0, 9.0, 0.0]]))[0, :2]
on_pinky_lip_x = main_opening.bounds[0] + 0.25  # the lip beside the little finger is left of this


def ramp_up(t):
    return smoothstep(np.clip(t, 0, 1))


def find_side_slope():
    """The slope on the right: y along the edge, its old height, how far the slope is above it, and the tilt of the
    shelf.
    """
    on_right = (outline_points[:, 0] > outer_edge - 15) & (outline_points[:, 1] < shelf_level_y)
    order = np.argsort(outline_points[on_right, 1])
    y, old_z = outline_points[on_right, 1][order], outline_z[on_right][order]
    start_y = float(thumb_opening.bounds[3]) + 10  # behind this, the edge is the shelf's
    start_z = np.interp(start_y, y, old_z)
    # The slope ends where the shelf, tilted as little as it can be to clear the edge, would touch it: beside the
    # front of the thumbs. The palm's edge farther in front, however high, has no part in it.
    below_shelf = old_z - (start_z - SHELF_SLOPE_Y * (start_y - y))
    beside_thumbs = (y < flank_back_y) & (y > flank_front_y - LIFT_REACH_FRONT)
    tilts = np.where(beside_thumbs, below_shelf / (shelf_level_y - y), -np.inf)
    touch = int(np.argmax(tilts))
    touch_slope = float(np.gradient(old_z, y)[touch])
    on_curve = (y > y[touch]) & (y < start_y)

    def above(tilt):
        lift = np.where(y > y[touch], tilt * (shelf_level_y - levelling_y(y)), 0)
        curve = CubicHermiteSpline(
            [y[touch], start_y],
            [old_z[touch], start_z + tilt * (shelf_level_y - start_y)],
            [touch_slope, SHELF_SLOPE_Y - tilt],
        )
        lift[on_curve] = curve(y[on_curve]) - old_z[on_curve]
        return lift

    # An edge far below the shelf needs no tilt to clear it. The edge rises with the tilt without end, so a larger
    # RIM_LIFT only needs the shelf tilted up more.
    most_tilt = max(4 * tilts[touch], LIFT_MOST_TILT)
    while above(most_tilt).max() <= RIM_LIFT and most_tilt < 1:
        most_tilt *= 2
    least, most = above(0).max(), above(most_tilt).max()
    if not 0 <= RIM_LIFT < most:
        sys.exit('side_lift is %g, but with these thumb options in [layout] it can be at most %.1f' % (RIM_LIFT, most))
    tilt = 0.0  # enough for a small RIM_LIFT: filling the edge's dip raises it by `least` already
    if RIM_LIFT > least:
        tilt = brentq(lambda t: above(t).max() - RIM_LIFT, 0, most_tilt)
    lift = above(tilt) if RIM_LIFT else np.zeros(len(y))
    return y, old_z, lift, tilt


side_y, side_old_z, side_above, SHELF_TILT = find_side_slope()
side_peak = int(np.argmax(side_above))


def front_lift_share(y):
    return ramp_up((np.asarray(y, float) - CREST_Y) / LIFT_FADE_FRONT)


def find_pinky_arch():
    """The arch: y along the lip, and how far the arch is above the lip."""
    on_lip = np.nonzero(rim_points[:, 0] < on_pinky_lip_x)[0]
    on_lip = on_lip[np.argsort(rim_points[on_lip, 1])]
    y, old_z = rim_points[on_lip, 1], rim_z[on_lip]
    length = y[-1] - y[0]
    t = (y - y[0]) / length
    end = y - y[0] < 2, y[-1] - y < 2
    slope0, slope1 = (np.polyfit(t[k], old_z[k], 1)[0] for k in end)
    # between the ends, a curve with their heights and slopes, plus two bulges that keep both
    ends = CubicHermiteSpline([0, 1], old_z[[0, -1]], [slope0, slope1])(t)
    bulges = (t * (1 - t))[:, None] ** 2 * np.c_[np.ones(len(t)), t]
    raised = old_z + PINKY_LIFT * front_lift_share(y) * ramp_up((y[-1] - y) / LIFT_FADE_BACK)
    arch = ends + bulges @ np.linalg.lstsq(bulges, raised - ends, rcond=None)[0]
    return y, (arch - old_z if RIM_LIFT else np.zeros(len(y)))


pinky_y, pinky_above = find_pinky_arch()


def pinky_lift(y):
    return np.interp(y, pinky_y, pinky_above)


def pinky_side_lift(x, y):
    return np.where(x < on_pinky_lip_x, pinky_lift(y), 0)


def thumb_side_share(points):
    """1 at the thumbs' outer edge and outside it, falling to 0 inward."""
    return ramp_up(1 + (points @ thumb_side_normal - outer_edge) / LIFT_FADE_THUMBS)


def side_lift(y):
    return np.interp(y, side_y, side_above)


def rim_lift(points, old_z):
    x, y = points.T
    from_slope = np.hypot(x - lift_slope_corner[0], y - lift_slope_corner[1])
    beside = ramp_up(from_slope / LIFT_FADE_SLOPE) * ramp_up((x - lift_slope_corner[0]) / 8)
    outer = thumb_side_share(points) * (y < thumb_opening.bounds[3])
    lift = np.where(
        y > side_y[side_peak],
        RIM_LIFT * ramp_up((shelf_level_y - y) / LIFT_FADE_BACK),
        side_lift(y),
    )
    lift = beside * lift * np.maximum(outer, front_lift_share(y))
    # the thumbs' outer edge follows the slope exactly, behind the palm's crest
    to_slope = np.interp(y, side_y, side_old_z + side_above) - old_z
    on_slope = outer * ramp_up((y - CREST_Y) / LIFT_FADE_THUMBS) * bool(RIM_LIFT)
    on_slope = on_slope * ramp_up((side_y[side_peak] + 6 - y) / 6)
    lift += on_slope * (to_slope - lift)
    return lift + pinky_side_lift(x, y)


def outline_lift(points):
    x, y = points.T
    # smoothed as in outline_heights, or the edge would keep the lip's old waves
    pinky = gaussian_filter1d(pinky_side_lift(x, y), 6.0, mode='wrap')
    return np.where(x > lift_slope_corner[0], side_lift(y) * thumb_side_share(points), pinky)


level_palm_height = palm_height


def palm_height(x, y, plain=False):
    """The palm's height, with the end of that slope beside the thumbs."""
    points = np.stack(np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float)), -1)
    return level_palm_height(x, y, plain) + side_lift(points[..., 1]) * thumb_side_share(points)


SHELF_PLANE = SHELF_PLANE + np.array([SHELF_TILT * shelf_level_y, 0, -SHELF_TILT])
rim_z = rim_z + rim_lift(rim_points, rim_z)
outline_z = outline_z + outline_lift(outline_points)


# The pinky bridge rises with the lip beside it: each column's arc starts from r1's lip raised by the lip's lift there.
# It still ends where it did, CAP_CLEARANCE from r0's pressed cap, with the column's radius between.
def lifted_arc(arc):
    a = arc['a'] + float(pinky_lift(arc['y_a']))
    return {**arc, 'a': a, 'centre': arc_centre((arc['y_a'], a), (arc['y_b'], arc['b']), arc['radius'])}


if PINKY_BRIDGE is not None:
    PINKY_ARCS = tuple(lifted_arc(arc) for arc in PINKY_ARCS)
    rim_z = np.where(on_bridge, pinky_bridge_z(*rim_points.T), rim_z)
