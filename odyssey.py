"""Odyssey build command.

    python -m odyssey build STAGE... [options]

Stages:
  case      the parametric SolidCraft design (odyssey_case.sc) and print meshes (needs SolidCraft CLI)
  pcb       the circuit boards: files to order, and 3D models (about 2 h; --no-route: a few minutes)
  firmware  the firmware files to copy onto the keyboard (needs Docker or Podman)
  renders   pictures of the keyboard, from the case files in the output folder
  all       all of these

Finished files go to a folder per stage in bin/ (or --out DIR). Logs and half-finished files go to out/.

`check case` tests the last SolidCraft case design that was built, and exits with 1 if a test fails. `build case` runs it too.
"""
import argparse
import glob
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import tomllib
import zipfile

REPO = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(REPO, 'out')  # logs and intermediate files
STAGES = ['case', 'pcb', 'firmware', 'renders']
FORMATS = ('sc', '3mf', 'stl', 'obj')
HALVES = ('L', 'R')  # the right half is the left one mirrored in x

# [case] in odyssey.toml: its name -> the generator's setting, setting('NAME', default) in
# case/generator/stages
CASE = {
    'key_clearance': 'CLR',
    'keycap_height': 'CAPZ',
    'rim_side': 'RIM_S',
    'rim_front': 'RIM_F',
    'rim_back': 'RIM_B',
    'rim_thumb': 'RIM_T',
    'side_lift': 'RIM_LIFT',
    'back_margin': 'BACKM',
    'pinky_margin': 'WALL',
    'thumb_margin': 'THOFF',
    'corner_radius': 'CORNER',
    'palm_corner_radius': 'RFL',
    'top_edge_round': 'RB',
    'opening_edge_round': 'RL',
    'palm_length': 'PALM',
    'palm_apex_height': 'PALM_ZA',
    'palm_apex_offset': 'PALM_DX',
    'palm_inner_slope': 'PALM_IN',
    'palm_front_height': 'PALM_ZFT',
    'palm_front_pinky_height': 'PALM_ZLOW',
    'split_offset': 'SPL_OFF',
    'split_chamfer': 'SPL_CH',
    'nut_width': 'SPL_AF',
    'top_skin': 'SKIN',
    'skin_min': 'SKIN_MIN',
    'board_clearance': 'SKIN_CLR',
    'wall_thickness': 'WALLT',
    'cover_thickness': 'COV_T',
    'cover_clearance': 'COV_CLR',
    'cover_ledge': 'BLEDGE',
    'insert_diameter': 'INS_OD',
    'insert_length': 'INS_L',
    'ear_diameter': 'EAR_D',
    'screw_hole': 'CS_HOLE',
    'screw_head_diameter': 'CS_D',
    'usb_port_height': 'USB_Z',
    'usb_port_offset': 'USB_PORTDX',
    'switch_offset': 'SW_GAP',
    'switch_clearance': 'SW_CL',
    'battery_slot': 'RAIL_BATT',
    'rail_clearance': 'RAIL_TOPCLR',
    'reserve_header_space': 'J2_ON',
    'usb_cable_bend_radius': 'USB_BEND_R',
    'display_window': 'OLED',
    'display_wall_margin': 'OLED_WM',
    'surface_resolution': 'RES',
    'skin_map': 'SKINMAP',
    'flex_renders': 'FLEXRENDER',
}
# The least and the greatest value of each number in [case]. A limit that depends on other settings is in
# check_settings instead, with its reason. Within these, the generator may still find that the parts don't fit together.
RANGES = {
    'key_clearance': (0.5, 1.1),  # some [layout]s allow less: see check_openings
    'keycap_height': (10, 18),
    'rim_side': (0, 8),
    'rim_front': (0, 3.5),
    'rim_back': (0, 8),
    'rim_thumb': (0, 8),
    'side_lift': (0, 6),
    'back_margin': (7, 30),
    'pinky_margin': (3, 30),
    'thumb_margin': (8, 13),  # less is too short for corner_radius 38; more makes a second hump on the palm
    'corner_radius': (1, 38),
    'palm_corner_radius': (1, 40),
    'top_edge_round': (0, 6),
    'opening_edge_round': (0.5, 2.5),
    'palm_length': (70, 100),
    'palm_apex_height': (0, 3.9),  # above the thumbs' edge; their keycaps begin 3.9 to 4 mm above it
    'palm_apex_offset': (-25, 10),  # less makes a trough beside the ridge; more has little effect
    'palm_inner_slope': (3, 12),  # more makes a gutter: the palm must still meet the edge at the thumbs
    'palm_front_height': (20, 40),  # less leaves no room over the inner front cover insert; more is above the apex
    'palm_front_pinky_height': (12, 40),  # less leaves no room over the pinky-side front cover insert
    'split_offset': (0, 20),  # more: no room for the palm rest's cover screws at palm_length 70, palm_corner_radius 40
    'split_chamfer': (0, 2),
    'nut_width': (5.5, 5.95),  # an M3 nut is 5.5 across flats, and turns in a pocket wider than 5.95
    'top_skin': (2, 3.5),
    'skin_min': (0.8, 1.3),  # more: the default keys' boards are closer than that to the top; lowered to top_skin when more
    'board_clearance': (0, 1),
    'wall_thickness': (2, 3),
    'cover_thickness': (2.2, 4.75),  # less: the countersink goes through; more: the M3x8 screws grip less than 3 mm
    'cover_clearance': (0.05, 1),
    'cover_ledge': (1.5, 4),
    'insert_diameter': (3.15, 6),  # M3 inserts; the hole is 0.15 smaller and at least 3
    'insert_length': (3, 8),  # it must hold 3 mm of the screw
    'ear_diameter': (9.05, 11),  # less: the post around the widest insert breaks; more: the seam cuts the posts beside it
    'screw_hole': (3.05, 3.6),  # M3 clearance
    'screw_head_diameter': (6.82, 7.0),  # an ISO 10642 M3 head is at most 6.72 wide; more sinks through the thinnest cover
    'usb_port_height': (9, 24),  # raised to just above the ledge when lower: see usb_port_least; more: the switch beside
    # the port runs into the top with some [layout]s
    'usb_port_offset': (16, 30),  # where the back wall curves into the corner, the port moves on (stage 12); more: the
    # port's cable boot leaves the board's path, and the board slides back into the parts behind it
    'switch_offset': (0.8, 30),  # less: the switch's recess cuts into the port's plate
    'switch_clearance': (0, 1.65),  # more: the slot is as high as the switch, and does not hold it
    'battery_slot': (5, 8),
    'rail_clearance': (0.1, 1),  # less: the board does not slide in; more: the rails run into the walls
    'usb_cable_bend_radius': (5, 15),
    'display_wall_margin': (6, 14),  # less: the window reaches the rounded top edge; more: the slope beside c6 (some
    # [layout]s)
    'surface_resolution': (0.1, 0.5),
}
SWITCHES = {'J2_ON', 'OLED', 'SKINMAP', 'FLEXRENDER'}  # true / false; all others are numbers
TEXT_SWITCHES = {'SKINMAP', 'FLEXRENDER'}  # the generator wants these as text, '1' or '0'
# [layout]: its name -> the environment variable of case/source/layout/shape.py, and its default
THUMB_KEY_SIZES = (1, 1.25, 1.5)
LAYOUT = {
    # name: variable of the layout scripts, default, range
    'curl_c0_c1': ('CURL_C0C1', 10.0, (5, 20)),
    'curl_c2_c3': ('CURL_C2C3', 0.0, (0, 10)),
    'curl_c4': ('CURL_C4', 5.0, (0, 5)),
    'curl_c5': ('CURL_C5', 10.0, (0, 14)),
    'roll_c4': ('ROLL_C4', 5.0, (4, 8)),  # less, with curl_c4 5, curl_c2_c3 0 and skin_min 1.3: c3's keycaps hold the step
    # to c3 back, closer than skin_min over c4r0's board
    'roll_c5': ('ROLL_C5', 10.0, (4, 10.5)),  # more, with roll_c4 8, curl_c5 14 and curl_c2_c3 10: c5's or c6's rows touch
    'c6_counter_roll': ('C6_COUNTER', 10.0, (8.5, 20)),  # less: c5 and c6 may differ by less than a step (1 mm)
    'pinky_stagger': ('PINKY_STAGGER', 0.0, (-2, 6)),
    # at most level with c2r0, which depends on the curls and the stagger: shape.py refuses more
    'pinky_number_row_back': ('PINKY_NUMBER_ROW_BACK', 0.0, (0, 21.88)),
    'thumb_key_size': ('THUMB_SIZE', 1.25, (1, 1.5)),
    'thumb_spacing': ('THUMB_SPACING', 1.0, (1, 4)),
    'thumb_curve': ('THUMB_CURVE', 5.0, (0, 8)),
    'upper_thumb_tilt': ('UPPER_THUMB_TILT', 4.0, (0, 15)),
    'upper_thumb_height': ('UPPER_THUMB_HEIGHT', 3.0, (0, 4)),
    'thumb_distance': ('THUMB_DISTANCE', 0.0, (0, 10)),
}
KNOWN_SETTINGS = {
    'output': {'format', 'halves'},
    'case': set(CASE) | {'advanced'},
    'layout': set(LAYOUT),
}

