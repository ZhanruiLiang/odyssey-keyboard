"""Fixes the last conflicts of a routed board, where copper of different nets is still too close.

    python3 repair.py board.json routes.json out.json

In:   board.json and the INCOMPLETE routes.json of route_pf.py, whose docstring explains the words
      (net, pad, via, claim) and the grid.
Out:  out.json, in the format of routes.json. Exit status 1 and INCOMPLETE if conflicts are left.
env:  REPAIR_RADII (mm, to try in turn), REPAIR_VERBOSE (set: log every negotiation pass)

The idea: route_pf.py's result is nearly right, so only redraw the copper around the conflicts.

1. Try to reroute just one of the conflicting nets, from scratch, around all others.
2. Otherwise cut away the copper near the conflicts. That tears nets into pieces, which have to be
   reconnected. Three ways to do it are tried, until one leaves the whole board without conflicts:
   - cut only the conflicting nets, and reconnect them around all others;
   - cut all nets nearby, and reconnect them one by one around all others;
   - cut all nets nearby, and let them negotiate as in route_pf.py: they may overlap each other at
     a rising price, but not the rest of the board.
3. If none works, put everything back and cut a wider zone.
4. Remove the dead ends that the cuts left.
"""

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import route_pf  # noqa: E402

RADII = [
    float(radius)
    for radius in os.environ.get('REPAIR_RADII', '0.6 1.0 1.5 2.0 3.0 4.0 6.0').split()
]
VERBOSE = bool(os.environ.get('REPAIR_VERBOSE'))

# negotiation within a group
PASSES = 40
FIRST_PRESSURE = 0.5
PRESSURE_GROWTH = 1.5  # per pass
HISTORY = 1.0  # per pass in conflict
SHUFFLE_SEED = 3

NEIGHBOUR_STEPS = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def neighbours(grid, node):
    """The 8 nodes around a node."""
    layer, cell = divmod(node, grid.size)
    row, col = divmod(cell, grid.width)
    return [
        layer * grid.size + (row + row_step) * grid.width + (col + col_step)
        for row_step, col_step in NEIGHBOUR_STEPS
    ]


# ---------------------------------------------------------------- paths
def paths_on_grid(router, routes):
    """routes.json -> {net: paths}"""
    grid = router.grid
    paths = {}
    for x0, y0, x1, y1, _width, layer_name, name in routes['tracks']:
        start_row, start_col = divmod(grid.cell(x0, y0), grid.width)
        end_row, end_col = divmod(grid.cell(x1, y1), grid.width)
        rows, cols = end_row - start_row, end_col - start_col
        # all cells on the straight or 45 degree line between the two
        step = np.arange(max(abs(rows), abs(cols)) + 1)
        row = start_row + np.sign(rows) * step
        col = start_col + np.sign(cols) * step
        layer = 0 if layer_name == 'F' else 1
        path = layer * grid.size + row * grid.width + col
        paths.setdefault(router.net_id[name], []).append(path)
    for x, y, _diameter, _drill, name in routes['vias']:
        cell = grid.cell(x, y)
        path = np.array([cell, grid.size + cell], np.int64)
        paths.setdefault(router.net_id[name], []).append(path)
    return paths


def kept_parts(grid, path, keep):
    """The parts of a path that are left when only its nodes marked in keep stay."""
    parts = []
    part = []
    for node, kept in zip(path.tolist(), keep.tolist()):
        if kept:
            part.append(node)
        elif part:
            parts.append(part)
            part = []
    if part:
        parts.append(part)
    is_via = len(path) == 2 and path[1] - path[0] == grid.size
    if is_via:  # half a via is nothing
        parts = [part for part in parts if len(part) == 2]
    return [np.array(part, np.int64) for part in parts]


class Zone:
    """The surroundings of the conflicts, on both layers."""

    def __init__(self, grid, conflict_nodes, radius):
        self.grid = grid
        self.radius = radius / route_pf.GRID_STEP  # cells
        self.rows, self.cols = np.divmod(np.unique(conflict_nodes % grid.size), grid.width)

    def __str__(self):
        return f'radius {self.radius * route_pf.GRID_STEP:.2f}'

    def contains(self, path):
        """For each node of the path, whether it is in the zone."""
        rows, cols = np.divmod(path % self.grid.size, self.grid.width)
        row_gaps = rows[:, None] - self.rows[None, :]
        col_gaps = cols[:, None] - self.cols[None, :]
        return (row_gaps**2 + col_gaps**2).min(axis=1) <= self.radius * self.radius

    def touches(self, paths):
        return any(self.contains(path).any() for path in paths)

    def cut(self, paths):
        """What is left of the paths outside the zone."""
        return [
            part for path in paths for part in kept_parts(self.grid, path, ~self.contains(path))
        ]


