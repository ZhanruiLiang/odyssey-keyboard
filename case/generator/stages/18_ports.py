"""Stage 18: the USB port and the power switch in the back wall.

  USB-C    a CoolGear CG-U3CMCF-PM panel extender. Its 32 x 7 x 2 mm plate lies against the inside
           of the wall. The wall gets a slot for the port and two holes for #4-40 screws.
  switch   a G-Switch SS-12F13-G070 slide switch. The wall gets a slot for its lever, and a recess
           inside that holds its frame.

Takes:    the frame helpers and the USB port's place (12); the top of the insert holes (14); case
          and palm with their ears (17).
Provides: case          with the ports
          switch_frame  the switch's frame on the wall
"""

LEVER_CLEARANCE = setting('SW_CL', 0.35)  # clearance around the switch's lever
SWITCH_RECESS = setting('SW_INSET', 1.0)  # depth of the recess
SW_INSET_CL = setting('SW_INSET_CL', 0.3)  # clearance around the switch's frame
LEVER_WIDTH, LEVER_HEIGHT, LEVER_TRAVEL = 5.4, 3.8, 3.2
FRAME_HALF_W, FRAME_HALF_H = 11.6, 3.75  # the switch's frame with its ears
SWITCH_GAP = setting('SW_GAP', 4.3)  # along the wall from the end of the port's plate, 32 wide, to the switch's frame


def switch_place(gap):
    """x of the switch's middle, toward the pinky side of the port. Rounded to a micrometre, so that the sum does
    not differ in the last digit.
    """
    return usb_x - round(16 + FRAME_HALF_W + gap, 6)


switch_x = setting('SW_X', switch_place(SWITCH_GAP))
switch_z = setting('SW_Z', usb_z)
check_wall('switch_offset', SWITCH_GAP, switch_x, 12, switch_place)
switch_frame, switch_chord, switch_normal, switch_wall_high, switch_wall_low = chord_frame(
    switch_x - 12, switch_x + 12, switch_x, switch_z
)


def rounded_rect(half_w, half_h, radius):
    rect = shapely.box(-half_w, -half_h, half_w, half_h)
    return rect.buffer(-radius).buffer(radius, quad_segs=12)


# ---------------------------------------------------------------- cuts
THROUGH = -8.0, 1.0  # depth of a hole through the wall, measured from its inside
slot_half_w = (LEVER_WIDTH + LEVER_TRAVEL) / 2 + LEVER_CLEARANCE
slot_half_h = LEVER_HEIGHT / 2 + LEVER_CLEARANCE
recess_half_w, recess_half_h = FRAME_HALF_W + SW_INSET_CL, FRAME_HALF_H + SW_INSET_CL
usb_pad = frame_solid(shapely.box(-17, -4.5, 17, 4.5), -1.2, 0.0, usb_frame)
port_cuts = [frame_solid(rounded_rect(6.75, 3.75, 2.0), *THROUGH, usb_frame)]
port_cuts += [
    frame_solid(Point(x, 0).buffer(1.5, quad_segs=8), *THROUGH, usb_frame) for x in (-12.5, 12.5)
]
port_cuts += [
    frame_solid(rounded_rect(slot_half_w, slot_half_h, 0.5), *THROUGH, switch_frame),
    frame_solid(rounded_rect(recess_half_w, recess_half_h, 0.5), -SWITCH_RECESS, 1.0, switch_frame),
]
volume_before = case.volume()
case = (case + usb_pad) - m3.Manifold.batch_boolean(port_cuts, m3.OpType.Add)

if SETTINGS.get('PORTSDUMP'):
    with open(SETTINGS['PORTSDUMP'], 'w') as f:  # for components/source/mocks.py
        json.dump({'switch': switch_frame.tolist(), 'usb': usb_frame.tolist()}, f, indent=1)

# ---------------------------------------------------------------- reports
controller_usb = controller_xy(*usb_mouth)
print(
    'ports: USB-C extender centre (%.2f, %.2f, %.1f) on the inner chord x %.1f..%.1f (inner face off'
    ' the chord %.2f..%.2f mm), wall normal (%.4f, %.4f); slot 13.5 x 7.5 r2, holes 2 x 3.0 at +-12.5,'
    ' pad 34 x 9; the controller USB-C mouth at (%.1f, %.1f): %.1f mm in x from the port'
    % (
        *usb_frame[:2, 3],
        usb_z,
        *usb_chord[:, 0],
        usb_wall_low,
        usb_wall_high,
        *usb_normal,
        *controller_usb,
        controller_usb[0] - usb_x,
    )
)
print(
    'ports: slide switch (inset) centre (%.2f, %.2f, %.1f), chord x %.1f..%.1f (face off it'
    ' %.2f..%.2f), normal (%.4f, %.4f); slot %.2f x %.2f r0.5, recess %.1f x %.1f x %.1f deep; switch'
    ' frame end -> plate end %.1f mm; case volume %+.1f mm3'
    % (
        *switch_frame[:2, 3],
        switch_z,
        *switch_chord[:, 0],
        switch_wall_low,
        switch_wall_high,
        *switch_normal,
        2 * slot_half_w,
        2 * slot_half_h,
        2 * recess_half_w,
        2 * recess_half_h,
        SWITCH_RECESS,
        (usb_x - 16) - (switch_x + FRAME_HALF_W),
        case.volume() - volume_before,
    )
)


def ear_gap(centre, frame, half_length):
    """Distance, seen from above, from an ear to a part on the wall that is 2 * half_length wide."""
    middle, along = frame[:2, 3], frame[:2, 0]
    part = LineString([middle - half_length * along, middle + half_length * along])
    return Point(centre).distance(part) - EAR_D / 2


def report_new_ear(name, centre, part):
    above_hole = vertical_cylinder(centre, INSERT_HOLE, insert_hole_top, 400) - part
    bottoms = [
        np.asarray(piece.bounding_box())[2]
        for piece in above_hole.decompose()
        if piece.volume() > 1e-3
    ]
    foot_void = vertical_cylinder(centre, EAR_D, COVER_T, COVER_T + 1.0) - part
    print(
        '  new post %-10s at (%6.1f, %6.1f), s %+.1f: top z %.1f, material above the insert hole %.2f'
        ' mm, post foot void %.3f mm3'
        % (
            name,
            *centre[:2],
            seam_s_of(centre),
            float(top_spline.ev(centre[1], centre[0])),
            min(bottoms or [np.nan]) - insert_hole_top,
            foot_void.volume(),
        )
    )


for name, centre in case_corner_ears + case_seam_ears:
    print(
        'ports: ear %-16s -> USB plate %.1f mm, -> switch frame %.1f mm (plan)'
        % (name, ear_gap(centre, usb_frame, 17), ear_gap(centre, switch_frame, 12))
    )
for ears, part in ((case_seam_ears, case), (palm_seam_ears, palm)):
    for name, centre in ears:
        report_new_ear(name, centre, part)
