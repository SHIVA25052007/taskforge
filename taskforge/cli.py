"""taskforge command line interface."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import runner
from .coding.generator import generate_coding_tasks
from .visual.generator import generate_visual_tasks
from .visual.scenes import DIFFICULTIES, QTYPES

DEFAULT_REPO = "https://github.com/pallets/click"
DEFAULT_COMMIT = "08b803cf32ceb2ae6a772c62d5da42757a897d44"   # baseline pinned when this prototype was built
DEFAULT_AGENTS = "oracle,null,naive,random,cv,claude"


def _out(a) -> Path:
    return Path(a.out).resolve()


def cmd_generate(a) -> int:
    out = _out(a)
    if a.kind == "coding":
        generate_coding_tasks(repo_url=a.repo_url, repo_path=Path(a.repo_path) if a.repo_path else None,
                              commit=a.commit, out_dir=out, n=a.n, seed=a.seed, use_llm=a.llm)
    else:
        generate_visual_tasks(out_dir=out, n=a.n, seed=a.seed, difficulty=a.difficulty,
                              qtypes=tuple(a.qtypes.split(",")))
    return 0


def cmd_run(a) -> int:
    res = runner.evaluate(_out(a), a.agents.split(","))
    from .report import build_dashboard

    build_dashboard(_out(a))
    print(json.dumps({k: {"accuracy": v["accuracy"], "trials": v["trials"]} for k, v in res["summary"].items()}, indent=1))
    return 0


def cmd_validate(a) -> int:
    res = runner.evaluate(_out(a), [])
    bad = {k: v["problems"] for k, v in res["validation"].items() if not v["valid"]}
    print(f"validity: {res['validity_rate']:.0%} ({len(res['validation']) - len(bad)}/{len(res['validation'])})")
    for k, p in bad.items():
        print(" INVALID", k, p)
    return 1 if bad else 0


def cmd_report(a) -> int:
    from .report import build_dashboard

    print(build_dashboard(_out(a)))
    return 0


def cmd_regress(a) -> int:
    r = runner.regress(_out(a))
    print(json.dumps(r, indent=1))
    return 1 if r["status"] == "regressions" else 0


def cmd_leakcheck(a) -> int:
    r = runner.leakcheck(Path(a.path), _out(a))
    print(json.dumps(r, indent=1))
    return 0 if r["clean"] else 1


def cmd_serve(a) -> int:
    from .server import serve

    serve(_out(a), a.port)
    return 0


def cmd_demo(a) -> int:
    """End-to-end: generate coding + visual tasks, validate, evaluate agents, build dashboard."""
    out = _out(a)
    generate_visual_tasks(out_dir=out, n=a.visual, seed=a.seed, difficulty="mixed")
    if a.coding:
        generate_coding_tasks(repo_url=a.repo_url, repo_path=Path(a.repo_path) if a.repo_path else None,
                              commit=a.commit, out_dir=out, n=a.coding, seed=a.seed)
    return cmd_run(argparse.Namespace(out=a.out, agents=a.agents))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="taskforge", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_out(sp):
        sp.add_argument("--out", default="taskforge_out", help="workspace directory (default: ./taskforge_out)")

    g = sub.add_parser("generate", help="generate Harbor task packages")
    g.add_argument("kind", choices=["coding", "visual"])
    add_out(g)
    g.add_argument("-n", type=int, default=3)
    g.add_argument("--seed", type=int, default=7)
    g.add_argument("--repo-url", default=DEFAULT_REPO)
    g.add_argument("--repo-path", help="existing local clone (skips cloning)")
    g.add_argument("--commit", default=DEFAULT_COMMIT, help="verified baseline commit to pin")
    g.add_argument("--llm", action="store_true", help="refine requirement text with Claude (needs ANTHROPIC_API_KEY)")
    g.add_argument("--difficulty", default="mixed", choices=["mixed", *DIFFICULTIES])
    g.add_argument("--qtypes", default=",".join(QTYPES))
    g.set_defaults(fn=cmd_generate)

    r = sub.add_parser("run", help="validate tasks + evaluate agents + rebuild dashboard")
    add_out(r)
    r.add_argument("--agents", default=DEFAULT_AGENTS)
    r.set_defaults(fn=cmd_run)

    v = sub.add_parser("validate", help="check every task: layout, oracle passes, null/naive fail")
    add_out(v)
    v.set_defaults(fn=cmd_validate)

    rp = sub.add_parser("report", help="rebuild the static dashboard")
    add_out(rp)
    rp.set_defaults(fn=cmd_report)

    rg = sub.add_parser("regress", help="compare the last two runs")
    add_out(rg)
    rg.set_defaults(fn=cmd_regress)

    lc = sub.add_parser("leakcheck", help="scan a file/dir for TaskForge canary / task identifiers")
    lc.add_argument("path")
    add_out(lc)
    lc.set_defaults(fn=cmd_leakcheck)

    s = sub.add_parser("serve", help="web dashboard with live pipeline controls")
    add_out(s)
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(fn=cmd_serve)

    d = sub.add_parser("demo", help="run the whole pipeline end to end")
    add_out(d)
    d.add_argument("--visual", type=int, default=12)
    d.add_argument("--coding", type=int, default=3)
    d.add_argument("--seed", type=int, default=7)
    d.add_argument("--repo-url", default=DEFAULT_REPO)
    d.add_argument("--repo-path")
    d.add_argument("--commit", default=DEFAULT_COMMIT)
    d.add_argument("--agents", default=DEFAULT_AGENTS)
    d.set_defaults(fn=cmd_demo)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
