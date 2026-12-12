"""Stage 12: the controller board, the rails that hold it, and the USB-C port.

The controller board (45 x 86 mm) lies flat on the bottom cover, under the shelf, with its parts up.
Its USB-C port points to the back. With the cover off, the board slides in from the back between two
rails, up to a stop. The battery lies under it.

A short cable, the extender, leads from a USB-C port in the case's back wall to the one on the
board. To place the port, the board is first put REFERENCE_GAP from the wall. The board is then moved
forward, to leave room for the cable to bend.

Coordinates on the board: u along it, to the back; w across it, to the inner side; z up; the origin
is its centre. Coordinates of a port in the wall: x along the wall, y into the case, z up.

Takes:    the controller's reserved box (00) and room (09); the outline; the board clearance (11).
Provides: controller_frame, controller_xy  board coordinates to world: as a matrix / for a plan
                                           point
          BOARD_HALF_L, usb_mouth          the board's half length; its USB-C mouth (u, w)
          controller, grown_controller     the controller as a solid (left and right merged); with
                                           0.5 mm of clearance
          left_controller                  the left controller alone
          controller_rails, rails_plan     the rails as a solid / in plan
          RAIL_END_CLEARANCE, RAIL_STOP_T  end clearance and thickness of the front stop
          usb_extender                     the USB-C extender as a solid
          usb_x, usb_z                     centre of the USB port
          usb_frame, usb_chord, usb_normal, usb_wall_low, usb_wall_high
                                           the port's frame on the wall, as chord_frame gives it
          frame_solid, chord_frame, check_wall
                                           helpers for wall ports
          cable_channels                   flat cable channels along the cover: (name, plan,
                                           length)
"""

from scipy.ndimage import maximum_filter

# ---- rails
RAIL_SIDE = setting('RAIL_SIDE', 0.4)  # clearance beside the board
RAIL_WALL = setting('RAIL_WALL', 1.6)  # wall thickness
RAIL_LEDGE = setting('RAIL_LEDGE', 2.0)  # width of the ledge under the board
RAIL_LIP_W = setting('RAIL_LIP_W', 1.5)  # the lip over the board: width, thickness
RAIL_LIP_T = setting('RAIL_LIP_T', 1.5)
RAIL_TOP_CLEARANCE = setting('RAIL_TOPCLR', 0.35)  # clearance between the board and the lip
RAIL_END_CLEARANCE = setting('RAIL_ENDCLR', 0.2)  # clearance at the front stop
RAIL_STOP_T = setting('RAIL_STOP_T', 1.6)  # thickness of the front stop
RAIL_EMBED = setting('RAIL_EMBED', 0.5)  # the rails sink this deep into the cover
RAIL_FLARE = setting('RAIL_FLARE', 0.8)  # the rails widen at the back: by this much, and over this length
RAIL_FLARE_L = setting('RAIL_FLARE_L', 0.8)
BATTERY_HEIGHT = setting('RAIL_BATT', 6.0)  # height of the battery slot

# ---- controller board
BOARD_HALF_L = 43.0  # half length
BOARD_HALF_W = 22.5  # half width
CONTROLLER_THICKNESS = setting('CTRL_T', 1.6)
REFERENCE_GAP = setting('CTRL_GAP', 24.0)  # distance from the board to the back wall, to place the port
EXTENDER_CLEARANCE = setting('CTRL_EXTCLR', 1.0)  # clearance to the extender and its cable
PIN_ROOM = 1.75  # for the ends of pins under the board
controller_bottom_z = COVER_T + BATTERY_HEIGHT + 1.0 + PIN_ROOM  # underside of the board
controller_top_z = controller_bottom_z + CONTROLLER_THICKNESS

# ---- USB cable, from the extender up to the controller
USB_BEND_R = setting('USB_BEND_R', 10.0)  # how tightly it can bend, measured at its centre
USB_CABLE_D = setting('USB_CD', 4.5)  # thickness

# ---------------------------------------------------------------- the board's reference position
inner_wall = case_outline.buffer(-OUTER_WALL_T, join_style=1).exterior


def board_axes():
    """The directions of u and w, seen from above."""
    corners = np.asarray(controller_box.exterior.coords[:-1])
    edges = [corners[(i + 1) % 4] - corners[i] for i in range(4)]
    along = unit(max(edges, key=np.linalg.norm))
    if along[1] <= 0:
        along = -along
    return along, np.array([along[1], -along[0]])


