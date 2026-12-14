"""geom.py: work out the shape of the key-well boards.

    python3 geom.py [L] [R]      -> layout_<side>.json, and prints a report of the bends

The board is flat, but bends to follow the curved key well. So it is cut into islands, one under
each key, parallel to the key's plate and 5 mm below it. Narrow joints connect them and do the
bending:

  neck     between two keys in a column; an S-neck where one key lies below the other's plane
  bridge   a short link between two columns at nearly the same height: c0 to c1, c1 to c2, c4 to c5
  loop     a U in front of the bottom row, for columns at different heights: c2 to c3, c3 to c4
  arm      an L from c6 to c5

In front of c2 and c3 is a strip for the connectors J1 and J2. It belongs to the island of c3r4, and
a piece called the spine connects them.

To find the flat shape, the islands are unfolded one after the other, starting from c5r3. At a neck,
two islands unfold exactly about the line where their planes meet. At the other joints one may end up
higher than the other, so the joint bends into an S. So does a neck whose line lies outside the gap
between its islands (pinky_number_row_back moves c0r0 and c1r0 back and below their column's arc):
it gets the length of its flattest S, two arcs and a straight piece, and the layout file has that
curve.

Flat coordinates, in mm: x to the right, y to the back ("north"), seen from the keycaps. KiCad's y
is the other way round.
"""

import itertools
import json
import math
import os
import sys
from dataclasses import dataclass

import numpy as np

try:
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union
except ImportError:  # KiCad's python: gen_well.py only needs the constants and strip_parts
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, '..', 'lib')
sys.path.insert(0, LIB)
from flex_layout import (  # noqa: E402
    LIP_KEEP,
    LIP_OUT,
    LIP_W,
    OVERLAP,
    PCB_T,
    S_BEND_EXCESS,
    SLOT,
    SLOT_BUFFER,
    Z_MID,
    Pose,
    check_outline,
    dihedral,
    flat_angle,
    float_points,
    hinge_point,
    make_outline,
    pcb_frame,
    position_in,
    read_holders,
    unfold,
)

COLUMNS = range(7)
ROOT_KEY = 'c5r3'
STRIP_KEY = 'c3r4'  # the key whose island the strip belongs to

# an island, in the key's own axes
ISLAND_WEST = -8.7
ISLAND_EAST = 8.4
ISLAND_SOUTH = -7.4
ISLAND_NORTH = 7.6
# the part that sticks out on the right, for a pad of the socket
EAR_EAST = 9.35
EAR_SOUTH = -4.2
EAR_NORTH = -0.85

NECK_WIDTH = 12.0  # wide, for many tracks; that makes it no harder to bend
BRIDGE_WIDTH = 8.0
BRIDGE_OVERHANG = 0.12  # share of a bridge's width that may stick out past the side of an island
BRIDGE_C4_C5_WIDTH = 12.5  # carries the c5 / c6 nets to the c3 strip
ARM_WIDTH = 7.0  # leaves room for c6's front lip
ARM_Y = 3.5  # where the arm leaves c5r3
LOOP_DEPTH = 5.5  # from the bottom row's islands to the middle of the loop
# a loop's leg is this far from the middle of its key
LOOP_LEG_X = {
    'c2r4': 5.5,  # at the far side: a longer c2-c3 bar
    'c3r4': 2.5,
    'c4r4': 2.5,  # close in, as the case's wall is near
}

# slots beside the end of a bridge: their depth, and where (in y) they must not be because of parts
RELIEF_DEPTH = 1.6
RELIEF_AVOID_EAST = [(-4.64, 5.65)]  # a pad, a diode
RELIEF_AVOID_WEST = [(-7.18, -2.98)]  # a pad

# the connector strip, in the axes of c3r4; x is measured toward c4
STRIP_C4_END = 17.1
STRIP_LENGTH = 46.0  # J2 20.4 + 0.5 + J1 24.35 + 0.3 at both ends
STRIP_DEPTH = 9.8
STRIP_CHAMFER = 2.5  # the case's top is low at this corner
STRIP_GAP = SLOT  # to the loop bars and the islands
STRIP_NORTH = -23.9  # the same on both halves: clear of the loop bars
SPINE_NORTH = -14.0
SPINE_HALF_WIDTH = 6.5  # at the island of c3r4
SPINE_STRIP_HALF_WIDTH = 14.0  # at the strip, fanned out for the routing

LIP_CLEARANCE = 0.5  # gap from a lip to anything else

C6_STEP = 0.05  # c6 is moved away from c5 in steps of this
KAPPA_MAX = 0.06  # the tightest bend allowed, rad/mm: about 14 degrees over 4.2 mm
S_ARC_MAX = math.pi / 2  # an arc of an S-neck turns at most this much
S_STEP = 0.5  # mm between the points of an S-neck's curve in the layout file
NUMBER_ROW = ('c0r0', 'c1r0')  # the keys that pinky_number_row_back moves back
NUMBER_ROW_LEVEL = 'c2r0'  # ... at most until they are level with this one


def key_id(column, row):
    return f'c{column}r{row}'