# file that the generator writes to out/case/: its name in bin/case/, without the extension
CASE_PARTS = {
    'left_case.stl': 'case_L',
    'left_palm.stl': 'palm_L',
    'left_cover_case.stl': 'cover_case_L',
    'left_cover_palm.stl': 'cover_palm_L',
}
MODELS = ('odyssey_assembled_L.glb', 'odyssey_exploded_L.glb')
CASE_MOCKS = {'left_ctrl.stl': 'controller_L.stl', 'left_display.stl': 'display_L.stl'}  # in mocks/

BUILD_SETTINGS = {'STEPDUMP', 'FLEXDUMP', 'PORTSDUMP'}  # the generator's settings that the build itself sets
LAYOUT_USED = os.path.join(REPO, 'case', 'generator', 'data', 'layout.json')  # the [layout] of the files beside it

PY_MODULES = [
    'numpy',
    'scipy',
    'shapely',
    'trimesh',
    'manifold3d',
    'build123d',
    'matplotlib',
    'networkx',
    'rtree',
]
PYTHON_ENV = {'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1'}


class BuildError(Exception):
    pass


def say(msg):
    print(msg, flush=True)


def say_written(path):
    say('  -> %s' % os.path.relpath(path))


# ---------------------------------------------------------------- settings
def is_number(value, least=-1e9, greatest=1e9):
    """Is it a number in this range? nan never is."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and least <= value <= greatest


def number_in_range(name, value, limits):
    if not is_number(value, *limits):
        shown = str(value) if not isinstance(value, int) or is_number(value) else 'a huge number'
        raise BuildError('%s is %s, but must be a number from %g to %g' % (name, shown, *limits))
    return float(value)


def load_config(path):
    """Read and check the settings file."""
    try:
        with open(path, encoding='utf-8-sig') as f:  # -sig: Windows editors may put a mark at the start
            cfg = tomllib.loads(f.read())
    except OSError as e:
        raise BuildError('cannot read the config file %s: %s' % (path, e.strerror))
    except ValueError as e:  # not TOML, or not UTF-8
        raise BuildError('%s: %s' % (path, e))
    for section, values in cfg.items():
        if section not in KNOWN_SETTINGS:
            known = ', '.join(KNOWN_SETTINGS)
            raise BuildError('%s: unknown section [%s] (known: %s)' % (path, section, known))
        if not isinstance(values, dict):
            raise BuildError('%s: [%s] must be a section, not a value' % (path, section))
        for name in values:
            if name not in KNOWN_SETTINGS[section]:
                raise BuildError(
                    '%s: unknown setting %s.%s (see odyssey.toml for the list)' % (path, section, name)
                )
    if not isinstance(cfg.get('case', {}).get('advanced', {}), dict):
        raise BuildError('%s: [case.advanced] must be a section, not a value' % path)
    if output_format(cfg) not in FORMATS:
        raise BuildError('%s: output.format must be one of %s' % (path, ', '.join(FORMATS)))
    halves = output_halves(cfg)
    if not isinstance(halves, list) or not halves or any(half not in HALVES for half in halves):
        raise BuildError('%s: output.halves must be a non-empty list of "L" and "R"' % path)
    return cfg


def output_format(cfg):
    return cfg.get('output', {}).get('format', '3mf')


def output_halves(cfg):
    return cfg.get('output', {}).get('halves', list(HALVES))


def stage_sources():
    """The text of all the stages of the generator."""
    source = ''
    for path in sorted(glob.glob(os.path.join(REPO, 'case', 'generator', 'stages', '*.py'))):
        with open(path, encoding='utf-8') as f:
            source += f.read()
    return source


def advanced_settings(section):
    """Check [case.advanced]: each name must be one that a stage of the generator reads."""
    source = stage_sources()
    numbers = set(re.findall(r"\bsetting\(\s*'(\w+)'", source))
    texts = set(re.findall(r"\bSETTINGS\.get\(\s*'(\w+)'", source))
    public = {setting: name for name, setting in CASE.items()}
    for name, value in section.items():
        if name in CASE or name in public:
            raise BuildError('case.advanced.%s: set %s in [case] instead' % (name, public.get(name, name)))
        elif name in BUILD_SETTINGS:
            raise BuildError('case.advanced.%s: the build sets this itself' % name)
        elif name in numbers:
            if not is_number(value):
                raise BuildError('case.advanced.%s must be a number' % name)
        elif name in texts:
            if not isinstance(value, str):
                raise BuildError('case.advanced.%s must be text' % name)
        else:
            raise BuildError('case.advanced.%s: no file in case/generator/stages/ has this setting' % name)
    return dict(section)


def generator_defaults():
    """The default of each number setting('NAME', default) of the generator."""
    found = re.findall(r"\bsetting\(\s*'(\w+)',\s*(-?[\d.]+)\s*\)", stage_sources())
    return {name: float(value) for name, value in found}


# Bought parts (see the bill of materials in the README)
SCREW_L = 8.0  # cover screw: M3 x 8 ISO 10642, length from the top of its head
SCREW_L_TOL = 0.29  # its length tolerance, either way
SCREW_HEAD_D = 6.72  # its head's largest width
MIN_THREAD = 3.0  # thread that a screw must grip in an insert
KEYFRAMES = os.path.join(REPO, 'case', 'generator', 'data', 'keyframes.json')  # where the layout put the keys
THUMB_KEYS = ('T3', 'T2', 'N', 'U2', 'U3')
FIN_MIN = 0.4  # thinnest case between the opening of a thumb key and that of another key


def _mat4_mul_pt(M, pt):
    return [
        M[0][0] * pt[0] + M[0][1] * pt[1] + M[0][2] * pt[2] + M[0][3],
        M[1][0] * pt[0] + M[1][1] * pt[1] + M[1][2] * pt[2] + M[1][3],
        M[2][0] * pt[0] + M[2][1] * pt[1] + M[2][2] * pt[2] + M[2][3],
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


def _read_board_box_pts(path):
    with zipfile.ZipFile(path) as zf:
        raw = zf.read('board.npy')
    hlen = struct.unpack('<H', raw[8:10])[0]
    body = raw[10 + hlen :]
    vals = struct.unpack(f'<{len(body) // 8}d', body)
    return [(vals[i], vals[i + 1]) for i in range(0, 8, 2)]


def openings_gap(keys, clearance, cap_top):
    """The least plan distance between the opening of a thumb key and that of a key-well key, and the two keys."""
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


def check_openings(v):
    """Refuse a key_clearance that leaves too little case between the thumb keys and the key well (rule R19)."""
    with open(KEYFRAMES, encoding='utf-8') as f:
        keys = [
            {
                'id': key['id'],
                'M': key['matrix'],
                'u': float(key.get('size', '1u').rstrip('u')),
            }
            for key in json.load(f)['keys']
        ]
    gap, thumb, other = openings_gap(keys, v['CLR'], v['CAPZ'])
    if gap < FIN_MIN - 1e-9:
        least, most = 0.0, v['CLR']
        for _ in range(20):
            middle = (least + most) / 2
            if openings_gap(keys, middle, v['CAPZ'])[0] >= FIN_MIN:
                least = middle
            else:
                most = middle
        raise BuildError(
            'case.key_clearance is %g (with keycap_height %g), but must be at most %.2f with this [layout]: the'
            ' openings of %s and %s would be less than %g mm apart'
            % (v['CLR'], v['CAPZ'], math.floor(least * 100) / 100, thumb, other, FIN_MIN)
        )


HOLDERS_META = os.path.join(REPO, 'case', 'generator', 'data', 'holders_L.meta.json')  # how far the keys went up
BOARD_BOX = os.path.join(REPO, 'case', 'generator', 'data', 'board_box.npz')  # the controller's box, seen from above
# The thumb board's J2 header with its plug, below the board, in U2's axes: middle (x toward U3), size, height
HEADER_AT, HEADER_SIZE, HEADER_HEIGHT = (24.7, 21.0), (12.7, 5.1), 12.0
BOARD_MID_Z, BOARD_T = -5.3, 0.6  # the middle of the flex boards in a key's axes, and their thickness
# The controller's parts on the J2 side, across its board (w, from its middle toward the thumbs): from w0 to w1 they
# reach this high above the board (the nice!nano in its socket). Its USB receptacle, higher, is at the back end, where
# J2 does not come. Its board lies UNDER_CONTROLLER above the battery slot: 1 mm of room and 1.75 mm for the pins.
CONTROLLER_PARTS = ((-22.5, 16.5, 10.75), (16.5, 22.5, 10.0))
UNDER_CONTROLLER = 2.75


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


def header_room_gap(v):
    """How far the room for the thumb board's J2 header is above the controller's parts, where it is over the
    controller board (None: it is beside it), in mm; below 0 they overlap.
    """
    with open(KEYFRAMES, encoding='utf-8') as f:
        frames = {key['id']: key['matrix'] for key in json.load(f)['keys']}
    with open(HOLDERS_META, encoding='utf-8') as f:
        meta = json.load(f)
    u2 = [list(row) for row in frames['U2']]
    # lift follows cover_thickness dynamically in SolidCraft
    base_lift = meta['lift'] + max(0.0, v['COV_T'] - meta.get('cover_thickness', 3.0))
    u2[2][3] += base_lift - meta['floorZ']
    u3_pos = [frames['U3'][0][3] - frames['U2'][0][3], frames['U3'][1][3] - frames['U2'][1][3], frames['U3'][2][3] - frames['U2'][2][3]]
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


def check_header_room(v, shown):
    """Refuse a reserve_header_space whose room for the thumb J2 header runs into the controller's parts."""
    gap = header_room_gap(v)
    if gap is not None and gap < 0:
        slot = math.floor((v['RAIL_BATT'] + gap) * 100) / 100
        smaller = ' a case.battery_slot of at most %g,' % slot if slot >= RANGES['battery_slot'][0] else ''
        raise BuildError(
            '%s is true, but the room for the thumb board\'s J2 header is %.2f mm too low over the controller with'
            ' this [layout] and %s %g: set%s a larger layout.upper_thumb_height or thumb_distance, another'
            ' upper_thumb_tilt, or reserve_header_space = false'
            % (shown('J2_ON'), -gap, shown('RAIL_BATT'), v['RAIL_BATT'], smaller)
        )


