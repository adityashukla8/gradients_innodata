"""Synthesis: an autonomous coding agent implements a feature and its tests.

The agent works in an isolated git worktree of the repository at the base
commit. Afterwards the change is split into:
  * solution patch   - every change outside the repository test directory
  * hidden tests     - new/modified files inside the test directory
"""
from __future__ import annotations

from pathlib import Path
from string import Template

from .llm import ClaudeCode
from .profile import Profile
from .repo import changed_files, diff
from .util import slugify

PROMPTS = Path(__file__).parent / "prompts"


def test_file_for(profile: Profile, cand: dict) -> str:
    return f"{profile.test_dir}/test_{slugify(cand['title'], 32).replace('-', '_')}.py"


def implement(llm: ClaudeCode, profile: Profile, wt: Path, cand: dict, tag: str):
    bc_note = ("- This is a behaviour change: where existing tests assert the old default "
               "behaviour, you may update those specific assertions in place, but prefer "
               "making the change opt-in so existing tests keep passing.") \
        if cand["change_type"] == "behaviour-change" else ""
    prompt = Template((PROMPTS / "implement.md").read_text()).substitute(
        repo_name=profile.name, base_ref=profile.base_ref, base_commit=profile.base_commit,
        test_cmd=profile.host_test_cmd, title=cand["title"], axis=cand["axis"],
        change_type=cand["change_type"], summary=cand["summary"], user_story=cand["user_story"],
        public_api=", ".join(cand["public_api"]),
        behaviours="\n".join(f"- {b}" for b in cand["behaviours"]),
        interactions=cand["interactions"], source_dirs=", ".join(profile.source_dirs),
        changelog=profile.changelog or "the changelog", test_file=cand["test_file"],
        behaviour_change_note=bc_note, test_paths=" ".join(profile.test_paths),
    )
    return llm.agent(prompt, cwd=wt, tag=tag)


def split_change(profile: Profile, wt: Path) -> dict:
    files = changed_files(wt, profile.base_commit)
    test_prefix = profile.test_dir.rstrip("/") + "/"
    test_files = [f for f in files if f.startswith(test_prefix) and (wt / f).exists()]
    solution = diff(wt, profile.base_commit, exclude=[profile.test_dir])
    hidden = {f: (wt / f).read_text() for f in test_files}
    return {"changed_files": files, "solution_patch": solution, "hidden_tests": hidden}
