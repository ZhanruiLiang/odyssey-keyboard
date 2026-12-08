"""gen_controller.py: make the controller boards. Runs in KiCad's python.

    python3 gen_controller.py [left] [right]  -> {left/controller_L,right/controller_R}.kicad_pcb
    python3 gen_controller.py pour <pcb>      fill the free area with ground copper, after routing

The board holds the nice!nano, a power switch, a reset button, sockets for the battery (J7) and for
a power switch in the case (J8), and three flat-cable connectors: to the key-well board (16 pins),
to the thumb board (10) and for add-ons (8). Next to each is a pin header with the same connections.

Based on a controller board licensed under CC BY 4.0 (see LICENSE).
"""

import json
import math
import os
import sys

import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
KICAD_LIB = '/app/extensions/Library/footprints'
KICAD_3D = '${KICAD10_3DMODEL_DIR}'
HDGC_LIB = os.path.join(HERE, 'lib', 'HDGC.pretty')
HDGC_3D = '${KIPRJMOD}/../lib/HDGC.3dshapes'
NANO_3D = '${KIPRJMOD}/../lib/nice_nano_v2.wrl'

SIDES = ('left', 'right')
RIGHT_ANGLES = (0, 90, 180, 270)

# ---------------------------------------------------------------- nets
# The key matrix: lines for columns c0 (outer) to c6 (inner), and for rows r0 to r6. Rows r5 and r6 are
# the lower and upper thumb row. See firmware/CROSSCHECK.md.
COLUMN_NETS = ['COL_0', 'COL_1', 'COL_2', 'COL_3', 'COL_4', 'COL_5', 'COL_6']
ROW_NETS = ['ROW_0', 'ROW_1', 'ROW_2', 'ROW_3', 'ROW_4', 'ROW_5', 'ROW_6']

# Pins 5 to 16 of the key-well connector. They must match WELL_PINS in pcb/well/gen_well.py.
WELL_MATRIX = ['c0', 'c1', 'c2', 'r4', 'r3', 'r2', 'r1', 'r0', 'c3', 'c4', 'c5', 'c6']
# Pins 6 to 10 of the thumb connector. They must match THUMB_PINS in pcb/thumbs/gen_thumbs.py.
THUMB_MATRIX = ['r6', 'r5', 'c3', 'c4', 'c5']

# the nice!nano's pins: 1 to 12 down one side, 13 to 24 up the other
NANO_PINS = {
    1: 'D1',
    2: 'D0',
    3: 'GND',
    4: 'GND',
    5: 'D2',
    6: 'D3',
    7: 'D4',
    8: 'D5',
    9: 'D6',
    10: 'D7',
    11: 'D8',
    12: 'D9',
    13: 'D10',
    14: 'D16',
    15: 'D14',
    16: 'D15',
    17: 'D18',
    18: 'D19',
    19: 'D20',
    20: 'D21',
    21: 'VCC',
    22: 'RST',
    23: 'GND',
    24: 'B+',
}
NANO_POWER = ('GND', 'VCC', 'B+', 'RST')

# What each pin is for, the same on both halves. The chip's maker recommends the pins marked * for
# slow signals only, so they all go to the key matrix. Fast signals use P0.06, P0.08, P0.17 and
# P0.20.
NANO_ROLES = {
    13: 'c0',  # P0.09 *
    14: 'c1',  # P0.10 *
    15: 'c2',  # P1.11 *
    16: 'c3',  # P1.13 *
    17: 'c4',  # P1.15 *
    18: 'c5',  # P0.02 *
    19: 'c6',  # P0.29 *
    20: 'r0',  # P0.31 *
    12: 'r1',  # P1.06 *
    11: 'r2',  # P1.04 *
    10: 'r3',  # P0.11
    9: 'r4',  # P1.00
    8: 'r5',  # P0.24
    7: 'r6',  # P0.22
    1: 'RGB_DIN',  # P0.06
    2: 'ADD_IO1',  # P0.08
    5: 'ADD_IO2',  # P0.17
    6: 'ADD_IO3',  # P0.20
}

# ---------------------------------------------------------------- placement
# mm: x from the outer edge, y from the top
WIDTH, HEIGHT = 45.0, 86.0
CORNER_RADIUS = 1.5
# where the boards are on the KiCad page
PAGE_X = {'left': 100.0, 'right': 155.0}
PAGE_Y = 50.0

