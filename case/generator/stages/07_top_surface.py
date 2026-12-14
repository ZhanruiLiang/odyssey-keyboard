"""Stage 07: the top surface of the case and palm rest, as a height at every point.

Think of a thin flexible sheet laid over the case: some parts of it are held at a given height (the
edges of the openings, the outline, the shelf, the palm rest), and the rest takes the smoothest
shape in between. Finding that shape is called the "solve" here. A few small areas that need an
exact shape are then set into the sheet, and the edges are rounded. Last, where a board below would
come closer than SKIN_MIN to it, the top is raised.

Takes:    the outline, the heights along it and the radii of the rounds (04); the openings; the rim
          (06); the height rules shelf, palm_height and plate_z; the lip segments; the boards' parts
          (all_part_samples, 03).
Provides: top_spline                         the top before its edges are rounded: top_spline.ev(y, x)
          fine_x, fine_y, FINE_STEP          the fine grid: its axes and spacing
          EDGE_STEP                          spacing of the mesh points along the case's edges
          fine_grid_x, fine_grid_y, fine_xy  its x and y as meshes; its points
          top_z, in_outline_fine, outline_dist
                                             on that grid: finished top height; inside the outline?;
                                             distance to it
          top_lift                           how far the top is raised over the boards, at any plan point
                                             (None: nowhere)
          rim_z                              the rim heights, with the c6 rim evened out
          outline_x0, _y0, _x1, _y1          the outline's bounds
          HAS_DISPLAY                        whether there is a display
          window_centre                      x and y of the middle of the display window
          window_wall_x                      x of the inner side wall beside it
          WINDOW_HALF_L, WINDOW_HALF_W       half the window's length and width
          WINDOW_CHAMFER, WINDOW_TO_EDGE     its chamfer; its distance from where the wall's top edge starts to round
          rim_lip_share                      how much of the round fits on the lip at each rim point
          The slope beside the B key, shared with stages 08 and 09:
          b_slope_deck, b_slope_top          the slope's surface; the top with the slope in it
          in_b_slope, beside_b_slope         is a point on the slope / beside it?
          rim_at_b_slope, rim_round_share    rim points beside it; how much of its round a lip keeps
          slope_edge_offset                  distance from the slope's edge
          b_plate_z, u2_plate_z, plate_corners, u2_back_corner, LANDING_ROUND
                                             the plates it joins
          corner_x, corner_y, CORNER_R, corner_weight, corner_low_side, corner_guide, fair_corner
                                             the corner of B, c5r2 and c6r2
          c6_lip_ease                        what is added to the top beside c6's lip
          smootherstep, soft_max, grid_points
                                             helpers
"""

from edgeband import roll
from scipy.interpolate import CubicHermiteSpline, make_lsq_spline
from scipy.ndimage import distance_transform_edt, maximum_filter, minimum_filter1d
from shapely.ops import substring

# ---------------------------------------------------------------- small helpers
def runs_of(mask):
    """The indices of each run of True values."""
    index = np.nonzero(mask)[0]
    # a run ends where the indices jump by more than 1
    return np.split(index, np.nonzero(np.diff(index) > 1)[0] + 1)


def smootherstep(t):
    """A very smooth curve from 0 to 1 for t from 0 to 1: at both ends, no slope and no bend."""
    t = np.clip(t, 0, 1)
    return t**3 * (t * (6 * t - 15) + 10)


def soft_max(a, b, width):
    """The larger of a and b, blended where they differ by less than width."""
    return -soft_min(-a, -b, width)


def row_dot(a, b):
    return np.einsum('ij,ij->i', a, b)


def unit_rows(v):
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def right_of(tangents):
    """The direction to the right of each tangent, seen from above."""
    return np.c_[tangents[:, 1], -tangents[:, 0]]


def arc_lengths(points):
    """Length along a polyline up to each of its points."""
    return np.r_[0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]


def key_point(key_id, local_x, local_y):
    """World position of a point on a key's plate, given in the key's own axes."""
    return key_to_world(KEY[key_id], np.array([[local_x, local_y, 0.0]]))[0]


# ---------------------------------------------------------------- the rim along c6's inner side
# The rim's height follows the keys one by one there, which would leave a dent beside c6r2. From
# c6r2's front corner to the middle of c6r1, one even curve replaces it.
c6r2_front_inner = key_point('c6r2', 9.0, -9.0)


def even_out_c6_rim(ring_z):
    """The rim's heights with that curve."""
    corner_x = c6r2_front_inner[0]
    y_start = c6r2_front_inner[1] + setting('C6R0', -0.3)
    y_end = key_point('c6r1', 9.0, 0.0)[1]
    beside_c6 = (rim_points[:, 0] > corner_x - 3) & (rim_points[:, 0] < corner_x + 8)
    rim = np.where(beside_c6 & (rim_points[:, 1] > y_start - 2) & (rim_points[:, 1] < y_end + 2))[0]
    rim = rim[np.argsort(rim_points[rim, 1])]

    def rim_z(y):
        return np.interp(y, rim_points[rim, 1], ring_z[rim])

    start_slope = 0.98 * (rim_z(y_end) - rim_z(y_start)) / (y_end - y_start)
    end_slope = (rim_z(y_end + 1) - rim_z(y_end - 1)) / 2
    curve = CubicHermiteSpline(
        [y_start, y_end], rim_z(np.array([y_start, y_end])), [start_slope, end_slope]
    )
    moved = rim[(rim_points[rim, 1] > y_start) & (rim_points[rim, 1] < y_end)]
    new_z = np.array(ring_z, float)
    new_z[moved] = curve(rim_points[moved, 1])
    return new_z


rim_z = even_out_c6_rim(rim_z)

# ---------------------------------------------------------------- the solve grid
# The top is solved on a coarse grid, with a spacing of COARSE_STEP. A grid point (a "node") is held at a
# height, or free, or free but pulled toward a height.
COARSE_STEP = setting('GRID', 0.75)
outline_x0, outline_y0, outline_x1, outline_y1 = case_outline.bounds
grid_x = np.arange(outline_x0 - 4, outline_x1 + 4, COARSE_STEP)
grid_y = np.arange(outline_y0 - 4, outline_y1 + 4, COARSE_STEP)
nodes = np.stack(np.meshgrid(grid_x, grid_y), -1).reshape(-1, 2)
node_points = shapely.points(nodes[:, 0], nodes[:, 1])
in_outline = shapely.contains_xy(case_outline, nodes[:, 0], nodes[:, 1])
in_opening = shapely.contains_xy(joined_opening, nodes[:, 0], nodes[:, 1])
on_top = in_outline & ~in_opening

# ---------------------------------------------------------------- the flat shelf behind the thumbs
# The shelf is held on its plane, except near the edges around it. Its outer corners are rounded, as
# a sharp corner of a held area makes a small bump in the surface beside it.
BEVEL_WIDTH = setting('SHBAND', 12)  # distance from c6's lip to the shelf
SHELF_CORNER_ROUND = setting('SHR', 3.0)
shelf_front_y = thumb_opening.bounds[3] + 3


def shelf_hold_region():
    behind_thumbs = shapely.box(c6_back_corner_x, shelf_front_y, 1e3, 1e3)
    region = case_outline.buffer(-2).intersection(behind_thumbs)
    region = region.difference(main_opening.buffer(BEVEL_WIDTH, quad_segs=32))
    shrunk = region.buffer(-SHELF_CORNER_ROUND, quad_segs=32)
    return shrunk.buffer(SHELF_CORNER_ROUND, quad_segs=32)


shelf_region = shelf_hold_region()
on_shelf = on_top & shapely.contains_xy(shelf_region, nodes[:, 0], nodes[:, 1])

# ---------------------------------------------------------------- the bevel between c6 and the shelf
# From c6's inner lip the top climbs in a straight slope, the bevel, and then rounds over onto the
# shelf: z = lip + (shelf - lip) * bevel_profile(distance / width)
BEVEL_ROUND_SHARE = setting('BEVROUND', 0.5)  # share of the width that the round takes up


def bevel_profile(s, round_share):
    """How much of the climb is done at s (0 at the lip, 1 at the shelf).

    A straight slope, then a round that starts and ends so gently that no line shows.
    """
    slope = 1.0 / (1.0 - round_share / 2)
    s = np.clip(s, 0, 1)
    t = np.clip((s - (1 - round_share)) / round_share, 0, 1)
    straight = slope * s
    rounded = slope * (1 - round_share) + slope * round_share * (
        t - (t - np.sin(np.pi * t) / np.pi) / 2
    )
    return np.where(s <= 1 - round_share, straight, rounded)


def find_c6_lip():
    """c6's inner lip: its segments, and the part of the opening's edge that they cover."""
    segments = [s for s in main_segments if 6 in s['own'] and s['normal'][0] > 0.3]
    well_edge = orient(main_opening, 1.0).exterior
    start = well_edge.project(Point(segments[0]['start']))
    end = well_edge.project(Point(segments[-1]['end']))
    if not start < end:
        sys.exit('c6 lip run wraps the ring start')
    return segments, substring(well_edge, start, end)


