"""Stage 09: the floor that the keys sit on, and the holes for the switches.

The floor is a mesh of triangles:
  1. Each key has a flat plate around its switch. Where two plates come too close, the higher one is
     cut back.
  2. Where two columns differ in height, a step stands between them (stage 03). Its rounds are made
     to fit the space here.
  3. The rest is the "free floor": the smoothest surface between plates and steps that stays below
     the keycaps.
  4. Near the B key, it continues the slope of stage 07, so that the floor and the case's top meet
     without an edge.
The body is then the shell with this floor, minus the holes for the switches, plus their holders.

A step S is a dict of arrays with a value per station, a point along the step. At a station, s is
the distance across the step, from the high column toward the low one:
  P, N, D            the station's position, the direction across the step, and the one along it
  hi, lo, kh, kl     the high and low column, and their keys
  valid, band, ext   is the station used; is it behind the number row; was it added to extend the
                     step
  zH0, gH            the high plate: its height at s = 0, and its slope
  zLw, gL            the low plate: its height at s = w, and its slope
  st, w              s of the face's top, and of the low plate's edge
  lam                how much the face leans: mm out per mm down
  rT, rB             radius of the round at the face's top and at its foot
  a1, s0, e          s where the top round starts, where the mesh points start, and of the high
                     plate's edge

Takes:    the openings, the rim and the keys; STEPS and its helpers (03); shell, prism, top_height
          (08); the B slope surface (07).
Provides: floor_xy, floor_triangles, floor_heights
                                    the floor mesh: plan vertices, triangles, heights
          plate_footprints          plan outlines of the plates
          FLOOR_REACH               how far the floor reaches past the openings
          shell, body               the shell with the floor; the case body
          switch_cavities, holders  the cavities cut from the body; the switch holders
          controller_room, controller_room_top
                                    space reserved for the controller: plan and top
"""

import pickle
import tempfile

import build123d as bd
import matplotlib.tri as mtri
import shapely.affinity
from edgeband import constrained_delaunay, keep_inside, sample_ring
from scipy.interpolate import PchipInterpolator

FLOOR_REACH = setting('FLB', 1.5)  # the floor goes on this far past the edge of the openings
MIN_PLATE_GAP = setting('WMIN', 0.1)
CAP_MARGIN = setting('CAPMARG', 0.05)  # floor and plates stay this far below a keycap's space
MESH_STEP = setting('SRES', 0.2)
# between two plates closer than WALL_GAP, a slope steeper than WALL_DEGREES becomes a wall
WALL_GAP = setting('WALLGAP', 2.5)
WALL_DEGREES = setting('WALLDEG', 60)
WALL_SLOPE = np.tan(np.radians(WALL_DEGREES))
FILLET_WIDTH = setting('WF', 1.5)  # the floor bends into the plates over this width,
FILLET_GAP_SHARE = setting('FK', 0.45)  # or over this share of the gap between them, if that is less
# Surfaces that end at the opening's wall reach this far into it. "The shell with the floor in it",
# below, says why.
WALL_EPSILON = setting('EPSW', 0.05)
SWITCH_ROOM_WALL = setting('SWRW', 1.3)  # see switch_rooms

floor_domain = unary_union([main_opening, joined_opening]).buffer(FLOOR_REACH, join_style=1)
if floor_domain.geom_type != 'Polygon':
    sys.exit('well floor domain is not one polygon')
# fill its holes: the floor is cut to the openings later anyway
floor_domain = Polygon(floor_domain.exterior)


# ---------------------------------------------------------------- helpers
def in_region(region, xy):
    return shapely.contains_xy(region, xy[:, 0], xy[:, 1])


def xy_points(xy):
    return shapely.points(xy[:, 0], xy[:, 1])


def thinned(points, min_gap):
    """A mask that keeps points at least min_gap apart; of a close pair, the first."""
    keep = np.ones(len(points), bool)
    for i, j in sorted(cKDTree(points).query_pairs(min_gap)):
        if keep[i] and keep[j]:
            keep[j] = False
    return keep


def half_plane(g, h):
    """The side of a line where g . p <= h, as a big polygon."""
    big = 1e3
    g = np.asarray(g, float)
    length = np.linalg.norm(g)
    out = g / length
    along = np.array([-out[1], out[0]])
    p0 = h / length * out
    return Polygon(
        [
            p0 + big * along,
            p0 + big * along - big * out,
            p0 - big * along - big * out,
            p0 - big * along,
        ]
    )


# ---------------------------------------------------------------- plates
key_ids = [k['id'] for k in KEYS]


def plane_coefficients(key):
    """c0, c1, c2 of a key's plate plane z = c0 + c1 x + c2 y."""
    n = key['M'][:3, 2]
    c = key['M'][:3, 3]
    return np.array([c[2] + (n[0] * c[0] + n[1] * c[1]) / n[2], -n[0] / n[2], -n[1] / n[2]])


plate_planes = np.array([plane_coefficients(k) for k in KEYS])


def plane_z(key_index, xy):
    """Height of a key's plate, extended as a plane, at some points. One key, or one per point."""
    c = plate_planes[key_index]
    return c[..., 0] + c[..., 1] * xy[..., 0] + c[..., 2] * xy[..., 1]


def plate_footprint(key):
    """The outline of a key's whole plate, seen from above."""
    hy = 9.0 * key['u']
    left = -9 - U2_EXTENSION if key['id'] == 'U2' else -9
    corners = np.array([[left, -hy, 0], [9, -hy, 0], [9, hy, 0], [left, hy, 0]])
    return orient(Polygon((np.c_[corners, np.ones(4)] @ key['M'].T)[:, :2]), 1.0)


plate_footprints = [plate_footprint(k) for k in KEYS]


def cap_box_sides(key, margin):
    """The space of a key's cap, with a margin around it, as limits in the key's own axes."""
    hy = (19 * key['u'] - 1) / 2
    return (-9.0 - margin, 9.0 + margin), (-hy - margin, hy + margin), (1.0, CAP_TOP)


def below_plate(low, high):
    """The side of a line on which plate `low` is below plate `high`."""
    d = plate_planes[low] - plate_planes[high]
    if np.linalg.norm(d[1:]) >= 1e-9:
        region = half_plane(d[1:], -d[0])
    elif d[0] < 0:
        region = shapely.box(-1e3, -1e3, 1e3, 1e3)
    else:
        region = Polygon()
    return region


def plane_inside_cap(cap, plate, margin):
    """Where the plane of one key's plate passes through another key's cap, seen from above."""
    key = KEYS[cap]
    to_key = key['M'][:3, :3].T
    gradient = to_key @ np.array([[1, 0], [0, 1], [plate_planes[plate, 1], plate_planes[plate, 2]]])
    base = to_key @ (np.array([0, 0, plate_planes[plate, 0]]) - key['M'][:3, 3])
    region = plate_footprints[plate].buffer(30)
    for g, b, (low, high) in zip(gradient, base, cap_box_sides(key, margin)):
        if np.linalg.norm(g) >= 1e-12:
            region = region.intersection(half_plane(g, high - b))
            region = region.intersection(half_plane(-g, b - low))
        elif not low <= b <= high:
            region = Polygon()
    return region


def clip_plate(index):
    """A key's plate, less what it loses to lower neighbours.

    Where two plates are too close, the higher one is cut back, so that one straight wall fits
    between them. It is also cut where it would be in the way of a lower key's tilted cap.
    """
    region = plate_footprints[index].intersection(floor_domain)

    def cut(loss):
        nonlocal region
        if region.intersects(loss) and region.intersection(loss).area > 1e-9:
            region = region.difference(loss)

    for other in range(len(KEYS)):
        distance = (
            plate_footprints[other].distance(plate_footprints[index]) if other != index else np.inf
        )
        if distance < MIN_PLATE_GAP:
            grown = plate_footprints[other].buffer(MIN_PLATE_GAP, join_style=2)
            cut(grown.intersection(below_plate(other, index)))
        if distance < 3.0:
            cut(plane_inside_cap(other, index, CAP_MARGIN))
    return orient(largest_polygon(region), 1.0)


plate_regions = [clip_plate(i) for i in range(len(KEYS))]


