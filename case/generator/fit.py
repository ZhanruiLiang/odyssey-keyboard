"""The fit check: are the parts of the keyboard far enough apart?

The stages that first hold both parts of a pair end with a short block that measures the pair and
calls stop_if_failed. So a part that doesn't fit stops the build at the earliest stage, with a
sentence that names the two parts, how far apart they are, how far apart they must be, and the
settings that move them.

Two kinds of pairs:
    pair      two solid parts, or a part and a level: their gap must be at least `need`
    overlap   a part and a room that already has its clearance in it (the rooms of stage 11): they
              may not overlap, apart from rounding errors

Each pair prints one line,  fit: A / B: gap 1.23 mm (need 0.50) OK, and the last stage prints
fit check: N pairs, M failed, T s,  which case/checks/gates.py reads.
"""
import os
import sys
import time

import manifold3d as m3
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, '..', 'source', 'holders'))
from holders import FLOOR_Z, PART_ROOM, QUARTER_TURN, TURNED, lowest_part_z  # noqa: E402

MOST_OVERLAP = 1e-3  # mm3: what a room and a part may overlap, from rounding
BATTERY_T = 6.0  # the thickest battery that the README allows, mm

results = []  # (stage, ok)
failures = []  # one sentence per failed pair, of the block that is running
timing = {'seconds': 0.0, 'started': None}


def begin():
    """Start a block of pairs."""
    failures.clear()
    timing['started'] = time.time()


def pair(a_name, b_name, need, gap, names):
    """Two parts that must be at least need apart. gap: how far apart they are."""
    ok = bool(gap >= need)
    print('fit: %s / %s: gap %.2f mm (need %.2f) %s' % (a_name, b_name, gap, need, 'OK' if ok else 'FAIL'))
    if not ok:
        failures.append(
            '%s and %s are %.2f mm apart, need %.2f (settings that move them: %s).' % (a_name, b_name, gap, need, names)
        )
    results.append(ok)
    return ok


def overlap(a_name, b_name, volume, names, most=MOST_OVERLAP):
    """A part and a room around another part that must not overlap. volume: how much they do."""
    ok = bool(volume <= most)
    print(
        'fit: %s / %s: overlap %.4f mm3 (need at most %.4f) %s'
        % (a_name, b_name, volume, most, 'OK' if ok else 'FAIL')
    )
    if not ok:
        failures.append(
            '%s and %s overlap by %.3f mm3, need no overlap (settings that move them: %s).'
            % (a_name, b_name, volume, names)
        )
    results.append(ok)
    return ok


def stop_if_failed(stage):
    """End a block: stop the build if one of its pairs failed."""
    timing['seconds'] += time.time() - timing['started']
    if failures:
        summary()
        sys.exit('the parts do not fit (stage %s): %s' % (stage, ' '.join(failures)))


def summary():
    print(
        'fit check: %d pairs, %d failed, %.1f s'
        % (len(results), sum(not ok for ok in results), timing['seconds'])
    )


# ---------------------------------------------------------------- measures
def volume_of(a, b):
    """How much two solids overlap, mm3. Their bounding boxes first, which is quick."""
    box_a, box_b = np.asarray(a.bounding_box()), np.asarray(b.bounding_box())
    apart = (box_a[3:] < box_b[:3]).any() or (box_b[3:] < box_a[:3]).any()
    return 0.0 if a.is_empty() or b.is_empty() or apart else (a ^ b).volume()


def gap_of(a, b, need):
    """How far apart two solids are; anything at least need + 2 counts as need + 2."""
    search = need + 2.0
    gap = search if a.is_empty() or b.is_empty() else a.min_gap(b, search)
    return min(gap, search)


def union(solids):
    solids = [solid for solid in solids if not solid.is_empty()]
    return m3.Manifold.batch_boolean(solids, m3.OpType.Add) if solids else m3.Manifold()


def worst(a, rooms):
    """The room that a part overlaps most, as (volume, name). rooms: (name, solid)."""
    volumes = [(volume_of(a, room), name) for name, room in rooms]
    return max(volumes, default=(0.0, 'nothing'))


# ---------------------------------------------------------------- part models
def lowest_part(keys):
    """The lowest real part under any key (socket body, switch pins, 5-pin pegs), in case z: as the
    holders measure it, from the holders' frames, but with the keys where the case has them.
    """
    frames = [key['M'] @ QUARTER_TURN if key['id'] in TURNED else key['M'] for key in keys]
    return lowest_part_z(frames) + FLOOR_Z


def battery_room(frame, half_l, half_w, z0):
    """Where the battery lies, under the controller board: half_l, half_w in the board's axes."""
    box = m3.Manifold.cube([2 * half_l, 2 * half_w, BATTERY_T]).translate([-half_l, -half_w, z0])
    return box.transform(frame[:3, :])


def material_above(solid, positions, diameter, z, cylinder):
    """The least material over holes at these positions, from z up to the first void, mm."""
    least = np.inf
    for position in positions:
        void = (cylinder(position, diameter, z, 400) - solid).decompose()
        heights = [np.asarray(q.bounding_box())[2] for q in void if q.volume() > 1e-3]
        least = min(least, min(heights, default=400.0) - z)
    return float(least)


def skirt_space(key, low, high):
    """The space of a pressed keycap's skirt: its footprint, from low to high above its plate."""
    depth = 19 * key['u'] - 1
    block = m3.Manifold.cube([18.0, depth, high - low]).translate([-9.0, -depth / 2, low])
    return block.transform(key['M'][:3, :4])
