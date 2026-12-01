"""Execution-based validation of a synthesized task.

Everything is decided by running tests in the verifier image, never by trusting
the generator:
  * baseline runs (no change)          x BASE_RUNS
  * oracle runs (reference patch)      x ORACLE_RUNS
fail_to_pass = hidden tests that fail in every baseline run and pass in every
               oracle run.
pass_to_pass = tests that pass in every baseline run and every oracle run.
Anything else (oracle failures, regressions, flaky outcomes) is reported as an
issue and fed back to the generator for repair.
"""
from __future__ import annotations

import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .docker_env import TEMPLATES, VerifierImage
from .profile import Profile
from .util import write_json

BASE_RUNS = 2
ORACLE_RUNS = 3
MIN_F2P = 6


def hidden_name(rel: str) -> str:
    return rel.replace("/", "__")


def write_tests_bundle(dest: Path, profile: Profile, hidden: dict[str, str],
                       f2p: list[str], p2p: list[str]) -> Path:
    """The tests/ payload shared by local validation and the Harbor package."""
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "hidden").mkdir(exist_ok=True)
    for f in ("grade.py", "outcome_plugin.py"):
        shutil.copy(TEMPLATES / f, dest / f)
    mapping = {}
    for rel, text in sorted(hidden.items()):
        (dest / "hidden" / hidden_name(rel)).write_text(text)
        mapping[hidden_name(rel)] = rel
    write_json(dest / "grading.json", {
        "runner": profile.test_runner,
        "protected_paths": [*profile.test_globs, *profile.protected_paths],
        "tamper_patterns": profile.tamper_patterns,
        "conftest_dirs": profile.conftest_dirs,
        "source_dirs": profile.source_dirs,
        "hidden_test_files": mapping,
        "test_paths": profile.test_paths,
        "pytest_args": profile.test_args if profile.test_runner == "pytest" else [],
        "runner_args": profile.test_args if profile.test_runner != "pytest" else [],
        "timeout_sec": 1800,
    })
    (dest / "fail_to_pass.json").write_text(json.dumps(sorted(f2p), indent=1) + "\n")
    (dest / "pass_to_pass.json").write_text(json.dumps(sorted(p2p), indent=1) + "\n")
    return dest


def classify(profile: Profile, hidden: dict[str, str], base_runs: list[dict],
             oracle_runs: list[dict], new_files: set[str]) -> dict:
    hidden_files = set(hidden)

    def in_hidden(t: str) -> bool:
        return t.split("::")[0] in hidden_files

    all_ids = set()
    for r in base_runs + oracle_runs:
        all_ids |= {t for t in r["outcomes"] if not t.startswith("<collect>")}
    f2p, p2p, oracle_fail, regress, flaky, weak, timing = [], [], [], [], [], [], []
    for t in sorted(all_ids):
        b = [r["outcomes"].get(t, "missing") for r in base_runs]
        o = [r["outcomes"].get(t, "missing") for r in oracle_runs]
        b_pass, o_pass = all(x == "passed" for x in b), all(x == "passed" for x in o)
        b_fail = all(x != "passed" for x in b)
        o_consistent = len(set(o)) == 1
        b_consistent = len(set(b)) == 1
        if not (o_consistent and b_consistent):
            flaky.append({"test": t, "base": b, "oracle": o})
            continue
        if o[0] == "skipped":
            continue
        if b_pass and o_pass:
            if not in_hidden(t) and profile.p2p_excluded(t):
                timing.append(t)
                continue
            p2p.append(t)
            if in_hidden(t) and t.split("::")[0] in new_files:
                weak.append(t)
        elif b_fail and o_pass:
            if in_hidden(t):
                f2p.append(t)
            else:
                flaky.append({"test": t, "base": b, "oracle": o, "note": "non-hidden test fixed by patch"})
        elif not o_pass:
            if in_hidden(t):
                oracle_fail.append(t)
            elif b_pass:
                regress.append(t)
    collect_errors = sorted({k for r in oracle_runs for k, v in r["outcomes"].items()
                             if k.startswith("<collect>")})
    return {"fail_to_pass": f2p, "pass_to_pass": p2p, "oracle_failures": oracle_fail,
            "regressions": regress, "flaky": flaky, "passes_without_feature": weak,
            "oracle_collect_errors": collect_errors, "timing_sensitive_excluded": timing}


