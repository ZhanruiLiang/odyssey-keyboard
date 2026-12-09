"""keys.py [OUT_DIR]: models of the switches and keycaps for the pictures -> components/ (or OUT_DIR)

  switch.stl        a switch, at height 0 where it meets its plate. tools/render/render.py colours
                    it by height: above 6.0 is the stem, below -5.0 are the pins.
  keycap.stl        a normal (1u) keycap
  keycap_1.25u.stl  the longer keycap of the thumb keys T2, T3 and N
  keycap_1.5u.stl   the same, for thumb_key_size = 1.5

In mm. Not for printing.
"""

import os
import sys

import manifold3d as m3
import trimesh

COMPONENTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# heights of the keycap above the plate
SKIRT_Z = 6.6
TOP_Z = SKIRT_Z + 7.5
CEILING_Z = TOP_Z - 1.6  # the inside of its top
SOCKET_Z = 7.0

CAP_WIDTH = 18.0
KEY_PITCH = 19.0  # distance between two 1u keys
CAP_GAP = 1.0  # between neighbouring caps
TOP_INSET = 1.9  # how much narrower the top is, on each side
WALL = 1.2
DISH_DEPTH = 0.9

SLAB = 0.01  # thickness of the thin slabs that the shapes are made from


def box(x, y, z):
    return m3.Manifold.cube([x, y, z], center=True)


def cylinder(height, bottom_radius, top_radius, segments):
    return m3.Manifold.cylinder(height, bottom_radius, top_radius, segments)


def rounded_slab(width, depth, radius):
    core = m3.CrossSection.square([width - 2 * radius, depth - 2 * radius], center=True)
    outline = core.offset(radius, m3.JoinType.Round, circular_segments=32)
    return m3.Manifold.extrude(outline, SLAB)


def frustum(bottom, top, z0, z1):
    """A shape that narrows from bottom to top. Both are (width, depth, corner radius)."""
    lower = rounded_slab(*bottom).translate([0, 0, z0])
    upper = rounded_slab(*top).translate([0, 0, z1 - SLAB])
    return m3.Manifold.batch_hull([lower, upper])


def make_dish(width, length):
    """A cylinder that cuts a hollow into a top of this width."""
    radius = (width / 2) ** 2 / (2 * DISH_DEPTH) + DISH_DEPTH / 2
    dish = m3.Manifold.cylinder(length, radius, radius, 256, center=True)
    return dish.rotate([90, 0, 0]).translate([0, 0, TOP_Z - DISH_DEPTH + radius])


def make_socket():
    """The post inside a keycap that fits onto the switch."""
    post = cylinder(CEILING_Z - SOCKET_Z + 0.2, 2.75, 2.75, 48).translate([0, 0, SOCKET_Z])
    return post - box(4.1, 1.25, 20) - box(1.25, 4.1, 20)


def make_keycap(units):
    """A hollow keycap, dished on top, for a key this many units long."""
    width, depth = CAP_WIDTH, KEY_PITCH * units - CAP_GAP
    top_width, top_depth = width - 2 * TOP_INSET, depth - 2 * TOP_INSET
    outer = frustum((width, depth, 1.5), (top_width, top_depth, 2.2), SKIRT_Z, TOP_Z)
    inner = frustum(
        (width - 2 * WALL, depth - 2 * WALL, 0.8),
        (top_width - 2 * WALL, top_depth - 2 * WALL, 1.4),
        SKIRT_Z - 0.01,
        CEILING_Z,
    )
    return outer - make_dish(top_width, depth + 10) - inner + make_socket()


def make_switch():
    """The parts of a switch: housings, stem, pins."""
    bottom = box(14.0, 14.0, 5.0).translate([0, 0, -2.5])
    clips = box(15.0, 5.0, 1.5).translate([0, 0, -1.2])
    post = cylinder(3.3, 2.0, 1.8, 32).translate([0, 0, -8.3])
    flange = box(15.6, 15.6, 0.8).translate([0, 0, 0.4])
    top = frustum((15.0, 15.0, 1.0), (11.0, 12.0, 1.5), 0.8, 6.0)
    housings = bottom + clips + post + flange + top

    cross = (box(4.1, 1.17, 4.0) + box(1.17, 4.1, 4.0)).translate([0, 0, 8.0])
    stem = cross + box(6.0, 5.0, 0.4).translate([0, 0, 6.2])

    flat_pin = box(0.8, 0.3, 3.3).translate([-3.81, 2.54, -6.65])
    round_pin = cylinder(3.3, 0.5, 0.5, 16).translate([2.54, 5.08, -8.3])
    return housings, stem, flat_pin + round_pin


def to_trimesh(solid):
    mesh = solid.to_mesh()
    return trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts, process=True)


def main():
    out = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else COMPONENTS
    os.makedirs(out, exist_ok=True)
    m3.set_circular_segments(48)
    shells = [to_trimesh(shell) for shell in make_switch()]
    trimesh.util.concatenate(shells).export(os.path.join(out, 'switch.stl'))
    to_trimesh(make_keycap(1.0)).export(os.path.join(out, 'keycap.stl'))
    for size in (1.25, 1.5):
        to_trimesh(make_keycap(size)).export(os.path.join(out, 'keycap_%gu.stl' % size))
    print('wrote', out)


if __name__ == '__main__':
    main()
