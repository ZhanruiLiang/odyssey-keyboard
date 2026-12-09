"""holders.py KEYFRAMES OUT_DIR: put a switch holder at every key of the layout.

Holders are the frames in the case that the switches clip into. holder.step is the one of a 1u key, with
the top of the plate at z = 0. For a longer key, a block is added at both ends.
-> OUT_DIR/holders_L.step, and OUT_DIR/holders_L.meta.json, from which the boards get the keys' places.
"""

import json
import os
import sys

import build123d as bd
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FLOOR_Z = -3.508201110582533  # the height in the layout that is z = 0 in the case, mm
HALF, HEIGHT = 9.0, 4.7  # of a 1u holder, mm
TURNED = ('T3', 'T2', 'N')  # the thumb keys that can be long: the holder's x is along the key
QUARTER_TURN = np.array([[0.0, 1, 0, 0], [-1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])


def holder_frame(key):
    frame = np.array(key['matrix'], float)
    return frame @ QUARTER_TURN if key['id'] in TURNED else frame


def location(frame):
    x, y, z = frame[:3, 3]
    plane = bd.Plane((x, y, z - FLOOR_Z), x_dir=tuple(frame[:3, 0]), z_dir=tuple(frame[:3, 2]))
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
    sizes = {key['size'] for key in keys}
    shapes = {size: make_holder(float(size.rstrip('u'))) for size in sizes}
    holders = [shapes[key['size']].moved(location(M)) for key, M in zip(keys, frames)]
    os.makedirs(target, exist_ok=True)
    bd.export_step(bd.Compound(children=holders), os.path.join(target, 'holders_L.step'))
    meta = {
        'floorZ': FLOOR_Z,
        'ids': [key['id'] for key in keys],
        'trsfs': [M.ravel().tolist() for M in frames],
    }
    with open(os.path.join(target, 'holders_L.meta.json'), 'w') as f:
        json.dump(meta, f)


if __name__ == '__main__':
    main()