def plate_distances(xy):
    """Distance from each plate to each point (inf if over 6 mm)."""
    distances = np.full((len(KEYS), len(xy)), np.inf)
    points = xy_points(xy)
    for i, region in enumerate(plate_regions):
        left, front, right, back = region.bounds
        near = (xy[:, 0] > left - 6) & (xy[:, 0] < right + 6)
        near &= (xy[:, 1] > front - 6) & (xy[:, 1] < back + 6)
        distances[i, near] = shapely.distance(region, points[near])
    return distances


def two_nearest(distances):
    """The nearest and second nearest plate to each point, and the distances."""
    first, second = np.argsort(distances, 0)[:2]
    column = np.arange(distances.shape[1])
    return first, second, distances[first, column], distances[second, column]


# ---------------------------------------------------------------- keycap space
def cap_box_crossing(key, xy, margin):
    """Where a vertical line through each point crosses the space of a key's cap.

    Returns the z where it enters, the z where it leaves (lower if it misses), and the entry z for
    each pair of opposite sides.
    """
    axes = key['M'][:3, :3]
    start = (np.c_[xy, np.zeros(len(xy))] - key['M'][:3, 3]) @ axes
    enters, leaves = np.full(len(xy), -np.inf), np.full(len(xy), np.inf)
    side_entries = []
    for axis, (low, high) in enumerate(cap_box_sides(key, margin)):
        climb = axes[2, axis]
        if abs(climb) < 1e-9:
            enters[(start[:, axis] < low) | (start[:, axis] > high)] = np.inf
        else:
            t_low, t_high = (low - start[:, axis]) / climb, (high - start[:, axis]) / climb
            side_entries.append(np.minimum(t_low, t_high))
            enters = np.maximum(enters, side_entries[-1])
            leaves = np.minimum(leaves, np.maximum(t_low, t_high))
    return enters, leaves, side_entries


def cap_bottom(xy, margin):
    """The lowest z at which a cap is above each point (inf: none)."""
    bottom = np.full(len(xy), np.inf)
    for key in KEYS:
        enters, leaves, _ = cap_box_crossing(key, xy, margin)
        hit = enters <= leaves
        bottom[hit] = np.minimum(bottom[hit], enters[hit])
    return bottom


# The space of a tilted cap has a sharp lower edge, and a floor right below it would have the same
# sharp line. So the edge is rounded off.
CAP_EDGE_ROUND = setting('CAPRB', 6.0)


def soft_cap_bottom(xy):
    """The same with rounded edges and some margin."""
    bottom = np.full(len(xy), np.inf)
    for key in KEYS:
        enters, leaves, side_entries = cap_box_crossing(key, xy, MESH_STEP)
        rounded = side_entries[0]
        for entry in side_entries[1:]:
            rounded = entry + hinge(rounded - entry, CAP_EDGE_ROUND / 2) - CAP_EDGE_ROUND / 8
        hit = enters <= leaves
        bottom[hit] = np.minimum(bottom[hit], np.minimum(rounded[hit], enters[hit]) - CAP_MARGIN)
    return bottom


# ---------------------------------------------------------------- steps: fitting the profile
def step_section(S):
    """section_geometry for all stations of a step."""
    return section_geometry(S['zH0'], S['gH'], S['zLw'], S['gL'], S['w'], S['st'], S['lam'])


def section_points(S, s):
    """The point at s across the step, for every station."""
    return S['P'] + s[:, None] * S['N']


def step_profile_points(S):
    """Points on the step's surface: position, height and station."""
    xy, z, station = [np.zeros((0, 2))], [np.zeros(0)], [np.zeros(0, int)]
    for i in np.nonzero(S['valid'])[0]:
        s = step_samples(S, i)
        if len(s):
            xy.append(S['P'][i] + s[:, None] * S['N'][i])
            z.append(step_profile(S, s, np.full(len(s), i)))
            station.append(np.full(len(s), i))
    return np.vstack(xy), np.concatenate(z), np.concatenate(station)


def find_high_plate_edge(S):
    """s of the high plate's edge at each station (nan: no plate there)."""
    high_plates = unary_union([plate_regions[key_ids.index(k)] for k in S['kh']])
    sections = shapely.linestrings(np.stack([S['P'] - 4.0 * S['N'], S['P'] + 1.5 * S['N']], 1))
    hits, station = shapely.get_coordinates(
        shapely.intersection(sections, high_plates), return_index=True
    )
    edge = np.full(len(S['P']), np.nan)
    if len(station):
        np.fmax.at(edge, station, ((hits - S['P'][station]) * S['N'][station]).sum(1))
    return np.where(S['band'] | (edge < -3.9), np.nan, edge)


def lower_band_to_case_top(S):
    """Behind the number row, keep the step below the case's top: lower it where it would stick out.
    """
    band = S['band']
    fit = np.nonzero(band & S['valid'] & ~S['ext'])[0]
    if len(fit) > 3:
        face_top = section_points(S, S['st'])
        origin, direction = face_top[fit[0]], S['D'][fit[0]]
        wall_top = rim_z[rim_tree.query(face_top[fit])[1]] - OPENING_ROUND
        along = (face_top[fit] - origin) @ direction
        line = np.polyfit(along, wall_top, 1)
        line[-1] -= max(np.max(np.polyval(line, along) - wall_top), 0.0) + 2 * STEP_EPSILON
        line_z = np.polyval(line, (face_top[band] - origin) @ direction)
        plane_top = S['zH0'][band] + S['gH'][band] * S['st'][band]
        drop = hinge(plane_top - line_z, setting('STEPBTR', 0.5))
        S['zH0'][band] -= drop
        S['dnb'] = np.zeros(len(S['st']))
        S['dnb'][band] = drop
        # The lower top brings the leaning face closer to the high column's boards: cover them again (stage 03).
        parts = part_samples([dict(id=key_id) for key_id in S['kh']])
        cover_parts(S, dict(parts=in_sections(S, cKDTree(S['P']), parts)), refuse=False)


def ease_low_faces(S):
    """Where the step is low, lean its face more, until it is just a ramp."""
    z_top, z_foot = step_section(S)[:2]
    ease = smoothstep(np.clip((1.5 * MIN_STEP_HEIGHT - (z_top - z_foot)) / MIN_STEP_HEIGHT, 0, 1))
    ramp_lean = (S['w'] - np.maximum(S['st'], 0)) / np.maximum(z_top - z_foot, 1e-3)
    S['lam'] = S['lam0'] + (np.maximum(S['lam0'], ramp_lean) - S['lam0']) * ease


def fit_step_rounds(S):
    """Choose the radii of a step's two rounds, and where its mesh points start."""
    top_z, foot_z, foot_s, top_turn, foot_turn, top_run, foot_run = step_section(S)
    face_length = (top_z - foot_z) * np.sqrt(1 + S['lam'] ** 2)
    top_tan, foot_tan = np.tan(top_turn / 2), np.tan(foot_turn / 2)
    # room for the top round: up to the switch hole
    top_room = np.maximum(S['st'] - S['shl'], 0) / np.maximum(top_run, 1e-6)
    foot_room = np.maximum(S['w'] - foot_s, 0) / np.maximum(foot_run, 1e-6)  # for the foot round: up to the low plate
    top_r, foot_r = np.minimum(STEP_ROUND, top_room), np.minimum(STEP_ROUND, foot_room)
    shrink = np.minimum(1.0, face_length / np.maximum(top_r * top_tan + foot_r * foot_tan, 1e-9))
    top_r, foot_r = top_r * shrink, foot_r * shrink

    # If the step behind the number row was lowered to the case's top, its edge is the case's lip,
    # which has a round already.
    in_open_well = in_region(
        joined_opening.buffer(-0.3, join_style=1), section_points(S, S['st'] - 0.5)
    )
    lowered = S.get('dnb', np.zeros(len(S['st']))) > 0
    top_r = np.where(S['band'] & ~in_open_well & lowered, 0.0, top_r)
    foot_r = np.minimum(foot_r, S['rBcap'])

    def smooth_along(radius):
        window = max(int(round(0.5 * LIMIT_SMOOTHING / STATION_SPACING)), 1)
        envelope = running_envelope(np.where(S['valid'], radius, STEP_ROUND), window, 'min')
        return np.clip(np.minimum(radius, envelope), 0, STEP_ROUND)

    S['rT'], S['rB'] = smooth_along(top_r), smooth_along(foot_r)
    max_top_r = np.minimum(
        np.maximum((face_length - S['rB'] * foot_tan) / np.maximum(top_tan, 1e-9), 0.0), top_room
    )
    snap_round_to_plate_edge(S, top_run, max_top_r)
    S['a1'] = S['st'] - S['rT'] * top_run

    # The mesh points start just past the high plate's edge, which has points of its own. Without a
    # plate they start half a mm before the round.
    no_plate = S['band'] | ~np.isfinite(S['e'])
    start = np.where(no_plate, np.minimum(0.0, S['a1'] - 0.5), np.minimum(S['a1'], 0.0))
    S['s0'] = start + 0.5 * STATION_SPACING


