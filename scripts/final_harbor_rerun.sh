#!/bin/bash
# Re-run tasks whose final Harbor trial had no reward (e.g. verifier timeout while the machine was overloaded).
set -u
cd "$(dirname "$0")/.."
while ps -eo cmd | grep -q "^/bin/bash scripts/[f]inal_harbor.sh"; do sleep 30; done
export TASKFORGE_HARBOR_CPUS=1
for t in "$@"; do
  rm -rf "runs/final-harbor-rerun/$t"
  nice -n 19 .venv/bin/python -m taskforge.cli harbor "dataset/$t" -k 1 -n 1 --out "runs/final-harbor-rerun/$t" > "runs/final-harbor-rerun-$t.log" 2>&1
  echo "== rerun $t: $(tail -1 runs/final-harbor-rerun-$t.log)"
done
echo "== reruns done $(date)"
