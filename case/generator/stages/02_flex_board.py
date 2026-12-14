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
          S_NECKS, s_neck_solid         the necks that hang free as an S (pinky number row moved back), and
                                        their solids
          left_flat_pieces              the same of the left boards only
          local_to_flat, flat_to_local  points, by a key's pose
          piece_to_local                a key's flat polygon to local
          board_slab, board_box         solids given in a key's local coordinates
          island_of, polygons_of        helpers
          BOARD_THICKNESS, BOARD_HALF   board thickness, and half of it
          PCB_DIR                       the pcb folder
          SKIN_MIN, SKIN_BOARD_GAP      thinnest skin that may stay over a board; board clearance
          PARTS_DEPTH                   depth of the parts under the board
          bare_row, tuck_moves, thumb_back_edge, TUCK_*, SQUEEZE, HOOK_REACH, MAX_TUCK_OVERLAP
                                        the thumb board's rows and the upper row's way in (stage 14)
Stops:    if a board comes closer than SKIN_MIN to a plate of the other board's keys, or the thumb board's
          rows go into each other on the upper row's way in.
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
    # the well's are in the key layout's heights, the thumbs' in the case's before the keys were lifted
    heights = np.array([0.0, 0.0, (floor_z if board == 'well' else 0.0) - KEY_LIFT])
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


# ---------------------------------------------------------------- S-necks
# Where two keys of a column are far apart in height (layout.pinky_number_row_back), the neck between them is an S
# that hangs free between their islands. pcb/well/geom.py gives its middle line, `curve`: y and z in the local axes of
# its key A. It is no part of either key's rigid piece: s_neck_solid makes it, and stages 03 and 11 take it for the
# bend between the two.
S_NECKS = [joint for joint in well_layout['joints'] if 'curve' in joint]


def s_neck_strip(joint):
    """The flat strip of an S-neck, between the islands of its two keys."""
    a, b, half = joint['A'], joint['B'], joint['wid'] / 2
    y_a, y_b = island_of(well_layout, a).bounds[3], island_of(well_layout, b).bounds[1]
    ends = [local_to_flat(BOARD_KEYS[kid]['pose'], [(-half, y), (half, y)]) for kid, y in ((a, y_a), (b, y_b))]
    return MultiPoint(np.vstack(ends)).convex_hull


def s_neck_solid(joint, grow=0.0):
    """An S-neck in the world, grown by `grow` all round."""
    curve = np.asarray(joint['curve'], float)
    tangent = np.gradient(curve, axis=0)
    tangent /= np.linalg.norm(tangent, axis=1)[:, None]
    curve = np.r_[curve[:1] - grow * tangent[:1], curve, curve[-1:] + grow * tangent[-1:]]
    tangent = np.r_[tangent[:1], tangent, tangent[-1:]]
    normal = np.c_[-tangent[:, 1], tangent[:, 0]] * (BOARD_HALF + grow)
    ring = np.r_[curve - normal, (curve + normal)[::-1]]  # in (y, z): counter-clockwise
    half = joint['wid'] / 2 + grow
    solid = m3.Manifold.extrude(m3.CrossSection([ring]), 2 * half).translate([0, 0, -half])
    # the section's axes (y, z, x) to the key's local x, y, z
    return solid.transform([[0, 0, 1, 0], [1, 0, 0, 0], [0, 1, 0, 0]]).transform(BOARD_KEYS[joint['A']]['T'][:3, :4])


def without_s_necks(pieces):
    for joint in S_NECKS:
        strip = s_neck_strip(joint)
        for kid in (joint['A'], joint['B']):
            pieces[kid] = shapely.make_valid(pieces[kid].difference(strip))
    return pieces


left_flat_pieces = without_s_necks(layout_pieces(well_layout, thumb_layout))
right_flat_pieces = without_s_necks(right_pieces_in_left_layout()) if BOARD_UNION else {}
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


