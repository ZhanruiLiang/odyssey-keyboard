"""Stage 10: dimensions of the bottom cover and of the posts it screws to.

The case is open at the bottom. The cover is a flat plate that closes it, level with the desk. It
rests on a ledge around the inside of the case.

The cover's screws go into "ears": round posts in the corners, merged into the outer wall. Each has
a hole for a heat-set insert, a brass thread that is pressed in with a soldering iron. An ear's top
slopes up into the wall at 45 degrees, so it prints without support.

Provides: the dimensions below.
"""

# ---- cover
COVER_T = setting('COV_T', 3.0)  # thickness
COVER_CLEARANCE = setting('COV_CLR', 0.2)  # clearance around it
COVER_INSET = setting('BWALL', 3.0)  # distance from the outline to the edge of the cover's recess
LEDGE_WIDTH = setting('BLEDGE', 2.5)  # width of the ledge it rests on
LEDGE_HEIGHT = setting('LEDGE_H', 2.0)  # height of the ledge
SCREW_HOLE_D = setting('CS_HOLE', 3.4)  # hole for an M3 screw
COUNTERSINK_D = setting('CS_D', 6.9)  # 90 degree countersink for an ISO 10642 screw head, which is at most 6.72 wide

# ---- shell
TOP_T = setting('SKIN', 3.0)  # thickness of the top
OUTER_WALL_T = setting('WALLT', 3.0)  # thickness of the outer wall
HOLDER_WALL = setting('HKW', 1.5)  # material kept around a key's plate
COLLAR_WIDTH = setting('COLLAR_W', 2.5)  # a collar around each keycap: its width, and its depth under the plate
COLLAR_DEPTH = setting('COLLAR_D', 3.0)
# the bottom opening is this far from the outline: inside both the ledge and the wall above it
BOTTOM_INSET = max(COVER_INSET + LEDGE_WIDTH, OUTER_WALL_T)

# ---- heat-set inserts: M3 x 5.7 x 4.6, a standard size
INSERT_D = setting('INS_OD', 4.6)
INSERT_LENGTH = setting('INS_L', 5.7)
# a little looser than usual, so that the resin doesn't crack
INSERT_HOLE = setting('INSERT_HOLE', INSERT_D - 0.15)
INSERT_HOLE_DEPTH = setting('INS_DEEP', INSERT_LENGTH + 1.0)
INSERT_CHAMFER = setting('INS_CH', 0.5)  # 45 degree chamfer at the hole's entry
ABOVE_INSERT_HOLE = 1.0  # material left over a hole, at least

# ---- ears
POST_D = setting('POST_D', 8.0)
EAR_D = setting('EAR_D', 11.0)  # leaves about 3 mm of material around the insert
EAR_ABOVE_HOLE = setting('EAR_TOP', 0.5)  # the ear is this much taller than the insert hole
EAR_FILLET = setting('EAR_FIL', 3.0)  # fillet where the ear meets the wall
EAR_CHAMFER = setting('EAR_CH', 0.5)  # chamfer on the rim's edge
EAR_HEIGHT = INSERT_HOLE_DEPTH + EAR_ABOVE_HOLE
COUNTERSINK_RIM = setting('CS_RIM', 1.0)  # material between a screw's countersink and the cover's edge
# Distance from the outline to the middle of an ear.
EAR_INSET = setting('PIN', COVER_INSET + COVER_CLEARANCE + COUNTERSINK_D / 2 + COUNTERSINK_RIM)

interior_start_time = time.time()
