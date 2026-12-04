"""Source binding, cache recovery and early error visibility without live services."""

import asyncio
import json
import threading
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest
from test_pipeline_v3 import PipelineModel, run, target
from test_visual_v21 import VisualImages
from test_workflow import bible

from story_manhua.engine import Engine, load, save
from story_manhua.pipeline import expand_shots, state_before_shot
from story_manhua.provider import CodexClient
from story_manhua.reporting import reconcile_attempts, usage_report
from story_manhua.request_context import prepare
from story_manhua.source_links import normalize_shots
from story_manhua.util import EngineError, atomic_write, digest, dumps


def fixture():
    units = [{"id": 1, "start": 100, "end": 113, "text": "He lifts one."},
             {"id": 2, "start": 114, "end": 126, "text": "He rests it."}]
    scene = {"scene_id": "kitchen", "timeline_id": "present", "source_start": 1, "source_end": 2,
             "location_id": "kitchen", "cast": [{"character_id": "herbalist", "variant_id": "usual"}],
             "prop_ids": ["bowl"], "entry_state": [], "events": [], "visual_setup": "Timber kitchen."}
    config = {"visual_beat_policy": "visual_beats_v2", "shot_policy": "sentence_idea_v1",
              "narration_rate": 156, "target_seconds_per_shot": 4}
    value, _ = PipelineModel().call("scene_shots_v3", {"source_units": units})
    return units, {"scenes": [scene]}, config, value


def test_exact_offset_recovery_keeps_staging_and_raw_response_immutable():
    units, plan, config, value = fixture()
    raw = deepcopy(value)
    raw["shots"][0]["source_start"], raw["shots"][0]["source_end"] = 100, 113
    raw["shots"][0]["continuity_updates"] = [{"entity_type": "prop", "entity_id": "bowl", "source_unit": 100, "state": "Lifted"}]
    raw["shots"][1]["idea_index"] = 2
    original = deepcopy(raw)
    normalized, changes = normalize_shots(raw, units)
    assert raw == original
    assert normalized["shots"][0]["source_start"] == normalized["shots"][0]["source_end"] == 1
    assert normalized["shots"][0]["continuity_updates"][0]["source_unit"] == 1
    assert normalized["shots"][1]["idea_index"] == 1
    assert len(changes) == 3
    assert all(n["prompt"] == o["prompt"] and n["character_refs"] == o["character_refs"]
               for n, o in zip(normalized["shots"], original["shots"], strict=True))
    assert len(expand_shots(raw, plan, units, config, bible())) == 2


@pytest.mark.parametrize("kind", ["nearby_offset", "other_quote", "ambiguous_span", "valid_id_collision", "cross_sentence"])
def test_source_recovery_never_guesses_ids(kind):
    units, _, _, value = fixture()
    raw = deepcopy(value)
    raw["shots"][0].update(source_start=100, source_end=113)
    if kind == "nearby_offset":
        raw["shots"][0]["source_end"] = 112
    elif kind == "other_quote":
        raw["shots"][0]["idea_source_quote"] = units[1]["text"]
    elif kind == "ambiguous_span":
        units[1].update(start=100, end=113)
    elif kind == "valid_id_collision":
        units[0]["id"], units[1]["id"] = 100, 113
    else:
        raw["shots"][0]["source_end"] = units[1]["end"]
    normalized, changes = normalize_shots(raw, units)
    assert normalized["shots"][0]["source_start"] == 100
    assert not any(c["field"] == "source_start/end" for c in changes)


@pytest.mark.parametrize("field,value", [("scene_id", "another_scene"), ("prop_ids", ["other_prop"]),
                                          ("source_start", 999), ("source_end", 2)])
def test_normalization_preserves_real_scene_errors(field, value):
    units, plan, config, raw = fixture()
    raw["shots"][0][field] = value
    with pytest.raises(EngineError) as caught:
        expand_shots(raw, plan, units, config, bible())
    assert caught.value.code == "MODEL_SCHEMA"
    assert caught.value.details


