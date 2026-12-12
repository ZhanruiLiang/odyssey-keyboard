"""Stage 15: where the palm rest is cut off the case.

The two are printed separately and bolted together. The cut is vertical and straight, in front of
the keys. Stage 17 makes it, along with what is around it:
  seam     flat faces, with a small bevel along the top edge so that it looks like a neat line
  bolts    solid material on both sides of the cut, with two M3 bolts through it: the heads in the
           case, the nuts in the palm rest
  covers   the bottom cover is cut too, and each half gets its own four screws

Coordinates on the seam: u along the cut, to the inner side; s across it, toward the case; z up.

Takes:    the outline and the opening.
Provides: SPL_*                         dimensions of the joint
          seam_origin, seam_along, seam_across
                                        a point on the cut line; the directions of u and s
          seam_u0, seam_u1              the seam's ends in u
          seam_s_of(P), seam_u_of(P)    s and u of plan points
          seam_strip(s0, s1)            the plan strip between two values of s
          seam_to_world, SEAM_TO_WORLD  a solid from seam to world coordinates; the matrix
          seam_cylinder                 a cylinder along s
"""

split_start_time = time.time()
SEAM_OFFSET = setting('SPL_OFF', 7.0)  # the cut lies this far in front of the openings
SEAM_CHAMFER = setting('SPL_CH', 0.8)  # chamfer along the seam's top edge
SEAM_CASE_T = setting('SPL_TC', 5.0)  # thickness of the solid material in the case,
SEAM_PALM_T = setting('SPL_TP', 5.0)  # and in the palm rest
SEAM_BOLT_Z = setting('SPL_ZB', COVER_T + 6.0)  # height of the bolts
NUT_WIDTH = setting('SPL_AF', 5.5 + 0.2)  # pocket for a nut: its width,
NUT_POCKET_DEPTH = setting('SPL_NT', 2.6)  # its depth,
NUT_FRONT_WALL = setting('SPL_NW', 2.4)  # and the material in front of it
HEX_KEY_ROOM = setting('SPL_ACC', 14.0)  # room for a 2 mm hex key behind a bolt's head

seam_along = np.array([1.0, 0.0])
seam_across = np.array([0.0, 1.0])

# ---- where the cut is
# The cover's screws beside the cut are in ears of stage 17, which need room
key_footprints = unary_union(plate_footprints)
RAIL_GAP = 0.5  # between an ear and the rails
# Distance from the cut to the middle of an ear, at least. It leaves room for the post, and for the
# screw's countersink in the cover.
SEAM_EAR_DISTANCE = max(POST_D / 2 + 0.5, COVER_CLEARANCE / 2 + COUNTERSINK_D / 2 + COUNTERSINK_RIM)
SEAM_EAR_REACH = 15.0  # an ear further than this from the cut doesn't hold the cover there
OBSTACLES = {
    'key footprints': key_footprints.buffer(HOLDER_WALL, join_style=1),
    'controller rails': rails_plan.buffer(RAIL_GAP),
    'PCB plan': flex_plan,
    'FFC': unary_union([plan for _, plan, _ in cable_channels]),
}


def post_plan(point):
    return Point(point).buffer(POST_D / 2)


FAR = 600.0  # longer than the case


def seam_ends(y):
    """u of the seam's ends and middle, for a cut at y."""
    x0, _, x1, _ = LineString([(-FAR, y), (FAR, y)]).intersection(case_outline).bounds
    return x0, x1, 0.5 * (x0 + x1)


def has_ears(y, clear):
    """Is there a clear place for an ear on the case's side near each end of a cut at y?"""
    _, _, middle = seam_ends(y)
    near = [p for p in clear if SEAM_EAR_DISTANCE <= p.y - y <= SEAM_EAR_REACH]
    return any(p.x < middle for p in near) and any(p.x >= middle for p in near)


def seam_y():
    """y of the cut: SEAM_OFFSET in front of the openings, or further if an ear beside the seam needs it."""
    y = joined_opening.bounds[1] - SEAM_OFFSET
    ring = [ear_ring.interpolate(t) for t in np.arange(0, ear_ring.length, 0.5)]
    clear = [p for p in ring if not any(post_plan(p).intersects(q) for q in OBSTACLES.values())]
    # the cut as near to y as leaves an ear its distance from a clear place at each end
    further = {p.y - SEAM_EAR_DISTANCE - 1e-6 for p in clear}
    candidates = [y] + sorted((c for c in further if c < y), reverse=True)
    fitting = [c for c in candidates if has_ears(c, clear)]
    return fitting[0] if fitting else y


seam_origin = np.array([0.0, seam_y()])
SEAM_OFFSET = round(joined_opening.bounds[1] - seam_origin[1], 6)
if SEAM_OFFSET > setting('SPL_OFF', 7.0) + 1e-6:
    print(
        'case.split_offset %g leaves no room for the cover screws beside the seam: the seam moved to %.2f'
        % (setting('SPL_OFF', 7.0), SEAM_OFFSET)
    )


def seam_s_of(P):
    return (np.asarray(P, float)[..., :2] - seam_origin) @ seam_across


def seam_u_of(P):
    return (np.asarray(P, float)[..., :2] - seam_origin) @ seam_along


def seam_strip(s0, s1):
    corners = ((-FAR, s0), (FAR, s0), (FAR, s1), (-FAR, s1))
    return Polygon([seam_origin + seam_along * u + seam_across * s for u, s in corners])


SEAM_TO_WORLD = np.array(
    [
        [seam_along[0], seam_across[0], 0, seam_origin[0]],
        [seam_along[1], seam_across[1], 0, seam_origin[1]],
        [0, 0, 1, 0],
    ]
)


def seam_to_world(solid):
    return solid.transform(SEAM_TO_WORLD)


def seam_cylinder(u, z, s0, s1, d0, d1=None):
    """A cylinder along s, centred on (u, z). Its diameter goes from d0 at s0 to d1 at s1."""
    end_d = d0 if d1 is None else d1
    cylinder = m3.Manifold.cylinder(s1 - s0, d0 / 2, end_d / 2, 64)
    return seam_to_world(cylinder.rotate([-90, 0, 0]).translate([u, s0, z]))


cut_line = LineString([seam_origin - FAR * seam_along, seam_origin + FAR * seam_along])
seam_u0, seam_u1 = sorted(seam_u_of(np.asarray(cut_line.intersection(case_outline).coords)))
print(
    'split: cut line through (%.1f, %.1f), direction (%.4f, %.4f) = %.1f deg, %.1f mm in front of the'
    ' openings; seam %.1f mm long (u %.1f..%.1f)'
    % (
        *seam_origin,
        *seam_along,
        np.degrees(np.arctan2(seam_along[1], seam_along[0])),
        SEAM_OFFSET,
        seam_u1 - seam_u0,
        seam_u0,
        seam_u1,
    )
)
print('  min plan distance cut line -> openings: %.2f mm' % cut_line.distance(joined_opening))
