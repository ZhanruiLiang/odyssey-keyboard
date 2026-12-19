"""SolidCraft preflight geometry checks, parameter defaults, and build/check stage runners.

Isolating all SolidCraft logic in `case/solidcraft/` keeps `odyssey.py` thin and minimizes merge conflicts
when syncing with upstream HEAD.
"""

import json
import math
import os
import shutil
import struct
import zipfile

from .generator import CASE_PARAMETERS

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
DATA_DIR = os.path.join(REPO, 'case', 'generator', 'data')
KEYFRAMES = os.path.join(DATA_DIR, 'keyframes.json')
HOLDERS_META = os.path.join(DATA_DIR, 'holders_L.meta.json')
BOARD_BOX = os.path.join(DATA_DIR, 'board_box.npz')

THUMB_KEYS = ('T3', 'T2', 'N', 'U2', 'U3')
HEADER_AT, HEADER_SIZE, HEADER_HEIGHT = (24.7, 21.0), (12.7, 5.1), 12.0
BOARD_MID_Z, BOARD_T = -5.3, 0.6
CONTROLLER_PARTS = ((-22.5, 16.5, 10.75), (16.5, 22.5, 10.0))
UNDER_CONTROLLER = 2.75
U2_FROM_B = 6.3
SLOPE_EDGE_RISE = 0.0885
LANDING_OUT = 0.3

SOLIDCRAFT_REQ = 'SolidCraft CLI (solidcraft-cli on PATH, or SOLIDCRAFT_CLI set to its path)'

_INTERNAL_DEFAULTS = {
    'BWALL': 3.0,
    'CS_RIM': 1.0,
    'CTRL_EXT': 12.5,
    'CTRL_EXTCLR': 1.0,
    'CTRL_GAP': 24.0,
    'CTRL_T': 1.6,
    'EAR_TOP': 0.5,
    'FX_M': 0.5,
    'LEDGE_H': 2.0,
    'OLED_PC': 0.3,
    'RES': 0.3,
    'SPL_NT': 2.6,
}


