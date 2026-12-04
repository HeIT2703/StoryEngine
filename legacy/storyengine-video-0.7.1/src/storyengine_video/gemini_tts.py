"""Local Gemini MCP jobs and a read-only cache handoff; keys stay on Windows."""

from __future__ import annotations

import asyncio
import io
import math
import os
import re
import time
import wave
from contextlib import AsyncExitStack
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from .prompts import INTRO_PROFILES
from .util import EngineError, atomic_write, digest, dumps, load_json, utc_now

MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]
# The local MCP advertises five examples, not a complete provider capability list.
# Google prebuilt names: https://firebase.google.com/docs/ai-logic/generate-speech
PREBUILT_VOICES = frozenset({
    "Achernar", "Achird", "Algenib", "Algieba", "Alnilam", "Aoede", "Autonoe",
    "Callirrhoe", "Charon", "Despina", "Enceladus", "Erinome", "Fenrir", "Gacrux",
    "Iapetus", "Kore", "Laomedeia", "Leda", "Orus", "Puck", "Pulcherrima",
    "Rasalgethi", "Sadachbia", "Sadaltager", "Schedar", "Sulafat", "Umbriel",
    "Vindemiatrix", "Zephyr", "Zubenelgenubi",
})


def defaults():
    return {
        "url": os.environ.get("STORYENGINE_GEMINI_URL", "http://host.docker.internal:8780/mcp"),
        "cache_root": os.environ.get("STORYENGINE_GEMINI_CACHE", "/gemini-cache"),
        "windows_cache": os.environ.get("STORYENGINE_GEMINI_WINDOWS_CACHE", r"D:\Develop\MCP\gemini\cache"),
        "voice": INTRO_PROFILES["epic_urgent_v1"]["voice"],
        "target_seconds": list(INTRO_PROFILES["epic_urgent_v1"]["target_seconds"]),
        "lang": "vi-VN",
        "models": list(MODELS),
        "wait_seconds": 1200,
    }


def settings_for(root, overrides=None):
    values = defaults()
    path = Path(root) / "config.json"
    package_path = Path(root) / "intro_package.json"
    if package_path.exists():
        package = load_json(package_path)
        if package.get("target_seconds_estimate"):
            values["target_seconds"] = package["target_seconds_estimate"]
        if not path.exists() and package.get("narration_profile", {}).get("voice"):
            values["voice"] = package["narration_profile"]["voice"]
    if path.exists():
        values.update(load_json(path).get("gemini", {}))
    elif (Path(root) / "output/intro_gemini_receipt.json").exists():
        # A default-voice update must not charge again or recast an existing prepared take.
        receipt = load_json(Path(root) / "output/intro_gemini_receipt.json")
        if receipt.get("provider") == "gemini_mcp":
            for key in ("voice", "lang"):
                if receipt.get(key):
                    values[key] = receipt[key]
            if receipt.get("model_chain"):
                values["models"] = receipt["model_chain"]
    values.update({k: v for k, v in (overrides or {}).items() if v is not None})
    if not values["models"] or any(m not in MODELS for m in values["models"]):
        raise EngineError("GEMINI_MODEL", "Use the documented Gemini Flash TTS model chain")
    return values


def hook_for(root):
    root = Path(root)
    if (root / "config.json").exists():
        from .source import read_project

        config, _, _ = read_project(root)
        if not (root / "plan.json").exists():
            raise EngineError("INTRO_PLAN_MISSING", "Plan this video before synthesizing its introduction")
        return load_json(root / "plan.json")["hook"], config["source_sha256"]
    package = load_json(root / "intro_package.json")
    return package["hook"], package["source_sha256"]


def cached_take(take, settings):
    """Translate only a Gemini WAV under the explicitly mounted host cache directory."""
    path, allowed = PureWindowsPath(take), PureWindowsPath(settings["windows_cache"])
    try:
        relative = path.relative_to(allowed)
    except ValueError as exc:
        raise EngineError("GEMINI_CACHE_PATH", "Gemini returned a take outside its configured cache") from exc
    if (
        not path.is_absolute()
        or len(relative.parts) != 1
        or not re.fullmatch(r"gemini_[a-f0-9]{20,64}\.wav", relative.name)
    ):
        raise EngineError("GEMINI_CACHE_PATH", "Expected one Gemini cache WAV filename")
    base = Path(settings["cache_root"]).resolve()
    result = (base / relative.name).resolve()
    if not result.is_relative_to(base):
        raise EngineError("GEMINI_CACHE_PATH", "Gemini cache link escapes the mounted directory")
    return result


