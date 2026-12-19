"""Odyssey build command.

    python -m odyssey build STAGE... [options]

Stages:
  case      the parametric SolidCraft design (bin/case/odyssey_case_<timestamp>.sc; needs SolidCraft CLI)
  pcb       the circuit boards: files to order, and 3D models (about 2 h; --no-route: a few minutes)
  firmware  the firmware files to copy onto the keyboard (needs Docker or Podman)
  all       all of these

Finished files go to a folder per stage in bin/ (or --out DIR). Logs and half-finished files go to out/.

`check case` tests the last SolidCraft case design that was built, and exits with 1 if a test fails. `build case` runs it too.
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import time
import tomllib

from case.solidcraft import (
    SOLIDCRAFT_REQ,
    advanced_settings as _sc_advanced_settings,
    find_solidcraft_cli,
    generator_defaults,
    header_room_gap,
    openings_gap,
    run_check_case,
    run_stage_case,
    slope_rise,
)

REPO = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(REPO, 'out')  # logs and intermediate files
STAGES = ['case', 'pcb', 'firmware']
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
    'socket_size': 'SW_SIZE',
    'socket_plate_thickness': 'SW_PLATE',
    'recess_notch_width': 'NOTCH_W',
    'recess_notch_depth': 'NOTCH_D',
    'amoeba_pcb_size': 'AMOEBA_W',
    'amoeba_pcb_thickness': 'AMOEBA_T',
    'amoeba_clip_overhang': 'AMOEBA_CLIP',
    'amoeba_clearance_depth': 'AMOEBA_Z',
    'amoeba_clip_width': 'AMOEBA_CW',
    'well_floor_thickness': 'WELL_T',
    'well_step_fillet': 'STEPR',
    'well_row_fillet': 'ROWR',
    'well_wall_fillet': 'WF',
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
    'socket_size': (13.0, 15.5),
    'socket_plate_thickness': (1.0, 2.5),
    'recess_notch_width': (3.0, 8.0),
    'recess_notch_depth': (0.3, 2.0),
    'amoeba_pcb_size': (17.0, 19.6),
    'amoeba_pcb_thickness': (1.0, 2.6),
    'amoeba_clip_overhang': (0.2, 1.5),
    'amoeba_clearance_depth': (2.5, 5.0),
    'amoeba_clip_width': (3.0, 11.0),
    'well_floor_thickness': (1.4, 3.6),
    'well_step_fillet': (0.2, 1.8),
    'well_row_fillet': (0.5, 8.0),
    'well_wall_fillet': (0.3, 3.0),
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
    'output': {'format', 'halves', 'rollback_before_mirror', 'keycaps'},
    'case': set(CASE) | {'advanced'},
    'layout': set(LAYOUT),
}


BUILD_SETTINGS = {'STEPDUMP', 'FLEXDUMP', 'PORTSDUMP'}  # the generator's settings that the build itself sets
LAYOUT_USED = os.path.join(REPO, 'case', 'generator', 'data', 'layout.json')  # the [layout] of the files beside it
PYTHON_ENV = {'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUNBUFFERED': '1', 'PYTHONIOENCODING': 'utf-8'}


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
    halves = output_halves(cfg)
    if not isinstance(halves, list) or not halves or any(half not in HALVES for half in halves):
        raise BuildError('%s: output.halves must be a non-empty list of "L" and "R"' % path)
    rb_mirror = cfg.get('output', {}).get('rollback_before_mirror', True)
    if not isinstance(rb_mirror, bool):
        raise BuildError('%s: output.rollback_before_mirror must be true or false' % path)
    kc_opt = cfg.get('output', {}).get('keycaps', False)
    if not isinstance(kc_opt, bool):
        raise BuildError('%s: output.keycaps must be true or false' % path)
    return cfg



def output_halves(cfg):
    return cfg.get('output', {}).get('halves', list(HALVES))


def output_rollback_mirror(cfg, cli_override=None):
    if cli_override is not None:
        return bool(cli_override)
    return bool(cfg.get('output', {}).get('rollback_before_mirror', True))


def output_keycaps(cfg, cli_override=None):
    if cli_override is not None:
        return bool(cli_override)
    return bool(cfg.get('output', {}).get('keycaps', False))



def advanced_settings(section):
    """Check [case.advanced] overrides for the SolidCraft generator."""
    return _sc_advanced_settings(section, CASE, BUILD_SETTINGS, is_number, BuildError)


# Bought parts (see the bill of materials in the README)
SCREW_L = 8.0  # cover screw: M3 x 8 ISO 10642, length from the top of its head
SCREW_L_TOL = 0.29  # its length tolerance, either way
SCREW_HEAD_D = 6.72  # its head's largest width
MIN_THREAD = 3.0  # thread that a screw must grip in an insert
KEYFRAMES = os.path.join(REPO, 'case', 'generator', 'data', 'keyframes.json')  # where the layout put the keys
THUMB_KEYS = ('T3', 'T2', 'N', 'U2', 'U3')
FIN_MIN = 0.4  # thinnest case between the opening of a thumb key and that of another key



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
        least, most = 0.0, v['CLR']  # the most that fits is between these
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


SLOPE_LEAST_RISE = 0.1


def check_slope(v):
    """Refuse upper thumb keys so low beside B that the slope between them would fall."""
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
    with open(path, encoding='utf-8', errors='replace') as f:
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
    open(path, 'w', encoding='utf-8').close()
    return path


# ---------------------------------------------------------------- case checks
def check_case(py, env, out_dir=None):
    """Test the last SolidCraft case design that was built. Returns how many tests failed."""
    return run_check_case(py, env, WORK, say, make_folder, make_empty, run, BuildError, out_dir=out_dir)


# ---------------------------------------------------------------- what the stages need installed
def has_flatpak(app):
    found = bool(shutil.which('flatpak'))
    if found:
        found = subprocess.run(['flatpak', 'info', app], capture_output=True).returncode == 0
    return found


def missing_requirements(stages, py, low_memory):
    """What the stages need that isn't installed."""
    missing = []

    def need(ok, what):
        if not ok:
            missing.append(what)

    has = shutil.which
    if 'case' in stages:
        need(bool(find_solidcraft_cli()), SOLIDCRAFT_REQ)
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

    # ------------------------------------------------ case
    def stage_case(self):
        run_stage_case(
            self,
            WORK,
            case_settings(self.cfg),
            output_halves(self.cfg),
            say,
            say_written,
            make_folder,
            make_empty,
            run,
            BuildError,
            rollback_before_mirror=output_rollback_mirror(self.cfg, self.args.rollback_mirror),
            attach_keycaps=output_keycaps(self.cfg, self.args.keycaps),
        )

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
        description='Build the Odyssey keyboard: case (.sc), boards, firmware.',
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
        '--no-route',
        action='store_true',
        help='pcb: leave out the copper tracks, which take long; replaces the finished boards in pcb/',
    )
    build.add_argument(
        '--low-memory',
        action='store_true',
        help='stop a job that uses too much memory (10 GB for the case); needs Linux with systemd',
    )
    build.add_argument(
        '--rollback-mirror',
        action=argparse.BooleanOptionalAction,
        default=None,
        help='case: roll SolidCraft timeline back before Mirror Right Half on save (default: enabled)',
    )
    build.add_argument(
        '--keycaps',
        action=argparse.BooleanOptionalAction,
        default=None,
        help='case: attach MDA profile keycap models from components/keycaps/mda/ (default: disabled)',
    )
    check = commands.add_parser(
        'check',
        help='test the last case that was built',
        description='Test the last SolidCraft case that was built. Writes out/case/gates.txt; exits with 1 if a test fails.',
    )
    check.add_argument('what', choices=['case'], help='case')
    return parser.parse_args(argv)


def build_stages(args):
    cfg = load_config(args.config)
    # only to find mistakes in the settings before anything runs
    case_settings(cfg)
    layout_env(cfg)
    stages = [stage for stage in STAGES if stage in args.stages or 'all' in args.stages]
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
    if not os.path.isdir(os.path.join(REPO, 'case', 'solidcraft')):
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
