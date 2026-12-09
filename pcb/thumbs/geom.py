"""geom.py: work out the shape of the thumb boards.

    python3 geom.py [L] [R]      -> layout_<side>.json, and prints a report of the joints

Like the key-well board (well/geom.py), the board is cut into islands, one under each key, connected
by narrow joints that bend:

    connectors and U2
      |-- neck to U3
      |-- arm, past U3's outer side, to N
            |-- neck to T2
                  |-- neck to T3

The upper keys are about 3 mm higher than the lower ones, so the arm bends into an S. It can't go
between U2 and U3, where the gap is too narrow.

Flat coordinates, in mm: x and y of the key U2, seen from the keycaps. KiCad's y is the other way
round. The right half's keys are mirrored in x, but its parts can't be: they are turned instead.
"""

import itertools
import json
import math
import os
import sys
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np

try:
    from shapely.geometry import LineString, Polygon, box
    from shapely.ops import unary_union
except ImportError:  # KiCad's python: gen_thumbs.py only needs the constants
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
    hinge_axis,
    hinge_point,
    make_outline,
    pcb_frame,
    position_in,
    read_holders,
    rings,
    unfold,
)

KEYS = ('U2', 'U3', 'N', 'T2', 'T3')
U_KEYS = ('U2', 'U3')
T_KEYS = ('N', 'T2', 'T3')
T_NECKS = (('N', 'T2'), ('T2', 'T3'))

# Keys whose switch footprint and parts are turned 180 degrees about the key's centre (socket south,
# LED north, as on the key-well board). The key frame, the holder's pose, stays.
TURN180 = {'U2', 'U3'}

# ---- parts, in the switch's own axes
SOCKET_PADS = ((-7.085, 2.54), (5.842, 5.08))  # Kailh CPG151101S11
SOCKET_PAD_HALF = (1.275, 1.25)
LED = (0.0, -5.08)  # SK6812MINI-E reverse mount, under the MX LED window
# half the size of the area that the pads cover
LED_HALF = (3.4, 1.16)
DIODE_HALF = (2.10, 0.60)  # 1N4148W SOD-123
CAP_HALF = (0.76, 0.31)  # 100 nF 0402

# ---- islands
U_HALF_LENGTH = 8.6
U_OUTER = 8.0  # the case is close at the outer front corners
U_GAP_SIDE = 6.45  # as narrow as the parts allow, on the side of the other U key
U_BUMP_ROOT = 6.0  # where the bumps around the socket's pads start
PAD_EDGE = 0.35  # from a pad to the edge: 0.05 more than the rule
T_Y0, T_Y1 = -7.1, 7.0  # 0.5 past the hole for the LED
T_FRONT_MARGIN = 0.5  # past the diode and cap
T_BACK_MARGIN = 0.85  # past the socket pad
T_BACK_STRIP = 2.5  # for tracks behind the sockets; narrower if the upper keys are close

# ---- joints
ARM_WIDTH = 3.8  # for 8 tracks
T_NECK_WIDTH = 5.0
U_NECK_Y = (10.0, 16.0)  # the U2|U3 neck, behind the keys
U_NECK_BEND = 3.0  # length of it that can bend
HOLDER_HALF = 9.0  # half the width of N's holder
TAB_PAST_HOLDER = 0.5  # N's tab ends this far past the holder, and only then can the arm bend
TAB_HALF_WIDTH = ARM_WIDTH / 2 + 0.6
KAPPA_MAX = 1 / 30.0  # rad/mm, the tightest bend allowed for the arm: at a radius of 30 mm the surface stretches by 1 %
NECK_KAPPA_MAX = 0.06  # and for the necks, as on the key-well board

# ---- the "zone", where the connectors are, in U2's axes; x is measured toward U3
ZONE_FRONT, ZONE_BACK = 8.0, 26.5
ZONE_BLOCK_FRONT = U_NECK_Y[1] + SLOT  # front of the part behind U3
ROOT_Y_MAX = ZONE_BLOCK_FRONT  # the arm starts in front of the connectors
ZONE_EAST = 31.2  # at least; it goes out to the arm's outer edge
# the side away from U3: straight, then leaning out to avoid the key-well board
ZONE_WEST_X, ZONE_WEST_BEND, ZONE_WEST_LEAN = 2.0, 12.1, 0.195
# a corner is cut off here, to make room for a clip
ZONE_CHAMFER_Y, ZONE_CHAMFER_X, ZONE_CHAMFER_CORNER = 21.5, 7.5, (6.0, 24.0)
U3_EXTENSION_X = 2.0  # U3's back extension goes this far past U3's middle
MOLEX_AT = (10.3, 21.0)  # the middle of J1
HEADER_AT = (24.7, 21.0)  # the middle of J2
# room for the connectors: length, depth, height below the board
MOLEX_BOX = (14.45, 5.4, 5.6)  # Molex 39-53-2105
HEADER_BOX = (12.7, 5.1, 12.0)  # a 2x5 header with a plug


