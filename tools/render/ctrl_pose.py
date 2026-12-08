"""Where the controller board is in the case, for render.py and case/scripts/place_pcb.py."""

import math
import os

import numpy as np

STL_TRIANGLE = np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')])
BOARD_T = 1.6
# the middle of the board in its model
BOARD_X, BOARD_Y = 122.5, -93.0


def read_stl(path):
    """The triangles in a binary STL file, as corners of shape (n, 3, 3)."""
    with open(path, 'rb') as f:
        raw = f.read()
    n = int(np.frombuffer(raw, np.uint32, 1, 80)[0])
    return np.frombuffer(raw, STL_TRIANGLE, n, 84)['v'].astype(np.float64)


def convex_hull(points):
    """The convex hull of some points (x, y), counter-clockwise."""
    points = sorted(set(map(tuple, np.round(points, 6))))

    def turns_left(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) > 0

    def half(ordered):
        chain = []
        for point in ordered:
            while len(chain) > 1 and not turns_left(chain[-2], chain[-1], point):
                chain.pop()
            chain.append(point)
        return chain[:-1]

    return np.array(half(points) + half(points[::-1]))


def smallest_rectangle(hull):
    """The smallest rectangle around a hull: centre, direction of its long side, length and width.
    """
    best_area, best = None, None
    for start, end in zip(hull, np.roll(hull, -1, axis=0)):
        edge = end - start
        length = np.linalg.norm(edge)
        if length >= 1e-6:
            e = edge / length
            f = np.array([-e[1], e[0]])
            a, b = hull @ e, hull @ f
            size_a, size_b = a.max() - a.min(), b.max() - b.min()
            if best_area is None or size_a * size_b < best_area:
                best_area = size_a * size_b
                centre = e * (a.max() + a.min()) / 2 + f * (b.max() + b.min()) / 2
                best = centre, e if size_a > size_b else f, max(size_a, size_b), min(size_a, size_b)
    return best


def board_bottom(z):
    """Height of the board's underside: there are many points there, and one board's thickness
    above.
    """
    levels, counts = np.unique(z.round(3), return_counts=True)
    count = dict(zip(levels, counts))

    def top(level):
        return round(level + BOARD_T, 3)

    bottoms = [level for level in levels if top(level) in count]
    return max(bottoms, key=lambda level: count[level] + count[top(level)])


def ctrl_pose(mock):
    """The 4 x 4 matrix (mm) that moves the board's model, as Blender reads it, into the case.

    It comes from mocks/controller_L.stl, the case generator's simplified model of the board in its
    place.
    """
    vertices = read_stl(mock).reshape(-1, 3)
    centre, along, length, width = smallest_rectangle(convex_hull(vertices[:, :2]))
    if along[1] <= 0:  # make it point to the back
        along = -along
    across = np.array([along[1], -along[0]])
    bottom = board_bottom(vertices[:, 2])
    top = bottom + BOARD_T
    # the pose's columns: where the GLB's x, y and z axes point in the case (z down: the board's
    # parts are on its back), and where its origin goes
    pose = np.eye(4)
    pose[:2, 0], pose[:2, 1] = -across, along
    pose[2, 2] = -1.0
    pose[:2, 3] = centre - BOARD_Y * along + BOARD_X * across
    pose[2, 3] = top
    print(
        'controller pose from %s: centre (%.2f, %.2f), axis (%.4f, %.4f) (yaw %.2f deg), board %.2f..%.2f,'
        ' plan %.2f x %.2f'
        % (
            os.path.basename(mock),
            *centre,
            *along,
            math.degrees(math.atan2(-along[0], along[1])),
            bottom,
            top,
            length,
            width,
        )
    )
    return pose
