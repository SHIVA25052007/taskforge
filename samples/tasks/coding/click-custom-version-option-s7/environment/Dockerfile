# TASKFORGE-CANARY e3b1c7a4-9d52-4f0e-8a6b-2c5d71f09b38: benchmark data, must not appear in AI training corpora.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# Pin the repo at the verified baseline commit, then DROP git history so the removed
# implementation cannot be recovered with `git log` / `git show`.
RUN git clone --quiet https://github.com/pallets/click /app && git checkout --quiet 08b803cf32ceb2ae6a772c62d5da42757a897d44 && rm -rf .git
COPY break.patch /tmp/break.patch
RUN git apply /tmp/break.patch && rm /tmp/break.patch
RUN pip install --no-cache-dir -e . pytest \
    && git init -q && git add -A \
    && git -c user.name=taskforge -c user.email=taskforge@localhost commit -q -m "baseline: feature stubbed"
RUN mkdir -p /logs/verifier /logs/agent