def key_frames(side):
    meta = read_holders()
    frames = {}
    for key, matrix in zip(meta['ids'], meta['trsfs']):
        if key in KEYS:
            frame = np.array(matrix, float).reshape(4, 4)
            frame[2, 3] -= meta['floorZ']
            frames[key] = pcb_frame(frame, side)
    return frames


def key_signs(frames):
    """Sign of a direction in the key's axes: for a U key toward the other one, for a T key to the
    front.
    """
    return {
        'U2': 1.0 if position_in(frames['U2'], frames['U3'])[0] > 0 else -1.0,
        'U3': 1.0 if position_in(frames['U3'], frames['U2'])[0] > 0 else -1.0,
        **{key: 1.0 if frames[key][1, 0] < 0 else -1.0 for key in T_KEYS},
    }


def box_between(xa, xb, ya, yb):
    return box(min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb))


def centred_box(x, y, half_x, half_y):
    return box(x - half_x, y - half_y, x + half_x, y + half_y)


# ---------------------------------------------------------------- per-key parts and islands
def key_parts(key, sign):
    """Where a key's switch, LED, diode and capacitor are, in the switch's axes: x, y, angle."""
    parts = {'SW': (0.0, 0.0, 0.0), 'L': (*LED, 0.0)}
    if key in U_KEYS:
        # upright beside the LED, as the holder's wall is in the way at the front
        parts['D'] = (sign * 4.9, -4.0, 90.0)
        parts['C'] = (-sign * 4.6, -4.0, 90.0)
    else:
        # at the front, along the key
        parts['D'] = (sign * 9.3, -3.7, 90.0)
        parts['C'] = (sign * 9.3, 0.1, 90.0)
    if key in TURN180:
        parts = {name: (-x, -y, (r + 180.0) % 360) for name, (x, y, r) in parts.items()}
    return parts


def socket_pad_boxes(key):
    turn = -1.0 if key in TURN180 else 1.0
    return [centred_box(turn * x, turn * y, *SOCKET_PAD_HALF) for x, y in SOCKET_PADS]


def pad_boxes(key, sign):
    """The area that the pads of a key's parts cover, in the switch's axes."""
    parts = key_parts(key, sign)
    boxes = socket_pad_boxes(key) + [centred_box(*parts['L'][:2], *LED_HALF)]
    for name, (along, across) in (('D', DIODE_HALF), ('C', CAP_HALF)):
        x, y, rotation = parts[name]
        if rotation % 180:
            along, across = across, along
        boxes.append(centred_box(x, y, along, across))
    return boxes


def u_island(key, sign):
    """The island of an upper key (U2, U3): a rectangle, cut short on the side of the gap between the two,
    with bumps where a socket pad would otherwise be too near its edge.
    """
    y0, y1 = -U_HALF_LENGTH, U_HALF_LENGTH
    if sign > 0:
        beyond_gap_side = box(U_GAP_SIDE, y0 - 1, 20, y1 + 1)
    else:
        beyond_gap_side = box(-20, y0 - 1, -U_GAP_SIDE, y1 + 1)
    island = box(-U_OUTER, y0, U_OUTER, y1).difference(beyond_gap_side)
    for pad in socket_pad_boxes(key):
        needed = pad.buffer(PAD_EDGE, join_style=2)
        if not needed.within(island):
            x0, pad_y0, x1, pad_y1 = needed.bounds
            if x0 < 0:
                bump = box(x0, pad_y0, -U_BUMP_ROOT, pad_y1)
            else:
                bump = box(U_BUMP_ROOT, pad_y0, x1, pad_y1)
            island = island.union(bump)
    return island


def t_island(key, sign, back_strip):
    """The island of a lower key (T3, T2, N): a rectangle around all its pads."""
    pads = pad_boxes(key, sign)
    xs = [pad.bounds[0] for pad in pads] + [pad.bounds[2] for pad in pads]
    front = max(sign * x for x in xs) + T_FRONT_MARGIN
    back = max(-sign * x for x in xs) + T_BACK_MARGIN + back_strip
    x0, x1 = sorted((sign * front, -sign * back))
    return box(x0, T_Y0, x1, T_Y1)


