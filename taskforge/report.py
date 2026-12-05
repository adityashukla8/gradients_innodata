"""Run report: what was generated, how it was validated, how tasks differ."""
from __future__ import annotations

import json
from pathlib import Path

from .diversity import variation_report
from .util import read_json, write_json


def collect_tasks(run_dir: Path, dataset: Path | None = None) -> list[dict]:
    tasks = []
    for d in sorted((dataset or run_dir / "dataset").glob("*/task.toml")):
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


def llm_usage(run_dir: Path) -> dict:
    """LLM calls and list-price cost, totalled from the per-call logs on disk.

    The logs survive interruptions, so a resumed run is counted in full (in-memory
    counters only see the calls of the last process). Factory calls live in <run>/llm/;
    blind-solver probes (calibration) keep their own logs under <run>/tasks/**/llm/.
    """
    def total(files):
        calls, cost, models = 0, 0.0, {}
        for f in files:
            rec = read_json(f, {})
            calls += 1
            cost += rec.get("cost_usd") or 0.0
            m = rec.get("model", "?")
            models[m] = models.get(m, 0) + 1
        return {"calls": calls, "cost_usd": round(cost, 2), "models": models}

    factory = sorted((run_dir / "llm").glob("*.json")) if (run_dir / "llm").exists() else []
    solvers = sorted((run_dir / "tasks").rglob("llm/*.json")) if (run_dir / "tasks").exists() else []
    return {"factory": total(factory), "solvers": total(solvers)}


def build_report(run_dir: Path) -> str:
    tasks = collect_tasks(run_dir)
    summary = read_json(run_dir / "factory_summary.json", {})
    usage = llm_usage(run_dir)
    if usage["factory"]["calls"]:  # the logs are authoritative (they survive a resume)
        summary = dict(summary, llm_calls=usage["factory"]["calls"], llm_cost_usd=usage["factory"]["cost_usd"])
    matrix = read_json(run_dir / "harbor" / "matrix.json")
    var = variation_report(tasks) if len(tasks) >= 2 else {}
    write_json(run_dir / "variation.json", var)
    L = [f"# TaskForge run `{run_dir.name}`", ""]
    L.append(f"Base commit: `{summary.get('base_commit', '?')}`  ")
    L.append(f"Accepted tasks: {len(tasks)}; candidates attempted: {len(summary.get('results', []))}; "
             f"LLM calls: {summary.get('llm_calls', '?')}; LLM cost (list price): ${summary.get('llm_cost_usd', '?')}"
             + (f"; blind-solver probes: {usage['solvers']['calls']} calls, ${usage['solvers']['cost_usd']}"
                if usage["solvers"]["calls"] else ""))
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


PAIR_KEYS = ("instruction_cosine", "file_jaccard", "function_jaccard", "test_api_jaccard")


def dataset_variation(dataset: Path, top: int = 5, json_out: Path | None = None) -> dict:
    """Variation across every task of a shipped dataset (all runs together), with the
    closest pairs listed so near-duplicates are visible rather than averaged away."""
    from collections import Counter
    tasks = collect_tasks(dataset.parent, dataset)
    var = variation_report(tasks)
    axis = {t["id"]: t["axis"] for t in tasks}
    for p in var["pairs"]:
        # one closeness score: mean of the four overlap views (0 = disjoint, 1 = identical)
        p["closeness"] = round(sum(p[k] for k in PAIR_KEYS) / len(PAIR_KEYS), 3)
        p["same_axis"] = axis[p["a"]] == axis[p["b"]]
    write_json(json_out or dataset.parent / "evidence" / "variation.json", var)
    pairs = sorted(var["pairs"], key=lambda p: -p["closeness"])
    same = [p for p in var["pairs"] if p["same_axis"]]
    diff = [p for p in var["pairs"] if not p["same_axis"]]

    def mean(ps, k):
        return round(sum(p[k] for p in ps) / len(ps), 3) if ps else None

    n = len(tasks)
    L = [f"# Variation across `{dataset.name}/` ({n} tasks, {len(var['pairs'])} pairs)", "",
         "Generated by `taskforge variation`. Every pair of tasks is compared on four independent views; "
         "0 means nothing in common, 1 means identical.", "",
         f"Distinct axes: {var['distinct_axes']} / {n}; distinct primary modules: "
         f"{var['distinct_primary_modules']} / {n}.", "",
         "| axis | tasks |", "|---|---|"]
    for a, c in sorted(Counter(axis.values()).items()):
        L.append(f"| {a} | {c} |")
    L += ["", "| metric | all pairs mean | all pairs max | same-axis pairs mean | cross-axis pairs mean |",
          "|---|---|---|---|---|"]
    for k in PAIR_KEYS + ("closeness",):
        vals = [p[k] for p in var["pairs"]]
        L.append(f"| {k} | {round(sum(vals) / len(vals), 3)} | {max(vals)} | {mean(same, k)} | {mean(diff, k)} |")
    L += ["", f"## Closest {top} pairs", "",
          "| task A | task B | same axis | instruction | files | functions | test API | closeness |",
          "|---|---|---|---|---|---|---|---|"]
    for p in pairs[:top]:
        L.append(f"| {p['a']} | {p['b']} | {'yes' if p['same_axis'] else 'no'} | {p['instruction_cosine']} | "
                 f"{p['file_jaccard']} | {p['function_jaccard']} | {p['test_api_jaccard']} | {p['closeness']} |")
    L.append("")
    return {"variation": var, "markdown": "\n".join(L)}
