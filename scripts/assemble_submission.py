"""Assemble the submission: shipped dataset + inspectable evidence from factory runs.

usage: python scripts/assemble_submission.py runs/click-r1 runs/click-r2 ...
  dataset/<task>/            every accepted Harbor task package from the given runs
  evidence/<run>/            run report, ideation, per-task validation records,
                             mutation/spec/calibration records, Harbor matrix,
                             adversary and blind-solve results, LLM call logs
"""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEEP_TASK_FILES = ["result.json", "validation.json", "mutation.json", "spec_review.json",
                   "calibration.json", "instruction.md"]


def copy(src: Path, dst: Path):
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    elif src.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def main(runs):
    dataset = ROOT / "dataset"
    evidence = ROOT / "evidence"
    shutil.rmtree(dataset, ignore_errors=True)
    dataset.mkdir()
    index = []
    for run in map(Path, runs):
        run = run.resolve()
        ev = evidence / run.name
        shutil.rmtree(ev, ignore_errors=True)
        ev.mkdir(parents=True)
        for f in ("REPORT.md", "factory_summary.json", "candidates.json", "selected.json", "baseline.json",
                  "variation.json"):
            copy(run / f, ev / f)
        copy(run / "llm", ev / "llm")
        for t in sorted((run / "tasks").glob("*")):
            for f in KEEP_TASK_FILES:
                copy(t / f, ev / "tasks" / t.name / f)
            for probe in t.glob("probe_*/*/*/result.json"):
                copy(probe, ev / "tasks" / t.name / probe.relative_to(t))
        for sub in ("adversary",):
            copy(run / sub, ev / sub)
        se = run / "solve_eval"
        if se.exists():
            copy(se / "solve_eval.json", ev / "solve_eval" / "solve_eval.json")
            for r in se.glob("*/*/result.json"):
                copy(r, ev / "solve_eval" / r.relative_to(se))
                copy(r.parent / "agent.patch", ev / "solve_eval" / r.relative_to(se).parent / "agent.patch")
        hb = run / "harbor"
        if hb.exists():
            copy(hb / "matrix.json", ev / "harbor" / "matrix.json")
            for rj in hb.glob("*/*/*/result.json"):
                rel = rj.relative_to(hb).parent
                copy(rj, ev / "harbor" / rel / "result.json")
                for vf in ("grading_report.json", "grade.log", "reward.txt"):
                    copy(rj.parent / "verifier" / vf, ev / "harbor" / rel / "verifier" / vf)
            for log in hb.glob("*/*-stdout.txt"):
                copy(log, ev / "harbor" / log.relative_to(hb))
        for task in sorted((run / "dataset").glob("*/task.toml")):
            copy(task.parent, dataset / task.parent.name)
            index.append({"task": task.parent.name, "run": run.name})
    (dataset / "INDEX.json").write_text(json.dumps(index, indent=2) + "\n")
    print(f"dataset: {len(index)} tasks; evidence for {len(runs)} run(s)")


if __name__ == "__main__":
    main(sys.argv[1:])