def snap_round_to_plate_edge(S, top_run, max_top_r):
    """If the top round starts almost at the high plate's edge, make it start exactly there.

    Otherwise several lines a few microns apart would leave slivers in the solid.
    """
    past_edge = S['st'] - S['rT'] * top_run - S['e']
    distance = np.abs(past_edge)
    target = np.sign(past_edge) * np.clip(2.0 * (distance - STEP_EPSILON), 0.0, distance)
    change = np.where(
        np.isfinite(past_edge), (past_edge - target) / np.maximum(top_run, 1e-6), np.nan
    )
    in_rows = S['valid'] & ~S['band']
    at_plate = in_rows & np.isfinite(change)
    if at_plate.any():
        station = np.arange(len(S['st']))
        # between two keys, use the change of the stations around
        change = np.where(in_rows, np.interp(station, station[at_plate], change[at_plate]), 0.0)
        snapped = np.clip(S['rT'] + change, 0.0, np.maximum(max_top_r, S['rT']))
        S['rT'] = np.where(in_rows, snapped, S['rT'])


def keep_step_below_caps(S):
    """Shrink the foot round, then move the face toward the high column, until no sample of the
    profile enters a cap space.
    """
    S['rBcap'] = np.full(len(S['st']), STEP_ROUND)
    fit_step_rounds(S)
    first_st = S['st'].copy()
    # the face goes no nearer to the high column's parts than stage 03 put it for them (cover_parts)
    parts = part_samples([dict(id=key_id) for key_id in S['kh']])
    for_parts = np.minimum(face_least(S, dict(parts=in_sections(S, cKDTree(S['P']), parts))), first_st)
    moved = np.zeros(len(first_st))
    along = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(S['P'], axis=0), axis=1))]
    held = first_st <= for_parts
    half_mm = int(round(0.5 / STATION_SPACING))
    for _ in range(12):
        xy, z, station = step_profile_points(S)
        entering = np.zeros(len(S['st']), bool)
        if len(xy):
            bottom = cap_bottom(xy, np.minimum(S['capm'][station], STEP_CAP_GAP))
            entering[station[z > bottom - CAP_MARGIN + 1e-6]] = True
        if not entering.any():
            break
        entering = np.convolve(entering.astype(float), np.ones(2 * half_mm + 1), 'same') > 0
        shrinkable = entering & (S['rB'] > 0.05)
        S['rBcap'] = np.where(shrinkable, S['rB'] * 0.6, S['rBcap'])
        # Neighbouring stations move along, smoothly. Otherwise the face would get fins. A station that the
        # parts hold where it is can't move: it doesn't pull its neighbours along.
        moved = moved + np.where(entering & ~shrinkable & ~held, 0.1, 0.0)
        free_st = first_st - spread_moves(moved, along)
        # where the parts hold the face out, it bends out to them as smoothly as it moves
        hold = np.maximum(for_parts - free_st, 0.0)
        held = hold > 0
        S['st'] = np.maximum(free_st + spread_moves(hold, along), for_parts)
        fit_step_rounds(S)
    if entering.any():
        count = entering.sum()
        print('STEPS c%d|c%d: in a cap space at %d stations' % (S['hi'], S['lo'], count))


for S in STEPS:
    S['e'] = find_high_plate_edge(S)
for S in STEPS:
    if S['band'].any():
        lower_band_to_case_top(S)
    ease_low_faces(S)
    keep_step_below_caps(S)


# ---------------------------------------------------------------- steps: cutting the high plates
# If a step's top round starts within the high plate, the plate is cut back to there.
def section_quad(S, i, j):
    """The area to cut between two stations, from the round's start to just past the plate's edge.
    """
    return Polygon(
        [
            S['P'][i] + S['a1'][i] * S['N'][i],
            S['P'][j] + S['a1'][j] * S['N'][j],
            S['P'][j] + 0.5 * S['N'][j],
            S['P'][i] + 0.5 * S['N'][i],
        ]
    ).buffer(0)


def end_quad(S, i, direction):
    """The same past the last station, so that no corner of the plate is left over the round."""
    shift = STEP_ROUND * S['D'][i]
    inner = S['P'][i] + S['a1'][i] * S['N'][i]
    outer = S['P'][i] + 0.5 * S['N'][i]
    if direction < 0:
        corners = [inner, outer, outer - shift, inner - shift]
    else:
        corners = [inner, outer, outer + shift, inner + shift]
    return Polygon(corners).buffer(0)


def cut_high_plates(S):
    """Cut the high column's plates back where the step's top round starts inside them.

    The part cut off is the area between the sections of neighbouring stations.
    """
    plate_edge = np.where(np.isfinite(S['e']), S['e'], 0.0)
    inside = S['valid'] & ~S['band'] & (S['a1'] < plate_edge)
    if inside.any():
        station = np.nonzero(inside)[0]
        gap_after = np.diff(station) > 1  # where the numbers jump, a run of stations ends
        areas = [section_quad(S, i, j) for i, j in zip(station[:-1], station[1:]) if j == i + 1]
        areas += [end_quad(S, i, -1) for i in station[np.r_[True, gap_after]]]
        areas += [end_quad(S, i, 1) for i in station[np.r_[gap_after, True]]]
        cut = unary_union([a for a in areas if a.area > 1e-9])
        for key_id in S['kh']:
            i = key_ids.index(key_id)
            plate_regions[i] = orient(largest_polygon(plate_regions[i].difference(cut)), 1.0)


for S in STEPS:
    cut_high_plates(S)
all_plates = unary_union(plate_regions)

# ---------------------------------------------------------------- each key's own plate
# The hole for a switch and its holder must also keep out of what was cut from the plate, or they
# would stick out of the wall there.


def cleaned(region):
    """A region without its thinnest slivers."""
    return region.buffer(-1e-4, join_style=2).buffer(1e-4, join_style=2)


lost_strips = [
    cleaned(whole.difference(kept)) for whole, kept in zip(plate_footprints, plate_regions)
]


def own_plate(index, grow=0.0):
    """A key's plate, grown by `grow`, without what was cut from it."""
    plate = plate_footprints[index].buffer(grow, join_style=2) if grow else plate_footprints[index]
    if lost_strips[index].area > 1e-6:
        plate = plate.difference(lost_strips[index].buffer(WALL_EPSILON, join_style=2))
    return plate


# ---------------------------------------------------------------- rails behind the last row
# Behind the number row, the floor between two columns of equal height has nothing to hold its
# shape, and would sag into a notch. So the side edges of their plates are continued straight back.
# These lines are called rails here.
rails = []  # (key index, points)
rail_strips = []  # areas between two rails that are a wall


def facing_corner(key_id, other_id):
    """For a rail: the key's index, where the rail starts, and its direction."""
    key = KEY[key_id]
    side = np.sign((KEY[other_id]['M'][:2, 3] - key['M'][:2, 3]) @ key['M'][:2, 0])
    hy = 9.0 * key['u']
    edge = key_to_world(key, np.array([[side * 9, hy, 0], [side * 9, -hy, 0]]))[:, :2]
    back, front = (edge[1], edge[0]) if edge[0, 1] < edge[1, 1] else (edge[0], edge[1])
    index = key_ids.index(key_id)
    corner = shapely.ops.nearest_points(plate_regions[index].exterior, Point(back))[0].coords[0]
    return index, np.asarray(corner), (back - front) / np.linalg.norm(back - front)


