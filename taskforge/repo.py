"""Git operations: base checkout, isolated worktrees, patch extraction."""
from __future__ import annotations

import shutil
from pathlib import Path

from .profile import Profile
from .util import log, sh


class RepoManager:
    """Keeps a cached clone of the upstream repository and hands out worktrees."""

    def __init__(self, profile: Profile, cache_dir: Path):
        self.p = profile
        self.mirror = cache_dir / f"{profile.name}-upstream"

    def ensure_clone(self) -> Path:
        if not (self.mirror / ".git").exists():
            log(f"cloning {self.p.url}", stage="repo")
            self.mirror.parent.mkdir(parents=True, exist_ok=True)
            sh(["git", "clone", "-q", self.p.url, str(self.mirror)])
        else:
            sh(["git", "fetch", "-q", "--tags", "origin"], cwd=self.mirror, check=False)
        sh(["git", "cat-file", "-e", f"{self.p.base_commit}^{{commit}}"], cwd=self.mirror)
        if self.p.base_ref:
            tag_sha = sh(["git", "rev-parse", f"{self.p.base_ref}^{{commit}}"], cwd=self.mirror,
                         check=False).stdout.strip()
            if tag_sha and tag_sha != self.p.base_commit:
                raise ValueError(f"{self.p.base_ref} resolves to {tag_sha}, not {self.p.base_commit}")
        return self.mirror

    def upstream_head(self) -> str:
        return sh(["git", "rev-parse", "origin/HEAD"], cwd=self.mirror).stdout.strip()

    def show_upstream(self, rev: str, path: str) -> str | None:
        res = sh(["git", "show", f"{rev}:{path}"], cwd=self.mirror, check=False)
        return res.stdout if res.returncode == 0 else None

    def grep_upstream(self, rev: str, ident: str, paths: list[str]) -> list[str]:
        """Files where `ident` is used as code (definition, call, assignment, attribute,
        keyword argument), not merely mentioned in prose."""
        pat = (rf"(def|class)[[:space:]]+{ident}\b|\.{ident}\b|\b{ident}[[:space:]]*[=(]"
               rf"|[\"']{ident}[\"']")
        res = sh(["git", "grep", "-l", "-E", pat, rev, "--", *paths], cwd=self.mirror, check=False)
        return [l for l in res.stdout.splitlines() if l]

    def add_worktree(self, dest: Path) -> Path:
        dest = dest.resolve()
        if dest.exists():
            self.remove_worktree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        sh(["git", "worktree", "prune"], cwd=self.mirror, check=False)  # drop stale registrations
        sh(["git", "worktree", "add", "-q", "--detach", str(dest), self.p.base_commit],
           cwd=self.mirror)
        # keep tool-local files out of diffs
        exclude = Path(sh(["git", "rev-parse", "--git-path", "info/exclude"], cwd=dest)
                       .stdout.strip())
        if not exclude.is_absolute():
            exclude = dest / exclude
        exclude.parent.mkdir(parents=True, exist_ok=True)
        existing = exclude.read_text() if exclude.exists() else ""
        if ".venv/" not in existing:
            exclude.write_text(existing + "\n.venv/\n.taskforge/\n*.egg-info/\n__pycache__/\n")
        return dest

    def remove_worktree(self, dest: Path) -> None:
        sh(["git", "worktree", "remove", "--force", str(dest)], cwd=self.mirror, check=False)
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        sh(["git", "worktree", "prune"], cwd=self.mirror, check=False)

    def setup_host_env(self, worktree: Path) -> None:
        for cmd in self.p.host_setup:
            sh(cmd, cwd=worktree, timeout=600)


def changed_files(worktree: Path, base: str) -> list[str]:
    sh(["git", "add", "-A"], cwd=worktree)
    out = sh(["git", "diff", "--cached", "--name-only", base], cwd=worktree).stdout
    return [l for l in out.splitlines() if l]


def diff(worktree: Path, base: str, include: list[str] | None = None,
         exclude: list[str] | None = None, pathspecs: list[str] | None = None) -> str:
    """Diff of the worktree (including untracked files) against base."""
    sh(["git", "add", "-A"], cwd=worktree)
    spec = list(include or ["."]) + [f":(exclude){e}" for e in (exclude or [])] + list(pathspecs or [])
    return sh(["git", "diff", "--cached", "--binary", base, "--", *spec], cwd=worktree).stdout


def reset_worktree(worktree: Path, base: str) -> None:
    sh(["git", "reset", "-q", "--hard", base], cwd=worktree)
    sh(["git", "clean", "-fdq", "-e", ".venv", "-e", ".taskforge"], cwd=worktree)