# the middle of each part
LAYOUT = {
    'nano': (11.5, 29.0),  # covers x 2.6 to 20.4, y 12.5 to 45.5
    'addon': (41.2, 12.5),
    'addon_header': (31.0, 12.5),
    'well': (41.2, 52.0),
    'well_header': (31.5, 52.0),
    'thumb': (21.0, 77.0),
    'thumb_header': (21.0, 83.1),
    'hole': (40.4, 28.0),
    'reset': (23.0, 58.5),
    'power': (8.0, 58.5),
    'battery': (16.0, 67.0),
    'power_button': (8.5, 50.5),
    'label': (6.2, 70.6),
}

# pin count, names of connector and header, direction of the pin rows, printed label
CONNECTORS = {
    'addon': (8, 'J1', 'J2', 'y', 'ADD-ON'),
    'well': (16, 'J3', 'J4', 'y', 'KEY WELL'),
    'thumb': (10, 'J5', 'J6', 'x', 'THUMBS'),
}

# Where pin 1 of each connector is. Pin 1 is the LED data line on every board. For J3 and J5 the end
# follows from how the cables lie in the case.
PIN1_END = {
    'left': {'addon': 'top', 'well': 'top', 'thumb': 'inner'},
    'right': {'addon': 'bottom', 'well': 'top', 'thumb': 'outer'},
}

mm = pcbnew.FromMM


def point(x, y):
    return pcbnew.VECTOR2I(mm(x), mm(y))


def role_net(role):
    kind, number = role[0], role[1:]
    if kind == 'c' and number.isdigit():
        net = COLUMN_NETS[int(number)]
    elif kind == 'r' and number.isdigit():
        net = ROW_NETS[int(number)]
    else:
        net = role
    return net


def connector_nets():
    """The lines on each connector, from pin 1 on. All start with LED data, ground and power."""
    matrix = [role_net(role) for role in WELL_MATRIX]
    thumb_matrix = [role_net(role) for role in THUMB_MATRIX]
    # the LED data goes from the nano to the thumb board, the key-well board, then the add-on
    # connector
    return {
        'thumb': ['RGB_DIN', 'GND', 'VCC', 'THUMB_RET', 'T_SPARE', *thumb_matrix],
        'well': ['THUMB_RET', 'GND', 'VCC', 'WELL_RET', *matrix],
        'addon': ['WELL_RET', 'GND', 'VCC', 'A_SPARE2', 'A_SPARE1', 'ADD_IO3', 'ADD_IO2', 'ADD_IO1'],
    }


# ---------------------------------------------------------------- footprints
def load_footprint(library, name):
    footprint = pcbnew.FootprintLoad(library, name)
    if footprint is None:
        raise RuntimeError(f'footprint {name} not found in {library}')
    return footprint


def load_kicad(library, name):
    return load_footprint(f'{KICAD_LIB}/{library}.pretty', name)


def add_model(footprint, path, offset=(0.0, 0.0, 0.0)):
    model = pcbnew.FP_3DMODEL()
    model.m_Filename = path
    model.m_Offset = pcbnew.VECTOR3D(*offset)
    footprint.Add3DModel(model)


def set_model(footprint, path):
    footprint.Models().clear()
    add_model(footprint, path)


def load_hdgc(pin_count):
    """A flat-cable connector. Points its 3D model to lib/HDGC.3dshapes."""
    name = f'FPC-TH_{pin_count}P-P1.00_HDGC_1.0-B-{pin_count}P'
    footprint = load_footprint(HDGC_LIB, name)
    footprint.SetFPID(pcbnew.LIB_ID('HDGC', name))
    footprint.SetValue(f'HDGC 1.0-B-{pin_count}P')
    models = []
    for model in footprint.Models():  # these are copies, so changing them has no effect
        offset = model.m_Offset
        models.append((os.path.basename(model.m_Filename), (offset.x, offset.y, offset.z)))
    footprint.Models().clear()
    for file_name, offset in models:
        add_model(footprint, f'{HDGC_3D}/{file_name}', offset)
    return footprint


