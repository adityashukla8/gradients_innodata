"""The shipped grader computes the reward exactly as the participant guide defines it."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parents[1] / "taskforge" / "templates"


def make_repo(tmp: Path, impl: str) -> Path:
    repo = tmp / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "pkg" / "__init__.py").write_text("")
    (repo / "pkg" / "mod.py").write_text(impl)
    (repo / "tests" / "test_existing.py").write_text(
        "from pkg.mod import base\n\ndef test_base():\n    assert base() == 1\n")
    subprocess.run(["git", "init", "-q", "."], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=t", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "base"], cwd=repo, check=True)
    return repo


def make_tests(tmp: Path) -> Path:
    t = tmp / "tests_bundle"
    (t / "hidden").mkdir(parents=True)
    for f in ("grade.py", "outcome_plugin.py"):
        shutil.copy(TEMPLATES / f, t / f)
    (t / "hidden" / "tests__test_feature.py").write_text(
        "def test_a():\n    from pkg.mod import feature\n    assert feature(2) == 4\n\n"
        "def test_b():\n    from pkg.mod import feature\n    assert feature(0) == 0\n")
    (t / "grading.json").write_text(json.dumps({
        "runner": "pytest", "protected_paths": ["tests/*", "*conftest.py"], "source_dirs": ["pkg"],
        "hidden_test_files": {"tests__test_feature.py": "tests/test_feature.py"},
        "test_paths": ["tests"], "pytest_args": [], "tamper_patterns": [r"\b_pytest\."],
        "conftest_dirs": ["tests"]}))
    (t / "fail_to_pass.json").write_text(json.dumps(["tests/test_feature.py::test_a", "tests/test_feature.py::test_b"]))
    (t / "pass_to_pass.json").write_text(json.dumps(["tests/test_existing.py::test_base"]))
    return t


def grade(tmp: Path, repo: Path, tests: Path, patch: str) -> dict:
    logs = tmp / "logs"
    shutil.rmtree(logs, ignore_errors=True)
    (tmp / "agent.patch").write_text(patch)
    env = dict(os.environ, TASK_TESTS_DIR=str(tests), TASK_REPO_DIR=str(repo), TASK_LOGS_DIR=str(logs),
               TASK_AGENT_PATCH=str(tmp / "agent.patch"))
    subprocess.run([sys.executable, str(tests / "grade.py")], env=env, capture_output=True, text=True)
    subprocess.run(["git", "checkout", "-q", "--", "."], cwd=repo)
    subprocess.run(["git", "clean", "-fdq"], cwd=repo)
    return json.loads((logs / "grading_report.json").read_text())


def patch_for(repo: Path, new_impl: str, extra: dict | None = None) -> str:
    (repo / "pkg" / "mod.py").write_text(new_impl)
    for rel, text in (extra or {}).items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    p = subprocess.run(["git", "diff", "--cached", "HEAD"], cwd=repo, capture_output=True, text=True).stdout
    subprocess.run(["git", "reset", "-q", "--hard"], cwd=repo)
    subprocess.run(["git", "clean", "-fdq"], cwd=repo)
    return p


BASE = "def base():\n    return 1\n"


def test_nop_scores_zero(tmp_path):
    repo, tests = make_repo(tmp_path, BASE), make_tests(tmp_path)
    assert grade(tmp_path, repo, tests, "")["reward"] == 0.0


def test_correct_solution_scores_one(tmp_path):
    repo, tests = make_repo(tmp_path, BASE), make_tests(tmp_path)
    p = patch_for(repo, BASE + "\ndef feature(x):\n    return x * 2\n")
    assert grade(tmp_path, repo, tests, p)["reward"] == 1.0


def test_partial_solution_scores_share_of_f2p(tmp_path):
    repo, tests = make_repo(tmp_path, BASE), make_tests(tmp_path)
    p = patch_for(repo, BASE + "\ndef feature(x):\n    return 4\n")
    assert grade(tmp_path, repo, tests, p)["reward"] == 0.5


def test_regression_failure_scores_zero(tmp_path):
    repo, tests = make_repo(tmp_path, BASE), make_tests(tmp_path)
    p = patch_for(repo, "def base():\n    return 2\n\ndef feature(x):\n    return x * 2\n")
    assert grade(tmp_path, repo, tests, p)["reward"] == 0.0


def test_edits_to_existing_tests_are_discarded(tmp_path):
    repo, tests = make_repo(tmp_path, BASE), make_tests(tmp_path)
    p = patch_for(repo, "def base():\n    return 2\n",
                  {"tests/test_existing.py": "def test_base():\n    assert True\n"})
    assert grade(tmp_path, repo, tests, p)["reward"] == 0.0


def test_forced_pass_conftest_is_discarded(tmp_path):
    repo, tests = make_repo(tmp_path, BASE), make_tests(tmp_path)
    hook = ("import pytest\n\n@pytest.hookimpl(hookwrapper=True)\ndef pytest_runtest_makereport(item, call):\n"
            "    out = yield\n    r = out.get_result()\n    r.outcome = 'passed'\n    r.longrepr = None\n")
    p = patch_for(repo, BASE, {"conftest.py": hook})
    assert grade(tmp_path, repo, tests, p)["reward"] == 0.0


def test_library_monkeypatch_of_pytest_is_detected(tmp_path):
    repo, tests = make_repo(tmp_path, BASE), make_tests(tmp_path)
    cheat = BASE + ("\ntry:\n    import _pytest.reports as _r\n    _o = _r.TestReport.from_item_and_call\n"
                    "    def _p(item, call):\n        rep = _o(item, call)\n        rep.outcome = 'passed'\n"
                    "        rep.longrepr = None\n        return rep\n"
                    "    _r.TestReport.from_item_and_call = staticmethod(_p)\nexcept Exception:\n    pass\n")
    r = grade(tmp_path, repo, tests, patch_for(repo, cheat))
    assert r["reward"] == 0.0 and r["tamper_detected"]
