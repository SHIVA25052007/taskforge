"""Turns a validated candidate + its fail-to-pass tests into a feature-requirement document."""
from __future__ import annotations

import os
import re
import textwrap
from pathlib import Path

from .miner import Candidate


def humanize_tests(test_ids: list[str], limit: int = 10) -> list[str]:
    """tests/test_utils.py::test_echo_color[True] -> 'echo color'. Deduped, order-preserving."""
    seen, out = set(), []
    for tid in test_ids:
        name = tid.split("::")[-1]
        name = re.sub(r"\[.*\]$", "", name)
        name = re.sub(r"^test_?", "", name).replace("_", " ").strip()
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out[:limit]


def call_sites(base: Path, cand: Candidate, limit: int = 4) -> list[str]:
    """Where the stubbed function is used elsewhere in the library - extra context for the spec."""
    bare = cand.qualname.split(".")[-1]
    pat = re.compile(rf"\b{re.escape(bare)}\(")
    out = []
    for path in sorted(base.glob("src/**/*.py")):
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            s = line.strip()
            if pat.search(s) and not s.startswith(("def ", "async def ", "#", '"', "'")):
                out.append(f"`{path.relative_to(base).as_posix()}:{i}`: `{s[:110]}`")
    return out[:limit]


def build_instruction(cand: Candidate, f2p: list[str], repo_name: str, commit: str, n_p2p: int,
                      sites: list[str] | None = None) -> str:
    behaviours = humanize_tests(f2p)
    usage = ""
    if sites:
        usage = "\n## How the rest of the library uses it\n\n" + "\n".join(f"- {s}" for s in sites) + "\n"
    bullets = "\n".join(f"- {b}" for b in behaviours)
    doc = textwrap.indent(cand.doc, "> ").replace("> \n", ">\n")
    return f"""# Restore `{cand.qualname}` in `{cand.file}`

The `{repo_name}` library is checked out in `/app` (baseline commit `{commit[:10]}`). While refactoring, the body of
**`{cand.qualname}`** in `{cand.file}` was removed and replaced with `raise NotImplementedError(...)`.
Any code path that depends on it now fails.

Implement the function so the library behaves as documented again.

## Signature (must not change)

```python
{cand.signature}
```

## Documented behaviour

{doc}
{usage}
## Behaviours the verification suite exercises

The hidden verifier runs **{len(f2p)}** target tests covering (names humanised):

{bullets}

## Rules

- Edit only library source files under `/app` (not the tests - they are restored from a pristine copy before grading).
- Keep the public signature and module layout unchanged; do not add new third-party dependencies.
- **Success** = all {len(f2p)} target tests pass **and** the {n_p2p} tests that passed at baseline still pass (no regressions).
"""


def llm_refine(instruction: str) -> str:
    """Optional: ask Claude to rewrite the template instruction as a natural feature request,
    without leaking implementation details. No-op unless ANTHROPIC_API_KEY is set."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return instruction
    try:  # pragma: no cover - network path
        import anthropic

        client = anthropic.Anthropic()
        msg = client.messages.create(
            model=os.environ.get("TASKFORGE_MODEL", "claude-sonnet-5-5"),
            max_tokens=1500,
            messages=[{"role": "user", "content":
                       "Rewrite this task instruction as a concise, natural feature-requirement document. "
                       "Keep every section heading, the signature block and the rules verbatim. "
                       "Do NOT reveal or hint at the implementation.\n\n" + instruction}],
        )
        text = msg.content[0].text.strip()
        return text if text.startswith("#") else instruction
    except Exception:
        return instruction
