"""The factory pipeline: repository -> validated Harbor task packages.

prepare -> ideate -> (per candidate, in parallel)
  implement -> validate/repair -> mutation/harden -> spec write/review -> package/lint/matrix
-> dataset -> Harbor nop/oracle matrix -> variation + validation report

Every stage writes its artefacts under runs/<run_id>/ so a run is inspectable
and resumable; finished candidates are skipped when the run is resumed.
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import shutil

from . import calibrate, ideate, mutation, spec, synthesize, validate
from .analyze import analyze
from .docker_env import VerifierImage
from .llm import ClaudeCode
from .package import harbor_lint, task_toml, write_task
from .profile import Profile
from .repo import RepoManager, reset_worktree
from .util import log, read_json, sh, slugify, write_json
from .harbor_runner import harbor_bin

REPAIR_ROUNDS = 2
MUTATION_TARGET = 0.8

REPAIR_PROMPT = """Validation of your work in the clean verifier environment (fresh checkout of the
base commit, your source change applied as a patch, your test file(s) added, pinned
dependencies, no network, run {runs} times) found these problems:

{issues}

Fix them, in the implementation or in the tests as appropriate. Keep the feature's
scope and design. Re-run the entire test-suite, and confirm the new tests fail
without the implementation. Reply with an updated summary of the public interface,
behaviour rules and exact asserted strings."""

HARDEN_PROMPT = """Mutation testing deliberately broke your implementation in small ways and re-ran
your feature tests. These mutants SURVIVED (all feature tests still passed):

{survivors}

