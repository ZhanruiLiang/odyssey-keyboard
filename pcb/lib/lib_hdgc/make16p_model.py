"""Make a 3D model of the 16-pin cable connector from the maker's 8-pin one, as there is no other.

The 8-pin model is cut into three. The two ends move apart, and the middle piece, with two pins, is
repeated to fill the gap.
"""

import os

from build123d import Box, Color, Compound, Pos, export_step, import_step

HERE = os.path.dirname(os.path.abspath(__file__))
SHAPES = os.path.join(HERE, 'HDGC.3dshapes')
SOURCE = os.path.join(SHAPES, 'FPC-TH_8P-P1.00_HDGC_1.0-B-8P.step')
TARGET = os.path.join(SHAPES, 'FPC-TH_16P-P1.00_HDGC_1.0-B-16P.step')

# mm
CUT = 1.0  # x of the cuts
END = 6.0  # beyond the end of the model
END_MOVE = 4.0
MIDDLE_MOVES = (-4, -2, 0, 2, 4)

BODY_COLOR = Color(0.93, 0.90, 0.82)
PIN_COLOR = Color(0.85, 0.68, 0.25)


def centre_x(solid):
    return solid.bounding_box().center().X


def read_source():
    """The connector's body (the largest solid) and its pins."""
    solids = import_step(SOURCE).solids()
    body, *pins = sorted(solids, key=lambda solid: solid.volume, reverse=True)
    return body, pins


def slab(x0, x1):
    return Pos((x0 + x1) / 2, 0, 2) * Box(x1 - x0, 10, 20)


def stretch_body(body):
    left = body & slab(-END, -CUT)
    middle = body & slab(-CUT, CUT)
    right = body & slab(CUT, END)
    stretched = Pos(-END_MOVE, 0, 0) * left + Pos(END_MOVE, 0, 0) * right
    for move in MIDDLE_MOVES:
        stretched = stretched + Pos(move, 0, 0) * middle
    return stretched.solids()


def spread_pins(pins):
    left = [pin for pin in pins if centre_x(pin) < -CUT]
    middle = [pin for pin in pins if -CUT < centre_x(pin) < CUT]
    right = [pin for pin in pins if centre_x(pin) > CUT]
    return (
        [Pos(-END_MOVE, 0, 0) * pin for pin in left]
        + [Pos(END_MOVE, 0, 0) * pin for pin in right]
        + [Pos(move, 0, 0) * pin for pin in middle for move in MIDDLE_MOVES]
    )


def main():
    body, pins = read_source()
    body = stretch_body(body)
    pins = spread_pins(pins)
    for solid in body:
        solid.color = BODY_COLOR
    for pin in pins:
        pin.color = PIN_COLOR
    model = Compound(children=list(body) + pins)
    box = model.bounding_box()
    pin_x = sorted(round(centre_x(pin), 2) for pin in pins)
    print('16P bbox', box.min, box.max, 'body solids', len(body), 'pins', len(pins), 'pin x', pin_x)
    export_step(model, TARGET)


if __name__ == '__main__':
    main()
