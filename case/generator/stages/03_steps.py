"""Stage 03: the steps between key columns, and the openings.

Neighbouring key columns sit at different heights. Where they differ by MIN_STEP_HEIGHT or more,
there is a step: a wall, the "face", that drops from the high column to the low one, with a rounded
edge at its top and its foot. The same rule makes all the steps:

  chain      a line along the side of the high column's plates, from back to front. It also goes on
             straight back behind the number row; that part is called the band.
  stations   points along the chain, STATION_SPACING apart
  section    the shape of the step if you cut across it at a station: the high plate, a round, the
             face, a round, the low plate. Its formulas are in ../step_profile.py.

Positions in a section are given by s, the distance from the chain toward the low column. The face
must start far enough out to cover the high column's board, but not so far that it touches the low
column's keycaps.

A step is a dict of arrays, with one value per station. Stage 09, which builds the floor from the
sections, explains most of them. These are used only here and in case/checks/gates.py:
  ok, dz              whether the section meets the low column; the face's height
  need, cap           least and greatest s of the face's top
  lo_raw, up_raw      the same, with room for the rounds
  lom                 the s chosen for the whole step
  capm, shl           the gap to the keycaps; s of the high column's switch holes
  nband, pull, btilt  the band: number of stations; s where it starts, and how much s changes along it
  bneed               the least s in the band, to cover the board
  lam0, lamc, sgx     lean of the face; lean of the column; which side faces the low column

Takes:    the column openings (01), the keys, the left boards' pieces (02).
Provides: STEPS, step_walls             the steps; their walls behind the number row
          section_geometry, step_profile (from step_profile.py), step_samples, zone_end,
          running_envelope, bend_along, spread_moves
                                        for stage 09
          all_part_samples              points on the boards, sockets, bends and connectors, for stages
                                        07 and 09
          FLEX_CLEARANCE, BEND_REACH, grown_board, contacts, bend_hull
                                        the boards' clearance and bends, for stage 11
          connectors, connector_room    the connectors; the room for one (stage 11 makes them)
          part_movers                   the settings that move the parts of some keys up or down
          MIN_STEP_HEIGHT, STEP_ROUND, STATION_SPACING, FACE_MOVE_SPREAD, FACE_BEND, MERGE_DISTANCE,
          STEP_CAP_GAP, STEP_EPSILON, LIMIT_SMOOTHING
                                        dimensions, see below
          main_opening                  the opening of the main well
          PINKY_BRIDGE, PINKY_ARCS      the case between c0r1 / c1r1 and c0r0 / c1r0 moved back
                                        (layout.pinky_number_row_back), and its arcs along c0 and c1 (None:
                                        no bridge); plate_edge_z, for its heights in stage 06
          thumb_opening                 the thumbs' opening, outside the main well
          thumb_hull_opening            the thumbs' opening with the part inside the main well
          SLOPE_U2, U2_EXTENSION        U2, moved next to B if it is farther out; how far it was moved
          joined_opening                both openings, joined into one
          straight_c6_opening           column c6's opening with its straight edges
          straight_c6_main_opening      the main opening with those edges
          number_row_back_y(x)          a curve just behind the number row
          number_row_x0, number_row_x1  where it starts and ends
          past_c1_x                     x just past column c1
"""

from collections import namedtuple

from scipy.ndimage import maximum_filter1d, minimum_filter1d
from scipy.optimize import linprog
from step_profile import section_geometry, section_rounds, step_profile

MIN_STEP_HEIGHT = setting('STEPDZ', 1.0)
STEP_ROUND = setting('STEPR', 1.0)  # radius of the rounds
STATION_SPACING = setting('STEPRES', 0.1)
ROUND_SAMPLING_DEG = setting('STEPDEG', 7.5)  # the rounds have a point every so many degrees
FACE_MOVE_SPREAD = setting('STEPMVW', 2.0)
FACE_BEND = setting('STEPKAP', 0.08)  # the most the face's top bends along the step: 1/mm, where it is moved
MERGE_DISTANCE = setting('STEPDUP', 0.01)  # samples closer than this are merged
MIN_FACE_LEAN = setting('STEPLEAN', 0.035)  # the least a face leans: mm out per mm down
STEP_CAP_GAP = setting('STEPCAPM', 0.3)  # gap to the low column's keycaps
STEP_EPSILON = setting('EPSW', 0.05)  # the same, where the high column's board needs the room
LIMIT_SMOOTHING = setting('STEPWIN', 2.0)  # mm: limits along the chain are smoothed over this length
HOLE_RIM = setting('STEPRIM', 1.05)  # material around the high column's switch holes
HOLE_HALF_WIDTH = setting('STEPHOLE', 7.0)  # half width of a switch hole
HOLDER_DEPTH = setting('STEPHD', 4.7)  # depth of a switch holder
HOLE_CLEARANCE = setting('STEPHCL', 0.1)  # gap from the top round to a switch hole
SWITCH_HALF = 8.98  # half width of the switch space below the holder
# thickness of the case over the high column's boards; GRID_ALLOWANCE allows for the coarse grid
GRID_ALLOWANCE = setting('STEPM', setting('RES', 0.3) * np.sqrt(2))
BOARD_COVER = SKIN_MIN + SKIN_BOARD_GAP + GRID_ALLOWANCE
# the band covers the board with at least this much of that allowance: its line bends into the well's
BAND_COVER = min(setting('STEPBCOV', 0.08), GRID_ALLOWANCE)
PART_COVER = setting('STEPPCOV', 0.05)  # more than SKIN_MIN over the parts, for the floor's mesh
WINDOW = max(int(round(LIMIT_SMOOTHING / STATION_SPACING)), 1)  # LIMIT_SMOOTHING as a number of stations
NO_LIMIT = 9.0  # mm; stands for "unlimited"


# ---------------------------------------------------------------- a section
def step_samples(S, i):
    """The values of s at which the floor gets mesh points, in one station's section."""
    names = ('zH0', 'gH', 'zLw', 'gL', 'w', 'st', 'lam', 'rT', 'rB')
    zH0, gH, zLw, gL, w, st, lam, rT, rB = (float(S[name][i]) for name in names)
    geometry = section_geometry(*(np.array([v]) for v in (zH0, gH, zLw, gL, w, st, lam)))
    top_z, _, foot_s, top_turn, foot_turn = (float(v[0]) for v in geometry[:5])
    top_start, top_end, foot_start, foot_end = section_rounds(
        gH, gL, st, lam, rT, rB, foot_s, top_turn, foot_turn
    )
    high_len, face_len, low_len = np.sqrt(1 + gH**2), np.sqrt(1 + lam**2), np.sqrt(1 + gL**2)

    def round_samples(centre_s, radius, angle0, angle1):
        """Points at even angles on a circle, its ends left out."""
        n = max(int(np.ceil(abs(angle1 - angle0) / np.radians(ROUND_SAMPLING_DEG))), 1)
        return list(centre_s + radius * np.cos(np.linspace(angle0, angle1, n + 1)[1:-1]))

    def face_rows():
        """Rows of points on the face, at the same heights in all stations: they connect as level lines."""
        spacing = np.clip(lam * setting('STEPFZ', 0.7), 0.025, STATION_SPACING) / lam
        margin = max(0.3 * spacing, 1.2 * MERGE_DISTANCE / lam)
        high_z, low_z = top_z - (top_end - st) / lam, top_z - (foot_start - st) / lam
        # rows counted from the key lift, so lifted keys get the same rows, only higher
        first = np.ceil((low_z - KEY_LIFT + margin) / spacing)
        last = np.floor((high_z - KEY_LIFT - margin) / spacing)
        z = np.arange(first, last + 1) * spacing + KEY_LIFT
        return list(st + lam * (top_z - z))

    start = S['s0'][i]
    end = w
    if S.get('ext') is not None and S['ext'][i]:
        end = max(w, foot_s + STEP_ROUND)  # as in zone_end
    s = list(np.arange(start, top_start, STATION_SPACING)) + [top_start]
    if rT > 1e-3:
        # angles, seen from the round's centre, at which it touches the high plane and the face
        angles = np.arctan2(1 / high_len, -gH / high_len), np.arctan2(lam / face_len, 1 / face_len)
        s += round_samples(top_start + rT * gH / high_len, rT, *angles)
    s += [top_end, foot_start] + face_rows()
    if rB > 1e-3:
        # the same for the face and the low plane
        angles = np.arctan2(-lam / face_len, -1 / face_len), np.arctan2(-1 / low_len, gL / low_len)
        s += round_samples(foot_end - rB * gL / low_len, rB, *angles)
    s += [foot_end] + list(np.arange(foot_end + STATION_SPACING, end - 0.5 * STATION_SPACING, STATION_SPACING))

    s = np.sort(np.asarray(s))
    s = s[(s > start - 1e-9) & (s < end - 0.4 * STATION_SPACING)]
    if len(s):
        far_from_previous = np.r_[True, np.diff(s) > MERGE_DISTANCE]
        s = s[far_from_previous]
    return s


