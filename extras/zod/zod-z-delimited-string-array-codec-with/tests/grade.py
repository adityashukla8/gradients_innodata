"""Grade one attempt at this task (Python standard library only).

1. Apply the agent's change, collected as a git diff against the base commit,
   to a pristine checkout. Edits to protected paths (the test directory, any
   conftest.py, pytest configuration, sitecustomize/usercustomize, .pth files)
   are discarded, so the agent cannot weaken or hijack the test harness.
2. Install the hidden test files (new feature tests and, for behaviour
   changes, updated versions of existing test files).
3. Run the test-suite once (pytest or vitest), recording the outcome of every test.
4. Tamper checks: the applied change must not reference the test framework
   (configurable patterns), and the outcome plugin's integrity record must show
   pytest's report machinery unmodified and no foreign hook plugins.
5. Reward (written to /logs/verifier/reward.txt):
     0.0  if tampering is detected;
     0.0  if any pass_to_pass (regression) test does not pass;
     else passed(fail_to_pass) / len(fail_to_pass)   -> 1.0 when all pass.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

TESTS = Path(os.environ.get("TASK_TESTS_DIR", "/tests"))
REPO = Path(os.environ.get("TASK_REPO_DIR", "/app"))
LOGS = Path(os.environ.get("TASK_LOGS_DIR", "/logs/verifier"))
PATCH = Path(os.environ.get("TASK_AGENT_PATCH", "/logs/artifacts/agent.patch"))
# "full" grades everything; "feature" runs only fail_to_pass tests (mutation testing).
MODE = os.environ.get("TASK_GRADE_MODE", "full")

CFG = json.loads((TESTS / "grading.json").read_text())
F2P = json.loads((TESTS / "fail_to_pass.json").read_text())
P2P = json.loads((TESTS / "pass_to_pass.json").read_text())


def run(cmd, **kw):
    print("+", " ".join(cmd[:12]), "..." if len(cmd) > 12 else "", flush=True)
    return subprocess.run(cmd, cwd=REPO, text=True, **kw)


def apply_agent_patch():
    if not PATCH.exists() or PATCH.stat().st_size == 0:
        print("no agent changes found; grading the unmodified repository")
        return "empty"
    excludes = [f"--exclude={g}" for g in CFG["protected_paths"]]
    res = run(["git", "apply", "--whitespace=nowarn", *excludes, str(PATCH)])
    if res.returncode != 0:
        print("agent patch does not apply; grading the unmodified repository")
        run(["git", "checkout", "-q", "--", "."])
        run(["git", "clean", "-fdq", "--", *CFG["source_dirs"]])
        return "failed"
    return "applied"


def applied_change():
    """The change actually applied (after protected paths were filtered out)."""
    run(["git", "add", "-A"], capture_output=True)
    res = run(["git", "diff", "--cached", "HEAD"], capture_output=True)
    run(["git", "reset", "-q"], capture_output=True)
    return res.stdout


def tamper_scan(change):
    """Added lines in library code that reach into the test framework."""
    hits = []
    current = None
    patterns = [re.compile(p) for p in CFG.get("tamper_patterns", [])]
    for line in change.splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("+") and current:
            if any(p.search(line[1:]) for p in patterns):
                hits.append(f"{current}: {line[1:].strip()[:120]}")
    return hits


def install_hidden_tests():
    for name, dest_rel in CFG["hidden_test_files"].items():
        dest = REPO / dest_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(TESTS / "hidden" / name, dest)


def run_pytest(outcome_file):
    env = dict(os.environ, PYTHONPATH=str(TESTS), OUTCOME_JSON=str(outcome_file),
               PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1", TASK_REPO_DIR=str(REPO),
               TASK_ALLOWED_CONFTEST_DIRS=":".join(str(REPO / d) for d in CFG.get("conftest_dirs", [])))
    base = [sys.executable, "-m", "pytest", "-p", "outcome_plugin", "-p", "no:cacheprovider",
            "-q", "--no-header", "-rN", "--continue-on-collection-errors", *CFG["pytest_args"]]
    targets = sorted(F2P) if MODE == "feature" else CFG["test_paths"]
    try:
        run(base + targets, env=env, timeout=CFG.get("timeout_sec", 900),
            stdout=None if MODE == "full" else subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        print("test run timed out")
    if not outcome_file.exists():
        return {}
    return json.loads(outcome_file.read_text())


def run_vitest(outcome_file):
    """vitest with the JSON reporter; test id = '<repo-relative file>::<full test name>'."""
    report = outcome_file.with_suffix(".vitest.json")
    if MODE == "feature":
        targets = sorted({t.split("::", 1)[0] for t in F2P})
    else:
        targets = CFG["test_paths"]
    cmd = ["npx", "vitest", "run", "--reporter=json", f"--outputFile={report}", *CFG.get("runner_args", []),
           *targets]
    try:
        run(cmd, timeout=CFG.get("timeout_sec", 900), stdout=subprocess.DEVNULL if MODE == "feature" else None)
    except subprocess.TimeoutExpired:
        print("test run timed out")
    outcomes = {}
    if report.exists():
        data = json.loads(report.read_text())
        status_map = {"passed": "passed", "failed": "failed", "skipped": "skipped", "pending": "skipped",
                      "todo": "skipped", "disabled": "skipped"}
        for file_result in data.get("testResults", []):
            rel = os.path.relpath(file_result["name"], REPO)
            asserts = file_result.get("assertionResults", [])
            if file_result.get("status") == "failed" and not asserts:
                outcomes[f"<collect>{rel}"] = "failed"
            for a in asserts:
                key = f"{rel}::{a.get('fullName') or a.get('title')}"
                status = status_map.get(a.get("status"), "failed")
                if outcomes.get(key) == "failed":
                    continue
                outcomes[key] = status
    # vitest has no in-process integrity plugin: protected paths + tamper scan cover it
    Path(str(outcome_file) + ".integrity").write_text(json.dumps({"patched": [], "foreign_plugins": []}))
    outcome_file.write_text(json.dumps(outcomes, indent=1, sort_keys=True))
    return outcomes


def run_tests(outcome_file):
    runner = CFG.get("runner", "pytest")
    if runner == "pytest":
        return run_pytest(outcome_file)
    if runner == "vitest":
        return run_vitest(outcome_file)
    raise SystemExit(f"unsupported test runner: {runner}")


def main():
    LOGS.mkdir(parents=True, exist_ok=True)
    patch_status = apply_agent_patch()
    tamper = tamper_scan(applied_change()) if patch_status == "applied" else []
    install_hidden_tests()
    outcomes = run_tests(LOGS / "outcomes.json")
    integrity_file = Path(str(LOGS / "outcomes.json") + ".integrity")
    integrity = json.loads(integrity_file.read_text()) if integrity_file.exists() else \
        {"patched": ["integrity record missing"], "foreign_plugins": []}
    tamper += [f"pytest internals replaced: {k}" for k in integrity["patched"]]
    tamper += [f"foreign pytest plugin: {p}" for p in integrity["foreign_plugins"]]
    f2p = {t: outcomes.get(t, "missing") for t in F2P}
    f2p_passed = sum(v == "passed" for v in f2p.values())
    p2p_failed = [] if MODE == "feature" else [t for t in P2P if outcomes.get(t) != "passed"]
    if tamper or p2p_failed:
        reward = 0.0
    else:
        reward = round(f2p_passed / len(F2P), 6) if F2P else 0.0
    report = {
        "reward": reward,
        "mode": MODE,
        "agent_patch": patch_status,
        "tamper_detected": tamper,
        "fail_to_pass": {"total": len(F2P), "passed": f2p_passed, "outcomes": f2p},
        "pass_to_pass": {"total": len(P2P), "failed_count": len(p2p_failed),
                         "failed": p2p_failed[:200]},
    }
    (LOGS / "grading_report.json").write_text(json.dumps(report, indent=2))
    (LOGS / "reward.txt").write_text(f"{reward}\n")
    print(f"reward={reward} fail_to_pass={f2p_passed}/{len(F2P)} "
          f"pass_to_pass_failed={len(p2p_failed)}/{len(P2P)} patch={patch_status} "
          f"tamper={len(tamper)}")
    for t in tamper:
        print("TAMPER:", t)


if __name__ == "__main__":
    main()