def find_solidcraft_cli():
    """Return path to `solidcraft-cli`, or None if not installed."""
    env_cli = os.environ.get('SOLIDCRAFT_CLI')
    if env_cli and os.path.isfile(env_cli):
        return env_cli
    found = shutil.which('solidcraft-cli')
    if found:
        return found
    for candidate in (
        r'E:\SolidCraft\solidcraft-cli.exe',
        r'C:\Program Files\SolidCraft\solidcraft-cli.exe',
        '/usr/local/bin/solidcraft-cli',
        '/usr/bin/solidcraft-cli',
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def generator_defaults():
    """Default numeric setting dictionary (`{internal_key: float}`) for `[case]` preflight validation."""
    defaults = dict(_INTERNAL_DEFAULTS)
    for _, internal_key, default_val, _, _ in CASE_PARAMETERS:
        defaults[internal_key] = float(default_val)
    return defaults


def advanced_settings(section, case_map, build_settings, is_number_fn, err_cls):
    """Validate `[case.advanced]` overrides against known SolidCraft generator internal keys."""
    known_numbers = set(generator_defaults()) | {'INSERT_HOLE', 'INS_DEEP'}
    public = {setting: name for name, setting in case_map.items()}
    for name, value in section.items():
        if name in case_map or name in public:
            raise err_cls('case.advanced.%s: set %s in [case] instead' % (name, public.get(name, name)))
        elif name in build_settings:
            raise err_cls('case.advanced.%s: the build sets this itself' % name)
        elif name in known_numbers:
            if not is_number_fn(value):
                raise err_cls('case.advanced.%s must be a number' % name)
        else:
            raise err_cls('case.advanced.%s: unknown SolidCraft generator setting' % name)
    return dict(section)


# ---------------------------------------------------------------- pure-Python 2D layout preflight math
def _mat4_mul_pt(mat, pt):
    return [
        mat[0][0] * pt[0] + mat[0][1] * pt[1] + mat[0][2] * pt[2] + mat[0][3],
        mat[1][0] * pt[0] + mat[1][1] * pt[1] + mat[1][2] * pt[2] + mat[1][3],
        mat[2][0] * pt[0] + mat[2][1] * pt[1] + mat[2][2] * pt[2] + mat[2][3],
    ]


def _convex_hull_2d(pts):
    pts = sorted(set((round(p[0], 7), round(p[1], 7)) for p in pts))
    if len(pts) <= 1:
        return list(pts)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _pt_in_convex_poly(pt, poly):
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        if (b[0] - a[0]) * (pt[1] - a[1]) - (b[1] - a[1]) * (pt[0] - a[0]) < -1e-9:
            return False
    return True


def _seg_dist_2d(a, b, c, d):
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def pt_seg(p, u, v):
        dx, dy = v[0] - u[0], v[1] - u[1]
        l2 = dx * dx + dy * dy
        t = max(0.0, min(1.0, ((p[0] - u[0]) * dx + (p[1] - u[1]) * dy) / l2)) if l2 > 0 else 0.0
        return math.hypot(p[0] - (u[0] + t * dx), p[1] - (u[1] + t * dy))

    o1, o2 = orient(a, b, c), orient(a, b, d)
    o3, o4 = orient(c, d, a), orient(c, d, b)
    if o1 * o2 < 0 and o3 * o4 < 0:
        return 0.0
    return min(pt_seg(a, c, d), pt_seg(b, c, d), pt_seg(c, a, b), pt_seg(d, a, b))


def _poly_dist_2d(p1, p2):
    if any(_pt_in_convex_poly(pt, p2) for pt in p1) or any(_pt_in_convex_poly(pt, p1) for pt in p2):
        return 0.0
    best = 1e9
    for i in range(len(p1)):
        a, b = p1[i], p1[(i + 1) % len(p1)]
        for j in range(len(p2)):
            c, d = p2[j], p2[(j + 1) % len(p2)]
            dist = _seg_dist_2d(a, b, c, d)
            if dist < best:
                best = dist
    return best


def _poly_centroid_2d(poly):
    area2 = 0.0
    cx = cy = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        area2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(area2) < 1e-12:
        return sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n
    return cx / (3.0 * area2), cy / (3.0 * area2)


def _read_board_box_pts(path):
    with zipfile.ZipFile(path) as zf:
        raw = zf.read('board.npy')
    hlen = struct.unpack('<H', raw[8:10])[0]
    body = raw[10 + hlen :]
    vals = struct.unpack(f'<{len(body) // 8}d', body)
    return [(vals[i], vals[i + 1]) for i in range(0, 8, 2)]


def openings_gap(keys, clearance, cap_top):
    """Least plan distance between a thumb key opening and a key-well key opening, and the pair of key IDs."""
    outlines = {}
    for key in keys:
        x, y = 9.0 + clearance, (19 * key['u'] - 1) / 2 + clearance
        pts = [
            _mat4_mul_pt(key['M'], (cx, cy, z))[:2]
            for z in (0.0, cap_top)
            for cx, cy in ((-x, -y), (x, -y), (x, y), (-x, y))
        ]
        outlines[key['id']] = _convex_hull_2d(pts)
    pairs = [(t, w) for t in THUMB_KEYS for w in outlines if w not in THUMB_KEYS]
    return min((_poly_dist_2d(outlines[t], outlines[w]), t, w) for t, w in pairs)


def header_room_gap(v):
    """Vertical clearance (mm) between thumb J2 header room and controller parts (None if beside controller)."""
    with open(KEYFRAMES, encoding='utf-8') as f:
        frames = {key['id']: key['matrix'] for key in json.load(f)['keys']}
    with open(HOLDERS_META, encoding='utf-8') as f:
        meta = json.load(f)
    u2 = [list(row) for row in frames['U2']]
    base_lift = meta['lift'] + max(0.0, v['COV_T'] - meta.get('cover_thickness', 3.0))
    u2[2][3] += base_lift - meta['floorZ']
    u3_pos = [
        frames['U3'][0][3] - frames['U2'][0][3],
        frames['U3'][1][3] - frames['U2'][1][3],
        frames['U3'][2][3] - frames['U2'][2][3],
    ]
    u2_x = [frames['U2'][0][0], frames['U2'][1][0], frames['U2'][2][0]]
    dot_x = u3_pos[0] * u2_x[0] + u3_pos[1] * u2_x[1] + u3_pos[2] * u2_x[2]
    side = 1.0 if dot_x > 0 else -1.0
    clearance = v['FX_M']
    half_x, half_y = HEADER_SIZE[0] / 2 + clearance, HEADER_SIZE[1] / 2 + clearance
    bottom = BOARD_MID_Z - BOARD_T / 2 - HEADER_HEIGHT - clearance
    corners = [
        _mat4_mul_pt(u2, (side * HEADER_AT[0] + sx * half_x, HEADER_AT[1] + sy * half_y, bottom))
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))
    ]
    box = _read_board_box_pts(BOARD_BOX)
    edges = [(box[(i + 1) % 4][0] - box[i][0], box[(i + 1) % 4][1] - box[i][1]) for i in range(4)]
    along = max(edges, key=lambda e: math.hypot(e[0], e[1]))
    alen = math.hypot(along[0], along[1])
    across = (along[1] / alen, -along[0] / alen)
    yaw = math.radians(-6.0)
    strip = (math.cos(yaw) * v['CTRL_EXT'], math.sin(yaw) * v['CTRL_EXT'])
    hull = _convex_hull_2d(box + [(p[0] - strip[0], p[1] - strip[1]) for p in box])
    centre = _poly_centroid_2d(hull)
    w = [(c[0] - centre[0]) * across[0] + (c[1] - centre[1]) * across[1] for c in corners]
    if sum(w) / len(w) <= 0:
        w = [-val for val in w]
    parts_bottom = v['COV_T'] + v['RAIL_BATT'] + UNDER_CONTROLLER + v['CTRL_T']
    gaps = []
    for w0, w1, height in CONTROLLER_PARTS:
        points = [corners[i][2] for i in range(4) if w0 <= w[i] <= w1]
        for i in range(4):
            a, b = i, (i + 1) % 4
            for edge in (w0, w1):
                if (w[a] - edge) * (w[b] - edge) < 0:
                    points.append(corners[a][2] + (edge - w[a]) / (w[b] - w[a]) * (corners[b][2] - corners[a][2]))
        gaps += [z - parts_bottom - height for z in points]
    return min(gaps) if gaps else None


