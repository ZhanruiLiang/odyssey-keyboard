"""shape.py OUT.json: shape the columns of the measured base layout (base_keyframes.json).

In order: the pinky columns c0 and c1 slide toward the user; the top rows of some columns curl up;
c4 and c5 roll into the well; the inner column c6 rolls along, is set to c5's plane, and moves
away from c5 if it came too close; and the pinky number-row keys c0r0 and c1r0 may move straight back.
Stops if they would go past c2r0.

Environment, in degrees (odyssey.toml [layout] sets them):
  CURL_C0C1, CURL_C2C3, CURL_C4, CURL_C5    curl: half of it at each gap between the rows 2, 1 and 0
  ROLL_C4, ROLL_C5               roll
  C6_COUNTER                     how much of c5's roll c6 takes back
and in mm:
  PINKY_STAGGER                  how much further the pinky columns slide
  PINKY_NUMBER_ROW_BACK          how far c0r0 and c1r0 move straight back (level, along their column), at most
                                 until one is level with c2r0
"""

import json
import math
import os
import sys

import numpy as np
from scipy.spatial.transform import Rotation

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import envelopes  # noqa: E402


def setting(name, default):
    return float(os.environ.get(name) or default)


CURL = {  # by column
    0: setting('CURL_C0C1', 10.0),
    1: setting('CURL_C0C1', 10.0),
    2: setting('CURL_C2C3', 0.0),
    3: setting('CURL_C2C3', 0.0),
    4: setting('CURL_C4', 5.0),
    5: setting('CURL_C5', 10.0),
    6: setting('CURL_C5', 10.0),
}
ROLL = {4: setting('ROLL_C4', 5.0), 5: setting('ROLL_C5', 10.0)}
C6_COUNTER = setting('C6_COUNTER', 10.0)
# The pinky slides until the top rim of c1r1 is this far above the bottom rim of c2r1, mm
PINKY_RIM_OFFSET = 1.5 - setting('PINKY_STAGGER', 0.0)
NUMBER_ROW_BACK = setting('PINKY_NUMBER_ROW_BACK', 0.0)  # mm c0r0 and c1r0 move straight back
# c6 moves along c5's normal, but with this share of its y: all of it closes c6's rows, none of it
# brings c6r0 too close to c5r0
C6_LIFT_Y_SHARE = 0.5
C6_MOVE_STEP, C6_MAX_MOVE = 0.05, 4.0  # mm

ROWS = range(5)
C6_ROWS = range(3)
CAP_Z, CAP_HALF = envelopes.CAP_REST_Z, envelopes.HALF_1U  # the lower edges of the caps are closest to each other
RIM_Y = 7.0  # mm from the middle of a key to the edge of its switch hole
NEGLIGIBLE = 1e-9


# ---------------------------------------------------------------- geometry: frames are 4 x 4, by key name
def name(column, row):
    return 'c%dr%d' % (column, row)


def point_of(frame, x, y, z):
    return (frame @ [x, y, z, 1])[:3]


def rotation_about(point, direction, degrees):
    """A rotation about a line through a point."""
    unit = np.asarray(direction) / np.linalg.norm(direction)
    R = Rotation.from_rotvec(unit * math.radians(degrees)).as_matrix()
    M = np.eye(4)
    M[:3, :3] = R
    M[:3, 3] = point - R @ point
    return M


def arc_axis(frames, column):
    """The line about which turning a column's r2 key gives its r1 key: a point and a direction."""
    upper, lower = frames[name(column, 1)], frames[name(column, 2)]
    # the move from r2 to r1, in r2's axes: a turn about some line. That line's points are the ones
    # the move leaves in place, p = R p + t; lstsq solves that for the one nearest to r2
    step = np.linalg.inv(lower) @ upper
    turn = Rotation.from_matrix(step[:3, :3]).as_rotvec()
    axis = turn / np.linalg.norm(turn)
    point = np.linalg.lstsq(np.eye(3) - step[:3, :3], step[:3, 3], rcond=None)[0]
    point -= axis * (axis @ point)
    return point_of(lower, *point), lower[:3, :3] @ axis


def row_hinge(frames, column, lower, upper):
    """The point midway between the caps of two keys in a column."""
    a = point_of(frames[name(column, lower)], 0, CAP_HALF, CAP_Z)
    b = point_of(frames[name(column, upper)], 0, -CAP_HALF, CAP_Z)
    return (a + b) / 2


def column_hinge(frames, outer, inner):
    """The point midway between the caps of two neighbours in a row."""
    a = point_of(frames[outer], CAP_HALF, 0, CAP_Z)
    b = point_of(frames[inner], -CAP_HALF, 0, CAP_Z)
    return (a + b) / 2


def height_over_c5(frames, row):
    """How much higher the middle of c6's plate is than c5's plane."""
    return (np.linalg.inv(frames[name(5, row)]) @ frames[name(6, row)][:, 3])[2]


def pinky_rim_offset(frames):
    """How far c1r1's top rim is above c2r1's bottom rim, in the frame of c2r1."""
    rim = frames['c1r1'] @ [0, RIM_Y, 0, 1]
    return (np.linalg.inv(frames['c2r1']) @ rim)[1] + RIM_Y


# ---------------------------------------------------------------- shaping
# Each step changes `frames`.
def slide_pinky(frames, shift):
    """Slide c0 and c1 along c1's arc by a length."""
    point, direction = arc_axis(frames, 1)
    radius = np.linalg.norm(np.cross(frames['c1r1'][:3, 3] - point, direction))
    turn = rotation_about(point, direction, -math.degrees(shift / radius))
    for column in (0, 1):
        for row in ROWS:
            frames[name(column, row)] = turn @ frames[name(column, row)]


