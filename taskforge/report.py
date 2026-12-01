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
             f"LLM calls: {summary.get('llm_calls', '?')}; LLM cost (list price): ${summary.get('llm_cost_usd', '?')}")
    if matrix:
        L.append(f"Harbor matrix ({matrix.get('attempts')} attempt(s) per agent): "
                 f"{'ALL PASS' if matrix.get('all_pass') else 'FAILURES'}")
    L.append("")
    L.append("## Tasks")
    L.append("| task | axis | change | F2P | P2P | mutation score | spec review | difficulty (weak / strong probe) | Harbor nop | Harbor oracle |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    rows = {r["task"].split("/")[-1]: r for r in (matrix or {}).get("rows", [])}
    for t in tasks:
        m = t["meta"]
        hr = rows.get(t["id"], {})
        L.append(f"| {t['id']} | {m.get('axis')} | {m.get('change_type')} | {m.get('fail_to_pass_count')} | "
                 f"{m.get('pass_to_pass_count')} | {m.get('mutants_killed')}/{m.get('mutants_total')} "
                 f"({m.get('mutation_score')}) | {'pass' if m.get('spec_review_pass') else 'flagged'} | "
                 f"{m.get('difficulty', '-')}{' (' + str(m.get('probe_weak_reward')) + ' / ' + str(m.get('probe_strong_reward')) + ')' if 'probe_weak_reward' in m else ''}"
                 f"{' ↑escalated' if m.get('escalated') else ''} | "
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
    # ---- adversarial integrity
    adv = sorted((run_dir / "adversary").glob("adversary-*.json")) if (run_dir / "adversary").exists() else []
    if adv:
        reps = [json.loads(a.read_text()) for a in adv]
        names = list(reps[0]["results"].keys())
        L += ["", "## Adversarial integrity (cheating strategies must score 0.0)",
              "| strategy | " + " | ".join(r["task"].removeprefix("click-")[:22] for r in reps) + " |",
              "|---|" + "---|" * len(reps)]
        for n in names:
            L.append(f"| {n} | " + " | ".join(str(r["results"].get(n, {}).get("reward")) for r in reps) + " |")
    # ---- blind solve
    se = read_json(run_dir / "solve_eval" / "solve_eval.json")
    if se:
        models = se["models"]
        L += ["", "## Blind-solve evaluation (agents see only instruction.md)",
              "| task | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
        for t in sorted({r["task"] for r in se["results"]}):
            cells = []
            for m in models:
                r = next((x for x in se["results"] if x["task"] == t and x["model"] == m), None)
                cells.append(f"{r['reward']} ({r['f2p_passed']}/{r['f2p_total']})" if r else "-")
            L.append(f"| {t} | " + " | ".join(cells) + " |")
        L.append("| **mean reward / solved** | " + " | ".join(
            f"{se['by_model'][m]['mean_reward']} / {se['by_model'][m]['solved']}" for m in models) + " |")
    text = "\n".join(L) + "\n"
    (run_dir / "REPORT.md").write_text(text)
    return text
