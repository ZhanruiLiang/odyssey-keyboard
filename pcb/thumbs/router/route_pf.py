"""Draws the copper connections of the thumb boards.

    python3 route_pf.py board.json routes.json [--iters N] [--resume]

In:   board.json, the board's outline, holes and pads, from kicad_io.py export.
Out:  routes.json, the copper to draw, for kicad_io.py import. If some connections are still too
      close to each other, the last line of output says INCOMPLETE and the exit status is 1;
      repair.py then takes over.
Runs on the venv's python (numpy, shapely), with the path search in C (astar.c).

Words:
  pad        a spot of copper on the board where a part is soldered
  net        a set of pads that must be connected to each other, such as all GND pads
  track      a flat copper wire on the front or the back of the board
  via        a copper-plated hole that leads a net from one side to the other
  clearance  the gap that must stay between the copper of different nets

The idea: lay a fine square grid over both sides of the board, and find every net a way from pad
to pad through the cells, not too close to any other net. A net that is routed early easily takes
the only way of a later one, so the nets negotiate (the PathFinder method, McMurchie & Ebeling
1995):

1. Route every net by the cheapest way (the A* search in astar.c), and let nets overlap for now.
2. Find the cells that several nets want, and make them more expensive, like a toll on a jammed
   road.
3. Route every net again. Those with an easy detour now take it; those with none pay.
4. Repeat, with rising prices, until no two nets overlap.

The price of a cell is (1 + history) * (1 + pressure * occupancy):
  occupancy  how many other nets are too close to the cell now
  pressure   how much that matters; rises every pass
  history    how often the cell was fought over before

If time or passes run out first, legalize() fixes what is left by treating the other nets as
walls. --resume goes straight to that step, with the routes of the last run
(routes.json.state.npz).

Clearance is checked with claims. To a path search, a track is a line without width: its centre
line. So a net claims every cell where the centre line of other copper would come too close. Wider
copper must stay further away, so there are three sets of claims: against signal tracks, power
tracks and vias.

Numbering: a cell is row * grid width + column. A node is a cell on one side: cells of the front
come first, then those of the back (cell + grid size). A path is an array of nodes, each next to
the one before. Nets are numbered from 1.
"""

import argparse
import ctypes
import json
import math
import os
import sys
import time
from typing import NamedTuple

import numpy as np
import shapely
from shapely.geometry import Point, Polygon

HERE = os.path.dirname(os.path.abspath(__file__))

# mm
GRID_STEP = float(os.environ.get('PF_RES', '0.1'))
GRID_BORDER = 1  # around the board
CLEARANCE = 0.2  # copper to copper
EDGE_CLEARANCE = 0.3
HOLE_CLEARANCE = 0.2  # to unplated holes
MARGIN = float(os.environ.get('PF_MARGIN', '0.03'))  # added to all clearances
VIA_DIAMETER = 0.6
VIA_DRILL = 0.3
PAD_INSET = 0.05  # a track ends at least this far inside its pad
TRACK_WIDTH = {'signal': 0.2, 'power': 0.3}

POWER_NETS = {'VCC', 'GND'}
COPPER_KINDS = ('signal', 'power', 'via')
HALF_WIDTH = {
    'signal': TRACK_WIDTH['signal'] / 2,
    'power': TRACK_WIDTH['power'] / 2,
    'via': VIA_DIAMETER / 2,
}

# prices, in steps of one free cell
VIA_COST = float(os.environ.get('PF_VIA', '12'))
BEND_COST = float(os.environ.get('PF_BEND', '0.4'))
# special step prices: a wall, and a cell that a path may not enter but, unlike a wall, may pass by
# diagonally
WALL = 0
NO_ENTRY = -1

