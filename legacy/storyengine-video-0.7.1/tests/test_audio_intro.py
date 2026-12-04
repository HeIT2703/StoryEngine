import json
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from test_pipeline import fixture

from storyengine_video.engine import Engine
from storyengine_video.intro import (
    attach_visuals,
    check_hook,
    compile_hook,
    load_package,
    prepare,
    source_windows,
    visual_summary,
)
from storyengine_video.source import initialize, read_project
from storyengine_video.timeline import create, export
from storyengine_video.util import EngineError, atomic_write, digest, dumps, load_json


def hook():
    return {
        "intro_script": "Một lá thư chưa mở. Một cơn mưa sắp tới. Cô sẽ chọn điều gì?",
        "voice_direction": "Giọng tự nhiên, nhấn nhẹ lựa chọn; không đọc hướng dẫn này.",
        "hook_focus": "Lựa chọn trước cơn mưa",
        "content_notes": "Fixture, not a literary review",
        "intro_beats": [
            {
                "shot": 0,
                "visual_request_id": "letter",
                "weight": 1,
                "motion": "push_in",
                "effect": "none",
                "sfx": "none",
                "rationale": "Detail",
            }
        ],
        "visual_requests": [
            {
                "id": "letter",
                "source_character_start": 0,
                "source_character_end": 12,
                "visual_brief": "Source-linked detail",
                "framing": "Close-up",
                "purpose": "Hook",
            }
        ],
    }


def raw_hook(chunk):
    value = hook()
    request = value["visual_requests"][0]
    request.pop("source_character_start")
    request.pop("source_character_end")
    request.update(first_chunk=chunk, last_chunk=chunk)
    return value


class Model:
    def __init__(self):
        self.calls = []

    def call(self, role, context, attempt):
        self.calls.append((role, deepcopy(context)))
        return raw_hook(context["source_read"]["chunks"][0]["id"]), {"fixture": True}


def test_prepare_before_images_reads_source_once_and_resumes_without_call(tmp_path):
    a, _, _ = fixture(tmp_path)
    model, output = Model(), tmp_path / "intro"
    source_before = (a / "full_novel_audio.txt").read_bytes()
    package = prepare(output, a, model)
    assert package["source_scope"] == "complete"
    assert model.calls[0][0] == "video_hook_chunked"
    read_chunks = model.calls[0][1]["source_read"]["chunks"]
    assert "".join(c["text"] for c in read_chunks).strip() == source_before.decode().strip()
    assert package["hook"]["visual_requests"][0]["source_character_end"] == read_chunks[0]["end"]
    assert package["source_request_map"]["letter"]["first_chunk"] == read_chunks[0]["id"]
    assert not package["audio_generated"] and not package["images_generated"]
    assert load_json(output / "output/intro_visual_requests.json")["source_sha256"] == digest(source_before)
    assert prepare(output, a, model) == package
    assert len(model.calls) == 1
    assert (a / "full_novel_audio.txt").read_bytes() == source_before
    with pytest.raises(EngineError):
        load_package(output, "wrong-source", 60)


def test_hook_checks_only_refs_ranges_and_declares_excerpt_scope():
    check_hook(hook(), 100)
    broken = hook()
    broken["intro_beats"][0]["visual_request_id"] = "missing"
    with pytest.raises(EngineError):
        check_hook(broken, 100)
    with pytest.raises(EngineError):
        check_hook(hook(), 100, windows=[{"start": 50, "end": 99}])
    source = "x" * 200
    windows = source_windows(source, [{"start": 0, "end": 100}, {"start": 100, "end": 200}], budget=40)
    assert windows["scope"] == "chapter_opening_excerpts_only"
    assert sum(len(w["text"]) for w in windows["windows"]) <= 40
    assert windows["windows"][1]["start"] == 100


