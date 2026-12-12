"""Stage 19: finish the cover, report on the parts, and write their files.

Takes:    case and palm (18); cover (14); the rails and the controller (12); the display module
          (16).
Provides: body  the finished case, for the checks of stage 20
Writes:   the parts and mocks listed in generator.py.
"""


def export_stl(solid, path):
    mesh_from_solid(solid, merge=True).export(path)
    print('  wrote', path)


def bodies_of(solid):
    """The separate pieces of a solid, without tiny ones."""
    return [piece for piece in solid.decompose() if piece.volume() > 1.0]


# ---------------------------------------------------------------- the cover halves
# the cover is cut at the seam; the rails are added to the case's half
case_cover = (cover ^ prism(seam_strip(COVER_CLEARANCE / 2, 300), -5, 50)) - screw_holes(case_seam_ears)
palm_cover = (cover ^ prism(seam_strip(-300, -COVER_CLEARANCE / 2), -5, 50)) - screw_holes(palm_seam_ears)
rails_across_seam = (controller_rails - prism(seam_strip(COVER_CLEARANCE / 2, 300), -5, 50)).volume()
if rails_across_seam > 1e-3:
    sys.exit(
        'case.split_offset is %g, but must be larger: the seam cuts through the controller rails'
        ' (the cover_*, usb_* and battery_slot options move the controller)' % SEAM_OFFSET
    )


def report_rails():
    rails_plan, cover_plan = controller_rails.project(), case_cover.project()
    stop_zone = m3.Manifold.cube([RAIL_STOP_T + 0.01, 400.0, 400.0])
    stop_zone = stop_zone.translate(
        [-BOARD_HALF_L - RAIL_END_CLEARANCE - RAIL_STOP_T - 0.005, -200.0, -200.0]
    )
    stops_plan = (controller_rails ^ stop_zone.transform(controller_frame[:3, :])).project()
    print(
        'controller rails on the case cover: rails plan %.1f mm2, outside the cover plan %.4f mm2; front'
        ' end stops plan %.1f mm2, outside the cover %.4f mm2; rails embedded in the cover %.1f mm3'
        % (
            rails_plan.area(),
            (rails_plan - cover_plan).area(),
            stops_plan.area(),
            (stops_plan - cover_plan).area(),
            (controller_rails ^ case_cover).volume(),
        )
    )


report_rails()
case_cover = case_cover + controller_rails

# ---------------------------------------------------------------- fit check (see fit.py)
# before PARTS: a quick build (run.py, level 2) stops right after it
fit_check.begin()
fit_parts = {'case': case, 'palm': palm, 'cover_case': case_cover, 'cover_palm': palm_cover}
fit_part_names = list(fit_parts)
for fit_i, fit_a in enumerate(fit_part_names):
    for fit_b in fit_part_names[fit_i + 1 :]:
        fit_check.overlap(
            fit_a, fit_b, fit_check.volume_of(fit_parts[fit_a], fit_parts[fit_b]), 'cover_clearance, split_offset'
        )
for fit_name in ('case', 'palm'):
    fit_check.overlap(
        'controller (+0.5)',
        fit_name,
        fit_check.volume_of(grown_controller, fit_parts[fit_name]),
        'battery_slot, cover_thickness, usb_cable_bend_radius',
    )
fit_switch = frame_solid(shapely.box(-11.6, -3.75, 11.6, 3.75), -1.0, 8.0, switch_frame)
if HAS_DISPLAY:
    fit_display = display_module + display_wire_room
    fit_display_neighbours = {
        'case': case,
        'palm': palm,
        'cover (case half)': case_cover,
        'controller': controller,
        'rails': controller_rails,
        'USB-C extender': usb_extender,
        'power switch': fit_switch,
        'key PCBs': all_boards,
        'PCB connectors': fit_board_rooms[1][1],
        'PCB bends': fit_board_rooms[0][1],
        'FFC channels': fit_check.union(
            [prism(plan, COVER_T, COVER_T + CABLE_ROOM) for _, plan, _ in cable_channels]
        ),
    }
    for fit_name, fit_part in fit_display_neighbours.items():
        fit_check.overlap(
            'display and its wires',
            fit_name,
            fit_check.volume_of(fit_display, fit_part),
            'display_wall_margin, the c6 options in [layout]',
        )
fit_check.pair('rails', 'case', 0.3, fit_check.gap_of(controller_rails, case, 0.3), 'rail_clearance')
for fit_name, fit_part in (
    ('cover ears', fit_corner_ears + fit_seam_ears),
    ('USB-C extender', usb_extender),
    ('controller', controller),
):
    fit_check.pair(
        'power switch', fit_name, 0.5, fit_check.gap_of(fit_switch, fit_part, 0.5), 'switch_offset, usb_port_offset'
    )
