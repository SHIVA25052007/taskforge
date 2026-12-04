"""Coding Task Factory.

Pipeline (all steps are executed, not assumed):
  1. pin the repo at a baseline commit and run its test-suite twice (flaky tests are discarded);
  2. mine documented functions with the AST miner;
  3. for each seeded candidate: stub the body, re-run the suite, derive
        fail-to-pass  = tests that passed at baseline and now fail   (the feature's tests)
        pass-to-pass  = tests that passed at baseline and still pass (the regression guard);
     reject candidates that break import (suite collapses) or have no / too many F2P tests;
  4. emit a Harbor v0.25-style task package (instruction, Dockerfile, verifier, oracle solution).
"""
from __future__ import annotations

import difflib
import io
import json
import os
import random
import shutil
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Callable

from ..common import run, slug, write
from ..harbor import write_task
from . import spec
from .miner import STUB_MARK, Candidate, break_source, mine

HERE = Path(__file__).parent


def ensure_repo(url: str, cache_dir: Path, local: Path | None = None) -> Path:
    """Return a local clone. Uses `local` if given, else clones `url` into cache_dir."""
    if local and (local / ".git").exists():
        return local
    dest = cache_dir / slug(url.split("github.com/")[-1])
    if not (dest / ".git").exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        r = run(["git", "clone", "--quiet", url, str(dest)], timeout=600)
        if r.returncode:
            raise RuntimeError(f"git clone failed: {r.stderr}")
    return dest


def export_baseline(repo: Path, commit: str, dest: Path) -> None:
    """`git archive` the pinned commit into dest (no .git history -> nothing to leak)."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    import subprocess  # binary output, so not via run()

    proc = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", commit], capture_output=True)
    if proc.returncode:
        raise RuntimeError(f"git archive failed: {proc.stderr.decode()}")
    with tarfile.open(fileobj=io.BytesIO(proc.stdout)) as tf:
        try:
            tf.extractall(dest, filter="data")
        except TypeError:
            tf.extractall(dest)


def run_pytest(app: Path, tests_dir: str, timeout: int = 600) -> tuple[set[str], str, bool]:
    env = dict(os.environ, PYTHONPATH=str(app / "src") + os.pathsep + os.environ.get("PYTHONPATH", ""))
    r = run([sys.executable, "-m", "pytest", tests_dir, "-q", "--tb=no", "-rA", "-p", "no:cacheprovider"],
            cwd=app, env=env, timeout=timeout)
    out = r.stdout + r.stderr
    return {l[7:].strip() for l in out.splitlines() if l.startswith("PASSED ")}, out, r.returncode == 124


def make_diff(old: str, new: str, rel: str) -> str:
    return "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                        fromfile=f"a/{rel}", tofile=f"b/{rel}", n=3))


def tar_dir(path: Path, arcname: str) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(path, arcname=arcname, filter=lambda ti: None if "__pycache__" in ti.name else ti)
    return buf.getvalue()


DOCKERFILE = """FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \\
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# Pin the repo at the verified baseline commit, then DROP git history so the removed
# implementation cannot be recovered with `git log` / `git show`.
RUN git clone --quiet {url} /app && git checkout --quiet {commit} && rm -rf .git
COPY break.patch /tmp/break.patch
RUN git apply /tmp/break.patch && rm /tmp/break.patch
RUN pip install --no-cache-dir -e . pytest \\
    && git init -q && git add -A \\
    && git -c user.name=taskforge -c user.email=taskforge@localhost commit -q -m "baseline: feature stubbed"
