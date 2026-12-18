"""Build the Odyssey keyboard cases, palm rests, and bottom covers as a parametric SolidCraft (.sc) design.

    python case/generator/solidcraft_case.py OUT_DIR [SETTINGS.json]

Generates `odyssey_case.sc` with user parameters matching `[case]` in `odyssey.toml` (no hardcoded setting
values in feature geometry), verifies timeline health, and exports print meshes (.3mf, plus optional .stl/.obj),
display logo plates, and hardware mocks.
"""

import json
import math
import os
import shutil
import struct
import subprocess
import sys
import time
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
DATA_DIR = os.path.join(HERE, 'data')
WORDMARK_PATH = os.path.join(REPO, 'case', 'scripts', 'wordmark.json')

TURNED_THUMBS = {'T3', 'T2', 'N'}
THUMB_IDS = {'T3', 'T2', 'N', 'U2', 'U3'}
FRONT_IDS = {'c0r4', 'c1r4', 'c2r4', 'c3r4', 'c4r4', 'c5r3', 'c6r2'}
NUMBER_ROW_IDS = [f'c{i}r0' for i in range(7)]

# Ordered public [case] parameters: (sc_param_name, internal_key, default_val, unit, comment)
CASE_PARAMETERS = [
    ('key_clearance', 'CLR', 1.0, 'mm', 'Gap between each keycap and the edge of its key opening'),
    ('keycap_height', 'CAPZ', 16.0, 'mm', 'Free keycap height above each switch plate'),
    ('rim_side', 'RIM_S', 4.5, 'mm', 'Height of side lips above switch plates'),
    ('rim_front', 'RIM_F', 3.0, 'mm', 'Height of front lip above switch plates'),
    ('rim_back', 'RIM_B', 5.0, 'mm', 'Height of back lip above switch plates'),
    ('rim_thumb', 'RIM_T', 2.5, 'mm', 'Height of thumb lip above switch plates'),
    ('side_lift', 'RIM_LIFT', 2.0, 'mm', 'Extra lift on left and right case sides above lips'),
    ('back_margin', 'BACKM', 9.0, 'mm', 'Case strip width behind number-row keycaps'),
    ('pinky_margin', 'WALL', 11.0, 'mm', 'Case strip width beside outer pinky column'),
    ('thumb_margin', 'THOFF', 10.0, 'mm', 'Case strip width outside thumb cluster'),
    ('corner_radius', 'CORNER', 20.0, 'mm', 'Back corner fillet radius'),
    ('palm_corner_radius', 'RFL', 25.0, 'mm', 'Front-pinky palm corner radius (front-inner is 1.25x)'),
    ('top_edge_round', 'RB', 2.5, 'mm', 'Outer top edge fillet radius'),
    ('opening_edge_round', 'RL', 1.5, 'mm', 'Key-opening top edge fillet radius'),
    ('palm_length', 'PALM', 85.0, 'mm', 'Palm rest length forward of lowest key'),
    ('palm_apex_height', 'PALM_ZA', 1.4, 'mm', 'Palm apex height above thumb opening edge'),
    ('palm_apex_offset', 'PALM_DX', -9.5, 'mm', 'Palm ridge sideways offset from main thumb key'),
    ('palm_inner_slope', 'PALM_IN', 8.0, 'deg', 'Downward inner slope of palm rest from ridge'),
    ('palm_front_height', 'PALM_ZFT', 28.7, 'mm', 'Palm height at front ridge above key datum'),
    ('palm_front_pinky_height', 'PALM_ZLOW', 20.4, 'mm', 'Palm height at front-pinky corner above key datum'),
    ('split_offset', 'SPL_OFF', 7.0, 'mm', 'Forward distance from key openings to case/palm split seam'),
    ('split_chamfer', 'SPL_CH', 0.8, 'mm', '45 deg chamfer on visible case/palm seam edges'),
    ('nut_width', 'SPL_AF', 5.7, 'mm', 'Across-flats width of M3 nut pockets in palm rest'),
    ('top_skin', 'SKIN', 3.0, 'mm', 'Top shell thickness'),
    ('skin_min', 'SKIN_MIN', 1.2, 'mm', 'Minimum top shell thickness over circuit boards'),
    ('board_clearance', 'SKIN_CLR', 0.5, 'mm', 'Clearance between circuit boards and top interior'),
    ('wall_thickness', 'WALLT', 3.0, 'mm', 'Outer vertical wall thickness'),
    ('cover_thickness', 'COV_T', 3.0, 'mm', 'Bottom cover plate thickness'),
    ('cover_clearance', 'COV_CLR', 0.2, 'mm', 'Clearance around each bottom cover plate'),
    ('cover_ledge', 'BLEDGE', 2.5, 'mm', 'Width of interior ledge supporting bottom covers'),
    ('insert_diameter', 'INS_OD', 4.6, 'mm', 'Heat-set M3 insert outer diameter'),
    ('insert_length', 'INS_L', 5.7, 'mm', 'Heat-set M3 insert length'),
    ('ear_diameter', 'EAR_D', 11.0, 'mm', 'Diameter of corner and seam posts holding heat-set inserts'),
    ('screw_hole', 'CS_HOLE', 3.4, 'mm', 'M3 screw clearance hole diameter'),
    ('screw_head_diameter', 'CS_D', 6.9, 'mm', 'M3 countersink diameter (90 deg ISO 10642)'),
    ('usb_port_height', 'USB_Z', 13.0, 'mm', 'USB-C panel port center height above desk'),
    ('usb_port_offset', 'USB_PORTDX', 20.0, 'mm', 'Sideways offset from controller USB-C to back-wall port'),
    ('switch_offset', 'SW_GAP', 4.3, 'mm', 'Gap along back wall from USB-C plate to power switch'),
    ('switch_clearance', 'SW_CL', 0.35, 'mm', 'Clearance around power switch lever'),
    ('battery_slot', 'RAIL_BATT', 6.0, 'mm', 'Height of battery slot under controller board'),
    ('rail_clearance', 'RAIL_TOPCLR', 0.35, 'mm', 'Clearance between controller board top and rail lips'),
    ('usb_cable_bend_radius', 'USB_BEND_R', 10.0, 'mm', 'Minimum bend radius of internal USB-C extender cable'),
    ('display_wall_margin', 'OLED_WM', 12.6, 'mm', 'Distance from inner side wall outer face to OLED window'),
    ('reserve_header_space', 'J2_ON', 1.0, '', '1 reserves room for 2.54 mm hand-wiring headers, 0 omits'),
    ('display_window', 'OLED', 1.0, '', '1 cuts the 0.91 inch OLED display window, 0 keeps solid shelf'),
]


# ---------------------------------------------------------------- vector & 2D geometry helpers
def vec_sub(a, b):
    return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]


def vec_add(a, b):
    return [a[0] + b[0], a[1] + b[1], a[2] + b[2]]


def vec_scale(a, s):
    return [a[0] * s, a[1] * s, a[2] * s]


def vec_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vec_cross(a, b):
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def vec_norm(a):
    length = math.sqrt(vec_dot(a, a))
    return [a[0] / length, a[1] / length, a[2] / length]


def convex_hull_2d(pts):
    pts = sorted(set((round(p[0], 5), round(p[1], 5)) for p in pts))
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


def dedup_poly(pts, tol=0.5):
    out = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > tol:
            out.append(p)
    if len(out) > 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= tol:
        out.pop()
    return out


def miter_vectors(ccw_pts):
    """Outward miter vectors for a CCW polygon: shifting V_i by d * m_i offsets every edge outward by d."""
    n = len(ccw_pts)
    normals = []
    for i in range(n):
        p0, p1 = ccw_pts[i], ccw_pts[(i + 1) % n]
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        length = math.hypot(dx, dy)
        normals.append((dy / length, -dx / length))
    miters = []
    for i in range(n):
        n1 = normals[(i - 1) % n]
        n2 = normals[i]
        denom = max(0.25, 1.0 + n1[0] * n2[0] + n1[1] * n2[1])
        miters.append(((n1[0] + n2[0]) / denom, (n1[1] + n2[1]) / denom))
    return miters


def offset_poly_exprs(base_exprs, miters, offset_expr, sign=1.0):
    pts = []
    for (xb, yb), (mx, my) in zip(base_exprs, miters):
        sx, sy = sign * mx, sign * my
        xe = xb if abs(sx) < 1e-6 else f'({xb}) + ({sx:.5f}) * ({offset_expr})'
        ye = yb if abs(sy) < 1e-6 else f'({yb}) + ({sy:.5f}) * ({offset_expr})'
        pts.append([xe, ye])
    return pts


def read_npz_arrays(path):
    arrays = {}
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            raw = zf.read(name)
            hlen = struct.unpack('<H', raw[8:10])[0]
            header = raw[10 : 10 + hlen].decode('latin1')
            body = raw[10 + hlen :]
            vals = struct.unpack(f'<{len(body) // 8}d', body)
            key = name[:-4] if name.endswith('.npy') else name
            if '(5, 2)' in header or ', 2)' in header:
                arrays[key] = [(vals[i], vals[i + 1]) for i in range(0, len(vals), 2)]
            else:
                arrays[key] = list(vals)
    return arrays


# ---------------------------------------------------------------- SolidCraft CLI discovery
def find_solidcraft_cli():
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
    raise RuntimeError(
        'solidcraft-cli not found on PATH (install SolidCraft or set SOLIDCRAFT_CLI to its path)'
    )


# ---------------------------------------------------------------- layout datum extraction
def lowest_under_key_z0(keys, floor_z):
    """Lowest hot-swap socket / switch pin Z above z = 0 before key_lift (from case/source/holders/holders.py)."""
    socket_box = ((-6.35, 5.08), (0.635, 6.985), (-7.45, -5.6))
    pin_pts = ((-3.81, 2.54, -8.3, 0.8), (2.54, 5.08, -8.3, 0.8), (-5.08, 0.0, -8.3, 0.85), (5.08, 0.0, -8.3, 0.85))
    local_pts = [[x, y, z] for x in socket_box[0] for y in socket_box[1] for z in socket_box[2]]
    for px, py, pz, r in pin_pts:
        for i in range(16):
            ang = 2.0 * math.pi * i / 16.0
            local_pts.append([px + r * math.cos(ang), py + r * math.sin(ang), pz])
    mirrored = [[-p[0], p[1], p[2]] for p in local_pts]
    all_pts = local_pts + mirrored

    lowest = 1e9
    for k in keys:
        M = k['matrix']
        if k['id'] in TURNED_THUMBS:
            r2 = [M[2][1], -M[2][0], M[2][2], M[2][3]]
        else:
            r2 = M[2]
        for lx, ly, lz in all_pts:
            wz = r2[0] * lx + r2[1] * ly + r2[2] * lz + r2[3] - floor_z
            if wz < lowest:
                lowest = wz
    return lowest