def test_wrong_quote_cast_and_future_update_remain_rejected():
    units, plan, config, original = fixture()
    for case in ("quote", "cast", "future", "offscene_entity"):
        raw = deepcopy(original)
        if case == "quote":
            raw["shots"][0]["idea_source_quote"] = units[1]["text"]
        elif case == "cast":
            raw["shots"][0]["character_refs"][0]["variant_id"] = "future_adult"
        else:
            raw["shots"][0]["continuity_updates"] = [{"entity_type": "prop", "entity_id": "bowl" if case == "future" else "other_prop",
                                                      "source_unit": 2 if case == "future" else 1, "state": "Changed"}]
        with pytest.raises(EngineError):
            expand_shots(raw, plan, units, config, bible())


def test_current_sentence_does_not_inject_stale_or_future_state():
    _, plan, _, _ = fixture()
    scene = plan["scenes"][0]
    def event(unit, text):
        return {"entity_type": "character", "entity_id": "herbalist", "source_unit": unit, "state": text}
    scene["entry_state"] = [event(1, "Uninjured")]
    scene["events"] = [event(2, "Hand is injured"), event(3, "Hand is bandaged")]
    assert state_before_shot(scene, 1)[0]["state"] == "Uninjured"
    assert state_before_shot(scene, 2) == []
    assert state_before_shot(scene, 3) == []
    assert state_before_shot(scene, 4)[0]["state"] == "Hand is bandaged"


def test_two_scenes_keep_timeline_age_and_state_separate():
    units, plan, config, raw = fixture()
    registry = bible()
    adult = {**registry["characters"][0]["variants"][0], "id": "adult", "age_appearance": "Forty years old"}
    registry["characters"][0]["variants"].append(adult)
    first = plan["scenes"][0]
    first.update(timeline_id="memory", source_end=1)
    first["entry_state"] = [{"entity_type": "prop", "entity_id": "bowl", "source_unit": 1, "state": "Cracked in the old memory"}]
    second = deepcopy(first)
    second.update(scene_id="present_kitchen", timeline_id="present", source_start=2, source_end=2, entry_state=[])
    second["cast"][0]["variant_id"] = "adult"
    plan["scenes"].append(second)
    raw["shots"][1]["scene_id"] = "present_kitchen"
    raw["shots"][1]["character_refs"][0]["variant_id"] = "adult"
    shots = expand_shots(raw, plan, units, config, registry)
    assert shots[0]["timeline_id"] == "memory" and shots[0]["scene_state"]
    assert shots[1]["timeline_id"] == "present" and not shots[1]["scene_state"]
    raw["shots"][1]["character_refs"][0]["variant_id"] = "usual"
    with pytest.raises(EngineError, match="cast"):
        expand_shots(raw, plan, units, config, registry)


def client(root):
    settings = {"provider_id": "fixture", "provider": {"base_url": "http://localhost/v1"},
                "model": "fixture-model", "effort": "medium", "summary": "none"}
    caps = {"binary": "codex", "version": "codex-cli 0.166.0", "disabled_features": []}
    with patch("story_manhua.provider.capabilities", return_value=caps):
        return CodexClient(root, settings)


def chat_engine(root, transport):
    engine = Engine(type("Project", (), {"root": root})(), None, transport)
    engine.config = {}
    return engine