def curl_top_rows(frames):
    for column, degrees in CURL.items():
        if abs(degrees) >= NEGLIGIBLE:
            for lower, upper, rows in ((2, 1, (1, 0)), (1, 0, (0,))):
                pivot = row_hinge(frames, column, lower, upper)
                turn = rotation_about(pivot, frames[name(column, lower)][:3, 0], degrees / 2)
                for row in rows:
                    frames[name(column, row)] = turn @ frames[name(column, row)]


def roll_columns(frames):
    """Roll c4 and c5 into the well, each key about its own edge. One line for the whole column
    would push some keys into c3, as a column is curved.
    """
    rolled = 0.0
    for column in (4, 5):
        degrees = ROLL[column] - rolled
        rolled = ROLL[column]
        for row in ROWS:
            key = name(column, row)
            if abs(degrees) >= NEGLIGIBLE and key in frames:
                pivot = column_hinge(frames, name(column - 1, row), key)
                turn = rotation_about(pivot, frames[key][:3, 1], -degrees)
                for moved in (name(c, row) for c in range(column, 6)):
                    if moved in frames:
                        frames[moved] = turn @ frames[moved]


def roll_c6(frames, row, degrees):
    """Roll a key of c6 about its edge toward c5."""
    key = name(6, row)
    pivot = column_hinge(frames, name(5, row), key)
    frames[key] = rotation_about(pivot, frames[key][:3, 1], degrees) @ frames[key]


def lift_c6(frames, row):
    """Put the centre of a key of c6 in c5's plane."""
    key = name(6, row)
    c5_normal = frames[name(5, row)][:3, 2]
    direction = c5_normal * [1, C6_LIFT_Y_SHARE, 1]
    direction /= np.linalg.norm(direction)
    frames[key] = frames[key].copy()
    frames[key][:3, 3] -= height_over_c5(frames, row) / (direction @ c5_normal) * direction


def clear_c6(frames):
    """Move c6 sideways, away from c5, until its keys are far enough from c5's."""

    def moved(distance):
        result = {row: frames[name(6, row)].copy() for row in C6_ROWS}
        for row in C6_ROWS:
            result[row][:3, 3] += distance * frames[name(5, row)][:3, 0]
        return result

    c5 = [envelopes.KeySolids(frames[name(5, row)]) for row in ROWS if name(5, row) in frames]

    def clear(distance):
        c6 = [envelopes.KeySolids(frame) for frame in moved(distance).values()]
        return all(envelopes.far_enough(a, b) for a in c5 for b in c6)

    distance = 0.0
    while not clear(distance) and distance < C6_MAX_MOVE:
        distance += C6_MOVE_STEP
    for row, frame in moved(distance).items():
        frames[name(6, row)] = frame


def shaped(base, pinky_shift):
    """The shaped frames."""
    frames = {key: frame.copy() for key, frame in base.items()}
    slide_pinky(frames, pinky_shift)
    curl_top_rows(frames)
    roll_columns(frames)
    for row in C6_ROWS:
        roll_c6(frames, row, -ROLL[5])
        if abs(C6_COUNTER) > NEGLIGIBLE:
            roll_c6(frames, row, C6_COUNTER)
        lift_c6(frames, row)
    return frames


def solve_pinky_shift(base):
    low, high = -10.0, 25.0
    for _ in range(40):
        middle = (low + high) / 2
        if pinky_rim_offset(shaped(base, middle)) > PINKY_RIM_OFFSET:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def back_direction(frames):
    """Straight back along the pinky columns: level, square to the x of c0r0 and c1r0 seen from above. Both keys
    move the same way, so they stay as far apart as they were.
    """
    across = frames['c0r0'][:2, 0] + frames['c1r0'][:2, 0]
    direction = np.array([-across[1], across[0], 0.0])
    return direction / np.linalg.norm(direction)


def number_row_back_limit(frames):
    """How far c0r0 and c1r0 can move back before one of them is level with c2r0."""
    target = frames['c2r0'][:3, 3]
    return min((target - frames[name(column, 0)][:3, 3]) @ back_direction(frames) for column in (0, 1))


def move_number_row_back(frames, distance):
    """Move c0r0 and c1r0 back, keeping their tilt and height. Stops if one would go past c2r0."""
    limit = number_row_back_limit(frames)
    if distance > limit:
        sys.exit(
            'layout: pinky_number_row_back is %g, but must be at most %.2f with pinky_stagger %g, curl_c0_c1 %g and'
            ' curl_c2_c3 %g: c0r0 or c1r0 would go past c2r0'
            % (distance, math.floor(limit * 100) / 100, setting('PINKY_STAGGER', 0.0), CURL[0], CURL[2])
        )
    move = distance * back_direction(frames)
    for column in (0, 1):
        key = name(column, 0)
        frames[key] = frames[key].copy()
        frames[key][:3, 3] += move


# ---------------------------------------------------------------- main
def main():
    target = sys.argv[1]
    with open(os.path.join(HERE, 'base_keyframes.json')) as f:
        layout = json.load(f)
    base = {key['id']: np.array(key['matrix']) for key in layout['keys']}
    frames = shaped(base, solve_pinky_shift(base))
    clear_c6(frames)
    if NUMBER_ROW_BACK > NEGLIGIBLE:
        move_number_row_back(frames, NUMBER_ROW_BACK)
    moved = [key for key in frames if np.abs(frames[key] - base[key]).max() > 1e-7]

    for key in layout['keys']:
        if key['id'] in moved:
            key['matrix'] = frames[key['id']].round(9).tolist()
        # notes on how the base layout was measured: not true of the shaped one
        key.pop('matrix_raw', None)
        key.pop('source', None)
    with open(target, 'w') as f:
        json.dump(layout, f, indent=1)


if __name__ == '__main__':
    main()