def load_layout_datums():
    with open(os.path.join(DATA_DIR, 'keyframes.json'), encoding='utf-8') as f:
        kf = json.load(f)['keys']
    with open(os.path.join(DATA_DIR, 'holders_L.meta.json'), encoding='utf-8') as f:
        meta = json.load(f)
    board_npz = read_npz_arrays(os.path.join(DATA_DIR, 'board_box.npz'))
    floor_z = float(meta['floorZ'])
    keys_by_id = {k['id']: k for k in kf}
    lowest_z0 = lowest_under_key_z0(kf, floor_z)

    def key_world_pt(k, lx, ly, lz):
        M = k['matrix']
        return [
            M[0][0] * lx + M[0][1] * ly + M[0][2] * lz + M[0][3],
            M[1][0] * lx + M[1][1] * ly + M[1][2] * lz + M[1][3],
            M[2][0] * lx + M[2][1] * ly + M[2][2] * lz + (M[2][3] - floor_z),
        ]

    def cap_hull_2d(kid, cap_top=16.0):
        k = keys_by_id[kid]
        u = float(k['size'].rstrip('u'))
        hx, hy = 9.0, (19.0 * u - 1.0) / 2.0
        pts = [
            key_world_pt(k, cx, cy, cz)[:2]
            for cz in (0.0, cap_top)
            for cx in (-hx, hx)
            for cy in (-hy, hy)
        ]
        return convex_hull_2d(pts)

    col_groups = [
        [k['id'] for k in sorted((q for q in kf if q.get('col') == ci), key=lambda q: q['row'])]
        for ci in range(7)
    ]
    col_hulls = [convex_hull_2d([pt for kid in col for pt in cap_hull_2d(kid)]) for col in col_groups]

    c0_left_x = min(p[0] for p in col_hulls[0])
    c0_front_y = min(p[1] for p in col_hulls[0])
    c1_front_r = max(
        (p for p in col_hulls[1] if p[1] < min(q[1] for q in col_hulls[1]) + 4.0), key=lambda p: p[0]
    )
    c2_front_y = min(p[1] for p in col_hulls[2])
    c3_front_y = min(p[1] for p in col_hulls[3])
    c4_front_r = max(
        (p for p in col_hulls[4] if p[1] < min(q[1] for q in col_hulls[4]) + 4.0), key=lambda p: p[0]
    )
    c4_mid_r = max((p for p in col_hulls[4] if p[1] < 0), key=lambda p: p[0])
    c5_front_l = min(
        (p for p in col_hulls[5] if p[1] < min(q[1] for q in col_hulls[5]) + 4.0), key=lambda p: p[0]
    )
    c5_front_r = max(
        (p for p in col_hulls[5] if p[1] < min(q[1] for q in col_hulls[5]) + 4.0), key=lambda p: p[0]
    )
    c5_mid_r = max((p for p in col_hulls[5] if p[1] < 25), key=lambda p: p[0])
    c6_front_r = max(
        (p for p in col_hulls[6] if p[1] < min(q[1] for q in col_hulls[6]) + 5.0), key=lambda p: p[0]
    )
    c6_back_r = max(
        (p for p in col_hulls[6] if p[1] > max(q[1] for q in col_hulls[6]) - 15.0), key=lambda p: p[0]
    )
    c6_back_top = max(col_hulls[6], key=lambda p: p[1])
    c3_back_top = max(col_hulls[3], key=lambda p: p[1])
    c2_back_l = min(
        (p for p in col_hulls[2] if p[1] > max(q[1] for q in col_hulls[2]) - 8.0), key=lambda p: p[0]
    )
    c1_back_top = max(col_hulls[1], key=lambda p: p[1])
    c0_back_y = max(p[1] for p in col_hulls[0])

    main_poly = dedup_poly(
        [
            (c0_left_x, c0_front_y),
            (c1_front_r[0], c1_front_r[1]),
            (c1_front_r[0] + 1.2, c2_front_y),
            (c4_front_r[0], min(c2_front_y, c3_front_y, c4_front_r[1])),
            (c4_mid_r[0], c5_front_l[1] - 0.5),
            (c5_front_r[0], c5_front_r[1]),
            (c5_mid_r[0], c6_front_r[1] - 0.5),
            (c6_front_r[0], c6_front_r[1]),
            (c6_back_r[0], c6_back_r[1]),
            (c6_back_top[0], c6_back_top[1]),
            (c3_back_top[0], c3_back_top[1] + 0.5),
            (c2_back_l[0], c2_back_l[1]),
            (c1_back_top[0], max(c0_back_y, c1_back_top[1])),
            (c0_left_x, max(c0_back_y, c1_back_top[1])),
        ]
    )

    t3_h, n_h, u2_h, u3_h = (cap_hull_2d(i) for i in ('T3', 'N', 'U2', 'U3'))
    t3_fl = min(t3_h, key=lambda p: p[0] + 0.3 * p[1])
    n_fr = min(n_h, key=lambda p: p[1] - 0.3 * p[0])
    u3_fr = max(u3_h, key=lambda p: p[0] - 0.2 * p[1])
    u3_br = max(u3_h, key=lambda p: p[0] + 0.8 * p[1])
    u2_bl = max(u2_h, key=lambda p: p[1] - 0.3 * p[0])
    u2_fl = min(u2_h, key=lambda p: p[0] + 0.2 * p[1])
    t3_br = max(t3_h, key=lambda p: p[1] + 0.3 * p[0])
    t3_bl = max(t3_h, key=lambda p: p[1] - 0.5 * p[0])

    thumb_poly = dedup_poly(
        [
            t3_fl,
            n_fr,
            u3_fr,
            u3_br,
            u2_bl,
            (u2_fl[0], t3_br[1] + 0.8),
            t3_bl,
        ]
    )

    # Outer outline datums from keyframes and controller box
    well_min_x0 = min(p[0] for p in main_poly)
    well_max_x0 = max(p[0] for p in main_poly)
    lowest_key_y0 = min(keys_by_id[i]['matrix'][1][3] for i in (FRONT_IDS | THUMB_IDS))
    openings_min_y0 = min(min(p[1] for p in main_poly), min(p[1] for p in thumb_poly))

    # Slanted thumb outer edge direction from N -> U3 outer corners
    tdx, tdy = u3_br[0] - n_fr[0], u3_br[1] - n_fr[1]
    tlen = math.hypot(tdx, tdy)
    thumb_n = (tdy / tlen, -tdx / tlen)  # outward normal (+x, -y)
    thumb_side_d0 = max(p[0] * thumb_n[0] + p[1] * thumb_n[1] for p in thumb_poly)

    # Back cap centers (at z=0) for back wall envelope
    cap_backs = {}
    for kid, k in keys_by_id.items():
        if kid not in THUMB_IDS:
            u = float(k['size'].rstrip('u'))
            cap_backs[kid] = key_world_pt(k, 0.0, (19.0 * u - 1.0) / 2.0, 0.0)[:2]
    back_peak_y0 = max(xy[1] for xy in cap_backs.values())
    c0_back_y0 = cap_backs['c0r0'][1]

    # Controller board box center and axes
    b_corners = board_npz['board'][:4]
    ctrl_cx = sum(p[0] for p in b_corners) / 4.0
    ctrl_cy = sum(p[1] for p in b_corners) / 4.0
    edges = [
        (b_corners[(i + 1) % 4][0] - b_corners[i][0], b_corners[(i + 1) % 4][1] - b_corners[i][1])
        for i in range(4)
    ]
    longest = max(edges, key=lambda e: math.hypot(e[0], e[1]))
    elen = math.hypot(longest[0], longest[1])
    u_axis = (longest[0] / elen, longest[1] / elen)
    if u_axis[1] < 0:
        u_axis = (-u_axis[0], -u_axis[1])
    w_axis = (u_axis[1], -u_axis[0])

    return {
        'keys': kf,
        'keys_by_id': keys_by_id,
        'col_groups': col_groups,
        'floor_z': floor_z,
        'lowest_z0': lowest_z0,
        'main_poly': main_poly,
        'main_miters': miter_vectors(main_poly),
        'thumb_poly': thumb_poly,
        'thumb_miters': miter_vectors(thumb_poly),
        'well_min_x0': well_min_x0,
        'well_max_x0': well_max_x0,
        'lowest_key_y0': lowest_key_y0,
        'openings_min_y0': openings_min_y0,
        'thumb_n': thumb_n,
        'thumb_side_d0': thumb_side_d0,
        'back_peak_y0': back_peak_y0,
        'c0_back_y0': c0_back_y0,
        'peak_x0': float(keys_by_id['T3']['matrix'][0][3]),
        'ctrl_center0': (ctrl_cx, ctrl_cy),
        'ctrl_u_axis': u_axis,
        'ctrl_w_axis': w_axis,
    }


# ---------------------------------------------------------------- parametric SolidCraft script builder
def resolve_parameter_values(settings):
    """Map settings dict ({internal_key_or_public_name: value}) onto CASE_PARAMETERS."""
    values = {}
    for public_name, internal_key, default_val, unit, _ in CASE_PARAMETERS:
        if public_name in settings:
            raw = settings[public_name]
        elif internal_key in settings:
            raw = settings[internal_key]
        else:
            raw = default_val
        if isinstance(raw, str):
            val = 1.0 if raw in ('1', 'true', 'True') else 0.0 if raw in ('0', 'false', 'False') else float(raw)
        elif isinstance(raw, bool):
            val = 1.0 if raw else 0.0
        else:
            val = float(raw)
        values[public_name] = (val, unit)
    return values


