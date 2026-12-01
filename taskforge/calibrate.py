"""Difficulty calibration with blind solvers.

After a task passes every gate, two fresh sandboxed agents (a weak and a strong
model) try to solve it from instruction.md alone; their changes are graded by the
task's own grader.

1. Spec sufficiency: if the strong solver misses tests, a triage reviewer
   decides whether the instruction failed to specify that behaviour (spec gap /
   over-constrained test) or the solver simply erred. Spec gaps trigger a
   rewrite of the requirement document and a re-probe.
2. Escalation: if even the weak solver gets reward 1.0, the task is too easy for
   evaluation. The implementer deepens the feature (more interacting rules,
   more subsystems) and the new version must pass every gate again; it is kept
   only if it stays solvable by the strong solver from the spec.
3. Labelling: easy (weak solves), medium (only strong solves), hard (strong
   fails although triage finds the spec sufficient).
"""
from __future__ import annotations

import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import spec
from .solve import solve_one
from .util import log, write_json

ESCALATE_PROMPT = """A small model solved this task perfectly from the requirement document alone, so it
is too easy to be a useful evaluation task. Turn it into a more demanding version of
the SAME feature, the way a maintainer would scope a fuller implementation:

- add 3-5 further requirements that interact with each other and with existing
  subsystems (for example: consistency across help output, error reporting, shell
  completion, environment variables / default_map, prompting, parameter sources,
  type conversion, or nested groups/contexts, whichever genuinely fit this feature);
- include non-obvious edge cases that require understanding how the existing code
  works, not just more of the same rule;
- keep it realistic, coherent and backward compatible; no new dependencies.

Extend the implementation, the changelog entry, and the feature test file (add tests
for every new rule; keep existing feature tests unless a rule deliberately changed).
Re-run the entire test-suite and confirm the new tests fail without the
implementation. Reply with an updated summary of the full public interface, every
behaviour rule, and exact asserted strings."""

TRIAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["spec_gap", "overconstrained_test", "solver_error"]},
        "per_test": {"type": "array", "items": {"type": "object", "properties": {
            "test": {"type": "string"}, "cause": {"type": "string",
                                                  "enum": ["spec_gap", "overconstrained_test", "solver_error"]},
            "explanation": {"type": "string"}}, "required": ["test", "cause", "explanation"]}},
        "fix": {"type": "string", "description": "exact wording to add/change in instruction.md, if any"},
    },
    "required": ["verdict", "per_test", "fix"],
}

TRIAGE_PROMPT = """A competent engineer implemented a feature using ONLY `.taskforge/instruction.md`
(they never saw the hidden tests or the reference solution). Their change is in
`.taskforge/solver.patch`; the reference implementation is `.taskforge/solution.patch`;
the hidden tests are {tests}.

These hidden tests FAILED on the engineer's implementation:
{missed}

For each failing test decide the cause:
- `spec_gap`: the instruction does not make the tested behaviour derivable (missing,
  ambiguous or contradictory requirement; the engineer's choice was reasonable);
- `overconstrained_test`: the test checks an incidental detail the instruction leaves
  open, rejecting a valid implementation;
- `solver_error`: the instruction clearly specifies the behaviour and the engineer
  got it wrong.
Overall verdict: `spec_gap` if any test is spec_gap or overconstrained_test, else
`solver_error`. In `fix`, give the precise wording to add to the instruction so the
behaviour becomes derivable (without revealing implementation code).
"""


def probe(f, st: dict, models: list[str], work: Path, label: str) -> dict:
    out = work / f"probe_{label}"
    with ThreadPoolExecutor(max_workers=len(models)) as ex:
        res = list(ex.map(lambda m: solve_one(f.p, f.repo, f.image, st["dest"], m, out, f.lock), models))
    return {r["model"]: r for r in res}


def _triage(f, wt: Path, st: dict, r: dict, work: Path, label: str, tag: str) -> dict:
    d = wt / ".taskforge"
    patch = work / f"probe_{label}" / st["dest"].name / r["model"] / "agent.patch"
    (d / "solver.patch").write_text(patch.read_text() if patch.exists() else "")
    (d / "instruction.md").write_text((st["dest"] / "instruction.md").read_text())
    prompt = TRIAGE_PROMPT.format(tests=", ".join(f"`{t}`" for t in sorted(st["change"]["hidden_tests"])),
                                  missed="\n".join(r["missed_tests"][:40]))
    return f.llm.structured(prompt, TRIAGE_SCHEMA, cwd=wt, tag=f"{tag}-{label}-triage")


