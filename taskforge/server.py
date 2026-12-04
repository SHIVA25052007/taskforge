"""Tiny stdlib web server: serves the dashboard and exposes JSON endpoints to trigger the pipeline."""
from __future__ import annotations

import json
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import runner
from .coding.generator import generate_coding_tasks
from .report import TEMPLATE, build_dashboard, build_data
from .visual.generator import generate_visual_tasks

DEFAULT_REPO = "https://github.com/pallets/click"
DEFAULT_COMMIT = "08b803cf32ceb2ae6a772c62d5da42757a897d44"


class Jobs:
    """One pipeline job at a time; log lines are polled by the dashboard."""

    def __init__(self):
        self.lock = threading.Lock()
        self.running = False
        self.log: list[str] = []

    def start(self, fn) -> bool:
        with self.lock:
            if self.running:
                return False
            self.running, self.log = True, []
        def target():
            try:
                fn(self.log.append)
            except Exception as exc:
                self.log.append(f"ERROR: {exc}")
                self.log.extend(traceback.format_exc().splitlines()[-4:])
            finally:
                self.running = False
        threading.Thread(target=target, daemon=True).start()
        return True


def serve(out_dir: Path, port: int = 8000) -> None:
    jobs = Jobs()
    out_dir.mkdir(parents=True, exist_ok=True)

    class Handler(BaseHTTPRequestHandler):
        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                html = TEMPLATE.read_bytes()
                self.send_response(200)
                self.send_header("content-type", "text/html; charset=utf-8")
                self.send_header("content-length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
            elif self.path == "/api/data":
                self._json(build_data(out_dir))
            elif self.path == "/api/status":
                self._json({"running": jobs.running, "log": jobs.log[-60:]})
            else:
                self._json({"error": "not found"}, 404)

        def do_POST(self):
            length = int(self.headers.get("content-length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/api/generate":
                kind = body.get("kind", "visual")
                n = max(1, min(int(body.get("n", 6)), 60))
                seed = int(body.get("seed", 7))

                def job(log):
                    if kind == "coding":
                        generate_coding_tasks(repo_url=DEFAULT_REPO, repo_path=None, commit=DEFAULT_COMMIT,
                                              out_dir=out_dir, n=min(n, 5), seed=seed, log=log)
                    else:
                        generate_visual_tasks(out_dir=out_dir, n=n, seed=seed,
                                              difficulty=body.get("difficulty", "mixed"), log=log)
                    log("generation finished - press 'Validate + evaluate' to score the new tasks")
                self._json({"started": jobs.start(job)})
            elif self.path == "/api/run":
                def job(log):
                    runner.evaluate(out_dir, ["random", "cv", "claude"], log=log)
                    build_dashboard(out_dir)
                self._json({"started": jobs.start(job)})
            else:
                self._json({"error": "not found"}, 404)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"TaskForge dashboard: http://localhost:{port}  (workspace: {out_dir})")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