def rail_points(corner, direction):
    """Points from a corner straight back, as far as the free floor goes."""
    points = corner + np.arange(MESH_STEP, 8.0, MESH_STEP)[:, None] * direction
    free = in_region(floor_domain.buffer(-0.5 * MESH_STEP), points)
    free &= ~in_region(all_plates.buffer(0.5 * MESH_STEP), points)
    return points[np.cumprod(free).astype(bool)]


def add_rails(column):
    """The rails between a column and the next one, if they end at the same place."""
    a, b = 'c%dr0' % column, 'c%dr0' % (column + 1)
    key_a, corner_a, back_a = facing_corner(a, b)
    key_b, corner_b, back_b = facing_corner(b, a)
    gap = np.linalg.norm(corner_a - corner_b)
    if gap <= WALL_GAP and abs((corner_a - corner_b) @ back_a) <= 1.0:
        rail_a, rail_b = rail_points(corner_a, back_a), rail_points(corner_b, back_b)
        rails.extend(
            (key, rail) for key, rail in ((key_a, rail_a), (key_b, rail_b)) if len(rail) > 1
        )
        rise = abs(
            float(plane_z(np.array([key_a]), corner_a[None])[0])
            - float(plane_z(np.array([key_b]), corner_b[None])[0])
        )
        slope = rise / max(gap, 1e-6)
        if slope > WALL_SLOPE and min(len(rail_a), len(rail_b)) > 1:
            outline = np.r_[[corner_a], rail_a, rail_b[::-1], [corner_b]]
            rail_strips.append(Polygon(outline).buffer(0))


for column in range(6):
    has_step = any({S['hi'], S['lo']} == {column, column + 1} for S in STEPS)
    if not has_step and 'c%dr0' % column in KEY and 'c%dr0' % (column + 1) in KEY:
        add_rails(column)


# ---------------------------------------------------------------- free mesh points
# Near a plate, the free floor's mesh points lie in rows along the plate's edge. Elsewhere they are
# a triangular grid. A grid right up to a slanted edge would look like teeth.
EDGE_ROW_WIDTH = setting('EBW', FILLET_WIDTH)
EDGE_ROWS = int(round(EDGE_ROW_WIDTH / MESH_STEP))


def in_free_floor(xy):
    return in_region(floor_domain, xy) & ~in_region(all_plates, xy)


def lattice_points():
    """Mesh points all over the free floor, away from the plates: rows of points, every second one shifted
    by half a step, so that they make even triangles.
    """
    left, front, right, back = floor_domain.bounds
    x = np.arange(left, right, MESH_STEP)
    y = np.arange(front, back, MESH_STEP * np.sqrt(3) / 2)
    X, Y = np.meshgrid(x, y)
    X = X + (np.arange(len(y)) % 2)[:, None] * MESH_STEP / 2
    xy = np.c_[X.ravel(), Y.ravel()]
    xy = xy[in_free_floor(xy)]
    xy = xy[shapely.distance(floor_domain.boundary, xy_points(xy)) > 0.5 * MESH_STEP]
    return xy[plate_distances(xy).min(0) > EDGE_ROW_WIDTH + 0.5 * MESH_STEP]


def edge_row_points():
    """Rows of points along the edges of all plates."""
    xy, offset = [], []
    for region in plate_regions:
        for row in range(1, EDGE_ROWS + 1):
            line = region.buffer(row * MESH_STEP, join_style=1, quad_segs=32).exterior
            n = max(int(np.ceil(line.length / MESH_STEP)), 8)
            along = np.arange(n) * line.length / n
            xy.append(shapely.get_coordinates(shapely.line_interpolate_point(line, along)))
            offset.append(np.full(n, row * MESH_STEP))
    xy, offset = np.vstack(xy), np.concatenate(offset)
    keep = in_free_floor(xy)
    xy, offset = xy[keep], offset[keep]
    keep = shapely.distance(floor_domain.boundary, xy_points(xy)) > 0.5 * MESH_STEP
    xy, offset = xy[keep], offset[keep]
    return xy[plate_distances(xy).min(0) > offset - 0.25 * MESH_STEP]


def nearest_on_plates(xy, plate):
    """The point on each given plate that is nearest to each point."""
    nearest_xy = np.zeros((len(xy), 2))
    for i in np.unique(plate):
        of_plate = plate == i
        lines = shapely.shortest_line(plate_regions[i], xy_points(xy[of_plate]))
        nearest_xy[of_plate] = shapely.get_coordinates(shapely.get_point(lines, 0))
    return nearest_xy


def drop_wall_points(xy):
    """Remove points between two close plates of very different heights, so that one clean wall
    spans the gap.
    """
    first, second, d1, d2 = two_nearest(plate_distances(xy))
    slope = np.abs(plane_z(first, xy) - plane_z(second, xy)) / np.maximum(d1 + d2, 1e-6)
    in_wall = (d1 + d2 < WALL_GAP) & (slope > WALL_SLOPE)
    index = np.nonzero(in_wall)[0]
    # strictly between two edges: the directions to them are opposite (cosine near -1)
    to_first = nearest_on_plates(xy[index], first[index]) - xy[index]
    to_second = nearest_on_plates(xy[index], second[index]) - xy[index]
    lengths = np.linalg.norm(to_first, axis=1) * np.linalg.norm(to_second, axis=1)
    cosine = (to_first * to_second).sum(1) / np.maximum(lengths, 1e-12)
    in_wall[index[cosine > -0.95]] = False
    return xy[(d1 > 0.5 * MESH_STEP) & ~in_wall]


def free_floor_points():
    rows = edge_row_points()
    xy = np.r_[rows, lattice_points()]
    keep = thinned(xy, 0.6 * MESH_STEP)  # the rows come first, so they are kept before the grid
    return drop_wall_points(xy[keep])


# ---- each step's area gets the points of its sections, and no others
def step_zone_points():
    """The area of all steps, and the points in it, with heights."""
    zones, xy, z, keep_off = [], [], [], []
    for S in STEPS:
        points, heights, station = step_profile_points(S)
        index = np.nonzero(S['valid'])[0]
        start = section_points(S, S['s0'] - 0.6 * STATION_SPACING)
        end = section_points(S, zone_end(S))
        quads = [
            Polygon([start[i], start[j], end[j], end[i]]).buffer(0)
            for i, j in zip(index[:-1], index[1:])
            if j == i + 1
        ]
        zones.append(unary_union([q for q in quads if q.area > 1e-9]))
        xy.append(points)
        z.append(heights)
        # On a steep face the rows are very close together when seen from above. So must be the
        # first row and the plate's edge.
        row_spacing = np.clip(S['lam'][station] * setting('STEPFZ', 0.7), 0.025, STATION_SPACING)
        keep_off.append(np.minimum(0.03, 0.3 * row_spacing))
    zone = unary_union(zones).buffer(0.03)
    xy, z, keep_off = np.vstack(xy), np.concatenate(z), np.concatenate(keep_off)
    keep = in_free_floor(xy)
    xy, z, keep_off = xy[keep], z[keep], keep_off[keep]
    points = xy_points(xy)
    keep = shapely.distance(floor_domain.boundary, points) > 0.03
    keep &= shapely.distance(all_plates.boundary, points) > keep_off
    xy, z = xy[keep], z[keep]
    keep = thinned(xy, MERGE_DISTANCE)
    return zone, xy[keep], z[keep]


def drop_rail_points(xy):
    """Remove points on a rail, or between two rails that are a wall."""
    lines = unary_union([LineString(points) for _, points in rails])
    clear = shapely.distance(lines, xy_points(xy)) > 0.5 * MESH_STEP
    return xy[clear & ~in_region(unary_union(rail_strips), xy)]


# ---- near B, the floor uses the same points along the opening's edge as the shell, so that they
# meet
CORNER_GRID = setting('BSHG', 0.06)


def find_shared_ring():
    """The shell's points along the opening's edge, and which of them the floor uses too."""
    ring_xy = sample_ring(joined_opening, EDGE_STEP)
    nearest_ring = rim_tree.query(ring_xy)[1]
    shared = rim_at_b_slope[nearest_ring] & (rim_round_share[nearest_ring] < 0.98)
    shared &= (slope_edge_offset(ring_xy) < 7.0) & (ring_xy[:, 1] < 20.2)
    shared &= ~in_region(step_zone.buffer(0.12), ring_xy)
    shared &= shapely.distance(all_plates, shapely.points(ring_xy)) > 0.12
    return ring_xy, shared


