"""Visual Task Factory: scenes -> Harbor task packages (image + question + verifiable answer)."""
from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Callable

from ..common import sha256_bytes
from ..harbor import write_task
from .scenes import DIFFICULTIES, QTYPES, make_scene

HERE = Path(__file__).parent

DOCKERFILE = """FROM python:3.12-slim
WORKDIR /app
COPY image.png /app/image.png
RUN mkdir -p /logs/verifier /logs/agent
"""

TEST_SH = """#!/bin/bash
# Harbor verifier entrypoint. Reward contract: write a number to /logs/verifier/reward.txt
set -uo pipefail
mkdir -p /logs/verifier
python3 /tests/verify.py --app /app --tests /tests --logs /logs/verifier
[ -f /logs/verifier/reward.txt ] || echo 0 > /logs/verifier/reward.txt
"""

SOLVE_SH = """#!/bin/bash
# Oracle solution: write the constructed ground-truth answer.
set -euo pipefail
echo "{answer}" > /app/answer.txt
"""

INSTRUCTION = """# Visual question ({qtype}, {difficulty})

An image is available at `/app/image.png`. Look at it carefully and answer the question below.

**Question:** {question}

Write **only** your final answer to `/app/answer.txt` (a single line, no explanation).
"""


class Ledger:
    """Append-only contamination ledger: refuses to emit an image/param set it has produced before."""

    def __init__(self, path: Path):
        self.path = path
        self.seen = set()
        if path.exists():
            self.seen = {json.loads(l)["sha256"] for l in path.read_text().splitlines() if l.strip()}

    def add(self, sha: str, task: str) -> bool:
        if sha in self.seen:
            return False
        self.seen.add(sha)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as fh:
            fh.write(json.dumps({"sha256": sha, "task": task}) + "\n")
        return True


def generate_visual_tasks(*, out_dir: Path, n: int = 12, seed: int = 7, difficulty: str = "mixed",
                          qtypes: tuple[str, ...] = QTYPES, log: Callable[[str], None] = print) -> list[Path]:
    ledger = Ledger(out_dir / "ledger.jsonl")
    made: list[Path] = []
    i = 0
    guard = 0
    while len(made) < n and guard < n * 5:
        guard += 1
        qtype = qtypes[i % len(qtypes)]
        diff = difficulty if difficulty != "mixed" else DIFFICULTIES[(i // len(qtypes)) % len(DIFFICULTIES)]
        scene_seed = seed * 100003 + i
        i += 1
        scene = make_scene(scene_seed, qtype, diff)
        buf = io.BytesIO()
        scene.image.save(buf, format="PNG")
        png = buf.getvalue()
        sha = sha256_bytes(png)
        short = f"visual-{qtype.replace('_', '-')}-{diff}-s{seed}-{len(made) + 1:03d}"
        if not ledger.add(sha, short):
            log(f"[visual] skip duplicate scene (seed {scene_seed})")
            continue
        task_dir = out_dir / "tasks" / "visual" / short
        write_task(
            task_dir, name=f"taskforge/{short}",
            description=f"Synthetic {qtype} question ({diff}); answer constructed from the drawn layout.",
            instruction=INSTRUCTION.format(qtype=qtype, difficulty=diff, question=scene.question),
            dockerfile=DOCKERFILE, test_sh=TEST_SH,
            solve_sh=SOLVE_SH.format(answer=scene.answer),
            keywords=["visual", "multimodal", qtype, "synthetic", "taskforge"],
            metadata={
                "kind": "visual", "category": "multimodal-reasoning", "difficulty": diff, "qtype": qtype,
                "seed": scene_seed, "image_sha256": sha, "generator": "taskforge-visual",
                "answer_type": scene.answer_type,
                "difficulty_explanation": {
                    "easy": "clean render, few distractors, labelled values",
                    "medium": "pixel noise, speckle, more distractors, unlabelled bars",
                    "hard": "heavy noise, touching shapes, vertical jitter, dense distractors",
                }[diff],
            },
            environment_files={"image.png": png},
            test_files={
                "verify.py": (HERE / "verify.py").read_text(encoding="utf-8"),
                "expected.json": json.dumps({"answer": scene.answer, "answer_type": scene.answer_type,
                                             "tolerance": 0, "scene": scene.layout}, indent=1),
            },
        )
        made.append(task_dir)
    log(f"[visual] wrote {len(made)} task packages (seed={seed}, difficulty={difficulty})")
    return made
