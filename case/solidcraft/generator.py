"""Build the Odyssey keyboard cases, detachable keywell tops, palm rests, covers, and OLED plates as a parametric SolidCraft (.sc) design.

    python -m case.solidcraft.generator OUT_DIR [SETTINGS.json] [--keycaps]

Generates `odyssey_case_<timestamp>.sc` with user parameters matching `[case]` in `odyssey.toml` (no hardcoded setting
values in feature geometry) and places each part into its own SolidCraft component under `Left Half` / `Right Half`.
"""

import datetime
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
DATA_DIR = os.path.join(REPO, 'case', 'generator', 'data')
KEYCAPS_MDA_DIR = os.path.join(REPO, 'components', 'keycaps', 'mda')
KEYCAP_SKIRT_Z = 6.20  # 6.60 mm switch stem skirt height above -0.40 mm switch upper-flange seat
BACK_PCB_CLEARANCE = 4.5  # extra back-shell interior depth clearing R0 C2/C3 Amoeba PCBs and TopAlignLip

TURNED_THUMBS = {'T3', 'T2', 'N'}
THUMB_IDS = {'T3', 'T2', 'N', 'U2', 'U3'}
FRONT_IDS = {'c0r4', 'c1r4', 'c2r4', 'c3r4', 'c4r4', 'c5r3', 'c6r2'}
NUMBER_ROW_IDS = [f'c{i}r0' for i in range(7)]

# Key Parameters marked `favorite: True` in SolidCraft's Parameters table (listed at the top for quick manual tuning)
KEY_PARAMETER_NAMES = {
    'socket_size',
    'socket_plate_thickness',
    'recess_notch_width',
    'recess_notch_depth',
    'amoeba_pcb_size',
    'amoeba_pcb_thickness',
    'amoeba_clip_overhang',
    'well_floor_thickness',
    'well_step_fillet',
    'well_row_fillet',
    'well_wall_fillet',
    'opening_edge_round',
    'top_edge_round',
    'key_clearance',
    'palm_length',
    'palm_front_height',
    'pinky_margin',
    'thumb_margin',
    'back_margin',
    'cover_thickness',
}