U_AXIS, W_AXIS = board_axes()


def back_wall_gap(centre):
    """Distance along u from a board with this centre to the back wall."""
    wall = np.asarray(inner_wall.coords)
    gaps = []
    for w in np.linspace(-BOARD_HALF_W, BOARD_HALF_W, 19):
        edge_point = centre + BOARD_HALF_L * U_AXIS + w * W_AXIS
        along, across = (wall - edge_point) @ U_AXIS, (wall - edge_point) @ W_AXIS
        i = np.nonzero(np.sign(across[:-1]) != np.sign(across[1:]))[0]
        hits = along[i] - across[i] * (along[i + 1] - along[i]) / (across[i + 1] - across[i])
        behind = hits > -BOARD_HALF_L
        gaps.append(float(hits[behind].min()) if behind.any() else 999.0)
    return min(gaps)


def board_frame(centre):
    frame = np.eye(4)
    frame[:2, 0], frame[:2, 1], frame[:2, 3] = U_AXIS, W_AXIS, centre
    return frame


box_centre = np.asarray(controller_room.centroid.coords[0])
reference_centre = box_centre + (back_wall_gap(box_centre) - REFERENCE_GAP) * U_AXIS

# ---------------------------------------------------------------- the controller's real shape
# The shape is read from the 3D models pcb/render3d/controller_*.glb: the height of the parts in
# each square mm of the board, above and below it. In the models (in mm here), the left board is at
# x 100 to 145 and y 50 to 136, the right one at x 155 to 200. The parts point down; the board is
# from 0 to 1.6.
BOARD_CENTRE_Y = 93.0
LEFT_CENTRE_X, RIGHT_CENTRE_X = 122.5, 177.5
CELL_U = np.arange(-BOARD_HALF_L, BOARD_HALF_L + 1e-9, 1.0)
CELL_W = np.arange(-BOARD_HALF_W, BOARD_HALF_W + 1e-9, 1.0)


def model_points(path):
    """Points all over the model of a controller board, in mm, as (x, y, depth)."""
    model = trimesh.load(path).to_geometry()
    samples, _ = trimesh.sample.sample_surface(model, 400000, seed=3)
    points = np.r_[samples, model.vertices] * 1000.0
    return points[:, 0], points[:, 2], points[:, 1]


def cell_heights(u, w, depth):
    """Height of the parts in each square, above the board and below it."""
    cells = (
        np.clip(np.floor(u - CELL_U[0]).astype(int), 0, len(CELL_U) - 2),
        np.clip(np.floor(w - CELL_W[0]).astype(int), 0, len(CELL_W) - 2),
    )
    above = np.zeros((len(CELL_U) - 1, len(CELL_W) - 1))
    below = np.zeros_like(above)
    np.maximum.at(above, cells, np.maximum(-depth, 0.0))
    np.maximum.at(below, cells, np.maximum(depth - CONTROLLER_THICKNESS, 0.0))
    return above, below


def find_usb_mouth(u, w, depth):
    """Find the USB-C port on the nice!nano: its opening (u, w), and its height above the board."""
    receptacle = (depth < -10.5) & (np.abs(w - 11.0) < 6.0) & (u > 24.0)
    if receptacle.sum() > 50:
        mouth = float(np.max(u[receptacle])), float(np.median(w[receptacle]))
        height = float(-depth[receptacle].min() - 1.6)
    else:
        mouth, height = (BOARD_HALF_L - 11.5, 11.0), 11.3
    return mouth, height


def default_model(side):
    return os.path.join(PCB_DIR, 'render3d', 'controller_%s.glb' % side)


left_model = SETTINGS.get('CTRL_GLB', default_model('L'))
x, y, depth = model_points(left_model)
left_u, left_w = BOARD_CENTRE_Y - y, LEFT_CENTRE_X - x
left_parts = cell_heights(left_u, left_w, depth)
usb_mouth, usb_height = find_usb_mouth(left_u, left_w, depth)

