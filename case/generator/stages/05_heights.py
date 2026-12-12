"""Stage 05: the height of the case's edge around the keys, and the shelf.

The lip is the edge of an opening. Its height is worked out at a few points, the "knots": at the
opening's corners, and between neighbouring keys. From knot to knot it runs straight, and it is
rounded at the knots.

The lip behind the number row is a single curve instead, back_lip_z.

The shelf is a plane, tilted by fixed amounts and as low as column c6 allows. The thumb keys don't
affect it, so moving one doesn't move the display. But stage 06 makes it a little flatter, to raise
the case's side beside the thumbs.

A segment is one straight edge of an opening. It is a dict:
  a, b, d, n, L    its ends, direction, outward normal and length
  i                its index on the opening's boundary
  keys, own        the keys beside it, and their columns
  isback           whether it is behind the number row
  kt, kz, kw       its knots: position along the segment, height, half the length of the rounding
  ktag             which rule set each knot's height

Takes:    the openings, also with the straight c6 edges, the step walls and the back of the number row (03); the
          keys.
Provides: plate_z, nearest                   a plate's height at a plan point; the key nearest to a
                                             point
          back_lip_z(x)                      the back lip's height
          back_lip_end_x, back_lip_end_z, back_lip_end_slope
                                             its inner end
          build_ring, build_hull_ring, check_segments
                                             rings and segments
          main_corners                       the main well's corners, as build_ring gives them
          shelf(x, y), SHELF_PLANE           the shelf's height; its plane (z, dz/dx, dz/dy)
          shelf_level_y, SHELF_LEVEL_ROUND   it levels off behind shelf_level_y +- SHELF_LEVEL_ROUND
          c6_lip_points                      (point, height) along c6's inner lip
          peak_x, peak_y                     the palm's peak, in front of a key
          CAP_SKIRT, DECK_SKIRT_GAP, DECK_BLEND, LIP_SAMPLING, BESIDE_DISTANCE
                                             dimensions, see below
          MAIN_IDS, THUMB_KEYS               the keys of the main well and of the thumbs
          hinge                              a ramp with a rounded start
"""

RIM_SIDES = setting('RIM_S', 4.5)  # rim above the plate: at the sides,
RIM_FRONT = setting('RIM_F', 3)  # in front of the front keys,
RIM_BACK = setting('RIM_B', 5)  # behind the number row,
RIM_THUMBS = setting('RIM_T', 2.5)  # and at the thumbs
# The same, where a higher key is next to the lip: a lower lip would show the side of its switch
MIN_RIM_HIGHER = setting('MINRIM_HI', 3.5)
# For the next key of the same column, and behind the number row, the rim may be set even lower than that.
MIN_RIM_COLUMN = min(MIN_RIM_HIGHER, RIM_SIDES)
MIN_RIM_BACK = min(MIN_RIM_HIGHER, RIM_BACK)
MIN_SEGMENT = setting('SEGMIN', 1.0)  # shortest edge that counts as a straight segment
KNOT_ROUND = setting('KINKW', 3.0)  # half the length of the rounding at a knot
LIP_SAMPLING = setting('HSTEP', 0.05)  # spacing of the ring's points
BESIDE_DISTANCE = setting('SEGADJ', 1.5)  # a key this close to an edge is beside it
# spacing of the knots behind the number row
BACK_KNOT_SPACING = setting('BKSTEP', 2.0)
BACK_EDGE_REACH = setting('BACKZONE', 3.0)
C6_LIP_SMOOTHING = setting('C6SIG', 2.4)  # see smooth_c6_lip
CAP_SKIRT = 6.5  # height of a keycap's lower edge above the plate
DECK_SKIRT_GAP = setting('DECKCAP', 1.0)  # the deck around the thumbs stays this far below that edge
DECK_BLEND = setting('DECKSMAX', 1.5)
MAIN_IDS = [i for i in CAP_OUTLINES if i not in THUMB_IDS]
C6_IDS = [i for i in CAP_OUTLINES if i.startswith('c6')]
THUMB_KEYS = [KEY[i] for i in sorted(THUMB_IDS)]


# ---------------------------------------------------------------- keys
def plate_z(key, p):
    """Height of a key's plate, extended as a plane, at a point seen from above."""
    n, c = key['M'][:3, 2], key['M'][:3, 3]
    return c[2] - (n[0] * (p[0] - c[0]) + n[1] * (p[1] - c[1])) / n[2]


