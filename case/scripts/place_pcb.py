"""place_pcb.py FOLD.pkl OUTPREFIX CASE.stl [PALM.stl ...]: bend the boards' 3D models into the
case.

Writes OUTPREFIX_{well,thumbs,ctrl}.glb and lists where a board touches the case or almost does.

FOLD.pkl says where each piece of board goes. The case generator writes it if FLEXDUMP is set. The
flat models are in the folder GLBDIR (default bin/pcb), made by pcb/render3d/render.sh. This also
reads bin/case/mocks/controller_L.stl.
"""

import json
import os
import pickle
import random
import sys
from dataclasses import dataclass

import numpy as np
import shapely
import trimesh
from scipy.spatial import cKDTree
from trimesh.visual.material import PBRMaterial

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
sys.path.insert(0, os.path.join(REPO, 'tools', 'render'))
from ctrl_pose import ctrl_pose  # noqa: E402

GLB_DIR = os.environ.get('GLBDIR', os.path.join(REPO, 'bin', 'pcb'))
BOARD_MID_Z = 0.255  # height of the middle of the board in its model
PAGE_MARGIN = 20  # distance from a board to the corner of its KiCad page
GREY = (150, 150, 150, 255)
NEAR = 0.5  # mm: a part this close to the case is listed


@dataclass
class Part:
    """The triangles of one colour on a board, and the key whose piece of board each is on."""

    triangles: np.ndarray
    keys: np.ndarray


# ---------------------------------------------------------------- models
def colour_of(mesh):
    material = getattr(mesh.visual, 'material', None)
    colour = getattr(material, 'baseColorFactor', None)
    if colour is None:
        colour = GREY
    return tuple(int(value) for value in np.asarray(colour).ravel()[:4])


def triangles_by_colour(path):
    """A model's triangles by colour, in mm with z up (in the file: metres with y up)."""
    # trimesh gives some parts random names; if two were the same, one part would be lost
    random.seed(0)
    groups = {}
    for mesh in trimesh.load(path).dump():
        x, y, z = (mesh.vertices * 1000.0).T
        groups.setdefault(colour_of(mesh), []).append(np.c_[x, -z, y][mesh.faces])
    return {colour: np.concatenate(triangles) for colour, triangles in groups.items()}


def save_glb(path, parts):
    scene = trimesh.Scene()
    for i, (colour, part) in enumerate(parts.items()):
        x, y, z = part.triangles.reshape(-1, 3).T
        faces = np.arange(len(part.triangles) * 3).reshape(-1, 3)
        mesh = trimesh.Trimesh(np.c_[x, z, -y], faces, process=False)
        mesh.merge_vertices()
        material = PBRMaterial(
            baseColorFactor=list(colour), metallicFactor=0.1, roughnessFactor=0.7
        )
        mesh.visual = trimesh.visual.TextureVisuals(material=material)
        scene.add_geometry(mesh, geom_name='%s_%d' % (os.path.basename(path)[:-4], i))
    scene.export(path)
    bounds = np.round(scene.bounds, 1).tolist()
    print('wrote', path, 'colours', len(parts), 'bounds', bounds)


# ---------------------------------------------------------------- folding
def to_key(pose, points):
    """Points on the flat board, in the axes of a key."""
    angle, x, y = pose
    c, s = np.cos(angle), np.sin(angle)
    return (np.asarray(points, float) - [x, y]) @ np.array([[c, -s], [s, c]])


def nearest_piece(points, pieces):
    """For each point on the flat board, the nearest piece and its distance."""
    points = shapely.points(points[:, 0], points[:, 1])
    nearest, distance = np.full(len(points), -1), np.full(len(points), np.inf)
    for i, piece in enumerate(pieces):
        d = shapely.distance(piece, points)
        closer = d < distance
        nearest[closer], distance[closer] = i, d[closer]
    return nearest, distance


def page_offset(layout_path):
    """The shift in x and y from a board's model to the flat board's coordinates."""
    with open(layout_path) as f:
        outline = [point for ring in json.load(f)['outline'] for point in ring]
    left, back = min(x for x, _ in outline), max(y for _, y in outline)
    return PAGE_MARGIN - left, PAGE_MARGIN + back


def fold_board(board, glb, layout_path, fold):
    """Bend a flat model: each triangle moves with the nearest piece of board."""
    keys, pieces = fold['FXK'], fold['FLATP']
    offset_x, offset_y = page_offset(layout_path)
    ids = [key for key in pieces if keys[key]['board'] == board]

    def to_flat(points):
        return np.c_[points[:, 0] - offset_x, offset_y + points[:, 1]]

    parts = {}
    for colour, flat in triangles_by_colour(glb).items():
        nearest, distance = nearest_piece(to_flat(flat.mean(1)), [pieces[key] for key in ids])
        folded, owners = np.zeros_like(flat), np.empty(len(flat), object)
        for i in np.unique(nearest):
            key = keys[ids[i]]
            own = nearest == i
            points = flat[own].reshape(-1, 3)
            local = to_key(key['pose'], to_flat(points))
            local = np.c_[local, points[:, 2] - BOARD_MID_Z, np.ones(len(points))]
            folded[own] = (local @ key['T'].T)[:, :3].reshape(-1, 3, 3)
            owners[own] = ids[i]
        parts[colour] = Part(folded, owners)
        z = flat[:, :, 2]
        print(
            '  %s colour %s: %d faces, kicad z %.2f..%.2f, max distance to its piece %.2f mm'
            % (board, colour, len(flat), z.min(), z.max(), distance.max())
        )
    return parts