U2_FROM_B = 6.3  # U2's corner is at most this far from B's plate edge for the slope, as in stage 03
SLOPE_EDGE_RISE = 0.0885  # the edge beside U2 is this much above U2's plate corner, as in stage 07
LANDING_OUT = 0.3  # the slope meets B this far out from its opening, as in stage 07
SLOPE_LEAST_RISE = 0.1  # more than 0 by more than slope_rise misses stage 07's own measure by


def slope_rise(v):
    """How much higher the edge beside U2 is than B's plate where the slope meets it, in mm (stage 07's slope)."""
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
    opening = _convex_hull_2d([_mat4_mul_pt(b, (cx, cy, z))[:2] for z in (0.0, v['CAPZ']) for cx in (-x, x) for cy in (-y, y)])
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


def check_slope(v):
    """Refuse upper thumb keys so low beside B that the slope between them would fall (stage 07 stops there too)."""
    rise = slope_rise(v)
    if rise < SLOPE_LEAST_RISE:
        raise BuildError(
            'the upper thumb keys are too low beside the key well (the case between them and B would come down onto'
            ' B\'s board): raise layout.upper_thumb_height by at least %.2f, or set a larger upper_thumb_tilt or a'
            ' smaller roll_c5' % (math.ceil((SLOPE_LEAST_RISE - rise) * 100) / 100)
        )