def key_frames(side):
    meta = read_holders()
    return {
        key: pcb_frame(np.array(matrix, float).reshape(4, 4), side)
        for key, matrix in zip(meta['ids'], meta['trsfs'])
        if key.startswith('c')
    }


# ---------------------------------------------------------------- islands
def island_edge(x_sign):
    return ISLAND_EAST if x_sign > 0 else ISLAND_WEST


def island_outline():
    return Polygon(
        [
            (ISLAND_WEST, ISLAND_SOUTH),
            (ISLAND_EAST, ISLAND_SOUTH),
            (ISLAND_EAST, EAR_SOUTH),
            (EAR_EAST, EAR_SOUTH),
            (EAR_EAST, EAR_NORTH),
            (ISLAND_EAST, EAR_NORTH),
            (ISLAND_EAST, ISLAND_NORTH),
            (ISLAND_WEST, ISLAND_NORTH),
        ]
    )


def overhang(y, width):
    """How much of a bridge whose middle is at y sticks out past the north or south end of an island."""
    return max(y + width / 2 - ISLAND_NORTH, ISLAND_SOUTH - (y - width / 2), 0.0)


def ear_outline():
    return Polygon(
        [
            (ISLAND_EAST, EAR_SOUTH),
            (EAR_EAST, EAR_SOUTH),
            (EAR_EAST, EAR_NORTH),
            (ISLAND_EAST, EAR_NORTH),
        ]
    )


# ---------------------------------------------------------------- the tree of keys
@dataclass
class Joint:
    kind: str  # neck, bridge, loop or arm
    a: str
    b: str
    info: dict  # goes into the layout file
    shape: object = None  # on the flat board

    @property
    def name(self):
        return f'{self.kind} {self.a}-{self.b}'


class KeyTree:
    """Where every key is on the flat board, and the joints between them."""

    def __init__(self, side):
        self.frames = key_frames(side)
        self.rows = {c: sorted(int(k[3]) for k in self.frames if k[1] == str(c)) for c in COLUMNS}
        self.poses = {ROOT_KEY: Pose()}
        self.joints = []
        self.unfold_keys()

    def unfold_keys(self):
        self.add_column(5, 3)
        self.add_bridge('c5r3', 'c4r3', 2.5, BRIDGE_C4_C5_WIDTH)
        self.add_column(4, 3)
        self.add_loop('c4r4', 'c3r4')
        self.add_column(3, 4)
        self.add_loop('c3r4', 'c2r4')
        self.add_column(2, 4)
        self.add_bridge('c2r4', 'c1r3', 3.5)
        self.add_column(1, 3)
        self.add_bridge('c1r2', 'c0r2', 4.0)
        self.add_column(0, 2)
        # c6 is placed beside c5r1, the key nearest to it; the arm that holds it can bend to suit
        self.attach('c5r1', 'c6r1', self.midpoint('c5r1', 'c6r1'))
        self.add_column(6, 1)
        self.push_c6_out()
        turn = dihedral(self.frames['c5r3'], self.frames['c6r2'])
        self.joints.append(Joint('arm', 'c5r3', 'c6r2', {'h': 0.0, 'dihedral': turn}))

    def midpoint(self, a, b):
        return (self.frames[a][:3, 3] + self.frames[b][:3, 3]) / 2

    def x_sign(self, a, b):
        """On which side of key a is key b? +1 or -1 in a's x."""
        return 1.0 if position_in(self.frames[a], self.frames[b])[0] > 0 else -1.0

    def island(self, key):
        return self.poses[key].place(island_outline())

    def attach(self, a, b, pivot=None, s_bend=None):
        """Lay key b flat beside a. s_bend: direction and length of a joint that bends into an S."""
        unfolded = unfold(self.frames[a], self.frames[b], pivot)
        offset = unfolded[:2, 3].copy()
        step = unfolded[2, 3]
        info = {'h': float(step)}
        if s_bend is not None and abs(step) > 1e-6:
            direction, length = s_bend
            info['excess'] = S_BEND_EXCESS * step * step / length
            offset = offset + info['excess'] * direction
        info['dihedral'] = dihedral(self.frames[a], self.frames[b])
        self.poses[b] = self.poses[a].compose(flat_angle(unfolded), offset)
        return info

    def add_neck(self, a, b):
        bend = s_neck(self.frames[a], self.frames[b])
        info = self.attach(a, b) if bend is None else self.attach_s_neck(a, b, bend)
        self.joints.append(Joint('neck', a, b, info))

    def attach_s_neck(self, a, b, bend):
        """Lay key b flat beside a, so far that the neck between them is as long as its S."""
        frame_a, frame_b = self.frames[a], self.frames[b]
        start = frame_a @ np.array([0.0, bend.y_a, 0, 1])
        end = frame_b @ np.array([0.0, bend.y_b, 0, 1])
        unfolded = unfold(frame_a, frame_b, (start[:3] + end[:3]) / 2)
        reach = (unfolded @ np.array([0.0, bend.y_b, 0, 1]))[:2] - (0.0, bend.y_a)
        distance = float(np.linalg.norm(reach))
        offset = unfolded[:2, 3] + (bend.length - distance) * reach / distance
        self.poses[b] = self.poses[a].compose(flat_angle(unfolded), offset)
        return {
            'h': float(unfolded[2, 3]),
            'dihedral': dihedral(frame_a, frame_b),
            'kappa': bend.kappa,
            'bend': math.degrees(max(abs(bend.arcs[0]), abs(bend.arcs[2]))),
            'L': bend.length,
            'wid': NECK_WIDTH,
            'curve': bend.points(),
        }

    def add_column(self, column, start_row):
        """Lay the rest of a column flat, starting from a key that is placed already."""
        rows = self.rows[column]
        for row in range(start_row, rows[-1]):
            self.add_neck(key_id(column, row), key_id(column, row + 1))
        for row in range(start_row, rows[0], -1):
            self.add_neck(key_id(column, row), key_id(column, row - 1))

    def add_loop(self, a, b):
        self.joints.append(Joint('loop', a, b, self.attach(a, b, self.midpoint(a, b))))

    def add_bridge(self, a, b, y_a, width=BRIDGE_WIDTH):
        """Add a bridge from the side of key a, at y_a, straight across to b. If it would miss much of b,
        both ends share that.
        """
        sign = self.x_sign(a, b)

        def across(y):
            end = self.frames[a] @ np.array([island_edge(sign), y, 0, 1])
            return end, (np.linalg.inv(self.frames[b]) @ end)[1]

        y_b = across(y_a)[1]
        missing = max(overhang(y_b, width) - BRIDGE_OVERHANG * width, 0.0)
        y_a -= math.copysign(missing / 2, y_b)
        end_a, y_b = across(y_a)
        end_b = self.frames[b] @ np.array([island_edge(-sign), y_b, 0, 1])
        length = float(np.linalg.norm(end_b[:3] - end_a[:3]))
        pivot = (end_a[:3] + end_b[:3]) / 2
        info = self.attach(a, b, pivot, s_bend=(np.array([sign, 0.0]), max(length, 1.0)))
        info.update(ya=y_a, yb=float(y_b), sx=sign, L=length, wid=width)
        self.joints.append(Joint('bridge', a, b, info))

    def c6_gap(self):
        c5 = unary_union([self.island(key_id(5, row)) for row in self.rows[5]])
        return min(c5.distance(self.island(key_id(6, row))) for row in self.rows[6])

    def push_c6_out(self):
        """Move c6 away from c5 until there is room for a slot between them."""
        pose = self.poses['c5r1']
        outwards = pose([(1.0, 0)])[0] - pose([(0.0, 0)])[0]
        outwards *= self.x_sign('c5r1', 'c6r1')
        for _ in range(200):
            if self.c6_gap() >= SLOT:
                break
            for row in self.rows[6]:
                key_pose = self.poses[key_id(6, row)]
                key_pose.offset = key_pose.offset + C6_STEP * outwards


