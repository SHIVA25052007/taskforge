#!/bin/bash
# Harbor verifier entrypoint. Reward contract: write a number to /logs/verifier/reward.txt
set -uo pipefail
mkdir -p /logs/verifier
python3 /tests/verify.py --app /app --tests /tests --logs /logs/verifier
[ -f /logs/verifier/reward.txt ] || echo 0 > /logs/verifier/reward.txt
