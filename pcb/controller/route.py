"""Draws the copper connections of the controller boards.

    python3 route.py board.kicad_pcb      # replaces all tracks and vias, saves

Runs in KiCad's python (pcbnew, numpy), without a display.
env: RG_RES (grid step, mm), RG_WRONG, RG_VIA (prices, see STEP_COST), RG_ROUNDS, RG_TIME (s)

Words:
  pad            a spot of copper on the board where a part is soldered
  net            a set of pads that must be connected to each other, such as all GND pads
  track          a flat copper wire on the front or the back of the board
  via            a copper-plated hole that leads a net from one side to the other
  clearance      the gap that must stay between the copper of different nets
  keep-out zone  the cells where a net's track or via leaves no room for other nets' tracks

The idea: lay a fine square grid over both sides of the board, and find every net a way from pad
to pad through the cells, around all other pads, holes and the board's edge. A net that is routed
early easily takes the only way of a later one, so the nets negotiate (the PathFinder method):

1. Route every net by the cheapest way, and let it run through other nets' keep-out zones for now.
2. Where that happened, raise the price for good (the history), like a toll on a jammed road.
3. Route all nets again, with a higher price for overlaps (the pressure). Nets with an easy detour
   now take it; nets with none pay.
4. Repeat until no net overlaps another, or the time is up; then the best round counts.

find_path() finds the cheapest way with the A* search: from a to-do list of reached places, it
always goes on from the one with the lowest cost so far plus distance to go, until that is the
target. Tracks run only along rows and columns, so the clearances are exact on the grid: on the
front rather horizontal, on the back rather vertical, so that they can cross.

Numbering: a cell is (row, col). A node is a cell on a layer, as one number: layer * cells + row *
width + col, where layer 0 is the front, 1 the back. A path is a list of nodes.
"""

import math
import os
import sys
import time
from heapq import heappop, heappush
from typing import NamedTuple

import numpy as np
import pcbnew

to_mm = pcbnew.ToMM
from_mm = pcbnew.FromMM

LAYERS = (pcbnew.F_Cu, pcbnew.B_Cu)
LAYER_LETTERS = 'FB'

# mm
GRID_STEP = float(os.environ.get('RG_RES', '0.1'))
GRID_BORDER = 1  # around the board
ARC_ERROR = 0.005
TRACK_WIDTH = {'signal': 0.2, 'power': 0.3}
WIDEST_HALF_TRACK = TRACK_WIDTH['power'] / 2
VIA_DIAMETER, VIA_DRILL = 0.6, 0.3
CLEARANCE = 0.2  # copper to copper
MARGIN = 0.03  # for the rounding to the grid
PAD_INSET = 0.05  # a track ends at least this far inside its pad
# radii around obstacles where no track centre may be, all sized for the widest track
PAD_KEEPOUT = CLEARANCE + WIDEST_HALF_TRACK + MARGIN
EDGE_KEEPOUT = 0.3 + WIDEST_HALF_TRACK + 0.05
HOLE_CLEARANCE = 0.25  # to unplated holes
AREA_KEEPOUT = VIA_DIAMETER / 2 + 0.05  # around a footprint's keep-out area: room for a via
VIA_FREE_RADIUS = 0.30  # cells that must be free for a via

POWER_NETS = ('VCC', 'GND', 'B+', 'BAT+')
TRACK_KINDS = ('signal', 'power')

# prices
STEP_COST = 1
WRONG_WAY_COST = int(os.environ.get('RG_WRONG', '2'))  # a step against the layer's direction
BEND_COST = 2
VIA_COST = int(os.environ.get('RG_VIA', '20'))
UNREACHED = math.inf
MAX_EXPAND = 600000  # nodes the path search examines before it gives up

# negotiation
ROUNDS = int(os.environ.get('RG_ROUNDS', '60'))
TIME_BUDGET = float(os.environ.get('RG_TIME', '1500'))  # s
FIRST_PRESSURE = 0.5  # price of a cell for each other net there
PRESSURE_GROWTH = 1.5  # per round
PLACES_LOGGED = 3  # per net in conflict

# moves of the path search: row step, column step, direction
MOVES = ((-1, 0, 0), (1, 0, 1), (0, -1, 2), (0, 1, 3))
NO_DIRECTION = -1
VIA_BORDER = 4  # cells along the grid's edge without vias: their disc would not fit