# The right board is not an exact mirror image: two connectors are turned round. The case has room
# for both boards.
both_parts = left_parts
right_model = SETTINGS.get('CTRL_GLB_R', default_model('R'))
if BOARD_UNION and os.path.exists(right_model):
    x, y, depth = model_points(right_model)
    right_parts = cell_heights(BOARD_CENTRE_Y - y, x - RIGHT_CENTRE_X, depth)
    both_parts = tuple(map(np.maximum, left_parts, right_parts))
    raised_above, raised_below = (both - left for both, left in zip(both_parts, left_parts))
    print(
        'board union: controller_R.glb mirrored: %d cells raised (parts up to +%.2f mm, pins up to'
        ' +%.2f mm over the left envelope)'
        % (
            ((raised_above > 1e-6) | (raised_below > 1e-6)).sum(),
            raised_above.max(),
            raised_below.max(),
        )
    )
del x, y, depth, left_u, left_w
parts_above, parts_below = both_parts[0].max(), both_parts[1].max()
print(
    'controller model %s: parts up to %.2f above the board top, pins %.2f below the bottom; USB-C'
    ' receptacle mouth u %.1f w %.1f, centre %.1f above the top'
    % (os.path.basename(left_model), parts_above, parts_below, *usb_mouth, usb_height)
)


# ---------------------------------------------------------------- wall ports
def wall_y(x):
    """y of the inside of the back wall."""
    crossing = LineString([(x, -300), (x, 300)]).intersection(inner_wall)
    return max(point.y for point in getattr(crossing, 'geoms', [crossing]))


def wall_is_straight(x, half_w):
    """Is there a back wall around x, straight enough for a port that is 2 * half_w wide?"""
    left, _, right, _ = inner_wall.bounds
    straight = False
    if left < x - half_w and x + half_w < right:
        xs = np.linspace(x - half_w, x + half_w, 21)
        ys = np.array([wall_y(q) for q in xs])
        straight = np.abs(ys - np.interp(xs, xs[[0, -1]], ys[[0, -1]])).max() <= 1.0
    return straight


def check_wall(option, value, x, half_w, x_of):
    """Stop if a port's place isn't good. x_of gives the place for a value of the option."""
    if not wall_is_straight(x, half_w):
        values = np.arange(-200.0, 200.0, 0.5)
        good = values[[wall_is_straight(x_of(q), half_w) for q in values]]
        limits = 'from %g to %g' % (good.min(), good.max()) if len(good) else 'different'
        sys.exit(
            'case.%s is %g, but must be %s: the back wall is not straight there' % (option, value, limits)
        )


def check_port_height(x, half_w):
    """Stop if what is behind the port hits the ledge of the cover, or the top of the case."""
    ledge_top = COVER_T + LEDGE_HEIGHT + max(COVER_INSET + LEDGE_WIDTH - OUTER_WALL_T, 0.0)
    xs = np.linspace(x - half_w, x + half_w, 9)
    top = min(float(top_spline.ev(wall_y(q) - 2.0, q)) for q in xs) - TOP_T
    least, most = ledge_top + PORT_HALF_H - 0.2, top - PORT_HALF_H
    if not least - 1e-6 <= usb_z <= most:  # odyssey.py raises a low port to this least, summed in another order
        sys.exit(
            'case.usb_port_height is %g, but must be from %.1f to %.1f: between the ledge of the bottom'
            ' cover (cover_thickness, cover_ledge) and the top of the case' % (usb_z, least, most)
        )


PORT_HALF_H = 3.5  # half height of the USB port's plate


def frame_solid(section_xz, y0, y1, frame):
    """A shape on the wall, given in x and z, made solid along y."""
    section = m3.CrossSection([np.asarray(orient(section_xz, 1.0).exterior.coords[:-1], float)])
    axes = np.array([[1, 0, 0, 0], [0, 0, 1, y0], [0, 1, 0, 0], [0, 0, 0, 1]], float)
    return m3.Manifold.extrude(section, y1 - y0).transform((frame @ axes)[:3, :4])