def copy_wave(path, target, tail=None):
    if not path.is_file():
        raise EngineError("GEMINI_CACHE_MISSING", "Gemini take is absent; check the read-only cache mount")
    if path.stat().st_size > 64 * 1024 * 1024:
        raise EngineError("GEMINI_WAV", "Introduction WAV exceeds the import size limit")
    raw = path.read_bytes()
    try:
        with wave.open(io.BytesIO(raw), "rb") as audio:
            params, frames = audio.getparams(), audio.getnframes()
            if audio.getsampwidth() != 2 or audio.getnchannels() not in (1, 2) or frames < 1:
                raise ValueError("PCM")
            duration = frames / audio.getframerate()
            if tail is not None:
                if not isinstance(tail, (float, int)) or not math.isfinite(tail) or tail <= 0:
                    raise ValueError("tail")
                if tail < duration:
                    frames = max(1, round(tail * audio.getframerate()))
                    output = io.BytesIO()
                    with wave.open(output, "wb") as trimmed:
                        trimmed.setparams(params)
                        trimmed.writeframes(audio.readframes(frames))
                    raw, duration = output.getvalue(), frames / audio.getframerate()
    except (wave.Error, EOFError, ValueError, ZeroDivisionError) as exc:
        raise EngineError("GEMINI_WAV", "Gemini did not return a usable PCM introduction") from exc
    atomic_write(target, raw)
    return {"sha256": digest(raw), "duration": duration, "samples": frames, "sample_rate": params.framerate}


class Gemini:
    def __init__(self, url):
        self.url, self.stack = url, AsyncExitStack()

    async def __aenter__(self):
        parsed = urlsplit(self.url)
        if (
            parsed.scheme != "http"
            or parsed.hostname not in ("127.0.0.1", "localhost", "host.docker.internal")
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path != "/mcp"
        ):
            raise EngineError("GEMINI_ENDPOINT", "Use the local Gemini MCP HTTP endpoint")
        headers = (
            {"Host": f"127.0.0.1:{parsed.port or 8780}"} if parsed.hostname == "host.docker.internal" else {}
        )
        try:
            self.http = await self.stack.enter_async_context(
                httpx2.AsyncClient(headers=headers, trust_env=False, timeout=30)
            )
            health = await self.http.get(self.url.removesuffix("/mcp") + "/health")
            health.raise_for_status()
            self.health = health.json()
            if not self.health.get("ready") or not self.health.get("instance_id"):
                raise EngineError("GEMINI_UNAVAILABLE", "Gemini MCP is not ready")
            transport = streamable_http_client(self.url, http_client=self.http)
            self.session = await self.stack.enter_async_context(Client(transport, read_timeout_seconds=60))
            return self
        except (httpx2.HTTPError, OSError) as exc:
            await self.stack.aclose()
            raise EngineError(
                "GEMINI_UNAVAILABLE", "Local Gemini MCP is unavailable; start its launcher, then resume"
            ) from exc
        except BaseException:
            await self.stack.aclose()
            raise

    async def __aexit__(self, *args):
        await self.stack.aclose()

    async def call(self, name, arguments=None):
        result = await self.session.call_tool(name, arguments or {})
        if result.is_error or not isinstance(result.structured_content, dict):
            raise EngineError("GEMINI_MCP", "Gemini MCP tool failed; inspect its local server log")
        return result.structured_content


async def doctor(settings):
    async with Gemini(settings["url"]) as service:
        voices = await service.call("list_voices")
        keys = await service.call("key_status")
        return {
            "ready": True,
            "version": service.health.get("version"),
            "voices": voices["voices"],
            "documented_prebuilt_voices": sorted(PREBUILT_VOICES),
            "mcp_voice_list_is_partial": not PREBUILT_VOICES.issubset(
                {v["voice"] for v in voices["voices"]}
            ),
            "key_count": keys.get("count", keys.get("keys")),
            "cooling_key_count": len(keys.get("cooling", [])),
            "cache_mounted": Path(settings["cache_root"]).is_dir(),
        }


