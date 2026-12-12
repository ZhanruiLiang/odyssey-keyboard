"""Stage 14: the clips that hold the boards, the holes for the inserts, and the bottom cover.

A clip is a small hook beside a lip on the board's edge, with a ledge under the lip. The clip's
underside slopes at 47 degrees, so it prints without support.

How the boards go in: the well board goes in back end first, about 1.5 mm too far forward. Its front
ends then snap over their clips. The thumb board's lower row slides forward onto its two clips, and
its other lips lie in pockets.

Two stiff hooks hold the thumb board at its two back corners. They hang from the top of
the case and don't bend. Instead, the board does: only a narrow arm joins its two rows of keys. With
the rows squeezed together, the upper row goes up past the hooks, and then springs back over them.
The clips keep out of the upper row's way in. If the case is in its way, the case makes room for it, as
far as the skin keeps skin_min.

Takes:    the board lips and clearance (11); corner_ears; shell, body; stage 10's dimensions.
Provides: body                      with the clips and hooks, and with the insert holes in the ears
          all_clips                 the clips and hooks as one solid
          clip_reports              (lip name, dict with vol, embed, c, t, or None if there is no
                                    room)
          clip_keep_out, TAB_BOARD_GAP  what the clips must keep clear of at the boards; their distance
          cover, cover_path         the cover; its path, without '.stl'
          insert_hole, screw_holes  the holes of an ear / of the cover, as solids
          insert_hole_top           top of the insert holes
"""

TAB_REACH = setting('TAB_REACH', 1.3)  # the ledge reaches this far under the lip
TAB_GAP = setting('TAB_GAP', 0.3)  # between the lip's edge and the post
TAB_POST_END_T = setting('TAB_TMIN', 1.5)  # least thickness of the ledge at the post
TAB_TIP_T = setting('TAB_TTIP', 1.6)  # and at its tip
TAB_POST_T = setting('TAB_POST', 2.0)  # thickness of the post
TAB_POST_HEIGHT = setting('TAB_H', 10.0)  # height of the post, before the part inside the case's wall is cut off
TAB_UNDERSIDE_NZ = setting('TAB_NZ', 0.68)  # cosine of 47 degrees, the slope of the underside
TAB_BOARD_GAP = setting('TAB_BOARD', 0.25)  # clearance to the board


HOOK_T = setting('HOOK_T', 3.0)  # thickness of their post, and of their ledge
HOOK_WIDTH = setting('HOOK_W', 6.7)
HOOK_HEIGHT = setting('HOOK_H', 12.0)  # height, before the part inside the case's wall is cut off
HOOK_FLARE_Z = setting('HOOK_FLARE_Z', 5.0)  # above this height, the post gets thicker
HOOK_FLARE = setting('HOOK_FLARE', 3.2)  # by this much
HOOK_ROOT_Z = setting('HOOK_ROOT', -0.55)  # top of the ledge at the post, from the board's middle
HOOK_TIP_Z = setting('HOOK_TIP', -1.1)  # and at its tip, lower so that the board slides up it
# a clip or hook that overlaps the case by less than this (mm3) goes on up into the top
MIN_EMBED = setting('MIN_EMBED', 20.0)
TO_THE_TOP = 60.0  # more than any post needs


# ---------------------------------------------------------------- clips
def underside_slope(lip):
    """How steep a clip's underside is in the lip's axes: n per o."""
    out_z, normal_z = lip.out[2], lip.normal[2]
    down = np.arctan2(-normal_z, -out_z)
    tilt = np.arccos(min(1.0, TAB_UNDERSIDE_NZ / np.hypot(out_z, normal_z)))
    facing = [(np.cos(down + s * tilt), np.sin(down + s * tilt)) for s in (1, -1)]
    o, n = max(facing)
    return -o / n


