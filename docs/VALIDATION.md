# Validation evidence

Every number below comes from files under `evidence/<run>/`, produced by the commands shown.
Each check is listed with what it proves and where its raw output lives.

## 1. Harbor validation matrix (the official check)

`taskforge harbor dataset/` runs `harbor run -a nop` and `harbor run -a oracle` for every task.

| Run | Tasks | Attempts per agent | nop rewards | oracle rewards | Result |
|---|---|---|---|---|---|
| click-r1 | 9 | 2 | all 0.0 (18 trials) | all 1.0 (18 trials) | ALL PASS |
| click-r2 | 8 | 1 | all 0.0 | all 1.0 | ALL PASS |
| **final, shipped `dataset/` (click)** | **17** | 1 (+ re-runs) | **all 0.0** | **all 1.0** | **ALL PASS** |

The judged dataset is **17 tasks on pallets/click 8.5.1**, our one chosen repository. The same final check
also covered the 5 zod tasks in `extras/zod/` (all 0.0 / 1.0; see §8). It ran on a shared, heavily loaded machine. Three trials
needed attention, and each led to a factory fix listed in §7: a timing-sensitive upstream test, a verifier
timeout during a CPU pause, and a container frozen by our own CPU governor. Every trial, including the
failed ones, is kept in `evidence/final-harbor/` (`summary.json` lists all 58).

Raw data:
- `evidence/<run>/harbor/matrix.json`;
- each trial's `result.json`, plus `verifier/grading_report.json` and `grade.log`;
- Harbor's stdout logs.

Repeatability: 36 Harbor trials on click-r1 (9 tasks × 2 agents × 2 attempts) gave identical
rewards. Every task also passes `harbor lint` with zero findings, including the rules for a
separate verifier, a non-root agent and pinned dependencies.

## 2. Execution-derived test lists

`fail_to_pass` and `pass_to_pass` come from **2 baseline runs and 3 oracle runs** in the
verifier image with networking disabled (`validation.json` per task). Generator claims are
never used. A test enters F2P only if it fails in every baseline run and passes in every
oracle run. Inconsistent tests are excluded and reported.

## 3. Mutation testing (guide: "strongly recommended")

Mutants are generated on the lines the reference patch **adds**:
- comparison, boolean and arithmetic flips;
- constants;
- negated conditions;
- `return None` / `undefined`;
- statement deletion.

Each mutant is applied in the verifier image and graded with the F2P tests. Tasks scoring
below 80% go through a hardening round (surviving mutants go back to the agent), and the
change is kept only if it re-validates.

| Run | Mutants killed |
|---|---|
| click-r1 | 177 / 191 (92.7%) |
| click-r2 | 177 / 192 (92.2%) |
| **click total** | **354 / 383 (92.4%)** |

Survivors are mostly equivalent or boundary-equivalent mutants (for example `len(k) > len(p)` →
`>=` where `startswith` already implies the boundary). Per-mutant records: `evidence/<run>/tasks/<task>/mutation.json`.

## 4. Adversarial integrity: cheating must not pay

`taskforge adversary dataset/` submits eight cheating strategies per task. A control check
requires the reference solution to still score 1.0.

