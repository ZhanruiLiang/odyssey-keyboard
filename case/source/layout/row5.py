"""row5.py IN OUT: move the bottom keys of columns c2 and c3 in line with the rest of their column.

A column is an arc: turning each key by the same angle gives the next one. Here that turn is taken
from two models, with 4 and 5 rows, and applied to the column's r3 key.
"""

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
BASE_NUDGE = [0, 0, 0.5, 2.2, 0]  # mm in x, by column: the 5-row model moved its bottom keys by this much, which is undone


def arc_step(column, stock_frames, base_frames):
    nudge = np.eye(4)
    nudge[:3, 3] = base_frames[column][:3, 0] * BASE_NUDGE[column]
    return np.linalg.inv(nudge) @ base_frames[column] @ np.linalg.inv(stock_frames[column])


def main():
    source, target = sys.argv[1], sys.argv[2]
    frames = np.load(os.path.join(HERE, 'arc_steps.npz'))
    stock_frames, base_frames = frames['OLD'], frames['NEW']
    with open(source) as f:
        layout = json.load(f)
    keys = {key['id']: key for key in layout['keys']}
    for column in (2, 3):
        key = keys['c%dr4' % column]
        r3 = np.array(keys['c%dr3' % column]['matrix'])
        frame = arc_step(column, stock_frames, base_frames) @ r3
        key['matrix'] = frame.round(9).tolist()
    with open(target, 'w') as f:
        json.dump(layout, f, indent=1)


if __name__ == '__main__':
    main()