def uncut_clip(lip, more_height):
    """A lip's clip, before it is fitted to the case: the solid, a point in its tip, its thickness
    there. Its post is taller than usual by more_height.
    """
    slope = underside_slope(lip)
    tip, post = lip.edge - TAB_REACH, lip.edge + TAB_GAP
    post_back = post + TAB_POST_T
    ledge, top = lip.clip_top, lip.clip_top + TAB_POST_HEIGHT + more_height
    tip_thickness = max(TAB_TIP_T, TAB_POST_END_T + slope * (post - tip))
    tip_bottom = ledge - tip_thickness
    back_bottom = tip_bottom + slope * (post_back - tip)
    profile = Polygon(
        [
            (tip, tip_bottom),
            (post_back, back_bottom),
            (post_back, top),
            (post, top),
            (post, ledge),
            (tip, ledge),
        ]
    )
    section = m3.CrossSection([np.asarray(orient(profile, 1.0).exterior.coords[:-1], float)])
    half_width = lip.length / 2 + lip.clip_side
    solid = m3.Manifold.extrude(section, 2 * half_width).translate([0, 0, -half_width])
    inside_tip = (lip.frame @ [tip + 0.3, ledge - 0.3, 0, 1])[:3]
    return solid.transform(lip.frame[:3, :4]), inside_tip, tip_thickness


def key_space(key):
    """The space of a key's holder and keycap."""
    half_y = 9.0 * key['u']
    block = m3.Manifold.cube([18.0, 2 * half_y, 29.9]).translate([-9.0, -half_y, -4.9])
    return block.transform(key['M'][:3, :4])


def board_without_lips(kid):
    lips = [lip.poly.buffer(0.01) for lip in left_lips + extra_right_lips if lip.kid == kid] or [
        Polygon()
    ]
    region = piece_to_local(kid, flat_pieces[kid]).difference(unary_union(lips))
    region = region.buffer(TAB_BOARD_GAP, join_style=2)
    return board_slab(kid, region, -BOARD_HALF - TAB_BOARD_GAP, BOARD_HALF + TAB_BOARD_GAP)


def island_with_parts(kid):
    region = Polygon(BOARD_KEYS[kid]['island']).buffer(TAB_BOARD_GAP, join_style=2)
    return board_slab(kid, region, -BOARD_HALF - PARTS_DEPTH - TAB_BOARD_GAP, BOARD_HALF)


def contains_point(solid, point):
    return mesh_from_solid(solid, merge=True).contains([point])[0]


key_spaces = m3.Manifold.batch_boolean([key_space(key) for key in KEYS], m3.OpType.Add)
clip_keep_out = m3.Manifold.batch_boolean(
    [board_without_lips(kid) for kid in flat_pieces]
    + [island_with_parts(kid) for kid in flat_pieces]
    + [room for *_, room in connector_rooms]
    + lip_rooms,
    m3.OpType.Add,
)
no_clips = (
    key_spaces
    + clip_keep_out
    + prism(controller_room.buffer(1.0, join_style=2), controller_box_z0, controller_room_top)
)


def embedded_volume(solid):
    return (solid ^ body).volume()


# The longer posts end inside the skin, just short of the visible top.
into_skin = height_field_solid(np.maximum(interior_top_clamped, visible_top - SKIN_MIN / 2), 0.0)


def fit(uncut, pick, keep_out):
    """A clip or hook fitted to the case, with a longer post where it would hang loose.

    uncut(more_height) makes it; pick(solid) finds the piece to keep; it stays out of keep_out.
    """
    usual = uncut(0.0) ^ shell
    piece = pick(usual - keep_out)
    if piece is not None and embedded_volume(piece) < MIN_EMBED:
        piece = pick(usual + (uncut(TO_THE_TOP) ^ into_skin) - keep_out)
    return piece


def piece_with(point, solid):
    """The piece of a solid that contains a point, if any."""
    pieces = [q for q in solid.decompose() if q.volume() > 0.05]
    return next((q for q in pieces if contains_point(q, point)), None)