def slope_rise(v):
    """Vertical rise (mm) between upper thumb edge beside U2 and c5r3 plate landing."""
    with open(KEYFRAMES, encoding='utf-8') as f:
        frames = {key['id']: key['matrix'] for key in json.load(f)['keys']}
    b, u2 = frames['c5r3'], frames['U2']
    back = _mat4_mul_pt(b, (9.0, 9.0, 0.0))[:2]
    front = _mat4_mul_pt(b, (9.0, -9.0, 0.0))[:2]
    elen = math.hypot(back[0] - front[0], back[1] - front[1])
    outward = ((back[1] - front[1]) / elen, (front[0] - back[0]) / elen)
    corner = _mat4_mul_pt(u2, (-9.0, 9.0, 0.0))
    u2_x = [u2[0][0], u2[1][0], u2[2][0]]
    proj = (corner[0] - back[0]) * outward[0] + (corner[1] - back[1]) * outward[1]
    denom = u2_x[0] * outward[0] + u2_x[1] * outward[1]
    moved = max(proj - U2_FROM_B, 0.0) / denom
    corner = [corner[i] - moved * u2_x[i] for i in range(3)]
    x, y = 9.0 + v['CLR'], 9.0 + v['CLR']
    opening = _convex_hull_2d(
        [_mat4_mul_pt(b, (cx, cy, z))[:2] for z in (0.0, v['CAPZ']) for cx in (-x, x) for cy in (-y, y)]
    )
    cross_xs = []
    cy = corner[1]
    for i in range(len(opening)):
        p0, p1 = opening[i], opening[(i + 1) % len(opening)]
        if (p0[1] - cy) * (p1[1] - cy) <= 0 and abs(p1[1] - p0[1]) > 1e-12:
            t = (cy - p0[1]) / (p1[1] - p0[1])
            if 0.0 <= t <= 1.0:
                cross_xs.append(p0[0] + t * (p1[0] - p0[0]))
    landing_x = (max(cross_xs) if cross_xs else float(back[0])) + LANDING_OUT
    normal = [b[0][2], b[1][2], b[2][2]]
    centre = [b[0][3], b[1][3], b[2][3]]
    b_z = centre[2] - (normal[0] * (landing_x - centre[0]) + normal[1] * (corner[1] - centre[1])) / normal[2]
    return corner[2] + SLOPE_EDGE_RISE - b_z