# ---------------------------------------------------------------- reconnecting a net
def pieces_with_pads(router, net, paths):
    """The connected pieces of a net's paths and pads, without those that have no pad."""
    grid = router.grid
    # Each node points to another node of its piece, and following the pointers always ends at the
    # same node, the piece's root, which points to itself (a "union-find").
    parent = {}

    def root(node):
        while parent[node] != node:
            parent[node] = parent[parent[node]]  # shortens the way for the next call
            node = parent[node]
        return node

    def unite(a, b):
        parent[root(a)] = root(b)

    for path in paths:
        nodes = path.tolist()
        for node in nodes:
            parent.setdefault(node, node)
        for a, b in zip(nodes, nodes[1:]):
            unite(a, b)
    for pad in router.pads[net]:
        nodes = pad.nodes.tolist()
        for node in nodes:
            parent.setdefault(node, node)
            unite(nodes[0], node)
    for node in parent:  # track ends that meet
        for neighbour in neighbours(grid, node):
            if neighbour in parent:
                unite(node, neighbour)

    groups = {}
    for node in parent:
        groups.setdefault(root(node), []).append(node)
    pad_roots = {root(int(pad.nodes[0])) for pad in router.pads[net]}
    pieces = []
    for group_root, nodes in groups.items():
        if group_root in pad_roots:
            nodes = np.array(sorted(nodes), np.int64)
            pieces.append(route_pf.Piece(nodes, int(nodes[0]) % grid.size))
    return pieces


def reconnect(router, net, paths, net_costs):
    """Join the pieces of a torn net into one tree, dropping those without a pad. net_costs(net)
    gives the prices of tracks and vias for it. Returns the net's paths, None if it cannot."""
    pieces = pieces_with_pads(router, net, paths)
    connected = set(np.concatenate([piece.nodes for piece in pieces]).tolist())
    kept = [path for path in paths if int(path[0]) in connected]
    if len(pieces) == 1:
        result = kept
    else:
        step_costs, via_prices = net_costs(net)
        for piece in pieces:  # a net may always walk along itself
            step_costs[piece.nodes] = np.maximum(step_costs[piece.nodes], 1.0)
        joints = router.join(pieces, (step_costs, via_prices), route_pf.DEFAULT_MAX_EXPAND)
        result = None if joints is None else kept + joints
    return result


# ---------------------------------------------------------------- the whole net
def reroute_whole(router):
    """Try to make the board legal by rerouting one conflicting net, with all others as walls."""
    for net in router.all_conflicts():
        name = router.net_name[net]
        saved = router.saved_routes([net])
        router.lift(net)
        paths = router.join(router.pads[net], router.wall_costs(net))
        if paths is not None:
            router.lay(net, paths)
            if not router.all_conflicts():
                print(f'  fixed: rerouted {name} whole', flush=True)
                break
            router.lift(net)
        router.restore(saved)
        print(f'  whole reroute of {name} failed', flush=True)


# ---------------------------------------------------------------- the others as walls
def reconnect_in_turn(router, order):
    """Reconnect cut nets. Returns the first that fails, which ends it, or None."""
    failed = None
    for net in order:
        router.lift(net)
        paths = reconnect(router, net, router.paths[net], router.wall_costs)
        if paths is None:
            router.put_back(net)
            failed = net
            break
        router.lay(net, paths)
    return failed


def reroute_cut(router, group, cut_nets, zone, tries):
    """Cut cut_nets in the zone and reconnect the group, until the whole board is legal; a net that
    fails goes first in the next try. Returns whether it worked; if not, everything is restored."""
    saved = router.saved_routes(cut_nets)
    cut_paths = {net: zone.cut(router.paths[net]) for net in cut_nets}
    order = list(group)
    legal = False
    for _ in range(tries):
        for net in cut_nets:
            router.lift(net)
            router.lay(net, cut_paths[net])
        failed = reconnect_in_turn(router, order)
        legal = failed is None and not router.all_conflicts()
        if legal:
            break
        if failed is not None:
            order.remove(failed)
            order.insert(0, failed)
    if legal:
        print(f'  fixed: {router.names_of(order)}, {zone}', flush=True)
    else:
        for net in cut_nets:
            router.lift(net)
        router.restore(saved)
        print(f'  failed: cut {len(cut_nets)} nets, {zone}', flush=True)
    return legal


# ---------------------------------------------------------------- negotiation within a group
def group_costs(router, net, group_occupancy, pressure, history):
    """Prices of tracks and vias for the net, when it may overlap the other nets of the group for a
    price, but not the rest."""
    track_ok, via_ok = router.allowed(net)
    kind = router.track_kind[net]
    claimed = group_occupancy[kind]
    steps = np.where(track_ok, (1.0 + history) * (1.0 + pressure * claimed), route_pf.WALL)
    steps = steps.astype(np.float32)
    steps[track_ok & (router.occupancy[kind] != claimed)] = route_pf.NO_ENTRY
    via_claimed = route_pf.via_occupancy(group_occupancy)
    via_ok &= route_pf.via_occupancy(router.occupancy) == via_claimed
    return steps, np.where(via_ok, 1.0 + pressure * via_claimed, 0).astype(np.float32)


