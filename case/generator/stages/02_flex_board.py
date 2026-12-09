"""Stage 02: where the circuit boards lie in the case.

The boards of the keys are designed flat (pcb/well, pcb/thumbs) and then bent into the case: the
piece of board under each key ends up parallel to the key's plate. Three sets of coordinates:
  flat    the flat board
  local   on one key's piece, with z = 0 in the middle of the board's thickness
  world   in the case
A key's "pose" turns local into flat.

The right boards are not exact mirror images of the left ones, because the switch sockets can't be
mirrored. The case leaves room for both: its boards are the left ones merged with the mirrored right
ones. (The setting BOARD_UNION 0 leaves out the right ones.)

Takes:    KEY and the helpers of stage 00.
Provides: well_layout, thumb_layout     the left layouts
          right_well_layout, right_thumb_layout
                                        the right ones mirrored into the left frame (None without
                                        BOARD_UNION)
          BOARD_KEYS                    by key id: T (local to world), pose, island (local), board
                                        ('well' / 'thumb')
          flat_pieces                   by key id: its piece of board, flat
          left_flat_pieces              the same of the left boards only
          local_to_flat, flat_to_local  points, by a key's pose
          piece_to_local                a key's flat polygon to local
          board_slab, board_box         solids given in a key's local coordinates
          island_of, polygons_of        helpers
          BOARD_THICKNESS, BOARD_HALF   board thickness, and half of it
          PCB_DIR                       the pcb folder
          SKIN_MIN, SKIN_BOARD_GAP      thinnest skin that may stay over a board; board clearance
"""

import matplotlib.tri as mtri

PCB_DIR = SETTINGS.get('PCBDIR', os.path.join(HERE, '..', '..', 'pcb'))
BOARD_UNION = setting('BOARD_UNION', 1.0) > 0
SKIN_MIN = setting('SKIN_MIN', 1.2)
SKIN_BOARD_GAP = setting('SKIN_CLR', 0.5)
PIECE_GRID = 0.4  # the boards are divided among the keys in squares of this size


# ---------------------------------------------------------------- layouts
def load_layout(board, side):
    with open(os.path.join(PCB_DIR, board, 'layout_%s.json' % side)) as f:
        return json.load(f)


def mirror_x(points):
    """Points mirrored in x."""
    points = np.asarray(points, float)
    return (points * [-1.0, 1.0, 1.0][: points.shape[-1]]).tolist()


def mirror_key(key):
    angle, tx, ty = key['pose']
    mirrored = dict(key, pose=[-angle, -tx, ty])
    if 'island' in key:
        mirrored['island'] = mirror_x(key['island'])
    return mirrored


def mirror_layout(layout):
    """A right board's layout, mirrored."""
    mirrored = dict(layout)
    mirrored['outline'] = [mirror_x(ring) for ring in layout['outline']]
    mirrored['keys'] = {kid: mirror_key(key) for kid, key in layout['keys'].items()}
    if 'island' in layout:
        mirrored['island'] = mirror_x(layout['island'])
    if 'strip' in layout:
        strip = layout['strip']
        poly, spine = mirror_x(strip['poly']), mirror_x(strip['spine'])
        mirrored['strip'] = dict(strip, poly=poly, spine=spine)
    if 'zone' in layout:
        mirrored['zone'] = dict(layout['zone'], poly=mirror_x(layout['zone']['poly']))
    if 'owner' in layout:
        mirrored['owner'] = [
            (owner, [[mirror_x(ring) for ring in polygon] for polygon in polygons])
            for owner, polygons in layout['owner']
        ]
    mirrored['lips'] = [
        dict(lip, flat=mirror_x(lip['flat']), out=mirror_x(lip['out'])) for lip in layout['lips']
    ]
    return mirrored


well_layout, thumb_layout = load_layout('well', 'L'), load_layout('thumbs', 'L')
if BOARD_UNION:
    right_well_layout = mirror_layout(load_layout('well', 'R'))
    right_thumb_layout = mirror_layout(load_layout('thumbs', 'R'))
else:
    right_well_layout, right_thumb_layout = None, None
BOARD_THICKNESS = float(well_layout['pcb_t'])
BOARD_HALF = BOARD_THICKNESS / 2
BOARD_MID_Z = float(well_layout['z_mid'])  # height of the middle of the board, in a key's own axes