# Ordered public [case] parameters: (sc_param_name, internal_key, default_val, unit, comment)
# Key Parameters appear first so SolidCraft's Parameters dialog groups them cleanly at the top.
CASE_PARAMETERS = [
    # -- Key Parameters: Switch Sockets, Amoeba PCBs & Keywell Fillets --
    ('socket_size', 'SW_SIZE', 14.0, 'mm', 'MX switch square cutout width and height'),
    ('socket_plate_thickness', 'SW_PLATE', 1.5, 'mm', 'Thin snap-in switch top plate thickness'),
    ('recess_notch_width', 'NOTCH_W', 5.2, 'mm', 'Width of 4-way switch-clip recess notches under switch plate'),
    ('recess_notch_depth', 'NOTCH_D', 1.0, 'mm', 'Radial depth of switch-clip recess notches under switch plate'),
    ('amoeba_pcb_size', 'AMOEBA_W', 18.5, 'mm', 'Square pocket width and height for Amoeba single-switch PCBs'),
    ('amoeba_pcb_thickness', 'AMOEBA_T', 1.7, 'mm', 'Vertical slot thickness for Amoeba single-switch PCB'),
    ('amoeba_clip_overhang', 'AMOEBA_CLIP', 0.65, 'mm', 'Inward snap-hook lip overhang retaining each Amoeba PCB'),
    ('well_floor_thickness', 'WELL_T', 2.2, 'mm', 'Structural floor and step-wall web thickness of the keywell'),
    ('well_step_fillet', 'STEPR', 1.1, 'mm', 'Fillet radius smoothing steps and concave valleys between columns'),
    ('well_row_fillet', 'ROWR', 3.0, 'mm', 'Curvature smoothing radius along rows within each key column'),
    ('well_wall_fillet', 'WF', 1.4, 'mm', 'Fillet radius where keywell floor meets vertical opening walls'),
    ('opening_edge_round', 'RL', 1.5, 'mm', 'Key-opening top rim fillet radius'),
    ('top_edge_round', 'RB', 2.5, 'mm', 'Outer case and palm-rest top edge fillet radius'),
    # -- Key Parameters: Core Case & Palm Sizing --
    ('key_clearance', 'CLR', 1.0, 'mm', 'Gap between each keycap and the edge of its key opening'),
    ('palm_length', 'PALM', 85.0, 'mm', 'Palm rest length forward of lowest key'),
    ('palm_front_height', 'PALM_ZFT', 28.7, 'mm', 'Palm height at front ridge above key datum'),
    ('pinky_margin', 'WALL', 11.0, 'mm', 'Case strip width beside outer pinky column'),
    ('thumb_margin', 'THOFF', 10.0, 'mm', 'Case strip width outside thumb cluster'),
    ('back_margin', 'BACKM', 9.0, 'mm', 'Case strip width behind number-row keycaps'),
    ('cover_thickness', 'COV_T', 3.0, 'mm', 'Bottom cover plate thickness'),
    # -- Detailed Case, Palm, Shell & Hardware Parameters --
    ('amoeba_clearance_depth', 'AMOEBA_Z', 3.5, 'mm', 'Distance from underside of switch plate to Amoeba PCB top face'),
    ('amoeba_clip_width', 'AMOEBA_CW', 7.0, 'mm', 'Width of North and South Amoeba PCB snap-retention tabs'),
    ('keycap_height', 'CAPZ', 16.0, 'mm', 'Free keycap height above each switch plate'),
    ('rim_side', 'RIM_S', 4.5, 'mm', 'Height of side lips above switch plates'),
    ('rim_front', 'RIM_F', 3.0, 'mm', 'Height of front lip above switch plates'),
    ('rim_back', 'RIM_B', 5.0, 'mm', 'Height of back lip above switch plates'),
    ('rim_thumb', 'RIM_T', 2.5, 'mm', 'Height of thumb lip above switch plates'),
    ('side_lift', 'RIM_LIFT', 2.0, 'mm', 'Extra lift on left and right case sides above lips'),
    ('corner_radius', 'CORNER', 20.0, 'mm', 'Back corner fillet radius'),
    ('palm_corner_radius', 'RFL', 25.0, 'mm', 'Front-pinky palm corner radius (front-inner is 1.25x)'),
    ('palm_apex_height', 'PALM_ZA', 1.4, 'mm', 'Palm apex height above thumb opening edge'),
    ('palm_apex_offset', 'PALM_DX', -9.5, 'mm', 'Palm ridge sideways offset from main thumb key'),
    ('palm_inner_slope', 'PALM_IN', 8.0, 'deg', 'Downward inner slope of palm rest from ridge'),
    ('palm_front_pinky_height', 'PALM_ZLOW', 20.4, 'mm', 'Palm height at front-pinky corner above key datum'),
    ('split_offset', 'SPL_OFF', 7.0, 'mm', 'Forward distance from key openings to case/palm split seam'),
    ('split_chamfer', 'SPL_CH', 0.8, 'mm', '45 deg chamfer on visible case/palm seam edges'),
    ('nut_width', 'SPL_AF', 5.7, 'mm', 'Across-flats width of M3 nut pockets in palm rest'),
    ('top_skin', 'SKIN', 3.0, 'mm', 'Top shell thickness'),
    ('skin_min', 'SKIN_MIN', 1.2, 'mm', 'Minimum top shell thickness over circuit boards'),
    ('board_clearance', 'SKIN_CLR', 0.5, 'mm', 'Clearance between circuit boards and top interior'),
    ('wall_thickness', 'WALLT', 3.0, 'mm', 'Outer vertical wall thickness'),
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


def mat_to_axis_angle(M):
    """Extract Rodrigues unit axis and rotation angle (degrees) from a 3x3 keyframe rotation matrix."""
    trace = M[0][0] + M[1][1] + M[2][2]
    cos_theta = max(-1.0, min(1.0, (trace - 1.0) / 2.0))
    theta = math.acos(cos_theta)
    if theta < 1e-7:
        return None, 0.0
    rx = M[2][1] - M[1][2]
    ry = M[0][2] - M[2][0]
    rz = M[1][0] - M[0][1]
    rlen = math.sqrt(rx * rx + ry * ry + rz * rz)
    if rlen < 1e-9:
        return None, 0.0
    return [round(rx / rlen, 7), round(ry / rlen, 7), round(rz / rlen, 7)], math.degrees(theta)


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
    """Lowest switch pin / Amoeba retention housing Z above z = 0 before key_lift."""
    socket_box = ((-6.35, 5.08), (0.635, 6.985), (-7.45, -5.6))
    amoeba_box = ((-10.35, 10.35), (-10.65, 10.65), (-8.1, -6.5))
    pin_pts = ((-3.81, 2.54, -8.3, 0.8), (2.54, 5.08, -8.3, 0.8), (-5.08, 0.0, -8.3, 0.85), (5.08, 0.0, -8.3, 0.85))
    local_pts = (
        [[x, y, z] for x in socket_box[0] for y in socket_box[1] for z in socket_box[2]]
        + [[x, y, z] for x in amoeba_box[0] for y in amoeba_box[1] for z in amoeba_box[2]]
    )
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
    c6_r2_br = max(cap_hull_2d('c6r2'), key=lambda p: p[0] + 0.5 * p[1])
    c6_r1_br = max((p for p in cap_hull_2d('c6r1') if p[1] > 48.0), key=lambda p: p[0])
    c6_back_top = max(col_hulls[6], key=lambda p: p[1])
    c3_back_top = max(col_hulls[3], key=lambda p: p[1])
    c2_back_tl = min(
        (p for p in col_hulls[2] if p[1] > max(q[1] for q in col_hulls[2]) - 3.0), key=lambda p: p[0]
    )
    c2_back_l = min(
        (p for p in col_hulls[2] if p[1] > max(q[1] for q in col_hulls[2]) - 8.5), key=lambda p: p[0]
    )
    c1_back_r = max(
        (p for p in col_hulls[1] if p[1] > max(q[1] for q in col_hulls[1]) - 3.0), key=lambda p: p[0]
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
            (c6_r2_br[0], c6_r2_br[1]),
            (c6_r1_br[0], c6_r1_br[1]),
            (c6_back_top[0], c6_back_top[1]),
            (c3_back_top[0], c3_back_top[1] + 0.5),
            (c2_back_tl[0], c2_back_tl[1] + 0.3),
            (c2_back_l[0], c2_back_l[1]),
            (min(c1_back_r[0], c2_back_l[0] - 0.4), max(c0_back_y, c1_back_top[1])),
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

    # Single unified opening polygon joining the matrix and thumb cluster smoothly (no thin separating fin)
    unified_poly = dedup_poly(
        [
            (c0_left_x, c0_front_y),
            (c1_front_r[0], c1_front_r[1]),
            (c1_front_r[0] + 1.2, c2_front_y),
            (c4_front_r[0], min(c2_front_y, c3_front_y, c4_front_r[1])),
            t3_fl,
            n_fr,
            u3_br,
            u2_bl,
            (c5_mid_r[0], c6_front_r[1] - 0.5),
            (c6_front_r[0], c6_front_r[1]),
            (c6_r2_br[0], c6_r2_br[1]),
            (c6_r1_br[0], c6_r1_br[1]),
            (c6_back_top[0], c6_back_top[1]),
            (c3_back_top[0], c3_back_top[1] + 0.5),
            (c2_back_tl[0], c2_back_tl[1] + 0.3),
            (c2_back_l[0], c2_back_l[1]),
            (min(c1_back_r[0], c2_back_l[0] - 0.4), max(c0_back_y, c1_back_top[1])),
            (c0_left_x, max(c0_back_y, c1_back_top[1])),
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
        'unified_poly': unified_poly,
        'unified_miters': miter_vectors(unified_poly),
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


def resolve_keycap_profile(key_entry):
    """Return (component_name, step_filename, description) in `components/keycaps/mda/` for a keyframe entry."""
    size = key_entry.get('size', '1u')
    row = key_entry.get('row')
    if size == '1.25u':
        return ('mda_r1_1_25u', 'mda_r1_1.25u.step', 'MDA R1 1.25u convex/sculpted thumb keycap')
    if size == '1.5u':
        return ('mda_r3_1_5u', 'mda_r3_1.5u.step', 'MDA R3 1.5u thumb keycap')
    if size == '2u':
        return ('mda_r1_2u', 'mda_r1_2u.step', 'MDA R1 2u thumb keycap')
    if row == 0:
        return ('mda_r4_1u', 'mda_r4_1u.step', 'MDA R4 1u number-row keycap')
    if row == 1:
        return ('mda_r3_1u', 'mda_r3_1u.step', 'MDA R3 1u top-alpha row keycap')
    if row == 2:
        return ('mda_r2_1u', 'mda_r2_1u.step', 'MDA R2 1u home-row keycap')
    return ('mda_r1_1u', 'mda_r1_1u.step', 'MDA R1 1u bottom-row / upper-thumb keycap')


def build_solidcraft_commands(settings=None, halves=('L', 'R'), rollback_before_mirror=None, attach_keycaps=None):
    """Return (commands_list, metadata_dict) for building `odyssey_case_<timestamp>.sc`."""
    settings = settings or {}
    if rollback_before_mirror is None:
        rollback_before_mirror = bool(settings.get('_ROLLBACK_MIRROR', True))
    else:
        rollback_before_mirror = bool(rollback_before_mirror)
    if attach_keycaps is None:
        attach_keycaps = bool(settings.get('_KEYCAPS', False))
    else:
        attach_keycaps = bool(attach_keycaps)
    datums = load_layout_datums()
    param_vals = resolve_parameter_values(settings)
    cmds = []

    # 1. User parameters (Key Parameters marked `favorite: True` appear at top of SolidCraft Parameters dialog)
    for public_name, _, _, unit, comment in CASE_PARAMETERS:
        val, u_str = param_vals[public_name]
        expr = f'{val:g} {u_str}'.strip() if u_str else f'{int(round(val))}'
        params = {
            'name': public_name,
            'expression': expr,
            'comment': comment,
            'favorite': public_name in KEY_PARAMETER_NAMES,
        }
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
                'favorite': True,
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
            'holder_total_depth',
            '0.40 mm + socket_plate_thickness + amoeba_clearance_depth + amoeba_pcb_thickness + 1.2 mm',
            'Total vertical depth of upper-flange spot-face, switch plate, clip cavity, Amoeba slot, and snap clips',
        ),
        (
            'key_lift',
            f'max(0 mm, cover_thickness + 1.0 mm + max(0 mm, holder_total_depth - 8.3 mm) - {lowest_z0:.4f} mm)',
            'Vertical lift of all 37 keys keeping Amoeba holders and switch pins >= 1 mm above cover',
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
            f'{back_peak_y0 + BACK_PCB_CLEARANCE:.4f} mm + back_margin',
            'Back wall Y coordinate at inner shelf corner',
        ),
        (
            'back_bend_y',
            f'{back_peak_y0 - 0.40 + BACK_PCB_CLEARANCE:.4f} mm + back_margin',
            'Back wall Y coordinate at shallow back bend',
        ),
        (
            'back_pinky_y',
            f'{c0_back_y0 + 5.10 + BACK_PCB_CLEARANCE:.4f} mm + back_margin',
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
            f'max((seam_y + 53.0 mm) - {cy_base:.4f} mm, (back_margin + {BACK_PCB_CLEARANCE:.1f} mm - 9.0 mm) - ctrl_shift)',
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
        (
            'top_rim_skirt',
            'max(eff_skin + 3.4 mm, top_edge_round + 2.4 mm)',
            'Slim contoured perimeter rim depth of detachable case_top_L below the sculpted outer top surface',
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
        biy = back_peak_y0 + BACK_PCB_CLEARANCE + bm
        bby = back_peak_y0 - 0.40 + BACK_PCB_CLEARANCE + bm
        bpy = c0_back_y0 + 5.10 + BACK_PCB_CLEARANCE + bm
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
                ('-20 mm', '39.5 mm + rim_front + key_lift'),
                (apex_x_expr, '43.4 mm + rim_thumb + palm_apex_height + key_lift'),
                (
                    'shelf_x + 14 mm',
                    '41.2 mm + rim_thumb + 0.5 * side_lift + key_lift - 0.30 * (shelf_x - 70 mm) * tan(palm_inner_slope)',
                ),
            ],
        ),
        (
            'HomeSaddle',
            '15.0 mm',
            [
                ('pinky_x - 12 mm', '16.0 mm + rim_side + side_lift + key_lift'),
                ('-22 mm', '20.0 mm + rim_side + key_lift'),
                ('18 mm', '33.8 mm + rim_side + key_lift'),
                ('58 mm', '53.8 mm + 0.5 * side_lift + key_lift'),
                ('shelf_x + 14 mm', '52.8 mm + 0.5 * side_lift + key_lift'),
            ],
        ),
        (
            'UpperWell',
            '50.0 mm',
            [
                ('pinky_x - 12 mm', '28.5 mm + rim_side + side_lift + key_lift'),
                ('-22 mm', '31.8 mm + rim_side + key_lift'),
                ('18 mm', '44.5 mm + rim_side + key_lift'),
                ('58 mm', '65.5 mm + 0.5 * side_lift + key_lift'),
                ('shelf_x + 14 mm', '64.5 mm + 0.5 * side_lift + key_lift'),
            ],
        ),
        (
            'BackWall',
            'back_inner_y + 14 mm',
            [
                ('pinky_x - 12 mm', '36.5 mm + rim_back + side_lift + key_lift'),
                ('-25 mm', '41.2 mm + rim_back + key_lift'),
                ('15 mm', '59.2 mm + rim_back + key_lift'),
                ('58 mm', '67.5 mm + rim_back + 0.5 * side_lift + key_lift'),
                ('shelf_x + 14 mm', '66.5 mm + 0.5 * side_lift + key_lift'),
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
    htd0_init = (
        0.40
        + param_vals['socket_plate_thickness'][0]
        + param_vals['amoeba_clearance_depth'][0]
        + param_vals['amoeba_pcb_thickness'][0]
        + 1.2
    )
    kl0 = max(0.0, param_vals['cover_thickness'][0] + 1.0 + max(0.0, htd0_init - 8.3) - lowest_z0)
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
                'start_offset': 'cover_thickness + 2.0 mm',
                'distance': '88 mm',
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

    # Remove the 10 mm seam bulkhead band [seam_y - 5 mm, seam_y + 5 mm] and 3.5 mm solid opening rim collars
    # Preserve a 3.0 mm (`wall_thickness`) front seam wall full-height on `case_L`/`case_top_L` (plus 5.0 mm on `palm_L`
    # and 5.0 mm in the lower bolt zone of `case_L` for the two horizontal M3 seam bolt countersinks).
    # Keywell & thumb opening rims are added directly onto detachable `case_top_L` after the horizontal top/base split,
    # keeping `case_L` completely open inside and leaving zero vertical curtain walls hanging under the keywell.
    main_base_exprs = [(f'{x:.4f} mm', f'{y:.4f} mm') for x, y in datums['main_poly']]
    thumb_base_exprs = [(f'{x:.4f} mm', f'{y:.4f} mm') for x, y in datums['thumb_poly']]
    unified_base_exprs = [(f'{x:.4f} mm', f'{y:.4f} mm') for x, y in datums['unified_poly']]

    def add_opening_sketch(sk_name, base_exprs, miters, extra_expr='key_clearance', r_fillet='1.2 mm'):
        pts = offset_poly_exprs(base_exprs, miters, extra_expr, sign=1.0)
        n = len(pts)
        cmds.append({'command': 'sketch.create', 'params': {'plane': 'XY', 'name': sk_name}})
        cmds.append({'command': 'sketch.line', 'params': {'points': pts, 'closed': True}})
        for i in range(1, n + 1):
            nxt = 1 if i == n else i + 1
            cmds.append({'command': 'sketch.fillet', 'params': {'a': f'l{i}', 'b': f'l{nxt}', 'radius': r_fillet}})
        cmds.append({'command': 'sketch.finish', 'params': {}})

    main_collar_extra = 'key_clearance + 1.70 mm'
    thumb_collar_extra = 'key_clearance + 1.70 mm'
    main_wall_extra = 'key_clearance + 3.80 mm'
    thumb_wall_extra = 'key_clearance + 3.40 mm'
    rail_clear_plane = {'origin': ['ctrl_cx', 'ctrl_cy', '0 mm'], 'x_dir': [-wx, -wy, 0.0], 'y_dir': [0.0, 0.0, 1.0]}

    cmds.extend(
        [
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': 'BulkheadKeepSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['pinky_x - 20 mm', 'seam_y - 5.0 mm'],
                        ['shelf_x + 20 mm', 'seam_y - 5.0 mm'],
                        ['shelf_x + 20 mm', 'seam_y + wall_thickness'],
                        ['pinky_x - 20 mm', 'seam_y + wall_thickness'],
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
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': 'LowerBoltBulkheadKeepSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['pinky_x - 20 mm', 'seam_y'],
                        ['shelf_x + 20 mm', 'seam_y'],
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
                    'sketch': 'LowerBoltBulkheadKeepSk',
                    'start_offset': '0.0 mm',
                    'distance': 'seam_bolt_z + screw_head_diameter / 2 + 1.4 mm',
                    'operation': 'cut',
                    'targets': ['InteriorCutter'],
                    'name': 'PreserveLowerBoltBulkhead',
                },
            },
            # Ensure controller PCB slide rails on cover_case_L always have >= 0.8 mm clearance inside case_L
            {
                'command': 'sketch.create',
                'params': {'plane': rail_clear_plane, 'offset': '-45.4 mm', 'name': 'ControllerRailClearSk'},
            },
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['-25.3 mm', 'cover_thickness + 1.5 mm'],
                        ['25.3 mm', 'cover_thickness + 1.5 mm'],
                        ['25.3 mm', 'ctrl_bot_z + 1.6 mm + rail_clearance + 2.3 mm'],
                        ['-25.3 mm', 'ctrl_bot_z + 1.6 mm + rail_clearance + 2.3 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'ControllerRailClearSk',
                    'distance': '90.0 mm',
                    'operation': 'join',
                    'targets': ['InteriorCutter'],
                    'name': 'ClearControllerRailBay',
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

    # 6. Hardware features, seam split, and bottom covers execute FIRST on the lightweight ~50-face outer shell
    # so every boolean runs in milliseconds before the sculpted keywell surface and 37 socket cuts are added.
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

    has_display = param_vals['display_window'][0] >= 0.5

    # 8. Back-wall USB-C panel mount (slot + 2x #4-40 holes) & G-Switch slide switch (lever slot + inner frame recess)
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

    # 9. Split case_L and palm_L along SeamPlane (y = seam_y), bevel seam, add M3 seam bolts & nut pockets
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

    bolt_xs = ['-28.0 mm', '32.0 mm']
    for bi, bx in enumerate(bolt_xs, 1):
        cmds.extend(
            [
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

    # 9b. Contoured surface-following split between `case_L` (bottom housing keeping all tall vertical perimeter walls)
    # and `case_top_L` (slim contoured top bezel + open keywell & thumb well for unobstructed 360° PCB soldering).
    split_secs = build_surface_loft_sections('SplitSec', z_shift_expr='top_rim_skirt')
    cmds.extend(
        [
            {
                'command': 'solid.loft',
                'params': {
                    'sections': split_secs,
                    'operation': 'new',
                    'body_name': 'SplitVolume',
                    'name': 'LoftContouredSplitVolume',
                },
            },
            {
                'command': 'solid.move',
                'params': {
                    'bodies': ['case_L'],
                    'translate': [0, 0, 0],
                    'copy': True,
                    'body_names': ['case_top_L'],
                    'name': 'CloneShellForCaseTop',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_L',
                    'tools': ['SplitVolume'],
                    'operation': 'intersect',
                    'keep_tools': True,
                    'name': 'KeepVerticalWallsInCaseBase',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_top_L',
                    'tools': ['SplitVolume'],
                    'operation': 'cut',
                    'keep_tools': True,
                    'name': 'KeepSlimContouredRimInCaseTop',
                },
            },
        ]
    )

    # Optional OLED 0.91" display window, underside PCB pocket & in-place `display_plate_L` on `case_top_L`
    if has_display:
        sh_pitch = math.radians(19.0)
        oled_y_dir = [0.0, math.cos(sh_pitch), math.sin(sh_pitch)]
        oled_x_dir = [1.0, 0.0, 0.0]
        oled_orig = ['oled_cx', '42.5 mm', '61.7 mm + 0.5 * side_lift + key_lift']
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
                        'targets': ['case_top_L'],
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
                        'targets': ['case_top_L'],
                        'name': 'CutOledPcbPocket',
                    },
                },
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

    # Build ONE unified opening rim collar on `case_top_L` and cut ONE smooth unified opening joining matrix & thumb cluster.
    add_opening_sketch('UnifiedWallKeepSk', unified_base_exprs, datums['unified_miters'], main_wall_extra, 'well_wall_fillet')
    add_filleted_hex_sketch('RimOuterClipSk', inward_expr='wall_thickness - 0.5 mm')
    rim_roof_secs = build_surface_loft_sections('RimRoofSec', z_shift_expr='0.5 * eff_skin')

    cmds.extend(
        [
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'UnifiedWallKeepSk',
                    'start_offset': '15.5 mm + key_lift',
                    'distance': '75.0 mm',
                    'operation': 'new',
                    'body_name': 'RimCollarBuilder',
                    'name': 'ExtrudeUnifiedRimCollarRaw',
                },
            },
            {
                'command': 'solid.loft',
                'params': {
                    'sections': rim_roof_secs,
                    'operation': 'intersect',
                    'targets': ['RimCollarBuilder'],
                    'name': 'ClipRimCollarsToMidSkin',
                },
            },
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'RimOuterClipSk',
                    'start_offset': '0.0 mm',
                    'distance': '95.0 mm',
                    'operation': 'intersect',
                    'targets': ['RimCollarBuilder'],
                    'name': 'ClipRimCollarsToOuterWall',
                },
            },
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': 'RimFrontTrimSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['pinky_x - 25 mm', 'palm_front_y - 25 mm'],
                        ['shelf_x + 25 mm', 'palm_front_y - 25 mm'],
                        ['shelf_x + 25 mm', 'seam_y + wall_thickness - 0.5 mm'],
                        ['pinky_x - 25 mm', 'seam_y + wall_thickness - 0.5 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'RimFrontTrimSk',
                    'start_offset': '0.0 mm',
                    'distance': '95.0 mm',
                    'operation': 'cut',
                    'targets': ['RimCollarBuilder'],
                    'name': 'ClipRimCollarsBehindSeam',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_top_L',
                    'tools': ['RimCollarBuilder'],
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'JoinOpeningRimCollars',
                },
            },
        ]
    )

    add_opening_sketch(
        'UnifiedOpeningSk',
        unified_base_exprs,
        datums['unified_miters'],
        'key_clearance',
        'max(2.2 mm, opening_edge_round)',
    )
    cmds.append(
        {
            'command': 'solid.extrude',
            'params': {
                'sketch': 'UnifiedOpeningSk',
                'start_offset': '4.0 mm',
                'distance': '92.0 mm',
                'operation': 'cut',
                'targets': ['case_top_L'],
                'name': 'CutUnifiedWellOpening',
            },
        }
    )

    # 10. Bottom covers (`cover_case_L` and `cover_palm_L`), 8 countersunk M3 screw holes, and controller rails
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

    rail_orig = ['ctrl_cx', 'ctrl_cy', '0 mm']
    rail_plane = {'origin': rail_orig, 'x_dir': [-wx, -wy, 0.0], 'y_dir': [0.0, 0.0, 1.0]}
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

    # 11. Keywell & Thumb thin surfaces FIRST, smoothed with parametric fillets BEFORE any socket cutting
    keys_by_id = datums['keys_by_id']
    col_groups = datums['col_groups']
    floor_z = datums['floor_z']
    kl0_init = kl0

    col_frames = []
    for ci, cids in enumerate(col_groups):
        p_first = [
            keys_by_id[cids[0]]['matrix'][0][3],
            keys_by_id[cids[0]]['matrix'][1][3],
            keys_by_id[cids[0]]['matrix'][2][3] - floor_z,
        ]
        p_last = [
            keys_by_id[cids[-1]]['matrix'][0][3],
            keys_by_id[cids[-1]]['matrix'][1][3],
            keys_by_id[cids[-1]]['matrix'][2][3] - floor_z,
        ]
        raw_u = vec_norm(vec_sub(p_first, p_last))
        M_mid = keys_by_id[cids[len(cids) // 2]]['matrix']
        raw_n = [M_mid[0][0], M_mid[1][0], M_mid[2][0]]
        n_col = vec_norm(vec_sub(raw_n, vec_scale(raw_u, vec_dot(raw_n, raw_u))))
        u_col = raw_u
        v_col = vec_norm(vec_cross(n_col, u_col))
        if v_col[2] < 0:
            u_col = [-u_col[0], -u_col[1], -u_col[2]]
            v_col = vec_norm(vec_cross(n_col, u_col))
        ox, oy, oz = M_mid[0][3], M_mid[1][3], M_mid[2][3] - floor_z
        own_ns = [
            (keys_by_id[kid]['matrix'][0][3] - ox) * n_col[0]
            + (keys_by_id[kid]['matrix'][1][3] - oy) * n_col[1]
            + (keys_by_id[kid]['matrix'][2][3] - floor_z - oz) * n_col[2]
            for kid in cids
        ]
        col_frames.append((cids, ox, oy, oz, n_col, u_col, v_col, min(own_ns), max(own_ns)))

    # Tight per-column lateral spans prevent wide pillars from overhanging neighboring columns' switch sockets
    # `c4` extends across the middle bridge triangle (`c4r4`/`c5r3`/`T3`/`U2`) and is capped smoothly under `T3`/`T2`.
    col_pad_spans = [
        (-14.5, 12.4),     # c0: pinky collar to c0|c1 valley crease
        (-12.4, 10.35),    # c1: c0|c1 valley crease to +10.35 mm step down to c2
        (-13.2, 10.25),    # c2: tucked under c1 step / L-jog wall to +10.25 mm step down to c3
        (-13.8, 14.0),     # c3: valley floor tucked under c2 (+step) and c4 (-step)
        (-10.25, 32.304),  # c4: steps up from c3 at -10.25 mm and spans 43.500 mm across middle bridge cavity
        (-10.20, 14.215),  # c5: steps up from c4 at -10.20 mm (25.400 mm span), tucks under c6 (-10.15 mm step)
        (-10.15, 16.280),  # c6: steps up from c5 at -10.15 mm (26.500 mm span) across inner shelf collar
    ]

    # Matching under-cutter lateral spans: step sides match `col_pad_spans` (inset by `well_floor_thickness`),
    # while outer/higher-neighbor sides extend across `UnifiedWallKeepSk` so 100% of vertical walls below WellCradle are removed.
    col_under_spans = [
        (-24.0, 12.9),     # c0 (no steps; reaches completely across pinky opening collar)
        (-12.9, 10.35),    # c1 (+X step)
        (-17.5, 10.25),    # c2 (+X step; -X trims bottom of c1 step riser and front c1|c2 L-jog)
        (-17.5, 18.0),     # c3 (lowest valley floor: wide span cleanly trims entire bottom of c2 +X and c4 -X step risers)
        (-10.25, 31.604),  # c4 (-X step and +X bridge wall under U2; 42.800 mm - 2 * well_floor_thickness)
        (-10.20, 14.215),  # c5 (-X step; 25.400 mm - well_floor_thickness)
        (-10.15, 19.780),  # c6 (-X step; 30.000 mm - well_floor_thickness across inner shelf opening collar)
    ]

    def build_col_spline_pts(cids, ox, oy, oz, u_col, v_col, back_ext, front_ext, z_shift_expr=None):
        pts = []
        for ki, kid in enumerate(cids):
            M = keys_by_id[kid]['matrix']
            kc = [M[0][3] - ox, M[1][3] - oy, (M[2][3] - floor_z) - oz]
            ky = [M[0][1], M[1][1], M[2][1]]
            ku, kv = vec_dot(kc, u_col), vec_dot(kc, v_col)
            kyu, kyv = vec_dot(ky, u_col), vec_dot(ky, v_col)
            z_off = f' - ({z_shift_expr})' if z_shift_expr else ''
            if ki == 0:
                p_far = vec_add(kc, vec_scale(ky, back_ext))
                pts.append([f'{vec_dot(p_far, u_col):.4f} mm', f'{vec_dot(p_far, v_col):.4f} mm{z_off}'])
            pts.append([
                f'{ku:.4f} mm + max(3.5 mm, 8.2 mm - 0.35 * well_row_fillet) * {kyu:.5f}',
                f'{kv:.4f} mm + max(3.5 mm, 8.2 mm - 0.35 * well_row_fillet) * {kyv:.5f}{z_off}',
            ])
            pts.append([f'{ku:.4f} mm', f'{kv:.4f} mm{z_off}'])
            pts.append([
                f'{ku:.4f} mm - max(3.5 mm, 8.2 mm - 0.35 * well_row_fillet) * {kyu:.5f}',
                f'{kv:.4f} mm - max(3.5 mm, 8.2 mm - 0.35 * well_row_fillet) * {kyv:.5f}{z_off}',
            ])
            if ki == len(cids) - 1:
                if len(cids) < 5:
                    p_f = vec_add(kc, vec_scale(ky, -7.5))
                    uf, vf = vec_dot(p_f, u_col), vec_dot(p_f, v_col)
                    pts.append([f'{uf - front_ext:.4f} mm', f'{vf + 0.6 * front_ext:.4f} mm{z_off}'])
                else:
                    p_far = vec_add(kc, vec_scale(ky, -front_ext))
                    pts.append([f'{vec_dot(p_far, u_col):.4f} mm', f'{vec_dot(p_far, v_col):.4f} mm{z_off}'])
        return pts

    tall_step_tops = []
    tall_step_feet = []
    med_step_tops = []
    med_step_feet = []
    shallow_step_tops = []

    for ci, ((cids, ox, oy, oz, n_col, u_col, v_col, min_n, max_n), (pad_neg, pad_pos)) in enumerate(
        zip(col_frames, col_pad_spans)
    ):
        x_neg = min_n + pad_neg
        x_pos = max_n + pad_pos
        f_ext = 6.0 if len(cids) < 5 else (14.5 if ci in (2, 3) else 22.0)
        spline_pts = build_col_spline_pts(cids, ox, oy, oz, u_col, v_col, back_ext=15.5, front_ext=f_ext)
        if ci == 4:
            spline_pts[-1] = ['-51.5000 mm', '17.2000 mm']
        elif ci == 5:
            spline_pts[0] = ['58.5000 mm', '15.0000 mm']
            spline_pts[-1] = ['-48.0000 mm', '6.2000 mm']
        elif ci == 6:
            spline_pts[0] = ['38.0000 mm', '9.1000 mm']
            spline_pts[-1] = ['-36.5000 mm', '8.0000 mm']
        u_start, u_end = spline_pts[0][0], spline_pts[-1][0]
        if ci == 4:
            bot_pts = ['s1.end', [u_end, '-11.0 mm'], [u_start, '-9.0 mm'], 's1.start']
        elif ci == 5:
            bot_pts = ['s1.end', [u_end, '-14.0 mm'], [u_start, '-14.0 mm'], 's1.start']
        elif ci == 6:
            bot_pts = ['s1.end', ['-42.0 mm', '-14.0 mm'], [u_start, '-14.0 mm'], 's1.start']
        else:
            bot_pts = ['s1.end', [u_end, '-9.0 mm'], [u_start, '-9.0 mm'], 's1.start']
        sk_name = f'ColPillarSk_{ci}'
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
                {'command': 'sketch.spline.fit_point', 'params': {'points': spline_pts}},
                {
                    'command': 'sketch.line',
                    'params': {'points': bot_pts},
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': sk_name,
                        'distance': f'{x_pos - x_neg:.3f} mm',
                        'operation': op,
                        'name': f'ColPillar_{ci}',
                        **target_kw,
                    },
                },
            ]
        )

        if ci in (1, 2):
            px, py, pz = ox + x_pos * n_col[0], oy + x_pos * n_col[1], oz + kl0_init + x_pos * n_col[2]
            tall_step_tops.append([round(px, 3), round(py, 3), round(pz, 3)])
            _, lox, loy, loz, _, _, lv, _, _ = col_frames[ci + 1]
            zf = (loz + kl0_init) - ((px - lox) * lv[0] + (py - loy) * lv[1]) / lv[2]
            tall_step_feet.append([round(px, 3), round(py, 3), round(zf, 3)])
        if ci == 4:
            px, py, pz = ox + x_neg * n_col[0], oy + x_neg * n_col[1], oz + kl0_init + x_neg * n_col[2]
            tall_step_tops.append([round(px, 3), round(py, 3), round(pz, 3)])
            _, lox, loy, loz, _, _, lv, _, _ = col_frames[3]
            zf = (loz + kl0_init) - ((px - lox) * lv[0] + (py - loy) * lv[1]) / lv[2]
            tall_step_feet.append([round(px, 3), round(py, 3), round(zf, 3)])
        if ci == 5:
            M51 = keys_by_id['c5r1']['matrix']
            du = vec_dot([M51[0][3] - ox, M51[1][3] - oy, (M51[2][3] - floor_z) - oz], u_col)
            dv = vec_dot([M51[0][3] - ox, M51[1][3] - oy, (M51[2][3] - floor_z) - oz], v_col)
            px = ox + du * u_col[0] + dv * v_col[0] + x_neg * n_col[0]
            py = oy + du * u_col[1] + dv * v_col[1] + x_neg * n_col[1]
            pz = oz + kl0_init + du * u_col[2] + dv * v_col[2] + x_neg * n_col[2]
            shallow_step_tops.append([round(px, 3), round(py, 3), round(pz, 3)])
        if ci == 6:
            px, py, pz = ox + x_neg * n_col[0], oy + x_neg * n_col[1], oz + kl0_init + x_neg * n_col[2]
            med_step_tops.append([round(px, 3), round(py, 3), round(pz, 3)])
            _, lox, loy, loz, _, _, lv, _, _ = col_frames[5]
            zf = (loz + kl0_init) - ((px - lox) * lv[0] + (py - loy) * lv[1]) / lv[2]
            med_step_feet.append([round(px, 3), round(py, 3), round(zf, 3)])

    well_valley_picks = []
    _, ax, ay, az, _, _, av, _, _ = col_frames[0]
    _, bx, by, bz, _, _, bv, _, _ = col_frames[1]
    y_sample = 15.1
    da = av[0] * ax + av[2] * (az + kl0_init) - av[1] * (y_sample - ay)
    db = bv[0] * bx + bv[2] * (bz + kl0_init) - bv[1] * (y_sample - by)
    det = av[0] * bv[2] - av[2] * bv[0]
    if abs(det) > 1e-6:
        vx = (da * bv[2] - av[2] * db) / det
        vz = (av[0] * db - da * bv[0]) / det
        well_valley_picks.append([round(vx, 3), round(y_sample, 3), round(vz, 3)])

    # Apply parametric step & valley fillets directly onto the smooth uncut keywell surface
    cmds.extend(
        [
            {
                'command': 'solid.fillet',
                'params': {
                    'body': 'WellCradle',
                    'edges': tall_step_tops + well_valley_picks,
                    'radius': 'max(0.2 mm, well_step_fillet)',
                    'name': 'FilletWellStepsAndValleys',
                },
            },
            {
                'command': 'solid.fillet',
                'params': {
                    'body': 'WellCradle',
                    'edges': med_step_tops,
                    'radius': 'max(0.15 mm, min(well_step_fillet, 0.55 mm))',
                    'name': 'FilletInnerShallowStepTop',
                },
            },
            {
                'command': 'solid.fillet',
                'params': {
                    'body': 'WellCradle',
                    'edges': shallow_step_tops,
                    'radius': 'max(0.10 mm, min(well_step_fillet, 0.14 mm))',
                    'name': 'FilletC5StepTop',
                },
            },
            {
                'command': 'solid.fillet',
                'params': {
                    'body': 'WellCradle',
                    'edges': tall_step_feet,
                    'radius': 'max(0.2 mm, min(well_step_fillet, 0.72 mm))',
                    'name': 'FilletWellStepFeet',
                },
            },
            {
                'command': 'solid.fillet',
                'params': {
                    'body': 'WellCradle',
                    'edges': med_step_feet,
                    'radius': 'max(0.15 mm, min(well_step_fillet, 0.50 mm))',
                    'name': 'FilletInnerShallowStepFoot',
                },
            },
        ]
    )

    # Trim `WellCradle` and `ThumbCradle` to the unified opening collar (`UnifiedCollarTrimSk`)
    t3_z0 = keys_by_id['T3']['matrix'][2][3] - floor_z
    t2_z0 = keys_by_id['T2']['matrix'][2][3] - floor_z
    add_opening_sketch(
        'UnifiedCollarTrimSk', unified_base_exprs, datums['unified_miters'], main_collar_extra, 'well_wall_fillet'
    )
    cmds.extend(
        [
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'UnifiedCollarTrimSk',
                    'start_offset': 'cover_thickness + 1.5 mm',
                    'distance': '85 mm',
                    'operation': 'intersect',
                    'targets': ['WellCradle'],
                    'name': 'TrimWellCradleCollar',
                },
            },
            {
                'command': 'sketch.create',
                'params': {'plane': 'XY', 'offset': f'{t3_z0 - 0.03:.4f} mm + key_lift', 'name': 'TrimWellUnderT3Sk'},
            },
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['21.5 mm', '8.0 mm'],
                        ['48.5 mm', '8.0 mm'],
                        ['48.5 mm', '-46.0 mm'],
                        ['21.5 mm', '-46.0 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'TrimWellUnderT3Sk',
                    'distance': '30.0 mm',
                    'operation': 'cut',
                    'targets': ['WellCradle'],
                    'name': 'TrimWellUnderT3',
                },
            },
            {
                'command': 'sketch.create',
                'params': {'plane': 'XY', 'offset': f'{t2_z0 - 0.035:.4f} mm + key_lift', 'name': 'TrimWellUnderT2Sk'},
            },
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['35.0 mm', '-10.2 mm'],
                        ['55.0 mm', '-10.2 mm'],
                        ['55.0 mm', '-46.0 mm'],
                        ['35.0 mm', '-46.0 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'TrimWellUnderT2Sk',
                    'distance': '30.0 mm',
                    'operation': 'cut',
                    'targets': ['WellCradle'],
                    'name': 'TrimWellUnderT2',
                },
            },
        ]
    )

    # Hollow WellCradle underneath with smooth 7-column WellUnderCutter (zero per-key cuts)
    for ci, ((cids, ox, oy, oz, n_col, u_col, v_col, min_n, max_n), (u_neg_pad, u_pos_pad)) in enumerate(
        zip(col_frames, col_under_spans)
    ):
        u_x_neg = min_n + u_neg_pad
        u_x_pos = max_n + u_pos_pad
        has_neg_step = ci in (4, 5, 6)
        has_pos_step = ci in (1, 2, 4)
        off_expr = f'{u_x_neg:.3f} mm + well_floor_thickness' if has_neg_step else f'{u_x_neg:.3f} mm'
        if has_neg_step and has_pos_step:
            dist_expr = f'{u_x_pos - u_x_neg:.3f} mm - 2 * well_floor_thickness'
        elif has_neg_step or has_pos_step:
            dist_expr = f'{u_x_pos - u_x_neg:.3f} mm - well_floor_thickness'
        else:
            dist_expr = f'{u_x_pos - u_x_neg:.3f} mm'

        uf_ext = 28.0 if len(cids) < 5 else 38.0
        u_spline_pts = build_col_spline_pts(
            cids,
            ox,
            oy,
            oz,
            u_col,
            v_col,
            back_ext=38.0,
            front_ext=uf_ext,
            z_shift_expr='well_floor_thickness',
        )
        if ci == 4:
            u_spline_pts[-1] = ['-67.0000 mm', '15.2000 mm - (well_floor_thickness)']
        elif ci == 5:
            u_spline_pts[-1] = ['-48.0000 mm', '6.2000 mm - (well_floor_thickness)']
        elif ci == 6:
            u_spline_pts[-1] = ['-36.5000 mm', '7.7000 mm - (well_floor_thickness)']
        u_start, u_end = u_spline_pts[0][0], u_spline_pts[-1][0]
        u_front_bot = '-70.0 mm' if ci == 6 else u_end
        sk_name = f'ColUnderSk_{ci}'
        op = 'new' if ci == 0 else 'join'
        target_kw = {'body_name': 'WellUnderCutter'} if ci == 0 else {'targets': ['WellUnderCutter']}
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
                        'offset': off_expr,
                        'name': sk_name,
                    },
                },
                {'command': 'sketch.spline.fit_point', 'params': {'points': u_spline_pts}},
                {
                    'command': 'sketch.line',
                    'params': {'points': ['s1.end', [u_front_bot, '-78.0 mm'], [u_start, '-78.0 mm'], 's1.start']},
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': sk_name,
                        'distance': dist_expr,
                        'operation': op,
                        'name': f'ColUnder_{ci}',
                        **target_kw,
                    },
                },
            ]
        )
        if ci == 4:
            cmds.extend(
                [
                    {
                        'command': 'sketch.create',
                        'params': {
                            'plane': 'XY',
                            'offset': f'{t3_z0 - 0.03:.4f} mm + key_lift - well_floor_thickness',
                            'name': 'TrimColUnder4CeilingSk',
                        },
                    },
                    {
                        'command': 'sketch.line',
                        'params': {
                            'points': [
                                ['21.5 mm', '8.0 mm'],
                                ['48.5 mm', '8.0 mm'],
                                ['48.5 mm', '-46.0 mm'],
                                ['21.5 mm', '-46.0 mm'],
                            ],
                            'closed': True,
                        },
                    },
                    {'command': 'sketch.finish', 'params': {}},
                    {
                        'command': 'solid.extrude',
                        'params': {
                            'sketch': 'TrimColUnder4CeilingSk',
                            'distance': '30.0 mm',
                            'operation': 'cut',
                            'targets': ['WellUnderCutter'],
                            'name': 'TrimColUnder4Ceiling',
                        },
                    },
                ]
            )

    cmds.extend(
        [
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'offset': '-14.0 mm', 'name': 'WellUnderBaseSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [['-110 mm', '-75 mm'], ['110 mm', '-75 mm'], ['110 mm', '125 mm'], ['-110 mm', '125 mm']],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'WellUnderBaseSk',
                    'distance': '11.0 mm',
                    'operation': 'join',
                    'targets': ['WellUnderCutter'],
                    'name': 'BridgeWellUnderCutterBase',
                },
            },
        ]
    )

    # Refactored L-shaped ThumbCradle & ThumbUnderCutter sharing ONE unified horizontal row direction `u_th`
    M_N_th, M_T3_th = keys_by_id['N']['matrix'], keys_by_id['T3']['matrix']
    u_th = vec_norm([M_T3_th[0][3] - M_N_th[0][3], M_T3_th[1][3] - M_N_th[1][3], 0.0])
    v_th = [0.0, 0.0, 1.0]
    n_th = vec_norm(vec_cross(u_th, v_th))

    thumb_rows = [
        (['N', 'T2', 'T3'], -16.0, 13.5),
        (['U3', 'U2'], -10.55, 20.25),
    ]
    thumb_frames = []
    for ri, (rids, y_neg, y_pos) in enumerate(thumb_rows):
        M_mid = keys_by_id[rids[0]]['matrix']
        u_row, v_row, n_row = u_th, v_th, n_th
        ox, oy, oz = M_mid[0][3], M_mid[1][3], M_mid[2][3] - floor_z
        thumb_frames.append((rids, ox, oy, oz, n_row, u_row, v_row, y_neg, y_pos))

        def build_thumb_spline(z_shift_expr=None, left_ext=36.0):
            pts = []
            z_off = f' - ({z_shift_expr})' if z_shift_expr else ''
            for ki, kid in enumerate(rids):
                M = keys_by_id[kid]['matrix']
                kc = [M[0][3] - ox, M[1][3] - oy, (M[2][3] - floor_z) - oz]
                kx = [M[0][0], M[1][0], M[2][0]]
                if vec_dot(kx, u_row) < 0:
                    kx = [-kx[0], -kx[1], -kx[2]]
                ku, kv = vec_dot(kc, u_row), vec_dot(kc, v_row)
                kxu, kxv = vec_dot(kx, u_row), vec_dot(kx, v_row)
                if ki == 0:
                    p_l = vec_add(kc, vec_scale(kx, -left_ext))
                    p_lm = vec_add(kc, vec_scale(kx, -0.5 * (left_ext + 8.0)))
                    pts.append([f'{vec_dot(p_l, u_row):.4f} mm', f'{vec_dot(p_l, v_row):.4f} mm{z_off}'])
                    pts.append([f'{vec_dot(p_lm, u_row):.4f} mm', f'{vec_dot(p_lm, v_row):.4f} mm{z_off}'])
                pts.append([
                    f'{ku:.4f} mm - max(3.5 mm, 8.0 mm - 0.35 * well_row_fillet) * {kxu:.5f}',
                    f'{kv:.4f} mm - max(3.5 mm, 8.0 mm - 0.35 * well_row_fillet) * {kxv:.5f}{z_off}',
                ])
                pts.append([f'{ku:.4f} mm', f'{kv:.4f} mm{z_off}'])
                pts.append([
                    f'{ku:.4f} mm + max(3.5 mm, 8.0 mm - 0.35 * well_row_fillet) * {kxu:.5f}',
                    f'{kv:.4f} mm + max(3.5 mm, 8.0 mm - 0.35 * well_row_fillet) * {kxv:.5f}{z_off}',
                ])
                if ki == len(rids) - 1:
                    if ri == 0:
                        if z_shift_expr:
                            pts.append(['46.5000 mm', f'3.3300 mm{z_off}'])
                            pts.append(['48.6500 mm', f'3.3300 mm{z_off}'])
                        else:
                            pts.append(['48.2000 mm', '3.3322 mm'])
                            pts.append(['50.9500 mm', '3.3300 mm'])
                    else:
                        if z_shift_expr:
                            pts.append(['27.0000 mm', f'3.1200 mm{z_off}'])
                            pts.append([f'31.4000 mm - {z_shift_expr}', f'3.1800 mm{z_off}'])
                        else:
                            pts.append(['28.6000 mm', '3.1300 mm'])
                            pts.append(['31.4000 mm', '3.1800 mm'])
            return pts

        t_pts = build_thumb_spline(z_shift_expr=None, left_ext=36.0)
        t_bot_pts = (
            ['s1.end', ['50.9500 mm', '-8.6 mm'], [t_pts[0][0], '-14.5 mm'], 's1.start']
            if ri == 0
            else ['s1.end', ['31.4000 mm', '-5.5 mm'], [t_pts[0][0], '-13.5 mm'], 's1.start']
        )
        sk_name = f'ThumbPillarSk_{ri}'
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
                {'command': 'sketch.spline.fit_point', 'params': {'points': t_pts}},
                {
                    'command': 'sketch.line',
                    'params': {'points': t_bot_pts},
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': sk_name,
                        'distance': f'{y_pos - y_neg:.3f} mm',
                        'operation': op,
                        'name': f'ThumbPillar_{ri}',
                        **target_kw,
                    },
                },
            ]
        )

        u_pts = build_thumb_spline(z_shift_expr='well_floor_thickness', left_ext=38.0)
        u_off = f'{y_neg:.3f} mm + well_floor_thickness' if ri == 1 else '-25.000 mm'
        u_dist = '27.000 mm - well_floor_thickness' if ri == 1 else '43.000 mm - well_floor_thickness'
        usk_name = f'ThumbUnderSk_{ri}'
        u_target_kw = {'body_name': 'ThumbUnderCutter'} if ri == 0 else {'targets': ['ThumbUnderCutter']}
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
                        'offset': u_off,
                        'name': usk_name,
                    },
                },
                {'command': 'sketch.spline.fit_point', 'params': {'points': u_pts}},
                {
                    'command': 'sketch.line',
                    'params': {'points': ['s1.end', [u_pts[-1][0], '-72.0 mm'], [u_pts[0][0], '-72.0 mm'], 's1.start']},
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': usk_name,
                        'distance': u_dist,
                        'operation': op,
                        'name': f'ThumbUnder_{ri}',
                        **u_target_kw,
                    },
                },
            ]
        )
        if ri == 0:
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
                            'offset': f'{y_pos:.3f} mm - well_floor_thickness',
                            'name': 'TrimThumbUnderLCornerSk',
                        },
                    },
                    {
                        'command': 'sketch.line',
                        'params': {
                            'points': [
                                ['31.4000 mm - well_floor_thickness', '15.0 mm'],
                                ['60.0 mm', '15.0 mm'],
                                ['60.0 mm', '-75.0 mm'],
                                ['31.4000 mm - well_floor_thickness', '-75.0 mm'],
                            ],
                            'closed': True,
                        },
                    },
                    {'command': 'sketch.finish', 'params': {}},
                    {
                        'command': 'solid.extrude',
                        'params': {
                            'sketch': 'TrimThumbUnderLCornerSk',
                            'distance': '12.0 mm',
                            'operation': 'cut',
                            'targets': ['ThumbUnderCutter'],
                            'name': 'TrimThumbUnderLCorner',
                        },
                    },
                ]
            )

    _, tox0, toy0, toz0, tn0, _, _, _, ty_pos0 = thumb_frames[0]
    _, tox1, toy1, toz1, tn1, _, _, ty_neg1, _ = thumb_frames[1]
    dn_0_in_1 = (tox0 - tox1) * tn1[0] + (toy0 - toy1) * tn1[1] + ty_pos0
    t3_back_left_v = [
        round(tox0 + 50.95 * u_th[0] + ty_pos0 * tn0[0], 3),
        round(toy0 + 50.95 * u_th[1] + ty_pos0 * tn0[1], 3),
        round(toz0 + kl0_init - 2.0, 3),
    ]
    l_concave_v = [
        round(tox1 + 31.40 * u_th[0] + dn_0_in_1 * tn1[0], 3),
        round(toy1 + 31.40 * u_th[1] + dn_0_in_1 * tn1[1], 3),
        round(toz0 + kl0_init + 0.4, 3),
    ]
    u2_front_left_v = [
        round(tox1 + 31.40 * u_th[0] + ty_neg1 * tn1[0], 3),
        round(toy1 + 31.40 * u_th[1] + ty_neg1 * tn1[1], 3),
        round(toz1 + kl0_init + 1.76, 3),
    ]
    t3_left_top = [
        round(tox0 + 50.95 * u_th[0], 3),
        round(toy0 + 50.95 * u_th[1], 3),
        round(toz0 + kl0_init + 3.33, 3),
    ]
    t3_back_top = [
        round(tox0 + 42.0 * u_th[0] + ty_pos0 * tn0[0], 3),
        round(toy0 + 42.0 * u_th[1] + ty_pos0 * tn0[1], 3),
        round(toz0 + kl0_init + 3.332, 3),
    ]
    u2_left_top = [
        round(tox1 + 31.40 * u_th[0] + 3.6 * tn1[0], 3),
        round(toy1 + 31.40 * u_th[1] + 3.6 * tn1[1], 3),
        round(toz1 + kl0_init + 3.18, 3),
    ]
    tpx = tox1 + ty_neg1 * tn1[0]
    tpy = toy1 + ty_neg1 * tn1[1]
    tpz_top = toz1 + kl0_init + ty_neg1 * tn1[2]
    tpz_foot = (keys_by_id['N']['matrix'][2][3] - floor_z) + kl0_init
    cmds.extend(
        [
            {
                'command': 'solid.fillet',
                'params': {
                    'body': 'ThumbCradle',
                    'edges': [t3_back_left_v, l_concave_v, u2_front_left_v],
                    'radius': 'max(0.35 mm, min(well_step_fillet + 0.25 mm, 1.2 mm))',
                    'name': 'FilletThumbLCorner',
                },
            },
            {
                'command': 'solid.fillet',
                'params': {
                    'body': 'ThumbCradle',
                    'edges': [t3_left_top, t3_back_top, u2_left_top, [round(tpx, 3), round(tpy, 3), round(tpz_top, 3)]],
                    'radius': 'max(0.2 mm, min(0.75 * well_step_fillet, 0.9 mm))',
                    'name': 'FilletThumbStepTop',
                },
            },
            {
                'command': 'solid.fillet',
                'params': {
                    'body': 'ThumbCradle',
                    'edges': [[round(tpx, 3), round(tpy, 3), round(tpz_foot, 3)]],
                    'radius': 'max(0.15 mm, min(well_step_fillet, 0.55 mm))',
                    'tangent_chain': False,
                    'name': 'FilletThumbStepFoot',
                },
            },
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'offset': '-14.0 mm', 'name': 'ThumbUnderBaseSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [['-10 mm', '-75 mm'], ['125 mm', '-75 mm'], ['125 mm', '40 mm'], ['-10 mm', '40 mm']],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'ThumbUnderBaseSk',
                    'distance': '11.0 mm',
                    'operation': 'join',
                    'targets': ['ThumbUnderCutter'],
                    'name': 'BridgeThumbUnderCutterBase',
                },
            },
        ]
    )

    cmds.extend(
        [
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'UnifiedCollarTrimSk',
                    'start_offset': 'cover_thickness + 1.5 mm',
                    'distance': '85 mm',
                    'operation': 'intersect',
                    'targets': ['ThumbCradle'],
                    'name': 'TrimThumbCradleCollar',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_top_L',
                    'tools': ['WellCradle', 'ThumbCradle'],
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'JoinKeyWellAndThumbCradles',
                },
            },
        ]
    )

    # Clip `WellUnderCutter` and `ThumbUnderCutter` strictly inside `case_top_L`'s outer perimeter & front seam walls,
    # then subtract them directly from `case_top_L` so ZERO vertical walls hang below the keywell or thumb well floors.
    add_opening_sketch(
        'UnifiedUnderClipSk', unified_base_exprs, datums['unified_miters'], 'key_clearance + 4.25 mm', 'well_wall_fillet'
    )
    add_filleted_hex_sketch('UnderOuterGuardSk', inward_expr='wall_thickness + 0.05 mm')
    cmds.extend(
        [
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'UnifiedUnderClipSk',
                    'start_offset': '-20.0 mm',
                    'distance': '115.0 mm',
                    'operation': 'intersect',
                    'targets': ['WellUnderCutter', 'ThumbUnderCutter'],
                    'name': 'ClipUnderCuttersToCollar',
                },
            },
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'UnderOuterGuardSk',
                    'start_offset': '-20.0 mm',
                    'distance': '115.0 mm',
                    'operation': 'intersect',
                    'targets': ['WellUnderCutter', 'ThumbUnderCutter'],
                    'name': 'KeepOuterWallsFromUnderCutters',
                },
            },
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': 'UnderSeamGuardSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['pinky_x - 25 mm', 'palm_front_y - 25 mm'],
                        ['shelf_x + 25 mm', 'palm_front_y - 25 mm'],
                        ['shelf_x + 25 mm', 'seam_y + wall_thickness + 0.05 mm'],
                        ['pinky_x - 25 mm', 'seam_y + wall_thickness + 0.05 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'UnderSeamGuardSk',
                    'start_offset': '-20.0 mm',
                    'distance': '115.0 mm',
                    'operation': 'cut',
                    'targets': ['WellUnderCutter', 'ThumbUnderCutter'],
                    'name': 'KeepFrontSeamWallFromUnderCutters',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_top_L',
                    'tools': ['WellUnderCutter', 'ThumbUnderCutter'],
                    'operation': 'cut',
                    'keep_tools': False,
                    'name': 'HollowWellAndThumbUndersides',
                },
            },
        ]
    )

    # Add parametric top-edge fillet around the unified keywell & thumb opening on `case_top_L`
    rim_side0 = param_vals['rim_side'][0]
    side_lift0 = param_vals['side_lift'][0]
    kc0 = param_vals['key_clearance'][0]
    pm0 = param_vals['pinky_margin'][0]
    open_x0 = well_min_x0 - kc0
    hs_x0 = well_min_x0 - kc0 - pm0 - 12.0
    hs_t = max(0.0, min(1.0, (open_x0 - hs_x0) / (-22.0 - hs_x0)))
    well_top_edge_z0 = 16.0 + rim_side0 + side_lift0 + kl0 + hs_t * (4.0 - side_lift0)
    cmds.append(
        {
            'command': 'solid.fillet',
            'params': {
                'body': 'case_top_L',
                'edges': [[round(open_x0, 3), 15.0, round(well_top_edge_z0, 2)]],
                'radius': 'max(0.25 mm, min(opening_edge_round, 1.2 mm))',
                'name': 'FilletWellTopOpeningEdge',
            },
        }
    )

    # 12. Canonical Amoeba socket boss & `SocketCutterTemplate` built ONCE at the origin, then copied to all 37 key poses
    hw = 'amoeba_pcb_size / 2 + 0.2 mm'
    cw = 'amoeba_clip_width / 2'
    clip_y = 'amoeba_pcb_size / 2 - amoeba_clip_overhang'
    flange_half = 'socket_size / 2 + 1.1 mm'

    cmds.extend(
        [
            # Master Well Socket Boss (reaches deep into front/back opening walls along Y, >= 1.0 mm wall around Amoeba pocket)
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'offset': '-0.85 mm', 'name': 'MasterWellBossSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['-(amoeba_pcb_size / 2 + 1.25 mm)', '-(amoeba_pcb_size / 2 + 4.80 mm)'],
                        ['amoeba_pcb_size / 2 + 1.25 mm', '-(amoeba_pcb_size / 2 + 4.80 mm)'],
                        ['amoeba_pcb_size / 2 + 1.25 mm', 'amoeba_pcb_size / 2 + 5.60 mm'],
                        ['-(amoeba_pcb_size / 2 + 1.25 mm)', 'amoeba_pcb_size / 2 + 5.60 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'MasterWellBossSk',
                    'distance': 'holder_total_depth - 0.85 mm',
                    'direction': 'negative',
                    'operation': 'new',
                    'body_name': 'WellBossTemplate',
                    'name': 'ExtrudeWellBossTemplate',
                },
            },
            # Master C5 Well Boss (bridges the lower side of the tight c5->c6 step cleanly underneath c6 with zero air gap)
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'offset': '-0.85 mm', 'name': 'MasterWellBossC5Sk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['-(amoeba_pcb_size / 2 + 1.25 mm)', '-(amoeba_pcb_size / 2 + 4.80 mm)'],
                        ['amoeba_pcb_size / 2 + 2.25 mm', '-(amoeba_pcb_size / 2 + 4.80 mm)'],
                        ['amoeba_pcb_size / 2 + 2.25 mm', 'amoeba_pcb_size / 2 + 5.60 mm'],
                        ['-(amoeba_pcb_size / 2 + 1.25 mm)', 'amoeba_pcb_size / 2 + 5.60 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'MasterWellBossC5Sk',
                    'distance': 'holder_total_depth - 0.85 mm',
                    'direction': 'negative',
                    'operation': 'new',
                    'body_name': 'WellBossC5Template',
                    'name': 'ExtrudeWellBossC5Template',
                },
            },
            # Master Thumb Socket Boss (continuous along X thumb row, >= 1.0 mm wall around Amoeba pocket)
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'offset': '-0.85 mm', 'name': 'MasterThumbBossSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['-(amoeba_pcb_size / 2 + 1.22 mm)', '-(amoeba_pcb_size / 2 + 1.22 mm)'],
                        ['amoeba_pcb_size / 2 + 1.22 mm', '-(amoeba_pcb_size / 2 + 1.22 mm)'],
                        ['amoeba_pcb_size / 2 + 1.22 mm', 'amoeba_pcb_size / 2 + 1.22 mm'],
                        ['-(amoeba_pcb_size / 2 + 1.22 mm)', 'amoeba_pcb_size / 2 + 1.22 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'MasterThumbBossSk',
                    'distance': 'holder_total_depth - 0.85 mm',
                    'direction': 'negative',
                    'operation': 'new',
                    'body_name': 'ThumbBossTemplate',
                    'name': 'ExtrudeThumbBossTemplate',
                },
            },
            # Canonical `SocketCutterTemplate` solid:
            # (0) Switch upper-flange top-surface spot-face clearance (`socket_size + 2.2 mm` square, z = -0.40 mm upward +3.4 mm)
            # Ensures every MX switch's 15.6 x 15.6 mm upper housing flange seats dead-flat on an unobstructed landing pad.
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'offset': '-0.40 mm', 'name': 'MasterFlangeClearSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        [f'-({flange_half})', f'-({flange_half})'],
                        [flange_half, f'-({flange_half})'],
                        [flange_half, flange_half],
                        [f'-({flange_half})', flange_half],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'MasterFlangeClearSk',
                    'distance': '3.4 mm',
                    'operation': 'new',
                    'body_name': 'SocketCutterTemplate',
                    'name': 'ExtrudeMasterFlangeClearance',
                },
            },
            # (a) Square MX switch cutout (`socket_size x socket_size`, reaching +14 mm inside the 16 mm keycap clearance envelope)
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'offset': '14.0 mm', 'name': 'MasterSwHoleSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['-socket_size / 2', '-socket_size / 2'],
                        ['socket_size / 2', '-socket_size / 2'],
                        ['socket_size / 2', 'socket_size / 2'],
                        ['-socket_size / 2', 'socket_size / 2'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'MasterSwHoleSk',
                    'distance': '14.0 mm + holder_total_depth + 3.0 mm',
                    'direction': 'negative',
                    'operation': 'join',
                    'targets': ['SocketCutterTemplate'],
                    'name': 'ExtrudeMasterSwHole',
                },
            },
            # (b) 4-way switch-clip recess notches directly below thin `socket_plate_thickness` plate
            {
                'command': 'sketch.create',
                'params': {'plane': 'XY', 'offset': '-(0.40 mm + socket_plate_thickness)', 'name': 'MasterNotchSk'},
            },
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['-recess_notch_width / 2', '-(socket_size / 2 + recess_notch_depth)'],
                        ['recess_notch_width / 2', '-(socket_size / 2 + recess_notch_depth)'],
                        ['recess_notch_width / 2', '-recess_notch_width / 2'],
                        ['socket_size / 2 + recess_notch_depth', '-recess_notch_width / 2'],
                        ['socket_size / 2 + recess_notch_depth', 'recess_notch_width / 2'],
                        ['recess_notch_width / 2', 'recess_notch_width / 2'],
                        ['recess_notch_width / 2', 'socket_size / 2 + recess_notch_depth'],
                        ['-recess_notch_width / 2', 'socket_size / 2 + recess_notch_depth'],
                        ['-recess_notch_width / 2', 'recess_notch_width / 2'],
                        ['-(socket_size / 2 + recess_notch_depth)', 'recess_notch_width / 2'],
                        ['-(socket_size / 2 + recess_notch_depth)', '-recess_notch_width / 2'],
                        ['-recess_notch_width / 2', '-recess_notch_width / 2'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'MasterNotchSk',
                    'distance': 'amoeba_clearance_depth + 0.1 mm',
                    'direction': 'negative',
                    'operation': 'join',
                    'targets': ['SocketCutterTemplate'],
                    'name': 'ExtrudeMasterNotches',
                },
            },
            # (c) Captive Amoeba single-switch PCB square slot (`amoeba_pcb_size x amoeba_pcb_size x amoeba_pcb_thickness`)
            {
                'command': 'sketch.create',
                'params': {
                    'plane': 'XY',
                    'offset': '-(0.40 mm + socket_plate_thickness + amoeba_clearance_depth)',
                    'name': 'MasterAmoebaSk',
                },
            },
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        [f'-({hw})', f'-({hw})'],
                        [hw, f'-({hw})'],
                        [hw, hw],
                        [f'-({hw})', hw],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'MasterAmoebaSk',
                    'distance': 'amoeba_pcb_thickness',
                    'direction': 'negative',
                    'operation': 'join',
                    'targets': ['SocketCutterTemplate'],
                    'name': 'ExtrudeMasterAmoeba',
                },
            },
            # (d) Amoeba PCB snap-retention entry (leaves centered North & South snap-hook ledges below PCB)
            {
                'command': 'sketch.create',
                'params': {
                    'plane': 'XY',
                    'offset': '-(0.40 mm + socket_plate_thickness + amoeba_clearance_depth + amoeba_pcb_thickness)',
                    'name': 'MasterEntrySk',
                },
            },
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        [f'-({hw})', f'-({hw})'],
                        [f'-({cw})', f'-({hw})'],
                        [f'-({cw})', f'-({clip_y})'],
                        [cw, f'-({clip_y})'],
                        [cw, f'-({hw})'],
                        [hw, f'-({hw})'],
                        [hw, hw],
                        [cw, hw],
                        [cw, clip_y],
                        [f'-({cw})', clip_y],
                        [f'-({cw})', hw],
                        [f'-({hw})', hw],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.fillet', 'params': {'a': 'l2', 'b': 'l3', 'radius': 'min(0.65 mm, amoeba_clip_overhang * 0.9)'}},
            {'command': 'sketch.fillet', 'params': {'a': 'l3', 'b': 'l4', 'radius': 'min(0.65 mm, amoeba_clip_overhang * 0.9)'}},
            {'command': 'sketch.fillet', 'params': {'a': 'l8', 'b': 'l9', 'radius': 'min(0.65 mm, amoeba_clip_overhang * 0.9)'}},
            {'command': 'sketch.fillet', 'params': {'a': 'l9', 'b': 'l10', 'radius': 'min(0.65 mm, amoeba_clip_overhang * 0.9)'}},
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'MasterEntrySk',
                    'distance': '1.5 mm',
                    'direction': 'negative',
                    'taper': '14 deg',
                    'operation': 'join',
                    'targets': ['SocketCutterTemplate'],
                    'name': 'ExtrudeMasterEntry',
                },
            },
        ]
    )

    well_boss_copies = []
    thumb_boss_copies = []
    all_cutter_copies = []
    for k in datums['keys']:
        kid = k['id']
        M = k['matrix']
        axis, angle_deg = mat_to_axis_angle(M)
        tx, ty, tz = M[0][3], M[1][3], M[2][3] - floor_z
        is_thumb = kid in THUMB_IDS
        if is_thumb:
            boss_tpl = 'ThumbBossTemplate'
        elif k.get('col') == 5:
            boss_tpl = 'WellBossC5Template'
        else:
            boss_tpl = 'WellBossTemplate'
        boss_copy = f'SocketBoss_{kid}'
        cutter_copy = f'SocketCutter_{kid}'
        if is_thumb:
            thumb_boss_copies.append(boss_copy)
        else:
            well_boss_copies.append(boss_copy)
        all_cutter_copies.append(cutter_copy)

        move_params = {
            'bodies': [boss_tpl, 'SocketCutterTemplate'],
            'origin': [0, 0, 0],
            'translate': [f'{tx:.4f} mm', f'{ty:.4f} mm', f'{tz:.4f} mm + key_lift'],
            'copy': True,
            'body_names': [boss_copy, cutter_copy],
            'name': f'PlaceSocket_{kid}',
        }
        if axis is not None:
            move_params['axis'] = axis
            move_params['angle'] = f'{angle_deg:.6f} deg'
        cmds.append({'command': 'solid.move', 'params': move_params})

    cmds.append(
        {
            'command': 'solid.remove',
            'params': {
                'bodies': ['WellBossTemplate', 'WellBossC5Template', 'ThumbBossTemplate', 'SocketCutterTemplate'],
                'name': 'RemoveSocketTemplates',
            },
        }
    )

    # Pre-merge pure-planar column & thumb boss bars BEFORE unioning with curved NURBS `case_L` (4x faster boolean)
    col_boss_bars = []
    for ci, cids in enumerate(col_groups):
        cb = [f'SocketBoss_{kid}' for kid in cids]
        cmds.append(
            {
                'command': 'solid.combine',
                'params': {
                    'target': cb[0],
                    'tools': cb[1:],
                    'operation': 'join',
                    'keep_tools': False,
                    'name': f'MergeColBossBar_{ci}',
                },
            }
        )
        col_boss_bars.append(cb[0])

    cmds.append(
        {
            'command': 'solid.combine',
            'params': {
                'target': col_boss_bars[5],
                'tools': [col_boss_bars[6]],
                'operation': 'join',
                'keep_tools': False,
                'name': 'MergeCol5And6Bars',
            },
        }
    )
    col_boss_bars.pop(6)

    thumb_boss_bars = ['SocketBoss_T3', 'SocketBoss_U2']
    cmds.extend(
        [
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': 'UnifiedCollarTrimSk',
                        'start_offset': 'cover_thickness + 1.5 mm',
                        'distance': '85 mm',
                        'operation': 'intersect',
                        'targets': col_boss_bars,
                        'name': 'TrimWellBossBarsToCollar',
                    },
                },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'SocketBoss_T3',
                    'tools': ['SocketBoss_T2', 'SocketBoss_N'],
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'MergeLowerThumbBossBar',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'SocketBoss_U2',
                    'tools': ['SocketBoss_U3'],
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'MergeUpperThumbBossBar',
                },
            },
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'UnifiedCollarTrimSk',
                    'start_offset': 'cover_thickness + 1.5 mm',
                    'distance': '85 mm',
                    'operation': 'intersect',
                    'targets': thumb_boss_bars,
                    'name': 'TrimThumbBossBarsToCollar',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_top_L',
                    'tools': col_boss_bars + thumb_boss_bars,
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'JoinSocketBossClusters',
                },
            },
        ]
    )

    # Trim anything on `case_top_L` dipping below the contoured split surface outside `TopLipInnerClearSk` so the drop-in
    # keywell never touches `case_L`'s tall vertical walls, then build the wave-following 360° stepped registration lip
    # and 4 contoured M3 fastener bosses joining `case_top_L` to `case_L`.
    add_filleted_hex_sketch('TopLipInnerClearSk', inward_expr='wall_thickness + cover_clearance + 1.45 mm')
    add_filleted_hex_sketch('TopLipOuterSk', inward_expr='wall_thickness + cover_clearance + 0.15 mm')
    add_filleted_hex_sketch('TopLipAnchorSk', inward_expr='wall_thickness - 0.55 mm')

    lip_step_secs = build_surface_loft_sections('LipStepSec', z_shift_expr='top_rim_skirt - 0.15 mm')
    lip_bot_secs = build_surface_loft_sections('LipBotSec', z_shift_expr='top_rim_skirt + 1.45 mm')
    lug_top_secs = build_surface_loft_sections('LugTopSec', z_shift_expr='top_rim_skirt + 0.05 mm')
    lug_cbore_secs = build_surface_loft_sections('LugCboreSec', z_shift_expr='top_rim_skirt + 1.95 mm')
    lug_bot_secs = build_surface_loft_sections('LugBotSec', z_shift_expr='top_rim_skirt + 3.45 mm')
    lug_floor_secs = build_surface_loft_sections('LugFloorSec', z_shift_expr='top_rim_skirt + 5.20 mm')
    ins_top_secs = build_surface_loft_sections(
        'InsTopSec', z_shift_expr='max(1.2 mm, top_rim_skirt - min(insert_length, 4.2 mm))'
    )

    cmds.extend(
        [
            {
                'command': 'solid.move',
                'params': {
                    'bodies': ['SplitVolume'],
                    'translate': [0, 0, 0],
                    'copy': True,
                    'body_names': ['BelowSplitRingGuard'],
                    'name': 'CloneSplitVolumeForPerimeterGuard',
                },
            },
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'TopLipOuterSk',
                    'start_offset': '-10.0 mm',
                    'distance': '105.0 mm',
                    'operation': 'new',
                    'body_name': 'BelowSplitSafeCore',
                    'name': 'ExtrudeBelowSplitSafeCore',
                },
            },
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': 'TopLipFrontInnerTrimSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['pinky_x - 30 mm', 'palm_front_y - 30 mm'],
                        ['shelf_x + 30 mm', 'palm_front_y - 30 mm'],
                        ['shelf_x + 30 mm', 'seam_y + wall_thickness + cover_clearance + 1.45 mm'],
                        ['pinky_x - 30 mm', 'seam_y + wall_thickness + cover_clearance + 1.45 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'TopLipFrontInnerTrimSk',
                    'start_offset': '-12.0 mm',
                    'distance': '110.0 mm',
                    'operation': 'cut',
                    'targets': ['BelowSplitSafeCore'],
                    'name': 'ClipSafeCoreBehindSeam',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'BelowSplitRingGuard',
                    'tools': ['BelowSplitSafeCore'],
                    'operation': 'cut',
                    'keep_tools': False,
                    'name': 'PunchSafeCoreFromRingGuard',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_top_L',
                    'tools': ['BelowSplitRingGuard'],
                    'operation': 'cut',
                    'keep_tools': False,
                    'name': 'TrimCaseTopBelowSplitPerimeter',
                },
            },
            # Build contoured 360° stepped inner registration lip following `SplitVolume` and extending all the way to the top
            {
                'command': 'solid.loft',
                'params': {
                    'sections': lip_step_secs,
                    'operation': 'new',
                    'body_name': 'LipStepVol',
                    'name': 'LoftLipStepVol',
                },
            },
            {
                'command': 'solid.loft',
                'params': {
                    'sections': lip_bot_secs,
                    'operation': 'new',
                    'body_name': 'LipBotVol',
                    'name': 'LoftLipBotVol',
                },
            },
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'TopLipOuterSk',
                    'start_offset': '0.0 mm',
                    'distance': '95.0 mm',
                    'operation': 'new',
                    'body_name': 'TopAlignLip',
                    'name': 'ExtrudeTopAlignLipLowerRaw',
                },
            },
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': 'TopLipFrontStepTrimSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['pinky_x - 30 mm', 'palm_front_y - 30 mm'],
                        ['shelf_x + 30 mm', 'palm_front_y - 30 mm'],
                        ['shelf_x + 30 mm', 'seam_y + wall_thickness + cover_clearance + 0.15 mm'],
                        ['pinky_x - 30 mm', 'seam_y + wall_thickness + cover_clearance + 0.15 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'TopLipFrontStepTrimSk',
                    'start_offset': '-2.0 mm',
                    'distance': '100.0 mm',
                    'operation': 'cut',
                    'targets': ['TopAlignLip'],
                    'name': 'TrimTopLipFrontClearance',
                },
            },
            {
                'command': 'solid.loft',
                'params': {
                    'sections': rim_roof_secs,
                    'operation': 'intersect',
                    'targets': ['TopAlignLip'],
                    'name': 'CapTopAlignLipToRoof',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'TopAlignLip',
                    'tools': ['LipBotVol'],
                    'operation': 'cut',
                    'keep_tools': False,
                    'name': 'TrimTopAlignLipBottom',
                },
            },
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'TopLipAnchorSk',
                    'start_offset': '0.0 mm',
                    'distance': '95.0 mm',
                    'operation': 'new',
                    'body_name': 'TopAlignAnchor',
                    'name': 'ExtrudeTopAlignLipAnchorRaw',
                },
            },
            {'command': 'sketch.create', 'params': {'plane': 'XY', 'name': 'TopLipFrontAnchorTrimSk'}},
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['pinky_x - 30 mm', 'palm_front_y - 30 mm'],
                        ['shelf_x + 30 mm', 'palm_front_y - 30 mm'],
                        ['shelf_x + 30 mm', 'seam_y + wall_thickness - 0.55 mm'],
                        ['pinky_x - 30 mm', 'seam_y + wall_thickness - 0.55 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'TopLipFrontAnchorTrimSk',
                    'start_offset': '-2.0 mm',
                    'distance': '100.0 mm',
                    'operation': 'cut',
                    'targets': ['TopAlignAnchor'],
                    'name': 'TrimTopLipFrontAnchor',
                },
            },
            {
                'command': 'solid.loft',
                'params': {
                    'sections': rim_roof_secs,
                    'operation': 'intersect',
                    'targets': ['TopAlignAnchor'],
                    'name': 'CapTopAlignAnchorToRoof',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'TopAlignAnchor',
                    'tools': ['LipStepVol'],
                    'operation': 'cut',
                    'keep_tools': False,
                    'name': 'TrimTopAlignAnchorBase',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'TopAlignLip',
                    'tools': ['TopAlignAnchor'],
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'JoinAnchorToTopAlignLip',
                },
            },
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'TopLipInnerClearSk',
                    'start_offset': '0.0 mm',
                    'distance': '95.0 mm',
                    'operation': 'new',
                    'body_name': 'TopLipCoreCutter',
                    'name': 'ExtrudeTopLipCoreCutter',
                },
            },
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'TopLipFrontInnerTrimSk',
                    'start_offset': '-2.0 mm',
                    'distance': '100.0 mm',
                    'operation': 'cut',
                    'targets': ['TopLipCoreCutter'],
                    'name': 'TrimTopLipCoreCutterFront',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'TopAlignLip',
                    'tools': ['TopLipCoreCutter'],
                    'operation': 'cut',
                    'keep_tools': False,
                    'name': 'HollowTopAlignLip',
                },
            },
        ]
    )

    # 4 vertical M3 tabs on `case_top_L` extending all the way to the roof, with horizontal M3 countersunk screws & hex nut pockets:
    # - `PinkyFront` at y = -38.0 mm (in front of c0r4 and 14+ mm above CaseSeamPinky)
    # - `BackPinky` at x = -55.0 mm on the back wall behind c0r0/c1r0 (16+ mm clear of keywell)
    # - `ShelfFront` & `ShelfBack` on the inner display shelf wall
    cmds.extend(
        [
            {
                'command': 'solid.remove',
                'params': {'bodies': ['SplitVolume'], 'name': 'RemoveSplitVolumeHelper'},
            },
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'UnifiedOpeningSk',
                    'start_offset': '0.0 mm',
                    'distance': '95.0 mm',
                    'operation': 'cut',
                    'targets': ['TopAlignLip'],
                    'name': 'TrimTopAlignLipFromOpening',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_top_L',
                    'tools': ['TopAlignLip'],
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'JoinTopAlignLip',
                },
            },
        ]
    )

    back_slope_dx = -12.0 - (well_min_x0 - kc0 - pm0)
    back_slope_dy = (
        back_peak_y0 - 0.40 + BACK_PCB_CLEARANCE + param_vals['back_margin'][0]
    ) - (
        c0_back_y0 + 5.10 + BACK_PCB_CLEARANCE + param_vals['back_margin'][0]
    )
    back_len = math.hypot(back_slope_dx, back_slope_dy)
    # Inward normal from angled back wall (pinky_x, back_pinky_y) -> (-12, back_bend_y)
    bnx, bny = back_slope_dy / back_len, -back_slope_dx / back_len
    if bny > 0:
        bnx, bny = -bnx, -bny

    # Evaluate parametric Y on the angled back wall at x = -55.0 mm
    back_t_expr = '(-55.0 mm - pinky_x) / (-12.0 mm - pinky_x)'
    back_y_at_m55 = f'back_pinky_y + ({back_t_expr}) * (back_bend_y - back_pinky_y)'

    # Each entry: (name, wall_pt_x, wall_pt_y, nx_in, ny_in, z_screw_expr)
    side_tab_specs = [
        (
            'PinkyFront',
            'pinky_x',
            '-38.0 mm',
            1.0,
            0.0,
            '28.0 mm + rim_front + side_lift + key_lift - top_rim_skirt - 5.5 mm',
        ),
        (
            'BackPinky',
            '-55.0 mm',
            back_y_at_m55,
            bnx,
            bny,
            '39.0 mm + rim_back + 0.35 * side_lift + key_lift - top_rim_skirt - 5.5 mm',
        ),
        (
            'ShelfFront',
            'shelf_x',
            '18.0 mm',
            -1.0,
            0.0,
            '52.8 mm + 0.5 * side_lift + key_lift - top_rim_skirt - 5.5 mm',
        ),
        (
            'ShelfBack',
            'shelf_x',
            '62.0 mm',
            -1.0,
            0.0,
            '64.5 mm + 0.5 * side_lift + key_lift - top_rim_skirt - 5.5 mm',
        ),
    ]

    tab_thick = 5.5
    tab_half_w = 5.5
    nut_r_expr = 'nut_width / 1.73205'
    nut_hf_expr = 'nut_width / 2'
    lip_off_expr = '(wall_thickness + cover_clearance)'

    for ti, (tname, wx_e, wy_e, nx_in, ny_in, z_scr_expr) in enumerate(side_tab_specs):
        # Tangent along wall (perpendicular to inward normal)
        tx, ty = -ny_in, nx_in
        # Base plane origin at inner face of `case_L` wall (`lip_off_expr` inward from outer wall)
        p_in_x = f'({wx_e}) + ({nx_in:.6f}) * {lip_off_expr}'
        p_in_y = f'({wy_e}) + ({ny_in:.6f}) * {lip_off_expr}'
        tab_plane = {
            'origin': [p_in_x, p_in_y, f'({z_scr_expr}) - 5.5 mm'],
            'x_dir': [round(nx_in, 6), round(ny_in, 6), 0.0],
            'y_dir': [round(tx, 6), round(ty, 6), 0.0],
        }
        tab_sk = f'SideTabSk_{tname}'
        tab_kw = {'body_name': 'SideTabsBody'} if ti == 0 else {'targets': ['SideTabsBody']}
        cmds.extend(
            [
                {'command': 'sketch.create', 'params': {'plane': tab_plane, 'name': tab_sk}},
                {
                    'command': 'sketch.line',
                    'params': {
                        'points': [
                            ['0.0 mm', f'-{tab_half_w:.2f} mm'],
                            [f'{tab_thick:.2f} mm', f'-{tab_half_w - 1.5:.2f} mm'],
                            [f'{tab_thick:.2f} mm', f'{tab_half_w - 1.5:.2f} mm'],
                            ['0.0 mm', f'{tab_half_w:.2f} mm'],
                        ],
                        'closed': True,
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': tab_sk,
                        'distance': '20.0 mm',
                        'operation': 'new' if ti == 0 else 'join',
                        'name': f'AddVerticalTab_{tname}',
                        **tab_kw,
                    },
                },
            ]
        )

    cmds.extend(
        [
            {
                'command': 'solid.loft',
                'params': {
                    'sections': rim_roof_secs,
                    'operation': 'intersect',
                    'targets': ['SideTabsBody'],
                    'name': 'CapVerticalTabsUnderRoof',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_top_L',
                    'tools': ['SideTabsBody'],
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'JoinVerticalTabsToCaseTop',
                },
            },
        ]
    )

    for tname, wx_e, wy_e, nx_in, ny_in, z_scr_expr in side_tab_specs:
        tx, ty = -ny_in, nx_in
        p_out_x = f'({wx_e}) - ({nx_in:.6f}) * 0.5 mm'
        p_out_y = f'({wy_e}) - ({ny_in:.6f}) * 0.5 mm'
        p_cs_x = f'({wx_e}) - ({nx_in:.6f}) * 0.05 mm'
        p_cs_y = f'({wy_e}) - ({ny_in:.6f}) * 0.05 mm'
        p_in_x = f'({wx_e}) + ({nx_in:.6f}) * ({lip_off_expr} - 0.3 mm)'
        p_in_y = f'({wy_e}) + ({ny_in:.6f}) * ({lip_off_expr} - 0.3 mm)'
        nut_plane = {
            'origin': [
                f'({wx_e}) + ({nx_in:.6f}) * ({lip_off_expr} + {tab_thick - 2.6:.2f} mm)',
                f'({wy_e}) + ({ny_in:.6f}) * ({lip_off_expr} + {tab_thick - 2.6:.2f} mm)',
                z_scr_expr,
            ],
            'x_dir': [round(tx, 6), round(ty, 6), 0.0],
            'y_dir': [0.0, 0.0, 1.0],
        }
        cmds.extend(
            [
                # Horizontal M3 clearance hole (`screw_hole`) + 90 deg countersink (`screw_head_diameter`) through `case_L` wall
                {
                    'command': 'solid.cylinder',
                    'params': {
                        'base': [p_out_x, p_out_y, z_scr_expr],
                        'axis': [round(nx_in, 6), round(ny_in, 6), 0.0],
                        'diameter': 'screw_hole',
                        'height': 'wall_thickness + 1.2 mm',
                        'operation': 'cut',
                        'targets': ['case_L'],
                        'name': f'SideM3Clearance_{tname}',
                    },
                },
                {
                    'command': 'solid.cone',
                    'params': {
                        'base': [p_cs_x, p_cs_y, z_scr_expr],
                        'axis': [round(nx_in, 6), round(ny_in, 6), 0.0],
                        'radius': 'screw_head_diameter / 2 + 0.05 mm',
                        'top_radius': 'screw_hole / 2',
                        'height': '(screw_head_diameter - screw_hole) / 2 + 0.05 mm',
                        'operation': 'cut',
                        'targets': ['case_L'],
                        'name': f'SideM3Countersink_{tname}',
                    },
                },
                # Horizontal M3 through-hole (`screw_hole`) + hexagonal M3 nut pocket (`nut_width`) on inner face of `case_top_L` tab
                {
                    'command': 'solid.cylinder',
                    'params': {
                        'base': [p_in_x, p_in_y, z_scr_expr],
                        'axis': [round(nx_in, 6), round(ny_in, 6), 0.0],
                        'diameter': 'screw_hole',
                        'height': f'{tab_thick + 0.6:.2f} mm',
                        'operation': 'cut',
                        'targets': ['case_top_L'],
                        'name': f'SideM3TabHole_{tname}',
                    },
                },
                {'command': 'sketch.create', 'params': {'plane': nut_plane, 'name': f'SideM3NutSk_{tname}'}},
                {
                    'command': 'sketch.line',
                    'params': {
                        'points': [
                            [nut_r_expr, '0 mm'],
                            [f'0.5 * ({nut_r_expr})', nut_hf_expr],
                            [f'-0.5 * ({nut_r_expr})', nut_hf_expr],
                            [f'-({nut_r_expr})', '0 mm'],
                            [f'-0.5 * ({nut_r_expr})', f'-({nut_hf_expr})'],
                            [f'0.5 * ({nut_r_expr})', f'-({nut_hf_expr})'],
                        ],
                        'closed': True,
                    },
                },
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': f'SideM3NutSk_{tname}',
                        'distance': '3.0 mm',
                        'operation': 'cut',
                        'targets': ['case_top_L'],
                        'name': f'SideM3NutPocket_{tname}',
                    },
                },
            ]
        )

    # Pre-merge pure-planar socket cutters into `UnifiedWellCutter` + `UnifiedThumbCutter` bridged in empty air
    # inside the 10.5..13.0 mm keycap envelope so `case_L` is boolean-cut only TWICE instead of 37 times sequentially.
    col_multi_cutters = []
    cross_lo_pts = []
    cross_hi_pts = []
    y_bridge = 38.0

    for ci, (cids, ox, oy, oz, _, u_col, v_col, _, _) in enumerate(col_frames):
        pts_top, pts_bot, world_mids = [], [], []
        for kid in cids:
            M = keys_by_id[kid]['matrix']
            kc = [M[0][3] - ox, M[1][3] - oy, (M[2][3] - floor_z) - oz]
            kz = [M[0][2], M[1][2], M[2][2]]
            pt_lo = vec_add(kc, vec_scale(kz, 10.5))
            pt_hi = vec_add(kc, vec_scale(kz, 13.0))
            pts_bot.append([f'{vec_dot(pt_lo, u_col):.4f} mm', f'{vec_dot(pt_lo, v_col):.4f} mm'])
            pts_top.append([f'{vec_dot(pt_hi, u_col):.4f} mm', f'{vec_dot(pt_hi, v_col):.4f} mm'])
            world_mids.append(
                [M[0][3] + 11.75 * kz[0], M[1][3] + 11.75 * kz[1], (M[2][3] - floor_z) + 11.75 * kz[2]]
            )

        xw, zw = world_mids[0][0], world_mids[0][2]
        for j in range(len(world_mids) - 1):
            y0, y1 = world_mids[j][1], world_mids[j + 1][1]
            if (y0 - y_bridge) * (y1 - y_bridge) <= 0 and abs(y1 - y0) > 1e-6:
                t = (y_bridge - y0) / (y1 - y0)
                xw = world_mids[j][0] + t * (world_mids[j + 1][0] - world_mids[j][0])
                zw = world_mids[j][2] + t * (world_mids[j + 1][2] - world_mids[j][2])
                break
        cross_lo_pts.append([f'{xw:.4f} mm', f'-({zw - 1.0:.4f} mm + key_lift)'])
        cross_hi_pts.append([f'{xw:.4f} mm', f'-({zw + 1.0:.4f} mm + key_lift)'])

        bname = f'ColMultiCutter_{ci}'
        sk = f'ColCutterBridgeSk_{ci}'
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
                        'offset': '-3.0 mm',
                        'name': sk,
                    },
                },
                {'command': 'sketch.line', 'params': {'points': pts_bot + list(reversed(pts_top)), 'closed': True}},
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': sk,
                        'distance': '6.0 mm',
                        'operation': 'new',
                        'body_name': bname,
                        'name': f'ExtrudeColCutterBridge_{ci}',
                    },
                },
                {
                    'command': 'solid.combine',
                    'params': {
                        'target': bname,
                        'tools': [f'SocketCutter_{kid}' for kid in cids],
                        'operation': 'join',
                        'keep_tools': False,
                        'name': f'MergeColCutters_{ci}',
                    },
                },
            ]
        )
        col_multi_cutters.append(bname)

    cmds.extend(
        [
            {
                'command': 'sketch.create',
                'params': {'plane': 'XZ', 'offset': f'{y_bridge - 1.5:.2f} mm', 'name': 'WellCutterCrossBridgeSk'},
            },
            {
                'command': 'sketch.line',
                'params': {'points': cross_lo_pts + list(reversed(cross_hi_pts)), 'closed': True},
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'WellCutterCrossBridgeSk',
                    'distance': '3.0 mm',
                    'operation': 'new',
                    'body_name': 'UnifiedWellCutter',
                    'name': 'ExtrudeWellCutterCrossBridge',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'UnifiedWellCutter',
                    'tools': col_multi_cutters,
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'MergeUnifiedWellCutter',
                },
            },
        ]
    )

    thumb_multi_cutters = []
    t_cross = []
    x_tbridge = 66.5
    for ri, (rids, ox, oy, oz, _, u_row, v_row, _, _) in enumerate(thumb_frames):
        pts_top, pts_bot, wmids = [], [], []
        for kid in rids:
            M = keys_by_id[kid]['matrix']
            kc = [M[0][3] - ox, M[1][3] - oy, (M[2][3] - floor_z) - oz]
            kz = [M[0][2], M[1][2], M[2][2]]
            pt_lo = vec_add(kc, vec_scale(kz, 10.5))
            pt_hi = vec_add(kc, vec_scale(kz, 13.0))
            pts_bot.append([f'{vec_dot(pt_lo, u_row):.4f} mm', f'{vec_dot(pt_lo, v_row):.4f} mm'])
            pts_top.append([f'{vec_dot(pt_hi, u_row):.4f} mm', f'{vec_dot(pt_hi, v_row):.4f} mm'])
            wmids.append(
                [M[0][3] + 11.75 * kz[0], M[1][3] + 11.75 * kz[1], (M[2][3] - floor_z) + 11.75 * kz[2]]
            )
        yw, zw = wmids[0][1], wmids[0][2]
        for j in range(len(wmids) - 1):
            x0, x1 = wmids[j][0], wmids[j + 1][0]
            if (x0 - x_tbridge) * (x1 - x_tbridge) <= 0 and abs(x1 - x0) > 1e-6:
                t = (x_tbridge - x0) / (x1 - x0)
                yw = wmids[j][1] + t * (wmids[j + 1][1] - wmids[j][1])
                zw = wmids[j][2] + t * (wmids[j + 1][2] - wmids[j][2])
                break
        t_cross.append((yw, zw))

        bname = f'ThumbMultiCutter_{ri}'
        sk = f'ThumbCutterBridgeSk_{ri}'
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
                        'offset': '-3.0 mm',
                        'name': sk,
                    },
                },
                {'command': 'sketch.line', 'params': {'points': pts_bot + list(reversed(pts_top)), 'closed': True}},
                {'command': 'sketch.finish', 'params': {}},
                {
                    'command': 'solid.extrude',
                    'params': {
                        'sketch': sk,
                        'distance': '6.0 mm',
                        'operation': 'new',
                        'body_name': bname,
                        'name': f'ExtrudeThumbCutterBridge_{ri}',
                    },
                },
                {
                    'command': 'solid.combine',
                    'params': {
                        'target': bname,
                        'tools': [f'SocketCutter_{kid}' for kid in rids],
                        'operation': 'join',
                        'keep_tools': False,
                        'name': f'MergeThumbCutters_{ri}',
                    },
                },
            ]
        )
        thumb_multi_cutters.append(bname)

    (ty0, tz0), (ty1, tz1) = t_cross
    cmds.extend(
        [
            {
                'command': 'sketch.create',
                'params': {'plane': 'YZ', 'offset': f'{x_tbridge - 1.5:.2f} mm', 'name': 'ThumbCutterCrossBridgeSk'},
            },
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        [f'{ty0:.4f} mm', f'{tz0 - 1.0:.4f} mm + key_lift'],
                        [f'{ty1:.4f} mm', f'{tz1 - 1.0:.4f} mm + key_lift'],
                        [f'{ty1:.4f} mm', f'{tz1 + 1.0:.4f} mm + key_lift'],
                        [f'{ty0:.4f} mm', f'{tz0 + 1.0:.4f} mm + key_lift'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'ThumbCutterCrossBridgeSk',
                    'distance': '3.0 mm',
                    'operation': 'new',
                    'body_name': 'UnifiedThumbCutter',
                    'name': 'ExtrudeThumbCutterCrossBridge',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'UnifiedThumbCutter',
                    'tools': thumb_multi_cutters,
                    'operation': 'join',
                    'keep_tools': False,
                    'name': 'MergeUnifiedThumbCutter',
                },
            },
            {
                'command': 'solid.combine',
                'params': {
                    'target': 'case_top_L',
                    'tools': ['UnifiedWellCutter', 'UnifiedThumbCutter'],
                    'operation': 'cut',
                    'keep_tools': False,
                    'name': 'CutAllSocketCopies',
                },
            },
        ]
    )

    # Round the two exposed creases at the matrix-to-thumb transition after the
    # socket cuts, so the blends use the finished bridge edges.
    for name, (x, y, z_above_lift), radius in (
        ('BlendMatrixThumbBridge', (38.944, -4.718, 40.5104), '0.65 mm'),
        ('BlendThumbBridgeFoot', (31.363, -8.716, 37.9464), '1.2 mm'),
    ):
        cmds.append(
            {
                'command': 'solid.fillet',
                'params': {
                    'body': 'case_top_L',
                    'edges': [[x, y, round(z_above_lift + kl0, 3)]],
                    'radius': radius,
                    'tangent_chain': False,
                    'name': name,
                },
            }
        )

    # Close the opening in the C1/C2 step at R0 with a web below the
    # angled socket pocket. The sketch plane follows the well's key lift.
    cmds.extend(
        [
            {
                'command': 'sketch.create',
                'params': {
                    'plane': {
                        'origin': ['-37.6 mm', '0 mm', 'key_lift'],
                        'x_dir': [0, 1, 0],
                        'y_dir': [0, 0, 1],
                    },
                    'name': 'C1C2R0WebSk',
                },
            },
            {
                'command': 'sketch.line',
                'params': {
                    'points': [
                        ['67.5 mm', '16 mm'],
                        ['74 mm', '20.5 mm'],
                        ['74 mm', '32.01 mm'],
                        ['67.5 mm', '27.07 mm'],
                    ],
                    'closed': True,
                },
            },
            {'command': 'sketch.finish', 'params': {}},
            {
                'command': 'solid.extrude',
                'params': {
                    'sketch': 'C1C2R0WebSk',
                    'distance': '1.7 mm',
                    'operation': 'join',
                    'targets': ['case_top_L'],
                    'name': 'CloseC1C2R0Gap',
                },
            },
            {'command': 'browser.visibility', 'params': {'items': ['C1C2R0WebSk'], 'visible': False}},
        ]
    )

    # 12. Organize Left Half components (and optional MDA keycaps) BEFORE mirroring Right Half so rolling the timeline
    # marker back before `SymmetryPlane` keeps all Left Half parts & keycaps cleanly isolated inside `Left Half`.
    want_l = 'L' in halves
    want_r = 'R' in halves
    left_bodies = ['case_L', 'case_top_L', 'palm_L', 'cover_case_L', 'cover_palm_L']
    if has_display:
        left_bodies.append('display_plate_L')
    right_bodies = [b[:-2] + '_R' for b in left_bodies]

    part_specs = {
        'case': ('ODY-CASE-BASE', 'Lower case base frame with ports, seam bolts, and cover recess', '#25272b'),
        'case_top': ('ODY-CASE-TOP', 'Detachable upper case shell with sculpted keywell and Amoeba sockets', '#31353d'),
        'palm': ('ODY-PALM', 'Detachable sculpted palm rest', '#383d47'),
        'cover_case': ('ODY-COV-CASE', 'Bottom case cover with controller PCB slide rails', '#4a515d'),
        'cover_palm': ('ODY-COV-PALM', 'Bottom palm-rest cover', '#565e6b'),
        'display_plate': ('ODY-OLED-PLATE', 'OLED 0.91-inch display window cover plate', '#181a1e'),
    }

    components_created = []
    keycaps_by_profile = {}
    if attach_keycaps:
        if not os.path.isdir(KEYCAPS_MDA_DIR):
            raise RuntimeError(f'keycap STEP directory not found: {KEYCAPS_MDA_DIR}')
        for k in datums['keys']:
            prof = resolve_keycap_profile(k)
            keycaps_by_profile.setdefault(prof, []).append(k)
        for _, step_fn, _ in keycaps_by_profile:
            step_path = os.path.join(KEYCAPS_MDA_DIR, step_fn)
            if not os.path.isfile(step_path):
                raise RuntimeError(f'missing MDA keycap STEP model: {step_path}')

    def emit_keycap_set(group_name, kc_group_name, mirrored_x=False, use_half_spacing=False):
        """Import each unique MDA STEP profile once into `kc_group_name` and place all 37 occurrences parametrically."""
        side_label = 'Right' if mirrored_x else 'Left'
        cmds.extend(
            [
                {
                    'command': 'component.create',
                    'params': {'name': kc_group_name, 'parent': group_name, 'grounded': True, 'activate': True},
                },
                {
                    'command': 'component.metadata.set',
                    'params': {
                        'component': kc_group_name,
                        'bom_type': 'phantom',
                        'description': f'{side_label} half MDA keycap set (37 keys)',
                    },
                },
            ]
        )
        occ_names = []
        occ_counts = {}
        for (comp_name, step_fn, desc), keys in keycaps_by_profile.items():
            stem = step_fn[:-5]
            part_comp = f'{comp_name}_R' if mirrored_x else comp_name
            cmds.extend(
                [
                    {
                        'command': 'file.insert_step',
                        'params': {
                            'path': os.path.join(KEYCAPS_MDA_DIR, step_fn),
                            'name': part_comp,
                            'flatten': True,
                            'link': False,
                        },
                    },
                    {
                        'command': 'component.metadata.set',
                        'params': {
                            'component': part_comp,
                            'part_number': f"KEYCAP-{comp_name.upper().replace('_', '-')}",
                            'description': desc,
                        },
                    },
                    {
                        'command': 'appearance.assign',
                        'params': {'bodies': [f'{stem}_shell'], 'color': '#d8dee9'},
                    },
                    {
                        'command': 'appearance.assign',
                        'params': {'bodies': [f'{stem}_core'], 'color': '#3b4252'},
                    },
                ]
            )
            for _ in range(len(keys) - 1):
                cmds.append({'command': 'occurrence.copy', 'params': {'component': part_comp}})
            occ_counts[part_comp] = len(keys)
            for idx, k in enumerate(keys, 1):
                occ = f'{part_comp}:{idx}'
                occ_names.append(occ)
                M = k['matrix']
                kx = [M[0][0], M[1][0], M[2][0]]
                ky = [M[0][1], M[1][1], M[2][1]]
                kz = [M[0][2], M[1][2], M[2][2]]
                if k.get('long_axis') == 'local y':
                    cx, cy, cz = [-ky[0], -ky[1], -ky[2]], kx, kz
                else:
                    cx, cy, cz = kx, ky, kz
                px = M[0][3] + KEYCAP_SKIRT_Z * kz[0]
                py = M[1][3] + KEYCAP_SKIRT_Z * kz[1]
                pz = (M[2][3] - floor_z) + KEYCAP_SKIRT_Z * kz[2]
                if mirrored_x:
                    # Reflect across SymmetryPlane combined with local X mid-plane reflection (proper det = +1 rotation)
                    cx = [cx[0], -cx[1], -cx[2]]
                    cy = [-cy[0], cy[1], cy[2]]
                    cz = [-cz[0], cz[1], cz[2]]
                    tx_expr = f'half_spacing - ({px:.4f} mm)' if use_half_spacing else f'{-px:.4f} mm'
                else:
                    tx_expr = f'{px:.4f} mm'
                mat12 = [
                    round(cx[0], 7),
                    round(cy[0], 7),
                    round(cz[0], 7),
                    tx_expr,
                    round(cx[1], 7),
                    round(cy[1], 7),
                    round(cz[1], 7),
                    f'{py:.4f} mm',
                    round(cx[2], 7),
                    round(cy[2], 7),
                    round(cz[2], 7),
                    f'{pz:.4f} mm + key_lift',
                ]
                cmds.append(
                    {
                        'command': 'occurrence.move',
                        'params': {'occurrence': occ, 'matrix': mat12, 'tolerance': 1e-4},
                    }
                )
        cmds.append({'command': 'component.activate', 'params': {'component': 'root'}})
        return occ_names, occ_counts

    def emit_half_group(side_code, group_name):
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

    def emit_half_part_components(side_code, group_name, group_bodies):
        side_word = 'Left' if side_code == 'L' else 'Right'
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
                        'command': 'timeline.rename',
                        'params': {'feature': 'BodyTransfer1', 'name': f'MoveToComp_{bname}'},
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

    left_kc_occs = []
    left_kc_counts = {}
    if want_l:
        emit_half_group('L', 'Left Half')
        if attach_keycaps:
            # Insert STEP keycaps BEFORE `MoveToComp_*` so rolling back to `MoveToComp_<last_left_body>` keeps Left keycaps active
            left_kc_occs, left_kc_counts = emit_keycap_set('Left Half', 'Keycaps_L', mirrored_x=False)
        emit_half_part_components('L', 'Left Half', left_bodies)

    # 13. Right half mirror + Right Half components (and/or remove Left half if only ["R"] requested)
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
        emit_half_group('R', 'Right Half')
        emit_half_part_components('R', 'Right Half', right_bodies)
        if attach_keycaps:
            if want_l:
                # Reuse the 5 unique MDA component definitions from `Keycaps_L` via `component.mirror` (zero duplicate STEP data)
                cmds.extend(
                    [
                        {
                            'command': 'component.create',
                            'params': {'name': 'Keycaps_R', 'parent': 'Right Half', 'grounded': True, 'activate': False},
                        },
                        {
                            'command': 'component.metadata.set',
                            'params': {
                                'component': 'Keycaps_R',
                                'bom_type': 'phantom',
                                'description': 'Right half MDA keycap set (37 keys)',
                            },
                        },
                        {
                            'command': 'component.mirror',
                            'params': {
                                'components': left_kc_occs,
                                'plane': 'SymmetryPlane',
                                'as': 'instance',
                                'symmetry': 'X',
                            },
                        },
                    ]
                )
                for comp_name, cnt in left_kc_counts.items():
                    for r_idx in range(cnt + 1, 2 * cnt + 1):
                        cmds.append(
                            {
                                'command': 'occurrence.reparent',
                                'params': {'occurrence': f'{comp_name}:{r_idx}', 'parent': 'Keycaps_R'},
                            }
                        )
            else:
                emit_keycap_set('Right Half', 'Keycaps_R', mirrored_x=True, use_half_spacing=False)

    active_bodies = []
    if want_l:
        active_bodies.extend(left_bodies)
    if want_r and not (rollback_before_mirror and want_l):
        active_bodies.extend(right_bodies)

    rolled_back = bool(rollback_before_mirror and want_l and want_r)

    # Hide loft helper sketches and construction planes so the saved design opens with clean shaded geometry
    loft_prefixes = (
        'TopSec',
        'InnerSec',
        'RimRoofSec',
        'SplitSec',
        'LipStepSec',
        'LipBotSec',
        'LugTopSec',
        'LugCboreSec',
        'LugBotSec',
        'LugFloorSec',
        'InsTopSec',
    )
    hidden_helpers = (
        [f'{pfx}_{sname}' for pfx in loft_prefixes for sname, _, _ in sections_spec]
        + ['SeamPlane']
        + (['SymmetryPlane'] if want_r else [])
    )
    cmds.append(
        {
            'command': 'browser.visibility',
            'params': {'visible': False, 'items': hidden_helpers},
        }
    )

    if rolled_back:
        cmds.append(
            {
                'command': 'timeline.roll_to',
                'params': {'feature': f'MoveToComp_{left_bodies[-1]}'},
            }
        )

    return cmds, {
        'datums': datums,
        'param_vals': param_vals,
        'bodies': active_bodies,
        'components': components_created,
        'rolled_back_before_mirror': rolled_back,
        'attach_keycaps': attach_keycaps,
    }


