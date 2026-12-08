"""check.py BOARD.kicad_pcb: count the pads that are too close to the edge of a board, or outside
it. Runs in KiCad's python.
"""

import sys

import pcbnew

EDGE_GAP = pcbnew.FromMM(0.2)
DIRECTIONS = ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))


def is_inside(pad, outline):
    """Is this pad well inside the outline?"""
    size = pad.GetSize(pcbnew.F_Cu)
    reach = max(size.x, size.y) // 2 + EDGE_GAP
    centre = pad.GetPosition()
    points = [pcbnew.VECTOR2I(centre.x + dx * reach, centre.y + dy * reach) for dx, dy in DIRECTIONS]
    return all(outline.Contains(point) for point in points)


def main():
    board = pcbnew.LoadBoard(sys.argv[1])
    outline = pcbnew.SHAPE_POLY_SET()
    assert board.GetBoardPolygonOutlines(outline, False)
    outside = 0
    for footprint in board.GetFootprints():
        for pad in footprint.Pads():
            if pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH and not is_inside(pad, outline):
                outside += 1
                centre = pad.GetPosition()
                place = round(pcbnew.ToMM(centre.x), 2), round(pcbnew.ToMM(centre.y), 2)
                print('OFF-BOARD', footprint.GetReference(), pad.GetNumber(), *place)
    print('pads off board or near edge:', outside)


if __name__ == '__main__':
    main()
