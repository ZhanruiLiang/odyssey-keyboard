"""Stage 11: the space that the bent circuit boards need inside the case, and the corner ears.

Measured down from the top of a key's plate, the board is 5.0 mm below it. Under the 0.6 mm board
are the switch's socket (1.85 mm), smaller parts, and the switch's pins (2.7 mm).

A board needs space (its "room") for:
  pieces      each key's piece of board, with its parts
  bends       the places where two pieces meet
  connectors  the cable connectors, and their solder joints on the other side
  lips        ledges on the board's edge. Clips hold some of them (stage 14), and others lie in
              pockets. Hooks also hold the thumb board's back edge (stage 14).

Nothing is cut here. Stage 13 makes the case thinner over the boards, and stage 20 reports any spot
where the case is still in the way.

Takes:    the boards of stage 02; the outline and the opening; the dimensions of stage 10.
Provides: FLEX_CLEARANCE, PARTS_DEPTH, MIN_CUT_WALL, HOLDER_WEB_Z, CABLE_ROOM
                                       dimensions, see below
          piece_rooms                  by key id: the clearance of its piece
          piece_solids, all_boards     the boards' exact solids: one per key / all
          board_bends                  dicts with the keys a and b, and the hull m
          connectors, connector_rooms  connectors, and (name, key id, clearance solid) of each
          left_lips, extra_right_lips  the left boards' lips; the right ones that lie elsewhere
          lip_rooms                    clearance of left_lips + extra_right_lips
          clip_lip_names               names of the lips that get a clip
          thumb_slide_room             what the thumb board sweeps when it slides onto its clips
          flex_room, flex_plan         the whole clearance: as a solid / in plan
          corner_ears, ear_ring        the corner ears as (name, position); the ring that they lie
                                       on
          ear, vertical_cylinder       solids
          open_interior_plan           plan of the open interior
"""

from collections import namedtuple

from scipy.ndimage import maximum_filter, minimum_filter

FLEX_CLEARANCE = setting('FX_M', 0.5)  # clearance around the boards
PARTS_DEPTH = setting('FX_PARTS', 2.7)  # depth of the parts under the board
MIN_CUT_WALL = setting('FX_WMIN', 2.0)  # a cut must leave this much wall behind a visible surface
HOLDER_WEB_Z = setting('FX_WEB', -4.5)  # bottom of the holders, for the wall checks
BEND_REACH = setting('FX_JB', 2.5)  # a bend covers this much of both pieces
BOARD_LIP_CLEARANCE = setting('LIP_REL', 0.1)  # clearance around a lip
POCKET_DROP = setting('POCKET_DROP', 3.0)  # a lip without a clip comes in from this far below
# HDGC cable connectors, 16 and 10 pins: width, depth, height; the solder joints above the board
FFC_SOCKET_16PIN_WIDTH = setting('HDGC_W16', 18.0)
FFC_SOCKET_10PIN_WIDTH = setting('HDGC_W10', 12.0)
FFC_SOCKET_DEPTH = setting('HDGC_D', 2.85)
FFC_SOCKET_HEIGHT = setting('HDGC_H', 4.54)
SOLDER_STUB = setting('THT_STUB', 1.2)
# the flat cables: widths; height of the channels they run in
CABLE_16PIN_WIDTH = setting('FFC_W16', 17.0)
CABLE_10PIN_WIDTH = setting('FFC_W10', 11.0)
CABLE_ROOM = setting('FFC_H', 2.0)
KEEP_J2_ROOM = setting('J2_ON', 1.0) > 0  # keep room for the pin headers J2 with plugs on them
stage_start = time.time()


# ---------------------------------------------------------------- pieces
def grown_board(kid, piece):
    """A flat piece of a key's board, with clearance around it."""
    region = piece_to_local(kid, piece).buffer(FLEX_CLEARANCE, join_style=2)
    return board_slab(kid, region, -BOARD_HALF - FLEX_CLEARANCE, BOARD_HALF + FLEX_CLEARANCE)


def grown_island(kid):
    """A key's island and its parts, with clearance around it."""
    region = Polygon(BOARD_KEYS[kid]['island']).buffer(FLEX_CLEARANCE, join_style=2)
    return board_slab(
        kid, region, -BOARD_HALF - PARTS_DEPTH - FLEX_CLEARANCE, BOARD_HALF + FLEX_CLEARANCE
    )


piece_rooms, piece_solids = {}, []
for kid, piece in flat_pieces.items():
    piece_solids.append(board_slab(kid, piece_to_local(kid, piece), -BOARD_HALF, BOARD_HALF))
    piece_rooms[kid] = grown_board(kid, piece) + grown_island(kid)


