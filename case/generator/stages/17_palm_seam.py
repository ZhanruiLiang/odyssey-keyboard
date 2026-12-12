"""Stage 17: cut the body into case and palm rest, and add the bolts between them (see stage 15).

Takes:    body; the seam (15); the interior (11, 13) and what must stay clear: the switch cavities
          and holders (09), the board clearance (11), the rails and cable channels (12).
Provides: case, palm                          the two parts
          uncut_body                          the body before the cut
          case_corner_ears, palm_corner_ears  corner_ears by part, (name, position) each
          case_seam_ears, palm_seam_ears      the ears beside the seam
"""

uncut_body = body
seam_middle = 0.5 * (seam_u0 + seam_u1)


# ---------------------------------------------------------------- the solid bands
def interior_fill(region):
    """Fill the inside of the case in this area, except where switches, holders or boards are.

    It overlaps the skin by 0.5 mm, as surfaces that only just touch leave slivers.
    """
    fill = height_field_solid(interior_top_clamped + 0.5, 0.0) ^ prism(region, COVER_T, 300)
    return fill - m3.Manifold.batch_boolean(switch_cavities + holders + [flex_room], m3.OpType.Add)


beside_openings = case_outline.buffer(-OUTER_WALL_T + 0.5, join_style=1).difference(
    joined_opening.buffer(WELL_WALL - 0.5, join_style=1)
)
# the rails stay clear of the bands, and of the ears beside the seam below
rails_room = prism(rails_plan.buffer(RAIL_GAP), COVER_T - 1.0, 300)
# only above the cover
seam_band = interior_fill(beside_openings) ^ prism(seam_strip(-SEAM_PALM_T, SEAM_CASE_T), COVER_T, 300)
body = body + (seam_band - rails_room if (seam_band ^ rails_room).volume() > 1e-6 else seam_band)

# ---------------------------------------------------------------- bolts
reachable = open_interior_plan.intersection(seam_strip(SEAM_CASE_T, 300))


def access_depth(u):
    """How much free depth there is behind a bolt head at u."""
    start = seam_origin + seam_along * u + seam_across * SEAM_CASE_T
    ray = LineString([start, seam_origin + seam_along * u + seam_across * 200]).intersection(
        reachable
    )
    first = [
        q for q in getattr(ray, 'geoms', [ray]) if not q.is_empty and q.distance(Point(start)) < 0.6
    ]
    return first[0].length if first else 0.0


def place_bolts():
    """u of the two bolts: about a third and two thirds along the seam, where a hex key fits."""
    candidates = np.arange(seam_u0 + 15, seam_u1 - 15, 1.0)
    reached = candidates[np.array([access_depth(u) for u in candidates]) >= HEX_KEY_ROOM]
    bolts = []
    for share in (1 / 3, 2 / 3):
        target = seam_u0 + share * (seam_u1 - seam_u0)
        nearest = reached[np.argmin(np.abs(reached - target))] if len(reached) else target
        bolts.append(float(nearest))
    return bolts


BOLTS = place_bolts()
print(
    '  bolts M3 at u %s (targets 1/3 %.1f, 2/3 %.1f), z %.1f; case hollow behind the band (hex key'
    ' access) %s mm'
    % (
        ', '.join('%.1f' % u for u in BOLTS),
        seam_u0 + (seam_u1 - seam_u0) / 3,
        seam_u0 + 2 * (seam_u1 - seam_u0) / 3,
        SEAM_BOLT_Z,
        ', '.join('%.1f' % access_depth(u) for u in BOLTS),
    )
)


# ---------------------------------------------------------------- chamfer along the seam
def top_along_seam(surface, seam_u, s):
    """Height of the body's top along the seam, at a distance s from it."""
    xy = seam_origin + np.outer(seam_u, seam_along) + seam_across * s
    n = len(xy)
    from_above = np.c_[xy, np.full(n, 400.0)]
    hits, rays, _ = surface.ray.intersects_location(from_above, np.tile([0, 0, -1.0], (n, 1)))
    top = np.full(n, np.nan)
    for hit, ray in zip(hits, rays):
        top[ray] = hit[2] if np.isnan(top[ray]) else max(top[ray], hit[2])
    found = ~np.isnan(top)
    return np.interp(np.arange(n), np.nonzero(found)[0], top[found])


