"""Stage 20: measure the finished case, and draw pictures of the boards in it.

Prints the results to the build log, where case/checks/gates.py reads them: how far the boards are
from the case, how thick the case is, and whether the boards can be put in from below.

"Parts" here are the pieces of board with their sockets, the connectors, and the bends.
"""

import gc
import pickle

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import PathPatch
from matplotlib.path import Path as MPath
from scipy.cluster.hierarchy import fcluster, linkage

SOCKET_DEPTH = 1.85
SAMPLES_PER_PART = 4000


def free_memory():
    """Delete large solids that are no longer needed, to stay within 10 GB of memory."""
    unneeded = (
        'PARTS uncut_body palm hollow pieces solid_pieces kept finished finished_mesh rejoined voids'
        ' body_filled rejoined_filled open_interior hollows below_walls band_fill ear_fill'
    )
    for name in unneeded.split():
        globals().pop(name, None)
    gc.collect()


checks_start = time.time()
free_memory()
with open('/proc/self/status') as f:
    resident_kb = int([line for line in f if line.startswith('VmRSS')][0].split()[1])
print('rss before the flex checks %.1f GB' % (resident_kb / 1e6))


# ---------------------------------------------------------------- fold data
def dump_fold_data(folder):
    solids = {
        'shell': shell,
        'rflex': interior_cuts,
        'cflex': flex_room,
        'board': all_boards,
        'tabs': all_clips,
    }
    for name, solid in solids.items():
        mesh_from_solid(solid).export(os.path.join(folder, name + '.stl'))
    np.savez(
        os.path.join(folder, 'hf.npz'),
        XF=fine_x,
        YF=fine_y,
        TT=visible_top,
        ZI=interior_top,
        ZW=cut_limit_top,
    )
    keys = {
        kid: dict(T=key['T'], pose=key['pose'], board=key['board'])
        for kid, key in BOARD_KEYS.items()
    }
    fold = dict(
        FXK=keys,
        FLATP=left_flat_pieces,
        PCB_T=BOARD_THICKNESS,
        BP=controller_box,
        bz=(controller_box_z0, controller_box_z1),
    )
    with open(os.path.join(folder, 'fold.pkl'), 'wb') as f:
        pickle.dump(fold, f)


if SETTINGS.get('FLEXDUMP'):
    dump_fold_data(SETTINGS['FLEXDUMP'])


# ---------------------------------------------------------------- boards inside the case
MAX_BOARD_OVERLAP = 0.5  # mm3


def exact_board(kid, pieces):
    return board_slab(kid, piece_to_local(kid, pieces[kid]), -BOARD_HALF, BOARD_HALF)


def socket_under(kid, island, inset=0.3):
    """The space of a key's switch socket: simplified to its whole island."""
    region = Polygon(island).buffer(-inset)
    return board_slab(kid, region, -BOARD_HALF - SOCKET_DEPTH, -BOARD_HALF)


def overlap_with_case(pieces, layouts):
    """How much of one half's boards is inside the case, as volumes."""
    boards = m3.Manifold.batch_boolean([exact_board(kid, pieces) for kid in pieces], m3.OpType.Add)
    islands = {}
    for kid in pieces:
        layout = next(lay for lay in layouts if kid in lay['keys'])
        islands[kid] = island_of(layout, kid).exterior.coords
    sockets = m3.Manifold.batch_boolean(
        [socket_under(kid, island) for kid, island in islands.items()], m3.OpType.Add
    )
    return (body ^ boards).volume(), (
        ((boards + sockets) ^ body) - all_holders - all_clips
    ).volume()


def report_boards_in_case():
    overlap = overlap_with_case(left_flat_pieces, (well_layout, thumb_layout))
    print(
        'flex check: by side: left boards: exact board in the case %.3f mm3, board + sockets less holders'
        ' / clips %.3f mm3' % overlap
    )
    if overlap[1] > MAX_BOARD_OVERLAP:
        sys.exit(
            'the circuit boards do not fit: %.1f mm3 of them is inside the case. A smaller skin_min or keycap_height'
            ' makes room, and so does [layout] closer to the defaults.' % overlap[1]
        )
    if right_flat_pieces:
        print(
            'flex check: by side: right boards (mirrored, = in the right case): exact board in the case'
            ' %.3f mm3, board + sockets less holders / clips %.3f mm3'
            % overlap_with_case(right_flat_pieces, (right_well_layout, right_thumb_layout))
        )
    overlaps = [(kid, (body ^ exact_board(kid, flat_pieces)).volume()) for kid in flat_pieces]
    print(
        'flex check: exact board inside case material per key: '
        + ', '.join('%s %.2f mm3' % overlap for overlap in overlaps if overlap[1] > 0.005)
    )
    in_clearance = body ^ flex_room
    print(
        'flex check: clearance inside case material %.3f mm3 = clips %.3f (intentional: in the lips\''
        ' margin) + holders %.3f (intentional: the plate, 0.3 above the PCB) + kept skin (collisions,'
        ' below) %.3f; exact board inside case %.3f mm3'
        % (
            in_clearance.volume(),
            (in_clearance ^ all_clips).volume(),
            ((in_clearance - all_clips) ^ all_holders).volume(),
            ((in_clearance - all_clips) - all_holders).volume(),
            (body ^ all_boards).volume(),
        )
    )


