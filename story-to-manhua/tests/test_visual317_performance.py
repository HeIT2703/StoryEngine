import asyncio
from collections import Counter

import pytest
from test_model_routing import settings

from story_manhua.model_routing import TIERED_PROFILE, request_settings
from story_manhua.pipeline import TextWorkers
from story_manhua.request_context import prepare
from story_manhua.source_contracts import order_scene_moments
from story_manhua.util import EngineError


def test_tiered_routes_reserve_stronger_model_for_opening_crowds_and_repair(monkeypatch):
    monkeypatch.delenv("STORYENGINE_ROUTING_FILE", raising=False)
    runtime = {**settings(TIERED_PROFILE), "provider_id": "nttcodex"}
    cases = [
        ("scene_shots_v8", {}, "gpt-6-sol", 1),
        ("scene_shots_v8", {"source_task": {"segment_kind": "intro"}}, "gpt-6.1-sol", 1),
        ("scene_shots_v8", {"bible": {"characters": [{}, {}, {}]}}, "gpt-6.1-sol", 1),
        ("scene_shot_patch_v4", {}, "gpt-6.1-sol", 1),
        ("visual_design_evidence_v1", {"design_role": "visual_cast_design_v2"}, "gpt-6-sol", 1),
        ("visual_cast_design_v2", {}, "gpt-6.1-sol", 1),
        ("scene_director_v6", {}, "gpt-6.1-sol", 0),
        ("scene_plan_review_v2", {}, "gpt-6.1-sol", 0),
    ]
    for role, context, model, reconnect in cases:
        route = request_settings(runtime, role, context)
        assert route["model"] == model and route["effort"] == "medium"
        assert route["provider"]["request_max_retries"] == 2
        assert route["provider"]["stream_max_retries"] == reconnect
        assert route["compact_task_packet"]
    assert request_settings(settings("sol-workers-v1"), "scene_shots_v8")["model"] == "gpt-6.1-sol"
    override = request_settings({**runtime, "network_retry_override": 0}, "scene_shots_v8")
    assert override["model"] == "gpt-6-sol"
    assert override["provider"] == {**runtime["provider"], "request_max_retries": 0, "stream_max_retries": 0}
    assert "network_retry_override" not in override
    with pytest.raises(EngineError, match="requires the configured NTT"):
        request_settings(settings(TIERED_PROFILE), "scene_director_v6")


def test_compact_text_packet_preserves_source_and_guidance():
    units = [{"id": i, "text": f"Lời kể {i}.", "start": i * 10, "end": i * 10 + 8} for i in range(1, 17)]
    guide = [{"source_unit": i, "segment_kind": "chapter", "estimated_seconds": i / 10,
              "rhythm": "steady", "timing_is_estimated": True} for i in range(1, 17)]
    packed, _ = prepare("scene_shots_v8", {"source_units": units, "unit_visual_guidance": guide}, compact_task=True)

    def expand(table):
        return [dict(table.get("shared", {}), **dict(zip(table["fields"], row, strict=True)))
                for row in table["rows"]]

    assert expand(packed["source_units"]) == [{"id": u["id"], "text": u["text"]} for u in units]
    assert expand(packed["unit_visual_guidance"]) == guide
    assert "start" in units[0]


def test_scene_moments_order_preserves_authored_anchors_and_same_anchor_order():
    late = {"moment_id": "late", "source_unit": 272}
    first = {"moment_id": "first", "source_unit": 270}
    same = {"moment_id": "same", "source_unit": 270}
    scene = {"source_start": 260, "source_end": 338, "screen_moments": [late, first, same]}
    order_scene_moments(scene)
    assert scene["screen_moments"] == [first, same, late]
    bad = {"moment_id": "outside", "source_unit": 339}
    scene["screen_moments"] = [bad, first]
    order_scene_moments(scene)
    assert scene["screen_moments"] == [bad, first]


def test_prefetch_slot_released_on_failure_without_stalling_shot_workers():
    async def scenario():
        planner_released = asyncio.Event()
        worker_released = asyncio.Event()
        workers_started = asyncio.Event()
        visits = Counter()

        async def plan():
            await planner_released.wait()
            raise EngineError("UPSTREAM_NETWORK", "stream closed")

        async def prepare(batch):
            visits[batch] += 1
            if sum(visits.values()) == 3:
                workers_started.set()
            await worker_released.wait()
            return batch

        planner = asyncio.create_task(plan())
        workers = TextWorkers([(str(i), i) for i in range(1, 9)], prepare, 4, lambda _: None)
        workers.start(planner_task=planner)
        await asyncio.wait_for(workers_started.wait(), 2)
        assert len(workers.active) == 3 and workers.cursor == 3
        planner_released.set()
        await asyncio.gather(planner, return_exceptions=True)
        worker_released.set()
        await asyncio.wait_for(workers.close(drain=True), 2)
        assert len(visits) == 8 and set(visits.values()) == {1}
        assert workers.peak_active <= 4

    asyncio.run(scenario())