def chord_frame(x0, x1, x_origin, z):
    """Coordinates for a port in the back wall. The wall is slightly curved, so they lie on the
    straight line between its points at x0 and x1.

    Returns the coordinates' matrix, the line's ends, its direction out of the case, and how far the
    wall is behind the line, at most and at least.
    """
    ends = np.array([[x, wall_y(x)] for x in (x0, x1)])
    along = unit(ends[1] - ends[0])
    outward = np.array([-along[1], along[0]])
    if outward[1] <= 0:
        outward = -outward
    frame = np.eye(4)
    frame[:3, 0] = np.r_[along, 0]
    frame[:3, 1] = np.r_[-outward, 0]
    frame[:3, 3] = np.r_[ends[0] + along * (x_origin - ends[0][0]) / along[0], z]
    wall = [np.array([x, wall_y(x)]) for x in np.linspace(x0, x1, 41)]
    behind = np.array([(point - ends[0]) @ outward for point in wall])
    return frame, ends, outward, float(behind.max()), float(behind.min())


# ---------------------------------------------------------------- USB-C extender
usb_mouth_x = (reference_centre + usb_mouth[0] * U_AXIS + usb_mouth[1] * W_AXIS)[0]
usb_z = setting('USB_Z', 13.0)
USB_OFFSET = setting('USB_PORTDX', 20.0)  # in x from the controller's USB-C socket to the port, toward the pinky side


def usb_place(offset):
    """x of the port's middle."""
    return float(np.round(usb_mouth_x - offset, 1))


def straight_offset(offset):
    """The least offset from this one at which the back wall is straight for the port. Beside the controller the wall
    curves into the back corner, more so with a large corner_radius: there the port moves on, toward the pinky side.
    """
    tried = offset + np.arange(0.0, 60.0, 0.5)
    straight = [q for q in tried if wall_is_straight(usb_place(q), 16)]
    return float(straight[0]) if straight else offset


usb_offset = USB_OFFSET if 'USB_XC' in SETTINGS else straight_offset(USB_OFFSET)
if usb_offset != USB_OFFSET:
    print(
        '[case] usb_port_offset %g: the back wall curves into the corner there (corner_radius %g), so the port is'
        ' at %g' % (USB_OFFSET, setting('CORNER', 20), usb_offset)
    )
usb_x = setting('USB_XC', usb_place(usb_offset))
check_wall('usb_port_offset', USB_OFFSET, usb_x, 16, usb_place)
check_port_height(usb_x, 16)
usb_frame, usb_chord, usb_normal, usb_wall_high, usb_wall_low = chord_frame(
    usb_x - 16, usb_x + 16, usb_x, usb_z
)
usb_frame[:3, 3] = np.r_[usb_chord.mean(0), usb_z]


def extender_solid():
    """The extender's port, with its two screws and nuts."""

    def block(half_x, y0, y1, half_z):
        return frame_solid(shapely.box(-half_x, -half_z, half_x, half_z), y0, y1, usb_frame)

    def rod(x, radius, y0, y1):
        return frame_solid(Point(x, 0).buffer(radius, quad_segs=8), y0, y1, usb_frame)

    screws_x = (-12.5, 12.5)
    plate = block(16, 0.0, 2.0, 3.5)
    rear_body = block(11, 2.0, 10.0, 3.2)
    middle = block(6, 10.0, 22.0, 3.0)
    cable_boot = block(4, 22.0, 28.0, 2.6)
    nuts = [rod(x, 3.665, 2.0, 4.4) for x in screws_x]
    screws = [rod(x, 1.42, -6.0, 12.0) for x in screws_x]
    parts = [plate, rear_body, middle, cable_boot] + nuts + screws
    return m3.Manifold.batch_boolean(parts, m3.OpType.Add)


usb_extender = extender_solid()


# ---------------------------------------------------------------- the board's position
def extender_front():
    """u of the extender's front, where the board could touch it."""
    z0, z1 = (
        controller_bottom_z - parts_below - EXTENDER_CLEARANCE,
        controller_top_z + parts_above + EXTENDER_CLEARANCE,
    )
    half_w = BOARD_HALF_W + EXTENDER_CLEARANCE
    zone = m3.Manifold.cube([400.0, 2 * half_w, z1 - z0]).translate([-200.0, -half_w, z0])
    to_board = np.linalg.inv(board_frame(reference_centre))[:3, :]
    hit = usb_extender.transform(to_board) ^ zone
    return BOARD_HALF_L + EXTENDER_CLEARANCE if hit.is_empty() else float(hit.bounding_box()[0])


