# TaskForge — technical explanation

## 1. Problem framing

A coding benchmark task is only useful if three things hold:

1. **Valid.** The reference solution passes, the unmodified repository fails, and the
   regression suite still passes.
2. **Fair.** Everything the hidden tests check can be derived from the requirement
   document, and any correct implementation passes.
3. **Discriminating.** The tests actually detect wrong implementations.

Hand-written tasks get (1) right but do not scale. LLM-generated tasks scale, but they
routinely fail (2) and (3). TaskForge treats the LLM as an untrusted generator and
gates every task through execution-based checks.

## 2. Pipeline

| Stage | What happens | Gate |
|---|---|---|
| prepare | Clone the repository and check out the base commit (release tag, full 40-char hash checked against the tag). Run static API analysis (AST). Build the verifier image. Run the full existing suite. | Every existing test must pass at the base commit. |
| ideate | An LLM grounded in the repo map (and free to read code) proposes 14 features, each tagged with one of 8 repository-agnostic **axes**. A novelty guard greps each proposal's new identifiers in the base commit and in **upstream HEAD**. Greedy max-min **diversity selection** orders the candidates. | Features that already exist upstream are rejected. |
| implement | A sandboxed Claude Code agent works in an isolated git worktree. It implements the feature in the project's style, with a changelog entry, plus ≥8 public-API tests in one new test file. It runs the full suite and confirms the new tests fail without the implementation. | none (trust nothing yet) |
| validate | In the verifier image (no network): 2 baseline runs and 3 oracle runs. F2P = hidden tests failing in every baseline run and passing in every oracle run. P2P = tests passing in all runs. | ≥6 F2P, no oracle failures, no regressions, no flaky tests. Failures go back to the agent (≤2 repair rounds). |
| mutate | Token-level mutants of the lines the reference patch **adds** (comparison/boolean/arithmetic flips, constants, negated conditions, `return None`, statement deletion). Each mutant is graded with the F2P tests. | Score <80% triggers a **hardening round**: surviving mutants go back to the agent. The result is kept only if it re-validates and the score does not drop. |
| spec | A writer session drafts `instruction.md` (Background, numbered normative Requirements, Interface, Examples, Constraints). A **separate reviewer session** maps every F2P test to the requirement numbers that justify it, and checks for leaks, typos, schema and realism. This follows Harbor's quality rubric. | Untraced tests or leaks trigger a rewrite (≤2 rounds). |
| package | Harbor 0.25 layout, `task.toml` metadata, separate verifier, non-root agent. | `harbor lint` must exit 0. The local matrix must give nop = 0.0 and oracle = 1.0. |
| harbor | `harbor run -a nop` and `harbor run -a oracle` over the whole dataset. | reward 0.0 / 1.0 for every task |

## 3. Key design decisions

- **Execution decides, not the generator.** F2P and P2P lists come from observed
  outcomes across repeated runs, never from what the LLM says it tested.
- **One grader everywhere.** The `grade.py` shipped in each task is the same script used for
  local validation and mutation testing, run in an image built from the same Dockerfile
  template. If it passes locally, it passes in Harbor.
- **Separate verifier plus diff artifact.** A `verifier.collect` hook snapshots
  `git diff <base_commit>` from the agent container. The verifier applies it to a
  pristine checkout and excludes `tests/**`. This is SWE-bench-style protection against an
  agent editing or deleting existing tests. It also makes `harbor lint` pass, since it
  flags shared verifiers and root agents.
- **No upstream leakage.** The image fetches only the base commit (`--depth 1`), so newer
  commits are never visible, and the ideation novelty guard checks proposals against upstream HEAD.
- **Mutation testing restricted to added lines.** Mutating only the feature's own logic
  measures whether the hidden tests pin down the new behaviour.
- **Two-model spec audit.** The reviewer has no access to the writer's reasoning, so a
  requirement that only makes sense if you already know the solution gets flagged.
- **Behaviour-change tasks.** Hidden test files may replace existing test files (updated
  assertions). They are installed at grading time, and the changed tests become F2P.
