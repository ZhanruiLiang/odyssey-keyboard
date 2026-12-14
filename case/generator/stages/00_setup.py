"""Stage 00: imports, settings and the keys, for all the later stages.

The stages build the left half of the case. The right half is its mirror image. Lengths are in mm.
x points to the inner side (the thumbs), y to the back, z up. The desk is z = 0.

Words used in all stages:
  key id        c<column>r<row>: c0 is the little finger's column, r0 the number row. The thumb keys
                are U2 and U3 (upper row), T3, T2 and N (lower row).
  plan          the view from above; a "plan outline" has only x and y
  cap           keycap
  plate         the flat surface around a switch, which the switch clips into. Each key has its own
                and they all tilt differently. The "holder" is the plate with the frame below it.
  opening       a hole in the top of the case for keys: the "main well" for the fingers, and one for
                the thumbs
  lip, rim      the edge of the case around an opening
  step          the wall between two key columns at different heights
  shelf         the flat part of the top between the number row and the thumbs, with the display
  palm          the palm rest, in front of the keys
  skin          the case's top, seen as a layer with a thickness
  flex board    a key's circuit board: thin, and cut so that it bends to follow the keys. An "island"
                is the flat piece of it under one key.

Ways of computing used in all stages:
  key matrix    key['M'] turns a point in a key's own axes (x across the key, y along it, z up from
                the plate) into world coordinates. Its first three columns are the directions of
                those axes, the fourth is the middle of the plate.
  mask          an array of yes / no; values[mask] picks the values where it says yes
  height field  the top is a table of heights, one for each point of a grid of x and y
  smoothstep    a share that goes from 0 to 1 without a corner at either end. Surface a changes into
                b smoothly as a + share * (b - a).
  soft minimum  the lower of two surfaces, with the crease where they cross rounded off
  least squares the surface or curve that breaks a list of wishes ("be flat here", "stay near this
                height") the least
  solids        shapely has the flat shapes, manifold3d (m3) the solids: a + b joins two solids, a - b
                cuts b out of a, a ^ b is what both share, a hull wraps tightly around points

Takes:    from generator.py: SETTINGS, and output_prefix, the path of the case's file without '.stl'
Provides: setting(name, default)       a setting as a number
          data_path(...)               path of a file in data/
          KEYS, KEY                    the keys as a list / by id: dicts with id, M (key-to-world
                                       matrix), u (size)
          THUMB_IDS, NUMBER_ROW_IDS, FRONT_IDS
                                       ids of the thumb keys, the number row, the front key of each
                                       column
          CAP_OUTLINES                 by key id: plan outline of the key's cap with clearance
          CAP_TOP                      height of a cap's top above the plate
          KEY_LIFT                     how much the keys are lifted so that the parts under them clear
                                       the bottom cover (case/source/holders)
          key_to_world, cap_half_size  a key: its points in the world; half sizes of its cap with
                                       clearance
          plate_z                      a plate's height at a plan point
          largest_polygon              the largest polygon of a region
          add_touching                 some regions plus one that touches them
          controller_box               plan of the controller's reserved box
          controller_box_z0, controller_box_z1
                                       its bottom and top
          solid_from_mesh, mesh_from_solid
                                       from triangles to a solid, and back
"""

import json
import os
import sys
import time

import manifold3d as m3
import numpy as np
import shapely
import trimesh
from scipy import sparse
from scipy.interpolate import RectBivariateSpline
from scipy.ndimage import gaussian_filter1d
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
start_time = time.time()


def setting(name, default):
    return float(SETTINGS.get(name, default))


def data_path(*path):
    return os.path.join(HERE, 'data', *path)


# ---------------------------------------------------------------- geometry helpers
def key_to_world(key, points):
    """World positions of points given in a key's own axes (z = 0 is the top of its plate)."""
    return (np.c_[points, np.ones(len(points))] @ key['M'].T)[:, :3]


def plate_z(key, p):
    """Height of a key's plate, extended as a plane, at a point seen from above."""
    n, c = key['M'][:3, 2], key['M'][:3, 3]
    return c[2] - (n[0] * (p[0] - c[0]) + n[1] * (p[1] - c[1])) / n[2]