def cable_bend_gap():
    """The room between extender and board for the cable to bend up over the board's edge, and past the parts on it."""
    bend_centre_height = usb_z + USB_BEND_R - controller_top_z
    outer_radius = USB_BEND_R + USB_CABLE_D / 2 + EXTENDER_CLEARANCE
    gap = float(np.sqrt(max(outer_radius**2 - bend_centre_height**2, EXTENDER_CLEARANCE**2)))
    cable_w = (usb_frame[:2, 3] - reference_centre) @ W_AXIS
    beside = np.abs(CELL_W[:-1] + 0.5 - cable_w) < USB_CABLE_D / 2 + EXTENDER_CLEARANCE + 0.5
    for u, heights in zip(CELL_U[1:], both_parts[0][:, beside]):
        height = heights.max(initial=0.0)
        if height > 0.05:
            below_centre = max(bend_centre_height - height, 0.0)
            reach = np.sqrt(max(outer_radius**2 - below_centre**2, 0.0))
            gap = max(gap, float(reach - (BOARD_HALF_L - u)))
    return gap


extender_u, bend_gap = extender_front(), cable_bend_gap()
board_move = (extender_u - bend_gap) - BOARD_HALF_L  # negative: forward
controller_centre = reference_centre + board_move * U_AXIS
controller_frame = board_frame(controller_centre)


def controller_xy(u, w):
    return controller_centre + u * U_AXIS + w * W_AXIS


# ---------------------------------------------------------------- controller and rails as solids
def controller_solid(heights, grow=0.0):
    """The controller board and its parts, as a solid. grow: clearance on all sides."""

    def block(u0, u1, w0, w1, z0, z1):
        cube = m3.Manifold.cube([u1 - u0, w1 - w0, z1 - z0])
        return cube.translate([u0, w0, z0]).transform(controller_frame[:3, :])

    def part_block(i, first, last, height, above):
        """A block for a run of neighbouring squares with the same height."""
        if above:
            z0, z1 = controller_top_z - 0.01, controller_top_z + height + grow
        else:
            z0, z1 = controller_bottom_z - height - grow, controller_bottom_z + 0.01
        u0, u1 = CELL_U[i] - grow, CELL_U[i + 1] + grow
        return block(u0, u1, CELL_W[first] - grow, CELL_W[last + 1] + grow, z0, z1)

    size = [
        2 * BOARD_HALF_L + 2 * grow,
        2 * BOARD_HALF_W + 2 * grow,
        controller_top_z - controller_bottom_z + 2 * grow,
    ]
    board = m3.Manifold.cube(size).translate(
        [-BOARD_HALF_L - grow, -BOARD_HALF_W - grow, controller_bottom_z - grow]
    )
    blocks = [board.transform(controller_frame[:3, :])]
    for side_heights, above in zip(heights, (True, False)):
        if grow > 0:
            side_heights = maximum_filter(side_heights, size=2 * int(np.ceil(grow)) + 1)
        for i, row in enumerate(np.ceil(side_heights / 0.25) * 0.25):
            first = 0
            while first < len(row):
                last = first
                while last + 1 < len(row) and row[last + 1] == row[first]:
                    last += 1
                if row[first] > 0.05:
                    blocks.append(part_block(i, first, last, row[first], above))
                first = last + 1
    return m3.Manifold.batch_boolean(blocks, m3.OpType.Add)


rail_outer_w = BOARD_HALF_W + RAIL_SIDE + RAIL_WALL
rail_front_u = -BOARD_HALF_L - RAIL_END_CLEARANCE - RAIL_STOP_T


