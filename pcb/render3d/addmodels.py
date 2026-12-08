"""addmodels.py SRC DST: copy a board to pcb/render3d, where its parts' 3D models can be found.

On a key board, adds models of the switch sockets. On a controller board, corrects the models' paths.
"""

import re
import sys

SOCKET_MODEL = '${KIPRJMOD}/../lib/lib3d/Kailh_CPG151101S11.wrl'  # from pcb/render3d
# path in a controller board -> path from pcb/render3d
MODEL_PATHS = {
    '${KIPRJMOD}/../lib/HDGC.3dshapes/': '${KIPRJMOD}/../lib/lib_hdgc/HDGC.3dshapes/',
    '${KIPRJMOD}/../lib/nice_nano_v2.wrl': '${KIPRJMOD}/../controller/lib/nice_nano_v2.wrl',
}
PLACEMENT = '(offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0))'


def closing_bracket(text, start):
    """Position of the bracket that closes the one at `start`."""
    depth = 0
    for i in range(start, len(text)):
        depth += (text[i] == '(') - (text[i] == ')')
        if depth == 0:
            break
    return i


def add_socket_models(board):
    """Add the socket models to the board file's text. Returns the text and how many."""
    pieces, done, count = [], 0, 0
    for match in re.finditer(r'\(footprint "([^"]+)"', board):
        if 'Kailh' in match.group(1):
            start, end = match.start(), closing_bracket(board, match.start())
            footprint = re.sub(r'\(model "[^"]*".*?\n\t\t\)', '', board[start:end], flags=re.S)
            pieces += [
                board[done:start],
                footprint,
                f'\n\t\t(model "{SOCKET_MODEL}" {PLACEMENT})\n\t',
            ]
            done = end
            count += 1
    pieces.append(board[done:])
    return ''.join(pieces), count


def main():
    source, target = sys.argv[1:3]
    with open(source) as f:
        board, count = add_socket_models(f.read())
    for old, new in MODEL_PATHS.items():
        board = board.replace(old, new)
    with open(target, 'w') as f:
        f.write(board)
    print(target, 'socket models added', count)


if __name__ == '__main__':
    main()