c6_segments, c6_lip = find_c6_lip()

# That round alone is so short that it would look like a crease. So it is made longer at both ends,
# by at most BVEXT. It keeps clear of the display window, which needs a flat surface around it, and
# gets its normal length again at the ends of the lip.
MAX_EXTENSION = setting('BVEXT', 6.0)
WINDOW_CLEARANCE = setting('BVWIN', 3.8)
EXTENSION_TAPER = setting('BVTAPER', 10.0)


# ---------------------------------------------------------------- where the display window goes
# Stage 16 makes the window. It lies along the inner side wall, where that is straight.
HAS_DISPLAY = setting('OLED', 1.0) > 0.5


def display_setting(name, default):
    """A setting of the display. Without a display it has no effect: the top is that of the default."""
    return setting(name, default) if HAS_DISPLAY else default


GLASS_CLEARANCE = display_setting('OLED_WC', 0.2)  # clearance around the glass
WINDOW_CHAMFER = display_setting('OLED_CH', 0.4)  # 45 degree chamfer on the window's top edge
# from the window to where the wall's top edge starts to round. The setting is from the wall's outer face:
# rounded to a micrometre, so that the sum does not differ in the last digit.
WINDOW_TO_EDGE = round(display_setting('OLED_WM', 12.6) - OUTER_ROUND, 6)
WINDOW_HALF_L = 30.0 / 2 + GLASS_CLEARANCE  # the glass is 30.0 x 11.56
WINDOW_HALF_W = 11.56 / 2 + GLASS_CLEARANCE
window_half_y = WINDOW_HALF_L / np.hypot(1, SHELF_PLANE[2])  # half its length, seen from above
WALL_BEND = 0.05  # where the wall bends in by less than this, it counts as straight


def inner_wall_x(y):
    """x of the inner side wall at y."""
    across = LineString([(0, y), (300, y)]).intersection(case_outline.exterior)
    return float(max(p.x for p in getattr(across, 'geoms', [across])))


def wall_beside_window():
    """x of the wall beside the window, and the least and greatest y that the window's middle may have.

    If the straight part of the wall is too short, the window goes as far back as it can, and its
    distance is measured from where the wall is nearest.
    """
    shelf_back_y = shelf_level_y - SHELF_LEVEL_ROUND - 3  # flat for 3 mm behind the window too
    y = np.arange(shelf_front_y, shelf_back_y, 0.25)
    x = np.array([inner_wall_x(v) for v in y])
    straight = y[x > x.max() - WALL_BEND]
    last = straight[-1] - window_half_y
    first = min(straight[0] + window_half_y, last)
    nearest = x[np.abs(y - last) <= window_half_y].min()
    return float(min(x.max(), nearest + WALL_BEND)), first, last


window_wall_x, window_first_y, window_last_y = wall_beside_window()


def display_window_edge_x():
    """x of the display window's edge on the key side."""
    return window_wall_x - OUTER_ROUND - WINDOW_TO_EDGE - 2 * WINDOW_HALF_W - WINDOW_CHAMFER


# ---------------------------------------------------------------- the length of the bevel's round
def bevel_extension():
    """How much longer the round is along c6's lip: positions on the lip, and the extra length
    there.
    """
    along = np.linspace(0, c6_lip.length, int(c6_lip.length / 0.5) + 1)
    points = shapely.get_coordinates(shapely.line_interpolate_point(c6_lip, along))
    tangents = np.gradient(points, axis=0)
    tangents /= np.linalg.norm(tangents, axis=1, keepdims=True)
    normals = right_of(tangents)
    window_x = display_window_edge_x()
    bevel_top_x = points[:, 0] + BEVEL_WIDTH * normals[:, 0]
    room = (window_x - WINDOW_CLEARANCE - bevel_top_x) / np.maximum(normals[:, 0], 0.3)
    extension = np.clip(room, 0, MAX_EXTENSION)
    extension = minimum_filter1d(extension, 33, mode='nearest')
    extension = gaussian_filter1d(extension, 8.0, mode='nearest')
    from_end = np.minimum(along, c6_lip.length - along)
    extension *= smoothstep(np.clip(from_end / EXTENSION_TAPER, 0, 1))
    return along, extension


extension_at, extension_mm = bevel_extension()
node_lip_pos = shapely.line_locate_point(c6_lip, node_points)  # position on the lip that is nearest to each node
node_lip_dist = shapely.distance(c6_lip, node_points)
node_extension = np.interp(node_lip_pos, extension_at, extension_mm)
on_bevel = (
    on_top
    & (node_lip_dist < BEVEL_WIDTH + node_extension)
    & (node_lip_pos > 1e-6)
    & (node_lip_pos < c6_lip.length - 1e-6)
    # no other lip is nearer
    & (node_lip_dist <= shapely.distance(main_opening, node_points) + 1e-6)
    & (shapely.distance(case_outline.exterior, node_points) > 2)
)
on_shelf &= ~on_bevel

# for each node on the bevel:
bevel_xy = nodes[on_bevel]
bevel_foot = shapely.get_coordinates(shapely.line_interpolate_point(c6_lip, node_lip_pos[on_bevel]))
bevel_dist = np.linalg.norm(bevel_xy - bevel_foot, axis=1)
bevel_width = BEVEL_WIDTH + node_extension[on_bevel]
bevel_round_share = (BEVEL_WIDTH * BEVEL_ROUND_SHARE + 2 * node_extension[on_bevel]) / bevel_width
bevel_shelf_z = shelf(bevel_xy[:, 0], bevel_xy[:, 1])

# The lip is a chain of straight pieces, one per key. Simply measuring each node from its nearest
# point on the lip would carry the corners between the pieces across the bevel as creases. So the
# bevel's height is worked out in two ways, and one blends into the other:
#   close to the lip, a weighted mean: every point on the lip is extended as a straight line, and
#   each node averages the heights that the lines near it give
#   farther out, the height measured from one smooth curve along the lip
TANGENT_BLEND = setting('BVSIG', 1.0)
CURVE_KNOT_SPACING = setting('BVKNOT', 20.0)
LIP_TO_SMOOTH = setting('BVBLEND', 2.5)


def lip_samples():
    """Points along the lip, continued straight past both ends.

    Returns (points, heights, tangents, slopes along the lip), with the two continuations last, and
    the order that sorts all of them from front to back.
    """
    ring_points = shapely.points(rim_points[:, 0], rim_points[:, 1])
    on_lip = np.nonzero(shapely.distance(c6_lip, ring_points) < 1e-3)[0]
    lip_points = shapely.points(rim_points[on_lip, 0], rim_points[on_lip, 1])
    on_lip = on_lip[np.argsort(shapely.line_locate_point(c6_lip, lip_points))]
    points, heights = rim_points[on_lip], rim_z[on_lip]
    along = arc_lengths(points)
    tangents = unit_rows(np.gradient(points, along, axis=0))
    groups = [(points, heights, tangents, np.gradient(heights, along))]
    count = int(1.5 * TANGENT_BLEND * BEVEL_WIDTH / rim_step) + 1
    for segment, direction in ((c6_segments[0], -1), (c6_segments[-1], 1)):
        a, b = np.asarray(segment['start'], float), np.asarray(segment['end'], float)
        tangent = (b - a) / np.linalg.norm(b - a)
        z_a, z_b = rim_z[rim_tree.query(a)[1]], rim_z[rim_tree.query(b)[1]]
        climb = (z_b - z_a) / np.linalg.norm(b - a)
        start, start_z = (a, z_a) if direction < 0 else (b, z_b)
        t = np.arange(1, count + 1) * rim_step * direction
        groups.append(
            (
                start + t[:, None] * tangent,
                start_z + climb * t,
                np.tile(tangent, (count, 1)),
                np.full(count, climb),
            )
        )
    samples = [np.concatenate(column) for column in zip(*groups)]
    first_front = len(points)
    first_back = first_front + count
    front_to_back = np.r_[
        np.arange(first_front, first_back)[::-1],
        np.arange(first_front),
        np.arange(first_back, first_back + count),
    ]
    return samples, front_to_back


