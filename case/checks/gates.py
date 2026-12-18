"""gates.py LOG CASE_STL STEPDUMP: test a case. Run by `python -m odyssey check case`.

Prints PASS or FAIL for each test (a "gate"), and a table of the steps between key columns. Exits
with 1 if a test fails.

LOG       the generator's output, out/case/build.log
CASE_STL  the case, out/case/left_case.stl
STEPDUMP  data about the steps, out/case/steps.pkl

Steps are explained in case/generator/stages/03_steps.py, and the data of a step in
09_well_floor.py. """

import os
import pickle
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

if __name__ == '__main__' and (len(sys.argv) < 4 or sys.argv[1].lower().endswith('.sc')):
    sys.path.insert(0, HERE)
    import solidcraft_gates

    default_sc = os.path.abspath(os.path.join(HERE, '..', '..', 'bin', 'case', 'odyssey_case.sc'))
    default_settings = os.path.abspath(os.path.join(HERE, '..', '..', 'out', 'case', 'settings.json'))
    sc_args = sys.argv[1:] if len(sys.argv) > 1 else (
        [default_sc, default_settings] if os.path.isfile(default_settings) else [default_sc]
    )
    solidcraft_gates.main(sc_args)
    sys.exit(0)

import numpy as np
import shapely
import trimesh
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.join(HERE, '..', 'generator'))
from step_profile import section_geometry, step_profile  # noqa: E402

MIN_WALL = 1.0  # mm
MIN_ANGLE = 5.0  # degrees: a triangle with a smaller angle is called a sliver
RIM_DEPTH = 1.5  # the rim is the top part of a step's face, this high
# To measure thickness, a ray goes from a face into the material until it comes out. If it comes out
# through a face that doesn't point roughly the other way, it has passed a solid edge, not a thin
# wall.
SOLID_EDGE_DOT = -0.5

# the standard case overlaps the boards by this much, at most
MAX_BOARD_IN_CASE = {'c1r0': 1.10, 'c4r0': 0.09}  # mm3
MAX_PARTS_IN_CASE = 1.198  # mm3
MAX_SKIN_MIN_CONFLICTS = 4
MAX_TUCK_OVERLAP = 0.01  # mm3


class Gates:
    """Prints the tests' results and counts the failed ones."""

    failed = 0

    def check(self, name, ok, info):
        if not ok:
            self.failed += 1
        print('%-4s  %-52s %s' % ('PASS' if ok else 'FAIL', name, info))


# ---------------------------------------------------------------- gates on the build log
def number_in(log, pattern, cast=float):
    match = re.search(pattern, log)
    return cast(match.group(1)) if match else None


def check_parts(gates, log):
    for part in ('case', 'palm', 'cover_case', 'cover_palm'):
        match = re.search(r'\n  %s\s+status (\S+), solids (\d+)' % part, log)
        ok = bool(match) and match.groups() == ('Error.NoError', '1')
        info = match.group(0).strip() if match else 'missing'
        gates.check('%s: NoError, one solid' % part, ok, info)


def check_keycap_space(gates, log):
    above_plate = r'material inside keycap footprints above plate \+ 1.0: ([\d.]+)'
    for name, pattern in (
        ('keycap space 0.000', r'case material inside keycap space: ([\d.]+)'),
        ('strict footprint (plate + 1.0) 0.000', 'case ' + above_plate),
        ('palm strict footprint 0.000', 'palm ' + above_plate),
    ):
        volume = number_in(log, pattern)
        gates.check(name, volume == 0.0, '%s mm3' % volume)