For each surviving mutant that changes behaviour the feature is supposed to have,
add or strengthen tests in your feature test file so the mutant would be detected.
Test through the public API only. If a mutant is equivalent (no observable
behaviour change) or only affects behaviour that is not part of the feature,
leave it. Do not change the implementation unless you discover a real bug.
Re-run the entire test-suite. Reply with an updated summary."""


class Factory:
    def __init__(self, profile: Profile, root: Path, run_id: str, model: str | None = None,
                 workers: int = 3, seed: int = 0, exclude_from: list[Path] | None = None,
                 calibrate: bool = True, probe_models: tuple[str, str] = ("haiku", "opus")):
        self.p = profile
        self.root = root
        self.run_dir = root / "runs" / run_id
        self.run_id = run_id
        self.workers = workers
        self.seed = seed
        self.repo = RepoManager(profile, root / ".cache")
        self.image = VerifierImage(profile)
        self.llm = ClaudeCode(model=model, log_dir=self.run_dir / "llm")
        self.lock = threading.Lock()
        self.exclude_from = list(exclude_from or [])
        self.calibrate = calibrate
        self.probe_models = probe_models

    # ------------------------------------------------------------------ stages
    def prepare(self) -> dict:
        self.repo.ensure_clone()
        base = self.repo.add_worktree(self.run_dir / "base") if not (self.run_dir / "base" / ".git").exists() \
            else self.run_dir / "base"
        self.base_dir = base
        analysis = read_json(self.run_dir / "analysis.json")
        if analysis is None:
            analysis = analyze(base, self.p)
            write_json(self.run_dir / "analysis.json", analysis)
        self.image.build()
        baseline = read_json(self.run_dir / "baseline.json")
        if baseline is None:
            probe = validate.write_tests_bundle(self.run_dir / "baseline_tests", self.p, {}, [], [])
            r = self.image.grade(probe, None)
            if not r.get("outcomes"):
                # never spend LLM calls on a run whose grading environment cannot run tests
                raise RuntimeError("baseline test run produced no outcomes: the verifier environment is "
                                   f"broken ({str(r.get('error') or r)[:500]})")
            failed = {t for t, v in r["outcomes"].items() if v == "failed"}
            flaky = []
            if failed:  # retry once: only consistent failures mean a broken base commit
                r2 = self.image.grade(probe, None)
                still = {t for t, v in r2["outcomes"].items() if v == "failed"}
                flaky, failed = sorted(failed - still), still & failed
            counts = {}
            for v in r["outcomes"].values():
                counts[v] = counts.get(v, 0) + 1
            baseline = {"base_commit": self.p.base_commit, "outcome_counts": counts,
                        "failed": sorted(failed), "flaky": flaky}
            write_json(self.run_dir / "baseline.json", baseline)
            log(f"baseline test-suite at base commit: {counts}", stage="prepare")
        if baseline["failed"]:
            raise RuntimeError(f"existing tests fail at the base commit: {baseline['failed'][:10]}")
        return analysis

    def ideate(self, analysis: dict, n_tasks: int, n_candidates: int) -> list[dict]:
        sel_path = self.run_dir / "selected.json"
        if sel_path.exists():
            return read_json(sel_path)
        head = self.repo.upstream_head()
        upstream = ideate.upstream_changes(self.repo, self.p, head)
        existing = ideate.load_existing(self.exclude_from)
        cands = ideate.propose(self.llm, self.p, self.base_dir, analysis, upstream, n_candidates,
                               existing=existing)
        for c in cands:
            c["novelty"] = ideate.novelty_check(c, self.repo, self.p, head)
            c["duplicate_of"] = ideate.overlaps_existing(c, existing)
        write_json(self.run_dir / "candidates.json", {"upstream_head": head, "candidates": cands})
        ordered = ideate.select_diverse(cands, len(cands), existing=existing)
        for c in ordered:
            c["test_file"] = synthesize.test_file_for(self.p, c)
            c["task_id"] = f"{self.p.name}-{slugify(c['title'], 36)}"
        write_json(sel_path, ordered)
        return ordered

    # ------------------------------------------------------------- candidate
    def _materialize(self, wt: Path, solution: str, hidden: dict[str, str]) -> None:
        reset_worktree(wt, self.p.base_commit)
        if solution.strip():
            sh(["git", "apply", "--whitespace=nowarn", "-"], cwd=wt, input=solution)
        for rel, text in hidden.items():
            (wt / rel).parent.mkdir(parents=True, exist_ok=True)
            (wt / rel).write_text(text)

    def _snapshot(self, wt: Path):
        ch = synthesize.split_change(self.p, wt)
        nf = {f for f in ch["hidden_tests"]
              if sh(["git", "cat-file", "-e", f"{self.p.base_commit}:{f}"], cwd=wt, check=False).returncode != 0}
        return ch, nf

    def _develop(self, cand: dict, wt: Path, work: Path, tag: str, session: str | None, rec: dict,
                 label: str) -> dict:
        """validate/repair -> mutation/harden -> spec -> package -> lint -> local matrix."""
        st = {"ok": False, "session": session, "label": label}
        # ---- validate / repair
        for rnd in range(REPAIR_ROUNDS + 1):
            change, new_files = self._snapshot(wt)
            v = validate.validate(self.image, self.p, work, change["solution_patch"],
                                  change["hidden_tests"], new_files)
            rec["rounds"].append({"stage": f"{label}-validate", "round": rnd, "ok": v["ok"],
                                  "counts": v["counts"], "issues": v["issues"]})
            log(f"{tag} [{label}] validation round {rnd}: ok={v['ok']} f2p={v['counts']['fail_to_pass']} "
                f"issues={len(v['issues'])}", stage="build")
            if v["ok"] or rnd == REPAIR_ROUNDS:
                break
            res = self.llm.agent(REPAIR_PROMPT.format(runs=validate.ORACLE_RUNS, issues="\n\n".join(v["issues"])),
                                 cwd=wt, tag=f"{tag}-{label}-repair{rnd}", resume=st["session"],
                                 extra_tools=self.p.agent_commands)
            st["session"] = res.session_id or st["session"]
        if not v["ok"]:
            st["reason"] = "validation failed after repairs: " + " | ".join(v["issues"])[:1500]
            return st

        # ---- mutation testing / hardening
        def mutate(change, v, mlabel):
            bundle = validate.write_tests_bundle(work / f"mut_tests_{label}_{mlabel}", self.p,
                                                 change["hidden_tests"], v["fail_to_pass"], v["pass_to_pass"])
            muts = mutation.generate(wt, self.p, seed=self.seed)
            return mutation.run(self.image, bundle, muts, work), muts

        mrep, muts = mutate(change, v, "r0")
        st["mutation_initial"] = {k: mrep[k] for k in ("total", "killed", "score")}
        if mrep["score"] is not None and mrep["score"] < MUTATION_TARGET:
            good = (change, v, mrep, new_files)
            res = self.llm.agent(HARDEN_PROMPT.format(survivors=mutation.survivors_prompt(mrep, muts)),
                                 cwd=wt, tag=f"{tag}-{label}-harden", resume=st["session"],
                                 extra_tools=self.p.agent_commands)
            st["session"] = res.session_id or st["session"]
            change2, nf2 = self._snapshot(wt)
            v2 = validate.validate(self.image, self.p, work, change2["solution_patch"], change2["hidden_tests"], nf2)
            rec["rounds"].append({"stage": f"{label}-harden-validate", "ok": v2["ok"], "counts": v2["counts"],
                                  "issues": v2["issues"]})
            mrep2 = mutate(change2, v2, "r1")[0] if v2["ok"] else None
            if mrep2 is not None and mrep2["score"] >= mrep["score"]:
                change, v, mrep, new_files = change2, v2, mrep2, nf2
            else:
                change, v, mrep, new_files = good
                self._materialize(wt, change["solution_patch"], change["hidden_tests"])
            write_json(work / "mutation.json", mrep)
        st["mutation"] = {k: mrep[k] for k in ("total", "killed", "score")}

        # ---- requirement document
        sp = spec.write_and_review(self.llm, self.p, wt, work, change["solution_patch"],
                                   sorted(change["hidden_tests"]), v["fail_to_pass"], tag=f"{tag}-{label}")
        st["spec"] = {"pass": sp["pass"], "history": sp["history"], "realism": sp["review"].get("realism"),
                      "overconstraining_tests": sp["review"].get("test_quality", {}).get("overconstraining_tests", [])}

        # ---- package
        meta = {
            "title": cand["title"], "axis": cand["axis"], "change_type": cand["change_type"],
            "primary_module": cand["primary_module"], "difficulty_proposed": cand["difficulty"],
            "fail_to_pass_count": len(v["fail_to_pass"]), "pass_to_pass_count": len(v["pass_to_pass"]),
            "mutation_score": mrep["score"] if mrep["score"] is not None else -1.0,
            "mutants_killed": mrep["killed"], "mutants_total": mrep["total"],
            "spec_review_pass": sp["pass"],
            "novelty": cand.get("novelty", {}).get("verdict", "unknown"),
            "escalated": label != "v0",
        }
        dest = self.run_dir / "dataset" / cand["task_id"]
        write_task(dest, self.p, cand["task_id"], sp["instruction"], change["solution_patch"],
                   change["hidden_tests"], v["fail_to_pass"], v["pass_to_pass"], meta)
        lint = harbor_lint(dest, harbor_bin())
        matrix = validate.matrix_check(self.image, dest / "tests", change["solution_patch"])
        st.update(change=change, v=v, mrep=mrep, sp=sp, meta=meta, dest=dest, lint=lint, matrix=matrix,
                  new_files=new_files, ok=lint["exit_code"] == 0 and matrix["ok"])
        if not st["ok"]:
            st["reason"] = f"lint={lint['exit_code']} matrix={matrix}"
        return st

    def _finalize_meta(self, st: dict, extra: dict) -> None:
        meta = dict(st["meta"], **{k: v for k, v in extra.items() if k != "history"},
                    generator_model=",".join(sorted(self.llm.models_used)) or (self.llm.model or "default"))
        (st["dest"] / "task.toml").write_text(task_toml(self.p, st["dest"].name, meta))
        st["meta"] = meta

    def build_candidate(self, cand: dict) -> dict:
        work = self.run_dir / "tasks" / cand["task_id"]
        done = read_json(work / "result.json")
        if done and done.get("status") in ("accepted", "rejected"):
            return done
        work.mkdir(parents=True, exist_ok=True)
        tag = cand["task_id"]
        t0 = time.time()
        rec = {"task_id": cand["task_id"], "candidate": cand, "status": "running", "rounds": []}
        with self.lock:
            wt = self.repo.add_worktree(work / "repo")
        try:
            self.repo.setup_host_env(wt)
            res = synthesize.implement(self.llm, self.p, wt, cand, tag=f"{tag}-implement")
            rec["implement_summary"] = res.text[-4000:]
            st = self._develop(cand, wt, work, tag, res.session_id, rec, "v0")
            if not st["ok"]:
                rec.update(status="rejected", reason=st.get("reason"))
                shutil.rmtree(self.run_dir / "dataset" / cand["task_id"], ignore_errors=True)
                return rec
            extra = {}
            if self.calibrate:
                st, extra = calibrate.run(self, cand, wt, work, tag, st, rec)
            self._finalize_meta(st, extra)
            rec.update(status="accepted", mutation=st["mutation"], mutation_initial=st.get("mutation_initial"),
                       spec=st["spec"], lint=st["lint"], local_matrix=st["matrix"], counts=st["v"]["counts"],
                       hidden_files=sorted(st["change"]["hidden_tests"]), new_test_files=sorted(st["new_files"]),
                       calibration=extra)
            return rec
        except Exception as e:  # keep the factory running; record the failure
            import traceback
            rec.update(status="error", reason=f"{type(e).__name__}: {e}"[:2000], trace=traceback.format_exc()[-3000:])
            log(f"{tag} error: {e}", stage="build")
            return rec
        finally:
            rec["seconds"] = round(time.time() - t0)
            write_json(work / "result.json", rec)

    # ------------------------------------------------------------------- run
    def run(self, n_tasks: int, n_candidates: int) -> dict:
        analysis = self.prepare()
        ordered = self.ideate(analysis, n_tasks, n_candidates)
        accepted, results = [], []
        queue = list(ordered)

        def worker():
            while True:
                with self.lock:
                    if len(accepted) >= n_tasks or not queue:
                        return
                    cand = queue.pop(0)
                rec = self.build_candidate(cand)
                with self.lock:
                    results.append(rec)
                    if rec["status"] == "accepted":
                        accepted.append(rec["task_id"])
                    log(f"{rec['task_id']}: {rec['status']} ({len(accepted)}/{n_tasks} accepted)",
                        stage="factory")

        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            for _ in range(self.workers):
                ex.submit(worker)
        summary = {"run_id": self.run_id, "profile": str(self.p.path), "base_commit": self.p.base_commit,
                   "accepted": accepted,
                   "results": [{k: r.get(k) for k in ("task_id", "status", "reason", "seconds", "mutation",
                                                      "counts", "calibration")} for r in results],
                   }
        # totals from the per-call logs, so a resumed run is counted in full
        from .report import llm_usage
        usage = llm_usage(self.run_dir)
        summary.update(llm_calls=usage["factory"]["calls"], llm_cost_usd=usage["factory"]["cost_usd"],
                       llm_models=usage["factory"]["models"], solver_calls=usage["solvers"]["calls"],
                       solver_cost_usd=usage["solvers"]["cost_usd"])
        write_json(self.run_dir / "factory_summary.json", summary)
        return summary