def build_solidcraft_commands(settings=None, halves=('L', 'R')):
    """Return (commands_list, metadata_dict) for building `odyssey_case.sc`."""
    settings = settings or {}
    datums = load_layout_datums()
    param_vals = resolve_parameter_values(settings)
    cmds = []

    # 1. User parameters (no hardcoded feature values)
    for public_name, _, _, unit, comment in CASE_PARAMETERS:
        val, u_str = param_vals[public_name]
        expr = f'{val:g} {u_str}'.strip() if u_str else f'{int(round(val))}'
        params = {'name': public_name, 'expression': expr, 'comment': comment}
        if not u_str:
            params['unit'] = ''
        cmds.append({'command': 'parameters.add', 'params': params})

    cmds.append(
        {
            'command': 'parameters.add',
            'params': {
                'name': 'half_spacing',
                'expression': '250 mm',
                'comment': 'Center-to-center spacing between left and right halves in assembly view',
            },
        }
    )

    # 2. Derived formula parameters linking layout datums to user parameters
    tnx, tny = datums['thumb_n']
    td0 = datums['thumb_side_d0']
    lowest_z0 = datums['lowest_z0']
    well_min_x0 = datums['well_min_x0']
    well_max_x0 = datums['well_max_x0']
    lowest_key_y0 = datums['lowest_key_y0']
    openings_min_y0 = datums['openings_min_y0']
    back_peak_y0 = datums['back_peak_y0']
    c0_back_y0 = datums['c0_back_y0']
    peak_x0 = datums['peak_x0']
    ctrl_cx0, ctrl_cy0 = datums['ctrl_center0']
    ux, uy = datums['ctrl_u_axis']
    wx, wy = datums['ctrl_w_axis']

    # Slanted thumb outer wall: tnx * x + tny * y = td0 + key_clearance + thumb_margin
    # -> x(y) = (td0 + key_clearance + thumb_margin - tny * y) / tnx
    # -> y(x) = (td0 + key_clearance + thumb_margin - tnx * x) / tny
    shelf_x0 = max(well_max_x0 + 40.61 + 1.0, (td0 + 1.0 + 10.0) / tnx)
    # Reference controller center in shelf bay (from board_box shifted -37.524 mm along U and -6.250 mm along W)
    cx_base = ctrl_cx0 - 37.524 * ux - 6.250 * wx
    cy_base = ctrl_cy0 - 37.524 * uy - 6.250 * wy

    derived = [
        (
            'key_lift',
            f'max(0 mm, cover_thickness + 1.0 mm - {lowest_z0:.4f} mm)',
            'Vertical lift of all 37 keys keeping sockets 1 mm above cover',
        ),
        (
            'pinky_x',
            f'{well_min_x0:.4f} mm - key_clearance - pinky_margin',
            'Outer pinky wall X coordinate',
        ),
        (
            'shelf_x',
            f'max({well_max_x0 + 40.61:.4f} mm + key_clearance, {td0 / tnx:.4f} mm + (key_clearance + thumb_margin) / {tnx:.5f})',
            'Inner display-shelf straight wall X coordinate',
        ),
        (
            'palm_front_y',
            f'{lowest_key_y0:.4f} mm - palm_length',
            'Front edge Y coordinate of palm rest',
        ),
        (
            'thumb_side_d',
            f'{td0:.4f} mm + key_clearance + thumb_margin',
            'Signed offset of slanted thumb side wall',
        ),
        (
            'palm_front_inner_x',
            f'(thumb_side_d - ({tny:.6f}) * palm_front_y) / {tnx:.6f}',
            'Front-inner corner X coordinate along slanted thumb edge',
        ),
        (
            'thumb_bend_y',
            f'min(12.0 mm, (thumb_side_d - ({tnx:.6f}) * shelf_x) / ({tny:.6f}))',
            'Y coordinate where slanted thumb side meets straight inner shelf wall',
        ),
        (
            'back_inner_y',
            f'{back_peak_y0:.4f} mm + back_margin',
            'Back wall Y coordinate at inner shelf corner',
        ),
        (
            'back_bend_y',
            f'{back_peak_y0 - 2.40:.4f} mm + back_margin',
            'Back wall Y coordinate at shallow back bend',
        ),
        (
            'back_pinky_y',
            f'{c0_back_y0 + 3.10:.4f} mm + back_margin',
            'Back wall Y coordinate at pinky corner',
        ),
        (
            'seam_y',
            f'{openings_min_y0:.4f} mm - key_clearance - split_offset',
            'Y coordinate of split plane between case and palm rest',
        ),
        (
            'eff_skin',
            'max(skin_min, top_skin - 0.35 * board_clearance)',
            'Effective top shell thickness accounting for board clearance',
        ),
        (
            'insert_hole_d',
            'max(3.0 mm, insert_diameter - 0.15 mm)',
            'Heat-set M3 insert blind hole diameter',
        ),
        (
            'insert_hole_depth',
            'max(insert_length + 1.0 mm, (screw_head_diameter - 6.72 mm) / 2 + 8.49 mm - cover_thickness)',
            'Heat-set M3 insert blind hole depth',
        ),
        (
            'ear_height',
            'insert_hole_depth + 1.2 mm',
            'Height of insert ear posts above bottom cover',
        ),
        (
            'ear_inset',
            'wall_thickness + cover_clearance + screw_head_diameter / 2 + 1.0 mm',
            'Inward inset from outer wall to corner ear center',
        ),
        (
            'seam_ear_offset',
            'max(4.8 mm, cover_clearance / 2 + screw_head_diameter / 2 + 1.25 mm)',
            'Offset from split seam to seam ear centers',
        ),
        (
            'seam_bolt_z',
            'cover_thickness + 6.0 mm',
            'Height of horizontal M3 seam bolts joining case and palm rest',
        ),
        (
            'usb_eff_z',
            'max(usb_port_height, cover_thickness + 7.8 mm)',
            'Effective USB-C port center Z clearing bottom cover ledge',
        ),
        (
            'ctrl_shift',
            '0.85 * (usb_cable_bend_radius - 10.0 mm)',
            'Forward shift of controller board along its axis for stiffer USB bend radius',
        ),
        (
            'ctrl_u_delta',
            f'max((seam_y + 53.0 mm) - {cy_base:.4f} mm, (back_margin - 9.0 mm) - ctrl_shift)',
            'Net shift of controller board along U_AXIS clearing both back cable bend and front seam bulkhead',
        ),
        (
            'ctrl_cx',
            f'{cx_base:.4f} mm + ({ux:.6f}) * ctrl_u_delta + ({wx:.6f}) * (shelf_x - {shelf_x0:.4f} mm)',
            'Controller board center X',
        ),
        (
            'ctrl_cy',
            f'{cy_base:.4f} mm + ({uy:.6f}) * ctrl_u_delta + ({wy:.6f}) * (shelf_x - {shelf_x0:.4f} mm)',
            'Controller board center Y',
        ),
        (
            'ctrl_bot_z',
            'cover_thickness + battery_slot + 2.75 mm',
            'Underside Z of controller PCB above battery slot and pin tips',
        ),
        (
            'usb_x',
            f'{cx_base + 15.8381:.4f} mm + ({wx:.6f}) * (shelf_x - {shelf_x0:.4f} mm) - usb_port_offset',
            'Back-wall USB-C panel cutout center X',
        ),
        (
            'switch_x',
            'usb_x - 27.6 mm - switch_offset',
            'Back-wall slide switch cutout center X',
        ),
        (
            'oled_cx',
            'shelf_x - display_wall_margin - 5.98 mm',
            'OLED display window center X',
        ),
    ]
    for name, expr, comment in derived:
        cmds.append({'command': 'parameters.add', 'params': {'name': name, 'expression': expr, 'comment': comment}})

    # Evaluate default outer polygon vertices to compute exact constant outward miter vectors
    def eval_default_outer():
        kc = param_vals['key_clearance'][0]
        pm = param_vals['pinky_margin'][0]
        bm = param_vals['back_margin'][0]
        tm = param_vals['thumb_margin'][0]
        pl = param_vals['palm_length'][0]
        px = well_min_x0 - kc - pm
        tsd = td0 + kc + tm
        sx = max(well_max_x0 + 40.61 + kc, tsd / tnx)
        pfy = lowest_key_y0 - pl
        pfix = (tsd - tny * pfy) / tnx
        tby = min(12.0, (tsd - tnx * sx) / tny)
        biy = back_peak_y0 + bm
        bby = back_peak_y0 - 2.40 + bm
        bpy = c0_back_y0 + 3.10 + bm
        return [(px, pfy), (pfix, pfy), (sx, tby), (sx, biy), (-12.0, bby), (px, bpy)]

    outer_default_pts = eval_default_outer()
    outer_miters = miter_vectors(outer_default_pts)
    outer_base_exprs = [
        ('pinky_x', 'palm_front_y'),
        ('palm_front_inner_x', 'palm_front_y'),
        ('shelf_x', 'thumb_bend_y'),
        ('shelf_x', 'back_inner_y'),
        ('-12.0 mm', 'back_bend_y'),
        ('pinky_x', 'back_pinky_y'),
    ]

    def add_filleted_hex_sketch(sk_name, inward_expr=None):
        if inward_expr is None:
            pts = [[x, y] for x, y in outer_base_exprs]
            r_fp = 'min(palm_corner_radius, 0.42 * palm_length)'
            r_fi = 'min(1.25 * palm_corner_radius, 0.52 * palm_length)'
            r_tb = '45 mm'
            r_bi = 'min(corner_radius, 34 mm)'
            r_bb = '60 mm'
            r_bp = 'min(corner_radius, 32 mm)'
        else:
            pts = offset_poly_exprs(outer_base_exprs, outer_miters, inward_expr, sign=-1.0)
            d = f'({inward_expr})'
            r_fp = f'max(0.5 mm, min(palm_corner_radius, 0.42 * palm_length) - {d})'
            r_fi = f'max(0.5 mm, min(1.25 * palm_corner_radius, 0.52 * palm_length) - {d})'
            r_tb = f'max(0.5 mm, 45 mm - {d})'
            r_bi = f'max(0.5 mm, min(corner_radius, 34 mm) - {d})'
            r_bb = f'max(0.5 mm, 60 mm - {d})'
            r_bp = f'max(0.5 mm, min(corner_radius, 32 mm) - {d})'

        cmds.extend(
            [
                {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': sk_name}},
                {'command': 'sketch.line', 'params': {'points': pts, 'closed': True}},
                {'command': 'sketch.fillet', 'params': {'a': 'l6', 'b': 'l1', 'radius': r_fp}},
                {'command': 'sketch.fillet', 'params': {'a': 'l1', 'b': 'l2', 'radius': r_fi}},
                {'command': 'sketch.fillet', 'params': {'a': 'l2', 'b': 'l3', 'radius': r_tb}},
                {'command': 'sketch.fillet', 'params': {'a': 'l3', 'b': 'l4', 'radius': r_bi}},
                {'command': 'sketch.fillet', 'params': {'a': 'l4', 'b': 'l5', 'radius': r_bb}},
                {'command': 'sketch.fillet', 'params': {'a': 'l5', 'b': 'l6', 'radius': r_bp}},
                {'command': 'sketch.finish', 'params': {}},
            ]
        )

    # 3. Outer sculpted shell
    add_filleted_hex_sketch('OuterPlanSk', inward_expr=None)
    cmds.append(
        {
            'command': 'solid.extrude',
            'params': {
                'sketch': 'OuterPlanSk',
                'distance': '95 mm',
                'name': 'OuterPlanExtrude',
                'body_name': 'case_L',
            },
        }
    )

    apex_x_expr = f'{peak_x0:.4f} mm + palm_apex_offset'
    sections_spec = [
        (
            'Front',
            'palm_front_y - 8 mm',
            [
                ('pinky_x - 12 mm', 'palm_front_pinky_height + key_lift'),
                ('-22 mm', '0.45 * (palm_front_pinky_height + key_lift) + 0.55 * (palm_front_height + key_lift)'),
                (apex_x_expr, 'palm_front_height + key_lift'),
                (
                    'shelf_x + 14 mm',
                    f'palm_front_height + key_lift - (shelf_x + 14 mm - ({apex_x_expr})) * tan(palm_inner_slope)',
                ),
            ],
        ),
        (
            'MidPalm',
            '0.5 * (palm_front_y + seam_y)',
            [
                (
                    'pinky_x - 12 mm',
                    '0.52 * (palm_front_pinky_height + key_lift) + 0.48 * (28.0 mm + rim_front + side_lift + key_lift)',
                ),
                ('-22 mm', '37.2 mm + 0.5 * palm_apex_height + key_lift'),
                (
                    apex_x_expr,
                    '0.45 * (palm_front_height + key_lift) + 0.55 * (42.8 mm + rim_thumb + palm_apex_height + key_lift)',
                ),
                (
                    'shelf_x + 14 mm',
                    f'0.45 * (palm_front_height + key_lift) + 0.55 * (42.8 mm + rim_thumb + palm_apex_height + key_lift) - (shelf_x + 14 mm - ({apex_x_expr})) * tan(palm_inner_slope)',
                ),
            ],
        ),
        (
            'Crest',
            '-36.0 mm',
            [
                ('pinky_x - 12 mm', '28.0 mm + rim_front + side_lift + key_lift'),
                ('-20 mm', '38.0 mm + rim_front + key_lift'),
                (apex_x_expr, '41.6 mm + rim_thumb + palm_apex_height + key_lift'),
                (
                    'shelf_x + 14 mm',
                    '40.2 mm + rim_thumb + 0.5 * side_lift + key_lift - 0.30 * (shelf_x - 70 mm) * tan(palm_inner_slope)',
                ),
            ],
        ),
        (
            'HomeSaddle',
            '15.0 mm',
            [
                ('pinky_x - 12 mm', '14.8 mm + rim_side + side_lift + key_lift'),
                ('-22 mm', '18.5 mm + rim_side + key_lift'),
                ('18 mm', '30.5 mm + rim_side + key_lift'),
                ('58 mm', '52.8 mm + 0.5 * side_lift + key_lift'),
                ('shelf_x + 14 mm', '52.1 mm + 0.5 * side_lift + key_lift'),
            ],
        ),
        (
            'UpperWell',
            '50.0 mm',
            [
                ('pinky_x - 12 mm', '24.5 mm + rim_side + side_lift + key_lift'),
                ('-22 mm', '27.0 mm + rim_side + key_lift'),
                ('18 mm', '40.8 mm + rim_side + key_lift'),
                ('58 mm', '63.4 mm + 0.5 * side_lift + key_lift'),
                ('shelf_x + 14 mm', '62.7 mm + 0.5 * side_lift + key_lift'),
            ],
        ),
        (
            'BackWall',
            'back_inner_y + 14 mm',
            [
                ('pinky_x - 12 mm', '32.0 mm + rim_back + side_lift + key_lift'),
                ('-25 mm', '35.8 mm + rim_back + key_lift'),
                ('15 mm', '54.5 mm + rim_back + key_lift'),
                ('58 mm', '63.2 mm + rim_back + 0.5 * side_lift + key_lift'),
                ('shelf_x + 14 mm', '62.5 mm + rim_back + 0.5 * side_lift + key_lift'),
            ],
        ),
    ]

    def build_surface_loft_sections(prefix, z_shift_expr=None):
        sec_refs = []
        for sname, y_expr, pts in sections_spec:
            sk = f'{prefix}_{sname}'
            sec_refs.append({'sketch': sk})
            if z_shift_expr:
                spline_pts = [[xe, f'-(({ze}) - ({z_shift_expr}))'] for xe, ze in pts]
            else:
                spline_pts = [[xe, f'-({ze})'] for xe, ze in pts]
            cmds.extend(
                [
                    {'command': 'sketch.create', 'params': {'plane': 'XZ', 'offset': y_expr, 'name': sk}},
                    {'command': 'sketch.spline.fit_point', 'params': {'points': spline_pts}},
                    {
                        'command': 'sketch.line',
                        'params': {
                            'points': ['s1.end', [pts[-1][0], '8 mm'], [pts[0][0], '8 mm'], 's1.start']
                        },
                    },
                    {'command': 'sketch.finish', 'params': {}},
                ]
            )
        return sec_refs

    top_secs = build_surface_loft_sections('TopSec', z_shift_expr=None)
    cmds.append(
        {
            'command': 'solid.loft',
            'params': {
                'sections': top_secs,
                'operation': 'intersect',
                'targets': ['case_L'],
                'name': 'SculptTopSurface',
            },
        }
    )

    # Outer top edge fillet (pick front edge midpoint at initial parameter state; topological follow handles edits)
    pfy0 = lowest_key_y0 - param_vals['palm_length'][0]
    kl0 = max(0.0, param_vals['cover_thickness'][0] + 1.0 - lowest_z0)
    pfz0 = param_vals['palm_front_height'][0] + kl0
    if param_vals['top_edge_round'][0] > 0.05:
        cmds.append(
            {
                'command': 'solid.fillet',
                'params': {
                    'body': 'case_L',
                    'edges': [[0.0, round(pfy0, 3), round(pfz0, 2)]],
                    'radius': 'max(0.2 mm, top_edge_round)',
                    'name': 'OuterTopEdgeRound',
                },
            }
        )

    # 4. Hollow interior cavity, cover ledge, bottom cover recess & solid seam bulkhead
    add_filleted_hex_sketch('CoverRecessSk', inward_expr='wall_thickness')
    cmds.append(
        {
            'command': 'solid.extrude',
            'params': {
                'sketch': 'CoverRecessSk',
                'distance': 'cover_thickness',
                'operation': 'cut',
                'targets': ['case_L'],
                'name': 'BottomCoverRecess',
            },
        }
    )

    add_filleted_hex_sketch('LedgeOpeningSk', inward_expr='wall_thickness + cover_ledge')
    cmds.append(
        {
            'command': 'solid.extrude',
            'params': {
                'sketch': 'LedgeOpeningSk',
                'start_offset': '-4.0 mm',
                'distance': '95 mm',
                'operation': 'new',
                'body_name': 'InteriorCutter',
                'name': 'LedgeCoreExtrude',
            },
        }
    )

    add_filleted_hex_sketch('UpperWallSk', inward_expr='wall_thickness')
    cmds.append(
        {
            'command': 'solid.extrude',
            'params': {
                'sketch': 'UpperWallSk',
                'start_offset': 'cover_thickness + 2.0 mm + cover_ledge',
                'distance': '85 mm',
                'operation': 'join',
                'targets': ['InteriorCutter'],
                'name': 'UpperInteriorExtrude',
            },
        }
    )

    inner_secs = build_surface_loft_sections('InnerSec', z_shift_expr='eff_skin')
    cmds.append(
        {
            'command': 'solid.loft',
            'params': {
                'sections': inner_secs,
                'operation': 'intersect',
                'targets': ['InteriorCutter'],
                'name': 'InnerTopCeiling',
            },
        }
    )

    # Remove the 10 mm seam bulkhead band [seam_y - 5 mm, seam_y + 5 mm] from InteriorCutter
    # so case_L and palm_L retain a solid 5 mm + 5 mm internal bolting bulkhead across the split seam!
    cmds.extend(
        [
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': 'BulkheadKeepSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['pinky_x - 20 mm', 'seam_y - 5.0 mm'],
                        ['shelf_x + 20 mm', 'seam_y - 5.0 mm'],
                        ['shelf_x + 20 mm', 'seam_y + 5.0 mm'],
                        ['pinky_x - 20 mm', 'seam_y + 5.0 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'BulkheadKeepSk',
                    'start_offset': '0.0 mm',
                    'distance': '95 mm',
                    'operation': 'cut',
                    'targets': ['InteriorCutter'],
                    'name': 'PreserveSeamBulkhead',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_L',
                    'tools': ['InteriorCutter'],
                    'operation': 'cut',
                    'keep_tools': False,
                    'name': 'HollowCaseAndPalm',
                },
            },
        ]
    )

    # 5. Cut unified MainWell and Thumb openings (driven by key_clearance)
    main_base_exprs = [(f'{x:.4f} mm', f'{y:.4f} mm') for x, y in datums['main_poly']]
    thumb_base_exprs = [(f'{x:.4f} mm', f'{y:.4f} mm') for x, y in datums['thumb_poly']]

    def add_opening_sketch(sk_name, base_exprs, miters, extra_expr='key_clearance', r_fillet='1.2 mm'):
        pts = offset_poly_exprs(base_exprs, miters, extra_expr, sign=1.0)
        n = len(pts)
        cmds.append({'command': 'sketch.create', 'params': {'plane': 'XY', 'name': sk_name}})
        cmds.append({'command': 'sketch.line', 'params': {'points': pts, 'closed': True}})
        for i in range(1, n + 1):
            nxt = 1 if i == n else i + 1
            cmds.append({'command': 'sketch.fillet', 'params': {'a': f'l{i}', 'b': f'l{nxt}', 'radius': r_fillet}})
        cmds.append({'command': 'sketch.finish', 'params': {}})

    add_opening_sketch('MainOpeningSk', main_base_exprs, datums['main_miters'], 'key_clearance', 'opening_edge_round')
    cmds.append(
        {
            'command': 'solid.extrude',
            'params': {
                'sketch': 'MainOpeningSk',
                'start_offset': 'cover_thickness + 2.0 mm',
                'distance': '90 mm',
                'operation': 'cut',
                'targets': ['case_L'],
                'name': 'CutMainWellOpening',
            },
        }
    )

    add_opening_sketch('ThumbOpeningSk', thumb_base_exprs, datums['thumb_miters'], 'key_clearance', 'opening_edge_round')
    cmds.append(
        {
            'command': 'solid.extrude',
            'params': {
                'sketch': 'ThumbOpeningSk',
                'start_offset': 'cover_thickness + 2.0 mm',
                'distance': '90 mm',
                'operation': 'cut',
                'targets': ['case_L'],
                'name': 'CutThumbOpening',
            },
        }
    )

    # 6. Build 37-key stepped WellCradle + ThumbCradle and join into the openings' collar
    keys_by_id = datums['keys_by_id']
    col_groups = datums['col_groups']
    floor_z = datums['floor_z']
    col_spans = [
        (-14.5, 10.8, 7.5),   # c0: reaches into outer pinky collar
        (-9.4, 9.3, 11.0),    # c1: drops down to c2
        (-13.5, 10.8, 6.5),   # c2: tucks under c1 & extends forward beside c1r4
        (-9.4, 12.8, 6.5),    # c3: tucks under c4
        (-9.2, 13.5, 16.5),   # c4: drops to c3, reaches into front-right collar beside c4r4
        (-9.2, 13.5, 16.5),   # c5: drops to c4, reaches into collar beside c5r3
        (-9.2, 15.0, 17.5),   # c6: drops to c5, reaches into inner shelf collar
    ]

    for ci, (cids, (x_neg, x_pos, thick)) in enumerate(zip(col_groups, col_spans)):
        mid_k = keys_by_id[cids[len(cids) // 2]]
        M_mid = mid_k['matrix']
        n_col = vec_norm([M_mid[0][0], M_mid[1][0], M_mid[2][0]])
        raw_u = [0.0, 1.0, 0.0]
        u_col = vec_norm(vec_sub(raw_u, vec_scale(n_col, vec_dot(raw_u, n_col))))
        v_col = vec_norm(vec_cross(n_col, u_col))
        ox, oy, oz = M_mid[0][3], M_mid[1][3], M_mid[2][3] - floor_z

        top_pts = []
        for ki, kid in enumerate(cids):
            M = keys_by_id[kid]['matrix']
            kc = [M[0][3] - ox, M[1][3] - oy, (M[2][3] - floor_z) - oz]
            ky = [M[0][1], M[1][1], M[2][1]]
            ext_back = 14.5 if ki == 0 else 8.8
            # Extend c2 front ribbon forward under/beside c1r4 so c1r4's +x collar is sealed
            ext_front = 28.0 if (ci == 2 and ki == len(cids) - 1) else (14.5 if ki == len(cids) - 1 else 8.8)
            p_back = vec_add(kc, vec_scale(ky, ext_back))
            p_front = vec_add(kc, vec_scale(ky, -ext_front))
            top_pts.append((vec_dot(p_back, u_col), vec_dot(p_back, v_col)))
            top_pts.append((vec_dot(p_front, u_col), vec_dot(p_front, v_col)))

        bot_pts = [[round(ux_v, 4), round(vy_v - thick, 4)] for ux_v, vy_v in reversed(top_pts)]
        poly = [[round(ux_v, 4), round(vy_v, 4)] for ux_v, vy_v in top_pts] + bot_pts
        sk_name = f'ColRibbonSk_{ci}'
        op = 'new' if ci == 0 else 'join'
        target_kw = {'body_name': 'WellCradle'} if ci == 0 else {'targets': ['WellCradle']}
        cmds.extend(
            [
                {
                    'command': 'sketch.create',
                    'params': {
                        'plane': {
                            'origin': [f'{ox:.4f} mm', f'{oy:.4f} mm', f'{oz:.4f} mm + key_lift'],
                            'x_dir': u_col,
                            'y_dir': v_col,
                        },
                        'offset': f'{x_neg:.3f} mm',
                        'name': sk_name,
                    },
                },
                {'command': 'sketch.line', 'params': {'points': poly, 'closed': True}},
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': sk_name,
                        'distance': f'{x_pos - x_neg:.3f} mm',
                        'operation': op,
                        'name': f'ColRibbon_{ci}',
                        **target_kw,
                    },
                },
            ]
        )

    # Trim WellCradle horizontally to MainOpening + 1.8 mm collar flange and vertically below outer skin
    add_opening_sketch('MainCollarTrimSk', main_base_exprs, datums['main_miters'], 'key_clearance + 1.8 mm', '1.5 mm')
    cmds.append(
        {
            'command': 'solid.extrude',
            'params': {
                'sketch': 'MainCollarTrimSk',
                'start_offset': 'cover_thickness + 1.5 mm',
                'distance': '85 mm',
                'operation': 'intersect',
                'targets': ['WellCradle'],
                'name': 'TrimWellCradleCollar',
            },
        }
    )

    # Thumb cradle (lower row T3, T2, N + upper row U2, U3)
    thumb_rows = [
        (['T3', 'T2', 'N'], -14.5, 13.8, 7.0),
        (['U2', 'U3'], -11.8, 14.5, 9.0),
    ]
    for ri, (rids, y_neg, y_pos, thick) in enumerate(thumb_rows):
        mid_k = keys_by_id[rids[len(rids) // 2]]
        M_mid = mid_k['matrix']
        M0, M1 = keys_by_id[rids[0]]['matrix'], keys_by_id[rids[-1]]['matrix']
        u_row = vec_norm([M1[0][3] - M0[0][3], M1[1][3] - M0[1][3], 0.0])
        n_row = [-u_row[1], u_row[0], 0.0]
        v_row = vec_norm(vec_cross(n_row, u_row))
        if v_row[2] < 0:
            n_row = [-n_row[0], -n_row[1], -n_row[2]]
            v_row = vec_norm(vec_cross(n_row, u_row))
        ox, oy, oz = M_mid[0][3], M_mid[1][3], M_mid[2][3] - floor_z

        top_pts = []
        for ki, kid in enumerate(rids):
            M = keys_by_id[kid]['matrix']
            kc = [M[0][3] - ox, M[1][3] - oy, (M[2][3] - floor_z) - oz]
            kx = [M[0][0], M[1][0], M[2][0]]
            ext_l = 14.5 if ki == 0 else 8.8
            ext_r = 14.5 if ki == len(rids) - 1 else 8.8
            p_l = vec_add(kc, vec_scale(kx, -ext_l))
            p_r = vec_add(kc, vec_scale(kx, ext_r))
            top_pts.append((vec_dot(p_l, u_row), vec_dot(p_l, v_row)))
            top_pts.append((vec_dot(p_r, u_row), vec_dot(p_r, v_row)))

        bot_pts = [[round(ux_v, 4), round(vy_v - thick, 4)] for ux_v, vy_v in reversed(top_pts)]
        poly = [[round(ux_v, 4), round(vy_v, 4)] for ux_v, vy_v in top_pts] + bot_pts
        sk_name = f'ThumbRibbonSk_{ri}'
        op = 'new' if ri == 0 else 'join'
        target_kw = {'body_name': 'ThumbCradle'} if ri == 0 else {'targets': ['ThumbCradle']}
        cmds.extend(
            [
                {
                    'command': 'sketch.create',
                    'params': {
                        'plane': {
                            'origin': [f'{ox:.4f} mm', f'{oy:.4f} mm', f'{oz:.4f} mm + key_lift'],
                            'x_dir': u_row,
                            'y_dir': v_row,
                        },
                        'offset': f'{y_neg:.3f} mm',
                        'name': sk_name,
                    },
                },
                {'command': 'sketch.line', 'params': {'points': poly, 'closed': True}},
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': sk_name,
                        'distance': f'{y_pos - y_neg:.3f} mm',
                        'operation': op,
                        'name': f'ThumbRibbon_{ri}',
                        **target_kw,
                    },
                },
            ]
        )

    add_opening_sketch(
        'ThumbCollarTrimSk', thumb_base_exprs, datums['thumb_miters'], 'key_clearance + 1.8 mm', '1.5 mm'
    )
    cmds.append(
        {
            'command': 'solid.extrude',
            'params': {
                'sketch': 'ThumbCollarTrimSk',
                'start_offset': 'cover_thickness + 1.5 mm',
                'distance': '85 mm',
                'operation': 'intersect',
                'targets': ['ThumbCradle'],
                'name': 'TrimThumbCradleCollar',
            },
        }
    )

    # Cut all 37 MX switch 14x14 bores, 1.2 mm clip ledges, and 4.7 mm under-plate socket recesses
    for k in datums['keys']:
        kid = k['id']
        M = k['matrix']
        if kid in TURNED_THUMBS:
            x_dir = [M[0][1], M[1][1], M[2][1]]
            y_dir = [-M[0][0], -M[1][0], -M[2][0]]
        else:
            x_dir = [M[0][0], M[1][0], M[2][0]]
            y_dir = [M[0][1], M[1][1], M[2][1]]
        ox, oy, oz = M[0][3], M[1][3], M[2][3] - floor_z
        orig = [f'{ox:.4f} mm', f'{oy:.4f} mm', f'{oz:.4f} mm + key_lift']
        target = 'ThumbCradle' if kid in THUMB_IDS else 'WellCradle'

        cmds.extend(
            [
                {
                    'command': 'sketch.create',
                    'params': {'plane': {'origin': orig, 'x_dir': x_dir, 'y_dir': y_dir}, 'offset': '4.0 mm', 'name': f'SwHoleSk_{kid}'},
                },
                {
                    'command': 'sketch.draw.dimensioned',
                    'params': {
                        'command': 'sketch.rectangle.center',
                        'params': {'center': [0, 0], 'corner': [7.0, 7.0]},
                        'dimensions': {'width': '14.0 mm', 'height': '14.0 mm'},
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': f'SwHoleSk_{kid}',
                        'distance': '26.0 mm',
                        'direction': 'negative',
                        'operation': 'cut',
                        'targets': [target],
                        'name': f'SwHole_{kid}',
                    },
                },
                {
                    'command': 'sketch.create',
                    'params': {'plane': {'origin': orig, 'x_dir': x_dir, 'y_dir': y_dir}, 'offset': '-1.2 mm', 'name': f'ClipSk_{kid}'},
                },
                {
                    'command': 'sketch.draw.dimensioned',
                    'params': {
                        'command': 'sketch.rectangle.center',
                        'params': {'center': [0, 0], 'corner': [2.5, 7.8]},
                        'dimensions': {'width': '5.0 mm', 'height': '15.6 mm'},
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': f'ClipSk_{kid}',
                        'distance': '20.0 mm',
                        'direction': 'negative',
                        'operation': 'cut',
                        'targets': [target],
                        'name': f'ClipCut_{kid}',
                    },
                },
                {
                    'command': 'sketch.create',
                    'params': {'plane': {'origin': orig, 'x_dir': x_dir, 'y_dir': y_dir}, 'offset': '-4.7 mm', 'name': f'UnderSk_{kid}'},
                },
                {
                    'command': 'sketch.draw.dimensioned',
                    'params': {
                        'command': 'sketch.rectangle.center',
                        'params': {'center': [0, 0], 'corner': [8.0, 8.0]},
                        'dimensions': {'width': '16.0 mm', 'height': '16.0 mm'},
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': f'UnderSk_{kid}',
                        'distance': '18.0 mm',
                        'direction': 'negative',
                        'operation': 'cut',
                        'targets': [target],
                        'name': f'UnderCut_{kid}',
                    },
                },
            ]
        )

    # Ensure cradles never protrude above the sub-skin ceiling around their collar flange
    sub_skin_secs = build_surface_loft_sections('SubSkinSec', z_shift_expr='0.8 mm')
    cmds.extend(
        [
            {
                'command': 'solid.loft',
                'params': {
                    'sections': sub_skin_secs,
                    'operation': 'intersect',
                    'targets': ['WellCradle'],
                    'name': 'CapWellCradleToSkin',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_L',
                    'tools': ['WellCradle', 'ThumbCradle'],
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'JoinKeyWellAndThumbCradles',
                },
            },
        ]
    )

    # 7. Eight parametric heat-set insert ears (4 in case, 4 in palm) + blind insert bores
    # Exact corner-arc bisector vectors keep every corner ear at perpendicular distance `ear_inset` from the wall
    fi_raw_bx, fi_raw_by = -tnx, 1.0 - tny
    fi_blen = math.hypot(fi_raw_bx, fi_raw_by)
    fi_bx, fi_by = fi_raw_bx / fi_blen, fi_raw_by / fi_blen
    fi_sin_half = math.sqrt(max(0.05, 0.5 * (1.0 - tny)))
    r_fp_expr = 'min(palm_corner_radius, 0.42 * palm_length)'
    r_fi_expr = 'min(1.25 * palm_corner_radius, 0.52 * palm_length)'
    r_bi_expr = 'min(corner_radius, 34 mm)'
    fp_off_expr = f'max(ear_inset, 0.29289 * ({r_fp_expr}) + 0.70711 * ear_inset)'
    bi_off_expr = f'max(ear_inset, 0.29289 * ({r_bi_expr}) + 0.70711 * ear_inset)'
    fi_dist_expr = f'max(ear_inset / {fi_sin_half:.5f}, ({1.0 / fi_sin_half - 1.0:.5f}) * ({r_fi_expr}) + ear_inset)'

    ear_specs = [
        # (name, x_expr, y_expr, group)
        ('CaseBackPinky', 'pinky_x + ear_inset', 'min(55.0 mm, back_pinky_y - ear_inset - 0.85 * min(corner_radius, 32 mm))', 'case'),
        ('CaseBackInner', f'shelf_x - ({bi_off_expr})', f'back_inner_y - ({bi_off_expr})', 'case'),
        ('CaseSeamPinky', 'pinky_x + ear_inset', 'seam_y + seam_ear_offset', 'case'),
        (
            'CaseSeamInner',
            f'(thumb_side_d - ({tny:.6f}) * (seam_y + seam_ear_offset) - ear_inset) / {tnx:.6f}',
            'seam_y + seam_ear_offset',
            'case',
        ),
        ('PalmSeamPinky', 'pinky_x + ear_inset', 'seam_y - seam_ear_offset', 'palm'),
        (
            'PalmSeamInner',
            f'(thumb_side_d - ({tny:.6f}) * (seam_y - seam_ear_offset) - ear_inset) / {tnx:.6f}',
            'seam_y - seam_ear_offset',
            'palm',
        ),
        (
            'PalmFrontPinky',
            f'pinky_x + ({fp_off_expr})',
            f'palm_front_y + ({fp_off_expr})',
            'palm',
        ),
        (
            'PalmFrontInner',
            f'palm_front_inner_x + ({fi_bx:.6f}) * ({fi_dist_expr})',
            f'palm_front_y + ({fi_by:.6f}) * ({fi_dist_expr})',
            'palm',
        ),
    ]

    for ename, ex, ey, _ in ear_specs:
        cmds.extend(
            [
                {
                    'command': 'solid.cylinder',
                    'params': {
                        'base': [ex, ey, 'cover_thickness'],
                        'diameter': 'ear_diameter',
                        'height': 'ear_height',
                        'operation': 'join',
                        'targets': ['case_L'],
                        'name': f'EarPost_{ename}',
                    },
                },
                {
                    'command': 'solid.cylinder',
                    'params': {
                        'base': [ex, ey, 'cover_thickness - 0.2 mm'],
                        'diameter': 'insert_hole_d',
                        'height': 'insert_hole_depth + 0.2 mm',
                        'operation': 'cut',
                        'targets': ['case_L'],
                        'name': f'InsertBore_{ename}',
                    },
                },
            ]
        )

    # 8. Optional OLED 0.91" display window, underside PCB pocket & in-place display_plate_L body
    has_display = param_vals['display_window'][0] >= 0.5
    if has_display:
        # Shelf surface at x ≈ 85 mm rises from Z=52.1 (y=15) to Z=62.7 (y=50) -> Z(42.5) ≈ 60.4 mm, slope ≈ 16.8 deg
        sh_pitch = math.radians(16.8)
        oled_y_dir = [0.0, math.cos(sh_pitch), math.sin(sh_pitch)]
        oled_x_dir = [1.0, 0.0, 0.0]
        oled_orig = ['oled_cx', '42.5 mm', '60.4 mm + 0.5 * side_lift + key_lift']
        oled_plane = {'origin': oled_orig, 'x_dir': oled_x_dir, 'y_dir': oled_y_dir}
        cmds.extend(
            [
                {
                    'command': 'sketch.create',
                    'params': {
                        'plane': oled_plane,
                        'offset': '-1.4 mm',
                        'name': 'OledWindowSk',
                    },
                },
                {
                    'command': 'sketch.draw.dimensioned',
                    'params': {
                        'command': 'sketch.rectangle.center',
                        'params': {'center': [0, 0], 'corner': [5.98, 15.2]},
                        'dimensions': {'width': '11.96 mm', 'height': '30.40 mm'},
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': 'OledWindowSk',
                        'distance': '14.0 mm',
                        'operation': 'cut',
                        'targets': ['case_L'],
                        'name': 'CutOledWindow',
                    },
                },
                {
                    'command': 'sketch.create',
                    'params': {
                        'plane': oled_plane,
                        'offset': '-1.4 mm',
                        'name': 'OledPcbPocketSk',
                    },
                },
                {
                    'command': 'sketch.draw.dimensioned',
                    'params': {
                        'command': 'sketch.rectangle.center',
                        'params': {'center': [0, 1.5], 'corner': [6.3, 20.8]},
                        'dimensions': {'width': '12.60 mm', 'height': '38.60 mm'},
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': 'OledPcbPocketSk',
                        'distance': '14.0 mm',
                        'direction': 'negative',
                        'operation': 'cut',
                        'targets': ['case_L'],
                        'name': 'CutOledPcbPocket',
                    },
                },
                # Assembled OLED display window plate (0.20 mm clearance on all mating faces)
                {
                    'command': 'sketch.create',
                    'params': {
                        'plane': oled_plane,
                        'offset': '-1.6 mm',
                        'name': 'DisplayPlateFlangeSk',
                    },
                },
                {
                    'command': 'sketch.draw.dimensioned',
                    'params': {
                        'command': 'sketch.rectangle.center',
                        'params': {'center': [0, 1.5], 'corner': [6.1, 20.6]},
                        'dimensions': {'width': '12.20 mm', 'height': '38.20 mm'},
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': 'DisplayPlateFlangeSk',
                        'distance': '1.8 mm',
                        'direction': 'negative',
                        'operation': 'new',
                        'body_name': 'display_plate_L',
                        'name': 'ExtrudeDisplayPlateFlange',
                    },
                },
                {
                    'command': 'sketch.create',
                    'params': {
                        'plane': oled_plane,
                        'offset': '-1.6 mm',
                        'name': 'DisplayPlatePlugSk',
                    },
                },
                {
                    'command': 'sketch.draw.dimensioned',
                    'params': {
                        'command': 'sketch.rectangle.center',
                        'params': {'center': [0, 0], 'corner': [5.78, 15.0]},
                        'dimensions': {'width': '11.56 mm', 'height': '30.00 mm'},
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': 'DisplayPlatePlugSk',
                        'distance': '1.6 mm',
                        'operation': 'join',
                        'targets': ['display_plate_L'],
                        'name': 'ExtrudeDisplayPlatePlug',
                    },
                },
            ]
        )

    # 9. Back-wall USB-C panel mount (slot + 2x #4-40 holes) & G-Switch slide switch (lever slot + inner frame recess)
    # Sketch on XZ plane offset to back_inner_y + 5 mm; remember on XZ plane: sketch_x = +X, sketch_y = -Z, normal = +Y
    cmds.extend(
        [
            {
                'command': 'sketch.create',
                'params': {'plane': 'XZ', 'offset': 'back_inner_y + 6.0 mm', 'name': 'UsbPortSk'},
            },
            {
                'command': 'sketch.rectangle.rounded',
                'params': {
                    'p0': ['usb_x - 6.75 mm', '-usb_eff_z - 3.75 mm'],
                    'p1': ['usb_x + 6.75 mm', '-usb_eff_z + 3.75 mm'],
                    'radius': 2.0,
                },
            },
            {
                'command': 'sketch.circle.center',
                'params': {'center': ['usb_x - 12.5 mm', '-usb_eff_z'], 'radius': 1.5},
            },
            {
                'command': 'sketch.circle.center',
                'params': {'center': ['usb_x + 12.5 mm', '-usb_eff_z'], 'radius': 1.5},
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'UsbPortSk',
                    'distance': '22.0 mm',
                    'direction': 'negative',
                    'operation': 'cut',
                    'targets': ['case_L'],
                    'name': 'CutUsbCPortAndScrews',
                },
            },
            {
                'command': 'sketch.create',
                'params': {'plane': 'XZ', 'offset': 'back_inner_y + 6.0 mm', 'name': 'SwitchSlotSk'},
            },
            {
                'command': 'sketch.rectangle.rounded',
                'params': {
                    'p0': ['switch_x - 4.3 mm - switch_clearance', '-usb_eff_z - 1.9 mm - switch_clearance'],
                    'p1': ['switch_x + 4.3 mm + switch_clearance', '-usb_eff_z + 1.9 mm + switch_clearance'],
                    'radius': 0.5,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'SwitchSlotSk',
                    'distance': '24.0 mm',
                    'direction': 'negative',
                    'operation': 'cut',
                    'targets': ['case_L'],
                    'name': 'CutPowerSwitchSlot',
                },
            },
            {
                'command': 'sketch.create',
                'params': {
                    'plane': 'XZ',
                    'offset': 'back_inner_y - wall_thickness + 1.0 mm',
                    'name': 'SwitchRecessSk',
                },
            },
            {
                'command': 'sketch.rectangle.rounded',
                'params': {
                    'p0': ['switch_x - 11.9 mm', '-usb_eff_z - 4.05 mm'],
                    'p1': ['switch_x + 11.9 mm', '-usb_eff_z + 4.05 mm'],
                    'radius': 0.5,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'SwitchRecessSk',
                    'distance': '14.0 mm',
                    'direction': 'negative',
                    'operation': 'cut',
                    'targets': ['case_L'],
                    'name': 'CutPowerSwitchInnerRecess',
                },
            },
        ]
    )

    # 10. Split case_L and palm_L along SeamPlane (y = seam_y), bevel seam, add M3 seam bolts & hex nut pockets
    cmds.extend(
        [
            {
                'command': 'construct.plane.offset',
                'params': {'base': 'XZ', 'offset': 'seam_y', 'name': 'SeamPlane'},
            },
            {
                'command': 'solid.split_body',
                'params': {'body': 'case_L', 'plane': 'SeamPlane', 'body_name': 'palm_L', 'name': 'SplitCaseAndPalm'},
            },
        ]
    )

    if param_vals['split_chamfer'][0] > 0.02:
        seam_ix_expr = f'(thumb_side_d - ({tny:.6f}) * seam_y) / {tnx:.6f}'
        cmds.extend(
            [
                {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': 'SeamSideBevelSk'}},
                {
                    'command': 'sketch.line',
                    'params': {
                        'points': [
                            ['pinky_x + split_chamfer', 'seam_y'],
                            ['pinky_x - 1.5 mm', 'seam_y + split_chamfer + 1.5 mm'],
                            ['pinky_x - 3.0 mm - split_chamfer', 'seam_y'],
                            ['pinky_x - 1.5 mm', 'seam_y - split_chamfer - 1.5 mm'],
                        ],
                        'closed': True,
                    },
                },
                {
                    'command': 'sketch.line',
                    'params': {
                        'points': [
                            [f'({seam_ix_expr}) - split_chamfer', 'seam_y'],
                            [f'({seam_ix_expr}) + 1.5 mm', 'seam_y - split_chamfer - 1.5 mm'],
                            [f'({seam_ix_expr}) + 3.0 mm + split_chamfer', 'seam_y'],
                            [f'({seam_ix_expr}) + 1.5 mm', 'seam_y + split_chamfer + 1.5 mm'],
                        ],
                        'closed': True,
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': 'SeamSideBevelSk',
                        'start_offset': '-0.5 mm',
                        'distance': '90.0 mm',
                        'operation': 'cut',
                        'targets': ['case_L', 'palm_L'],
                        'name': 'ChamferSeamSideWalls',
                    },
                },
            ]
        )

    # Two horizontal M3 seam bolts (at x = -28 mm and x = +32 mm, ~1/3 and 2/3 across the seam, clear of ears)
    bolt_xs = ['-28.0 mm', '32.0 mm']
    for bi, bx in enumerate(bolt_xs, 1):
        cmds.extend(
            [
                # Through M3 clearance bore across both bulkheads (y = seam_y - 6 .. seam_y + 6)
                {
                    'command': 'solid.cylinder',
                    'params': {
                        'base': [bx, 'seam_y - 6.0 mm', 'seam_bolt_z'],
                        'axis': [0, 1, 0],
                        'diameter': 'screw_hole',
                        'height': '12.0 mm',
                        'operation': 'cut',
                        'targets': ['case_L', 'palm_L'],
                        'name': f'SeamBoltBore_{bi}',
                    },
                },
                # Countersink/counterbore access on the inside of case_L's 5 mm bulkhead (y = seam_y + 5.0 mm)
                {
                    'command': 'solid.cone',
                    'params': {
                        'base': [bx, 'seam_y + 5.2 mm', 'seam_bolt_z'],
                        'axis': [0, -1, 0],
                        'radius': 'screw_head_diameter / 2 + 0.2 mm',
                        'top_radius': 'screw_hole / 2',
                        'height': '(screw_head_diameter - screw_hole) / 2 + 0.2 mm',
                        'operation': 'cut',
                        'targets': ['case_L'],
                        'name': f'SeamBoltCountersink_{bi}',
                    },
                },
                # Bottom-entry hexagonal M3 nut pocket in palm_L's bulkhead (width = nut_width across flats, 2.6 mm deep)
                {
                    'command': 'sketch.create',
                    'params': {'plane': 'XY', 'offset': 'cover_thickness - 0.1 mm', 'name': f'NutPocketSk_{bi}'},
                },
                {
                    'command': 'sketch.line',
                    'params': {
                        'points': [
                            [f'{bx} - nut_width / 2', 'seam_y - 5.0 mm'],
                            [f'{bx} + nut_width / 2', 'seam_y - 5.0 mm'],
                            [f'{bx} + nut_width / 2', 'seam_y - 2.4 mm'],
                            [f'{bx} - nut_width / 2', 'seam_y - 2.4 mm'],
                        ],
                        'closed': True,
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': f'NutPocketSk_{bi}',
                        'distance': 'seam_bolt_z - cover_thickness + nut_width / 1.73205 + 0.2 mm',
                        'operation': 'cut',
                        'targets': ['palm_L'],
                        'name': f'SeamNutPocket_{bi}',
                    },
                },
            ]
        )

    # 11. Bottom covers (`cover_case_L` and `cover_palm_L`), 8 countersunk M3 screw holes, and controller rails
    add_filleted_hex_sketch('CoverPlateSk', inward_expr='wall_thickness + cover_clearance')
    cmds.extend(
        [
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'CoverPlateSk',
                    'distance': 'cover_thickness',
                    'operation': 'new',
                    'body_name': 'cover_case_L',
                    'name': 'ExtrudeBottomCover',
                },
            },
            {
                'command': 'solid.split_body',
                'params': {
                    'body': 'cover_case_L',
                    'plane': 'SeamPlane',
                    'body_name': 'cover_palm_L',
                    'name': 'SplitCoverAtSeamPlane',
                },
            },
            # Cut cover_clearance seam gap [seam_y - cover_clearance/2, seam_y + cover_clearance/2] between both cover halves
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': 'CoverSeamGapSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['pinky_x - 20 mm', 'seam_y - cover_clearance / 2'],
                        ['shelf_x + 20 mm', 'seam_y - cover_clearance / 2'],
                        ['shelf_x + 20 mm', 'seam_y + cover_clearance / 2'],
                        ['pinky_x - 20 mm', 'seam_y + cover_clearance / 2'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'CoverSeamGapSk',
                    'start_offset': '-0.5 mm',
                    'distance': 'cover_thickness + 1.0 mm',
                    'operation': 'cut',
                    'targets': ['cover_case_L', 'cover_palm_L'],
                    'name': 'TrimCoverSeamClearance',
                },
            },
        ]
    )

    # Drill 8 countersunk M3 cover screw holes from bottom face z = 0
    for ename, ex, ey, group in ear_specs:
        target_cov = 'cover_case_L' if group == 'case' else 'cover_palm_L'
        cmds.extend(
            [
                {
                    'command': 'solid.cylinder',
                    'params': {
                        'base': [ex, ey, '-0.2 mm'],
                        'diameter': 'screw_hole',
                        'height': 'cover_thickness + 0.4 mm',
                        'operation': 'cut',
                        'targets': [target_cov],
                        'name': f'CoverScrewHole_{ename}',
                    },
                },
                {
                    'command': 'solid.cone',
                    'params': {
                        'base': [ex, ey, '-0.05 mm'],
                        'axis': [0, 0, 1],
                        'radius': 'screw_head_diameter / 2 + 0.05 mm',
                        'top_radius': 'screw_hole / 2',
                        'height': '(screw_head_diameter - screw_hole) / 2 + 0.05 mm',
                        'operation': 'cut',
                        'targets': [target_cov],
                        'name': f'CoverCountersink_{ename}',
                    },
                },
            ]
        )

    # Parametric Controller Rails + Front End-Stops on cover_case_L
    # Cross-section plane perpendicular to U_AXIS: x_dir = [-wx, -wy, 0], y_dir = [0, 0, 1] -> normal = [+ux, +uy, 0] (+U_AXIS to back)
    rail_orig = ['ctrl_cx', 'ctrl_cy', '0 mm']
    rail_plane = {'origin': rail_orig, 'x_dir': [-wx, -wy, 0.0], 'y_dir': [0.0, 0.0, 1.0]}
    # Board half-width = 22.5 mm, side clearance = 0.4 mm -> inner wall at 22.9 mm, outer wall at 24.5 mm,
    # bottom ledge at 20.5 mm (2.0 mm wide), top lip at 21.0 mm (1.5 mm wide, 1.5 mm thick)
    cmds.append(
        {
            'command': 'sketch.create',
            'params': {'plane': rail_plane, 'offset': '-43.0 mm', 'name': 'ControllerRailsSk'},
        }
    )
    for side in (1, -1):
        s = '' if side > 0 else '-'
        pts = [
            [f'{s}20.5 mm', 'cover_thickness - 0.5 mm'],
            [f'{s}24.5 mm', 'cover_thickness - 0.5 mm'],
            [f'{s}24.5 mm', 'ctrl_bot_z + 1.6 mm + rail_clearance + 1.5 mm'],
            [f'{s}21.0 mm', 'ctrl_bot_z + 1.6 mm + rail_clearance + 1.5 mm'],
            [f'{s}21.0 mm', 'ctrl_bot_z + 1.6 mm + rail_clearance'],
            [f'{s}22.9 mm', 'ctrl_bot_z + 1.6 mm + rail_clearance'],
            [f'{s}22.9 mm', 'ctrl_bot_z'],
            [f'{s}20.5 mm', 'ctrl_bot_z'],
        ]
        if side < 0:
            pts = list(reversed(pts))
        cmds.append({'command': 'sketch.line', 'params': {'points': pts, 'closed': True}})
    cmds.extend(
        [
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'ControllerRailsSk',
                    'distance': '86.0 mm',
                    'operation': 'join',
                    'targets': ['cover_case_L'],
                    'name': 'ControllerSlideRails',
                },
            },
            # Front end-stops at u = -44.6 mm .. -43.0 mm (leaving +u back end open for sliding PCB in)
            {
                'command': 'sketch.create',
                'params': {'plane': rail_plane, 'offset': '-44.6 mm', 'name': 'ControllerStopsSk'},
            },
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['19.5 mm', 'cover_thickness - 0.5 mm'],
                        ['22.9 mm', 'cover_thickness - 0.5 mm'],
                        ['22.9 mm', 'ctrl_bot_z + 1.6 mm + rail_clearance'],
                        ['19.5 mm', 'ctrl_bot_z + 1.6 mm + rail_clearance'],
                    ],
                    'closed': True,
                },
            },
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['-22.9 mm', 'cover_thickness - 0.5 mm'],
                        ['-19.5 mm', 'cover_thickness - 0.5 mm'],
                        ['-19.5 mm', 'ctrl_bot_z + 1.6 mm + rail_clearance'],
                        ['-22.9 mm', 'ctrl_bot_z + 1.6 mm + rail_clearance'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'ControllerStopsSk',
                    'distance': '1.6 mm',
                    'operation': 'join',
                    'targets': ['cover_case_L'],
                    'name': 'ControllerFrontStops',
                },
            },
        ]
    )

    # 12. Right half mirror (and/or remove Left half if only ["R"] requested)
    want_l = 'L' in halves
    want_r = 'R' in halves
    left_bodies = ['case_L', 'palm_L', 'cover_case_L', 'cover_palm_L']
    if has_display:
        left_bodies.append('display_plate_L')

    if want_r:
        mirror_offset = 'half_spacing / 2' if want_l else '0 mm'
        cmds.append(
            {
                'command': 'construct.plane.offset',
                'params': {'base': 'YZ', 'offset': mirror_offset, 'name': 'SymmetryPlane'},
            }
        )
        for lb in left_bodies:
            rb = lb[:-2] + '_R'
            cmds.append(
                {
                    'command': 'solid.mirror',
                    'params': {'bodies': [lb], 'plane': 'SymmetryPlane', 'body_name': rb, 'name': f'Mirror_{rb}'},
                }
            )
        if not want_l:
            for lb in left_bodies:
                cmds.append({'command': 'solid.remove', 'params': {'bodies': [lb], 'name': f'Remove_{lb}'}})

    # 13. Organize every distinct part into its own SolidCraft Component under Left Half / Right Half sub-assemblies
    active_bodies = []
    if want_l:
        active_bodies.extend(left_bodies)
    if want_r:
        active_bodies.extend([b[:-2] + '_R' for b in left_bodies])

    part_specs = {
        'case': ('ODY-CASE', 'Main key-well and thumb case housing', '#2b2d31'),
        'palm': ('ODY-PALM', 'Detachable sculpted palm rest', '#363a42'),
        'cover_case': ('ODY-COV-CASE', 'Bottom case cover with controller PCB slide rails', '#4a515d'),
        'cover_palm': ('ODY-COV-PALM', 'Bottom palm-rest cover', '#565e6b'),
        'display_plate': ('ODY-OLED-PLATE', 'OLED 0.91-inch display window cover plate', '#181a1e'),
    }

    half_groups = []
    if want_l:
        half_groups.append(('L', 'Left Half', left_bodies))
    if want_r:
        half_groups.append(('R', 'Right Half', [b[:-2] + '_R' for b in left_bodies]))

    components_created = []
    for side_code, group_name, group_bodies in half_groups:
        side_word = 'Left' if side_code == 'L' else 'Right'
        cmds.extend(
            [
                {
                    'command': 'component.create',
                    'params': {'name': group_name, 'parent': 'root', 'grounded': True, 'activate': False},
                },
                {
                    'command': 'component.metadata.set',
                    'params': {
                        'component': group_name,
                        'bom_type': 'phantom',
                        'description': f'{side_word} keyboard half assembly',
                    },
                },
            ]
        )
        for bname in group_bodies:
            stem = bname[:-2]
            pnum_prefix, desc_stem, color = part_specs[stem]
            cmds.extend(
                [
                    {
                        'command': 'component.create',
                        'params': {'name': bname, 'parent': group_name, 'grounded': True, 'activate': False},
                    },
                    {
                        'command': 'component.move_bodies',
                        'params': {'bodies': [bname], 'component': bname},
                    },
                    {
                        'command': 'component.metadata.set',
                        'params': {
                            'component': bname,
                            'part_number': f'{pnum_prefix}-{side_code}',
                            'description': f'{side_word} {desc_stem.lower()}',
                        },
                    },
                    {
                        'command': 'component.set_color',
                        'params': {'component': bname, 'color': color},
                    },
                    {
                        'command': 'appearance.assign',
                        'params': {'bodies': [bname], 'color': color},
                    },
                ]
            )
            components_created.append(bname)

    return cmds, {
        'datums': datums,
        'param_vals': param_vals,
        'bodies': active_bodies,
        'components': components_created,
    }