def island_outline(key, sign, back_strip):
    return u_island(key, sign) if key in U_KEYS else t_island(key, sign, back_strip)


class Edge(NamedTuple):
    """A straight edge of an island, in the key's axes."""

    axis: str  # the edge faces along x or y
    sign: float  # in this direction
    position: float

    def point(self, along, out):
        """The point at a position along the edge, and a distance out from it."""
        across = self.position + self.sign * out
        return (across, along) if self.axis == 'x' else (along, across)

    def rectangle(self, along, half_width, inside, outside):
        a0, a1 = along - half_width, along + half_width
        return Polygon(
            [
                self.point(a0, -inside),
                self.point(a1, -inside),
                self.point(a1, outside),
                self.point(a0, outside),
            ]
        )

    def vectors(self):
        """Unit vectors out from the edge and along it."""
        if self.axis == 'x':
            result = (self.sign, 0, 0), (0, 1, 0)
        else:
            result = (0, self.sign, 0), (1, 0, 0)
        return result


def t_edges(island, sign):
    """The front and back edge of a lower thumb key's island."""
    x0, _, x1, _ = island.bounds
    front, back = (x1, x0) if sign > 0 else (x0, x1)
    return Edge('x', sign, front), Edge('x', -sign, back)


# ---------------------------------------------------------------- the board
class Board:
    """The keys of one half, where they are on the flat board, and the board's parts."""

    def __init__(self, side, back_strip):
        self.frames = key_frames(side)
        self.signs = key_signs(self.frames)
        self.g = self.signs['U2']  # direction of U3 in x
        # in the keys' axes
        self.islands = {key: island_outline(key, self.signs[key], back_strip) for key in KEYS}
        self.poses = {'U2': Pose()}
        unfolded = unfold(self.frames['U2'], self.frames['U3'])
        self.poses['U3'] = Pose(flat_angle(unfolded), *unfolded[:2, 3])
        # the line where the U2 and U3 planes meet runs along y
        self.u_hinge_x = float(self.hinge_in('U2', 'U3')[0])
        self.parts = []  # polygons that make up the board
        self.owners = []  # (key, polygon): the key that each part of the board bends along with
        self.no_vias = []
        self.joints = []

    def hinge_in(self, a, b):
        """A point on the line where the planes of a and b meet, in a's axes."""
        point = hinge_point(self.frames[a], self.frames[b])
        return (np.linalg.inv(self.frames[a]) @ np.r_[point, 1])[:2]

    def hinge_direction_in(self, a, b):
        axis, _ = hinge_axis(self.frames[a], self.frames[b])
        return (np.linalg.inv(self.frames[a])[:3, :3] @ axis)[:2]

    def dihedral(self, a, b):
        return dihedral(self.frames[a], self.frames[b])

    def flat_island(self, key):
        return self.poses[key].place(self.islands[key])

    def outermost(self, polygon):
        """How far a polygon reaches toward U3's outer side."""
        return max(self.g * x for x, _ in polygon.exterior.coords)

    def add_part(self, polygon, owner=None):
        self.parts.append(polygon)
        if owner is not None:
            self.owners.append((owner, polygon))


# ---------------------------------------------------------------- arm
@dataclass
class ArmRoute:
    """The arm's way past U3. x is measured toward U3's outer side."""

    inner_x: float  # one slot past U3's extension
    centre_x: float
    root_y: float  # where the arm starts
    u3_outer_x: float


def arm_route(board, root_shift):
    """The zone reaches down beside U3's extension and ends a little behind U3. From there the arm
    goes on, one slot away from U3. With a root_shift, it starts this much further back.
    """
    u3 = board.flat_island('U3')
    u3_outer = board.outermost(u3)
    extension_end = (-board.signs['U3'] * U3_EXTENSION_X, board.islands['U3'].bounds[3])
    return ArmRoute(
        inner_x=board.g * board.poses['U3']([extension_end])[0][0] + SLOT,
        centre_x=u3_outer + SLOT + ARM_WIDTH / 2,
        root_y=max(y for _, y in u3.exterior.coords) + LIP_OUT + SLOT + root_shift,
        u3_outer_x=u3_outer,
    )


@dataclass
class TabPlan:
    """The tab on N's outer side, where the arm ends."""

    edge: Edge
    length: float
    start: float  # where along the edge to try first
    direction: float  # and in which direction to go on


