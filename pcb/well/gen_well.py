"""gen_well.py: make the key-well boards, without copper tracks yet. Runs in KiCad's python.

    python3 gen_well.py [L] [R]     -> well_<side>.kicad_pcb / .kicad_pro

It places the parts where layout_<side>.json, made by geom.py, has the keys. In KiCad, the front (F)
faces the keycaps, and all parts are on the back (B). Each key gets
  - a switch socket, Kailh CPG151101S11 (footprint from daprice/keyswitches.pretty, CC BY-SA 4.0)
  - an LED, SK6812MINI-E, which shines up through a hole in the board
  - a diode, 1N4148W, between the socket and the column's line
  - a 100 nF capacitor, for the LED

The strip at the front of the board holds the flat-cable connector J1 (HDGC 1.0-B-16P) and a pin
header J2 with the same connections, listed in WELL_PINS. Pin 1, the LED data, is at the outer end
on both boards. Lips, where clips in the case hold the board, are kept free of copper.
"""

import json
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'lib'))
import flex_board as fb  # noqa: E402
import geom  # noqa: E402
import silkmarks  # noqa: E402

WELL_LIB = os.path.join(HERE, 'lib', 'well.pretty')
PIN_COUNT = 16

# What each pin of J1 and J2 is for: "c<n>" is the line of column n, "r<n>" that of row n. Pin k goes
# to pin k of J3 on the controller board. The order lets almost all lines reach the connector
# without crossing.
WELL_PINS = {
    1: 'RGB_DIN',
    2: 'GND',
    3: 'VCC',
    4: 'WELL_RET',
    5: 'c0',
    6: 'c1',
    7: 'c2',
    8: 'r4',
    9: 'r3',
    10: 'r2',
    11: 'r1',
    12: 'r0',
    13: 'c3',
    14: 'c4',
    15: 'c5',
    16: 'c6',
}
COLUMN_NETS = ['COL_0', 'COL_1', 'COL_2', 'COL_3', 'COL_4', 'COL_5', 'COL_6']
ROW_NETS = ['ROW_0', 'ROW_1', 'ROW_2', 'ROW_3', 'ROW_4']

# The LED chain, as (column, row). It goes along one column after the other, and changes columns
# only where the board has a joint. No joint carries it more than twice.
LED_CHAIN = (
    [(0, row) for row in (0, 1, 2, 3, 4)]
    + [(1, row) for row in (2, 1, 0, 3, 4)]
    + [(2, row) for row in (4, 3, 2, 1, 0)]
    + [(3, row) for row in (4, 3, 2, 1, 0)]
    + [(4, row) for row in (4, 3, 2, 1, 0)]
    + [(5, row) for row in (3, 2, 1, 0)]
    + [(6, row) for row in (0, 1, 2)]
)

# key-local x, y (mm) and rotation (degrees) of the parts
PLACES = {
    'SW': (0.0, 0.0, 180),
    'D': (7.0, 2.7, 90),  # right above socket pad 2, for a short anode track
    'L': (0.0, 5.08, 0),  # under the switch's LED window
    'C': (-6.3, 4.8, 90),  # next to the LED's power pads
}

NOTE = '1 DIN 2 GND 3 VCC 4 RET 5-16 matrix'


def pin_nets():
    """The line on each pin of J1 and J2."""
    nets = {}
    for pin, role in WELL_PINS.items():
        kind, number = role[0], role[1:]
        if kind == 'c' and number.isdigit():
            net = COLUMN_NETS[int(number)]
        elif kind == 'r' and number.isdigit():
            net = ROW_NETS[int(number)]
        else:
            net = role
        nets[str(pin)] = net
    return nets


# ---------------------------------------------------------------- keys
def add_keys(board, flat_map):
    keys = sorted((int(key[1]), int(key[3])) for key in flat_map.keys)
    assert sorted(LED_CHAIN) == keys, 'LED chain must cover every key'
    for column, row in keys:
        fb.add_key(
            board,
            flat_map,
            key=geom.key_id(column, row),
            number=10 * column + row + 1,
            library=WELL_LIB,
            socket='Kailh_socket_MX',
            label=f'C{column}R{row}',
            places=PLACES,
            row_net=ROW_NETS[row],
            column_net=COLUMN_NETS[column],
            led=fb.led_nets(LED_CHAIN.index((column, row)), len(LED_CHAIN), 'WELL_RET'),
        )