def zone_end(S):
    """Up to which s the floor follows the step: to the low plate's edge. Behind the number row there
    is no low plate, so it goes STEP_ROUND past the face's foot.
    """
    end = S['w']
    if S.get('ext') is not None:
        names = ('zH0', 'gH', 'zLw', 'gL', 'w', 'st', 'lam')
        foot_s = section_geometry(*(S[name] for name in names))[2]
        end = np.where(S['ext'], np.maximum(S['w'], foot_s + STEP_ROUND), S['w'])
    return end


# ---------------------------------------------------------------- helpers
def running_envelope(values, n, kind, sigma=None):
    """Highest ('max') or lowest ('min') of each value and its n neighbours on both sides, smoothed."""
    run = maximum_filter1d if kind == 'max' else minimum_filter1d
    envelope = run(values, size=2 * n + 1, mode='nearest')
    return gaussian_filter1d(
        envelope, max(n / 3.0 if sigma is None else sigma, 0.5), mode='nearest'
    )


def bend_along(values, along):
    """The most that values bend along the step: their second derivative, per mm of the stations' distance along it."""
    slope = np.diff(values) / np.maximum(np.diff(along), 1e-9)
    middle = 0.5 * (along[1:] + along[:-1])
    return np.max(np.abs(np.diff(slope) / np.maximum(np.diff(middle), 1e-9)), initial=0.0)


def spread_moves(moved, along):
    """How far each station's face moves, as the stations that must move pull their neighbours along, over
    FACE_MOVE_SPREAD; farther where a large move would otherwise bend the face's top more than FACE_BEND.
    """
    reach = FACE_MOVE_SPREAD / STATION_SPACING
    spread = running_envelope(moved, int(round(reach)), 'max')
    bend = bend_along(spread, along)
    if bend > FACE_BEND:
        # the same shape, longer (its bend goes down with the square of its length), and spread by distance along
        # the step: near its ends the stations are closer together
        even = np.arange(0.0, along[-1] + STATION_SPACING, STATION_SPACING)
        on_even = np.interp(even, along, moved)
        spread = np.interp(along, even, running_envelope(on_even, int(round(reach * np.sqrt(bend / FACE_BEND))), 'max'))
    return spread


def back_edge(region):
    """The edge of an opening that faces the back: a point on it, its direction, its normal."""
    corners = np.asarray(orient(region, 1.0).exterior.coords)
    edges = np.diff(corners, axis=0)
    # an edge's direction turned right by 90 degrees points out of the opening
    normals = np.c_[edges[:, 1], -edges[:, 0]] / np.linalg.norm(edges, axis=1)[:, None]
    j = int(np.argmax(normals[:, 1]))
    return corners[j], edges[j] / np.linalg.norm(edges[j]), normals[j]


def plane_gradient(key):
    """dz/dx and dz/dy of a key's plate."""
    n = key['M'][:3, 2]
    return np.array([-n[0] / n[2], -n[1] / n[2]])


def plane_height(key, points):
    c = key['M'][:3, 3]
    return c[2] + (np.asarray(points, float)[..., :2] - c[:2]) @ plane_gradient(key)


def column_centre(column):
    return np.mean([KEY[i]['M'][:2, 3] for i in COLUMN_IDS[column]], 0)


def facing_side(key, toward):
    """Which side of a key faces a point: +1 or -1 in the key's x."""
    return np.sign((toward - key['M'][:2, 3]) @ key['M'][:2, 0])


# ---------------------------------------------------------------- the pinky bridge
# With layout.pinky_number_row_back, c0r0 and c1r0 sit further back than the rest of their columns. The gap
# between their caps and those of c0r1 / c1r1 is then case top, not opening: a bridge from the case's outer side to
# column c2. Its edges are lips, rounded as any other; stage 06 gives them and its top their heights. The r1 openings
# stay what they are for any key. Toward c2 it ends along one straight line along column c2, touching c2's
# caps beside it.
# Its top (stage 06) is, along each pinky column, an arc with the column's own curvature (the circle through its
# plate centres r1..r4), rising from the lip r1 has at its back edge (A: its plate + the side rim, the lip rule of
# stage 05) through the lip that would cover r0's switch at the front of r0's cap (r0's plate at its front edge + the
# side rim). It goes on rising under r0's cap until it comes CAP_CLEARANCE from r0's pressed keycap: there the bridge
# ends, and drops into r0's opening. Between the centres of c0 and c1 both the heights and that end go from c0's to
# c1's, so the top, its back edge and the drop have no step between the columns. With RIM_LIFT, stage 06 raises the
# arc's start as the lip beside it, keeping its end.
# A bridge needs a gap between the caps of r1 and r0, and room for the rounds of its two edges and BRIDGE_LEAST_TOP
# between them, along both columns. With less (c0r0 and c1r0 moved back only a little), there is no bridge: the gap
# stays part of the opening, as between any two keys.
# The arcs come first: with a bridge, the steps along c0 and c1 curve over it (Chain). Its outline comes after the
# openings, below.
BRIDGE_LEAST_TOP = setting('BRIDGETOP', 1.0)  # mm
BRIDGE_ROUND = setting('RL', 1.5)  # the rounds of its edges (stage 04's OPENING_ROUND)
BRIDGE_FRONT_OFFSET = setting('BRIDGEDA', 0.0)  # mm added to A
BRIDGE_BACK_OFFSET = setting('BRIDGEDB', 0.0)  # mm added to the arc's height at the front of r0's cap
BRIDGE_RADIUS = setting('BRIDGER', 0.0)  # mm, the arc's radius; 0: the column's
BRIDGE_RIM = setting('RIM_S', 4.5)  # the side rim above a plate (stage 05's RIM_SIDES)
with open(data_path('layout.json')) as f:
    NUMBER_ROW_BACK = float(json.load(f).get('PINKY_NUMBER_ROW_BACK', 0.0))  # how far c0r0 and c1r0 moved back


def column_radius(c):
    """Radius of the circle through the plate centres of c's rows 1..4, seen from the side."""
    yz = np.array([KEY[f'c{c}r{r}']['M'][1:3, 3] for r in (1, 2, 3, 4)])
    centre_y, centre_z, k = np.linalg.lstsq(np.c_[2 * yz, np.ones(4)], (yz**2).sum(1), rcond=None)[0]
    return float(np.sqrt(k + centre_y**2 + centre_z**2))


def edge_y(outline, x, back):
    """y of an outline's back (or front) edge at x."""
    cut = LineString([(x, -1e3), (x, 1e3)]).intersection(outline)
    return cut.bounds[3] if back else cut.bounds[1]


def plate_edge_z(key, local_y, x):
    """Height of a key's plate along its edge at local_y (key axes), at x."""
    ends = key_to_world(key, np.array([[-9.0, local_y, 0.0], [9.0, local_y, 0.0]]))
    return ends[0, 2] + (x - ends[0, 0]) * (ends[1, 2] - ends[0, 2]) / (ends[1, 0] - ends[0, 0])


def pressed_cap_distance(key, y, z):
    """Distance, in the column's side view, from a point to the space of a key's pressed cap."""
    high_y, (low_z, high_z) = (19 * key['u'] - 1) / 2, (1.0, CAP_TOP)  # as stage 09's cap_box_sides
    low_y = -high_y
    d = np.array([0.0, y - key['M'][1, 3], z - key['M'][2, 3]])
    u, v = d @ key['M'][:3, 1], d @ key['M'][:3, 2]
    return float(np.hypot(max(low_y - u, 0, u - high_y), max(low_z - v, 0, v - high_z)))


def arc_centre(start, through, radius):
    """Centre (y, z) of the circle of a radius, curving up, from start (y, z) through a point behind it."""
    start, through = np.asarray(start, float), np.asarray(through, float)
    half = np.linalg.norm(through - start) / 2
    up = np.array([start[1] - through[1], through[0] - start[0]]) / (2 * half)
    return (start + through) / 2 + up * np.sqrt(radius**2 - half**2)


def column_arc(c):
    """The bridge's arc along column c, at its centre x: where it starts and ends, its heights there, its circle."""
    r1, r0 = KEY[f'c{c}r1'], KEY[f'c{c}r0']
    x = (r1['M'][0, 3] + r0['M'][0, 3]) / 2
    y_a, y_cap = edge_y(CAP_OUTLINES[r1['id']], x, True), edge_y(CAP_OUTLINES[r0['id']], x, False)
    a = plate_z(r1, (x, y_a)) + BRIDGE_RIM + BRIDGE_FRONT_OFFSET
    z_cap = plate_edge_z(r0, -(19 * r0['u'] - 1) / 2, x) + BRIDGE_RIM + BRIDGE_BACK_OFFSET
    radius = BRIDGE_RADIUS or column_radius(c)
    centre = arc_centre((y_a, a), (y_cap, z_cap), radius)
    ys = np.arange(y_a, r0['M'][1, 3], 0.005)
    zs = centre[1] - np.sqrt(radius**2 - (ys - centre[0]) ** 2)
    clear = np.array([pressed_cap_distance(r0, y, z) for y, z in zip(ys, zs)])
    end = max(int(np.argmax(clear < CAP_CLEARANCE)) if (clear < CAP_CLEARANCE).any() else len(ys), 1) - 1
    y_b, b = float(ys[end]), float(zs[end])
    print('pinky bridge: c%d from y %.2f at %.2f to y %.2f at %.2f, radius %.1f' % (c, y_a, a, y_b, b, radius))
    return dict(x=x, y_a=y_a, y_b=y_b, a=a, b=b, radius=radius, centre=centre, r1=r1, r0=r0)