def plan_tab(board):
    """Where the arm arrives at N: on the edge of N's island that faces outward the most, as near to U3 as
    possible. A tab sticks out there for the arm to land on.
    """
    # the pivot doesn't matter here: it changes N's position but not its angle
    angle = flat_angle(unfold(board.frames['U2'], board.frames['N']))
    c, s = math.cos(angle), math.sin(angle)
    flat_x, flat_y = np.array([c, s]), np.array([-s, c])  # N's axes on the flat board

    x0, y0, x1, y1 = board.islands['N'].bounds
    edges = [Edge('x', -1, x0), Edge('x', 1, x1), Edge('y', -1, y0), Edge('y', 1, y1)]

    def outwardness(edge):
        axis = flat_x if edge.axis == 'x' else flat_y
        return board.g * (edge.sign * axis)[0]

    edge = max(edges, key=outwardness)
    if edge.axis == 'x':
        low, high, towards_u3 = y0, y1, flat_y[1]
    else:
        low, high, towards_u3 = x0, x1, flat_x[1]
    if towards_u3 > 0:
        start = high - TAB_HALF_WIDTH - 0.3
    else:
        start = low + TAB_HALF_WIDTH + 0.3
    length = HOLDER_HALF + TAB_PAST_HOLDER - abs(edge.position)
    return TabPlan(edge, length, start, -np.sign(towards_u3))


@dataclass
class Arm:
    route: ArmRoute
    tab_along: float  # where the tab is along N's edge
    tab_length: float
    tab: object  # on the flat board
    shape: object
    path: np.ndarray  # the arm's middle line
    free_length: float
    step: float
    excess: float  # extra length, for the S bend
    poses: dict
    islands: dict  # on the flat board
    clearance: float  # gap to the other islands
    n_clearance: float

    def kappa(self, turn, step_factor=4):
        """Curvature (1 / bend radius) that the turn and the step (an S bend of two arcs) need."""
        step_kappa = step_factor * abs(self.step) / self.free_length**2
        return step_kappa + math.radians(turn) / self.free_length


def unfold_t_row(board, root, tab_end):
    """Unfold N, T2 and T3 through an arm from a point in U2's axes to one in N's.

    Returns where all the keys are, the arm's step in height, and its extra length.
    """
    start = board.frames['U2'] @ np.r_[root, 0, 1]
    end = board.frames['N'] @ np.r_[tab_end, 0, 1]
    unfolded = unfold(board.frames['U2'], board.frames['N'], (start[:3] + end[:3]) / 2)
    angle, offset = flat_angle(unfolded), unfolded[:2, 3].copy()
    step = float(unfolded[2, 3])
    reach = Pose(angle, *offset)([tab_end])[0] - root
    length = float(np.linalg.norm(reach))
    excess = S_BEND_EXCESS * step * step / length
    direction = reach / length

    poses = {**board.poses, 'N': Pose(angle, *(offset + excess * direction))}
    for a, b in T_NECKS:
        unfolded = unfold(board.frames[a], board.frames[b])
        poses[b] = poses[a].compose(flat_angle(unfolded), unfolded[:2, 3])
    return poses, step, excess


def make_arm(board, route, plan, along):
    """The arm to a tab at a position along N's edge, and the lower keys placed by it."""
    g, edge = board.g, plan.edge
    tab_end = np.array(edge.point(along, plan.length))
    root = np.array([g * route.centre_x, route.root_y])
    poses, step, excess = unfold_t_row(board, root, tab_end)
    pose_n = poses['N']
    islands = {key: poses[key].place(board.islands[key]) for key in KEYS}
    tab = pose_n.place(edge.rectangle(along, TAB_HALF_WIDTH, OVERLAP, plan.length))

    end = pose_n([tab_end])[0]
    outwards = pose_n([edge.point(along, plan.length + 1.0)])[0] - end
    approach = end + 1.0 * outwards
    beyond_holder = board.outermost(islands['N']) + plan.length + ARM_WIDTH / 2
    leg_x = g * max(route.centre_x, g * approach[0], beyond_holder)
    centre = np.array([[leg_x, route.root_y], [leg_x, approach[1]], approach, end])
    path = np.vstack([centre[0] + [0, OVERLAP], centre[1:-1], end - OVERLAP * outwards])
    shape = LineString(path).buffer(ARM_WIDTH / 2, cap_style=2, join_style=2)

    in_zone = box_between(-60, 60, route.root_y - 0.01, 60)
    free = shape.difference(in_zone).difference(tab.buffer(0.01))
    others = [islands[key] for key in KEYS if key != 'N']
    arm_clearance = min(free.distance(island) for island in others)
    tab_clearance = min(tab.distance(island) for island in others)
    return Arm(
        route=route,
        tab_along=along,
        tab_length=plan.length,
        tab=tab,
        shape=shape,
        path=path,
        free_length=float(LineString(centre).length),
        step=step,
        excess=excess,
        poses=poses,
        islands=islands,
        clearance=min(arm_clearance, tab_clearance - 0.2),
        n_clearance=free.distance(islands['N']),
    )


