"""Stage 16: a window in the shelf for the display.

The display is a 0.91 inch 128 x 32 OLED module (SSD1306, Hansheng HS91L02W2C01): a small circuit
board with a glass panel on it. Its sizes below are from the datasheet, +-0.2 mm. It lies along the
inner side wall, pins to the back, with the glass level with the shelf. A pocket under the window
holds its board.

Coordinates on the module: s along it, to the back; w across it; n up, out of the shelf. The origin
is the middle of the glass's top.

Takes:    the shelf; the top on the fine grid (07); the interior's top (13); body.
Provides: body                               with the window and the pocket cut
          HAS_DISPLAY                        whether there is a display
          display_centre, display_along, display_across, display_normal
                                             the module's centre and its s, w and n directions
          WINDOW_HALF_L, WINDOW_HALF_W       half the window's length and width
          WINDOW_CHAMFER                     its chamfer
          display_module, display_wire_room  the module as a solid; the room for its wires
"""

# The module, in mm.
# case/scripts/display_plate.py reads the lines down to PIN_ROW, and that of DISPLAY_PCB_CLEARANCE, from
# this file as text.
DISPLAY_PCB_SIZE = (38.0, 12.0)  # length and width of its circuit board
DISPLAY_PCB_T = 1.2  # thickness
GLASS_LENGTH = 30.0
GLASS_WIDTH = 11.56
GLASS_HEIGHT = 1.4  # above the PCB
GLASS_START = 5.5  # from the pin end
PIN_ROW = 1.5  # the pins are this far from the module's end
HAS_DISPLAY = setting('OLED', 1.0) > 0.5
GLASS_CLEARANCE = setting('OLED_WC', 0.2)  # clearance around the glass
DISPLAY_PCB_CLEARANCE = setting('OLED_PC', 0.3)  # clearance around the PCB
WINDOW_CHAMFER = setting('OLED_CH', 0.4)  # 45 degree chamfer on the window's top edge
WINDOW_TO_EDGE = setting('OLED_WM', 10.1)  # from the window to where the wall's top edge starts to round
WINDOW_HALF_L = GLASS_LENGTH / 2 + GLASS_CLEARANCE
WINDOW_HALF_W = GLASS_WIDTH / 2 + GLASS_CLEARANCE


# ---------------------------------------------------------------- placing the module
def flat_shelf_range(column):
    """From where to where, in y, the top is exactly the shelf's plane, in a column of the fine
    grid.
    """
    plane = SHELF_PLANE[0] + SHELF_PLANE[1] * fine_x[column] + SHELF_PLANE[2] * fine_y
    is_flat = in_outline_fine[:, column] & (np.abs(top_z[:, column] - plane) < 0.02)
    flat_y = fine_y[is_flat & (fine_y > 0) & (fine_y < shelf_level_y + SHELF_LEVEL_ROUND)]
    return float(flat_y.min()) - FINE_STEP / 2, float(flat_y.max()) + FINE_STEP / 2


wall_x = inner_wall_x()
centre_x = wall_x - OUTER_ROUND - WINDOW_TO_EDGE - WINDOW_HALF_W
centre_column = int(np.argmin(np.abs(fine_x - centre_x)))
flat_front, flat_back = flat_shelf_range(centre_column)
centre_y = 0.5 * (flat_front + flat_back)

display_centre = np.array([centre_x, centre_y, float(shelf(centre_x, centre_y))])
display_normal = unit([-SHELF_PLANE[1], -SHELF_PLANE[2], 1.0])
display_along = unit([0.0, 1.0, SHELF_PLANE[2]])
display_across = np.cross(display_normal, display_along)
module_to_world = np.c_[display_along, display_across, display_normal, display_centre]


def module_box(s0, s1, w0, w1, n0, n1):
    """A box on the module, as a solid in the world."""
    box = m3.Manifold.cube([s1 - s0, w1 - w0, n1 - n0]).translate([s0, w0, n0])
    return box.transform(module_to_world)


# s of the board's two ends
pcb_far = -GLASS_LENGTH / 2 - (DISPLAY_PCB_SIZE[0] - GLASS_START - GLASS_LENGTH)
pcb_pins = GLASS_LENGTH / 2 + GLASS_START
pcb_half_w = DISPLAY_PCB_SIZE[1] / 2