def next_timestamped_sc_path(out_dir, timestamp=None):
    """Return a unique `odyssey_case_YYYYMMDD_HHMMSS.sc` path in `out_dir` without overwriting existing files."""
    stamp = timestamp or datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    candidate = os.path.abspath(os.path.join(out_dir, f'odyssey_case_{stamp}.sc'))
    suffix = 1
    while os.path.exists(candidate):
        candidate = os.path.abspath(os.path.join(out_dir, f'odyssey_case_{stamp}_{suffix}.sc'))
        suffix += 1
    return candidate


def build_static_inspect_commands(halves=('L', 'R'), has_display=True, attach_keycaps=False):
    """Read-only B-rep, parameter, component, BOM, interference & hole queries executed on the live design."""
    left_parts = ['case_L', 'case_top_L', 'palm_L', 'cover_case_L', 'cover_palm_L'] + (
        ['display_plate_L'] if has_display else []
    )
    right_parts = ['case_R', 'case_top_R', 'palm_R', 'cover_case_R', 'cover_palm_R'] + (
        ['display_plate_R'] if has_display else []
    )
    interf_scope = list(left_parts if 'L' in halves else right_parts)
    if attach_keycaps:
        datums = load_layout_datums()
        seen_shells = []
        for k in datums['keys']:
            _, step_fn, _ = resolve_keycap_profile(k)
            sh = f'{step_fn[:-5]}_shell'
            if sh not in seen_shells:
                seen_shells.append(sh)
        interf_scope.extend(seen_shells)
    queries = [
        {'command': 'parameters.list', 'params': {}},
        {'command': 'inspect.measure', 'params': {}},
        {'command': 'component.list', 'params': {'compact': True, 'bodies': True}},
        {'command': 'assembly.bom', 'params': {}},
        {'command': 'inspect.interference', 'params': {'bodies': interf_scope}},
    ]
    if 'L' in halves:
        for bname in ('case_L', 'case_top_L', 'palm_L', 'cover_case_L', 'cover_palm_L'):
            queries.append({'command': 'inspect.holes', 'params': {'body': bname}})
    return queries