# negotiation: see the top of this file
FIRST_PRESSURE = 0.5
PRESSURE_GROWTH = float(os.environ.get('PF_GROW', '1.35'))  # per pass
MAX_PRESSURE = 100.0  # with more, the history no longer matters, and the nets go round in circles
TRACK_HISTORY = 2.0  # added to a cell in conflict, per pass: the price of a track there
VIA_HISTORY = 0.5  # and of a via
DEADLINE = float(os.environ.get('PF_DEADLINE', '1400'))  # s; route.sh stops the router at 1800

# legalising: the last conflicts, fixed with other nets as walls
LEGALIZE_PASSES = 8
NEIGHBOURHOOD = 1.5  # mm around a conflict
NEIGHBOURHOOD_STRIDE = 3  # cells: every claim is wider than that
SHUFFLED_GROUPS = 6

DEFAULT_MAX_EXPAND = 40_000_000  # nodes the path search examines before it gives up
MAX_EXPAND = int(os.environ.get('PF_EXPAND', DEFAULT_MAX_EXPAND))
MAX_PATH = 4_000_000  # nodes

# values of Router.fixed besides the net numbers
FREE = 0
BLOCKED = -1

FLOATS = np.ctypeslib.ndpointer(np.float32, flags='C')
BYTES = np.ctypeslib.ndpointer(np.uint8, flags='C')
INTS = np.ctypeslib.ndpointer(np.int32, flags='C')

astar = ctypes.CDLL(os.path.join(HERE, 'libastar.so')).astar
astar.restype = ctypes.c_int
astar.argtypes = [
    ctypes.c_int,  # width
    ctypes.c_int,  # height
    FLOATS,  # step_cost
    FLOATS,  # via_price
    BYTES,  # is_target
    INTS,  # sources
    ctypes.c_int,
    INTS,  # goal_col
    INTS,  # goal_row
    ctypes.c_int,
    ctypes.c_float,  # via_cost
    ctypes.c_float,  # bend_cost
    ctypes.c_long,  # max_expand
    INTS,  # out
    ctypes.c_int,
]


class Piece(NamedTuple):
    """A connected part of a net (such as a pad), to be joined to the others."""

    nodes: np.ndarray
    centre: int  # cell


# ---------------------------------------------------------------- grid
def polygon_of(ring):
    return Polygon(ring['outer'], ring['holes'])


class Grid:
    def __init__(self, outline, keepouts=()):
        self.board = shapely.union_all([polygon_of(ring) for ring in outline])
        if keepouts:  # no copper: counts as off-board, so the edge clearance applies too
            areas = shapely.union_all([Polygon(points) for points in keepouts])
            self.board = self.board.difference(areas)
        x0, y0, x1, y1 = self.board.bounds
        self.x0, self.y0 = x0 - GRID_BORDER, y0 - GRID_BORDER
        self.width = int((x1 - x0 + 2 * GRID_BORDER) / GRID_STEP) + 1
        self.height = int((y1 - y0 + 2 * GRID_BORDER) / GRID_STEP) + 1
        self.size = self.width * self.height

    def mask(self, shape):
        """The cells whose centre lies in the shape, as a boolean array."""
        mask = np.zeros(self.size, bool)
        if not shape.is_empty:
            x0, y0, x1, y1 = shape.bounds
            first_col = max(0, int((x0 - self.x0) / GRID_STEP))
            last_col = min(self.width - 1, int((x1 - self.x0) / GRID_STEP) + 1)
            first_row = max(0, int((y0 - self.y0) / GRID_STEP))
            last_row = min(self.height - 1, int((y1 - self.y0) / GRID_STEP) + 1)
            cols, rows = np.meshgrid(
                np.arange(first_col, last_col + 1), np.arange(first_row, last_row + 1)
            )
            x, y = self.x0 + cols * GRID_STEP, self.y0 + rows * GRID_STEP
            inside = shapely.contains_xy(shape, x, y)
            mask[(rows * self.width + cols)[inside]] = True
        return mask

    def xy(self, cell):
        row, col = divmod(cell, self.width)
        return self.x0 + col * GRID_STEP, self.y0 + row * GRID_STEP

    def cell(self, x, y):
        row = int(round((y - self.y0) / GRID_STEP))
        col = int(round((x - self.x0) / GRID_STEP))
        return row * self.width + col

    def disk(self, radius):
        """The cells closer than radius (mm) to a cell, as numbers to add to that cell's."""
        n = int(radius / GRID_STEP) + 1
        return np.array(
            [
                row * self.width + col
                for row in range(-n, n + 1)
                for col in range(-n, n + 1)
                if math.hypot(row, col) * GRID_STEP < radius
            ],
            np.int64,
        )

    def via_cells(self, path):
        """The cells where a path changes layers."""
        layers = path // self.size
        return path[np.flatnonzero(layers[1:] != layers[:-1])] % self.size

    def straight_runs(self, path):
        """Split a path into straight runs of nodes, which meet at bends and break at vias."""
        path = path.tolist()
        runs = []
        run = path[:1]
        for node in path[1:]:
            same_layer = node // self.size == run[-1] // self.size
            if same_layer and (len(run) < 2 or node - run[-1] == run[-1] - run[-2]):
                run.append(node)
            else:
                runs.append(run)
                run = [run[-1], node] if same_layer else [node]
        runs.append(run)
        return runs


