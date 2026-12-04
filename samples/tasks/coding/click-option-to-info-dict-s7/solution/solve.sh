#!/bin/bash
# Oracle solution: re-apply the original implementation.
set -euo pipefail
cd /app
git apply /solution/fix.patch
