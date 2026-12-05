# Repeatability on a second machine, inside the runner image

Everything in this folder was produced on a different machine from the original runs
(Windows 10 + Docker Desktop, the factory running in WSL 2 Ubuntu), from a fresh clone, with
only Docker on the host: every command ran inside the TaskForge runner image (`Dockerfile`).
Local paths are shown as `<workspace>`.

## 1. Validation of the shipped dataset (no LLM)

```bash
docker build -t taskforge .
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD":"$PWD" -w "$PWD" \
    taskforge make validate N=2
```

Result: **17 / 17 tasks pass** (nop 0.0, oracle 1.0), about 13 minutes.
Files: `docker-validate.log`, `matrix.json`.

## 2. Generation end to end (`make smoke`)

```bash
docker run --rm -e CLAUDE_CODE_OAUTH_TOKEN -e TASKFORGE_MAX_GRADES=2 \
    -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD":"$PWD" -w "$PWD" taskforge make smoke
```

2 new tasks, no calibration, ideas already in `dataset/` excluded. The generator model was
Claude Sonnet 5.5 (the original runs used Opus 5.5).

| task | axis | F2P | P2P | mutants killed | spec review | Harbor nop / oracle |
|---|---|---|---|---|---|---|
| click-categorised-command-listings-in | presentation | 23 | 2439 | 23 / 24 | pass (round 0) | 0.0 / 1.0 |
| click-ipaddress-parameter-type-with | value-types | 39 | 2434 | 22 / 24 | pass (round 0) | 0.0 / 1.0 |

- Both candidates attempted were accepted; neither needed a repair or hardening round.
- 7 LLM calls, $1.20 at API list price, about 15 minutes of factory time (ideation 1 min,
  then about 5 minutes per task, then the Harbor matrix).
- The run was resumed after the fix below, reusing the ideation call of the first attempt
  (`llm/*-ideate.json`, $0.20). The raw `factory_summary.json` from that run counts only the
  resumed process (6 calls / $1.00); this showed that in-memory counters undercount resumed runs,
  so totals are now computed from the per-call logs (`taskforge report` gives 7 calls / $1.20).

Files: `smoke/REPORT.md`, `smoke/factory_summary.json`, `smoke/dataset/` (the two Harbor packages),
`smoke/tasks/*/` (validation, mutation and spec-review records), `smoke/llm/` (every prompt and
response), `smoke/harbor/matrix.json`, `smoke/smoke.log`.

These two tasks are repeatability evidence and are **not** added to the judged `dataset/`.

## The bug this run found

The first `make smoke` attempt inside the image stopped after ideation: the baseline test run
returned no outcomes. The grader's scratch directory was created in the runner container's
`/tmp`, but the grading container's bind mounts are resolved by the host Docker daemon, which
cannot see that directory. Scratch directories now live under `<workspace>/.cache/tmp`
(override: `TASKFORGE_TMPDIR`), and an empty baseline now stops the run before any LLM call is
spent on validation. See `docs/VALIDATION.md` §7.