def find_arm(board, route, plan):
    """The arm whose tab is nearest to U3, with room for the slots."""
    result = None
    for i in range(60):
        along = float(plan.start + plan.direction * 0.2 * i)
        arm = make_arm(board, route, plan, along)
        if arm.clearance >= SLOT - 1e-6 and arm.n_clearance >= plan.length - 0.05:
            result = arm
            break
    return result


def possible_arms(side):
    """The boards and arms to choose from, the best first. An arm that starts further back is longer, and so
    bends less. Lower islands with a narrower strip at the back stay further from the upper keys.
    """
    for back_strip in np.arange(T_BACK_STRIP, -1e-6, -0.1):
        board = Board(side, back_strip)
        plan = plan_tab(board)
        root_shift = 0.0
        while arm_route(board, root_shift).root_y <= ROOT_Y_MAX:
            arm = find_arm(board, arm_route(board, root_shift), plan)
            if arm is not None:
                board.poses = arm.poses
                yield board, arm
            root_shift += 0.5


def place_arm(side):
    """The keys on the board, and the arm: the first without a problem. If all have one, the first of all."""
    first, good = None, None
    for board, arm in possible_arms(side):
        first = first or (board, arm)
        problems = [
            *check_islands(arm.islands),
            *check_lips(arm.islands, make_lips(board)),
            *check_arm_bend(board, arm),
        ]
        if not problems:
            good = board, arm
            break
    if first is None:
        sys.exit(
            'the thumb board has no room for the arm between the upper and the lower thumb keys:'
            ' move the thumb options in [layout] closer to their defaults'
        )
    board, arm = good or first
    board.poses = arm.poses
    return board, arm


# ---------------------------------------------------------------- zone and joints
def zone_west(y):
    return ZONE_WEST_X - ZONE_WEST_LEAN * max(0.0, y - ZONE_WEST_BEND)


def make_zone(board, route, arm):
    """The stiff area behind U2 that carries the connectors, and from which the arm starts."""
    neck_x = board.g * board.u_hinge_x - U_NECK_BEND / 2
    east = max(ZONE_EAST, board.outermost(arm.shape))
    points = [
        (zone_west(ZONE_FRONT), ZONE_FRONT),
        (neck_x, ZONE_FRONT),
        (neck_x, ZONE_BLOCK_FRONT),
        (route.inner_x, ZONE_BLOCK_FRONT),
        (route.inner_x, route.root_y),
        (east, route.root_y),
        (east, ZONE_BACK),
        (ZONE_CHAMFER_X, ZONE_BACK),
        ZONE_CHAMFER_CORNER,
        (zone_west(ZONE_CHAMFER_Y), ZONE_CHAMFER_Y),
        (zone_west(ZONE_WEST_BEND), ZONE_WEST_BEND),
    ]
    return Polygon([(board.g * x, y) for x, y in points])


def make_u3_extension(board):
    """The rectangle behind U3."""
    sign = board.signs['U3']
    back = board.islands['U3'].bounds[3]
    ends = board.poses['U3']([(-sign * U3_EXTENSION_X, back), (sign * 6.0, back)])
    neck_x = board.u_hinge_x + board.g * U_NECK_BEND / 2
    return box_between(neck_x, ends[0][0], min(ends[:, 1]) - OVERLAP, U_NECK_Y[1])


def add_u_neck(board):
    """The joint between U2 and U3: a straight strip over the line where their planes meet."""
    x, g = board.u_hinge_x, board.g
    half, rooted = U_NECK_BEND / 2, U_NECK_BEND / 2 + OVERLAP
    turn = board.dihedral('U2', 'U3')
    board.add_part(box_between(x - g * rooted, x + g * rooted, *U_NECK_Y))
    board.no_vias.append(box_between(x - g * half, x + g * half, *U_NECK_Y))
    board.joints.append(
        {
            'kind': 'neck',
            'A': 'U2',
            'B': 'U3',
            'dihedral': turn,
            'gap': U_NECK_BEND,
            'width': U_NECK_Y[1] - U_NECK_Y[0],
            'where': 'behind the keys, on the hinge line',
            'hinge_x': x,
            'kappa': math.radians(turn) / U_NECK_BEND,
        }
    )