def report_clips():
    print(
        'flex check: clips vs board (+%.2f) / parts / connectors %.3f mm3; clips vs other keys\' holders'
        ' H %.3f mm3; clearance vs holders H %.3f mm3'
        % (
            TAB_BOARD_GAP,
            (all_clips ^ clip_keep_out).volume(),
            (all_clips ^ all_holders).volume(),
            (flex_room ^ all_holders).volume(),
        )
    )
    for name, clip in clip_reports:
        if clip:
            print(
                '  clip %-9s at (%6.1f, %6.1f, %5.1f): volume %.1f mm3, ledge tip %.2f thick, fused'
                ' (overlap with the case) %.1f mm3'
                % (name, *clip['c'], clip['vol'], clip['t'], clip['embed'])
            )


report_boards_in_case()
report_clips()


# ---------------------------------------------------------------- samples of skin and case
def skin_samples():
    """Points on the visible surface."""
    points = [
        np.c_[
            fine_grid_x[in_outline_fine], fine_grid_y[in_outline_fine], visible_top[in_outline_fine]
        ]
    ]
    mid_x, mid_y = (fine_grid_x[:, :-1] + fine_grid_x[:, 1:]) / 2, (
        fine_grid_y[:-1, :] + fine_grid_y[1:, :]
    ) / 2
    for z0, z1, x, y in (
        (visible_top[:-1, :], visible_top[1:, :], fine_grid_x[:-1, :], mid_y),
        (visible_top[:, :-1], visible_top[:, 1:], mid_x, fine_grid_y[:, :-1]),
    ):
        step = np.abs(z0 - z1) > FINE_STEP
        low, high = np.minimum(z0, z1)[step], np.maximum(z0, z1)[step]
        for px, py, pz0, pz1 in zip(x[step], y[step], low, high):
            z = np.arange(pz0, pz1, FINE_STEP)
            points.append(np.c_[np.full(len(z), px), np.full(len(z), py), z])
    points = np.vstack(points)
    return points[points[:, 2] > 0.05]


skin = skin_samples()
skin_tree = cKDTree(skin)
print('flex check: skin (height field + steps) %d samples' % len(skin))
body_mesh = mesh_from_solid(body)
case_samples, _ = trimesh.sample.sample_surface_even(body_mesh, 600000, seed=5)


def case_samples_off_holders():
    """Points on the case that are not on a holder or a clip. Those are meant to be close to the
    boards.
    """
    points, _ = trimesh.sample.sample_surface(mesh_from_solid(all_holders + all_clips), 300000, seed=8)
    distance, _ = cKDTree(points).query(case_samples)
    return case_samples[distance > 0.1]


# ---------------------------------------------------------------- parts against the case
def gap_to_case(part, distances, ignored=()):
    """Distance from a part to the case. Negative if they overlap: then it is minus the shared
    volume.
    """
    inside = part ^ body
    for solid in ignored:
        inside = inside - solid
    volume = inside.volume()
    return -volume if volume > 0.005 else float(distances.min())


def sample_part(part):
    return trimesh.sample.sample_surface_even(mesh_from_solid(part), SAMPLES_PER_PART, seed=1)[0]


key_parts = {
    kid: exact_board(kid, flat_pieces) + socket_under(kid, BOARD_KEYS[kid]['island'])
    for kid in flat_pieces
}
connector_parts = [(name, room) for name, _, room in connector_rooms]
bend_parts = [('bend %s|%s' % (bend['a'], bend['b']), bend['m']) for bend in board_bends]
all_parts = list(key_parts.items()) + connector_parts + bend_parts


