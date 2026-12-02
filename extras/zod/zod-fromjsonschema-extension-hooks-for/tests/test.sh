#!/bin/bash
# Verifier entry point. grade.py applies the agent's change (minus any edits to the
# repository's tests), installs the hidden tests, runs feature + regression tests,
# and writes the reward to /logs/verifier/reward.txt.
mkdir -p /logs/verifier
python3 /tests/grade.py 2>&1 | tee /logs/verifier/grade.log
if [ ! -s /logs/verifier/reward.txt ]; then echo 0 > /logs/verifier/reward.txt; fi