def bridge_arcs():
    """The bridge's arcs along c0 and c1 (None: no bridge)."""
    r0 = unary_union([CAP_OUTLINES['c0r0'], CAP_OUTLINES['c1r0']])
    r1 = unary_union([CAP_OUTLINES['c0r1'], CAP_OUTLINES['c1r1']]).convex_hull
    arcs = None
    if NUMBER_ROW_BACK > 0 and r0.distance(r1) > 0:
        arcs = column_arc(0), column_arc(1)
        top = min(arc['y_b'] - arc['y_a'] for arc in arcs) - 2 * BRIDGE_ROUND
        if top < BRIDGE_LEAST_TOP:
            print('pinky bridge: none, its top would be %.2f mm wide (least %g)' % (top, BRIDGE_LEAST_TOP))
            arcs = None
    return arcs


PINKY_ARCS = bridge_arcs()

# ---------------------------------------------------------------- chains
class Chain:
    """The line along the side of a column's plates that faces a given point, from back to front.
    Knows the plate's height and slope at each point.
    """

    def __init__(self, column, toward):
        ids = [i for i in COLUMN_IDS[column] if i not in THUMB_IDS]
        self.keys = sorted((KEY[i] for i in ids), key=lambda key: -key['M'][1, 3])
        points, heights, gradients = [], [], []
        for key in self.keys:
            side, half_y = facing_side(key, toward), 9.0 * key['u']
            edge = key_to_world(key, np.array([[side * 9, half_y, 0], [side * 9, -half_y, 0]]))
            if edge[0, 1] < edge[1, 1]:
                edge = edge[::-1]
            points += [edge[0, :2], edge[1, :2]]
            heights += [edge[0, 2], edge[1, 2]]
            gradients += [plane_gradient(key)] * 2
        self.points, self.z = np.array(points), np.array(heights)
        self.gradient = np.array(gradients)
        if PINKY_ARCS and column in (0, 1):
            self.curve_over_bridge()

    def curve_over_bridge(self):
        """Between r0 and r1, where the pinky bridge is, the height goes from one plate's slope to the other's
        without a corner (a cubic, as the bridge's top is a curve), not straight from one plate's edge to the other's.
        """
        ids = [key['id'][2:] for key in self.keys]
        back = 2 * ids.index('r0') + 1  # r0's front corner; r1's back corner is the next point
        a, b = self.points[back], self.points[back + 1]
        length = np.linalg.norm(b - a)
        direction = (b - a) / length
        u = np.linspace(0, 1, max(int(np.ceil(length / STATION_SPACING)), 2) + 1)[1:-1]
        slope_a, slope_b = self.gradient[back] @ direction * length, self.gradient[back + 1] @ direction * length
        z = (
            self.z[back] * (2 * u**3 - 3 * u**2 + 1)
            + slope_a * (u**3 - 2 * u**2 + u)
            + self.z[back + 1] * (-2 * u**3 + 3 * u**2)
            + slope_b * (u**3 - u**2)
        )
        gradient = self.gradient[back] + u[:, None] * (self.gradient[back + 1] - self.gradient[back])
        self.points = np.r_[self.points[: back + 1], a + u[:, None] * (b - a), self.points[back + 1 :]]
        self.z = np.r_[self.z[: back + 1], z, self.z[back + 1 :]]
        self.gradient = np.r_[self.gradient[: back + 1], gradient, self.gradient[back + 1 :]]

    @property
    def backward(self):
        """Direction of its first edge, toward the back."""
        d = self.points[0] - self.points[1]
        return d / np.linalg.norm(d)

    def extend_back(self, length):
        self.points = np.r_[[self.points[0] + length * self.backward], self.points]
        self.z = np.r_[plane_height(self.keys[0], self.points[:1]), self.z]
        self.gradient = np.r_[[plane_gradient(self.keys[0])], self.gradient]

    def lengths(self):
        return np.r_[0, np.cumsum(np.linalg.norm(np.diff(self.points, axis=0), axis=1))]

    def resampled(self, spacing):
        """Evenly spaced points, with heights and slopes."""
        at = self.lengths()
        t = np.linspace(0, at[-1], max(int(np.ceil(at[-1] / spacing)), 1) + 1)
        j = np.clip(np.searchsorted(at, t, side='right') - 1, 0, len(self.points) - 2)
        f = ((t - at[j]) / np.maximum(at[j + 1] - at[j], 1e-12))[:, None]
        return (
            self.points[j] + f * (self.points[j + 1] - self.points[j]),
            self.z[j] + f[:, 0] * (self.z[j + 1] - self.z[j]),
            self.gradient[j] + f * (self.gradient[j + 1] - self.gradient[j]),
        )

    def at(self, points, found):
        """Height and slope at points on the chain. It interpolates: just taking the nearest sample would
        make ribs in the floor.
        """
        points = np.where(found[:, None], points, self.points[:1])
        xy = shapely.points(points[:, 0], points[:, 1])
        t = shapely.line_locate_point(LineString(self.points), xy)
        at, g = self.lengths(), self.gradient
        return np.interp(t, at, self.z), np.c_[np.interp(t, at, g[:, 0]), np.interp(t, at, g[:, 1])]


def cross_chain(points, normals, chain):
    """Where each section crosses a chain: s (nan if it doesn't), the point, and whether it does."""
    sections = shapely.linestrings(np.stack([points - 6.0 * normals, points + 10.0 * normals], 1))
    crossings = shapely.intersection(sections, LineString(chain.points))
    coords, stations = shapely.get_coordinates(crossings, return_index=True)
    s = np.full(len(points), np.nan)
    hits = np.full((len(points), 2), np.nan)
    for i, xy in zip(stations, coords):
        distance = (xy - points[i]) @ normals[i]
        if np.isnan(s[i]) or distance < s[i]:
            s[i] = distance
            hits[i] = xy
    return s, hits, ~np.isnan(s)


# ---------------------------------------------------------------- stations
def make_stations(high, low, high_column, low_column):
    """Make a step's dict, with its stations and the plates on both sides."""
    low_centre = column_centre(low_column)
    mean_x = np.mean([key['M'][:2, 0] for key in high.keys], 0)
    side = np.sign((low_centre - np.mean([key['M'][:2, 3] for key in high.keys], 0)) @ mean_x)
    outward = side * np.mean([key['M'][:3, 0] for key in high.keys], 0)
    column_lean = outward[2] / np.linalg.norm(outward[:2])
    lean = column_lean if column_lean > MIN_FACE_LEAN else MIN_FACE_LEAN

    # the band, up to the low column's back edge
    edge_point, edge_dir, _ = back_edge(hull_openings[low_column])
    to_edge = cross2(edge_point - high.points[0], edge_dir) / cross2(high.backward, edge_dir)
    n_band = int(np.ceil(max(to_edge, 0) / STATION_SPACING)) if to_edge > 0 else 0
    band_points = (
        high.points[0] + (np.arange(n_band, 0, -1) * STATION_SPACING)[:, None] * high.backward
    )

    back_key = high.keys[0]
    chain_points, chain_z, chain_gradient = high.resampled(STATION_SPACING)
    points = np.r_[band_points, chain_points]
    z = np.r_[plane_height(back_key, band_points), chain_z]
    gradient = np.r_[np.tile(plane_gradient(back_key), (n_band, 1)), chain_gradient]
    # smoothed, as the chain turns a few degrees between one key and the next
    smooth = gaussian_filter1d(
        points, setting('STEPSMO', 1.5) / STATION_SPACING, axis=0, mode='nearest'
    )
    z = z + ((smooth - points) * gradient).sum(1)
    points = smooth
    along = np.gradient(points, axis=0)
    along /= np.maximum(np.linalg.norm(along, axis=1), 1e-12)[:, None]
    normal = np.c_[along[:, 1], -along[:, 0]]
    normal *= np.sign(((low_centre - points) * normal).sum(1))[:, None]

    w, hits, found = cross_chain(points, normal, low)
    low_z, low_gradient = low.at(hits, found)
    return dict(
        P=points,
        N=normal,
        D=along,
        band=np.r_[np.ones(n_band, bool), np.zeros(len(chain_points), bool)],
        zH0=z,
        gH=(gradient * normal).sum(1),
        zLw=np.where(found, low_z, np.nan),
        gL=np.where(found, (low_gradient * normal).sum(1), 0.0),
        w=np.where(found, w, 0.0),
        ok=found,
        lam=np.full(len(points), lean),
        lam0=lean,
        hi=high_column,
        lo=low_column,
        kh=[key['id'] for key in high.keys],
        kl=[key['id'] for key in low.keys],
        sgx=side,
        lamc=column_lean,
        nband=n_band,
    )


