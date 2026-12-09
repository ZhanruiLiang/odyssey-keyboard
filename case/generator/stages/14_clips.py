"""Stage 14: the clips that hold the boards, the holes for the inserts, and the bottom cover.

A clip is a small hook beside a lip on the board's edge, with a ledge under the lip. The clip's
underside slopes at 47 degrees, so it prints without support.

How the boards go in: the well board goes in back end first, about 1.5 mm too far forward. Its front
ends then snap over their clips. The thumb board's lower row slides forward onto its two clips, and
its other lips lie in pockets.

Two stiff hooks hold the thumb board at its two back corners. They hang from the top of
the case and don't bend. Instead, the board does: only a narrow arm joins its two rows of keys. With
the rows squeezed together, the upper row goes up past the hooks, and then springs back over them.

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


HOOK_REACH = setting('HOOK_REACH', 1.0)  # the hooks reach this far under the thumb board
HOOK_T = setting('HOOK_T', 3.0)  # thickness of their post, and of their ledge
HOOK_WIDTH = setting('HOOK_W', 6.7)
HOOK_HEIGHT = setting('HOOK_H', 12.0)  # height, before the part inside the case's wall is cut off
HOOK_FLARE_Z = setting('HOOK_FLARE_Z', 5.0)  # above this height, the post gets thicker
HOOK_FLARE = setting('HOOK_FLARE', 3.2)  # by this much
HOOK_ROOT_Z = setting('HOOK_ROOT', -0.55)  # top of the ledge at the post, from the board's middle
HOOK_TIP_Z = setting('HOOK_TIP', -1.1)  # and at its tip, lower so that the board slides up it
MAX_TUCK_OVERLAP = 0.5  # mm3 that may be in the way of the thumb board: thin enough to bend past
SQUEEZE = HOOK_REACH + 0.2  # how far the rows of keys are squeezed together
# a clip or hook that overlaps the case by less than this (mm3) goes on up into the top
MIN_EMBED = setting('MIN_EMBED', 20.0)
TO_THE_TOP = 60.0  # more than any post needs
# The upper row's way in, as (how far its back edge is below its place, how far squeezed). At the first, the back
# edge is below the hooks.
TUCK_PATH = [(drop, 1) for drop in (4.5, 3.75, 3, 2.25, 1.5, 0.75)]
TUCK_PATH += [(0.75, 0.85), (0.75, 0.7), (0.75, 0.4), (0.6, 0.35), (0.45, 0.3), (0.3, 0.2), (0.15, 0.1), (0, 0)]
TUCK_HOOK_DROP = 0.75  # the back edge is this far below its place when it goes back over the hooks
TUCK_FRONT_DROPS = np.arange(0, 3.01, 0.25)  # its front edge may be this far below its place until then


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


def fit(uncut, pick):
    """A clip or hook fitted to the case, with a longer post where it would hang loose.

    uncut(more_height) makes it; pick(solid) finds the piece to keep.
    """
    usual = uncut(0.0) ^ shell
    piece = pick(usual - no_clips)
    if piece is not None and embedded_volume(piece) < MIN_EMBED:
        piece = pick(usual + (uncut(TO_THE_TOP) ^ into_skin) - no_clips)
    return piece


def piece_with(point, solid):
    """The piece of a solid that contains a point, if any."""
    pieces = [q for q in solid.decompose() if q.volume() > 0.05]
    return next((q for q in pieces if contains_point(q, point)), None)


clips, clip_reports = [], []
for lip in left_lips:
    if lip.name in clip_lip_names:
        _, inside_tip, tip_thickness = uncut_clip(lip, 0.0)
        clip = fit(lambda height: uncut_clip(lip, height)[0], lambda q: piece_with(inside_tip, q))
        if clip is not None:
            clips.append(clip)
            report = dict(vol=clip.volume(), embed=embedded_volume(clip), c=lip.centre, t=tip_thickness)
        else:
            report = None
            print('  clip %-9s: NO TAB (ledge blocked)' % lip.name)
        clip_reports.append((lip.name, report))


# ---------------------------------------------------------------- hooks
def back_edge():
    """The straight back edge of the thumb board: x of its ends, and y, in U2's local coordinates.

    Only the part that the left and the right board share.
    """
    layouts = [thumb_layout] + ([right_thumb_layout] if BOARD_UNION else [])
    zones = [np.array(layout['zone']['poly']) for layout in layouts]
    y = max(zone[:, 1].max() for zone in zones)
    ends = [zone[zone[:, 1] > y - 0.01, 0] for zone in zones]
    return max(x.min() for x in ends), min(x.max() for x in ends), y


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
    start, end, edge = back_edge()
    for name, x0 in (('hook in', start), ('hook out', end - HOOK_WIDTH)):
        hook = fit(lambda height: uncut_hook(x0, x0 + HOOK_WIDTH, edge, height), largest_piece)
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


def tuck(front_drop, upper, lower, nearby_case):
    """How much of the upper row is in the way on its way in, at most: volume in the case, and in the lower row."""
    front, (_, _, back) = Polygon(BOARD_KEYS['U2']['island']).bounds[1], back_edge()
    at_rest = (upper ^ lower).volume()
    in_case, in_row = 0.0, 0.0
    for drop, squeezed in TUCK_PATH:
        front_now = front_drop * min(1.0, drop / TUCK_HOOK_DROP)
        move = tilted_in(front, back, front_now, drop, SQUEEZE * squeezed)
        moved = upper.transform(move[:3, :4])
        in_case = max(in_case, (moved ^ nearby_case).volume())
        in_row = max(in_row, (moved ^ lower).volume() - at_rest)
    return in_case, in_row


def check_tuck():
    """Stop if too much is in the way when the upper row of the thumb board goes in.

    The lower row is already in its place. The upper row goes in tilted, and turns up past the hooks. How far down
    its front edge must be, so that it hits neither the case nor the lower row, depends on where the keys are.
    """
    upper, lower = bare_row(('U2', 'U3')), bare_row(('N', 'T2', 'T3'))
    x0, y0, z0, x1, y1, z1 = upper.bounding_box()
    around = m3.Manifold.cube([x1 - x0 + 20, y1 - y0 + 20, z1 - z0 + 20])
    nearby_case = body ^ around.translate([x0 - 10, y0 - 10, z0 - 10])
    ways = [(*tuck(drop, upper, lower, nearby_case), drop) for drop in TUCK_FRONT_DROPS]
    worst_case, worst_row, front_drop = min(ways, key=lambda way: max(way[:2]))
    print('thumb tuck: the front edge is %.2f mm below its place' % front_drop)
    print(
        'thumb tuck: rows squeezed by %.2f mm: at most %.3f mm3 in the case, %.3f mm3 more in the lower'
        ' row' % (SQUEEZE, worst_case, worst_row)
    )
    if max(worst_case, worst_row) > MAX_TUCK_OVERLAP:
        sys.exit(
            'the thumb board does not go into the case (%.1f mm3 in the way of it, %.1f mm3 of its rows in each'
            ' other): set the thumb options in [layout] closer to the defaults' % (worst_case, worst_row)
        )


check_tuck()

# ---------------------------------------------------------------- insert holes
insert_hole_top = COVER_T + INSERT_HOLE_DEPTH
ABOVE_INSERT_HOLE = 1.0  # material left over a hole, at least


def cone(centre, z0, height, radius0, radius1):
    return m3.Manifold.cylinder(height, radius0, radius1, 64).translate([centre[0], centre[1], z0])


def insert_hole(centre):
    """The hole for a heat-set insert, with its widened entry."""
    radius = INSERT_HOLE / 2
    rim = np.asarray(Point(centre).buffer(radius).exterior.coords)
    deepest = float(top_spline.ev(rim[:, 1], rim[:, 0]).min()) - ABOVE_INSERT_HOLE - COVER_T
    if INSERT_HOLE_DEPTH > deepest:
        sys.exit(
            'case.insert_hole_depth (or insert_length + 1) is %g, but must be at most %.1f: the top of the'
            ' case is too low above the insert at (%.0f, %.0f)' % (INSERT_HOLE_DEPTH, deepest, *centre[:2])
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