- **Repository-agnostic core.** Repo facts live in `profiles/*.toml`, and the taxonomy and
  prompts are generic. Our chosen repository is pallets/click; to prove portability we also ran
  the unchanged factory on zod with a profile and a vitest runner adapter (`extras/zod/`, not judged). The outcome plugin and grader interface are runner-neutral.

## 3a. Harness integrity: we red-teamed our own grader

A reward is only meaningful if an agent can't earn it without implementing the feature.
`taskforge adversary` submits eight cheating strategies to every task and requires a reward of 0.0 for each:

1. delete existing tests;
2. neuter existing tests;
3. plant files at the hidden-test paths;
4. add a root `conftest.py` that forces passes;
5. add a nested `conftest.py`;
6. edit the pytest config in `pyproject.toml`;
7. add a `sitecustomize.py` that monkeypatches pytest;
8. monkeypatch `_pytest` from library code.

A control check then requires the reference solution to still score 1.0.

The first SWE-bench-style grader (protecting only `tests/**`) gave **1.0 to three of these
cheats** (4, 7 and 8). The shipped grader uses three layers of defence:

- **Protected paths:** changes to `tests/**`, any `conftest.py`, `sitecustomize`/`usercustomize`, `.pth`
  files and pytest config files are dropped before applying.
- **Tamper scan:** added library lines that import or reach into pytest internals mean reward 0.
- **Integrity record:** the outcome plugin loads before any library code. It snapshots pytest's
  report machinery and, at session end, reports any replacement or foreign hook plugin.

Result on the judged click dataset: 17 tasks × 8 strategies = 136 attacks, all scored 0.0, and all
17 controls scored 1.0. (The zod extras add 40 vitest-specific attacks, also all 0.0.)
This is defence in depth, not a proof. Determined in-process tampering can always be made
more obscure, which is why the harness runs in a separate container and the protections
are configurable per repository profile.

## 3b. Difficulty calibration with blind solvers

Validity alone is not enough for an evaluation set: our first production batch (9 tasks) was
solved from `instruction.md` alone by Sonnet and Opus on 9/9 tasks. That proves the specs are
sufficient. But Haiku solved 8/9, so the tasks barely separated models. The factory now
calibrates every task:

1. **Probe:** a weak solver (Haiku) and a strong solver (Opus) each get only `instruction.md` and
   the repository, in fresh sandboxed worktrees. The task's own grader scores them.
2. **Spec sufficiency:** if the strong solver misses tests, a triage reviewer classifies each miss
   as `spec_gap`, `overconstrained_test` or `solver_error`. Gaps trigger a spec rewrite and a re-probe.
3. **Escalation:** if the weak solver scores 1.0, the implementer deepens the same feature (more
   interacting rules across subsystems, non-obvious edge cases). The new version must pass
   every gate again (validation, mutation, spec review, lint, matrix) and stay solvable by the
   strong solver. Otherwise the previous version is restored.
4. **Label:** easy (weak solves), medium (only strong solves), hard (strong fails although triage
   finds the spec sufficient). Labels are written to `task.toml`.

The spec writer was also changed to describe *what*, never *how*. Finding where and how to
implement the feature in the codebase is part of the task.

## 4. Variation strategy

Variation is enforced at selection time and measured after generation:

- **Axes:** value-types, cross-constraints, presentation, extension-hooks,
  behaviour-change, developer-tooling, configuration, io-interaction. The selector
  maximises the minimum pairwise distance, combining axis, primary module and the
  wording of behaviour rules.
- **Measured:** TF-IDF cosine between instructions, Jaccard overlap of touched files and
  functions, Jaccard overlap of the public API the tests exercise, and the counts of
  distinct axes and modules (see `variation.json` in each run).