def load_header(pin_count):
    rows = pin_count // 2
    name = f'PinHeader_2x{rows:02d}_P2.54mm_Vertical'
    footprint = load_kicad('Connector_PinHeader_2.54mm', name)
    footprint.SetValue(f'2x{rows} 2.54 mm')
    set_model(footprint, f'{KICAD_3D}/Connector_PinHeader_2.54mm.3dshapes/{name}.step')
    return footprint


def draw_polygon(footprint, layer, points, width=0.12):
    for start, end in zip(points, points[1:] + points[:1]):
        line = pcbnew.PCB_SHAPE(footprint, pcbnew.SHAPE_T_SEGMENT)
        line.SetStart(point(*start))
        line.SetEnd(point(*end))
        line.SetLayer(layer)
        line.SetWidth(mm(width))
        footprint.Add(line)


def draw_rectangle(footprint, layer, x, y0, y1, width=0.12):
    draw_polygon(footprint, layer, [(-x, y0), (x, y0), (x, y1), (-x, y1)], width)


def add_nano_pin(footprint, number):
    """One pin of the controller module: its hole and its label. Pins 1 to 12 run down the left row, 13 to
    24 up the right one.
    """
    left = number <= 12
    place_in_row = number - 1 if left else 24 - number
    y = -13.97 + place_in_row * 2.54

    pad = pcbnew.PAD(footprint)
    pad.SetNumber(str(number))
    pad.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
    pad.SetLayerSet(pcbnew.PAD.PTHMask())
    shape = pcbnew.PAD_SHAPE_RECT if number == 1 else pcbnew.PAD_SHAPE_CIRCLE
    pad.SetShape(pcbnew.F_Cu, shape)
    pad.SetSize(pcbnew.F_Cu, point(1.75, 1.75))
    pad.SetDrillSize(point(1.1, 1.1))
    pad.SetPosition(point(-7.62 if left else 7.62, y))
    footprint.Add(pad)

    label = pcbnew.PCB_TEXT(footprint)
    label.SetText(NANO_PINS[number])
    label.SetLayer(pcbnew.F_SilkS)
    label.SetTextSize(point(0.8, 0.8))
    label.SetTextThickness(mm(0.12))
    label.SetPosition(point(-5.5 if left else 5.5, y))
    footprint.Add(label)


def make_nano():
    """The footprint of a nice!nano. Its USB port is at -y."""
    footprint = pcbnew.FOOTPRINT(None)
    footprint.SetFPID(pcbnew.LIB_ID('controller', 'nice_nano_v2'))
    footprint.SetValue('nice!nano v2')
    for number in NANO_PINS:
        add_nano_pin(footprint, number)
    draw_rectangle(footprint, pcbnew.F_SilkS, 8.89, -16.5, 16.5)
    draw_rectangle(footprint, pcbnew.F_SilkS, 4.5, -16.2, -14.8)  # USB
    draw_rectangle(footprint, pcbnew.F_Fab, 8.89, -16.5, 16.5, 0.1)
    draw_rectangle(footprint, pcbnew.F_CrtYd, 9.15, -16.75, 16.75, 0.05)
    return footprint


# ---------------------------------------------------------------- pad geometry
def pad_xy(footprint, number):
    """Position of a pad, in mm."""
    for pad in footprint.Pads():
        if pad.GetNumber() == str(number):
            position = pad.GetPosition()
            break
    else:
        raise KeyError(number)
    return pcbnew.ToMM(position.x), pcbnew.ToMM(position.y)


def pin_vector(footprint, start, end):
    (x0, y0), (x1, y1) = pad_xy(footprint, start), pad_xy(footprint, end)
    return x1 - x0, y1 - y0


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def runs_along(vector, axis):
    x, y = vector
    return (axis == 'y') == (abs(y) > abs(x))


def turn_until(footprint, fits):
    """Turn a footprint in steps of 90 degrees until fits() is true."""
    for angle in RIGHT_ANGLES:
        footprint.SetOrientationDegrees(angle)
        if fits():
            break
    else:
        raise RuntimeError(f'{footprint.GetReference()}: no orientation fits')


def centre_pins(footprint, x, y):
    """Move a footprint until the middle of its pins is at (x, y)."""
    count = len(footprint.Pads())
    pins = [pad_xy(footprint, number) for number in range(1, count + 1)]
    middle_x = sum(pin[0] for pin in pins) / count
    middle_y = sum(pin[1] for pin in pins) / count
    footprint.SetPosition(point(x - middle_x, y - middle_y))