def check_boards(gates, log):
    match = re.search(r'exact board inside case material per key: (.*)', log)
    found = re.findall(r'(\S+) ([\d.]+) mm3', match.group(1)) if match else []
    volumes = {key: float(volume) for key, volume in found}
    gates.check(
        'exact board in case per key <= now (c1r0 1.10, c4r0 0.09)',
        bool(match) and all(v <= MAX_BOARD_IN_CASE.get(key, 0.005) + 1e-9 for key, v in volumes.items()),
        ', '.join('%s %.2f' % item for item in volumes.items()) or 'none',
    )
    parts = number_in(log, r'inside the case less holders / clips ([\d.]+) mm3')
    gates.check(
        'parts in case total <= now (1.198)',
        parts is not None and parts <= MAX_PARTS_IN_CASE,
        '%s mm3' % parts,
    )


def check_thumb_hooks(gates, log):
    found = re.search(r'thumb tuck: .* at most ([\d.]+) mm3 in the case, (-?[\d.]+) mm3 more', log)
    ok = bool(found) and all(float(volume) <= MAX_TUCK_OVERLAP for volume in found.groups())
    gates.check('thumb board goes in past its hooks', ok, found.group(0) if found else 'missing')


def check_skin(gates, log):
    conflicts = number_in(log, r'SKIN_MIN conflicts \(.*?\): (\d+)', int)
    lines = [line.strip() for line in log.split('\n')]
    details = '; '.join(line for line in lines if line.startswith('SKIN_MIN '))
    gates.check(
        'SKIN_MIN conflicts <= now (4)',
        conflicts is not None and conflicts <= MAX_SKIN_MIN_CONFLICTS,
        '%s :: %s' % (conflicts, details),
    )
    wall = number_in(log, r'min wall \(new inner faces -> outer skin, \d+ samples\): min ([\d.]+)')
    gates.check(
        'no thin sheet < 1.0 (skin, whole case)',
        wall is not None and wall >= MIN_WALL,
        'min wall %s mm' % wall,
    )
    match = re.search(
        r'shell wall vs openM: max deviation ([\d.]+) mm, faces kept EPSW ([\d.]+)', log
    )
    ok = bool(match) and float(match.group(1)) < float(match.group(2))
    gates.check('shell deviation < EPSW', ok, match.group(0) if match else 'missing')


def check_reach(gates, log):
    match = re.search(
        r'board / bend / connector points reached from the bottom opening: (\d+) / (\d+)', log
    )
    reached, wanted = match.groups() if match else (None, None)
    ok = bool(match) and reached == wanted
    gates.check('every board / bend reachable', ok, '%s / %s' % (reached, wanted))


def check_fit(gates, log):
    """The fit check of the stages (case/generator/fit.py): it ran, and every pair is clear."""
    summary = re.search(r'fit check: (\d+) pairs, (\d+) failed', log)
    failed = [line.strip() for line in log.split('\n') if line.startswith('fit: ') and line.endswith(' FAIL')]
    ok = bool(summary) and summary.group(2) == '0' and not failed
    info = '; '.join(failed) or (summary.group(0) if summary else 'missing')
    gates.check('part fit: every pair clear', ok, info)


def check_log(gates, log):
    print('== build log gates')
    check_parts(gates, log)
    check_keycap_space(gates, log)
    check_boards(gates, log)
    check_thumb_hooks(gates, log)
    check_skin(gates, log)
    check_reach(gates, log)
    check_fit(gates, log)


# ---------------------------------------------------------------- the case's mesh
class CaseMesh:
    """The case's triangles: corners, centres, normals and areas."""

    def __init__(self, path):
        mesh = trimesh.load(path, process=False)
        mesh.merge_vertices(digits_vertex=5)
        self.vertices, self.faces = np.asarray(mesh.vertices), np.asarray(mesh.faces)
        self.corners = self.vertices[self.faces]
        self.centres = self.corners.mean(1)
        edge1 = self.corners[:, 1] - self.corners[:, 0]
        edge2 = self.corners[:, 2] - self.corners[:, 0]
        self.normals = np.cross(edge1, edge2)
        self.areas = np.linalg.norm(self.normals, axis=1) / 2
        self.normals /= np.maximum(2 * self.areas, 1e-15)[:, None]

    def report_edges(self):
        f = self.faces
        edges = np.sort(np.r_[f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]], 1)
        edge_ids = edges[:, 0].astype(np.int64) * len(self.vertices) + edges[:, 1]
        _, uses = np.unique(edge_ids, return_counts=True)
        print(
            'info  STL edge valence after a 1e-5 merge (float32 STL; solidity is the NoError / one-solid'
            ' gate): %d edges, %d not 2-valent' % (len(uses), (uses != 2).sum())
        )

    def part(self, faces):
        return trimesh.Trimesh(self.vertices, self.faces[faces], process=False)

    def faces_within(self, low, high, among=slice(None)):
        """Which faces are in a box."""
        centres = self.centres[among]
        return np.all((centres >= low) & (centres <= high), 1)


