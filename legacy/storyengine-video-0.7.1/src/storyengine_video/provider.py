"""Codex subprocess transport using the Docker-owned provider and env-key auth.

No API credentials are stored in projects. No parent plugins, rules, tools or history
are loaded in model calls. Every successful structured response is cached by input hash.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import tomllib
import uuid
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit

from .prompts import instructions
from .schemas import SCHEMAS, validate
from .util import EngineError, atomic_write, digest, dumps, load_json, utc_now

CONTROLS = (
    "shell_tool",
    "multi_agent",
    "multi_agent_v2",
    "hooks",
    "apps",
    "browser_use",
    "computer_use",
    "image_generation",
    "plugins",
    "goals",
    "memories",
    "artifact",
    "unbounded_connection_retries",
)
PROVIDER_FIELDS = {
    "name": str,
    "base_url": str,
    "env_key": str,
    "wire_api": str,
    "requires_openai_auth": bool,
    "supports_websockets": bool,
}


def toml_value(value):
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if type(value) is bool:
        return str(value).lower()
    if type(value) is int:
        return str(value)
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{toml_value(k)} = {toml_value(v)}" for k, v in value.items()) + " }"
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(v) for v in value) + "]"
    raise EngineError("MODEL_CONFIG", "Unsupported child configuration type")


def read_settings(model=None, effort=None):
    home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))).expanduser()
    if not home.is_absolute():
        raise EngineError("MODEL_CONFIG", "CODEX_HOME must be absolute")
    try:
        parent = tomllib.loads((home / "config.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise EngineError("MODEL_CONFIG", "Cannot read Docker Codex configuration") from exc
    provider_id = parent.get("model_provider", "openai")
    if not isinstance(provider_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", provider_id):
        raise EngineError("MODEL_CONFIG", "Invalid provider identifier")
    definition = parent.get("model_providers", {}).get(provider_id, {})
    if provider_id == "openai" or definition.get("requires_openai_auth", False):
        raise EngineError(
            "AUTH_MODE",
            "This transport requires an env-key custom provider; it never imports login credentials",
        )
    if any(
        definition.get(k)
        for k in ("http_headers", "env_http_headers", "experimental_bearer_token", "query_params", "auth")
    ):
        raise EngineError("AUTH_MODE", "Header/token auth is unsupported; use the existing env-key provider")
    provider = {}
    for key, kind in PROVIDER_FIELDS.items():
        if key in definition:
            if type(definition[key]) is not kind:
                raise EngineError("MODEL_CONFIG", f"Invalid provider field: {key}")
            provider[key] = definition[key]
    parsed = urlsplit(provider.get("base_url", ""))
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise EngineError("MODEL_CONFIG", "Provider needs an HTTP(S) base_url without embedded credentials")
    key = provider.get("env_key", "")
    if key and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
        raise EngineError("MODEL_CONFIG", "Invalid provider env_key")
    if provider.get("wire_api", "responses") != "responses":
        raise EngineError("MODEL_CONFIG", "Only the responses wire protocol is supported")
    provider.update(request_max_retries=0, stream_max_retries=0)
    selected_model = model or parent.get("model")
    selected_effort = effort or parent.get("model_reasoning_effort", "")
    if not isinstance(selected_model, str) or not selected_model.strip():
        raise EngineError("MODEL_CONFIG", "An explicit model is required for the custom provider")
    if selected_effort not in ("", "none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"):
        raise EngineError("MODEL_CONFIG", "Unsupported reasoning effort; no substitution made")
    return {
        "provider_id": provider_id,
        "provider": provider,
        "model": selected_model,
        "effort": selected_effort,
        "summary": parent.get("model_reasoning_summary", "none"),
    }


def capabilities():
    binary = shutil.which("codex")
    if not binary:
        raise EngineError("CODEX_MISSING", "codex executable is unavailable in this environment")
    try:
        version = subprocess.run(
            [binary, "--version"], capture_output=True, text=True, timeout=20, check=True
        )
        help_result = subprocess.run(
            [binary, "exec", "--help"], capture_output=True, text=True, timeout=20, check=True
        )
        features = subprocess.run(
            [binary, "features", "list"], capture_output=True, text=True, timeout=20, check=True
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise EngineError("CODEX_MISSING", "Cannot inspect Codex CLI capabilities") from exc
    for flag in (
        "--output-schema",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--output-last-message",
    ):
        if flag not in help_result.stdout:
            raise EngineError("CODEX_VERSION", f"Codex CLI lacks required flag: {flag}")
    available = {line.split()[0] for line in features.stdout.splitlines() if line.split()}
    if not {"shell_tool", "plugins", "hooks", "multi_agent"} <= available:
        raise EngineError("CODEX_VERSION", "Required child isolation controls unavailable")
    return {
        "binary": binary,
        "version": version.stdout.strip(),
        "disabled_features": [f for f in CONTROLS if f in available],
    }


def classify_failure(text):
    folded = text.casefold()
    if any(s in folded for s in ("connection failed", "error sending request", "connection refused")):
        return (
            "PROVIDER_UNREACHABLE",
            "Cannot reach the configured provider; start ProxyPal and resume this project",
        )
    if "max_output_tokens" in folded or "maximum output tokens" in folded:
        return "MODEL_OUTPUT_LIMIT", "Codex response exceeded its output-token limit; inspect the call trace"
    if any(s in folded for s in ("401", "403", "unauthorized", "invalid_api_key", "authentication")):
        return "UPSTREAM_AUTH", "Provider rejected authentication; keep the Docker auth configuration"
    if any(s in folded for s in ("model_not_found", "unsupported model", "model is not supported")):
        return "MODEL_UNSUPPORTED", "Provider does not route the selected model; no model was substituted"
    if "429" in folded or "rate limit" in folded:
        return "RATE_LIMIT", "Provider rate limit; resume explicitly when available"
    return "MODEL_FAILED", "Codex model call failed; inspect the redacted call trace"


def terminate(process):
    if process.poll() is None:
        if os.name == "nt":
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
        else:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            if os.name != "nt":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.wait(timeout=5)


class CodexClient:
    def __init__(self, root, settings, cancel=lambda: False, progress=print, timeout=300):
        if os.environ.get("NOVEL_ENGINE_CHILD") == "1":
            raise EngineError("RECURSION", "Recursive engine calls are blocked")
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.settings, self.cancel, self.progress, self.timeout = (
            deepcopy(settings),
            cancel,
            progress,
            timeout,
        )
        self.caps = capabilities()
        key = settings["provider"].get("env_key", "")
        if key and not os.environ.get(key, "").strip():
            raise EngineError("CLIENT_AUTH", f"Required Docker environment variable is absent: {key}")

    def call(self, role, context, attempt=0, images=()):
        record = {
            "role": role,
            "started_at": utc_now(),
            "status": "running",
            "dispatched": False,
            "usage": None,
            "elapsed_seconds": 0,
        }
        ledger = self.root / "attempts" / (uuid.uuid4().hex + ".json")
        started = time.monotonic()
        atomic_write(ledger, dumps(record))
        try:
            result = self._call_once(role, context, attempt, images, record, ledger)
            record["status"] = "cache_hit" if record.get("cache_hit") else "succeeded"
            return result
        except BaseException as error:
            record.update(status="failed", error_code=getattr(error, "code", type(error).__name__))
            raise
        finally:
            record.update(finished_at=utc_now(), elapsed_seconds=round(time.monotonic() - started, 3))
            atomic_write(ledger, dumps(record))

    def _call_once(self, role, context, attempt, images, record, ledger):
        image_paths = [Path(path).resolve() for path in images]
        if len(image_paths) > 5 or any(not path.is_file() for path in image_paths):
            raise EngineError("IMAGE_INPUT", "Expected up to five existing image files")
        prompt = instructions(role) + "\n\nDATA_JSON:\n" + dumps(context)
        identity = {
            "role": role,
            "prompt": prompt,
            "schema": SCHEMAS[role],
            "settings": self.settings,
            "attempt": attempt,
            "codex": self.caps["version"],
            "attached_images": [
                {"index": n + 1, "sha256": digest(path.read_bytes())} for n, path in enumerate(image_paths)
            ],
        }
        request_hash = digest(dumps(identity))
        record["request_sha256"] = request_hash
        call_dir = self.root / request_hash
        response = call_dir / "response.json"
        metadata_path = call_dir / "metadata.json"
        if response.exists() and metadata_path.exists():
            value = validate(role, load_json(response))
            metadata = load_json(metadata_path)
            if metadata.get("response_sha256") != digest(response.read_bytes()):
                raise EngineError("CALL_CACHE", "Cached model output checksum mismatch")
            self.progress(f"[{role}] reusing validated response {request_hash[:10]}")
            record["cache_hit"] = True
            return value, metadata
        call_dir.mkdir(parents=True, exist_ok=True)
        atomic_write(call_dir / "request.json", dumps(identity))
        self.progress(
            f"[{role}] calling {self.settings['model']} ({self.settings['effort'] or 'default effort'})"
        )
        with tempfile.TemporaryDirectory(prefix="video-codex-") as scratch:
            scratch = Path(scratch)
            schema_path, output_path = scratch / "schema.json", scratch / "response.json"
            atomic_write(schema_path, dumps(SCHEMAS[role]))
            env = os.environ.copy()
            child_home = scratch / "home"
            child_home.mkdir()
            env.update(
                CODEX_HOME=str(child_home),
                HOME=str(child_home),
                NOVEL_ENGINE_CHILD="1",
                PYTHONIOENCODING="utf-8",
            )
            env.pop("CODEX_SQLITE_HOME", None)
            env.pop("CODEX_CONFIG_TOML", None)
            env.pop("CODEX_THREAD_ID", None)
            key = self.settings["provider"].get("env_key", "")
            for name in ("CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "OPENAI_API_KEY"):
                if name != key:
                    env.pop(name, None)
            values = {
                "model_provider": self.settings["provider_id"],
                f"model_providers.{self.settings['provider_id']}": self.settings["provider"],
                "model_reasoning_summary": self.settings["summary"],
                "cli_auth_credentials_store": "ephemeral",
                "project_doc_max_bytes": 0,
                "web_search": "disabled",
                "check_for_update_on_startup": False,
            }
            values["features.omit_skill_descriptions"] = True
            values["features.skip_host_skill_discovery"] = True
            if self.settings["effort"]:
                values["model_reasoning_effort"] = self.settings["effort"]
            args = [
                self.caps["binary"],
                "--no-daemon",
                "-a",
                "never",
                "exec",
                "--ignore-user-config",
                "--ignore-rules",
                "--skip-git-repo-check",
                "--ephemeral",
                "--sandbox",
                "read-only",
                "--json",
                "--color",
                "never",
                "--cd",
                str(scratch),
                "--model",
                self.settings["model"],
                "--output-schema",
                str(schema_path),
                "--output-last-message",
                str(output_path),
            ]
            for feature in self.caps["disabled_features"]:
                args.extend(["--disable", feature])
            for path in image_paths:
                args.extend(["--image", str(path)])
            for name, value in values.items():
                args.extend(["-c", name + "=" + toml_value(value)])
            args.append("-")
            started = time.monotonic()
            try:
                process = subprocess.Popen(
                    args,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=scratch,
                    env=env,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    start_new_session=os.name != "nt",
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
                )
                record["dispatched"] = True
                atomic_write(ledger, dumps(record))
            except OSError as exc:
                raise EngineError("MODEL_FAILED", "Cannot start Codex child") from exc
            finished, result = threading.Event(), {}

            def exchange():
                try:
                    result["output"] = process.communicate(input=prompt)
                except BaseException as exc:
                    result["error"] = exc
                finally:
                    finished.set()

            worker = threading.Thread(target=exchange, daemon=True)
            worker.start()
            next_update = started + 25
            interrupted = None
            try:
                while not finished.wait(0.25):
                    if self.cancel():
                        raise EngineError("PAUSED", "Pause requested; committed chapters are preserved")
                    elapsed = time.monotonic() - started
                    if elapsed > self.timeout:
                        raise EngineError(
                            "MODEL_TIMEOUT", f"{role} exceeded {self.timeout} seconds; no automatic retry"
                        )
                    if time.monotonic() >= next_update:
                        self.progress(f"[{role}] waiting for model, {elapsed:.0f}s")
                        next_update = time.monotonic() + 25
                if "error" in result:
                    raise result["error"]
            except BaseException as exc:
                interrupted = exc
                terminate(process)
                worker.join(timeout=10)
            stdout, stderr = result.get("output", ("", ""))
            secret = env.get(key, "") if key else ""

            def redact(text):
                if secret:
                    text = text.replace(secret, "[REDACTED]").replace(json.dumps(secret)[1:-1], "[REDACTED]")
                return re.sub(r"(?i)Bearer\s+[^\s\"']+", "Bearer [REDACTED]", text)

            atomic_write(call_dir / "events.jsonl", redact(stdout))
            atomic_write(call_dir / "stderr.log", redact(stderr))
            atomic_write(ledger.with_suffix(".events.jsonl"), redact(stdout))
            atomic_write(ledger.with_suffix(".stderr.log"), redact(stderr))
            # Capture provider usage even when the response/schema/exit status fails.
            for line in stdout.splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("type") == "turn.completed":
                    record["usage"] = event.get("usage")
            if interrupted:
                raise interrupted
            if process.returncode:
                code, message = classify_failure(stdout + stderr)
                raise EngineError(code, message)
            if not output_path.exists():
                raise EngineError("MODEL_OUTPUT", "Codex returned no final message")
            value = validate(role, load_json(output_path))
            usage = None
            for line in stdout.splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("type") == "turn.completed":
                    usage = event.get("usage")
                if event.get("type") in ("turn.failed", "error"):
                    raise EngineError(*classify_failure(stdout + stderr))
                item = event.get("item", {})
                if item.get("type") in (
                    "command_execution",
                    "mcp_tool_call",
                    "web_search",
                    "collab_tool_call",
                ):
                    raise EngineError("CHILD_TOOL_USE", "Model child unexpectedly attempted a tool")
            metadata = {
                "request_sha256": request_hash,
                "role": role,
                "model": self.settings["model"],
                "provider": self.settings["provider_id"],
                "effort": self.settings["effort"],
                "codex_version": self.caps["version"],
                "usage": usage,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "created_at": utc_now(),
                "response_sha256": digest(dumps(value)),
                "disabled_features": self.caps["disabled_features"],
            }
            atomic_write(response, dumps(value))
            atomic_write(metadata_path, dumps(metadata))
            return value, metadata