def nearest(keys, p):
    return min(keys, key=lambda key: CAP_OUTLINES[key['id']].distance(Point(p)))


def back_edge_point(i, side):
    """Position on the back edge of a cap: its left end (side -1), middle (0) or right end (1)."""
    half_x, half_y = cap_half_size(KEY[i])
    return key_to_world(KEY[i], np.array([[side * half_x, half_y, 0]]))[0]


def hinge(u, half_width=4.0):
    """max(u, 0) with its corner rounded."""
    u = np.asarray(u, float)
    rounded = (u + half_width) ** 2 / (4 * half_width)
    return np.where(u <= -half_width, 0.0, np.where(u >= half_width, u, rounded))


# ---------------------------------------------------------------- the back lip
# From left to right, the back lip is level behind column c0, follows the slope of the plate behind
# c1, and then climbs in one smooth sweep to its inner end behind c6.
def back_corner(i, side):
    """x and height of the corner of a cap's back edge."""
    q = back_edge_point(i, side)
    return q[0], plate_z(KEY[i], q)


def back_lip(i):
    """x and height of the back lip behind a key."""
    q = back_edge_point(i, 0)
    return q[0], plate_z(KEY[i], q) + RIM_BACK


_, back_lip_start_z = back_lip('c0r0')
back_lip_end_x, back_lip_end_z = back_lip('c6r0')
c1_left, c1_right = back_corner('c1r0', -1), back_corner('c1r0', 1)
c1_slope = (c1_right[1] - c1_left[1]) / (c1_right[0] - c1_left[0])
c0_c1_x = 0.5 * (back_corner('c0r0', 1)[0] + c1_left[0])
c0_c1_width = 2 * KNOT_ROUND
climb_x = 0.5 * (c1_right[0] + back_corner('c2r0', -1)[0])
back_lip_end_slope = (back_lip_end_z - back_lip_start_z - 4 * setting('ARCH', -1.5)) / (
    back_lip_end_x - past_c1_x
)
level_end_z = back_lip_end_z - back_lip_start_z - c1_slope * (back_lip_end_x - c0_c1_x)
climb_room = back_lip_end_x - climb_x
if back_lip_end_slope != c1_slope:
    climb_length = 2 * (climb_room - level_end_z / (back_lip_end_slope - c1_slope))
else:
    climb_length = 0.0
if not 0 < climb_length <= climb_room:
    # c1 and c6 are too far apart in height for that slope at c6: the climb then takes the whole way from c1, and
    # the slope at c6 is what that needs
    climb_length = climb_room
    back_lip_end_slope = c1_slope + 2 * level_end_z / climb_room


def smoothstep_integral(x, start, width):
    """The height at x of a climb whose slope rises smoothly from 0 to 1, over `width` from `start`."""
    u = (np.asarray(x, float) - start) / width
    v = np.clip(u, 0, 1)
    return width * np.where(u > 1, u - 0.5, v**3 - v**4 / 2)


def back_lip_z(x):
    """Height of the back lip; constant past its inner end."""
    x = np.minimum(np.asarray(x, float), back_lip_end_x)
    return (
        back_lip_start_z
        + c1_slope * smoothstep_integral(x, c0_c1_x - c0_c1_width / 2, c0_c1_width)
        + (back_lip_end_slope - c1_slope) * smoothstep_integral(x, climb_x, climb_length)
    )


shift_q_back = min(CAP_OUTLINES[i].bounds[3] for i in ('c0r0', 'c1r0'))


def on_back_edge(p):
    """Is this point on the back edge of the main well?"""
    x, y = p
    behind_curve = (
        y > number_row_back_y(np.clip(x, number_row_x0, number_row_x1)) - BACK_EDGE_REACH
        and number_row_x0 - 1 <= x <= number_row_x1 + 1
    )
    # a step wall runs between two parts of the back edge: without it, a corner in it could dip to the keys
    on_step_wall = any(
        LineString([wall['pa'], wall['pb']]).distance(Point(x, y)) < 0.05 for wall in step_walls
    )
    return bool(behind_curve or on_step_wall or (x < past_c1_x and y > shift_q_back - 0.5))


