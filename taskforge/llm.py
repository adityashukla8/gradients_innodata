"""LLM backend: Claude via the Claude Code CLI in headless mode.

Two call styles:
  * structured(): a single answer validated against a JSON schema (ideation,
    review). Read-only tools let the model ground itself in the repository.
  * agent(): an autonomous coding session inside a git worktree (implement a
    feature, write tests, repair failures). Sessions can be resumed so that
    repair rounds keep their context.

Authentication: whatever the local `claude` CLI uses (a Claude subscription
login, or ANTHROPIC_API_KEY). Every call is logged (prompt, result, cost,
model) under <run>/llm/ for provenance.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .util import log, write_json

READ_TOOLS = ["Read", "Glob", "Grep", "Bash(git log:*)", "Bash(git show:*)", "Bash(git grep:*)",
              "Bash(ls:*)"]
AGENT_TOOLS = ["Read", "Edit", "Write", "Glob", "Grep",
               "Bash(.venv/bin/python:*)", "Bash(.venv/bin/python -m pytest:*)",
               "Bash(.venv/bin/pytest:*)", "Bash(git status:*)", "Bash(git diff:*)",
               "Bash(git stash:*)", "Bash(git log:*)", "Bash(git show:*)", "Bash(ls:*)"]


@dataclass
class LLMResult:
    text: str
    structured: dict | None
    session_id: str | None
    cost_usd: float
    model: str
    turns: int
    ok: bool


class ClaudeCode:
    def __init__(self, model: str | None = None, log_dir: Path | None = None,
                 effort: str | None = None):
        self.model = model
        self.effort = effort
        self.log_dir = log_dir
        self.total_cost = 0.0
        self.calls = 0
        self.models_used: set[str] = set()

    def _env(self) -> dict:
        env = dict(os.environ)
        # allow running the factory from inside another Claude Code session
        for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID",
                  "CLAUDE_CODE_CHILD_SESSION"):
            env.pop(k, None)
        return env

    def _base_cmd(self) -> list[str]:
        cmd = ["claude", "-p", "--output-format", "json", "--strict-mcp-config",
               "--setting-sources", "project"]
        if self.model:
            cmd += ["--model", self.model]
        if self.effort:
            cmd += ["--effort", self.effort]
        return cmd

    def _call(self, cmd: list[str], prompt: str, cwd: Path, tag: str, timeout: int,
              retries: int = 2) -> LLMResult:
        last_err = ""
        for attempt in range(retries + 1):
            t0 = time.time()
            try:
                proc = subprocess.run(cmd, input=prompt, cwd=cwd, text=True, capture_output=True,
                                      timeout=timeout, env=self._env())
            except subprocess.TimeoutExpired:
                last_err = f"timeout after {timeout}s"
                log(f"{tag}: {last_err} (attempt {attempt + 1})", stage="llm")
                continue
            try:
                data = json.loads(proc.stdout)
            except json.JSONDecodeError:
                last_err = (proc.stdout[-1500:] + proc.stderr[-1500:]).strip()
                log(f"{tag}: unparseable output (attempt {attempt + 1}): {last_err[:300]}", stage="llm")
                time.sleep(5 * (attempt + 1))
                continue
            models = list((data.get("modelUsage") or {}).keys())
            main_model = max(models, key=lambda m: data["modelUsage"][m].get("costUSD", 0)) if models else "?"
            res = LLMResult(
                text=data.get("result", "") or "",
                structured=data.get("structured_output"),
                session_id=data.get("session_id"),
                cost_usd=float(data.get("total_cost_usd") or 0.0),
                model=main_model,
                turns=int(data.get("num_turns") or 0),
                ok=not data.get("is_error", False),
            )
            self.total_cost += res.cost_usd
            self.calls += 1
            self.models_used.add(res.model)
            if self.log_dir:
                write_json(self.log_dir / f"{int(t0)}-{tag}.json", {
                    "tag": tag, "cwd": str(cwd), "cmd": cmd[:3] + ["..."], "prompt": prompt,
                    "result": res.text, "structured": res.structured, "session_id": res.session_id,
                    "cost_usd": res.cost_usd, "model": res.model, "turns": res.turns,
                    "seconds": round(time.time() - t0, 1), "ok": res.ok,
                })
            log(f"{tag}: {res.turns} turns, ${res.cost_usd:.2f}, {time.time() - t0:.0f}s, model={res.model}",
                stage="llm")
            if res.ok:
                return res
            last_err = res.text[:500]
        raise RuntimeError(f"LLM call {tag} failed: {last_err}")

    def structured(self, prompt: str, schema: dict, *, cwd: Path, tag: str,
                   tools: list[str] | None = None, timeout: int = 1200) -> dict:
        cmd = self._base_cmd() + ["--no-session-persistence", "--json-schema", json.dumps(schema),
                                  "--permission-mode", "default",
                                  "--allowedTools", ",".join(tools if tools is not None else READ_TOOLS),
                                  "--disallowedTools", "Edit,Write,NotebookEdit,WebFetch,WebSearch,Agent"]
        res = self._call(cmd, prompt, cwd, tag, timeout)
        if res.structured is None:
            try:
                return json.loads(res.text)
            except json.JSONDecodeError as e:
                raise RuntimeError(f"{tag}: no structured output") from e
        return res.structured

    def agent(self, prompt: str, *, cwd: Path, tag: str, resume: str | None = None,
              timeout: int = 2700) -> LLMResult:
        # Sandboxed: edits are accepted only inside the worktree (cwd); shell access is
        # limited to the worktree's virtualenv (tests) and read-only/stash git commands.
        cmd = self._base_cmd() + ["--permission-mode", "acceptEdits",
                                  "--allowedTools", ",".join(AGENT_TOOLS),
                                  "--disallowedTools", "WebFetch,WebSearch,Agent"]
        if resume:
            cmd += ["--resume", resume]
        return self._call(cmd, prompt, cwd, tag, timeout, retries=1)
