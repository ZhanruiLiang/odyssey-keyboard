"""
Write a simple box VRML model for a part without a stock KiCad 3D model:
the nice!nano on its sockets.

It is an approximation (outline and height only) for renders and clearance
checks, not mechanical CAD. From the controller base design (CC BY 4.0, see
README, Credits and licences), output paths changed, other models left out.

Usage:  python3 pcb/lib/box_models.py [OUT_ROOT]   (plain python, no KiCad needed)
  -> pcb/controller/lib/nice_nano_v2.wrl
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(HERE))

BLACK = (0.08, 0.08, 0.08)
NAVY = (0.08, 0.1, 0.25)
METAL = (0.75, 0.75, 0.78)


def box(x0, x1, y0, y1, z0, z1, color):
    """Box in footprint coordinates (mm, y down, z up from the board)."""
    # VRML for KiCad: 1 unit = 0.1 inch, y points up
    u = 2.54
    xs, ys, zs = (x0 / u, x1 / u), (-y0 / u, -y1 / u), (z0 / u, z1 / u)
    pts = [(x, y, z) for z in zs for y in ys for x in xs]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return (
        "Shape {\n"
        f"  appearance Appearance {{ material Material {{ diffuseColor {color[0]} {color[1]} {color[2]} }} }}\n"
        "  geometry IndexedFaceSet {\n"
        "    solid FALSE\n"
        "    coord Coordinate { point [ "
        + ", ".join(f"{x:.4f} {y:.4f} {z:.4f}" for x, y, z in pts)
        + " ] }\n"
        "    coordIndex [ "
        + ", ".join(" ".join(map(str, f)) + " -1" for f in faces)
        + " ]\n  }\n}\n"
    )


def write(folder, name, shapes):
    out = os.path.join(ROOT, folder)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, name + ".wrl"), "w") as f:
        f.write("#VRML V2.0 utf8\n")
        f.writelines(shapes)
    print("wrote", os.path.join(out, name + ".wrl"))


def main():
    # nice!nano v2 on two 8.5 mm 1x12 sockets, USB-C at -y
    nano = [
        box(-8.89, -6.35, -15.24, 15.24, 0, 8.5, BLACK),
        box(6.35, 8.89, -15.24, 15.24, 0, 8.5, BLACK),
        box(-8.89, 8.89, -16.5, 16.5, 8.5, 9.7, NAVY),
        box(-4.47, 4.47, -17.0, -9.7, 9.7, 12.9, METAL),
        box(-3.5, 3.5, -2.0, 5.0, 9.7, 10.6, BLACK),
    ]
    write("pcb/controller/lib", "nice_nano_v2", nano)


if __name__ == "__main__":
    main()
