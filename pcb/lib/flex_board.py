"""What the scripts that make the key boards share (well/gen_well.py, thumbs/gen_thumbs.py). Runs in
KiCad's python.
"""

import json
import math
import os
import sys

import numpy as np
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from flex_layout import Pose  # noqa: E402

KICAD_LIB = '/app/extensions/Library/footprints'
HDGC_LIB = os.path.join(HERE, 'lib_hdgc', 'HDGC.pretty')
LED_PINS = {'VDD': '1', 'DOUT': '2', 'GND': '3', 'DIN': '4'}  # pad numbers of an SK6812MINI-E

mm = pcbnew.FromMM
to_mm = pcbnew.ToMM

MARGIN = 20  # mm from the corner of the KiCad page to the board
MIN_EDGE = 0.01  # mm: outline points closer than this are merged


class FlatMap:
    """From flat board coordinates (mm, y to the back) to KiCad's (y to the front)."""

    def __init__(self, layout):
        xs = [x for ring in layout['outline'] for x, _ in ring]
        ys = [y for ring in layout['outline'] for _, y in ring]
        self.x0 = MARGIN - min(xs)
        self.y0 = MARGIN + max(ys)
        self.layout = layout
        self.keys = layout['keys']

    def point(self, x, y):
        return pcbnew.VECTOR2I(mm(float(self.x0 + x)), mm(float(self.y0 - y)))

    def pose(self, key):
        return Pose(*self.keys[key]['pose'])

    def key_point(self, key, x, y):
        return self.point(*self.pose(key)([(x, y)])[0])

    def key_angle(self, key):
        """The angle of a key on the flat board, in degrees."""
        return math.degrees(self.keys[key]['pose'][0])


def new_board(thickness):
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(2)
    settings = board.GetDesignSettings()
    settings.SetBoardThickness(mm(thickness))
    settings.m_CopperEdgeClearance = mm(0.3)
    return board


def add_edge(board, start, end):
    edge = pcbnew.PCB_SHAPE(board)
    edge.SetShape(pcbnew.SHAPE_T_SEGMENT)
    edge.SetStart(start)
    edge.SetEnd(end)
    edge.SetLayer(pcbnew.Edge_Cuts)
    edge.SetWidth(mm(0.1))
    board.Add(edge)


def add_outline(board, flat_map, rings):
    """Draw the board's outline and its holes."""
    for ring in rings:
        points = []
        for x, y in ring:
            point = flat_map.point(x, y)
            if not points or (point - points[-1]).EuclideanNorm() > mm(MIN_EDGE):
                points.append(point)
        if (points[0] - points[-1]).EuclideanNorm() <= mm(MIN_EDGE):
            points.pop()
        for start, end in zip(points, points[1:] + points[:1]):
            add_edge(board, start, end)


def load_footprint(library, name):
    footprint = pcbnew.FootprintLoad(library, name)
    if footprint is None:
        raise RuntimeError(f'footprint {name} not found in {library}')
    return footprint


def place(board, footprint, reference, position, rotation, back=True):
    footprint.SetReference(reference)
    footprint.SetPosition(position)
    board.Add(footprint)
    if back:  # before it is rotated, as the angle then means the same on both sides
        footprint.Flip(footprint.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    footprint.SetOrientationDegrees(rotation % 360)
    footprint.Reference().SetVisible(False)
    # the pieces of board are too small for the usual printed outlines, so these are hidden
    for item in footprint.GraphicalItems():
        if item.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):
            item.SetLayer(pcbnew.Dwgs_User)
    return footprint


def find_net(board, name):
    net = board.FindNet(name)
    if net is None:
        net = pcbnew.NETINFO_ITEM(board, name)
        board.Add(net)
    return net


def set_nets(board, footprint, nets):
    for pad in footprint.Pads():
        if pad.GetNumber() in nets:
            pad.SetNet(find_net(board, nets[pad.GetNumber()]))


def xy(vector):
    return np.array([vector.x, vector.y], float)


def pad_positions(footprint):
    return {pad.GetNumber(): pad.GetPosition() for pad in footprint.Pads()}


def centre_on_pins(footprint):
    """Move a footprint until the middle of its pins is where its origin was."""
    middle = np.mean([xy(point) for point in pad_positions(footprint).values()], axis=0)
    shift = middle - xy(footprint.GetPosition())
    offset = pcbnew.VECTOR2I(int(shift[0]), int(shift[1]))
    footprint.SetPosition(footprint.GetPosition() - offset)


