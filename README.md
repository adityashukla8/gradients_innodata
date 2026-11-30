# TaskForge — a coding task factory

TaskForge turns a real repository into **validated, Harbor-native feature-development
tasks**. You point it at a repository profile, and it proposes realistic features. A
sandboxed coding agent implements each feature and writes hidden tests. Every claim is
then checked by running the tests in Docker:

- baseline (`nop`) runs and oracle runs,
- repeated-run flakiness checks,
- **mutation testing**,
- an independent spec review that traces every test to a requirement,
- and finally Harbor's own `nop`/`oracle` matrix.

Only tasks that pass every gate are shipped.

```
repo profile ──► prepare ──► ideate ──► ┌───────────── per candidate (parallel) ─────────────┐ ──► dataset ──► harbor nop/oracle ──► report
 (click 8.5.1)   clone,       14 ideas  │ implement ► validate/repair ► mutate/harden ►       │     Harbor      matrix (0.0 / 1.0)     variation,
                 analyze,     8 axes,   │ spec write ► spec review ► package ► lint ► matrix  │     packages                            validation
                 baseline     novelty,  └─────────────────────────────────────────────────────┘
                              diversity
```

## Quick start

Requirements: Docker (running), git, [uv](https://docs.astral.sh/uv/), and the `claude` CLI
(Claude Code) logged in or `ANTHROPIC_API_KEY` set. Harbor 0.25.x is installed by the setup step.

```bash
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e .
source .venv/bin/activate

# 1. Check the shipped sample tasks with Harbor (no LLM needed)
taskforge harbor dataset/                       # runs `harbor run -a nop` and `-a oracle` for every task
#    or directly:
harbor run -p dataset/<task> -a nop    -k 1 -o jobs/nop    --no-delete -y   # expect reward 0.0
harbor run -p dataset/<task> -a oracle -k 1 -o jobs/oracle --no-delete -y   # expect reward 1.0

# 2. Generate a fresh dataset end to end
taskforge run --profile profiles/click.toml --tasks 5 --candidates 14 --workers 3 --harbor
#    -> runs/<run_id>/dataset/<task>/   (Harbor task packages)
#    -> runs/<run_id>/REPORT.md         (validation + variation report)
```

## Task package layout (Harbor 0.25.x)

```
<task>/
  instruction.md            requirement document (the only file the evaluated agent sees)
  task.toml                 repo, base_commit (40-char), license, axis, F2P/P2P counts, mutation score
  environment/Dockerfile    repo at base commit (shallow fetch: no newer history), pinned deps, non-root agent
  solution/solve.sh         oracle: git apply solution.patch
  solution/solution.patch   reference implementation
  tests/Dockerfile          separate verifier image (pristine repo + tests)
  tests/test.sh             verifier entry point → /logs/verifier/reward.txt
  tests/grade.py            applies agent diff (minus test edits), installs hidden tests, scores
  tests/fail_to_pass.json   SWE-bench-style feature tests
  tests/pass_to_pass.json   SWE-bench-style regression tests (the existing suite)
  tests/hidden/             hidden test files
```

**Reward:** 0.0 if any `pass_to_pass` test fails. Otherwise the share of
`fail_to_pass` tests that pass, which is 1.0 when all of them pass.

**Anti-cheating:** the verifier runs in a separate container. The agent's work arrives only
as a `git diff` against the base commit. Edits to the repository's `tests/` are discarded,
so an agent cannot weaken the regression suite. The image contains no history newer than
the base commit.

See [docs/TECHNICAL.md](docs/TECHNICAL.md) for design decisions, assumptions, model and tool
declarations, and the variation strategy. See [docs/VALIDATION.md](docs/VALIDATION.md) for evidence.
