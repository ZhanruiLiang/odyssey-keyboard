#!/bin/sh
# route.sh well|thumbs L|R: draw the copper tracks of a board that build.sh has made, then run KiCad's
# checks. If the router leaves tracks that touch, repair.py reroutes those.
# RESUME=1 goes on from the last tracks. PF_DEADLINE: time for the router, in seconds.
# PY: a python with numpy, shapely, scipy and trimesh
set -eu

PCB=$(cd "$(dirname "$0")" && pwd)
PY=${PY:-python3}
name=$1
side=$2
if [ "$name" = well ]; then
    deadline=3200 route_timeout=5000 repair_timeout=1700
else
    deadline=1500 route_timeout=1800 repair_timeout=1200
fi

dir=$PCB/$name
router=$dir/router
board=$dir/${name}_$side.kicad_pcb
board_json=$dir/scratch/board_$side.json
routes_json=$dir/scratch/routes_$side.json
raw_routes_json=$dir/scratch/routes_${side}_raw.json
route_log=$dir/logs/route_$side.log
repair_log=$dir/logs/repair_$side.log
report=$dir/drc_$side.rpt

mkdir -p "$dir/scratch" "$dir/logs"
library=$router/libastar.so
if [ ! -f "$library" ] || [ "$router/astar.c" -nt "$library" ]; then
    gcc -O2 -shared -fPIC -o "$library" "$router/astar.c"
fi
"$PCB/kicad.sh" python3 -I "$router/kicad_io.py" export "$board" "$board_json"

rm -f "$routes_json" # never import the routes of an earlier board
# the router and its repair need no KiCad, so no lock
export PF_RES=${PF_RES:-0.05} PF_MARGIN=${PF_MARGIN:-0.02} PF_DEADLINE=${PF_DEADLINE:-$deadline}
if timeout $route_timeout "$PCB/capped.sh" $PY -u "$router/route_pf.py" "$board_json" "$routes_json" \
    --iters "${ITERS:-200}" ${RESUME:+--resume} > "$route_log" 2>&1; then
    echo "$side: routed"
else
    echo "$side: router incomplete"
fi
tail -1 "$route_log"
if [ ! -f "$routes_json" ]; then
    echo "$side: the router failed, log $route_log" >&2
    exit 1
fi
if tail -1 "$route_log" | grep -q INCOMPLETE; then
    cp "$routes_json" "$raw_routes_json"
    timeout $repair_timeout "$PCB/capped.sh" $PY -u "$router/repair.py" \
        "$board_json" "$raw_routes_json" "$routes_json" > "$repair_log" 2>&1 || true
    tail -1 "$repair_log"
fi

"$PCB/kicad.sh" python3 -I "$router/kicad_io.py" import "$board" "$routes_json"
"$PCB/kicad.sh" kicad-cli pcb drc --severity-all -o "$report" "$board"
grep -E '^\*\* Found' "$report" | sed "s/^/$side: /"