# ---------------------------------------------------------------- boards beside the other board's plates
# Each key's plate is part of the case, so it stays SKIN_MIN from the boards. The keys' own boards lie under
# their plates, but one board can pass beside a key of the other (the thumb board's zone behind U2 beside
# c6's plates): that only the key layout sets, so it is measured here, before anything is built.
def board_surface_points(kid, step=0.2):
    """Points on both faces and the edges of a key's piece of board, in the world."""
    region = piece_to_local(kid, flat_pieces[kid])
    x0, y0, x1, y1 = region.bounds
    grid = np.meshgrid(np.arange(x0, x1 + step, step), np.arange(y0, y1 + step, step))
    inside = shapely.contains_xy(region, grid[0].ravel(), grid[1].ravel())
    flat = [np.c_[grid[0].ravel()[inside], grid[1].ravel()[inside]]]
    for polygon in polygons_of(region):
        for ring in [polygon.exterior, *polygon.interiors]:
            flat.append(np.asarray(ring.segmentize(step / 2).coords, float))
    flat = np.vstack(flat)
    faces = [np.c_[flat, np.full(len(flat), z), np.ones(len(flat))] for z in (-BOARD_HALF, BOARD_HALF)]
    return (np.vstack(faces) @ BOARD_KEYS[kid]['T'].T)[:, :3]


def nearest_to_plate(key, points):
    """The distance from a key's plate (its 18 mm square, or longer for a longer key) to the nearest of the
    points, and that point in the key's axes."""
    local = (np.c_[points, np.ones(len(points))] @ np.linalg.inv(key['M']).T)[:, :3]
    half = np.array([9.0, 9.0 * key['u']])
    beyond = np.maximum(np.abs(local[:, :2]) - half, 0.0)
    distance = np.sqrt((beyond**2).sum(1) + local[:, 2] ** 2)
    nearest = int(np.argmin(distance))
    return distance[nearest], local[nearest]


def check_boards_beside_plates():
    """Stop if a board comes closer than SKIN_MIN to a plate of a key on the other board."""
    worst = (np.inf, None, None, None)
    for kid in BOARD_KEYS:
        points = board_surface_points(kid)
        for plate_kid, plate_key in KEY.items():
            if plate_kid in BOARD_KEYS and BOARD_KEYS[plate_kid]['board'] != BOARD_KEYS[kid]['board']:
                gap, where = nearest_to_plate(plate_key, points)
                if gap < worst[0]:
                    worst = (gap, kid, plate_kid, where)
    gap, kid, plate_kid, where = worst
    if gap < SKIN_MIN:
        # below the plate's plane, a lower board is farther from it
        way = 'more' if where[2] > 0 else 'less'
        sys.exit(
            'the board at %s comes %.2f mm from the plate of %s, case.skin_min is %.2f: set %s'
            ' layout.upper_thumb_tilt or layout.upper_thumb_height, a larger layout.thumb_distance, or a'
            ' smaller case.skin_min' % (kid, gap, plate_kid, SKIN_MIN, way)
        )


check_boards_beside_plates()


# ---------------------------------------------------------------- the upper thumb row's way in
# The thumb board's upper row goes in after the lower one, tilted and squeezed toward it, and turns up past the hooks
# (stage 14). Whether its rows then go into each other only the thumb keys' layout sets: that is measured here.
HOOK_REACH = setting('HOOK_REACH', 1.0)  # the hooks reach this far under the thumb board

PARTS_DEPTH = setting('FX_PARTS', 2.7)  # depth of the parts under the board

MAX_TUCK_OVERLAP = 0.5  # mm3 that may be in the way of the thumb board: thin enough to bend past
SQUEEZE = HOOK_REACH + 0.2  # how far the rows of keys are squeezed together

