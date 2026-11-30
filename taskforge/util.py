"""Small shared helpers: logging, shell, JSON IO."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

_T0 = time.time()


def log(msg: str, *, stage: str = "") -> None:
    stamp = f"{time.time() - _T0:7.1f}s"
    prefix = f"[{stage}] " if stage else ""
    print(f"{stamp} {prefix}{msg}", file=sys.stderr, flush=True)


def sh(cmd: list[str] | str, cwd: Path | str | None = None, check: bool = True,
       capture: bool = True, timeout: float | None = None, env: dict | None = None,
       input: str | None = None) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), text=True,
                         capture_output=capture, timeout=timeout, env=env, input=input)
    if check and res.returncode != 0:
        raise RuntimeError(f"command failed ({res.returncode}): {cmd}\n{res.stdout}\n{res.stderr}")
    return res


def read_json(path: Path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    return json.loads(path.read_text())


def write_json(path: Path, data) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=False) + "\n")


def slugify(text: str, max_len: int = 40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(s) <= max_len:
        return s
    cut = s[: max_len + 1].rfind("-")
    return s[: cut if cut > max_len // 2 else max_len].rstrip("-")