def test_upgraded_contract_reuses_only_an_exact_historical_task(tmp_path):
    units, plan, config, raw = fixture()
    data = {"source_units": units, "scene_contracts": plan["scenes"]}
    transport = client(tmp_path / "calls")
    old = deepcopy(raw)
    old["shots"][0].update(source_start=100, source_end=113)
    request = {"role": "scene_shots_v3", "prompt": "Old prompt\n\nDATA_JSON:\n" + json.dumps(data),
               "settings": transport.settings, "codex": transport.caps["version"], "attached_images": []}
    key = digest(dumps(request))
    directory = transport.root / key
    atomic_write(directory / "request.json", dumps(request))
    atomic_write(directory / "response.json", dumps(old))
    atomic_write(directory / "metadata.json", dumps({"role": "scene_shots_v3", "request_sha256": key,
                 "response_sha256": digest(dumps(old)), "created_at": "2026-11-12T00:00:00+00:00", "usage": {"input_tokens": 10, "output_tokens": 20}}))
    before = (directory / "response.json").read_bytes()
    def check(value):
        return expand_shots(value, plan, units, config, bible())
    with patch("story_manhua.provider.subprocess.Popen", side_effect=AssertionError("No model dispatch allowed")):
        value, meta = asyncio.run(chat_engine(tmp_path, transport).chat("scene_shots_v3", data, checker=check))
    assert value["shots"][0]["source_start"] == 1 and meta["recovery_reuse"]
    assert (directory / "response.json").read_bytes() == before
    changed = deepcopy(data)
    changed["source_units"][0]["text"] = "Different story."
    assert not transport.recovery_candidates("scene_shots_v3", changed)
    altered = deepcopy(data)
    altered["scene_contracts"][0]["visual_setup"] = "A different physical scene"
    assert not transport.recovery_candidates("scene_shots_v3", altered)
    usage = usage_report(tmp_path, {})
    assert usage["cached_response_reuses"] == 1 and usage["normalized_responses_accepted"] == 1


def test_rejected_cached_response_does_not_poison_resume_or_hide_repair_cost(tmp_path):
    units, plan, config, good = fixture()
    bad = deepcopy(good)
    bad["shots"][0]["character_refs"][0]["variant_id"] = "future_adult"
    replies = [bad, bad, bad, good]
    inputs = []

    class Process:
        returncode = 0

        def __init__(self, args, **kwargs):
            self.args = args

        def communicate(self, input=None):
            inputs.append(json.loads(input.split("\n\nDATA_JSON:\n", 1)[1]))
            Path(self.args[self.args.index("--output-last-message") + 1]).write_text(dumps(replies[len(inputs) - 1]), encoding="utf-8")
            return json.dumps({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 20}}), ""

    data = {"source_units": units, "scene_contracts": plan["scenes"]}
    def check(value):
        return expand_shots(value, plan, units, config, bible())
    with patch("story_manhua.provider.subprocess.Popen", Process):
        with pytest.raises(EngineError, match="cast"):
            asyncio.run(chat_engine(tmp_path, client(tmp_path / "calls")).chat("scene_shots_v3", data, checker=check))
        value, meta = asyncio.run(chat_engine(tmp_path, client(tmp_path / "calls")).chat("scene_shots_v3", data, checker=check))
    assert len(inputs) == 4 and value == good and meta["logical_validation"] == "accepted"
    repair = inputs[1]["format_recovery"]
    assert repair["previous_response"] == bad
    assert repair["previous_error"]["details"]["allowed_cast"] == plan["scenes"][0]["cast"]
    usage = usage_report(tmp_path, {})
    assert usage["codex_dispatched_attempts"] == 4
    assert usage["codex_successful_logical_calls"] == 4
    assert usage["format_recovery_dispatches"] == 2
    assert usage["usage"]["total_tokens"] == 120
    assert usage["source_validation_checks_rejected"] >= 3
    assert len(list((tmp_path / "calls/raw_responses").glob("*.json"))) == 4


def test_historical_reuse_keeps_ordered_character_images_and_runtime_bound(tmp_path):
    units, plan, _, raw = fixture()
    data = {"source_units": units, "scene_contracts": plan["scenes"]}
    transport = client(tmp_path / "calls")
    images = [tmp_path / "first.png", tmp_path / "second.png"]
    for i, path in enumerate(images):
        path.write_bytes(f"character-{i}".encode())
    request = {"role": "scene_shots_v3", "prompt": "Old prompt\n\nDATA_JSON:\n" + json.dumps(data),
               "settings": deepcopy(transport.settings), "codex": transport.caps["version"],
               "attached_images": [{"index": n + 1, "sha256": digest(path.read_bytes())} for n, path in enumerate(images)]}
    key = digest(dumps(request))
    atomic_write(transport.root / key / "request.json", dumps(request))
    atomic_write(transport.root / key / "response.json", dumps(raw))
    atomic_write(transport.root / key / "metadata.json", dumps({"request_sha256": key, "response_sha256": digest(dumps(raw))}))
    assert len(transport.recovery_candidates("scene_shots_v3", data, images)) == 1
    assert not transport.recovery_candidates("scene_shots_v3", data, images[::-1])
    transport.settings["model"] = "different-model"
    assert not transport.recovery_candidates("scene_shots_v3", data, images)
    transport.settings["model"] = "fixture-model"
    images[0].write_bytes(b"a different character")
    assert not transport.recovery_candidates("scene_shots_v3", data, images)


