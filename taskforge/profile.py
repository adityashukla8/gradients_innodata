"""Repository profiles: the only place repository-specific facts live."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Profile:
    path: Path
    name: str
    url: str
    base_ref: str
    base_commit: str
    license: str
    language: str
    summary: str
    source_dirs: list[str]
    test_dir: str
    changelog: str | None
    base_image: str
    apt_packages: list[str]
    dev_requirements: list[str]
    install: str
    test_runner: str
    test_paths: list[str]
    test_args: list[str]
    host_setup: list[str]
    host_test_cmd: str
    protected_paths: list[str] = field(default_factory=list)
    tamper_patterns: list[str] = field(default_factory=list)
    conftest_dirs: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)

    @property
    def short_commit(self) -> str:
        return self.base_commit[:12]

    @property
    def image_tag(self) -> str:
        return f"taskforge-{self.name}-verifier:{self.short_commit}"

    def template_vars(self) -> dict[str, str]:
        return {
            "base_image": self.base_image,
            "apt_packages": " ".join(self.apt_packages),
            "repo_url": self.url,
            "base_commit": self.base_commit,
            "dev_requirements": " ".join(self.dev_requirements),
            "install": self.install,
        }


def load_profile(path: str | Path) -> Profile:
    path = Path(path)
    data = tomllib.loads(path.read_text())
    repo, env, tests, host = data["repo"], data["environment"], data["tests"], data["host"]
    if len(repo["base_commit"]) != 40:
        raise ValueError("base_commit must be the full 40-character hash")
    return Profile(
        path=path,
        name=repo["name"],
        url=repo["url"],
        base_ref=repo.get("base_ref", ""),
        base_commit=repo["base_commit"],
        license=repo["license"],
        language=repo["language"],
        summary=repo.get("summary", ""),
        source_dirs=repo["source_dirs"],
        test_dir=repo["test_dir"],
        changelog=repo.get("changelog"),
        base_image=env["base_image"],
        apt_packages=env["apt_packages"],
        dev_requirements=env["dev_requirements"],
        install=env["install"],
        test_runner=tests["runner"],
        test_paths=tests["paths"],
        test_args=tests.get("args", []),
        host_setup=host["setup"],
        host_test_cmd=host["test_cmd"],
        protected_paths=data.get("grading", {}).get("protected_paths", []),
        tamper_patterns=data.get("grading", {}).get("tamper_patterns", []),
        conftest_dirs=data.get("grading", {}).get("conftest_dirs", [repo["test_dir"]]),
        raw=data,
    )
