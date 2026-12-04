#!/usr/bin/env python3
"""TaskForge visual verifier - standalone (stdlib only). Copied into every visual task's tests/.

Compares /app/answer.txt with tests/expected.json (which the agent never sees) and writes
/logs/verifier/reward.txt (Harbor contract) + details.json.
"""
import argparse
import json
import re
import sys
from pathlib import Path


def normalise(text: str) -> str:
    text = text.strip().strip("`'\" .").lower()
    return re.sub(r"\s+", " ", text)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="/app")
    ap.add_argument("--tests", default="/tests")
    ap.add_argument("--logs", default="/logs/verifier")
    a = ap.parse_args()
    logs = Path(a.logs)
    logs.mkdir(parents=True, exist_ok=True)
    exp = json.loads((Path(a.tests) / "expected.json").read_text())
    ans_file = Path(a.app) / "answer.txt"
    got = ans_file.read_text() if ans_file.exists() else ""
    reward, note = 0, ""
    if not ans_file.exists():
        note = "no /app/answer.txt written"
    elif exp["answer_type"] == "int":
        m = re.search(r"-?\d+", got)
        if m is None:
            note = "no integer found"
        else:
            reward = int(abs(int(m.group()) - int(exp["answer"])) <= exp.get("tolerance", 0))
    else:
        reward = int(normalise(got) == normalise(exp["answer"]))
    if not reward and not note:
        note = "wrong answer"
    details = {"reward": reward, "got": got.strip()[:200], "note": note}
    (logs / "details.json").write_text(json.dumps(details, indent=2))
    (logs / "reward.txt").write_text(str(reward))
    print(json.dumps(details))
    return 0


if __name__ == "__main__":
    sys.exit(main())
