"""board_box.py OUT.npz: the space in the case for the controller board.

tools/assets.py writes it to case/generator/data/board_box.npz. It holds:
  board    the space seen from above, as a closed outline
  box_z    the heights of its bottom and top
"""

import sys

import numpy as np
from shapely.geometry import Polygon

# mm, in the case
CENTRE, YAW = (71.8, 41.6), -6.0
LENGTH, WIDTH, THICKNESS = 86.0, 32.5, 1.6  # the length is along y, before it is turned by YAW
BOARD_Z, CLEARANCE = 19.5, 1.0  # height of the board's underside; space above it
FLOOR_Z, PLATE_T = 2.0, 2.0


def board_outline():
    a = np.radians(YAW)
    rotation = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    x, y = WIDTH / 2, LENGTH / 2
    corners = np.array([[-x, -y], [x, -y], [x, y], [-x, y]], float)
    return np.array(Polygon(corners @ rotation.T + CENTRE).exterior.coords)


def main():
    board = board_outline()
    box_z = [FLOOR_Z + PLATE_T, BOARD_Z + THICKNESS + CLEARANCE]
    np.savez(sys.argv[1], board=board, box_z=box_z)
    print('board', board.round(3).tolist(), 'box_z', box_z)


if __name__ == '__main__':
    main()
