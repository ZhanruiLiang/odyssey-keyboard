#!/bin/sh
# holders.sh GEN_DIR OUT_DIR: the switch holders, the frames in the case that the switches clip into.
#   -> OUT_DIR/holders_L.{step,stl,meta.json,validation.json}
# They are made by a separate program, in the folder GEN_DIR. It isn't part of this repository. tools/assets.py
# copies the result to case/generator/data/.
# PY: a python with numpy (default python3).
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../../.." && pwd)
GEN=$(cd "$1" && pwd)
OUT=$(mkdir -p "$2" && cd "$2" && pwd)
PY=${PY:-python3}
KEYFRAMES=$REPO/case/generator/data/keyframes.json

$PY "$HERE/gen_config.py" "$KEYFRAMES" "$OUT/holders.ts"
cmp -s "$OUT/holders.ts" "$HERE/holders.ts" ||
    echo "holders.sh: holders.ts differs from the committed config" >&2

work=$(mktemp -d)
sed "s|@GEN@|$GEN|" "$HERE/gen.ts" > "$work/gen.ts"
(
    cd "$GEN"
    timeout 600 node --import ./src/model_gen/register_loader.js \
        "$work/gen.ts" "$OUT/holders.ts" "$OUT/holders_L"
)
rm -rf "$work"
$PY "$HERE/validate.py" "$OUT/holders_L.stl" "$KEYFRAMES"
