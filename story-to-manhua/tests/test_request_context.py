"""Large visual inputs and shared profiles retain per-shot facts before dispatch."""

import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from test_workflow import Model

from story_manhua import anchor_identity, design_context
from story_manhua.engine import Engine, source_units
from story_manhua.provider import CodexClient, classify_failure
from story_manhua.request_context import compact, prepare
from story_manhua.util import EngineError, digest, dumps


def resolve(value, root):
    if isinstance(value, dict) and set(value) == {"$ref"}:
        target = root
        for key in value["$ref"][2:].split("/"):
            key = key.replace("~1", "/").replace("~0", "~")
            target = target[int(key)] if isinstance(target, list) else target[key]
        return resolve(target, root)
    if isinstance(value, dict):
        return {key: resolve(item, root) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve(item, root) for item in value]
    return value


def test_batch_profiles_are_shared_without_borrowing_timeline_pose_or_reference_mapping():
    character = {"id": "hero", "name": "Huyền", "immutable_identity": "Black hair, child face"}
    variant = {"id": "child", "age_appearance": "9 years old", "costume": "blue robe"}
    shots = []
    for index, (pose, reference) in enumerate((("reaches", [1]), ("withdraws", [2]))):
        visual = {"art_direction": "Refined anime", "location": {"id": "shop", "visual_description": "Timber"},
                  "props": [], "locked_cast_and_reference_order": [{"character": deepcopy(character),
                  "active_variant": deepcopy(variant), "pose": pose}],
                  "shot": {"timeline_id": f"time_{index}", "action": pose}, "source_passage": "Văn nguồn chính xác."}
        shots.append({"asset_id": f"frame_{index}", "purpose": "scene", "target_visual": visual,
                      "reference_image_indices": reference, "full_prompt": "DERIVED SCAFFOLD"})
    source = {"shots": shots}
    before = digest(dumps(source))
    packet, receipt = prepare("prompt_compose_visual_batch", source)
    restored = resolve(packet, packet)
    for index, entry in enumerate(restored["shots"]):
        assert entry["target_visual"] == source["shots"][index]["target_visual"]
        assert entry["reference_image_indices"] == source["shots"][index]["reference_image_indices"]
        assert "full_prompt" not in entry
    assert digest(dumps(source)) == before
    assert compact(packet).count("Black hair, child face") == 1
    assert receipt["changes"]


def test_large_unit_guidance_uses_lossless_row_encoding():
    rows = [
        {"source_unit": index, "segment_kind": "chapter", "estimated_seconds": index / 3,
         "target_seconds_per_shot": 5, "timing_is_estimated": True,
         "segment_id": f"chapter_{index // 300 + 1}", "rhythm": "follow_observable_scene_changes"}
        for index in range(1, 3650)
    ]
    original_size = len(compact(rows))
    packet, receipt = prepare("scene_director_v6", {"unit_visual_guidance": rows})
    packed = packet["unit_visual_guidance"]
    assert packed["format"] == "unit_guidance_rows_v1"
    assert packed["fields"] == list(rows[0])
    restored = [dict(zip(packed["fields"], values, strict=True)) for values in packed["rows"]]
    assert restored == rows
    assert len(compact(packed)) < original_size * 0.7
    assert receipt["changes"][-1] == {
        "action": "pack_unit_visual_guidance_rows",
        "path": "#/unit_visual_guidance",
        "format": "unit_guidance_rows_v1",
        "row_count": len(rows),
        "fields": list(rows[0]),
    }


def test_design_source_rows_round_trip_ids_offsets_and_unicode():
    original = source_units("Cô ấy nói: “Đèn tắt rồi!” " * 80)
    packet, receipt = prepare(anchor_identity.CAST, {"source_units": original})
    packed = packet["source_units"]
    assert packed["format"] == "source_unit_rows_v1"
    assert [dict(zip(packed["fields"], row, strict=True)) for row in packed["rows"]] == original
    assert len(compact(packed)) < len(compact(original))
    assert receipt["changes"][0]["row_count"] == len(original)


