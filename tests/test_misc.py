from pathlib import Path

from taskforge.diversity import jaccard, patch_footprint, tfidf_cosine
from taskforge.profile import load_profile
from taskforge.util import slugify

ROOT = Path(__file__).resolve().parents[1]


def test_slugify_cuts_on_word_boundary():
    assert slugify("Dotted keys in default_map for nested subcommands", 36) == "dotted-keys-in-default-map-for"


def test_tfidf_identical_and_disjoint():
    m = tfidf_cosine(["parse duration strings", "parse duration strings", "render tables nicely"])
    assert round(m[0][1], 6) == 1.0 and m[0][2] == 0.0


def test_patch_footprint_counts_files_and_functions():
    p = ("diff --git a/src/x.py b/src/x.py\n--- a/src/x.py\n+++ b/src/x.py\n@@ -1,2 +1,4 @@ def old\n"
         "+def new_fn(a):\n+    return a\n")
    fp = patch_footprint(p)
    assert fp["files"] == ["src/x.py"] and {"old", "new_fn"} <= set(fp["functions"]) and fp["added"] == 2


def test_jaccard_bounds():
    assert jaccard({1, 2}, {1, 2}) == 1.0 and jaccard({1}, {2}) == 0.0


def test_profiles_load_and_protect_tests():
    for name in ("click", "zod"):
        p = load_profile(ROOT / "profiles" / f"{name}.toml")
        assert len(p.base_commit) == 40
        assert p.test_pathspecs()
    z = load_profile(ROOT / "profiles" / "zod.toml")
    assert z.is_test_file("packages/zod/src/v4/classic/tests/a.test.ts")
    assert not z.is_test_file("packages/zod/src/v4/classic/schemas.ts")


def test_every_test_file_is_protected_from_agent_patches(tmp_path):
    import json
    from taskforge.validate import write_tests_bundle
    from fnmatch import fnmatch
    z = load_profile(ROOT / "profiles" / "zod.toml")
    cfg = json.loads((write_tests_bundle(tmp_path, z, {}, [], []) / "grading.json").read_text())
    for path in ("packages/zod/src/v4/mini/tests/x.test.ts", "packages/zod/src/v4/classic/tests/y.test.ts"):
        assert any(fnmatch(path, g) for g in cfg["protected_paths"]), path


def test_llm_usage_counts_every_logged_call_including_resumed_ones(tmp_path):
    import json
    from taskforge.report import llm_usage
    (tmp_path / "llm").mkdir()
    for i, cost in enumerate([0.20, 0.35, 0.65]):  # e.g. ideation from an earlier, interrupted process
        (tmp_path / "llm" / f"{i}-call.json").write_text(json.dumps({"cost_usd": cost, "model": "m"}))
    probe = tmp_path / "tasks" / "t1" / "probe_v0" / "t1" / "haiku" / "llm"
    probe.mkdir(parents=True)
    (probe / "0-solve.json").write_text(json.dumps({"cost_usd": 0.5, "model": "haiku"}))
    u = llm_usage(tmp_path)
    assert u["factory"] == {"calls": 3, "cost_usd": 1.2, "models": {"m": 3}}
    assert u["solvers"]["calls"] == 1 and u["solvers"]["cost_usd"] == 0.5


def test_timing_sensitive_tests_excluded_from_p2p():
    from taskforge.profile import load_profile
    prof = load_profile(ROOT / "profiles" / "zod.toml")
    assert prof.p2p_excluded("packages/zod/src/v4/classic/tests/to-json-schema.test.ts::large registry converts in linear time")
    assert prof.p2p_excluded("packages/zod/src/v4/classic/tests/redos.test.ts::emoji rejects a backtracking payload in linear time")
    assert not prof.p2p_excluded("packages/zod/src/v4/core/tests/compile.test.ts::compile bypasses fast path for safeParseAsync")
