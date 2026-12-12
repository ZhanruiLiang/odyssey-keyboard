"""Make pictures and 3D models of the keyboard. Runs in Blender.

    flatpak run org.blender.Blender -b --factory-startup --python tools/render/render.py --
        SHOT [--out DIR] [--case DIR] [--samples N] [--width PX] [--preview]

SHOT:
  hero           both halves -> hero.png
  three_quarter  the left half -> three_quarter_L.png
  closeup        the display and the thumb keys -> closeup_L.png
  exploded       the left half taken apart -> exploded_L.png, and exploded_L_anchors.json for
                 label.py
  glb            3D models of the left half, whole and taken apart
                 -> odyssey_assembled_L.glb, odyssey_exploded_L.glb

It uses the case parts in --case (default bin/case/), the models of the boards and bought parts in
components/ and pcb/render3d/, and the key positions in case/generator/data/keyframes.json.

Blender's scene is in metres, but the parts are in mm.
"""

import argparse
import json
import math
import os
import re
import sys
import zipfile

import bmesh
import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ctrl_pose import ctrl_pose, read_stl  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
COMPONENTS = os.path.join(REPO, 'components')
CONTROLLER_GLB = os.path.join(REPO, 'pcb', 'render3d', 'controller_L.glb')
CASE_DATA = os.path.join(REPO, 'case', 'generator', 'data')
KEY_FRAMES = os.path.join(CASE_DATA, 'keyframes.json')
HOLDERS = os.path.join(CASE_DATA, 'holders_L.meta.json')

MM = 0.001  # metres
ACCENT_KEYS = {'c0r0', 'T3'}
PREVIEW_SAMPLES = 32
PREVIEW_WIDTH = 800  # pixels

# The exploded view, from top to bottom. Each layer is moved up or down; the case stays in place.
EXPLODE_LAYERS = (
    ('caps',),
    ('case', 'palm'),
    ('pcb_well', 'pcb_thumbs', 'display'),
    ('ctrl',),
    ('cover_case', 'cover_palm'),
)
# mm between one layer and the next
EXPLODE_GAP = (34.0, 60.0, 34.0, 50.0)
# These also move sideways (x, y, z in mm), so that they don't cover each other.
EXPLODE_XY = {
    'palm': (0.0, -100.0, 0.0),
    'cover_palm': (0.0, -100.0, 0.0),
    'pcb_thumbs': (110.0, 20.0, 18.0),
    'display': (20.0, 40.0, -20.0),
}
LABELS = {
    'caps': 'Keycaps',
    'case': 'Case',
    'pcb_well': 'Key-well PCB',
    'pcb_thumbs': 'Thumb PCB',
    'display': 'OLED display',
    'ctrl': 'Controller, USB-C',
    'cover_case': 'Case cover',
    'palm': 'Palm rest',
    'cover_palm': 'Palm cover',
}
ANCHOR_SAMPLES = 1500  # points per object to choose from when placing a label's line

# heights on the switch model, mm
STEM_FROM, PINS_TO = 6.05, -5.0
# depths in the display model, mm below the top of the glass
GLASS_TO, DISPLAY_PCB_TO = 1.41, 2.61

GLB_MAX_MB = 50.0
LARGE_MESH = 20000  # triangles
# If a 3D model's file is too large, it is simplified, more with each of these steps: the share of
# triangles kept in the case, and in the boards.
GLB_RATIOS = ((1.0, 1.0), (0.5, 1.0), (0.5, 0.4), (0.35, 0.25), (0.25, 0.15))


# ------------------------------------------------------------------ materials
def find_node(tree, kind):
    return next((node for node in tree.nodes if node.type == kind), None)


def add_print_texture(tree, shader, scale, strength):
    """Give a material a fine, rough texture."""
    coordinates = tree.nodes.new('ShaderNodeTexCoord')
    noise = tree.nodes.new('ShaderNodeTexNoise')
    bump = tree.nodes.new('ShaderNodeBump')
    noise.inputs['Scale'].default_value = scale
    noise.inputs['Detail'].default_value = 6.0
    bump.inputs['Strength'].default_value = strength
    bump.inputs['Distance'].default_value = 0.0002
    tree.links.new(coordinates.outputs['Object'], noise.inputs['Vector'])
    tree.links.new(noise.outputs['Fac'], bump.inputs['Height'])
    tree.links.new(bump.outputs['Normal'], shader.inputs['Normal'])