# ---------------------------------------------------------------- S-necks
@dataclass
class SNeck:
    """The flattest S of a neck, in the cross-section of its column: u along the neck from key a's edge,
    v up from a's plane. Two arcs of the same radius, with a straight piece between them.
    """

    north: float  # +1 if key b is behind key a, else -1
    y_a: float  # the neck's ends, in the y of a and of b
    y_b: float
    kappa: float  # 1 / the arcs' radius
    arcs: tuple  # the first arc's turn (radians, + up), the straight piece's length, the second arc's turn

    @property
    def length(self):
        first, straight, second = self.arcs
        return float((abs(first) + abs(second)) / self.kappa + straight)

    def points(self):
        """The curve's middle line, every S_STEP mm, as y, z in the axes of key a."""
        first, straight, second = self.arcs
        pieces = [(first / self.kappa, math.copysign(self.kappa, first)), (straight, 0.0)]
        pieces.append((second / self.kappa, math.copysign(self.kappa, second)))
        u, v, heading = 0.0, 0.0, 0.0
        points = [(u, v)]
        for length, kappa in pieces:
            steps = max(int(math.ceil(abs(length) / S_STEP)), 1)
            for _ in range(steps):
                ds = abs(length) / steps
                turn = kappa * ds
                chord = ds if turn == 0 else 2 * math.sin(turn / 2) / kappa
                u += chord * math.cos(heading + turn / 2)
                v += chord * math.sin(heading + turn / 2)
                heading += turn
                points.append((u, v))
        return [[self.y_a + self.north * u, v] for u, v in points]