def report_conflicts():
    """Where the case is too close to a part, except for clips."""
    case_tree = cKDTree(case_samples)
    conflicts = []
    for name, part in all_parts:
        clearance = piece_rooms.get(name, part)  # for connectors and bends, the part includes its clearance
        overlap = (clearance ^ body) - all_clips
        skin_volume, holder_volume = (overlap - all_holders).volume(), (
            overlap ^ all_holders
        ).volume()
        if skin_volume >= 0.01 or holder_volume >= 0.01:
            points = sample_part(part)
            distances, _ = case_tree.query(points)
            gap = gap_to_case(part, distances)
            nearest = points[np.argmin(distances)]
            conflicts.append((name, skin_volume, holder_volume, gap, *nearest))
    print(
        'flex check: PCB CONFLICTS (case material inside the %.1f mm clearance of a board piece /'
        ' connector / bend; skin / holders kept, not carved): %d' % (FLEX_CLEARANCE, len(conflicts))
    )
    for conflict in sorted(conflicts, key=lambda c: c[3]):
        print(
            '  CONFLICT %-22s skin / walls %7.2f mm3, holders %6.2f mm3; exact board / socket to the'
            ' case %+.2f mm (negative: mm3 of it INSIDE the case) at (%.1f, %.1f, %.1f)' % conflict
        )


def report_part_gaps():
    """Distance of every part to the case's surface, and the parts that the case could not make room
    for.
    """
    case_tree = cKDTree(case_samples_off_holders())
    gaps, depths = [], []
    for name, part in all_parts:
        points = sample_part(part)
        to_case, _ = case_tree.query(points)
        to_skin, _ = skin_tree.query(points)
        gaps.append((name, gap_to_case(part, to_case, ignored=(all_holders, all_clips))))
        depths.append((name, float(to_skin.min()), *points[np.argmin(to_skin)]))
    tight = [gap for gap in sorted(gaps, key=lambda g: g[1]) if gap[1] < 1.0]
    print(
        'flex check: parts (board + socket / bend / connector) inside the case less holders / clips %.3f'
        ' mm3; min clearance to the skin / walls (not holders): %s'
        % (sum(-gap for _, gap in gaps if gap < 0), ', '.join('%s %+.2f' % gap for gap in tight))
    )
    needed = SKIN_MIN + SKIN_BOARD_GAP
    shallow = [depth for depth in depths if depth[1] < needed - 0.05]
    print(
        'flex check: SKIN_MIN conflicts (part closer than %.1f mm to the visible surface, skin kept'
        ' %.1f): %d' % (needed, SKIN_MIN, len(shallow))
    )
    for depth in sorted(shallow, key=lambda d: d[1]):
        print('  SKIN_MIN %-22s %.2f mm below the visible surface at (%.1f, %.1f, %.1f)' % depth)


report_conflicts()
report_part_gaps()


# ---------------------------------------------------------------- wall thickness
def grid_cells(points):
    """The grid row and column of some points."""
    row = np.clip(np.rint((points[:, 1] - fine_y[0]) / FINE_STEP).astype(int), 0, len(fine_y) - 1)
    column = np.clip(np.rint((points[:, 0] - fine_x[0]) / FINE_STEP).astype(int), 0, len(fine_x) - 1)
    return row, column


def inner_face_samples():
    """Points on the inside of the hollow case, but not on the holders."""
    cut = mesh_from_solid(interior_cuts)
    n = int(min(cut.area / 0.06, 2e6))
    cut_points, _ = trimesh.sample.sample_surface(cut, n, seed=6)
    distance, _ = cKDTree(cut_points).query(case_samples)
    on_cut = (distance < 0.12) & (case_samples[:, 2] > COVER_T + 0.05)
    homogeneous = np.c_[case_samples, np.ones(len(case_samples))]
    for key in KEYS:
        local = (homogeneous @ np.linalg.inv(key['M']).T)[:, :3]
        x, y = np.abs(local[:, 0]), np.abs(local[:, 1])
        on_cut &= ~(
            (x < 9 + HOLDER_WALL)
            & (y < 9 * key['u'] + HOLDER_WALL)
            & (local[:, 2] > HOLDER_WEB_Z - 0.1)
        )
    return case_samples[on_cut]


def is_in_thinned_zone(points):
    """Is this point where the skin is thinner, or near it?"""
    in_zone = is_near_thinned[grid_cells(points)]
    if in_zone.any():
        tree = cKDTree(points[in_zone])
        in_zone = in_zone | (tree.query(points, distance_upper_bound=1.0)[0] < 1.0)
    return in_zone


