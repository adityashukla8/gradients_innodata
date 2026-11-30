"""Command line interface.

  taskforge run      --profile profiles/click.toml --tasks 5      full factory run
  taskforge harbor   runs/<id>/dataset                            Harbor nop/oracle matrix
  taskforge solve    runs/<id>/dataset --models haiku,sonnet,opus blind-solve difficulty evaluation
  taskforge report   runs/<id>                                    variation + validation report
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def cmd_run(a):
    from .pipeline import Factory
    from .profile import load_profile
    run_id = a.run_id or datetime.now().strftime("%Y%m%d-%H%M%S")
    f = Factory(load_profile(a.profile), ROOT, run_id, model=a.model, workers=a.workers, seed=a.seed)
    summary = f.run(a.tasks, a.candidates)
    print(json.dumps({k: summary[k] for k in ("run_id", "accepted", "llm_calls", "llm_cost_usd")}, indent=2))
    if a.harbor:
        from .harbor_runner import validation_matrix
        m = validation_matrix(f.run_dir / "dataset", f.run_dir / "harbor", attempts=a.attempts)
        print(json.dumps([{k: r[k] for k in ("task", "nop_rewards", "oracle_rewards", "pass")}
                          for r in m["rows"]], indent=2))
    from .report import build_report
    print(build_report(f.run_dir))


def cmd_harbor(a):
    from .harbor_runner import validation_matrix
    dataset = Path(a.dataset).resolve()
    out = Path(a.out).resolve() if a.out else dataset.parent / "harbor"
    m = validation_matrix(dataset, out, attempts=a.attempts, concurrent=a.concurrent)
    for r in m["rows"]:
        print(f"{'PASS' if r['pass'] else 'FAIL'}  {r['task']}: nop={r['nop_rewards']} oracle={r['oracle_rewards']}")
    print("ALL PASS" if m["all_pass"] else "SOME TASKS FAILED")
    sys.exit(0 if m["all_pass"] else 1)


def cmd_solve(a):
    from .profile import load_profile
    from .solve import evaluate
    dataset = Path(a.dataset).resolve()
    out = Path(a.out).resolve() if a.out else dataset.parent / "solve_eval"
    rep = evaluate(load_profile(a.profile), ROOT, dataset, a.models.split(","), out, a.workers)
    for r in rep["results"]:
        print(f"{r['task']:<48} {r['model']:<8} reward={r['reward']} f2p={r['f2p_passed']}/{r['f2p_total']}")
    print(json.dumps(rep["by_model"], indent=2))


def cmd_report(a):
    from .report import build_report
    print(build_report(Path(a.run_dir).resolve()))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="taskforge", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="generate a dataset of validated tasks")
    r.add_argument("--profile", default=str(ROOT / "profiles" / "click.toml"))
    r.add_argument("--tasks", type=int, default=5, help="number of accepted tasks to produce")
    r.add_argument("--candidates", type=int, default=14, help="feature ideas to propose")
    r.add_argument("--workers", type=int, default=3, help="candidates built in parallel")
    r.add_argument("--model", default=None, help="Claude model (default: the CLI's default)")
    r.add_argument("--run-id", default=None)
    r.add_argument("--seed", type=int, default=0)
    r.add_argument("--harbor", action="store_true", help="also run Harbor nop/oracle at the end")
    r.add_argument("--attempts", type=int, default=1)
    r.set_defaults(fn=cmd_run)
    h = sub.add_parser("harbor", help="run Harbor nop + oracle over a dataset directory")
    h.add_argument("dataset")
    h.add_argument("--out", default=None)
    h.add_argument("--attempts", "-k", type=int, default=1)
    h.add_argument("--concurrent", "-n", type=int, default=4)
    h.set_defaults(fn=cmd_harbor)
    s = sub.add_parser("solve", help="blind-solve tasks with agents that see only instruction.md")
    s.add_argument("dataset")
    s.add_argument("--profile", default=str(ROOT / "profiles" / "click.toml"))
    s.add_argument("--models", default="haiku,sonnet,opus")
    s.add_argument("--workers", type=int, default=3)
    s.add_argument("--out", default=None)
    s.set_defaults(fn=cmd_solve)
    rp = sub.add_parser("report", help="write the run report")
    rp.add_argument("run_dir")
    rp.set_defaults(fn=cmd_report)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
