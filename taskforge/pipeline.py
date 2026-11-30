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

from . import ideate, mutation, spec, synthesize, validate
from .analyze import analyze
from .docker_env import VerifierImage
from .llm import ClaudeCode
from .package import harbor_lint, write_task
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
                 workers: int = 3, seed: int = 0):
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
            counts = {}
            for v in r["outcomes"].values():
                counts[v] = counts.get(v, 0) + 1
            baseline = {"base_commit": self.p.base_commit, "outcome_counts": counts,
                        "failed": sorted(t for t, v in r["outcomes"].items() if v == "failed")}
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
        cands = ideate.propose(self.llm, self.p, self.base_dir, analysis, upstream, n_candidates)
        for c in cands:
            c["novelty"] = ideate.novelty_check(c, self.repo, self.p, head)
        write_json(self.run_dir / "candidates.json", {"upstream_head": head, "candidates": cands})
        ordered = ideate.select_diverse(cands, len(cands))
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
            session = res.session_id
            rec["implement_summary"] = res.text[-4000:]
            new_files = set()

            def snapshot():
                ch = synthesize.split_change(self.p, wt)
                nf = {f for f in ch["hidden_tests"]
                      if sh(["git", "cat-file", "-e", f"{self.p.base_commit}:{f}"], cwd=wt,
                            check=False).returncode != 0}
                return ch, nf

            # ---- validate / repair
            for rnd in range(REPAIR_ROUNDS + 1):
                change, new_files = snapshot()
                v = validate.validate(self.image, self.p, work, change["solution_patch"],
                                      change["hidden_tests"], new_files)
                rec["rounds"].append({"stage": "validate", "round": rnd, "ok": v["ok"],
                                      "counts": v["counts"], "issues": v["issues"]})
                log(f"{tag} validation round {rnd}: ok={v['ok']} f2p={v['counts']['fail_to_pass']} "
                    f"issues={len(v['issues'])}", stage="build")
                if v["ok"] or rnd == REPAIR_ROUNDS:
                    break
                res = self.llm.agent(REPAIR_PROMPT.format(runs=validate.ORACLE_RUNS,
                                                          issues="\n\n".join(v["issues"])),
                                     cwd=wt, tag=f"{tag}-repair{rnd}", resume=session)
                session = res.session_id or session
            if not v["ok"]:
                rec.update(status="rejected", reason="validation failed after repairs: " + " | ".join(v["issues"])[:1500])
                return rec

            # ---- mutation testing / hardening
            def mutate(change, v, label):
                bundle = validate.write_tests_bundle(work / f"mut_tests_{label}", self.p, change["hidden_tests"],
                                                     v["fail_to_pass"], v["pass_to_pass"])
                muts = mutation.generate(wt, self.p, seed=self.seed)
                return mutation.run(self.image, bundle, muts, work), muts

            mrep, muts = mutate(change, v, "r0")
            rec["mutation_initial"] = {k: mrep[k] for k in ("total", "killed", "score")}
            if mrep["score"] is not None and mrep["score"] < MUTATION_TARGET:
                good = (change, v, mrep)
                res = self.llm.agent(HARDEN_PROMPT.format(survivors=mutation.survivors_prompt(mrep, muts)),
                                     cwd=wt, tag=f"{tag}-harden", resume=session)
                session = res.session_id or session
                change2, nf2 = snapshot()
                v2 = validate.validate(self.image, self.p, work, change2["solution_patch"],
                                       change2["hidden_tests"], nf2)
                rec["rounds"].append({"stage": "harden-validate", "ok": v2["ok"], "counts": v2["counts"],
                                      "issues": v2["issues"]})
                if v2["ok"]:
                    mrep2, _ = mutate(change2, v2, "r1")
                    if mrep2["score"] >= mrep["score"]:
                        change, v, mrep, new_files = change2, v2, mrep2, nf2
                    else:
                        change, v, mrep = good
                        self._materialize(wt, change["solution_patch"], change["hidden_tests"])
                else:
                    change, v, mrep = good
                    self._materialize(wt, change["solution_patch"], change["hidden_tests"])
                write_json(work / "mutation.json", mrep)
            rec["mutation"] = {k: mrep[k] for k in ("total", "killed", "score")}

            # ---- requirement document
            sp = spec.write_and_review(self.llm, self.p, wt, work, change["solution_patch"],
                                       sorted(change["hidden_tests"]), v["fail_to_pass"], tag=tag)
            rec["spec"] = {"pass": sp["pass"], "history": sp["history"],
                           "realism": sp["review"].get("realism"),
                           "overconstraining_tests": sp["review"].get("test_quality", {}).get("overconstraining_tests", [])}

            # ---- package
            meta = {
                "title": cand["title"], "axis": cand["axis"], "change_type": cand["change_type"],
                "primary_module": cand["primary_module"], "difficulty": cand["difficulty"],
                "fail_to_pass_count": len(v["fail_to_pass"]), "pass_to_pass_count": len(v["pass_to_pass"]),
                "mutation_score": mrep["score"] if mrep["score"] is not None else -1.0,
                "mutants_killed": mrep["killed"], "mutants_total": mrep["total"],
                "spec_review_pass": sp["pass"], "generator_model": ",".join(sorted(self.llm.models_used)) or (self.llm.model or "default"),
                "novelty": cand.get("novelty", {}).get("verdict", "unknown"),
            }
            dest = self.run_dir / "dataset" / cand["task_id"]
            write_task(dest, self.p, cand["task_id"], sp["instruction"], change["solution_patch"],
                       change["hidden_tests"], v["fail_to_pass"], v["pass_to_pass"], meta)
            lint = harbor_lint(dest, harbor_bin())
            matrix = validate.matrix_check(self.image, dest / "tests", change["solution_patch"])
            rec.update(lint=lint, local_matrix=matrix, counts=v["counts"],
                       hidden_files=sorted(change["hidden_tests"]), new_test_files=sorted(new_files))
            ok = lint["exit_code"] == 0 and matrix["ok"]
            rec["status"] = "accepted" if ok else "rejected"
            if not ok:
                rec["reason"] = f"lint={lint['exit_code']} matrix={matrix}"
                import shutil
                shutil.rmtree(dest, ignore_errors=True)
            return rec
        except Exception as e:  # keep the factory running; record the failure
            rec.update(status="error", reason=f"{type(e).__name__}: {e}"[:2000])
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
                                                      "counts")} for r in results],
                   "llm_calls": self.llm.calls, "llm_cost_usd": round(self.llm.total_cost, 2)}
        write_json(self.run_dir / "factory_summary.json", summary)
        return summary