# ---------------------------------------------------------------- what limits the face
def solid_samples(solids, area_per_sample):
    """Points spread over the surface of some solids, and their corners."""
    points = []
    for solid in solids:
        surface = mesh_from_solid(solid)
        if len(surface.faces):
            n = max(int(surface.area / area_per_sample), 10)
            points += [surface.vertices, trimesh.sample.sample_surface(surface, n, seed=3)[0]]
    return np.vstack(points) if points else np.zeros((0, 3))


def board_samples(keys):
    """The boards and sockets of some keys, left boards only. Stage 20 checks that the right ones fit."""
    boards, sockets = [], []
    for key in keys:
        i = key['id']
        boards.append(
            board_slab(i, piece_to_local(i, left_flat_pieces[i]), -BOARD_HALF, BOARD_HALF)
        )
    for key in keys:
        island = island_of(well_layout, key['id']).buffer(-0.3)
        sockets.append(board_slab(key['id'], island, -BOARD_HALF - 1.85, -BOARD_HALF))
    return solid_samples(boards + sockets, 0.02)


def part_samples(keys):
    """The boards and sockets of some keys, of the left and right boards together, as the fit check of
    stage 13 measures them.
    """
    boards, sockets = [], []
    for key in keys:
        i = key['id']
        boards.append(board_slab(i, piece_to_local(i, flat_pieces[i]), -BOARD_HALF, BOARD_HALF))
        island = Polygon(BOARD_KEYS[i]['island']).buffer(-0.3)
        sockets.append(board_slab(i, island, -BOARD_HALF - 1.85, -BOARD_HALF))
    return solid_samples(boards + sockets, 0.02)


# The boards' bends, as stage 11 makes room for them and stage 13 measures them
FLEX_CLEARANCE = setting('FX_M', 0.5)  # clearance around the boards
BEND_REACH = setting('FX_JB', 2.5)  # a bend covers this much of both pieces


def grown_board(kid, piece):
    """A flat piece of a key's board, with clearance around it."""
    region = piece_to_local(kid, piece).buffer(FLEX_CLEARANCE, join_style=2)
    return board_slab(kid, region, -BOARD_HALF - FLEX_CLEARANCE, BOARD_HALF + FLEX_CLEARANCE)


def contacts(a, b):
    """Where the pieces of two keys meet on the flat board."""
    regions = []
    same_board = BOARD_KEYS[a]['board'] == BOARD_KEYS[b]['board']
    if same_board and flat_pieces[a].distance(flat_pieces[b]) <= 0.05:
        overlap = flat_pieces[a].buffer(0.05).intersection(flat_pieces[b].buffer(0.05))
        regions = [q for q in polygons_of(overlap) if q.area >= 0.05]
    return regions


def bend_hull(a, b, contact, grown=True):
    """The hull of the two pieces' ends where they meet. grown: with their clearance, the room for the
    bend (stage 11); else the bend itself, which the floor and the skin keep SKIN_MIN above, as they
    do for the pieces themselves (stages 09 and 13).
    """
    near = contact.buffer(BEND_REACH)
    ends = []
    for kid in (a, b):
        piece = flat_pieces[kid].intersection(near)
        exact = board_slab(kid, piece_to_local(kid, piece), -BOARD_HALF, BOARD_HALF)
        ends.append(grown_board(kid, piece) if grown else exact)
    return m3.Manifold.batch_boolean(ends, m3.OpType.Add).hull()


# ---------------------------------------------------------------- connectors
# HDGC cable connectors, 16 and 10 pins: width, depth, height; the solder joints above the board
FFC_SOCKET_16PIN_WIDTH = setting('HDGC_W16', 18.0)
FFC_SOCKET_10PIN_WIDTH = setting('HDGC_W10', 12.0)
FFC_SOCKET_DEPTH = setting('HDGC_D', 2.85)
FFC_SOCKET_HEIGHT = setting('HDGC_H', 4.54)
SOLDER_STUB = setting('THT_STUB', 1.2)
# the flat cables' widths
CABLE_16PIN_WIDTH = setting('FFC_W16', 17.0)
CABLE_10PIN_WIDTH = setting('FFC_W10', 11.0)
KEEP_J2_ROOM = setting('J2_ON', 1.0) > 0  # keep room for the pin headers J2 with plugs on them
# On the underside of the boards. Positions are in the key's local coordinates. ffc_w is the width
# of the flat cable, or 0 for a pin header.
Connector = namedtuple('Connector', 'name kid x y width depth height ffc_w')


def list_connectors():
    strip, zone = well_layout['strip'], thumb_layout['zone']
    connectors = [
        Connector(
            'well J1 HDGC 16P',
            'c3r4',
            4.62,
            -27.8,
            FFC_SOCKET_16PIN_WIDTH,
            FFC_SOCKET_DEPTH,
            FFC_SOCKET_HEIGHT,
            CABLE_16PIN_WIDTH,
        )
    ]
    if KEEP_J2_ROOM:
        x, y = strip['x0'] + strip['s4'] * (0.3 + 10.2), strip['yn'] - 3.9
        connectors.append(Connector('well J2 2x8 header', 'c3r4', x, y, 20.4, 5.1, 12.0, 0))
    x, y = zone['molex'][:2]
    connectors.append(
        Connector(
            'thumb J1 HDGC 10P',
            'U2',
            x,
            y,
            FFC_SOCKET_10PIN_WIDTH,
            FFC_SOCKET_DEPTH,
            FFC_SOCKET_HEIGHT,
            CABLE_10PIN_WIDTH,
        )
    )
    if KEEP_J2_ROOM:
        x, y = zone['header'][:2]
        connectors.append(Connector('thumb J2 2x5 header', 'U2', x, y, *zone['header_box'][:3], 0))
    return connectors


def connector_room(c):
    """Room for a connector below the board, and for the solder on its pins above."""
    body_bottom = -BOARD_HALF - c.height - FLEX_CLEARANCE
    width, depth = c.width + 2 * FLEX_CLEARANCE, c.depth + 2 * FLEX_CLEARANCE
    stubs_top = BOARD_HALF + SOLDER_STUB + FLEX_CLEARANCE
    return board_box(c.kid, c.x, c.y, width, depth, body_bottom, -BOARD_HALF + 0.01) + board_box(
        c.kid, c.x, c.y, c.width - 1.0, 2.6, BOARD_HALF - 0.01, stubs_top
    )


connectors = list_connectors()


def all_part_samples():
    """Points on every key's board and socket, on every bend and on every connector's room: what the top
    (stage 07) and the floor (stage 09) keep SKIN_MIN above.
    """
    ids = list(flat_pieces)
    bends = [
        bend_hull(a, b, contact, grown=False)
        for i, a in enumerate(ids)
        for b in ids[i + 1 :]
        for contact in contacts(a, b)
    ] + [s_neck_solid(joint) for joint in S_NECKS]
    # rooms of their own: measuring the shared ones here would change how later stages join them
    rooms = [connector_room(c) for c in connectors]
    return np.vstack([part_samples([dict(id=kid) for kid in ids]), solid_samples(bends + rooms, 0.02)])


# the [layout] options that move a key's part of the board, by column (as case/source/layout/row5.py); the
# thumb keys' own
PART_MOVERS = {
    'c0': 'curl_c0_c1, pinky_stagger, pinky_number_row_back',
    'c1': 'curl_c0_c1, pinky_stagger, pinky_number_row_back',
    'c2': 'curl_c2_c3',
    'c3': 'curl_c2_c3',
    'c4': 'curl_c4, roll_c4',
    'c5': 'curl_c5, roll_c5, curl_c4, roll_c4',
    'c6': 'curl_c5, roll_c5, c6_counter_roll',
}
THUMB_MOVERS = 'upper_thumb_height, upper_thumb_tilt, thumb_distance'


def part_movers(kids):
    """The settings that move parts of these keys up or down against the visible top."""
    movers = ['case.skin_min']
    for kid in kids:
        movers += [
            'layout.' + name
            for name in PART_MOVERS.get(kid[:2], THUMB_MOVERS).split(', ')
            if 'layout.' + name not in movers
        ]
    return ', '.join(movers)


def cap_samples(key, spacing=0.2):
    """Points on the sides of the space of a key's cap."""
    half_y = (19 * key['u'] - 1) / 2
    axes = [
        np.linspace(-9, 9, int(18 / spacing) + 1),
        np.linspace(-half_y, half_y, int(2 * half_y / spacing) + 1),
        np.linspace(1.0, CAP_TOP, int((CAP_TOP - 1) / spacing) + 1),
    ]
    faces = []
    for axis in range(3):
        b, c = [other for other in range(3) if other != axis]
        for value in (axes[axis][0], axes[axis][-1]):
            grid_b, grid_c = np.meshgrid(axes[b], axes[c])
            face = np.zeros((grid_b.size, 3))
            face[:, axis], face[:, b], face[:, c] = value, grid_b.ravel(), grid_c.ravel()
            faces.append(face)
    return key_to_world(key, np.vstack(faces))