def two_arc_curves(end, turn, radius):
    """The curves from (0, 0), heading along u, to `end`, heading at the angle `turn`: an arc, a straight
    piece and an arc, both arcs of this radius and turning at most S_ARC_MAX. As (first arc, straight
    piece, second arc), the arcs' turns signed.
    """
    curves = []
    for first in (1.0, -1.0):
        for second in (1.0, -1.0):
            centre_a = np.array([0.0, first * radius])
            centre_b = end + second * radius * np.array([-math.sin(turn), math.cos(turn)])
            between = centre_b - centre_a
            distance = float(np.linalg.norm(between))
            heading = math.atan2(between[1], between[0])
            if first == second:
                straight = distance
            elif distance >= 2 * radius:
                straight = math.sqrt(distance * distance - 4 * radius * radius)
                heading += first * math.atan2(2 * radius, straight)
            else:
                continue
            arc_a = (first * heading) % (2 * math.pi)
            arc_b = (second * (turn - heading)) % (2 * math.pi)
            if arc_a <= S_ARC_MAX and arc_b <= S_ARC_MAX:
                curves.append((first * arc_a, straight, second * arc_b))
    return curves


def flattest_s(end, turn):
    """The two-arc curve to `end` and `turn` whose arcs bend the least: kappa, arcs. kappa is inf if even
    a radius of 1 mm can't get there.
    """
    low, high = 0.0, 1.0
    curves = two_arc_curves(end, turn, 1 / high)
    if curves:
        for _ in range(40):
            middle = (low + high) / 2
            if two_arc_curves(end, turn, 1 / middle):
                high = middle
            else:
                low = middle
        radius = 1 / high
        arcs = min(two_arc_curves(end, turn, radius), key=lambda c: (abs(c[0]) + abs(c[2])) * radius + c[1])
    else:
        high, arcs = math.inf, (0.0, 0.0, 0.0)
    return high, arcs


def flattest_neck(frame_a, frame_b):
    """The flattest S (or C) of the neck between two keys of a column."""
    north = 1.0 if position_in(frame_a, frame_b)[1] > 0 else -1.0
    y_a, y_b = (ISLAND_NORTH, ISLAND_SOUTH) if north > 0 else (ISLAND_SOUTH, ISLAND_NORTH)
    to_a = np.linalg.inv(frame_a)
    end = to_a @ frame_b @ np.array([0.0, y_b, 0, 1])
    heading = to_a[:3, :3] @ frame_b[:3, 1] * north
    target = np.array([north * (end[1] - y_a), end[2]])
    kappa, arcs = flattest_s(target, math.atan2(heading[2], north * heading[1]))
    return SNeck(north, y_a, y_b, kappa, arcs)


def s_neck(frame_a, frame_b):
    """The flattest S of the neck between two keys of a column, or None if it bends into a C: where
    the line where the two planes meet lies in the gap between the islands. Else one island lies below
    the other's plane, and unfolding about that line would make the neck too short, or negative.
    """
    bend = flattest_neck(frame_a, frame_b)
    start = (frame_a @ np.array([0.0, bend.y_a, 0, 1]))[:3]
    end = (frame_b @ np.array([0.0, bend.y_b, 0, 1]))[:3]
    hinge = hinge_point(frame_a, frame_b)
    along_a, along_b = frame_a[:3, 1] * bend.north, frame_b[:3, 1] * bend.north
    in_gap = (hinge - start) @ along_a >= 0 and (end - hinge) @ along_b >= 0
    return None if in_gap else bend


# ---------------------------------------------------------------- the number row of the pinky
def number_row_kappa(frames, key):
    """How tightly the neck from the key in front of a number-row key bends, at least (rad/mm)."""
    column = int(key[1])
    return flattest_neck(frames[key_id(column, 1)], frames[key]).kappa


def back_direction(frames):
    """Straight back along the pinky columns, level: as case/source/layout/shape.py moves the number row."""
    across = frames['c0r0'][:2, 0] + frames['c1r0'][:2, 0]
    direction = np.array([-across[1], across[0], 0.0])
    return direction / np.linalg.norm(direction)


def number_row_moved(frames, distance):
    """The frames with the number row moved back by this much more (or less, if negative)."""
    moved = dict(frames)
    for key in NUMBER_ROW:
        moved[key] = frames[key].copy()
        moved[key][:3, 3] += distance * back_direction(frames)
    return moved


def number_row_limit(plates, back):
    """How far back the number row can go before it is level with NUMBER_ROW_LEVEL, as shape.py measures it: on
    the plates' frames (the keys' own, not the boards').
    """
    start = number_row_moved(plates, -back)
    level = plates[NUMBER_ROW_LEVEL][:3, 3]
    return min((level - start[key][:3, 3]) @ back_direction(start) for key in NUMBER_ROW)


def number_row_ranges(frames, back, limit, step=0.1):
    """The ranges of pinky_number_row_back, from 0 to limit, that the board can bend to. frames: those of the
    board under the keys when it is `back`.
    """
    start = number_row_moved(frames, -back)
    ranges = []
    for distance in np.append(np.arange(0.0, limit, step), limit):
        moved = number_row_moved(start, distance)
        if max(number_row_kappa(moved, key) for key in NUMBER_ROW) <= KAPPA_MAX:
            if ranges and ranges[-1][1] >= distance - step - 1e-9:
                ranges[-1][1] = distance
            else:
                ranges.append([distance, distance])
    return ranges


