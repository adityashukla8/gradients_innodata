#!/bin/bash
# Wait for any running Harbor re-run, then re-check every zod task (sequential, one trial at a time).
cd "$(dirname "$0")/.."
while ps -eo cmd | grep -q "^/bin/bash scripts/[f]inal_harbor_rerun.sh click"; do sleep 30; done
exec scripts/final_harbor_rerun.sh $(ls dataset | grep '^zod-')
