"""Odyssey build command.

    python -m odyssey build STAGE... [options]

Stages:
  case      the case: files to print (about 5 min, up to 10 GB of memory)
  pcb       the circuit boards: files to order, and 3D models (about 2 h; --no-route: a few minutes)
  firmware  the firmware files to copy onto the keyboard (needs Docker or Podman)
  renders   pictures of the keyboard, from the case files in the output folder
  all       all of these

case, pcb and renders also remake the 3D models of the left half, in bin/case/.

Finished files go to a folder per stage in bin/ (or --out DIR). Logs and half-finished files go to out/.

`check case` tests the last case that was built, and exits with 1 if a test fails. `build case` runs it too.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
import zipfile

REPO = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(REPO, 'out')  # logs and intermediate files
STAGES = ['case', 'pcb', 'firmware', 'renders']
FORMATS = ('3mf', 'stl', 'obj', 'ply')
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
    'insert_hole': 'INSERT_HOLE',
    'insert_hole_depth': 'INS_DEEP',
    'ear_diameter': 'EAR_D',
    'screw_hole': 'CS_HOLE',
    'screw_head_diameter': 'CS_D',
    'usb_port_height': 'USB_Z',
    'usb_port_x': 'USB_XC',
    'switch_offset': 'SW_DX',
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
SWITCHES = {'J2_ON', 'OLED', 'SKINMAP', 'FLEXRENDER'}  # true / false; all others are numbers
TEXT_SWITCHES = {'SKINMAP', 'FLEXRENDER'}  # the generator wants these as text, '1' or '0'
# [layout]: its name -> the environment variable of case/source/layout/shape.py, and its default
LAYOUT = {
    'curl_c0_c1': ('CURL_C0C1', 10.0),
    'curl_c4': ('CURL_C4', 5.0),
    'curl_c5': ('CURL_C5', 10.0),
    'roll_c4': ('ROLL_C4', 5.0),
    'roll_c5': ('ROLL_C5', 10.0),
    'c6_counter_roll': ('C6_COUNTER', 10.0),
}
KNOWN_SETTINGS = {
    'output': {'format', 'halves'},
    'case': set(CASE) | {'advanced'},
    'layout': set(LAYOUT) | {'holder_generator'},
}

# file that the generator writes to out/case/: its name in bin/case/, without the extension
CASE_PARTS = {
    'left_case.stl': 'case_L',
    'left_palm.stl': 'palm_L',
    'left_cover_case.stl': 'cover_case_L',
    'left_cover_palm.stl': 'cover_palm_L',
}
CASE_MOCKS = {'left_ctrl.stl': 'controller_L.stl', 'left_display.stl': 'display_L.stl'}  # in mocks/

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
def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def load_config(path):
    """Read and check the settings file."""
    try:
        with open(path, 'rb') as f:
            cfg = tomllib.load(f)
    except FileNotFoundError:
        raise BuildError('config file not found: %s' % path)
    except tomllib.TOMLDecodeError as e:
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


def case_settings(cfg):
    """The [case] section as {generator setting: value}. The generator has defaults for the rest."""
    section = dict(cfg.get('case', {}))
    settings = dict(section.pop('advanced', {}))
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
            if not is_number(value):
                raise BuildError('case.%s must be a number' % name)
            settings[setting] = float(value)
    return settings


def layout_env(cfg):
    """From the [layout] section: the environment variables for the layout scripts, whether any value
    isn't the default, and the folder of the holder generator ('' if not set).
    """
    section = cfg.get('layout', {})
    env = {}
    changed = False
    for name, (variable, default) in LAYOUT.items():
        value = section.get(name, default)
        if not is_number(value):
            raise BuildError('layout.%s must be a number' % name)
        env[variable] = repr(float(value))
        changed |= float(value) != default
    return env, changed, section.get('holder_generator', '')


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
    full_cmd = ['timeout', str(timeout)] + cmd if timeout else cmd
    log_file = open(log, 'a') if log else None
    try:
        process = subprocess.Popen(
            full_cmd,
            cwd=cwd,
            env=dict(os.environ, **(env or {})),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors='replace',
        )
        try:
            stream_output(process, log_file, echo)
            rc = process.wait()
        except KeyboardInterrupt:  # Ctrl-C does not reach what runs under `timeout`
            process.terminate()
            raise
    finally:
        if log_file:
            log_file.close()
    if timeout and rc == 124:  # exit code of `timeout`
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
    origin = np.zeros((piece.max() + 1, 3))  # a corner of each piece: less rounding error than (0, 0, 0)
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

        if half == 'L':
            mesh = trimesh.load(stl, process=False)
        else:
            corners = half_tri.reshape(-1, 3)
            faces = np.arange(len(corners)).reshape(-1, 3)
            mesh = trimesh.Trimesh(corners, faces, process=False)
        mesh.export(path)


# ---------------------------------------------------------------- case checks
def check_case(py, env):
    """Test the last case that was built. Returns how many tests failed."""
    folder = os.path.join(WORK, 'case')
    inputs = [os.path.join(folder, f) for f in ('build.log', 'left_case.stl', 'steps.pkl')]
    if not all(os.path.exists(f) for f in inputs):
        raise BuildError('no case build in out/case/ (run `build case` first)')
    say('  checks')
    log = make_empty(os.path.join(folder, 'gates.txt'))
    rc = run([py, 'case/checks/gates.py'] + inputs, log, 600, env, check=False)
    with open(log) as f:
        lines = f.readlines()
    failed = sum(line.startswith('FAIL') for line in lines)
    passed = sum(line.startswith('PASS') for line in lines)
    if not any(line.startswith('GATES:') for line in lines):  # its last line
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


def missing_requirements(stages, py, low_memory):
    """What the stages need that isn't installed."""
    missing = []

    def need(ok, what):
        if not ok:
            missing.append(what)

    has = shutil.which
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
        log = make_empty(os.path.join(work, 'build.log'))
        self.generate_case(work, log)
        # A failed test doesn't stop the build: the tests are strict about the standard case, and one with
        # other settings may fail some and still be fine.
        check_case(self.py, self.env)
        target = make_folder(self.out, 'case')
        self.export_parts(work, target)
        self.export_mocks(work, make_folder(target, 'mocks'))
        say('  logo plates')
        run([self.py, 'case/scripts/display_plate.py', target], log, 300, self.env)

    def generate_case(self, work, log):
        flex = make_folder(work, 'flex')
        for name in [*CASE_PARTS, *CASE_MOCKS]:  # some are optional: leave none from an earlier build
            remove_if_there(os.path.join(work, name))
        settings = case_settings(self.cfg)
        settings.update(
            STEPDUMP=os.path.join(work, 'steps.pkl'),
            FLEXDUMP=flex,
            PORTSDUMP=os.path.join(work, 'ports.json'),
        )
        settings_path = os.path.join(work, 'settings.json')
        with open(settings_path, 'w') as f:
            json.dump(settings, f, indent=1, sort_keys=True)
        say('  generator (about 3 min, up to 10 GB RAM; log %s)' % os.path.relpath(log))
        prefix = os.path.join(work, 'left_case')
        generator = [self.py, 'case/generator/generator.py', prefix, settings_path]
        run(self.heavy(generator), log, 1200, self.env, echo='[case')

    def export_parts(self, work, target):
        """Write the case parts of the chosen halves, and delete those of a half that isn't chosen."""
        formats = {'3mf', self.args.format or output_format(self.cfg)}
        halves = output_halves(self.cfg)
        for source, base in CASE_PARTS.items():
            stl = os.path.join(work, source)
            tri = without_flakes(stl_triangles(stl))
            write_stl(tri, stl)
            for half in HALVES:
                name = half_name(base, half)
                for fmt in FORMATS:
                    path = os.path.join(target, name + '.' + fmt)
                    if half not in halves:
                        remove_if_there(path)
                    elif fmt in formats or os.path.exists(path):  # an old file must not stay: it could get printed
                        write_part(stl, tri, half, path, name, fmt)
                        say_written(path)

    def export_mocks(self, work, target):
        """Write the models of the controller board and, if there is a window for it, the display."""
        halves = output_halves(self.cfg)
        for source, base in CASE_MOCKS.items():
            stl = os.path.join(work, source)
            for half in HALVES:
                path = os.path.join(target, half_name(base, half))
                if half in halves and os.path.exists(stl):
                    if half == 'L':
                        shutil.copy(stl, path)
                    else:
                        write_stl(mirror_x(stl_triangles(stl)), path)
                    say_written(path)
                else:
                    remove_if_there(path)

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
            say('  to get the finished boards back: git restore "pcb/*.kicad_pcb" "pcb/*.glb" bin/pcb')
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
            for name in ('odyssey_assembled_L.glb', 'odyssey_exploded_L.glb'):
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
    if {'case', 'pcb', 'renders'} & set(stages):  # what the 3D models are made from; the pictures come last
        stages.insert(len(stages) - ('renders' in stages), 'models')
    builder = Builder(args, cfg)
    builder.preflight(stages)
    os.makedirs(builder.out, exist_ok=True)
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
    if args.cmd == 'build':  # relative to where the user is
        args.config, args.out = os.path.abspath(args.config), os.path.abspath(args.out)
    os.chdir(REPO)
    try:
        if args.cmd == 'check':
            sys.exit(1 if check_case(sys.executable, PYTHON_ENV) else 0)
        else:
            build_stages(args)
    except BuildError as e:
        sys.exit('odyssey: error: %s' % e)
    except KeyboardInterrupt:
        sys.exit('odyssey: interrupted')


if __name__ == '__main__':
    main()