def check_number_row(frames):
    """The necks to c0r0 and c1r0 bend too tightly: pinky_number_row_back takes them off their column's arc."""
    for key in NUMBER_ROW:
        kappa = number_row_kappa(frames, key)
        if kappa > KAPPA_MAX:
            yield (
                f'the board between {key_id(int(key[1]), 1)} and {key} bends to a radius of {1 / kappa:.1f} mm, but'
                f' {1 / KAPPA_MAX:.1f} is the least: change pinky_number_row_back, or raise pinky_stagger or lower'
                ' curl_c0_c1 (python tools/assets.py inputs says which values work)'
            )


def number_row_problems(keyframes, back, stagger, curl):
    """For tools/assets.py inputs, in about a second, from keyframes.json: what is wrong with the board under
    the pinky's number row (pinky_number_row_back, pinky_stagger and curl_c0_c1 as they are set).
    """
    with open(keyframes) as f:
        keys = json.load(f)['keys']
    plates = {key['id']: np.array(key['matrix'], float) for key in keys}
    frames = {key: pcb_frame(plate, 'L') for key, plate in plates.items()}
    worst = max(NUMBER_ROW, key=lambda key: number_row_kappa(frames, key))
    kappa = number_row_kappa(frames, worst)
    problems = []
    if kappa > KAPPA_MAX:
        limit = number_row_limit(plates, back)
        ranges = number_row_ranges(frames, back, limit)
        allowed = ' or '.join(f'{a:.1f} to {math.floor(b * 10 + 1e-6) / 10:.1f}' for a, b in ranges) or 'nothing'
        problems.append(
            f'pinky_number_row_back {back:g} bends the key-well board between {key_id(int(worst[1]), 1)} and'
            f' {worst} to a radius of {1 / kappa:.1f} mm, but {1 / KAPPA_MAX:.1f} mm is the least. With'
            f' pinky_stagger {stagger:g} and curl_c0_c1 {curl:g} it may be {allowed} (at {limit:.2f} the number'
            ' row is level with c2r0); a higher pinky_stagger or a lower curl_c0_c1 allows more'
        )
    return problems


# ---------------------------------------------------------------- joint shapes
def shape_neck(tree, joint):
    """A neck: a strip straight from one island to the next in its column."""
    pose_a, pose_b = tree.poses[joint.a], tree.poses[joint.b]
    b_is_south = position_in(tree.frames[joint.a], tree.frames[joint.b])[1] < 0
    if b_is_south:
        y_a, y_b, inwards = ISLAND_SOUTH, ISLAND_NORTH, OVERLAP
    else:
        y_a, y_b, inwards = ISLAND_NORTH, ISLAND_SOUTH, -OVERLAP
    half = NECK_WIDTH / 2
    points = np.r_[
        pose_a([(-half, y_a + inwards), (half, y_a + inwards)]),
        pose_b([(half, y_b - inwards), (-half, y_b - inwards)]),
    ]
    gap = float(np.linalg.norm(pose_a([(0, y_a)])[0] - pose_b([(0, y_b)])[0]))
    kappa = joint.info.get('kappa', math.radians(joint.info['dihedral']) / max(gap, 0.1))  # S-necks have theirs
    joint.info.update(gap=gap, kappa=kappa)
    joint.shape = Polygon(points).convex_hull


def relief_slot_y(y, direction, avoid):
    """y of a relief slot: the first that doesn't cut into parts. None if there is none."""
    result = None
    for _ in range(40):
        if not any(y0 - SLOT / 2 < y < y1 + SLOT / 2 for y0, y1 in avoid):
            result = y
            break
        y += 0.1 * direction
    return result


def relief_slots(pose, sign, bridge_y, half_width):
    """Slots in an island beside the end of a bridge. They let more of the bridge bend."""
    edge = island_edge(sign)
    outer = (EAR_EAST if sign > 0 else edge) + 0.6 * sign
    x0, x1 = sorted((outer, edge - RELIEF_DEPTH * sign))
    avoid = RELIEF_AVOID_EAST if sign > 0 else RELIEF_AVOID_WEST
    slots = []
    for direction in (-1, 1):
        y = bridge_y + direction * (half_width + SLOT / 2)
        y = relief_slot_y(y, direction, avoid)
        if y is not None:
            y0, y1 = y - SLOT / 2, y + SLOT / 2
            slots.append(Polygon(pose([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])))
    return slots


def shape_bridge(tree, joint):
    """Shape a bridge. Returns its relief slots."""
    info = joint.info
    pose_a, pose_b = tree.poses[joint.a], tree.poses[joint.b]
    sign, y_a, y_b = info['sx'], info['ya'], info['yb']
    edge_a, edge_b = island_edge(sign), island_edge(-sign)
    root_a, root_b = edge_a - OVERLAP * sign, edge_b + OVERLAP * sign
    half = info['wid'] / 2
    points = np.r_[
        pose_a([(root_a, y_a - half), (root_a, y_a + half)]),
        pose_b([(root_b, y_b + half), (root_b, y_b - half)]),
    ]
    joint.shape = Polygon(points).convex_hull

    gap = float(np.linalg.norm(pose_a([(edge_a, y_a)])[0] - pose_b([(edge_b, y_b)])[0]))
    gap += 2 * RELIEF_DEPTH
    step = abs(info['h'])
    # the S is two equal arcs
    info.update(
        gap=gap,
        bend=math.degrees(math.atan2(2 * step, gap)) + info['dihedral'] / 2,
        kappa=4 * step / gap**2 + math.radians(info['dihedral']) / gap,
    )
    return relief_slots(pose_a, sign, y_a, half) + relief_slots(pose_b, -sign, y_b, half)


