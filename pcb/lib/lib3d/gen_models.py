"""Make a simple 3D model of the Kailh switch socket -> Kailh_CPG151101S11.wrl in this folder.

In mm. y points down on the board, z up from the top of the board.
"""

import os

import trimesh
from shapely.geometry import Polygon

HERE = os.path.dirname(os.path.abspath(__file__))
VRML_UNIT = 2.54  # KiCad takes the units of these models as 0.1 inch

BOARD_BOTTOM = -0.6  # z

# the socket's outline, seen from below
SOCKET_OUTLINE = (
    (-6.5, -0.6),
    (-6.5, -4.5),
    (-4, -7),
    (5.3, -7),
    (5.3, -2.6),
    (-0.4, -2.6),
    (-2.4, -0.6),
)
SOCKET_HEIGHT = 1.85

BLACK = (0.10, 0.10, 0.10)
METAL = (0.80, 0.70, 0.40)


def box(x0, x1, y0, y1, z0, z1):
    mesh = trimesh.creation.box(extents=(x1 - x0, y1 - y0, z1 - z0))
    mesh.apply_translation([(x0 + x1) / 2, -(y0 + y1) / 2, (z0 + z1) / 2])
    return mesh


def cylinder(x, y, radius, z0, z1):
    mesh = trimesh.creation.cylinder(radius=radius, height=z1 - z0, sections=24)
    mesh.apply_translation([x, -y, (z0 + z1) / 2])
    return mesh


def vrml_shape(color, meshes):
    mesh = trimesh.util.concatenate(meshes)
    points = ', '.join('%.4f %.4f %.4f' % tuple(p) for p in mesh.vertices / VRML_UNIT)
    faces = ', '.join('%d %d %d -1' % tuple(face) for face in mesh.faces)
    return [
        'Shape { appearance Appearance { material Material { diffuseColor %.3f %.3f %.3f } }' % color,
        ' geometry IndexedFaceSet { solid FALSE coord Coordinate { point [ ' + points + ' ] }',
        ' coordIndex [ ' + faces + ' ] } }',
    ]


def write_vrml(name, parts):
    """Write the model. parts: (color, meshes)."""
    lines = ['#VRML V2.0 utf8']
    for color, meshes in parts:
        lines += vrml_shape(color, meshes)
    with open(os.path.join(HERE, name + '.wrl'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    print(name)


def write_socket():
    bottom = BOARD_BOTTOM - SOCKET_HEIGHT
    outline = Polygon([(x, -y) for x, y in SOCKET_OUTLINE]).buffer(0)
    body = trimesh.creation.extrude_polygon(outline, SOCKET_HEIGHT)
    body.apply_translation([0, 0, bottom])
    # the round posts that go through the board
    posts = [
        cylinder(2.54, -5.08, 1.45, BOARD_BOTTOM - 0.1, -0.05),
        cylinder(-3.81, -2.54, 1.45, BOARD_BOTTOM - 0.1, -0.05),
    ]
    tabs = [
        box(-8.6, -6.4, -3.6, -1.5, bottom, BOARD_BOTTOM - 0.05),
        box(5.2, 7.3, -6.1, -4.0, bottom, BOARD_BOTTOM - 0.05),
    ]
    write_vrml('Kailh_CPG151101S11', [(BLACK, [body] + posts), (METAL, tabs)])


if __name__ == '__main__':
    write_socket()