def smallest_angles(corners):
    """The smallest angle of each triangle, in degrees."""
    a = np.linalg.norm(corners[:, 1] - corners[:, 2], axis=1)
    b = np.linalg.norm(corners[:, 0] - corners[:, 2], axis=1)
    c = np.linalg.norm(corners[:, 0] - corners[:, 1], axis=1)
    short, middle, long = np.sort(np.c_[a, b, c], 1).T
    cosine = (middle**2 + long**2 - short**2) / np.maximum(2 * middle * long, 1e-15)
    return np.degrees(np.arccos(np.clip(cosine, -1, 1)))


# ---------------------------------------------------------------- steps
def geometry_at(step, stations=slice(None)):
    names = ('zH0', 'gH', 'zLw', 'gL', 'w', 'st', 'lam')
    return section_geometry(*(step[name][stations] for name in names))


def step_name(step):
    return 'c%d|c%d' % (step['hi'], step['lo'])


def nearest_stations(step, xy):
    """The station nearest to each point."""
    used = np.nonzero(step['valid'])[0]
    return used[cKDTree(step['P'][used]).query(xy)[1]]


class StepSurface:
    """The visible faces of one step.

    faces        their indices
    from_high    their distance from the high plate
    to_low       their distance from the low plate's edge
    deviations   how far all faces nearby are from the step's intended shape
    """

    def __init__(self, step, mesh, zone_faces):
        self.step = step
        centres, normals = mesh.centres[zone_faces], mesh.normals[zone_faces]
        station = nearest_stations(step, centres[:, :2])
        offset = centres[:, :2] - step['P'][station]
        s = (offset * step['N'][station]).sum(1)
        along = np.abs((offset * step['D'][station]).sum(1))
        to_low = step['w'][station] - s
        in_section = (along < 0.06) & (s > step['s0'][station] - 0.05)
        in_section &= s < step['w'][station] - 0.02
        slope = step_profile(step, s + 0.01, station) - step_profile(step, s - 0.01, station)
        slope = slope / 0.02
        height = np.abs(centres[:, 2] - step_profile(step, s, station))
        distance = height / np.sqrt(1 + slope**2)
        looks_up = normals[:, 2] > -0.2
        on = in_section & (distance < 0.05) & looks_up
        self.faces, self.from_high, self.to_low = zone_faces[on], s[on], to_low[on]
        self.deviations = distance[in_section & (distance < 0.3) & looks_up]


def check_overlaps(gates, mesh, visible, zone_faces):
    """Test that no two faces of a step lie on top of each other."""
    tree = cKDTree(mesh.centres[zone_faces])
    near = tree.query_ball_point(mesh.centres[visible], 0.005)
    pairs = [
        (face, zone_faces[j]) for face, js in zip(visible, near) for j in js if zone_faces[j] != face
    ]
    pairs = np.array(pairs, int).reshape(-1, 2)
    a, b = mesh.faces[pairs[:, 0]], mesh.faces[pairs[:, 1]]
    shared = (a[:, :, None] == b[:, None, :]).any(2).sum(1)
    pairs = pairs[shared == 0]
    dots = np.abs((mesh.normals[pairs[:, 0]] * mesh.normals[pairs[:, 1]]).sum(1))
    overlapping = pairs[dots > 0.99]
    gates.check(
        '0 coincident / overlapping face pairs (visible step surface)',
        len(overlapping) == 0,
        '%d pairs (%d faces checked)' % (len(overlapping), len(visible)),
    )
    if len(overlapping):
        places = ['(%.2f %.2f %.2f)' % tuple(mesh.centres[face]) for face, _ in overlapping[:6]]
        print('      coincident at: ' + '; '.join(places))


