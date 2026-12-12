"""thumbs.py IN.json OUT.json: place the thumb keys of the layout.

T3, T2 and N, 1.25u keys or THUMB_SIZE (environment), are side by side and parallel; U2 and U3 are 1u keys behind T2 and N.

1. Solve: place them as close as the clearances allow, plus THUMB_DISTANCE (environment) to c4r4. T3 is on c4r4's inner plate edge, T2 and N are
   each HOLDER_GAP from the one before, U2 and U3 are lifted and lean behind T2 and N.
2. Level: turn T3, T2 and N about the back edges of their holders until they are level; then put U3
   straight behind N again: turned to its yaw and moved level onto its long axis, keeping its height,
   tilt and distance.
"""

import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from envelopes import HALF_1U, UNIT, KeySolids, clearances, gap  # noqa: E402


# what odyssey.toml sets
def setting(name, default):
    return float(os.environ.get(name) or default)


ROLL_STEP = setting('THUMB_CURVE', 5.0)  # degrees that each next key of the row rolls down
HOLDER_GAP = setting('THUMB_SPACING', 1.0)  # between the long sides of the holders, mm
SOLVED_PITCH = 10.0  # degrees that the row's fronts are up while the keys are placed
U_LEAN = SOLVED_PITCH + setting('UPPER_THUMB_TILT', 4.0)  # degrees that the U keys lean ...
EXTRA_DISTANCE = setting('THUMB_DISTANCE', 0.0)  # of T3 from c4r4, mm
MIN_WALL = 1.0  # least wall between a U key and the others, mm
# Least gap between the case's openings around two keys' caps, where a fin of material stays between
# them, mm: the case would bridge a smaller gap, with slivers.
MIN_FIN = 3.0
MIN_CAP_GAP, MIN_SOCKET_GAP = 0.5, 0.3
MIN_BEHIND = 21.0  # of a U key behind the key in front of it, mm: less would be too little for their board
ROW_SIZE = setting('THUMB_SIZE', 1.25)  # units
HALF_EXTRA = (ROW_SIZE - 1) * UNIT / 2  # how much longer than a 1u key they are, at each end
HALF_ROW = HALF_1U + HALF_EXTRA
LEVEL_DROP = 2.0 * HALF_ROW / 11.38125  # mm that levelling lowers the middles of T3, T2 and N: 2 mm for 1.25u
# How much higher the U keys are than the keys in front of them, mm, before levelling
U_LIFT = setting('UPPER_THUMB_HEIGHT', 3.0) - LEVEL_DROP
RIM_Y = 6.95  # mm from the middle of a key to the edge of its switch hole

NO_PLACE = (
    'The thumb keys find no place beside the key well: set the thumb options and curls and rolls in [layout] nearer to'
    ' their defaults.'
)

U_TOO_CLOSE = (
    'The upper thumb key %s is too close to the key well: raise layout.upper_thumb_height or upper_thumb_tilt, or set a'
    ' larger thumb_distance or a smaller roll_c5.'
)

ROW = ('T3', 'T2', 'N')
THUMBS = (*ROW, 'U2', 'U3')


# ---------------------------------------------------------------- frames: 4 x 4
def shift(x, y, z):
    M = np.eye(4)
    M[:3, 3] = (x, y, z)
    return M