def build_display_plate_commands(pcb_clearance=0.3):
    """Build parametric SolidCraft commands for the optional OLED window logo plate (`display_plate_L` & `_R`)."""
    board_l, board_w = 38.0, 12.0
    glass_l, glass_w, glass_h, glass_start = 30.0, 11.56, 1.4, 5.5
    flange_t, flange_gap, chamfer = 1.8, 0.2, 0.2
    flange_l = board_l + 2 * (pcb_clearance - flange_gap)
    flange_w = board_w + 2 * (pcb_clearance - flange_gap)
    flange_shift_x = 0.5 * (2 * glass_start + glass_l - board_l)

    cmds = [
        {
            'command': 'parameters.add',
            'params': {'name': 'pcb_clearance', 'expression': f'{pcb_clearance:g} mm', 'comment': 'OLED PCB pocket clearance'},
        },
        {
            'command': 'solid.box',
            'params': {
                'center': [f'{flange_shift_x:.3f} mm', '0 mm', f'{flange_t / 2:.3f} mm'],
                'length': f'{board_l - 2 * flange_gap:.3f} mm + 2 * pcb_clearance',
                'width': f'{board_w - 2 * flange_gap:.3f} mm + 2 * pcb_clearance',
                'height': f'{flange_t:.3f} mm',
                'body_name': 'display_plate_L',
                'name': 'PlateFlange',
            },
        },
        {
            'command': 'solid.box',
            'params': {
                'center': ['0 mm', '0 mm', f'{flange_t + glass_h / 2:.3f} mm'],
                'length': f'{glass_l:.3f} mm',
                'width': f'{glass_w:.3f} mm',
                'height': f'{glass_h:.3f} mm',
                'operation': 'join',
                'targets': ['display_plate_L'],
                'name': 'WindowPlug',
            },
        },
        {
            'command': 'solid.mirror',
            'params': {'bodies': ['display_plate_L'], 'plane': 'YZ', 'body_name': 'display_plate_R', 'name': 'MirrorDisplayPlateR'},
        },
    ]
    return cmds