def add_arm(board, arm, zone):
    """Add the arm to the board."""
    board.add_part(arm.shape, owner='arm')
    bending = LineString(arm.path[:-1]).buffer(ARM_WIDTH / 2 + 0.2, cap_style=2, join_style=2)
    board.no_vias.append(
        bending.difference(zone).difference(arm.islands['N']).difference(arm.tab)
    )
    turn = board.dihedral('U2', 'N')
    length = arm.free_length
    board.joints.append(
        {
            'kind': 'arm',
            'A': 'U2',
            'B': 'N',
            'dihedral': turn,
            'h': arm.step,
            'gap': length,
            'width': ARM_WIDTH,
            'kappa': arm.kappa(turn),
            'kappa_cubic': arm.kappa(turn, 6),  # the tightest bend, if the S is a cubic curve
            'n_root_y': arm.tab_along,
            'n_tab': arm.tab_length,
            'arm_clear': arm.clearance,
            'excess': arm.excess,
            'arm_x': board.g * arm.route.centre_x,
            'slots': (arm.route.centre_x - ARM_WIDTH / 2 - arm.route.u3_outer_x,),
            'path': arm.path.tolist(),
            'where': 'zone outer end -> U3 outer side -> N outer side',
        }
    )


def back_strip(board, key):
    """From which x to which x the neck behind a lower key goes."""
    _, back = t_edges(board.islands[key], board.signs[key])
    return sorted((back.position + board.signs[key] * T_NECK_WIDTH, back.position))


def add_t_neck(board, a, b):
    """The joint between two neighbouring lower keys, at the back of the gap between them."""
    pose_a, pose_b = board.poses[a], board.poses[b]
    xs_a, xs_b = back_strip(board, a), back_strip(board, b)
    side = 1.0 if position_in(board.frames[a], board.frames[b])[1] > 0 else -1.0  # is b behind or in front of a?
    y_a, y_b = (T_Y1, T_Y0) if side > 0 else (T_Y0, T_Y1)
    root_a, root_b = y_a - side * OVERLAP, y_b + side * OVERLAP
    neck = Polygon(
        np.r_[
            pose_a([(xs_a[0], root_a), (xs_a[1], root_a)]),
            pose_b([(xs_b[1], root_b), (xs_b[0], root_b)]),
        ]
    ).convex_hull
    board.add_part(neck)
    board.no_vias.append(neck.difference(board.flat_island(a)).difference(board.flat_island(b)))

    # each half of the neck moves with the key on its side
    hinge = board.hinge_in(a, b)
    origin = pose_a([hinge])[0]
    direction = pose_a([hinge + board.hinge_direction_in(a, b)])[0] - origin
    normal = np.array([-direction[1], direction[0]])
    towards_b = np.sign((pose_b([(0, 0)])[0] - origin) @ normal)

    def half_plane(sign):
        start, end = origin - 40 * direction, origin + 40 * direction
        return Polygon([start, end, end + sign * 40 * normal, start + sign * 40 * normal])

    board.owners.append((a, neck.intersection(half_plane(-towards_b))))
    board.owners.append((b, neck.intersection(half_plane(towards_b))))

    middle_a = pose_a([(np.mean(xs_a), y_a)])[0]
    middle_b = pose_b([(np.mean(xs_b), y_b)])[0]
    gap = float(np.linalg.norm(middle_a - middle_b))
    hinge_offset = abs((middle_a + middle_b) / 2 - origin) @ normal
    turn = board.dihedral(a, b)
    board.joints.append(
        {
            'kind': 'neck',
            'A': a,
            'B': b,
            'dihedral': turn,
            'gap': gap,
            'width': T_NECK_WIDTH,
            'kappa': math.radians(turn) / gap,
            'hinge_off': float(abs(hinge_offset)),
            'where': 'back of the gap, on the hinge line',
        }
    )


# ---------------------------------------------------------------- lips
def u_lip_edges(board, key):
    """A U key's two lips, as (end, edge, position along the edge)."""
    sign = board.signs[key]
    _, front_y, _, back_y = board.islands[key].bounds
    front, back = Edge('y', -1.0, front_y), Edge('y', 1.0, back_y)
    # the front lip is at the corner farther from the lip of the key in front
    below = {'U2': 'T2', 'U3': 'N'}[key]
    _, (_, below_edge, below_along) = t_lip_edges(board, below)
    below_lip = board.poses[below]([below_edge.point(below_along, 0)])[0]

    def distance(along):
        return float(np.linalg.norm(board.poses[key]([(along, front_y)])[0] - below_lip))

    front_along = max((-sign * 5.5, sign * 5.5), key=distance)
    # the back one is at the outer side, as the zone is in the way on the other
    return ('front', front, front_along), ('back', back, -sign * 5.0)