# back_lip_z becomes level behind the middle of c6r0, but that key's plate still rises. The lip would
# go level and then climb again. Instead it runs straight from there to the end of the edge.
def c6_back_edge_end():
    """x of the far end of the opening's edge that crosses back_lip_end_x behind c6r0."""
    boundary = np.asarray(straight_c6_main_opening.exterior.coords)
    # the edges that cross x = back_lip_end_x, with the y where they cross it
    crossings = [
        (a[1] + (b[1] - a[1]) * (back_lip_end_x - a[0]) / (b[0] - a[0]), a, b)
        for a, b in zip(boundary[:-1], boundary[1:])
        if min(a[0], b[0]) <= back_lip_end_x < max(a[0], b[0])
    ]
    behind = [crossing for crossing in crossings if crossing[0] > c6_back_y - 1]
    if not behind:
        sys.exit('C6R0 BACK LIP: c6r0 back edge not found on the opening')
    _, a, b = max(behind, key=lambda crossing: crossing[0])
    return float(max(a[0], b[0]))


c6_back_y = float(back_edge_point('c6r0', 0)[1])
c6_back_end_x = c6_back_edge_end()


def c6_back_slope(y):
    """Slope of that straight line."""
    z = plate_z(KEY['c6r0'], (c6_back_end_x, y)) + MIN_RIM_HIGHER
    return (z - back_lip_end_z) / (c6_back_end_x - back_lip_end_x)


def eased_back_lip_z(p):
    """back_lip_z, but with that line behind c6r0."""
    x = float(p[0])
    if back_lip_end_x - KNOT_ROUND < x <= c6_back_end_x:
        slope = c6_back_slope(p[1])
        t = x - back_lip_end_x
        u = t + KNOT_ROUND
        line = back_lip_end_z + (back_lip_end_slope * t if t < 0 else slope * t)
        if u < 2 * KNOT_ROUND:
            line += (slope - back_lip_end_slope) * (u * u / (4 * KNOT_ROUND) - max(t, 0.0))
        z = line
    else:
        z = float(back_lip_z(x))
    return z


# ---------------------------------------------------------------- the lip's height at a point
def local_y(key, p):
    """How far a point is behind a key's centre (negative: in front)."""
    return float(np.dot(np.asarray(p[:2]) - key['M'][:2, 3], unit(key['M'][:2, 1])))


def rim_of(key, p):
    i = key['id']
    if i in THUMB_IDS:
        rim = RIM_THUMBS
    elif i in FRONT_IDS and local_y(key, p) < 0:
        rim = RIM_FRONT
    elif i in NUMBER_ROW_IDS:
        rim = RIM_BACK
    else:
        rim = RIM_SIDES
    return rim


def beside_key(key, own_id, p):
    """The least height of the lip at a point where it belongs to one key and is beside another too."""
    same_column = key['id'][:2] == own_id[:2]
    return plate_z(key, p) + (MIN_RIM_COLUMN if same_column else MIN_RIM_HIGHER)


def lip_height(p, keys, main, isback=False):
    """Lip height at a point beside these keys, and the name of the rule that set it.

    Behind the number row, the back lip's curve. Elsewhere, the lowest of the keys' plates plus its
    rim. Either is raised if the side of a switch would show.
    """
    if main and (isback or on_back_edge(p)):
        line = eased_back_lip_z(p)
        # c6's inner end is where the shelf starts, so it stays
        floor = max(plate_z(key, p) for key in keys) + (MIN_RIM_HIGHER if p[0] > c6_back_end_x else MIN_RIM_BACK)
        z = max(line, floor)
        tag = 'back' if line >= floor else 'back+floor'
    else:
        rims = [plate_z(key, p) + rim_of(key, p) for key in keys]
        lowest = int(np.argmin(rims))
        own_id = keys[lowest]['id']
        others = [beside_key(key, own_id, p) for key in keys if key['id'] != own_id]
        if main:
            others += [
                beside_key(KEY[i], own_id, p)
                for i in MAIN_IDS
                if i != own_id and CAP_OUTLINES[i].distance(Point(p)) < 0.5
            ]
        z = max([rims[lowest]] + others)
        tag = 'min' if z == rims[lowest] else 'exposure'
    return float(z), tag


# ---------------------------------------------------------------- segments
def segment_heights(s, t):
    """Heights at the distances t along a segment. Past its ends, it goes on straight.

    The heights follow straight lines from knot to knot. Within knot_round of a knot, a parabola that
    touches both lines rounds the corner between them.
    """
    t = np.atleast_1d(np.asarray(t, float))
    knot_t, knot_z = s['knot_t'], s['knot_z']
    slope = np.diff(knot_z) / np.diff(knot_t)
    piece = np.clip(np.searchsorted(knot_t, t) - 1, 0, len(slope) - 1)
    z = knot_z[piece] + slope[piece] * (t - knot_t[piece])
    for m in range(1, len(knot_t) - 1):
        half = s['knot_round'][m]
        into_round = t - knot_t[m] + half
        near = (into_round > 0) & (into_round < 2 * half)
        rounding = into_round[near] ** 2 / (4 * half) - np.maximum(t[near] - knot_t[m], 0)
        z[near] += (slope[m] - slope[m - 1]) * rounding
    return z