def export_design_and_meshes(
    out_dir,
    work_dir,
    settings=None,
    halves=('L', 'R'),
    formats=('3mf',),
    cli=None,
):
    """Build `odyssey_case.sc` into `out_dir`, verify all bodies, and export requested mesh formats."""
    cli = cli or find_solidcraft_cli()
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)

    cmds, info = build_solidcraft_commands(settings=settings, halves=halves)
    sc_path = os.path.abspath(os.path.join(out_dir, 'odyssey_case.sc'))

    # Append mesh export commands for every active body and requested format
    mesh_formats = sorted({fmt.lower() for fmt in formats if fmt and fmt.lower() in ('3mf', 'stl', 'obj')})
    export_cmds = list(cmds)
    written_files = [sc_path]

    # Clean stale mesh files for deselected halves
    all_bases = ('case', 'palm', 'cover_case', 'cover_palm')
    for base in all_bases:
        for h in ('L', 'R'):
            bname = f'{base}_{h}'
            for ext in ('3mf', 'stl', 'obj', 'ply'):
                p = os.path.abspath(os.path.join(out_dir, f'{bname}.{ext}'))
                if h not in halves and os.path.exists(p):
                    os.remove(p)

    res_mm = float((settings or {}).get('surface_resolution', (settings or {}).get('RES', 0.3)))
    export_quality = 'finest' if res_mm <= 0.15 else ('standard' if res_mm >= 0.5 else 'fine')

    for bname in info['bodies']:
        if bname.startswith('display_plate_'):
            # Exported flat on Z=0 below for bed-ready 3D printing
            continue
        for fmt in mesh_formats:
            mesh_path = os.path.abspath(os.path.join(out_dir, f'{bname}.{fmt}'))
            export_cmds.append(
                {
                    'command': 'file.export',
                    'params': {
                        'path': mesh_path,
                        'format': fmt,
                        'bodies': [bname],
                        'quality': export_quality,
                        'overwrite': True,
                    },
                }
            )
            written_files.append(mesh_path)

    script_path = os.path.abspath(os.path.join(work_dir, 'odyssey_case_script.json'))
    with open(script_path, 'w', encoding='utf-8') as f:
        json.dump({'commands': export_cmds}, f, indent=1)

    measure_path = os.path.abspath(os.path.join(work_dir, 'measure.json'))
    t0 = time.time()
    proc = subprocess.run(
        [cli, 'run', script_path, '--validation', 'off', '--save', sc_path, '--json-out', measure_path],
        capture_output=True,
        text=True,
    )
    elapsed = time.time() - t0
    if proc.returncode != 0:
        raise RuntimeError(f'solidcraft-cli failed (exit {proc.returncode}):\n{proc.stderr or proc.stdout}')

    for aux in (
        sc_path + '.bak',
        os.path.join(os.path.dirname(sc_path), f'.~{os.path.basename(sc_path)}.lock'),
    ):
        if os.path.exists(aux):
            try:
                os.remove(aux)
            except OSError:
                pass

    # Verify body names in case split_body assigned case_L / palm_L swapped in Y
    with open(measure_path, encoding='utf-8') as f:
        measured = json.load(f)

    bodies_by_name = {b['name']: b for b in measured.get('bodies', [])}
    if 'case_L' in bodies_by_name and 'palm_L' in bodies_by_name:
        if bodies_by_name['case_L']['bbox']['min'][1] < bodies_by_name['palm_L']['bbox']['min'][1]:
            raise RuntimeError('SplitBody swapped case_L and palm_L orientations; check SeamPlane normal')

    # Optional display logo plates when display_window is enabled
    has_display = info['param_vals']['display_window'][0] >= 0.5
    if has_display:
        plate_cmds = build_display_plate_commands(float((settings or {}).get('OLED_PC', 0.3)))
        for h in ('L', 'R'):
            bname = f'display_plate_{h}'
            if h in halves:
                for fmt in sorted({'3mf'} | (set(mesh_formats) & {'stl'})):
                    pp = os.path.abspath(os.path.join(out_dir, f'{bname}.{fmt}'))
                    plate_cmds.append(
                        {
                            'command': 'file.export',
                            'params': {'path': pp, 'format': fmt, 'bodies': [bname], 'overwrite': True},
                        }
                    )
                    written_files.append(pp)
            else:
                for fmt in ('3mf', 'stl'):
                    pp = os.path.abspath(os.path.join(out_dir, f'{bname}.{fmt}'))
                    if os.path.exists(pp):
                        os.remove(pp)
        plate_script = os.path.abspath(os.path.join(work_dir, 'display_plate_script.json'))
        with open(plate_script, 'w', encoding='utf-8') as f:
            json.dump({'commands': plate_cmds}, f, indent=1)
        p_res = subprocess.run([cli, 'run', plate_script, '--quiet'], capture_output=True, text=True)
        if p_res.returncode != 0:
            raise RuntimeError(f'display plate build failed:\n{p_res.stderr or p_res.stdout}')
    else:
        for h in ('L', 'R'):
            for fmt in ('3mf', 'stl'):
                pp = os.path.abspath(os.path.join(out_dir, f'display_plate_{h}.{fmt}'))
                if os.path.exists(pp):
                    os.remove(pp)

    return {
        'sc_path': sc_path,
        'script_path': script_path,
        'measure_path': measure_path,
        'measured': measured,
        'written_files': written_files,
        'elapsed_s': elapsed,
    }


def main(argv=None):
    args = argv if argv is not None else sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    out_dir = os.path.abspath(args[0])
    settings = {}
    if len(args) > 1 and os.path.isfile(args[1]):
        with open(args[1], encoding='utf-8') as f:
            settings = json.load(f)
    halves = settings.get('_HALVES', ['L', 'R'])
    formats = settings.get('_FORMATS', ['3mf'])
    work_dir = settings.get('_WORKDIR', os.path.join(REPO, 'out', 'case'))
    result = export_design_and_meshes(
        out_dir=out_dir,
        work_dir=work_dir,
        settings=settings,
        halves=halves,
        formats=formats,
    )
    print(
        '[case] built %s (%d bodies, %.1fs)'
        % (
            os.path.relpath(result['sc_path'], REPO),
            len(result['measured'].get('bodies', [])),
            result['elapsed_s'],
        ),
        flush=True,
    )


if __name__ == '__main__':
    main()
