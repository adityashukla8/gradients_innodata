"""Ideation: propose candidate features, then pick a diverse, novel subset.

1. propose(): the LLM, grounded in the repository map and free to read the code,
   proposes many candidates, each tagged with one primary axis from a
   repository-agnostic taxonomy.
2. novelty_check(): rejects candidates whose new public names already exist in
   the base commit or in the newest upstream revision ("generated features must
   not exist upstream").
3. select_diverse(): greedy max-min diversity selection over axis, primary
   module, and behaviour wording, so the chosen tasks differ in behaviour, rules
   and interactions, not just in naming.
"""
from __future__ import annotations

import re
from pathlib import Path
from string import Template

from .diversity import jaccard, tokens
from .llm import ClaudeCode
from .profile import Profile
from .repo import RepoManager
from .util import log

PROMPTS = Path(__file__).parent / "prompts"

TAXONOMY = {
    "value-types": "New input/value type or parser: a new kind of value the library accepts, with conversion and validation rules.",
    "cross-constraints": "Rules spanning several inputs/entities: groups, dependencies, mutual exclusion, conditional requirements.",
    "presentation": "Output/presentation: how information is rendered (help, errors, listings, formatting) with exact layout rules.",
    "extension-hooks": "A new extension point or lifecycle hook on a core object (callbacks, registries, events, plug-ins).",
    "behaviour-change": "An opt-in or deliberate change to an existing API's behaviour, preserving backward compatibility by default.",
    "developer-tooling": "Tooling for developers using the library: testing helpers, introspection, debugging or export utilities.",
    "configuration": "Configuration and environment integration: defaults sources, environment variables, config files/maps, precedence rules.",
    "io-interaction": "Interactive or stream I/O behaviour: prompts, confirmation, stream handling, terminal-independent rendering.",
}

CANDIDATE_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "axis": {"type": "string", "enum": list(TAXONOMY)},
                    "change_type": {"type": "string", "enum": ["new-feature", "behaviour-change"]},
                    "primary_module": {"type": "string", "description": "repo-relative path of the main source file"},
                    "other_modules": {"type": "array", "items": {"type": "string"}},
                    "summary": {"type": "string"},
                    "user_story": {"type": "string", "description": "why a real user wants this"},
                    "public_api": {"type": "array", "items": {"type": "string"},
                                   "description": "new public names/parameters (identifiers) introduced"},
                    "behaviours": {"type": "array", "items": {"type": "string"}},
                    "interactions": {"type": "string", "description": "which existing features it must interact with and how"},
                    "difficulty": {"type": "string", "enum": ["easy", "medium", "hard"]},
                },
                "required": ["title", "axis", "change_type", "primary_module", "summary", "user_story",
                             "public_api", "behaviours", "interactions", "difficulty"],
            },
        }
    },
    "required": ["candidates"],
}


def upstream_changes(repo: RepoManager, profile: Profile, head: str) -> str:
    """Changelog text added upstream between the base commit and the newest revision."""
    if not profile.changelog:
        return "(unknown)"
    base = repo.show_upstream(profile.base_commit, profile.changelog) or ""
    new = repo.show_upstream(head, profile.changelog) or ""
    if new == base:
        return "(none)"
    idx = new.find(base[:200]) if base else -1
    added = new[:idx] if idx > 0 else new[: max(0, len(new) - len(base))]
    return added.strip()[:4000] or "(none)"


def load_existing(datasets: list[Path]) -> list[dict]:
    """Tasks already produced (by earlier runs) that new ideas must not duplicate."""
    import tomllib
    out = []
    for ds in datasets:
        for toml_path in sorted(Path(ds).glob("*/task.toml")):
            data = tomllib.loads(toml_path.read_text())
            instr = (toml_path.parent / "instruction.md").read_text()
            background = instr.split("## Background", 1)[-1].split("##", 1)[0].strip()
            out.append({"task_id": toml_path.parent.name, "title": data.get("task", {}).get("description", ""),
                        "axis": data["metadata"].get("axis"), "summary": background[:400]})
    return out


def overlaps_existing(cand: dict, existing: list[dict], threshold: float = 0.3) -> str | None:
    ct = tokens(cand["title"] + " " + cand["summary"])
    for e in existing:
        if jaccard(ct, tokens(e["title"] + " " + e["summary"])) >= threshold or \
                jaccard(tokens(cand["title"]), tokens(e["title"])) >= 0.5:
            return e["task_id"]
    return None