def screw_clear_depth(v):
    """The least insert hole depth at which the longest M3x8 cover screw does not reach the end of the hole."""
    return (v['CS_D'] - SCREW_HEAD_D) / 2 + SCREW_L + SCREW_L_TOL + 0.2 - v['COV_T']


def usb_port_least(v):
    """The lowest USB port centre whose 3.5 mm high port, less 0.2, clears the ledge of the bottom cover."""
    return v['COV_T'] + v['LEDGE_H'] + max(v['BWALL'] + v['BLEDGE'] - v['WALLT'], 0.0) + 3.5 - 0.2


def check_settings(settings, advanced):
    """Refuse settings that can't work, or don't fit each other, before anything is built.

    settings: {generator setting: value} of [case] and [case.advanced]; advanced: the names set in [case.advanced].
    """
    v = {**generator_defaults(), 'SPL_AF': 5.5 + 0.2, **settings}
    v.setdefault('INSERT_HOLE', v['INS_OD'] - 0.15)
    v.setdefault('INS_DEEP', v['INS_L'] + 1.0)
    public = {setting: name for name, setting in CASE.items()}

    def shown(setting):
        """How the user writes a setting."""
        if setting in advanced or setting not in public:
            name = 'case.advanced.' + setting
        else:
            name = 'case.' + public[setting]
        return name

    sink = (v['CS_D'] - v['CS_HOLE']) / 2  # depth of the countersink
    head_below = (v['CS_D'] - SCREW_HEAD_D) / 2  # how far a screw head sits below the cover's outer face
    under_caps = 'keycap_height - 0.05, or the lip stands above the keycaps'
    # what (shown), its value, its least value, its greatest value (None: any), and the reason
    for what, value, least, most, why in (
        (shown('COV_CLR'), v['COV_CLR'], 0.05, None, 'or the cover does not go into its recess'),
        (
            shown('BLEDGE'),
            v['BLEDGE'],
            v['COV_CLR'] + 0.5,
            None,
            'cover_clearance + 0.5, or the cover falls through',
        ),
        (shown('CS_HOLE'), v['CS_HOLE'], 3.05, None, 'or no M3 screw goes through'),
        (
            shown('CS_D'),
            v['CS_D'],
            SCREW_HEAD_D + 0.1,
            None,
            'or the ISO 10642 head, %g wide, stands out of the cover' % SCREW_HEAD_D,
        ),
        (shown('INS_OD'), v['INS_OD'], 3.0, None, 'M3 inserts are wider than that'),
        (shown('INS_L'), v['INS_L'], MIN_THREAD, None, 'or the insert holds less than 3 mm of the screw'),
        (
            shown('INSERT_HOLE'),
            v['INSERT_HOLE'],
            3.0,
            v['INS_OD'] - 0.05,
            'or the insert (insert_diameter %g) does not hold in it' % v['INS_OD'],
        ),
        (shown('INS_DEEP'), v['INS_DEEP'], v['INS_L'], None, 'insert_length, or the insert stands out'),
        (
            shown('EAR_D'),
            v['EAR_D'],
            v['INSERT_HOLE'] + 3.2,
            None,
            'the insert hole (%g) + 3.2, or the post around the insert breaks' % v['INSERT_HOLE'],
        ),
        (shown('EAR_D'), v['EAR_D'], None, 11.0, 'or the seam cuts the posts beside it more than it may'),
        (
            shown('COV_T'),
            v['COV_T'],
            sink + 0.2,
            None,
            'or the screw heads (screw_head_diameter, screw_hole) go through it',
        ),
        (
            shown('COV_T'),
            v['COV_T'],
            None,
            head_below + SCREW_L - SCREW_L_TOL - MIN_THREAD,
            'or the M3x8 screws grip less than 3 mm of thread (with screw_head_diameter %g)' % v['CS_D'],
        ),
        (
            shown('INS_DEEP'),
            v['INS_DEEP'],
            screw_clear_depth(v),
            None,
            'with cover_thickness %g, or the M3x8 screws bottom in the insert holes' % v['COV_T'],
        ),
        (shown('SPL_AF'), v['SPL_AF'], 5.5, 5.95, 'or an M3 nut does not go in, or turns in it'),
        (shown('SPL_NT'), v['SPL_NT'], 2.4, None, 'or the M3 nut, 2.4 high, stands out of its pocket'),
        (shown('RAIL_TOPCLR'), v['RAIL_TOPCLR'], 0.1, None, 'or the controller board does not slide in'),
        (shown('RAIL_TOPCLR'), v['RAIL_TOPCLR'], None, 1.0, 'or the rails run into the walls'),
        (
            shown('SW_CL'),
            v['SW_CL'],
            0.0,
            1.65,
            'or the slot is as high as the switch, and does not hold it',
        ),
        (
            shown('RIM_S') + ' + ' + shown('RIM_LIFT'),
            v['RIM_S'] + v['RIM_LIFT'],
            None,
            v['CAPZ'] - 0.05,
            'keycap_height - 0.05, or the side lips stand above the keycaps',
        ),
        (shown('RIM_F'), v['RIM_F'], None, v['CAPZ'] - 0.05, under_caps),
        (shown('RIM_B'), v['RIM_B'], None, v['CAPZ'] - 0.05, under_caps),
        (shown('RIM_T'), v['RIM_T'], None, v['CAPZ'] - 0.05, under_caps),
    ):
        if least is not None and value < least - 1e-9:
            raise BuildError('%s is %g, but must be at least %g: %s' % (what, value, least, why))
        elif most is not None and value > most + 1e-9:
            raise BuildError('%s is %g, but must be at most %g: %s' % (what, value, most, why))
    check_openings(v)
    check_slope(v)
    if v['J2_ON']:
        check_header_room(v, shown)


def case_settings(cfg):
    """The [case] section as {generator setting: value}. The generator has defaults for the rest."""
    section = dict(cfg.get('case', {}))
    advanced = section.pop('advanced', {})
    settings = advanced_settings(advanced)
    for name, value in section.items():
        setting = CASE[name]
        if setting in SWITCHES:
            if not isinstance(value, bool):
                raise BuildError('case.%s must be true or false' % name)
            if setting in TEXT_SWITCHES:
                settings[setting] = '1' if value else '0'
            else:
                settings[setting] = float(value)
        else:
            settings[setting] = number_in_range('case.' + name, value, RANGES[name])
    v = {**generator_defaults(), **settings}
    deep = math.ceil(screw_clear_depth(v) * 100 - 1e-6) / 100
    if 'INS_DEEP' not in settings and deep > v['INS_L'] + 1.0:  # the screws would reach the end of the usual hole
        settings['INS_DEEP'] = deep
    least = math.ceil(usb_port_least(v) * 100 - 1e-6) / 100
    if v['USB_Z'] < least - 1e-9:  # the port would hit the ledge of the bottom cover: raise it to just above it
        say('case.usb_port_height %g is below the ledge of the bottom cover: raised to %g' % (v['USB_Z'], least))
        settings['USB_Z'] = least
    if v['SKIN_MIN'] > v['SKIN'] + 1e-9:  # the top can't thin to more than its full thickness
        say('case.skin_min %g is more than top_skin %g: lowered to %g' % (v['SKIN_MIN'], v['SKIN'], v['SKIN']))
        settings['SKIN_MIN'] = v['SKIN']
    check_settings(settings, advanced)
    if not settings.get('OLED', 1.0):  # without a window its margin means nothing
        settings.pop('OLED_WM', None)
    return settings