def keys_beside(s, main):
    """The keys beside a segment, and the columns that it belongs to."""
    middle, line = (s['start'] + s['end']) / 2, LineString([s['start'], s['end']])
    if main:
        own = [
            c for c in column_openings if column_openings[c].exterior.distance(Point(middle)) < 0.02
        ]
        ids = [i for c in own for i in COLUMN_IDS[c]] or MAIN_IDS
    else:
        own = ['T']
        ids = sorted(THUMB_IDS)
    keys = [KEY[i] for i in ids if CAP_OUTLINES[i].distance(line) < BESIDE_DISTANCE]
    return keys or [nearest([KEY[i] for i in ids], middle)], own


def straight_segments(boundary, main):
    """Split a closed boundary into segments, without knots yet. A segment is a dict:

    index              number of the boundary point where it starts
    start, end         its ends
    direction, normal  unit vectors along it, and out of the opening
    length
    keys, own          the keys beside it; the columns it belongs to
    is_back            whether it runs along the back of the number row

    set_knots adds, for each knot: knot_t (distance from the start), knot_z (height), knot_round (half
    the length of its rounding) and knot_rules (what set the height).
    """
    lengths = np.linalg.norm(np.diff(boundary, axis=0), axis=1)
    segments = []
    for i in np.nonzero(lengths >= MIN_SEGMENT)[0]:
        a, b = boundary[i], boundary[i + 1]
        d = (b - a) / lengths[i]
        normal = np.array([d[1], -d[0]])
        s = dict(index=i, start=a, end=b, direction=d, normal=normal, length=lengths[i])
        s['keys'], s['own'] = keys_beside(s, main)
        s['is_back'] = main and any(
            key['id'] in NUMBER_ROW_IDS and s['normal'] @ unit(key['M'][:2, 1]) > 0.8
            for key in s['keys']
        )
        segments.append(s)
    return segments


def sharp_corner(s, following):
    """Where two segments would cross if extended, unless that is far away."""
    middle = (s['end'] + following['start']) / 2
    d, e = s['direction'], following['direction']
    cross = d[0] * e[1] - d[1] * e[0]
    if abs(cross) > 0.02:
        q = following['start'] - s['start']
        corner = s['start'] + d * ((q[0] * e[1] - q[1] * e[0]) / cross)
    else:
        corner = middle
    return corner if np.linalg.norm(corner - middle) <= 6 else middle


def corner_height(s, following, main, override):
    """(point, height, rule) of the corner between two segments."""
    p = sharp_corner(s, following)
    keys = {key['id']: key for key in (nearest(s['keys'], p), nearest(following['keys'], p))}
    z, tag = lip_height(p, list(keys.values()), main, s['is_back'] or following['is_back'])
    if override is not None:
        overridden = override(p, z)
        tag = tag if overridden == z else 'palm'
        z = overridden
    return p, z, tag


def set_knots(s, start, end, main):
    """Give a segment its knots: the corners at its ends, the borders between its keys and,
    along the back, one every BACK_KNOT_SPACING.
    """

    def along(p):
        return (p - s['start']) @ s['direction']

    t0, t1 = along(start[0]), along(end[0])
    knots = [(t0, start[1], start[2])]
    keys = sorted(s['keys'], key=lambda key: along(key['M'][:2, 3]))
    for k1, k2 in zip(keys[:-1], keys[1:]):
        t = 0.5 * (along(k1['M'][:2, 3]) + along(k2['M'][:2, 3]))
        if t0 + 2.5 < t < t1 - 2.5:
            knots.append((t, *lip_height(s['start'] + t * s['direction'], [k1, k2], main, s['is_back'])))
    if main and s['is_back']:
        for t in np.arange(t0 + BACK_KNOT_SPACING, t1 - BACK_KNOT_SPACING / 2, BACK_KNOT_SPACING):
            if min(abs(t - knot[0]) for knot in knots) > 0.5 * BACK_KNOT_SPACING:
                p = s['start'] + t * s['direction']
                knots.append((t, *lip_height(p, [nearest(s['keys'], p)], main, True)))
        knots.sort(key=lambda knot: knot[0])
    knots.append((t1, end[1], end[2]))
    t, z, tags = zip(*knots)  # the knots' distances, heights and rules, each as one list
    s['knot_t'], s['knot_z'], s['knot_rules'] = np.array(t), np.array(z), list(tags)
    gaps = np.diff(s['knot_t'])
    inner = [
        min(KNOT_ROUND, 0.4 * before, 0.4 * after) for before, after in zip(gaps[:-1], gaps[1:])
    ]
    s['knot_round'] = [0.0] + inner + [0.0]


