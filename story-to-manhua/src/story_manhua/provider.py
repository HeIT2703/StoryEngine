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
import sys
import tempfile
import threading
import time
import tomllib
import uuid
from copy import copy, deepcopy
from pathlib import Path
from urllib.parse import urlsplit

from .prompts import instructions
from .request_context import COMPACT_GUIDANCE, GUIDANCE, compact, prepare
from .request_context import POLICY as CONTEXT_POLICY
from .response_contract import POLICY as RESPONSE_POLICY
from .response_contract import parse as parse_response
from .response_contract import reconnect_notices, render
from .schemas import request_schema, validate
from .source_links import POLICY as SOURCE_CONTRACT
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
DEFAULT_NETWORK_RETRIES = 5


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
    provider.update(request_max_retries=DEFAULT_NETWORK_RETRIES, stream_max_retries=DEFAULT_NETWORK_RETRIES)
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
    def status_is(code):
        return re.search(
            rf"\b(?:http(?:/[\d.]+)?\s+|unexpected\s+status\s+|response\s+status\s+|"
            rf"status(?:\s+code)?[\"']?\s*[:=]\s*|error\s+code\s*:\s*){code}\b",
            folded,
        ) is not None

    if any(marker in folded for marker in ("context_length_exceeded", "maximum context length", "context window exceeded")):
        return "UPSTREAM_CONTEXT", "Provider rejected the input context; the plugin applies no local context ceiling"
    if "max_output_tokens" in folded or "maximum output tokens" in folded:
        return "MODEL_OUTPUT_LIMIT", "Codex response exceeded its output-token limit; inspect the call trace"
    if status_is(524):
        return "UPSTREAM_TIMEOUT", "Upstream returned HTTP 524; preserve the checkpoint and retry only after the provider recovers"
    if any(status_is(code) for code in (500, 502, 503, 504, 529)):
        return "UPSTREAM_UNAVAILABLE", "Provider returned a temporary service error; preserve the exact task for resume"
    if (status_is(401) or status_is(403)
            or any(marker in folded for marker in (
                "unauthorized", "invalid_api_key", "invalid api key", "authentication failed",
                "authentication failure", "invalid bearer token"
            ))):
        return "UPSTREAM_AUTH", "Provider rejected authentication; keep the Docker auth configuration"
    if any(s in folded for s in ("model_not_found", "unsupported model", "model is not supported")):
        return "MODEL_UNSUPPORTED", "Provider does not route the selected model; no model was substituted"
    if status_is(429) or "rate limit" in folded:
        return "RATE_LIMIT", "Provider rate limit; resume explicitly when available"
    if any(marker in folded for marker in ("connection refused", "connection reset", "econnreset", "failed to connect",
                                            "error sending request", "stream disconnected", "temporary failure in name resolution")):
        return "UPSTREAM_NETWORK", "Provider connection failed; preserve the checkpoint for network recovery"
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
    def __init__(self, root, settings, cancel=lambda: False, progress=print, timeout=0):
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
        self._recovery_index = None
        self._recovery_lock = threading.Lock()

    def call(self, role, context, attempt=0, images=()):
        from .model_routing import request_settings

        worker = copy(self)
        worker.settings = request_settings(self.settings, role, context)
        return worker._recorded_call(role, context, attempt, images)

    def _recorded_call(self, role, context, attempt=0, images=()):
        from . import __version__

        record = {"role": role, "model": self.settings["model"],
                  "engine_version": __version__,
                  "provider": self.settings["provider_id"], "effort": self.settings["effort"],
                  "started_at": utc_now(), "status": "running",
                  "response_contract_policy": RESPONSE_POLICY,
                  "dispatched": False, "usage": None, "elapsed_seconds": 0,
                  "format_recovery_attempt": context.get("format_recovery", {}).get("attempt", 0)}
        record["network_retry_policy"] = {name: self.settings["provider"].get(name)
                                          for name in ("request_max_retries", "stream_max_retries")}
        ledger = self.root / "attempts" / (uuid.uuid4().hex + ".json")
        started = time.monotonic()
        atomic_write(ledger, dumps(record))
        try:
            result = self._call_once(role, context, attempt, images, record, ledger)
            record["status"] = "cache_hit" if record.get("cache_hit") else "succeeded"
            return result[0], {**result[1], "dispatch_attempt_id": ledger.stem,
                               "cache_hit": bool(record.get("cache_hit"))}
        except BaseException as error:
            record.update(status="failed", error_code=getattr(error, "code", type(error).__name__))
            raise
        finally:
            record.update(finished_at=utc_now(), elapsed_seconds=round(time.monotonic() - started, 3))
            atomic_write(ledger, dumps(record))

    def recovery_candidates(self, role, context, images=()):
        """Offer exact-task historical raw shots for the current checker to accept.

        Prompt changes may invalidate the ordinary hash cache. Reuse is narrowly
        scoped to shots with identical complete context, image order and runtime;
        no source, cast or partial profile matching is permitted.
        """
        if role != "scene_shots_v3":
            return []
        with self._recovery_lock:
            if self._recovery_index is None:
                index = {}
                for path in self.root.glob("*/request.json"):
                    request = load_json(path)
                    if request.get("role") != role:
                        continue
                    marker = "\n\nDATA_JSON:\n"
                    if marker not in request.get("prompt", ""):
                        continue
                    try:
                        data = json.loads(request["prompt"].split(marker, 1)[1])
                    except ValueError:
                        continue
                    data.pop("format_recovery", None)
                    packet, _ = prepare(role, data)
                    key = digest(compact(packet))
                    index.setdefault(key, []).append((path.parent, request))
                self._recovery_index = index
        packet, _ = prepare(role, context)
        from .model_routing import request_settings

        expected = request_settings(self.settings, role, context)
        attached = [{"index": n + 1, "sha256": digest(Path(p).read_bytes())} for n, p in enumerate(images)]
        results = []
        for directory, request in self._recovery_index.get(digest(compact(packet)), []):
            if (request.get("settings") != expected or request.get("codex") != self.caps["version"]
                    or request.get("attached_images") != attached):
                continue
            if digest(dumps(request)) != directory.name:
                raise EngineError("CALL_CACHE", "Historical request checksum mismatch")
            if not (directory / "metadata.json").is_file() or not (directory / "response.json").is_file():
                continue
            metadata = load_json(directory / "metadata.json")
            if (metadata.get("request_sha256") != directory.name
                    or metadata.get("response_sha256") != digest((directory / "response.json").read_bytes())):
                raise EngineError("CALL_CACHE", "Historical response checksum mismatch")
            results.append((load_json(directory / "response.json"), metadata))
        return sorted(results, key=lambda pair: pair[1].get("created_at", ""), reverse=True)

    def record_recovery_reuse(self, metadata):
        key = uuid.uuid4().hex
        record = {"role": metadata["role"], "request_sha256": metadata["request_sha256"],
                  "status": "cache_hit", "cache_hit": True, "dispatched": False,
                  "usage": None, "elapsed_seconds": 0, "started_at": utc_now(), "finished_at": utc_now(),
                  "recovery_reuse": True}
        atomic_write(self.root / "attempts" / (key + ".json"), dumps(record))
        self.progress(f"[{metadata['role']}] recovered source-validated response {metadata['request_sha256'][:10]}")
        return {**metadata, "dispatch_attempt_id": key, "cache_hit": True, "recovery_reuse": True}

    def _call_once(self, role, context, attempt, images, record, ledger):
        image_paths = [Path(path).resolve() for path in images]
        if len(image_paths) > 5 or any(not path.is_file() for path in image_paths):
            raise EngineError("IMAGE_INPUT", "Expected up to five existing image files")
        record.update(attached_image_count=len(image_paths),
                      attached_image_file_bytes=sum(path.stat().st_size for path in image_paths))
        compact_task = self.settings.get("compact_task_packet", False)
        packet, receipt = prepare(role, context, compact_task=compact_task)
        native_schema = request_schema(role, context)
        from .design_context import budget, guidance

        task_guidance = GUIDANCE + (COMPACT_GUIDANCE if compact_task else "") + guidance(role, packet)
        legacy_prompt = instructions(role) + task_guidance + "\n\nDATA_JSON:\n" + compact(packet)
        brief_context = {**context, "_brief_role": role}
        prompt = render(legacy_prompt, native_schema, context=brief_context, compact_task=compact_task)
        input_budget = budget(role, prompt, native_schema)
        over_budget = input_budget and input_budget["conservative_tokens"] > input_budget["budget_tokens"]
        file_manifest = None
        if not over_budget and (len(prompt) > 1_048_576 or os.environ.get("STORYENGINE_FORCE_TASK_FILES") == "1"):
            from .task_files import POLICY as FILE_POLICY
            from .task_files import compact as file_compact
            from .task_files import encode

            page_root, pages = encode(packet)
            file_manifest = {"policy": FILE_POLICY, "root": page_root,
                             "logical_sha256": digest(file_compact(packet)),
                             "pages": {k: digest(file_compact(v)) for k, v in pages.items()}}
            body = instructions(role).replace(
                "Use no tools, files, shell, plugins, browsing or subagents.",
                "Use only the story_task.read_page MCP tool for the immutable task pages. No shell or other tools.",
            )
            body += task_guidance + """\nTASK FILE TRANSPORT: read EVERY page in the manifest with story_task.read_page.
Assemble DATA_JSON losslessly: $task_page refers to a page; $concat_array joins arrays;
$concat_text joins strings; $merge_objects merges disjoint object entries. These markers
are transport metadata, never missing story facts. Read all pages before deciding. Keep
the exact global source IDs. Return only the requested final JSON after reading.
TASK_FILES_MANIFEST:\n""" + compact(file_manifest)
            prompt = render(body, native_schema, context=brief_context, compact_task=compact_task).replace(
                "preamble, commentary or tool calls.",
                "preamble or commentary in the final response. Before that final response, "
                "use only story_task.read_page to read the task data.",
            )
        identity = {
            "role": role,
            "prompt": prompt,
            "schema": native_schema,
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
        candidate_hashes = []
        # Retry policy does not change model content. Reuse an exact 2.1.0
        # response cached with retries disabled when all other inputs match.
        provider = self.settings.get("provider", {})
        for candidate_prompt in (prompt, legacy_prompt):
            candidate_identity = deepcopy(identity)
            candidate_identity["prompt"] = candidate_prompt
            candidate_hashes.append(digest(dumps(candidate_identity)))
            if provider.get("request_max_retries") == provider.get("stream_max_retries") == 5:
                candidate_identity["settings"]["provider"].update(request_max_retries=0, stream_max_retries=0)
                candidate_hashes.append(digest(dumps(candidate_identity)))
        for candidate_hash in candidate_hashes:
            candidate_dir = self.root / candidate_hash
            candidate_response = candidate_dir / "response.json"
            candidate_metadata = candidate_dir / "metadata.json"
            if not candidate_response.exists() or not candidate_metadata.exists():
                continue
            candidate_request = candidate_dir / "request.json"
            if not candidate_request.exists() or digest(dumps(load_json(candidate_request))) != candidate_hash:
                raise EngineError("CALL_CACHE", "Cached model request checksum mismatch")
            value = validate(role, load_json(candidate_response), schema=native_schema)
            metadata = load_json(candidate_metadata)
            if (metadata.get("request_sha256") != candidate_hash
                    or metadata.get("response_sha256") != digest(candidate_response.read_bytes())):
                raise EngineError("CALL_CACHE", "Cached model output checksum mismatch")
            validation = candidate_dir / "validation.json"
            if validation.is_file():
                outcome = load_json(validation)
                if (role not in {"scene_shots_v6", "scene_shots_v7", "scene_shots_v8", "scene_shot_patch_v1", "scene_shot_patch_v2", "scene_shot_patch_v3", "scene_shot_patch_v4"}
                        and outcome.get("contract") == SOURCE_CONTRACT and outcome.get("status") == "rejected"
                        and outcome.get("response_sha256") == metadata.get("response_sha256")):
                    self.progress(f"[{role}] bypassing rejected response {candidate_hash[:10]}")
                    continue
            self.progress(f"[{role}] reusing JSON response {candidate_hash[:10]}; source validation follows")
            legacy_contract = load_json(candidate_request).get("prompt") == legacy_prompt
            record.update(cache_hit=True, request_sha256=candidate_hash, legacy_contract_cache=legacy_contract)
            return value, {**metadata, "legacy_contract_cache": legacy_contract}
        call_dir.mkdir(parents=True, exist_ok=True)
        atomic_write(call_dir / "request.json", dumps(identity))
        atomic_write(call_dir / "context_receipt.json", dumps({**receipt, "prompt_chars": len(prompt),
                    "schema_chars": len(compact(native_schema)), "response_contract_policy": RESPONSE_POLICY,
                    **({"input_budget": input_budget} if input_budget else {})}))
        if input_budget:
            record["input_budget"] = input_budget
            if over_budget:
                raise EngineError("DESIGN_INPUT_BUDGET", "Visual design input needs a smaller source scope", input_budget)
        pages_dir = call_dir / "task-pages"
        if file_manifest:
            from .task_files import write

            if write(pages_dir, packet) != file_manifest:
                raise EngineError("CORRUPT", "Task file manifest changed during dispatch preparation")
            (pages_dir / "reads.jsonl").unlink(missing_ok=True)
            record["file_context_policy"] = file_manifest["policy"]
        if len(prompt) > 1_048_576:
            raise EngineError("CLI_INPUT_LIMIT", "Task exceeds this Codex CLI's turn-input protocol limit; repartition the task before retrying",
                              {"actual_chars": len(prompt), "cli_limit_chars": 1_048_576, "dispatched": False})
        self.progress(
            f"[{role}] calling {self.settings['model']} ({self.settings['effort'] or 'default effort'})"
        )
        with tempfile.TemporaryDirectory(prefix="novel-codex-") as scratch:
            scratch = Path(scratch)
            schema_path, output_path = scratch / "schema.json", scratch / "response.json"
            atomic_write(schema_path, dumps(native_schema))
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
            if key and not env.get(key, "").strip():
                raise EngineError("CLIENT_AUTH", f"Required Docker environment variable is absent: {key}")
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
            if file_manifest:
                values["mcp_servers.story_task"] = {
                    "command": sys.executable,
                    "args": ["-m", "story_manhua.task_files", str(pages_dir.resolve())],
                    "env": {"PYTHONPATH": str(Path(__file__).resolve().parents[1]), "PYTHONUNBUFFERED": "1"},
                    "required": True,
                    "enabled_tools": ["read_page"],
                    "tools": {"read_page": {"approval_mode": "approve"}},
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
            # Redirect stdout to a private spool so it can be observed while
            # communicate writes stdin and waits for the child.
            stdout_path = scratch / "events.jsonl"
            stderr_path = scratch / "stderr.log"
            started = time.monotonic()
            try:
                with stdout_path.open("wb") as stdout_sink, stderr_path.open("wb") as stderr_sink:
                    process = subprocess.Popen(
                        args,
                        stdin=subprocess.PIPE,
                        stdout=stdout_sink,
                        stderr=stderr_sink,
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
            event_offset = 0

            def observe_events(*, final=False):
                nonlocal event_offset
                with stdout_path.open("rb") as spool:
                    spool.seek(event_offset)
                    for line in spool:
                        if not final and not line.endswith(b"\n"):
                            break
                        event_offset += len(line)
                        try:
                            event = json.loads(line)
                        except (ValueError, UnicodeError):
                            continue
                        if not isinstance(event, dict):
                            continue
                        elapsed = round(time.monotonic() - started, 3)
                        record.setdefault("first_cli_event_seconds", elapsed)
                        record.update(last_cli_event=event.get("type"), last_cli_event_seconds=elapsed)
                        item = event.get("item") or {}
                        if item.get("type") in {"agent_message", "reasoning"} and item.get("text"):
                            record.setdefault("first_cli_visible_model_output_seconds", elapsed)
                        if reconnect_notices([event]):
                            record["live_cli_reconnects"] = record.get("live_cli_reconnects", 0) + 1
                    return "last_cli_event_seconds" in record

            try:
                while not finished.wait(0.25):
                    if self.cancel():
                        raise EngineError("PAUSED", "Pause requested; committed chapters are preserved")
                    elapsed = time.monotonic() - started
                    if self.timeout and elapsed > self.timeout:
                        raise EngineError(
                            "MODEL_TIMEOUT", f"{role} exceeded {self.timeout} seconds; no automatic retry"
                        )
                    previous_offset = event_offset
                    if observe_events() and event_offset != previous_offset:
                        atomic_write(ledger, dumps(record))
                    if time.monotonic() >= next_update:
                        event = record.get("last_cli_event") or "awaiting_cli_event"
                        reconnects = record.get("live_cli_reconnects", 0)
                        self.progress(f"[{role} {ledger.stem[:8]}] {elapsed:.0f}s, CLI: {event}, reconnects: {reconnects}")
                        next_update = time.monotonic() + 25
                if "error" in result:
                    raise result["error"]
            except BaseException as exc:
                interrupted = exc
                terminate(process)
                worker.join(timeout=10)
            observe_events(final=True)
            captured_stdout, captured_stderr = result.get("output", (None, None))
            stdout = captured_stdout if captured_stdout is not None else stdout_path.read_text("utf-8", errors="replace")
            stderr = captured_stderr if captured_stderr is not None else stderr_path.read_text("utf-8", errors="replace")
            secret = env.get(key, "") if key else ""

            def redact(text):
                if secret:
                    text = text.replace(secret, "[REDACTED]").replace(json.dumps(secret)[1:-1], "[REDACTED]")
                return re.sub(r"(?i)Bearer\s+[^\s\"']+", "Bearer [REDACTED]", text)

            atomic_write(call_dir / "events.jsonl", redact(stdout))
            atomic_write(call_dir / "stderr.log", redact(stderr))
            atomic_write(ledger.with_suffix(".events.jsonl"), redact(stdout))
            atomic_write(ledger.with_suffix(".stderr.log"), redact(stderr))
            if "input_too_large" in stderr or "Input exceeds the maximum length" in stderr:
                record.update(dispatched=False, local_rejection="CLI_INPUT_LIMIT")
            # Capture usage and explicit CLI reconnect notices even on failure.
            events = []
            for line in stdout.splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                events.append(event)
                if event.get("type") == "turn.completed":
                    record["usage"] = event.get("usage")
            reconnects = reconnect_notices(events)
            record["codex_reported_stream_reconnects"] = len(reconnects)
            if interrupted:
                raise interrupted
            if process.returncode:
                code, message = classify_failure(stdout + stderr)
                if code == "UPSTREAM_CONTEXT":
                    from .design_context import upstream_context_details

                    details = upstream_context_details(role, request_hash, events, input_budget)
                    record["context_error"] = details
                    raise EngineError(code, message, details)
                raise EngineError(code, message)
            if file_manifest:
                from .task_files import verify_reads

                missing = verify_reads(pages_dir)
                if missing:
                    raise EngineError("MODEL_OUTPUT", "Model did not read all immutable task pages",
                                      {"unread_pages": sorted(missing)})
            if not output_path.exists():
                raise EngineError("MODEL_OUTPUT", "Codex returned no final message")
            raw = output_path.read_text(encoding="utf-8")
            atomic_write(call_dir / "response.raw.txt", redact(raw))
            value, parse_mode = parse_response(raw)
            record.update(response_contract_policy=RESPONSE_POLICY, response_parse_mode=parse_mode)
            try:
                validate(role, value, schema=native_schema)
            except EngineError as exc:
                exc.previous_response = value
                raise
            usage = None
            for index, event in enumerate(events):
                if event.get("type") == "turn.completed":
                    usage = event.get("usage")
                if event.get("type") == "turn.failed":
                    raise EngineError(*classify_failure(stdout + stderr))
                recovered = event in reconnects and any(
                    later.get("type") == "turn.completed" for later in events[index + 1:]
                )
                if event.get("type") == "error" and not recovered:
                    raise EngineError(*classify_failure(stdout + stderr))
                item = event.get("item", {})
                if (file_manifest and item.get("type") == "mcp_tool_call"
                        and item.get("server") == "story_task" and item.get("tool") == "read_page"):
                    continue
                if item.get("type") in (
                    "command_execution",
                    "mcp_tool_call",
                    "web_search",
                    "collab_tool_call",
                ):
                    raise EngineError("CHILD_TOOL_USE", "Model child unexpectedly attempted a tool")
            metadata = {
                "request_sha256": request_hash,
                "dispatch_attempt_id": ledger.stem,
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
                "codex_reported_stream_reconnects": len(reconnects),
                "context_policy": CONTEXT_POLICY,
                "response_contract_policy": RESPONSE_POLICY,
                "response_parse_mode": parse_mode,
            }
            atomic_write(response, dumps(value))
            atomic_write(metadata_path, dumps(metadata))
            atomic_write(self.root / "raw_responses" / (ledger.stem + ".json"), dumps(value))
            return value, metadata
