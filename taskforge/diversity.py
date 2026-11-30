"""Variation metrics: evidence that generated tasks differ substantively.

Tasks are compared on several independent views:
  * instruction text  - TF-IDF cosine similarity of the requirement documents
  * code footprint    - Jaccard overlap of files and functions the reference patch changes
  * test behaviour    - Jaccard overlap of the public names the hidden tests exercise
  * taxonomy          - distinct feature axes and primary modules
"""
from __future__ import annotations

import math
import re
from collections import Counter
from itertools import combinations

_WORD = re.compile(r"[a-z][a-z0-9_]{2,}")
STOP = set("""the and for that with this from are not but you your can will when then than into
its has have been was were should must may each any all also use used using which what where
who how only one two new value values given return returns returned such other these those
their there here more most some same does doing done being more test tests""".split())


def tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in STOP}


def jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def tfidf_cosine(docs: list[str]) -> list[list[float]]:
    bags = [Counter(w for w in _WORD.findall(d.lower()) if w not in STOP) for d in docs]
    df = Counter(w for b in bags for w in b)
    n = len(docs)
    vecs = []
    for b in bags:
        v = {w: (1 + math.log(c)) * math.log((1 + n) / (1 + df[w]) + 1) for w, c in b.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vecs.append({w: x / norm for w, x in v.items()})
    return [[sum(a.get(w, 0) * x for w, x in bvec.items()) for bvec in vecs] for a in vecs]


_HUNK_FN = re.compile(r"^@@ .* @@\s*(?:def|class|async def)?\s*([A-Za-z_][A-Za-z0-9_]*)", re.M)
_FILE = re.compile(r"^\+\+\+ b/(.+)$", re.M)
_ADDED_DEF = re.compile(r"^\+\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)


def patch_footprint(patch: str) -> dict:
    files = set(_FILE.findall(patch))
    funcs = set(_HUNK_FN.findall(patch)) | set(_ADDED_DEF.findall(patch))
    added = sum(1 for l in patch.splitlines() if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in patch.splitlines() if l.startswith("-") and not l.startswith("---"))
    return {"files": sorted(files), "functions": sorted(funcs), "added": added, "removed": removed}


_CALL = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(|\.([A-Za-z_][A-Za-z0-9_]*)\b")


def test_vocabulary(test_sources: list[str]) -> set[str]:
    names = set()
    for src in test_sources:
        for a, b in _CALL.findall(src):
            n = a or b
            if n and not n.startswith("test_") and n not in {"assert", "len", "str", "isinstance",
                                                               "raises", "invoke", "output",
                                                               "exit_code", "mark", "parametrize"}:
                names.add(n)
    return names


def variation_report(tasks: list[dict]) -> dict:
    """tasks: [{id, axis, primary_module, instruction, patch, test_sources}]"""
    ids = [t["id"] for t in tasks]
    cos = tfidf_cosine([t["instruction"] for t in tasks])
    fps = [patch_footprint(t["patch"]) for t in tasks]
    vocab = [test_vocabulary(t["test_sources"]) for t in tasks]
    pairs = []
    for i, j in combinations(range(len(tasks)), 2):
        pairs.append({
            "a": ids[i], "b": ids[j],
            "instruction_cosine": round(cos[i][j], 3),
            "file_jaccard": round(jaccard(set(fps[i]["files"]) - {"CHANGES.md"},
                                          set(fps[j]["files"]) - {"CHANGES.md"}), 3),
            "function_jaccard": round(jaccard(set(fps[i]["functions"]), set(fps[j]["functions"])), 3),
            "test_api_jaccard": round(jaccard(vocab[i], vocab[j]), 3),
        })

    def agg(key):
        vals = [p[key] for p in pairs] or [0.0]
        return {"mean": round(sum(vals) / len(vals), 3), "max": round(max(vals), 3)}

    return {
        "tasks": [{"id": t["id"], "axis": t["axis"], "primary_module": t["primary_module"],
                   **fps[k]} for k, t in enumerate(tasks)],
        "distinct_axes": len({t["axis"] for t in tasks}),
        "distinct_primary_modules": len({t["primary_module"] for t in tasks}),
        "pairs": pairs,
        "summary": {k: agg(k) for k in ("instruction_cosine", "file_jaccard", "function_jaccard",
                                        "test_api_jaccard")},
    }
