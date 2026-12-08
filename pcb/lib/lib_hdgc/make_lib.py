"""make_lib.py: footprints for the flat-cable connectors -> HDGC.pretty/ here and in
pcb/controller/lib

The connectors are HDGC 1.0-B-nP: n pins, 1.0 mm apart, with contacts on both sides. The pads are
those of the maker's footprints (easyeda_raw/). Their outlines were inconsistent, so these are drawn
again from the maker's drawing.

Run: python3 -I make_lib.py
"""

import os
import re
import shutil
from collections import namedtuple

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, 'easyeda_raw', 'HDGC.pretty')
FOOTPRINTS = os.path.join(HERE, 'HDGC.pretty')
MODELS = os.path.join(HERE, 'HDGC.3dshapes')
CONTROLLER_LIB = os.path.join(HERE, '..', '..', 'controller', 'lib')

MODEL_PATH = '${KIPRJMOD}/../lib/lib_hdgc/HDGC.3dshapes/'
CONTROLLER_MODEL_PATH = '${KIPRJMOD}/../lib/HDGC.3dshapes/'

PIN_COUNTS = (8, 10, 16)

# mm. The connector is not centred on its pins: y from the odd pins' side to the even pins' side.
BODY_Y0, BODY_Y1 = -1.27, 1.58
SILK_Y = 1.9  # outside the pads
SILK_PAST_BODY = 0.15  # in x
COURTYARD_Y = 1.95
COURTYARD_PAST_BODY = 0.25  # in x
PIN1_Y = -1.0  # on the odd pins' side

# The maker's 3D models have another origin. This moves their pins onto the pads, and their body
# 0.07 mm above the board.
MODEL_OFFSET = (0.0, -0.16, -0.96)

RAW_PAD = re.compile(
    r'\(pad (\d+) thru_hole (\w+) \(at ([-\d.]+) ([-\d.]+)[^)]*\)'
    r' \(size ([\d.]+) ([\d.]+)\).*?\(drill ([\d.]+)\)'
)
Pad = namedtuple('Pad', 'number shape x y width height drill')


def part_name(pin_count):
    return f'FPC-TH_{pin_count}P-P1.00_HDGC_1.0-B-{pin_count}P'


def read_pads(pin_count):
    with open(os.path.join(RAW, part_name(pin_count) + '.kicad_mod')) as f:
        matches = RAW_PAD.findall(f.read())
    pads = []
    for number, shape, x, y, width, height, drill in matches:
        size = float(width), float(height)
        pads.append(Pad(int(number), shape, float(x), float(y), *size, round(float(drill), 3)))
    assert len(pads) == pin_count, (pin_count, len(pads))
    return sorted(pads)


def line(start, end, layer, width):
    return (
        f'\t(fp_line (start {start[0]:.3f} {start[1]:.3f}) (end {end[0]:.3f} {end[1]:.3f})'
        f' (stroke (width {width}) (type solid)) (layer "{layer}"))\n'
    )


def rectangle(x0, y0, x1, y1, layer, width):
    corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    next_corners = corners[1:] + corners[:1]
    return ''.join(line(a, b, layer, width) for a, b in zip(corners, next_corners))


def pin1_mark(x):
    """A filled triangle that points at pin 1."""
    return (
        f'\t(fp_poly (pts (xy {x + 0.25:.3f} {PIN1_Y - 0.45:.3f})'
        f' (xy {x + 0.25:.3f} {PIN1_Y + 0.45:.3f}) (xy {x:.3f} {PIN1_Y:.3f}))'
        ' (stroke (width 0.1) (type solid)) (fill yes) (layer "F.SilkS"))\n'
    )


def header(pin_count):
    return (
        f'(footprint "{part_name(pin_count)}" (version 20240108)'
        ' (generator "make_controller_lib") (layer "F.Cu")\n'
        f'\t(descr "HDGC 1.0-B-{pin_count}P 1.0mm FFC/FPC connector, dual contact, straight THT,'
        ' non-ZIF. Pads: EasyEDA official footprint; outline: HDGC drawing 1.0-B-nP (A001,'
        ' 2016-03-12)")\n'
        '\t(tags "FFC FPC 1.0mm dual contact HDGC")\n'
        '\t(property "Reference" "REF**" (at 0 -3) (layer "F.SilkS")'
        ' (effects (font (size 1 1) (thickness 0.15))))\n'
        f'\t(property "Value" "HDGC 1.0-B-{pin_count}P" (at 0 3.2) (layer "F.Fab")'
        ' (effects (font (size 1 1) (thickness 0.15))))\n'
        '\t(attr through_hole)\n'
    )


def outlines(pin_count, pads):
    body_x = (pin_count + 2.0) / 2  # from the drawing
    silk_x = body_x + SILK_PAST_BODY
    courtyard_x = body_x + COURTYARD_PAST_BODY
    text = rectangle(-body_x, BODY_Y0, body_x, BODY_Y1, 'F.Fab', 0.1)
    text += rectangle(-silk_x, -SILK_Y, silk_x, SILK_Y, 'F.SilkS', 0.12)
    if pads[0].x > 0:
        text += pin1_mark(silk_x)
    text += rectangle(-courtyard_x, -COURTYARD_Y, courtyard_x, COURTYARD_Y, 'F.CrtYd', 0.05)
    return text


def reference_text():
    return (
        '\t(fp_text user "${REFERENCE}" (at 0 0) (layer "F.Fab")'
        ' (effects (font (size 0.8 0.8) (thickness 0.12))))\n'
    )


def pad_text(pad):
    return (
        f'\t(pad "{pad.number}" thru_hole {pad.shape} (at {pad.x:.3f} {pad.y:.3f})'
        f' (size {pad.width:.3f} {pad.height:.3f}) (drill {pad.drill:.3f})'
        ' (layers "*.Cu" "*.Mask") (remove_unused_layers no))\n'
    )


def model_text(pin_count):
    x, y, z = MODEL_OFFSET
    return (
        f'\t(model "{MODEL_PATH}{part_name(pin_count)}.step"\n'
        f'\t\t(offset (xyz {x:.3f} {y:.3f} {z:.3f}))\n'
        '\t\t(scale (xyz 1 1 1))\n\t\t(rotate (xyz 0 0 0))\n\t)\n'
    )


def footprint_text(pin_count, pads):
    return (
        header(pin_count)
        + outlines(pin_count, pads)
        + reference_text()
        + ''.join(pad_text(pad) for pad in pads)
        + model_text(pin_count)
        + ')\n'
    )


def write_footprint(folder, pin_count, text):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, part_name(pin_count) + '.kicad_mod'), 'w') as f:
        f.write(text)


def copy_model(pin_count, folder):
    os.makedirs(folder, exist_ok=True)
    file_name = part_name(pin_count) + '.step'
    shutil.copyfile(os.path.join(MODELS, file_name), os.path.join(folder, file_name))


def main():
    for pin_count in PIN_COUNTS:
        pads = read_pads(pin_count)
        text = footprint_text(pin_count, pads)
        write_footprint(FOOTPRINTS, pin_count, text)
        controller_text = text.replace(MODEL_PATH, CONTROLLER_MODEL_PATH)
        write_footprint(os.path.join(CONTROLLER_LIB, 'HDGC.pretty'), pin_count, controller_text)
        copy_model(pin_count, os.path.join(CONTROLLER_LIB, 'HDGC.3dshapes'))
        pin1 = pads[0]
        print(
            f'{part_name(pin_count)}: {pin_count} pads,'
            f' pin 1 at ({pin1.x}, {pin1.y}), drill {pin1.drill}'
        )


if __name__ == '__main__':
    main()
