#!/bin/bash
# Final official check on the shipped dataset: harbor nop/oracle for all tasks (one trial at a time).
set -u
cd "$(dirname "$0")/.."
export TASKFORGE_HARBOR_CPUS=1
rm -rf runs/final-harbor
nice -n 19 .venv/bin/python -m taskforge.cli harbor dataset -k 1 -n 1 --out runs/final-harbor > runs/final-harbor.log 2>&1
echo "== final harbor done $(date): $(tail -1 runs/final-harbor.log)"