def layout_env(cfg):
    """From the [layout] section: the environment variables for the layout scripts."""
    section = cfg.get('layout', {})
    env = {}
    for name, (variable, default, limits) in LAYOUT.items():
        value = number_in_range('layout.' + name, section.get(name, default), limits)
        env[variable] = repr(value)
    cover = cfg.get('case', {}).get('cover_thickness', 3.0)  # the keys rise with the cover
    env['COVER_T'] = repr(number_in_range('case.cover_thickness', cover, RANGES['cover_thickness']))
    size = float(env['THUMB_SIZE'])
    if size not in THUMB_KEY_SIZES:
        raise BuildError('layout.thumb_key_size is %g, but must be 1, 1.25 or 1.5' % size)
    return env


def layout_used():
    """The settings that the files the build reads were made with: layout_env when they were made. A setting that is
    not in the file came later, and the files have its default.
    """
    with open(LAYOUT_USED) as f:
        used = json.load(f)
    return {**{variable: repr(float(default)) for variable, default, _ in LAYOUT.values()}, **used}


def layout_applied(cfg):
    """Were the files that the build reads made with this [layout]?"""
    used, env = layout_used(), layout_env(cfg)
    used.pop('COVER_T', None)
    env.pop('COVER_T')
    return used == env


def check_cover_applied(cfg):
    """Stop if the keys were placed for another cover_thickness: they rise with the cover."""
    placed, cover = layout_used().get('COVER_T'), layout_env(cfg)['COVER_T']
    if placed != cover:
        raise BuildError(
            'case.cover_thickness is %g, but the keys were placed for %s: run python tools/assets.py inputs'
            % (float(cover), 'another cover' if placed is None else '%g' % float(placed))
        )


# ---------------------------------------------------------------- running
def short_command(cmd):
    """The start of a command, for an error message."""
    words = [os.path.relpath(word, REPO) if word.startswith(REPO) else word for word in cmd[:3]]
    return ' '.join(words)


def last_lines(path, n):
    with open(path) as f:
        return ''.join(f.readlines()[-n:])


def stream_output(process, log, echo):
    """Copy a process's output to a log file. Lines that start with `echo` also go to the console, and
    without a log file, all of them do.
    """
    for line in process.stdout:
        if log:
            log.write(line)
            log.flush()
        if not log or (echo and line.startswith(echo)):
            sys.stdout.write('    ' + line)
            sys.stdout.flush()


def run(cmd, log=None, timeout=None, env=None, cwd=REPO, echo=None, check=True):
    """Run a command and return its exit code. For log and echo, see stream_output.

    Raises BuildError after `timeout` seconds and, with `check`, if the command fails.
    """
    log_file = open(log, 'a', encoding='utf-8') if log else None
    timed_out = [False]
    timer = None
    try:
        process = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=dict(os.environ, **(env or {})),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
        )
        if timeout:

            def _kill_on_timeout():
                timed_out[0] = True
                try:
                    process.kill()
                except OSError:
                    pass

            timer = threading.Timer(timeout, _kill_on_timeout)
            timer.daemon = True
            timer.start()
        try:
            stream_output(process, log_file, echo)
            rc = process.wait()
        except KeyboardInterrupt:
            process.terminate()
            raise
        finally:
            if timer:
                timer.cancel()
    finally:
        if log_file:
            log_file.close()
    if timed_out[0]:
        where = ' (log: %s)' % log if log else ''
        raise BuildError(
            '%s: timed out after %d s%s' % (os.path.basename(cmd[-1]), timeout, where)
        )
    if check and rc != 0:
        where = ', log: %s' % log if log else ''
        tail = last_lines(log, 15) if log else ''
        raise BuildError('%s failed (exit %d)%s\n%s' % (short_command(cmd), rc, where, tail))
    return rc


# ---------------------------------------------------------------- files
def make_folder(*path):
    folder = os.path.join(*path)
    os.makedirs(folder, exist_ok=True)
    return folder


def make_empty(path):
    open(path, 'w').close()
    return path


def remove_if_there(path):
    if os.path.exists(path):
        os.remove(path)


# ---------------------------------------------------------------- case parts
# A part is an array of triangles of shape (n, 3, 3): n triangles, 3 corners, x y z.
def stl_record():
    """The layout of one triangle in a binary STL file: normal, corners, an unused field."""
    import numpy as np

    return np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')])


def stl_triangles(path):
    """The triangles of a binary STL file."""
    import numpy as np

    with open(path, 'rb') as f:
        f.seek(80)
        n = int(np.frombuffer(f.read(4), '<u4')[0])
        records = np.frombuffer(f.read(50 * n), stl_record(), count=n)
    return records['v']


def mirror_x(tri):
    """The mirror image. Mirroring turns triangles inside out, so their corners are also reordered."""
    import numpy as np

    mirrored = tri[:, [0, 2, 1]].copy()
    mirrored[..., 0] = -mirrored[..., 0] + np.float32(0.0)  # + 0: turns -0.0 into 0.0
    return mirrored


FLAKE_VOLUME = 1e-3  # mm3: a loose piece smaller than this is a flake


def without_flakes(tri):
    """A part without its flakes: pieces of no thickness, left where rounding to float32 flattened a
    sliver. Print services take each for a separate body.
    """
    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    vertices, faces = np.unique(tri.reshape(-1, 3), axis=0, return_inverse=True)
    faces = faces.reshape(-1, 3)
    a, b, c = faces.T
    sound = (a != b) & (b != c) & (a != c)
    tri, faces = tri[sound], faces[sound]

    # Split the part into pieces. Two triangles are in the same piece if they alone share an edge.
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1)
    edge_ids = edges[:, 0].astype(np.int64) * len(vertices) + edges[:, 1]
    order = np.argsort(edge_ids, kind='stable')
    _, first, count = np.unique(edge_ids[order], return_index=True, return_counts=True)
    owner = np.tile(np.arange(len(faces)), 3)[order]
    pairs = first[count == 2]
    joined = coo_matrix(
        (np.ones(len(pairs)), (owner[pairs], owner[pairs + 1])), shape=(len(faces), len(faces))
    )
    _, piece = connected_components(joined, directed=False)

    corners = tri.astype(np.float64)
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    origin = np.zeros((len(faces), 3))  # a corner of each piece: less rounding error than (0, 0, 0)
    origin[piece] = corners[:, 0]
    volume = np.bincount(piece, np.einsum('ij,ij->i', corners[:, 0] - origin[piece], normals) / 6)
    return tri[np.abs(volume)[piece] > FLAKE_VOLUME]