def check_slivers(gates, mesh, surfaces, visible):
    """Test for slivers on the steps. Returns them."""
    angles = np.full(len(mesh.faces), 90.0)
    angles[visible] = smallest_angles(mesh.corners[visible])
    for surface in surfaces:
        areas = mesh.areas[surface.faces]
        is_sliver = angles[surface.faces] < MIN_ANGLE
        at_high = is_sliver & (surface.from_high < 0.2)
        at_low = is_sliver & (surface.to_low < 0.2)
        elsewhere = is_sliver & ~at_high & ~at_low
        shares = [
            100 * areas[k].sum() / areas.sum() for k in (is_sliver, at_high, at_low, elsewhere)
        ]
        print(
            '      c%d step slivers: %.2f%% of its area (at the high plate edge %.2f%%, at the low plate'
            ' edge %.2f%%, on the profile %.2f%%)' % (surface.step['hi'], *shares)
        )
    slivers = visible[angles[visible] < MIN_ANGLE]
    share = mesh.areas[slivers].sum() / mesh.areas[visible].sum()
    gates.check(
        'no sliver faces in step zones (min angle > 5 deg, area-weighted < 1%)',
        share < 0.01,
        '%d of %d faces below 5 deg, %.2f%% of the area; min angle %.2f deg'
        % (len(slivers), len(visible), 100 * share, angles[visible].min()),
    )
    return slivers


def face_turns(step, mesh, visible, tree):
    """How much a step's face turns every 0.5 mm along it, as (degrees, place)."""
    stations = np.nonzero(step['valid'] & (np.abs(step['lam'] - step['lam0']) < 1e-6))[0][::5]
    top_z, foot_z = geometry_at(step, stations)[:2]
    lean, n = step['lam'][stations], step['N'][stations]
    expected = np.c_[n, lean[:, None]] / np.sqrt(1 + lean**2)[:, None]
    middle_z = 0.5 * (top_z + foot_z)
    s = step['st'][stations] + lean * (top_z - middle_z)
    places = np.c_[step['P'][stations] + s[:, None] * n, middle_z]
    is_tall = (top_z - foot_z) - step['rT'][stations] - step['rB'][stations] > 0.6

    def mean_normal(place, normal):
        near = [visible[i] for i in tree.query_ball_point(place, 0.25)]
        near = [face for face in near if mesh.normals[face] @ normal > np.cos(np.radians(30))]
        mean = None
        if near:
            mean = (mesh.normals[near] * mesh.areas[near, None]).sum(0)
            mean = mean / max(np.linalg.norm(mean), 1e-12)
        return mean

    normals = [
        mean_normal(place, normal) if tall else None
        for place, normal, tall in zip(places, expected, is_tall)
    ]
    return [
        (np.degrees(np.arccos(np.clip(a @ b, -1, 1))), place)
        for a, b, place in zip(normals[:-1], normals[1:], places[1:])
        if a is not None and b is not None
    ]


def check_smoothness(gates, mesh, steps, visible):
    tree = cKDTree(mesh.centres[visible])
    ok, reports = True, []
    for step in steps:
        turns = face_turns(step, mesh, visible, tree)
        for turn, place in sorted(turns, key=lambda t: -t[0])[:3]:
            if turn > 3:
                print('      turn %.1f deg at (%.1f %.1f %.1f) %s' % (turn, *place, step_name(step)))
        degrees = [turn for turn, _ in turns]
        worst, typical = (max(degrees), np.percentile(degrees, 99)) if turns else (np.nan, np.nan)
        ok &= not turns or worst <= 3.0
        reports.append(
            '%s max %.2f (99%% %.2f, %d steps)' % (step_name(step), worst, typical, len(turns))
        )
    gates.check(
        'smooth along every step: face normal turns <= 3 deg per 0.5 mm', ok, ', '.join(reports)
    )