# ---------------------------------------------------------------- rings
def corner_points(boundary, s, following):
    """Points on the rounded corner between two segments, and how far along it each is (0 to 1). None
    if the corner is sharp.
    """
    start, end = s['index'] + 1, following['index'] + 1
    if following['index'] > s['index']:
        arc = boundary[start:end]
    else:
        arc = np.r_[boundary[start:-1], boundary[:end]]
    result = None
    if len(arc) >= 2:
        points = []
        for p, q in zip(arc[:-1], arc[1:]):
            n = max(1, int(np.ceil(np.linalg.norm(q - p) / LIP_SAMPLING)))
            points.append(p + np.linspace(0, 1, n + 1)[:-1, None] * (q - p))
        points = np.vstack(points)
        steps = np.diff(np.vstack([points, arc[-1:]]), axis=0)
        travelled = np.r_[0, np.cumsum(np.linalg.norm(steps, axis=1))]
        result = points, travelled[:-1] / travelled[-1]
    return result


def smooth_c6_lip(points, heights, segments, corners):
    """Smooth the lip's height along column c6, in place.

    The lip has a slightly different slope at each key there, which would show as streaks in the surface
    beside it.
    """
    n = len(segments)
    inner = [j for j, s in enumerate(segments) if 6 in s['own'] and s['normal'][0] > 0.3]
    travelled = np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    reach, step = 4 * C6_LIP_SMOOTHING, 0.05
    for j in inner:
        if (j + 1) % n in inner:
            middle = travelled[np.argmin(np.linalg.norm(points - corners[j][0], axis=1))]
            near = np.abs(travelled - middle) <= reach
            u = np.arange(middle - 2 * reach, middle + 2 * reach + 1e-9, step)
            even = np.interp(u, travelled, heights)
            smooth = gaussian_filter1d(even, C6_LIP_SMOOTHING / step, truncate=4.0, mode='nearest')
            heights[near] = np.interp(travelled[near], u, smooth)


def build_ring(poly, main, change_corner=None):
    """Work out the lip of an opening.

    main    True: the main well; False: the thumbs
    change_corner   a function (point, height) that changes the height of a corner
    Returns the points, their heights, the segment index of each (-1 on a rounded corner), the
    segments, and the corners as (point, height, rule).
    """
    boundary = np.asarray(orient(poly, 1.0).exterior.coords)
    segments = straight_segments(boundary, main)
    followers = segments[1:] + segments[:1]
    corners = [corner_height(s, f, main, change_corner) for s, f in zip(segments, followers)]
    for j, s in enumerate(segments):
        set_knots(s, corners[j - 1], corners[j], main)

    points, heights, owners = [], [], []
    for j, (s, following) in enumerate(zip(segments, followers)):
        t = np.linspace(0, s['length'], int(np.ceil(s['length'] / LIP_SAMPLING)) + 1)[:-1]
        points.append(s['start'] + t[:, None] * s['direction'])
        heights.append(segment_heights(s, t))
        owners.append(np.full(len(t), j))
        corner = corner_points(boundary, s, following)
        if corner:
            p, share = corner
            blend = share * share * (3 - 2 * share)
            before = segment_heights(s, (p - s['start']) @ s['direction'])
            after = segment_heights(following, (p - following['start']) @ following['direction'])
            points.append(p)
            heights.append((1 - blend) * before + blend * after)
            owners.append(np.full(len(p), -1))
    points, heights, owners = np.vstack(points), np.concatenate(heights), np.concatenate(owners)
    if main:
        smooth_c6_lip(points, heights, segments, corners)
    return points, heights, owners, segments, corners


