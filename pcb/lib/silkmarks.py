"""Print marks on the key boards that show which way round to solder the diodes and LEDs. Runs in
KiCad's python.

The pieces of board are too small for the usual printed outlines, so each part gets only a small
mark: the first of the shapes in DIODE_MARKS or LED_MARKS that fits.

A diode's mark is on its cathode's side (pad 1). If it only fits under the diode, it is hidden once
the diode is soldered. An LED's mark is at its GND pad. That is the corner that is cut off on the
LED itself (OPSCO datasheet, rev. 04, p. 4); KiCad's own footprint marks pad 1 instead.
"""

import math

import pcbnew

# mm
PAD_GAP = 0.15  # to pads and the board's edge
SILK_GAP = 0.10  # to anything else printed
LINE_WIDTH = 0.15
POLYGON_WIDTH = 0.10
ARC_ERROR = 0.005

# pad positions in the footprints
DIODE_PADS = {'1': (-1.65, 0.0), '2': (1.65, 0.0)}
LED_PADS = {'1': (-2.8, 0.75), '2': (-2.8, -0.75), '3': (2.8, -0.75), '4': (2.8, 0.75)}
LED_GND_PAD = '3'

SILK_LAYERS = (pcbnew.F_SilkS, pcbnew.B_SilkS)


def at_gnd(x, y):
    """A point drawn for a pad at the upper right, moved to the GND pad's corner."""
    pad_x, pad_y = LED_PADS[LED_GND_PAD]
    return math.copysign(1.0, pad_x) * x, math.copysign(1.0, pad_y) * y


GND_BRACKET = [
    (at_gnd(3.85, 0.60), at_gnd(3.85, 2.05)),
    (at_gnd(3.85, 2.05), at_gnd(2.40, 2.05)),
]
GND_TRIANGLE = (at_gnd(2.725, 1.45), at_gnd(2.575, 1.65), at_gnd(2.875, 1.65))
GND_DOT = (at_gnd(3.95, 1.55), at_gnd(3.95, 1.56))

# (name, shapes): two points make a line, more a filled polygon
DIODE_MARKS = [
    ('cathode bar', [((-2.40, -0.90), (-2.40, 0.90))]),
    ('short cathode bar', [((-2.40, -0.55), (-2.40, 0.55))]),
    (
        'diode symbol beside body',
        [((-0.25, 1.05), (-0.25, 1.65), (-0.80, 1.35)), ((-0.88, 1.05), (-0.88, 1.65))],
    ),
    (
        'diode symbol beside body (other side)',
        [((-0.25, -1.05), (-0.25, -1.65), (-0.80, -1.35)), ((-0.88, -1.05), (-0.88, -1.65))],
    ),
    ('bar between pads (under body)', [((-0.85, -0.50), (-0.85, 0.50))]),
]
LED_MARKS = [
    ('GND corner bracket + triangle', GND_BRACKET + [GND_TRIANGLE]),
    ('GND corner bracket', GND_BRACKET),
    ('GND triangle', [GND_TRIANGLE]),
    ('GND dot', [GND_DOT]),
]


def mm(v):
    return pcbnew.FromMM(v)


def to_board(footprint, x, y):
    """From a point on a footprint (mm) to the board. Footprints on the back are mirrored in y."""
    if footprint.IsFlipped():
        y = -y
    angle = math.radians(footprint.GetOrientationDegrees())
    c, s = math.cos(angle), math.sin(angle)
    origin = footprint.GetPosition()
    # in KiCad y points down, and positive angles turn counter-clockwise
    return pcbnew.VECTOR2I(origin.x + mm(x * c + y * s), origin.y + mm(-x * s + y * c))


def check_transform(footprint, library_pads):
    for pad in footprint.Pads():
        expected = to_board(footprint, *library_pads[pad.GetNumber()])
        if (expected - pad.GetPosition()).EuclideanNorm() > mm(0.002):
            raise RuntimeError(
                f'{footprint.GetReference()}: transform mismatch on pad {pad.GetNumber()}'
            )


def make_shapes(footprint, mark, layer):
    shapes = []
    for points in mark:
        points = [to_board(footprint, *point) for point in points]
        shape = pcbnew.PCB_SHAPE(footprint)
        if len(points) == 2:
            shape.SetShape(pcbnew.SHAPE_T_SEGMENT)
            shape.SetStart(points[0])
            shape.SetEnd(points[1])
            shape.SetWidth(mm(LINE_WIDTH))
        else:
            shape.SetShape(pcbnew.SHAPE_T_POLY)
            shape.SetPolyPoints(points)
            shape.SetFilled(True)
            shape.SetWidth(mm(POLYGON_WIDTH))
        shape.SetLayer(layer)
        shapes.append(shape)
    return shapes


def add_polygon(polygons, item, layer, gap=0):
    """Add the area of an item, with a gap (mm) around it."""
    item.TransformShapeToPolygon(polygons, layer, mm(gap), mm(ARC_ERROR), pcbnew.ERROR_OUTSIDE)


