"""Run the chosen text model only inside the existing isolated Codex Docker."""

from __future__ import annotations

import json
import re
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from .assets import atomic_json

IMAGE = "codex-proxypal-local:0.166.0"
HOME_VOLUME = "codex-proxypal-7964d6b385d0-home"
ROUTE = {"provider": "proxypal", "model": "gpt-6-luna", "effort": "max"}
SECRET = re.compile(r"(?i)\b(?:sk-[a-z0-9_-]{12,}|bearer\s+[a-z0-9._-]{12,})")


def run_agent(
    task: Path, workspace: Path, env_file: Path, prompt: str,
    payload: dict, schema: dict, container_id: str, validate=None,
) -> dict:
    from jsonschema import validate as validate_schema

    task.mkdir(parents=True, exist_ok=True)
    request = {"input": payload, "prompt": prompt, "schema": schema, "route": ROUTE}
    request_path = task / "request.json"
    if request_path.exists():
        if json.loads(request_path.read_text(encoding="utf-8")) != request:
            raise ValueError(f"{task.name}: the saved request has changed")
    else:
        atomic_json(task / "input.json", payload)
        atomic_json(task / "schema.json", schema)
        atomic_json(request_path, request)
    saved = task / "result.json"
    if saved.exists():
        result = json.loads(saved.read_text(encoding="utf-8"))
        validate_schema(result, schema)
        if validate:
            validate(result)
        return result

    if not env_file.is_file():
        raise OSError("ProxyPal credential file is unavailable in the isolated launcher")
    subprocess.run(["docker", "volume", "inspect", HOME_VOLUME],
                   stdout=subprocess.DEVNULL, check=True)
    command = [
        "docker", "run", "-i", "--rm", "--init", "--user", "node", "--name", container_id,
        "--label", f"storyengine.audio.task={task.name}",
        "--env-file", str(env_file), "--env", "CODEX_HOME=/home/node/.codex",
        "--mount", f"type=volume,src={HOME_VOLUME},dst=/home/node/.codex",
        "--mount", f"type=bind,src={workspace},dst=/workspace,readonly",
        "--mount", f"type=bind,src={task},dst=/job,readonly", "--workdir", "/job",
        "--entrypoint", "codex", IMAGE, "exec", "--json", "--ephemeral",
        "--ignore-user-config", "--skip-git-repo-check", "--sandbox", "read-only",
        "--model", ROUTE["model"], "--output-schema", "/job/schema.json",
        "-c", 'model_provider="proxypal"', "-c", 'model_reasoning_effort="max"',
        "-c", 'model_providers.proxypal={name="ProxyPal",'
        'base_url="http://host.docker.internal:8317/v1",wire_api="responses",'
        'env_key="PROXYPAL_API_KEY"}',
        "-",
    ]
    attempt = len(list(task.glob("*.receipt.json"))) + 1
    # Keep logs if a previous process stopped before publishing its receipt.
    while (task / f"{attempt:03d}.events.jsonl").exists():
        attempt += 1
    log = task / f"{attempt:03d}.events.jsonl"
    receipt_path = task / f"{attempt:03d}.receipt.json"
    receipt = {"route": ROUTE, "container": container_id, "attempt": attempt,
               "started_utc": datetime.now(UTC).isoformat(), "status": "running"}
    atomic_json(receipt_path, receipt)
    begin = time.monotonic()
    message = None
    try:
        with (
            (task / "stdin.txt").open("wb+") as input_stream,
            log.open("x", encoding="utf-8", newline="\n") as output,
        ):
            input_stream.write((prompt + "\nDATA_JSON:\n" + json.dumps(
                payload, ensure_ascii=False, separators=(",", ":"),
            )).encode("utf-8"))
            input_stream.flush()
            input_stream.seek(0)
            with subprocess.Popen(
                command, stdin=input_stream, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
            ) as process:
                for line in process.stdout:
                    safe = SECRET.sub("[redacted]", line)
                    output.write(safe)
                    output.flush()
                    try:
                        event = json.loads(safe)
                    except ValueError:
                        continue
                    item = event.get("item", {})
                    if (event.get("type") == "item.completed"
                            and item.get("type") == "agent_message"):
                        message = item["text"]
                    if event.get("type") == "turn.completed":
                        receipt["usage"] = event.get("usage")
                    if event.get("type") in {"turn.failed", "error"}:
                        receipt["last_error"] = event.get("error", event.get("message"))
                receipt["exit_code"] = process.wait()
        if receipt["exit_code"] or not message:
            raise RuntimeError(f"{task.name}: Codex failed; see {log}")
        result = json.loads(message)
        validate_schema(result, schema)
        if validate:
            validate(result)
        atomic_json(saved, result)
        receipt["status"] = "completed"
        return result
    except Exception as exc:
        receipt.update(status="failed", error=SECRET.sub("[redacted]", str(exc)))
        raise
    finally:
        receipt["wall_seconds"] = round(time.monotonic() - begin, 3)
        atomic_json(receipt_path, receipt)
