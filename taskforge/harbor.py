"""Writer and structural checker for Harbor task packages (task.toml schema 1.4).

Layout produced (see https://docs.harborframework.com/tasks/overview):

    <task>/
      instruction.md
      task.toml
      environment/Dockerfile (+ files the Dockerfile COPYs)
      solution/solve.sh      (+ supporting files)
      tests/test.sh          (+ supporting files; must write /logs/verifier/reward.txt)
"""
from __future__ import annotations

import json
import tomllib
from pathlib import Path

from .common import CANARY, write

SCHEMA_VERSION = "1.4"


def _toml(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    return json.dumps(str(value), ensure_ascii=True)  # JSON string == valid TOML basic string


def render_task_toml(*, name, description, keywords, metadata, agent_timeout, verifier_timeout,
                     build_timeout, cpus, memory_mb, storage_mb) -> str:
    lines = [
        f"# {CANARY}",
        f'schema_version = "{SCHEMA_VERSION}"',
        "",
        "[task]",
        f"name = {_toml(name)}",
        f"description = {_toml(description)}",
        'authors = [{ name = "TaskForge" }]',
        f"keywords = {_toml(keywords)}",
        "",
        "[metadata]",
    ]
    lines += [f"{k} = {_toml(v)}" for k, v in metadata.items()]
    lines += [
        "",
        "[verifier]",
        f"timeout_sec = {float(verifier_timeout)}",
        "",
        "[agent]",
        f"timeout_sec = {float(agent_timeout)}",
        "",
        "[environment]",
        f"build_timeout_sec = {float(build_timeout)}",
        f"cpus = {cpus}",
        f"memory_mb = {memory_mb}",
        f"storage_mb = {storage_mb}",
        "",
    ]
    return "\n".join(lines)


def write_task(task_dir: Path, *, name: str, description: str, instruction: str, dockerfile: str,
               test_sh: str, solve_sh: str, metadata: dict, keywords: list[str],
               agent_timeout: float = 1800, verifier_timeout: float = 600, build_timeout: float = 900,
               cpus: int = 2, memory_mb: int = 4096, storage_mb: int = 10240,
               environment_files: dict | None = None, test_files: dict | None = None,
               solution_files: dict | None = None) -> Path:
    """Write a complete Harbor task package. *_files map relative path -> str|bytes."""
    task_dir.mkdir(parents=True, exist_ok=True)
    write(task_dir / "task.toml", render_task_toml(
        name=name, description=description, keywords=keywords, metadata=metadata,
        agent_timeout=agent_timeout, verifier_timeout=verifier_timeout, build_timeout=build_timeout,
        cpus=cpus, memory_mb=memory_mb, storage_mb=storage_mb))
    write(task_dir / "instruction.md", instruction.rstrip() + f"\n\n<!-- {CANARY} -->\n")
    write(task_dir / "environment" / "Dockerfile", f"# {CANARY}\n" + dockerfile)
    write(task_dir / "tests" / "test.sh", test_sh, executable=True)
    write(task_dir / "solution" / "solve.sh", solve_sh, executable=True)
    for sub, files in (("environment", environment_files), ("tests", test_files), ("solution", solution_files)):
        for rel, content in (files or {}).items():
            path = task_dir / sub / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(content, bytes):
                path.write_bytes(content)
            else:
                path.write_text(content, encoding="utf-8")
    return task_dir


def check_layout(task_dir: Path) -> list[str]:
    """Structural conformance check. Returns a list of problems (empty == conforms)."""
    errs: list[str] = []
    required = ["instruction.md", "task.toml", "environment/Dockerfile", "solution/solve.sh", "tests/test.sh"]
    for rel in required:
        if not (task_dir / rel).is_file():
            errs.append(f"missing {rel}")
    if errs:
        return errs
    try:
        cfg = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        return [f"task.toml does not parse: {exc}"]
    if cfg.get("schema_version") != SCHEMA_VERSION:
        errs.append(f"schema_version should be {SCHEMA_VERSION}")
    name = cfg.get("task", {}).get("name", "")
    if "/" not in name:
        errs.append("task.name must look like org/name")
    for section in ("verifier", "agent", "environment"):
        if section not in cfg:
            errs.append(f"task.toml missing [{section}]")
    if not (task_dir / "instruction.md").read_text(encoding="utf-8").strip():
        errs.append("instruction.md is empty")
    if not any(l.strip().upper().startswith("FROM ") for l in
               (task_dir / "environment/Dockerfile").read_text(encoding="utf-8").splitlines()):
        errs.append("Dockerfile has no FROM")
    tests_text = "\n".join(p.read_text(encoding="utf-8", errors="ignore")
                           for p in (task_dir / "tests").rglob("*") if p.suffix in (".sh", ".py"))
    if "/logs/verifier/reward.txt" not in tests_text and "reward.txt" not in tests_text:
        errs.append("verifier never writes /logs/verifier/reward.txt")
    if CANARY not in (task_dir / "instruction.md").read_text(encoding="utf-8"):
        errs.append("canary missing from instruction.md")
    return errs
