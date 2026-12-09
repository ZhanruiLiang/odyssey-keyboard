"""Stage 01: the opening in the case for each key column, seen from above.

A column's opening is the outline of its keycaps, with nearly straight runs made exactly straight.
Stage 03 joins the columns into one opening.

Takes:    the keys and cap outlines of stage 00.
Provides: COLUMN_IDS                   key ids of each column 0..6
          column_openings              plan outline of each column's opening
          merge_straight_runs          merge a polygon's nearly straight runs
          cross2                       2D cross product
          round_poly                   round a polygon's corners
          round_shallow_bends          round a polygon's shallow bends with a large radius
          CONVEX_ROUND, CONCAVE_ROUND  corner radii
          MERGE_TOLERANCE              how far merged runs may be from straight
"""

# with a small clearance, a smaller radius: the rounded corners must not come closer to the caps
CONVEX_ROUND = setting('RCVX', min(1.5, 1.5 * CAP_CLEARANCE))
CONCAVE_ROUND = setting('RCCV', 1.5)
MERGE_TOLERANCE = setting('DPTOL', 0.5)


# ---------------------------------------------------------------- straight edges
def cross2(u, v):
    return u[0] * v[1] - u[1] * v[0]


def strong_corners(points, min_turn):
    """Indices of the corners that turn by at least min_turn degrees (at least three corners)."""
    before = points - np.roll(points, 1, 0)
    after = np.roll(points, -1, 0) - points
    turn = np.arctan2(
        before[:, 0] * after[:, 1] - before[:, 1] * after[:, 0], (before * after).sum(1)
    )
    turn = np.degrees(np.abs(turn))
    if (turn >= min_turn).sum() >= 3:
        corners = list(np.nonzero(turn >= min_turn)[0])
    else:
        corners = sorted(np.argsort(-turn)[:3])
    return corners


def supporting_lines(run, tolerance):
    """Straight lines, each a point and a direction, that run along these points without cutting any
    off. The points go counter-clockwise. A line is split in two until no point is farther than
    `tolerance` from it.
    """
    start, end = run[0], run[-1]
    direction = (end - start) / np.linalg.norm(end - start)
    outward = np.array([direction[1], -direction[0]])
    bulge = (run - start) @ outward
    farthest = int(np.argmax(bulge))
    if bulge[farthest] <= tolerance or len(run) <= 2:
        lines = [(start + max(bulge.max(), 0.0) * outward, direction)]
    else:
        lines = supporting_lines(run[: farthest + 1], tolerance)
        lines += supporting_lines(run[farthest:], tolerance)
    return lines


def merge_straight_runs(poly, tol=MERGE_TOLERANCE, strong=20.0):
    """A polygon whose nearly straight runs are exactly straight. It only ever grows."""
    points = np.asarray(orient(poly, 1.0).exterior.coords[:-1])
    n = len(points)
    corners = strong_corners(points, strong)
    lines = []
    for start, end in zip(corners, corners[1:] + corners[:1]):
        run = [(start + m) % n for m in range((end - start) % n + 1)]
        lines += supporting_lines(points[run], tol)
    # the new corners: where each line crosses the one before it
    vertices = []
    for i in range(len(lines)):
        (p1, d1), (p2, d2) = lines[i - 1], lines[i]
        cross = cross2(d1, d2)
        if abs(cross) < 1e-9:
            vertices.append(p2)
        else:
            vertices.append(p1 + d1 * (cross2(p2 - p1, d2) / cross))
    return orient(Polygon(vertices), 1.0)


# ---------------------------------------------------------------- round corners
def round_poly(poly, convex_r, concave_r):
    """Round a polygon's corners; straight edges stay where they are."""

    def grown(region, distance):
        return region.buffer(distance, join_style=1, quad_segs=32)

    return largest_polygon(grown(grown(grown(poly, -convex_r), convex_r + concave_r), -concave_r))


