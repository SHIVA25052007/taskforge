"""Builds the dashboard data model and the self-contained static dashboard (dashboard/index.html)."""
from __future__ import annotations

import base64
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image

from . import runner
from .common import CANARY_GUID, VERSION

TEMPLATE = Path(__file__).with_name("dashboard.html")


def _thumb(png_path: Path) -> str:
    img = Image.open(png_path).convert("RGB")
    img.thumbnail((420, 420))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _truth(task: runner.Task) -> str:
    if task.kind == "visual":
        exp = json.loads((task.dir / "tests" / "expected.json").read_text())
        meta = {k: task.meta[k] for k in ("seed", "image_sha256", "generator") if k in task.meta}
        return (f"expected answer : {exp['answer']}  ({exp['answer_type']}, tolerance {exp['tolerance']})\n"
                f"constructed from: {len(json.dumps(exp['scene']))} bytes of scene layout (tests/expected.json)\n"
                + "\n".join(f"{k:<16}: {v}" for k, v in meta.items()))
    m = task.meta
    cfg = json.loads((task.dir / "tests" / "config.json").read_text())
    return (f"repo            : {m['repo_url']}\nbaseline commit : {m['baseline_commit']}\n"
            f"stubbed         : {m['target_file']}::{m['target_qualname']}\n"
            f"fail-to-pass    : {len(cfg['fail_to_pass'])} tests (must now pass)\n"
            f"pass-to-pass    : {len(cfg['pass_to_pass'])} tests (must not regress)\n"
            f"seed            : {m['seed']}\n\nexample target tests:\n  " + "\n  ".join(cfg["fail_to_pass"][:5]))


def build_data(out_dir: Path) -> dict:
    tasks = runner.load_tasks(out_dir)
    latest_path = out_dir / "results" / "latest.json"
    latest = json.loads(latest_path.read_text()) if latest_path.exists() else None
    trials = latest["trials"] if latest else []
    items = []
    for t in tasks:
        mine = {tr["agent"]: tr for tr in trials if tr["task"] == t.name}
        items.append({
            "name": t.name, "short": t.name.split("/")[1], "kind": t.kind,
            "qtype": t.meta.get("qtype", ""), "difficulty": t.meta.get("difficulty", ""),
            "instruction": t.instruction,
            "image": _thumb(t.dir / "environment" / "image.png") if t.kind == "visual" else None,
            "truth": _truth(t),
            "validation": (latest or {}).get("validation", {}).get(t.name,
                                                                    {"valid": False, "problems": ["not evaluated yet"], "rewards": {}}),
            "results": {a: {"reward": r["reward"], "details": r["details"], "error": r["error"]} for a, r in mine.items()},
        })
    return {
        "version": VERSION, "canary": CANARY_GUID[:8] + "…", "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "run": {"id": latest["run_id"], "time": latest["time"]} if latest else None,
        "agents": latest["agents"] if latest else [], "skipped": latest["skipped_agents"] if latest else {},
        "summary": latest["summary"] if latest else {}, "tasks": items, "regression": runner.regress(out_dir),
    }


def build_dashboard(out_dir: Path) -> Path:
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*__DATA__*/null", json.dumps(build_data(out_dir)).replace("</", "<\\/"))
    dest = out_dir / "dashboard" / "index.html"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(html, encoding="utf-8")
    return dest