def write_stl(tri, path):
    import numpy as np

    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]).astype(np.float64)
    normals /= np.maximum(np.linalg.norm(normals, axis=1), 1e-30)[:, None]
    records = np.zeros(len(tri), stl_record())
    records['n'], records['v'] = normals, tri
    with open(path, 'wb') as f:
        f.write(b'binary STL'.ljust(80, b' '))
        f.write(np.uint32(len(tri)).tobytes())
        f.write(records.tobytes())


XML = '<?xml version="1.0" encoding="UTF-8"?>\n'
OPC = 'http://schemas.openxmlformats.org/package/2006/'
OPC_TYPE = 'application/vnd.openxmlformats-package.'
MF = 'http://schemas.microsoft.com/3dmanufacturing/'
MF_CONTENT_TYPES = (
    XML + '<Types xmlns="' + OPC + 'content-types">'
    '<Default Extension="rels" ContentType="' + OPC_TYPE + 'relationships+xml"/>'
    '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
    '</Types>\n'
)
MF_RELATIONSHIPS = (
    XML + '<Relationships xmlns="' + OPC + 'relationships">'
    '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="' + MF + '2013/01/3dmodel"/>'
    '</Relationships>\n'
)
MF_MODEL = (
    XML + '<model unit="millimeter" xml:lang="en-US" xmlns="' + MF + 'core/2015/02">'
    '<resources><object id="1" name="%s" type="model">'
    '<mesh><vertices>%s</vertices><triangles>%s</triangles></mesh>'
    '</object></resources><build><item objectid="1"/></build></model>\n'
)
ZIP_DATE = (1980, 1, 1, 0, 0, 0)  # fixed, so that the same part always gives the same file


def write_3mf(tri, path, name):
    """Write a part as 3MF. Leaves out triangles with a repeated corner, which 3MF does not allow."""
    import numpy as np

    vertices, faces = np.unique(tri.reshape(-1, 3), axis=0, return_inverse=True)
    faces = faces.reshape(-1, 3)
    a, b, c = faces.T
    faces = faces[(a != b) & (b != c) & (a != c)]
    vertex_text = vertices.astype(str)  # the shortest text that reads back as the same float32
    model = MF_MODEL % (
        name,
        ''.join('<vertex x="%s" y="%s" z="%s"/>' % tuple(v) for v in vertex_text),
        ''.join('<triangle v1="%d" v2="%d" v3="%d"/>' % tuple(f) for f in faces.tolist()),
    )
    files = {
        '[Content_Types].xml': MF_CONTENT_TYPES,
        '_rels/.rels': MF_RELATIONSHIPS,
        '3D/3dmodel.model': model,
    }
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for file_name, text in files.items():
            z.writestr(zipfile.ZipInfo(file_name, ZIP_DATE), text, zipfile.ZIP_DEFLATED)


def half_name(name, half):
    """The file name for a half: case_L is case_R on the right."""
    if half == 'L':
        result = name
    elif '_L' in name:
        result = name.replace('_L', '_R')
    else:
        result = name + '_R'
    return result


def write_part(stl, tri, half, path, name, fmt):
    """Write one half of a part, given the generator's STL file and the triangles in it."""
    half_tri = tri if half == 'L' else mirror_x(tri)
    if fmt == '3mf':
        write_3mf(half_tri, path, name)
    elif fmt == 'stl' and half == 'L':
        shutil.copy(stl, path)
    elif fmt == 'stl':
        write_stl(half_tri, path)
    else:
        import numpy as np
        import trimesh

        vertices, faces = np.unique(half_tri.reshape(-1, 3), axis=0, return_inverse=True)
        trimesh.Trimesh(vertices, faces.reshape(-1, 3), process=False).export(path)


# ---------------------------------------------------------------- case checks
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
    return None


def check_case(py, env, out_dir=None):
    """Test the last SolidCraft case design that was built. Returns how many tests failed."""
    folder = os.path.join(WORK, 'case')
    base_out = os.path.abspath(out_dir or os.path.join(REPO, 'bin'))
    sc_path = os.path.join(base_out, 'case', 'odyssey_case.sc')
    settings_path = os.path.join(folder, 'settings.json')
    if not os.path.exists(sc_path):
        raise BuildError('no SolidCraft case build at %s (run `build case` first)' % os.path.relpath(sc_path))
    say('  checks')
    make_folder(folder)
    log = make_empty(os.path.join(folder, 'gates.txt'))
    cmd = [py, 'case/checks/solidcraft_gates.py', sc_path]
    if os.path.exists(settings_path):
        cmd.append(settings_path)
    rc = run(cmd, log, 600, env, check=False)
    with open(log, encoding='utf-8') as f:
        lines = f.readlines()
    failed = sum(line.startswith('FAIL') for line in lines)
    passed = sum(line.startswith('PASS') for line in lines)
    if not any(line.startswith('GATES:') for line in lines):
        raise BuildError(
            'case checks did not run to the end (exit %d), see %s' % (rc, os.path.relpath(log))
        )
    say('  checks: %d passed, %d failed (%s)' % (passed, failed, os.path.relpath(log)))
    return failed


# ---------------------------------------------------------------- what the stages need installed
def has_flatpak(app):
    found = bool(shutil.which('flatpak'))
    if found:
        found = subprocess.run(['flatpak', 'info', app], capture_output=True).returncode == 0
    return found


def missing_modules(names):
    missing = []
    for name in names:
        try:
            __import__(name)
        except ImportError:
            missing.append(name)
    return missing


INSTALL = 'run .venv/bin/python; to make it, see "Change the case" in the README'
BLENDER = 'Blender flatpak (flatpak install flathub org.blender.Blender)'
SOLIDCRAFT_REQ = 'SolidCraft CLI (solidcraft-cli on PATH, or SOLIDCRAFT_CLI set to its path)'


