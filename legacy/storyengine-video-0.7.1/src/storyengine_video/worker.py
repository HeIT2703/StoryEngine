"""Optional loopback Windows encoder. Fixed workspace, token and typed jobs only."""

from __future__ import annotations

import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .media import dispatch
from .source import confined
from .util import EngineError, atomic_write, digest, dumps, load_json, utc_now


class MediaClient:
    def __init__(self, root, remote=False):
        self.root = Path(root)
        self.worker = None
        if remote:
            parent = next(
                (
                    p
                    for p in (self.root, *self.root.parents)
                    if (p / ".storyengine-render/worker.json").exists()
                ),
                None,
            )
            if parent is None:
                raise EngineError("WORKER_UNAVAILABLE", "Start this workspace with the Video launcher")
            self.worker = load_json(parent / ".storyengine-render/worker.json")
            self.project_relative = self.root.relative_to(parent).as_posix()

    def request(self, path, body=None):
        worker = self.worker
        url = worker["docker_url"] if os.name != "nt" else worker["local_url"]
        request = urllib.request.Request(
            url + path,
            data=None if body is None else dumps(body).encode(),
            headers={
                "Authorization": "Bearer " + worker["token"],
                "Content-Type": "application/json",
                "Host": "127.0.0.1",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)
        except (OSError, ValueError) as exc:
            raise EngineError(
                "WORKER_UNAVAILABLE", "Render worker unavailable; restart video launcher and resume"
            ) from exc

    def call(self, spec):
        if not self.worker:
            return dispatch(self.root, spec)
        job = self.request("/jobs", {"project": self.project_relative, "job": spec})
        ident = job["id"]
        while True:
            status = self.request("/jobs/" + ident)
            if status["status"] == "DONE":
                return status["result"]
            if status["status"] == "FAILED":
                raise EngineError(status.get("code", "WORKER_FAILED"), status["error"])
            time.sleep(1)


def serve(root, port=8781):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    jobs = {}
    executor = ThreadPoolExecutor(max_workers=1)

    def execute(ident, spec):
        jobs[ident] = {"id": ident, "status": "RUNNING"}
        try:
            project = confined(root, spec["project"])
            value = {"id": ident, "status": "DONE", "result": dispatch(project, spec["job"])}
        except Exception as exc:
            value = {
                "id": ident,
                "status": "FAILED",
                "code": getattr(exc, "code", "WORKER_FAILED"),
                "error": str(exc) if isinstance(exc, EngineError) else type(exc).__name__,
            }
        jobs[ident] = value
        atomic_write(root / f".storyengine-render/jobs/{ident}.json", dumps(value))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, code, value):
            body = dumps(value).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            return hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + token)

        def do_GET(self):
            if not self.authorized():
                return self.send_json(401, {"error": "Unauthorized"})
            if self.path == "/health":
                return self.send_json(200, {"status": "READY", "pid": os.getpid()})
            ident = self.path.removeprefix("/jobs/")
            if ident not in jobs:
                return self.send_json(404, {"error": "Unknown job"})
            self.send_json(200, jobs[ident])

        def do_POST(self):
            if not self.authorized():
                return self.send_json(401, {"error": "Unauthorized"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if self.path != "/jobs" or not 0 < length <= 4_000_000:
                    return self.send_json(400, {"error": "Invalid request"})
                spec = json.loads(self.rfile.read(length))
                if (
                    not isinstance(spec, dict)
                    or not isinstance(spec.get("job"), dict)
                    or not isinstance(spec.get("project"), str)
                ):
                    return self.send_json(400, {"error": "Invalid job"})
                project = confined(root, spec["project"])
                if not project.is_dir() or spec["job"].get("action") not in (
                    "probe",
                    "decode",
                    "join",
                    "mix",
                    "render",
                    "mux",
                    "concat_video",
                    "encode_audio",
                ):
                    return self.send_json(400, {"error": "Invalid action"})
                # Do not trust caller-supplied job IDs or execute shell/filter strings.
                ident = digest(dumps(spec))
                if ident not in jobs or jobs[ident]["status"] in ("FAILED", "DONE"):
                    # Completed jobs are rechecked, since project inputs may have changed.
                    # Per-clip content receipts preserve the expensive cache safely.
                    jobs[ident] = {"id": ident, "status": "QUEUED"}
                    executor.submit(execute, ident, spec)
                self.send_json(202, {"id": ident})
            except (ValueError, TypeError, KeyError, EngineError):
                self.send_json(400, {"error": "Invalid JSON job"})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    atomic_write(
        root / ".storyengine-render/worker.json",
        dumps(
            {
                "token": token,
                "pid": os.getpid(),
                "local_url": f"http://127.0.0.1:{port}",
                "docker_url": f"http://host.docker.internal:{port}",
                "started": utc_now(),
            }
        ),
    )
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
        executor.shutdown(wait=True)
