"""The space that a key takes up, as solids, to measure the gaps between keys.

In a key's own axes, x runs across the key, y along it, and z = 0 is the top of its plate.
"""

import manifold3d as m3
import numpy as np

UNIT = 19.05  # mm: distance between two keys
HALF_1U = 9.0
FAR = 8.0  # gaps are not measured beyond this

# a cap when pressed, when not pressed, and its top
CAP_PRESSED_Z, CAP_REST_Z, CAP_TOP_Z = 0.5, 4.5, 12.0
CAP_TOP_INSET = 2.0
MIN_CAP_GAP, MIN_SOCKET_GAP = 0.5, 0.3  # least gaps between two keys of the well


def hull(points, frame):
    return m3.Manifold.hull_points(np.asarray(points, float) @ frame[:3, :3].T + frame[:3, 3])


def box(frame, low, high):
    corners = [
        (x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])
    ]
    return hull(corners, frame)


def rectangle(half_x, half_y, z):
    return [(sx * half_x, sy * half_y, z) for sx in (-1, 1) for sy in (-1, 1)]


def gap(a, b, limit=FAR):
    """Distance between two solids, up to a limit. If they overlap, minus the volume they share."""
    overlap = (a ^ b).volume()
    return -overlap if overlap > 1e-6 else a.min_gap(b, limit)


class KeySolids:
    """The solids of one key.

    cap       the keycap, from pressed to not pressed
    switch    the hole in the plate, and the switch below it
    cell      the key's part of the plate
    holder    the printed frame that holds the switch
    room      the space for the socket below the holder
    column    holder and room
    cap_room  the space that the case leaves for the cap
    """

    def __init__(self, frame, half_y=HALF_1U):
        self.frame, self.half_y = frame, half_y
        extra = half_y - HALF_1U
        half_x = HALF_1U
        inset = CAP_TOP_INSET
        self.cap = hull(
            rectangle(half_x, half_y, CAP_PRESSED_Z)
            + rectangle(half_x, half_y, CAP_REST_Z)
            + rectangle(half_x - inset, half_y - inset, CAP_TOP_Z),
            frame,
        )
        hole = box(frame, (-7.8, -7.8, -4.7), (7.8, 7.8, 0))
        self.switch = hole + box(frame, (-7, -7, -9), (7, 7, -4.6))
        self.cell = box(frame, (-9.7, -9.7 - extra, -4.6), (9.7, 9.7 + extra, 0))
        self.holder = box(frame, (-9, -half_y, -4.7), (9, half_y, 0))
        room_y = 8.8 * half_y / 9.0
        self.room = box(frame, (-8.8, -room_y, -12.0), (8.8, room_y, -4.8))
        self.column = box(frame, (-9, -half_y, -13.0), (9, half_y, 0))
        cap_y = half_y + 0.5 if extra > 0.01 else 9
        self.cap_room = box(frame, (-9, -cap_y, 0.02), (9, cap_y, 20.0))

    def opening(self, height):
        """The hole in the case for the cap."""
        y = self.half_y + 0.5
        return box(self.frame, (-9.5, -y, 0.0), (9.5, y, height))


def clearances(a, b):
    """The gap between two keys' caps, and the smallest gap between anything below them."""
    sockets = min(
        gap(a.cell, b.switch),
        gap(b.cell, a.switch),
        gap(a.switch, b.switch),
        gap(a.holder, b.room),
        gap(a.room, b.holder),
        gap(a.cap_room, b.holder),
        gap(a.holder, b.cap_room),
    )
    return gap(a.cap, b.cap, 30.0), sockets


def far_enough(a, b):
    """Can two keys of the well be this close?"""
    cap, socket = clearances(a, b)
    return cap >= MIN_CAP_GAP and socket >= MIN_SOCKET_GAP