def side_wall_samples(key, toward, half_x, y, z):
    """A grid of points on one side of a key, the side that faces `toward`."""
    grid_y, grid_z = np.meshgrid(y, z)
    x = np.full(grid_y.size, facing_side(key, toward) * half_x)
    return key_to_world(key, np.c_[x, grid_y.ravel(), grid_z.ravel()])


def hole_samples(key, toward):
    """Points on the side of a key's switch hole that faces a plan point."""
    y = np.arange(-HOLE_HALF_WIDTH, HOLE_HALF_WIDTH + 1e-9, 0.05)
    z = np.arange(-HOLDER_DEPTH, 1e-9, 0.2)
    return side_wall_samples(key, toward, HOLE_HALF_WIDTH, y, z)


def switch_space_samples(key, toward):
    half_y = 9.0 * key['u']
    y, z = np.arange(-half_y, half_y + 1e-9, 0.05), np.arange(-13.0, -HOLDER_DEPTH + 1e-9, 0.2)
    return side_wall_samples(key, toward, SWITCH_HALF, y, z)


def in_sections(S, tree, points):
    """The station nearest to each 3D point, and the point's s and z in its section."""
    station = tree.query(points[:, :2])[1]
    offset = points[:, :2] - S['P'][station]
    s = (offset * S['N'][station]).sum(1)
    in_section = np.abs((offset * S['D'][station]).sum(1)) < 0.6 * STATION_SPACING
    return station[in_section], s[in_section], points[in_section, 2]


def collect_obstacles(S, high, low):
    """What limits where the face may stand, as sample points: (station, s, z) arrays by name."""
    tree, toward = cKDTree(S['P']), column_centre(S['lo'])
    caps = np.vstack([cap_samples(key) for key in low.keys])
    holes = np.vstack([hole_samples(key, toward) for key in high.keys])
    spaces = np.vstack([switch_space_samples(key, toward) for key in high.keys])
    station, s, z = in_sections(S, tree, spaces)
    return dict(
        board=in_sections(S, tree, board_samples(high.keys)),
        parts=in_sections(S, tree, part_samples(high.keys)),
        caps=in_sections(S, tree, caps),
        holes=in_sections(S, tree, holes),
        # the space for a switch isn't cut beyond the key's own plate
        switch_spaces=(station, np.minimum(s, -STEP_EPSILON), z),
    )


def face_limits(S, obstacles, st):
    """The least and greatest s for the face's top (-inf and inf: no limit), given where it is now, st.
    Also returns section_geometry's results.
    """
    geometry = section_geometry(S['zH0'], S['gH'], S['zLw'], S['gL'], S['w'], st, S['lam'])
    top_z, foot_z = geometry[:2]
    lean = S['lam0']
    slant = np.sqrt(1 + lean**2)
    need, cap = np.full(len(st), -np.inf), np.full(len(st), np.inf)
    for name, margin in (('board', BOARD_COVER), ('holes', HOLE_RIM), ('switch_spaces', HOLE_RIM)):
        station, s, z = obstacles[name]
        above_foot = z > foot_z[station] - margin
        station, s, z = station[above_foot], s[above_foot], z[above_foot]
        # need[station] = the greatest of these values that belong to that station
        np.maximum.at(need, station, s + lean * (z - top_z[station]) + margin * slant)
    # behind the number row the wall goes on up from the face's top, straight up (the opening's wall, to the
    # case's top): there the caps above the face's top count too
    station, s, z = obstacles['caps']
    beside_face = ((z <= top_z[station]) | S['band'][station]) & (z >= foot_z[station] - 0.5)
    station, s, z = station[beside_face], s[beside_face], z[beside_face]
    np.minimum.at(cap, station, s + lean * np.minimum(z - top_z[station], 0.0) - STEP_CAP_GAP * slant)
    return need, cap, geometry


def or_unlimited(limit, value):
    return np.where(np.isfinite(limit), limit, value)


def place_face(S, obstacles):
    """Choose st, the s of the face's top: the same all along the step, but less where the low column's
    keycaps or plates are in the way. The limits depend on st itself, so it takes three rounds.
    """
    st = np.zeros(len(S['P']))
    for _ in range(3):
        need, cap, geometry = face_limits(S, obstacles, st)
        top_z, foot_z, *_, top_run, foot_run = geometry
        height = top_z - foot_z
        lean = S['lam0']
        gap = S['w'] - lean * height  # here the face's foot would be at the low plate's edge
        round_room = np.maximum(gap, 0) * top_run / (top_run + foot_run)
        lower = np.maximum(
            or_unlimited(need, -NO_LIMIT), np.minimum(STEP_ROUND * top_run, round_room)
        )
        # keep STEP_CAP_GAP from the caps, or only STEP_EPSILON where the board needs the room
        slant = np.sqrt(1 + lean**2)
        upper_far = np.minimum(or_unlimited(cap, NO_LIMIT), gap)
        near_cap = cap + (STEP_CAP_GAP - STEP_EPSILON) * slant
        upper_near = np.minimum(or_unlimited(near_cap, NO_LIMIT), gap)
        needed = maximum_filter1d(
            or_unlimited(need, -NO_LIMIT), size=4 * WINDOW + 1, mode='nearest'
        )
        upper = np.maximum(upper_far, np.minimum(needed, upper_near))

        in_well = S['ok'] & ~S['band'] & (height >= MIN_STEP_HEIGHT)
        offset = float(np.max(np.where(in_well, lower, -NO_LIMIT)))
        limit = np.minimum(np.where(S['ok'], upper, NO_LIMIT), offset + 0.02)
        st = running_envelope(limit, 2 * WINDOW, 'min', float(WINDOW)) - 0.02
        # the running minimum is too strict where the limit slopes: take back what it lost
        st = st + running_envelope(limit - 0.02 - st, 2 * WINDOW, 'min', float(WINDOW))
    cap_distance = np.where(upper > upper_far + 1e-6, STEP_EPSILON, STEP_CAP_GAP)
    S.update(
        st=st,
        need=need,
        cap=cap,
        dz=height,
        lo_raw=lower,
        up_raw=upper,
        lom=offset,
        capm=running_envelope(cap_distance, 2 * WINDOW, 'max', 1.0),
    )


def straighten_band(S, least):
    """Make the top of the face one straight line in the band, as it is a visible edge there. Blend the
    rest of the step into it. least: the least s of the face's top for the high column's parts (parts_least).
    """
    n_band, st, need = S['nband'], S['st'], S['need']
    in_band = np.nonzero(S['band'] & S['ok'])[0]
    S['pull'], S['bneed'] = None, None
    if len(in_band):
        # The highest line a + b t that stays below the limits (above its target, height gains nothing).
        # If it doesn't cover the board but a line can, it must: it may rise to the back, away from the board.
        n = len(in_band)
        t = (in_band - n_band) * STATION_SPACING
        board_need, upper = or_unlimited(need[in_band], -NO_LIMIT), S['up_raw'][in_band]
        well_st = st[n_band]
        target = np.maximum(well_st, board_need)
        below_line = np.c_[-np.ones(n), -t, np.eye(n)]
        line_below_upper = np.c_[np.ones(n), t, np.zeros((n, n))]
        max_tilt = setting('STEPBTILT', 0.15)
        cover = board_need - (GRID_ALLOWANCE - BAND_COVER) * np.sqrt(1 + S['lam0'] ** 2)
        # In the well, the face must be able to bend out from the line to the parts with no more than FACE_BEND: the
        # line may not lean in over them farther than that.
        well = np.nonzero(~S['band'] & (least > -NO_LIMIT))[0]
        t_well = (well - n_band) * STATION_SPACING
        bendable = least[well] - 0.5 * FACE_BEND * t_well**2
        line_above_bendable = np.c_[-np.ones(len(well)), -t_well, np.zeros((len(well), n))]

        def highest_line(least, bend):
            # least: the line must be at least this high; bend: and within FACE_BEND of the parts.
            # Often many lines reach as high (in a short band any line between the target and the upper limit
            # does): of those, the least tilted, and of those the lowest. Any other would be the solver's chance
            # pick, and a tilt carries on into the back end's stations.
            rows = len(well) if bend else 0
            A_ub = np.r_[below_line, line_below_upper, -line_below_upper[: len(least)], line_above_bendable[:rows]]
            b_ub = np.r_[np.zeros(n), upper, -least, -bendable[:rows]]
            bounds = [(None, None), (-max_tilt, max_tilt)] + [(None, value) for value in target]
            highest = np.r_[0.0, 0.0, -np.ones(n)]
            fit = linprog(highest, A_ub=A_ub, b_ub=b_ub, bounds=bounds, method='highs')
            if fit.success:
                # as high as that, with one more variable, at least |tilt|; each objective keeps the one before's best
                tilt_row = np.r_[0.0, 1.0, np.zeros(n)]
                extra = [np.r_[tilt_row, -1.0], np.r_[-tilt_row, -1.0], np.r_[highest, 0.0]]
                A_ub = np.r_[np.c_[A_ub, np.zeros(len(A_ub))], extra]
                b_ub = np.r_[b_ub, 0.0, 0.0, fit.fun]
                for objective in (np.r_[0.0 * tilt_row, 1.0], np.r_[1.0, np.zeros(n + 2)]):
                    tied = linprog(objective, A_ub=A_ub, b_ub=b_ub, bounds=bounds + [(0.0, None)], method='highs')
                    if not tied.success:
                        break
                    # a line that differs only by rounding is the same line: keep the one before
                    if np.max(np.abs(tied.x[:2] - fit.x[:2])) > 1e-9:
                        fit = tied
                    A_ub, b_ub = np.r_[A_ub, [objective]], np.r_[b_ub, tied.fun]
            return fit

        def best_line(bend):
            fit = highest_line(np.zeros(0), bend)
            if fit.success and np.any(fit.x[0] + fit.x[1] * t < cover):
                covering = highest_line(cover, bend)
                fit = covering if covering.success else fit
            return fit

        fit = best_line(False)
        if fit.success and np.any(fit.x[0] + fit.x[1] * t_well < bendable):
            bent = best_line(True)
            fit = bent if bent.success else fit
        if fit.success:
            pull, tilt = fit.x[0], fit.x[1]
        else:
            pull, tilt = float(min(well_st, np.min(upper))), 0.0
        pull, tilt = float(pull), float(tilt)
        along = (np.arange(len(st)) - n_band) * STATION_SPACING
        st[:n_band] = pull + tilt * along[:n_band]
        # blend gently: the length is chosen so that the curvature stays below FACE_BEND
        difference = np.max(np.abs(st[n_band : n_band + 4 * WINDOW] - pull))
        length = max(WINDOW * STATION_SPACING, np.sqrt(6 * difference / FACE_BEND))
        u = np.clip(along / length, 0, 1)
        tilted = tilt * np.minimum(along, length) * (1 - u)
        blended = pull + tilted + (st - pull - tilted) * (3 * u**2 - 2 * u**3)
        S['st'] = np.where(along >= 0, blended, st)
        S['pull'], S['btilt'], S['bneed'] = pull, tilt, float(np.max(board_need))