def check_deviation(gates, surfaces):
    deviations = np.concatenate([surface.deviations for surface in surfaces])
    usual = np.percentile(deviations, 99)
    gates.check(
        'built step surface follows the profile (dev < 0.05)',
        usual < 0.05,
        'median %.4f, 99%% %.4f, max %.3f mm' % (np.median(deviations), usual, deviations.max()),
    )


# ---------------------------------------------------------------- thickness behind the steps
def thickness(mesh, faces, surrounding, missed):
    """How thick the material behind each face is. `missed` where the ray doesn't come out, inf
    where it passed a solid edge. Also returns which did that, and their distances.
    """
    start = mesh.centres[faces] - mesh.normals[faces] * 1e-3
    hits, rays, hit_faces = surrounding.ray.intersects_location(
        start, -mesh.normals[faces], multiple_hits=False
    )
    result = np.full(len(faces), missed)
    if len(rays):
        distance = np.linalg.norm(hits - start[rays], axis=1)
        dots = (mesh.normals[faces[rays]] * surrounding.face_normals[hit_faces]).sum(1)
        through_edge = dots > SOLID_EDGE_DOT
        result[rays] = np.where(through_edge, np.inf, distance)
        edge_distances = distance[through_edge]
    else:
        edge_distances = np.zeros(0)
    return result, edge_distances


def on_rim(mesh, surfaces, faces):
    """Which faces belong to the rim of a step."""
    rim = np.zeros(len(faces), bool)
    for surface in surfaces:
        station = nearest_stations(surface.step, mesh.centres[faces, :2])
        top_z = geometry_at(surface.step, station)[0]
        in_depth = mesh.centres[faces, 2] > top_z - RIM_DEPTH
        rim |= np.isin(faces, surface.faces) & in_depth
    return rim


def check_sampled_thickness(gates, mesh, surfaces, visible, step_mesh):
    """Test the thickness at 6000 faces."""
    chosen = np.random.default_rng(1).choice(len(visible), min(len(visible), 6000), replace=False)
    sampled = visible[chosen]
    wall, edge_distances = thickness(mesh, sampled, step_mesh, np.nan)
    print(
        'info  sampled step faces exiting through a >= 60 deg convex corner (not a sheet): %d'
        % len(edge_distances)
    )
    rim = wall[on_rim(mesh, surfaces, sampled)]
    if len(rim):
        ok = np.nanmin(rim) >= MIN_WALL
        info = 'min %.2f mm (%d samples), 1%% %.2f' % (
            np.nanmin(rim),
            len(rim),
            np.nanpercentile(rim, 1),
        )
    else:
        ok, info = False, 'no samples'
    gates.check('rim >= 1.0 mm (top 1.5 mm of every step)', ok, info)
    thinnest = np.nanmin(wall)
    gates.check(
        'no thin sheets < 1.0 mm (step zones)',
        thinnest >= MIN_WALL,
        'min %.2f mm (%d samples), 1%% %.2f; misses %d'
        % (thinnest, np.isfinite(wall).sum(), np.nanpercentile(wall, 1), np.isnan(wall).sum()),
    )
    if thinnest < MIN_WALL:
        thin = np.nonzero(wall < MIN_WALL)[0]
        thin = thin[np.argsort(wall[thin])][:8]
        places = ['(%.1f %.1f %.1f) %.2f' % (*mesh.centres[sampled[i]], wall[i]) for i in thin]
        print('      thin at: ' + '; '.join(places))


