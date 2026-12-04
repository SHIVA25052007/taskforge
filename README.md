# TaskForge

**An automated pipeline that generates, validates and scores benchmark tasks for AI coding and multimodal ability — emitted as Harbor task packages.**

Built for the Innodata AI Hackathon (*Coding Task Factory* + *Visual Task Factory*).

> Unlike manual benchmark creation, TaskForge produces diverse, repeatable tasks on demand, proves every task is solvable *and* non-trivial by executing it, and guards against test-data leakage.

## What it does

| Stage | Coding Task Factory (`pallets/click`) | Visual Task Factory (synthetic images) |
|---|---|---|
| **Generate** | Pin repo at a baseline commit → AST-mine documented functions → stub one → run the real test-suite to derive **fail-to-pass** (the feature's tests) and **pass-to-pass** (regression guard) sets | Seeded procedural scenes: object counting, chart reading (argmax / value), spatial relations — 3 difficulty levels. The answer is *constructed* from the drawn layout, never hand-labelled |
| **Package** | Harbor `task.toml` (schema 1.4) + `instruction.md` + `environment/Dockerfile` + `tests/test.sh` + `solution/solve.sh` | same layout |
| **Validate** | Oracle patch must pass · `null` agent must fail · lazy `return None` agent must fail | Oracle answer must pass · `null` agent must fail |
| **Evaluate** | `oracle`, `null`, `naive`, `claude` | `oracle`, `null`, `random`, `cv` (classical CV), `claude` |
| **Report** | accuracy by slice, per-task verifier output, run-to-run **regression check**, web dashboard | same |

### Anti-leakage / anti-gaming measures
- **Fresh tasks on demand** – every seed yields a new, repeatable set; keep seeds private for a held-out eval.
- **Canary GUID** in every instruction, Dockerfile, test script and `task.toml` + `taskforge leakcheck <path>` to detect contamination.
- **Contamination ledger** (`ledger.jsonl`) – the visual factory refuses to emit an image it has ever produced before.
- **No git history in the task image** – the Dockerfile strips `.git`, so the removed implementation can't be recovered with `git log`.
- **Pristine tests restored** by the verifier before grading – an agent can't edit the tests to pass.
- **Weak-test rejection** – a coding candidate is dropped if a lazy `return None` stub still passes its tests, or if no test names the function (under-specified).

## Architecture

```mermaid
flowchart LR
  subgraph IN[Inputs]
    R[Repo spec<br/>url + baseline commit + seed]
    P[Image params<br/>qtype, difficulty, seed]
  end
  subgraph GEN[Generation]
    M[AST miner] --> S[Stub function] --> T[Run suite<br/>derive F2P / P2P]
    SC[Scene renderer<br/>Pillow] --> A[Constructed answer]
  end
  R --> M
  P --> SC
  T --> PK[Harbor task package<br/>task.toml · instruction.md · Dockerfile<br/>tests/test.sh · solution/solve.sh]
  A --> PK
  PK --> V{Validate<br/>oracle=1 · null=0 · naive=0}
  V -->|valid| RUN[Runner<br/>agents: claude · cv · random · ...]
  V -->|invalid| X[rejected + logged]
  RUN --> REP[Results JSON · validation logs<br/>regression diff]
  REP --> UI[CLI + web dashboard]
```

## Quick start

```bash
pip install -e .              # Python >= 3.11 ; add `[claude]` for the Anthropic agent
python -m taskforge demo --out out        # 12 visual + 3 coding tasks, validate, evaluate, dashboard
python -m taskforge serve --out out       # http://localhost:8000  (live controls)
```

Individual steps:

```bash
taskforge generate visual --out out -n 12 --seed 42 --difficulty hard
taskforge generate coding --out out -n 3  --seed 42 --commit <baseline-sha>   # clones pallets/click
taskforge validate        --out out                    # exit 1 if any task is invalid
taskforge run             --out out --agents random,cv,claude
taskforge regress         --out out                    # compare the last two runs
taskforge leakcheck       <file-or-dir> --out out      # scan for canary / task ids
```

Set `ANTHROPIC_API_KEY` to enable the `claude` agent (model via `TASKFORGE_MODEL`, default `claude-sonnet-5-5`) and `generate coding --llm` to have Claude polish requirement text. Without a key those parts are skipped; everything else runs offline.

### Running the packages with Harbor
Each folder under `out/tasks/*/*` is a standalone Harbor task, e.g.

```bash
harbor run -p out/tasks/visual/<task> -a oracle        # reference solution should score 1.0
harbor run -p out/tasks/coding/<task> -a claude-code   # needs Docker
```

## Honest limitations
- **Local runner ≠ Docker.** `taskforge run` executes the *same* `tests/verify.py` that ships in each package, but in temp directories rather than containers. The Dockerfiles / `test.sh` / `solve.sh` follow the Harbor conventions but were **not built in the sandbox this prototype was developed in (no Docker daemon)** — run `harbor run` on your machine to confirm end-to-end before final submission.
- The coding miner is **Python-only** (AST). `zod` (TypeScript) and `jsoncpp` (C++) need a language adapter for the miner and test-id parser; the package writer, validation, runner and dashboard are language-agnostic.
- The default baseline commit is the `pallets/click` HEAD at build time (`08b803c`). **Use the baseline commit the hackathon organisers specify** (`--commit`).
- The `claude` agent and `--llm` refinement are implemented but were not exercised here (no API key in the dev sandbox).
- The `cv` agent is a *template-aware* classical baseline (knows the chart's axis geometry); it exists to show tasks are solvable and difficulty is graded, not as a model benchmark.

## Layout

```
taskforge/
  coding/   miner.py  spec.py  generator.py  verify.py
  visual/   scenes.py generator.py cv.py verify.py
  harbor.py       package writer + layout checker
  agents.py       oracle · null · naive · random · cv · claude
  runner.py       trials, metrics, validation, regression, leakcheck
  report.py  server.py  dashboard.html
tests/            23 self-tests (mini git repo fixture, no network)
samples/          generated task packages, validation logs, results, dashboard
```
