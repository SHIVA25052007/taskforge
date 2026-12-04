"""Evaluation runner: executes agents against task packages with the *same* verifier that ships in
each package (tests/verify.py), computes accuracy metrics, derives task validity, tracks regressions.

Note: trials run in local sandboxes (temp dirs), not Docker, so the runner works anywhere. The
packages themselves are plain Harbor tasks and can be executed with `harbor run -p <task_dir>`.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .agents import AgentUnavailable, get_agent
from .coding.generator import ensure_repo, export_baseline
from .common import CANARY_GUID, run
from .harbor import check_layout

VALIDATION_AGENTS = ("oracle", "null", "naive")


@dataclass
class Task:
    dir: Path
    name: str
    kind: str
    meta: dict
    instruction: str


def load_tasks(out_dir: Path) -> list[Task]:
    tasks = []
    for toml_path in sorted((out_dir / "tasks").glob("*/*/task.toml")):
        cfg = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        d = toml_path.parent
        tasks.append(Task(d, cfg["task"]["name"], cfg["metadata"]["kind"], cfg["metadata"],
                          (d / "instruction.md").read_text(encoding="utf-8")))
    return tasks


def _baseline(task: Task, out_dir: Path) -> Path:
    base = out_dir / ".cache" / "base" / task.meta["baseline_commit"]
    if not base.exists():
        repo = ensure_repo(task.meta["repo_url"], out_dir / ".cache" / "repos")
        export_baseline(repo, task.meta["baseline_commit"], base)
    return base


def run_trial(task: Task, agent, out_dir: Path, log_dir: Path) -> dict:
    t0 = time.time()
    res = {"task": task.name, "agent": agent.name, "kind": task.kind, "reward": 0, "details": {}, "error": ""}
    with tempfile.TemporaryDirectory(prefix="tf_trial_") as tmp:
        ws, logs = Path(tmp) / "app", Path(tmp) / "logs"
        try:
            if task.kind == "coding":
                shutil.copytree(_baseline(task, out_dir), ws)
                r = run(["git", "apply", "--whitespace=nowarn", str(task.dir / "environment" / "break.patch")], cwd=ws)
                if r.returncode:
                    raise RuntimeError(f"break.patch failed: {r.stderr}")
                extra = ["--pythonpath", str(ws / "src")]
            else:
                ws.mkdir()
                shutil.copy(task.dir / "environment" / "image.png", ws / "image.png")
                extra = []
            agent.solve(task, ws)
            v = run([sys.executable, str(task.dir / "tests" / "verify.py"), "--app", str(ws),
                     "--tests", str(task.dir / "tests"), "--logs", str(logs), *extra], timeout=900)
            if v.returncode:
                raise RuntimeError(f"verifier crashed: {v.stderr[-400:]}")
            res["reward"] = int((logs / "reward.txt").read_text().strip() or 0)
            res["details"] = json.loads((logs / "details.json").read_text())
            keep = log_dir / task.name.split("/")[1] / agent.name
            keep.mkdir(parents=True, exist_ok=True)
            for f in logs.glob("*"):
                shutil.copy(f, keep / f.name)
        except Exception as exc:  # a crashing agent is a failed trial, not a crashed benchmark
            res["error"] = f"{type(exc).__name__}: {exc}"[:400]
    res["seconds"] = round(time.time() - t0, 2)
    return res


def _acc(trials) -> float | None:
    return round(sum(t["reward"] for t in trials) / len(trials), 4) if trials else None


def summarize(trials: list[dict], tasks: list[Task]) -> dict:
    by_name = {t.name: t for t in tasks}
    out = {}
    for agent in sorted({t["agent"] for t in trials}):
        mine = [t for t in trials if t["agent"] == agent]
        cells: dict[str, list] = {}
        for t in mine:
            task = by_name[t["task"]]
            key = "coding" if task.kind == "coding" else f"visual/{task.meta['difficulty']}"
            cells.setdefault(key, []).append(t)
            if task.kind == "visual":
                cells.setdefault(f"qtype/{task.meta['qtype']}", []).append(t)
        out[agent] = {
            "trials": len(mine), "passed": sum(t["reward"] for t in mine), "accuracy": _acc(mine),
            "by_kind": {k: _acc([t for t in mine if t["kind"] == k]) for k in ("coding", "visual")},
            "cells": {k: _acc(v) for k, v in cells.items()},
            "mean_seconds": round(sum(t.get("seconds", 0) for t in mine) / len(mine), 2),
            "errors": sum(1 for t in mine if t["error"]),
        }
    return out


def derive_validation(trials: list[dict], tasks: list[Task]) -> dict:
    """A task is VALID iff it conforms to the Harbor layout, the oracle solves it, and neither
    the null agent nor the lazy-stub agent passes it."""
    val = {}
    for task in tasks:
        r = {t["agent"]: t for t in trials if t["task"] == task.name}
        problems = check_layout(task.dir)
        if "oracle" in r and r["oracle"]["reward"] != 1:
            problems.append("oracle (reference solution) does not pass")
        for weak in ("null", "naive"):
            if weak in r and r[weak]["reward"] != 0:
                problems.append(f"{weak} agent passes - tests do not check behaviour")
        missing = [a for a in ("oracle", "null") if a not in r]
        if missing:
            problems.append(f"not yet validated: no {'/'.join(missing)} trial")
        val[task.name] = {
            "valid": not problems, "problems": problems,
            "rewards": {a: r[a]["reward"] for a in r if a in VALIDATION_AGENTS},
            "details": {a: r[a]["details"] for a in r if a in VALIDATION_AGENTS},
        }
    return val


def evaluate(out_dir: Path, agent_names: list[str], log: Callable[[str], None] = print) -> dict:
    tasks = load_tasks(out_dir)
    if not tasks:
        raise RuntimeError(f"no tasks under {out_dir}/tasks - run `taskforge generate` first")
    names = list(dict.fromkeys([*VALIDATION_AGENTS, *agent_names]))
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    log_dir = out_dir / "runs" / run_id / "logs"
    agents, skipped = [], {}
    for n in names:
        try:
            agents.append(get_agent(n))
        except AgentUnavailable as exc:
            skipped[n] = str(exc)
            log(f"[run] agent {n} skipped: {exc}")
    trials: list[dict] = []
    for task in tasks:
        for agent in agents:
            if task.kind not in agent.kinds:
                continue
            t = run_trial(task, agent, out_dir, log_dir)
            trials.append(t)
            log(f"[run] {task.name.split('/')[1]:<44} {agent.name:<7} reward={t['reward']} ({t['seconds']}s)"
                + (f" ERROR {t['error']}" if t["error"] else ""))
    validation = derive_validation(trials, tasks)
    for tname, v in validation.items():
        p = out_dir / "validation" / f"{tname.split('/')[1]}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(v, indent=1))
    result = {
        "run_id": run_id, "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "agents": [a.name for a in agents], "skipped_agents": skipped, "trials": trials,
        "summary": summarize(trials, tasks), "validation": validation,
        "validity_rate": round(sum(v["valid"] for v in validation.values()) / len(validation), 4),
    }
    for p in (out_dir / "runs" / run_id / "results.json", out_dir / "results" / "latest.json"):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(result, indent=1))
    hist = {"run_id": run_id, "time": result["time"],
            "rewards": {t["task"]: {} for t in trials}}
    for t in trials:
        hist["rewards"][t["task"]][t["agent"]] = t["reward"]
    with (out_dir / "results" / "history.jsonl").open("a") as fh:
        fh.write(json.dumps(hist) + "\n")
    log(f"[run] done: {len(trials)} trials, validity {result['validity_rate']:.0%}, run {run_id}")
    return result


def regress(out_dir: Path) -> dict:
    """Compare the two most recent runs; any (task, agent) whose reward changed is reported."""
    path = out_dir / "results" / "history.jsonl"
    runs = [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []
    if len(runs) < 2:
        return {"status": "no-baseline", "compared": None, "changes": [],
                "message": "only one run so far - nothing to compare yet"}
    prev, cur = runs[-2], runs[-1]
    changes = []
    for task, agents in cur["rewards"].items():
        for agent, reward in agents.items():
            before = prev["rewards"].get(task, {}).get(agent)
            if before is not None and before != reward:
                changes.append({"task": task, "agent": agent, "before": before, "after": reward,
                                "kind": "regression" if reward < before else "improvement"})
    n_reg = sum(c["kind"] == "regression" for c in changes)
    return {"status": "regressions" if n_reg else "clean", "compared": [prev["run_id"], cur["run_id"]],
            "changes": changes, "message": f"{n_reg} regression(s), {len(changes) - n_reg} improvement(s)"}


def leakcheck(target: Path, out_dir: Path) -> dict:
    """Scan files for the TaskForge canary GUID, task names and image hashes (benchmark contamination)."""
    needles = {CANARY_GUID: "canary"}
    for t in load_tasks(out_dir):
        needles[t.name] = "task-name"
        if t.meta.get("image_sha256"):
            needles[t.meta["image_sha256"]] = "image-hash"
    files = [target] if target.is_file() else [p for p in target.rglob("*") if p.is_file()]
    hits = []
    for f in files:
        try:
            if f.stat().st_size > 20_000_000:
                continue
            text = f.read_bytes().decode("utf-8", errors="ignore")
        except OSError:
            continue
        for needle, kind in needles.items():
            if needle in text:
                hits.append({"file": str(f), "kind": kind, "needle": needle})
    return {"scanned": len(files), "hits": hits, "clean": not hits}
