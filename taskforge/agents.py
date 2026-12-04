"""Agents evaluated by the runner. Every agent implements solve(task, workdir) and edits the
workspace exactly like a real Harbor agent would (patch /app for coding, write /app/answer.txt for visual).

  oracle  - applies the reference solution          (must score 1.0 -> proves task is solvable)
  null    - does nothing                            (must score 0.0 -> proves task is not trivially passing)
  naive   - lazy stub: returns None / '0'           (must score ~0  -> proves tests check behaviour)
  random  - seeded random guess                     (chance-level baseline for visual tasks)
  cv      - classical computer-vision solver        (non-trivial visual baseline, no ML)
  claude  - Anthropic API model                     (needs ANTHROPIC_API_KEY; skipped otherwise)
"""
from __future__ import annotations

import base64
import hashlib
import os
import random
import re
import textwrap
from pathlib import Path

from .common import run
from .coding.miner import STUB_MARK, find_function


class AgentUnavailable(Exception):
    pass


def _apply_patch(ws: Path, patch: Path) -> None:
    r = run(["git", "apply", "--whitespace=nowarn", str(patch)], cwd=ws)
    if r.returncode:
        raise RuntimeError(f"git apply failed: {r.stderr.strip()}")


class Oracle:
    name = "oracle"
    kinds = ("coding", "visual")

    def solve(self, task, ws: Path) -> None:
        if task.kind == "coding":
            _apply_patch(ws, task.dir / "solution" / "fix.patch")
        else:
            expected = __import__("json").loads((task.dir / "tests" / "expected.json").read_text())
            (ws / "answer.txt").write_text(expected["answer"] + "\n")


class Null:
    name = "null"
    kinds = ("coding", "visual")

    def solve(self, task, ws: Path) -> None:
        return None


class Naive:
    name = "naive"
    kinds = ("coding", "visual")

    def solve(self, task, ws: Path) -> None:
        if task.kind == "coding":
            path = ws / task.meta["target_file"]
            text = path.read_text()
            text = re.sub(rf'^(\s*)raise NotImplementedError\("{re.escape(STUB_MARK)}[^\n]*$', r"\1return None",
                          text, flags=re.M)
            path.write_text(text)
        else:
            (ws / "answer.txt").write_text("0\n")


class RandomGuess:
    name = "random"
    kinds = ("visual",)

    def solve(self, task, ws: Path) -> None:
        rng = random.Random(int(hashlib.sha256(task.name.encode()).hexdigest(), 16) % 2**32)
        q = task.instruction.lower()
        if "how many" in q:
            ans = str(rng.randint(0, 10))
        elif "tallest bar" in q:
            ans = rng.choice("ABCDE")
        elif "value of bar" in q:
            ans = str(rng.randint(1, 10) * 10)
        else:
            ans = f"{rng.choice(['red', 'green', 'blue', 'yellow', 'purple', 'orange'])} {rng.choice(['circle', 'square', 'triangle'])}"
        (ws / "answer.txt").write_text(ans + "\n")


class ClassicalCV:
    name = "cv"
    kinds = ("visual",)

    def solve(self, task, ws: Path) -> None:
        from .visual.cv import solve

        m = re.search(r"\*\*Question:\*\* (.+)", task.instruction)
        (ws / "answer.txt").write_text(solve(str(ws / "image.png"), m.group(1)) + "\n")


class Claude:
    """Calls the Anthropic Messages API. Visual: image + question. Coding: re-writes the stubbed function."""

    name = "claude"
    kinds = ("coding", "visual")

    def __init__(self):
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise AgentUnavailable("ANTHROPIC_API_KEY not set")
        try:
            import anthropic
        except ImportError as exc:
            raise AgentUnavailable("pip install anthropic") from exc
        self.client = anthropic.Anthropic()
        self.model = os.environ.get("TASKFORGE_MODEL", "claude-sonnet-5-5")

    def _ask(self, content, max_tokens=2000) -> str:  # pragma: no cover - network path
        msg = self.client.messages.create(model=self.model, max_tokens=max_tokens,
                                          messages=[{"role": "user", "content": content}])
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()

    def solve(self, task, ws: Path) -> None:  # pragma: no cover - network path
        if task.kind == "visual":
            data = base64.standard_b64encode((ws / "image.png").read_bytes()).decode()
            reply = self._ask([
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}},
                {"type": "text", "text": task.instruction + "\nReply with ONLY the final answer."}], 200)
            (ws / "answer.txt").write_text(reply.splitlines()[-1] if reply else "")
            return
        path = ws / task.meta["target_file"]
        src = path.read_text()
        node = find_function(src, task.meta["target_qualname"])
        reply = self._ask(
            f"{task.instruction}\n\nHere is the full file `{task.meta['target_file']}`:\n```python\n{src}\n```\n"
            "Reply with ONLY the complete implementation of the stubbed function (decorators excluded, "
            "starting at `def`) inside one ```python block.")
        code = re.search(r"```(?:python)?\n(.*?)```", reply, re.S)
        new = textwrap.indent(textwrap.dedent(code.group(1) if code else reply).rstrip() + "\n", " " * node.col_offset)
        lines = src.splitlines(keepends=True)
        path.write_text("".join(lines[: node.lineno - 1]) + new + "".join(lines[node.end_lineno:]))


REGISTRY = {c.name: c for c in (Oracle, Null, Naive, RandomGuess, ClassicalCV, Claude)}


def get_agent(name: str):
    if name not in REGISTRY:
        raise KeyError(f"unknown agent {name!r}; choose from {sorted(REGISTRY)}")
    return REGISTRY[name]()