def refine_b_corner(xy):
    """Make room for those points, and add a finer grid in the corner between B, c5r2 and c6r2."""
    ring_tree = cKDTree(shared_xy)
    xy = xy[ring_tree.query(xy)[0] > 0.1]
    fine = grid_points(
        np.arange(corner_x - CORNER_RADIUS, corner_x + CORNER_RADIUS, CORNER_GRID),
        np.arange(corner_y - CORNER_RADIUS, corner_y + CORNER_RADIUS, CORNER_GRID),
    )
    fine = fine[
        (corner_weight(fine) > 0)
        & in_region(floor_domain.buffer(-0.12), fine)
        & (shapely.distance(all_plates, shapely.points(fine)) > 0.08)
        & ~in_region(step_zone.buffer(0.08), fine)
        & (ring_tree.query(fine)[0] > 0.1)
    ]
    return np.r_[xy[(corner_weight(xy) == 0) & (cKDTree(fine).query(xy)[0] > 0.1)], fine]


free_xy = free_floor_points()
step_zone, step_xy, step_z = step_zone_points()
if rails:
    free_xy = drop_rail_points(free_xy)
shell_ring, is_shared = find_shared_ring()
shared_xy = shell_ring[is_shared]
free_xy = refine_b_corner(free_xy)
free_xy = free_xy[~in_region(step_zone, free_xy)]

# the holes for the switches and their holders keep out of the steps too
lost_strips = [
    cleaned(unary_union([lost, whole.intersection(step_zone)]))
    for lost, whole in zip(lost_strips, plate_footprints)
]
if SETTINGS.get('STEPDUMP'):
    with open(SETTINGS['STEPDUMP'], 'wb') as f:  # for case/checks/gates.py
        step_data = dict(
            steps=[dict(S) for S in STEPS], zpoly=step_zone, walls=step_walls, openM=joined_opening
        )
        pickle.dump(step_data, f)


# ---------------------------------------------------------------- the mesh
# All points are joined into triangles that keep the given edges: those of the floor, the plates and
# the rails. A plate has no points inside, so its triangles are exactly flat.
def sampled_ring(line):
    """Points along a closed line, at most MESH_STEP apart."""
    points = np.asarray(shapely.segmentize(line, MESH_STEP).coords)[:-1]
    return points[np.linalg.norm(points - np.roll(points, 1, 0), axis=1) > 0.01]


def plate_ring(region):
    """Points along a plate's edge, closer together at a step."""
    coarse = sampled_ring(region.exterior)
    near_steps = step_zone.buffer(0.3)
    points = []
    for p, q in zip(coarse, np.r_[coarse[1:], coarse[:1]]):
        if near_steps.intersects(LineString([p, q])):
            n = int(np.ceil(np.linalg.norm(q - p) / STATION_SPACING))
        else:
            n = 1
        points += list(p + (q - p) * (np.arange(n) / n)[:, None])
    return np.asarray(points)


EDGE_SLIVER = 0.01  # mm
domain_rings = [sampled_ring(floor_domain.exterior)]
mesh_input = []  # groups of points
mesh_edges = []  # edges between them
plate_of_input = []  # for each point: the plate whose edge it is on, or -1
rail_of_input = []  # for each point: the plate whose rail it is on, or -1


def add_to_mesh(points, kind, plate=-1, rail=-1):
    """Add points to the mesh: 'loose', or joined by edges into a closed 'ring' or an open 'chain'.
    """
    index = np.arange(len(points)) + sum(len(group) for group in mesh_input)
    mesh_input.append(points)
    if kind == 'ring':
        mesh_edges.append(np.c_[index, np.roll(index, -1)])
    elif kind == 'chain':
        mesh_edges.append(np.c_[index[:-1], index[1:]])
    plate_of_input.append(np.full(len(points), plate))
    rail_of_input.append(np.full(len(points), rail))


add_to_mesh(np.r_[free_xy, step_xy], 'loose')
for points in domain_rings:
    add_to_mesh(points, 'ring')
for i, region in enumerate(plate_regions):
    add_to_mesh(plate_ring(region), 'ring', plate=i)
for i, points in rails:
    add_to_mesh(points, 'chain', rail=i)
for run in runs_of(is_shared):
    if len(run) > 1:
        add_to_mesh(shell_ring[run], 'chain')
loose_count = len(mesh_input[0])
mesh_input = np.vstack(mesh_input)
plate_of_input = np.concatenate(plate_of_input)
rail_of_input = np.concatenate(rail_of_input)

floor_xy, floor_triangles, input_of, merged = constrained_delaunay(
    mesh_input, np.vstack(mesh_edges)
)
if (input_of < 0).any() or merged:
    inserted = floor_xy[input_of < 0]
    print('  inserted at', inserted.round(3).tolist())
    sys.exit('well floor cdt: %d inserted / %d merged vertices' % (len(inserted), merged))
floor_triangles = keep_inside(floor_xy, floor_triangles, input_of, loose_count, domain_rings)
used = np.unique(floor_triangles)
new_index = np.full(len(floor_xy), -1)
new_index[used] = np.arange(len(used))
floor_triangles = new_index[floor_triangles]
floor_xy = floor_xy[used]
input_of = input_of[used]
vertex_count = len(floor_xy)
vertex_points = xy_points(floor_xy)

# which plate each point and triangle belongs to
plate_of_vertex = plate_of_input[input_of]
rail_of_vertex = rail_of_input[input_of]
on_plate = plate_of_vertex >= 0
on_rail = rail_of_vertex >= 0
on_step = (input_of >= len(free_xy)) & (input_of < loose_count)
fixed = on_plate | on_step | on_rail
free = ~fixed
plate_of_triangle = np.full(len(floor_triangles), -1)
centres = floor_xy[floor_triangles].mean(1)
for i, region in enumerate(plate_regions):
    plate_of_triangle[in_region(region, centres)] = i
all_on_plate = (plate_of_vertex[floor_triangles] == plate_of_triangle[:, None]).all(1)
# the points along a plate's edge cut its corners a little: a sliver there is beside the plate, not on it
for k in np.nonzero((plate_of_triangle >= 0) & ~all_on_plate)[0]:
    if plate_regions[plate_of_triangle[k]].exterior.distance(Point(centres[k])) < EDGE_SLIVER:
        plate_of_triangle[k] = -1
if not ((plate_of_triangle < 0) | all_on_plate).all():
    sys.exit('plate triangle with a vertex off its plate')

fixed_z = np.where(on_plate, plane_z(np.maximum(plate_of_vertex, 0), floor_xy), 0.0)
fixed_z[on_step] = step_z[input_of[on_step] - len(free_xy)]
fixed_z[on_rail] = plane_z(rail_of_vertex[on_rail], floor_xy[on_rail])


# ---------------------------------------------------------------- floor heights
def corner_cotangent(a, b, c):
    """Cotangent of each triangle's angle at corner a."""
    u, v = floor_xy[b] - floor_xy[a], floor_xy[c] - floor_xy[a]
    cross = np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    return np.clip((u * v).sum(1) / np.maximum(cross, 1e-12), -50, 50)


def cotangent_laplacian():
    """The equations for the smoothest surface (the mesh's Laplace matrix)."""
    a, b, c = floor_triangles.T
    at_a, at_b, at_c = (
        corner_cotangent(a, b, c),
        corner_cotangent(b, c, a),
        corner_cotangent(c, a, b),
    )
    rows = np.r_[b, c, c, a, a, b]
    cols = np.r_[c, b, a, c, b, a]
    values = 0.5 * np.r_[at_a, at_a, at_b, at_b, at_c, at_c]
    weights = sparse.csr_matrix((values, (rows, cols)), shape=(vertex_count, vertex_count))
    return (sparse.diags(np.asarray(weights.sum(1)).ravel()) - weights).tocsr()


laplacian = cotangent_laplacian()
ramp_z = fixed_z.copy()
ramp_z[free] = spsolve(
    laplacian[free][:, free].tocsc(), -laplacian[free][:, fixed] @ fixed_z[fixed]
)
cap_z = np.full(vertex_count, np.inf)  # the floor stays below this
cap_z[free] = soft_cap_bottom(floor_xy[free])
floor_heights = ramp_z.copy()
free_index = np.nonzero(free)[0]