def rails_solid():
    """The two rails that the controller board slides into, with stops at the front.

    Built in the board's own axes (u along the board, w across it, z up), then moved to its place.
    """
    u0, u1 = rail_front_u, BOARD_HALF_L
    z0 = COVER_T - RAIL_EMBED
    lip_z = controller_top_z + RAIL_TOP_CLEARANCE
    top_z = lip_z + RAIL_LIP_T
    inner_w = BOARD_HALF_W + RAIL_SIDE

    def rail(side):
        """One of the two rails. side: +1 or -1 in w."""
        profile = [
            (BOARD_HALF_W - RAIL_LEDGE, z0),
            (rail_outer_w, z0),
            (rail_outer_w, top_z),
            (BOARD_HALF_W - RAIL_LIP_W, top_z),
            (BOARD_HALF_W - RAIL_LIP_W, lip_z),
            (inner_w, lip_z),
            (inner_w, controller_bottom_z),
            (BOARD_HALF_W - RAIL_LEDGE, controller_bottom_z),
        ]
        profile = [(side * w, z) for w, z in profile]
        if side < 0:
            profile = profile[::-1]
        # extrude makes it upright: this matrix lays it down along u
        along_u = np.array([[0, 0, 1, u0], [1, 0, 0, 0], [0, 1, 0, 0]], float)
        return m3.Manifold.extrude(m3.CrossSection([profile]), u1 - u0).transform(along_u)

    def front_stop(side):
        near, far = BOARD_HALF_W - RAIL_LEDGE - 1.0, inner_w + 0.5 * RAIL_WALL
        w0, w1 = (near, far) if side > 0 else (-far, -near)
        return m3.Manifold.cube([RAIL_STOP_T, w1 - w0, (lip_z - 0.3) - z0]).translate([u0, w0, z0])

    def lead_in():
        """The cut that widens the rails at the back."""

        def mouth(u, grow_w, grow_z):
            height = (lip_z + grow_z) - (controller_bottom_z - grow_z)
            slab = m3.Manifold.cube([0.01, 2 * (inner_w + grow_w), height])
            return slab.translate([u, -(inner_w + grow_w), controller_bottom_z - grow_z])

        # half a mm longer, so that it cuts all the way through
        scale = (RAIL_FLARE_L + 0.5) / RAIL_FLARE_L
        start = mouth(u1 - RAIL_FLARE_L - 0.05, -0.05, -0.03)
        end = mouth(u1 + 0.5, RAIL_FLARE * scale, 0.7 * RAIL_FLARE * scale)
        return m3.Manifold.batch_hull([start, end])

    def rounded_plan():
        """Round the rails' outer corners, as the front ones are close to ears."""
        radius = RAIL_SIDE + RAIL_WALL
        plan = m3.CrossSection.square([u1 - u0 + 0.02, 2 * rail_outer_w + 0.02])
        plan = plan.translate([u0 - 0.01, -rail_outer_w - 0.01])
        plan = plan.offset(-radius, m3.JoinType.Round, circular_segments=48)
        plan = plan.offset(radius, m3.JoinType.Round, circular_segments=48)
        return m3.Manifold.extrude(plan, top_z - z0 + 2.0).translate([0.0, 0.0, z0 - 1.0])

    parts = [rail(1.0), front_stop(1.0), rail(-1.0), front_stop(-1.0)]
    rails = m3.Manifold.batch_boolean(parts, m3.OpType.Add) - lead_in()
    return (rails ^ rounded_plan()).transform(controller_frame[:3, :])


controller = controller_solid(both_parts)
grown_controller = controller_solid(both_parts, 0.5)
controller_rails = rails_solid()
left_controller = controller_solid(left_parts)
rails_plan = Polygon(
    [
        controller_xy(u, w)
        for u, w in (
            (rail_front_u, -rail_outer_w),
            (BOARD_HALF_L, -rail_outer_w),
            (BOARD_HALF_L, rail_outer_w),
            (rail_front_u, rail_outer_w),
        )
    ]
)
rails_plan = rails_plan.buffer(-(RAIL_SIDE + RAIL_WALL), join_style=1).buffer(
    RAIL_SIDE + RAIL_WALL, join_style=1
)

# ---------------------------------------------------------------- flat cable channels
# A flat cable runs along the cover, from its connector on a key board to the rails, and there up
# over the rail. It needs a channel unless its connector is right above the rails. These are the (u,
# w) of the connectors J3 and J5 on the controller board.
CONTROLLER_FFC = {'well': (-9.0, -18.7), 'thumb': (-34.0, 1.5)}


def ribbon_channel(connector):
    """A connector's channel as (name, outline, length), or None."""
    local = np.array([connector.x, connector.y, -BOARD_HALF - connector.height, 1.0])
    start = (BOARD_KEYS[connector.kid]['T'] @ local)[:2]
    if connector.ffc_w <= 0 or rails_plan.contains(Point(start)):
        channel = None
    else:
        target = Point(controller_xy(*CONTROLLER_FFC[connector.name.split()[0]]))
        end = np.asarray(shapely.ops.nearest_points(rails_plan.exterior, target)[0].coords[0])
        path = LineString([start, end + connector.ffc_w * unit(end - start)])
        plan = path.buffer(connector.ffc_w / 2 + FLEX_CLEARANCE, cap_style=2).difference(rails_plan)
        channel = connector.name, largest_polygon(plan.buffer(0)), np.linalg.norm(end - start)
    return channel


