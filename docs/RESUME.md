# Resuming work after a restart

Nothing durable lives outside this repository and `runs/` (gitignored, on disk).
The submission deck is published at https://claude.ai/artifact/6yMFU2hqfJQRE7GNsSUJpN
and its source is mirrored in `docs/deck/project/`.

## Zod generation run (`runs/zod-r1`)
Resumable: accepted candidates are skipped, ideation is reused, an interrupted
candidate restarts from its implementation step.

```bash
cd hackathons/innodata-task-factory
setsid nohup .venv/bin/python -m taskforge.cli run --profile profiles/zod.toml --tasks 5 \
  --candidates 14 --workers 1 --run-id zod-r1 --harbor > runs/zod-r1e.log 2>&1 < /dev/null &
```

## After the zod run
1. `taskforge refresh runs/zod-r1/dataset --profile profiles/zod.toml` (protection fix)
2. `taskforge solve runs/zod-r1/dataset --profile profiles/zod.toml --models haiku,sonnet,opus --relabel haiku,opus`
3. `taskforge harbor runs/zod-r1/dataset` and `taskforge adversary runs/zod-r1/dataset --profile profiles/zod.toml`
4. `python scripts/assemble_submission.py runs/click-r1 runs/click-r2 runs/zod-r1`, then `make validate`
5. Final numbers into README / docs / deck.

## After a WSL / laptop restart (current state)
```bash
cd hackathons/innodata-task-factory
setsid nohup python3 scripts/cpu_governor.py > runs/cpu_governor.log 2>&1 < /dev/null &
setsid nohup scripts/finish_zod.sh > runs/finish_zod.log 2>&1 < /dev/null &
```
`finish_zod.sh` re-runs the blind solves (finished ones are skipped), then Harbor, the adversary suite and assembly.
