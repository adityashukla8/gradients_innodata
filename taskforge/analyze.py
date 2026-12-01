"""Static repository analysis: a compact map of the public API surface.

The map grounds ideation in what the codebase actually contains (modules,
public classes/functions with signatures, existing tests per module, recent
changelog entries) so proposed features extend real extension points.
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path

from .profile import Profile


def _sig(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    try:
        args = ast.unparse(fn.args)
    except Exception:  # pragma: no cover
        args = "..."
    args = re.sub(r"\s+", " ", args)
    if len(args) > 160:
        args = args[:157] + "..."
    return f"{fn.name}({args})"


def _doc1(node) -> str:
    doc = ast.get_docstring(node) or ""
    first = doc.strip().split("\n\n")[0].replace("\n", " ")
    return (first[:110] + "...") if len(first) > 110 else first


def python_map(root: Path, profile: Profile) -> dict:
    modules = []
    for src in profile.source_dirs:
        for path in sorted((root / src).rglob("*.py")):
            rel = path.relative_to(root).as_posix()
            try:
                tree = ast.parse(path.read_text())
            except SyntaxError:
                continue
            entries = []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                    entries.append({"kind": "def", "sig": _sig(node), "doc": _doc1(node)})
                elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                    methods = [_sig(m) for m in node.body
                               if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                               and (not m.name.startswith("_") or m.name == "__init__")]
                    entries.append({"kind": "class", "name": node.name, "doc": _doc1(node),
                                    "methods": methods})
            modules.append({"path": rel, "lines": len(path.read_text().splitlines()),
                            "entries": entries})
    tests = []
    for path in sorted((root / profile.test_dir).rglob("test_*.py")):
        text = path.read_text()
        tests.append({"path": path.relative_to(root).as_posix(),
                      "tests": len(re.findall(r"^\s*def test_", text, re.M))})
    return {"modules": modules, "tests": tests}


def changelog_head(root: Path, profile: Profile, max_chars: int = 3500) -> str:
    if not profile.changelog or not (root / profile.changelog).exists():
        return ""
    return (root / profile.changelog).read_text()[:max_chars]


def render_map(repo_map: dict) -> str:
    out = []
    for m in repo_map["modules"]:
        out.append(f"## {m['path']} ({m['lines']} lines)")
        for e in m["entries"]:
            if e["kind"] == "def":
                out.append(f"- def {e['sig']}" + (f"  # {e['doc']}" if e["doc"] else ""))
            else:
                out.append(f"- class {e['name']}" + (f"  # {e['doc']}" if e["doc"] else ""))
                for meth in e["methods"][:25]:
                    out.append(f"    - {meth}")
    out.append("\n## Existing tests")
    for t in repo_map["tests"]:
        out.append(f"- {t['path']}: {t['tests']} test functions")
    return "\n".join(out)


def analyze(root: Path, profile: Profile) -> dict:
    if profile.analyzer == "python":
        repo_map = python_map(root, profile)
    elif profile.analyzer == "typescript":
        from .ts_support import ts_map
        repo_map = ts_map(root, profile)
    else:
        raise NotImplementedError(f"no analyzer for {profile.analyzer}")
    stats = Counter()
    for m in repo_map["modules"]:
        stats["modules"] += 1
        stats["lines"] += m["lines"]
        stats["public_symbols"] += len(m["entries"])
    stats["test_files"] = len(repo_map["tests"])
    stats["test_functions"] = sum(t["tests"] for t in repo_map["tests"])
    return {"map": repo_map, "stats": dict(stats), "rendered": render_map(repo_map),
            "changelog": changelog_head(root, profile)}