def parts_least(S, obstacles):
    """face_least where the step is in use, as far as the low column's keycaps allow (-NO_LIMIT elsewhere)."""
    in_use = S['ok'] & (S['dz'] >= 0.5 * MIN_STEP_HEIGHT)
    # stations added behind the opening (stage 09 covers again) have no keycap limit
    up = or_unlimited(S['up_raw'], NO_LIMIT)
    return np.where(in_use, np.minimum(face_least(S, obstacles), up), -NO_LIMIT)


def face_least(S, obstacles):
    """At each station, the least s of the face's top that keeps SKIN_MIN (and PART_COVER) over the high column's
    parts, as the face now leans (-NO_LIMIT: no part near). A part also holds the face out at the stations within
    WINDOW of it: past the end of a part, a face that came in at once would pass closer to its corner than its own
    section shows."""
    lean = S['lam0']
    top_z, foot_z = section_geometry(S['zH0'], S['gH'], S['zLw'], S['gL'], S['w'], S['st'], S['lam'])[:2]
    station, s, z = obstacles['parts']
    above_foot = z > foot_z[station] - SKIN_MIN
    station, s, z = station[above_foot], s[above_foot], z[above_foot]
    least = np.full(len(S['st']), -np.inf)
    np.maximum.at(least, station, s + lean * (z - top_z[station]) + (SKIN_MIN + PART_COVER) * np.sqrt(1 + lean**2))
    return running_envelope(or_unlimited(least, -NO_LIMIT), WINDOW, 'max')


def cover_parts(S, obstacles, refuse=True):
    """Move the face out where it would leave less than SKIN_MIN over the high column's parts, as far as
    the low column's keycaps allow. The smoothing along the step and the band's blend may take the face
    back past where the parts need it; this is the least the face may stand at. refuse: stop if the keycaps
    leave the skin too thin (not once the band is lowered under the case's top, which then covers it).
    """
    raised = np.zeros(len(S['st']), bool)
    along = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(S['P'], axis=0), axis=1))]
    for _ in range(2):
        least = parts_least(S, obstacles)
        # the face bends out to the parts as smoothly as stage 09 moves it
        st = np.maximum(S['st'] + spread_moves(np.maximum(least - S['st'], 0.0), along), least)
        raised |= st > S['st']
        S['st'] = st
    if raised.any():
        print('step %d>%d: face moved out over the parts at %d stations' % (S['hi'], S['lo'], raised.sum()))
    # Where the low column's keycaps keep the face from going out far enough, the skin over the parts is thin:
    # each part's distance to its station's face, from its top down to its foot, in the step's section.
    top_z, foot_z = section_geometry(S['zH0'], S['gH'], S['zLw'], S['gL'], S['w'], S['st'], S['lam'])[:2]
    station, s, z = obstacles['parts']
    in_use = S['ok'] & (S['dz'] >= 0.5 * MIN_STEP_HEIGHT)
    kept = in_use[station] & (z > foot_z[station] - SKIN_MIN)
    station, s, z = station[kept], s[kept], z[kept]
    top = np.c_[S['st'][station], top_z[station]]
    foot = np.c_[S['st'][station] + S['lam'][station] * (top_z[station] - foot_z[station]), foot_z[station]]
    along = foot - top
    share = np.clip(((np.c_[s, z] - top) * along).sum(1) / np.maximum((along**2).sum(1), 1e-12), 0.0, 1.0)
    to_face = np.linalg.norm(np.c_[s, z] - (top + share[:, None] * along), axis=1)
    beyond = s > S['st'][station] - S['lam'][station] * (z - top_z[station])  # through the face
    thin_by = np.concatenate([[-np.inf], SKIN_MIN - np.where(beyond, -to_face, to_face)])
    if refuse and thin_by.max() > 0:
        hi, lo = 'c%d' % S['hi'], 'c%d' % S['lo']
        movers = sorted(set(PART_MOVERS[hi].split(', ') + PART_MOVERS[lo].split(', ')))
        sys.exit(
            'the step from %s down to %s leaves the skin over %s\'s board %.2f mm thinner than case.skin_min, as'
            ' %s\'s keycaps keep the step\'s face from going out: set a lower case.keycap_height or'
            ' case.skin_min, or layout.%s closer to their defaults'
            % (hi, lo, hi, thin_by.max(), lo, ', '.join(movers))
        )


# ---------------------------------------------------------------- the back end
def extend_back_end(S, low):
    """Extend a step straight back, through the back wall of the opening.

    Otherwise it would stop just short of the wall and leave an untidy corner in the floor. The added
    stations, marked "ext", follow the band's line.
    """
    back_dir, start = -S['D'][0], S['P'][0]
    distances = [0.0]
    for column in (S['hi'], S['lo']):
        edge_point, _, normal = back_edge(hull_openings[column])
        if abs(back_dir @ normal) > 0.3:
            distances.append(float((edge_point - start) @ normal / (back_dir @ normal)))
    n = int(np.ceil((max(distances) + setting('STEPBX', 2.0)) / STATION_SPACING))
    added = start + (np.arange(n, 0, -1) * STATION_SPACING)[:, None] * back_dir

    low.extend_back(30.0)
    was_found, n_band = S['ok'], S['nband']
    first_valid = int(np.argmax(S['valid']))
    # put n new stations in front of every array of the step, with neutral values
    fills = dict(
        band=True,
        zH0=0.0,
        gH=0.0,
        zLw=np.nan,
        gL=0.0,
        w=0.0,
        ok=False,
        lam=S['lam0'],
        st=0.0,
        need=-np.inf,
        shl=-NO_LIMIT + HOLE_CLEARANCE,
        cap=np.inf,
        dz=0.0,
        lo_raw=-NO_LIMIT,
        up_raw=NO_LIMIT,
        capm=S['capm'][first_valid],
        valid=False,
    )
    for name, value in fills.items():
        S[name] = np.r_[np.full(n, value), S[name]]
    S['P'] = np.r_[added, S['P']]
    S['N'] = np.r_[np.tile(S['N'][0], (n, 1)), S['N']]
    S['D'] = np.r_[np.tile(S['D'][0], (n, 1)), S['D']]
    back_key = KEY[S['kh'][0]]
    S['zH0'][:n] = plane_height(back_key, added)
    S['gH'][:n] = plane_gradient(back_key) @ S['N'][0]

    # where the new stations, and old ones that missed it, meet the lengthened low column
    w, hits, found = cross_chain(S['P'], S['N'], low)
    low_z, low_gradient = low.at(hits, found)
    ext = np.r_[np.ones(n, bool), ~was_found] & found
    S['w'] = np.where(ext, w, S['w'])
    S['zLw'] = np.where(ext, low_z, S['zLw'])
    S['gL'] = np.where(ext, (low_gradient * S['N']).sum(1), S['gL'])
    S['ok'] = S['ok'] | ext
    # their face starts on the band's straight line
    if S['pull'] is not None:
        ext_st = S['pull'] + S['btilt'] * (
            (np.arange(-n, len(was_found)) - n_band) * STATION_SPACING
        )
    else:
        ext_st = S['st'][n + first_valid]
    S['st'] = np.where(ext, ext_st, S['st'])
    names = ('zH0', 'gH', 'zLw', 'gL', 'w', 'st', 'lam')
    top_z, foot_z = section_geometry(*(S[name] for name in names))[:2]
    S['dz'] = np.where(ext, top_z - foot_z, S['dz'])
    S['valid'] = np.where(ext, S['ok'] & (S['dz'] >= 0.5 * MIN_STEP_HEIGHT), S['valid'])
    S['ext'] = ext
    S['nband'] = n_band + n