def place_controller(glb, mock):
    """The controller board, moved to its place in the case."""
    pose = ctrl_pose(mock)
    parts = {}
    for colour, triangles in triangles_by_colour(glb).items():
        # a 4 x 4 matrix moves points too if they have a 1 as their fourth number
        points = np.c_[triangles.reshape(-1, 3), np.ones(3 * len(triangles))]
        placed = (points @ pose.T)[:, :3].reshape(-1, 3, 3)
        parts[colour] = Part(placed, np.full(len(triangles), 'ctrl', object))
    return parts


# ---------------------------------------------------------------- clearance to the case
class CaseSurface:
    """Points spread over a part of the case."""

    def __init__(self, mesh):
        count = int(min(mesh.area / 0.02, 6e6))
        self.points, faces = trimesh.sample.sample_surface_even(mesh, count, seed=3)
        self.normals = mesh.face_normals[faces]
        self.tree = cKDTree(self.points)

    def distances(self, points):
        """For each point: its distance, whether it is near, and whether it is inside the case."""
        distance, nearest = self.tree.query(points)
        near = distance < NEAR
        j = nearest[near]
        inside = np.zeros(len(points), bool)
        # a surface's normal points out of it: against the normal is inside
        inside[near] = ((points[near] - self.points[j]) * self.normals[j]).sum(1) < 0
        return distance, inside


def sample_part(part):
    """Points spread over a part's triangles, and the key of each."""
    triangles = part.triangles
    counts = np.clip((trimesh.triangles.area(triangles) / 0.1).astype(int), 0, 30)
    # a random point of a triangle is corner a plus random shares r1, r2 of its two sides from a;
    # where r1 + r2 > 1 it falls into the mirrored triangle, so it is mirrored back
    r1, r2 = np.random.default_rng(1).random((2, counts.sum()))
    outside = r1 + r2 > 1
    r1[outside], r2[outside] = 1 - r1[outside], 1 - r2[outside]
    face = np.repeat(np.arange(len(triangles)), counts)
    a, b, c = (triangles[face, corner] for corner in range(3))
    inner = a + r1[:, None] * (b - a) + r2[:, None] * (c - a)
    points = np.r_[inner, triangles.reshape(-1, 3)]
    return points, np.r_[part.keys[face], np.repeat(part.keys, 3)]


def find_conflicts(surface, boards):
    """The parts near the case, by colour and key."""
    conflicts = []
    for board, parts in boards.items():
        for colour, part in parts.items():
            points, keys = sample_part(part)
            distance, inside = surface.distances(points)
            near = distance < NEAR
            for key in sorted(set(keys[near])):
                own = near & (keys == key)
                closest = np.argmin(distance[own])
                conflicts.append(
                    dict(
                        board=board,
                        colour=colour,
                        key=key,
                        distance=float(distance[own].min()),
                        inside=int((inside & own).sum()),
                        place=points[own][closest],
                    )
                )
    return conflicts


def check_clearance(path, boards):
    mesh = trimesh.load(path)
    surface = CaseSurface(mesh)
    print(
        '== vs %s (watertight %s, %d surface samples)'
        % (os.path.basename(path), mesh.is_watertight, len(surface.points))
    )
    conflicts = find_conflicts(surface, boards)
    print(
        'violations (board / part within 0.5 mm of the case or inside it): %d' % len(conflicts)
    )
    for c in sorted(conflicts, key=lambda c: (-c['inside'], c['distance'])):
        print(
            '  %-6s key %-5s colour %-22s min clearance %.2f mm, %5d samples INSIDE, at (%.1f, %.1f, %.1f)'
            % (
                c['board'],
                c['key'],
                str(c['colour']),
                c['distance'],
                c['inside'],
                *c['place'],
            )
        )


# ---------------------------------------------------------------- main
def main():
    fold_path, prefix, *case_parts = sys.argv[1:]
    with open(fold_path, 'rb') as f:
        fold = pickle.load(f)

    def glb(name):
        return os.path.join(GLB_DIR, name + '.glb')

    def layout(name):
        return os.path.join(REPO, 'pcb', name, 'layout_L.json')

    mock = os.path.join(REPO, 'bin', 'case', 'mocks', 'controller_L.stl')
    boards = {
        'well': fold_board('well', glb('well_L'), layout('well'), fold),
        'thumbs': fold_board('thumb', glb('thumbs_L'), layout('thumbs'), fold),
        'ctrl': place_controller(glb('controller_L'), mock),
    }
    for board, parts in boards.items():
        save_glb('%s_%s.glb' % (prefix, board), parts)
    for path in case_parts:
        check_clearance(path, boards)


if __name__ == '__main__':
    main()