def segment_margins(s, main):
    """How far a segment's lip is above the plates beside it, and below the top of their caps."""
    above_plate, below_cap = np.inf, np.inf
    all_back = s['knot_rules'][0].startswith('back') and s['knot_rules'][-1].startswith('back')
    t = np.arange(0, s['length'] + 1e-9, 1.0)
    for along, z in zip(t, segment_heights(s, t)):
        p = s['start'] + along * s['direction']
        plate = plate_z(nearest(s['keys'], p), p)
        plates, limit = [plate], plate + CAP_TOP
        if main:
            plates += [
                plate_z(KEY[i], p) for i in MAIN_IDS if CAP_OUTLINES[i].distance(Point(p)) < 0.5
            ]
            if s['is_back'] or on_back_edge(p):
                limit = max(limit, float(back_lip_z(p[0])) + 0.01)
            if all_back:
                limit = max(limit, z + 0.01)
        above_plate, below_cap = min(above_plate, z - max(plates)), min(below_cap, limit - z)
    return above_plate, below_cap


def check_segments(segments, main):
    """Print the segments that go below a plate or above a cap (but for the back lip)."""
    for j, s in enumerate(segments):
        above_plate, below_cap = segment_margins(s, main)
        if above_plate < 0 or below_cap < 0:
            ids = [key['id'] for key in s['keys']]
            print(
                '  SEGMENT CHECK FAIL seg %d own %s keys %s L %.1f: min lip-above-plate %.2f,'
                ' cap-top margin %.2f' % (j, s['own'], ids, s['length'], above_plate, below_cap)
            )


main_corners = build_ring(main_opening, True)[4]
check_segments(build_ring(thumb_opening, False)[3], False)


# ---------------------------------------------------------------- the shelf
def build_hull_ring(**options):
    """The main well's lip, with a straight edge per key along c6 instead of the curve of stage 03."""
    curved = column_openings[6]
    column_openings[6] = straight_c6_opening
    try:
        hull_ring = build_ring(straight_c6_main_opening, True, **options)
    finally:
        column_openings[6] = curved
    return hull_ring


def is_on_c6_inner_lip(p):
    beside = nearest([KEY[i] for i in MAIN_IDS], p)['id'] in C6_IDS
    key = nearest([KEY[i] for i in C6_IDS], p)
    on_inner_side = (p - key['M'][:2, 3]) @ unit(key['M'][:2, 0]) > 0
    return p[1] > KEY['c6r2']['M'][1, 3] - 12 and beside and on_inner_side


hull_points, hull_heights, *_ = build_hull_ring()
c6_lip_points = [
    (p, z) for p, z in zip(hull_points[::5], hull_heights[::5]) if is_on_c6_inner_lip(p)
]
shelf_level_y = max(p[1] for p, _ in c6_lip_points)
SHELF_LEVEL_ROUND = setting('SHRY', 4.0)


def levelling_y(y):
    """y, but smoothly held at shelf_level_y behind that."""
    y = np.asarray(y, float)
    rounded = y - (y - shelf_level_y + SHELF_LEVEL_ROUND) ** 2 / (4 * SHELF_LEVEL_ROUND)
    return np.where(
        y <= shelf_level_y - SHELF_LEVEL_ROUND,
        y,
        np.where(y >= shelf_level_y + SHELF_LEVEL_ROUND, shelf_level_y, rounded),
    )


def shelf_level():
    """The shelf's height at x = y = 0. The shelf is as low as c6's side lip allows; beside the front half of c6r2,
    the lip is on its way to the front lip's height.
    """
    proud = setting('SHELFPROUD', 0.0)
    return max(
        z - proud - SHELF_SLOPE_X * p[0] - SHELF_SLOPE_Y * float(levelling_y(p[1]))
        for p, z in c6_lip_points
        if local_y(KEY['c6r2'], p) > 0
    )


# slopes: 0.9 degrees down to the inner side, 16.9 degrees down to the front
SHELF_SLOPE_X = setting('SHELFGX', -0.0159821373)
SHELF_SLOPE_Y = setting('SHELFGY', 0.303683465)
SHELF_PLANE = np.array([shelf_level(), SHELF_SLOPE_X, SHELF_SLOPE_Y])


def shelf(x, y):
    return SHELF_PLANE[0] + SHELF_PLANE[1] * np.asarray(x, float) + SHELF_PLANE[2] * levelling_y(y)


# ---------------------------------------------------------------- the palm's peak
# on the edge of the opening, in front of PEAK_KEY
PEAK_KEY = SETTINGS.get('PKKEY', 'T3')
peak_x = float(KEY[PEAK_KEY]['M'][0, 3])
peak_line = LineString([(peak_x, -1e3), (peak_x, 1e3)]).intersection(thumb_opening.exterior)
peak_y = float(min(point.y for point in getattr(peak_line, 'geoms', [peak_line])))
