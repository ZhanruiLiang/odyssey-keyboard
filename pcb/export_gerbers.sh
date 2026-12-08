#!/bin/sh
# export_gerbers.sh [BOARD...]: the files to order the boards with -> $OUT/<board>_gerbers.zip
# BOARD: well_L, well_R, thumbs_L, thumbs_R, controller_L or controller_R. Default: all six.
# OUT is bin/pcb by default. The zips in bin/pcb/ordered/ are those of the boards that were really ordered;
# the options below are the ones they were made with.
# Stops at a board with errors or missing tracks.
set -eu

PCB=$(cd "$(dirname "$0")" && pwd)
REPO=$(dirname "$PCB")
OUT=${OUT:-$REPO/bin/pcb}
WORK=${WORK:-$REPO/tmp/gerbers}
mkdir -p "$OUT" "$WORK"
OUT=$(cd "$OUT" && pwd)
WORK=$(cd "$WORK" && pwd)
export KICAD_DIR="$WORK"
LAYERS=F.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts

for name in ${*:-well_L well_R thumbs_L thumbs_R controller_L controller_R}; do
    case $name in
        well_[LR]) board=$PCB/well/$name.kicad_pcb ;;
        thumbs_[LR]) board=$PCB/thumbs/$name.kicad_pcb ;;
        controller_L) board=$PCB/controller/left/$name.kicad_pcb ;;
        controller_R) board=$PCB/controller/right/$name.kicad_pcb ;;
        *)
            echo "export_gerbers.sh: unknown board $name" >&2
            exit 2
            ;;
    esac
    files=$WORK/$name
    zip=$OUT/${name}_gerbers.zip
    rm -rf "$files"
    mkdir -p "$files"
    if ! "$PCB/kicad.sh" kicad-cli pcb drc --severity-error --exit-code-violations \
        -o "$files.rpt" "$board"; then
        echo "export_gerbers.sh: $name has errors or missing tracks (KiCad's report: $files.rpt)" >&2
        exit 1
    fi
    "$PCB/kicad.sh" kicad-cli pcb export gerbers --output "$files/" --layers "$LAYERS" \
        --no-x2 --no-netlist --subtract-soldermask --precision 6 "$board"
    "$PCB/kicad.sh" kicad-cli pcb export drill --output "$files/" --format excellon --drill-origin absolute \
        --excellon-units mm --excellon-zeros-format decimal --excellon-oval-format alternate \
        --excellon-separate-th --generate-map --map-format gerberx2 --gerber-precision 5 "$board"
    rm -f "$zip"
    (cd "$files" && zip -q -X "$zip" ./*)
    echo "$name: $(ls "$files" | wc -l) files -> $zip"
done
