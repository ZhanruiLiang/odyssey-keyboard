"""Passes a board between KiCad and the router (run with KiCad's python, as it needs pcbnew).

    python3 kicad_io.py export board.kicad_pcb board.json     # what the router must know
    python3 kicad_io.py import board.kicad_pcb routes.json    # draw what the router found, save

The router (route_pf.py, which explains the words pad, net, track and via) needs shapely, which
KiCad's python does not have. So export writes the board's outline, pads, holes and no-copper
areas to a file for it, and import replaces all tracks and vias of the board by those in the file
that the router writes. Lengths are in mm.

board.json:   outline  polygons, each with an outer ring and the rings of its holes
              pads     their net, position, and the copper shape on each side (F front, B back)
              npth     holes without copper in them (screws, switch pegs): x, y, radius
              keepout  outlines of areas without any copper
              novia    outlines of areas with tracks but no vias
routes.json:  tracks   x0, y0, x1, y1, width, side (F / B), net
              vias     x, y, diameter, hole diameter, net
"""

import json
import sys

import pcbnew

to_mm = pcbnew.ToMM
from_mm = pcbnew.FromMM

LAYERS = {'F': pcbnew.F_Cu, 'B': pcbnew.B_Cu}

# mm
ARC_ERROR = 0.01
MIN_VIA_SPACING = 0.62  # of one net, centre to centre: hole-to-hole rule, with a margin
POWER_NETS = ('VCC', 'GND')
POWER_WIDTH = 0.3
SIGNAL_WIDTH = 0.2


def to_board(x, y):
    return pcbnew.VECTOR2I(from_mm(x), from_mm(y))


# ---------------------------------------------------------------- export
def points_of(chain):
    points = [chain.CPoint(i) for i in range(chain.PointCount())]
    return [(to_mm(point.x), to_mm(point.y)) for point in points]


def rings_of(polygons):
    return [
        {
            'outer': points_of(polygons.Outline(i)),
            'holes': [points_of(polygons.Hole(i, k)) for k in range(polygons.HoleCount(i))],
        }
        for i in range(polygons.OutlineCount())
    ]


def board_outline(board):
    polygons = pcbnew.SHAPE_POLY_SET()
    board.GetBoardPolygonOutlines(polygons, False)
    return rings_of(polygons)


def rule_areas(board):
    """The outlines of the areas without any copper (the lips) and of those that only bar vias (the
    neck and arm)."""
    keepouts, via_keepouts = [], []
    for zone in board.Zones():
        if zone.GetIsRuleArea():
            outlines = [ring['outer'] for ring in rings_of(zone.Outline())]
            if zone.GetDoNotAllowTracks():
                keepouts += outlines
            elif zone.GetDoNotAllowVias():
                via_keepouts += outlines
    return keepouts, via_keepouts


def unplated_hole(pad):
    position = pad.GetPosition()
    return to_mm(position.x), to_mm(position.y), to_mm(pad.GetDrillSize().x) / 2


def pad_entry(footprint, pad):
    position = pad.GetPosition()
    layers = {}
    for name, layer in LAYERS.items():
        if pad.IsOnLayer(layer):
            shape = pcbnew.SHAPE_POLY_SET()
            pad.TransformShapeToPolygon(shape, layer, 0, from_mm(ARC_ERROR), pcbnew.ERROR_INSIDE)
            layers[name] = rings_of(shape)
    return {
        'ref': footprint.GetReference(),
        'num': pad.GetNumber(),
        'net': pad.GetNetname(),
        'x': to_mm(position.x),
        'y': to_mm(position.y),
        'tht': pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH,
        'layers': layers,
    }


def export_board(board_path, json_path):
    board = pcbnew.LoadBoard(board_path)
    pads, holes = [], []
    for footprint in board.GetFootprints():
        for pad in footprint.Pads():
            if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                holes.append(unplated_hole(pad))
            else:
                pads.append(pad_entry(footprint, pad))
    keepouts, via_keepouts = rule_areas(board)
    data = {
        'outline': board_outline(board),
        'pads': pads,
        'npth': holes,
        'keepout': keepouts,
        'novia': via_keepouts,
    }
    with open(json_path, 'w') as json_file:
        json.dump(data, json_file)
    print(
        f'exported {len(pads)} pads, {len(holes)} NPTH, {len(keepouts)} keep-outs, '
        f'{len(via_keepouts)} via keep-outs'
    )


# ---------------------------------------------------------------- import
def square_distance(x0, y0, x1, y1):
    return (x0 - x1) ** 2 + (y0 - y1) ** 2


def via_clusters(vias):
    """Group the vias that are linked by same-net neighbours too close to each other."""

    def too_close(a, b):
        return a[4] == b[4] and square_distance(*a[:2], *b[:2]) < MIN_VIA_SPACING**2

    clusters = []
    ungrouped = list(vias)
    while ungrouped:
        cluster = [ungrouped.pop(0)]
        for via in cluster:  # grows meanwhile
            cluster += [other for other in ungrouped if too_close(via, other)]
            ungrouped = [other for other in ungrouped if not too_close(via, other)]
        clusters.append(cluster)
    return clusters


def merge_close_vias(vias):
    """repair.py can leave vias of one net closer than the hole-to-hole rule. Keep the one nearest
    the centre of each cluster and connect the places of the others to it on both layers; those
    tracks lie inside the pads of the vias. Returns the kept vias and the added tracks."""
    kept, bridges = [], []
    for cluster in via_clusters(vias):
        x = sum(via[0] for via in cluster) / len(cluster)
        y = sum(via[1] for via in cluster) / len(cluster)
        centre = min(cluster, key=lambda via: square_distance(*via[:2], x, y))
        kept.append(centre)
        for via in cluster:
            if via is not centre:
                net = via[4]
                width = POWER_WIDTH if net in POWER_NETS else SIGNAL_WIDTH
                bridges += [[*via[:2], *centre[:2], width, layer, net] for layer in LAYERS]
    if len(kept) < len(vias):
        print(f'merged {len(vias) - len(kept)} clustered same-net vias')
    return kept, bridges


def add_track(board, x0, y0, x1, y1, width, layer, net):
    track = pcbnew.PCB_TRACK(board)
    track.SetStart(to_board(x0, y0))
    track.SetEnd(to_board(x1, y1))
    track.SetWidth(from_mm(width))
    track.SetLayer(LAYERS[layer])
    track.SetNet(board.FindNet(net))
    board.Add(track)


def add_via(board, x, y, diameter, drill, net):
    via = pcbnew.PCB_VIA(board)
    via.SetPosition(to_board(x, y))
    via.SetWidth(from_mm(diameter))
    via.SetDrill(from_mm(drill))
    via.SetNet(board.FindNet(net))
    board.Add(via)


def import_routes(board_path, routes_path):
    board = pcbnew.LoadBoard(board_path)
    for track in list(board.GetTracks()):
        board.Remove(track)
    with open(routes_path) as routes_file:
        routes = json.load(routes_file)
    vias, bridges = merge_close_vias(routes['vias'])
    tracks = routes['tracks'] + bridges
    for track in tracks:
        add_track(board, *track)
    for via in vias:
        add_via(board, *via)
    pcbnew.SaveBoard(board_path, board)
    print(f'imported {len(tracks)} tracks, {len(vias)} vias')


if __name__ == '__main__':
    command = {'export': export_board, 'import': import_routes}[sys.argv[1]]
    command(sys.argv[2], sys.argv[3])
