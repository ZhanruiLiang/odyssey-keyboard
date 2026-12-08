/* Finds the cheapest path for a copper connection. route_pf.py calls astar(), through ctypes.
 *
 * The board is a grid of cells on 2 layers, its front and its back. A path goes from a cell to one
 * of the 8 around it, or through a via (a plated hole) to the same cell of the other layer. Every
 * such move has a price: cells that other connections want cost more, and so do vias and bends.
 *
 * The search is the well-known A* ("A star") method:
 * 1. Start with a to-do list of the places where the path may begin, at cost 0.
 * 2. Take the most promising place off the list: the one with the lowest sum of the cost to get
 *    there and the distance still to go (the estimate).
 * 3. If it is a target, done: follow the steps back to the start.
 * 4. Otherwise look at each place one move further. If this is the cheapest way to it so far,
 *    remember that, and put the place on the list. Go on with 2.
 *
 * Numbering: a cell is row * width + column. A node is a cell on a layer: the cells of the front
 * come first, then those of the back, so node = layer * (width * height) + cell.
 *
 * Build: gcc -O2 -shared -fPIC -o libastar.so astar.c
 */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>

#define FIRST_CAPACITY (1 << 16)
#define STRAIGHT_MOVES 4
#define MOVES 8
#define NO_DIRECTION -1
#define NO_NODE -1

static const int ROW_STEP[MOVES] = {-1, 1, 0, 0, -1, -1, 1, 1};
static const int COL_STEP[MOVES] = {0, 0, -1, 1, -1, 1, -1, 1};
static const float MOVE_LENGTH[MOVES] = {
    1, 1, 1, 1, 1.41421356f, 1.41421356f, 1.41421356f, 1.41421356f,
};

/* ---------------------------------------------------------------- heap
 * The to-do list, kept as a binary heap: an array in which every item comes after its parent, item
 * (i - 1) / 2, so that the lowest estimate is always in front and cheap to find. The order in which
 * it returns equal estimates decides between equally good paths, so changing it changes the routed
 * boards. */
typedef struct {
    float estimate;
    int32_t node;
} HeapItem;

static HeapItem *heap = NULL;
static long heap_capacity = 0, heap_size = 0;

static void heap_push(float estimate, int32_t node)
{
    if (heap_size >= heap_capacity) {
        heap_capacity = heap_capacity ? heap_capacity * 2 : FIRST_CAPACITY;
        heap = realloc(heap, heap_capacity * sizeof(HeapItem));
    }
    long i = heap_size++;
    while (i > 0) {
        long parent = (i - 1) / 2;
        if (heap[parent].estimate <= estimate) break;
        heap[i] = heap[parent];
        i = parent;
    }
    heap[i].estimate = estimate;
    heap[i].node = node;
}

static int32_t heap_pop(void)
{
    int32_t top = heap[0].node;
    HeapItem last = heap[--heap_size];
    long i = 0;
    for (;;) {
        long left = 2 * i + 1, right = left + 1;
        long smallest = i;
        float smallest_estimate = last.estimate;
        if (left < heap_size && heap[left].estimate < smallest_estimate) {
            smallest = left;
            smallest_estimate = heap[left].estimate;
        }
        if (right < heap_size && heap[right].estimate < smallest_estimate) smallest = right;
        if (smallest == i) break;
        heap[i] = heap[smallest];
        i = smallest;
    }
    heap[i] = last;
    return top;
}

/* ---------------------------------------------------------------- node records
 * Kept between searches, as allocating them for every search would be slow: a search resets only
 * the nodes it reached. */
static float *path_cost = NULL;     /* cheapest cost found so far; INFINITY: not reached */
static int32_t *came_from = NULL;   /* previous node on that path */
static int8_t *arrived_by = NULL;   /* move that led here; NO_DIRECTION: source or via */
static long node_capacity = 0;

static int32_t *reached = NULL;
static long reached_capacity = 0, reached_count = 0;

static void reserve_nodes(long count)
{
    if (node_capacity < count) {
        free(path_cost);
        free(came_from);
        free(arrived_by);
        path_cost = malloc(count * sizeof(float));
        came_from = malloc(count * sizeof(int32_t));
        arrived_by = malloc(count);
        for (long node = 0; node < count; node++) path_cost[node] = INFINITY;
        node_capacity = count;
    }
}

static void mark_reached(int32_t node)
{
    if (reached_count >= reached_capacity) {
        reached_capacity = reached_capacity ? reached_capacity * 2 : FIRST_CAPACITY;
        reached = realloc(reached, reached_capacity * sizeof(int32_t));
    }
    reached[reached_count++] = node;
}

static void forget_reached(void)
{
    for (long k = 0; k < reached_count; k++) path_cost[reached[k]] = INFINITY;
    reached_count = 0;
}

static inline void record(int32_t node, float cost, int32_t from, int direction)
{
    path_cost[node] = cost;
    came_from[node] = from;
    arrived_by[node] = direction;
}