def make_material(name, color, rough=0.5, metal=0.0, bump=None, emission=None, coat=0.0):
    """Make a material. bump: (scale, strength) of its texture. emission: (color, strength) of its
    glow.
    """
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    shader = find_node(material.node_tree, 'BSDF_PRINCIPLED')
    inputs = shader.inputs
    inputs['Base Color'].default_value = (*color, 1.0)
    inputs['Roughness'].default_value = rough
    inputs['Metallic'].default_value = metal
    if coat:
        inputs['Coat Weight'].default_value = coat
        inputs['Coat Roughness'].default_value = 0.05
    if emission:
        glow, strength = emission
        inputs['Emission Color'].default_value = (*glow, 1.0)
        inputs['Emission Strength'].default_value = strength
    if bump:
        add_print_texture(material.node_tree, shader, *bump)
    return material


RESIN = make_material('black resin', (0.02, 0.02, 0.02), 0.45, bump=(2500.0, 0.25))
CAP = make_material('PBT warm grey', (0.30, 0.28, 0.25), 0.55, bump=(4000.0, 0.15))
CAP_ACCENT = make_material('PBT accent', (0.62, 0.15, 0.05), 0.55, bump=(4000.0, 0.15))
HOUSING = make_material('switch housing', (0.035, 0.035, 0.04), 0.35)
STEM = make_material('switch stem', (0.55, 0.07, 0.04), 0.4)
PIN = make_material('gold pins', (0.9, 0.7, 0.35), 0.25, 1.0)
GLASS = make_material('display glass', (0.005, 0.005, 0.006), 0.04, coat=1.0)
DISPLAY_PCB = make_material('display pcb', (0.02, 0.12, 0.30), 0.5)
ALUMINIUM = make_material('anodised aluminium', (0.05, 0.05, 0.055), 0.35, 1.0)
STEEL = make_material('steel', (0.6, 0.6, 0.6), 0.3, 1.0)
DISPLAY_TEXT = make_material(
    'display text', (0.0, 0.0, 0.0), 0.5, emission=((0.85, 0.92, 1.0), 1.2)
)
FLOOR = make_material('studio floor', (0.22, 0.22, 0.22), 0.6)


def set_material(obj, material):
    obj.data.materials.clear()
    obj.data.materials.append(material)


def set_own_material(obj, material):
    """Give a material to one object, but not to others with the same mesh."""
    slot = obj.material_slots[0]
    slot.link = 'OBJECT'
    slot.material = material


def polish_gold(obj):
    """Make the gold parts of a board look like metal."""
    for slot in obj.material_slots:
        tree = slot.material and slot.material.node_tree
        shader = tree and find_node(tree, 'BSDF_PRINCIPLED')
        if shader:
            red, green, blue = shader.inputs['Base Color'].default_value[:3]
            if red > 0.3 and green > 0.12 and blue < 0.06:
                shader.inputs['Metallic'].default_value = 1.0
                shader.inputs['Roughness'].default_value = 0.3


# ------------------------------------------------------------------ loading
def add_object(name, data, collection):
    obj = bpy.data.objects.new(name, data)
    collection.objects.link(obj)
    return obj