def report_thin_spots(points, thickness):
    """Log the places where the case is too thin, one line each."""
    order = np.argsort(thickness)[:2000]
    points, thickness = points[order], np.sort(thickness)[:2000]
    if len(points) > 1:
        cluster = fcluster(linkage(points, 'single'), 4.0, 'distance')
    else:
        cluster = np.array([1])
    for label in np.unique(cluster):
        members = cluster == label
        thinnest = points[members][np.argmin(thickness[members])]
        nearest = min(KEYS, key=lambda key: np.linalg.norm(key['M'][:2, 3] - thinnest[:2]))
        print(
            '  THIN %.2f mm at (%.1f, %.1f, %.1f) near %s, %d samples'
            % (thickness[members].min(), *thinnest, nearest['id'], members.sum())
        )


inner_points = inner_face_samples()
wall, _ = skin_tree.query(inner_points)
in_zone = is_in_thinned_zone(inner_points)
wall_elsewhere = wall[~in_zone].min()
thinned_area = is_skin_thinned.sum() * FINE_STEP * FINE_STEP
print(
    'flex check: min wall (new inner faces -> outer skin, %d samples): min %.2f mm, 1%% %.2f, 5%% %.2f,'
    ' median %.2f' % (len(wall), wall.min(), *np.percentile(wall, [1, 5, 50]))
)
print(
    'flex check: variable skin: min wall in the thinned zone (+ blend) %.2f mm (%d samples), elsewhere'
    ' %.2f mm (%d samples); plan area thinned below SKIN %.0f mm2'
    % (
        wall[in_zone].min() if in_zone.any() else np.nan,
        in_zone.sum(),
        wall_elsewhere,
        (~in_zone).sum(),
        thinned_area,
    )
)


def draw_skin_map(path):
    """Draw a map of how thick the case's top is."""
    interior = case_outline.buffer(-OUTER_WALL_T, join_style=1).difference(unary_union(plate_footprints))
    above_ledge = interior_top > COVER_T + LEDGE_HEIGHT + 0.5
    is_open = (
        in_outline_fine & shapely.contains_xy(interior, fine_grid_x, fine_grid_y) & above_ledge
    )
    thickness, _ = skin_tree.query(
        np.c_[fine_grid_x[is_open], fine_grid_y[is_open], interior_top[is_open]]
    )
    print(
        'flex check: skin map (interior top -> visible surface, %d cells): min %.2f mm, cells below SKIN'
        ' - 0.05: %.0f mm2'
        % (is_open.sum(), thickness.min(), (thickness < TOP_T - 0.05).sum() * FINE_STEP * FINE_STEP)
    )
    picture = np.full(fine_grid_x.shape, np.nan)
    picture[is_open] = thickness
    fig, ax = plt.subplots(figsize=(14, 15))
    extent = (fine_x[0], fine_x[-1], fine_y[0], fine_y[-1])
    image = ax.imshow(picture, origin='lower', extent=extent, cmap='turbo_r', vmin=1.0, vmax=3.2)
    label = 'skin thickness over the open interior: interior top -> visible surface, mm'
    fig.colorbar(image, ax=ax, shrink=0.6, label=label)
    ax.plot(*case_outline.exterior.xy, 'k', lw=1)
    for polygon in polygons_of(joined_opening):
        ax.plot(*polygon.exterior.xy, color='0.4', lw=0.6)
    ax.contour(fine_x, fine_y, is_skin_thinned.astype(float), [0.5], colors='m', linewidths=0.7)
    ax.set_aspect('equal')
    ax.set_title(
        'variable skin (top view): interior top min %.2f mm, inner faces min %.2f; thinned zone'
        ' (magenta) %.0f mm2 plan; elsewhere min wall %.2f'
        % (np.nanmin(picture), wall.min(), thinned_area, wall_elsewhere)
    )
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)
    print('  wrote', path)


output_folder = os.path.dirname(os.path.abspath(output_prefix))
if SETTINGS.get('SKINMAP', '1') != '0':
    default_path = os.path.join(output_folder, 'skin_map.png')
    draw_skin_map(os.path.expanduser(SETTINGS.get('SKINMAP_PNG', default_path)))
too_thin = (wall < SKIN_MIN - 0.05) | (~in_zone & (wall < min(TOP_T, OUTER_WALL_T) - 0.5))
if too_thin.any():
    report_thin_spots(inner_points[too_thin], wall[too_thin])


