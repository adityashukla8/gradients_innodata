#!/bin/bash
# After the zod re-check finishes, re-run tasks whose trial was corrupted by a frozen container.
cd "$(dirname "$0")/.."
while pgrep -f "final_harbor_rerun[.]sh zod-" >/dev/null; do sleep 30; done
mv runs/final-harbor-rerun-zod-prettifyerror-options-grouping-union.log runs/final-harbor-rerun-zod-prettifyerror-options-grouping-union.frozen.log 2>/dev/null
mv runs/final-harbor-rerun/zod-prettifyerror-options-grouping-union runs/final-harbor-rerun/zod-prettifyerror-options-grouping-union.frozen 2>/dev/null
exec scripts/final_harbor_rerun.sh "$@"
