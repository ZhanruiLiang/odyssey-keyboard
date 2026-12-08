#!/bin/sh
# render.sh BOARD.kicad_pcb OUT.png [front|back]: a flat picture of a board's copper, print and outline.
# The default is the back.
set -eu

board=$(readlink -f "$1")
out=$(readlink -f "$2")
face=${3:-back}
KICAD=$(dirname "$0")/../kicad.sh

if [ "$face" = back ]; then
    layers=Edge.Cuts,B.Cu,B.SilkS
    mirror=--mirror
else
    layers=Edge.Cuts,F.Cu,F.SilkS
    mirror=
fi

export KICAD_DIR="$(dirname "$out")"
"$KICAD" kicad-cli pcb export svg --layers "$layers" $mirror --mode-single --fit-page-to-board \
    --exclude-drawing-sheet -o "$out.svg" "$board" > /dev/null
timeout 60 convert -density 400 -background white -flatten "$out.svg" "$out"
rm -f "$out.svg"
