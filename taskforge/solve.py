"""Blind-solve evaluation: can an agent solve the task from instruction.md alone?

For each task package and each solver model, a fresh sandboxed coding agent gets
only the requirement document and the repository at the base commit. Its change
is graded by the task's own grade.py in the verifier image: exactly what Harbor
would compute. This measures
  * spec sufficiency - strong models reaching 1.0 shows the tests are derivable
                       from the instruction;
  * discrimination   - spread of rewards across models / tasks shows the tasks
                       separate stronger from weaker agents;
  * failure modes    - which fail_to_pass tests each solver misses.
"""
from __future__ import annotations

import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from string import Template

from .docker_env import VerifierImage
from .llm import ClaudeCode
from .profile import Profile
from .repo import RepoManager, diff
from .util import log, write_json

PROMPTS = Path(__file__).parent / "prompts"


def solve_one(profile: Profile, repo: RepoManager, image: VerifierImage, task_dir: Path,
              model: str, work: Path, lock) -> dict:
    out = work / task_dir.name / model
    done = out / "result.json"
    if done.exists():  # resumable: keep finished solves
        import json
        return json.loads(done.read_text())
    out.mkdir(parents=True, exist_ok=True)
    with lock:
        wt = repo.add_worktree(out / "repo")
    try:
        repo.setup_host_env(wt)
        llm = ClaudeCode(model=model, log_dir=out / "llm")
        prompt = Template((PROMPTS / "solve.md").read_text()).substitute(
            test_cmd=profile.host_test_cmd, instruction=(task_dir / "instruction.md").read_text())
        try:
            res = llm.agent(prompt, cwd=wt, tag=f"solve-{task_dir.name}-{model}",
                            extra_tools=profile.agent_commands)
            cost, turns = res.cost_usd, res.turns
        except RuntimeError as e:
            cost, turns = llm.total_cost, None
            log(f"solver error: {e}", stage="solve")
        patch = diff(wt, profile.base_commit)  # grade.py discards test-dir edits itself
        (out / "agent.patch").write_text(patch)
        r = image.grade(task_dir / "tests", patch, out_dir=out / "verifier")
        f2p = r.get("fail_to_pass", {})
        rec = {"task": task_dir.name, "model": model, "reward": r.get("reward"),
               "f2p_passed": f2p.get("passed"), "f2p_total": f2p.get("total"),
               "p2p_failed": r.get("pass_to_pass", {}).get("failed_count"),
               "missed_tests": [t for t, o in (f2p.get("outcomes") or {}).items() if o != "passed"],
               "cost_usd": round(cost, 3), "turns": turns, "patch_lines": patch.count("\n")}
        write_json(out / "result.json", rec)
        log(f"{task_dir.name} [{model}] reward={rec['reward']} f2p={rec['f2p_passed']}/{rec['f2p_total']}",
            stage="solve")
        return rec
    finally:
        repo.remove_worktree(wt)


def evaluate(profile: Profile, root: Path, dataset: Path, models: list[str], out: Path,
             workers: int = 3) -> dict:
    import threading
    repo = RepoManager(profile, root / ".cache")
    repo.ensure_clone()
    image = VerifierImage(profile)
    image.build()
    lock = threading.Lock()
    tasks = sorted(p.parent for p in dataset.glob("*/task.toml"))
    for t in tasks:
        meta = tomllib.loads((t / "task.toml").read_text())["metadata"]
        if meta["base_commit"] != profile.base_commit:
            raise ValueError(f"{t.name} was built for a different base commit")
    jobs = [(t, m) for t in tasks for m in models]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(lambda j: solve_one(profile, repo, image, j[0], j[1], out, lock), jobs))
    by_model = {}
    for m in models:
        rs = [r["reward"] or 0.0 for r in results if r["model"] == m]
        by_model[m] = {"mean_reward": round(sum(rs) / len(rs), 3) if rs else None,
                       "solved": sum(1 for x in rs if x == 1.0), "tasks": len(rs)}
    report = {"dataset": str(dataset), "models": models, "by_model": by_model, "results": results}
    write_json(out / "solve_eval.json", report)
    return report


def relabel(dataset: Path, report: dict, weak: str, strong: str, profile) -> list[dict]:
    """Rewrite each task's probe rewards and difficulty label from a blind-solve report."""
    from .package import task_toml
    changes = []
    for task_dir in sorted(p.parent for p in dataset.glob("*/task.toml")):
        res = {r["model"]: r for r in report["results"] if r["task"] == task_dir.name}
        if weak not in res or strong not in res:
            continue
        data = tomllib.loads((task_dir / "task.toml").read_text())
        meta = dict(data["metadata"])
        for k in ("repo", "repo_name", "base_commit", "base_ref", "license", "language", "test_runner",
                  "generator"):
            meta.pop(k, None)
        w, s = res[weak]["reward"], res[strong]["reward"]
        label = "easy" if w == 1.0 else ("medium" if s == 1.0 else "hard-or-underspecified")
        # keep the ideation-time guess separate from the measured label
        meta.setdefault("difficulty_proposed", meta.get("difficulty", "unknown"))
        meta.update(probe_weak_model=weak, probe_weak_reward=w, probe_strong_model=strong,
                    probe_strong_reward=s, difficulty=label)
        meta["title"] = data.get("task", {}).get("description", task_dir.name)
        (task_dir / "task.toml").write_text(task_toml(profile, task_dir.name, meta))
        changes.append({"task": task_dir.name, "weak": w, "strong": s, "difficulty": label})
    return changes