def largest_polygon(region):
    """The largest polygon of a region."""
    if region.geom_type == 'Polygon':
        polygon = region
    else:
        polygon = max(region.geoms, key=lambda q: q.area)
    return polygon


def add_touching(regions, added):
    """Some regions plus one that touches them.

    Their shared edges can differ by a rounding error, which can leave a hairline crack between them.
    Then the regions first get a corner wherever the added one has a corner on their edges. A crack
    shorter than half a mm does no harm.
    """
    union = unary_union([*regions, added])
    closed = union.buffer(1e-6, join_style=2).buffer(-1e-6, join_style=2)
    if union.geom_type != 'Polygon' or union.length > closed.length + 1.0:
        union = unary_union([*(shapely.snap(region, added, 1e-6) for region in regions), added])
    return union


def cap_half_size(key):
    """Half the width and depth of a cap with its clearance, in the key's own axes."""
    return 9.0 + CAP_CLEARANCE, (19 * key['u'] - 1) / 2 + CAP_CLEARANCE


def cap_outline(key):
    """Plan outline of a cap with its clearance.

    The whole height of the cap counts: the cap of a tilted key leans out over its neighbours.
    """
    x, y = cap_half_size(key)
    corners = [[cx, cy, z] for z in (0.0, CAP_TOP) for cx, cy in ((-x, -y), (x, -y), (x, y), (-x, y))]
    return Polygon(key_to_world(key, corners)[:, :2]).convex_hull


def solid_from_mesh(vertices, triangles):
    """A solid for manifold3d (m3), the library that adds and subtracts shapes."""
    return m3.Manifold(
        m3.Mesh(
            vert_properties=np.asarray(vertices, np.float32),
            tri_verts=np.asarray(triangles, np.uint32),
        )
    )


def mesh_from_solid(solid, merge=False):
    """A solid as a trimesh mesh. merge: join vertices that are in the same place."""
    mesh = solid.to_mesh()
    vertices = np.asarray(mesh.vert_properties)[:, :3]
    return trimesh.Trimesh(vertices, np.asarray(mesh.tri_verts), process=merge)


# ---------------------------------------------------------------- keys
CAP_CLEARANCE = setting('CLR', 1.0)
CAP_TOP = setting('CAPZ', 16)
if CAP_TOP < 2:
    sys.exit('keycap_height must be at least 2 (it is %.2f)' % CAP_TOP)
THUMB_IDS = {'T3', 'T2', 'N', 'U2', 'U3'}
NUMBER_ROW_IDS = [f'c{i}r0' for i in range(7)]
FRONT_IDS = {'c0r4', 'c1r4', 'c2r4', 'c3r4', 'c4r4', 'c5r3', 'c6r2'}

with open(data_path('holders_L.meta.json')) as f:
    holders_meta = json.load(f)
floor_z, KEY_LIFT = holders_meta['floorZ'], holders_meta['lift']
if holders_meta['cover_thickness'] != setting('COV_T', 3.0):
    sys.exit(
        'cover_thickness is %g, but the keys were placed for %g: run python tools/assets.py inputs'
        % (setting('COV_T', 3.0), holders_meta['cover_thickness'])
    )
with open(data_path('keyframes.json')) as f:
    KEYS = [
        {
            'id': key['id'],
            'M': np.array(key['matrix'], float).reshape(4, 4),
            'u': float(key.get('size', '1u').rstrip('u')),
        }
        for key in json.load(f)['keys']
    ]
for k in KEYS:
    k['M'][2, 3] -= floor_z - KEY_LIFT
KEY = {k['id']: k for k in KEYS}
CAP_OUTLINES = {k['id']: cap_outline(k) for k in KEYS}

# ---------------------------------------------------------------- the controller's box
reserved = np.load(data_path('board_box.npz'))  # written by case/source/board_box.py
controller_box = Polygon(reserved['board'])
controller_box_z0, controller_box_z1 = reserved['box_z']
