#!/bin/bash
# Post-run zod pipeline on a shared machine: one core, sequential, lowest priority.
set -u
cd "$(dirname "$0")/.."
export TASKFORGE_CPUSET=11 TASKFORGE_MAX_GRADES=1 TASKFORGE_HARBOR_CPUS=1
while pgrep -f "[t]askforge.cli solve" >/dev/null; do sleep 60; done
# (re)run the solve step; finished solves are skipped, so this is cheap after a restart
if ! grep -q relabel runs/zod-r1-solve.log 2>/dev/null; then
  taskset -c 11 nice -n 19 .venv/bin/python -m taskforge.cli solve runs/zod-r1/dataset --profile profiles/zod.toml \
    --models haiku,sonnet,opus --relabel haiku,opus --workers 1 >> runs/zod-r1-solve.log 2>&1
fi
echo "== solve done $(date)"
rm -rf runs/zod-r1/harbor
taskset -c 11 nice -n 19 .venv/bin/python -m taskforge.cli harbor runs/zod-r1/dataset -k 1 -n 1 > runs/zod-r1-harbor.log 2>&1
echo "== harbor done $(date): $(tail -1 runs/zod-r1-harbor.log)"
rm -rf runs/zod-r1/adversary
taskset -c 11 nice -n 19 .venv/bin/python -m taskforge.cli adversary runs/zod-r1/dataset --profile profiles/zod.toml > runs/zod-r1-adversary.log 2>&1
echo "== adversary done $(date): $(grep -cE '^PASS' runs/zod-r1-adversary.log) PASS / $(grep -cE '^FAIL' runs/zod-r1-adversary.log) FAIL"
.venv/bin/python -m taskforge.cli report runs/zod-r1 > /dev/null
.venv/bin/python scripts/assemble_submission.py runs/click-r1 runs/click-r2 runs/zod-r1
echo "== all done $(date)"