async def generate_intro(root, overrides=None, *, factory=Gemini):
    root = Path(root)
    settings = settings_for(root, overrides)
    hook, source_sha = hook_for(root)
    text, style = hook["intro_script"], hook["voice_direction"]
    if not isinstance(text, str) or not text.strip() or not isinstance(style, str):
        raise EngineError("INTRO_SCRIPT", "Introduction script and separate voice direction are required")
    identity = digest(
        dumps(
            {
                "source_sha256": source_sha,
                "text": text,
                "style": style,
                "voice": settings["voice"],
                "lang": settings["lang"],
                "models": settings["models"],
                "tempo": 1.0,
                "semitones": 0.0,
                "tail_cut": False,
            }
        )
    )
    ident = "intro_" + identity[:32]
    job_path, wav_path = root / f"audio/gemini/{identity}.json", root / f"audio/gemini/{identity}.wav"
    saved = load_json(job_path) if job_path.exists() else {"identity": identity, "created": utc_now()}
    receipt = saved.get("receipt")
    output = root / "output/intro_gemini.wav"
    exported = root / "output/intro_gemini_receipt.json"
    if not receipt and exported.exists() and output.exists():
        imported = load_json(exported)
        if imported.get("identity") == identity and digest(output.read_bytes()) == imported.get("sha256"):
            receipt = imported
            atomic_write(wav_path, output.read_bytes())
            saved["receipt"] = receipt
            atomic_write(job_path, dumps(saved))
    if receipt and wav_path.exists() and digest(wav_path.read_bytes()) == receipt["sha256"]:
        atomic_write(output, wav_path.read_bytes())
        atomic_write(root / "output/intro_gemini_receipt.json", dumps(receipt))
        return {**receipt, "reused_local_audio": True}
    if not Path(settings["cache_root"]).is_dir():
        raise EngineError(
            "GEMINI_CACHE_MOUNT", "Start Video with Gemini's cache mounted read-only at /gemini-cache"
        )

    def save():
        atomic_write(job_path, dumps(saved))

    request = {
        "run": "storyengine-video-" + identity[:16],
        "batch": False,
        "tail_cut": False,
        "max_chars": settings.get("max_chars"),
        "use_cache": True,
        "speakers": {
            "narrator": {
                "voice": settings["voice"],
                "lang": settings["lang"],
                "semitones": 0.0,
                "tempo": 1.0,
                "method": "asetrate",
                "chain": settings["models"],
                "start_engine": None,
            }
        },
        "lines": [{"id": ident, "who": "narrator", "text": text, "style": style, "fresh": False}],
        "others": [],
    }
    atomic_write(root / "audio/gemini_request.json", dumps(request))
    started = time.monotonic()
    if not saved.get("result"):
        if factory is Gemini and (
            os.name == "nt"
            or not Path("/.dockerenv").exists()
            or os.environ.get("CODEX_HOME") != "/home/node/.codex"
        ):
            raise EngineError(
                "DOCKER_REQUIRED", "Run Gemini intro narration inside the isolated Codex Docker"
            )
        async with factory(settings["url"]) as service:
            voices = await service.call("list_voices")
            advertised = {v["voice"] for v in voices["voices"]}
            if settings["voice"] not in PREBUILT_VOICES | advertised:
                raise EngineError(
                    "GEMINI_VOICE", "Choose a documented Gemini prebuilt voice or a voice advertised by MCP"
                )
            # A lost acknowledgement/job is recovered by a cache-only job: it cannot spend new characters.
            recovery = bool(
                saved.get("dispatched")
                and (not saved.get("job_id") or saved.get("server_instance") != service.health["instance_id"])
            )
            if saved.get("job_id") and not recovery:
                status = await service.call(
                    "job_status", {"job_id": saved["job_id"], "since": saved.get("cursor", 0)}
                )
                recovery = bool((status.get("error") or "").startswith("unknown job "))
            else:
                status = None
            if not saved.get("dispatched") or recovery:
                if recovery:
                    request = {**request, "max_chars": 0}
                    probe_model = saved.get("cache_probe_model", settings["models"][0])
                    request["speakers"]["narrator"]["start_engine"] = probe_model
                    saved["cache_probe_model"] = probe_model
                saved.update(
                    dispatched=True,
                    recovery_cache_only=recovery,
                    server_instance=service.health["instance_id"],
                    cursor=0,
                    job_id=None,
                )
                save()  # Before dispatch; a killed client cannot forget that it may have submitted audio.
                submitted = await service.call("speak", {"request": request})
                if not isinstance(submitted.get("job_id"), str) or not submitted["job_id"]:
                    raise EngineError("GEMINI_JOB", "Gemini did not acknowledge a voicing job")
                saved["job_id"] = submitted["job_id"]
                save()
                status = None
            while True:
                if status is None:
                    status = await service.call(
                        "job_status", {"job_id": saved["job_id"], "since": saved.get("cursor", 0)}
                    )
                saved["cursor"] = status.get("next", 0)
                if status.get("progress"):
                    saved["progress"] = (saved.get("progress", []) + status["progress"])[-150:]
                if status.get("done"):
                    saved.update(result=status.get("result"), error=status.get("error"), completed=utc_now())
                    save()
                    break
                save()
                if time.monotonic() - started >= settings["wait_seconds"]:
                    raise EngineError(
                        "GEMINI_PENDING", "Gemini job is still running; resume to poll the same job"
                    )
                await asyncio.sleep(1)
                status = None
    result = saved.get("result") or {}
    line = result.get("lines", {}).get(ident, {})
    if saved.get("error") or line.get("error") or not line.get("take"):
        # MCP budget errors intentionally stop its fallback chain. Probe a later model's
        # cache explicitly, still with zero budget, instead of missing a cached Lite take.
        if saved.get("recovery_cache_only"):
            probed = list(dict.fromkeys(saved.get("cache_probe_models", []) + [saved["cache_probe_model"]]))
            remaining = [m for m in settings["models"] if m not in probed]
            if remaining:
                saved.setdefault("cache_probe_history", []).append(
                    {
                        "model": saved["cache_probe_model"],
                        "job_id": saved.get("job_id"),
                        "counts": result.get("counts"),
                        "chars": result.get("chars"),
                    }
                )
                saved.update(
                    result=None,
                    error=None,
                    job_id=None,
                    cache_probe_models=probed,
                    cache_probe_model=remaining[0],
                )
                save()
                return await generate_intro(root, overrides, factory=factory)
        save()
        raise EngineError(
            "GEMINI_NO_AUDIO", "Gemini did not finish usable audio; inspect the saved job and MCP log"
        )
    if line.get("engine") not in settings["models"]:
        raise EngineError("GEMINI_MODEL", "Gemini returned an engine outside the requested model chain")
    info = copy_wave(cached_take(line["take"], settings), wav_path, line.get("tail_cut_at"))
    receipt = {
        **info,
        "provider": "gemini_mcp",
        "actual_model": line["engine"],
        "voice": settings["voice"],
        "lang": settings["lang"],
        "model_chain": settings["models"],
        "source_sha256": source_sha,
        "script_sha256": digest(text),
        "voice_direction_sha256": digest(style),
        "identity": identity,
        "cached_by_mcp": bool(line.get("cached")),
        "reused_local_audio": False,
        "mcp_counts": result.get("counts"),
        "mcp_chars": result.get("chars"),
        "wall_seconds_this_resume": round(time.monotonic() - started, 3),
        "recovery_cache_only": saved.get("recovery_cache_only", False),
        "recovery_cache_probe_models": (
            saved.get("cache_probe_models", []) + [saved["cache_probe_model"]]
            if saved.get("recovery_cache_only")
            else []
        ),
        "cache_probe_history": saved.get("cache_probe_history", []),
        "job_id": saved["job_id"],
        "timing_policy": "measured_not_a_gate",
        "target_seconds": settings["target_seconds"],
        "created": utc_now(),
    }
    saved["receipt"] = receipt
    save()
    atomic_write(output, wav_path.read_bytes())
    atomic_write(root / "output/intro_gemini_receipt.json", dumps(receipt))
    return receipt


