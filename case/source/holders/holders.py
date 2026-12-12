"""holders.py KEYFRAMES OUT_DIR: put a switch holder at every key of the layout.

Holders are the frames in the case that the switches clip into. holder.step is the one of a 1u key, with
the top of the plate at z = 0. For a longer key, a block is added at both ends.
-> OUT_DIR/holders_L.step, and OUT_DIR/holders_L.meta.json, from which the boards get the keys' places.

The keys are lifted so that the lowest part under any key board (a socket, a switch pin, a peg) stays
PART_ROOM above the bottom cover. The cover's thickness comes from the environment variable COVER_T.
"""

import json
import math
import os
import sys

import build123d as bd
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FLOOR_Z = -3.508201110582533  # the height in the layout that is z = 0 in the case, mm
HALF, HEIGHT = 9.0, 4.7  # of a 1u holder, mm
TURNED = ('T3', 'T2', 'N')  # the thumb keys that can be long: the holder's x is along the key
QUARTER_TURN = np.array([[0.0, 1, 0, 0], [-1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])

# The lowest parts under a key, in the axes of its holder (z = 0 is the top of the plate), mm.
# The Kailh CPG151101S11 socket's body: x, y and z ranges (1.85 mm high: 1.80 and its tolerance)
SOCKET_BOX = ((-6.35, 5.08), (0.635, 6.985), (-7.45, -5.6))
PIN_POINTS = ((-3.81, 2.54, -8.3), (2.54, 5.08, -8.3))  # the tips of the switch's two pins
PEG_POINTS = ((-5.08, 0.0, -8.3), (5.08, 0.0, -8.3))  # the tips of a 5-pin switch's pegs (as long as the pins)
PIN_R, PEG_R = 0.8, 0.85
PART_ROOM = 1.0  # least room between the cover's top and those parts


def part_points():
    """Points on the lowest parts under a key, in its holder's axes: the socket's corners, and points
    around each pin and peg. A right board has its sockets on the mirrored side, so both count.
    """
    corners = [[x, y, z] for x in SOCKET_BOX[0] for y in SOCKET_BOX[1] for z in SOCKET_BOX[2]]
    angles = np.linspace(0, 2 * np.pi, 16, endpoint=False)
    rings = [
        np.c_[x + r * np.cos(angles), y + r * np.sin(angles), np.full(16, z)]
        for points, r in ((PIN_POINTS, PIN_R), (PEG_POINTS, PEG_R))
        for x, y, z in points
    ]
    left = np.vstack([corners, *rings])
    return np.vstack([left, left * [-1, 1, 1]])


def lowest_part_z(frames):
    """The height of the lowest part under any key above the case's z = 0 before the lift: frames are
    the holders' frames in the layout (holder_frame).
    """
    points = np.c_[part_points(), np.ones(len(part_points()))]
    return min(float((points @ np.asarray(frame, float)[2]).min()) for frame in frames) - FLOOR_Z


def key_lift(frames, cover_t):
    """How much the keys go up so that the lowest part is PART_ROOM above the cover, in steps of 0.01 mm."""
    missing = max(0.0, cover_t + PART_ROOM - lowest_part_z(frames))
    return math.ceil(round(missing * 100, 6)) / 100


def holder_frame(key):
    frame = np.array(key['matrix'], float)
    return frame @ QUARTER_TURN if key['id'] in TURNED else frame


def location(frame, lift):
    x, y, z = frame[:3, 3]
    plane = bd.Plane((x, y, z - FLOOR_Z + lift), x_dir=tuple(frame[:3, 0]), z_dir=tuple(frame[:3, 2]))
    return bd.Location(plane)


def make_holder(size):
    """The holder of a key that is so many units long."""
    holder = bd.import_step(os.path.join(HERE, 'holder.step')).solids()[0]
    extra = HALF * (size - 1)
    if extra > 0:
        block = bd.Box(extra, 2 * HALF, HEIGHT)
        for x in (-HALF - extra / 2, HALF + extra / 2):
            holder = holder.fuse(bd.Pos(x, 0, -HEIGHT / 2) * block)
    return holder.solids()[0]


def main():
    layout, target = sys.argv[1:]
    with open(layout) as f:
        keys = json.load(f)['keys']
    frames = [holder_frame(key) for key in keys]
    cover_t = float(os.environ.get('COVER_T', '3.0'))
    lift = key_lift(frames, cover_t)
    print('keys lifted %.2f mm for a %g mm cover (lowest part %.3f mm)' % (lift, cover_t, lowest_part_z(frames)))
    sizes = {key['size'] for key in keys}
    shapes = {size: make_holder(float(size.rstrip('u'))) for size in sizes}
    holders = [shapes[key['size']].moved(location(M, lift)) for key, M in zip(keys, frames)]
    os.makedirs(target, exist_ok=True)
    bd.export_step(bd.Compound(children=holders), os.path.join(target, 'holders_L.step'))
    meta = {
        'floorZ': FLOOR_Z,
        'lift': lift,
        'cover_thickness': cover_t,
        'ids': [key['id'] for key in keys],
        'trsfs': [M.ravel().tolist() for M in frames],
    }
    with open(os.path.join(target, 'holders_L.meta.json'), 'w') as f:
        json.dump(meta, f)


if __name__ == '__main__':
    main()
