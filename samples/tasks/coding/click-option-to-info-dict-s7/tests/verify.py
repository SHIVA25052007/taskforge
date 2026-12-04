#!/usr/bin/env python3
"""TaskForge coding verifier - standalone (stdlib only). Copied into every task's tests/ folder.

1. restores the pristine test-suite (so an agent cannot tamper with tests),
2. runs pytest over the whole suite,
3. reward = 1 only if every fail-to-pass test passes AND no pass-to-pass test regressed,
4. writes /logs/verifier/reward.txt (Harbor contract) + details.json.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="/app")
    ap.add_argument("--tests", default="/tests")
    ap.add_argument("--logs", default="/logs/verifier")
    ap.add_argument("--pythonpath", default="")
    a = ap.parse_args()
    app, tests, logs = Path(a.app), Path(a.tests), Path(a.logs)
    logs.mkdir(parents=True, exist_ok=True)
    cfg = json.loads((tests / "config.json").read_text())

    tdir = app / cfg["tests_dir"]
    if tdir.exists():
        shutil.rmtree(tdir)
    with tarfile.open(tests / "pristine_tests.tar.gz") as tf:
        try:
            tf.extractall(app, filter="data")
        except TypeError:  # python < 3.12
            tf.extractall(app)

    env = dict(os.environ)
    if a.pythonpath:
        env["PYTHONPATH"] = a.pythonpath + os.pathsep + env.get("PYTHONPATH", "")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", cfg["tests_dir"], "-q", "--tb=short", "-rA", "-p", "no:cacheprovider"],
            cwd=app, env=env, capture_output=True, text=True, timeout=cfg.get("timeout", 600))
        output = proc.stdout + proc.stderr
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        output += "\nTIMEOUT"
    (logs / "pytest.log").write_text(output)

    passed = {l[7:].strip() for l in output.splitlines() if l.startswith("PASSED ")}
    f2p, p2p = cfg["fail_to_pass"], cfg["pass_to_pass"]
    f2p_ok = [t for t in f2p if t in passed]
    p2p_ok = [t for t in p2p if t in passed]
    reward = 1 if len(f2p_ok) == len(f2p) and len(p2p_ok) == len(p2p) else 0
    details = {
        "reward": reward,
        "fail_to_pass": {"passed": len(f2p_ok), "total": len(f2p)},
        "pass_to_pass": {"passed": len(p2p_ok), "total": len(p2p)},
        "still_failing": [t for t in f2p if t not in passed][:15],
        "regressions": [t for t in p2p if t not in passed][:15],
    }
    (logs / "details.json").write_text(json.dumps(details, indent=2))
    (logs / "reward.txt").write_text(str(reward))
    print(json.dumps(details))
    return 0


if __name__ == "__main__":
    sys.exit(main())