# The upper row's way in, as (how far its back edge is below its place, how far squeezed). At the first, the back
# edge is below the hooks.
TUCK_PATH = [(drop, 1) for drop in (4.5, 3.75, 3, 2.25, 1.5, 0.75)]
TUCK_PATH += [(0.75, 0.85), (0.75, 0.7), (0.75, 0.4), (0.6, 0.35), (0.45, 0.3), (0.3, 0.2), (0.15, 0.1), (0, 0)]
TUCK_HOOK_DROP = 0.75  # the back edge is this far below its place when it goes back over the hooks
TUCK_FRONT_DROPS = np.arange(0, 3.01, 0.25)  # its front edge may be this far below its place until then


def thumb_back_edge():
    """The straight back edge of the thumb board: x of its ends, and y, in U2's local coordinates.

    Only the part that the left and the right board share.
    """
    layouts = [thumb_layout] + ([right_thumb_layout] if BOARD_UNION else [])
    zones = [np.array(layout['zone']['poly']) for layout in layouts]
    y = max(zone[:, 1].max() for zone in zones)
    ends = [zone[zone[:, 1] > y - 0.01, 0] for zone in zones]
    return max(x.min() for x in ends), min(x.max() for x in ends), y


def stiff_piece(kid):
    """The part of a thumb board that moves with a key, in the key's local coordinates. Unlike flat_pieces, it
    doesn't include the arm, which bends, or the ends of other keys' lips.
    """
    polygons = []
    for layout in [thumb_layout] + ([right_thumb_layout] if BOARD_UNION else []):
        pose = layout['keys'][kid]['pose']
        for owner, owned in layout['owner']:
            if owner == kid:
                polygons += [Polygon(flat_to_local(pose, outer)) for outer, *_ in owned]
    return unary_union([polygon.buffer(0) for polygon in polygons])


def bare_row(kids):
    """The pieces of board under a row of thumb keys, and the parts on them, without clearance."""
    solids = []
    for kid in kids:
        solids.append(board_slab(kid, stiff_piece(kid), -BOARD_HALF, BOARD_HALF))
        island = Polygon(BOARD_KEYS[kid]['island'])
        solids.append(board_slab(kid, island.buffer(-0.5), -BOARD_HALF - PARTS_DEPTH, 0))
    return m3.Manifold.batch_boolean(solids, m3.OpType.Add)


def tilted_in(front, back, front_drop, back_drop, squeezed):
    """How the upper row moves from its place if its front and back edges (y in U2's axes) go down by these drops,
    and the row goes forward.
    """
    angle = np.arctan2(back_drop - front_drop, back - front)
    turn = trimesh.transformations.rotation_matrix(-angle, [1, 0, 0], [0, front, 0])
    shift = trimesh.transformations.translation_matrix([0, -squeezed, -front_drop])
    frame = BOARD_KEYS['U2']['T']
    return frame @ shift @ turn @ np.linalg.inv(frame)


def tuck_moves(front_drop):
    """The upper row's moves from its place on its way in, with its front edge at most front_drop below its place."""
    front, (_, _, back) = Polygon(BOARD_KEYS['U2']['island']).bounds[1], thumb_back_edge()
    moves = []
    for drop, squeezed in TUCK_PATH:
        front_now = front_drop * min(1.0, drop / TUCK_HOOK_DROP)
        moves.append(tilted_in(front, back, front_now, drop, SQUEEZE * squeezed)[:3, :4])
    return moves


def rows_in_each_other():
    """How much the upper row goes into the lower one on its way in, at most, by the best front drop (mm3)."""
    upper, lower = bare_row(('U2', 'U3')), bare_row(('N', 'T2', 'T3'))
    at_rest = (upper ^ lower).volume()
    return min(
        max((upper.transform(move) ^ lower).volume() - at_rest for move in tuck_moves(drop))
        for drop in TUCK_FRONT_DROPS
    )


thumb_rows_overlap = rows_in_each_other()
if thumb_rows_overlap > MAX_TUCK_OVERLAP:
    sys.exit(
        'the thumb board\'s upper row goes %.1f mm3 into its lower row on its way into the case: set'
        ' layout.upper_thumb_tilt, upper_thumb_height, thumb_curve and thumb_spacing closer to their defaults'
        % thumb_rows_overlap
    )