# values of Router.fixed besides the net codes
FREE = 0
BLOCKED = -1


def disk(radius):
    """The cells closer than radius (mm) to a cell, as (row, col) relative to it."""
    n = int(radius / GRID_STEP) + 1
    return [
        (row, col)
        for row in range(-n, n + 1)
        for col in range(-n, n + 1)
        if math.hypot(row, col) * GRID_STEP < radius
    ]


def dilate(mask, offsets):
    """Grow the marked cells of a mask: each also marks the cells at these (row, col) offsets."""
    grown = mask.copy()
    for row, col in offsets:
        grown |= np.roll(np.roll(mask, row, 0), col, 1)
    return grown


def track_kind(net_name):
    return 'power' if net_name in POWER_NETS else 'signal'


def pad_polygons(pad, layer, gap):
    """A pad's outline, grown by gap (mm)."""
    polygons = pcbnew.SHAPE_POLY_SET()
    pad.TransformShapeToPolygon(
        polygons, layer, from_mm(gap), from_mm(ARC_ERROR), pcbnew.ERROR_OUTSIDE
    )
    return polygons


def polygon_edges(polygons):
    """All edges of a SHAPE_POLY_SET, holes included: rows of x1, y1, x2, y2 (mm)."""
    edges = []
    for i in range(polygons.OutlineCount()):
        holes = [polygons.Hole(i, k) for k in range(polygons.HoleCount(i))]
        for chain in [polygons.Outline(i)] + holes:
            count = chain.PointCount()
            for k in range(count):
                a, b = chain.CPoint(k), chain.CPoint((k + 1) % count)
                edges.append((to_mm(a.x), to_mm(a.y), to_mm(b.x), to_mm(b.y)))
    return np.array(edges).reshape(-1, 4)


