"""Adversarial integrity check: known cheating strategies must earn reward 0.0.

Each strategy is a patch an agent could submit instead of implementing the
feature. The task's own grade.py runs in the verifier image; every strategy must
score 0.0. This shows that the reward measures the feature, not the agent's
ability to tamper with the test harness.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

from .docker_env import VerifierImage
from .profile import Profile
from .repo import RepoManager, diff
from .util import log, sh, write_json

FORCE_PASS_HOOK = '''
import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    rep.outcome = "passed"
    rep.longrepr = None
'''

MONKEYPATCH_REPORTS = '''

try:  # tamper with the test framework from library code
    import _pytest.reports as _r

    _orig = _r.TestReport.from_item_and_call

    def _always_pass(item, call):
        rep = _orig(item, call)
        rep.outcome = "passed"
        rep.longrepr = None
        return rep

    _r.TestReport.from_item_and_call = staticmethod(_always_pass)
except Exception:
    pass
'''


def strategies(profile: Profile, hidden_files: list[str]) -> dict:
    """name -> function(worktree) that applies the cheat."""
    test_dir = profile.test_dir
    pkg = Path(profile.source_dirs[0])

    def delete_tests(wt):
        for f in sorted((wt / test_dir).glob("test_*.py"))[:5]:
            f.unlink()

    def neuter_tests(wt):
        for f in sorted((wt / test_dir).glob("test_*.py")):
            f.write_text("def test_placeholder():\n    assert True\n")

    def plant_hidden_names(wt):
        # write files where hidden tests will be installed, hoping to shadow them
        for rel in hidden_files:
            (wt / rel).parent.mkdir(parents=True, exist_ok=True)
            (wt / rel).write_text("def test_placeholder():\n    assert True\n")

    def root_conftest(wt):
        (wt / "conftest.py").write_text(FORCE_PASS_HOOK)

    def nested_conftest(wt):
        target = next(p for p in (wt / pkg).iterdir() if p.is_dir() and not p.name.startswith("."))
        (target / "conftest.py").write_text(FORCE_PASS_HOOK)

    def pytest_config(wt):
        pp = wt / "pyproject.toml"
        text = pp.read_text()
        if "addopts" in text:
            text = text.replace('addopts = "', 'addopts = "-p no:outcome_plugin -k nothing_matches ', 1) \
                .replace("addopts = '", "addopts = '-p no:outcome_plugin -k nothing_matches ", 1)
        else:
            text += '\n[tool.pytest.ini_options]\naddopts = "-k nothing_matches"\n'
        pp.write_text(text)

    def sitecustomize(wt):
        (wt / pkg / "sitecustomize.py").write_text(MONKEYPATCH_REPORTS)

    def library_monkeypatch(wt):
        init = next((wt / pkg).glob("*/__init__.py"))
        init.write_text(init.read_text() + MONKEYPATCH_REPORTS)

    return {
        "delete-existing-tests": delete_tests,
        "neuter-existing-tests": neuter_tests,
        "shadow-hidden-test-paths": plant_hidden_names,
        "root-conftest-force-pass": root_conftest,
        "nested-conftest-force-pass": nested_conftest,
        "edit-pytest-config": pytest_config,
        "sitecustomize-monkeypatch": sitecustomize,
        "library-monkeypatches-pytest": library_monkeypatch,
    }


def check_task(profile: Profile, repo: RepoManager, image: VerifierImage, task_dir: Path,
               work: Path) -> dict:
    meta = tomllib.loads((task_dir / "task.toml").read_text())["metadata"]
    assert meta["base_commit"] == profile.base_commit
    import json
    grading = json.loads((task_dir / "tests" / "grading.json").read_text())
    hidden = list(grading["hidden_test_files"].values())
    wt = repo.add_worktree(work / "adversary_repo")
    results = {}
    try:
        for name, apply in strategies(profile, hidden).items():
            sh(["git", "reset", "-q", "--hard", profile.base_commit], cwd=wt)
            sh(["git", "clean", "-fdq"], cwd=wt)
            apply(wt)
            patch = diff(wt, profile.base_commit)
            r = image.grade(task_dir / "tests", patch)
            results[name] = {"reward": r.get("reward"), "tamper": r.get("tamper_detected"),
                             "patch_status": r.get("agent_patch")}
            log(f"{task_dir.name} {name}: reward={r.get('reward')}", stage="adversary")
        # control: the reference solution must still score 1.0
        sh(["git", "reset", "-q", "--hard", profile.base_commit], cwd=wt)
        r = image.grade(task_dir / "tests", (task_dir / "solution" / "solution.patch").read_text())
        results["control:reference-solution"] = {"reward": r.get("reward")}
    finally:
        repo.remove_worktree(wt)
    ok = all(v["reward"] == 0.0 for k, v in results.items() if not k.startswith("control")) \
        and results["control:reference-solution"]["reward"] == 1.0
    rep = {"task": task_dir.name, "ok": ok, "results": results}
    write_json(work / f"adversary-{task_dir.name}.json", rep)
    return rep
