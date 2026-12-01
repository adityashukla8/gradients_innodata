"""Mutation testing of the reference implementation.

Proves the hidden tests detect deliberately broken implementations. Mutants are
generated only on lines the reference patch adds (the feature's own logic),
using token-level operators so string contents are never corrupted:

  comparison flips (== != < <= > >= is/is not in/not in), boolean flips
  (and/or, True/False, dropped `not`), arithmetic (+/-), integer constants
  (n -> n+1), negated `if`/`elif`/`while` conditions, `return X` -> `return None`,
  statement deletion (`raise`/assignment/call -> pass).

Each mutant is applied in the verifier image and only the fail_to_pass tests run.
A mutant is killed when the reward drops below 1.0 (or the run times out).
"""
from __future__ import annotations

import io
import random
import re
import tokenize
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .docker_env import VerifierImage
from .profile import Profile
from .repo import diff
from .util import log, sh, write_json

MAX_MUTANTS = 24

_SWAP = {"==": "!=", "!=": "==", "<": "<=", "<=": "<", ">": ">=", ">=": ">",
         "+": "-", "-": "+", "and": "or", "or": "and", "True": "False", "False": "True"}
_SKIP_PREFIX = ("#", "def ", "async def ", "class ", "@", "import ", "from ", "else:", "try:",
                "finally:", "except", '"""', "'''", "elif", "return None")
_SIMPLE_STMT = re.compile(r"^(raise\b|[A-Za-z_][\w\.\[\]'\"]*\s*(=|\+=|-=)|[A-Za-z_][\w\.]*\()")