# ---------------------------------------------------------------- keys
def led_nets(chain_index, chain_length, return_net):
    first, last = chain_index == 0, chain_index == chain_length - 1
    return {
        LED_PINS['VDD']: 'VCC',
        LED_PINS['GND']: 'GND',
        LED_PINS['DIN']: 'RGB_DIN' if first else f'LED_{chain_index}',
        LED_PINS['DOUT']: return_net if last else f'LED_{chain_index + 1}',
    }


def add_key(board, flat_map, key, number, library, socket, label, places, row_net, column_net, led):
    """A key's socket, diode, LED and cap: places has the key-local x, y and rotation of each.

    The socket and the LED are from the board's own library; led: the LED's nets.
    """
    anode = f'Net-(D{number}-A)'
    parts = (
        ('SW', library, socket, label, {'1': row_net, '2': anode}),
        (
            'D',
            f'{KICAD_LIB}/Diode_SMD.pretty',
            'D_SOD-123',
            '1N4148W',
            {'1': column_net, '2': anode},
        ),
        ('L', library, 'SK6812MINI-E_RM_W2', 'SK6812MINI-E', led),
        (
            'C',
            f'{KICAD_LIB}/Capacitor_SMD.pretty',
            'C_0402_1005Metric',
            '100n',
            {'1': 'VCC', '2': 'GND'},
        ),
    )
    for part, folder, name, value, nets in parts:
        x, y, rotation = places[part]
        footprint = load_footprint(folder, name)
        footprint.SetValue(value)
        position = flat_map.key_point(key, x, y)
        rotation += flat_map.key_angle(key)
        place(board, footprint, f'{part}{number}', position, rotation, back=part != 'SW')
        set_nets(board, footprint, nets)


# ---------------------------------------------------------------- silk and keep-outs
def add_silk_text(board, message, position, size, rotation=0):
    """Print text on the back of the board, where the parts are."""
    text = pcbnew.PCB_TEXT(board)
    text.SetText(message)
    text.SetPosition(position)
    text.SetLayer(pcbnew.B_SilkS)
    text.SetTextSize(pcbnew.VECTOR2I(mm(size), mm(size)))
    text.SetTextThickness(mm(size * 0.15))
    text.SetTextAngleDegrees(rotation)
    text.SetMirrored(True)
    board.Add(text)


def mark_pin1(board, pads, distance):
    """Print a "1" next to pin 1."""
    away = pads['1'] - pads['3']
    scale = distance / max(to_mm(away.EuclideanNorm()), 1e-6)
    offset = pcbnew.VECTOR2I(int(away.x * scale), int(away.y * scale))
    add_silk_text(board, '1', pads['1'] + offset, 1.0)


def add_keepout(board, name, points, allow_tracks=False):
    """Keep vias and copper areas out of a region, and, unless allowed, tracks and parts too."""
    zone = pcbnew.ZONE(board)
    zone.SetIsRuleArea(True)
    layers = pcbnew.LSET()
    layers.AddLayer(pcbnew.F_Cu)
    layers.AddLayer(pcbnew.B_Cu)
    zone.SetLayerSet(layers)
    zone.SetDoNotAllowTracks(not allow_tracks)
    zone.SetDoNotAllowVias(True)
    zone.SetDoNotAllowPads(not allow_tracks)
    zone.SetDoNotAllowZoneFills(True)
    zone.SetDoNotAllowFootprints(not allow_tracks)
    zone.SetZoneName(name)
    outline = zone.Outline()
    outline.NewOutline()
    for point in points:
        outline.Append(point)
    board.Add(zone)


def add_lip_keepouts(board, flat_map, lips):
    for lip in lips:
        points = [flat_map.point(x, y) for x, y in lip['keep']]
        add_keepout(board, f"LIP_{lip['key']}_{lip['end']}", points)


def save(board, project, folder, name):
    path = os.path.join(folder, name + '.kicad_pcb')
    pcbnew.SaveBoard(path, board)
    project['meta']['filename'] = name + '.kicad_pro'
    with open(os.path.join(folder, name + '.kicad_pro'), 'w') as f:
        json.dump(project, f, indent=2)
    print('wrote', path)