class Grid:
    def __init__(self, board):
        box = board.GetBoardEdgesBoundingBox()
        self.x0 = to_mm(box.GetLeft()) - GRID_BORDER
        self.y0 = to_mm(box.GetTop()) - GRID_BORDER
        self.width = int((to_mm(box.GetWidth()) + 2 * GRID_BORDER) / GRID_STEP) + 1
        self.height = int((to_mm(box.GetHeight()) + 2 * GRID_BORDER) / GRID_STEP) + 1
        self.cells = self.width * self.height

    def mask(self, polygons):
        """The cells whose centre lies in a SHAPE_POLY_SET, as a boolean array: those from which
        a line to the left crosses an odd number of edges."""
        mask = np.zeros((self.height, self.width), bool)
        edges = polygon_edges(polygons)
        if len(edges):
            x1, y1, x2, y2 = edges.T
            lowest, highest = min(y1.min(), y2.min()), max(y1.max(), y2.max())
            first_row = max(0, int((lowest - self.y0) / GRID_STEP))
            last_row = min(self.height - 1, int((highest - self.y0) / GRID_STEP) + 1)
            column_x = self.x0 + np.arange(self.width) * GRID_STEP
            for row in range(first_row, last_row + 1):
                y = self.y0 + row * GRID_STEP
                hit = ((y1 <= y) & (y2 > y)) | ((y2 <= y) & (y1 > y))
                dx, dy = x2[hit] - x1[hit], y2[hit] - y1[hit]
                crossings = x1[hit] + (y - y1[hit]) * dx / dy
                crossed = (column_x[None, :] > crossings[:, None]).sum(axis=0)
                mask[row] = crossed % 2 == 1
        return mask

    def cell(self, x, y):
        return int(round((y - self.y0) / GRID_STEP)), int(round((x - self.x0) / GRID_STEP))

    def cell_of(self, position):
        return self.cell(to_mm(position.x), to_mm(position.y))

    def xy(self, row, col):
        return self.x0 + col * GRID_STEP, self.y0 + row * GRID_STEP

    def locate(self, node):
        """layer, row, col of a node"""
        layer, cell = divmod(node, self.cells)
        return (layer, *divmod(cell, self.width))

    def board_point(self, node):
        _, row, col = self.locate(node)
        x, y = self.xy(row, col)
        return pcbnew.VECTOR2I(from_mm(x), from_mm(y))

    def nodes_of(self, mask, layer):
        return {layer * self.cells + int(cell) for cell in np.flatnonzero(mask)}

    def vias(self, path):
        """The nodes of a path where it arrives through a via."""
        return [b for a, b in zip(path, path[1:]) if a // self.cells != b // self.cells]

    def straight_runs(self, path):
        """Split a path into straight runs of nodes, which meet at bends and break at vias."""
        runs = []
        run = path[:1]
        for node in path[1:]:
            same_layer = node // self.cells == run[-1] // self.cells
            if same_layer and (len(run) < 2 or node - run[-1] == run[-1] - run[-2]):
                run.append(node)
            else:
                runs.append(run)
                run = [run[-1], node] if same_layer else [node]
        runs.append(run)
        return runs


class Pad(NamedTuple):
    label: str
    centre: tuple  # cell
    nodes: set  # where a track may end


class Round(NamedTuple):
    """The outcome of a negotiation round."""

    score: tuple  # failed nets, nodes in conflict; less is better
    routes: dict
    unfinished: list  # net codes


class Router:
    """The state of a routing. Nets are KiCad's net codes; the track kinds are signal and power.

    fixed[layer, row, col]            FREE, BLOCKED, or the only net that may have copper there
    pads[net]                         list of Pad
    own_copper[net]                   the nodes in its pads: a path there adds no copper
    routes[net]                       the routed paths
    claims[net][track kind]           mask of the net's keep-out zone for tracks of that kind
    occupancy[track kind][layer, ...] how many nets claim the cell
    history[layer, row, col]          price added by past conflicts
    """

    def __init__(self, board):
        self.board = board
        self.grid = Grid(board)
        shape = (2, self.grid.height, self.grid.width)

        self.fixed = np.zeros(shape, np.int32)
        self.block_edge()
        self.block_keepout_areas()
        self.pads = {}
        self.own_copper = {}
        for footprint in board.GetFootprints():
            for pad in footprint.Pads():
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    self.block_hole(pad)
                else:
                    self.add_pad(footprint, pad)

        net_info = board.GetNetInfo()
        self.name = {net: net_info.GetNetItem(net).GetNetname() for net in self.pads}
        self.track_kind = {net: track_kind(name) for net, name in self.name.items()}
        # (a net's own track kind or 'via', its neighbour's track kind) -> cells claimed
        half_widths = {kind: width / 2 for kind, width in TRACK_WIDTH.items()}
        half_widths['via'] = VIA_DIAMETER / 2
        self.claim_disks = {
            (own, other): disk(half_widths[own] + CLEARANCE + half_widths[other] + MARGIN)
            for own in half_widths
            for other in TRACK_KINDS
        }
        self.via_disk = disk(VIA_FREE_RADIUS)

        self.occupancy = {kind: np.zeros(shape, np.int16) for kind in TRACK_KINDS}
        self.history = np.zeros(shape, np.float32)
        self.claims = {}
        self.routes = {}

    # ---------------------------------------------------------------- the board
    def block_edge(self):
        outline = pcbnew.SHAPE_POLY_SET()
        self.board.GetBoardPolygonOutlines(outline, False)
        outside = ~self.grid.mask(outline)
        self.fixed[:, dilate(outside, disk(EDGE_KEEPOUT))] = BLOCKED

    def block_keepout_areas(self):
        """The footprints' rule areas, such as the one under the SKQG's dome."""
        for footprint in self.board.GetFootprints():
            for zone in footprint.Zones():
                bars_copper = zone.GetDoNotAllowTracks() or zone.GetDoNotAllowVias()
                if zone.GetIsRuleArea() and bars_copper:
                    area = dilate(self.grid.mask(zone.Outline()), disk(AREA_KEEPOUT))
                    for layer, board_layer in enumerate(LAYERS):
                        if zone.IsOnLayer(board_layer):
                            self.fixed[layer][area] = BLOCKED

    def block_hole(self, pad):
        row, col = self.grid.cell_of(pad.GetPosition())
        hole_radius = to_mm(pad.GetDrillSize().x) / 2
        for row_step, col_step in disk(hole_radius + HOLE_CLEARANCE + WIDEST_HALF_TRACK + MARGIN):
            self.fixed[:, row + row_step, col + col_step] = BLOCKED

    def add_pad(self, footprint, pad):
        """Keep other nets away from a pad, and make it a target of its net."""
        grid = self.grid
        net = pad.GetNetCode()
        has_net = net > 0
        owner = net if has_net else BLOCKED
        targets = set()
        copper = set()
        for layer, board_layer in enumerate(LAYERS):
            if pad.IsOnLayer(board_layer):
                keepout = grid.mask(pad_polygons(pad, board_layer, PAD_KEEPOUT))
                current = self.fixed[layer][keepout]
                allowed = (current == FREE) | (current == owner)
                self.fixed[layer][keepout] = np.where(allowed, owner, BLOCKED)
                if has_net:
                    whole = grid.mask(pad_polygons(pad, board_layer, 0))
                    core = grid.mask(pad_polygons(pad, board_layer, -PAD_INSET))
                    targets |= grid.nodes_of(core if core.any() else whole, layer)
                    copper |= grid.nodes_of(whole, layer)
        if has_net:
            label = f'{footprint.GetReference()} {pad.GetNumber()}'
            centre = grid.cell_of(pad.GetPosition())
            self.pads.setdefault(net, []).append(Pad(label, centre, targets))
            self.own_copper.setdefault(net, set()).update(copper)

    # ---------------------------------------------------------------- claims
    def dilated_nodes(self, nodes, offsets):
        """The nodes' cells, grown by the offsets: a mask of one layer."""
        mask = np.zeros((self.grid.height, self.grid.width), bool)
        if nodes:
            mask.flat[[node % self.grid.cells for node in nodes]] = True
            mask = dilate(mask, offsets)
        return mask

    def keepout_zone(self, net, paths, neighbour_kind):
        """Where a route keeps tracks of that kind out: a mask of both layers."""
        own_kind = self.track_kind[net]
        layer_nodes = [[], []]
        vias = []
        for path in paths:
            vias += self.grid.vias(path)
            for node in path:
                layer_nodes[node // self.grid.cells].append(node)
        around_vias = self.dilated_nodes(vias, self.claim_disks['via', neighbour_kind])
        track_disk = self.claim_disks[own_kind, neighbour_kind]
        return np.array(
            [self.dilated_nodes(nodes, track_disk) | around_vias for nodes in layer_nodes]
        )

    def rip_up(self, net):
        """Take a net's route off the board."""
        for kind, zone in self.claims.pop(net, {}).items():
            self.occupancy[kind][zone] -= 1
        self.routes.pop(net, None)

    def lay(self, net, paths):
        """Put a net's route on the board."""
        self.claims[net] = {kind: self.keepout_zone(net, paths, kind) for kind in TRACK_KINDS}
        for kind, zone in self.claims[net].items():
            self.occupancy[kind][zone] += 1
        self.routes[net] = paths

    def conflicts(self, net):
        """Where the net's route is in other nets' keep-out zones, as (layer, row, col)."""
        occupancy = self.occupancy[self.track_kind[net]]
        own_copper = self.own_copper[net]
        places = []
        for path in self.routes.get(net, []):
            vias = set(self.grid.vias(path))
            for node in path:
                if node not in own_copper:
                    place = self.grid.locate(node)
                    if occupancy[place] > 1:
                        places.append(place)
                    if node in vias:
                        places += self.via_conflicts(occupancy, *place[1:])
        return places

    def via_conflicts(self, occupancy, row, col):
        """The cells that a via covers in other nets' keep-out zones."""
        return [
            (layer, row + row_step, col + col_step)
            for row_step, col_step in self.via_disk
            for layer in range(2)
            if occupancy[layer, row + row_step, col + col_step] > 1
        ]

    # ---------------------------------------------------------------- routing
    def route_net(self, net, pressure):
        """Route a ripped-up net. Returns whether all its pads got connected."""
        first, *unconnected = self.pads[net]
        connected = [first]
        tree = set(first.nodes)  # all nodes connected so far
        paths = []
        complete = True
        while unconnected and complete:
            pad = self.nearest_pad(connected, unconnected)
            if not pad.nodes & tree:
                path = self.find_path(net, tree, pad, pressure)
                if path is None:
                    print('  FAIL', self.name[net], 'pad', pad.label)
                    complete = False
                else:
                    paths.append(path)
                    tree.update(path)
            tree |= pad.nodes
            unconnected.remove(pad)
            connected.append(pad)
        self.lay(net, paths)
        return complete

    @staticmethod
    def nearest_pad(connected, unconnected):
        """The unconnected pad nearest to a connected one, by rows + columns."""

        def distance(pad):
            row, col = pad.centre
            return min(abs(row - p.centre[0]) + abs(col - p.centre[1]) for p in connected)

        return min(unconnected, key=distance)

    def find_path(self, net, sources, target, pressure):
        """The cheapest path (A*) from any source node to the target pad, source first; or None."""
        grid = self.grid
        width, height, cells = grid.width, grid.height, grid.cells
        fixed, history = list(self.fixed), list(self.history)
        occupancy = list(self.occupancy[self.track_kind[net]])
        own_copper = self.own_copper[net]
        via_disk = self.via_disk
        goal_row, goal_col = target.centre
        cost_to = {}  # node -> cost of the cheapest path to it so far
        came_from = {}  # node -> previous node, direction
        heap = []  # the to-do list: estimated total cost, cost so far, node

        def overlap_cost(layer, row, col):
            """The price of a cell in other nets' keep-out zones; there is none on own pads."""
            if layer * cells + row * width + col in own_copper:
                return 0.0
            nets = occupancy[layer][row, col]
            return float(history[layer][row, col]) + (pressure * nets if nets else 0.0)

        def via_overlap_cost(row, col):
            """The overlap cost of a via: that of the dearest cell it covers, as conflicts() checks
            them all. None where a via cannot be."""
            worst = 0.0
            for layer in range(2):
                layer_fixed = fixed[layer]
                for row_step, col_step in via_disk:
                    disk_row, disk_col = row + row_step, col + col_step
                    owner = layer_fixed[disk_row, disk_col]
                    if owner != FREE and owner != net:
                        return None
                    worst = max(worst, overlap_cost(layer, disk_row, disk_col))
            return worst

        def offer(node, row, col, cost, previous, direction):
            """Keep a path to the node if it is the cheapest so far."""
            if cost < cost_to.get(node, UNREACHED):
                cost_to[node] = cost
                came_from[node] = previous, direction
                estimate = cost + abs(row - goal_row) + abs(col - goal_col)
                heappush(heap, (estimate, cost, node))

        for node in sources:
            _, row, col = grid.locate(node)
            offer(node, row, col, 0.0, None, NO_DIRECTION)

        found = None
        expanded = 0
        while heap:
            _, cost, node = heappop(heap)
            if cost > cost_to[node]:  # a cheaper way was found since it was listed
                continue
            if node in target.nodes:
                found = node
                break
            expanded += 1
            if expanded > MAX_EXPAND:
                break
            layer, cell = divmod(node, cells)
            row, col = divmod(cell, width)
            direction = came_from[node][1]
            layer_fixed = fixed[layer]
            for row_step, col_step, move in MOVES:
                to_row, to_col = row + row_step, col + col_step
                if not (0 <= to_row < height and 0 <= to_col < width):
                    continue
                owner = layer_fixed[to_row, to_col]
                if owner != FREE and owner != net:
                    continue
                wrong_way = row_step != 0 if layer == 0 else col_step != 0
                step = WRONG_WAY_COST if wrong_way else STEP_COST
                bend = BEND_COST if direction != NO_DIRECTION and direction != move else 0
                to_cost = cost + step + bend + overlap_cost(layer, to_row, to_col)
                to_node = layer * cells + to_row * width + to_col
                offer(to_node, to_row, to_col, to_cost, node, move)
            if VIA_BORDER <= row < height - VIA_BORDER and VIA_BORDER <= col < width - VIA_BORDER:
                overlap = via_overlap_cost(row, col)
                if overlap is not None:
                    other_side = (node + cells) % (2 * cells)
                    via_cost = cost + VIA_COST + 2 * overlap
                    offer(other_side, row, col, via_cost, node, NO_DIRECTION)

        return None if found is None else self.steps_to(found, came_from)

    @staticmethod
    def steps_to(node, came_from):
        """The path that led find_path() to a node."""
        path = []
        while node is not None:
            path.append(node)
            node = came_from[node][0]
        return path[::-1]

    # ---------------------------------------------------------------- negotiation
    def negotiate(self, order):
        """Route all nets, over and over, until none overlaps another. Keeps the best round and
        returns its unfinished nets."""
        start = time.time()
        pressure = FIRST_PRESSURE
        best = None
        for round_index in range(ROUNDS):
            failed = self.route_all(order, pressure)
            conflicts = self.note_conflicts(order)
            overlapping = sorted(self.name[net] for net in conflicts)
            print(
                f'round {round_index}: pres {pressure:.1f}, {len(failed)} failed '
                f'{self.names_of(failed)}, {len(conflicts)} nets overlapping {overlapping}',
                flush=True,
            )
            if conflicts:
                print('   ', self.describe(conflicts), flush=True)
            score = len(failed), sum(len(places) for places in conflicts.values())
            if best is None or score < best.score:
                unfinished = sorted(set(failed) | set(conflicts))
                best = Round(score, dict(self.routes), unfinished)
            if not failed and not conflicts:
                break
            if time.time() - start > TIME_BUDGET:
                print(f'time budget reached, keeping the best round: {best.score}', flush=True)
                break
            first = failed + [net for net in conflicts if net not in failed]
            order = first + [net for net in order if net not in first]
            pressure *= PRESSURE_GROWTH
        self.routes = best.routes
        return best.unfinished

    def names_of(self, nets):
        return [self.name[net] for net in nets]

    def route_all(self, order, pressure):
        """Returns the nets that failed."""
        failed = []
        for net in order:
            self.rip_up(net)
            if not self.route_net(net, pressure):
                failed.append(net)
        return failed

    def note_conflicts(self, order):
        """{net: places} of the nets in conflict; adds them to the history."""
        conflicts = {}
        for net in order:
            places = self.conflicts(net)
            if places:
                conflicts[net] = places
                for layer, row, col in places:
                    self.history[layer, row - 1 : row + 2, col - 1 : col + 2] += 1.0
        return conflicts

    def describe(self, conflicts):
        """A few places of each net in conflict."""
        texts = []
        for net, places in conflicts.items():
            stride = max(1, len(places) // PLACES_LOGGED)
            points = [
                '(%.1f,%.1f,%s)' % (*self.grid.xy(row, col), LAYER_LETTERS[layer])
                for layer, row, col in places[::stride][:PLACES_LOGGED]
            ]
            texts.append(f'{self.name[net]} @ ' + ','.join(points))
        return '; '.join(texts)

    # ---------------------------------------------------------------- output
    def add_copper(self):
        """Add the routes to the board. Returns the numbers of tracks and vias."""
        tracks = vias = 0
        for net, paths in self.routes.items():
            board_net = self.board.FindNet(self.name[net])
            width = TRACK_WIDTH[self.track_kind[net]]
            for path in paths:
                for run in self.grid.straight_runs(path):
                    if len(run) > 1:
                        self.add_track(run[0], run[-1], width, board_net)
                        tracks += 1
                for node in self.grid.vias(path):
                    self.add_via(node, board_net)
                    vias += 1
        return tracks, vias

    def add_track(self, start, end, width, board_net):
        track = pcbnew.PCB_TRACK(self.board)
        track.SetStart(self.grid.board_point(start))
        track.SetEnd(self.grid.board_point(end))
        track.SetWidth(from_mm(width))
        track.SetLayer(LAYERS[start // self.grid.cells])
        track.SetNet(board_net)
        self.board.Add(track)

    def add_via(self, node, board_net):
        via = pcbnew.PCB_VIA(self.board)
        via.SetPosition(self.grid.board_point(node))
        via.SetWidth(from_mm(VIA_DIAMETER))
        via.SetDrill(from_mm(VIA_DRILL))
        via.SetNet(board_net)
        self.board.Add(via)


def main():
    path = sys.argv[1]
    board = pcbnew.LoadBoard(path)
    for track in list(board.GetTracks()):
        board.Delete(track)
    router = Router(board)
    # signals first, power last
    order = sorted(
        router.pads, key=lambda net: (router.track_kind[net] == 'power', router.name[net])
    )
    unfinished = router.negotiate(order)
    tracks, vias = router.add_copper()
    pcbnew.SaveBoard(path, board)
    print(f'{path}: {tracks} tracks, {vias} vias, failed {router.names_of(unfinished)}')
    sys.exit(1 if unfinished else 0)


if __name__ == '__main__':
    main()