def turn_x(degrees):
    a = math.radians(degrees)
    M = np.eye(4)
    M[1:3, 1:3] = [[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]
    return M


def turn_y(degrees):
    a = math.radians(degrees)
    M = np.eye(4)
    M[0, 0] = M[2, 2] = math.cos(a)
    M[0, 2], M[2, 0] = math.sin(a), -math.sin(a)
    return M


def front_pitch(frame):
    """Degrees that a key's front is raised."""
    return math.degrees(math.asin(-frame[2, 1]))


def drop(frame):
    """Lower a longer key until the highest corner of its cap is where a 1u key's would be."""
    return frame @ shift(0, 0, -HALF_EXTRA * abs(frame[2, 1]) / frame[2, 2])


# ---------------------------------------------------------------- searches
def bisect(f, low, high, rounds=24):
    """The smallest x with f(x) >= 0, for a rising f."""
    if f(high) < 0:
        sys.exit(NO_PLACE)
    for _ in range(rounds):
        middle = (low + high) / 2
        if f(middle) >= 0:
            high = middle
        else:
            low = middle
    return high


def bisect_to(f, target, low, high, rounds):
    """The x with f(x) = target, for an f that only rises or only falls."""
    if f(high) < f(low):
        x = bisect(lambda x: target - f(x), low, high, rounds)
    else:
        x = bisect(lambda x: f(x) - target, low, high, rounds)
    return x


def first_feasible(f, low, high, step=0.25):
    """The smallest x, in steps from low, with f(x) >= 0."""
    feasible = [x for x in np.arange(low, high + 1e-9, step) if f(x) >= 0]
    if not feasible:
        sys.exit(NO_PLACE)
    elif feasible[0] > low:
        x = bisect(f, max(low, feasible[0] - step), feasible[0], 14)
    else:
        x = low
    return x


# ---------------------------------------------------------------- clearances
with open(sys.argv[1]) as layout_file:
    layout = json.load(layout_file)
well_frames = {k['id']: np.array(k['matrix']) for k in layout['keys'] if k['group'] != 'thumb'}
well_solids = {key: KeySolids(frame) for key, frame in well_frames.items()}
C4R4 = well_frames['c4r4']


def thumb_solids(frames):
    return {
        key: KeySolids(frames[key], HALF_ROW if key in ROW else HALF_1U) for key in THUMBS
    }


def slack(gaps):
    """How much larger the gaps between two keys are than they must be; below 0 they are too small.

    The solvers move a key until its slack is just 0: as close as allowed.
    """
    cap, socket = gaps
    return min(cap - MIN_CAP_GAP, socket - MIN_SOCKET_GAP)


def well_slack(key):
    """The same, of a key to all keys of the well near it."""
    near = [
        well_key
        for well_key in well_solids.values()
        if np.linalg.norm(well_key.frame[:3, 3] - key.frame[:3, 3]) <= 70
    ]
    return min(slack(clearances(key, well_key)) for well_key in near)


def wall_between(a, b):
    """How much material is left between two keys."""
    return min(
        gap(a.column, b.column), gap(a.column, b.opening(30.0)), gap(a.opening(30.0), b.column)
    )


def fin_between(a, b):
    """The gap between the holes in the case for two caps."""
    return gap(a.opening(12.0), b.opening(12.0), 10.0)


def holder_gap(a, b):
    return gap(a.holder, b.holder)


# ---------------------------------------------------------------- the cluster
# The turn of T3 about c4r4's inner edge that makes the row level from side to side
EDGE_TURN = bisect_to(lambda degrees: (C4R4 @ turn_y(degrees))[2, 0], 0.0, -60, 60, 40)


def t3_frame(stagger, distance, pitch_turn):
    """T3 at a distance from c4r4's inner edge, moved `stagger` toward the user. Not lowered yet."""
    at_edge = C4R4 @ shift(9.0, -stagger, 0) @ turn_y(EDGE_TURN) @ shift(distance + 9.0, 0, 0)
    return at_edge @ shift(0, -HALF_ROW, 0) @ turn_x(pitch_turn) @ shift(0, HALF_ROW, 0)


PITCH_TURN = bisect_to(
    lambda degrees: front_pitch(t3_frame(0.0, 0.0, degrees)), SOLVED_PITCH, -60.0, 60.0, 40
)


def staggered_t3(distance):
    """T3, before its drop, staggered so that its back rim is level with c4r4's centre."""

    def behind_rim(stagger):
        return -rim_offset(drop(t3_frame(stagger, distance, PITCH_TURN)))

    stagger = bisect(behind_rim, -15, 40, 30)
    return t3_frame(stagger, distance, PITCH_TURN)


def rim_offset(t3):
    """How far the back edge of T3's switch hole is behind the middle of c4r4."""
    along = C4R4[:2, 1] / np.linalg.norm(C4R4[:2, 1])
    return float(((t3 @ [0, RIM_Y, 0, 1])[:2] - C4R4[:2, 3]) @ along)


def row_frames(t3, pitch):
    """T3, T2 and N, lowered. pitch: the distance between them."""
    step = shift(pitch / 2, 0, 0) @ turn_y(ROLL_STEP) @ shift(pitch / 2, 0, 0)
    t2 = t3 @ step
    return {'T3': drop(t3), 'T2': drop(t2), 'N': drop(t2 @ step)}


def u_frame(lower, behind, aside=0.0):
    """A U key behind its lower key, and U_LIFT higher."""
    up = (U_LIFT - behind * lower[2, 1] - aside * lower[2, 0]) / lower[2, 2]
    return lower @ shift(aside, behind, up) @ turn_x(U_LEAN)


def u_frames(row, u2_behind, u3_behind, u3_aside=0.0):
    return {
        'U2': u_frame(row['T2'], u2_behind),
        'U3': u_frame(row['N'], u3_behind, u3_aside),
    }


# ---------------------------------------------------------------- solve
def solve_t3(c4r4):
    """The smallest distance from T3 to c4r4."""

    def feasible(distance):
        t3 = KeySolids(drop(staggered_t3(distance)), HALF_ROW)
        return min(well_slack(t3), fin_between(t3, c4r4) - MIN_FIN)

    return bisect(feasible, -4.0, 20.0, 20)


def solve_row_pitch(t3):
    """The least distance between the centres of T3, T2 and N."""

    def row_solids(pitch):
        frames = row_frames(t3, pitch)
        return [KeySolids(frames[key], HALF_ROW) for key in ROW]

    def gap_slack(pitch):
        a, b, c = row_solids(pitch)
        return min(holder_gap(a, b) - HOLDER_GAP, holder_gap(b, c) - HOLDER_GAP)

    def clearance_slack(pitch):
        a, b, c = row_solids(pitch)
        between = min(slack(clearances(a, b)), slack(clearances(b, c)))
        return min(between, well_slack(b), well_slack(c))

    pitch = bisect(gap_slack, 15.0, 30.0, 22)
    if clearance_slack(pitch) < 0:
        pitch = bisect(lambda p: min(gap_slack(p), clearance_slack(p)), pitch, 34.0, 18)
    return pitch


def solve_u_keys(row):
    """How far U2 and U3 are behind the lower keys, and U3 to the side."""

    def u_slack(key, others, *places):
        """How much room a U key has to these keys; also all the solids."""
        solids = thumb_solids({**row, **u_frames(row, *places)})
        u = solids[key]
        values = [slack(clearances(u, solids[other])) for other in others]
        values += [wall_between(u, solids[t]) - MIN_WALL for t in ROW]
        return min(values), solids

    def u2_slack(behind):
        return u_slack('U2', ROW, behind, 60.0)[0]

    def u3_slack(behind):
        return u_slack('U3', [*ROW, 'U2'], u2_behind, behind)[0]

    def u3_fin_slack(aside):
        value, solids = u_slack('U3', [*ROW, 'U2'], u2_behind, u3_behind, aside)
        return min(value, fin_between(solids['U2'], solids['U3']) - MIN_FIN)

    # The keys of the well are beside a U key, not in front of it: moving it back does not take it
    # away from them, it only slides it along them. So it stays where its own row puts it, and stops
    # the build if a well key is too close there.
    u2_behind = first_feasible(u2_slack, MIN_BEHIND, 40.0)
    u3_behind = first_feasible(u3_slack, MIN_BEHIND, 40.0)
    u3_aside = first_feasible(u3_fin_slack, 0.0, 8.0)
    solids = u_slack('U3', [], u2_behind, u3_behind, u3_aside)[1]
    for key in ('U2', 'U3'):
        if well_slack(solids[key]) < 0:
            sys.exit(U_TOO_CLOSE % key)
    return u2_behind, u3_behind, u3_aside


def solve():
    t3 = staggered_t3(solve_t3(KeySolids(C4R4)) + EXTRA_DISTANCE)
    row = row_frames(t3, solve_row_pitch(t3))
    frames = {**row, **u_frames(row, *solve_u_keys(row))}
    return {key: frame.round(9) for key, frame in frames.items()}


# ---------------------------------------------------------------- level
def levelling_rotation(long_axis):
    """The rotation that makes a long axis level, about a level line across it."""
    level = np.r_[long_axis[:2] / np.linalg.norm(long_axis[:2]), 0.0]
    axis = np.cross(long_axis, level)
    sin, cos = np.linalg.norm(axis), float(long_axis @ level)
    # Rodrigues' formula: the matrix of a turn about an axis
    x, y, z = axis / sin
    K = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    M = np.eye(4)
    M[:3, :3] = np.eye(3) + sin * K + (1 - cos) * K @ K
    return M


def yaw_of(frame):
    return math.atan2(frame[1, 0], frame[0, 0])


def aligned_behind(frame, lower):
    """A U key put straight behind its lower key."""
    turned = yaw_of(lower) - yaw_of(frame)
    cos, sin = math.cos(turned), math.sin(turned)
    turn = np.eye(3)
    turn[:2, :2] = [[cos, -sin], [sin, cos]]
    result = frame.copy()
    result[:3, :3] = turn @ frame[:3, :3]
    # move it level, until it is in line with the lower key
    to_lower = np.linalg.inv(lower)
    behind = float((to_lower @ frame[:, 3])[1])
    to_lower_xy = to_lower[:2, :3]
    now = to_lower_xy @ (frame[:3, 3] - lower[:3, 3])
    result[:2, 3] += np.linalg.solve(to_lower_xy[:, :2], np.array([0.0, behind]) - now)
    return result


def level(frames):
    result = dict(frames)
    # one rotation for all three, so that they stay parallel
    rotation = levelling_rotation(frames['T3'][:3, 1])
    for key in ROW:
        back = (frames[key] @ [0, HALF_ROW, 0, 1])[:3]
        result[key] = shift(*back) @ rotation @ shift(*(-back)) @ frames[key]
    result['U3'] = aligned_behind(frames['U3'], result['N'])
    return result


def main():
    frames = level(solve())
    for key in layout['keys']:
        if key['group'] == 'thumb':
            key['matrix'] = frames[key['id']].round(9).tolist()
        if key['id'] in ROW:
            key['size'] = '%gu' % ROW_SIZE
    with open(sys.argv[2], 'w') as f:
        json.dump(layout, f, indent=1)


if __name__ == '__main__':
    main()