# ---------------------------------------------------------------- are they the boards of these keys?
def check_board(board, side):
    """Stop if a board was made for keys in other places, or can't be made."""
    layout = load_layout(board, side)
    mirror = np.array([-1.0 if side == 'R' else 1.0, 1.0, 1.0])
    heights = np.array([0.0, 0.0, floor_z if board == 'well' else 0.0])  # the well's are the key layout's
    for kid, key in layout['keys'].items():
        board_frame, key_matrix = np.asarray(key['M'], float)[:3], KEY[kid]['M'][:3]
        normal, place = key_matrix[:, 2], key_matrix[:, 3] + BOARD_MID_Z * key_matrix[:, 2]
        moved = np.abs(board_frame[:, 3] * mirror - heights - place).max()
        tilted = np.abs(board_frame[:, 2] * mirror - normal).max()
        if max(moved, tilted) > 0.005:
            sys.exit(
                'the boards in pcb/ were made for another key layout (key %s of pcb/%s, %s).'
                ' First run: python -m odyssey build pcb' % (kid, board, side)
            )
    if layout.get('problems'):
        sys.exit('the board pcb/%s (%s) cannot be made: %s' % (board, side, layout['problems'][0]))


for board in ('well', 'thumbs'):
    for side in 'LR':
        check_board(board, side)


# ---------------------------------------------------------------- coordinates
def flat_to_local(pose, points):
    angle, tx, ty = pose
    c, s = np.cos(angle), np.sin(angle)
    return (np.asarray(points, float) - [tx, ty]) @ np.array([[c, -s], [s, c]])


def local_to_flat(pose, points):
    angle, tx, ty = pose
    c, s = np.cos(angle), np.sin(angle)
    return np.asarray(points, float) @ np.array([[c, s], [-s, c]]) + [tx, ty]


def local_to_world(kid, layout_matrix):
    """The matrix from a key's local coordinates to the world.

    The board's axes are the key's own, but may be turned by 90, 180 or 270 degrees.
    """
    key_matrix = KEY[kid]['M']
    turn = (np.linalg.inv(key_matrix) @ np.asarray(layout_matrix, float))[:3, :3]
    if np.abs(turn - np.round(turn, 0)).max() < 0.02:
        turn = np.round(turn, 0)
    local = np.eye(4)
    local[:3, :3] = turn
    local[2, 3] = BOARD_MID_Z
    return key_matrix @ local


# ---------------------------------------------------------------- keys on the boards
def island_of(layout, kid):
    return Polygon(layout['keys'][kid].get('island', layout.get('island')))


def board_keys(layout, right_layout, board):
    """The keys of a board: each key's frame (T), place on the flat board (pose) and island.

    The case is made once and mirrored, so an island covers that of the left and of the right board.
    """
    keys = {}
    for kid, key in layout['keys'].items():
        islands = [island_of(layout, kid)]
        if right_layout:
            islands.append(island_of(right_layout, kid))
        island = orient(unary_union(islands).buffer(0), 1.0)
        keys[kid] = dict(
            T=local_to_world(kid, key['M']),
            pose=key['pose'],
            island=np.asarray(island.exterior.coords[:-1], float),
            board=board,
        )
    return keys


BOARD_KEYS = {
    **board_keys(well_layout, right_well_layout, 'well'),
    **board_keys(thumb_layout, right_thumb_layout, 'thumb'),
}


# ---------------------------------------------------------------- pieces of board
def polygons_of(region):
    if region.geom_type == 'Polygon':
        polygons = [region]
    else:
        polygons = [q for q in getattr(region, 'geoms', []) if q.geom_type == 'Polygon']
    return polygons


def stiff_regions(well, thumbs):
    """Parts of the boards that belong to one key even where another is nearer: those with the cable
    connectors. Returns them by key, for each board.
    """
    strip_key, zone_key = 'c3r4', 'U2'
    strip_pose, zone_pose = well['keys'][strip_key]['pose'], thumbs['keys'][zone_key]['pose']
    strip = [Polygon(local_to_flat(strip_pose, well['strip'][part])) for part in ('poly', 'spine')]
    zone = Polygon(local_to_flat(zone_pose, thumbs['zone']['poly']))
    return {strip_key: unary_union(strip)}, {zone_key: zone}