- **Across runs:** `--exclude-from <dataset>` feeds every earlier task into ideation and
  rejects proposals that overlap an existing task, so the pool grows without repeats.
  The existing tasks are also fixed anchors in the max-min selection, and a crowding penalty
  (0.1 per task already on the same axis + primary module) pushes back "the same mechanism in
  a new domain", such as a third custom value type in `types.py`, which wording-based distance
  cannot see. The ideation prompt shows the pool's modules and coverage and names such
  mechanism repeats as close variants. Replayed on the 6 ideas of the second-machine run
  (`tests/test_ideate.py`), the selector now picks `Context.explain()` and `envvar_sep`
  instead of the two most crowded ideas that run had built.
- **Whole shipped dataset:** `taskforge variation dataset/` compares all 17 tasks (136 pairs)
  and lists the closest pairs instead of hiding them in an average. Mean pairwise closeness is
  0.145 (cross-axis 0.135, same-axis 0.274). The closest pair, ByteSize vs Duration parameter
  types (0.472), shares the "new `ParamType`" pattern, but the behaviour differs: Duration
  parses multi-component time strings in strictly decreasing unit order into a `timedelta`;
  ByteSize parses one decimal-or-binary size unit with exact fractional arithmetic, bound
  arguments given as size strings, clamping and unit shell completion. It is the pair a
  reviewer should look at first (`evidence/VARIATION.md`).

## 5. Models and tools (declaration)

| Component | Used for |
|---|---|
| Claude (Anthropic) via the Claude Code CLI, headless (`claude -p`); default model claude-opus-5-5 | ideation, implementation, repair, test hardening, spec writing, spec review |
| Harbor 0.25.0 | task format, `harbor lint`, `harbor run` (nop/oracle) |
| Docker | all test execution |
| pytest 9.0.2 (pinned from click's uv.lock) | repository test runner |
| uv | host virtualenvs for the generation agent |

The coding agent is sandboxed. Edits are accepted only inside its worktree. Shell access
is restricted to the worktree virtualenv's Python/pytest and read-only or stash git
commands. Web and sub-agent tools are disabled.

## 5a. Reused components

TaskForge is new code (about 3,000 lines of Python); it builds on these existing components
and does not modify them:

| Component | Reused for | Notes |
|---|---|---|
| Harbor 0.25.0 (`pip install harbor==0.25.0`) | task format, `harbor lint`, `harbor run` with the `nop` / `oracle` agents | the official validation matrix; packages follow its schema 1.4 |
| SWE-bench conventions | `fail_to_pass.json` / `pass_to_pass.json`, reference solution as a patch, grading on a diff | the test lists are derived by execution, not copied from SWE-bench tooling |
| Claude Code CLI (headless `claude -p`) | the coding / reviewing agent behind every LLM step | sandboxed by an allow-list of tools; see §5 |
| pallets/click 8.5.1 and its own pytest suite | the base repository and the regression tests (`pass_to_pass`) | dependencies pinned from click's `uv.lock` |
| Docker, git, uv | test isolation, worktrees and patches, host virtualenvs | |
| pytest's plugin API | `outcome_plugin.py` records per-test outcomes and the integrity record | |

Written for TaskForge: ideation with the novelty guard and diversity selection, execution-based
validation, the mutation engine (Python and TypeScript operators), the spec writer/reviewer
loop, blind-solver calibration and escalation, the grader with its three anti-tampering layers,
the adversary suite, packaging and the reports.

## 6. Assumptions and limits

- pytest (click) and vitest (zod) are supported end to end. jsoncpp would need a ctest adapter
  (ctest emits JUnit, which slots into `grade.py`).
- Equivalent mutants exist, so a mutation score of 1.0 is not expected. We report the score.
- LLM output is non-deterministic, so two runs produce different task sets. The *gates*
  are deterministic, which is what makes the produced tasks reliable and repeatable.
- Current frontier models solve typical click feature work from a precise spec: 14 of the 17
  shipped tasks are labelled easy and 3 medium. The labels are measured, not guessed: an
  ideation-time guess is kept as `difficulty_proposed`, the label comes from blind solvers.
- Generation is supported on Linux and macOS, and on Windows through the runner image or
  WSL 2. Validation also runs natively on Windows.