# ---------------------------------------------------------------- bends
def contacts(a, b):
    """Where the pieces of two keys meet on the flat board."""
    regions = []
    same_board = BOARD_KEYS[a]['board'] == BOARD_KEYS[b]['board']
    if same_board and flat_pieces[a].distance(flat_pieces[b]) <= 0.05:
        overlap = flat_pieces[a].buffer(0.05).intersection(flat_pieces[b].buffer(0.05))
        regions = [q for q in polygons_of(overlap) if q.area >= 0.05]
    return regions


def bend_hull(a, b, contact):
    near = contact.buffer(BEND_REACH)
    ends = [grown_board(kid, flat_pieces[kid].intersection(near)) for kid in (a, b)]
    return m3.Manifold.batch_boolean(ends, m3.OpType.Add).hull()


board_bends = []
piece_ids = list(flat_pieces)
for i, a in enumerate(piece_ids):
    for b in piece_ids[i + 1 :]:
        board_bends += [dict(a=a, b=b, m=bend_hull(a, b, contact)) for contact in contacts(a, b)]

# ---------------------------------------------------------------- connectors
# On the underside of the boards. Positions are in the key's local coordinates. ffc_w is the width
# of the flat cable, or 0 for a pin header.
Connector = namedtuple('Connector', 'name kid x y width depth height ffc_w')


def list_connectors():
    strip, zone = well_layout['strip'], thumb_layout['zone']
    connectors = [
        Connector(
            'well J1 HDGC 16P',
            'c3r4',
            4.62,
            -27.8,
            FFC_SOCKET_16PIN_WIDTH,
            FFC_SOCKET_DEPTH,
            FFC_SOCKET_HEIGHT,
            CABLE_16PIN_WIDTH,
        )
    ]
    if KEEP_J2_ROOM:
        x, y = strip['x0'] + strip['s4'] * (0.3 + 10.2), strip['yn'] - 3.9
        connectors.append(Connector('well J2 2x8 header', 'c3r4', x, y, 20.4, 5.1, 12.0, 0))
    x, y = zone['molex'][:2]
    connectors.append(
        Connector(
            'thumb J1 HDGC 10P',
            'U2',
            x,
            y,
            FFC_SOCKET_10PIN_WIDTH,
            FFC_SOCKET_DEPTH,
            FFC_SOCKET_HEIGHT,
            CABLE_10PIN_WIDTH,
        )
    )
    if KEEP_J2_ROOM:
        x, y = zone['header'][:2]
        connectors.append(Connector('thumb J2 2x5 header', 'U2', x, y, *zone['header_box'][:3], 0))
    return connectors


def connector_room(c):
    """Room for a connector below the board, and for the solder on its pins above."""
    body_bottom = -BOARD_HALF - c.height - FLEX_CLEARANCE
    width, depth = c.width + 2 * FLEX_CLEARANCE, c.depth + 2 * FLEX_CLEARANCE
    stubs_top = BOARD_HALF + SOLDER_STUB + FLEX_CLEARANCE
    return board_box(c.kid, c.x, c.y, width, depth, body_bottom, -BOARD_HALF + 0.01) + board_box(
        c.kid, c.x, c.y, c.width - 1.0, 2.6, BOARD_HALF - 0.01, stubs_top
    )


connectors = list_connectors()
connector_rooms = [(c.name, c.kid, connector_room(c)) for c in connectors]


# ---------------------------------------------------------------- lips
class BoardLip:
    """A ledge on a board's edge.

    It has its own axes: o points out from the board's edge, n is at a right angle to the board, and
    a runs along the edge. The origin is the middle of the lip.
    """

    DEPTH = 2.0

    def __init__(self, lip, clip_gap, clip_side):
        self.kid, self.end = lip['key'], lip['end']
        self.name = '%s %s' % (self.kid, self.end)
        self.clip_top = -BOARD_HALF - clip_gap  # top of the clip's ledge, under the lip
        self.clip_side = clip_side  # how much wider the clip is than the lip, on each side
        layout = well_layout if self.kid in well_layout['keys'] else thumb_layout
        layout_matrix = np.asarray(layout['keys'][self.kid]['M'], float)
        corners = flat_to_local(BOARD_KEYS[self.kid]['pose'], lip['flat'])
        self.poly = Polygon(corners)

        out = np.linalg.inv(layout_matrix)[:3, :3] @ np.asarray(lip['out'], float)
        out = np.array([out[0], out[1], 0.0])
        out /= np.linalg.norm(out)
        centre = np.array([*np.asarray(self.poly.centroid.coords[0]), 0.0])
        offsets = np.c_[corners, np.zeros(len(corners))] - centre
        self.edge = float(max(offsets @ out))  # the lip's outer edge, along o
        self.length = float(np.ptp(offsets @ np.cross([0, 0, 1.0], out)))

        to_world = BOARD_KEYS[self.kid]['T']
        self.out, self.normal = to_world[:3, :3] @ out, to_world[:3, 2]
        self.centre = to_world[:3, :3] @ centre + to_world[:3, 3]
        self.frame = np.eye(4)
        self.frame[:3, 0], self.frame[:3, 1] = self.out, self.normal
        self.frame[:3, 2] = np.cross(self.out, self.normal)
        self.frame[:3, 3] = self.centre

    def box(self, grow, grow_along, drop):
        """The space around the lip, also extended down."""
        o0, o1 = self.edge - self.DEPTH - grow, self.edge + grow
        n0, n1 = -BOARD_HALF - grow - drop, BOARD_HALF + grow
        section = m3.CrossSection([np.array([(o0, n0), (o1, n0), (o1, n1), (o0, n1)])])
        solid = m3.Manifold.extrude(section, self.length + 2 * (grow + grow_along))
        start = -self.length / 2 - grow - grow_along
        return solid.translate([0, 0, start]).transform(self.frame[:3, :4])


