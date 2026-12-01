# TaskForge — a coding task factory

TaskForge turns a real repository into **validated, Harbor-native feature-development
tasks**, and proves every task it ships by execution.

Point it at a repository profile and it:

1. proposes realistic features across 8 behaviour axes;
2. rejects ideas that already exist upstream;
3. has a sandboxed coding agent implement each feature and write hidden tests;
4. derives `fail_to_pass` / `pass_to_pass` from repeated runs in Docker;
5. mutation-tests the hidden tests and hardens them;
6. gets the requirement document written by one model and traced test-by-test by another;
7. calibrates difficulty with blind solvers that see only the instruction;
8. packages for Harbor 0.25 and verifies `nop` = 0.0 and `oracle` = 1.0 with `harbor run`.

The grader itself is red-teamed: eight cheating strategies must score 0.0.

```
profile ─► prepare ─► ideate ─► ┌──────────────── per candidate, in parallel ────────────────┐ ─► dataset ─► harbor nop/oracle
 (repo +   clone,     N ideas,  │ implement ─► validate/repair ─► mutate/harden ─► spec      │    Harbor      adversary (8 cheats)
  commit)  analyze,   8 axes,   │ write+review ─► package+lint+matrix ─► calibrate:          │    packages    blind-solve report
           baseline   novelty,  │   weak+strong blind solvers ─► spec repair / escalation    │                variation report
                      diversity └────────────────────────────────────────────────────────────┘
```

| Repository | Language / runner | Base commit |
|---|---|---|
| [pallets/click](https://github.com/pallets/click) | Python / pytest | `8.5.1` = `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` |
| [colinhacks/zod](https://github.com/colinhacks/zod) | TypeScript / vitest | `v4.5.4` = `e8e206fa33ac5fe7ce20a2beb12d57b1cb3df653` |

## Results on the shipped dataset

| Check | Result | Evidence |
|---|---|---|
| Tasks | **22** (17 click + 5 zod), 8 behaviour axes | `dataset/INDEX.json` |
| Harbor `nop` / `oracle` | **0.0 / 1.0 on all 22** | `evidence/final-harbor/summary.json` |
| `harbor lint` | 0 findings | `make lint` |
| Mutation testing (added lines) | **454 / 492 mutants killed (92%)** | `evidence/<run>/tasks/*/mutation.json` |
| Cheating strategies | **176 / 176 attacks score 0.0**; 22 / 22 reference solutions score 1.0 | `evidence/<run>/adversary/` |
| Blind solvers (instruction only) | Opus solves every task; tasks labelled easy / medium by calibration | `evidence/<run>/solve_eval/` |

Details, including every failure and the factory fix it led to: [docs/VALIDATION.md](docs/VALIDATION.md).

## Quick start

Requirements:
- Docker (running), git and [uv](https://docs.astral.sh/uv/);
- for generation only: Node 20+ (zod) and the `claude` CLI (Claude Code), logged in or with `ANTHROPIC_API_KEY` set.

```bash
make setup                 # .venv with TaskForge + Harbor 0.25.0

# Check the shipped tasks (no LLM needed)
make lint                  # harbor lint on every task
make validate              # harbor run -a nop / -a oracle on every task → expects 0.0 / 1.0
make validate-one TASK=dataset/click-command-aliases    # the two official commands on one task
make adversary             # 8 cheating strategies per task must score 0.0

# Generate fresh tasks end to end
.venv/bin/taskforge run --profile profiles/click.toml --tasks 5 --harbor
.venv/bin/taskforge run --profile profiles/zod.toml   --tasks 5 --workers 2 --harbor
.venv/bin/taskforge run --profile profiles/click.toml --tasks 5 --exclude-from dataset   # grow the pool without repeats
```

Other commands:
- `taskforge solve <dataset> --models haiku,sonnet,opus`: blind-solve evaluation.
- `taskforge report runs/<id>`: run report.
- `taskforge refresh <dataset>`: upgrade packages to the current harness.

## What a task package looks like (Harbor 0.25.x)

```
<task>/
  instruction.md            requirement document (the only file the evaluated agent sees)
  task.toml                 repo, base_commit, license, axis, F2P/P2P counts, mutation score,
                            calibrated difficulty, probe rewards, provenance
  environment/Dockerfile    repo at base commit (shallow fetch: no newer history), pinned deps, non-root agent
  solution/solve.sh         oracle: git apply solution.patch
  solution/solution.patch   reference implementation
  tests/Dockerfile          separate verifier image (pristine repo + tests)
  tests/test.sh             verifier entry point → /logs/verifier/reward.txt
  tests/grade.py            applies agent diff (minus protected paths), installs hidden tests, scores
  tests/fail_to_pass.json   SWE-bench-style feature tests
  tests/pass_to_pass.json   SWE-bench-style regression tests (the existing suite)
  tests/hidden/             hidden test files
```

**Reward:**
- 0.0 if any `pass_to_pass` test fails, or if tampering is detected;
- otherwise passed(`fail_to_pass`) / total(`fail_to_pass`).

## Repository layout

| Path | Contents |
|---|---|
| `taskforge/` | the factory (pipeline, validation, mutation, calibration, packaging, grader templates, prompts) |
| `profiles/` | one file per repository; the only place repository facts live |
| `dataset/` | shipped task packages (`INDEX.json` maps each task to the run that produced it) |
| `evidence/` | per run: report, ideation, per-task validation / mutation / spec / calibration records, Harbor matrix logs, adversary and blind-solve results, every LLM prompt and response |
| `docs/` | [TECHNICAL.md](docs/TECHNICAL.md) (design, assumptions, models, variation strategy), [VALIDATION.md](docs/VALIDATION.md) (evidence), [DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) |
| `tests/` | unit tests for the grader, mutation operators and metrics (`.venv/bin/python -m pytest tests`) |
