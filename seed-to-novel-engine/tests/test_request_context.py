"""Request packing preserves facts and old checkpoints without a local input ceiling."""

from copy import deepcopy

from test_v3_10_upgrades import MicroClient, project, run

from novel_engine.config import make_config
from novel_engine.editorial import audit_contexts
from novel_engine.llm_client import classify_failure
from novel_engine.micro_prompts import prompt
from novel_engine.operations import history_snapshot
from novel_engine.request_context import compact, prepare
from novel_engine.util import digest, dumps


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


def packet_source():
    issues = [{"description": "Đường đi của vật chứng phải đúng.", "severity": "major"}]
    world = {"world_rules": ["Actual rule"], "design_findings": issues,
             "seed_promises": [{"id": "home", "promise": "Gia đình"}],
             "seed_anchors": [{"name": "Huyền"}]}
    world["design_review"] = {"issues": deepcopy(issues), "seed_promises": deepcopy(world["seed_promises"]),
                              "seed_anchors": deepcopy(world["seed_anchors"])}
    next_beat = {"beat_text": "Cậu trao lại vật chứng.\r\nMẹ giữ chiếc hộp.", "beat_index": 3}
    return {"shared_prefix": {"static_world": deepcopy(world), "seed": "Giữ nguyên\r\nnguồn"},
            "chapter_prefix": {"world": deepcopy(world), "design_findings": deepcopy(issues),
                               "prior_canon": {"knowledge": {"hero": ["secret"]}}},
            "original_beat": {"beat_text": "Mẹ chưa biết bí mật."},
            "following_beat": deepcopy(next_beat), "following_beats": [next_beat]}


def test_known_duplicates_resolve_to_identical_source_without_mutating_logical_context():
    source = packet_source()
    original_hash = digest(dumps(source))
    packed, receipt = prepare("literary_qa", source)
    restored = resolve(packed, packed)
    restored["following_beat"] = deepcopy(restored["following_beats"][0])
    assert restored == source
    assert digest(dumps(source)) == original_hash
    assert receipt["logical_context_sha256"] == original_hash
    assert compact(packed).count("Đường đi của vật chứng phải đúng.") == 1
    assert "TIER_1_JSON" in prompt("beat_repair", source)

def test_scene_focus_orders_exact_evidence_and_reuses_the_selected_beat():
    beat = {"goal": "A distinctive scene objective"}
    source = {"chapter_prefix": {
        "current_chapter": {"beats": [beat]},
        "prior_canon": {"knowledge": {"hero": ["secret"]}},
        "prior_chapters": [{"chapter": 1, "text": "Complete prior source."}],
        "previous_passage": "Complete prior source.",
    }, "beat_index": 1, "beat_plan": deepcopy(beat), "previous_beats_text": "The current draft."}
    packed, _ = prepare("beat_writer", source)
    assert packed["scene_focus"][:3] == [
        "#/beat_plan", "#/previous_beats_text", "#/chapter_prefix/previous_passage",
    ]
    assert compact(packed).count(beat["goal"]) == 1
    restored = resolve(packed, packed)
    restored.pop("scene_focus")
    assert restored == source


def test_state_extraction_receives_prose_and_canon_without_future_scene_plan_or_craft_guidance():
    source = packet_source()
    source["final_chapter_text"] = "The actual source." * 30000
    source["chapter_prefix"].update(audio_production={"writing": "Craft only"}, reader_quality={},
                                    release_standard={}, current_chapter={"future": "Not an event"}, next_chapters=[])
    packed, _ = prepare("state_extractor", source)
    assert packed["final_chapter_text"] == source["final_chapter_text"]
    assert resolve(packed, packed)["chapter_prefix"]["prior_canon"] == source["chapter_prefix"]["prior_canon"]
    assert not {"audio_production", "reader_quality", "release_standard", "current_chapter", "next_chapters"} & packed["chapter_prefix"].keys()
    assert source["chapter_prefix"]["current_chapter"]["future"] == "Not an event"


def test_existing_tiny_obsolete_caps_cannot_stop_scene_repair_review_or_complete_delivery(tmp_path):
    store = project(tmp_path, context_char_limit=1, editorial_context_char_limit=1)
    client = MicroClient(repair_beat=3)
    status = run(store, client)
    assert status["script_complete"] and status["chapters_committed"] == 2
    assert "beat_repair" in client.calls


def test_large_whole_story_and_input_configuration_remain_complete(tmp_path):
    chapters = [{"chapter": 1, "text": "Đúng nguồn. " * 30000}]
    assert audit_contexts({"seed": "Source"}, chapters)[0]["chapters"] == chapters
    config = make_config(("Seed " * 10000).encode(), "vi", ["Family", "Healing"], "30m", custom="rule " * 10000)
    assert not {"context_char_limit", "editorial_context_char_limit"} & config.keys()
    path = tmp_path / "history.json"
    path.write_text(dumps([{"summary": "History " * 1000}] * 201), encoding="utf-8")
    assert len(history_snapshot(path)) == 201


def test_actual_provider_context_rejection_is_reported_without_becoming_a_format_retry():
    assert classify_failure("context_length_exceeded: maximum context length")[0] == "UPSTREAM_CONTEXT"


def test_cloudflare_524_is_not_misclassified_as_auth_from_ray_digits():
    message = "unexpected status 524 <unknown status code>: error code: 524, cf-ray: a5a2bf153f92403c-SIN"
    assert classify_failure(message)[0] == "UPSTREAM_TIMEOUT"
    assert classify_failure("HTTP 401 Unauthorized")[0] == "UPSTREAM_AUTH"
    assert classify_failure("HTTP 403 Forbidden")[0] == "UPSTREAM_AUTH"
    assert classify_failure("stream disconnected: HTTP 401 Unauthorized")[0] == "UPSTREAM_AUTH"
    assert classify_failure("stream disconnected: unexpected status 429")[0] == "RATE_LIMIT"
    assert classify_failure("stream disconnected: HTTP 503")[0] == "UPSTREAM_UNAVAILABLE"
    assert classify_failure("error sending request: connection reset")[0] == "UPSTREAM_NETWORK"