# Where an edge bends only slightly, the normal small corner radius would show as a streak in the
# surface. So a bend below MAX_BEND gets a much larger radius, limited by two rules: the arc stays
# within BENDDEV of the sharp corner, and takes up at most BENDFR of the shorter edge. If that gains
# almost nothing, the bend stays sharp.
MAX_BEND = np.radians(setting('BENDMAX', 25.0))
BEND_DEVIATION = setting('BENDDEV', 0.15)
BEND_EDGE_SHARE = setting('BENDFR', 0.4)
ARC_STEP = 0.5  # shorter than MIN_SEGMENT (stage 05), or an arc would count as a straight edge


def round_shallow_bends(poly):
    """Round a polygon's shallow bends."""
    corners = np.asarray(orient(poly, 1.0).exterior.coords[:-1])
    points = []
    for i, corner in enumerate(corners):
        before, after = corner - corners[i - 1], corners[(i + 1) % len(corners)] - corner
        length_in, length_out = np.linalg.norm(before), np.linalg.norm(after)
        dir_in, dir_out = before / length_in, after / length_out
        cross = cross2(dir_in, dir_out)
        turn = abs(np.arctan2(cross, dir_in @ dir_out))
        half = max(turn, 1e-3) / 2
        tangent = min(
            BEND_DEVIATION / (1 / np.cos(half) - 1) * np.tan(half),
            BEND_EDGE_SHARE * min(length_in, length_out),
        )
        radius = tangent / np.tan(half)
        deviation = radius * (1 / np.cos(turn / 2) - 1)
        if np.radians(0.5) < turn < MAX_BEND and deviation >= BEND_DEVIATION / 2:
            side = np.sign(cross)
            start = corner - tangent * dir_in
            centre = start + radius * side * np.array([-dir_in[1], dir_in[0]])
            start_angle = np.arctan2(*(start - centre)[::-1])
            n = max(2, int(np.ceil(radius * turn / ARC_STEP)))
            angle = start_angle + side * turn * np.arange(n + 1) / n
            points += list(centre + radius * np.c_[np.cos(angle), np.sin(angle)])
        else:
            points.append(corner)
    return orient(Polygon(points), 1.0)


# ---------------------------------------------------------------- columns
COLUMN_IDS = {c: [i for i in CAP_OUTLINES if i.startswith('c%d' % c)] for c in range(7)}
column_openings = {
    c: merge_straight_runs(unary_union([CAP_OUTLINES[i] for i in ids]).convex_hull)
    for c, ids in COLUMN_IDS.items()
}

# If the fronts of two neighbouring columns are nearly level, they are made one straight line, as a
# tiny step would look like a mistake. The wedge between the two is added to the opening.
MAX_FRONT_WEDGE = setting('FJOIN', 1.0)


def is_front_wedge(wedge, front_key_y):
    """Is this gap one that runs along in front of the front keys?"""
    left, front, right, back = wedge.bounds
    runs_along_front = right - left >= 3 * (back - front)
    return wedge.area >= 1e-4 and wedge.centroid.y <= front_key_y and runs_along_front


def join_fronts(column):
    """Give the small wedge between the fronts of a column and the next to one of them: the column
    whose front edge it lies against. Without that the opening would have a narrow notch there.
    """
    left, right = column_openings[column], column_openings[column + 1]
    both = unary_union([left, right])
    hull = both.convex_hull
    gaps = hull.difference(both)
    front_key_y = min(KEY[i]['M'][1, 3] for i in COLUMN_IDS[column] + COLUMN_IDS[column + 1])
    for wedge in getattr(gaps, 'geoms', [gaps]):
        if is_front_wedge(wedge, front_key_y):
            depth = max(hull.exterior.distance(Point(p)) for p in wedge.exterior.coords)
            touch_left = shapely.snap(left, wedge, 1e-6).exterior.intersection(wedge).length
            touch_right = shapely.snap(right, wedge, 1e-6).exterior.intersection(wedge).length
            in_front_of_left = wedge.distance(left.exterior) < 1e-6 and touch_left > touch_right
            owner = column if in_front_of_left else column + 1
            if depth <= MAX_FRONT_WEDGE:
                column_openings[owner] = orient(
                    add_touching([column_openings[owner]], wedge).buffer(0), 1.0
                )


for column in range(6):
    join_fronts(column)
