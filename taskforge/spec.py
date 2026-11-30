"""Requirement document: written by one model session, audited by another.

The writer sees the reference change and hidden tests; the reviewer (fresh
session, no shared context) must trace every fail_to_pass test to a numbered
requirement and checks Harbor's quality-rubric criteria (behaviour in
description, behaviour in tests, typos, schema, leaks). Failing reviews feed
back into a rewrite.
"""
from __future__ import annotations

import json
from pathlib import Path
from string import Template

from .llm import ClaudeCode
from .profile import Profile
from .util import log, write_json

PROMPTS = Path(__file__).parent / "prompts"
MAX_REVISIONS = 2

WRITE_SCHEMA = {"type": "object", "properties": {"instruction_md": {"type": "string"}},
                "required": ["instruction_md"]}
REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "pass": {"type": "boolean"},
        "traceability": {"type": "array", "items": {"type": "object", "properties": {
            "test": {"type": "string"}, "requirements": {"type": "array", "items": {"type": "integer"}},
            "covered": {"type": "boolean"}, "problem": {"type": "string"}},
            "required": ["test", "requirements", "covered"]}},
        "untested_requirements": {"type": "array", "items": {"type": "string"}},
        "solution_leak": {"type": "object", "properties": {"leak": {"type": "boolean"},
                                                            "details": {"type": "string"}},
                          "required": ["leak"]},
        "typos": {"type": "array", "items": {"type": "string"}},
        "structured_data_schema": {"type": "object", "properties": {
            "applicable": {"type": "boolean"}, "ok": {"type": "boolean"}, "details": {"type": "string"}},
            "required": ["applicable", "ok"]},
        "realism": {"type": "object", "properties": {"score": {"type": "integer", "minimum": 1, "maximum": 5},
                                                     "comment": {"type": "string"}},
                    "required": ["score"]},
        "test_quality": {"type": "object", "properties": {
            "ok": {"type": "boolean"}, "overconstraining_tests": {"type": "array", "items": {"type": "string"}},
            "comment": {"type": "string"}}, "required": ["ok"]},
        "fixes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["pass", "traceability", "solution_leak", "typos", "realism", "test_quality", "fixes"],
}


def _stage_files(wt: Path, solution: str, f2p: list[str]) -> None:
    d = wt / ".taskforge"
    d.mkdir(exist_ok=True)
    (d / "solution.patch").write_text(solution)
    (d / "fail_to_pass.json").write_text(json.dumps(f2p, indent=1))


def write_and_review(llm: ClaudeCode, profile: Profile, wt: Path, work: Path, solution: str,
                     hidden_files: list[str], f2p: list[str], tag: str,
                     extra_feedback: str = "") -> dict:
    _stage_files(wt, solution, f2p)
    common = dict(repo_name=profile.name, repo_summary=profile.summary,
                  base_commit=profile.base_commit, test_files=", ".join(f"`{f}`" for f in hidden_files))
    write_tpl = Template((PROMPTS / "spec_write.md").read_text())
    review_tpl = Template((PROMPTS / "spec_review.md").read_text())
    history = []
    extra = extra_feedback
    instruction = ""
    review = {}
    for rnd in range(MAX_REVISIONS + 1):
        out = llm.structured(write_tpl.substitute(**common, extra=extra) +
                             "\n\nReturn the full document in the `instruction_md` field "
                             "(you cannot write files; ignore the instruction to write the file).",
                             WRITE_SCHEMA, cwd=wt, tag=f"{tag}-spec-write{rnd}")
        instruction = out["instruction_md"].strip() + "\n"
        (wt / ".taskforge" / "instruction.md").write_text(instruction)
        review = llm.structured(review_tpl.substitute(**common), REVIEW_SCHEMA, cwd=wt,
                                tag=f"{tag}-spec-review{rnd}")
        uncovered = [t for t in review["traceability"] if not t.get("covered")]
        listed = {t["test"].split("::")[-1] for t in review["traceability"]}
        missing = [t for t in f2p if t.split("::")[-1] not in listed]
        ok = (review["pass"] and not uncovered and not review["solution_leak"].get("leak")
              and not review["typos"])
        history.append({"round": rnd, "pass": ok, "uncovered": len(uncovered),
                        "untraced": len(missing), "leak": review["solution_leak"].get("leak"),
                        "typos": len(review["typos"]), "realism": review["realism"].get("score")})
        log(f"{tag} spec round {rnd}: pass={ok} uncovered={len(uncovered)} "
            f"leak={review['solution_leak'].get('leak')} realism={review['realism'].get('score')}",
            stage="spec")
        if ok:
            break
        extra = ("\n# Revision required\nA reviewer found problems with your previous draft. "
                 "Previous draft:\n\n```markdown\n" + instruction + "```\n\nReviewer findings "
                 "(JSON):\n```json\n" + json.dumps({k: review[k] for k in (
                     "traceability", "solution_leak", "typos", "structured_data_schema", "fixes")
                     if k in review}, indent=1)[:12000] + "\n```\nFix every problem; keep what was right.\n") + extra_feedback
    result = {"instruction": instruction, "review": review, "history": history,
              "pass": history[-1]["pass"]}
    write_json(work / "spec_review.json", {k: v for k, v in result.items() if k != "instruction"})
    (work / "instruction.md").write_text(instruction)
    return result