def add_mesh(name, vertices, faces, collection, smooth_angle=None):
    """Edges up to smooth_angle (degrees) look smooth. None: no edges do."""
    mesh = bpy.data.meshes.new(name)
    corners = 3 * len(faces)
    mesh.vertices.add(len(vertices))
    mesh.vertices.foreach_set('co', np.asarray(vertices, np.float32).ravel())
    mesh.loops.add(corners)
    mesh.loops.foreach_set('vertex_index', np.asarray(faces, np.int32).ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set('loop_start', np.arange(0, corners, 3, dtype=np.int32))
    mesh.update()
    mesh.validate(clean_customdata=False)
    obj = add_object(name, mesh, collection)
    if smooth_angle is not None:
        mesh.shade_smooth()
        mesh.set_sharp_from_angle(angle=math.radians(smooth_angle))
    return obj


def share_vertices(triangles):
    """Triangles as vertices and faces, without the empty ones."""
    vertices, index = np.unique(triangles.reshape(-1, 3), axis=0, return_inverse=True)
    faces = index.reshape(-1, 3)
    a, b, c = faces.T
    return vertices, faces[(a != b) & (b != c) & (a != c)]


def read_3mf(path):
    """Read a 3MF file that odyssey.py wrote: vertices (mm) and faces."""
    with zipfile.ZipFile(path) as archive:
        model = archive.read('3D/3dmodel.model')
    vertices_start = model.index(b'<vertices>')
    triangles_start = model.index(b'<triangles>')
    triangles_end = model.index(b'</triangles>')
    attribute = rb'="([^"]+)"'
    vertices = re.findall(attribute, model[vertices_start:triangles_start])
    faces = re.findall(attribute, model[triangles_start:triangles_end])
    return np.array(vertices, float).reshape(-1, 3), np.array(faces, np.int64).reshape(-1, 3)


def load_3mf(name, path, collection):
    vertices, faces = read_3mf(path)
    return add_mesh(name, vertices * MM, faces, collection, 30)


def load_stl(name, path, collection, smooth_angle=30):
    vertices, faces = share_vertices(read_stl(path))
    return add_mesh(name, vertices * MM, faces, collection, smooth_angle)


def load_glb(path, collection, matrix):
    """Load the meshes of a GLB file and move them."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    bpy.context.view_layer.update()
    imported = [obj for obj in bpy.data.objects if obj not in before]
    for obj in imported:
        for other in list(obj.users_collection):
            other.objects.unlink(obj)
        collection.objects.link(obj)
    meshes = [obj for obj in imported if obj.type == 'MESH']
    for obj in meshes:
        world = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = matrix @ world
    for obj in imported:
        if obj.type != 'MESH':
            bpy.data.objects.remove(obj)
    for obj in meshes:
        polish_gold(obj)
    return meshes


# ------------------------------------------------------------------ display
def unit(v):
    return v / np.linalg.norm(v)


def paint_display(mesh, depth):
    """Colour the display: glass, board and pins, by depth below the top of the glass (mm)."""
    for material in (GLASS, DISPLAY_PCB, HOUSING):
        mesh.materials.append(material)
    material = np.where(depth < GLASS_TO, 0, np.where(depth < DISPLAY_PCB_TO, 1, 2))
    mesh.polygons.foreach_set('material_index', material.astype(np.int32))
    mesh.polygons.foreach_set('use_smooth', np.zeros(len(mesh.polygons), bool))


def load_display(collection, case_dir):
    """Load the display. Its property oled_frame says where the glass is: centre (mm), direction of
    the text, direction it faces.
    """
    path = os.path.join(case_dir, 'mocks', 'display_L.stl')
    obj = load_stl('display_L', path, collection, None)
    vertices = np.array([v.co[:] for v in obj.data.vertices]) / MM
    # the largest face that looks up is parallel to the glass
    top_face = max((p for p in obj.data.polygons if p.normal.z > 0.5), key=lambda p: p.area)
    normal = unit(np.array(top_face.normal, float).round(3))  # without the mesh's rounding noise
    top = (vertices @ normal).max()
    depth = [top - (vertices[list(p.vertices)] @ normal).mean() for p in obj.data.polygons]
    paint_display(obj.data, np.array(depth))

    corners = np.unique(vertices[np.abs(vertices @ normal - top) < 0.05].round(3), axis=0)
    centre = corners.mean(0)
    _, _, axes = np.linalg.svd(corners - centre)
    along = unit(axes[0] - (axes[0] @ normal) * normal)
    if along[1] > 0:  # the text runs to the front of the case
        along = -along
    obj['oled_frame'] = [float(x) for x in (*centre, *along, *normal)]
    return obj


def display_frame(display, outer=Matrix()):
    """The matrix of the glass: x along the text, z out of it. `outer` is applied on top."""
    frame = display['oled_frame']
    rotation = outer.to_3x3()
    x = (rotation @ Vector(frame[3:6])).normalized()
    z = (rotation @ Vector(frame[6:9])).normalized()
    # computed this way, the text is not mirrored on the mirrored half
    y = z.cross(x).normalized()
    matrix = Matrix((x, y, z)).transposed().to_4x4()
    matrix.translation = outer @ (Vector(frame[0:3]) * MM)
    return matrix


def add_display_text(collection, frame):
    """Put faint glowing text on the glass. It runs from the back of the case to the front."""
    objects = []
    # text, size (mm), position across the glass (mm)
    for text, size, across in (('ODYSSEY', 3.4, 0.6), ('BT1   87%', 1.6, -2.2)):
        curve = bpy.data.curves.new('oled_text', 'FONT')
        curve.body = text
        curve.size = size * MM
        curve.align_x = 'CENTER'
        curve.align_y = 'CENTER'
        obj = add_object('oled_text', curve, collection)
        curve.materials.append(DISPLAY_TEXT)
        obj.matrix_world = frame @ Matrix.Translation((0, across * MM, 0.03 * MM))
        objects.append(obj)
    return objects


# ------------------------------------------------------------------ the left half
def to_metres(rows):
    """A matrix in mm as a Blender matrix in metres."""
    matrix = Matrix([list(row) for row in rows])
    matrix.translation = matrix.translation * MM
    return matrix


def bounds(objects):
    corners = [
        obj.matrix_world @ Vector(corner)
        for obj in objects
        if obj.type == 'MESH'
        for corner in obj.bound_box
    ]
    corners = np.array(corners)
    return corners.min(0), corners.max(0)


def load_case(collection, case_dir):
    groups = {}
    for group in ('case', 'palm', 'cover_case', 'cover_palm'):
        name = group + '_L'
        obj = load_3mf(name, os.path.join(case_dir, name + '.3mf'), collection)
        set_material(obj, RESIN)
        groups[group] = [obj]
    return groups


def load_controller(collection, case_dir):
    """Load the controller board, the USB-C extender and the power switch."""
    pose = ctrl_pose(os.path.join(case_dir, 'mocks', 'controller_L.stl'))
    objects = load_glb(CONTROLLER_GLB, collection, to_metres(pose))
    for name, file_name, material in (
        ('usbc_plate', 'usbc_extender_plate.stl', ALUMINIUM),
        ('usbc_body', 'usbc_extender_body.stl', ALUMINIUM),
        ('usbc_screws', 'usbc_extender_screws.stl', STEEL),
        ('usbc_nuts', 'usbc_extender_nuts.stl', STEEL),
        ('slide_switch', 'slide_switch_L.stl', ALUMINIUM),
    ):
        obj = load_stl(name, os.path.join(COMPONENTS, file_name), collection)
        set_material(obj, material)
        objects.append(obj)
    return objects


def load_board(collection, board):
    """Load a bent board."""
    path = os.path.join(COMPONENTS, 'pcb_%s_L.glb' % board)
    return load_glb(path, collection, Matrix.Scale(MM, 4))


def take_mesh(obj):
    """Take the mesh out of an object and delete the object."""
    mesh = obj.data
    bpy.data.objects.remove(obj)
    return mesh


def load_switch_mesh(collection):
    """Load the switch and colour it by height."""
    path = os.path.join(COMPONENTS, 'switch.stl')
    mesh = take_mesh(load_stl('switch', path, collection, None))
    for material in (HOUSING, STEM, PIN):
        mesh.materials.append(material)
    height = [sum(mesh.vertices[v].co.z for v in p.vertices) / 3 for p in mesh.polygons]
    height = np.array(height)
    material = np.where(height > STEM_FROM * MM, 1, np.where(height < PINS_TO * MM, 2, 0))
    mesh.polygons.foreach_set('material_index', material.astype(np.int32))
    mesh.polygons.foreach_set('use_smooth', np.zeros(len(mesh.polygons), bool))
    return mesh


def load_cap_meshes(collection):
    """Load the keycaps, by key size."""
    meshes = {}
    for size, file_name in (
        ('1u', 'keycap.stl'),
        ('1.25u', 'keycap_1.25u.stl'),
        ('1.5u', 'keycap_1.5u.stl'),
    ):
        path = os.path.join(COMPONENTS, file_name)
        meshes[size] = take_mesh(load_stl('keycap_' + size, path, collection, 40))
        meshes[size].materials.append(CAP)
    return meshes


def add_keys(collection, with_switches):
    """Put a switch and a keycap on every key."""
    switch_mesh = load_switch_mesh(collection)
    cap_meshes = load_cap_meshes(collection)
    with open(KEY_FRAMES) as f:
        keys = json.load(f)['keys']
    with open(HOLDERS) as f:
        meta = json.load(f)
    floor_z = meta['floorZ'] - meta['lift']  # the height that is z = 0 in the case, with the keys lifted
    switches, caps = [], []
    for key in keys:
        frame = Matrix.Translation((0, 0, -floor_z * MM)) @ to_metres(key['matrix'])
        if with_switches:
            switch = add_object('switch_' + key['id'], switch_mesh, collection)
            switch.matrix_world = frame
            switches.append(switch)
        cap = add_object('cap_' + key['id'], cap_meshes[key['size']], collection)
        cap.matrix_world = frame
        caps.append(cap)
        if key['id'] in ACCENT_KEYS:
            set_own_material(cap, CAP_ACCENT)
    return {'switches': switches, 'caps': caps}


def explode_layers(groups):
    """How far each layer moves up or down, in metres."""
    heights = []
    for layer in EXPLODE_LAYERS:
        low, high = bounds([obj for group in layer for obj in groups[group]])
        heights.append((low[2], high[2]))
    fixed = next(i for i, layer in enumerate(EXPLODE_LAYERS) if 'case' in layer)
    dz = [0.0] * len(EXPLODE_LAYERS)
    for i in range(fixed - 1, -1, -1):  # the layers above
        top_below = heights[i + 1][1] + dz[i + 1]
        dz[i] = top_below + EXPLODE_GAP[i] * MM - heights[i][0]
    for i in range(fixed + 1, len(EXPLODE_LAYERS)):  # the layers below
        bottom_above = heights[i - 1][0] + dz[i - 1]
        dz[i] = bottom_above - EXPLODE_GAP[i - 1] * MM - heights[i][1]
    return dz


def explode(groups):
    """Move the parts apart for the exploded view."""
    dz = explode_layers(groups)
    named = ['%s %.1f' % ('+'.join(layer), z / MM) for layer, z in zip(EXPLODE_LAYERS, dz)]
    print('exploded view: gaps %s mm; layer z offsets %s' % (EXPLODE_GAP, ', '.join(named)))
    for layer, layer_z in zip(EXPLODE_LAYERS, dz):
        for group in layer:
            x, y, z = EXPLODE_XY.get(group, (0.0, 0.0, 0.0))
            move = Matrix.Translation((x * MM, y * MM, z * MM + layer_z))
            for obj in groups[group]:
                obj.matrix_world = move @ obj.matrix_world


def build_half(collection, case_dir, exploded=False):
    """Load the left half. Returns {group: [objects]}. The exploded view has no switches, as they
    would hide the boards.
    """
    groups = load_case(collection, case_dir)
    groups['ctrl'] = load_controller(collection, case_dir)
    groups['pcb_well'] = load_board(collection, 'well')
    groups['pcb_thumbs'] = load_board(collection, 'thumbs')
    if os.path.exists(os.path.join(case_dir, 'mocks', 'display_L.stl')):
        groups['display'] = [load_display(collection, case_dir)]
    else:  # a case without the display window
        groups['display'] = []
    groups.update(add_keys(collection, with_switches=not exploded))
    if exploded:
        bpy.context.view_layer.update()
        explode(groups)
    bpy.context.view_layer.update()
    return groups


# ------------------------------------------------------------------ studio
def aim(obj, location, target):
    """Place a camera or a light and point it at a target."""
    obj.location = location
    direction = Vector(target) - Vector(location)
    obj.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()


def sweep_profile(backdrop_y, radius, height):
    """The side view of the backdrop, as (y, z): a floor that curves up into a wall."""
    floor = [(y, 0.0) for y in np.linspace(-3.0, backdrop_y, 30)]
    curve = [
        (backdrop_y + radius * math.sin(a), radius - radius * math.cos(a))
        for a in np.linspace(0, math.pi / 2, 24)[1:]
    ]
    wall = [(backdrop_y + radius, z) for z in np.linspace(radius, height, 10)[1:]]
    return floor + curve + wall


def add_sweep(floor_z, backdrop_y, half_width=4.0):
    """Add the backdrop."""
    profile = sweep_profile(backdrop_y, radius=0.45, height=3.0)
    bm = bmesh.new()
    left = [bm.verts.new((-half_width, y, z)) for y, z in profile]
    right = [bm.verts.new((half_width, y, z)) for y, z in profile]
    for i in range(len(profile) - 1):
        bm.faces.new((left[i], right[i], right[i + 1], left[i + 1]))
    mesh = bpy.data.meshes.new('sweep')
    bm.to_mesh(mesh)
    bm.free()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    mesh.materials.append(FLOOR)
    sweep = add_object('sweep', mesh, bpy.context.scene.collection)
    sweep.location = (0, 0, floor_z)


def add_light(name, location, target, power, size, color=(1, 1, 1)):
    """Add a round light (W, m) that isn't itself visible."""
    light = bpy.data.lights.new(name, 'AREA')
    light.energy = power
    light.size = size
    light.color = color
    light.shape = 'DISK'
    obj = add_object(name, light, bpy.context.scene.collection)
    obj.visible_camera = False
    aim(obj, location, target)


def set_world():
    """Dim grey surroundings."""
    scene = bpy.context.scene
    if scene.world is None:
        scene.world = bpy.data.worlds.new('world')
    scene.world.use_nodes = True
    background = find_node(scene.world.node_tree, 'BACKGROUND')
    background.inputs['Color'].default_value = (0.05, 0.05, 0.05, 1)
    background.inputs['Strength'].default_value = 0.25


def build_studio(floor_z=0.0, backdrop_y=0.7, light_z=None):
    """Set up backdrop and lights. light_z: the height from which the lights are measured."""
    add_sweep(floor_z, backdrop_y)
    base = floor_z if light_z is None else light_z
    target = (0, 0, base + 0.03)
    add_light('key', (-0.55, -0.55, base + 0.75), target, 8.0, 0.6, (1.0, 0.97, 0.93))
    add_light('fill', (0.75, -0.35, base + 0.35), target, 2.0, 1.0, (0.92, 0.96, 1.0))
    add_light('rim', (0.15, 0.65, base + 0.55), target, 7.0, 0.5)
    add_light('top', (0, -0.05, base + 0.9), target, 1.5, 1.2)
    set_world()


def add_camera(location, target, lens, focus=None, fstop=None):
    """Add the camera. lens: mm. focus, fstop: blur what is not at this distance."""
    scene = bpy.context.scene
    data = bpy.data.cameras.new('cam')
    data.lens = lens
    data.clip_start = 0.005
    data.clip_end = 20
    camera = add_object('cam', data, scene.collection)
    scene.camera = camera
    aim(camera, location, target)
    if focus:
        data.dof.use_dof = True
        data.dof.focus_distance = (Vector(focus) - Vector(location)).length
        data.dof.aperture_fstop = fstop
    return camera


def set_up_cycles(samples):
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.render.threads_mode = 'AUTO'
    cycles = scene.cycles
    cycles.device = 'CPU'
    cycles.samples = samples
    cycles.use_adaptive_sampling = True
    cycles.adaptive_threshold = 0.02
    cycles.max_bounces = 8
    cycles.transparent_max_bounces = 8
    cycles.use_denoising = True
    try:
        cycles.denoiser = 'OPENIMAGEDENOISE'
    except TypeError:  # this Blender doesn't have it
        pass
    image = scene.render.image_settings
    image.file_format = 'PNG'
    image.color_mode = 'RGB'
    image.compression = 90
    try:
        scene.view_settings.view_transform = 'AgX'
        scene.view_settings.look = 'AgX - Medium High Contrast'
    except TypeError:  # this Blender has other colour settings
        pass


def set_resolution(args, aspect):
    width = min(args.width, PREVIEW_WIDTH) if args.preview else args.width
    render = bpy.context.scene.render
    render.resolution_x = width
    render.resolution_y = int(round(width / aspect))
    render.resolution_percentage = 100


def render_still(args, name):
    path = os.path.join(args.out, name)
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    print('wrote', path)


# ------------------------------------------------------------------ label anchors
def sample_vertices(obj):
    """Some of an object's vertices, in the world."""
    vertices = obj.data.vertices
    count = len(vertices)
    positions = np.zeros(count * 3, np.float32)
    vertices.foreach_get('co', positions)
    chosen = np.linspace(0, count - 1, min(count, ANCHOR_SAMPLES)).astype(int)
    positions = positions.reshape(-1, 3)[chosen]
    homogeneous = np.c_[positions, np.ones(len(positions))]
    return (homogeneous @ np.array(obj.matrix_world).T)[:, :3]


def visible_points(objects, camera):
    """Those points of a group that the camera can see, or that only the group itself hides."""
    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eye = camera.matrix_world.translation
    names = {obj.name for obj in objects}
    points = np.concatenate([sample_vertices(obj) for obj in objects if obj.type == 'MESH'])
    visible = []
    for point in points:
        ray = Vector(point) - eye
        distance = ray.length
        hit, location, _, _, hit_object, _ = scene.ray_cast(
            depsgraph, eye, ray.normalized(), distance=distance + 1e-4
        )
        if (
            not hit
            or hit_object.original.name in names
            or (location - eye).length > distance - 2e-4
        ):
            visible.append(point)
    return np.array(visible)


def label_anchor(objects, camera, label):
    """The leftmost, rightmost and middle point of a group in the picture, in pixels."""
    scene = bpy.context.scene
    width, height = scene.render.resolution_x, scene.render.resolution_y
    points = visible_points(objects, camera)
    image = np.array([world_to_camera_view(scene, camera, Vector(p))[:2] for p in points])
    image[:, 0] *= width
    image[:, 1] = (1 - image[:, 1]) * height
    return {
        'label': label,
        'left': image[np.argmin(image[:, 0])].tolist(),
        'right': image[np.argmax(image[:, 0])].tolist(),
        'centre': np.median(image, 0).tolist(),
        'size': [width, height],
        'visible': len(points),
    }


def write_anchors(groups, camera, path):
    bpy.context.view_layer.update()
    anchors = {
        g: label_anchor(groups[g], camera, label) for g, label in LABELS.items() if groups[g]
    }
    anchors['pcb_well']['side'] = 'R'  # on the left, its line would cross the palm rest
    with open(path, 'w') as f:
        json.dump(anchors, f, indent=1)


# ------------------------------------------------------------------ shots
def shoot_hero(args, half):
    """Both halves side by side."""
    scene = bpy.context.scene
    displays = build_half(half, args.case)['display']
    yaw = math.radians(7.0)
    left = (
        Matrix.Translation((-0.118, 0.012, 0))
        @ Matrix.Rotation(-yaw, 4, 'Z')
        @ Matrix.Translation((-0.010, 0.012, 0))
    )
    right = (
        Matrix.Translation((0.118, 0.012, 0))
        @ Matrix.Rotation(yaw, 4, 'Z')
        @ Matrix.Translation((0.010, 0.012, 0))
        @ Matrix.Scale(-1, 4, (1, 0, 0))
    )
    for name, pose in (('half_L', left), ('half_R', right)):
        instance = add_object(name, None, scene.collection)
        instance.instance_type = 'COLLECTION'
        instance.instance_collection = half
        instance.matrix_world = pose
        for display in displays:
            add_display_text(scene.collection, display_frame(display, pose))
    build_studio()

    # The camera looks at the middle of both halves, from 50 degrees above and 0.77 m away.
    (x0, y0, z0), (x1, y1, z1) = bounds(half.all_objects)
    box = [Vector((x, y, z)) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    corners = [pose @ corner for pose in (left, right) for corner in box]
    x = (min(v.x for v in corners) + max(v.x for v in corners)) / 2
    y = (min(v.y for v in corners) + max(v.y for v in corners)) / 2
    add_camera((x, y - 0.497, 0.589), (x, y, 0.0), 49)
    set_resolution(args, 16 / 9)
    render_still(args, 'hero.png')


def set_left_half(args, half):
    bpy.context.scene.collection.children.link(half)
    for display in build_half(half, args.case)['display']:
        add_display_text(bpy.context.scene.collection, display_frame(display))
    build_studio()


def shoot_three_quarter(args, half):
    set_left_half(args, half)
    add_camera((-0.30, -0.42, 0.33), (0.008, -0.01, 0.02), 62)
    set_resolution(args, 3 / 2)
    render_still(args, 'three_quarter_L.png')


def shoot_closeup(args, half):
    set_left_half(args, half)
    focus = (0.060, -0.010, 0.045)
    add_camera((0.27, -0.25, 0.25), (0.066, 0.005, 0.040), 85, focus, fstop=4.0)
    set_resolution(args, 3 / 2)
    render_still(args, 'closeup_L.png')


def shoot_exploded(args, half):
    scene = bpy.context.scene
    scene.collection.children.link(half)
    groups = build_half(half, args.case, exploded=True)
    for display in groups['display']:
        add_display_text(scene.collection, display_frame(display, display.matrix_world))
    low, high = bounds([obj for group in groups.values() for obj in group])
    build_studio(floor_z=low[2] - 0.02, backdrop_y=0.9, light_z=low[2] + 0.2)
    z = (low[2] + high[2]) / 2
    camera = add_camera((0.86, -0.60, z + 0.40), (0.016, -0.040, z - 0.035), 62)
    set_resolution(args, 4 / 5)
    write_anchors(groups, camera, os.path.join(args.out, 'exploded_L_anchors.json'))
    render_still(args, 'exploded_L.png')


# ------------------------------------------------------------------ GLB
def select_only(objects):
    bpy.ops.object.select_all(action='DESELECT')
    for obj in objects:
        obj.select_set(True)


def text_to_mesh(text):
    """Turn text into a mesh, as 3D files can't hold text."""
    select_only([text])
    bpy.context.view_layer.objects.active = text
    bpy.ops.object.convert(target='MESH')


def set_decimation(objects, ratio):
    for obj in objects:
        for modifier in list(obj.modifiers):
            obj.modifiers.remove(modifier)
        if ratio < 1.0:
            obj.modifiers.new('decimate', 'DECIMATE').ratio = ratio


def export_glb(objects, path):
    """Write a 3D model. Returns the file's size in MB."""
    select_only(objects)
    bpy.ops.export_scene.gltf(
        filepath=path,
        export_format='GLB',
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=False,
        export_cameras=False,
        export_lights=False,
    )
    return os.path.getsize(path) / 1e6


def export_half(half, groups, path):
    """Write a 3D model, and simplify it until the file is small enough."""
    boards = groups['pcb_well'] + groups['pcb_thumbs'] + groups['ctrl']
    large = [o for o in boards if o.type == 'MESH' and len(o.data.polygons) > LARGE_MESH]
    for case_ratio, board_ratio in GLB_RATIOS:
        set_decimation(groups['case'] + groups['palm'], case_ratio)
        set_decimation(large, board_ratio)
        size = export_glb(half.objects, path)
        print(
            'wrote %s: %.1f MB (decimate ratio: case / palm %.2f, large board meshes %.2f)'
            % (path, size, case_ratio, board_ratio)
        )
        if size <= GLB_MAX_MB:
            break


def write_glbs(args, half):
    bpy.context.scene.collection.children.link(half)
    for name, exploded in (('odyssey_assembled_L.glb', False), ('odyssey_exploded_L.glb', True)):
        for obj in list(half.objects):
            bpy.data.objects.remove(obj)
        groups = build_half(half, args.case, exploded)
        for display in groups['display']:
            for text in add_display_text(half, display_frame(display, display.matrix_world)):
                text_to_mesh(text)
        export_half(half, groups, os.path.join(args.out, name))


SHOTS = {
    'hero': shoot_hero,
    'three_quarter': shoot_three_quarter,
    'closeup': shoot_closeup,
    'exploded': shoot_exploded,
    'glb': write_glbs,
}


def parse_args():
    parser = argparse.ArgumentParser(prog='render.py')
    parser.add_argument('shot', choices=list(SHOTS))
    parser.add_argument('--out', default=os.path.join(REPO, 'out', 'render'))
    parser.add_argument(
        '--case',
        default=os.path.join(REPO, 'bin', 'case'),
        help='folder of the case parts (default: bin/case)',
    )
    parser.add_argument('--samples', type=int, default=192)
    parser.add_argument('--width', type=int, default=2400)
    parser.add_argument(
        '--preview', action='store_true', help='quick look: %d samples' % PREVIEW_SAMPLES
    )
    # the arguments before -- are Blender's
    own = sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []
    return parser.parse_args(own)


def main():
    args = parse_args()
    os.makedirs(args.out, exist_ok=True)
    for obj in list(bpy.data.objects):  # those that Blender starts with
        bpy.data.objects.remove(obj)
    set_up_cycles(PREVIEW_SAMPLES if args.preview else args.samples)
    SHOTS[args.shot](args, bpy.data.collections.new('half_L'))


main()
