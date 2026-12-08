"""gen_thumbs.py: make the thumb boards, without copper tracks yet. Runs in KiCad's python.

    python3 gen_thumbs.py [L] [R]     -> thumbs_<side>.kicad_pcb / .kicad_pro

It places the parts where layout_<side>.json, made by geom.py, has the keys. In KiCad, the front (F)
faces the keycaps, and all parts are on the back (B). Each key gets the same parts as in
well/gen_well.py. On U2 and U3 they are turned by 180 degrees (geom.TURN180).

Behind U2 and U3 are the flat-cable connector J1 (HDGC 1.0-B-10P) and a pin header J2 with the same
connections, listed in THUMB_PINS.

The LEDs are in a chain: J1 pin 1 -> U2 -> U3 -> N -> T2 -> T3 -> J1 pin 4. Lips, where clips in the
case hold the board, are kept free of copper, and the joints that bend free of vias.
"""

import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'lib'))
import flex_board as fb  # noqa: E402
import geom  # noqa: E402
import silkmarks  # noqa: E402

THUMB_LIB = os.path.join(HERE, 'lib', 'thumbs.pretty')
ZONE_KEY = 'U2'  # the key whose island the connectors are on

# What each pin of J1 and J2 is for: a key's name is the line of its column, "T" and "U" are the
# lines of the two rows. Pin k goes to pin k of J5 on the controller board.
THUMB_PINS = {
    1: 'RGB_DIN',
    2: 'GND',
    3: 'VCC',
    4: 'DOUT_RET',
    5: 'T_SPARE',
    6: 'U',
    7: 'T',
    8: 'N',
    9: 'T2',
    10: 'T3',
}
COLUMN_NETS = {'T3': 'COL_5', 'T2': 'COL_4', 'N': 'COL_3'}
ROW_NETS = {'T': 'ROW_5', 'U': 'ROW_6'}
COLUMN_OF = {'T3': 'T3', 'T2': 'T2', 'N': 'N', 'U2': 'T2', 'U3': 'N'}  # U2 shares T2's column, U3 shares N's
LED_CHAIN = ['U2', 'U3', 'N', 'T2', 'T3']

NOTES = ['J1=J2 FFC A', '1 DIN 2 GND', '3 VCC 4 DOUT', '5 SPARE 6 U', '7 T 8 N', '9 T2 10 T3']
NOTES_XY = (16.2, 15.4)  # near U3, in U2's axes


def pin_nets():
    """Pin number (str) of J1 and J2 -> net."""
    nets_by_role = {**COLUMN_NETS, **ROW_NETS}
    return {str(pin): nets_by_role.get(role, role) for pin, role in THUMB_PINS.items()}


# ---------------------------------------------------------------- keys
def add_key(board, flat_map, key, number):
    row = ROW_NETS['U' if key in geom.U_KEYS else 'T']
    column = COLUMN_NETS[COLUMN_OF[key]]
    fb.add_key(
        board,
        flat_map,
        key,
        number,
        library=THUMB_LIB,
        socket='Kailh_MX_Hotswap_CPG151101S11',
        label=f'{key} {column}/{row}',
        places=flat_map.keys[key]['parts'],
        row_net=row,
        column_net=column,
        led=fb.led_nets(LED_CHAIN.index(key), len(LED_CHAIN), 'DOUT_RET'),
    )


# ---------------------------------------------------------------- connectors
def add_j1(board, flat_map):
    position = flat_map.key_point(ZONE_KEY, *flat_map.layout['zone']['molex'])
    j1 = fb.load_footprint(fb.HDGC_LIB, 'FPC-TH_10P-P1.00_HDGC_1.0-B-10P')
    j1.SetValue('HDGC 1.0-B-10P')
    fb.place(board, j1, 'J1', position, flat_map.key_angle(ZONE_KEY) + 180)
    fb.set_nets(board, j1, pin_nets())
    return fb.pad_positions(j1)


def header_matches(pads, j1_pads):
    """Do J2's pins run in the same direction as J1's, with the odd ones on the same side?"""
    j2 = {pin: fb.xy(at) for pin, at in pads.items()}
    j1 = {pin: fb.xy(at) for pin, at in j1_pads.items()}
    j2_along, j1_along = j2['9'] - j2['1'], j1['10'] - j1['1']
    along = j2_along @ j1_along > 0.9 * np.linalg.norm(j2_along) * np.linalg.norm(j1_along)
    same_odd_side = (j2['1'] - j2['2']) @ (j1['1'] - j1['2']) > 0
    return along and same_odd_side


def add_j2(board, flat_map, j1_pads):
    position = flat_map.key_point(ZONE_KEY, *flat_map.layout['zone']['header'])
    angle = flat_map.key_angle(ZONE_KEY)
    for turn in (0, 90, 180, 270):
        j2 = fb.load_footprint(
            f'{fb.KICAD_LIB}/Connector_PinHeader_2.54mm.pretty', 'PinHeader_2x05_P2.54mm_Vertical'
        )
        j2.SetValue('2x5 2.54')
        fb.place(board, j2, 'J2', position, angle + turn)
        fb.centre_on_pins(j2)
        pads = fb.pad_positions(j2)
        if header_matches(pads, j1_pads):
            break
        board.Remove(j2)
    else:
        raise RuntimeError('no header orientation')
    fb.set_nets(board, j2, pin_nets())
    return pads


# ---------------------------------------------------------------- notes and keep-outs
def add_notes(board, flat_map, side):
    x, y = NOTES_XY
    x *= 1.0 if flat_map.layout['g'] > 0 else -1.0
    angle = flat_map.key_angle(ZONE_KEY)
    for i, line in enumerate([f'THUMBS {side}', *NOTES]):
        fb.add_silk_text(board, line, flat_map.key_point(ZONE_KEY, x, y - i * 1.0), 0.8, angle)


def add_flex_keepouts(board, flat_map, areas):
    for i, polygons in enumerate(areas):
        for outer, *_ in polygons:
            points = [flat_map.point(x, y) for x, y in outer[:-1]]
            fb.add_keepout(board, f'FLEX_{i}', points, allow_tracks=True)


def build(side):
    with open(os.path.join(HERE, f'layout_{side}.json')) as f:
        layout = json.load(f)
    flat_map = fb.FlatMap(layout)
    board = fb.new_board(geom.PCB_T)
    fb.add_outline(board, flat_map, layout['outline'])
    for number, key in enumerate(geom.KEYS, 1):
        add_key(board, flat_map, key, number)
    j1_pads = add_j1(board, flat_map)
    j2_pads = add_j2(board, flat_map, j1_pads)
    for footprint in board.GetFootprints():
        footprint.Value().SetVisible(False)
    fb.mark_pin1(board, j1_pads, 1.9)
    fb.mark_pin1(board, j2_pads, 1.9)
    add_notes(board, flat_map, side)
    fb.add_lip_keepouts(board, flat_map, layout['lips'])
    add_flex_keepouts(board, flat_map, layout['novia'])
    print(side, 'polarity marks', silkmarks.add_marks(board))
    with open(os.path.join(HERE, 'lib', 'template.kicad_pro')) as f:
        project = json.load(f)
    fb.save(board, project, HERE, f'thumbs_{side}')


if __name__ == '__main__':
    for side in sys.argv[1:] or ['L', 'R']:
        build(side)
