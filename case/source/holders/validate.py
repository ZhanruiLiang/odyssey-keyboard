"""validate.py HOLDERS.stl KEYFRAMES: check that the generated switch holders are where the
layout has the keys.

Finds each square switch hole in the STL and compares its place with the key's. Also reads
HOLDERS.meta.json. Writes HOLDERS.validation.json.
"""

import json
import sys

import numpy as np

STL_HEADER = 80  # bytes
STL_TRIANGLE = np.dtype([('normal', '<f4', 3), ('corners', '<f4', (3, 3)), ('attribute', '<u2')])
RIM_MIN, RIM_MAX, RIM_Z = 6.4, 7.6, 0.3  # where a rim's corners are: |x|, |y| and |z| in the key's frame


def load_corners(path):
    """The corners of a binary STL's triangles, (n, 3, 3)."""
    with open(path, 'rb') as f:
        raw = f.read()
    n = int(np.frombuffer(raw, np.uint32, 1, STL_HEADER)[0])
    return np.frombuffer(raw, STL_TRIANGLE, n, STL_HEADER + 4)['corners'].astype(np.float64)


def rim_corners(vertices, position, rotation):
    local = np.abs((vertices - position) @ rotation)
    x, y, z = local.T
    return vertices[(z < RIM_Z) & (np.maximum(x, y) < RIM_MAX) & (np.minimum(x, y) > RIM_MIN)]


def rim_errors(corners, position, rotation):
    """How far a hole is from where its key should be: position, tilt and rotation."""
    centre = corners.mean(0)
    normal = np.linalg.svd(corners - centre)[2][2]
    if normal @ rotation[:, 2] <= 0:
        normal = -normal
    offset = centre - position
    local = (corners - centre) @ rotation
    angles = np.degrees(np.arctan2(local[:, 1], local[:, 0]))  # should be 45, 135, 225 and 315
    return dict(
        pos_err=float(np.linalg.norm(offset)),
        local_err=(offset @ rotation).round(4).tolist(),
        normal_err_deg=float(np.degrees(np.arccos(min(1, normal @ rotation[:, 2])))),
        yaw_err_deg=float(np.mean((angles - 45 + 45) % 90 - 45)),  # difference from that
    )


def check_key(key, vertices, floor_z):
    frame = np.array(key['matrix'])
    rotation, position = frame[:3, :3], frame[:3, 3].copy()
    position[2] -= floor_z
    corners = rim_corners(vertices, position, rotation)
    if len(corners) == 4:
        result = rim_errors(corners, position, rotation)
    else:
        result = dict(err='rim corners found: %d' % len(corners))
    return dict(id=key['id'], **result)


def main():
    stl, layout = sys.argv[1], sys.argv[2]
    vertices = np.unique(np.round(load_corners(stl).reshape(-1, 3), 4), axis=0)
    with open(stl.replace('.stl', '.meta.json')) as f:
        floor_z = json.load(f)['floorZ']
    with open(layout) as f:
        results = [check_key(key, vertices, floor_z) for key in json.load(f)['keys']]
    found = [r for r in results if 'pos_err' in r]
    bad = [r for r in results if 'err' in r]
    print(len(found), 'of', len(results), 'keys sampled; bad:', bad)
    print(
        'max pos err %.4f mm  max normal err %.4f deg  max yaw err %.4f deg'
        % (
            max(r['pos_err'] for r in found),
            max(r['normal_err_deg'] for r in found),
            max(abs(r['yaw_err_deg']) for r in found),
        )
    )
    for what, name in (('worst pos', 'pos_err'), ('worst normal', 'normal_err_deg')):
        worst = max(found, key=lambda r: r[name])
        print(what, worst['id'], worst[name])
    with open(stl.replace('.stl', '.validation.json'), 'w') as f:
        json.dump(results, f, indent=1)
    if bad:
        sys.exit('%d switch holders are not where the layout has the keys' % len(bad))


if __name__ == '__main__':
    main()
