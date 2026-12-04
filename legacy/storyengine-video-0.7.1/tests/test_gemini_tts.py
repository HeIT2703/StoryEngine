import asyncio
import io
import sys
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from test_audio_intro import Model
from test_pipeline import fixture

from storyengine_video.cli import automatic_intro
from storyengine_video.engine import Engine
from storyengine_video.gemini_tts import MODELS, Gemini, cached_take, copy_wave, generate_intro
from storyengine_video.intro import prepare
from storyengine_video.source import initialize
from storyengine_video.util import EngineError, atomic_write, digest, dumps


def wav(seconds=2, rate=44100):
    out = io.BytesIO()
    with wave.open(out, "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "PCM"))
        audio.writeframes(b"\0\0" * round(seconds * rate))
    return out.getvalue()


class Service:
    def __init__(self, cache):
        self.cache, self.calls, self.requests = cache, [], {}
        self.health = {"ready": True, "instance_id": "one", "version": "fixture"}
        self.fail_submit = self.fail_poll = False
        self.no_audio = False
        self.only_lite_cached = False
        self.expire_once = False

    def factory(self, url):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def call(self, name, args=None):
        self.calls.append((name, args))
        if name == "list_voices":
            return {"voices": [{"voice": v} for v in ("Charon", "Kore", "Puck", "Fenrir")]}
        if name == "key_status":
            return {"keys": 3, "cooling": []}
        if name == "speak":
            ident = "job" + str(len(self.requests))
            self.requests[ident] = args["request"]
            if self.fail_submit:
                self.fail_submit = False
                raise TimeoutError("Lost acknowledgement")
            return {"job_id": ident}
        if self.fail_poll:
            self.fail_poll = False
            raise ConnectionError("Interrupted polling")
        if self.expire_once:
            self.expire_once = False
            return {"done": True, "error": "unknown job expired", "result": None, "next": 0}
        req = self.requests[args["job_id"]]
        no_audio = self.no_audio or (
            self.only_lite_cached and req["speakers"]["narrator"]["start_engine"] != MODELS[-1]
        )
        filename = "gemini_" + "a" * 20 + ".wav"
        atomic_write(self.cache / filename, wav())
        line = req["lines"][0]
        return {
            "done": True,
            "next": 1,
            "progress": ["done"],
            "error": None,
            "result": {
                "lines": {
                    line["id"]: {
                        "take": None if no_audio else str(Path(r"D:\Develop\MCP\gemini\cache") / filename),
                        "engine": MODELS[-1],
                        "cached": req.get("max_chars") == 0,
                        "tail_cut_at": None,
                        "error": "budget" if no_audio else None,
                    }
                },
                "counts": {"line": 0 if req.get("max_chars") == 0 else 1, "batch": 0, "ear": 0, "batched": 0},
                "chars": 0 if req.get("max_chars") == 0 else len(line["text"]),
                "errors": [],
            },
        }


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "intro"
    atomic_write(
        root / "intro_package.json",
        dumps(
            {
                "source_sha256": "source123",
                "hook": {
                    "intro_script": "Cánh cửa vừa mở. Ai đang đứng bên ngoài?",
                    "voice_direction": "Nhịp tự nhiên, nén căng rồi hạ giọng.",
                },
            }
        ),
    )
    cache = tmp_path / "cache"
    cache.mkdir()
    return root, cache, Service(cache)


def generate(project, **kwargs):
    root, cache, service = project
    return asyncio.run(generate_intro(root, {"cache_root": str(cache)}, factory=service.factory, **kwargs))


def test_one_continuous_take_separates_style_records_actual_fallback_and_reuses_offline(project):
    root, cache, service = project
    receipt = generate(project)
    req = next(args["request"] for name, args in service.calls if name == "speak")
    assert not req["batch"] and not req["tail_cut"] and req["use_cache"]
    assert len(req["lines"]) == 1 and req["lines"][0]["text"].startswith("Cánh cửa")
    assert req["lines"][0]["style"].startswith("Nhịp tự nhiên")
    assert req["speakers"]["narrator"]["tempo"] == 1 and req["speakers"]["narrator"]["semitones"] == 0
    assert receipt["actual_model"] == MODELS[-1]
    assert receipt["duration"] == 2  # Duration is measured, never a 30–60 second rejection gate.
    original_calls = len(service.calls)
    (cache / ("gemini_" + "a" * 20 + ".wav")).unlink()
    again = generate(project)
    assert again["reused_local_audio"] and len(service.calls) == original_calls
    assert digest((root / "output/intro_gemini.wav").read_bytes()) == receipt["sha256"]


def test_resume_polls_acknowledged_job_without_second_speak(project):
    _, _, service = project
    service.fail_poll = True
    with pytest.raises(ConnectionError):
        generate(project)
    result = generate(project)
    assert result["duration"] == 2
    assert sum(name == "speak" for name, _ in service.calls) == 1


@pytest.mark.parametrize("voice", ["Erinome", "Zephyr", "Leda"])
def test_documented_female_voices_work_when_mcp_only_lists_examples(project, voice):
    root, cache, service = project
    receipt = asyncio.run(generate_intro(root, {"cache_root": str(cache), "voice": voice}, factory=service.factory))
    assert receipt["voice"] == voice
    req = next(args["request"] for name, args in service.calls if name == "speak")
    assert req["speakers"]["narrator"]["voice"] == voice
    assert sum(name == "speak" for name, _ in service.calls) == 1


def test_unknown_voice_is_rejected_before_paid_synthesis(project):
    root, cache, service = project
    with pytest.raises(EngineError, match="documented Gemini"):
        asyncio.run(generate_intro(root, {"cache_root": str(cache), "voice": "NotARealVoice"}, factory=service.factory))
    assert not any(name == "speak" for name, _ in service.calls)


def test_doctor_distinguishes_partial_mcp_catalog_from_documented_voices(project, monkeypatch):
    from storyengine_video import gemini_tts

    root, cache, service = project
    monkeypatch.setattr(gemini_tts, "Gemini", service.factory)
    result = asyncio.run(gemini_tts.doctor({"url": "fixture", "cache_root": str(cache)}))
    assert result["mcp_voice_list_is_partial"]
    assert {"Erinome", "Zephyr", "Leda"}.issubset(result["documented_prebuilt_voices"])
    assert result["key_count"] == 3 and not any(name == "speak" for name, _ in service.calls)


def test_new_voice_default_preserves_old_prepared_voice_and_explicit_override(project):
    root, cache, service = project
    first = asyncio.run(
        generate_intro(root, {"cache_root": str(cache), "voice": "Charon"}, factory=service.factory)
    )
    from storyengine_video.gemini_tts import defaults, settings_for

    assert defaults()["voice"] == "Leda"
    assert settings_for(root)["voice"] == "Charon"
    again = generate(project)
    assert again["reused_local_audio"] and again["identity"] == first["identity"]
    assert sum(name == "speak" for name, _ in service.calls) == 1
    assert settings_for(root, {"voice": "Puck"})["voice"] == "Puck"


@pytest.mark.parametrize("restarted", [False, True])
def test_lost_submit_or_server_restart_only_submits_zero_budget_recovery(project, restarted):
    _, _, service = project
    if restarted:
        service.fail_poll = True
        with pytest.raises(ConnectionError):
            generate(project)
        service.health["instance_id"] = "two"
    else:
        service.fail_submit = True
        with pytest.raises(TimeoutError):
            generate(project)
    result = generate(project)
    reqs = [args["request"] for name, args in service.calls if name == "speak"]
    assert len(reqs) == 2 and reqs[-1]["max_chars"] == 0
    assert result["recovery_cache_only"] and result["cached_by_mcp"]
    assert result["mcp_chars"] == 0


def test_missing_take_during_recovery_does_not_start_paid_regeneration(project):
    _, _, service = project
    service.fail_submit = True
    with pytest.raises(TimeoutError):
        generate(project)
    service.no_audio = True
    with pytest.raises(EngineError, match="usable audio"):
        generate(project)
    assert service.calls[-2][1]["request"]["max_chars"] == 0


def test_recovery_probes_lite_cache_after_primary_zero_budget_miss(project):
    _, _, service = project
    service.fail_submit = True
    with pytest.raises(TimeoutError):
        generate(project)
    service.only_lite_cached = True
    receipt = generate(project)
    probes = [args["request"] for name, args in service.calls if name == "speak"][1:]
    assert len(probes) == 2 and all(p["max_chars"] == 0 for p in probes)
    assert [p["speakers"]["narrator"]["start_engine"] for p in probes] == MODELS
    assert receipt["actual_model"] == MODELS[-1] and receipt["mcp_chars"] == 0
    assert receipt["recovery_cache_probe_models"] == MODELS


def test_evicted_job_on_same_server_is_recovered_cache_only(project):
    _, _, service = project
    service.fail_poll = True
    with pytest.raises(ConnectionError):
        generate(project)
    service.expire_once = True
    receipt = generate(project)
    assert receipt["recovery_cache_only"]
    assert next(reversed(service.requests.values()))["max_chars"] == 0


@pytest.mark.parametrize("url", ["http://remote.example/mcp", "http://user:secret@127.0.0.1:8780/mcp"])
def test_adapter_rejects_nonlocal_or_credential_endpoints_before_connecting(url):
    with pytest.raises(EngineError, match="local Gemini"):
        asyncio.run(Gemini(url).__aenter__())


def test_cache_path_escape_and_tail_metadata(tmp_path):
    settings = {"cache_root": str(tmp_path), "windows_cache": r"D:\Develop\MCP\gemini\cache"}
    for bad in [
        r"D:\Develop\MCP\gemini\keys.json",
        r"D:\Develop\MCP\gemini\cache\..\keys.json",
        r"C:\other\gemini_aaaaaaaaaaaaaaaaaaaa.wav",
    ]:
        with pytest.raises(EngineError):
            cached_take(bad, settings)
    path = tmp_path / "gemini_aaaaaaaaaaaaaaaaaaaa.wav"
    atomic_write(path, wav(2))
    info = copy_wave(path, tmp_path / "trimmed.wav", 1.2)
    assert info["samples"] == 52920 and info["duration"] == pytest.approx(1.2)
    with pytest.raises(EngineError):
        copy_wave(path, tmp_path / "invalid.wav", float("nan"))


def test_prepared_gemini_audio_is_imported_with_its_voice_and_reused_without_MCP(tmp_path):
    a, b, _ = fixture(tmp_path)
    intro = tmp_path / "prepared"
    prepare(intro, a, Model())
    cache = tmp_path / "cache"
    cache.mkdir()
    service = Service(cache)
    first = asyncio.run(
        generate_intro(intro, {"cache_root": str(cache), "voice": "Kore"}, factory=service.factory)
    )
    video = tmp_path / "new_video"
    config = initialize(video, a, b, intro_package=intro)
    assert config["gemini"]["voice"] == "Kore"
    Engine(video).plan(technical=True)

    def unavailable(url):
        raise AssertionError("Prepared speech must not submit another MCP job")

    reused = asyncio.run(generate_intro(video, factory=unavailable))
    assert reused["reused_local_audio"] and reused["sha256"] == first["sha256"]


def test_automatic_intro_preserves_main_on_error_and_skips_legacy_or_sample():
    engine = SimpleNamespace(
        config={"intro_provider": "gemini_mcp_v1"},
        state={"main": "kept"},
        narrate_intro=AsyncMock(side_effect=EngineError("GEMINI_PENDING", "waiting")),
        save=Mock(),
    )
    automatic_intro(engine)
    assert engine.state["main"] == "kept" and engine.state["intro_error"]["code"] == "GEMINI_PENDING"
    assert engine.narrate_intro.call_count == 1
    automatic_intro(engine, technical=True)
    automatic_intro(engine, max_chunks=1)
    engine.config["intro_provider"] = "pending_gemini"
    automatic_intro(engine)
    assert engine.narrate_intro.call_count == 1


def test_generated_audio_attaches_with_actual_model_and_clears_pending_error(tmp_path, monkeypatch):
    _, _, root = fixture(tmp_path)
    engine = Engine(root)
    atomic_write(root / "output/intro_gemini.wav", wav())
    receipt = {"provider": "gemini_mcp", "actual_model": MODELS[-1], "duration": 2}
    monkeypatch.setattr("storyengine_video.engine.generate_intro", AsyncMock(return_value=receipt))

    def decode(spec):
        atomic_write(root / spec["target"], wav(rate=48000))
        return {"duration": 2}

    engine.media.call = decode
    engine.state.update(intro_error={"code": "GEMINI_PENDING"}, last_error={"code": "GEMINI_UNAVAILABLE"})
    asyncio.run(engine.narrate_intro())
    assert engine.state["intro"]["provider_verified_by_adapter"]
    assert engine.state["intro"]["generation"]["actual_model"] == MODELS[-1]
    assert "intro_error" not in engine.state and "last_error" not in engine.state