def strip_along(path, width):
    return LineString(path).buffer(width / 2, cap_style=2, join_style=2)


def loop_leg_x(tree, key, other):
    """x of a loop's leg, on the side of its key away from the other key."""
    return -tree.x_sign(key, other) * LOOP_LEG_X[key]


def shape_loop(tree, joint):
    """A U: out from the front of island a, across, and back into island b."""
    x_a = loop_leg_x(tree, joint.a, joint.b)
    x_b = tree.x_sign(joint.a, joint.b) * LOOP_LEG_X[joint.b]
    root, bar = ISLAND_SOUTH + OVERLAP, ISLAND_SOUTH - LOOP_DEPTH
    path = np.r_[
        tree.poses[joint.a]([(x_a, root), (x_a, bar)]),
        tree.poses[joint.b]([(x_b, bar), (x_b, root)]),
    ]
    joint.info.update(path=path.tolist(), flat_len=float(LineString(path).length))
    joint.shape = strip_along(path, BRIDGE_WIDTH)


def shape_arm(tree, joint):
    """An L: out of the side of c5r3, then back into the front of c6r2."""
    pose_a, pose_b = tree.poses[joint.a], tree.poses[joint.b]
    sign = tree.x_sign(joint.a, joint.b)
    start = pose_a([(island_edge(sign) - OVERLAP * sign, ARM_Y)])[0]
    end = pose_b([(0.0, ISLAND_SOUTH + OVERLAP)])[0]
    out_of_a = pose_a([(sign, 0.0)])[0] - pose_a([(0.0, 0.0)])[0]
    out_of_b = pose_b([(0.0, -1.0)])[0] - pose_b([(0.0, 0.0)])[0]
    distance, _ = np.linalg.solve(np.array([out_of_a, -out_of_b]).T, end - start)
    path = np.array([start, start + distance * out_of_a, end])
    joint.info.update(path=path.tolist(), flat_len=float(LineString(path).length), w=ARM_WIDTH)
    joint.shape = strip_along(path, ARM_WIDTH)


def shape_joints(tree):
    """Shape every joint. Returns the relief slots to cut."""
    slots = []
    for joint in tree.joints:
        if joint.kind == 'neck':
            shape_neck(tree, joint)
        elif joint.kind == 'bridge':
            slots += shape_bridge(tree, joint)
        elif joint.kind == 'loop':
            shape_loop(tree, joint)
        else:
            shape_arm(tree, joint)
    return slots


# ---------------------------------------------------------------- connector strip
@dataclass
class Strip:
    c4_sign: float  # +1 if c4 is in the positive x direction from c3r4 (left half), else -1
    c2_end: float
    c4_end: float
    outline: list  # in the axes of c3r4
    spine_outline: list
    shape: object  # on the flat board
    spine: object

    @property
    def south(self):
        return STRIP_NORTH - STRIP_DEPTH

    def off_spine(self):
        """The part of the strip that must not touch the loops."""
        return self.shape.difference(self.spine.buffer(STRIP_GAP))


def make_strip(tree):
    c4_sign = tree.x_sign(STRIP_KEY, 'c4r4')
    c4_end = c4_sign * STRIP_C4_END
    c2_end = c4_sign * (STRIP_C4_END - STRIP_LENGTH)

    north, south = STRIP_NORTH, STRIP_NORTH - STRIP_DEPTH
    outline = [
        (c2_end, north),
        (c4_end, north),
        (c4_end, south + STRIP_CHAMFER),
        (c4_end - c4_sign * STRIP_CHAMFER, south),
        (c2_end, south),
    ]
    spine_outline = [
        (-SPINE_HALF_WIDTH, SPINE_NORTH),
        (SPINE_HALF_WIDTH, SPINE_NORTH),
        (SPINE_STRIP_HALF_WIDTH, north - OVERLAP),
        (-SPINE_STRIP_HALF_WIDTH, north - OVERLAP),
    ]
    pose = tree.poses[STRIP_KEY]
    shape, spine = Polygon(pose(outline)), Polygon(pose(spine_outline))
    return Strip(c4_sign, c2_end, c4_end, outline, spine_outline, shape, spine)


