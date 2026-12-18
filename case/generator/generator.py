"""Build the Odyssey keyboard cases, palm rests, and covers as a parametric SolidCraft (.sc) design.

    python case/generator/generator.py OUT_DIR [SETTINGS.json]

`python -m odyssey build case` runs this generator (`solidcraft_case.py`), creating `odyssey_case.sc`
with live user parameters matching `[case]` in `odyssey.toml`, along with the printable 3MF/STL meshes
and optional OLED window logo plates.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from solidcraft_case import main  # noqa: E402

if __name__ == '__main__':
    main()