# ---- bending into the plates
# Near a plate, the floor bends into the plate's plane. A step that goes on behind a plate continues
# that plane, so there the floor bends into the step instead.
def carried_plane_edges():
    """The edges of those steps, as (key index, points)."""
    edges = []
    for S in STEPS:
        low, high = S['kl'][0], S['kh'][0]
        for key_id, s, is_high in (
            (low, zone_end(S), False),
            (high, S['s0'] - 0.6 * STATION_SPACING, True),
        ):
            i = key_ids.index(key_id)
            key = KEYS[i]
            points = section_points(S, s)
            hy = 9.0 * key['u']
            left, right = key_to_world(key, np.array([[-9.0, hy, 0.0], [9.0, hy, 0.0]]))[:, :2]
            back_middle = np.stack([left, right]).mean(0)
            backward = np.array([right[1] - left[1], left[0] - right[0]])
            backward *= np.sign(backward @ (back_middle - key['M'][:2, 3])) / np.linalg.norm(
                backward
            )
            behind = S['valid'] & np.isfinite(s) & ((points - back_middle) @ backward > 1e-3)
            if is_high:  # not where it was lowered to the case's top
                behind &= np.abs(S['zH0'] - plane_z(np.full(len(points), i), S['P'])) < 1e-6
            edges += [(i, points[run]) for run in runs_of(behind) if len(run) > 1]
    return edges


def ease_into_plates():
    """Ease the ramps into the plates."""
    xy = floor_xy[free_index]
    distances = plate_distances(xy)
    for i, points in rails + carried_plane_edges():
        distances[i] = np.minimum(distances[i], shapely.distance(LineString(points), xy_points(xy)))
    plate, _, d1, d2 = two_nearest(distances)
    width = np.minimum(FILLET_WIDTH, FILLET_GAP_SHARE * (d1 + d2))
    t = np.clip(d1 / np.maximum(width, 1e-9), 0, 1)
    plate_plane = plane_z(plate, xy)
    floor_heights[free_index] = plate_plane + (ramp_z[free_index] - plate_plane) * (
        1 - (1 - t) ** 2
    )


# ---- keycaps
# Keep the floor below the keycaps' space. Simply cutting it off at that height would leave a ragged
# line, so the two heights are blended.
CAP_ROUND = setting('CAPR', 1.0)


def keep_below_caps():
    """Lower the free floor where it would reach into the space of a keycap."""
    global floor_heights
    below_cap = free & np.isfinite(cap_z)
    floor_heights[below_cap] = soft_minimum(floor_heights[below_cap], cap_z[below_cap], CAP_ROUND)


ease_into_plates()
keep_below_caps()
floor_heights = np.maximum(np.minimum(floor_heights, cap_z), 0.5)


# ---------------------------------------------------------------- the B slope on the floor
# The floor near B takes the slope's shape (stage 07). First the slope itself, then the corner
# between B, c5r2 and c6r2. Then the points shared with the shell get exactly the shell's height.
x_v, y_v = floor_xy.T
edge_offset = slope_edge_offset(floor_xy)  # distance in x from the slope's edge, positive toward the thumbs
by_opening = shapely.distance(joined_opening, vertex_points) < 1.6
inside_opening = in_region(joined_opening, floor_xy)
corner_distance = np.hypot(x_v - corner_x, y_v - corner_y)
plain_z = floor_heights.copy()
mesh = mtri.Triangulation(floor_xy[:, 0], floor_xy[:, 1], floor_triangles)


def mesh_interpolator(z):
    """The floor's height at x, y (nan outside it)."""
    interpolate = mtri.LinearTriInterpolator(mesh, z)
    return lambda x, y: np.ma.filled(interpolate(x, y), np.nan)


# ---- the slope
# In front of the slope, the side edge of U2's plate is moved over to line up with the slope's edge.
EDGE_SHIFT_FROM_Y = setting('BSY0', -8.0)
SLOPE_FULL_Y = setting('BSY1', 6.5)
EDGE_SHIFT = setting('BSSH', 0.65)


def lay_slope():
    """Lay the slope beside the B key into the floor.

    It shall appear and end without an edge, so every change is multiplied by a "share" between 0
    and 1 that rises or falls smoothly (smootherstep) with y and with the distance to the slope's
    edge (offset). The numbers below are where those changes start and over how many mm they run.
    """
    area = free & by_opening & (edge_offset < 8.0) & (edge_offset > -7.0)
    area &= (x_v > 42) & (y_v > EDGE_SHIFT_FROM_Y) & (y_v < 20.5)
    xy, offset, y = floor_xy[area], edge_offset[area], y_v[area]

    # U2's side edge, moved
    shift = EDGE_SHIFT * smootherstep((y - EDGE_SHIFT_FROM_Y) / (6.0 - EDGE_SHIFT_FROM_Y))
    shift = shift * (1 - smootherstep((-offset - 0.8) / 4.0))
    shift = shift * (1 - smootherstep((offset - 1.0) / 1.0)) * (y < 9)
    over_u2 = mesh_interpolator(floor_heights - u2_plate_z(floor_xy))
    shifted = over_u2(xy[:, 0] + shift, xy[:, 1]) + u2_plate_z(xy)
    floor = np.where(
        np.isnan(shifted), floor_heights[area], np.maximum(shifted, floor_heights[area])
    )

    # along B: B's plate, extended to the opening's edge
    along_b = smootherstep((y - 8.0) / 2.5) * (1 - smootherstep((y - 16.0) / 2.5)) * (offset < 0)
    floor = floor + along_b * (b_plate_z(xy) - floor)

    # the slope on top of that
    lowered_floor = floor - 0.4 * smootherstep((offset + 2.4) / 1.4) * (offset < 0.6)
    slope = soft_max(b_slope_deck(xy), lowered_floor, LANDING_ROUND)
    slope = np.where(offset > -1.0, np.minimum(slope, np.maximum(u2_plate_z(xy), floor)), slope)
    share = smootherstep((y - SLOPE_FULL_Y + 6.5) / 6.5)
    share = share * (1 - smootherstep((y - 16.0) / 2.5)) * (1 - smootherstep(offset / 7.0))
    floor_heights[area] = floor + share * (slope - floor)


lay_slope()

# ---- the corner of B, c5r2 and c6r2
# The step between c5 and c6 ends here. It runs on under the rounded end of column c6, and the whole
# corner is smoothed as one sheet (fair_corner, stage 07).
CORNER_SOFTNESS = setting('BSFS', 0.35)
STEP_SOFTENS = setting('BSTP', 1.7)  # the step gets softer from this far before its end
# next to the shell the corner is softer, so that no crease shows there
JOIN_WIDTH = setting('BSJW', 1.2)
JOIN_SOFTNESS = setting('BSJL', 0.6)

step_end = on_step & (corner_distance < CORNER_RADIUS + 1.0)
if not step_end.any():
    sys.exit(
        'there is no step left between c5r2 and c6r2, which the case needs: use a larger c6_counter_roll in [layout]'
    )
step_end_y = y_v[step_end].min()
c5_edge_x = plate_corners('c5r2')[1][0]


def step_cross_section():
    """Where a point is between the step's foot (0) and top (1), in x."""
    front = floor_xy[step_end & (y_v < step_end_y + 0.3)]
    front_z = floor_heights[step_end & (y_v < step_end_y + 0.3)]
    low, high = plate_z(KEY['c5r2'], front.T), plate_z(KEY['c6r2'], front.T)
    table = np.c_[front[:, 0], (front_z - low) / (high - low)]
    table = table[np.argsort(table[:, 0])]
    bins = np.unique((table[:, 0] / 0.05).round()) * 0.05
    near_bin = [np.abs(table[:, 0] - x) < 0.05 for x in bins]
    table = np.array([table[near].mean(0) for near in near_bin if near.any()])
    table = np.r_[[[table[0, 0] - 0.15, 0.0]], table, [[table[-1, 0] + 0.15, 1.0]]]
    table = table[np.r_[True, np.diff(table[:, 0]) > 1e-3]]
    share = PchipInterpolator(table[:, 0], table[:, 1])
    return lambda x: share(np.clip(x, table[0, 0], table[-1, 0]))