def negotiate(router, group, zone):
    """Cut the group's nets in the zone and reconnect them, over and over, until the whole board is
    legal. If that is not reached, everything is restored."""
    size = 2 * router.grid.size
    saved = router.saved_routes(group)
    cut_paths = {net: zone.cut(router.paths[net]) for net in group}
    group_occupancy = {kind: np.zeros(size, np.int16) for kind in route_pf.COPPER_KINDS}
    for net in group:
        router.lift(net)
        router.lay(net, cut_paths[net])
        route_pf.count_claims(group_occupancy, router.claims[net], +1)
    history = np.zeros(size, np.float32)
    pressure = FIRST_PRESSURE
    rng = np.random.default_rng(SHUFFLE_SEED)
    order = list(group)
    legal = False
    for pass_index in range(PASSES):

        def net_costs(net):
            return group_costs(router, net, group_occupancy, pressure, history)

        all_connected = True
        for net in order:
            router.lift(net)
            route_pf.count_claims(group_occupancy, router.claims[net], -1)
            paths = reconnect(router, net, cut_paths[net], net_costs)
            if paths is None:
                all_connected = False
                paths = cut_paths[net]
            router.lay(net, paths)
            route_pf.count_claims(group_occupancy, router.claims[net], +1)
        conflicts = router.all_conflicts()
        legal = all_connected and not conflicts
        if legal:
            break
        in_group = [nodes for net, nodes in conflicts.items() if net in group]
        shared = route_pf.unique_nodes(in_group)
        if VERBOSE:
            outside = router.names_of(net for net in conflicts if net not in group)
            print(
                f'    pass {pass_index}: fail {not all_connected}, nets in conflict '
                f'{len(in_group)}, cells {len(shared)}, outside group {outside}',
                flush=True,
            )
        history[shared] += HISTORY
        pressure *= PRESSURE_GROWTH
        rng.shuffle(order)
    if legal:
        names = router.names_of(group)
        print(f'  negotiated: {names} in {pass_index + 1} passes, {zone}', flush=True)
    else:
        for net in group:
            router.lift(net)
        router.restore(saved)
        print(f'  negotiation failed: {len(group)} nets, {zone}', flush=True)


# ---------------------------------------------------------------- dead ends
def prune(router, net):
    """Drop the dead ends that the cuts left: end nodes that are not on a pad, one after another."""
    grid = router.grid
    paths = router.paths[net]
    nodes = set(np.concatenate(paths).tolist())
    pad_nodes = set(np.concatenate([pad.nodes for pad in router.pads[net]]).tolist())
    via_cells = set(np.concatenate([grid.via_cells(path) for path in paths]).tolist())

    def connected(node):
        candidates = neighbours(grid, node)
        layer, cell = divmod(node, grid.size)
        if cell in via_cells:
            candidates.append((1 - layer) * grid.size + cell)
        return [candidate for candidate in candidates if candidate in nodes]

    def is_dead_end(node):
        return node not in pad_nodes and len(connected(node)) <= 1

    pending = [node for node in nodes if is_dead_end(node)]
    while pending:
        node = pending.pop()
        if node in nodes and is_dead_end(node):
            nodes.discard(node)
            pending.extend(connected(node))
    alive = np.array(sorted(nodes), np.int64)
    router.paths[net] = [
        part for path in paths for part in kept_parts(grid, path, np.isin(path, alive))
    ]


# ---------------------------------------------------------------- main
def repair_around_conflicts(router):
    for radius in RADII:
        conflicts = router.all_conflicts()
        print(f'radius {radius}: conflicts {router.names_of(conflicts)}', flush=True)
        if not conflicts:
            break
        zone = Zone(router.grid, np.concatenate(list(conflicts.values())), radius)
        conflicting = list(conflicts)
        nearby = [net for net in router.routable_nets() if zone.touches(router.paths[net])]
        group = conflicting + [net for net in nearby if net not in conflicting]
        legal = reroute_cut(router, conflicting, conflicting, zone, 2 * len(conflicting))
        legal = legal or reroute_cut(router, group, nearby, zone, 3 * len(nearby))
        if not legal:
            negotiate(router, group, zone)


def main():
    board_path, routes_path, out_path = sys.argv[1:4]
    with open(board_path) as board_file:
        board = json.load(board_file)
    with open(routes_path) as routes_file:
        routes = json.load(routes_file)
    router = route_pf.Router(board)
    router.paths = paths_on_grid(router, routes)
    for net in router.pads:
        router.lay(net, router.paths.get(net, []))

    reroute_whole(router)
    repair_around_conflicts(router)
    for net in router.routable_nets():
        if router.paths[net]:
            prune(router, net)

    legal = not router.all_conflicts()
    routes = router.routes()
    with open(out_path, 'w') as out_file:
        json.dump(routes, out_file)
    print(
        f'{"ROUTED" if legal else "INCOMPLETE"}: {len(routes["tracks"])} tracks, '
        f'{len(routes["vias"])} vias'
    )
    sys.exit(0 if legal else 1)


if __name__ == '__main__':
    main()
