"""row5.py IN OUT: move the bottom keys of columns c2 and c3 in line with the rest of their column. Stops
if two keys of the well are then too close.

A column is an arc: turning each key by the same angle gives the next one. Here that turn is taken
from two models, with 4 and 5 rows, and applied to the column's r3 key.
"""

import itertools
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from envelopes import KeySolids, far_enough  # noqa: E402

BASE_NUDGE = [0, 0, 0.5, 2.2, 0]  # mm in x, by column: the 5-row model moved its bottom keys by this much, which is undone
OPTIONS = {  # by column: the options of odyssey.toml [layout] that move its keys
    0: ('curl_c0_c1', 'pinky_stagger', 'pinky_number_row_back'),
    1: ('curl_c0_c1', 'pinky_stagger', 'pinky_number_row_back'),
    2: ('curl_c2_c3',),
    3: ('curl_c2_c3',),
    4: ('curl_c4', 'roll_c4'),
    5: ('curl_c5', 'roll_c5', 'curl_c4', 'roll_c4'),
    6: ('curl_c5', 'roll_c5', 'c6_counter_roll'),
}


def arc_step(column, stock_frames, base_frames):
    nudge = np.eye(4)
    nudge[:3, 3] = base_frames[column][:3, 0] * BASE_NUDGE[column]
    return np.linalg.inv(nudge) @ base_frames[column] @ np.linalg.inv(stock_frames[column])


def check_conflicts(frames):
    """Stop if two keys of the well are too close. thumbs.py keeps its own keys clear."""
    solids = {key: KeySolids(frames[key]) for key in frames if key[0] == 'c'}
    pairs = []
    for a, b in itertools.combinations(sorted(solids), 2):
        near = np.linalg.norm(frames[a][:3, 3] - frames[b][:3, 3]) <= 40
        if near and not far_enough(solids[a], solids[b]):
            pairs.append((a, b))
    if pairs:
        options = [option for pair in pairs for key in pair for option in OPTIONS[int(key[1])]]
        sys.exit(
            'layout: %s would touch: bring %s closer to the default'
            % (
                ', '.join('%s and %s' % pair for pair in pairs),
                ' or '.join(dict.fromkeys(options)),
            )
        )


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
    check_conflicts({name: np.array(key['matrix']) for name, key in keys.items()})
    with open(target, 'w') as f:
        json.dump(layout, f, indent=1)


if __name__ == '__main__':
    main()