step_share_at = step_cross_section()
plain_floor = mesh_interpolator(plain_z)
sloped_floor = mesh_interpolator(floor_heights)


def carried_step(Q):
    """The corner's rough shape, with the step running on."""
    x, y = Q.T
    gap_x = c5_edge_x - 0.12
    gap_floor = plain_floor(np.minimum(x, gap_x), np.clip(y, corner_y - 4, step_end_y))
    plate_side = corner_low_side(Q)
    carried_gap = gap_floor + 0.65 * np.maximum(x - gap_x, 0)
    low = np.where(np.isnan(gap_floor) | (y > step_end_y), plate_side, carried_gap)
    return corner_guide(Q, step_share_at(x), low)


def on_built_step(Q, from_y):
    """Which points are on the step behind from_y, and the floor's height at all points."""
    z = sloped_floor(Q[:, 0], Q[:, 1])
    return in_region(step_zone, Q) & (Q[:, 1] > from_y) & ~np.isnan(z), z


def floor_corner_guide(Q):
    z = carried_step(Q)
    built, built_z = on_built_step(Q, step_end_y)
    z[built] = built_z[built]
    return z


def floor_corner_given(Q):
    """The heights that the corner must meet: those of the plates, the step and the shell."""
    given, z = np.zeros(len(Q), bool), np.zeros(len(Q))
    for key_id in ('c5r3', 'c5r2', 'c6r2'):
        inside = in_region(plate_regions[key_ids.index(key_id)], Q)
        given |= inside
        z[inside] = plate_z(KEY[key_id], Q[inside].T)
    built, built_z = on_built_step(Q, step_end_y + STEP_SOFTENS)
    z[built] = built_z[built]
    given |= built
    on_shell = ~given & ~in_region(joined_opening, Q) & (corner_weight(Q) > 0.02)
    z[on_shell] = b_slope_top(Q[on_shell], top_spline.ev(Q[on_shell, 1], Q[on_shell, 0]))
    return given | on_shell, z


def floor_corner_softness(Q):
    """How soft the corner is at each point."""
    from_wall = shapely.distance(joined_opening.exterior, xy_points(Q))
    at_join = (1 - smootherstep(from_wall / JOIN_WIDTH)) * smootherstep(
        (step_end_y + 0.5 - Q[:, 1]) / 1.0
    )
    base = CORNER_SOFTNESS * smootherstep(
        (step_end_y + STEP_SOFTENS - Q[:, 1]) / (STEP_SOFTENS + 2.0)
    )
    return base + at_join * np.maximum(JOIN_SOFTNESS - base, 0)


def lay_corner():
    """Blend the floor around the corner into one smooth sheet.

    share says how much of the sheet is taken at each floor vertex: 0 leaves the floor as it is.
    """
    sheet = fair_corner(floor_corner_guide, floor_corner_given, 0.05, floor_corner_softness)
    weight = corner_weight(floor_xy)
    in_corner = free & (weight > 0) & ~in_region(step_zone, floor_xy) & (edge_offset < 0)
    near_step = shapely.distance(step_zone, vertex_points) < 1.0
    softened_step = (on_step | free) & in_region(step_zone.buffer(0.02), floor_xy)
    softened_step &= (corner_distance < CORNER_RADIUS + 1.0) & (y_v < step_end_y + STEP_SOFTENS)
    area = in_corner | softened_step
    near_step |= softened_step
    # the gap between B and c5r2 keeps the floor it had
    past_plates = smootherstep((x_v - c5_edge_x + 0.1) / 0.35)
    fade_in = smootherstep((step_end_y + STEP_SOFTENS - y_v) / STEP_SOFTENS)
    along_step = softened_step | (near_step & (y_v > step_end_y))
    share = np.maximum(weight, 1.0 * near_step) * np.maximum(past_plates, 1.0 * softened_step)
    share = share * np.where(along_step, fade_in, 1.0)
    floor_heights[area] += share[area] * (sheet.ev(y_v[area], x_v[area]) - floor_heights[area])


lay_corner()

# ---- meeting the shell
# the change that makes the floor meet the shell fades out over this width
MATCH_WIDTH = setting('BSM', 1.2)
# x distances from c6r2's corner
STRIP_FROM, STRIP_FULL = setting('BSW0', 0.5), setting('BSW1', 2.5)
WALL_START = setting('BSWS', 0.25)
ring_vertex = cKDTree(floor_xy).query(shared_xy)[1]
near_shell = free & by_opening & (edge_offset < 8.5) & (y_v > 4) & (y_v < 21)


def shell_above_floor():
    """How much higher the shell is than the floor at the shared points."""
    return top_height(shared_xy) - OPENING_ROUND - floor_heights[ring_vertex]


def match_ring():
    """Move the floor onto the shell at the shared ring points."""
    before = floor_heights.copy()
    difference = shell_above_floor()
    from_ring, nearest_ring = cKDTree(shared_xy).query(floor_xy[near_shell])
    from_plates = shapely.distance(all_plates, vertex_points[near_shell])
    fade = 1 - smootherstep(from_ring / MATCH_WIDTH)
    fade = fade * np.clip(from_plates / np.maximum(from_plates + from_ring, 1e-6), 0, 1)
    fade = np.where(from_ring < 1e-3, 1.0, fade)
    floor_heights[near_shell] += fade * difference[nearest_ring]

    # in the corner, spread the change smoothly up to the plates
    at_ring = np.zeros(vertex_count, bool)
    at_ring[ring_vertex] = True
    spread = free & ~at_ring & inside_opening & (edge_offset < -0.5)
    spread &= (x_v > 43.5) & (y_v > 15.5) & (y_v < 21.4)
    change = np.zeros(vertex_count)
    change[at_ring] = (floor_heights - before)[at_ring]
    change[spread] = spsolve(
        laplacian[spread][:, spread].tocsc(), -laplacian[spread][:, ~spread] @ change[~spread]
    )
    floor_heights[spread] = before[spread] + change[spread]


def flatten_c6r2_strip():
    """Make the strip in front of c6r2 as flat as its plate, right up to the opening's wall."""
    front_left, front_right = plate_corners('c6r2')[:2]
    dx = x_v - front_left[0]
    share = smootherstep((dx - STRIP_FROM) / (STRIP_FULL - STRIP_FROM))
    share = share * (1 - smootherstep((dx - 8.0) / 5.0))
    strip = free & ~on_step & (share > 0)
    strip &= (y_v < front_right[1]) & (y_v > front_left[1] - 1.6)
    strip &= inside_opening | (shapely.distance(joined_opening, vertex_points) < 0.1)
    floor_heights[strip] += share[strip] * (
        plate_z(KEY['c6r2'], floor_xy[strip].T) - floor_heights[strip]
    )


def meet_wall_start():
    """Where the wall in front of c6r2 begins, let the floor gradually part from the shell."""
    at_start = (shared_xy[:, 0] > corner_x) & (shared_xy[:, 0] < corner_x + 5)
    at_start &= shared_xy[:, 1] > corner_y - 2.5
    wall = shell_above_floor()[at_start]
    move = wall * (1 - smootherstep(wall / WALL_START))
    wall_x = shared_xy[at_start, 0]
    order = np.argsort(wall_x)
    area = free & ~on_step & (corner_distance < 6.0) & (y_v > corner_y - 2.5) & (x_v > corner_x)
    from_wall = shapely.distance(joined_opening.exterior, vertex_points[area])
    floor_heights[area] += (1 - smootherstep(from_wall / 0.9)) * np.interp(
        x_v[area], wall_x[order], move[order], 0, 0
    )


match_ring()
flatten_c6r2_strip()
meet_wall_start()


