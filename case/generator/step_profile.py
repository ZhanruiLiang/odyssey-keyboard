r"""The shape of a step: the wall between two key columns at different heights.

Stages 03 and 09 build the steps with this, and case/checks/gates.py tests them with it.

A section is the step cut open, seen from the side: heights over s, the distance across the step.

     high plane
   ------------.            <- the face's top, at s = st:   rounded with radius rT
                \
                 \          <- the face: goes lam mm out for every mm down
                  \
                   `------  <- the face's foot, on the low plane:   rounded with radius rB

The high plane is zH0 + gH s; the low one is zLw + gL (s - w). These values are arrays, with one entry
for each station: a place along the step where it is cut open. S is a dict of them.
"""

import numpy as np


def section_geometry(zH0, gH, zLw, gL, w, st, lam):
    """For each section: the height of the face's top; the height and s of its foot; the angle of the
    corner at each; and how much s a round at each takes up, per mm of its radius.
    """
    top_z = zH0 + gH * st
    foot_z = (zLw + gL * (st + lam * top_z - w)) / (1 + gL * lam)
    foot_s = st + lam * (top_z - foot_z)
    high_dir = np.c_[np.ones_like(gH), gH] / np.sqrt(1 + gH**2)[:, None]
    face_dir = np.c_[lam, -np.ones_like(lam)] / np.sqrt(1 + lam**2)[:, None]
    low_dir = np.c_[np.ones_like(gL), gL] / np.sqrt(1 + gL**2)[:, None]
    top_turn = np.arccos(np.clip((high_dir * face_dir).sum(1), -1, 1))
    foot_turn = np.arccos(np.clip((face_dir * low_dir).sum(1), -1, 1))
    top_run = np.tan(top_turn / 2) / np.sqrt(1 + gH**2)
    foot_run = np.tan(foot_turn / 2) / np.sqrt(1 + gL**2)
    return top_z, foot_z, foot_s, top_turn, foot_turn, top_run, foot_run


def section_rounds(gH, gL, st, lam, rT, rB, foot_s, top_turn, foot_turn):
    """s at which the round at the face's top starts and ends, and the one at its foot.

    A round that turns a corner by some angle starts radius * tan(angle / 2) before the corner and
    ends as far after it, measured along the two sides. Dividing by the length of a side per mm of s
    (high_len and so on) turns that into a distance in s.
    """
    high_len, face_len, low_len = np.sqrt(1 + gH**2), np.sqrt(1 + lam**2), np.sqrt(1 + gL**2)
    top_tangent, foot_tangent = rT * np.tan(top_turn / 2), rB * np.tan(foot_turn / 2)
    top_start = st - top_tangent / high_len
    top_end = st + top_tangent * lam / face_len
    foot_start = foot_s - foot_tangent * lam / face_len
    foot_end = foot_s + foot_tangent / low_len
    return top_start, top_end, foot_start, foot_end


def step_profile(S, s, stations):
    """Height of the step at s, for some stations: one value of s for each."""
    names = ('zH0', 'gH', 'zLw', 'gL', 'w', 'st', 'lam', 'rT', 'rB')
    zH0, gH, zLw, gL, w, st, lam, rT, rB = (S[name][stations] for name in names)
    top_z, foot_z, foot_s, top_turn, foot_turn, _, _ = section_geometry(
        zH0, gH, zLw, gL, w, st, lam
    )
    top_start, top_end, foot_start, foot_end = section_rounds(
        gH, gL, st, lam, rT, rB, foot_s, top_turn, foot_turn
    )
    # a round's centre is one radius from the plane it touches, straight off that plane: below the
    # high plane, above the low one
    high_len, low_len = np.sqrt(1 + gH**2), np.sqrt(1 + gL**2)
    top_centre_s = top_start + rT * gH / high_len
    top_centre_z = zH0 + gH * top_start - rT / high_len
    foot_centre_s = foot_end - rB * gL / low_len
    foot_centre_z = foot_z + gL * (rB * np.tan(foot_turn / 2)) / low_len + rB / low_len

    high = zH0 + gH * s
    face = top_z - (s - st) / np.maximum(lam, 1e-9)
    low = zLw + gL * (s - w)
    z = np.where(s <= st, high, np.where(s <= foot_s, face, low))
    # inside a round, the circle's height takes over
    top_rise = np.sqrt(np.maximum(rT**2 - (s - top_centre_s) ** 2, 0))
    in_top = (s > top_start) & (s < top_end) & (rT > 1e-6)
    z = np.where(in_top, top_centre_z + top_rise, z)
    foot_drop = np.sqrt(np.maximum(rB**2 - (s - foot_centre_s) ** 2, 0))
    in_foot = (s > foot_start) & (s < foot_end) & (rB > 1e-6)
    z = np.where(in_foot, foot_centre_z - foot_drop, z)
    return z
