#!/bin/sh
# kicad.sh PROGRAM ARGS...: run python3 or kicad-cli of the KiCad 10 flatpak (no display needed), one
# job at a time ($PCB_LOCK), with a timeout. Exits with the program's exit code.
# KICAD_DIR: a folder outside pcb/ that it may use too.
set -eu

PCB=$(cd "$(dirname "$0")" && pwd)
LOCK=${PCB_LOCK:-/tmp/odyssey-pcb.lock}
program=$1
shift
log=$(mktemp)
trap 'rm -f "$log"' EXIT
status=0
flock -w 3600 "$LOCK" timeout 900 "$PCB/capped.sh" \
    flatpak run --filesystem="$PCB" ${KICAD_DIR:+--filesystem="$KICAD_DIR"} \
    --command="$program" org.kicad.KiCad "$@" > "$log" 2>&1 || status=$?
grep -v -e 'swig/python' -e "Font '" -e Debug "$log" || true
[ "$status" = 0 ] || echo "kicad.sh: $program $* failed (exit $status)" >&2
exit "$status"