# ---- boards
# A ramp between keys of different heights can pass close over the higher key's board edge or over a
# bend between the two, and so can the slope and the corner above. Last, the free floor is made to
# stay SKIN_MIN above every board, socket and bend, as stage 13's fit check measures them: a ball of
# SKIN_MIN + PART_COVER around each of their points stays under the floor's points. Where it does not,
# the flat triangles between the points must keep that too: a point that is above the balls grown by
# its longest edge is, and so is every triangle with such corners. The floor is raised that far by the
# smoothest lift that does it, and nothing at the plates, steps and rails: as the free floor itself was
# made (the mesh's Laplace equations, here with the shortfall as a floor under the lift). Never into a
# keycap's space.
def part_floor(reach):
    """The height that the free floor keeps above to stay reach from the parts, at each point (-1000: no
    part near). reach: one for all points, or one for each."""
    points = all_part_samples()
    least = np.full(vertex_count, -1e3)
    xy = floor_xy[free_index]
    reach = np.broadcast_to(reach, vertex_count)[free_index]
    for k, near in enumerate(cKDTree(points[:, :2]).query_ball_point(xy, reach)):
        if near:
            p = points[near]
            rise = np.sqrt(np.maximum(reach[k] ** 2 - ((p[:, :2] - xy[k]) ** 2).sum(1), 0.0))
            least[free_index[k]] = np.max(p[:, 2] + rise)
    return least


def smoothest_lift(shortfall):
    """The smoothest lift of the free floor that is at least shortfall at each point, 0 at the fixed ones:
    the Laplace equations with the points where it is held up at their shortfall, found by adding the points
    that end up short and freeing those that pull the lift down (an active set).
    """
    lift = np.zeros(vertex_count)
    held = free & (shortfall > 0)
    for _ in range(30):
        loose = free & ~held
        lift[:] = 0.0
        lift[held] = shortfall[held]
        lift[loose] = spsolve(laplacian[loose][:, loose].tocsc(), -laplacian[loose][:, held] @ shortfall[held])
        pull = laplacian @ lift  # > 0: the point holds the lift up
        now_held = (held & (pull > 0)) | (loose & (lift < shortfall - 1e-9))
        if (now_held == held).all():
            break
        held = now_held
    return lift


unraised = floor_heights.copy()
if (free & (part_floor(SKIN_MIN + PART_COVER) > floor_heights)).any():
    edges = np.r_[floor_triangles[:, [0, 1]], floor_triangles[:, [1, 2]], floor_triangles[:, [2, 0]]]
    longest_edge = np.zeros(vertex_count)
    for end in (0, 1):
        np.maximum.at(longest_edge, edges[:, end], np.linalg.norm(np.diff(floor_xy[edges], axis=1)[:, 0], axis=1))
    shortfall = np.where(free, part_floor(SKIN_MIN + PART_COVER + longest_edge) - floor_heights, 0.0)
    lift = smoothest_lift(shortfall)
    raised_floor = lift > 1e-6
    floor_heights[raised_floor] = np.minimum(unraised[raised_floor] + lift[raised_floor], cap_z[raised_floor])
    print(
        '  floor raised over the boards at %d points (%d short), by up to %.2f mm'
        % (raised_floor.sum(), (shortfall > 0).sum(), np.max(floor_heights - unraised))
    )


# ---------------------------------------------------------------- the floor as a solid
def build_floor_solid():
    """Close the floor into a solid, with walls at its edge and a flat bottom."""
    edges = np.r_[
        floor_triangles[:, [0, 1]], floor_triangles[:, [1, 2]], floor_triangles[:, [2, 0]]
    ]
    _, edge_id, uses = np.unique(np.sort(edges, 1), axis=0, return_inverse=True, return_counts=True)
    a, b = edges[uses[edge_id.ravel()] == 1].T  # edges with a triangle on one side only
    if (uses > 2).any() or len(a) != sum(len(r) for r in domain_rings):
        sys.exit('well floor mesh is not a clean disc with holes')
    n = vertex_count
    vertices = np.r_[np.c_[floor_xy, floor_heights], np.c_[floor_xy, np.zeros(n)]]
    walls = np.r_[np.c_[b, a, a + n], np.c_[b, a + n, b + n]]
    return solid_from_mesh(vertices, np.r_[floor_triangles, floor_triangles[:, ::-1] + n, walls])


floor_solid = build_floor_solid()
# ---------------------------------------------------------------- the shell with the floor in it
# The shell's wall follows the opening's edge only to within a few microns. Anything that ends
# exactly at the edge would leave paper-thin films. So what is added reaches WALL_EPSILON into the
# wall, and what is cut reaches WALL_EPSILON into the opening.
wall_deviation = Polygon(sample_ring(joined_opening, EDGE_STEP)).hausdorff_distance(joined_opening)
print(
    '  shell wall vs openM: max deviation %.4f mm, faces kept EPSW %.2f mm off it'
    % (wall_deviation, WALL_EPSILON)
)
if wall_deviation > WALL_EPSILON / 2:
    sys.exit('shell wall deviates %.3f mm from openM: raise EPSW' % wall_deviation)
grown_opening = joined_opening.buffer(WALL_EPSILON, join_style=1)
shell = shell + (prism(grown_opening, -1, 300) ^ floor_solid)


# ---------------------------------------------------------------- space for the controller
# The controller board is larger than the box that shaped the outline, so it needs some more room.
# Nothing is cut here: the later stages keep out of this room.
board_yaw = np.radians(-6.0)
board_strip = np.array([np.cos(board_yaw), np.sin(board_yaw)]) * setting('CTRL_EXT', 12.5)
controller_room = unary_union(
    [controller_box, shapely.affinity.translate(controller_box, -board_strip[0], -board_strip[1])]
).convex_hull
controller_room_top = max(controller_box_z1, setting('CTRL_TOP', 23.3))


# ---------------------------------------------------------------- switch cavities and holders
# The hole for a switch is a box, 13 mm deep, tilted with the plate. It must not cut into the floor
# of the next key, so only the part straight below its own plate counts.
def switch_cavity(index):
    """The space to cut out below a key's plate for its switch."""
    key = KEYS[index]
    half_length = 9.0 * key['u']
    box = m3.Manifold.cube([18 - 0.04, 2 * half_length - 0.04, 13.01])
    box = box.translate([-9 + 0.02, -half_length + 0.02, -13.0]).transform(key['M'][:3, :4])
    return box ^ prism(own_plate(index), -50, 300)


def load_holders():
    """Read the switch holders from the CAD file."""
    holders = []
    for solid in bd.import_step(data_path('holders_L.step')).solids():
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'h.stl')
            bd.export_stl(solid, path, tolerance=0.01, angular_tolerance=0.2)
            holder = trimesh.load(path)
        holder.merge_vertices()
        holders.append(solid_from_mesh(holder.vertices, holder.faces))
    return holders


def clip_holder(holder, open_well):
    """A holder without the parts that would stand out of the floor beside its own plate.

    A holder reaches 4.7 mm below its plate. Under a steep plate that would come out of the floor
    beside it.
    """
    centre = np.asarray(holder.bounding_box()).reshape(2, 3).mean(0)
    index = int(np.argmin([plate.distance(Point(centre[:2])) for plate in plate_footprints]))
    clipped = holder - (open_well - prism(own_plate(index, WALL_EPSILON), -50, 300))
    pieces = [piece for piece in clipped.decompose() if piece.volume() > 0.01]
    return m3.Manifold.batch_boolean(pieces or [m3.Manifold()], m3.OpType.Add)


def switch_rooms(open_well):
    """The space for the switches themselves, inside their holders.

    The cavities stop straight below the edge of the plate. Under a steep plate, that leaves a wedge of
    the case in the way of the switch. This clears it, but leaves SWITCH_ROOM_WALL to every visible face.
    """
    rooms = []
    for key in KEYS:
        room = m3.Manifold.cube([14.1, 14.1, 5.0]).translate([-7.05, -7.05, -5.0])
        rooms.append(room.transform(key['M'][:3, :4]))
    rooms = m3.Manifold.batch_boolean(rooms, m3.OpType.Add)
    for direction in np.ndindex(3, 3, 3):
        shift = np.array(direction) - 1.0
        if shift.any():
            rooms = rooms - open_well.translate(list(SWITCH_ROOM_WALL * shift / np.linalg.norm(shift)))
    return rooms


switch_cavities = [switch_cavity(i) for i in range(len(KEYS))]
open_well = prism(grown_opening, -50, 300) - floor_solid.translate([0, 0, -WALL_EPSILON])
body = shell - m3.Manifold.batch_boolean(switch_cavities + [switch_rooms(open_well)], m3.OpType.Add)
holders = load_holders()
clipped_holders = [clip_holder(holder, open_well) for holder in holders]
body = m3.Manifold.batch_boolean([body] + clipped_holders, m3.OpType.Add)