def import_prepared_audio(root, package_path, package, config, overrides=None):
    path = Path(package_path)
    prepared = path if path.is_dir() else path.parent
    receipt_path, audio_path = (
        prepared / "output/intro_gemini_receipt.json",
        prepared / "output/intro_gemini.wav",
    )
    if not receipt_path.exists():
        return
    receipt = load_json(receipt_path)
    if (
        receipt.get("provider") != "gemini_mcp"
        or receipt.get("actual_model") not in MODELS
        or receipt.get("source_sha256") != config["source_sha256"]
        or receipt.get("script_sha256") != digest(package["hook"]["intro_script"])
        or receipt.get("voice_direction_sha256") != digest(package["hook"]["voice_direction"])
        or not audio_path.is_file()
        or digest(audio_path.read_bytes()) != receipt.get("sha256")
    ):
        raise EngineError(
            "INTRO_AUDIO_HANDOFF", "Prepared Gemini audio differs from its source/script receipt"
        )
    selected = {"voice": receipt["voice"], "lang": receipt["lang"], "models": receipt["model_chain"]}
    if any(k in (overrides or {}) and overrides[k] != v for k, v in selected.items()):
        return  # An explicit new voice/model selection needs its own take; old audio stays preserved.
    config["gemini"].update(selected)
    atomic_write(Path(root) / "output/intro_gemini.wav", audio_path.read_bytes())
    atomic_write(Path(root) / "output/intro_gemini_receipt.json", dumps(receipt))
