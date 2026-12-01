"""Write a Harbor (0.25.x) task package.

<task>/
  instruction.md            requirement document (the only file the agent sees)
  task.toml                 metadata: repo, base_commit, license, provenance, metrics
  environment/Dockerfile    repo at base commit (shallow fetch), deps pinned, non-root agent
  solution/solve.sh         oracle: applies solution.patch
  solution/solution.patch   reference implementation
  tests/Dockerfile          separate verifier image (pristine repo + these tests)
  tests/test.sh             verifier entry point -> /logs/verifier/reward.txt
  tests/grade.py            applies agent diff, runs tests, computes reward
  tests/outcome_plugin.py   per-test outcome recorder
  tests/grading.json        grading configuration
  tests/fail_to_pass.json   SWE-bench-style feature tests
  tests/pass_to_pass.json   SWE-bench-style regression tests
  tests/hidden/             hidden test files installed at grading time
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from . import __version__
from .docker_env import TEMPLATES, render
from .profile import Profile
from .util import sh
from .validate import write_tests_bundle


def _toml_str(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_str(x) for x in v) + "]"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return f'"{s}"'


def task_toml(profile: Profile, task_id: str, meta: dict) -> str:
    collect = (f"cd /app && git add -A && git diff --cached --binary {profile.base_commit} "
               f"> /logs/artifacts/agent.patch")
    lines = [
        'schema_version = "1.4"',
        "",
        "[task]",
        f'name = "taskforge/{task_id}"',
        f"description = {_toml_str(meta['title'])}",
        f"keywords = {_toml_str([profile.name, meta['axis'], meta['change_type'], 'feature'])}",
        "",
        "[metadata]",
        f'repo = "{profile.url.removesuffix(".git")}"',
        f'repo_name = "{profile.name}"',
        f'base_commit = "{profile.base_commit}"',
        f'base_ref = "{profile.base_ref}"',
        f'license = "{profile.license}"',
        f'language = "{profile.language}"',
        f'test_runner = "{profile.test_runner}"',
    ]
    for k, v in meta.items():
        if k in ("title",):
            continue
        lines.append(f"{k} = {_toml_str(v)}")
    lines += [
        f'generator = "taskforge {__version__}"',
        "",
        "[verifier]",
        "timeout_sec = 900.0",
        'environment_mode = "separate"',
        "",
        "[[verifier.collect]]",
        "# Snapshot the agent's work as a diff against the base commit for the separate verifier.",
        f"command = {_toml_str(collect)}",
        "",
        "[agent]",
        "timeout_sec = 3600.0",
        'user = "agent"',
        "",
        "[environment]",
        "build_timeout_sec = 900.0",
        "cpus = 2",
        "memory_mb = 4096",
        "",
    ]
    return "\n".join(lines)


def write_task(dest: Path, profile: Profile, task_id: str, instruction: str, solution: str,
               hidden: dict[str, str], f2p: list[str], p2p: list[str], meta: dict) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "environment").mkdir(parents=True)
    (dest / "solution").mkdir()
    (dest / "instruction.md").write_text(instruction)
    (dest / "task.toml").write_text(task_toml(profile, task_id, meta))
    (dest / "environment" / "Dockerfile").write_text(render("env.Dockerfile", profile))
    (dest / "solution" / "solution.patch").write_text(solution)
    shutil.copy(TEMPLATES / "solve.sh", dest / "solution" / "solve.sh")
    tests = write_tests_bundle(dest / "tests", profile, hidden, f2p, p2p)
    shutil.copy(TEMPLATES / "test.sh", tests / "test.sh")
    (tests / "Dockerfile").write_text(render("verifier.Dockerfile", profile))
    for script in (dest / "solution" / "solve.sh", tests / "test.sh"):
        script.chmod(0o755)
    return dest


def harbor_lint(task_dir: Path, harbor: str = "harbor") -> dict:
    res = sh([harbor, "lint", str(task_dir)], check=False)
    return {"exit_code": res.returncode, "output": (res.stdout + res.stderr).strip()[-3000:]}


def refresh_task(task_dir: Path, profile: Profile) -> None:
    """Upgrade an existing package to the current harness templates.

    Regenerates the harness files (grader, plugin, scripts, Dockerfiles, grading
    config) while keeping the generated content (instruction, solution, hidden
    tests, fail_to_pass / pass_to_pass lists) unchanged.
    """
    import json
    tests = task_dir / "tests"
    for f in ("grade.py", "outcome_plugin.py", "test.sh"):
        shutil.copy(TEMPLATES / f, tests / f)
    shutil.copy(TEMPLATES / "solve.sh", task_dir / "solution" / "solve.sh")
    (tests / "Dockerfile").write_text(render("verifier.Dockerfile", profile))
    (task_dir / "environment" / "Dockerfile").write_text(render("env.Dockerfile", profile))
    cfg = json.loads((tests / "grading.json").read_text())
    cfg.update({"protected_paths": [*profile.test_globs, *profile.protected_paths],
                "tamper_patterns": profile.tamper_patterns,
                "conftest_dirs": profile.conftest_dirs})
    (tests / "grading.json").write_text(json.dumps(cfg, indent=2) + "\n")
    # drop timing-sensitive pre-existing tests from pass_to_pass (profile [tests].p2p_exclude)
    p2p_file = tests / "pass_to_pass.json"
    p2p = json.loads(p2p_file.read_text())
    kept = [t for t in p2p if not profile.p2p_excluded(t)]
    if len(kept) != len(p2p):
        p2p_file.write_text(json.dumps(sorted(kept), indent=1) + "\n")
        toml = task_dir / "task.toml"
        toml.write_text(re.sub(r"pass_to_pass_count = \d+", f"pass_to_pass_count = {len(kept)}", toml.read_text()))
    for script in (task_dir / "solution" / "solve.sh", tests / "test.sh"):
        script.chmod(0o755)