def polygon_of(item, layer, gap):
    polygons = pcbnew.SHAPE_POLY_SET()
    add_polygon(polygons, item, layer, gap)
    return polygons


def overlap(a, b):
    common = pcbnew.SHAPE_POLY_SET(a)
    common.BooleanIntersection(b)
    return common.OutlineCount() > 0


def sticks_out(a, b):
    """Is any of a outside b?"""
    rest = pcbnew.SHAPE_POLY_SET(a)
    rest.BooleanSubtract(b)
    return rest.OutlineCount() > 0


class Obstacles:
    """What a mark must not touch: pads, other marks, other parts, and the board's edge."""

    def __init__(self, board):
        self.board = board
        self.outline = pcbnew.SHAPE_POLY_SET()
        board.GetBoardPolygonOutlines(self.outline, False)
        # by silk layer
        self.pads = {
            pcbnew.F_SilkS: self.pads_on(pcbnew.F_Cu, pcbnew.F_Mask),
            pcbnew.B_SilkS: self.pads_on(pcbnew.B_Cu, pcbnew.B_Mask),
        }
        self.courtyard = {pcbnew.F_SilkS: pcbnew.F_CrtYd, pcbnew.B_SilkS: pcbnew.B_CrtYd}

    def pads_on(self, *layers):
        polygons = pcbnew.SHAPE_POLY_SET()
        for footprint in self.board.GetFootprints():
            for pad in footprint.Pads():
                for layer in layers:
                    if pad.IsOnLayer(layer):
                        add_polygon(polygons, pad, layer)
        polygons.Simplify()
        return polygons

    def others(self, footprint):
        reference = footprint.GetReference()
        return [f for f in self.board.GetFootprints() if f.GetReference() != reference]

    def other_silk(self, footprint, layer):
        items = list(self.board.GetDrawings())
        for other in self.others(footprint):
            items += other.GraphicalItems()
        polygons = pcbnew.SHAPE_POLY_SET()
        for item in items:
            if item.GetLayer() == layer:
                add_polygon(polygons, item, layer)
        return polygons

    def part_above(self, footprint, shape, layer):
        """The other part that the shape would be under, or None."""
        polygon = polygon_of(shape, layer, 0)
        for other in self.others(footprint):
            courtyard = other.GetCourtyard(self.courtyard[layer])
            if courtyard.OutlineCount() and overlap(polygon, courtyard):
                break
        else:
            other = None
        return other

    def conflict(self, footprint, shape, layer):
        """What the shape would touch, or None."""
        with_gap = polygon_of(shape, layer, PAD_GAP)
        if overlap(with_gap, self.pads[layer]):
            result = 'pad'
        elif sticks_out(with_gap, self.outline):
            result = 'edge'
        elif overlap(polygon_of(shape, layer, SILK_GAP), self.other_silk(footprint, layer)):
            result = 'silk'
        else:
            part = self.part_above(footprint, shape, layer)
            result = 'under ' + part.GetReference() if part else None
        return result

    def first_conflict(self, footprint, shapes, layer):
        conflicts = (self.conflict(footprint, shape, layer) for shape in shapes)
        return next(filter(None, conflicts), None)


def has_mark(footprint):
    return any(
        item.GetLayer() in SILK_LAYERS and item.GetClass() == 'PCB_SHAPE'
        for item in footprint.GraphicalItems()
    )


def add_first_fitting(footprint, marks, obstacles, log):
    """Mark a part with the first mark that fits. Returns its name."""
    layer = pcbnew.B_SilkS if footprint.IsFlipped() else pcbnew.F_SilkS
    reasons = []
    for name, mark in marks:
        shapes = make_shapes(footprint, mark, layer)
        conflict = obstacles.first_conflict(footprint, shapes, layer)
        if conflict is None:
            for shape in shapes:
                footprint.Add(shape)
            break
        reasons.append(f'{name}: {conflict}')
    else:
        name = 'NONE FITS'
        log(f'  {footprint.GetReference()}: no mark fits ({"; ".join(reasons)})')
    return name


def add_marks(board, log=print):
    """Mark every diode and LED that has no mark yet. Returns {'D' or 'L': {name of the mark:
    count}}.
    """
    obstacles = Obstacles(board)
    kinds = {'D': (DIODE_PADS, DIODE_MARKS), 'L': (LED_PADS, LED_MARKS)}
    stats = {kind: {} for kind in kinds}
    for footprint in sorted(board.GetFootprints(), key=lambda f: f.GetReference()):
        reference = footprint.GetReference()
        kind = reference[:1]
        if kind in kinds and reference[1:].isdigit():
            library_pads, marks = kinds[kind]
            if has_mark(footprint):
                result = 'existing footprint silk'
            else:
                check_transform(footprint, library_pads)
                result = add_first_fitting(footprint, marks, obstacles, log)
            stats[kind][result] = stats[kind].get(result, 0) + 1
    return stats
