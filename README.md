# TaskForge — a coding task factory

[![CI](https://github.com/adityashukla8/gradients_innodata/actions/workflows/ci.yml/badge.svg)](https://github.com/adityashukla8/gradients_innodata/actions/workflows/ci.yml)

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

**Chosen repository:** [pallets/click](https://github.com/pallets/click) (Python / pytest), release `8.5.1` =
`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`. Every task in `dataset/` starts from this commit.

The factory itself is repository-agnostic. As a portability demo only, we also ran it unchanged on
[colinhacks/zod](https://github.com/colinhacks/zod) `v4.5.4` (TypeScript / vitest); those 5 tasks live in
`extras/zod/` and are **not** part of the judged dataset or the numbers below.

## Results on the shipped dataset

| Check | Result | Evidence |
|---|---|---|
| Tasks | **17** on pallets/click 8.5.1, 8 behaviour axes | `dataset/INDEX.json` |
| Harbor `nop` / `oracle` | **0.0 / 1.0 on all 17** | `evidence/final-harbor/summary.json` |
| `harbor lint` | 0 findings | `make lint` |
| Mutation testing (added lines) | **354 / 383 mutants killed (92%)** | `evidence/<run>/tasks/*/mutation.json` |
| Cheating strategies | **136 / 136 attacks score 0.0**; 17 / 17 reference solutions score 1.0 | `evidence/<run>/adversary/` |
| Blind solvers (instruction only) | Opus solves every task from the spec alone; labels from measured probes: **14 easy, 3 medium** | `evidence/<run>/solve_eval/` |
| Variation across all 17 tasks | 8 / 8 axes, 6 modules; mean pairwise closeness **0.145** (0 = disjoint, 1 = identical); closest pair 0.472 | `evidence/VARIATION.md` |
| Second machine, runner image only | fresh clone: **17 / 17 pass**; `make smoke` generated **2 / 2 new tasks**, both nop 0.0 / oracle 1.0 | `evidence/repeat-docker/` |
| Cost and time per accepted task | **$1.12, ~5 min** without calibration (click-r1); **$4.60, ~20 min** with calibration + escalation (click-r2) | `evidence/<run>/factory_summary.json` |

Details, including every failure and the factory fix it led to: [docs/VALIDATION.md](docs/VALIDATION.md).

## Quick start

Requirements:
- Docker (running), git and [uv](https://docs.astral.sh/uv/);
- for generation only: the `claude` CLI (Claude Code), logged in or with `ANTHROPIC_API_KEY` set.

```bash
make setup                 # .venv with TaskForge + Harbor 0.25.0
make test                  # unit tests (no Docker, no LLM)

# Check the shipped tasks (no LLM needed)
make lint                  # harbor lint on every task
make validate              # harbor run -a nop / -a oracle on every task -> expects 0.0 / 1.0 (N=2 parallel trials)
make validate-one TASK=dataset/click-command-aliases    # the two official commands on one task
make adversary             # 8 cheating strategies per task must score 0.0
make variation             # pairwise variation across the dataset -> evidence/VARIATION.md

# Generate fresh tasks end to end
make smoke                 # cheapest repeatability check: 2 new tasks, no calibration (measured: ~15 min, $1.20)
make generate              # 5 new tasks with calibration, never repeating dataset/ ideas
```

### Only Docker on the host (standardised judging environment)

The runner image contains Python, uv, Harbor, git and the Claude Code CLI, and drives the host
Docker daemon through its socket:

```bash
make docker-validate                               # validate the shipped dataset inside the image
ANTHROPIC_API_KEY=sk-... make docker-smoke         # generate 2 new tasks inside the image
```

### Windows

Validation works natively (Docker Desktop + Git for Windows); the virtualenv lives in
`.venv/Scripts` and the Makefile picks that up. `.gitattributes` keeps every script and patch
LF-only, because task packages run in Linux containers. For **generation**, use the runner
image (`make docker-smoke`) or WSL 2: the factory writes patches and test files, which must
not pick up Windows line endings or code pages.

Other commands:
- `taskforge solve <dataset> --models haiku,sonnet,opus`: blind-solve evaluation.
- `taskforge relabel <dataset> --report <solve_eval.json>`: difficulty labels from an existing blind-solve report.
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
| `dataset/` | the judged task packages, all on pallets/click 8.5.1 (`INDEX.json` maps each task to the run that produced it) |
| `extras/zod/` | portability demo: 5 tasks from the same factory on zod v4.5.4 (not judged; check with `make validate DATASET=extras/zod`, needs Node 20+ for generation) |
| `evidence/` | per run: report, ideation, per-task validation / mutation / spec / calibration records, Harbor matrix logs, adversary and blind-solve results, every LLM prompt and response |
| `docs/` | [TECHNICAL.md](docs/TECHNICAL.md) (design, assumptions, models, variation strategy), [VALIDATION.md](docs/VALIDATION.md) (evidence), [DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) |
| `tests/` | unit tests for the grader, validation classifier, candidate selection, mutation operators and metrics (`make test`); run in CI with `harbor lint` and a Harbor nop/oracle check (`.github/workflows/ci.yml`) |
