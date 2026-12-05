"""Local, fast grading in the same verifier image Harbor builds.

Local validation (baseline / oracle / flakiness / mutation runs) executes the
exact grade.py shipped in every task package, inside an image built from the
same verifier Dockerfile template, with networking disabled.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import tempfile
import uuid
from pathlib import Path
from string import Template

from .profile import Profile
from .util import log, sh

TEMPLATES = Path(__file__).parent / "templates"


def render(name: str, profile: Profile) -> str:
    return Template((TEMPLATES / name).read_text()).substitute(profile.template_vars())


class VerifierImage:
    _slots: dict[str, threading.BoundedSemaphore] = {}

    def __init__(self, profile: Profile):
        self.p = profile
        self.tag = profile.image_tag
        limit = int(os.environ.get("TASKFORGE_MAX_GRADES", profile.raw.get("tests", {}).get("max_parallel", 8)))
        self.slots = VerifierImage._slots.setdefault(self.tag, threading.BoundedSemaphore(limit))

    def exists(self) -> bool:
        return sh(["docker", "image", "inspect", self.tag], check=False).returncode == 0

    def build(self, force: bool = False) -> str:
        if self.exists() and not force:
            return self.tag
        log(f"building verifier image {self.tag}", stage="docker")
        dockerfile = render("verifier.Dockerfile", self.p)
        # local image: same recipe without baking a specific task's tests in
        dockerfile = "\n".join(l for l in dockerfile.splitlines() if not l.startswith("COPY . /tests/"))
        with tempfile.TemporaryDirectory() as ctx:
            (Path(ctx) / "Dockerfile").write_text(dockerfile)
            sh(["docker", "build", "-q", "-t", self.tag, ctx], timeout=1800)
        return self.tag

    def grade(self, tests_dir: Path, patch: str | None, *, mode: str = "full",
              out_dir: Path | None = None, timeout: int = 2400) -> dict:
        """Run grade.py in a fresh container. Returns grading report + outcomes."""
        with self.slots:
            r = self._grade(tests_dir, patch, mode=mode, out_dir=out_dir, timeout=timeout)
            if r.get("timeout"):
                # a shared-machine pause (cpu_governor) can stretch wall time: retry once
                r = self._grade(tests_dir, patch, mode=mode, out_dir=out_dir, timeout=timeout)
            return r

    def _grade(self, tests_dir: Path, patch: str | None, *, mode: str = "full",
               out_dir: Path | None = None, timeout: int = 1200) -> dict:
        # The grading container bind-mounts this directory, and the Docker daemon resolves
        # mount sources on the host. Keep it inside the workspace (mounted at the same path
        # when the factory itself runs in the runner image), never in the caller's /tmp.
        scratch = Path(os.environ.get("TASKFORGE_TMPDIR") or Path.cwd() / ".cache" / "tmp")
        scratch.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="tf-grade-", dir=scratch))
        try:
            logs = work / "logs"
            logs.mkdir()
            patch_file = work / "agent.patch"
            patch_file.write_text(patch or "")
            name = f"tf-grade-{uuid.uuid4().hex[:10]}"
            pin = os.environ.get("TASKFORGE_CPUSET")  # e.g. "11": keep grading on one core
            cmd = ["docker", "run", "--rm", "--name", name, "--network", "none",
                   *(["--cpuset-cpus", pin] if pin else []),
                   "-e", f"TASK_GRADE_MODE={mode}",
                   "-v", f"{tests_dir.resolve()}:/tests:ro",
                   "-v", f"{patch_file}:/logs/artifacts/agent.patch:ro",
                   "-v", f"{logs}:/logs/verifier",
                   self.tag, "bash", "-c", "python3 /tests/grade.py > /logs/verifier/grade.log 2>&1"]
            try:
                res = sh(cmd, check=False, timeout=timeout)
            except subprocess.TimeoutExpired:
                sh(["docker", "rm", "-f", name], check=False)
                return {"reward": None, "timeout": True, "outcomes": {}}
            report = json.loads((logs / "grading_report.json").read_text()) \
                if (logs / "grading_report.json").exists() else {"reward": None, "error": res.stderr[-2000:]}
            report["outcomes"] = json.loads((logs / "outcomes.json").read_text()) \
                if (logs / "outcomes.json").exists() else {}
            if out_dir:
                out_dir.mkdir(parents=True, exist_ok=True)
                for f in logs.iterdir():
                    shutil.copy(f, out_dir / f.name)
            return report
        finally:
            shutil.rmtree(work, ignore_errors=True)