# ---------------------------------------------------------------- SolidCraft build & check stage orchestration
def resolve_latest_sc_path(work_root, out_dir=None):
    """Locate the most recently built timestamped `odyssey_case_YYYYMMDD_HHMMSS.sc` file."""
    folder = os.path.join(work_root, 'case')
    base_out = os.path.abspath(out_dir or os.path.join(REPO, 'bin'))
    case_out = os.path.join(base_out, 'case')
    last_build = os.path.join(folder, 'last_build.txt')
    if os.path.isfile(last_build):
        with open(last_build, encoding='utf-8') as f:
            recorded = f.read().strip()
        if recorded and os.path.isfile(recorded):
            rec_dir = os.path.normcase(os.path.abspath(os.path.dirname(recorded)))
            if rec_dir == os.path.normcase(os.path.abspath(case_out)):
                return recorded
    if os.path.isdir(case_out):
        candidates = [
            os.path.join(case_out, fn)
            for fn in os.listdir(case_out)
            if fn.startswith('odyssey_case_') and fn.endswith('.sc')
        ]
        if candidates:
            return max(candidates, key=os.path.getmtime)
    return os.path.join(case_out, 'odyssey_case_<timestamp>.sc')


def run_check_case(
    py,
    env,
    work_root,
    say_fn,
    make_folder_fn,
    make_empty_fn,
    run_fn,
    err_cls,
    out_dir=None,
    sc_path=None,
    fast=False,
):
    """Run SolidCraft B-rep & component gates on the latest timestamped `odyssey_case_*.sc`."""
    folder = os.path.join(work_root, 'case')
    sc_path = sc_path or resolve_latest_sc_path(work_root, out_dir=out_dir)
    settings_path = os.path.join(folder, 'settings.json')
    if not os.path.exists(sc_path):
        raise err_cls('no SolidCraft case build at %s (run `build case` first)' % os.path.relpath(sc_path))
    say_fn('  checks (%s)' % os.path.relpath(sc_path))
    make_folder_fn(folder)
    log = make_empty_fn(os.path.join(folder, 'gates.txt'))
    gates_script = os.path.join('case', 'solidcraft', 'gates.py')
    cmd = [py, gates_script] + (['--fast'] if fast else []) + [sc_path]
    if os.path.exists(settings_path):
        cmd.append(settings_path)
    rc = run_fn(cmd, log, 1200, env, check=False)
    with open(log, encoding='utf-8') as f:
        lines = f.readlines()
    failed = sum(line.startswith('FAIL') for line in lines)
    passed = sum(line.startswith('PASS') for line in lines)
    if not any(line.startswith('GATES:') for line in lines):
        raise err_cls('case checks did not run to the end (exit %d), see %s' % (rc, os.path.relpath(log)))
    say_fn('  checks: %d passed, %d failed (%s)' % (passed, failed, os.path.relpath(log)))
    return failed


def run_stage_case(
    builder,
    work_root,
    settings,
    halves,
    say_fn,
    say_written_fn,
    make_folder_fn,
    make_empty_fn,
    run_fn,
    err_cls,
    rollback_before_mirror=True,
    attach_keycaps=False,
):
    """Generate timestamped `bin/case/odyssey_case_YYYYMMDD_HHMMSS.sc` and run all SolidCraft verification gates."""
    work = make_folder_fn(work_root, 'case')
    target = make_folder_fn(builder.out, 'case')
    log = make_empty_fn(os.path.join(work, 'build.log'))

    run_settings = dict(
        settings,
        _HALVES=list(halves),
        _WORKDIR=work,
        _ROLLBACK_MIRROR=bool(rollback_before_mirror),
        _KEYCAPS=bool(attach_keycaps),
    )
    settings_path = os.path.join(work, 'settings.json')
    with open(settings_path, 'w', encoding='utf-8') as f:
        json.dump(run_settings, f, indent=1, sort_keys=True)

    say_fn('  SolidCraft parametric generator (log %s)' % os.path.relpath(log))
    gen_script = os.path.join('case', 'solidcraft', 'generator.py')
    gen_cmd = [builder.py, gen_script, target, settings_path]
    if attach_keycaps:
        gen_cmd.append('--keycaps')
    run_fn(builder.heavy(gen_cmd), log, 1200, builder.env, echo='[case')
    sc_path = resolve_latest_sc_path(work_root, out_dir=builder.out)
    say_written_fn(sc_path)

    failed = run_check_case(
        builder.py,
        builder.env,
        work_root,
        say_fn,
        make_folder_fn,
        make_empty_fn,
        run_fn,
        err_cls,
        out_dir=builder.out,
        sc_path=sc_path,
        fast=True,
    )
    if failed:
        raise err_cls('%d case check(s) failed, see out/case/gates.txt' % failed)