def test_listener_revision_pins_feedback_and_rejected_parent_without_overwriting(tmp_path):
    a, _, _ = fixture(tmp_path)
    original, revised = tmp_path / "original", tmp_path / "revised"
    old = prepare(original, a, Model())
    original_bytes = (original / "intro_package.json").read_bytes()
    model = Model()
    feedback = "The intro is hard to follow and the voice is not engaging."
    new = prepare(
        revised, a, model, feedback=feedback, previous_intro=original, source_chunk_limit=1, visual_budget=12
    )
    context = model.calls[0][1]
    assert context["listener_feedback"] == feedback
    assert context["previous_intro"]["intro_script"] == old["hook"]["intro_script"]
    assert context["source_read"]["scope"] == "opening_excerpt"
    assert len(context["source_read"]["chunks"]) == 1
    assert context["visual_budget"] == 12
    assert new["listener_feedback_sha256"] == digest(feedback)
    assert new["intro_editorial_policy"] == "directed_hook_v2"
    assert (original / "intro_package.json").read_bytes() == original_bytes
    assert (
        prepare(
            revised,
            a,
            model,
            feedback=feedback,
            previous_intro=original,
            source_chunk_limit=1,
            visual_budget=12,
        )
        == new
    )
    assert len(model.calls) == 1
    with pytest.raises(EngineError, match="new intro folder"):
        prepare(revised, a, model, feedback="New feedback")


def test_intro_profile_pins_energy_target_and_voice_without_length_gate(tmp_path):
    a, _, _ = fixture(tmp_path)
    urgent = prepare(tmp_path / "urgent", a, Model())
    assert urgent["intro_profile"] == "epic_urgent_v1"
    assert urgent["target_seconds_estimate"] == [30, 45]
    assert urgent["narration_profile"]["voice"] == "Leda"
    # The tiny fixture still exports; targets are agent guidance, not story-length gates.
    gentle = prepare(tmp_path / "gentle", a, Model(), intro_profile="intimate_story_v1")
    assert gentle["target_seconds_estimate"] == [30, 60]
    assert gentle["narration_profile"]["voice"] == "Leda"
    from storyengine_video.gemini_tts import settings_for

    assert settings_for(tmp_path / "gentle")["voice"] == "Leda"
    config = initialize(tmp_path / "gentle_video", a, tmp_path / "visual", intro_package=tmp_path / "gentle")
    assert config["gemini"]["voice"] == "Leda" and config["gemini"]["target_seconds"] == [30, 60]
    with pytest.raises(EngineError, match="new intro folder"):
        prepare(tmp_path / "gentle", a, Model(), intro_profile="epic_urgent_v1")


def test_director_selects_ids_code_maps_exact_unicode_offsets_and_rejects_unknown_ids():
    chunks = [{"id": "one", "start": 19, "end": 74}, {"id": "two", "start": 81, "end": 144}]
    value = raw_hook("two")
    compiled, refs = compile_hook(value, chunks, 200)
    request = compiled["visual_requests"][0]
    assert (request["source_character_start"], request["source_character_end"]) == (81, 144)
    assert refs["letter"] == {"first_chunk": "two", "last_chunk": "two"}
    assert "source_character_start" not in value["visual_requests"][0]
    with pytest.raises(EngineError):
        compile_hook(raw_hook("imaginary"), chunks, 200)
    value["visual_requests"][0]["last_chunk"] = "one"
    with pytest.raises(EngineError):
        compile_hook(value, chunks, 200)


def test_external_scene_pause_keeps_spoken_chunks_and_source_hash(tmp_path):
    _, _, root = fixture(tmp_path)
    engine = Engine(root)
    plan = engine.plan(technical=True)
    snapshot = deepcopy(engine.inputs["chunks"])
    for c in snapshot:
        engine.state["narration"][c["id"]] = {"samples": 48000, "wav": "fixture.wav"}
    original = create(engine.inputs, engine.state, plan, engine.config)
    plan["chapters"][0]["pause_cues"] = [{"chunk": snapshot[0]["id"], "pause_after": 1.35, "reason": "time"}]
    changed = create(engine.inputs, engine.state, plan, engine.config)
    assert engine.inputs["chunks"] == snapshot
    assert changed["chunks"][0]["gap"] == 1.35
    assert changed["duration"] - original["duration"] == pytest.approx(1.35 - snapshot[0]["pause_after"])
    assert [c["text"] for c in changed["chunks"]] == [c["text"] for c in snapshot]
    export(root, changed)
    pause_map = load_json(root / "output/narration_pause_map.json")
    assert pause_map["source_sha256"] == engine.config["source_sha256"]
    assert pause_map["chunks"][0]["reason"] == "time"