RUN mkdir -p /logs/verifier /logs/agent
"""

TEST_SH = """#!/bin/bash
# Harbor verifier entrypoint. Reward contract: write a number to /logs/verifier/reward.txt
set -uo pipefail
mkdir -p /logs/verifier
python /tests/verify.py --app /app --tests /tests --logs /logs/verifier
[ -f /logs/verifier/reward.txt ] || echo 0 > /logs/verifier/reward.txt
"""

SOLVE_SH = """#!/bin/bash
# Oracle solution: re-apply the original implementation.
set -euo pipefail
cd /app
git apply /solution/fix.patch
"""


def generate_coding_tasks(*, repo_url: str, repo_path: Path | None, commit: str, out_dir: Path, n: int = 3,
                          seed: int = 7, tests_dir: str = "tests", min_f2p: int = 2, max_f2p: int = 40,
                          max_attempts: int = 24, allow_indirect: bool = False, globs=("src/**/*.py",), use_llm: bool = False,
                          log: Callable[[str], None] = print) -> list[Path]:
    cache = out_dir / ".cache"
    repo = ensure_repo(repo_url, cache / "repos", repo_path)
    repo_name = repo_url.rstrip("/").split("/")[-1]
    rev = run(["git", "-C", str(repo), "rev-parse", commit]).stdout.strip()
    if not rev:
        raise RuntimeError(f"commit {commit} not found in {repo}")
    commit = rev

    base = cache / "base" / commit
    export_baseline(repo, commit, base)
    log(f"[coding] baseline {repo_name}@{commit[:10]} exported")

    t0 = time.time()
    p1, _, _ = run_pytest(base, tests_dir)
    mutant_timeout = max(60, int(6 * (time.time() - t0)))     # a mutant that hangs is rejected, not waited for
    p2, _, _ = run_pytest(base, tests_dir)
    stable = p1 & p2
    log(f"[coding] baseline suite: {len(stable)} stable passing tests ({len(p1 ^ p2)} flaky discarded)")
    if len(stable) < 20:
        raise RuntimeError("baseline suite too small or failing; cannot derive F2P/P2P")

    cands = mine(base, globs=globs)
    random.Random(seed).shuffle(cands)
    log(f"[coding] mined {len(cands)} candidate functions; seed={seed}")

    made: list[Path] = []
    attempts = 0
    for cand in cands:
        if len(made) >= n or attempts >= max_attempts:
            break
        attempts += 1
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "w"
            shutil.copytree(base, work)
            target = work / cand.file
            orig = target.read_text(encoding="utf-8")
            broken = break_source(orig, cand)
            target.write_text(broken, encoding="utf-8")
            passed, _, hung = run_pytest(work, tests_dir, mutant_timeout)
        f2p = sorted(stable - passed)
        p2p = sorted(stable & passed)
        verdict = "ok"
        if hung:
            verdict = f"rejected: stubbed run hung (> {mutant_timeout}s)"
        elif len(passed) < 0.6 * len(stable):
            verdict = "rejected: breaks import / collapses suite"
        elif len(f2p) < min_f2p:
            verdict = f"rejected: only {len(f2p)} F2P test(s)"
        elif len(f2p) > max_f2p:
            verdict = f"rejected: {len(f2p)} F2P tests (too broad)"
        elif not allow_indirect and not any(cand.qualname.split(".")[-1].lower() in t.lower() for t in f2p):
            verdict = "rejected: no test names the function (only indirectly covered -> under-specified)"
        if verdict == "ok":
            # mutation check: a lazy `return None` body must NOT satisfy the F2P tests
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp) / "w"
                shutil.copytree(base, work)
                lazy = break_source(orig, cand).replace(
                    f'raise NotImplementedError("{STUB_MARK}: {cand.qualname}")', "return None")
                (work / cand.file).write_text(lazy, encoding="utf-8")
                lazy_passed, _, lazy_hung = run_pytest(work, tests_dir, mutant_timeout)
            if lazy_hung:
                lazy_passed = set(f2p)      # a stub that hangs the suite is not a valid lazy-agent baseline
            survivors = [t for t in f2p if t in lazy_passed]
            if len(survivors) > len(f2p) // 2:
                verdict = f"rejected: lazy `return None` stub still passes {len(survivors)}/{len(f2p)} F2P tests (weak tests)"
        log(f"[coding] candidate {cand.file}::{cand.qualname}: F2P={len(f2p)} P2P={len(p2p)} -> {verdict}")
        if verdict != "ok":
            continue

        name = f"taskforge/{slug(repo_name)}-{slug(cand.qualname)}-s{seed}"
        task_dir = out_dir / "tasks" / "coding" / name.split("/")[1]
        if task_dir.exists():
            shutil.rmtree(task_dir)
        instruction = spec.build_instruction(cand, f2p, repo_name, commit, len(p2p), spec.call_sites(base, cand))
        if use_llm:
            instruction = spec.llm_refine(instruction)
        break_patch = make_diff(orig, broken, cand.file)
        fix_patch = make_diff(broken, orig, cand.file)
        cfg = {"tests_dir": tests_dir, "fail_to_pass": f2p, "pass_to_pass": p2p, "timeout": 600}
        write_task(
            task_dir, name=name,
            description=f"Re-implement `{cand.qualname}` in {repo_name} ({cand.file}); {len(f2p)} target tests, {len(p2p)} regression tests.",
            instruction=instruction,
            dockerfile=DOCKERFILE.format(url=repo_url, commit=commit),
            test_sh=TEST_SH, solve_sh=SOLVE_SH,
            keywords=["coding", "feature-implementation", repo_name, "taskforge"],
            metadata={
                "kind": "coding", "category": "programming", "difficulty": _difficulty(len(f2p), cand),
                "repo_url": repo_url, "baseline_commit": commit, "target_file": cand.file,
                "target_qualname": cand.qualname, "fail_to_pass_count": len(f2p),
                "pass_to_pass_count": len(p2p), "seed": seed, "generator": "taskforge-coding",
                "difficulty_explanation": f"{cand.end - cand.start + 1}-line body removed; {len(f2p)} behaviour tests must pass without regressing {len(p2p)} others.",
            },
            environment_files={"break.patch": break_patch},
            test_files={
                "verify.py": (HERE / "verify.py").read_text(encoding="utf-8"),
                "config.json": json.dumps(cfg, indent=1),
                "pristine_tests.tar.gz": tar_dir(base / tests_dir, tests_dir),
            },
            solution_files={"fix.patch": fix_patch},
        )
        made.append(task_dir)
        log(f"[coding] wrote {task_dir.relative_to(out_dir)}")
    if len(made) < n:
        log(f"[coding] WARNING: produced {len(made)}/{n} tasks after {attempts} attempts")
    return made


def _difficulty(n_f2p: int, cand: Candidate) -> str:
    body = cand.end - cand.start + 1
    score = n_f2p / 4 + body / 12
    return "easy" if score < 3 else "medium" if score < 6 else "hard"