# ---------------------------------------------------------------- connectors
def add_j1(board, flat_map, side):
    x, y = geom.strip_parts(flat_map.layout)['J1']
    position = flat_map.key_point(geom.STRIP_KEY, x, y)
    j1 = fb.load_footprint(fb.HDGC_LIB, 'FPC-TH_16P-P1.00_HDGC_1.0-B-16P')
    j1.SetValue('HDGC 1.0-B-16P')
    turn = 180 if side == 'L' else 0  # puts pin 1 at the outer end
    fb.place(board, j1, 'J1', position, flat_map.key_angle(geom.STRIP_KEY) + turn)
    fb.set_nets(board, j1, pin_nets())
    return fb.pad_positions(j1)


def pin_directions(pads):
    """The directions from the first pin to the last, and from the even pins to the odd ones."""
    at = {int(pin): fb.xy(position) for pin, position in pads.items()}
    odd = np.mean([at[pin] for pin in range(1, PIN_COUNT, 2)], axis=0)
    even = np.mean([at[pin] for pin in range(2, PIN_COUNT + 1, 2)], axis=0)
    return at[PIN_COUNT] - at[1], odd - even


def cosine(a, b):
    return np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b))


def add_j2(board, flat_map, j1_pads):
    """Place J2, with its pins in the same direction as J1's, so that the tracks between them are
    parallel.
    """
    x, y = geom.strip_parts(flat_map.layout)['J2']
    j1_along, j1_across = pin_directions(j1_pads)

    def agreement(header):
        along, across = pin_directions(fb.pad_positions(header))
        return cosine(j1_along, along) + 0.5 * cosine(j1_across, across)

    headers = []
    for turn in (0, 90, 180, 270):
        header = fb.load_footprint(
            f'{fb.KICAD_LIB}/Connector_PinHeader_2.54mm.pretty', 'PinHeader_2x08_P2.54mm_Vertical'
        )
        position = flat_map.key_point(geom.STRIP_KEY, x, y)
        fb.place(board, header, 'J2', position, flat_map.key_angle(geom.STRIP_KEY) + turn)
        fb.centre_on_pins(header)
        headers.append(header)
    j2 = max(headers, key=agreement)
    for header in headers:
        if header is not j2:
            board.Remove(header)
    j2.SetValue('2x8 2.54')
    fb.set_nets(board, j2, pin_nets())
    return fb.pad_positions(j2)


# ---------------------------------------------------------------- notes
def add_notes(board, flat_map, side):
    """Print a note on the board."""
    joints = flat_map.layout['joints']
    loops = [joint for joint in joints if joint['kind'] == 'loop']
    c4_loop = next(loop for loop in loops if 'c4r4' in (loop['A'], loop['B']))
    _, (ax, ay), (bx, by), _ = c4_loop['path']
    angle = math.degrees(math.atan2(by - ay, bx - ax))
    if abs(angle) > 90:  # not upside down
        angle += 180
    up_x, up_y = -math.sin(math.radians(angle)), math.cos(math.radians(angle))
    middle_x, middle_y = (ax + bx) / 2, (ay + by) / 2
    lines = [f'WELL {side}', 'pin 1 (outer end) to J3 pin 1 (back)', NOTE]
    for i, line in enumerate(lines):
        up = (1 - i) * 1.7
        position = flat_map.point(middle_x + up_x * up, middle_y + up_y * up)
        fb.add_silk_text(board, line, position, 1.0, angle)


def make_project():
    with open(os.path.join(HERE, '..', 'lib', 'well_template.kicad_pro')) as f:
        project = json.load(f)
    default = project['net_settings']['classes'][0]
    default.update(track_width=0.2, clearance=0.2, via_diameter=0.6, via_drill=0.3)
    power = {**default, 'name': 'Power', 'track_width': 0.3}
    project['net_settings']['classes'] = [default, power]
    project['net_settings']['netclass_patterns'] = [
        {'netclass': 'Power', 'pattern': 'VCC'},
        {'netclass': 'Power', 'pattern': 'GND'},
    ]
    project['board']['design_settings']['rules']['min_copper_edge_clearance'] = 0.3
    return project


def build(side):
    with open(os.path.join(HERE, f'layout_{side}.json')) as f:
        layout = json.load(f)
    flat_map = fb.FlatMap(layout)
    board = fb.new_board(geom.PCB_T)
    fb.add_outline(board, flat_map, layout['outline'])
    add_keys(board, flat_map)
    j1_pads = add_j1(board, flat_map, side)
    j2_pads = add_j2(board, flat_map, j1_pads)
    fb.mark_pin1(board, j1_pads, 2.0)
    fb.mark_pin1(board, j2_pads, 2.0)
    fb.add_lip_keepouts(board, flat_map, layout['lips'])
    add_notes(board, flat_map, side)
    print(side, 'polarity marks', silkmarks.add_marks(board))
    fb.save(board, make_project(), HERE, f'well_{side}')


if __name__ == '__main__':
    for side in sys.argv[1:] or ['L', 'R']:
        build(side)