def missing_requirements(stages, py, low_memory):
    """What the stages need that isn't installed."""
    missing = []

    def need(ok, what):
        if not ok:
            missing.append(what)

    has = shutil.which
    if 'case' in stages:
        need(bool(find_solidcraft_cli()), SOLIDCRAFT_REQ)
    if 'models' in stages:
        modules = ', '.join(missing_modules(PY_MODULES))
        hint = 'Python packages %s for %s (%s)' % (modules, py, INSTALL)
        need(not modules, hint)
    if 'renders' in stages:
        hint = 'Python package pillow for %s (%s)' % (py, INSTALL)
        need(not missing_modules(['PIL']), hint)
    if 'models' in stages:
        need(has_flatpak('org.blender.Blender'), BLENDER)
    if 'pcb' in stages:
        need(has_flatpak('org.kicad.KiCad'), 'KiCad 10 flatpak (flatpak install flathub org.kicad.KiCad)')
        need(has('flock'), 'flock (util-linux)')
        need(has('gcc'), 'gcc (the board routers compile router/astar.c)')
        need(has('convert'), 'ImageMagick convert (controller board PNGs)')
        need(has('zip'), 'zip')
    if 'firmware' in stages:
        need(has('make'), 'make')
        need(has('docker') or has('podman'), 'Docker or Podman (the firmware builds in a container)')
    if low_memory:
        need(has('systemd-run'), 'systemd-run (--low-memory needs systemd)')
    return missing


# ---------------------------------------------------------------- stages
class Builder:
    """Runs the stages. args is the parsed command line."""

    def __init__(self, args, cfg):
        self.args, self.cfg = args, cfg
        self.out = os.path.abspath(args.out)
        self.py = sys.executable
        self.env = {'PY': self.py, **PYTHON_ENV}
        if args.low_memory:
            self.env['ODYSSEY_LOW_MEMORY'] = '1'

    def heavy(self, cmd):
        """The command of a heavy job: with --low-memory, in a systemd scope capped at 10 GB."""
        scope = []
        if self.args.low_memory:
            limits = ['-p', 'MemoryMax=10G', '-p', 'MemorySwapMax=0']
            scope = ['systemd-run', '--user', '--scope', '--quiet', *limits, '--']
        return scope + cmd

    def preflight(self, stages):
        """Stop if something that the stages need isn't installed."""
        missing = missing_requirements(stages, self.py, self.args.low_memory)
        if missing:
            raise BuildError('missing:\n  - ' + '\n  - '.join(missing))

    def blender(self, shot, work, case_dir, log):
        """Run tools/render/render.py: one picture, or the 3D models ('glb'), into the folder `work`."""
        blender = ['flatpak', 'run', 'org.blender.Blender', '-b', '--factory-startup']
        # without the exit code, Blender ignores an error in the script
        script = ['--python-exit-code', '1', '--python', os.path.join(REPO, 'tools', 'render', 'render.py')]
        options = ['--', shot, '--out', work, '--case', case_dir]
        run(self.heavy(blender + script + options), log, 1800, self.env)

    # ------------------------------------------------ case
    def stage_case(self):
        work = make_folder(WORK, 'case')
        target = make_folder(self.out, 'case')
        log = make_empty(os.path.join(work, 'build.log'))
        self.generate_case(work, target, log)
        failed = check_case(self.py, self.env, out_dir=self.out)
        if failed:
            raise BuildError('%d case check(s) failed, see out/case/gates.txt' % failed)
        if 'L' not in output_halves(self.cfg):
            for name in MODELS:
                remove_if_there(os.path.join(target, name))

    def generate_case(self, work, target, log):
        halves = list(output_halves(self.cfg))
        chosen_fmt = self.args.format or output_format(self.cfg)
        formats = sorted({'3mf'} | ({chosen_fmt} if chosen_fmt in ('3mf', 'stl', 'obj') else set()))
        settings = case_settings(self.cfg)
        settings.update(
            _HALVES=halves,
            _FORMATS=formats,
            _WORKDIR=work,
        )
        settings_path = os.path.join(work, 'settings.json')
        with open(settings_path, 'w', encoding='utf-8') as f:
            json.dump(settings, f, indent=1, sort_keys=True)
        say('  SolidCraft parametric generator (log %s)' % os.path.relpath(log))
        generator = [self.py, 'case/generator/solidcraft_case.py', target, settings_path]
        run(self.heavy(generator), log, 1200, self.env, echo='[case')
        say_written(os.path.join(target, 'odyssey_case.sc'))
        for base in CASE_PARTS.values():
            root = base[:-2] if base.endswith('_L') else base
            for half in halves:
                for fmt in formats:
                    p = os.path.join(target, f'{root}_{half}.{fmt}')
                    if os.path.exists(p):
                        say_written(p)
        if self.cfg.get('case', {}).get('display_window', True):
            for half in halves:
                for fmt in sorted({'3mf'} | (set(formats) & {'stl'})):
                    p = os.path.join(target, f'display_plate_{half}.{fmt}')
                    if os.path.exists(p):
                        say_written(p)

    # ------------------------------------------------ pcb
    def stage_pcb(self):
        log = make_empty(os.path.join(make_folder(WORK, 'pcb'), 'pcb.log'))
        target = os.path.join(self.out, 'pcb')
        env = dict(self.env, RENDERS=os.path.join(target, 'renders'))
        no_route = self.args.no_route
        if no_route:
            env['NOROUTE'] = '1'
        for what, script, timeout in (
            ('key-well boards', 'pcb/well/build.sh', 10800),
            ('thumb boards', 'pcb/thumbs/build.sh', 7200),
            ('controller boards', 'pcb/controller/build.sh', 3600),
        ):
            note = ', no routing' if no_route else ''
            say('  %s%s (log %s)' % (what, note, os.path.relpath(log)))
            run(['sh', script], log, timeout, env)
        if no_route:
            say('  no files to order: the boards in pcb/ now have no copper tracks')
            say('  if you moved keys, do not order the files in %s: they are for the old places' % os.path.relpath(target))
            say('  to get the finished boards of the standard layout back: git restore "pcb/*.kicad_pcb" "pcb/*.glb" bin/pcb')
        else:
            say('  fab files -> %s' % os.path.relpath(target))
            env = dict(self.env, OUT=target, WORK=os.path.join(WORK, 'gerbers'))
            run(['sh', 'pcb/export_gerbers.sh'], log, 3600, env)
        say('  board models -> %s (log %s)' % (os.path.relpath(target), os.path.relpath(log)))
        boards = ['well_L', 'thumbs_L', 'controller_L', 'controller_R']
        run(['sh', 'pcb/render3d/render.sh', *boards], log, 3600, dict(self.env, OUT=target))

    # ------------------------------------------------ models
    def stage_models(self):
        """The 3D models of the left half. Runs by itself after any stage that changes what is in them."""
        case = os.path.join(self.out, 'case')
        if 'L' not in output_halves(self.cfg) or not os.path.exists(os.path.join(case, 'case_L.3mf')):
            say('  skipped (no left half in %s)' % os.path.relpath(case))
        else:
            work = make_folder(WORK, 'models')
            log = make_empty(os.path.join(work, 'models.log'))
            self.place_components(work, log)
            say('  3D models (Blender; log %s)' % os.path.relpath(log))
            self.blender('glb', work, case, log)
            for name in MODELS:
                path = os.path.join(case, name)
                shutil.copy(os.path.join(work, name), path)
                say_written(path)

    def place_components(self, work, log):
        """Place the parts in the back wall, and bend the boards, to fit the last case that was built."""
        case = os.path.join(WORK, 'case')
        ports = os.path.join(case, 'ports.json')
        fold = os.path.join(case, 'flex', 'fold.pkl')
        if os.path.exists(ports) and os.path.exists(fold):
            say('  placing the parts and boards in the case (log %s)' % os.path.relpath(log))
            shutil.copy(ports, 'components/source/ports_L.json')
            for script in ('mocks.py', 'keys.py'):
                run(self.heavy([self.py, 'components/source/' + script, 'components']), log, 600, self.env)
            boards = os.path.join(self.out, 'pcb')
            if not os.path.exists(os.path.join(boards, 'well_L.glb')):
                boards = os.path.join(REPO, 'bin', 'pcb')
            prefix = os.path.join(work, 'pcb_L')
            parts = [os.path.join(case, name) for name in ('left_case.stl', 'left_palm.stl')]
            job = [self.py, 'case/scripts/place_pcb.py', fold, prefix, *parts]
            run(self.heavy(job), log, 1200, dict(self.env, GLBDIR=boards))
            for board in ('well', 'thumbs'):
                shutil.copy('%s_%s.glb' % (prefix, board), 'components/pcb_%s_L.glb' % board)
            for half in HALVES:
                name = 'controller_%s.glb' % half
                if os.path.exists(os.path.join(boards, name)):
                    shutil.copy(os.path.join(boards, name), 'pcb/render3d/' + name)
        else:
            say('  parts and boards stay in place (the case was not built here)')

    # ------------------------------------------------ renders
    def stage_renders(self):
        case = os.path.join(self.out, 'case')
        if not os.path.exists(os.path.join(case, 'case_L.3mf')):
            raise BuildError('no left half in %s (run `build case` first)' % os.path.relpath(case))
        work = make_folder(WORK, 'render')
        target = make_folder(self.out, 'renders')
        log = make_empty(os.path.join(work, 'render.log'))
        for shot in ('hero', 'three_quarter', 'closeup', 'exploded'):
            say('  %s (log %s)' % (shot, os.path.relpath(log)))
            self.blender(shot, work, case, log)
        label = [
            self.py,
            'tools/render/label.py',
            os.path.join(work, 'exploded_L.png'),
            os.path.join(work, 'exploded_L_anchors.json'),
            os.path.join(target, 'exploded_L_labelled.png'),
        ]
        run(label, log, 300, self.env)
        for name in ('hero.png', 'three_quarter_L.png', 'closeup_L.png', 'exploded_L.png'):
            shutil.copy(os.path.join(work, name), os.path.join(target, name))
        say_written(target)

    # ------------------------------------------------ firmware
    def stage_firmware(self):
        target = os.path.join(self.out, 'firmware')
        run(['make', '-C', 'firmware', 'BIN=' + target], None, 7200, self.env)
        say_written(target)


