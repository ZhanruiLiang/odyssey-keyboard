"""Work out how the board of a curved set of keys looks when it lies flat. For well/geom.py and
thumbs/geom.py.

A key's frame is a 4x4 matrix: the position and tilt of the piece of board under the key. Its x
points right, y to the back, z to the keycap.
"""

import json
import math
import os

import numpy as np

try:
    from shapely.geometry import MultiPolygon, Polygon
except ImportError:  # KiCad's python, which only needs Pose
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
CASE_DATA = os.path.join(HERE, '..', '..', 'case', 'generator', 'data')

# mm
PCB_T = 0.6
Z_MID = -5.0 - PCB_T / 2  # the PCB mid plane, below the plate's top
OVERLAP = 0.5  # how far joints and lips reach into what they join, for a clean union
# JLC mills slots with bits of 1.0 mm and up: 1.2 has a margin, and the inner corners get the radius
# the bit leaves anyway
SLOT = 1.2
CORNER_RADIUS = 0.5
SLOT_BUFFER = SLOT + 0.01  # plus the chord error of the round buffer
MAX_SLIVER_AREA = 4.0  # mm2: smaller holes between joints and islands are filled
# retention lips, held by ledges in the case: width, overhang past the edge, keep-out margin around it
LIP_W, LIP_OUT, LIP_KEEP = 4.0, 1.5, 0.5

PARALLEL = 1e-6  # planes are parallel if the sine of their angle is below this
S_BEND_EXCESS = 0.617  # a joint bent into an S is longer by this * step^2 / length
MIRROR_X = np.diag([-1.0, 1, 1, 1])


class Pose:
    """Position and angle of a key on the flat board. Calling it converts the key's x, y to the
    board's.
    """

    def __init__(self, angle=0.0, x=0.0, y=0.0):
        self.angle = angle
        self.offset = np.array([x, y], float)

    def __call__(self, points):
        points = np.atleast_2d(np.asarray(points, float))
        c, s = math.cos(self.angle), math.sin(self.angle)
        return points @ np.array([[c, s], [-s, c]]) + self.offset

    def inv(self, points):
        points = np.atleast_2d(np.asarray(points, float)) - self.offset
        c, s = math.cos(self.angle), math.sin(self.angle)
        return points @ np.array([[c, -s], [s, c]])

    def compose(self, angle, offset):
        """The pose of something that is at this angle and offset within this pose."""
        return Pose(self.angle + angle, *self([offset])[0])

    def place(self, polygon):
        return Polygon(self(np.array(polygon.exterior.coords)))

    def tolist(self):
        return [self.angle, float(self.offset[0]), float(self.offset[1])]


def read_holders():
    """The case's switch holders (left half): ids and trsfs (row by row) of the keys, floorZ, ..."""
    with open(os.path.join(CASE_DATA, 'holders_L.meta.json')) as f:
        return json.load(f)


def pcb_frame(key_frame, side):
    """The frame of the board under a key, from that of the left key. The right half is mirrored in
    x.
    """
    if side == 'R':
        key_frame = MIRROR_X @ key_frame @ MIRROR_X
    down = np.eye(4)
    down[2, 3] = Z_MID
    return key_frame @ down


def position_in(frame, other):
    """Where the origin of the other frame is, seen from this one."""
    return (np.linalg.inv(frame) @ other[:, 3])[:3]


def dihedral(a, b):
    """Angle between two pieces of board, in degrees."""
    return math.degrees(math.acos(np.clip(a[:3, 2] @ b[:3, 2], -1, 1)))


def rotation_about(axis, angle, point):
    """A rotation about the line through a point, as a 4x4 matrix."""
    x, y, z = axis
    cross = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    turn = np.eye(3) + math.sin(angle) * cross + (1 - math.cos(angle)) * cross @ cross
    result = np.eye(4)
    result[:3, :3] = turn
    result[:3, 3] = point - turn @ point
    return result


def hinge_axis(a, b):
    """Direction of the line where two pieces' planes meet, and the sine of the angle between them.
    Parallel planes don't meet: then the line across the middle between the pieces counts.
    """
    axis = np.cross(b[:3, 2], a[:3, 2])
    sine = np.linalg.norm(axis)
    if sine < PARALLEL:
        axis = np.cross(a[:3, 2], b[:3, 3] - a[:3, 3])
    return axis / np.linalg.norm(axis), sine


def hinge_point(a, b):
    """The point on that line that is closest to both."""
    axis, sine = hinge_axis(a, b)
    normal_a, normal_b = a[:3, 2], b[:3, 2]
    origin_a, origin_b = a[:3, 3], b[:3, 3]
    middle = (origin_a + origin_b) / 2
    if sine < PARALLEL:
        point = middle
    else:
        planes = np.array([normal_a, normal_b, axis])
        point = np.linalg.solve(planes, [normal_a @ origin_a, normal_b @ origin_b, axis @ middle])
    return point


def unfold(a, b, pivot=None):
    """Unfold piece b, so that it is parallel to piece a. Returns its frame, seen from a.

    Without a pivot, it turns about the line where the two planes meet, and ends up level with a.
    With a pivot, it turns about that point, and may end up higher or lower than a. The joint
    between them must then bend into an S.
    """
    axis, sine = hinge_axis(a, b)
    if sine < PARALLEL:
        turn = np.eye(4)
    else:
        if pivot is None:
            pivot = hinge_point(a, b)
        turn = rotation_about(axis, math.atan2(sine, a[:3, 2] @ b[:3, 2]), pivot)
    return np.linalg.inv(a) @ turn @ b


def flat_angle(frame):
    """How far an unfolded frame is turned on the flat board."""
    return math.atan2(frame[1, 0], frame[0, 0])


def make_outline(shape):
    """The outline of a board from the union of its parts, and its rings.

    Inner corners get the mill's radius. The outer ones keep their exact vertices, thanks to the union.
    """
    outline = shape.buffer(0.0)
    closed = outline.buffer(CORNER_RADIUS, quad_segs=16).buffer(-CORNER_RADIUS, quad_segs=16)
    outline = outline.union(closed).buffer(0.0)
    if isinstance(outline, MultiPolygon):
        outline_rings = [list(piece.exterior.coords) for piece in outline.geoms]
    else:
        holes = [ring for ring in outline.interiors if Polygon(ring).area > MAX_SLIVER_AREA]
        outline = Polygon(outline.exterior, holes)
        outline_rings = rings(outline)
    return outline, outline_rings


def check_outline(outline):
    if isinstance(outline, MultiPolygon):
        yield f'outline has {len(outline.geoms)} pieces'


def rings(polygon):
    return [list(polygon.exterior.coords)] + [list(ring.coords) for ring in polygon.interiors]


def float_points(points):
    """The points of a ring as plain lists, for JSON, without the last one, which repeats the first.
    """
    return [list(map(float, point)) for point in points][:-1]
