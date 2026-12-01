"""Run Harbor's validation matrix (nop + oracle) over a dataset of task packages."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from .util import log, sh, write_json


def harbor_bin() -> str:
    local = Path(__file__).resolve().parents[1] / ".venv" / "bin" / "harbor"
    return str(local) if local.exists() else (shutil.which("harbor") or "harbor")


def run_agent(dataset: Path, agent: str, out: Path, attempts: int = 1, concurrent: int = 4,
              timeout: int = 7200) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    before = {p.name for p in out.iterdir()}
    cmd = [harbor_bin(), "run", "-p", str(dataset), "-a", agent, "-k", str(attempts),
           "-n", str(concurrent), "-o", str(out), "--no-delete", "-y"]
    cpus = os.environ.get("TASKFORGE_HARBOR_CPUS")  # cap each container on a shared machine
    if cpus:
        cfg = out / "cpu_override.json"
        cfg.write_text(json.dumps({"environment": {"override_cpus": float(cpus)}}))
        cmd += ["-c", str(cfg)]
    log(" ".join(cmd), stage="harbor")
    res = sh(cmd, check=False, timeout=timeout)
    (out / f"{agent}-stdout.txt").write_text(res.stdout[-20000:] + "\n" + res.stderr[-20000:])
    new_jobs = sorted(p for p in out.iterdir() if p.is_dir() and p.name not in before)
    job = new_jobs[-1] if new_jobs else None
    trials = []
    if job:
        for rj in sorted(job.glob("*/result.json")):
            r = json.loads(rj.read_text())
            rewards = (r.get("verifier_result") or {}).get("rewards") or {}
            grading = rj.parent / "verifier" / "grading_report.json"
            g = json.loads(grading.read_text()) if grading.exists() else {}
            trials.append({
                "task": r.get("task_name"), "trial": r.get("trial_name"),
                "reward": rewards.get("reward"),
                "exception": (r.get("exception_info") or {}).get("exception_type")
                if r.get("exception_info") else None,
                "fail_to_pass": f"{g.get('fail_to_pass', {}).get('passed')}/{g.get('fail_to_pass', {}).get('total')}",
                "pass_to_pass_failed": g.get("pass_to_pass", {}).get("failed_count"),
                "trial_dir": str(rj.parent),
            })
    return {"agent": agent, "job_dir": str(job) if job else None, "exit_code": res.returncode,
            "trials": trials}


def validation_matrix(dataset: Path, out: Path, attempts: int = 1, concurrent: int = 4) -> dict:
    nop = run_agent(dataset, "nop", out / "nop", attempts, concurrent)
    oracle = run_agent(dataset, "oracle", out / "oracle", attempts, concurrent)
    tasks = sorted({t["task"] for t in nop["trials"] + oracle["trials"]})
    rows = []
    for name in tasks:
        n = [t["reward"] for t in nop["trials"] if t["task"] == name]
        o = [t["reward"] for t in oracle["trials"] if t["task"] == name]
        rows.append({"task": name, "nop_rewards": n, "oracle_rewards": o,
                     "pass": bool(n) and bool(o) and all(x == 0.0 for x in n) and all(x == 1.0 for x in o)})
    matrix = {"dataset": str(dataset), "attempts": attempts, "rows": rows,
              "all_pass": bool(rows) and all(r["pass"] for r in rows),
              "nop": nop, "oracle": oracle}
    write_json(out / "matrix.json", matrix)
    return matrix