def thickness_by_tiles(mesh, visible, step_faces):
    """How thick the material behind every visible face is, up to 1.3 mm (inf: thicker). It is fast,
    as it compares each small area only with what is near it. Also returns how many seem thin only
    because of a solid edge.
    """
    tile_size, reach = 2.0, 1.3
    wall = np.full(len(visible), np.inf)
    thin_at_edge = 0
    tiles = np.floor(mesh.centres[visible] / tile_size).astype(np.int64)
    _, tile_of = np.unique(tiles, axis=0, return_inverse=True)
    tile_of = tile_of.ravel()
    for tile in range(tile_of.max() + 1):
        members = np.nonzero(tile_of == tile)[0]
        faces = visible[members]
        low, high = mesh.centres[faces].min(0) - reach, mesh.centres[faces].max(0) + reach
        around = step_faces[mesh.faces_within(low, high, step_faces)]
        wall[members], edge_distances = thickness(mesh, faces, mesh.part(around), np.inf)
        thin_at_edge += int((edge_distances < MIN_WALL).sum())
    return wall, thin_at_edge


def report_thin_clusters(mesh, visible, wall):
    thin = np.nonzero(wall < MIN_WALL)[0]
    cells = np.round(mesh.centres[visible[thin]] / 1.0).astype(int)
    _, cell_of = np.unique(cells, axis=0, return_inverse=True)
    cell_of = cell_of.ravel()
    for cell in range(cell_of.max() + 1):
        members = thin[cell_of == cell]
        worst = members[np.argmin(wall[members])]
        face = visible[worst]
        print(
            '      thin (all) cluster: %3d faces near (%.2f %.2f %.2f), min %.2f (face area %.1e)'
            % (len(members), *mesh.centres[face], wall[worst], mesh.areas[face])
        )


def check_all_thickness(gates, mesh, surfaces, visible, step_faces):
    wall, thin_at_edge = thickness_by_tiles(mesh, visible, step_faces)
    print(
        'info  ALL step faces reading < 1.0 through a >= 60 deg convex corner (a solid edge, not a sheet;'
        ' not counted): %d' % thin_at_edge
    )
    rim = wall[on_rim(mesh, surfaces, visible)]
    gates.check(
        'rim >= 1.0 mm, ALL faces (top 1.5 mm of every step)',
        rim.min() >= MIN_WALL,
        'min %.2f mm (%d faces)' % (rim.min(), len(rim)),
    )
    is_thin = wall < MIN_WALL
    gates.check(
        'no thin sheets < 1.0 mm, ALL visible step faces',
        not is_thin.any(),
        'min %.2f mm (%d faces), %d below 1.0' % (wall.min(), len(visible), is_thin.sum()),
    )
    if is_thin.any():
        report_thin_clusters(mesh, visible, wall)
    is_micro = mesh.areas[visible] < 1e-4
    print(
        'info  micro faces (area < 1e-4 mm2) on the visible step surface: %d; of them thinner than 1.0: %d'
        % (is_micro.sum(), (is_micro & is_thin).sum())
    )


# ---------------------------------------------------------------- tables
def print_step_row(step):
    used = step['valid']
    top_z, foot_z = geometry_at(step)[:2]
    height, st = (top_z - foot_z)[used], step['st'][used]
    need = np.where(np.isfinite(step['need'][used]), step['need'][used], -9)
    cap = np.where(np.isfinite(step['cap'][used]), step['cap'][used], 9)
    # what decided where the face is: the board, the round, the low column's caps or its plates
    by_offset = np.abs(st - step['lom']) < 0.03
    by_board = by_offset & (np.abs(need - step['lom']) < 0.05)
    by_cap = ~by_offset & (cap <= step['w'][used] - step['lam'][used] * height + 1e-6)
    by_gap = ~by_offset & ~by_cap
    causes = [100 * k.mean() for k in (by_board, by_offset & ~by_board, by_cap, by_gap)]
    plate_cut = (st < 0).sum()
    top_r, foot_r = step['rT'][used], step['rB'][used]
    print(
        '  %s   %5.1f   %5.2f..%5.2f   %+5.2f..%+5.2f   board %3.0f, round %3.0f, cap %3.0f, gap %3.0f  '
        ' %.2f..%.2f %.2f..%.2f  %s'
        % (
            step_name(step),
            np.degrees(np.arctan(step['lam0'])),
            height.min(),
            height.max(),
            st.min(),
            st.max(),
            *causes,
            top_r.min(),
            top_r.max(),
            foot_r.min(),
            foot_r.max(),
            'yes (%d stations)' % plate_cut if plate_cut else 'no',
        )
    )
    if step.get('pull') is not None:
        print(
            '            band (behind r0): one straight line, pull %+.2f at the junction, tilt %+.3f, board'
            ' behind needs %+.2f' % (step['pull'], step.get('btilt', 0.0), step['bneed'])
        )