# ---------------------------------------------------------------- insertion
def report_reach():
    """Can every part be reached from the open bottom?"""
    under_top = prism(case_outline.buffer(-0.5, join_style=1), -1.0, 300) ^ height_field_solid(
        visible_top - 0.05, -1.0
    )
    pieces = [q for q in (under_top - body).decompose() if q.volume() > 0.01]
    open_pieces = [q for q in pieces if np.asarray(q.bounding_box())[2] < COVER_T - 0.5]
    open_void = mesh_from_solid(m3.Manifold.batch_boolean(open_pieces, m3.OpType.Add))
    targets = []
    for kid in flat_pieces:
        middle = piece_to_local(kid, flat_pieces[kid]).representative_point().coords[0]
        targets.append((kid, (BOARD_KEYS[kid]['T'] @ [*np.asarray(middle), 0, 1])[:3]))
    for c in connectors:
        centre = [c.x, c.y, -BOARD_HALF - c.height / 2, 1]
        targets.append((c.name, (BOARD_KEYS[c.kid]['T'] @ centre)[:3]))
    for name, hull in bend_parts:
        targets.append((name, np.asarray(hull.bounding_box()).reshape(2, 3).mean(0)))
    reached = open_void.contains(np.array([point for _, point in targets]))
    missing = [name for (name, _), is_reached in zip(targets, reached) if not is_reached]
    print(
        'flex check: void pieces %d (%d open to the bottom); board / bend / connector points reached from'
        ' the bottom opening: %d / %d%s'
        % (
            len(pieces),
            len(open_pieces),
            reached.sum(),
            len(targets),
            ' MISSING ' + ', '.join(missing) if missing else '',
        )
    )


report_reach()
print('flex checks %.1fs' % (time.time() - checks_start))


# ---------------------------------------------------------------- section pictures
UP = np.array([0, 0, 1.0])


def horizontal(direction):
    """A direction made horizontal, as a unit vector."""
    return np.array([direction[0], direction[1], 0]) / np.hypot(direction[0], direction[1])


def switch_solid(key):
    """The part of a switch below the plate: housing, pins, centre post."""

    def rod(x, y, height, radius, z, segments):
        cylinder = m3.Manifold.cylinder(height, radius, radius, segments)
        return cylinder.translate([x, y, z]).transform(key['M'][:3, :4])

    housing = m3.Manifold.cube([14, 14, 5.0]).translate([-7, -7, -5.0]).transform(key['M'][:3, :4])
    pins = rod(-3.81, 2.54, 3.3, 0.8, -8.3, 12), rod(2.54, 5.08, 3.3, 0.8, -8.3, 12)
    return housing + pins[0] + pins[1] + rod(0, 0, 3.0, 2.0, -8.0, 24)


def section_layers():
    """What the pictures show: (solid, fill colour, edge colour, opacity, drawing order)."""
    sockets = [socket_under(kid, BOARD_KEYS[kid]['island'], inset=1.0) for kid in flat_pieces]
    switches = [switch_solid(key) for key in KEYS]
    return (
        (body, '0.75', 'k', 1.0, 1),
        (flex_room, 'none', 'c', 1.0, 3),
        (all_boards, 'g', 'g', 1.0, 4),
        (m3.Manifold.batch_boolean(sockets, m3.OpType.Add), 'm', 'm', 0.8, 5),
        (m3.Manifold.batch_boolean(switches, m3.OpType.Add), 'none', 'b', 0.8, 5),
        (all_clips, 'r', 'r', 1.0, 6),
        (cover, '0.5', 'k', 0.6, 2),
    )


def draw_section(ax, layers, through, across, title, limits):
    """Draw a vertical cut through a point."""
    to_section = np.eye(4)
    to_section[:3, :3] = np.vstack([across, UP, np.cross(across, UP)])
    to_section[:3, 3] = -to_section[:3, :3] @ np.array([through[0], through[1], 0.0])
    for solid, fill, edge, opacity, order in layers:
        for polygon in solid.transform(to_section[:3, :4]).slice(0.0).to_polygons():
            if len(polygon) >= 3:
                path = MPath(np.r_[polygon, polygon[:1]], closed=True)
                ax.add_patch(PathPatch(path, fc=fill, ec=edge, lw=0.6, alpha=opacity, zorder=order))
    ax.set_xlim(*limits[0])
    ax.set_ylim(*limits[1])
    ax.set_aspect('equal')
    ax.set_title(title, fontsize=9)
    ax.grid(lw=0.2)