def validate(image: VerifierImage, profile: Profile, work: Path, solution: str,
             hidden: dict[str, str], new_files: set[str]) -> dict:
    bundle = write_tests_bundle(work / "probe_tests", profile, hidden, [], [])
    jobs = [("base", None)] * BASE_RUNS + [("oracle", solution)] * ORACLE_RUNS
    with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
        results = list(ex.map(lambda j: (j[0], image.grade(bundle, j[1])), jobs))
    base_runs = [r for k, r in results if k == "base"]
    oracle_runs = [r for k, r in results if k == "oracle"]
    empty = [k for k, r in results if not r.get("outcomes")]
    if empty:
        raise RuntimeError(f"test runs produced no outcomes ({empty}); the verifier environment "
                           "is broken or overloaded (see TASKFORGE_MAX_GRADES)")
    c = classify(profile, hidden, base_runs, oracle_runs, new_files)
    issues = []
    if not solution.strip():
        issues.append("The reference implementation is empty: no source files were changed.")
    if not hidden:
        issues.append("No feature tests were written in the test directory.")
    if c["oracle_failures"]:
        issues.append("These feature tests FAIL with the reference implementation in the clean "
                      "verifier environment:\n" + "\n".join(c["oracle_failures"][:30]))
    if c["oracle_collect_errors"]:
        issues.append("Test collection errors with the implementation applied: "
                      + ", ".join(c["oracle_collect_errors"]))
    if c["regressions"]:
        issues.append("The implementation breaks existing tests that passed before:\n"
                      + "\n".join(c["regressions"][:30]))
    hidden_flaky = [f for f in c["flaky"] if f["test"].split("::")[0] in hidden]
    if hidden_flaky:
        issues.append("These feature tests are non-deterministic across repeated runs:\n"
                      + "\n".join(f["test"] for f in hidden_flaky[:30]))
    # flaky pre-existing tests are simply excluded from pass_to_pass (reported in validation.json)
    if len(c["fail_to_pass"]) < MIN_F2P:
        issues.append(f"Only {len(c['fail_to_pass'])} feature tests fail without the feature and "
                      f"pass with it; at least {MIN_F2P} are required.")
    if c["passes_without_feature"]:
        issues.append("These new tests already pass WITHOUT the feature, so they do not test it "
                      "(fine only for checking that existing defaults are unchanged):\n"
                      + "\n".join(c["passes_without_feature"][:30]))
    blocking = [i for i in issues if not i.startswith("These new tests already pass")]
    result = {**c, "issues": issues, "ok": not blocking,
              "counts": {"fail_to_pass": len(c["fail_to_pass"]), "pass_to_pass": len(c["pass_to_pass"]),
                         "base_runs": BASE_RUNS, "oracle_runs": ORACLE_RUNS},
              "base_rewards": [r.get("reward") for r in base_runs],
              "oracle_rewards": [r.get("reward") for r in oracle_runs]}
    write_json(work / "validation.json", {k: v for k, v in result.items()})
    return result


def matrix_check(image: VerifierImage, bundle: Path, solution: str) -> dict:
    """Final local nop/oracle matrix with the real fail_to_pass/pass_to_pass lists."""
    with ThreadPoolExecutor(max_workers=2) as ex:
        nop_f = ex.submit(image.grade, bundle, None)
        orc_f = ex.submit(image.grade, bundle, solution)
        nop, orc = nop_f.result(), orc_f.result()
    return {"nop_reward": nop.get("reward"), "oracle_reward": orc.get("reward"),
            "ok": nop.get("reward") == 0.0 and orc.get("reward") == 1.0}