# ---------------------------------------------------------------- lips
def bottom_lip_position(tree, strip, column):
    """Where a column's front lip is: the key, and the middle of the edge in the key's axes."""
    key = key_id(column, tree.rows[column][-1])
    x, y = 0.0, ISLAND_SOUTH
    if column in (2, 3):
        # on the strip's front edge
        centre = tree.poses[key]([(0.0, 0.0)])
        key = STRIP_KEY
        x = float(tree.poses[STRIP_KEY].inv(centre)[0][0])
        y = strip.south
    elif column == 4:
        # on the loop
        x = loop_leg_x(tree, key, 'c3r4')
        y = ISLAND_SOUTH - LOOP_DEPTH - BRIDGE_WIDTH / 2
    elif column == 6:
        # beside the arm
        outer = -tree.x_sign(key, 'c5r3')
        x = (outer * ARM_WIDTH / 2 + island_edge(outer)) / 2
    return key, x, y


def make_lip(tree, column, end, key, x, y):
    """A lip's entry in the layout file. Its points are in the case's coordinates."""
    sign = 1.0 if end == 'top' else -1.0
    west, east = x - LIP_W / 2, x + LIP_W / 2
    inner, outer = y - sign * OVERLAP, y + sign * LIP_OUT
    lip = Polygon([(west, inner), (east, inner), (east, outer), (west, outer)])
    west, east = west - LIP_KEEP, east + LIP_KEEP
    inner, outer = y - sign * LIP_KEEP, y + sign * (LIP_OUT + LIP_KEEP)
    keepout = Polygon([(west, inner), (east, inner), (east, outer), (west, outer)])

    pose, frame = tree.poses[key], tree.frames[key]
    centre = frame @ np.array([x, y + sign * LIP_OUT / 2, 0, 1])
    edge = frame @ np.array([x, y + sign * LIP_OUT, 0, 1])
    return {
        'col': column,
        'end': end,
        'key': key,
        'local': [x, y, sign],
        'flat': float_points(pose.place(lip).exterior.coords),
        'keep': float_points(pose.place(keepout).exterior.coords),
        'centre': centre[:3].tolist(),
        'out': (frame[:3, :3] @ [0, sign, 0]).tolist(),
        'along': (frame[:3, :3] @ [1, 0, 0]).tolist(),
        'normal': frame[:3, 2].tolist(),
        'edge': edge[:3].tolist(),
    }


def make_lips(tree, strip):
    lips = []
    for column in COLUMNS:
        top_key = key_id(column, tree.rows[column][0])
        lips.append(make_lip(tree, column, 'top', top_key, 0.0, ISLAND_NORTH))
        key, x, y = bottom_lip_position(tree, strip, column)
        lips.append(make_lip(tree, column, 'bottom', key, x, y))
    return lips


# ---------------------------------------------------------------- outline
def trim_strip(strip, islands):
    """Cut the strip's corners back from the islands around it."""
    others = unary_union([shape for key, shape in islands.items() if key != STRIP_KEY])
    strip.shape = strip.shape.difference(others.buffer(SLOT_BUFFER))


def trim_joints(tree, strip, lip_shapes):
    """Cut a slot between each joint and anything that it must not touch."""
    ears = [tree.poses[key].place(ear_outline()) for key in tree.frames]
    strip_off_spine = strip.off_spine()
    for joint in tree.joints:
        if joint.kind != 'neck':
            avoid = [shape for shape in ears + lip_shapes if not shape.intersects(joint.shape)]
            avoid.append(strip_off_spine)
            trimmed = joint.shape.difference(unary_union(avoid).buffer(SLOT_BUFFER))
            if trimmed.area < joint.shape.area - 1e-6:
                joint.info['trimmed'] = round(joint.shape.area - trimmed.area, 3)
                joint.shape = trimmed


# ---------------------------------------------------------------- checks
def too_close(distance, minimum=SLOT):
    return distance < minimum - 1e-3


def check_islands(tree, islands):
    joined = {frozenset((joint.a, joint.b)) for joint in tree.joints}
    for a, b in itertools.combinations(islands, 2):
        distance = islands[a].distance(islands[b])
        if frozenset((a, b)) not in joined and too_close(distance):
            yield f'islands {a} {b} only {distance:.2f} mm apart'


def check_joints(tree, islands):
    for joint in tree.joints:
        for key, island in islands.items():
            distance = joint.shape.distance(island)
            if key not in (joint.a, joint.b) and too_close(distance):
                yield f'{joint.name} within {distance:.2f} mm of island {key}'


def check_lips(tree, islands, strip, lips):
    for lip in lips:
        key, name = lip['key'], f"lip {lip['key']} {lip['end']}"
        keepout = Polygon(lip['keep'])
        for other, island in islands.items():
            distance = keepout.distance(island)
            if other != key and distance < LIP_CLEARANCE:
                yield f'{name} within {distance:.2f} mm of island {other}'
        for joint in tree.joints:
            distance = keepout.distance(joint.shape)
            if key not in (joint.a, joint.b) and distance < LIP_CLEARANCE:
                yield f'{name} within {distance:.2f} mm of {joint.name}'
        if key != STRIP_KEY and keepout.distance(strip.shape) < LIP_CLEARANCE:
            yield f'{name} near the strip'