# ---------------------------------------------------------------- the steps
def plane_difference_between(left, right):
    """How much higher one chain's column is than the other: the median over neighbouring keys."""
    differences = []
    for a in left.keys:
        for b in right.keys:
            if abs(a['M'][1, 3] - b['M'][1, 3]) <= 12:
                middle = 0.5 * (a['M'][:2, 3] + b['M'][:2, 3])
                differences.append(plane_height(b, middle) - plane_height(a, middle))
    return float(np.median(differences))


def make_step(column):
    """The step between a column and the next one, or None."""
    left = Chain(column, column_centre(column + 1))
    right = Chain(column + 1, column_centre(column))
    difference = plane_difference_between(left, right)
    if abs(difference) < MIN_STEP_HEIGHT:
        S = None
    else:
        if difference > 0:
            high, low, columns = right, left, (column + 1, column)
        else:
            high, low, columns = left, right, (column, column + 1)
        S = make_stations(high, low, *columns)
        obstacles = collect_obstacles(S, high, low)
        hole_edge = np.full(len(S['P']), -NO_LIMIT)
        station, s, _ = obstacles['holes']
        np.maximum.at(hole_edge, station, s)
        S['shl'] = hole_edge + HOLE_CLEARANCE
        place_face(S, obstacles)
        straighten_band(S, parts_least(S, obstacles))
        cover_parts(S, obstacles)
        S['valid'] = S['ok'] & (S['dz'] >= 0.5 * MIN_STEP_HEIGHT)
        extend_back_end(S, low)
    return S


# All steps are measured on the same openings, so the order in which they are made doesn't matter.
hull_openings = dict(column_openings)
STEPS = [S for S in map(make_step, range(6)) if S]

# ---------------------------------------------------------------- step walls behind the number row
# Where the low column reaches farther back than the high one, the step goes on as a wall of the
# opening. To make the wall straight, the opening gains a wedge on one side of its line and loses a
# tongue on the other.
step_wall_corners, step_walls = [], []
REACH = 200


def opening_half_plane(origin, along, toward):
    """All of one side of a line (a very big rectangle): the side that `toward` points to."""
    return Polygon(
        [
            origin - REACH * along,
            origin + REACH * along,
            origin + REACH * along + REACH * toward,
            origin - REACH * along + REACH * toward,
        ]
    )


def square_to(direction, like):
    """The unit vector at a right angle to `direction`, on the side that `like` points to."""
    normal = np.array([direction[1], -direction[0]])
    return normal * np.sign(normal @ like)


def band_line(S):
    """The line of the face's top in the band: a point, its direction (to the back), and the direction
    across it to the low column.
    """
    key = KEY['c%dr0' % S['hi']]
    side = facing_side(key, column_centre(S['lo']))
    half_y = 9.0 * key['u']
    front, back = key_to_world(key, np.array([[side * 9.0, -half_y, 0], [side * 9.0, half_y, 0]]))[
        :, :2
    ]
    along = (back - front) / np.linalg.norm(back - front)
    across = square_to(along, side * key['M'][:2, 0])
    front, back = front + S['pull'] * across, back + S['pull'] * across
    first = S['nband']
    tilt = S['btilt'] * np.sign(S['D'][first] @ along)
    well_t = (S['P'][first] - front) @ along
    length = np.linalg.norm(back - front)
    front, back = front + tilt * (0 - well_t) * across, back + tilt * (length - well_t) * across
    along = (back - front) / np.linalg.norm(back - front)
    return front, along, square_to(along, across)


def add_step_wall(S):
    """Where the low column's opening reaches farther back than the high one's: let the band's straight
    line be the edge of the opening between the two back edges.

    The wedge on the low side of that line is added to the low column's opening; the tongue on its
    high side, behind the high column, becomes case again.
    """
    high, low = S['hi'], S['lo']
    high_point, high_dir, high_normal = back_edge(hull_openings[high])
    low_point, low_dir, _ = back_edge(hull_openings[low])
    low_reaches_behind = (low_point - high_point) @ high_normal > 0
    if low_reaches_behind and S['pull'] is not None:
        origin, along, across = band_line(S)

        def meet(point, direction):
            t = cross2(point - origin, direction) / cross2(along, direction)
            return origin + along * t

        start, end = meet(high_point, high_dir), meet(low_point, low_dir)
        old = column_openings[low]
        wedge = MultiPoint([*old.exterior.coords, tuple(start), tuple(end)]).convex_hull
        wedge = wedge.intersection(opening_half_plane(start, along, across))
        wedge = wedge.intersection(opening_half_plane(start, across, along))
        away = high_dir if high_dir @ across < 0 else -high_dir
        tongue = Polygon(
            [
                start,
                start + REACH * along,
                start + REACH * along + REACH * away,
                start + REACH * away,
            ]
        ).intersection(opening_half_plane(start, away, high_normal))
        new = orient(largest_polygon(unary_union([old, wedge]).difference(tongue)), 1.0)
        column_openings[low] = new
        step_wall_corners.append((start, tongue))
        step_walls.append(dict(kid='c%dr0' % high, pa=start, pb=end, u=along, s=across))


for S in STEPS:
    add_step_wall(S)

# ---------------------------------------------------------------- c6's inner edge
# The edge between the main well and the shelf is one smooth curve instead of a straight edge per
# key. It is the straight line between its ends plus (y - y0)(y - y1)(c0 + c1 y): the flattest such
# curve that stays outside the keys' corners and never bends back.
# The curve is made of straight pieces of this length (longer than MIN_SEGMENT of stage 05).
C6_CHORD = setting('C6CHORD', 2.5)


def inner_run(corners):
    """Indices of the corners on the inner side."""
    n = len(corners)
    edges = np.roll(corners, -1, 0) - corners
    faces_inner = (edges[:, 1] / np.linalg.norm(edges, axis=1)) > 0.3
    starts = [i for i in range(n) if faces_inner[i] and not faces_inner[i - 1]]
    if len(starts) != 1:
        sys.exit('C6 FAIR RIM: c6 inner run not found (%d starts)' % len(starts))
    run = [starts[0]]
    while faces_inner[run[-1] % n]:
        run.append(run[-1] + 1)
    return [i % n for i in run]


def with_fair_inner_edge(hull):
    """Column c6's opening with its inner edge, a run of short straight pieces, replaced by one
    smooth curve just outside it.

    The curve is x over y: the straight chord between the edge's ends plus a "bulge", a cubic that is
    0 at both ends and has two unknown numbers (c). A linear program picks the pair that bulges least
    on average, while the curve stays outside all the edge's corners and never bends inward.
    """
    corners = np.asarray(orient(hull, 1.0).exterior.coords[:-1])
    n = len(corners)
    run = inner_run(corners)
    edge = corners[run]
    (x0, y0), (x1, y1) = edge[0], edge[-1]
    middle = 0.5 * (y0 + y1)

    def chord_x(y):
        return x0 + (x1 - x0) * (y - y0) / (y1 - y0)

    def zero_at_ends(y):
        return (y - y0) * (y - y1)

    def bulge_terms(y):
        """What c[0] and c[1] are multiplied by; bulge = c[0] * first + c[1] * second."""
        return np.c_[zero_at_ends(y), zero_at_ends(y) * (y - middle)]

    def curvature_terms(y):
        """The same for the bulge's second derivative: negative where the curve bends outward."""
        return np.array([2.0, 6 * y - 2 * (y0 + y1) - 2 * middle])

    ys = np.linspace(y0, y1, 400)
    inner = edge[1:-1]
    # least bulge needed at each corner
    clearance = inner[:, 0] + 0.02 - chord_x(inner[:, 1])  # 0.02: the straight pieces cut the curve a little
    fit = linprog(
        bulge_terms(ys).mean(0),
        A_ub=np.r_[-bulge_terms(inner[:, 1]), [curvature_terms(y0)], [curvature_terms(y1)]],
        b_ub=np.r_[-clearance, 0.0, 0.0],
        bounds=[(None, None)] * 2,
    )
    if not fit.success:
        sys.exit('C6 FAIR RIM: LP failed: %s' % fit.message)
    c = fit.x

    def curve_x(y):
        return chord_x(y) + zero_at_ends(y) * (c[0] + c[1] * (y - middle))

    # cut the curve into chords of equal length
    travelled = np.r_[0, np.cumsum(np.hypot(np.diff(curve_x(ys)), np.diff(ys)))]
    n_chords = max(int(round(travelled[-1] / C6_CHORD)), 1)
    chord_y = np.interp(np.linspace(0, travelled[-1], n_chords + 1), travelled, ys)
    curve = np.c_[curve_x(chord_y), chord_y]
    curve[0], curve[-1] = edge[0], edge[-1]
    rest = corners[[(run[-1] + 1 + k) % n for k in range(n - len(run))]]
    fair = orient(Polygon(np.r_[curve, rest]), 1.0)
    if not (fair.is_valid and fair.buffer(1e-6).contains(hull)):
        sys.exit('C6 FAIR RIM: fair c6 hull invalid or not enclosing the column hull')
    return fair