def chamfer_groove():
    """A groove along the cut that gives both edges a bevel.

    The same five-cornered profile stands at every step along the seam (a "ring" of vertices); two
    triangles per side join each ring to the next, and a fan of triangles closes both ends.
    """
    surface = mesh_from_solid(uncut_body, merge=True)
    seam_u = np.arange(seam_u0 - 3.0, seam_u1 + 3.0 + 1e-9, 0.4)
    palm_top, seam_top, case_top = (
        top_along_seam(surface, seam_u, s) for s in (-SEAM_CHAMFER, 0.0, SEAM_CHAMFER)
    )
    profile = [
        (-SEAM_CHAMFER, palm_top),
        (0.0, seam_top - SEAM_CHAMFER),
        (SEAM_CHAMFER, case_top),
        (SEAM_CHAMFER, np.maximum(case_top, seam_top) + 5),
        (-SEAM_CHAMFER, np.maximum(palm_top, seam_top) + 5),
    ]
    vertices = np.array([[u, s, z[i]] for i, u in enumerate(seam_u) for s, z in profile])
    n = len(profile)
    last_ring = (len(seam_u) - 1) * n
    faces = []
    for ring in range(0, last_ring, n):
        for j in range(n):
            a, b = ring + j, ring + (j + 1) % n
            faces += [[a, b, b + n], [a, b + n, a + n]]
    faces += [[0, j + 1, j] for j in range(1, n - 1)]
    faces += [[last_ring, last_ring + j, last_ring + j + 1] for j in range(1, n - 1)]
    groove = trimesh.Trimesh(
        vertices @ SEAM_TO_WORLD[:, :3].T + SEAM_TO_WORLD[:, 3], np.array(faces)
    )
    groove.fix_normals()
    return solid_from_mesh(groove.vertices, groove.faces)


# ---------------------------------------------------------------- the cut
groove = chamfer_groove()
case = body ^ prism(seam_strip(0.0, 300), -5.0, 400)
palm = body ^ prism(seam_strip(-300, 0.0), -5.0, 400)


def hexagon(across_flats):
    """A hexagon with two vertical sides."""
    radius = across_flats / np.sqrt(3.0)
    angles = [np.radians(90 + 60 * i) for i in range(6)]
    return m3.CrossSection([[(radius * np.cos(a), radius * np.sin(a)) for a in angles]])


# The nut goes in from below, into a pocket on the palm rest's side.
nut_section = hexagon(NUT_WIDTH)
head_depth = (COUNTERSINK_D - SCREW_HOLE_D) / 2
case_cuts, palm_cuts = [groove], [groove]
for u in BOLTS:
    case_cuts += [
        seam_cylinder(u, SEAM_BOLT_Z, -1.0, SEAM_CASE_T + 1.0, SCREW_HOLE_D),
        seam_cylinder(u, SEAM_BOLT_Z, SEAM_CASE_T - head_depth, SEAM_CASE_T + 0.5, SCREW_HOLE_D, COUNTERSINK_D + 1.0),
    ]
    palm_cuts.append(seam_cylinder(u, SEAM_BOLT_Z, -SEAM_PALM_T - 1.0, 1.0, SCREW_HOLE_D))
    nut = m3.Manifold.extrude(nut_section, NUT_POCKET_DEPTH + 0.5)
    palm_cuts.append(seam_to_world(nut.rotate([90, 0, 0]).translate([u, -NUT_FRONT_WALL, SEAM_BOLT_Z])))

# ---------------------------------------------------------------- ears beside the seam
# Each part gets two, near the ends of the seam. They are as close to the cut as they can be without
# touching the keys, rails, boards, cables, bolts or other ears. An ear keeps POST_D of its width, and
# what is in the way cuts off the rest.
case_corner_ears = [(name, c) for name, c in corner_ears if seam_s_of(c) > 0]
palm_corner_ears = [(name, c) for name, c in corner_ears if seam_s_of(c) < 0]


def is_clear(point, u, other_ears):
    post = post_plan(point)
    return (
        not any(post.intersects(region) for region in OBSTACLES.values())
        and min(abs(u - bolt) for bolt in BOLTS) >= POST_D + 2
        and all(np.linalg.norm(point - ear_xy) >= 2 * POST_D for _, ear_xy in other_ears)
    )


def report_seam_ear(name, nearest, chosen):
    post = post_plan(nearest)
    blockers = [what for what, region in OBSTACLES.items() if post.intersects(region)]
    print(
        '  seam corner %s: ring point nearest the cut (%.1f, %.1f) blocked by: %s; post at (%.1f, %.1f),'
        ' %.1f mm from the cut, %.2f from the nearest key footprint'
        % (
            name,
            *nearest,
            ', '.join(blockers) or 'nothing',
            *chosen,
            abs(seam_s_of(chosen)),
            key_footprints.distance(Point(chosen)),
        )
    )


def refuse_seam(side, distances):
    """Stop, and say which split_offset leaves room for the ears. distances: of the clear places from the cut."""
    shifts = [SEAM_EAR_DISTANCE - d for d in distances if d < SEAM_EAR_DISTANCE]
    if shifts:
        needed = SEAM_OFFSET + side * (np.ceil(min(shifts) * 10) / 10)
        limit = 'must be at %s %.1f' % ('least' if side > 0 else 'most', needed)
    else:
        limit = 'must be different'
    if side > 0:
        why = (
            'the keys, their boards and the controller leave no room for a cover screw beside the seam (the cover_*,'
            ' usb_* and battery_slot options move the controller)'
        )
    else:
        why = (
            'the palm rest in front of the seam leaves no room for its cover screws (a longer palm_length or a'
            ' smaller palm_corner_radius makes room)'
        )
    sys.exit('case.split_offset is %g, but %s: %s' % (SEAM_OFFSET, limit, why))


