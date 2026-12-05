"""Candidate selection must spread new tasks away from each other AND from the existing pool."""
import json
from pathlib import Path

from taskforge.ideate import existing_block, load_existing, select_diverse

ROOT = Path(__file__).resolve().parents[1]


def cand(title, axis, module, behaviours, difficulty="medium"):
    return {"title": title, "axis": axis, "primary_module": module, "summary": title,
            "behaviours": behaviours, "difficulty": difficulty, "novelty": {"verdict": "novel"}}


VALUE_TYPE = cand("Temperature parameter type", "value-types", "src/click/types.py",
                  ["converts 20C to kelvin", "rejects unknown units"])
TOOLING = cand("Context explain report", "developer-tooling", "src/click/core.py",
               ["reports where every parameter value came from", "marks defaults"])


def test_without_pool_the_difficulty_order_breaks_ties():
    chosen = select_diverse([VALUE_TYPE, TOOLING], 2)
    assert [c["title"] for c in chosen] == [VALUE_TYPE["title"], TOOLING["title"]]


def test_crowded_niche_in_the_pool_ranks_behind_a_new_one():
    pool = [cand("ByteSize parameter type", "value-types", "src/click/types.py", ["parses 10KiB"]),
            cand("Duration parameter type", "value-types", "src/click/types.py", ["parses 1h30m"])]
    chosen = select_diverse([VALUE_TYPE, TOOLING], 2, existing=pool)
    assert chosen[0]["title"] == TOOLING["title"]


def test_replay_of_a_real_run_avoids_a_third_value_type():
    # the 6 ideas of the second-machine smoke run against the shipped dataset: that run
    # (before this selector) built "Categorised command listings" and "IPAddress parameter type",
    # the two most crowded niches; the IP type would be the third custom value type in types.py
    cands = json.loads((ROOT / "evidence/repeat-docker/smoke/candidates.json")
                       .read_text(encoding="utf-8"))["candidates"]
    existing = load_existing([ROOT / "dataset"])
    order = [c["title"] for c in select_diverse([dict(c) for c in cands], len(cands), existing=existing)]
    top2 = order[:2]
    assert not any(t.startswith(("IPAddress", "Categorised")) for t in top2), order
    assert order.index(next(t for t in order if t.startswith("IPAddress"))) >= 3


def test_existing_pool_block_shows_modules_and_coverage():
    existing = load_existing([ROOT / "dataset"])
    text = existing_block(existing)
    assert "src/click/types.py" in text
    assert text.splitlines()[-1].startswith("Pool coverage by primary module: src/click/core.py x")
    assert existing_block([]) == "(none yet)"