def unique_nodes(arrays):
    return np.unique(np.concatenate(arrays)) if arrays else np.zeros(0, np.int64)


def count_claims(occupancy, claims, change):
    """Add a net's claims to the occupancy counts (change = +1), or take them out (-1)."""
    for kind, nodes in claims.items():
        occupancy[kind][nodes] += change


def via_occupancy(occupancy):
    """How often each cell is claimed against vias, on either layer."""
    return occupancy['via'].reshape(2, -1).sum(axis=0, dtype=np.int16)


# ---------------------------------------------------------------- router
class Router:
    """The state of a routing.

    fixed[kind][node]      whether the board allows copper of that kind to be centred here: FREE,
                           BLOCKED, or the number of the only net that may
    pads[net]              a Piece for each pad
    paths[net]             the routed paths
    claims[net][kind]      nodes where other nets' copper of that kind may not be centred
    occupancy[kind][node]  how many nets claim the node
    history, via_history   price added by past conflicts, per node and per cell

    kind is one of COPPER_KINDS. A net's route changes in two steps: lift() takes its claims off the
    board, so that it does not block itself, and lay() gives it a new route.
    """

    def __init__(self, board):
        self.grid = grid = Grid(board['outline'], board.get('keepout', []))
        print(
            f'grid {grid.width} x {grid.height} = {grid.size} cells/layer at {GRID_STEP} mm',
            flush=True,
        )
        names = sorted({pad['net'] for pad in board['pads'] if pad['net']})
        self.net_id = {name: i for i, name in enumerate(names, 1)}
        self.net_name = {net: name for name, net in self.net_id.items()}
        self.track_kind = {
            net: 'power' if name in POWER_NETS else 'signal' for name, net in self.net_id.items()
        }

        self.fixed = {kind: np.zeros(2 * grid.size, np.int32) for kind in COPPER_KINDS}
        self.block_edges_and_holes(board)
        self.pads = {}
        for pad in board['pads']:
            self.add_pad(pad)

        # (kind of copper, kind of copper too close to it) -> the cells that the first one claims
        # around its centre
        self.claim_disks = {
            (own, other): grid.disk(HALF_WIDTH[own] + CLEARANCE + HALF_WIDTH[other] + MARGIN)
            for own in COPPER_KINDS
            for other in COPPER_KINDS
        }
        self.occupancy = {kind: np.zeros(2 * grid.size, np.int16) for kind in COPPER_KINDS}
        self.history = np.zeros(2 * grid.size, np.float32)
        self.via_history = np.zeros(grid.size, np.float32)
        self.claims = {}
        self.paths = {}
        self.path_buffer = np.zeros(MAX_PATH, np.int32)

    # ---------------------------------------------------------------- the board
    def block(self, kind, mask):
        """Bar copper of that kind from the marked cells, on both layers."""
        self.fixed[kind].reshape(2, -1)[:, mask] = BLOCKED

    def block_edges_and_holes(self, board):
        grid = self.grid
        for kind in COPPER_KINDS:
            inset = EDGE_CLEARANCE + HALF_WIDTH[kind] + MARGIN
            self.block(kind, ~grid.mask(grid.board.buffer(-inset)))
            for x, y, radius in board['npth']:
                reach = radius + HOLE_CLEARANCE + HALF_WIDTH[kind] + MARGIN
                self.block(kind, grid.mask(Point(x, y).buffer(reach)))
        for points in board.get('novia', []):  # flex joints: tracks only
            self.block('via', grid.mask(Polygon(points).buffer(VIA_DIAMETER / 2 + MARGIN)))

    def add_pad(self, pad):
        """Keep other nets away from a pad, and make it a piece of its net."""
        grid = self.grid
        net = self.net_id.get(pad['net'], BLOCKED)
        centre = grid.cell(pad['x'], pad['y'])
        nodes = []
        for layer_name, rings in pad['layers'].items():
            layer = 0 if layer_name == 'F' else 1
            copper = shapely.union_all([polygon_of(ring) for ring in rings])
            for kind in COPPER_KINDS:
                mask = grid.mask(copper.buffer(CLEARANCE + HALF_WIDTH[kind] + MARGIN))
                fixed = self.fixed[kind].reshape(2, -1)[layer]
                owner = net if kind != 'via' else BLOCKED
                current = fixed[mask]
                fixed[mask] = np.where((current == FREE) | (current == owner), owner, BLOCKED)
            core = grid.mask(copper.buffer(-PAD_INSET))
            if not core.any():
                core[centre] = True
            nodes.append(np.flatnonzero(core) + layer * grid.size)
        if net != BLOCKED:
            self.pads.setdefault(net, []).append(Piece(np.concatenate(nodes), centre))

    def routable_nets(self):
        return [net for net, pads in self.pads.items() if len(pads) > 1]

    def names_of(self, nets):
        return [self.net_name[net] for net in nets]

    # ---------------------------------------------------------------- laying routes
    def claims_of(self, net, paths):
        """The nodes that the net claims when it takes these paths, for each kind of copper."""
        grid = self.grid
        own_kind = self.track_kind[net]
        nodes = np.concatenate(paths) if paths else np.zeros(0, np.int64)
        vias = [grid.via_cells(path) for path in paths]
        vias = np.concatenate(vias) if vias else np.zeros(0, np.int64)
        claims = {}
        for kind in COPPER_KINDS:
            claimed = []
            for layer in range(2):
                cells = nodes[nodes // grid.size == layer] % grid.size
                for centres, own in ((cells, own_kind), (vias, 'via')):
                    disks = centres[:, None] + self.claim_disks[own, kind][None, :]
                    claimed.append(layer * grid.size + disks.ravel())
            claimed = unique_nodes(claimed)
            claims[kind] = claimed[(claimed >= 0) & (claimed < 2 * grid.size)]
        return claims

    def lift(self, net):
        """Take the net's claims off the board; its route is kept until lay()."""
        count_claims(self.occupancy, self.claims.get(net, {}), -1)

    def put_back(self, net):
        """Undo lift()."""
        count_claims(self.occupancy, self.claims[net], +1)

    def lay(self, net, paths):
        """Give a lifted net a new route."""
        self.paths[net] = paths
        self.claims[net] = self.claims_of(net, paths)
        self.put_back(net)

    def saved_routes(self, nets):
        return {net: (self.paths[net], self.claims[net]) for net in nets}

    def restore(self, saved):
        """Lay the saved routes of lifted nets again."""
        for net, (paths, claims) in saved.items():
            self.paths[net] = paths
            self.claims[net] = claims
            self.put_back(net)

    # ---------------------------------------------------------------- routing a net
    def allowed(self, net):
        """Where the board lets the net have tracks (nodes) and vias (cells), as masks."""
        track = self.fixed[self.track_kind[net]]
        via = self.fixed['via'].reshape(2, -1)
        return (track == FREE) | (track == net), ((via == FREE) | (via == net)).all(axis=0)

    def shared_costs(self, net, pressure):
        """Prices of tracks (nodes) and vias (cells) for the net, when it may overlap others for a
        price."""
        track_ok, via_ok = self.allowed(net)
        occupancy = self.occupancy[self.track_kind[net]]
        steps = np.where(track_ok, (1.0 + self.history) * (1.0 + pressure * occupancy), WALL)
        vias = np.where(
            via_ok, (1.0 + self.via_history) * (1.0 + pressure * via_occupancy(self.occupancy)), 0
        )
        return steps.astype(np.float32), vias.astype(np.float32)

    def wall_costs(self, net):
        """Prices of tracks (nodes) and vias (cells) for the net, when it may not overlap others."""
        track_ok, via_ok = self.allowed(net)
        steps = np.where(track_ok, 1.0 + self.history, WALL).astype(np.float32)
        steps[track_ok & (self.occupancy[self.track_kind[net]] != 0)] = NO_ENTRY
        via_ok &= via_occupancy(self.occupancy) == 0
        return steps, np.where(via_ok, 1.0 + self.via_history, 0).astype(np.float32)

    def join(self, pieces, costs, max_expand=MAX_EXPAND):
        """Connect the pieces of a net: from the first one to the nearest other, then from both of
        them to the next, and so on. Returns the paths, None if a piece cannot be reached."""
        grid = self.grid
        step_costs, via_prices = costs
        connected = set(pieces[0].nodes.tolist())
        unconnected = list(pieces[1:])
        paths = []
        is_target = np.zeros(2 * grid.size, np.uint8)
        while unconnected and paths is not None:
            is_target[:] = 0
            for piece in unconnected:
                is_target[piece.nodes] = 1
            sources = np.array(sorted(connected), np.int32)
            centres = np.array([piece.centre for piece in unconnected], np.int32)
            length = astar(
                grid.width,
                grid.height,
                step_costs,
                via_prices,
                is_target,
                sources,
                len(sources),
                centres % grid.width,
                centres // grid.width,
                len(centres),
                VIA_COST,
                BEND_COST,
                max_expand,
                self.path_buffer,
                len(self.path_buffer),
            )
            if length > 0:
                path = self.path_buffer[:length].astype(np.int64)
                hit = next(k for k, piece in enumerate(unconnected) if path[0] in piece.nodes)
                connected.update(path.tolist(), unconnected.pop(hit).nodes.tolist())
                paths.append(path)
            else:
                paths = None
        return paths

    # ---------------------------------------------------------------- conflicts
    def conflicts(self, net):
        """The nodes of the net's route inside other nets' claims."""
        size = self.grid.size
        occupancy = self.occupancy[self.track_kind[net]]
        via_occupancy = self.occupancy['via'].reshape(2, -1)
        shared = []
        for path in self.paths.get(net, []):
            shared.append(path[occupancy[path] > 1])
            vias = self.grid.via_cells(path)
            vias = vias[(via_occupancy[:, vias] > 1).any(axis=0)]
            shared += [vias, vias + size]
        return unique_nodes(shared)

    def all_conflicts(self):
        """{net: nodes} of the nets in conflict."""
        conflicts = {net: self.conflicts(net) for net in self.routable_nets()}
        return {net: nodes for net, nodes in conflicts.items() if len(nodes)}

    def in_conflict(self, nets):
        return any(len(self.conflicts(net)) for net in nets)

    # ---------------------------------------------------------------- negotiation
    def negotiate(self, iterations):
        """Route all nets, over and over, until no two overlap. False if that is not reached."""
        nets = sorted(
            self.routable_nets(),
            key=lambda net: (self.track_kind[net] != 'power', -len(self.pads[net])),
        )
        pressure = FIRST_PRESSURE
        order = nets
        start = time.time()
        done = False
        for iteration in range(iterations):
            pass_start = time.time()
            if pass_start - start > DEADLINE:
                print(f'deadline: stopping after {iteration} iterations', flush=True)
                break
            unroutable = self.reroute(order, pressure)
            conflicts = self.all_conflicts()
            shared = unique_nodes(list(conflicts.values()))
            self.history[shared] += TRACK_HISTORY
            self.via_history[np.unique(shared % self.grid.size)] += VIA_HISTORY
            print(
                f'iter {iteration}: pf {pressure:.2f}, routed {len(order)}, '
                f'unroutable {self.names_of(unroutable)}, nets in conflict {len(conflicts)}, '
                f'cells {len(shared)}, {time.time() - pass_start:.1f} s',
                flush=True,
            )
            done = not conflicts and not unroutable
            if done:
                break
            pressure = min(pressure * PRESSURE_GROWTH, MAX_PRESSURE)
            # every net again, as those without a conflict must be free to move out of the way too;
            # those with one go first, shuffled
            conflicted = [net for net in nets if net in conflicts]
            np.random.default_rng(iteration).shuffle(conflicted)
            order = conflicted + [net for net in nets if net not in conflicts]
        return done

    def reroute(self, nets, pressure):
        """Route the nets one after the other. Returns those that keep their old route for want of
        a new one."""
        unroutable = []
        for net in nets:
            self.lift(net)
            paths = self.join(self.pads[net], self.shared_costs(net, pressure))
            if paths is None:
                unroutable.append(net)
                paths = self.paths.get(net, [])
            self.lay(net, paths)
        return unroutable

    # ---------------------------------------------------------------- legalising
    def legalize(self):
        """Fix the conflicts that the negotiation left, with the other nets as walls. False if some
        stay."""
        for pass_index in range(LEGALIZE_PASSES):
            conflicted = list(self.all_conflicts())
            print(
                f'legalize {pass_index}: {len(conflicted)} nets in conflict '
                f'{self.names_of(conflicted)}',
                flush=True,
            )
            if not conflicted:
                break
            rng = np.random.default_rng(100 + pass_index)
            rng.shuffle(conflicted)
            for net in conflicted:
                shared = self.conflicts(net)
                if len(shared):
                    self.fix_conflict(net, shared, rng)
        return not self.all_conflicts()

    def fix_conflict(self, net, shared, rng):
        """Reroute the net alone or, if that fails, together with ever more of its neighbours."""
        for group in self.groups_to_reroute(net, shared, rng):
            if self.reroute_legally(group):
                names = self.names_of(group)
                print(f'  fixed {self.net_name[net]} with {names}', flush=True)
                break

    def groups_to_reroute(self, net, shared, rng):
        """Groups of nets in the order to route them in: the net and the partners it overlaps, then
        also the other nets near the conflict, shuffled."""
        others = [other for other in self.routable_nets() if other != net]
        partners = [other for other in others if self.claims_any(other, shared)]
        nearby = self.neighbourhood(shared)
        neighbours = [
            other for other in others if other not in partners and self.claims_any(other, nearby)
        ]
        groups = [[net], [net] + partners, partners + [net]]
        for k in range(SHUFFLED_GROUPS):
            group = partners + neighbours
            rng.shuffle(group)
            position = 0 if k % 2 == 0 else len(group) // 2
            groups.append(group[:position] + [net] + group[position:])
        return groups

    def claims_any(self, net, nodes):
        return any(np.isin(nodes, claimed).any() for claimed in self.claims[net].values())

    def neighbourhood(self, nodes):
        """A sparse sample of the nodes, on both layers, around the given ones."""
        grid = self.grid
        reach = int(NEIGHBOURHOOD / GRID_STEP)
        offsets = np.arange(-reach, reach + 1, NEIGHBOURHOOD_STRIDE)
        square = (offsets[:, None] * grid.width + offsets[None, :]).ravel()
        cells = np.unique(((nodes % grid.size)[:, None] + square[None, :]).ravel())
        return np.concatenate([cells, cells + grid.size])

    def reroute_legally(self, group):
        """Reroute the nets in turn, with all others as walls. Restores them all if one finds no
        way or a conflict is left."""
        saved = self.saved_routes(group)
        for net in group:
            self.lift(net)
        laid = []
        for net in group:
            paths = self.join(self.pads[net], self.wall_costs(net))
            if paths is None:
                break
            self.lay(net, paths)
            laid.append(net)
        legal = len(laid) == len(group) and not self.in_conflict(group)
        if not legal:
            for net in laid:
                self.lift(net)
            self.restore(saved)
        return legal

    # ---------------------------------------------------------------- output
    def routes(self):
        """The routed copper, as routes.json has it."""
        grid = self.grid
        tracks, vias = [], []
        for net, paths in self.paths.items():
            name = self.net_name[net]
            width = TRACK_WIDTH[self.track_kind[net]]
            for path in paths:
                for run in grid.straight_runs(path):
                    if len(run) > 1:
                        layer = 'F' if run[0] < grid.size else 'B'
                        start, end = grid.xy(run[0] % grid.size), grid.xy(run[-1] % grid.size)
                        tracks.append((*start, *end, width, layer, name))
                for cell in grid.via_cells(path).tolist():
                    vias.append((*grid.xy(cell), VIA_DIAMETER, VIA_DRILL, name))
        return {'tracks': tracks, 'vias': vias}

    def conflict_places(self):
        """{net name: [(x, y, layer)]}: every third node in conflict."""
        size = self.grid.size
        return {
            self.net_name[net]: [(*self.grid.xy(n % size), n // size) for n in nodes[::3].tolist()]
            for net, nodes in self.all_conflicts().items()
        }

    # ---------------------------------------------------------------- saved state
    def save_state(self, state_file):
        paths = {
            self.net_name[net]: [path.astype(np.int32) for path in paths]
            for net, paths in self.paths.items()
        }
        np.savez_compressed(state_file, paths=np.array(paths, dtype=object), hist=self.history)

    def load_state(self, state_file):
        state = np.load(state_file, allow_pickle=True)
        saved = state['paths'].item()
        self.history[:] = state['hist']
        for net in self.routable_nets():
            paths = saved.get(self.net_name[net], [])
            self.lay(net, [np.asarray(path, np.int64) for path in paths])
        print(f'resumed {len(saved)} nets from {state_file}', flush=True)


def parse_arguments():
    parser = argparse.ArgumentParser(description='Draw the connections of a board.')
    parser.add_argument('board', help='board.json, from kicad_io.py export')
    parser.add_argument('routes', help='routes.json to write')
    parser.add_argument('--iters', type=int, default=40, help='most negotiation passes')
    parser.add_argument('--resume', action='store_true', help="legalise the last run's routes")
    return parser.parse_args()


def main():
    args = parse_arguments()
    with open(args.board) as board_file:
        board = json.load(board_file)
    start = time.time()
    router = Router(board)
    print(f'setup {time.time() - start:.1f} s, {len(router.pads)} nets', flush=True)

    state_file = args.routes + '.state.npz'
    if args.resume and os.path.exists(state_file):
        router.load_state(state_file)
        routed = router.legalize()
    else:
        routed = router.negotiate(args.iters)
        router.save_state(state_file)
        routed = routed or router.legalize()
    if routed:
        router.save_state(state_file)

    routes = router.routes()
    if not routed:
        routes['conflicts'] = router.conflict_places()
    with open(args.routes, 'w') as routes_file:
        json.dump(routes, routes_file)
    # route.sh looks for INCOMPLETE in the last line
    print(
        f'{"ROUTED" if routed else "INCOMPLETE"}: {len(routes["tracks"])} tracks, '
        f'{len(routes["vias"])} vias, {time.time() - start:.0f} s total'
    )
    sys.exit(0 if routed else 1)


if __name__ == '__main__':
    main()
