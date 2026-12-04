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
from copy import copy, deepcopy
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from .prompts import instructions
from .provider_routing import LIVE_PROFILE
from .request_context import GUIDANCE, compact, prepare
from .request_context import POLICY as CONTEXT_POLICY
from .response_contract import POLICY as RESPONSE_POLICY
from .response_contract import parse as parse_response
from .response_contract import reconnect_notices, render
from .schemas import SCHEMAS, validate
from .util import EngineError, atomic_write, digest, dumps, load_json, response_text_error, utc_now

MODEL_WAIT_POLICY = "no_plugin_deadline"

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
            [binary, "--version"], capture_output=True, text=True, check=True
        )
        help_result = subprocess.run(
            [binary, "exec", "--help"], capture_output=True, text=True, check=True
        )
        features = subprocess.run(
            [binary, "features", "list"], capture_output=True, text=True, check=True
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
    if "dịch vụ ai phản hồi quá thời gian" in folded:
        return "UPSTREAM_TIMEOUT", "Provider reported a response timeout; no HTTP status was established"
    if any(marker in folded for marker in ("connection refused", "connection reset", "econnreset", "failed to connect",
                                            "error sending request", "stream disconnected", "temporary failure in name resolution")):
        return "UPSTREAM_NETWORK", "Provider connection failed; preserve the checkpoint for network recovery"
    return "MODEL_FAILED", "Codex model call failed; inspect the redacted call trace"


def terminate(process):
    # Cleanup grace periods only apply after cancellation/interruption; they never
    # limit how long an active model request may run.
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


def request_identity(role, prompt, settings, attempt, cli_version, schema=None):
    micro = settings.get("call_policy") == "micro_scene_v1"
    return {
        "role": role, "prompt": prompt, "schema": schema or SCHEMAS[role], "settings": settings,
        "attempt": attempt,
        ("transport_compatibility" if micro else "codex"): "codex-structured-v1" if micro else cli_version,
    }


class CodexClient:
    def __init__(self, root, settings, cancel=lambda: False, progress=print):
        if os.environ.get("NOVEL_ENGINE_CHILD") == "1":
            raise EngineError("RECURSION", "Recursive engine calls are blocked")
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.settings, self.cancel, self.progress = (
            deepcopy(settings),
            cancel,
            progress,
        )
        self.caps = capabilities()
        self._attempt_local = threading.local()
        key = settings["provider"].get("env_key", "")
        if key and not os.environ.get(key, "").strip():
            raise EngineError("CLIENT_AUTH", f"Required Docker environment variable is absent: {key}")

    @property
    def last_attempt(self):
        return getattr(getattr(self, "_attempt_local", None), "value", {})

    @last_attempt.setter
    def last_attempt(self, value):
        if not hasattr(self, "_attempt_local"):
            self._attempt_local = threading.local()
        self._attempt_local.value = value

    def call(self, role, context, attempt=0, *, accept=None, ledger=None, dispatch_id=None, routing=LIVE_PROFILE):
        worker = copy(self)
        worker.settings = deepcopy(self.settings)
        worker.last_attempt = {}
        if self.settings.get("call_policy") == "micro_scene_v1" or role in ("intro_hook", "outro_cta"):
            from .operations import ROLE_EFFORTS

            worker.settings["call_policy"] = "micro_scene_v1"
            if not self.settings.get("force_uniform_effort"):
                worker.settings["effort"] = ROLE_EFFORTS.get(role, "medium")
        from .provider_routing import resolve

        worker.settings = resolve(worker.settings, role, "A", context, profile=routing)
        try:
            return worker._call(role, context, attempt, accept=accept, ledger=ledger, dispatch_id=dispatch_id)
        finally:
            self.last_attempt = worker.last_attempt

    def _call(self, role, context, attempt=0, *, accept=None, ledger=None, dispatch_id=None):
        from .schemas import obj, string
        from .source_memory import GUIDANCE as SOURCE_GUIDANCE
        from .source_memory import POLICIES as SOURCE_POLICIES
        from .source_memory import TARGETED_GUIDANCE, TARGETED_POLICY
        from .source_memory import response as scoped_response
        from .source_ranges import RANGE_SCHEMA

        micro = self.settings.get("call_policy") == "micro_scene_v1"
        packet, receipt = prepare(role, context)
        source_policy = packet.get("source_memory_contract")
        scoped = source_policy in SOURCE_POLICIES
        response_schema = SCHEMAS[role]
        if role == "chapter_roadmap" and packet.get("roadmap_registry"):
            from .micro_schemas import roadmap_schema

            response_schema = roadmap_schema(response_schema, packet["roadmap_registry"])
        elif role == "plan_reference_patch_v2":
            from .micro_schemas import reference_decision_schema

            response_schema = reference_decision_schema(packet)
        schema = response_schema
        if scoped:
            fields = {"result": {"anyOf": [response_schema, {"type": "null"}]}, "missing_source": string(None, 0)}
            if source_policy == TARGETED_POLICY:
                fields["source_ranges"] = {"type": "array", "items": RANGE_SCHEMA}
            schema = obj(**fields)
        if micro:
            from .micro_prompts import render_prompt

            prompt = render_prompt(role, packet)
        else:
            instruction = instructions(role)
            spoken_sound = packet.pop("spoken_sound_guidance", None)
            if spoken_sound:
                instruction += "\n\nSpoken sound in the manuscript\n" + spoken_sound
            prompt = instruction + GUIDANCE + "\n\nDATA_JSON:\n" + compact(packet)
        if scoped:
            prompt = (TARGETED_GUIDANCE if source_policy == TARGETED_POLICY else SOURCE_GUIDANCE) + "\n" + prompt
        legacy_prompt = prompt
        prompt = render(prompt, schema)
        identity = request_identity(role, prompt, self.settings, attempt, self.caps["version"], schema)
        request_hash = digest(dumps(identity))
        call_dir = self.root / request_hash
        response = call_dir / "response.json"
        metadata_path = call_dir / "metadata.json"
        historical = [] if scoped else [digest(dumps(request_identity(
            role, legacy_prompt, self.settings, attempt, self.caps["version"]
        )))]

        def unpack(value, metadata):
            if not scoped:
                return value, metadata
            result, reason = scoped_response(value)
            return result, {
                **metadata, "source_memory_policy": source_policy, "missing_source": reason,
                **({"missing_source_ranges": value["source_ranges"]} if source_policy == TARGETED_POLICY else {}),
            }

        def check(value, metadata):
            result = unpack(value, metadata)
            if accept:
                accept(*result)
            return result

        def reuse(value, metadata, candidate_hash):
            if response_text_error(value):
                return None
            try:
                result = check(value, {**metadata, "cache_hit": True,
                                       "legacy_contract_cache": candidate_hash != request_hash})
            except EngineError as error:
                if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                    raise
                self.progress(f"[{role}] skipping rejected response {candidate_hash[:10]}: {error}")
                return None
            self.progress(f"[{role}] reusing validated response {candidate_hash[:10]}")
            return result

        for candidate_hash in dict.fromkeys((request_hash, *historical)):
            candidate = self.root / candidate_hash
            cached, receipt_path = candidate / "response.json", candidate / "metadata.json"
            if not cached.exists() or not receipt_path.exists():
                continue
            request_path = candidate / "request.json"
            if not request_path.exists() or digest(dumps(load_json(request_path))) != candidate_hash:
                raise EngineError("CALL_CACHE", "Cached model request checksum mismatch")
            value = validate(role, load_json(cached), schema)
            metadata = load_json(receipt_path)
            if (metadata.get("request_sha256") != candidate_hash or
                    metadata.get("response_sha256") != digest(cached.read_bytes())):
                raise EngineError("CALL_CACHE", "Cached model output checksum mismatch")
            if result := reuse(value, metadata, candidate_hash):
                return result
        for journal in sorted((call_dir / "attempts").glob("*/received.json"), reverse=True):
            request_path = call_dir / "request.json"
            if not request_path.is_file() or digest(dumps(load_json(request_path))) != request_hash:
                raise EngineError("CALL_CACHE", "Dispatch receipt request checksum mismatch")
            saved = load_json(journal)
            if saved["receipt"].get("request_sha256") != request_hash:
                raise EngineError("CALL_CACHE", "Dispatch receipt does not match its request")
            raw = saved.get("final_message")
            if raw is None:
                continue
            if not isinstance(raw, str) or digest(raw) != saved.get("final_message_sha256"):
                raise EngineError("CALL_CACHE", "Dispatch receipt response checksum mismatch")
            try:
                value, parse_mode = parse_response(raw)
                validate(role, value, schema)
            except EngineError:
                continue
            if response_text_error(value):
                continue
            if result := reuse(value, {**saved["receipt"], "response_parse_mode": parse_mode,
                                       "response_sha256": digest(dumps(value))}, request_hash):
                replay_metadata = {**saved["receipt"], "response_parse_mode": parse_mode,
                                   "response_sha256": digest(dumps(value)), "cache_hit": False}
                atomic_write(response, dumps(value))
                atomic_write(metadata_path, dumps(replay_metadata))
                return result
        call_dir.mkdir(parents=True, exist_ok=True)
        atomic_write(call_dir / "request.json", dumps(identity))
        atomic_write(call_dir / "context_receipt.json", dumps({**receipt, "prompt_chars": len(prompt), "schema_chars": len(compact(schema)), "response_contract_policy": RESPONSE_POLICY}))
        self.progress(
            f"[{role}] calling {self.settings['model']} ({self.settings['effort'] or 'default effort'})"
        )
        trace = call_dir / "attempts" / (dispatch_id or uuid4().hex)
        if ledger:
            ledger.bind(dispatch_id, trace / "received.json", request_hash)
        return unpack(*self._execute(role, prompt, request_hash, call_dir, response, metadata_path,
                                     schema=schema, check=check, trace=trace))

    def _execute(self, role, prompt, request_hash, call_dir, response, metadata_path, *, schema, check, trace):
        with tempfile.TemporaryDirectory(prefix="novel-codex-") as scratch:
            scratch = Path(scratch)
            schema_path, output_path = scratch / "schema.json", scratch / "response.json"
            atomic_write(schema_path, dumps(schema or SCHEMAS[role]))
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
            except OSError as exc:
                raise EngineError("MODEL_FAILED", "Cannot start Codex child") from exc
            finished, result = threading.Event(), {}

            def exchange():
                try:
                    # communicate drains both pipes while the main thread remains
                    # responsive to explicit pause/interrupt. Waiting has no deadline.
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
                    if time.monotonic() >= next_update:
                        elapsed = time.monotonic() - started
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

            def save_trace(name, value):
                raw = redact(value)
                atomic_write(trace / name, raw)
                atomic_write(call_dir / name, raw)

            usage, events = None, []
            for line in stdout.splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                events.append(event)
                if event.get("type") == "turn.completed":
                    usage = event.get("usage")
            reconnects = reconnect_notices(events)
            self.last_attempt = {
                "request_sha256": request_hash, "role": role, "model": self.settings["model"],
                "provider": self.settings["provider_id"], "effort": self.settings["effort"],
                "usage": usage, "elapsed_seconds": round(time.monotonic() - started, 3),
                "created_at": utc_now(), "codex_version": self.caps["version"],
                "model_wait_policy": MODEL_WAIT_POLICY,
                "response_contract_policy": RESPONSE_POLICY,
                "codex_reported_stream_reconnects": len(reconnects),
                "trace_path": trace.relative_to(self.root).as_posix(),
            }
            response_bytes = output_path.read_bytes() if output_path.exists() else None
            failure = interrupted or (EngineError(*classify_failure(stdout + stderr)) if process.returncode else None)
            for index, event in enumerate(events):
                recovered = event in reconnects and any(
                    later.get("type") == "turn.completed" for later in events[index + 1:]
                )
                if event.get("type") == "turn.failed" or (event.get("type") == "error" and not recovered):
                    failure = failure or EngineError(*classify_failure(stdout + stderr))
                item = event.get("item", {})
                if item.get("type") in ("command_execution", "mcp_tool_call", "web_search", "collab_tool_call"):
                    failure = failure or EngineError("CHILD_TOOL_USE", "Model child unexpectedly attempted a tool")
            # Publish one durable record before any cache or trace projections.
            # Recovery still runs the current schema and task checks on its text.
            journal = {"receipt": self.last_attempt}
            if not failure and response_bytes is not None:
                try:
                    raw = response_bytes.decode("utf-8")
                except UnicodeDecodeError:
                    pass
                else:
                    if redact(raw) == raw:
                        journal.update(final_message=raw, final_message_sha256=digest(raw))
            atomic_write(trace / "received.json", dumps(journal))
            save_trace("events.jsonl", stdout)
            save_trace("stderr.log", stderr)
            if response_bytes is not None:
                save_trace("response.raw.txt", response_bytes.decode("utf-8", errors="backslashreplace"))
            if failure:
                raise failure
            if response_bytes is None:
                raise EngineError("MODEL_OUTPUT", "Codex returned no final message")
            try:
                value, parse_mode = parse_response(response_bytes.decode("utf-8"))
            except UnicodeDecodeError as exc:
                self.last_attempt["response_error"] = f"Invalid UTF-8 at byte {exc.start}"
                raise EngineError("MODEL_OUTPUT", "Final message is not valid UTF-8") from exc
            except EngineError as exc:
                if isinstance(exc.__cause__, json.JSONDecodeError):
                    cause = exc.__cause__
                    self.last_attempt["response_error"] = (
                        f"{cause.msg} at line {cause.lineno}, column {cause.colno}"
                    )
                raise
            self.last_attempt["response_parse_mode"] = parse_mode
            if error := response_text_error(value):
                self.last_attempt["response_error"] = error
                failure = EngineError("MODEL_OUTPUT", error)
                # Lone surrogates cannot be serialized into the next UTF-8 request.
                try:
                    dumps(value).encode("utf-8")
                except UnicodeEncodeError:
                    pass
                else:
                    failure.previous_response = value
                raise failure
            try:
                validate(role, value, schema)
                check(value, self.last_attempt)
            except EngineError as exc:
                self.last_attempt["response_error"] = str(exc)
                exc.previous_response = value
                raise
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
                "cache_hit": False,
                "model_wait_policy": MODEL_WAIT_POLICY,
                "context_policy": CONTEXT_POLICY,
                "response_contract_policy": RESPONSE_POLICY,
                "response_parse_mode": parse_mode,
                "codex_reported_stream_reconnects": len(reconnects),
                "trace_path": self.last_attempt["trace_path"],
            }
            atomic_write(response, dumps(value))
            atomic_write(metadata_path, dumps(metadata))
            return value, metadata