def test_prepared_hook_is_pinned_imports_B_assets_and_counts_unique_pngs(tmp_path):
    a, b, _ = fixture(tmp_path)
    intro = tmp_path / "intro"
    package = prepare(intro, a, Model())
    root = tmp_path / "new_video"
    initialize(root, a, b, intro_package=intro)
    engine = Engine(root)
    plan = engine.plan(technical=True)
    assert plan["hook"] == package["hook"]
    status = visual_summary(root, plan["hook"], engine.inputs["frames"], engine.config["source_sha256"])
    assert status["missing_request_ids"] == ["letter"]
    board = load_json(b / "output/video_manifest.json")
    board["frames"][0]["directing_request_ids"] = ["letter"]
    atomic_write(b / "output/video_manifest.json", dumps(board))
    attached = attach_visuals(root, b, engine.config["source_sha256"], plan["hook"])
    assert attached["missing"] == []
    repeated = deepcopy(plan["hook"])
    repeated["intro_beats"] *= 12
    status = visual_summary(root, repeated, engine.inputs["frames"], engine.config["source_sha256"])
    assert status["beats"] == 12 and status["unique_pngs"] == 1
    atomic_write(root / "intro_package.json", json.dumps({"tampered": True}))
    with pytest.raises(EngineError):
        read_project(root)


def test_missing_intro_art_delivers_main_and_never_claims_final(tmp_path):
    a, b, _ = fixture(tmp_path)
    intro = tmp_path / "intro"
    prepare(intro, a, Model())
    root = tmp_path / "new_video"
    initialize(root, a, b, intro_package=intro)
    engine = Engine(root)
    engine.plan(technical=True)
    engine.state["intro"] = {"path": "audio/intro.wav", "duration": 45}
    engine.assemble = Mock(return_value={"clips": [], "complete_story": True, "visual_coverage_warnings": []})
    engine.media.call = Mock(return_value={})
    engine.finish_intro = Mock()
    engine.report = Mock()
    engine.render()
    assert engine.state["status"] == "MAIN_READY_AWAITING_INTRO_VISUALS"
    engine.finish_intro.assert_not_called()
    assert engine.report.call_args.args[1] == "output/main.mp4"


def test_new_direction_uses_same_chapter_call_for_pauses_and_keeps_legacy_roles(tmp_path):
    _, _, root = fixture(tmp_path)

    class Directions:
        def __init__(self, legacy=False):
            self.calls = []
            self.legacy = legacy

        def call(self, role, context, attempt):
            self.calls.append(role)
            if role.startswith("video_chapter"):
                chunks = context["chunks"]
                value = {
                    "chapter": 1,
                    "music_blocks": [
                        {
                            "first_chunk": chunks[0]["id"],
                            "last_chunk": chunks[-1]["id"],
                            "mood": "warm",
                            "music_db": -30,
                        }
                    ],
                    "visual_cues": [],
                    "sound_cues": [],
                    "editorial_notes": "Fixture",
                }
                if role.endswith("_v2"):
                    value["pause_cues"] = [{"chunk": chunks[0]["id"], "pause_after": 1.25, "reason": "scene"}]
                return value, {}
            value = hook() if self.legacy else raw_hook(context["source_read"]["chunks"][0]["id"])
            if self.legacy:
                value.pop("visual_requests")
                value["intro_beats"][0].pop("visual_request_id")
                value["intro_beats"][0]["shot"] = 1
            return value, {}

    model = Directions()
    plan = Engine(root, model=model).plan()
    assert model.calls == ["video_chapter_v2", "video_hook_chunked"]
    assert plan["chapters"][0]["pause_cues"][0]["pause_after"] == 1.25
    legacy = tmp_path / "old"
    initialize(legacy, tmp_path / "novel", tmp_path / "visual")
    config = load_json(legacy / "config.json")
    config.pop("directing_policy")
    atomic_write(legacy / "config.json", dumps(config))
    old = Directions(legacy=True)
    Engine(legacy, model=old).plan()
    assert old.calls == ["video_chapter", "video_hook"]