def board_pieces(layout, board, stiff):
    """Divide a board among its keys: each key gets the squares nearest to its island."""
    outline = Polygon(layout['outline'][0], layout['outline'][1:]).buffer(0)
    ids = [kid for kid in BOARD_KEYS if BOARD_KEYS[kid]['board'] == board]
    islands = [
        Polygon(local_to_flat(layout['keys'][kid]['pose'], BOARD_KEYS[kid]['island']))
        for kid in ids
    ]
    # cover the board with small squares, and give each to the nearest island
    g = PIECE_GRID
    x0, y0, x1, y1 = outline.bounds
    grid = np.meshgrid(np.arange(x0 - g, x1 + g, g), np.arange(y0 - g, y1 + g, g))
    x, y = grid[0].ravel(), grid[1].ravel()
    on_board = shapely.intersects_xy(outline.buffer(g), x, y)
    x, y = x[on_board], y[on_board]
    points = shapely.points(x, y)
    nearest = np.argmin(np.vstack([shapely.distance(island, points) for island in islands]), 0)
    taken = unary_union(list(stiff.values())).buffer(0.01)
    pieces = {}
    for i, kid in enumerate(ids):
        kx, ky = x[nearest == i], y[nearest == i]
        squares = shapely.box(kx - g / 2, ky - g / 2, kx + g / 2, ky + g / 2)
        piece = shapely.coverage_union_all(squares).intersection(outline).difference(taken)
        if kid in stiff:
            piece = unary_union([piece, stiff[kid].intersection(outline.buffer(0.01))])
        pieces[kid] = shapely.make_valid(piece.buffer(0))
    return pieces


def layout_pieces(well, thumbs):
    well_stiff, thumb_stiff = stiff_regions(well, thumbs)
    return {**board_pieces(well, 'well', well_stiff), **board_pieces(thumbs, 'thumb', thumb_stiff)}


def right_pieces_in_left_layout():
    """The pieces of the mirrored right boards, each moved to its key's place on the left board."""
    poses = {
        kid: lay['keys'][kid]['pose']
        for lay in (right_well_layout, right_thumb_layout)
        for kid in lay['keys']
    }

    def moved(kid, piece):
        left, right = BOARD_KEYS[kid]['pose'], poses[kid]
        return shapely.transform(piece, lambda P: local_to_flat(left, flat_to_local(right, P)))

    return {
        kid: moved(kid, piece)
        for kid, piece in layout_pieces(right_well_layout, right_thumb_layout).items()
    }


left_flat_pieces = layout_pieces(well_layout, thumb_layout)
right_flat_pieces = right_pieces_in_left_layout() if BOARD_UNION else {}
flat_pieces = {}
for kid, piece in left_flat_pieces.items():
    right_piece = [right_flat_pieces[kid]] if kid in right_flat_pieces else []
    flat_pieces[kid] = shapely.make_valid(unary_union([piece] + right_piece).buffer(0))


# ---------------------------------------------------------------- solids in local coordinates
def board_slab(kid, region, z0, z1):
    """A region on a key's piece of board as a solid in the world, between two local heights."""
    slabs = []
    for polygon in polygons_of(region):
        if polygon.area > 1e-3:
            polygon = orient(polygon, 1.0)
            rings = [polygon.exterior, *polygon.interiors]
            section = m3.CrossSection([np.asarray(ring.coords[:-1], float) for ring in rings])
            slabs.append(m3.Manifold.extrude(section, z1 - z0).translate([0, 0, z0]))
    if slabs:
        slab = m3.Manifold.batch_boolean(slabs, m3.OpType.Add)
        slab = slab.transform(BOARD_KEYS[kid]['T'][:3, :4])
    else:
        slab = m3.Manifold()
    return slab


def board_box(kid, cx, cy, width, depth, z0, z1):
    half_w, half_d = width / 2, depth / 2
    return board_slab(kid, shapely.box(cx - half_w, cy - half_d, cx + half_w, cy + half_d), z0, z1)


def piece_to_local(kid, piece):
    pose = BOARD_KEYS[kid]['pose']
    return shapely.transform(piece, lambda P: flat_to_local(pose, P))