def board_lips(well_lips, thumb_lips):
    return [BoardLip(lip, 0.12, 0.5) for lip in well_lips] + [
        BoardLip(lip, 0.2, 0.45) for lip in thumb_lips
    ]


def moved_right_lips(layout):
    """The lips of a mirrored right board, moved to where their keys are on the left board."""

    def moved(lip):
        left, right = BOARD_KEYS[lip['key']]['pose'], layout['keys'][lip['key']]['pose']
        return dict(lip, flat=local_to_flat(left, flat_to_local(right, lip['flat'])).tolist())

    return [moved(lip) for lip in layout['lips']]


def lies_on_left_lip(right_lip):
    return any(
        lip.name == right_lip.name and lip.poly.buffer(0.01).contains(right_lip.poly)
        for lip in left_lips
    )


def lip_clearance(lip):
    along = 0.4 if BOARD_KEYS[lip.kid]['board'] == 'thumb' else 0.0
    return lip.box(BOARD_LIP_CLEARANCE, along, 0.0 if lip.name in clip_lip_names else POCKET_DROP)


left_lips = board_lips(well_layout['lips'], thumb_layout['lips'])
# Some right lips are not where the left ones are. They get a space, but no clip.
extra_right_lips = []
if BOARD_UNION:
    right_lips = board_lips(
        moved_right_lips(right_well_layout), moved_right_lips(right_thumb_layout)
    )
    extra_right_lips = [lip for lip in right_lips if not lies_on_left_lip(lip)]
# all lips of the well board get a clip, and these of the thumb board
clip_lip_names = set(SETTINGS.get('TAB_THUMB', 'T3 front,N front').split(','))
clip_lip_names |= {lip.name for lip in left_lips if BOARD_KEYS[lip.kid]['board'] == 'well'}
lip_rooms = [lip_clearance(lip) for lip in left_lips + extra_right_lips]
print(
    'board union: %d mirrored right lips off their left twin: %s'
    % (len(extra_right_lips), ', '.join(lip.name for lip in extra_right_lips))
)


# ---------------------------------------------------------------- the whole clearance
def thumb_slide():
    """The space that the thumb board passes through when it goes in: it starts 1.5 mm too far back
    and slides forward onto its clips.
    """
    front_lips = [
        lip.out for lip in left_lips if lip.end == 'front' and lip.kid in ('T3', 'T2', 'N')
    ]
    forward = np.mean(front_lips, 0)
    forward /= np.linalg.norm(forward)
    steps = np.arange(0.25, 1.5 + 1e-9, 0.25)
    swept = [
        piece_rooms[kid].translate(list(-t * forward)) for kid in ('N', 'T2', 'T3') for t in steps
    ]
    return m3.Manifold.batch_boolean(swept, m3.OpType.Add)


def in_plan(kid, region, z):
    """The outline, seen from above, of a local polygon of a key at a local height."""
    to_world = BOARD_KEYS[kid]['T']

    def project(points):
        return (np.c_[points, np.full(len(points), z), np.ones(len(points))] @ to_world.T)[:, :2]

    return shapely.transform(region.buffer(FLEX_CLEARANCE, join_style=2), project)