def test_oversize_visual_design_request_is_recorded_without_dispatch(tmp_path, monkeypatch):
    client = object.__new__(CodexClient)
    client.root = tmp_path
    client.settings = {"model": "gpt-6.1-sol", "effort": "medium",
                       "provider_id": "nttcodex", "provider": {}}
    client.caps = {"version": "0.166.0"}
    monkeypatch.setattr("story_manhua.provider.subprocess.Popen",
                        lambda *args, **kwargs: pytest.fail("Over-budget task reached Codex CLI"))
    units = source_units("Triều Mây không chịu buông giọng người. " * 10_000)
    context = {"source_units": units, "canonical_characters": {}}
    with pytest.raises(EngineError) as failure:
        client._recorded_call(anchor_identity.CAST, context)
    assert failure.value.code == "DESIGN_INPUT_BUDGET"
    assert failure.value.details["conservative_tokens"] > design_context.INPUT_BUDGET
    attempt = json.loads(next((tmp_path / "attempts").glob("*.json")).read_text(encoding="utf-8"))
    assert attempt["dispatched"] is False
    assert attempt["input_budget"]["budget_tokens"] == 200_000


def test_small_or_heterogeneous_unit_guidance_stays_explicit():
    small = [{"source_unit": 1, "segment_kind": "intro"}]
    packet, _ = prepare("scene_director_v6", {"unit_visual_guidance": small})
    assert packet["unit_visual_guidance"] == small

    heterogeneous = [{"source_unit": index, "segment_kind": "chapter"} for index in range(64)]
    heterogeneous[-1]["rhythm"] = "heightened_opening"
    packet, _ = prepare("scene_director_v6", {"unit_visual_guidance": heterogeneous})
    assert packet["unit_visual_guidance"] == heterogeneous


def test_large_chat_input_is_dispatched_without_the_former_140000_character_gate(tmp_path):
    class Capture:
        def call(self, role, context, images=()):
            assert context["story"] == text
            return {"notes": "All source received"}, {"fixture": True}

    text = "Nguồn không bị cắt. " * 20000
    engine = Engine(SimpleNamespace(root=tmp_path), None, client=Capture())
    engine.config = {}
    value, _ = asyncio.run(engine.chat("cast_extract", {"story": text}))
    assert value["notes"] == "All source received"


def test_large_cast_design_receives_full_source_once_without_summary_fallback(tmp_path):
    client = Model()
    engine = Engine(SimpleNamespace(root=tmp_path), None, client=client)
    engine.config = {"language": "vi", "style": "anime-color", "preferences": ""}
    engine.state = {}
    engine.source = "Nguồn văn bản đầy đủ " * 15000 + "."
    engine.persist = lambda *args: None
    asyncio.run(engine.bible())
    assert [role for role, _, _ in client.calls] == ["bible"]
    data = client.calls[0][1]
    assert data["story"] == engine.source
    assert "all_segment_notes" not in data and "story_segment" not in data


def test_provider_context_error_is_not_schema_recovery():
    assert classify_failure("maximum context length exceeded")[0] == "UPSTREAM_CONTEXT"


def test_cloudflare_524_is_not_misclassified_as_auth_from_ray_digits():
    message = "unexpected status 524 <unknown status code>: error code: 524, cf-ray: a5a2bf153f92403c-SIN"
    assert classify_failure(message)[0] == "UPSTREAM_TIMEOUT"
    assert classify_failure("HTTP 401 Unauthorized")[0] == "UPSTREAM_AUTH"
    assert classify_failure("HTTP 403 Forbidden")[0] == "UPSTREAM_AUTH"
    assert classify_failure("stream disconnected: HTTP 401 Unauthorized")[0] == "UPSTREAM_AUTH"
    assert classify_failure("stream disconnected: unexpected status 429")[0] == "RATE_LIMIT"
    assert classify_failure("stream disconnected: HTTP 503")[0] == "UPSTREAM_UNAVAILABLE"
    assert classify_failure("error sending request: connection reset")[0] == "UPSTREAM_NETWORK"