def t_lip_edges(board, key):
    front, back = t_edges(board.islands[key], board.signs[key])
    return ('front', front, 3.0), ('back', back, 2.5)


def make_lip(board, key, end, edge, along):
    """A lip's entry in the layout file. Its points are in the case's coordinates."""
    lip = edge.rectangle(along, LIP_W / 2, OVERLAP, LIP_OUT)
    keepout = edge.rectangle(along, LIP_W / 2 + LIP_KEEP, LIP_KEEP, LIP_OUT + LIP_KEEP)
    out_vector, along_vector = edge.vectors()
    frame, pose = board.frames[key], board.poses[key]
    rotation = frame[:3, :3]

    def to_case(point):
        return (frame @ np.r_[point, 0, 1])[:3].tolist()

    return {
        'key': key,
        'end': end,
        'local_keep': list(keepout.exterior.coords)[:-1],
        'flat': float_points(pose.place(lip).exterior.coords),
        'keep': float_points(pose.place(keepout).exterior.coords),
        'centre': to_case(edge.point(along, LIP_OUT / 2)),
        'edge': to_case(edge.point(along, LIP_OUT)),
        'out': (rotation @ out_vector).tolist(),
        'along': (rotation @ along_vector).tolist(),
        'normal': frame[:3, 2].tolist(),
    }


def make_lips(board):
    lips = []
    for key in KEYS:
        edges = u_lip_edges(board, key) if key in U_KEYS else t_lip_edges(board, key)
        lips += [make_lip(board, key, *lip) for lip in edges]
    return lips


# ---------------------------------------------------------------- outline
def trim_parts(board, arm, lip_shapes):
    """Cut a slot between each part and the lips that it must not touch, and between the lower keys'
    necks and the arm. Returns what was cut off each part, by its index.
    """
    free_arm = arm.shape.difference(arm.tab.buffer(0.01)).difference(
        arm.islands['N'].buffer(0.01)
    )
    first_t_neck = len(board.parts) - len(T_NECKS)
    trims = {}
    for i, part in enumerate(board.parts):
        avoid = [lip for lip in lip_shapes if not lip.intersects(part)]
        if i >= first_t_neck:
            avoid.append(free_arm)
        if avoid:
            trimmed = part.difference(unary_union(avoid).buffer(SLOT_BUFFER))
            if trimmed.area < part.area - 1e-6:
                trims[i] = round(part.area - trimmed.area, 3)
                board.parts[i] = trimmed
    return trims


# ---------------------------------------------------------------- checks
def too_close(distance):
    return distance < SLOT - 1e-3


def check_islands(islands):
    for a, b in itertools.combinations(KEYS, 2):
        distance = islands[a].distance(islands[b])
        if too_close(distance):
            yield f'islands {a} {b} {distance:.2f} mm apart'


def check_lips(islands, lips):
    for lip in lips:
        for key in KEYS:
            distance = islands[key].distance(Polygon(lip['flat']))
            if key != lip['key'] and too_close(distance):
                yield f"{lip['key']}'s {lip['end']} lip is {distance:.2f} mm from island {key}"


def check_arm_bend(board, arm):
    kappa = arm.kappa(board.dihedral('U2', 'N'))
    if kappa > KAPPA_MAX:
        yield (
            f'the arm between the upper and the lower keys bends to a radius of {1 / kappa:.0f} mm,'
            f' but {1 / KAPPA_MAX:.0f} is the least: lower upper_thumb_height or upper_thumb_tilt,'
            ' or move thumb_curve closer to its default'
        )


def check_necks(joints):
    for joint in joints:
        if joint['kind'] == 'neck' and joint['kappa'] > NECK_KAPPA_MAX:
            yield (
                f"the board between {joint['A']} and {joint['B']} bends to a radius of"
                f" {1 / joint['kappa']:.0f} mm, but {1 / NECK_KAPPA_MAX:.0f} is the least:"
                ' move thumb_curve closer to its default'
            )


def check_arm(arm, zone):
    outside_zone = arm.shape.difference(zone)
    for key in ('U3', 'T2', 'T3'):
        distance = outside_zone.distance(arm.islands[key])
        if too_close(distance):
            yield f'arm within {distance:.2f} mm of island {key}'
    free = arm.shape.difference(zone.buffer(0.01)).difference(arm.islands['N'].buffer(0.01))
    distance = free.distance(arm.islands['U2'])
    if too_close(distance):
        yield f'arm within {distance:.2f} mm of island U2'


