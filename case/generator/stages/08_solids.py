"""Stage 08: the shell, the first solid.

The shell is everything under the top surface: a block with a rounded top, vertical walls at the
outline and the openings, and a flat bottom. edgeband.py makes its mesh.

Takes:    the top, the fine grid and the B slope surface (07); the outline, the opening and the rim.
Provides: height_field_solid, prism  solids from a height field / from a plan polygon
          top_height                 the unrounded top at any plan point
          shell                      the outer shell
"""

from edgeband import build_top


# ---------------------------------------------------------------- helpers
def height_field_solid(top_z, bottom_z):
    """The solid between the heights on the fine grid and a flat bottom."""
    index = np.arange(top_z.size).reshape(top_z.shape)
    n = top_z.size
    vertices = np.r_[np.c_[fine_xy, top_z.ravel()], np.c_[fine_xy, np.full(n, bottom_z)]]
    a, b = index[:-1, :-1].ravel(), index[:-1, 1:].ravel()
    c, d = index[1:, 1:].ravel(), index[1:, :-1].ravel()
    faces = [np.c_[a, b, c], np.c_[a, c, d], np.c_[a, c, b] + n, np.c_[a, d, c] + n]

    def side_wall(edge):
        start, end = edge[:-1], edge[1:]
        return [np.c_[start, end, end + n], np.c_[start, end + n, start + n]]

    faces += side_wall(index[0, :][::-1])
    faces += side_wall(index[-1, :])
    faces += side_wall(index[:, 0])
    faces += side_wall(index[:, -1][::-1])
    return solid_from_mesh(vertices, np.vstack(faces))


def prism(region, z0, z1):
    """A shape seen from above, made solid from z0 to z1. Holes in it are filled."""
    polygons = [region] if region.geom_type == 'Polygon' else list(region.geoms)
    solids = []
    for polygon in polygons:
        if polygon.area > 1e-3:
            outline = np.asarray(orient(polygon, 1.0).exterior.coords[:-1], float)
            solid = m3.Manifold.extrude(m3.CrossSection([outline]), z1 - z0)
            solids.append(solid.translate([0, 0, z0]))
    return m3.Manifold.batch_boolean(solids, m3.OpType.Add)


# ---------------------------------------------------------------- the top
def top_height(xy):
    """The top's height at some points, before its edges are rounded.

    Near a lip, the solved top is corrected to the lip's exact height. Also, edgeband.py rounds
    every lip fully. Where a lip should keep only part of its round (stage 07), the rest is added
    here in advance. Over the boards, the top is raised as stage 07 raised it on the grid.
    """
    z = top_spline.ev(xy[:, 1], xy[:, 0])
    lip_dist = shapely.distance(joined_opening.exterior, shapely.points(xy[:, 0], xy[:, 1]))
    near_lip = lip_dist < OPENING_ROUND
    if near_lip.any():
        j = rim_tree.query(xy[near_lip])[1]
        fade = smoothstep(np.clip(lip_dist[near_lip] / OPENING_ROUND, 0, 1))
        z[near_lip] += (rim_z[j] - top_spline.ev(rim_points[j, 1], rim_points[j, 0])) * (1 - fade)
    on_slope = beside_b_slope(xy) & near_lip | in_b_slope(xy)
    kept_share = rim_lip_share[rim_tree.query(xy)[1]]
    if on_slope.any():
        slope_share = rim_round_share[rim_tree.query(xy[on_slope])[1]]
        kept_share[on_slope] = np.minimum(kept_share[on_slope], slope_share)
        z[on_slope] = b_slope_top(xy[on_slope], z[on_slope])
    z = z + roll(lip_dist, OPENING_ROUND) * (1 - kept_share) + c6_lip_ease(xy)
    if top_lift is not None:
        z = z + top_lift(xy[:, ::-1])
    return z


# ---------------------------------------------------------------- mesh points
# Where the top curves by more than FACETDEG degrees from one grid point to the next, extra points
# are added in between, so that no flat facets show.
MAX_FACET_TURN = setting('FACETDEG', 1.0)


def turn_degrees(normals_a, normals_b):
    return np.degrees(np.arccos(np.clip((normals_a * normals_b).sum(-1), -1, 1)))


def curvature_midpoints():
    """Those extra points."""
    slope_x, slope_y = top_spline(fine_y, fine_x, dy=1), top_spline(fine_y, fine_x, dx=1)
    normals = np.dstack([-slope_x, -slope_y, np.ones_like(slope_x)])
    normals /= np.linalg.norm(normals, axis=2, keepdims=True)
    front_left, front_right = normals[:-1, :-1], normals[:-1, 1:]
    back_left, back_right = normals[1:, :-1], normals[1:, 1:]
    cell_turn = np.maximum.reduce(
        [
            turn_degrees(front_left, front_right),
            turn_degrees(back_left, back_right),
            turn_degrees(front_left, back_left),
            turn_degrees(front_right, back_right),
            turn_degrees(front_left, back_right),
            turn_degrees(front_right, back_left),
        ]
    )
    curved = cell_turn > MAX_FACET_TURN
    # for each curved grid square: its centre, and the middle of each side
    added = np.zeros((2 * len(fine_y) - 1, 2 * len(fine_x) - 1), bool)
    added[1::2, 1::2] = curved
    added[0:-1:2, 1::2] |= curved
    added[2::2, 1::2] |= curved
    added[1::2, 0:-1:2] |= curved
    added[1::2, 2::2] |= curved
    row, col = np.nonzero(added)
    return np.c_[fine_x[0] + col * FINE_STEP / 2, fine_y[0] + row * FINE_STEP / 2]


# The area near B gets a finer grid, and two spots in it with small details get the finest.
SLOPE_GRID = setting('BSRES', 0.1)
FINEST_GRID = setting('BSRF', 0.05)
SLOPE_GRID_OFFSET = 3.0  # the finer grid starts this far behind the edge of the slope
finest_spots = (  # x, y, radius
    (corner_x + 0.8, corner_y - 0.8, 2.2),
    (u2_back_corner[0] - 0.3, u2_back_corner[1] + 0.9, 1.8),
)


def in_finest_spot(Q):
    return np.any([np.hypot(Q[:, 0] - x, Q[:, 1] - y) < r for x, y, r in finest_spots], 0)


def b_slope_grid():
    """The finer grid near B."""
    fine = grid_points(np.arange(44, 56, SLOPE_GRID), np.arange(4, 21, SLOPE_GRID))
    finest = np.vstack(
        [
            grid_points(np.arange(x - r, x + r, FINEST_GRID), np.arange(y - r, y + r, FINEST_GRID))
            for x, y, r in finest_spots
        ]
    )
    points = np.r_[fine[~in_finest_spot(fine)], finest[in_finest_spot(finest)]]
    return points[slope_edge_offset(points) < SLOPE_GRID_OFFSET]


def shell_grid():
    """All mesh points of the top, except those along its edges."""
    regular = np.r_[fine_xy, curvature_midpoints()]
    replaced = (
        (regular[:, 0] > 43.9)
        & (regular[:, 1] > 3.9)
        & (regular[:, 1] < 21.1)
        & (slope_edge_offset(regular) < SLOPE_GRID_OFFSET + SLOPE_GRID)
    )
    return np.r_[regular[~replaced], b_slope_grid()]


# ---------------------------------------------------------------- the shell
shell_verts, shell_faces = build_top(
    case_outline,
    [joined_opening],
    top_height,
    OUTER_ROUND,
    OPENING_ROUND,
    shell_grid(),
    FINE_STEP,
    EDGE_STEP,
)
shell = solid_from_mesh(shell_verts, shell_faces)
