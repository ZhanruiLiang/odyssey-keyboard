"""A helper of edgeband.py that runs in Blender: connect points into a triangle mesh that contains
given edges (a constrained Delaunay triangulation).

    blender -b --factory-startup --python edgeband_cdt.py -- IN.npz OUT.npz

IN:  V points (x, y); E edges between them.
OUT: V points; F triangles; orig: for each point, its index in the input, or -1 if it is new;
     nmerge: how many points merge several input points; nface_ngon: how many faces aren't triangles.
"""

import sys

import numpy as np
from mathutils import Vector
from mathutils.geometry import delaunay_2d_cdt

INSIDE_ALL = 0  # the mode that fills the whole convex hull with triangles
MERGE_DISTANCE = 1e-9

in_path, out_path = sys.argv[sys.argv.index('--') + 1 :]
data = np.load(in_path)
points = [Vector((float(x), float(y))) for x, y in data['V']]
edges = [tuple(map(int, edge)) for edge in data['E']]
vertices, _, faces, inputs, _, _ = delaunay_2d_cdt(
    points, edges, [], INSIDE_ALL, MERGE_DISTANCE, True
)
triangles = [face for face in faces if len(face) == 3]
np.savez(
    out_path,
    V=np.array([[v.x, v.y] for v in vertices]),
    F=np.array(triangles),
    orig=np.array([min(i) if len(i) else -1 for i in inputs]),
    nmerge=np.array([sum(len(i) > 1 for i in inputs)]),
    nface_ngon=np.array([len(faces) - len(triangles)]),
)
print('cdt verts', len(vertices), 'tris', len(triangles))