def check_zone(zone, u3_island, u3_extension):
    for name, shape in ((' of U3', u3_island), (' of the U3 extension', u3_extension)):
        distance = zone.distance(shape)
        if too_close(distance):
            yield f'zone within {distance:.2f}{name}'


# ---------------------------------------------------------------- the layout
def polygon_rings(shape):
    """The rings of a polygon or several, without slivers."""
    if shape.is_empty:
        pieces = []
    elif hasattr(shape, 'geoms'):
        pieces = shape.geoms
    else:
        pieces = [shape]
    return [rings(piece) for piece in pieces if piece.area > 1e-6]


def layout_document(side, board, zone, lips, outline_rings, trims, problems):
    g, signs = board.g, board.signs
    return {
        'side': side,
        'z_mid': Z_MID,
        'pcb_t': PCB_T,
        'g': g,
        'signs': {key: {'g' if key in U_KEYS else 'f': sign} for key, sign in signs.items()},
        'hinge_u_x': board.u_hinge_x,
        'keys': {
            key: {
                'pose': board.poses[key].tolist(),
                'M': board.frames[key].tolist(),
                'island': list(board.islands[key].exterior.coords),
                'parts': {name: list(at) for name, at in key_parts(key, signs[key]).items()},
            }
            for key in KEYS
        },
        'outline': outline_rings,
        'owner': [(owner, polygon_rings(shape)) for owner, shape in board.owners],
        'novia': [polygon_rings(shape) for shape in board.no_vias if not shape.is_empty],
        'joints': board.joints,
        'lips': lips,
        'zone': {
            'poly': list(zone.exterior.coords),
            'molex': [g * MOLEX_AT[0], MOLEX_AT[1]],
            'header': [g * HEADER_AT[0], HEADER_AT[1]],
            'molex_box': MOLEX_BOX,
            'header_box': HEADER_BOX,
        },
        'trims': trims,
        'problems': problems,
    }


def joint_report(joint):
    """One line about a joint. kappa: how tightly it bends, radians per mm."""
    kappa = joint['kappa']
    line = f"  {joint['kind']:5s} {joint['A']}-{joint['B']}: dihedral {joint['dihedral']:5.2f} deg"
    line += f", free length {joint['gap']:5.2f} mm"
    if 'h' in joint:
        line += f", step h {joint['h']:+.2f} mm"
    line += f', kappa {kappa:.4f} rad/mm, strain {100 * kappa * PCB_T / 2:.2f} %'
    if kappa > KAPPA_MAX:
        line += '  HIGH'
    return line


def print_report(side, board, outline, problems):
    bounds = np.round(outline.bounds, 1)
    print(
        f'== {side}: outline {bounds}, area {outline.area:.0f} mm2,'
        f' U2|U3 hinge x {board.u_hinge_x:+.2f}'
    )
    for joint in board.joints:
        print(joint_report(joint))
    for problem in problems:
        print('  PROBLEM', problem)


def build(side):
    board, arm = place_arm(side)
    route = arm.route

    for key in KEYS:
        board.add_part(arm.islands[key], owner=key)
    board.add_part(arm.tab, owner='N')
    zone = make_zone(board, route, arm)
    u3_extension = make_u3_extension(board)
    board.add_part(zone, owner='U2')
    board.add_part(u3_extension, owner='U3')
    add_u_neck(board)
    add_arm(board, arm, zone)
    for a, b in T_NECKS:
        add_t_neck(board, a, b)
    lips = make_lips(board)
    lip_shapes = [Polygon(lip['flat']) for lip in lips]
    board.owners += [(lip['key'], shape) for lip, shape in zip(lips, lip_shapes)]

    trims = trim_parts(board, arm, lip_shapes)
    outline, outline_rings = make_outline(unary_union(board.parts + lip_shapes))
    problems = [
        *check_islands(arm.islands),
        *check_lips(arm.islands, lips),
        *check_arm(arm, zone),
        *check_arm_bend(board, arm),
        *check_necks(board.joints),
        *check_zone(zone, arm.islands['U3'], u3_extension),
        *check_outline(outline),
    ]
    document = layout_document(side, board, zone, lips, outline_rings, trims, problems)
    with open(os.path.join(HERE, f'layout_{side}.json'), 'w') as f:
        json.dump(document, f, indent=1)
    print_report(side, board, outline, problems)
    return problems


if __name__ == '__main__':
    problems = [problem for side in sys.argv[1:] or ['L', 'R'] for problem in build(side)]
    if problems:
        sys.exit('the board layout has problems, listed above: it cannot be made')
