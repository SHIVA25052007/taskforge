# Text for the submission form

## Challenges (dropdown)
Pick **Coding Task Factory** (the repo-based pipeline is the core of this prototype; the visual factory is included as a bonus).

## Prototype Brief (936/1024)
TaskForge is an automated pipeline that generates, validates and scores benchmark tasks for AI coding and multimodal evaluation, emitted as Harbor task.toml v1.4 packages. Coding factory: pins pallets/click at a baseline commit, AST-mines documented functions, stubs one, and runs the real test-suite to derive fail-to-pass and pass-to-pass tests; emits instruction, Dockerfile (git history stripped), pristine-test verifier and oracle patch. Visual factory: seeded procedural images (counting, chart reading, spatial relations; 3 difficulties) with answers constructed from the drawn layout. Every task is validated by execution: oracle must pass, null and lazy-stub agents must fail. A runner scores agents (oracle, null, random, classical CV, Claude API), tracks regressions between runs, and a CLI plus web dashboard trigger pipelines and show reports. Canary GUIDs, a contamination ledger and fresh seeds prevent test-data leakage.

## Technology Stack being used (310/1024)
Python 3.11+, Pillow (synthetic image rendering), pytest, ast (function mining), git, Docker, Harbor v0.25.x task format (task.toml 1.4, Dockerfile, tests/test.sh, reward.txt), Anthropic Claude API (optional agent + requirement refinement), stdlib http.server + vanilla JS dashboard; target repo pallets/click.

## GitHub Public Repository Link
Push the `taskforge/` folder to a new public GitHub repo (URL must start with https://).

## Demo Video Link
Record a 2-3 minute screen capture: `python -m taskforge demo --out out` -> `python -m taskforge serve --out out` -> click Generate / Validate + evaluate -> expand a task. Upload to YouTube/Drive (public link).

## Solution deck (PDF, max 5 MB)
Use your filled-in Innodata idea-submission template; the architecture diagram is in README.md (mermaid) and the dashboard screenshot is in docs/.