def test_committed_frame_cannot_be_silently_relinked_on_resume(tmp_path):
    project, model = target(tmp_path), PipelineModel()
    run(project, model, None, plan_only=True)
    config, _, state = project.read()
    state["boards"]["1"][0]["timeline_id"] = "wrong_timeline"
    save(project.root / "state.json", state)
    count = len(model.calls)
    with pytest.raises(EngineError, match="Committed") as caught:
        run(project, model, None, plan_only=True)
    assert caught.value.code == "CORRUPT" and len(model.calls) == count
    assert project.read()[0] == config


def test_worker_failure_is_persisted_while_gpu_is_still_busy(tmp_path):
    frame = threading.Event()

    class FailedWorker(PipelineModel):
        def call(self, role, context, attempt=0, images=()):
            if role == "scene_shots_v3" and context["source_units"][0]["id"] == 2:
                assert frame.wait(3)
                raise EngineError("FIXTURE_NETWORK", "Worker disconnected")
            return super().call(role, context, attempt, images)

    async def exercise():
        release, drawing = asyncio.Event(), asyncio.Event()

        class BlockedGPU(VisualImages):
            async def generate(self, *args, **kwargs):
                if len(self.calls) == 1:
                    frame.set()
                    drawing.set()
                    await release.wait()
                return await super().generate(*args, **kwargs)

        project = target(tmp_path, workers=2)
        job = asyncio.create_task(Engine(project, BlockedGPU(), FailedWorker(), progress=lambda _: None).run())
        await asyncio.wait_for(drawing.wait(), 3)

        async def published():
            while not load(project.root / "state.json").get("pipeline_error"):
                await asyncio.sleep(0.01)

        try:
            await asyncio.wait_for(published(), 3)
            state = load(project.root / "state.json")
            assert not job.done()
            assert state["pipeline_error"]["batch"] == "2"
            assert state["pipeline_progress"]["failed_text_jobs"]["2"]["code"] == "FIXTURE_NETWORK"
        finally:
            release.set()
        with pytest.raises(EngineError, match="disconnected"):
            await job

    asyncio.run(exercise())


def test_text_packet_keeps_document_offsets_out_of_model_source_ids():
    units, _, _, _ = fixture()
    packet, _ = prepare("scene_shots_v3", {"source_units": units})
    assert packet["source_units"] == [{"id": u["id"], "text": u["text"]} for u in units]
    assert "start" in units[0]  # exact timing/quote offsets remain local


def test_interrupted_fresh_dispatch_does_not_inherit_an_older_cache_bill(tmp_path):
    root = tmp_path / "calls"
    atomic_write(root / "attempts/new.json", dumps({"status": "running", "dispatched": True,
                 "request_sha256": "same_request", "started_at": "2026-11-12T20:00:00+00:00", "usage": None}))
    atomic_write(root / "same_request/response.json", dumps({"old": True}))
    atomic_write(root / "same_request/metadata.json", dumps({"request_sha256": "same_request",
                 "dispatch_attempt_id": "old", "created_at": "2026-11-12T19:59:00+00:00",
                 "response_sha256": digest(dumps({"old": True})), "usage": {"input_tokens": 123}}))
    reconcile_attempts(tmp_path)
    record = json.loads((root / "attempts/new.json").read_text(encoding="utf-8"))
    assert record["status"] == "interrupted" and record["usage"] is None