# ---------------------------------------------------------------- command line
def parse_args(argv):
    stage_help = __doc__.split('\n', 3)[3]
    raw = argparse.RawDescriptionHelpFormatter
    parser = argparse.ArgumentParser(
        prog='python -m odyssey',
        description='Build the Odyssey keyboard: case, boards, firmware, renders.',
        formatter_class=raw,
        epilog=stage_help,
    )
    commands = parser.add_subparsers(dest='cmd', required=True)
    build = commands.add_parser(
        'build', help='build one or more stages', formatter_class=raw, description=stage_help
    )
    build.add_argument(
        'stages',
        nargs='+',
        choices=STAGES + ['all'],
        metavar='STAGE',
        help=' | '.join(STAGES + ['all']),
    )
    build.add_argument(
        '--config',
        default=os.path.join(REPO, 'odyssey.toml'),
        help='settings file (default: odyssey.toml)',
    )
    build.add_argument(
        '--out',
        default=os.path.join(REPO, 'bin'),
        help='folder for the finished files (default: bin/)',
    )
    build.add_argument(
        '--format',
        choices=FORMATS,
        help='case: write the parts in this format as well as 3MF',
    )
    build.add_argument(
        '--no-route',
        action='store_true',
        help='pcb: leave out the copper tracks, which take long; replaces the finished boards in pcb/',
    )
    build.add_argument(
        '--low-memory',
        action='store_true',
        help='stop a job that uses too much memory (10 GB for the case); needs Linux with systemd',
    )
    check = commands.add_parser(
        'check',
        help='test the last case that was built',
        description='Test the last case that was built. Writes out/case/gates.txt; exits with 1 if a test fails.',
    )
    check.add_argument('what', choices=['case'], help='case')
    return parser.parse_args(argv)


def build_stages(args):
    cfg = load_config(args.config)
    # only to find mistakes in the settings before anything runs
    case_settings(cfg)
    layout_env(cfg)
    stages = [stage for stage in STAGES if stage in args.stages or 'all' in args.stages]
    can_build_models = has_flatpak('org.blender.Blender') and not missing_modules(PY_MODULES)
    if {'pcb', 'renders'} & set(stages) or ('case' in stages and can_build_models):
        stages.insert(len(stages) - ('renders' in stages), 'models')
    builder = Builder(args, cfg)
    builder.preflight(stages)
    os.makedirs(builder.out, exist_ok=True)
    if not os.access(builder.out, os.W_OK):
        raise BuildError('cannot write to the folder %s' % builder.out)
    if 'pcb' in stages:
        check_cover_applied(cfg)
    if {'case', 'pcb'} & set(stages) and not layout_applied(cfg):
        say('WARNING: this [layout] is not applied yet, so the keys stay where they are. See [layout] in odyssey.toml.')
    start = time.time()
    for n, stage in enumerate(stages, 1):
        stage_start = time.time()
        say('[%d/%d] %s' % (n, len(stages), stage))
        getattr(builder, 'stage_' + stage)()
        seconds = time.time() - stage_start
        say('[%d/%d] %s done in %.0f s' % (n, len(stages), stage, seconds))
    say('done: %s in %.0f s' % (' '.join(stages), time.time() - start))


def main(argv=None):
    args = parse_args(argv)
    if not os.path.isdir(os.path.join(REPO, 'case', 'generator')):
        sys.exit(
            'odyssey: error: %s is not an Odyssey checkout (install with pip install -e . from the clone)'
            % REPO
        )
    if args.cmd == 'build' and not args.out:
        sys.exit('odyssey: error: --out needs a folder')
    if args.cmd == 'build':  # relative to where the user is
        args.config, args.out = os.path.abspath(args.config), os.path.abspath(args.out)
    os.chdir(REPO)
    try:
        if args.cmd == 'check':
            sys.exit(1 if check_case(sys.executable, PYTHON_ENV) else 0)
        else:
            build_stages(args)
    except (BuildError, OSError) as e:  # OSError: a file or folder that can't be read or written
        sys.exit('odyssey: error: %s' % e)
    except KeyboardInterrupt:
        sys.exit('odyssey: interrupted')


if __name__ == '__main__':
    main()