def draw_sections(path):
    layers = section_layers()
    lips = {lip.name: lip for lip in left_lips}
    thumb_lip, well_lip = lips['N front'], lips['c0r0 top']
    c2, c3, c4 = KEY['c2r2']['M'], KEY['c3r4']['M'], KEY['c4r2']['M']
    strip = (BOARD_KEYS['c3r4']['T'] @ [0, -27.8, 0, 1])[:3]
    lip_z = well_lip.centre[2]
    sections = (
        (
            c2[:3, 3],
            c2[:3, 1],
            'column c2 (W): section along the column, world z up (grey case, cyan flex clearance, green'
            ' PCB, magenta sockets, blue switch + pins, red clips, dark cover)',
            ((-75, 70), (-2, 60)),
        ),
        (
            c2[:3, 3],
            c2[:3, 0],
            'home row r2: section across the columns through c2r2',
            ((-105, 110), (-2, 75)),
        ),
        (
            strip,
            c3[:3, 0],
            'across the c3r4 connector strip (J2 header box left, J1 HDGC right), world z up',
            ((-50, 40), (-2, 45)),
        ),
        (
            c4[:3, 3],
            c4[:3, 1],
            'column c4 (R): top and bottom clips (red) under the lips',
            ((-75, 70), (-2, 60)),
        ),
        (
            thumb_lip.centre,
            thumb_lip.out,
            'thumb N along its length through the N front lip: front clip (red), the T-row slide room',
            ((-30, 15), (-2, 50)),
        ),
        (
            well_lip.centre,
            well_lip.out,
            'close-up: clip under the c0r0 top lip (section through the lip centre)',
            ((-12, 12), (lip_z - 12, lip_z + 12)),
        ),
    )
    fig, axes = plt.subplots(3, 2, figsize=(22, 26))
    for ax, (through, across, title, limits) in zip(axes.flat, sections):
        draw_section(ax, layers, through, horizontal(across), title, limits)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def depth_from_below(x, y):
    """Looking in from below with the cover off: the height of the case above each point."""
    inside = shapely.contains_xy(case_outline.buffer(-COVER_INSET), x, y)
    n = inside.sum()
    start = np.c_[x[inside], y[inside], np.full(n, COVER_T + 0.02)]
    hits, rays, _ = body_mesh.ray.intersects_location(
        start, np.tile([0, 0, 1.0], (n, 1)), multiple_hits=False
    )
    heights = np.full(n, np.nan)
    heights[rays] = hits[:, 2]
    depth = np.full(x.shape, np.nan)
    depth[inside] = heights
    return depth


def draw_bottom_view(path):
    xs, ys = np.arange(outline_x0 - 2, outline_x1 + 2, 0.75), np.arange(
        outline_y0 - 2, outline_y1 + 2, 0.75
    )
    fig, ax = plt.subplots(figsize=(14, 15))
    image = ax.imshow(
        depth_from_below(*np.meshgrid(xs, ys)),
        origin='lower',
        extent=(xs[0], xs[-1], ys[0], ys[-1]),
        cmap='viridis',
        vmin=0,
        vmax=45,
    )
    label = 'first case material above the cover plane (z 3), mm: how deep the underside is open (cover off)'
    fig.colorbar(image, ax=ax, shrink=0.6, label=label)
    channels = unary_union([plan for _, plan, _ in cable_channels])
    for region, colour in ((flex_plan, 'w'), (channels, 'orange'), (controller_box, 'r')):
        for polygon in polygons_of(region):
            ax.plot(*polygon.exterior.xy, color=colour, lw=0.8)
    for name, position in corner_ears:
        ax.add_patch(plt.Circle(position, POST_D / 2, fill=False, ec='red', lw=1.5))
        ax.text(position[0] + 5, position[1], name, color='red', fontsize=8)
    for _, clip in clip_reports:
        if clip:
            ax.plot(clip['c'][0], clip['c'][1], 'r^', ms=5)
    ax.plot(*case_outline.exterior.xy, 'k', lw=1)
    ax.set_aspect('equal')
    ax.set_title(
        'flexcav case from below (mirror of the desk view: x as in the model). white = flex clearance,'
        ' orange = FFC, red = posts / clips (^) / controller box'
    )
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


if SETTINGS.get('FLEXRENDER', '1') != '0':
    render_folder = os.path.expanduser(SETTINGS.get('RENDDIR', output_folder))
    os.makedirs(render_folder, exist_ok=True)
    draw_sections(os.path.join(render_folder, 'flexcav_sections.png'))
    draw_bottom_view(os.path.join(render_folder, 'flexcav_bottom.png'))
    print('renders written to', render_folder)