# ---------------------------------------------------------------- the upper thumb row's way in
def tuck(front_drop, upper, lower, nearby_case):
    """How much of the upper row is in the way on its way in, at most: volume in the case, and in the lower row."""
    at_rest = (upper ^ lower).volume()
    in_case, in_row = 0.0, 0.0
    for move in tuck_moves(front_drop):
        moved = upper.transform(move)
        in_case = max(in_case, (moved ^ nearby_case).volume())
        in_row = max(in_row, (moved ^ lower).volume() - at_rest)
    return in_case, in_row


def best_tuck(case):
    """The way in that is least in the way of a case and of the lower row: (in the case, in the row, front drop)."""
    x0, y0, z0, x1, y1, z1 = upper_row.bounding_box()
    around = m3.Manifold.cube([x1 - x0 + 20, y1 - y0 + 20, z1 - z0 + 20])
    nearby_case = case ^ around.translate([x0 - 10, y0 - 10, z0 - 10])
    ways = [(*tuck(drop, upper_row, lower_row, nearby_case), drop) for drop in TUCK_FRONT_DROPS]
    return min(ways, key=lambda way: max(way[:2]))


def tuck_room(front_drop):
    """Room in the case for the upper row's way in: its clearance (stage 11) in each place on the way, up to SKIN_MIN
    below the visible surface. That is measured from the fit check's samples, as the grid's skin is coarse at a step
    or at an opening's edge, where the upper row goes in.
    """
    moves = tuck_moves(front_drop)
    room = m3.Manifold.batch_boolean(
        [piece_rooms[kid].transform(move) for kid in ('U2', 'U3') for move in moves], m3.OpType.Add
    )
    x0, y0, _, x1, y1, _ = room.bounding_box()
    near = (fine_grid_x > x0 - FINE_STEP) & (fine_grid_x < x1 + FINE_STEP) & (fine_grid_y > y0 - FINE_STEP)
    near &= (fine_grid_y < y1 + FINE_STEP) & clear_of_walls
    tree = cKDTree(skin_samples())
    limit = interior_top.copy()
    for row, column in zip(*np.nonzero(near)):
        z = np.arange(visible_top[row, column] - SKIN_MIN, interior_top[row, column], -0.02)
        points = np.c_[np.full(len(z), fine_x[column]), np.full(len(z), fine_y[row]), z]
        clear = z[tree.query(points)[0] >= SKIN_MIN]
        limit[row, column] = clear[0] if len(clear) else limit[row, column]
    return (room ^ height_field_solid(np.maximum(limit, -0.5), -1.0)) - all_holders


upper_row, lower_row = bare_row(('U2', 'U3')), bare_row(('N', 'T2', 'T3'))
# If the case is in the upper row's way, it makes room for it, on the way in where the rows are least in each other.
if max(best_tuck(body)[:2]) > MAX_TUCK_OVERLAP:
    in_row = [tuck(drop, upper_row, lower_row, m3.Manifold())[1] for drop in TUCK_FRONT_DROPS]
    room_drop = TUCK_FRONT_DROPS[int(np.argmin(in_row))]
    room_cut = tuck_room(room_drop) ^ body
    body = body - room_cut
    print(
        'thumb tuck: %.2f mm3 of the case cut for the upper row\'s way in, front edge %.2f mm below its place,'
        ' down to skin_min' % (room_cut.volume(), room_drop)
    )
# The clips keep out of the upper row's way in, as it is without them.
tuck_sweep = m3.Manifold.batch_boolean(
    [upper_row.transform(move) for move in tuck_moves(best_tuck(body)[2])], m3.OpType.Add
)


