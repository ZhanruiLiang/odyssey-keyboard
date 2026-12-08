#!/bin/sh
# capped.sh COMMAND...: run a board job; with ODYSSEY_LOW_MEMORY=1, with at most 4 GB of memory
if [ -n "${ODYSSEY_LOW_MEMORY:-}" ]; then
    exec systemd-run --user --scope --quiet -p MemoryMax=4G -p MemorySwapMax=0 -- "$@"
else
    exec "$@"
fi
