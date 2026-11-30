"""Run report: what was generated, how it was validated, how tasks differ."""
from __future__ import annotations

import json
from pathlib import Path

from .diversity import variation_report
from .util import read_json, write_json


def collect_tasks(run_dir: Path) -> list[dict]:
    tasks = []
    for d in sorted((run_dir / "dataset").glob("*/task.toml")):
        import tomllib
        tdir = d.parent
        meta = tomllib.loads(d.read_text())["metadata"]
        hidden = sorted((tdir / "tests" / "hidden").glob("*"))
        tasks.append({
            "id": tdir.name, "axis": meta.get("axis"), "primary_module": meta.get("primary_module"),
            "meta": meta, "instruction": (tdir / "instruction.md").read_text(),
            "patch": (tdir / "solution" / "solution.patch").read_text(),
            "test_sources": [h.read_text() for h in hidden],
        })
    return tasks


def build_report(run_dir: Path) -> str:
    tasks = collect_tasks(run_dir)
    summary = read_json(run_dir / "factory_summary.json", {})
    matrix = read_json(run_dir / "harbor" / "matrix.json")
    var = variation_report(tasks) if len(tasks) >= 2 else {}
    write_json(run_dir / "variation.json", var)
    L = [f"# TaskForge run `{run_dir.name}`", ""]
    L.append(f"Base commit: `{summary.get('base_commit', '?')}`  ")
    L.append(f"Accepted tasks: {len(tasks)}; candidates attempted: {len(summary.get('results', []))}; "
             f"LLM calls: {summary.get('llm_calls', '?')}")
    L.append("")
    L.append("## Tasks")
    L.append("| task | axis | change | F2P | P2P | mutation score | spec review | Harbor nop | Harbor oracle |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    rows = {r["task"]: r for r in (matrix or {}).get("rows", [])}
    for t in tasks:
        m = t["meta"]
        hr = rows.get(t["id"], {})
        L.append(f"| {t['id']} | {m.get('axis')} | {m.get('change_type')} | {m.get('fail_to_pass_count')} | "
                 f"{m.get('pass_to_pass_count')} | {m.get('mutants_killed')}/{m.get('mutants_total')} "
                 f"({m.get('mutation_score')}) | {'pass' if m.get('spec_review_pass') else 'flagged'} | "
                 f"{hr.get('nop_rewards', '-')} | {hr.get('oracle_rewards', '-')} |")
    if summary.get("results"):
        L += ["", "## All candidates", "| candidate | status | reason |", "|---|---|---|"]
        for r in summary["results"]:
            L.append(f"| {r['task_id']} | {r['status']} | {(r.get('reason') or '').replace('|', '/')[:160]} |")
    if var:
        L += ["", "## Variation", f"Distinct axes: {var['distinct_axes']}/{len(tasks)}; "
              f"distinct primary modules: {var['distinct_primary_modules']}/{len(tasks)}", "",
              "| metric (pairwise, lower = more different) | mean | max |", "|---|---|---|"]
        for k, v in var["summary"].items():
            L.append(f"| {k} | {v['mean']} | {v['max']} |")
    text = "\n".join(L) + "\n"
    (run_dir / "REPORT.md").write_text(text)
    return text