thumb_slide_room = thumb_slide()
flex_room = m3.Manifold.batch_boolean(
    [
        *piece_rooms.values(),
        *(bend['m'] for bend in board_bends),
        *(room for *_, room in connector_rooms),
        *lip_rooms,
        thumb_slide_room,
    ],
    m3.OpType.Add,
)
all_boards = m3.Manifold.batch_boolean(piece_solids, m3.OpType.Add)
flex_plan = unary_union(
    [
        in_plan(kid, piece_to_local(kid, flat_pieces[kid]), BOARD_HALF + FLEX_CLEARANCE)
        for kid in flat_pieces
    ]
    + [
        in_plan(kid, Polygon(BOARD_KEYS[kid]['island']), -BOARD_HALF - PARTS_DEPTH - FLEX_CLEARANCE)
        for kid in flat_pieces
    ]
)
print(
    'flex: %d pieces, %d bend hulls, %d connectors, %d lips (%d tabbed); clearance %.0f mm3, board'
    ' %.0f mm3; %.1fs'
    % (
        len(piece_rooms),
        len(board_bends),
        len(connector_rooms),
        len(left_lips + extra_right_lips),
        sum(lip.name in clip_lip_names for lip in left_lips),
        flex_room.volume(),
        all_boards.volume(),
        time.time() - stage_start,
    )
)

# ---------------------------------------------------------------- corner ears
# The case has ears at its two back corners, the palm rest at its two front ones. Stage 17 adds two
# more to each, beside the seam between them.
# Seen from above, an ear lies where a line from the outline's sharp corner crosses the ring. So it
# follows its corner. The angles are the lines' directions, in degrees.
back_pinky, _, back_inner, _, front_inner, front_pinky = sharp_outline.exterior.coords[:-1]
CORNERS = [
    ('back-pinky', back_pinky, -67.0),
    ('back-inner', back_inner, -114.38),
    ('front-inner', front_inner, 137.51),
    ('front-pinky', front_pinky, 41.76),
]
ear_ring = case_outline.buffer(-EAR_INSET, join_style=1).exterior


def corner_ear(corner, angle):
    """The position of the ear in a corner."""
    corner, direction = Point(corner), np.radians(angle)
    far = (corner.x + 300 * np.cos(direction), corner.y + 300 * np.sin(direction))
    crossings = ear_ring.intersection(LineString([corner, far]))
    return np.array(shapely.ops.nearest_points(corner, crossings)[1].coords[0])


corner_ears = [(name, corner_ear(corner, angle)) for name, corner, angle in CORNERS]
# where the inside is open from below, so that a bolt can be reached
open_interior_plan = case_outline.buffer(-BOTTOM_INSET, join_style=1).difference(
    joined_opening.buffer(WELL_WALL, join_style=1)
)


def vertical_cylinder(centre, diameter, z0, z1):
    cylinder = m3.Manifold.cylinder(z1 - z0, diameter / 2, diameter / 2, 64)
    return cylinder.translate([centre[0], centre[1], z0])


def ear_plan(centre):
    """An ear seen from above: a disc, with rounded corners where it meets the wall."""
    disc = Point(centre).buffer(EAR_D / 2, quad_segs=32)
    wall = case_outline.difference(case_outline.buffer(-OUTER_WALL_T, join_style=1))
    nearby_wall = wall.intersection(Point(centre).buffer(EAR_D / 2 + 4 * EAR_FILLET))
    joined = unary_union([disc, nearby_wall])
    filled = joined.buffer(EAR_FILLET, join_style=1, quad_segs=32)
    filled = filled.buffer(-EAR_FILLET, join_style=1, quad_segs=32)
    fillets = [
        q
        for q in polygons_of(filled.difference(joined))
        if q.area > 1e-3 and q.distance(disc) < 1e-6
    ]
    inside = case_outline.buffer(-0.3, join_style=1)
    return orient(largest_polygon(unary_union([disc] + fillets).intersection(inside)), 1.0)


def ear(centre, z0=None):
    """The solid of an ear, and how far its top rises up the wall."""
    z0 = COVER_T - 1.0 if z0 is None else z0
    rim_z = COVER_T + EAR_HEIGHT
    plan = ear_plan(centre)
    wall_core = case_outline.difference(
        case_outline.buffer(-OUTER_WALL_T, join_style=1).buffer(0.3, join_style=1)
    )
    contact = plan.buffer(0.5, join_style=1).intersection(wall_core)
    # it rises as far as it stands out from the wall, which makes 45 degrees
    rise = max(Point(p).distance(contact) for p in plan.exterior.coords)
    rim = prism(plan, z0, rim_z - EAR_CHAMFER)
    top = m3.Manifold.batch_hull(
        [
            prism(plan, rim_z - EAR_CHAMFER - 0.01, rim_z - EAR_CHAMFER),
            prism(plan.buffer(-EAR_CHAMFER, join_style=1), rim_z - 0.01, rim_z),
            prism(contact, rim_z + rise - 0.01, rim_z + rise),
        ]
    )
    top = top ^ prism(case_outline.buffer(-0.3, join_style=1), z0, 300)
    return rim + top, rise