def lip_sweep(samples):
    """Bevel heights as the weighted mean of the tangent sweeps."""
    points, heights, tangents, climbs = samples
    # the edge runs counter-clockwise, so the outside is on its right
    outward = right_of(tangents)
    offsets = bevel_xy[:, None, :] - points[None]
    # the mean is widest in the middle of the bevel and narrows to nothing at the lip and the shelf
    reach = np.maximum(TANGENT_BLEND * bevel_dist * (1 - bevel_dist / bevel_width), 1e-6)
    # weight of every lip sample (column) for every bevel node (row): a bell curve over the distance
    # by which the sample is farther away than the nearest one; each row adds up to 1
    exponent = -((offsets**2).sum(2) - bevel_dist[:, None] ** 2) / (2 * reach[:, None] ** 2)
    weights = np.exp(exponent - exponent.max(1, keepdims=True))
    weights /= weights.sum(1, keepdims=True)
    node, sample = np.nonzero(weights > 1e-9)
    weight = weights[node, sample]
    out = row_dot(offsets[node, sample], outward[sample])
    along = row_dot(offsets[node, sample], tangents[sample])
    lip_z = heights[sample] + climbs[sample] * along
    top_xy = bevel_xy[node] + (bevel_width[node] - out)[:, None] * outward[sample]
    share = bevel_profile(out / bevel_width[node], bevel_round_share[node])
    z = lip_z + (shelf(top_xy[:, 0], top_xy[:, 1]) - lip_z) * share
    count = len(bevel_xy)
    # bincount adds up, for every node, the weighted values of its samples
    return np.bincount(node, weight * z, count)


def fit_lip_curve(points, heights):
    """A smooth cubic through the lip (x, y, z over its length), and that length."""
    along = arc_lengths(points)
    distinct = np.r_[True, np.diff(along) > 1e-6]
    points, heights, along = points[distinct], heights[distinct], along[distinct]
    spans = max(int(round(along[-1] / CURVE_KNOT_SPACING)), 1)
    inner_knots = np.linspace(along[0], along[-1], spans + 1)[1:-1]
    knots = np.r_[[along[0]] * 4, inner_knots, [along[-1]] * 4]
    curve = make_lsq_spline(along, np.c_[points, heights], knots, k=3)
    return curve, along[-1]


def foot_on_curve(curve, length):
    """For each node on the bevel, the position on the curve nearest to it."""
    slope = curve.derivative()
    dense = np.linspace(0.0, length, int(length / 0.05) + 1)
    dense_xy = curve(dense)[:, :2]
    tangents = unit_rows(slope(dense)[:, :2])
    nearest_sample = cKDTree(dense_xy).query(bevel_xy)[1]
    s = dense[nearest_sample] + row_dot(
        bevel_xy - dense_xy[nearest_sample], tangents[nearest_sample]
    )
    for _ in range(3):  # Newton's method
        c, c_slope = curve(s), slope(s)
        step = row_dot(bevel_xy - c[:, :2], c_slope[:, :2]) / (c_slope[:, :2] ** 2).sum(1)
        s = np.clip(s + step, 0.0, length)
    return s


def smooth_sweep(curve, length):
    """Bevel heights swept from the smooth lip curve.

    The shelf's height is taken right at the node, so that the bevel ends with the shelf's own
    slope.
    """
    s = foot_on_curve(curve, length)
    c = curve(s)
    normals = right_of(unit_rows(curve.derivative()(s)[:, :2]))
    out = row_dot(bevel_xy - c[:, :2], normals)
    share = bevel_profile(out / bevel_width, bevel_round_share)
    return c[:, 2] + (bevel_shelf_z - c[:, 2]) * share


def bevel_heights():
    """Heights of the bevel beside c6's inner lip.

    At the lip they follow the lip exactly. Farther off they follow a smooth curve fitted to it, so
    that the lip's small corners do not show on the whole bevel.
    """
    samples, front_to_back = lip_samples()
    lip_z = lip_sweep(samples)
    smooth_z = smooth_sweep(*fit_lip_curve(samples[0][front_to_back], samples[1][front_to_back]))
    smooth_share = smoothstep(np.clip(bevel_dist / LIP_TO_SMOOTH, 0, 1))
    return lip_z + smooth_share * (smooth_z - lip_z)


bevel_z = bevel_heights()

# ---------------------------------------------------------------- the palm rest
# The palm rest is held at palm_height, in front of CREST_Y. Bands beside the openings and the
# outline are left free, so that the surface can blend into those edges. As with the shelf, the
# corners of the held area are rounded.
WELL_BAND = setting('PBAND', 4)
THUMB_BAND = setting('PBANDT', 3)
OUTLINE_BAND = setting('PEDGE', 4)
PALM_CORNER_ROUND = setting('PZR', 6.0)
# In the band beside the main well, the top climbs from the lip and turns over onto the palm. A
# higher climb would turn more sharply, so the band is wider there. That keeps the turn equally
# round everywhere.
CREST_RADIUS = setting('PCREST', 1.8)
MAX_WELL_BAND = setting('PCRMAX', 12.0)
# Climb and width are smoothed along the lip, so that the turn doesn't wobble from column to column.
CREST_SMOOTHING = setting('PCSIG', 9.0)


def palm_lip_runs():
    """Runs of consecutive ring points of the main well that face the palm."""
    facing = on_main_edge & (rim_points[:, 1] < FACING_Y)
    runs = runs_of(facing)
    # the rim is a closed loop: a run over its last point goes on at the first one
    wraps = len(runs) > 1 and runs[0][0] == 0 and runs[-1][-1] == len(rim_points) - 1
    if wraps:
        runs = [np.r_[runs[-1], runs[0]]] + runs[1:-1]
    return runs


def smooth_along(points):
    """A function that smooths values along these points, but not the first and last one."""
    steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
    sigma = CREST_SMOOTHING / max(np.mean(steps), 1e-6)
    t = np.r_[0, np.cumsum(steps)] / max(steps.sum(), 1e-6)

    def smooth(values):
        trend = np.outer(1 - t, values[0]) + np.outer(t, values[-1])
        trend = trend.reshape(values.shape)
        return trend + gaussian_filter1d(values - trend, sigma, axis=0, mode='constant')

    return smooth


def crest_band_width(run):
    """The free band's width at each point of a lip run."""
    points = rim_points[run]
    smooth = smooth_along(points)
    smooth_xy, smooth_z = smooth(points), smooth(rim_z[run])
    tangents = np.gradient(smooth_xy, axis=0)
    outward = right_of(tangents) / np.linalg.norm(tangents, axis=1)[:, None]
    outward[shapely.contains_xy(joined_opening, *(points + 0.3 * outward).T)] *= -1
    climb = np.maximum(palm_height(*(smooth_xy + WELL_BAND * outward).T) - smooth_z, 0)
    return smooth(np.clip(np.sqrt(6 * CREST_RADIUS * climb), WELL_BAND, MAX_WELL_BAND))


def palm_free_band():
    """The free band beside the main well."""
    discs = [main_opening.buffer(WELL_BAND)]
    for run in palm_lip_runs():
        width = crest_band_width(run)
        every_other = np.r_[np.arange(0, len(run), 2), len(run) - 1]
        discs += [
            Point(p).buffer(w, quad_segs=32)
            for p, w in zip(rim_points[run][every_other], width[every_other])
        ]
    return unary_union(discs)


def palm_hold_region(well_band):
    """The area, in plan, where the top is held to the palm rest's shape."""
    in_front_of_crest = shapely.box(-1e3, -1e3, 1e3, CREST_Y)
    inside_outline = case_outline.buffer(-OUTLINE_BAND)
    thumb_band = thumb_opening.buffer(THUMB_BAND)
    region = inside_outline.intersection(in_front_of_crest)
    region = region.difference(well_band).difference(thumb_band)
    region = region.buffer(-PALM_CORNER_ROUND, quad_segs=32)
    region = region.buffer(PALM_CORNER_ROUND, quad_segs=32)
    # The inner front of the palm (stage 06's fill) is smooth already, so it is held right up to the
    # outline. Left free, it would bulge and sag there.
    return region.union(fill_region.intersection(inside_outline).difference(thumb_band))


palm_well_band = palm_free_band()
palm_region = palm_hold_region(palm_well_band)
on_palm = (
    on_top & shapely.contains_xy(palm_region, nodes[:, 0], nodes[:, 1]) & ~on_shelf & ~on_bevel
)

# ---------------------------------------------------------------- held heights
# Nodes in an opening are held at the nearest lip's height. Nodes outside the outline are held at
# the outline's height, interpolated: taking the nearest sample would make the edge ripple.
outline_length = case_outline.exterior.length
outline_pos = np.r_[
    np.arange(len(outline_points)) * outline_length / len(outline_points), outline_length
]
node_outline_pos = shapely.line_locate_point(case_outline.exterior, node_points)
held = ~in_outline | in_opening | on_shelf | on_bevel | on_palm
held_z = np.where(
    in_opening,
    rim_z[rim_tree.query(nodes)[1]],
    np.interp(node_outline_pos, outline_pos, np.r_[outline_z, outline_z[0]]),
)
held_z[on_shelf] = shelf(nodes[on_shelf, 0], nodes[on_shelf, 1])
held_z[on_bevel] = bevel_z
held_z[on_palm] = palm_height(nodes[on_palm, 0], nodes[on_palm, 1])
if PINKY_BRIDGE is not None:  # the bridge's top is held at its height (stage 06), as its lips are
    on_bridge_top = on_top & shapely.contains_xy(PINKY_BRIDGE, nodes[:, 0], nodes[:, 1])
    held |= on_bridge_top
    held_z[on_bridge_top] = pinky_bridge_z(*nodes[on_bridge_top].T)