def check_strip(tree, islands, strip):
    for key, island in islands.items():
        if key != STRIP_KEY:
            for name, shape in (('strip', strip.shape), ('spine', strip.spine)):
                distance = shape.distance(island)
                if too_close(distance):
                    yield f'{name} within {distance:.2f} mm of island {key}'
    # the strip may touch the loops only through the spine
    off_spine = strip.off_spine()
    for joint in tree.joints:
        if joint.kind == 'loop':
            distance = off_spine.distance(joint.shape)
            close = distance < STRIP_GAP - 0.01
        else:
            distance = strip.shape.distance(joint.shape)
            close = too_close(distance)
        if close:
            yield f'strip within {distance:.2f} mm of {joint.name}'


# ---------------------------------------------------------------- the layout
def layout_document(side, tree, strip, lips, outline_rings, problems):
    return {
        'side': side,
        'z_mid': Z_MID,
        'pcb_t': PCB_T,
        'keys': {
            key: {'pose': tree.poses[key].tolist(), 'M': frame.tolist()}
            for key, frame in tree.frames.items()
        },
        'island': list(island_outline().exterior.coords),
        'outline': outline_rings,
        'joints': [{'kind': j.kind, 'A': j.a, 'B': j.b, **j.info} for j in tree.joints],
        'strip': {
            'parent': STRIP_KEY,
            'poly': [list(map(float, point)) for point in strip.outline],
            'x0': strip.c2_end,
            'x1': strip.c4_end,
            's4': strip.c4_sign,
            'yn': STRIP_NORTH,
            'd': STRIP_DEPTH,
            'spine': [list(point) for point in strip.spine_outline],
        },
        'lips': lips,
        'problems': problems,
    }


def joint_report(joint):
    """One line about a joint. kappa: how tightly it bends, radians per mm."""
    info = joint.info
    line = f"{joint.kind:6s} {joint.a}-{joint.b}: dihedral {info['dihedral']:5.1f}"
    if 'gap' in info:
        line += f" gap {info['gap']:5.2f}"
    if 'bend' in info:
        line += f" h {info['h']:+5.2f} bend/end {info['bend']:5.1f} deg"
    if 'kappa' in info:
        line += f" kappa {info['kappa']:.3f}"
        if info['kappa'] > KAPPA_MAX * 1.35:
            line += ' HIGH'
    if 'flat_len' in info:
        line += f" flat {info['flat_len']:.1f}"
    return line


def print_report(side, tree, strip, outline, problems):
    print(
        f'== {side}: outline {outline.bounds}, area {outline.area:.0f} mm2; '
        f'strip c3r4-local x {strip.c2_end:.2f} (c2 end)..{strip.c4_end:.2f} (c4 end), '
        f'y {strip.south:.2f}..{STRIP_NORTH:.2f}'
    )
    for joint in tree.joints:
        print(joint_report(joint))
    for problem in problems:
        print('  PROBLEM', problem)


def build(side):
    tree = KeyTree(side)
    slots = shape_joints(tree)
    strip = make_strip(tree)
    lips = make_lips(tree, strip)
    islands = {key: tree.island(key) for key in tree.frames}
    lip_shapes = [Polygon(lip['flat']) for lip in lips]

    trim_strip(strip, islands)
    trim_joints(tree, strip, lip_shapes)
    joint_shapes = [joint.shape for joint in tree.joints]
    parts = [*islands.values(), *joint_shapes, strip.shape, strip.spine, *lip_shapes]
    outline, outline_rings = make_outline(unary_union(parts).difference(unary_union(slots)))

    problems = [
        *check_islands(tree, islands),
        *check_joints(tree, islands),
        *check_lips(tree, islands, strip, lips),
        *check_strip(tree, islands, strip),
        *check_outline(outline),
        *check_number_row(tree.frames),
    ]
    document = layout_document(side, tree, strip, lips, outline_rings, problems)
    with open(os.path.join(HERE, f'layout_{side}.json'), 'w') as f:
        json.dump(document, f, indent=1)
    print_report(side, tree, strip, outline, problems)
    return problems


# ---------------------------------------------------------------- strip connectors
J1_LENGTH = 24.35  # of the Molex connector that the place was made for
J2_LENGTH = 20.4  # of the 2x8 header
CONNECTOR_END_GAP = 0.3  # from a connector to the strip's end
CONNECTOR_Y = 3.9  # from the strip's back edge to the middle of the connectors


def strip_parts(layout):
    """The middles of J1 and J2, in the axes of c3r4."""
    strip = layout['strip']
    y = strip['yn'] - CONNECTOR_Y
    j1_inset = CONNECTOR_END_GAP + J1_LENGTH / 2
    j2_inset = CONNECTOR_END_GAP + J2_LENGTH / 2
    return {
        'J1': (strip['x1'] - strip['s4'] * j1_inset, y),
        'J2': (strip['x0'] + strip['s4'] * j2_inset, y),
    }


if __name__ == '__main__':
    problems = [problem for side in sys.argv[1:] or ['L', 'R'] for problem in build(side)]
    if problems:
        sys.exit(
            'the key-well board cannot be made, for the reasons above: bring the options of [layout] in '
            'odyssey.toml closer to their defaults'
        )
