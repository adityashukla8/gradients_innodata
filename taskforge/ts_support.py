"""TypeScript support: API-surface analysis and token-safe line mutation.

Mutation masks string/comment contents before matching operators and only flips
binary comparisons written with surrounding spaces (`a < b`), so generic type
arguments (`Array<T>`) and arrow functions (`=>`) are never touched. Candidate
mutants are syntax-checked in one batch with esbuild (from the repository's own
node_modules) so invalid mutants never inflate the mutation score.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

# ----------------------------------------------------------------- analysis
_EXPORT = re.compile(r"^export\s+(?:declare\s+)?(?:abstract\s+)?(?:async\s+)?"
                     r"(function\*?|const|class|interface|type|enum|let)\s+([A-Za-z_$][\w$]*)([^\n{=;]*)", re.M)
_TESTCALL = re.compile(r"^\s*(?:test|it)(?:\.each\([^)]*\))?\(", re.M)


def ts_map(root: Path, profile) -> dict:
    modules = []
    for src in profile.source_dirs:
        for path in sorted((root / src).rglob("*.ts")):
            rel = path.relative_to(root).as_posix()
            if profile.is_test_file(rel) or "/locales/" in rel or rel.endswith(".d.ts"):
                continue
            text = path.read_text(errors="replace")
            entries = []
            for kind, name, rest in _EXPORT.findall(text):
                sig = re.sub(r"\s+", " ", rest).strip()
                if len(sig) > 140:
                    sig = sig[:137] + "..."
                entries.append({"kind": "def", "sig": f"{kind} {name}{(' ' + sig) if sig else ''}", "doc": ""})
            modules.append({"path": rel, "lines": text.count("\n") + 1, "entries": entries[:60]})
    tests = []
    for path in sorted(root.rglob("*.test.ts")):
        rel = path.relative_to(root).as_posix()
        if "node_modules" in rel or not any(rel.startswith(s.split("/src")[0]) for s in profile.source_dirs):
            continue
        tests.append({"path": rel, "tests": len(_TESTCALL.findall(path.read_text(errors="replace")))})
    return {"modules": modules, "tests": tests}


# ----------------------------------------------------------------- mutation
_STR = re.compile(r"""('(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"|`(?:[^`\\\n]|\\.)*`)""")
_SPACED = [(" === ", " !== "), (" !== ", " === "), (" == ", " != "), (" != ", " == "),
           (" <= ", " < "), (" >= ", " > "), (" < ", " <= "), (" > ", " >= "),
           (" && ", " || "), (" || ", " && "), (" + ", " - "), (" - ", " + ")]
_SKIP = ("//", "*", "/*", "import ", "export type ", "export interface ", "type ", "interface ",
         "}", "{", "case ", "default:", "else", "@")


def _mask(line: str) -> str:
    masked = _STR.sub(lambda m: m.group(0)[0] + "x" * (len(m.group(0)) - 2) + m.group(0)[-1], line)
    i = masked.find("//")
    return masked if i < 0 else masked[:i] + " " * (len(masked) - i)


def comment_lines(src: str) -> set[int]:
    out, inside = set(), False
    for n, line in enumerate(src.splitlines(), 1):
        s = line.strip()
        if inside:
            out.add(n)
            if "*/" in s:
                inside = False
        elif s.startswith("/*"):
            out.add(n)
            inside = "*/" not in s
    return out


def line_mutants(src: str, lineno: int) -> list[tuple[str, str]]:
    lines = src.splitlines(keepends=True)
    line = lines[lineno - 1]
    body = line.strip()
    if not body or body.startswith(_SKIP) or body.endswith((",", "(", "[", "=>", "{")) and body.startswith(("function", "export function", "const", "let")):
        return []
    masked = _mask(line)
    out = []

    def put(new_line, desc):
        out.append((desc, "".join(lines[: lineno - 1] + [new_line] + lines[lineno:])))

    for a, b in _SPACED:
        for m in re.finditer(re.escape(a), masked):
            s, e = m.start(), m.end()
            if a in (" < ", " > ") and (masked[e:e + 1] == "=" or masked[s - 1:s] == "="):
                continue
            put(line[:s] + b + line[e:], f"`{a.strip()}` -> `{b.strip()}`")
    for m in re.finditer(r"\b(true|false)\b", masked):
        put(line[:m.start()] + ("false" if m.group(1) == "true" else "true") + line[m.end():],
            f"`{m.group(1)}` flipped")
    for m in re.finditer(r"(?<![\w.$])(\d+)(?![\w.])", masked):
        n = int(m.group(1))
        put(line[:m.start()] + str(n + 1) + line[m.end():], f"constant {n} -> {n + 1}")
    for m in re.finditer(r"!(?=[A-Za-z_$(])", masked):
        if masked[m.start() - 1:m.start()] in ("!", "="):
            continue
        put(line[:m.start()] + line[m.end():], "dropped `!`")
    indent = line[: len(line) - len(line.lstrip())]
    mm = re.match(r"^(\s*)(if|while) \((.*)\)(\s*\{?\s*)$", line.rstrip("\n"))
    if mm and "x" * 3 not in mm.group(3):
        put(f"{mm.group(1)}{mm.group(2)} (!({mm.group(3)})){mm.group(4)}\n", f"negated `{mm.group(2)}` condition")
    if re.match(r"^return\s+(?!undefined;).+;\s*$", body):
        put(f"{indent}return undefined;\n", "`return X` -> `return undefined`")
    if re.match(r"^(throw\b|this\.[\w.]+\s*=|[\w$]+(\.[\w$]+)+\s*=[^=]|[\w$.]+\(.*\);\s*$)", body) and body.endswith(";"):
        put(f"{indent};\n", "statement deleted")
    return out


def syntax_filter(worktree: Path, candidates: list[str]) -> list[bool]:
    """True for each source that esbuild can parse as TypeScript."""
    script = """
const esbuild = require(require.resolve('esbuild', {paths: [process.argv[2]]}));
const srcs = JSON.parse(require('fs').readFileSync(process.argv[3], 'utf8'));
const ok = srcs.map(s => { try { esbuild.transformSync(s, {loader: 'ts'}); return true; } catch (e) { return false; } });
process.stdout.write(JSON.stringify(ok));
"""
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "check.cjs").write_text(script)
        (Path(d) / "in.json").write_text(json.dumps(candidates))
        res = subprocess.run(["node", str(Path(d) / "check.cjs"), str(worktree), str(Path(d) / "in.json")],
                             capture_output=True, text=True, timeout=300)
        if res.returncode != 0:
            raise RuntimeError(f"esbuild syntax check failed: {res.stderr[-800:]}")
        return json.loads(res.stdout)
