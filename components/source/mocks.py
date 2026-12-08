"""mocks.py [OUT_DIR]: models of the bought parts in the back wall -> components/ (or OUT_DIR)

  slide_switch_L.stl             the power switch, G-Switch SS-12F13-G070
  usbc_extender_{plate,body,screws,nuts}.stl
                                 the USB-C extender, CoolGear CG-U3CMCF-PM

ports_L.json, made by the case generator, says where they are in the wall. Their axes: u along the
wall, v up, w into the case.

The extender's dimensions are from the maker's drawing JWV1, which is not public. An older one is:
https://www.coolgear.com/wp-content/uploads/2017/06/CG-U3CMCF-PM-Drawing-Rev-A2.pdf
"""

import json
import os
import sys

import manifold3d as m3
import numpy as np
import trimesh

HERE = os.path.dirname(os.path.abspath(__file__))
COMPONENTS = os.path.dirname(HERE)

# mm
SWITCH_FACE = -1.0  # w of the front of the switch, which sits 1 mm deep in the wall
SWITCH_TRAVEL = -1.6  # u of the lever, at one end of its travel
USB_SCREW_U = 12.5  # from the middle of the port to each screw


class WallFrame:
    """Makes solids placed on the back wall."""

    def __init__(self, matrix):
        self.matrix = np.array(matrix)

    def box(self, u, v, w):
        """A box. u, v, w: (from, to)."""
        cube = m3.Manifold.cube([u[1] - u[0], w[1] - w[0], v[1] - v[0]])
        return cube.translate([u[0], w[0], v[0]]).transform(self.matrix[:3, :4])

    def centred_box(self, width, height, w):
        return self.box((-width / 2, width / 2), (-height / 2, height / 2), w)

    def cylinder(self, u, radius, w):
        """A cylinder along w, at v = 0."""
        cylinder = m3.Manifold.cylinder(w[1] - w[0], radius, radius, 32).translate([u, 0, w[0]])
        z_to_w = np.array([[1, 0, 0, 0], [0, 0, 1, 0], [0, 1, 0, 0], [0, 0, 0, 1]], float)
        return cylinder.transform((self.matrix @ z_to_w)[:3, :4])


def make_slide_switch(wall):
    face = SWITCH_FACE
    frame = wall.centred_box(23.2, 7.5, (face, face + 0.5))
    body = wall.centred_box(15.5, 6.2, (face + 0.5, face + 7.5))
    u = SWITCH_TRAVEL
    actuator = wall.box((u - 2.7, u + 2.7), (-1.9, 1.9), (face - 7.0, face))
    left, middle, right = [
        wall.box((u - 0.5, u + 0.5), (-0.2, 0.2), (face + 7.5, 12.0)) for u in (-4.0, 0.0, 4.0)
    ]
    return frame + body + actuator + (left + middle + right)


def make_usb_extender(wall):
    def at_screws(radius, w):
        return wall.cylinder(-USB_SCREW_U, radius, w) + wall.cylinder(USB_SCREW_U, radius, w)

    return {
        'plate': wall.centred_box(32, 7, (0.0, 2.0)),
        'nuts': at_screws(3.67, (2.0, 4.4)),
        'screws': at_screws(1.42, (-6.0, 12.0)),
        'body': wall.centred_box(22, 6.4, (2.0, 10.0))
        + wall.centred_box(12, 6.0, (10.0, 22.0))
        + wall.centred_box(8, 5.2, (22.0, 28.0)),
    }


def to_trimesh(solid):
    mesh = solid.to_mesh()
    return trimesh.Trimesh(mesh.vert_properties[:, :3], mesh.tri_verts, process=False)


def main():
    out = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else COMPONENTS
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(HERE, 'ports_L.json')) as f:
        frames = json.load(f)
    switch = make_slide_switch(WallFrame(frames['switch']))
    to_trimesh(switch).export(os.path.join(out, 'slide_switch_L.stl'))
    for name, solid in make_usb_extender(WallFrame(frames['usb'])).items():
        to_trimesh(solid).export(os.path.join(out, 'usbc_extender_%s.stl' % name))
    print('wrote', out)


if __name__ == '__main__':
    main()
