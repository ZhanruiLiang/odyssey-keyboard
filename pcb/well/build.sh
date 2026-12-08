#!/bin/sh
# build.sh [L] [R]: make the key-well boards.
#   geom.py          works out the board's shape and where the parts go
#   gen_well.py      makes the KiCad board from that
#   ../lib/check.py  checks that the pads are inside the board
#   ../route.sh      draws the copper tracks and runs KiCad's checks. NOROUTE=1 skips it.
# NOGEOM=1 keeps the last shape.
# Needs the KiCad 10 flatpak. PY: a python with numpy, shapely, scipy and trimesh
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
PCB=$(dirname "$HERE")
PY=${PY:-python3}
SIDES=${*:-L R}

if [ -z "${NOGEOM:-}" ]; then
    timeout 600 $PY "$HERE/geom.py" $SIDES
fi
"$PCB/kicad.sh" python3 -I "$HERE/gen_well.py" $SIDES
for side in $SIDES; do
    "$PCB/kicad.sh" python3 -I "$PCB/lib/check.py" "$HERE/well_$side.kicad_pcb"
    [ -n "${NOROUTE:-}" ] || "$PCB/route.sh" well "$side"
done
