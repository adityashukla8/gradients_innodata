"""Mutation operators must change behaviour-bearing tokens only, never strings/comments."""
from taskforge import mutation, ts_support

PY = '''def f(a, b, items):
    """Docstring with == and < inside."""
    if a == b and not items:
        raise ValueError("a < b")
    x = a + 1
    return x
'''


def test_python_operators_cover_comparisons_booleans_constants():
    descs = {d for d, _ in mutation.line_mutants(PY, 3)}
    assert {"`==` -> `!=`", "`and` -> `or`", "dropped `not`", "negated `if` condition"} <= descs


def test_python_mutants_compile_and_differ():
    for ln in range(3, 7):
        for _, src in mutation.line_mutants(PY, ln):
            compile(src, "<m>", "exec")
            assert src != PY


def test_python_string_contents_untouched():
    for _, src in mutation.line_mutants(PY, 4):
        assert '"a < b"' in src or "pass" in src


def test_python_docstring_lines_are_skipped():
    assert 2 in mutation._string_lines(PY) or mutation.line_mutants(PY, 2) == []


TS = '''export function f(a: Array<number>, s: string): boolean {
  if (a.length === 0 && !s) {
    throw new Error("bad < value");
  }
  const n = a.length + 1; // count < max
  return n >= 2 || s === "x";
}
'''


def test_ts_generics_strings_and_comments_untouched():
    for ln in range(1, 8):
        for desc, src in ts_support.line_mutants(TS, ln):
            if desc == "statement deleted":
                continue
            assert "Array<number>" in src
            assert '"bad < value"' in src
            assert "// count < max" in src


def test_ts_operators():
    descs = {d for d, _ in ts_support.line_mutants(TS, 6)}
    assert {"`>=` -> `>`", "`||` -> `&&`", "`===` -> `!==`", "`return X` -> `return undefined`"} <= descs


def test_ts_comment_block_detection():
    src = "/**\n * doc a < b\n */\nconst x = 1;\n"
    assert ts_support.comment_lines(src) == {1, 2, 3}