fit_skirts = fit_check.union([fit_check.skirt_space(key, 0.5, 1.0) for key in KEYS])
for fit_name in ('case', 'palm'):
    fit_check.overlap(
        'pressed keycap skirts',
        fit_name,
        fit_check.volume_of(fit_skirts, fit_parts[fit_name]),
        'key_clearance, rim_side, rim_front, rim_back, rim_thumb',
    )
fit_check.stop_if_failed('19')
fit_parts = fit_display_neighbours = None  # so that stage 20 can free the palm

# ---------------------------------------------------------------- report: the parts
PARTS = {'case': case, 'palm': palm, 'cover_case': case_cover, 'cover_palm': palm_cover}
for part, ears in (
    ('case', case_corner_ears + case_seam_ears),
    ('palm', palm_corner_ears + palm_seam_ears),
):
    positions = ', '.join('%s (%.1f, %.1f)' % (name, *position) for name, position in ears)
    print('  %s posts: %s' % (part, positions))
for part, solid in PARTS.items():
    bounds = solid.bounding_box()
    print(
        '  %-10s status %s, solids %d, volume %.0f mm3, z %.1f..%.1f'
        % (part, solid.status(), len(bodies_of(solid)), solid.volume(), bounds[2], bounds[5])
    )
part_names = list(PARTS)
for i, a in enumerate(part_names):
    for b in part_names[i + 1 :]:
        print('  interference %s / %s: %.4f mm3' % (a, b, (PARTS[a] ^ PARTS[b]).volume()))
print(
    'controller check: board + parts grown 0.5 vs case %.4f, palm %.4f, PCB clearance (+0.5) %.4f,'
    ' cover_case less rails %.4f mm3; min gap rails -> case %.2f mm, controller -> case %.2f mm,'
    ' controller -> rails %.2f mm (board in the channel)'
    % (
        (grown_controller ^ case).volume(),
        (grown_controller ^ palm).volume(),
        (controller ^ flex_room).volume(),
        (controller ^ (case_cover - controller_rails)).volume(),
        case.min_gap(controller_rails, 5.0),
        case.min_gap(controller, 5.0),
        controller_rails.min_gap(controller, 5.0),
    )
)
base_path = output_prefix[:-5] if output_prefix.endswith('_case') else output_prefix
export_stl(left_controller, base_path + '_ctrl.stl')
export_stl(controller_rails, base_path + '_rails.stl')

# ---------------------------------------------------------------- report: the display
print(
    'OLED: mock (PCB + glass + header) vs case %.4f, palm %.4f, cover_case %.4f mm3; wire room vs case'
    ' %.4f mm3'
    % (
        (display_module ^ case).volume(),
        (display_module ^ palm).volume(),
        (display_module ^ case_cover).volume(),
        (display_wire_room ^ case).volume(),
    )
)


def report_display_gaps():
    # the power switch behind the back wall
    switch = frame_solid(shapely.box(-11.6, -3.75, 11.6, 3.75), -1.0, 8.0, switch_frame)
    channels = [prism(plan, COVER_T, COVER_T + CABLE_ROOM) for _, plan, _ in cable_channels]
    with_wires = display_module + display_wire_room
    neighbours = {
        'controller board + parts': controller,
        'rails': controller_rails,
        'USB-C extender': usb_extender,
        'slide switch (approx)': switch,
        'key PCBs': all_boards,
        'PCB connectors': m3.Manifold.batch_boolean(
            [room for *_, room in connector_rooms], m3.OpType.Add
        ),
        'PCB bends': m3.Manifold.batch_boolean([bend['m'] for bend in board_bends], m3.OpType.Add),
        'FFC channels': m3.Manifold.batch_boolean(channels, m3.OpType.Add),
        'cover (case half)': case_cover - controller_rails,
    }
    for name, solid in neighbours.items():
        print(
            'OLED: gap module+header -> %-26s %6.2f mm, module+header+wire room %6.2f mm, overlap %.4f'
            ' mm3'
            % (
                name,
                display_module.min_gap(solid, 60.0),
                with_wires.min_gap(solid, 60.0),
                (with_wires ^ solid).volume(),
            )
        )


def points_around_window():
    """Points around the display window, at the height of the glass."""
    points = []
    for distance in (WINDOW_CHAMFER + 0.3, WINDOW_CHAMFER + 1.0, WINDOW_CHAMFER + 2.0, WINDOW_CHAMFER + 3.0):
        half_l, half_w = WINDOW_HALF_L + distance, WINDOW_HALF_W + distance
        for t in np.linspace(-1, 1, 41):
            edges = ((t * half_l, half_w), (t * half_l, -half_w))
            ends = ((half_l, t * half_w), (-half_l, t * half_w))
            points += [
                display_centre + s * display_along + w * display_across for s, w in edges + ends
            ]
    return np.array(points)


def points_in_window():
    along = np.linspace(-WINDOW_HALF_L + 0.3, WINDOW_HALF_L - 0.3, 9)
    across = np.linspace(-WINDOW_HALF_W + 0.3, WINDOW_HALF_W - 0.3, 5)
    return np.array(
        [display_centre + (s * display_along + w * display_across) for w in across for s in along]
    )