def place_seam_ears(part, side, corner_ears):
    """Find places for the ears of a part (side: +1 case, -1 palm), as (name, position)."""
    steps = np.arange(0, ear_ring.length, 0.5)
    ring = np.array([ear_ring.interpolate(t).coords[0] for t in steps])
    ring_s, ring_u = seam_s_of(ring), seam_u_of(ring)
    distance = side * ring_s
    on_part = (distance >= SEAM_EAR_DISTANCE) & (distance <= SEAM_EAR_REACH)
    ears = []
    for end, at_end in (('left', ring_u < seam_middle), ('right', ring_u >= seam_middle)):
        indices = np.flatnonzero(on_part & at_end)
        by_distance = indices[np.argsort(np.abs(ring_s[indices]))]
        clear = (ring[i] for i in by_distance if is_clear(ring[i], ring_u[i], corner_ears))
        chosen = next(clear, None)
        if chosen is None:
            refuse_seam(
                side,
                [distance[i] for i in np.flatnonzero(at_end) if is_clear(ring[i], ring_u[i], corner_ears)],
            )
        nearest = ring[indices[np.argmin(np.abs(ring_s[indices]))]]
        report_seam_ear('%s-%s' % (part, end), nearest, chosen)
        ears.append(('seam-%s-%s' % (part, end), chosen))
    return ears


def seam_ear_solids(ears, half):
    """The ears of a part as a solid."""
    solids = [ear(position, COVER_T)[0] ^ ear_fill for _, position in ears]
    solid = m3.Manifold.batch_boolean(solids, m3.OpType.Add) ^ prism(half, -5.0, 400)
    return solid - rails_room if (solid ^ rails_room).volume() > 1e-6 else solid


def insert_holes(ears):
    holes = [solid for _, position in ears for solid in insert_hole(position)]
    return m3.Manifold.batch_boolean(holes, m3.OpType.Add)


ear_fill = interior_fill(case_outline.buffer(-OUTER_WALL_T + 0.5, join_style=1))
case_seam_ears = place_seam_ears('case', 1, case_corner_ears)
palm_seam_ears = place_seam_ears('palm', -1, palm_corner_ears)
case = (case + seam_ear_solids(case_seam_ears, seam_strip(0.0, 300))) - insert_holes(case_seam_ears)
palm_ear_solids = seam_ear_solids(palm_seam_ears, seam_strip(-300, 0.0))
palm = (palm + palm_ear_solids) - insert_holes(palm_seam_ears)
print(
    '  cover mounts (ears, both parts): rim %.1f above the cover (insert hole %.1f deep + %.1f), D %.1f,'
    ' buttress, at %s'
    % (
        EAR_HEIGHT,
        INSERT_HOLE_DEPTH,
        EAR_ABOVE_HOLE,
        EAR_D,
        ', '.join(name for name, _ in corner_ears + case_seam_ears + palm_seam_ears),
    )
)
case = case - m3.Manifold.batch_boolean(case_cuts, m3.OpType.Add)
palm = palm - m3.Manifold.batch_boolean(palm_cuts, m3.OpType.Add)

# ---------------------------------------------------------------- fit check (see fit.py)
fit_check.begin()
fit_seam_ears = seam_ear_solids(case_seam_ears, seam_strip(0.0, 300)) + palm_ear_solids
fit_check.overlap(
    'seam ears',
    'key PCBs, their clearance, controller',
    fit_check.volume_of(fit_seam_ears, fit_ear_neighbours),
    'ear_diameter, insert_length, cover_thickness, screw_head_diameter, split_offset',
)
for fit_name, fit_part, fit_ears in (('case', case, case_seam_ears), ('palm', palm, palm_seam_ears)):
    fit_check.pair(
        'insert hole top (%s seam ears)' % fit_name,
        'first void above it in the %s' % fit_name,
        ABOVE_INSERT_HOLE,
        fit_check.material_above(
            fit_part, [position for _, position in fit_ears], INSERT_HOLE, insert_hole_top, vertical_cylinder
        ),
        'insert_length, cover_thickness, screw_head_diameter, palm_apex_height, palm_front_height,'
        ' palm_front_pinky_height',
    )
fit_bolts = fit_check.union(case_cuts[1:] + palm_cuts[1:])
for fit_name, fit_part in (
    ('key PCBs', all_boards),
    ('controller', controller),
    ('rails', controller_rails),
    ('battery room', fit_battery_room),
):
    fit_check.overlap(
        'seam bolts and nuts', fit_name, fit_check.volume_of(fit_bolts, fit_part), 'split_offset, nut_width'
    )
fit_check.stop_if_failed('17')
