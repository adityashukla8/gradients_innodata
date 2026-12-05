"""validate.classify decides fail_to_pass / pass_to_pass from observed outcomes only."""
from pathlib import Path

from taskforge.profile import load_profile
from taskforge.report import dataset_variation
from taskforge.validate import classify

ROOT = Path(__file__).resolve().parents[1]
PROF = load_profile(ROOT / "profiles" / "click.toml")
NEW = "tests/test_feature.py"
HIDDEN = {NEW: "", "tests/test_basic.py": ""}  # a new test file and an updated existing one


def runs(*outcomes):
    return [{"outcomes": o} for o in outcomes]


def test_feature_test_failing_at_base_and_passing_with_oracle_is_f2p():
    base = runs({f"{NEW}::test_a": "failed"}, {f"{NEW}::test_a": "failed"})
    oracle = runs(*[{f"{NEW}::test_a": "passed"}] * 3)
    c = classify(PROF, HIDDEN, base, oracle, {NEW})
    assert c["fail_to_pass"] == [f"{NEW}::test_a"]
    assert c["pass_to_pass"] == []


def test_missing_at_base_counts_as_failing():
    # a new test file does not exist before the feature: the test is absent, not passing
    base = runs({}, {})
    oracle = runs(*[{f"{NEW}::test_a": "passed"}] * 3)
    assert classify(PROF, HIDDEN, base, oracle, {NEW})["fail_to_pass"] == [f"{NEW}::test_a"]


def test_existing_test_passing_everywhere_is_p2p():
    t = "tests/test_utils.py::test_echo"
    c = classify(PROF, HIDDEN, runs({t: "passed"}, {t: "passed"}), runs(*[{t: "passed"}] * 3), {NEW})
    assert c["pass_to_pass"] == [t]


def test_regression_is_reported_not_listed():
    t = "tests/test_utils.py::test_echo"
    c = classify(PROF, HIDDEN, runs({t: "passed"}, {t: "passed"}), runs(*[{t: "failed"}] * 3), {NEW})
    assert c["regressions"] == [t]
    assert t not in c["pass_to_pass"] and t not in c["fail_to_pass"]


def test_oracle_failure_of_feature_test_is_reported():
    t = f"{NEW}::test_a"
    c = classify(PROF, HIDDEN, runs({t: "failed"}, {t: "failed"}), runs(*[{t: "failed"}] * 3), {NEW})
    assert c["oracle_failures"] == [t]


def test_inconsistent_outcomes_are_flaky_and_excluded():
    t = f"{NEW}::test_a"
    oracle = runs({t: "passed"}, {t: "failed"}, {t: "passed"})
    c = classify(PROF, HIDDEN, runs({t: "failed"}, {t: "failed"}), oracle, {NEW})
    assert [f["test"] for f in c["flaky"]] == [t]
    assert c["fail_to_pass"] == []


def test_new_test_passing_without_feature_is_flagged_weak():
    t = f"{NEW}::test_default_unchanged"
    c = classify(PROF, HIDDEN, runs({t: "passed"}, {t: "passed"}), runs(*[{t: "passed"}] * 3), {NEW})
    assert c["passes_without_feature"] == [t]


def test_non_hidden_test_fixed_by_patch_is_not_f2p():
    # only hidden (task-owned) tests may enter fail_to_pass
    t = "tests/test_utils.py::test_broken"
    c = classify(PROF, HIDDEN, runs({t: "failed"}, {t: "failed"}), runs(*[{t: "passed"}] * 3), {NEW})
    assert c["fail_to_pass"] == []
    assert c["flaky"][0]["note"] == "non-hidden test fixed by patch"


def test_shipped_dataset_variation_report(tmp_path):
    rep = dataset_variation(ROOT / "dataset", top=3, json_out=tmp_path / "v.json")
    var = rep["variation"]
    n = len(var["tasks"])
    assert n >= 5 and len(var["pairs"]) == n * (n - 1) // 2
    assert all(0.0 <= p["closeness"] <= 1.0 for p in var["pairs"])
    assert "Closest 3 pairs" in rep["markdown"]