clips, clip_reports = [], []
for lip in left_lips:
    if lip.name in clip_lip_names:
        _, inside_tip, tip_thickness = uncut_clip(lip, 0.0)
        clip = fit(lambda height: uncut_clip(lip, height)[0], lambda q: piece_with(inside_tip, q), no_clips)
        if clip is not None and (clip ^ tuck_sweep).volume() > 1e-6:
            clip = fit(
                lambda height: uncut_clip(lip, height)[0],
                lambda q: piece_with(inside_tip, q),
                no_clips + tuck_sweep,
            )
            print('  clip %-9s: cut back out of the upper thumb row\'s way in' % lip.name)
        if clip is not None:
            clips.append(clip)
            report = dict(vol=clip.volume(), embed=embedded_volume(clip), c=lip.centre, t=tip_thickness)
        else:
            report = None
            print('  clip %-9s: NO TAB (ledge blocked)' % lip.name)
        clip_reports.append((lip.name, report))


# ---------------------------------------------------------------- hooks
def uncut_hook(x0, x1, edge, more_height):
    """A hook from x0 to x1, before it is fitted to the case. It is taller than usual by more_height."""
    tip, post = edge - HOOK_REACH, edge + TAB_GAP
    back, bottom = post + HOOK_T, HOOK_TIP_Z - HOOK_T
    height = HOOK_HEIGHT + more_height
    flare_end = HOOK_FLARE_Z + HOOK_FLARE
    profile = Polygon(
        [
            (tip, HOOK_TIP_Z),
            (tip, HOOK_TIP_Z - TAB_TIP_T),
            (post, bottom),
            (back, bottom),
            (back, HOOK_FLARE_Z),
            (back + HOOK_FLARE, flare_end),
            (back + HOOK_FLARE, height),
            (post, height),
            (post, HOOK_ROOT_Z),
            ((tip + edge) / 2, HOOK_TIP_Z),
        ]
    )
    section = m3.CrossSection([np.asarray(orient(profile, 1.0).exterior.coords[:-1], float)])
    solid = m3.Manifold.extrude(section, x1 - x0).translate([0, 0, x0])
    along_x = np.array([[0, 0, 1, 0], [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)
    return solid.transform((BOARD_KEYS['U2']['T'] @ along_x)[:3, :4])


def thumb_hooks():
    start, end, edge = thumb_back_edge()
    for name, x0 in (('hook in', start), ('hook out', end - HOOK_WIDTH)):
        hook = fit(lambda height: uncut_hook(x0, x0 + HOOK_WIDTH, edge, height), largest_piece, no_clips)
        if embedded_volume(hook) < 1.0:
            sys.exit('%s does not reach the top of the case' % name)
        centre = BOARD_KEYS['U2']['T'] @ [x0 + HOOK_WIDTH / 2, edge, 0, 1]
        clips.append(hook)
        report = dict(vol=hook.volume(), embed=embedded_volume(hook), c=centre[:3], t=TAB_TIP_T)
        clip_reports.append((name, report))


def largest_piece(solid):
    return max(solid.decompose(), key=lambda piece: piece.volume())


thumb_hooks()
all_clips = m3.Manifold.batch_boolean(clips, m3.OpType.Add) if clips else m3.Manifold()
body = body + all_clips
print('clips: %d, +%.1f mm3; body %.0f mm3' % (len(clips), all_clips.volume(), body.volume()))


def check_tuck():
    """Stop if too much is in the way when the upper row of the thumb board goes in.

    The lower row is already in its place. The upper row goes in tilted, and turns up past the hooks. How far down
    its front edge must be, so that it hits neither the case nor the lower row, depends on where the keys are.
    """
    worst_case, worst_row, front_drop = best_tuck(body)
    print('thumb tuck: the front edge is %.2f mm below its place' % front_drop)
    print(
        'thumb tuck: rows squeezed by %.2f mm: at most %.3f mm3 in the case, %.3f mm3 more in the lower'
        ' row' % (SQUEEZE, worst_case, worst_row)
    )
    if max(worst_case, worst_row) > MAX_TUCK_OVERLAP:
        sys.exit(
            'the thumb board does not go into the case (%.1f mm3 in the way of it, %.1f mm3 of its rows in each'
            ' other): set the thumb options in [layout] closer to the defaults, or a lower case.palm_front_height'
            ' or a shorter palm_length' % (worst_case, worst_row)
        )


check_tuck()

# ---------------------------------------------------------------- insert holes
insert_hole_top = COVER_T + INSERT_HOLE_DEPTH


def cone(centre, z0, height, radius0, radius1):
    return m3.Manifold.cylinder(height, radius0, radius1, 64).translate([centre[0], centre[1], z0])


def insert_hole(centre):
    """The hole for a heat-set insert, with its widened entry."""
    radius = INSERT_HOLE / 2
    rim = np.asarray(Point(centre).buffer(radius).exterior.coords)
    deepest = float(top_spline.ev(rim[:, 1], rim[:, 0]).min()) - ABOVE_INSERT_HOLE - COVER_T
    if INSERT_HOLE_DEPTH > deepest:
        sys.exit(
            'the palm rest is too low over the cover screw insert at (%.0f, %.0f): its top is %.1f mm above the'
            ' cover there, and the insert needs %.1f: raise case.palm_front_pinky_height or palm_front_height, or'
            ' use a shorter insert_length'
            % (*centre[:2], deepest + ABOVE_INSERT_HOLE, INSERT_HOLE_DEPTH + ABOVE_INSERT_HOLE)
        )
    return [
        vertical_cylinder(centre, INSERT_HOLE, -1.0, insert_hole_top),
        cone(centre, COVER_T - 1.0, INSERT_CHAMFER + 1.0, radius + INSERT_CHAMFER + 1.0, radius),
    ]


holes = [solid for _, position in corner_ears for solid in insert_hole(position)]
body = body - m3.Manifold.batch_boolean(holes, m3.OpType.Add)
print(
    'bottom: recess = outline -%.1f, %.1f deep; ledge %.1f; hollow %.0f mm3 (%d pieces), removed %.0f'
    ' mm3; board parts min z %.2f; %.1fs'
    % (
        COVER_INSET,
        COVER_T,
        LEDGE_WIDTH,
        hollow.volume(),
        len(hollow.decompose()),
        body_volume_before - body.volume(),
        min(holder_bottoms) if holder_bottoms else 0,
        time.time() - interior_start_time,
    )
)
print(
    'ears: D %.1f, rim %.1f above the cover (z %.1f), %.1f chamfer, 45 deg buttress up to %.1f above the'
    ' rim, wall fillets R %.1f; insert M3 x %.1f x %.1f OD, hole %.2f x %.1f deep (top z %.1f), %.1f'
    ' entry chamfer, wall around the insert %.2f mm'
    % (
        EAR_D,
        EAR_HEIGHT,
        COVER_T + EAR_HEIGHT,
        EAR_CHAMFER,
        ear_rise,
        EAR_FILLET,
        INSERT_LENGTH,
        INSERT_D,
        INSERT_HOLE,
        INSERT_HOLE_DEPTH,
        insert_hole_top,
        INSERT_CHAMFER,
        (EAR_D - INSERT_HOLE) / 2,
    )
)


def lowest_z(solids):
    heights = [np.asarray(q.bounding_box())[2] for q in solids if q.volume() > 1e-3]
    return min(heights or [np.nan])


for name, position in corner_ears:
    above_hole = vertical_cylinder(position, INSERT_HOLE, insert_hole_top, 400) - body
    first_void = lowest_z(above_hole.decompose())
    foot_void = vertical_cylinder(position, EAR_D, COVER_T, COVER_T + 1.0) - body
    print(
        '  post %-11s at (%6.1f, %6.1f): top surface z %.1f, material above the hole top z %.1f (cover'
        ' to first void), hole top z %.1f, material above %.2f mm, ear foot void %.3f mm3'
        % (
            name,
            *position,
            float(top_spline.ev(position[1], position[0])),
            first_void - COVER_T,
            insert_hole_top,
            first_void - insert_hole_top,
            foot_void.volume(),
        )
    )

# ---------------------------------------------------------------- cover
countersink_depth = (COUNTERSINK_D - SCREW_HOLE_D) / 2


def screw_holes(ears):
    """The cover's countersunk holes for the screws of these ears."""
    holes = [vertical_cylinder(position, SCREW_HOLE_D, -1.0, COVER_T + 1.0) for _, position in ears]
    countersinks = [
        cone(position, -0.5, countersink_depth + 0.5, COUNTERSINK_D / 2 + 0.5, SCREW_HOLE_D / 2)
        for _, position in ears
    ]
    return m3.Manifold.batch_boolean(holes + countersinks, m3.OpType.Add)


cover = prism(case_outline.buffer(-(COVER_INSET + COVER_CLEARANCE), join_style=1), 0.0, COVER_T)
cover = cover - screw_holes(corner_ears)
print(
    'cover: outline -%.2f (clearance %.2f), %.1f thick, %d countersunk M3 holes (csk %.1f x 90 deg, %.2f'
    ' deep); status %s, solids %d, volume %.0f mm3'
    % (
        COVER_INSET + COVER_CLEARANCE,
        COVER_CLEARANCE,
        COVER_T,
        len(corner_ears),
        COUNTERSINK_D,
        countersink_depth,
        cover.status(),
        len(cover.decompose()),
        cover.volume(),
    )
)
print('cover / case interference: %.4f mm3' % (cover ^ body).volume())
cover_path = (
    output_prefix[:-5] + '_cover' if output_prefix.endswith('_case') else output_prefix + '_cover'
)
mesh_from_solid(cover, merge=True).export(cover_path + '.stl')
print('wrote', cover_path + '.stl')

# ---------------------------------------------------------------- fit check (see fit.py)
fit_check.begin()
fit_corner_ears = ears  # a later stage uses the name for something else
fit_battery_room = fit_check.battery_room(
    controller_frame, BOARD_HALF_L, BOARD_HALF_W - RAIL_LEDGE, COVER_T
)
fit_board_rooms = [
    ('PCB bends', fit_check.union([bend['m'] for bend in board_bends])),
    ('PCB connectors', fit_check.union([room for *_, room in connector_rooms])),
    ('key PCBs', all_boards),
]
for fit_name, fit_room in fit_board_rooms:
    fit_check.overlap('cover', fit_name, fit_check.volume_of(cover, fit_room), 'cover_thickness')
fit_check.overlap(
    'controller', 'cover', fit_check.volume_of(controller, cover), 'battery_slot, rail_clearance'
)
fit_check.pair(
    'controller',
    'clips',
    0.5,
    fit_check.gap_of(controller, all_clips, 0.5),
    'battery_slot, cover_thickness',
)
for fit_name, fit_part in (
    ('controller', controller),
    ('cover ears', fit_corner_ears),
    ('clips', all_clips),
    ('PCB connectors', fit_board_rooms[1][1]),
    ('case', body),
):
    fit_check.overlap(
        'battery room (%.0f mm)' % fit_check.BATTERY_T,
        fit_name,
        fit_check.volume_of(fit_battery_room, fit_part),
        'battery_slot',
    )
for fit_name, fit_part in (('controller', controller), ('cover', cover)):
    fit_check.overlap(
        'USB-C extender',
        fit_name,
        fit_check.volume_of(usb_extender, fit_part),
        'usb_port_height, usb_cable_bend_radius',
    )
fit_ear_neighbours = fit_check.union([all_boards, flex_room, controller])
fit_check.overlap(
    'cover ears',
    'key PCBs, their clearance, controller',
    fit_check.volume_of(fit_corner_ears, fit_ear_neighbours),
    'ear_diameter, insert_length, cover_thickness, screw_head_diameter',
)
fit_check.pair(
    'insert hole top (corner ears)',
    'first void above it in the case',
    ABOVE_INSERT_HOLE,
    fit_check.material_above(
        body, [position for _, position in corner_ears], INSERT_HOLE, insert_hole_top, vertical_cylinder
    ),
    'insert_length, cover_thickness, back_margin, pinky_margin, thumb_margin',
)
fit_check.stop_if_failed('14')
