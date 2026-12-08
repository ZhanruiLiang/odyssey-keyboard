#!/bin/sh
# render.sh BOARD...: pictures and a 3D model of boards with their parts
#   -> $OUT/renders/<board>_{top,bottom}.png and $OUT/<board>.glb
# BOARD: well_L, well_R, thumbs_L, thumbs_R, controller_L or controller_R. OUT is bin/pcb by default.
# It works on copies of the boards in this folder, which addmodels.py gives the parts' 3D models.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
PCB=$(dirname "$HERE")
REPO=$(dirname "$PCB")
KICAD=$PCB/kicad.sh
OUT=${OUT:-$REPO/bin/pcb}

mkdir -p "$OUT/renders"
OUT=$(cd "$OUT" && pwd)
export KICAD_DIR="$OUT"
for name in "$@"; do
    case $name in
        controller_L) source=$PCB/controller/left/$name.kicad_pcb ;;
        controller_R) source=$PCB/controller/right/$name.kicad_pcb ;;
        *) source=$PCB/${name%_*}/$name.kicad_pcb ;;
    esac
    board=$HERE/$name.kicad_pcb
    python3 "$HERE/addmodels.py" "$source" "$board"
    for side in top bottom; do
        "$KICAD" kicad-cli pcb render --side $side --quality high --width 1800 --height 1400 \
            -o "$OUT/renders/${name}_$side.png" "$board"
    done
    "$KICAD" kicad-cli pcb export glb -f --subst-models --include-tracks --include-pads \
        --include-soldermask --include-silkscreen -o "$OUT/$name.glb" "$board"
done