def export_design(
    out_dir,
    work_dir,
    settings=None,
    halves=('L', 'R'),
    rollback_before_mirror=None,
    attach_keycaps=None,
    cli=None,
):
    """Build timestamped `odyssey_case_YYYYMMDD_HHMMSS.sc` into `out_dir` and collect in-memory B-rep diagnostics."""
    cli = cli or find_solidcraft_cli()
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)

    cmds, info = build_solidcraft_commands(
        settings=settings,
        halves=halves,
        rollback_before_mirror=rollback_before_mirror,
        attach_keycaps=attach_keycaps,
    )
    has_display = info['param_vals']['display_window'][0] >= 0.5
    inspect_cmds = build_static_inspect_commands(
        halves=halves,
        has_display=has_display,
        attach_keycaps=info['attach_keycaps'],
    )

    sc_path = next_timestamped_sc_path(out_dir)
    script_path = os.path.abspath(os.path.join(work_dir, 'odyssey_case_script.json'))
    with open(script_path, 'w', encoding='utf-8') as f:
        json.dump({'commands': cmds}, f, indent=1)

    runner_path = os.path.abspath(os.path.join(work_dir, 'odyssey_build_and_inspect.json'))
    with open(runner_path, 'w', encoding='utf-8') as f:
        json.dump({'commands': cmds + inspect_cmds}, f)

    raw_results_path = os.path.abspath(os.path.join(work_dir, 'raw_results.json'))
    measure_path = os.path.abspath(os.path.join(work_dir, 'measure.json'))
    inspect_cache_path = os.path.abspath(os.path.join(work_dir, 'build_inspect.json'))

    t0 = time.time()
    proc = subprocess.run(
        [
            cli,
            'run',
            runner_path,
            '--validation',
            'off',
            '--results',
            '--save',
            sc_path,
            '--json-out',
            raw_results_path,
        ],
        capture_output=True,
        text=True,
    )
    elapsed = time.time() - t0
    if proc.returncode != 0:
        raise RuntimeError(f'solidcraft-cli failed (exit {proc.returncode}):\n{proc.stderr or proc.stdout}')

    for aux in (
        sc_path + '.bak',
        os.path.join(os.path.dirname(sc_path), f'.~{os.path.basename(sc_path)}.lock'),
        runner_path,
    ):
        if os.path.exists(aux):
            try:
                os.remove(aux)
            except OSError:
                pass

    with open(raw_results_path, encoding='utf-8') as f:
        raw_results = json.load(f)
    if isinstance(raw_results, dict) and 'results' in raw_results:
        raw_results = raw_results['results']
    try:
        os.remove(raw_results_path)
    except OSError:
        pass

    static_results = raw_results[len(cmds) :]
    measured = static_results[1] if len(static_results) > 1 else {'bodies': []}
    with open(measure_path, 'w', encoding='utf-8') as f:
        json.dump(measured, f, indent=1)

    st = os.stat(sc_path)
    with open(inspect_cache_path, 'w', encoding='utf-8') as f:
        json.dump(
            {
                'sc_path': os.path.abspath(sc_path),
                'sc_size': st.st_size,
                'sc_mtime_ns': st.st_mtime_ns,
                'halves': list(halves),
                'keycaps': bool(info['attach_keycaps']),
                'command_count': len(cmds),
                'static_results': static_results,
            },
            f,
        )

    last_build_file = os.path.abspath(os.path.join(work_dir, 'last_build.txt'))
    with open(last_build_file, 'w', encoding='utf-8') as f:
        f.write(sc_path + '\n')

    bodies_by_name = {b['name']: b for b in measured.get('bodies', [])}
    if 'case_L' in bodies_by_name and 'palm_L' in bodies_by_name:
        if bodies_by_name['case_L']['bbox']['min'][1] < bodies_by_name['palm_L']['bbox']['min'][1]:
            raise RuntimeError('SplitBody swapped case_L and palm_L orientations; check SeamPlane normal')
    if 'case_L' in bodies_by_name and 'case_top_L' in bodies_by_name:
        if bodies_by_name['case_top_L']['bbox']['max'][2] < bodies_by_name['case_L']['bbox']['max'][2]:
            raise RuntimeError('SplitBody swapped case_L and case_top_L orientations; check SplitCaseTopAndBase normal')

    return {
        'sc_path': sc_path,
        'script_path': script_path,
        'measure_path': measure_path,
        'inspect_cache_path': inspect_cache_path,
        'measured': measured,
        'components': info['components'],
        'attach_keycaps': info['attach_keycaps'],
        'elapsed_s': elapsed,
    }