straight_c6_opening = column_openings[6]
column_openings[6] = with_fair_inner_edge(straight_c6_opening)


# ---------------------------------------------------------------- the main well
SHARP_CORNER_ROUND = 0.15  # EDGE_STEP (stage 07) can follow it


def sharpen_corner(opening, unrounded, corner, tongue):
    """Make the corner of a step wall sharp again, but for a tiny round that the mesh can follow.

    Only what the rounding added in the corner's own wedge of case (its tongue) is taken back. A gap
    between two columns that ends near the corner stays filled, as all such gaps are: taken back, it
    would leave a thin spike of case with sharp ends.
    """
    near = Point(corner).buffer(3 * CONCAVE_ROUND)
    opening = opening.difference(opening.difference(unrounded).intersection(near).intersection(tongue))
    opening = orient(largest_polygon(opening), 1.0)
    # remove points that the rounding left on straight edges, and needles where a round ended on one
    points = np.asarray(opening.exterior.coords[:-1])
    before, after = points - np.roll(points, 1, 0), np.roll(points, -1, 0) - points
    cross = before[:, 0] * after[:, 1] - before[:, 1] * after[:, 0]
    turn = np.abs(np.arctan2(cross, (before * after).sum(1)))
    far = np.linalg.norm(points - corner, axis=1) > 3 * CONCAVE_ROUND
    kept = far | ((turn > 1e-6) & (turn < np.radians(170)))
    opening = orient(Polygon(points[kept]), 1.0)
    r = SHARP_CORNER_ROUND
    closed = opening.buffer(r, join_style=1, quad_segs=32).buffer(-r, join_style=1, quad_segs=32)
    return orient(largest_polygon(unary_union([opening, closed.intersection(near)])), 1.0)


def build_main_opening(columns, cut=None):
    """The opening of the well, less a cut (the pinky bridge's strip)."""
    unrounded = unary_union(list(columns.values()))
    if unrounded.geom_type != 'Polygon':
        sys.exit('key_clearance is too small (%.2f): the key openings do not meet' % CAP_CLEARANCE)
    if cut is not None:
        unrounded = orient(largest_polygon(unrounded.difference(cut)), 1.0)
    opening = orient(round_poly(round_shallow_bends(unrounded), CONVEX_ROUND, CONCAVE_ROUND), 1.0)
    for corner, tongue in step_wall_corners:
        # only where it is an inner corner: where a gap between the two columns ends at it, it sticks out, and is
        # rounded as all such corners are
        disc = Point(corner).buffer(0.01)
        if unrounded.intersection(disc).area > 0.5 * disc.area:
            opening = sharpen_corner(opening, unrounded, corner, tongue)
    return opening


# stages 05 and 06 work out heights on the straight edges
straight_c6_main_opening = build_main_opening({**column_openings, 6: straight_c6_opening})
main_opening = build_main_opening(column_openings)

# ---------------------------------------------------------------- the pinky bridge's outline
def pinky_bridge(arcs):
    """The bridge, seen from above (None: no bridge)."""
    r1 = unary_union([CAP_OUTLINES['c0r1'], CAP_OUTLINES['c1r1']]).convex_hull
    bridge = strip = None
    if arcs:
        # it ends straight across each column, and from c0's end to c1's between their centres
        c0, c1 = arcs
        back = [(1e3, c1['y_b']), (c1['x'], c1['y_b']), (c0['x'], c0['y_b']), (-1e3, c0['y_b'])]
        band = Polygon([(-1e3, r1.bounds[3] - 1.0), (1e3, r1.bounds[3] - 1.0), *back]).difference(r1)
        c2 = np.array([KEY['c2r1']['M'][:2, 3], KEY['c2r0']['M'][:2, 3]])
        along = (c2[1] - c2[0]) / np.linalg.norm(c2[1] - c2[0])
        toward_c2 = np.array([along[1], -along[0]])
        c2_caps = unary_union([CAP_OUTLINES[i] for i in COLUMN_IDS[2]]).intersection(shapely.box(*band.bounds))
        reach = min((np.asarray(c2_caps.convex_hull.exterior.coords) - c2[0]) @ toward_c2)
        end = c2[0] + reach * toward_c2
        c2_side = Polygon(
            [end - 1e3 * along, end + 1e3 * along, end + 1e3 * (along + toward_c2), end - 1e3 * (along - toward_c2)]
        )
        strip = band.difference(c2_side)
        bridge = largest_polygon(strip.intersection(main_opening))
        r0 = unary_union([CAP_OUTLINES['c0r0'], CAP_OUTLINES['c1r0']])
        print('pinky bridge: %.1f mm2, gap between the caps %.2f mm' % (bridge.area, r0.distance(r1)), flush=True)
    return bridge, strip


# The bridge's outline comes from the opening. Then the opening is made again without the bridge's strip, so that its
# new corners are rounded, and the step walls' corners sharpened, as all others are.
PINKY_BRIDGE, pinky_strip = pinky_bridge(PINKY_ARCS)
if PINKY_BRIDGE is not None:
    straight_c6_main_opening = build_main_opening({**column_openings, 6: straight_c6_opening}, pinky_strip)
    main_opening = build_main_opening(column_openings, pinky_strip)

# ---------------------------------------------------------------- the back of the number row
back_cap_points = np.array([p for i in NUMBER_ROW_IDS for p in CAP_OUTLINES[i].exterior.coords])
back_curve = np.polyfit(back_cap_points[:, 0], back_cap_points[:, 1], 2)
back_curve[-1] += max(back_cap_points[:, 1] - np.polyval(back_curve, back_cap_points[:, 0]))


def number_row_back_y(x):
    return np.polyval(back_curve, x)


number_row_x0, number_row_x1 = back_cap_points[:, 0].min(), back_cap_points[:, 0].max()
past_c1_x = CAP_OUTLINES['c2r0'].bounds[0] + setting('RAMPX', 3.0)

# ---------------------------------------------------------------- the thumbs
# However far out U2 is, the case has the same shape beside B (c5r3), so the opening and U2's plate start at most this
# far from B's plate.
U2_FROM_B = 6.3


def u2_beside_b():
    """U2's frame, moved along its plate toward B if it is farther from B than that, and how far it was moved."""
    back, front = key_to_world(KEY['c5r3'], np.array([[9.0, 9.0, 0.0], [9.0, -9.0, 0.0]]))[:, :2]
    outward = np.array([back[1] - front[1], front[0] - back[0]]) / np.linalg.norm(back - front)
    M = KEY['U2']['M'].copy()
    corner = key_to_world(KEY['U2'], np.array([[-9.0, 9.0, 0.0]]))[0, :2]
    moved = max((corner - back) @ outward - U2_FROM_B, 0) / (M[:2, 0] @ outward)
    M[:3, 3] -= moved * M[:3, 0]
    return dict(KEY['U2'], M=M), moved


SLOPE_U2, U2_EXTENSION = u2_beside_b()
near_outline = shapely.affinity.translate(CAP_OUTLINES['U2'], *(SLOPE_U2['M'] - KEY['U2']['M'])[:2, 3])
thumb_hull = merge_straight_runs(
    unary_union([CAP_OUTLINES[i] for i in CAP_OUTLINES if i in THUMB_IDS] + [near_outline]).convex_hull
)
thumb_hull_opening = orient(round_poly(thumb_hull, CONVEX_ROUND, CONCAVE_ROUND), 1.0)

# ---------------------------------------------------------------- both joined
# Where the two openings come close, they become one: the gap is filled, with JOIN_ROUND as the
# radius of the corners.
JOIN_ROUND = setting('RJ', 4.0)
both = unary_union([main_opening, thumb_hull_opening])
closed = both.buffer(JOIN_ROUND, join_style=1, quad_segs=32).buffer(
    -JOIN_ROUND, join_style=1, quad_segs=32
)
fill = closed.difference(both)
join = unary_union(
    [
        q
        for q in getattr(fill, 'geoms', [fill])
        if q.area > 1e-3
        and q.distance(main_opening) < 1e-6
        and q.distance(thumb_hull_opening) < 1e-6
    ]
)
joined_opening = add_touching([main_opening, thumb_hull_opening], join)
thumb_opening = orient(largest_polygon(thumb_hull_opening.difference(main_opening)), 1.0)
if joined_opening.geom_type != 'Polygon':
    sys.exit('merged opening is not one polygon')
# without the island that can be left between them when the thumbs are further out
joined_opening = orient(Polygon(joined_opening.exterior), 1.0)