# ---------------------------------------------------------------- soft edges of the held regions
# The edge of a held area follows the grid, so a slanted edge is really a staircase, and each stair
# would make a bump in the free surface beside it. So nodes near such an edge are only pulled toward
# their height: not at all at the edge, and fully a little way in.
FULL_PULL = setting('PLAM', 40.0)
PALM_RAMP = setting('PRAMP', 3.0)  # at the palm's edges, the pull reaches its full strength over this width
pull = np.zeros(len(nodes))
pull_z = np.zeros(len(nodes))


def release(which, weight):
    """Let held nodes go, and pull them toward their height with this strength instead."""
    pull[which] = weight
    pull_z[which] = held_z[which]
    held[which] = False


def soften_palm_edge():
    """The palm's edges toward the well, the thumbs and the outline."""
    from_well = shapely.distance(palm_well_band, node_points)
    from_thumbs = shapely.distance(thumb_opening, node_points) - THUMB_BAND
    from_outline = np.full(len(nodes), 9e9)
    from_outline[on_palm] = (
        shapely.distance(case_outline.exterior, node_points[on_palm]) - OUTLINE_BAND
    )
    ramp = np.minimum(np.minimum(from_well, from_thumbs) / PALM_RAMP, from_outline / PALM_RAMP)
    released = on_palm & (nodes[:, 1] < CREST_Y) & (ramp < 1)
    u = np.where(released, np.clip(ramp, 0, 1), 0)
    release(released, (FULL_PULL * u * u * (3 - 2 * u))[released])


# At the shelf's front edge the pull must grow even more slowly. The surface follows even a weak
# pull at once, which would show as a line across the slope down to the thumbs. It also fades out
# toward the inner side.
SHELF_RAMP = setting('SRAMP', 12.0)
SHELF_RAMP_POWER = setting('SRPOW', 4.0)


def distance_share(geometry, points, width, if_empty):
    """Distance to a shape, as a multiple of width."""
    if geometry.is_empty:
        share = np.full(len(points), if_empty)
    else:
        share = shapely.distance(geometry, points) / width
    return share


def soften_shelf_edge():
    """The shelf's front edge, toward the upper thumb keys."""
    edge = shelf_region.boundary.difference(case_outline.buffer(-2).exterior.buffer(0.1))
    front_edge = edge.intersection(shapely.box(-1e3, -1e3, 1e3, thumb_opening.bounds[3] + 3.05))
    side_edge = edge.difference(front_edge.buffer(0.01))
    ramp = distance_share(front_edge, node_points, SHELF_RAMP, 9.0)
    released = on_shelf & (ramp < 1)
    u = np.clip(ramp, 0, 1)[released]
    v = np.clip(distance_share(side_edge, node_points[released], PALM_RAMP, 1.0), 0, 1)
    release(released, FULL_PULL * smoothstep(u) ** SHELF_RAMP_POWER * v * v * (3 - 2 * v))


BEVEL_END_RAMP = setting('BVEND', 3.5)
BEVEL_END_POWER = setting('BVENDPOW', 2.0)


def soften_bevel_ends():
    """The two ends of the bevel, where the round would otherwise end in a small bump."""
    from_end = np.minimum(node_lip_pos, c6_lip.length - node_lip_pos)
    ramp = np.clip(from_end / BEVEL_END_RAMP, 0, 1)
    released = on_bevel & (ramp < 1)
    release(released, FULL_PULL * smoothstep(ramp[released]) ** BEVEL_END_POWER)


soften_palm_edge()
soften_shelf_edge()
soften_bevel_ends()


