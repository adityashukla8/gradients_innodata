#!/bin/bash
# Remaining post-run steps for zod (adversary, report, assemble).
set -u
cd "$(dirname "$0")/.."
export TASKFORGE_CPUSET=9-11 TASKFORGE_MAX_GRADES=1 TASKFORGE_HARBOR_CPUS=1
rm -rf runs/zod-r1/adversary
taskset -c 9-11 nice -n 19 .venv/bin/python -m taskforge.cli adversary runs/zod-r1/dataset --profile profiles/zod.toml > runs/zod-r1-adversary.log 2>&1
echo "== adversary done $(date): $(grep -cE '^PASS' runs/zod-r1-adversary.log) PASS / $(grep -cE '^FAIL' runs/zod-r1-adversary.log) FAIL"
.venv/bin/python -m taskforge.cli report runs/zod-r1 > /dev/null
.venv/bin/python scripts/assemble_submission.py runs/click-r1 runs/click-r2 runs/zod-r1
echo "== all done $(date)"
