#!/bin/sh
# build.sh [L] [R]: make the thumb boards. The steps are those of pcb/well/build.sh.
# NOROUTE=1 skips route.sh. NOGEOM=1 keeps the last shape.
# PY: a python with numpy, shapely, scipy and trimesh
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
PCB=$(dirname "$HERE")
PY=${PY:-python3}
SIDES=${*:-L R}

if [ -z "${NOGEOM:-}" ]; then
    timeout 600 $PY "$HERE/geom.py" $SIDES
fi
"$PCB/kicad.sh" python3 -I "$HERE/gen_thumbs.py" $SIDES
for side in $SIDES; do
    "$PCB/kicad.sh" python3 -I "$PCB/lib/check.py" "$HERE/thumbs_$side.kicad_pcb"
    [ -n "${NOROUTE:-}" ] || "$PCB/route.sh" thumbs "$side"
done