def print_step_table(steps):
    print('== per-step table')
    print(
        '  step      lean(deg) face height     pull s_top        set by (stations %%)                   '
        ' rT        rB      plate cut'
    )
    for step in steps:
        print_step_row(step)


def print_sliver_clusters(mesh, slivers):
    """Print where the largest slivers are."""
    largest = slivers[np.argsort(-mesh.areas[slivers])[:3000]]
    centres = mesh.centres[largest]
    if len(slivers) > 1:
        cluster = fcluster(linkage(centres, 'single'), 1.5, 'distance')
    else:
        cluster = np.array([1])
    for label in np.unique(cluster)[:12]:
        members = centres[cluster == label]
        (x0, y0, _), (x1, y1, _) = members.min(0), members.max(0)
        print(
            '      slivers: %4d faces around (%.1f %.1f %.1f), x %.1f..%.1f y %.1f..%.1f'
            % (len(members), *members.mean(0), x0, x1, y0, y1)
        )


# ---------------------------------------------------------------- main
def check_mesh(gates, mesh, steps, step_zone):
    """Test the steps in the case's mesh. Returns the visible slivers."""
    print('== mesh gates (case STL)')
    mesh.report_edges()
    x, y = mesh.centres[:, 0], mesh.centres[:, 1]
    zone_faces = np.nonzero(shapely.contains_xy(step_zone.buffer(1.0), x, y))[0]
    surfaces = [StepSurface(step, mesh, zone_faces) for step in steps]
    visible = np.unique(np.concatenate([surface.faces for surface in surfaces]))
    gates.check(
        'visible step surface found',
        len(visible) > 1000,
        '%d faces, %.0f mm2' % (len(visible), mesh.areas[visible].sum()),
    )
    check_overlaps(gates, mesh, visible, zone_faces)
    slivers = check_slivers(gates, mesh, surfaces, visible)
    check_smoothness(gates, mesh, steps, visible)
    check_deviation(gates, surfaces)
    zone_centres = mesh.centres[zone_faces]
    near_steps = mesh.faces_within(zone_centres.min(0) - 3, zone_centres.max(0) + 3)
    step_faces = np.nonzero(near_steps)[0]
    check_sampled_thickness(gates, mesh, surfaces, visible, mesh.part(step_faces))
    check_all_thickness(gates, mesh, surfaces, visible, step_faces)
    return slivers


def main():
    log_path, case_path, step_path = sys.argv[1:4]
    with open(log_path) as f:
        log = f.read()
    with open(step_path, 'rb') as f:
        step_data = pickle.load(f)
    steps = step_data['steps']
    gates = Gates()
    check_log(gates, log)
    mesh = CaseMesh(case_path)
    slivers = check_mesh(gates, mesh, steps, step_data['zpoly'])
    print_step_table(steps)
    if len(slivers):
        print_sliver_clusters(mesh, slivers)
    print('GATES: %s (%d failed)' % ('FAIL' if gates.failed else 'ALL PASS', gates.failed))
    sys.exit(1 if gates.failed else 0)


if __name__ == '__main__':
    main()