def report_display_flushness():
    """Shine rays down on the finished case, around the window and through it, to check it."""
    surface = mesh_from_solid(case)

    def height_over_glass(points):
        """The height at which each ray hits the case, above the glass."""
        n = len(points)
        hits = surface.ray.intersects_location(
            np.c_[points[:, :2], np.full(n, 150.0)],
            np.tile([0, 0, -1.0], (n, 1)),
            multiple_hits=False,
        )[0]
        dx, dy = hits[:, 0] - display_centre[0], hits[:, 1] - display_centre[1]
        return hits[:, 2] - (
            display_centre[2]
            - (display_normal[0] * dx + display_normal[1] * dy) / display_normal[2]
        )

    around, inside = height_over_glass(points_around_window()), height_over_glass(
        points_in_window()
    )
    print(
        'OLED: flushness: case top 0.7..3.4 mm outside the window (%d rays) minus the glass-top plane:'
        ' %.3f .. %.3f mm (mean %.3f); rays inside the window hit z - glass top: %.2f .. %.2f (should be'
        ' <= -2.6: through the window)'
        % (
            len(around),
            around.min(),
            around.max(),
            around.mean(),
            inside.min() if len(inside) else np.nan,
            inside.max() if len(inside) else np.nan,
        )
    )


report_display_gaps()
report_display_flushness()
if HAS_DISPLAY:
    export_stl(display_module, base_path + '_display.stl')


# ---------------------------------------------------------------- report: the split
def keycap_space(key, above_plate):
    """The space of a key's cap, from a height above its plate."""
    depth = 19 * key['u'] - 1
    block = m3.Manifold.cube([18, depth, CAP_TOP - above_plate])
    return block.translate([-9, -depth / 2, above_plate]).transform(key['M'][:3, :4])


def keycap_spaces(above_plate):
    return m3.Manifold.batch_boolean(
        [keycap_space(key, above_plate) for key in KEYS], m3.OpType.Add
    )


rejoined = case + palm
print(
    '  reassembled vs original body: original - parts %.1f mm3 (bolt holes, nut pockets, chamfer), parts'
    ' - original %.1f mm3 (seam bands, new posts)'
    % ((uncut_body - rejoined).volume(), (rejoined - uncut_body).volume())
)
voids = hollow + recess
body_filled, rejoined_filled = uncut_body + voids, rejoined + voids
print(
    '  outer shape (voids filled) original - parts %.1f mm3, parts - original %.1f mm3 (seam chamfer,'
    ' bolt holes, nut slots, insert holes)'
    % ((body_filled - rejoined_filled).volume(), (rejoined_filled - body_filled).volume())
)
print(
    '  palm material inside keycap footprints above plate + 1.0: %.3f mm3'
    % (palm ^ keycap_spaces(1.0)).volume()
)
for part in ('palm', 'cover_case', 'cover_palm'):
    export_stl(PARTS[part], base_path + '_' + part + '.stl')
if os.path.exists(cover_path + '.stl'):
    os.remove(cover_path + '.stl')  # the cover before it was cut, from stage 14
print('split done %.1fs' % (time.time() - split_start_time))

# ---------------------------------------------------------------- report: the case
body = case
pieces = sorted(body.decompose(), key=lambda piece: -piece.volume())
print('bodies', len(pieces), [round(piece.volume()) for piece in pieces[:3]], body.status())
print('case material inside keycap space: %.3f mm3' % (body ^ keycap_spaces(6.5)).volume())
print(
    'case material inside keycap footprints above plate + 1.0: %.3f mm3'
    % (body ^ keycap_spaces(1.0)).volume()
)
for key in KEYS:
    blocked = body ^ keycap_space(key, 1.0)
    if blocked.volume() > 1e-3:
        bounds = np.round(blocked.bounding_box(), 1)
        print('   %s: %.3f mm3, bbox %s' % (key['id'], blocked.volume(), bounds))

solid_pieces = [piece for piece in pieces if piece.volume() > 1.0]
enclosed_voids = [piece.volume() for piece in pieces if piece.volume() < 0]
print(
    'solid parts %d, enclosed voids %d (the controller box, %.0f mm3)'
    % (len(solid_pieces), len(enclosed_voids), sum(enclosed_voids))
)
crumbs = [piece for piece in pieces if abs(piece.volume()) < 1e-3]
print('  export: %d zero-volume boolean crumbs dropped' % len(crumbs))

# ---------------------------------------------------------------- write the case
if len(solid_pieces) == 1:
    kept = [piece for piece in pieces if abs(piece.volume()) >= 1e-3]
    finished = m3.Manifold.compose(kept)
else:
    finished = pieces[0]
mesh_from_solid(finished, merge=True).export(output_prefix + '.stl')
print('wrote %s %.1fs' % (output_prefix + '.stl', time.time() - start_time))