/* ---------------------------------------------------------------- search */
typedef struct {
    const int32_t *col, *row;
    int count;
} Goals;

/* The length of the shortest path of straight and 45 degree moves to the nearest goal, in cells. */
static inline float distance_to_goal(int row, int col, const Goals *goals)
{
    float nearest = INFINITY;
    for (int k = 0; k < goals->count; k++) {
        float rows = fabsf((float)(row - goals->row[k]));
        float cols = fabsf((float)(col - goals->col[k]));
        float longer = rows > cols ? rows : cols;
        float shorter = rows < cols ? rows : cols;
        float distance = longer + 0.41421356f * shorter;
        if (distance < nearest) nearest = distance;
    }
    return nearest;
}

static void push_sources(const int32_t *sources, int count, long cells, int width,
                         const Goals *goals)
{
    for (int k = 0; k < count; k++) {
        int32_t node = sources[k];
        if (path_cost[node] == 0) continue;   /* listed twice */
        record(node, 0, NO_NODE, NO_DIRECTION);
        mark_reached(node);
        long cell = node % cells;
        heap_push(distance_to_goal(cell / width, cell % width, goals), node);
    }
}

/* Offer a node a path through `from`; it is taken if it is cheaper than the node's own. */
static inline void offer(int32_t node, int row, int col, float cost, int32_t from, int direction,
                         const Goals *goals)
{
    if (cost < path_cost[node]) {
        if (path_cost[node] == INFINITY) mark_reached(node);
        record(node, cost, from, direction);
        heap_push(cost + distance_to_goal(row, col, goals), node);
    }
}

/* Write the path that ends at `node`, last node first. Returns its length, -1 if it won't fit. */
static int write_path(int32_t node, int32_t *out, int out_capacity)
{
    int length = 0;
    while (node != NO_NODE && length >= 0) {
        if (length < out_capacity) {
            out[length++] = node;
            node = came_from[node];
        } else {
            length = -1;
        }
    }
    return length;
}

/* The cheapest path from any source to any target.
 *
 * step_cost[node]     price of a step in the node; 0: wall; < 0: no entry, but unlike a wall it
 *                     does not stop a diagonal move past it (another net's clearance, when
 *                     legalising)
 * via_price[cell]     factor on via_cost; <= 0: no via here
 * is_target[node]     1 for the targets
 * goal_col, goal_row  centres of the targets, for the distance estimate
 * max_expand          nodes to look at before giving up
 * out                 receives the path, target first, source last
 *
 * Returns the length of the path, 0 if there is none, -1 if it won't fit in out. */
int astar(int width, int height, const float *step_cost, const float *via_price,
          const uint8_t *is_target, const int32_t *sources, int source_count,
          const int32_t *goal_col, const int32_t *goal_row, int goal_count, float via_cost,
          float bend_cost, long max_expand, int32_t *out, int out_capacity)
{
    const long cells = (long)width * height;
    const Goals goals = {goal_col, goal_row, goal_count};
    reserve_nodes(2 * cells);
    heap_size = 0;
    push_sources(sources, source_count, cells, width, &goals);

    int32_t found = NO_NODE;
    long expanded = 0;
    while (heap_size > 0) {
        int32_t node = heap_pop();
        if (is_target[node]) {
            found = node;
            break;
        }
        if (++expanded > max_expand) break;

        const int layer = node / cells;
        const long cell = node % cells;
        const int row = cell / width, col = cell % width;
        const float *layer_cost = step_cost + layer * cells;
        const float cost_here = path_cost[node];
        const int direction = arrived_by[node];

        for (int move = 0; move < MOVES; move++) {
            int to_row = row + ROW_STEP[move], to_col = col + COL_STEP[move];
            if (to_row < 0 || to_row >= height || to_col < 0 || to_col >= width) continue;
            long to_cell = (long)to_row * width + to_col;
            float to_cost = layer_cost[to_cell];
            if (to_cost <= 0) continue;
            int cuts_a_wall_corner = move >= STRAIGHT_MOVES
                && (layer_cost[(long)row * width + to_col] == 0
                    || layer_cost[(long)to_row * width + col] == 0);
            if (cuts_a_wall_corner) continue;
            float step = MOVE_LENGTH[move] * 0.5f * (to_cost + layer_cost[cell]);
            if (direction != NO_DIRECTION && direction != move) step += bend_cost;
            offer(layer * cells + to_cell, to_row, to_col, cost_here + step, node, move, &goals);
        }

        int32_t other_side = (1 - layer) * cells + cell;
        if (via_price[cell] > 0 && step_cost[other_side] > 0) {
            float step = via_cost * via_price[cell];
            offer(other_side, row, col, cost_here + step, node, NO_DIRECTION, &goals);
        }
    }

    int length = write_path(found, out, out_capacity);
    forget_reached();
    return length;
}