cable_channels = [channel for channel in map(ribbon_channel, connectors) if channel]

# ---------------------------------------------------------------- report
with_channel = [name for name, _, _ in cable_channels]
without_channel = [c.name for c in connectors if c.ffc_w > 0 and c.name not in with_channel]
print(
    'FFC channels: %s; none for %s (J1 over the controller rails)'
    % (
        ', '.join('%s %.1f mm to the rails' % (name, length) for name, _, length in cable_channels),
        ', '.join(without_channel) or 'nothing',
    )
)
print(
    'controller vs USB-C extender: extender front face at u %.2f (board frame, reference placement),'
    ' board back edge u %.1f + cable bend gap %.2f (R %.1f, OD %.1f, clearance %.1f) -> moved %+.2f mm'
    ' along the axis (%s); now: extender vs board + parts %.4f mm3, min gap %.2f mm'
    % (
        extender_u,
        BOARD_HALF_L,
        bend_gap,
        USB_BEND_R,
        USB_CABLE_D,
        EXTENDER_CLEARANCE,
        board_move,
        'forward' if board_move < 0 else 'back',
        (usb_extender ^ controller).volume(),
        usb_extender.min_gap(controller, 10.0),
    )
)
print(
    'controller: board centre (%.1f, %.1f), axis (%.4f, %.4f) (BPX axis), back edge %.1f mm in front of'
    ' the back wall inner face (was %.1f at the box), underside z %.2f, top z %.2f, parts top z %.2f;'
    ' corners %s; USB-C receptacle mouth (%.1f, %.1f) (no plug modelled)'
    % (
        *controller_centre,
        *U_AXIS,
        back_wall_gap(controller_centre),
        back_wall_gap(box_centre),
        controller_bottom_z,
        controller_top_z,
        controller_top_z + parts_above,
        ' '.join(
            '(%.1f %.1f)' % tuple(controller_xy(u, w))
            for u in (-BOARD_HALF_L, BOARD_HALF_L)
            for w in (-BOARD_HALF_W, BOARD_HALF_W)
        ),
        *controller_xy(*usb_mouth),
    )
)
print(
    'controller vs PCB clearance (CFLEX, already +%.1f): %.4f mm3; rails vs the controller %.4f mm3;'
    ' rails %.0f mm3'
    % (
        FLEX_CLEARANCE,
        (controller ^ flex_room).volume(),
        (controller ^ controller_rails).volume(),
        controller_rails.volume(),
    )
)
clearances = [
    *piece_rooms.items(),
    *((name, room) for name, _, room in connector_rooms),
    *(('bend %s|%s' % (bend['a'], bend['b']), bend['m']) for bend in board_bends),
    *((lip.name + ' lip', solid) for lip, solid in zip(left_lips + extra_right_lips, lip_rooms)),
    ('T slide', thumb_slide_room),
]
for name, solid in clearances:
    clash = controller ^ solid
    if clash.volume() > 1e-4:
        bounds = np.asarray(clash.bounding_box()).round(1)
        print(
            '  controller clash with %s clearance: %.3f mm3, bbox %s'
            % (name, clash.volume(), bounds)
        )

# ---------------------------------------------------------------- fit check (see fit.py)

fit_check.begin()
fit_check.pair(
    'cover top',
    'lowest part under the keys (socket, switch pins, pegs)',
    fit_check.PART_ROOM,
    fit_check.lowest_part(KEYS) - COVER_T,
    'cover_thickness; the keys follow it after python tools/assets.py inputs',
)
fit_clash = fit_check.volume_of(controller, flex_room)
fit_check.overlap(
    'controller',
    'board clearance (%s)'
    % (
        fit_check.worst(controller, clearances)[1]
        if fit_clash > fit_check.MOST_OVERLAP
        else 'boards, connectors, bends, lips, thumb slide'
    ),
    fit_clash,
    'battery_slot, cover_thickness, usb_cable_bend_radius, reserve_header_space, the thumb options in [layout]',
)
fit_check.stop_if_failed('12')