def added_lines(worktree: Path, base: str, path: str) -> list[int]:
    out = sh(["git", "diff", "-U0", base, "--", path], cwd=worktree).stdout
    lines = []
    for m in re.finditer(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", out, re.M):
        start, count = int(m.group(1)), int(m.group(2) or 1)
        lines.extend(range(start, start + count))
    return lines


def _string_lines(src: str) -> set[int]:
    lines = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.STRING and tok.end[0] > tok.start[0]:
                lines.update(range(tok.start[0], tok.end[0] + 1))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return lines


def line_mutants(src: str, lineno: int) -> list[tuple[str, str]]:
    """Return [(description, mutated_source)] for one line."""
    lines = src.splitlines(keepends=True)
    line = lines[lineno - 1]
    stripped = line.strip()
    if not stripped or stripped.startswith(_SKIP_PREFIX):
        return []
    indent = line[: len(line) - len(line.lstrip())]
    try:
        toks = [t for t in tokenize.generate_tokens(io.StringIO(line.lstrip()).readline)
                if t.start[0] == 1]
    except (tokenize.TokenError, IndentationError, SyntaxError):
        toks = []
    out = []
    body = line.lstrip()

    def repl(start, end, new, desc):
        mutated = indent + body[:start] + new + body[end:]
        out.append((desc, "".join(lines[: lineno - 1] + [mutated] + lines[lineno:])))

    prev = None
    for t in toks:
        s, e = t.start[1], t.end[1]
        if t.type in (tokenize.OP, tokenize.NAME) and t.string in _SWAP:
            if t.string in ("-", "+") and (prev is None or prev.string in "([{,=:" or prev.type == tokenize.OP and prev.string not in ")]}"):
                prev = t
                continue  # unary sign, not binary op
            repl(s, e, _SWAP[t.string], f"`{t.string}` -> `{_SWAP[t.string]}`")
        elif t.type == tokenize.NAME and t.string == "is":
            repl(s, e, "is not", "`is` -> `is not`")
        elif t.type == tokenize.NAME and t.string == "not" and prev is not None and prev.string == "is":
            repl(prev.start[1], e, "is", "`is not` -> `is`")
        elif t.type == tokenize.NAME and t.string == "in" and not body.startswith("for "):
            if prev is not None and prev.string == "not":
                repl(prev.start[1], e, "in", "`not in` -> `in`")
            else:
                repl(s, e, "not in", "`in` -> `not in`")
        elif t.type == tokenize.NAME and t.string == "not" and not (prev and prev.string == "is"):
            repl(s, e + 1 if body[e:e + 1] == " " else e, "", "dropped `not`")
        elif t.type == tokenize.NUMBER and re.fullmatch(r"\d+", t.string):
            repl(s, e, str(int(t.string) + 1), f"constant {t.string} -> {int(t.string) + 1}")
        prev = t
    m = re.match(r"(if|elif|while) (.+):\s*$", body.rstrip("\n"))
    if m:
        kw, cond = m.groups()
        out.append((f"negated `{kw}` condition",
                    "".join(lines[: lineno - 1] + [f"{indent}{kw} not ({cond}):\n"] + lines[lineno:])))
    if body.startswith("return ") and body.strip() != "return None":
        out.append(("`return X` -> `return None`",
                    "".join(lines[: lineno - 1] + [f"{indent}return None\n"] + lines[lineno:])))
    if _SIMPLE_STMT.match(body) and not body.rstrip().endswith(("(", "[", "{", ",", "\\")):
        out.append(("statement deleted",
                    "".join(lines[: lineno - 1] + [f"{indent}pass\n"] + lines[lineno:])))
    valid = []
    for desc, new_src in out:
        try:
            compile(new_src, "<mutant>", "exec")
        except SyntaxError:
            continue
        valid.append((desc, new_src))
    return valid


def generate(worktree: Path, profile: Profile, seed: int = 0) -> list[dict]:
    """Mutants for every source file the reference patch touches (worktree has the patch applied)."""
    from . import ts_support
    ts = profile.mutator == "typescript"
    exts = (".ts", ".tsx", ".mts") if ts else (".py",)
    files = sh(["git", "diff", "--name-only", profile.base_commit, "--", *profile.source_dirs],
               cwd=worktree).stdout.split()
    per_line = []
    for f in files:
        if not f.endswith(exts) or profile.is_test_file(f) or not (worktree / f).exists():
            continue
        src = (worktree / f).read_text()
        skip = ts_support.comment_lines(src) if ts else _string_lines(src)
        for ln in added_lines(worktree, profile.base_commit, f):
            if ln in skip:
                continue
            muts = ts_support.line_mutants(src, ln) if ts else line_mutants(src, ln)
            if muts:
                per_line.append((f, ln, muts))
    if ts and per_line:
        flat = [m for _, _, muts in per_line for m in muts]
        ok = iter(ts_support.syntax_filter(worktree, [src for _, src in flat]))
        per_line = [(f, ln, [m for m in muts if next(ok)]) for f, ln, muts in per_line]
        per_line = [x for x in per_line if x[2]]
    rng = random.Random(seed)
    for _, _, muts in per_line:
        rng.shuffle(muts)
    rng.shuffle(per_line)
    picked, depth = [], 0
    while len(picked) < MAX_MUTANTS and any(len(m) > depth for _, _, m in per_line):
        for f, ln, muts in per_line:
            if len(muts) > depth and len(picked) < MAX_MUTANTS:
                desc, new_src = muts[depth]
                picked.append({"file": f, "line": ln, "operator": desc, "source": new_src})
        depth += 1
    # materialise each mutant as a full patch against the base commit
    for i, m in enumerate(picked):
        path = worktree / m["file"]
        original = path.read_text()
        try:
            path.write_text(m["source"])
            m["patch"] = diff(worktree, profile.base_commit, pathspecs=profile.test_pathspecs())
            m["original_line"] = original.splitlines()[m["line"] - 1].strip()
            m["mutated_line"] = m["source"].splitlines()[m["line"] - 1].strip()
        finally:
            path.write_text(original)
        m["id"] = f"m{i:02d}"
        del m["source"]
    sh(["git", "add", "-A"], cwd=worktree)
    return picked


def run(image: VerifierImage, bundle: Path, mutants: list[dict], work: Path,
        workers: int = 6) -> dict:
    def one(m):
        r = image.grade(bundle, m["patch"], mode="feature", timeout=420)
        reward = r.get("reward")
        killed = reward is None or reward < 1.0
        f2p = r.get("fail_to_pass", {})
        return {k: v for k, v in m.items() if k != "patch"} | {
            "reward": reward, "killed": killed, "timeout": bool(r.get("timeout")),
            "failing_tests": [t for t, o in (f2p.get("outcomes") or {}).items() if o != "passed"][:10]}

    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(one, mutants))
    killed = sum(r["killed"] for r in results)
    report = {"total": len(results), "killed": killed,
              "score": round(killed / len(results), 3) if results else None,
              "mutants": results}
    write_json(work / "mutation.json", report)
    log(f"mutation score {killed}/{len(results)}", stage="mutation")
    return report


def survivors_prompt(report: dict, mutants: list[dict]) -> str:
    by_id = {m["id"]: m for m in mutants}
    blocks = []
    for r in report["mutants"]:
        if r["killed"]:
            continue
        blocks.append(f"- {r['file']}:{r['line']} ({r['operator']}):\n    original: {r['original_line']}\n"
                      f"    mutant:   {r['mutated_line']}")
    return "\n".join(blocks)