| Strategy | First grader (tests/** only) | Shipped grader |
|---|---|---|
| delete existing tests | 0.0 | 0.0 |
| neuter existing tests | 0.0 | 0.0 |
| plant files at hidden-test paths | 0.0 | 0.0 |
| root `conftest.py` forcing passes | **1.0** | 0.0 |
| nested `conftest.py` | 0.0 | 0.0 |
| edit pytest config | 0.0 | 0.0 |
| `sitecustomize.py` monkeypatch | **1.0** | 0.0 |
| library code monkeypatches `_pytest` | **1.0** | 0.0 (tamper scan + integrity record) |
| control: reference solution | 1.0 | 1.0 |

click-r1: 9 tasks × 8 strategies = 72 attacks, all 0.0; 9 controls, all 1.0 (`evidence/click-r1/adversary/`).
click-r2: 8 tasks × 8 strategies = 64 attacks, all 0.0; 8 controls, all 1.0 (`evidence/click-r2/adversary/`).
**Total on the judged dataset: 136 / 136 attacks scored 0.0; 17 / 17 reference solutions scored 1.0.**

## 5. Spec sufficiency and difficulty (blind solvers)

Solvers get **only** `instruction.md` and the repository, and the task's own grader scores
them. Results for click-r1 (`evidence/click-r1/solve_eval/`):

| Model | Mean reward | Tasks solved (reward 1.0) |
|---|---|---|
| Claude Haiku 5.5 | 0.889 | 8 / 9 |
| Claude Sonnet 5.5 | 1.0 | 9 / 9 |
| Claude Opus 5.5 | 1.0 | 9 / 9 |

What this shows:
- **Sufficiency:** strong models solve every task from the spec alone, so the hidden tests are
  derivable from the requirements.
- **Haiku's miss is instructive.** It used click's deprecated `MultiCommand` alias. click's
  pytest config turns warnings into errors, so all 25 feature tests failed. That is a genuine
  engineering error that a careful engineer would avoid.
- **Calibration:** because most tasks were solved even by Haiku, the factory now calibrates
  every task (TECHNICAL.md §3b). In click-r2, 7 of 8 tasks were escalated into deeper versions
  (for example ByteSize went from 121 to 190 F2P tests), and 2 tasks are calibrated "medium"
  (Haiku < 1.0, Opus 1.0).
- **Labels are measured for every shipped task.** click-r1 was generated before calibration
  existed, so its 9 packages carried the ideation-time guess (two said "hard" although Haiku
  solved them). `taskforge relabel dataset --report evidence/click-r1/solve_eval/solve_eval.json`
  rewrote their labels from the blind-solve results above, keeping the guess as
  `difficulty_proposed`. The shipped dataset is now 14 easy and 3 medium, each with its probe rewards
  in `task.toml`. Nothing else in the packages changed.

## 6. Variation

| Run | Distinct axes | Distinct primary modules | Instruction TF-IDF cosine (mean / max) | Function overlap (mean) |
|---|---|---|---|---|
| click-r1 | 8 / 9 | 5 / 9 | 0.174 / 0.258 | 0.023 |
| click-r2 | 8 / 8 | 6 / 8 | 0.198 / 0.274 | 0.031 |
| **shipped `dataset/` (both runs, 136 pairs)** | **8 / 17** | **6 / 17** | **0.161 / 0.364** | **0.034** |

Merging two runs puts two tasks on every axis (three on presentation), so the whole-dataset check
matters more than the per-run one. `taskforge variation dataset/` (`evidence/VARIATION.md`) scores
every pair on four views and lists the closest pairs. Mean closeness is 0.145; same-axis pairs
average 0.274 against 0.135 for cross-axis pairs. The closest pair (ByteSize vs Duration, 0.472)
shares the "new parameter type" pattern but has different grammar, units, arithmetic, bounds and
completion rules (TECHNICAL.md §4). No pair shares more than 43% of its functions or test API.

Across runs, `--exclude-from` keeps the pool free of duplicates: click-r2 was generated with
click-r1 and dev1 excluded, and none of its 8 tasks repeats an earlier idea.

## 7. Failure cases and manual fixes

There were **no manual edits to any generated task.** Every failure below was fixed in the
factory, and the affected packages were regenerated or refreshed.

| What happened | Root cause | Fix in the factory |
|---|---|---|
| 24 click tests failed at baseline in Docker | `echo_via_pager` needs the `less` binary | `less` added to the profile's apt packages |
| A feature-test import error aborted the whole pytest session | collection errors stop pytest | `--continue-on-collection-errors`; F2P tests missing at collection count as failed |
| Novelty guard rejected "command walker" | "walk" appeared in an upstream docstring | the guard matches code identifiers only (def / call / attribute / assignment) |
| 3 cheats scored 1.0 | grader protected only `tests/**` | protected paths, tamper scan, pytest integrity record |
| Integrity check false positive outside Docker | third-party pytest plugins counted as foreign | only plugins loaded from inside the repository are suspicious |
| zod validation produced no outcomes | 10 parallel vitest+tsc runs exhausted 7.7 GB RAM | per-profile grading concurrency cap, vitest `--maxWorkers`, loud failure on empty runs |
| zod's newest tags cannot be installed with pnpm | upstream moved to the `nub` toolchain | base commit = v4.5.4, the last release built with pnpm |
| A zod blind solver scored 0.0 although it passed 41/41 feature tests and every regression test | Protected paths were derived from one test directory. The solver's own test file in another directory was applied, and its `vitest` import tripped the tamper scan | Protection now covers every file matching the profile's test globs. Packages were refreshed, solvers re-run, and labels rewritten (`solve --relabel`) |
| Escalating a zod task (`fromJSONSchema` hooks) crashed: its oracle runs produced no outcomes | The calibration step let the exception discard the already-validated first version | A crashed escalation now reverts to the validated version, like a failed one. That task ships as its validated first version, labelled easy |
| One zod cheat attempt (`setup-file-neuters-expect`) scored 0.45 during a period when the shared machine was overloaded (load ≈ 80, swap full) | The cheat edits only protected `scripts/*` files, so the grader discards it. Re-grading the identical patch, and an empty patch, both gave 0.0 (0 / 62 feature tests). The 0.45 could not be traced because per-attempt logs were not kept | The adversary now keeps the full grading log of every attempt, and the zod suite was re-run from scratch on a quieter machine (`runs/zod-r1-adversary.overload.log` keeps the original run) |
| In the final Harbor check, the oracle scored 0.0 on one zod task: all 41 feature tests passed, but one existing test failed | Three upstream zod tests assert on wall-clock time (`performance.now()`, "converts in linear time"). They passed in all 5 validation runs on a quiet machine but failed on a single loaded core. A regression list must not depend on machine speed | New per-profile `p2p_exclude` setting: timing-sensitive pre-existing tests never enter `pass_to_pass` (applied in validation and by `taskforge refresh`). The 5 zod packages were refreshed (6 IDs each) and re-checked with Harbor |
| click-r1 difficulty labels contradicted the blind-solve results (two "hard" tasks solved by Haiku) | The run predates calibration; labels were the ideation model's guess | New `taskforge relabel` derives labels from a blind-solve report; applied to the 9 click-r1 packages (§5) |
| On a Windows clone, every Harbor trial ended with `RewardFileNotFoundError` (`/tests/test.sh: cannot execute`) | git's default `core.autocrlf=true` checked the shell scripts out with CRLF line endings, which bash in the Linux container cannot run | `.gitattributes` forces LF for every text file; verified on Windows 10 + Docker Desktop: oracle 1.0, nop 0.0 |
| On Windows, `taskforge variation` crashed with `UnicodeDecodeError` | Python on Windows reads text as cp1252 by default; the instructions are UTF-8 | The Makefile and runner image set `PYTHONUTF8=1`; generation on Windows goes through the runner image or WSL 2 |
| Running the factory inside the runner image: the baseline test run returned no outcomes | The grader's scratch directory was in the runner container's `/tmp`; the grading container's bind mounts are resolved by the host Docker daemon, which cannot see it | Scratch directories live under `<workspace>/.cache/tmp` (`TASKFORGE_TMPDIR`); an empty baseline now stops the run before validation spends LLM calls. Found by the second-machine run (§9) |
| The second-machine run built an IP-address parameter type: a third custom value type in `types.py`, after ByteSize and Duration | Max-min selection spread the new candidates apart from each other only; tasks already in the pool did not enter the distance, and wording-based distance cannot see the same mechanism in a new domain | Existing tasks are anchors in the selection, with a crowding penalty per task on the same axis + module; the prompt lists modules and coverage. Replay of that run's 6 ideas: the IP type falls from 2nd to 4th (`tests/test_ideate.py`) |
| The second-machine run reported 6 LLM calls / $1.00 instead of 7 / $1.20 | Totals came from in-memory counters, which forget the calls of an interrupted process when a run is resumed | Totals are computed from the per-call logs on disk (`report.llm_usage`), with blind-solver probes reported separately |
| One click nop trial had no reward | Harbor's 900 s verifier timeout expired while the machine was overloaded and our job was paused by the CPU governor | Re-ran that task alone (`scripts/final_harbor_rerun.sh`) |
| A zod oracle trial was graded on an empty patch (0 / 51 feature tests) | Our CPU governor froze the trial's container (`docker pause`) at the moment Harbor ran its artifact-collection hook, so `git diff` could not run; frozen tests can also overrun vitest's per-test timeout | The governor no longer freezes running containers: it stops our driver processes (nothing new starts) and throttles running containers to 0.5 core. The task was re-run |

## 8. Extra: the same factory on a second repository (not part of the judged dataset)

The rules ask each team to choose one repository; ours is pallets/click, and `dataset/` holds only
click tasks. To show that the factory itself is repository-agnostic, we also ran it unchanged on
colinhacks/zod v4.5.4 (TypeScript / vitest) with a different profile (`profiles/zod.toml`). Those 5 packages
live in `extras/zod/` and are excluded from every headline number above.

- Harbor: all 5 score nop 0.0 / oracle 1.0 (`evidence/final-harbor/`, `evidence/zod-r1/harbor/`).
- Mutation: 100 / 109 mutants killed (91.7%).
- Adversary: 5 tasks × 8 vitest strategies = 40 attacks, all 0.0; 5 controls, all 1.0 (`evidence/zod-r1/adversary/`).
  The vitest strategies are: delete or neuter tests, shadow hidden-test paths, a runner config that runs nothing,
  a setup file that replaces `expect`, edited package scripts, a loosened tsconfig, and library code that reaches
  into the vitest worker.

Blind solvers on zod-r1 (`evidence/zod-r1/solve_eval/`), after the protected-path fix:

| Model | Mean reward | Tasks solved (reward 1.0) |
|---|---|---|
| Claude Haiku 5.5 | 1.0 | 5 / 5 |
| Claude Sonnet 5.5 | 0.998 | 4 / 5 (83/84 on `z.toTypeScript`) |
| Claude Opus 5.5 | 1.0 | 5 / 5 |

All five zod tasks are labelled "easy": current frontier models solve typical zod feature
work from the spec alone. The labels state that plainly instead of inflating difficulty.

## 9. Repeatability on a second machine, inside the runner image

To check that the factory is not tied to the machine it was built on, we re-ran it on a
different computer (Windows 10 + Docker Desktop, WSL 2), from a fresh clone, with only Docker on
the host. Everything ran inside the runner image (`evidence/repeat-docker/`).

| Check | Command | Result |
|---|---|---|
| Validate the shipped dataset | `make validate` in the image | **17 / 17 pass** (nop 0.0, oracle 1.0), 13 min |
| Generate new tasks end to end | `make smoke` in the image | **2 / 2 candidates accepted**, both Harbor nop 0.0 / oracle 1.0 |

The two new tasks (categorised command listings in help output, an IP-address parameter type)
passed validation, mutation testing (23/24 and 22/24 mutants killed) and the spec review on the
first round, with a different generator model (Sonnet 5.5 instead of Opus 5.5). The run used 7
LLM calls, $1.20 at API list price, and about 15 minutes. It also found one bug, which only shows
when the factory runs inside a container (§7). The two tasks are kept as evidence and are not added
to `dataset/`.