def _ensure_sufficient(f, cand, wt, work, tag, st, probes, label, history):
    strong = f.probe_models[1]
    r = probes[strong]
    if r["reward"] == 1.0:
        return st, probes, "sufficient"
    tri = _triage(f, wt, st, r, work, label, tag)
    history.append({"stage": f"{label}-triage", "verdict": tri["verdict"], "missed": r["missed_tests"][:20],
                    "per_test": tri["per_test"][:20]})
    log(f"{tag} [{label}] strong solver reward={r['reward']} triage={tri['verdict']}", stage="calibrate")
    if tri["verdict"] == "solver_error":
        return st, probes, "solver_error"
    feedback = ("\n# Spec-sufficiency feedback\nAn engineer who saw only your document implemented the "
                "feature and failed hidden tests because the document did not determine the tested "
                f"behaviour. Triage:\n```json\n{json.dumps(tri, indent=1)[:8000]}\n```\nMake every such "
                "behaviour derivable from the requirements (without revealing implementation code).\n")
    sp = spec.write_and_review(f.llm, f.p, wt, work, st["change"]["solution_patch"],
                               sorted(st["change"]["hidden_tests"]), st["v"]["fail_to_pass"],
                               tag=f"{tag}-{label}-respec", extra_feedback=feedback)
    (st["dest"] / "instruction.md").write_text(sp["instruction"])
    st["sp"] = sp
    st["spec"] = dict(st["spec"], respec_history=sp["history"])
    re = probe(f, st, [strong], work, f"{label}-respec")
    probes = dict(probes, **re)
    history.append({"stage": f"{label}-reprobe", "strong_reward": re[strong]["reward"]})
    log(f"{tag} [{label}] after spec repair: strong reward={re[strong]['reward']}", stage="calibrate")
    return st, probes, ("sufficient" if re[strong]["reward"] == 1.0 else "gap_after_repair")


def _summ(p: dict) -> dict:
    return {m: {"reward": r["reward"], "f2p": f"{r['f2p_passed']}/{r['f2p_total']}"} for m, r in p.items()}


def run(f, cand: dict, wt: Path, work: Path, tag: str, st: dict, rec: dict):
    weak, strong = f.probe_models
    history = []
    probes = probe(f, st, [weak, strong], work, "v0")
    history.append({"stage": "v0-probe", **_summ(probes)})
    log(f"{tag} [v0] probe {_summ(probes)}", stage="calibrate")
    st, probes, suff = _ensure_sufficient(f, cand, wt, work, tag, st, probes, "v0", history)

    if probes[weak]["reward"] == 1.0:
        backup = work / "package_v0"
        shutil.rmtree(backup, ignore_errors=True)
        shutil.copytree(st["dest"], backup)
        good = st
        res = f.llm.agent(ESCALATE_PROMPT, cwd=wt, tag=f"{tag}-escalate", resume=st["session"],
                          extra_tools=f.p.agent_commands)
        try:
            st2 = f._develop(cand, wt, work, tag, res.session_id or st["session"], rec, "v1")
        except Exception as e:  # a crashed escalation must never discard the valid version
            st2 = {"ok": False, "reason": f"escalation crashed: {type(e).__name__}: {e}"}
        keep = False
        if st2["ok"]:
            p2 = probe(f, st2, [weak, strong], work, "v1")
            history.append({"stage": "v1-probe", **_summ(p2)})
            log(f"{tag} [v1] probe {_summ(p2)}", stage="calibrate")
            st2, p2, suff2 = _ensure_sufficient(f, cand, wt, work, tag, st2, p2, "v1", history)
            keep = suff2 in ("sufficient", "solver_error")
        else:
            history.append({"stage": "v1-rejected", "reason": st2.get("reason", "")[:500]})
        if keep:
            st, probes, suff = st2, p2, suff2
            log(f"{tag} escalated version kept", stage="calibrate")
        else:
            shutil.rmtree(good["dest"], ignore_errors=True)
            shutil.copytree(backup, good["dest"])
            f._materialize(wt, good["change"]["solution_patch"], good["change"]["hidden_tests"])
            st = good
            log(f"{tag} escalation reverted", stage="calibrate")

    w, s = probes[weak]["reward"], probes[strong]["reward"]
    if w == 1.0:
        difficulty = "easy"
    elif s == 1.0:
        difficulty = "medium"
    else:
        difficulty = "hard" if suff == "solver_error" else "unverified"
    extra = {"probe_weak_model": weak, "probe_weak_reward": w, "probe_strong_model": strong,
             "probe_strong_reward": s, "difficulty": difficulty, "spec_sufficiency": suff}
    write_json(work / "calibration.json", {"history": history, **extra})
    return st, dict(extra, history=history)