# ---------------------------------------------------------------- window and pocket
# The display's board is only a little wider than its glass, so the window leaves a ledge just 0.32
# mm wide over the board. That is why the window's sides are vertical: sloped ones would leave it no
# thickness.
def window_cut():
    """What to cut out for the window: a shaft, with a bevel around its top."""
    length, width = WINDOW_HALF_L, WINDOW_HALF_W
    shaft = module_box(-length, length, -width, width, -GLASS_HEIGHT - 0.01, 0.51)
    chamfer_foot = module_box(-length, length, -width, width, -WINDOW_CHAMFER - 0.01, -WINDOW_CHAMFER)
    chamfer_top = module_box(
        -length - WINDOW_CHAMFER - 0.5,
        length + WINDOW_CHAMFER + 0.5,
        -width - WINDOW_CHAMFER - 0.5,
        width + WINDOW_CHAMFER + 0.5,
        0.5,
        0.51,
    )
    chamfer = m3.Manifold.batch_hull([chamfer_foot, chamfer_top])
    return m3.Manifold.batch_boolean([shaft, chamfer], m3.OpType.Add)


def pocket_cut():
    """The pocket for the board, from inside the case up to the board's top."""
    return module_box(
        pcb_far - DISPLAY_PCB_CLEARANCE,
        pcb_pins + DISPLAY_PCB_CLEARANCE,
        -DISPLAY_PCB_SIZE[1] / 2 - DISPLAY_PCB_CLEARANCE,
        DISPLAY_PCB_SIZE[1] / 2 + DISPLAY_PCB_CLEARANCE,
        -TOP_T - 3.0,
        -GLASS_HEIGHT,
    )


# Don't join these lines into one expression: the library would combine the solids in another order
# and make different triangles.
volume_before = body.volume()
window, pocket = window_cut(), pocket_cut()
if HAS_DISPLAY:
    body = body - (window + pocket)
print(
    'OLED: inner wall x %.2f, round start %.2f; window wall-side edge margin %.1f from the round (%.2f'
    ' from the outline); centre x %.2f; shelf flat length at x %.2f: y %.2f..%.2f -> centre y %.2f;'
    ' centre z %.2f; normal (%.4f %.4f %.4f), along (%.4f %.4f %.4f); removed %.1f mm3'
    % (
        wall_x,
        wall_x - OUTER_ROUND,
        WINDOW_TO_EDGE,
        wall_x - (centre_x + WINDOW_HALF_W),
        centre_x,
        fine_x[centre_column],
        flat_front,
        flat_back,
        centre_y,
        display_centre[2],
        *display_normal,
        *display_along,
        volume_before - body.volume(),
    )
)
print(
    'OLED: window %.2f x %.2f (+%.1f chamfer), pocket %.2f x %.2f, PCB top plane %.2f below the shelf;'
    ' ledges along: pin end %.2f, far end %.2f, sides %.2f'
    % (
        2 * WINDOW_HALF_L,
        2 * WINDOW_HALF_W,
        WINDOW_CHAMFER,
        pcb_pins - pcb_far + 2 * DISPLAY_PCB_CLEARANCE,
        DISPLAY_PCB_SIZE[1] + 2 * DISPLAY_PCB_CLEARANCE,
        GLASS_HEIGHT,
        pcb_pins - WINDOW_HALF_L,
        -WINDOW_HALF_L - pcb_far,
        pcb_half_w - WINDOW_HALF_W,
    )
)
centre_row = int(np.argmin(np.abs(fine_y - centre_y)))
inner_z, outer_z = interior_top[centre_row, centre_column], visible_top[centre_row, centre_column]
print(
    'OLED: interior top at the centre z %.2f (top %.2f): skin %.2f vertical, %.2f normal'
    % (inner_z, outer_z, outer_z - inner_z, (outer_z - inner_z) * display_normal[2])
)


# ---------------------------------------------------------------- the module as a solid
pcb_bottom = -GLASS_HEIGHT - DISPLAY_PCB_T
pin_s = pcb_pins - PIN_ROW


def header_solid():
    """The pin strip under the board."""
    strip = module_box(pin_s - 1.27, pin_s + 1.27, -5.08, 5.08, pcb_bottom - 2.5, pcb_bottom)
    pin_bottom, pin_top = pcb_bottom - 5.5, pcb_bottom + 0.01
    pins = [
        module_box(pin_s - 0.32, pin_s + 0.32, w - 0.32, w + 0.32, pin_bottom, pin_top)
        for w in (-3.81, -1.27, 1.27, 3.81)
    ]
    return strip + m3.Manifold.batch_boolean(pins, m3.OpType.Add)


pcb = module_box(pcb_far, pcb_pins, -pcb_half_w, pcb_half_w, pcb_bottom, -GLASS_HEIGHT)
glass = module_box(-GLASS_LENGTH / 2, GLASS_LENGTH / 2, -GLASS_WIDTH / 2, GLASS_WIDTH / 2, -GLASS_HEIGHT, 0.0)
header = header_solid()
display_module = m3.Manifold.batch_boolean([pcb, glass, header], m3.OpType.Add)
# four soldered wires, with 10 mm of room to bend
display_wire_room = module_box(
    pin_s - 1.6, pin_s + 1.6, -5.4, 5.4, pcb_bottom - 15.5, pcb_bottom - 5.5
)