# ---------------------------------------------------------------- the solve
def bending_matrix():
    """The equations for the least bending."""
    ny, nx = len(grid_y), len(grid_x)
    index = np.arange(nx * ny).reshape(ny, nx)
    rows, cols, vals = [], [], []
    for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
        here = index[max(0, -dy) : ny - max(0, dy), max(0, -dx) : nx - max(0, dx)].ravel()
        there = index[
            max(0, dy) : ny - max(0, -dy) or None, max(0, dx) : nx - max(0, -dx) or None
        ].ravel()
        rows += [here, here]
        cols += [there, here]
        vals += [np.ones(len(here)), -np.ones(len(here))]
    laplacian = sparse.csr_matrix(
        (np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
        shape=(nx * ny, nx * ny),
    )
    return (laplacian @ laplacian).tocsr()


def make_top_solver():
    """Returns a function that takes the held heights and gives the solved top."""
    free = ~held
    bending = bending_matrix()
    matrix = (bending[free][:, free] + sparse.diags(pull[free])).tocsc()
    coupling = -bending[free][:, held]

    def solve(heights):
        z = heights.copy()
        z[free] = spsolve(matrix, coupling @ heights[held] + pull[free] * pull_z[free])
        return z.reshape(len(grid_y), len(grid_x))

    return solve


# Outside the outline the held heights are level, but the top inside it may slope down steeply, and
# the change from one to the other would make the edge ripple. So the top is solved again, with the
# heights outside continuing the slope inside. This is done for the palm rest only.
SLOPE_BASE = setting('OCD', 2.0)  # the slope is measured over this distance in from the outline
SLOPE_SMOOTHING = setting('OCSIG', 3.0)
CONTINUE_REACH = setting('OCEXT', 3.0)  # and continued for this distance outside it
CONTINUE_FADE = setting('OCF', 8.0)
CONTINUE_PASSES = int(setting('OCIT', 4))


def solve_top():
    """Solve the top on the coarse grid."""
    solve = make_top_solver()
    z = solve(held_z)
    tangents = np.roll(outline_points, -1, 0) - np.roll(outline_points, 1, 0)
    tangents /= np.linalg.norm(tangents, axis=1)[:, None]
    # the outline runs counter-clockwise, so the inside is on its left
    inner = outline_points + SLOPE_BASE * np.c_[-tangents[:, 1], tangents[:, 0]]
    split_y = joined_opening.bounds[1] - setting('SPL_OFF', 7.0)
    fade = smoothstep(np.clip((split_y - outline_points[:, 1]) / CONTINUE_FADE, 0, 1))
    outside = ~in_outline & ~in_opening
    how_far = np.minimum(
        shapely.distance(case_outline.exterior, node_points[outside]), CONTINUE_REACH
    )
    sigma = SLOPE_SMOOTHING * len(outline_points) / outline_length
    for _ in range(CONTINUE_PASSES):
        top = RectBivariateSpline(grid_y, grid_x, z, kx=3, ky=3)
        rise = top.ev(inner[:, 1], inner[:, 0]) - top.ev(outline_points[:, 1], outline_points[:, 0])
        slope = fade * gaussian_filter1d(rise / SLOPE_BASE, sigma, mode='wrap')
        node_slope = np.interp(node_outline_pos[outside], outline_pos, np.r_[slope, slope[0]])
        heights = held_z.copy()
        heights[outside] = held_z[outside] - node_slope * how_far
        z = solve(heights)
    return z


top_spline = RectBivariateSpline(grid_y, grid_x, solve_top(), kx=3, ky=3)

# ---------------------------------------------------------------- the fine grid
FINE_STEP = setting('RES', 0.3)
if not 0.05 <= FINE_STEP <= 2:
    sys.exit('surface_resolution must be between 0.05 and 2 (it is %.2f)' % FINE_STEP)
EDGE_STEP = min(FINE_STEP * 0.5, 0.15)  # a coarse grid must not cut the edges' small corners
fine_x = np.arange(outline_x0 - 1, outline_x1 + 1, FINE_STEP)
fine_y = np.arange(outline_y0 - 1, outline_y1 + 1, FINE_STEP)
fine_grid_x, fine_grid_y = np.meshgrid(fine_x, fine_y)
fine_xy = np.c_[fine_grid_x.ravel(), fine_grid_y.ravel()]
top_z = top_spline(fine_y, fine_x)
fine_points = shapely.points(fine_xy[:, 0], fine_xy[:, 1])
outline_dist = shapely.distance(case_outline.exterior, fine_points).reshape(fine_grid_x.shape)
opening_dist = shapely.distance(joined_opening, fine_points).reshape(fine_grid_x.shape)


# ---------------------------------------------------------------- how much of the lip's round fits
# A round deeper than the lip is high would end below the key's plate, as a groove along the lip.
# There, the round is made flatter.
LIP_SHARE_BLEND = 2.0


def find_lip_share():
    """How much of the round fits on the lip at each rim point: 0 to 1."""
    points = shapely.points(rim_points)
    nearest_key = np.argmin([shapely.distance(CAP_OUTLINES[key['id']], points) for key in KEYS], 0)
    plates = np.array([plate_z(key, rim_points.T) for key in KEYS])
    lip = rim_z - plates[nearest_key, np.arange(len(rim_points))]
    blend = LIP_SHARE_BLEND / rim_step
    lip = minimum_filter1d(lip, 2 * int(2 * blend) + 1, mode='wrap')
    # no lip is lower than MIN_THUMB_EDGE
    lip = np.maximum(gaussian_filter1d(lip, blend, mode='wrap'), MIN_THUMB_EDGE)
    return np.clip(lip / max(OPENING_ROUND, 1e-6), 0, 1)


rim_lip_share = find_lip_share()

# ---------------------------------------------------------------- the slope beside B
# The area between the B key (c5r3), c6r2 and the thumb key U2 has a shape of its own. The case's
# top (stages 07 and 08) and the floor under the keys (stage 09) both use it, so they meet without a
# step. From the thumbs toward B:
#   flat     level with the top behind it
#   edge     a straight line beside U2, where the flat turns down
#   slope    straight down to the plate of B
#   corner   between B, c5r2 and c6r2, where the end of column c6 slopes down
# The "edge offset" of a point is its distance in x from the edge, positive toward the thumbs.
PLATE_HALF = 9.0  # half of an 18 mm key plate


def plate_corners(key_id):
    """The corners of a key's plate seen from above, counter-clockwise from front left."""
    h = PLATE_HALF
    return key_to_world(KEY[key_id], np.array([[-h, -h, 0], [h, -h, 0], [h, h, 0], [-h, h, 0]]))[
        :, :2
    ]


def b_plate_z(Q):
    """Height of B's plate, extended as a plane, at the points Q."""
    return plate_z(KEY['c5r3'], Q.T)


def u2_plate_z(Q):
    """Height of U2's plate, extended as a plane, at the points Q."""
    return plate_z(SLOPE_U2, Q.T)


u2_front_corner, u2_back_corner = key_to_world(
    SLOPE_U2, np.array([[-9.0, -9.0, 0.0], [-9.0, 9.0, 0.0]])
)
u2_back_inner = key_to_world(SLOPE_U2, np.array([[9.0, 9.0, 0.0]]))[0]
c6r2_front_y = float(key_point('c6r2', -9.0, -9.0)[1])

# the edge: x and z as functions of y
SLOPE_EDGE_DX = (u2_back_corner[0] - u2_front_corner[0]) / (u2_back_corner[1] - u2_front_corner[1])
SLOPE_EDGE_X0 = u2_back_corner[0] - SLOPE_EDGE_DX * u2_back_corner[1] - setting('BSKO', 1.0)
SLOPE_EDGE_DZ = setting('BSZY', 0.036)
SLOPE_EDGE_Z0 = u2_back_corner[2] + setting('BSZO', 0.0885) - SLOPE_EDGE_DZ * u2_back_corner[1]
EDGE_ROUND = setting('BSR', 1.2)
LANDING_ROUND = setting('BSL', 0.3)  # round where the slope meets B's plate


def slope_edge_x(y):
    return SLOPE_EDGE_DX * y + SLOPE_EDGE_X0


def slope_edge_offset(Q):
    return Q[:, 0] - slope_edge_x(Q[:, 1])


def fit_landing_line():
    """x, as a function of y, of the line where the slope meets B's plate."""
    # the rim points beside the back part of B's outer plate edge, where the rim runs straight along
    # it: the ones nearest that edge (further forward the rim may bend away toward the thumb keys)
    edge_start, edge_end = plate_corners('c5r3')[1:3]
    length = np.linalg.norm(edge_end - edge_start)
    along = (edge_end - edge_start) / length
    outward = np.array([along[1], -along[0]])
    offset = (rim_points[:, :2] - edge_start) @ outward
    share = (rim_points[:, :2] - edge_start) @ along / length
    near = (offset > 0) & (offset < 3) & (share > 0.611) & (share < 0.945)
    beside_b = near & (offset < np.min(offset[near], initial=np.inf) + 0.15)
    if np.count_nonzero(beside_b) < 2:
        sys.exit(
            'the rim beside the B key (c5r3) is not where the slope beside the upper thumb keys can'
            ' meet it: set case.key_clearance or the thumb options in [layout] closer to the defaults'
        )
    return np.polyfit(rim_points[beside_b, 1], rim_points[beside_b, 0], 1) + [
        0,
        setting('BSF', 0.3),
    ]


landing_line = fit_landing_line()


def slope_plane(Q):
    """The slope's height, and how steep it is along x."""
    y = Q[:, 1]
    edge_x, landing_x = slope_edge_x(y), np.polyval(landing_line, y)
    edge_z = SLOPE_EDGE_DZ * y + SLOPE_EDGE_Z0
    gradient = (edge_z - b_plate_z(np.c_[landing_x, y])) / (edge_x - landing_x)
    return edge_z + gradient * (Q[:, 0] - edge_x), gradient


if slope_plane(u2_back_corner[None, :2])[1][0] < 0:
    sys.exit(
        'the upper thumb keys are too low beside the key well: raise layout.upper_thumb_height or'
        ' upper_thumb_tilt, or lower roll_c5'
    )

# ---- the flat behind the edge
# Near the edge, the flat is straight along x. Toward c6r2 it begins to climb, to meet the rim
# there.
flat_fit_y = np.linspace(u2_back_corner[1] + 2.0, u2_back_corner[1] + 12.0, 11)
FLAT_DZ, FLAT_Z0 = np.polyfit(
    flat_fit_y, top_spline.ev(flat_fit_y, slope_edge_x(flat_fit_y) + setting('BSTE', 7.0)), 1
)
FLAT_Z0 += setting('BSTO', 0.08)
FLAT_REACH = setting('BSEF', 15.0)  # the flat replaces the solved top up to this edge offset
RISE_CHORD = setting('BSTJ', 11.0)  # how steep the climb is: it aims at the solved top this far behind the edge,
RISE_SHARE = setting('BSLK', 0.9)  # takes this share of that slope,
RISE_START = setting('BSLW', 4.5)  # and starts over this length along y
STRAIGHT_END = setting('BSLE', 5.0)  # the flat is straight up to this edge offset
SOLVED_FROM = setting('BSLJ', 15.5)  # and from this one on, it is the solved top,
SOLVED_FROM_RIM = setting('BSLR', 26.0)  # or from this one on near the rim of the thumbs
RIM_ZONE = setting('BSLD', 12.0)
THUMB_RIM_DY = (u2_back_inner[1] - u2_back_corner[1]) / (u2_back_inner[0] - u2_back_corner[0])
rise_full_y = c6r2_front_y - 2.3


def flat_z(y):
    return FLAT_DZ * y + FLAT_Z0


def flat_start_offset(y):
    """Edge offset where the slope would reach the flat's height."""
    gradient = slope_plane(np.c_[np.zeros(len(y)), y])[1]
    return (FLAT_DZ * y + FLAT_Z0 - SLOPE_EDGE_DZ * y - SLOPE_EDGE_Z0) / np.maximum(gradient, 0.2)


def flat_rise(y):
    """How steep the flat is along x."""
    v = np.clip(y, flat_fit_y[0], rise_full_y)
    chord = (top_spline.ev(v, slope_edge_x(v) + RISE_CHORD) - flat_z(v)) / (
        RISE_CHORD - flat_start_offset(v)
    )
    along_rim = -THUMB_RIM_DY * FLAT_DZ
    extra = np.maximum(RISE_SHARE * chord - along_rim, 0)
    return along_rim + extra * smootherstep((y - flat_fit_y[0] - 1.0) / RISE_START)


# ---- sheets: the smoothest surface on a small grid
# Smooth sheets. A sheet is a table of heights on a grid, and I holds the number of each grid point.
# How much the sheet bends at a point can be read from neighbouring heights: left - 2 * middle + right
# is 0 on a straight line. Each such sum is one row of a matrix, so matrix @ heights gives all the
# bends at once. The smoothest sheet has the least sum of their squares; setting the derivative of
# that sum to 0 gives linear equations, which spsolve solves.
def stencil(terms, size):
    """A matrix with one row for each place where the sum is taken. terms: for each of the sum's terms,
    the numbers of its grid points at all those places, and its weight. size: number of grid points.
    """
    return sum(
        sparse.csr_matrix(
            (np.full(i.size, float(weight)), (np.arange(i.size), i.ravel())), shape=(i.size, size)
        )
        for i, weight in terms
    )


def second_difference_x(I, weight=1.0):
    """Bends along x."""
    return stencil([(I[:, :-2], weight), (I[:, 1:-1], -2 * weight), (I[:, 2:], weight)], I.size)


def second_difference_y(I, weight=1.0):
    """Bends along y."""
    return stencil([(I[:-2], weight), (I[1:-1], -2 * weight), (I[2:], weight)], I.size)


def twist_difference(I):
    """Twists: whether the slope along x changes along y."""
    twist = [(I[:-1, :-1], 1), (I[1:, 1:], 1), (I[:-1, 1:], -1), (I[1:, :-1], -1)]
    return stencil(twist, I.size) * np.sqrt(2)


def grid_points(axis_x, axis_y):
    X, Y = np.meshgrid(axis_x, axis_y)
    return np.c_[X.ravel(), Y.ravel()]


def thin_plate(axis_x, axis_y, guide_z, guide_weight, pinned, pinned_z):
    """The smoothest sheet that is pulled toward guide_z and, where pinned, is exactly pinned_z."""
    I = np.arange(len(guide_z)).reshape(len(axis_y), len(axis_x))
    bending = sparse.vstack([second_difference_x(I), second_difference_y(I), twist_difference(I)])
    matrix = (bending.T @ bending + sparse.diags(guide_weight)).tocsr()
    z = np.where(pinned, pinned_z, 0.0)
    free = ~pinned
    # the pinned heights are known: their terms move to the right side of the equations
    pull_to_guide = (guide_weight * guide_z)[free]
    z[free] = spsolve(
        matrix[free][:, free].tocsc(), pull_to_guide - matrix[free][:, pinned] @ pinned_z[pinned]
    )
    return RectBivariateSpline(axis_y, axis_x, z.reshape(I.shape))


def build_flat_sheet(step=0.2):
    """The flat as a sheet: straight near the edge, and the solved top farther behind it."""
    corner_x, corner_y = slope_edge_x(u2_back_corner[1]), u2_back_corner[1]
    axis_x = np.arange(corner_x - 5, corner_x + SOLVED_FROM_RIM + 10, step)
    axis_y = np.arange(corner_y - 8.9, corner_y + 20, step)
    Q = grid_points(axis_x, axis_y)
    x, y = Q.T
    offset = slope_edge_offset(Q)
    # the straight surface that the sheet is pulled toward, near the edge
    straight = flat_z(y) + flat_rise(y) * (offset - flat_start_offset(y))
    front_y = rise_full_y + 2.3
    behind_rim = y - corner_y - THUMB_RIM_DY * (x - u2_back_corner[0])
    over_c6r2 = (y > front_y - 0.8) & (offset > 10.5) & ~shapely.contains_xy(joined_opening, x, y)
    pinned = (
        (offset > SOLVED_FROM_RIM) | (offset > SOLVED_FROM) & (behind_rim > RIM_ZONE) | over_c6r2
    )
    # how hard it is pulled: less and less with the distance from the edge
    fade = 1 - smootherstep((offset - STRAIGHT_END + 2.5) / 5.0)
    weight = (step / 0.8) ** 4 * fade**2 + 1e-9
    weight[(y > front_y - 0.2) | (y < corner_y - 0.9)] = 1e-9
    return thin_plate(axis_x, axis_y, straight, weight, pinned, top_spline.ev(y, x))


flat_sheet = build_flat_sheet()


def slope_flat(Q, z):
    """Height of the flat at the points Q. z is the top's height there."""
    x, y = Q.T
    offset = slope_edge_offset(Q)
    keep = smootherstep((offset - RISE_CHORD + 1.0) / (FLAT_REACH + 2.0 - RISE_CHORD))
    keep = np.maximum(keep, smootherstep((y - rise_full_y - 1.1) / 1.4) * (offset > 5))
    return flat_sheet.ev(y, x) + (z - top_spline.ev(y, x)) * keep


# ---- the corner between B, c5r2 and c6r2
# past c6r2's front edge, the plate's plane falls by slope * t + curve * t^2
COLUMN_END_CURVE = setting('BSC2', 0.16)
COLUMN_END_SLOPE = setting('BSC1', 0.0)
COLUMN_MELT = setting('BSCK', 1.3)  # round between the column's end and the slope
CORNER_RADIUS = setting('BSHR', 3.4)
corner_x, corner_y = (plate_corners('c5r3')[2] + plate_corners('c6r2')[0]) / 2


def corner_weight(Q):
    """1 in the middle of the corner, falling to 0 at CORNER_RADIUS."""
    distance = np.hypot(Q[:, 0] - corner_x, Q[:, 1] - corner_y)
    return 1 - smootherstep((distance - CORNER_RADIUS * 0.5) / (CORNER_RADIUS * 0.5))


def column_end(Q):
    """The plate of c6r2, continued past its front edge and curving down."""
    t = np.maximum(c6r2_front_y - Q[:, 1], 0)
    return plate_z(KEY['c6r2'], Q.T) - COLUMN_END_SLOPE * t - COLUMN_END_CURVE * t * t


def corner_low_side(Q):
    """The low side of the corner: B's plate, changing gradually into c5r2's."""
    x, y = Q.T
    b_back_y, c5r2_front_y = plate_corners('c5r3')[2][1], plate_corners('c5r2')[1][1]
    b_edge_z = b_plate_z(np.c_[x, np.full(len(x), b_back_y)])
    c5r2_edge_z = plate_z(KEY['c5r2'], np.c_[x, np.full(len(x), c5r2_front_y)].T)
    across = smoothstep(np.clip((y - b_back_y) / (c5r2_front_y - b_back_y), 0, 1))
    gap_z = b_edge_z + (c5r2_edge_z - b_edge_z) * across
    c5r2_z = plate_z(KEY['c5r2'], Q.T)
    return np.where(y <= b_back_y, b_plate_z(Q), np.where(y >= c5r2_front_y, c5r2_z, gap_z))


def slope_with_nose(Q, slope):
    """The slope, the low side and the end of column c6, as one surface."""
    low, column = corner_low_side(Q), column_end(Q)
    melt = np.maximum(COLUMN_MELT * smootherstep((column - low + 1.2) / 1.6), 0.02)
    return soft_max(soft_max(slope, np.minimum(low, slope + 1.0), LANDING_ROUND), column, melt)


# The corner itself is a sheet, pulled toward a rough shape. In that shape the step between c5 and
# c6 goes on past the end of the column and gets lower and lower.
END_FALL = setting('BSEG', 0.62)
END_FALL_ROUND = setting('BSER', 0.3)
END_FALL_WIDTH = setting('BSEW', 3.0)
GUIDE_MELT = setting('BSEK', 0.9)
FAIR_LENGTH = setting('BSFL', 0.2)  # the larger, the more the sheet smooths its rough shape
c6r2_front_left = plate_corners('c6r2')[0]


def find_c6r2_lip_y():
    """y of the opening's edge in front of c6r2. Column c6 is level up to there."""
    from_corner = rim_points - c6r2_front_left
    beside = (np.abs(rim_points[:, 0] - c6r2_front_left[0] - 2.5) < 0.8) & (
        np.abs(from_corner[:, 1]) < 2.5
    )
    return np.median(rim_points[beside, 1])


c6r2_lip_y = find_c6r2_lip_y()


def falling_column(Q):
    t = np.maximum(c6r2_lip_y - Q[:, 1], 0)
    w = 1 - smootherstep((Q[:, 0] - c6r2_front_left[0]) / END_FALL_WIDTH)
    fall = w * END_FALL * t * t / (t + END_FALL_ROUND)
    return plate_z(KEY['c6r2'], Q.T) - fall - (1 - w) * COLUMN_END_CURVE * t * t


def step_share(Q):
    """Where a point is between column c5 (0) and c6 (1), in x."""
    middle_x = (plate_corners('c5r2')[1][0] + plate_corners('c6r2')[0][0]) / 2
    return smootherstep((Q[:, 0] - middle_x) / 0.7 + 0.65)


def corner_guide(Q, step_height_share, low=None):
    """The corner's rough shape. The share says where each point is between c5 and c6."""
    low = corner_low_side(Q) if low is None else low
    slope = slope_plane(Q)[0]
    column = soft_max(falling_column(Q), low, 0.25)
    melt = np.maximum(
        GUIDE_MELT * step_height_share * smootherstep((slope - low + 0.6) / 0.9), 0.02
    )
    return soft_max(
        soft_max(slope, low, LANDING_ROUND), low + (column - low) * step_height_share, melt
    )


def fair_corner(guide, given, step=0.07, length_share=None):
    """The corner as a sheet.

    guide(Q)          the rough shape that it is pulled toward
    given(Q)          (mask, z): points where it must have a given height
    length_share(Q)   a factor for FAIR_LENGTH
    """
    reach = CORNER_RADIUS
    axis_x = np.arange(corner_x - reach - 0.5, corner_x + reach + 0.5, step)
    axis_y = np.arange(corner_y - reach - 0.5, corner_y + reach + 0.5, step)
    Q = grid_points(axis_x, axis_y)
    guide_z = guide(Q)
    pinned, pinned_z = given(Q)
    share = np.ones(len(Q)) if length_share is None else np.maximum(length_share(Q), 0.15)
    weight = (step / (FAIR_LENGTH * share)) ** 4
    return thin_plate(axis_x, axis_y, guide_z, weight, pinned, pinned_z)


def corner_plates(Q):
    """Which points are on the plates around the corner, and their heights."""
    on_plate, z = np.zeros(len(Q), bool), np.zeros(len(Q))
    for key_id in ('c5r3', 'c5r2', 'c6r2'):
        inside = shapely.contains_xy(Polygon(plate_corners(key_id)), Q[:, 0], Q[:, 1])
        on_plate |= inside
        z[inside] = plate_z(KEY[key_id], Q[inside].T)
    return on_plate, z


corner_sheet = fair_corner(lambda Q: corner_guide(Q, step_share(Q)), corner_plates)


# ---- the surface as a whole
def b_slope_deck(Q):
    """The shape for the floor: the slope turns over onto U2's plate."""
    slope, gradient = slope_plane(Q)
    return soft_min(slope, u2_plate_z(Q), np.maximum(gradient + 0.07, 0.05) * EDGE_ROUND / 2)


def slope_and_flat(Q, z):
    slope, gradient = slope_plane(Q)
    offset = slope_edge_offset(Q)
    low = np.where(offset < 0, slope_with_nose(Q, slope), slope)
    flat = slope_flat(Q, z)
    edge = soft_min(low, flat, np.maximum(gradient, 0.05) * EDGE_ROUND / 2)
    return np.where(offset < 11.0, edge, flat)


def slope_meeting_u2(Q, z):
    """The slope and the flat, with the front end of the edge blended into U2's corner."""
    top = slope_and_flat(Q, z)
    offset = slope_edge_offset(Q)
    meld = (
        smootherstep((8.4 - Q[:, 1]) / 1.8)
        * (1 - smootherstep((offset + 0.2) / 1.4))
        * smootherstep((offset + 2.5) / 1.0)
    )
    return top + meld * (b_slope_deck(Q) - top)


def b_slope_top(Q, z):
    """The top near B, at the points Q, before its edges are rounded. z is the solved top there."""
    top = np.array(slope_meeting_u2(Q, z), float)
    weight = corner_weight(Q) * (slope_edge_offset(Q) < 0)
    near = weight > 0
    if near.any():
        top[near] += weight[near] * (corner_sheet.ev(Q[near, 1], Q[near, 0]) - top[near])
    return top


# a little smaller, so that points exactly on the opening's edge count as outside
opening_inside = joined_opening.buffer(-0.02)
shapely.prepare(opening_inside)


def in_b_slope(Q):
    """Which points are in the area near B, outside the opening."""
    offset = slope_edge_offset(Q)
    return (
        (Q[:, 0] > 43)
        & (offset < SOLVED_FROM_RIM + 1)
        & (Q[:, 1] > np.where(offset < FLAT_REACH, 3, 0))
        & (Q[:, 1] < 21)
        & ~shapely.contains_xy(opening_inside, Q[:, 0], Q[:, 1])
    )


# ---------------------------------------------------------------- the lip in front of c6r2
# A small correction that lets the lip in front of c6r2 and the top behind it run into each other
# evenly.
EASE_BACK = setting('C6EB', 8.6)
EASE_STIFFNESS = setting('C6EL', 5.0)
EASE_EDGE = setting('C6ES', 5.0)
EASE_REACH_X = setting('C6EX', 20.0)


def build_c6_ease(step=0.25):
    """Work out the correction. Returns it as a spline, with the box (x0, x1, y0, y1) that it
    covers.

    The correction is a table of heights to add to the surface. Two things are asked of it, each as
    a list of numbers (matrix times heights) that should all be near 0: that surface + correction
    keeps an even curvature along y ("steady"), and that the correction itself hardly bends
    ("bending"). The least sum of squares of all those numbers is one system of linear equations,
    which spsolve solves; where the surface must stay, the correction is pinned at 0.
    """
    c6_x, c6_y = c6r2_front_inner[:2]
    back_y = c6_y + EASE_BACK
    axis_x = np.arange(u2_back_corner[0] - 2, c6_x + EASE_REACH_X + 3, step)
    axis_y = np.arange(u2_back_corner[1] - 3, back_y + 5, step)
    Q = grid_points(axis_x, axis_y)
    x, y = Q.T
    offset = slope_edge_offset(Q)
    on_flat = (y < 21) & (offset < SOLVED_FROM_RIM + 1)
    z = np.where(on_flat, flat_sheet.ev(y, x), top_spline.ev(y, x))
    pinned = (
        (y > back_y)
        | (offset < EASE_EDGE) & (y < c6_y - 1)
        | (x > c6_x + EASE_REACH_X)
        | (y < u2_back_corner[1] + 1.1)
        | (x < c6_x - 6) & (y > c6_y)
    )
    I = np.arange(len(Q)).reshape(len(axis_y), len(axis_x))  # number of each grid point
    outside = ~shapely.contains_xy(joined_opening, x, y)[I]
    # third difference: how much the curvature changes over four points in a row along y
    all_four = outside[:-3] & outside[1:-2] & outside[2:-1] & outside[3:]
    third = stencil([(I[:-3], -1), (I[1:-2], 3), (I[2:-1], -3), (I[3:], 1)], len(Q))
    steady = sparse.diags(all_four.ravel() * EASE_STIFFNESS / step) @ third
    bending = sparse.vstack(
        [second_difference_x(I), twist_difference(I), second_difference_y(I, 0.3)]
    )
    matrix = (steady.T @ steady + bending.T @ bending + sparse.eye(len(Q)) * 1e-10).tocsr()
    free = ~pinned
    correction = np.zeros(len(Q))
    correction[free] = spsolve(matrix[free][:, free].tocsc(), -(steady.T @ (steady @ z))[free])
    box = (axis_x[0], axis_x[-1], axis_y[0], axis_y[-1])
    return RectBivariateSpline(axis_y, axis_x, correction.reshape(I.shape)), box


c6_ease_sheet, c6_ease_box = build_c6_ease()


def c6_lip_ease(Q):
    """The correction at the points Q. It is 0 inside the opening."""
    left, right, front, back = c6_ease_box
    covered = (Q[:, 0] > left) & (Q[:, 0] < right) & (Q[:, 1] > front) & (Q[:, 1] < back)
    covered[covered] = ~shapely.contains_xy(opening_inside, *Q[covered].T)
    correction = np.zeros(len(Q))
    correction[covered] = c6_ease_sheet.ev(Q[covered, 1], Q[covered, 0])
    return correction


# ---------------------------------------------------------------- rounded edges
# Near B, the lip is rounded only as far as the wall below it is high enough, and not at all where
# it is level with the floor.
SLOPE_RING_REACH = setting('BSE', 9.0)  # rim points up to this edge offset belong to the area near B


def beside_b_slope(Q):
    """Points near B, on both sides of the opening's edge."""
    return (
        (Q[:, 0] > 43)
        & (slope_edge_offset(Q) < SLOPE_RING_REACH + 1)
        & (Q[:, 1] > 3)
        & (Q[:, 1] < 21)
    )


rim_at_b_slope = beside_b_slope(rim_points)


def find_ring_roll_share():
    """How much of its round the lip keeps at each rim point: 0 to 1."""
    offset = slope_edge_offset(rim_points)
    top = b_slope_top(rim_points, top_spline.ev(rim_points[:, 1], rim_points[:, 0]))
    wall_by_u2 = np.maximum(top - b_slope_deck(rim_points), 0) * smootherstep((offset + 0.6) / 1.2)
    floor_by_b = np.maximum(column_end(rim_points), b_plate_z(rim_points))
    wall_by_c6 = smootherstep((rim_points[:, 1] - 16.5) / 2.0) * (top - floor_by_b - 0.2)
    full_wall = 9.0  # high enough for any round
    wall = np.where(rim_points[:, 1] < 12, wall_by_u2, np.where(offset > 0, full_wall, wall_by_c6))
    share = np.where(rim_at_b_slope, np.clip(wall / max(OPENING_ROUND, 1e-6), 0, 1), 1.0)
    fade = smootherstep((SLOPE_RING_REACH + 1 - offset) / 2.0)
    share = 1 - (1 - share) * np.where(rim_at_b_slope, fade, 0)
    return share * (1 - corner_weight(rim_points))


rim_round_share = find_ring_roll_share()
slope_cells = in_b_slope(fine_xy).reshape(fine_grid_x.shape)
slope_cell_xy = fine_xy[slope_cells.ravel()]
top_z[slope_cells] = b_slope_top(slope_cell_xy, top_z[slope_cells])
top_z += c6_lip_ease(fine_xy).reshape(fine_grid_x.shape)
cell_roll_share = rim_lip_share[rim_tree.query(fine_xy)[1]].reshape(fine_grid_x.shape)
cell_roll_share[slope_cells] = np.minimum(
    cell_roll_share[slope_cells], rim_round_share[rim_tree.query(slope_cell_xy)[1]]
)
top_z = np.maximum(
    top_z - roll(outline_dist, OUTER_ROUND) - roll(opening_dist, OPENING_ROUND) * cell_roll_share,
    1.0,
)
in_outline_fine = shapely.contains_xy(case_outline, fine_xy[:, 0], fine_xy[:, 1]).reshape(
    fine_grid_x.shape
)

# ---------------------------------------------------------------- over the boards
# Outside the openings, the top keeps SKIN_MIN above every board, socket, bend and connector, as stage 13's fit
# check measures them; inside, the floor does (stage 09). A ball of SKIN_MIN + PART_COVER around each of their
# points stays under the top's grid points, and one grown by a grid square does, for the top in between. Where
# it does not, the top is raised by the lift with the least bending that does it (a thin plate resting on the
# shortfall, as stage 09's floor rests on its own), fading out with no kink TOP_LIFT_REACH away and at the outline.
TOP_LIFT_REACH = setting('TOPLIFT', 10.0)
board_points = all_part_samples()


def part_top(reach):
    """The height that the top keeps above to stay reach from the parts, on the fine grid (-1000: no part near
    or not on the top)."""
    row = np.clip(np.rint((board_points[:, 1] - fine_y[0]) / FINE_STEP), 0, len(fine_y) - 1).astype(int)
    column = np.clip(np.rint((board_points[:, 0] - fine_x[0]) / FINE_STEP), 0, len(fine_x) - 1).astype(int)
    highest = np.full(top_z.shape, -1e3)
    np.maximum.at(highest, (row, column), board_points[:, 2])
    # only the squares that a part may come near enough are measured exactly
    spread = 2 * int(np.ceil(reach / FINE_STEP)) + 3
    near = (maximum_filter(highest, size=spread) + reach > top_z) & in_outline_fine & (opening_dist > 0)
    xy = np.c_[fine_grid_x[near], fine_grid_y[near]]
    heights = np.full(len(xy), -1e3)
    for k, found in enumerate(cKDTree(board_points[:, :2]).query_ball_point(xy, reach)):
        if found:
            p = board_points[found]
            heights[k] = np.max(p[:, 2] + np.sqrt(np.maximum(reach**2 - ((p[:, :2] - xy[k]) ** 2).sum(1), 0.0)))
    least = np.full(top_z.shape, -1e3)
    least[near] = heights
    return least


def smoothest_top_lift(shortfall):
    """The lift of the top with the least bending (the thin plate's, as the top's own solve) that is at least
    shortfall at each grid square and never below 0, and is 0 with no slope from TOP_LIFT_REACH away from where
    it is short and at the outline. The squares it rests on are found as stage 09's: the active set."""
    window = (distance_transform_edt(shortfall <= 0) * FINE_STEP < TOP_LIFT_REACH) & in_outline_fine
    rows, columns = np.nonzero(window)
    # the bends are summed over a box two squares wider than the window; the lift is 0 outside the window,
    # so the bends across its edge keep both the lift and its slope at 0 there
    first_row, first_column = rows.min() - 2, columns.min() - 2
    box = np.arange((rows.max() + 3 - first_row) * (columns.max() + 3 - first_column)).reshape(
        rows.max() + 3 - first_row, columns.max() + 3 - first_column
    )
    unknown = box[rows - first_row, columns - first_column]
    bending = sparse.vstack([second_difference_x(box), second_difference_y(box), twist_difference(box)])
    bending = bending.tocsc()[:, unknown]
    matrix = (bending.T @ bending).tocsr()
    need = np.maximum(shortfall[window], 0.0)
    lift = np.zeros(len(need))
    held = shortfall[window] > 0
    pull = np.zeros(len(need))
    weight = matrix.diagonal()
    for _ in range(60):
        loose = ~held
        lift[held] = need[held]
        lift[loose] = spsolve(matrix[loose][:, loose].tocsc(), -matrix[loose][:, held] @ need[held])
        pull[:] = 0.0
        pull[held] = (matrix @ lift)[held]  # > 0: the square holds the lift up
        now_held = pull + weight * (need - lift) > 1e-9
        if (now_held == held).all():
            break
        held = now_held
    # the set may stop changing only near the end: no square may be left short
    for _ in range(20):
        short = ~held & (lift < need - 1e-9)
        if not short.any():
            break
        held |= short
        loose = ~held
        lift[held] = need[held]
        lift[loose] = spsolve(matrix[loose][:, loose].tocsc(), -matrix[loose][:, held] @ need[held])
    grid_lift = np.zeros(top_z.shape)
    grid_lift[window] = lift
    return grid_lift


top_lift = None  # the lift at any plan point, for stage 08
top_short_by = part_top(SKIN_MIN + PART_COVER) - top_z
# More than the top's thickness short, and the board stands up through the top there: no thin spot to mend.
if top_short_by.max() > setting('SKIN', 3.0):
    worst = np.unravel_index(np.argmax(top_short_by), top_short_by.shape)
    worst_xy = np.array([fine_grid_x[worst], fine_grid_y[worst]])
    worst_key = min(KEYS, key=lambda key: np.linalg.norm(key['M'][:2, 3] - worst_xy))['id']
    sys.exit(
        'the board under %s comes up through the case\'s top beside it, %.1f mm more than case.skin_min allows'
        ' (settings that move it: %s)' % (worst_key, top_short_by.max(), part_movers([worst_key]))
    )
if top_short_by.max() > 0:
    top_shortfall = part_top(SKIN_MIN + PART_COVER + FINE_STEP) - top_z
    lift_grid = smoothest_top_lift(top_shortfall)
    top_z = top_z + lift_grid
    lift_spline = RectBivariateSpline(fine_y, fine_x, lift_grid, kx=3, ky=3)

    def top_lift(yx):
        """The lift at plan points given as (y, x), smooth between the grid points."""
        return lift_spline.ev(yx[:, 0], yx[:, 1])

    print(
        'the top is raised over the boards at %d points (%d short), by up to %.2f mm'
        % ((lift_grid > 1e-6).sum(), (top_shortfall > 0).sum(), lift_grid.max())
    )

# ---------------------------------------------------------------- is there room for the display window?
def off_shelf(column_x):
    """How far the top is from the shelf's plane, along y at the column of the fine grid nearest to x."""
    column = int(np.argmin(np.abs(fine_x - column_x)))
    plane = SHELF_PLANE[0] + SHELF_PLANE[1] * fine_x[column] + SHELF_PLANE[2] * fine_y
    return np.where(in_outline_fine[:, column], np.abs(top_z[:, column] - plane), np.inf)


def window_middle(margin):
    """x and y of the window's middle, at this distance from the wall's rounded edge: in y, the middle of
    the flat shelf, but beside the straight wall.
    """
    x = window_wall_x - OUTER_ROUND - margin - WINDOW_HALF_W
    is_flat = (off_shelf(x) < 0.02) & (fine_y > 0) & (fine_y < shelf_level_y + SHELF_LEVEL_ROUND)
    y = 0.5 * (window_first_y + window_last_y)
    if is_flat.any():
        flat_y = fine_y[is_flat]
        y = 0.5 * ((float(flat_y.min()) - FINE_STEP / 2) + (float(flat_y.max()) + FINE_STEP / 2))
        y = float(np.clip(y, window_first_y, window_last_y))
    return x, y


def window_fits(margin):
    """Is the top flat under all of the window and its chamfer and 2 mm beside it, toward the keys? And is
    the display's board, 12 mm wide, clear of the wall inside?
    """
    x, y = window_middle(margin)
    beside = np.abs(fine_y - y) <= window_half_y + WINDOW_CHAMFER
    half = WINDOW_HALF_W + WINDOW_CHAMFER
    columns = np.linspace(x - half - 2, x + half, int((2 * half + 2) / FINE_STEP) + 2)
    is_flat = all((off_shelf(column)[beside] < 0.1).all() for column in columns)
    board_edge = OUTER_ROUND + margin + WINDOW_HALF_W - 12.0 / 2 - setting('OLED_PC', 0.3)
    return is_flat and board_edge >= setting('WALLT', 3.0)


if HAS_DISPLAY and not window_fits(WINDOW_TO_EDGE):
    fitting = [m for m in np.arange(0, 400) / 10 if window_fits(m)]
    if not fitting:
        fix = 'display_window must be false'
    elif WINDOW_TO_EDGE < fitting[0]:
        fix = 'it must be at least %.1f' % (fitting[0] + OUTER_ROUND)
    else:
        fix = 'it must be at most %.1f' % (fitting[-1] + OUTER_ROUND)
    sys.exit(
        'case.display_wall_margin is %g: no room for the display window there; %s'
        % (WINDOW_TO_EDGE + OUTER_ROUND, fix)
    )
window_centre = window_middle(WINDOW_TO_EDGE)