def propose(llm: ClaudeCode, profile: Profile, base_dir: Path, analysis: dict, upstream: str,
            n_candidates: int, tag: str = "ideate", existing: list[dict] | None = None) -> list[dict]:
    prompt = Template((PROMPTS / "ideate.md").read_text()).substitute(
        repo_name=profile.name, repo_summary=profile.summary, base_ref=profile.base_ref,
        base_commit=profile.base_commit, n_candidates=n_candidates,
        taxonomy="\n".join(f"- `{k}`: {v}" for k, v in TAXONOMY.items()),
        upstream_changes=upstream, repo_map=analysis["rendered"],
        existing_tasks="\n".join(f"- {e['title']} ({e['axis']}): {e['summary'][:200]}" for e in existing or [])
        or "(none yet)",
        changelog=analysis["changelog"],
    )
    out = llm.structured(prompt, CANDIDATE_SCHEMA, cwd=base_dir, tag=tag, timeout=1800)
    cands = out["candidates"]
    for i, c in enumerate(cands):
        c["cid"] = f"c{i:02d}"
    return cands


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{3,}")
_COMMON = {"self", "None", "True", "False", "str", "int", "bool", "list", "dict", "default",
           "name", "value", "type", "help", "command", "option", "group", "context", "param",
           "click", "Option", "Command", "Group", "Context", "Parameter", "Argument", "kwargs",
           "args", "callback", "required", "prompt"}


def api_identifiers(cand: dict) -> list[str]:
    ids = set()
    for item in cand.get("public_api", []):
        for tok in _IDENT.findall(item):
            if tok not in _COMMON and not tok.isupper():
                ids.add(tok)
    return sorted(ids)


def novelty_check(cand: dict, repo: RepoManager, profile: Profile, head: str) -> dict:
    """Identifiers new to the base commit must not appear upstream either."""
    hits_base, hits_head = {}, {}
    for ident in api_identifiers(cand):
        base_files = repo.grep_upstream(profile.base_commit, ident, profile.source_dirs)
        head_files = repo.grep_upstream(head, ident, profile.source_dirs)
        if base_files:
            hits_base[ident] = base_files
        elif head_files:
            hits_head[ident] = head_files
    new_names = [i for i in api_identifiers(cand) if i not in hits_base]
    verdict = "novel"
    if hits_head:
        verdict = "exists-upstream"
    elif not new_names and cand.get("change_type") == "new-feature":
        verdict = "no-new-api"  # flagged for the selector, not fatal
    return {"verdict": verdict, "new_identifiers": new_names, "already_in_base": hits_base,
            "found_upstream_head": hits_head}


def _profile_tokens(c: dict) -> set[str]:
    return tokens(" ".join([c["title"], c["summary"], " ".join(c["behaviours"])]))


def distance(a: dict, b: dict) -> float:
    """0 = same idea, 1 = completely different."""
    d_axis = 0.0 if a["axis"] == b["axis"] else 1.0
    d_mod = 0.0 if a["primary_module"] == b["primary_module"] else 1.0
    d_text = 1.0 - jaccard(_profile_tokens(a), _profile_tokens(b))
    return 0.35 * d_axis + 0.25 * d_mod + 0.40 * d_text


def select_diverse(cands: list[dict], n: int) -> list[dict]:
    pool = [c for c in cands if c.get("novelty", {}).get("verdict") != "exists-upstream"
            and not c.get("duplicate_of")]
    if not pool:
        return []
    rank = {"medium": 0, "hard": 1, "easy": 2}
    pool.sort(key=lambda c: (rank.get(c["difficulty"], 3), -len(c["behaviours"])))
    chosen = [pool[0]]
    while len(chosen) < min(n, len(pool)):
        best, best_score = None, -1.0
        for c in pool:
            if c in chosen:
                continue
            dmin = min(distance(c, s) for s in chosen)
            # prefer unseen axes and modules strongly
            bonus = 0.15 * (c["axis"] not in {s["axis"] for s in chosen}) + \
                0.10 * (c["primary_module"] not in {s["primary_module"] for s in chosen})
            score = dmin + bonus
            if score > best_score:
                best, best_score = c, score
        chosen.append(best)
    log(f"selected {[c['title'] for c in chosen]}", stage="ideate")
    return chosen