def main(argv=None):
    raw_args = list(argv if argv is not None else sys.argv[1:])
    rollback_override = None
    keycaps_override = None
    args = []
    for a in raw_args:
        if a == '--rollback-mirror':
            rollback_override = True
        elif a == '--no-rollback-mirror':
            rollback_override = False
        elif a == '--keycaps':
            keycaps_override = True
        elif a == '--no-keycaps':
            keycaps_override = False
        else:
            args.append(a)
    if not args:
        sys.exit(__doc__)
    out_dir = os.path.abspath(args[0])
    settings = {}
    if len(args) > 1 and os.path.isfile(args[1]):
        with open(args[1], encoding='utf-8') as f:
            settings = json.load(f)
    halves = settings.get('_HALVES', ['L', 'R'])
    work_dir = settings.get('_WORKDIR', os.path.join(REPO, 'out', 'case'))
    result = export_design(
        out_dir=out_dir,
        work_dir=work_dir,
        settings=settings,
        halves=halves,
        rollback_before_mirror=rollback_override,
        attach_keycaps=keycaps_override,
    )
    kc_note = ' + keycaps' if result.get('attach_keycaps') else ''
    print(
        '[case] built %s (%d components%s, %.1fs)'
        % (
            os.path.relpath(result['sc_path'], REPO),
            len(result['components']),
            kc_note,
            result['elapsed_s'],
        ),
        flush=True,
    )


if __name__ == '__main__':
    main()
