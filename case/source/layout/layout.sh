#!/bin/sh
# layout.sh OUT_DIR: the key layout, 37 key frames of the left half -> OUT_DIR/keyframes.json
# (= case/generator/data/keyframes.json)
#   base_keyframes.json  measured base layout: 4x6 well + 5th row + inner column c6 + thumbs (see the
#                        README)
#   shape.py   column shape: pinky slide, top-row curl, roll of c4 / c5 / c6 into the well, c6 lifted
#              to c5's plane and clear of c5
#   row5.py    c2r4 / c3r4 one arc step below their column's r3 key; stops if well keys are too close
#   thumbs.py  thumb cluster: T3 / T2 / N side by side, U2 / U3 behind T2 / N
# PY: python with numpy, scipy, manifold3d (default python3).
# odyssey.toml [layout] sets the environment variables for shape.py and thumbs.py.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$(mkdir -p "$1" && cd "$1" && pwd)
PY=${PY:-python3}
export PYTHONDONTWRITEBYTECODE=1

step() {
    script=$1
    shift
    timeout 600 $PY -B "$HERE/$script" "$@"
}

step shape.py "$OUT/shaped.json"
step row5.py "$OUT/shaped.json" "$OUT/with_row5.json"
step thumbs.py "$OUT/with_row5.json" "$OUT/keyframes.json"
echo "wrote $OUT/keyframes.json"