# ---------------------------------------------------------------- the board
class ControllerBoard:
    def __init__(self, side):
        self.side = side
        self.inward = 1 if side == 'left' else -1  # direction of the inner edge on the KiCad page
        self.board = pcbnew.BOARD()
        self.nets = {}

    def to_page(self, name):
        """Where on the KiCad page a part in LAYOUT is, in mm."""
        x, y = LAYOUT[name]
        if self.side == 'left':
            page_x = PAGE_X['left'] + x
        else:
            page_x = PAGE_X['right'] + WIDTH - x
        return page_x, PAGE_Y + y

    def net(self, name):
        if name not in self.nets:
            self.nets[name] = pcbnew.NETINFO_ITEM(self.board, name)
            self.board.Add(self.nets[name])
        return self.nets[name]

    def set_nets(self, footprint, nets):
        """Connect pads. nets: {pad number: net}."""
        for pad in footprint.Pads():
            number = int(pad.GetNumber())
            if number in nets:
                pad.SetNet(self.net(nets[number]))

    def place(self, footprint, reference, x, y, rotation=0.0, back=True):
        footprint.SetReference(reference)
        self.board.Add(footprint)
        footprint.SetOrientationDegrees(0)
        footprint.SetPosition(point(x, y))
        if back:
            footprint.Flip(footprint.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        footprint.SetOrientationDegrees(rotation)
        footprint.Reference().SetVisible(False)
        footprint.Value().SetVisible(False)
        return footprint

    def add_text(self, message, x, y, size, rotation=0):
        """Print text on the back, where the parts are."""
        text = pcbnew.PCB_TEXT(self.board)
        text.SetText(message)
        text.SetLayer(pcbnew.B_SilkS)
        text.SetMirrored(True)
        text.SetTextSize(point(size, size))
        text.SetTextThickness(mm(max(0.12, size * 0.15)))
        text.SetPosition(point(x, y))
        text.SetTextAngleDegrees(rotation)
        self.board.Add(text)

    # ---- parts
    def add_nano(self):
        x, y = self.to_page('nano')
        nano = self.place(make_nano(), 'U1', x, y, 180)
        set_model(nano, NANO_3D)
        if min(pad_xy(nano, 1)[1], pad_xy(nano, 24)[1]) > y - 10:
            raise RuntimeError('nice!nano USB end is not at the top')
        nets = {number: role_net(role) for number, role in NANO_ROLES.items()}
        nets.update({number: pin for number, pin in NANO_PINS.items() if pin in NANO_POWER})
        self.set_nets(nano, nets)

    def add_hdgc(self, name):
        pin_count, reference, _, axis, _ = CONNECTORS[name]
        towards_end = {
            'top': (0, -1),
            'bottom': (0, 1),
            'outer': (-self.inward, 0),
            'inner': (self.inward, 0),
        }[PIN1_END[self.side][name]]
        hdgc = self.place(load_hdgc(pin_count), reference, 0, 0)

        def fits():
            to_pin1 = pin_vector(hdgc, pin_count, 1)
            return runs_along(to_pin1, axis) and dot(to_pin1, towards_end) > 0

        turn_until(hdgc, fits)
        centre_pins(hdgc, *self.to_page(name))
        return hdgc

    def add_header(self, name, hdgc):
        """Add the pin header of a connector, with pin 1 at the same end."""
        pin_count, _, reference, axis, _ = CONNECTORS[name]
        header = self.place(load_header(pin_count), reference, 0, 0)

        def fits():
            along = pin_vector(header, 1, pin_count - 1)
            same_end = dot(along, pin_vector(hdgc, 1, pin_count - 1)) > 0
            same_side = dot(pin_vector(header, 1, 2), pin_vector(hdgc, 1, 2)) > 0
            return same_end and same_side and runs_along(along, axis)

        turn_until(header, fits)
        centre_pins(header, *self.to_page(name + '_header'))
        return header

    def mark_pin1(self, footprint, pin_count, distance):
        """Print a "1" next to pin 1."""
        x1, y1 = pad_xy(footprint, 1)
        dx, dy = pin_vector(footprint, pin_count - 1, 1)
        length = math.sqrt(dx**2 + dy**2)
        self.add_text('1', x1 + distance * dx / length, y1 + distance * dy / length, 0.8)

    def label_connector(self, name):
        _, reference, header_reference, axis, label = CONNECTORS[name]
        x, y = self.to_page(name)
        text = f'{label} {reference}/{header_reference}'
        if axis == 'y':  # between the connector and its header
            header_x, _ = self.to_page(name + '_header')
            x = (x + header_x) / 2 + 0.4 * self.inward
            self.add_text(text, x, y, 0.8, 90 * self.inward)
        else:
            self.add_text(text, x, y - 4.3, 0.8)

    def add_connector(self, name, nets):
        pin_count = CONNECTORS[name][0]
        hdgc = self.add_hdgc(name)
        header = self.add_header(name, hdgc)
        for footprint in (hdgc, header):
            self.set_nets(footprint, dict(enumerate(nets, 1)))
        if name == 'well':
            # this cable turns a corner, so the mark also says which end pin 1 is; kept off the board's edge
            x1, y1 = pad_xy(hdgc, 1)
            self.add_text('1 BACK', x1 - self.inward, y1 - 2.6, 0.8)
        else:
            self.mark_pin1(hdgc, pin_count, 2.6)
        self.mark_pin1(header, pin_count, 2.3)
        self.label_connector(name)

    def add_reset(self):
        button = load_kicad('Button_Switch_SMD', 'SW_SPST_SKQG_WithoutStem')
        self.place(button, 'SW1', *self.to_page('reset'))
        self.set_nets(button, {1: 'RST', 2: 'GND'})

    def add_power_switch(self):
        """Add the slide switch, a C&K PCM12SMTR. Pin 2 is common, 1 is on, 3 is unused."""
        switch = load_kicad('Button_Switch_SMD', 'SW_SPDT_PCM12')
        self.place(switch, 'SW2', *self.to_page('power'), 180)
        for pad in switch.Pads():  # some pads have no number: they only hold the switch
            if pad.GetNumber() == '2':
                pad.SetNet(self.net('B+'))
            elif pad.GetNumber() == '1':
                pad.SetNet(self.net('BAT+'))

    def add_jst(self, reference, name, nets):
        """Add a JST-PH socket with two pins. Pin 1 is toward the inner edge."""
        jst = load_kicad('Connector_JST', 'JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical')
        self.place(jst, reference, 0, 0)
        pin1_outside = pin_vector(jst, 1, 2)[0] * self.inward >= 0
        jst.SetOrientationDegrees(180 if pin1_outside else 0)
        centre_pins(jst, *self.to_page(name))
        self.set_nets(jst, nets)
        return jst

    def add_parts(self):
        self.add_nano()
        nets = connector_nets()
        for name in CONNECTORS:
            self.add_connector(name, nets[name])
        self.add_reset()
        self.add_power_switch()
        battery = self.add_jst('J7', 'battery', {1: 'BAT+', 2: 'GND'})
        # parallel to the slide switch SW2, so SW2 must be off for this one to work
        self.add_jst('J8', 'power_button', {1: 'BAT+', 2: 'B+'})
        hole = load_kicad('MountingHole', 'MountingHole_3.2mm_M3')
        self.place(hole, 'H1', *self.to_page('hole'), back=False)
        return battery

    # ---- outline and printed text
    def new_edge(self, shape_type):
        edge = pcbnew.PCB_SHAPE(self.board, shape_type)
        edge.SetLayer(pcbnew.Edge_Cuts)
        edge.SetWidth(mm(0.1))
        return edge

    def add_outline(self):
        """The board's edge: four lines and four rounded corners."""
        x0, y0, r = PAGE_X[self.side], PAGE_Y, CORNER_RADIUS
        x1, y1 = x0 + WIDTH, y0 + HEIGHT
        lines = [
            ((x0 + r, y0), (x1 - r, y0)),
            ((x1, y0 + r), (x1, y1 - r)),
            ((x1 - r, y1), (x0 + r, y1)),
            ((x0, y1 - r), (x0, y0 + r)),
        ]
        corners = [  # centre, start
            ((x1 - r, y0 + r), (x1 - r, y0)),
            ((x1 - r, y1 - r), (x1, y1 - r)),
            ((x0 + r, y1 - r), (x0 + r, y1)),
            ((x0 + r, y0 + r), (x0, y0 + r)),
        ]
        for start, end in lines:
            line = self.new_edge(pcbnew.SHAPE_T_SEGMENT)
            line.SetStart(point(*start))
            line.SetEnd(point(*end))
            self.board.Add(line)
        for centre, start in corners:
            arc = self.new_edge(pcbnew.SHAPE_T_ARC)
            arc.SetCenter(point(*centre))
            arc.SetStart(point(*start))
            arc.SetArcAngleAndEnd(pcbnew.EDA_ANGLE(90, pcbnew.DEGREES_T))
            self.board.Add(arc)

    def add_labels(self, battery):
        x, y = self.to_page('label')
        self.add_text(self.side.upper(), x, y, 1.0)
        x, y = self.to_page('reset')
        self.add_text('RST', x, y + 3.6, 0.9)
        for number, sign in ((1, '+'), (2, '-')):
            x, y = pad_xy(battery, number)
            self.add_text(sign, x, y + 4.2, 1.2)
        x, y = self.to_page('power')
        self.add_text('PWR', x + 7.4 * self.inward, y, 0.9)  # toward the inner edge, as J8 is above
        # "+" is the battery, "S" the switched side
        x, y = self.to_page('power_button')
        for mark, inwards in (('+', 4.1), ('S', -4.1)):
            self.add_text(mark, x + inwards * self.inward, y, 0.8)
        self.add_text('BTN', x + 6.6 * self.inward, y, 0.9)

    def save(self):
        path = os.path.join(HERE, self.side, f'controller_{self.side[0].upper()}.kicad_pcb')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.board.SetFileName(path)
        pcbnew.SaveBoard(path, self.board)
        write_project(path)
        print('wrote', path)


def set_design_rules(board):
    settings = board.GetDesignSettings()
    settings.m_MinClearance = mm(0.2)
    settings.m_TrackMinWidth = mm(0.2)
    settings.m_ViasMinSize = mm(0.6)
    settings.m_MinThroughDrill = mm(0.3)
    settings.m_CopperEdgeClearance = mm(0.3)
    net_class = settings.m_NetSettings.GetDefaultNetclass()
    net_class.SetClearance(mm(0.2))
    net_class.SetTrackWidth(mm(0.2))
    net_class.SetViaDiameter(mm(0.6))
    net_class.SetViaDrill(mm(0.3))


def write_project(board_path):
    """Write the .kicad_pro file, with the design rules: about what JLCPCB can make."""
    with open(os.path.join(HERE, 'lib', 'template.kicad_pro')) as f:
        project = json.load(f)
    project['board']['design_settings']['rules'].update(
        min_clearance=0.2,
        min_copper_edge_clearance=0.3,
        min_track_width=0.2,
        min_via_diameter=0.6,
        min_through_hole_diameter=0.3,
        min_hole_clearance=0.25,
    )
    path = board_path.replace('.kicad_pcb', '.kicad_pro')
    project['meta']['filename'] = os.path.basename(path)
    with open(path, 'w') as f:
        json.dump(project, f, indent=2)


def build(side):
    controller = ControllerBoard(side)
    set_design_rules(controller.board)
    battery = controller.add_parts()
    controller.add_outline()
    controller.add_labels(battery)
    controller.save()


# ---------------------------------------------------------------- GND pour
def add_gnd_zone(board, layer):
    zone = pcbnew.ZONE(board)
    zone.SetLayer(layer)
    zone.SetNet(board.FindNet('GND'))
    zone.SetLocalClearance(mm(0.3))
    zone.SetMinThickness(mm(0.25))
    zone.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    zone.SetThermalReliefGap(mm(0.3))
    zone.SetThermalReliefSpokeWidth(mm(0.35))
    zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    box = board.GetBoardEdgesBoundingBox()
    outline = zone.Outline()
    outline.NewOutline()
    outline.Append(box.GetLeft(), box.GetTop())
    outline.Append(box.GetRight(), box.GetTop())
    outline.Append(box.GetRight(), box.GetBottom())
    outline.Append(box.GetLeft(), box.GetBottom())
    board.Add(zone)


def pour(path):
    board = pcbnew.LoadBoard(path)
    for zone in list(board.Zones()):
        board.Delete(zone)
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        add_gnd_zone(board, layer)
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(path, board)
    print('poured', path)


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == 'pour':
        pour(sys.argv[2])
    else:
        for side in sys.argv[1:] or SIDES:
            build(side)
