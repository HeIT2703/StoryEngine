"""Source meaning challenges, exact metadata and immutable partial repairs."""

import asyncio
from copy import deepcopy

import pytest
from test_pipeline_v3 import run
from test_semantic_shots import SemanticModel, config, plan, project, row
from test_visual_v21 import VisualImages
from test_workflow import bible

from story_manhua.engine import Engine, save, source_units
from story_manhua.moss_prompt import POLICY as MOSS_POLICY
from story_manhua.pipeline import check_plan
from story_manhua.schemas import validate
from story_manhua.source_contracts import (
    PATCH,
    POLICY,
    REVIEW,
    SHOTS,
    apply_resolution,
    compile_plan,
    compile_shots,
)
from story_manhua.util import EngineError, digest, dumps


def scene_plan(units):
    result = plan(units)
    result["scenes"][0].update(referenced_entities=[], boundary_evidence="A continuous present scene",
                               opening_cuts=[], emotional_direction="Concern", visual_focus_strategy="Read the reaction")
    return result


def shot(first=1, last=1):
    result = row(first, last)
    for field in ("scene_id", "idea_source_quote", "idea_index"):
        result.pop(field)
    result.update(prompt_format="caption", layout_items=[], opening_cut_ids=[], conditioning_focus=[])
    return result


def settings():
    return {**config(), "width": 1536, "height": 864, "drawing_prompt_policy": MOSS_POLICY,
            "scene_contract_policy": POLICY}


def source_project(tmp_path, **overrides):
    p = project(tmp_path)
    c, _, state = p.read()
    c.update(settings(), **overrides)
    save(p.root / "project.json", c)
    state["config_sha256"] = digest(dumps(c))
    save(p.root / "state.json", state)
    return p


def test_quotes_indices_and_hidden_face_flags_are_derived_without_changing_source():
    units = source_units('“Vào ăn cơm.” “Vào ăn cơm.”')
    raw = shot(1, 1)
    raw["character_refs"][0].update(framing_part="hands_only", face_visible_in_shot=True)
    result = compile_shots({"shots": [raw, deepcopy(raw), shot(2, 2)], "plan_challenges": []},
                           scene_plan(units), units, settings(), bible())
    assert [s["idea_index"] for s in result] == [1, 2, 1]
    assert result[0]["idea_source_quote"] == units[0]["text"]
    assert result[0]["idea_char_start"] == 0
    assert not result[0]["character_refs"][0]["face_visible_in_shot"]
    assert raw["character_refs"][0]["face_visible_in_shot"]  # raw evidence remains unchanged
    validate(SHOTS, {"shots": [raw], "plan_challenges": []})


def test_plan_state_requires_an_explicit_visible_or_offscreen_relationship():
    units = source_units("He lifts the bowl.")
    value = scene_plan(units)
    event = {"entity_type": "prop", "entity_id": "bowl", "source_unit": 1, "state": "The bowl opens."}
    value["scenes"][0]["events"] = [event]
    with pytest.raises(EngineError, match="relationship"):
        check_plan(value, units, bible())
    value["scenes"][0]["prop_ids"] = ["bowl"]
    check_plan(value, units, bible())
    value["scenes"][0]["prop_ids"] = []
    value["scenes"][0]["referenced_entities"] = [{"entity_type": "prop", "entity_id": "bowl",
                                                "source_unit": 1, "reason": "The narrator mentions it offscreen"}]
    check_plan(value, units, bible())
    assert value["scenes"][0]["prop_ids"] == []  # referencing is not physical presence


def test_agent_state_times_are_partitioned_without_moving_later_events_to_entry():
    scene = scene_plan(source_units("He waits. He falls. He rises."))["scenes"][0]
    scene["source_start"] = 2
    scene.pop("entry_state")
    scene.pop("events")
    scene["state_updates"] = [
        {"entity_type": "character", "entity_id": "herbalist", "source_unit": 1, "state": "Standing"},
        {"entity_type": "character", "entity_id": "herbalist", "source_unit": 3, "state": "Rising after the fall"},
        {"entity_type": "character", "entity_id": "herbalist", "source_unit": 3, "state": "Hands tremble"}]
    compiled = compile_plan({"scenes": [scene]})["scenes"][0]
    assert compiled["entry_state"][0]["state"] == "Standing"
    assert compiled["events"][0]["source_unit"] == 3
    assert compiled["events"][0]["state"] == "Rising after the fall\nHands tremble"
    assert scene["state_updates"][1]["source_unit"] == 3


def test_review_can_split_a_return_from_memory_without_rewriting_committed_prefix():
    units = source_units("He died aged seventy. Now his mother speaks outside.")
    original = scene_plan(units)
    original["scenes"][0]["timeline_id"] = "death_memory"
    retained, returned = deepcopy(original["scenes"][0]), deepcopy(original["scenes"][0])
    retained["source_end"] = 1
    returned.update(scene_id="return_to_child", source_start=2, timeline_id="present_child",
                    boundary_evidence="Now his mother speaks outside returns to the child")
    fix = {"decision": "REVISE", "reason": "A return to the present", "evidence_source_units": [2],
           "replacements": [{"source_start": 1, "source_end": 2, "scenes": [retained, returned]}]}
    result = apply_resolution(original, fix, units, bible(), protected_end=1)
    assert result["scenes"][1]["timeline_id"] == "present_child"
    assert original["scenes"][0]["source_end"] == 2
    fix["replacements"][0]["scenes"][0]["timeline_id"] = "changed_history"
    with pytest.raises(EngineError, match="committed"):
        apply_resolution(original, fix, units, bible(), protected_end=1)


def test_source_challenge_is_not_rewritten_as_a_schema_repair():
    units = source_units("Now his mother speaks outside.")
    challenge = {"source_start": 1, "source_end": 1, "evidence_source_units": [1],
                 "reason": "This is present tense, not the prior death memory", "requested_change": "Return to the child"}
    with pytest.raises(EngineError) as raised:
        compile_shots({"shots": [], "plan_challenges": [challenge]}, scene_plan(units), units, settings(), bible())
    assert raised.value.code == "PLAN_CHALLENGE"


@pytest.mark.parametrize("legacy_failed", [False, True])
def test_provider_interruptions_preserve_one_plan_repair_round(tmp_path, legacy_failed):
    from types import SimpleNamespace

    from story_manhua.source_contracts import resolve

    units = source_units("He lifts the bowl. He looks down.")
    frozen = scene_plan(units)

    class Waiting:
        project = SimpleNamespace(root=tmp_path)
        state = {"scene_plan": deepcopy(frozen), "bible": bible()}
        config = settings()
        failure = "UPSTREAM_TIMEOUT"

        def shots(self):
            return []

        def persist(self, *args):
            pass

        async def chat(self, role, packet, checker):
            if self.failure:
                raise EngineError(self.failure, "Simulated provider failure")
            value = {"decision": "KEEP", "reason": "Source matches", "evidence_source_units": [1], "replacements": []}
            checker(value)
            return value, {"role": role}

    engine = Waiting()
    challenge = {"batch_id": "1", "challenges": [{"source_start": 1, "source_end": 2}]}
    if legacy_failed:
        engine.state["plan_resolutions"] = [{"batch_id": "1", "round": 1, "status": "failed",
            "input_plan_sha256": digest(dumps(frozen)), "challenge": deepcopy(challenge), "protected_end": 0,
            "error": {"code": "UPSTREAM_TIMEOUT", "message": "Prior version marked this failed"}}]
    for code in ("UPSTREAM_TIMEOUT", "UPSTREAM_NETWORK", "UPSTREAM_UNAVAILABLE", "RATE_LIMIT"):
        engine.failure = code
        with pytest.raises(EngineError):
            asyncio.run(resolve(engine, units, challenge))
        rows = engine.state["plan_resolutions"]
        assert len(rows) == 1 and rows[0]["round"] == 1 and rows[0]["status"] == "running"
        assert engine.state["scene_plan"] == frozen
    engine.failure = None
    asyncio.run(resolve(engine, units, challenge))
    assert len(rows) == 1 and rows[0]["status"] == "completed"
    assert len(rows[0]["provider_interruptions"]) == 4


def test_each_planned_opening_view_needs_its_own_source_frame():
    units = source_units("He lifts the bowl.")
    value = scene_plan(units)
    value["scenes"][0]["opening_cuts"] = [{"cut_id": "face", "source_unit": 1, "camera": "close",
                                          "emotional_focus": "fear", "purpose": "The human stake"}]
    with pytest.raises(EngineError, match="opening cut"):
        compile_shots({"shots": [shot()], "plan_challenges": []}, value, units, settings(), bible())
    raw = shot()
    raw["opening_cut_ids"] = ["face"]
    result = compile_shots({"shots": [raw], "plan_challenges": []}, value, units, settings(), bible())
    assert result[0]["opening_cut_ids"] == ["face"]


def test_preflight_finishes_before_portraits_and_generated_images_are_reused(tmp_path):
    p, images = source_project(tmp_path), VisualImages()

    class Observed(SemanticModel):
        def call(self, role, context, attempt=0, images=()):
            if role == REVIEW:
                assert not image_service.calls
            return super().call(role, context, attempt, images)

    image_service = images
    model = Observed()
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert result["scene_plan_review"]["plan_sha256"] == digest(dumps(result["scene_plan"]))
    original = len(model.calls), len(images.calls), deepcopy(p.read()[2]["assets"])
    run(p, model, images)
    assert original == (len(model.calls), len(images.calls), p.read()[2]["assets"])


def test_worker_challenge_is_resolved_by_owner_without_an_external_resume(tmp_path):
    p, images = source_project(tmp_path, pipeline_workers=1), VisualImages()

    class ChallengesOnce(SemanticModel):
        challenged = False

        def call(self, role, context, attempt=0, images=()):
            if role == SHOTS and context["source_units"][0]["id"] == 3 and not self.challenged:
                self.challenged = True
                self.calls.append((role, deepcopy(context), list(images)))
                return {"shots": [], "plan_challenges": [{"source_start": 3, "source_end": 4,
                        "evidence_source_units": [3], "reason": "Return to current scene",
                        "requested_change": "Split the uncommitted suffix"}]}, {"role": role}
            if role == REVIEW and context["mode"] == "resolve_worker_challenge":
                self.calls.append((role, deepcopy(context), list(images)))
                old = context["scene_plan"]["scenes"][0]
                new = deepcopy(old)
                new.update(scene_id="new_present", source_start=3, timeline_id="returned_present")
                return {"decision": "REVISE", "reason": "Agent resolves source meaning", "evidence_source_units": [3],
                        "replacements": [{"source_start": 1, "source_end": 4,
                                          "scenes": [*context["protected_prefix"], new]}]}, {"role": role}
            return super().call(role, context, attempt, images)

    model = ChallengesOnce()
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert result["boards"]["2"][0]["timeline_id"] == "returned_present"
    assert len(images.calls) == 3  # one portrait and two scene assets, never another generation
    assert len(result["plan_resolutions"]) == 2
    assert result["plan_resolutions"][-1]["protected_end"] == 2
    assert "pipeline_error" not in result
    before = len(model.calls), len(images.calls)
    run(p, model, images)
    assert before == (len(model.calls), len(images.calls))


def chat_fixture(tmp_path, model):
    p = source_project(tmp_path)
    engine = Engine(p, None, model, progress=lambda _: None)
    engine.config, engine.source, engine.state = p.read()
    units = source_units("He lifts the bowl. He looks down.")
    contract = scene_plan(units)
    data = {"source_units": units, "scene_contracts": contract["scenes"], "batch_id": "1", "plan_sha256": digest(dumps(contract))}
    return engine, data, lambda value: compile_shots(value, contract, units, engine.config, bible())


def test_row_repair_preserves_every_valid_prompt_and_reuses_the_merged_result(tmp_path):
    good, broken = shot(1, 1), shot(2, 2)
    good["prompt"] = "KEEP_THIS_EXACT_PROMPT " + good["prompt"]
    broken["prop_ids"] = ["unregistered"]

    class RowModel:
        calls = []

        def call(self, role, context, images=()):
            self.calls.append((role, deepcopy(context)))
            if role == SHOTS:
                return {"shots": [good, broken], "plan_challenges": []}, {"role": role}
            assert role == PATCH and context["shot_indices"] == [1]
            assert "shots" not in context and len(context["invalid_rows"]) == 1
            return {"replacements": [{"shot_index": 1, "shots": [shot(2, 2)]}], "plan_challenges": []}, {"role": role}

    model = RowModel()
    engine, data, check = chat_fixture(tmp_path, model)
    value, meta = asyncio.run(engine.chat(SHOTS, data, checker=check))
    assert value["shots"][0] == good
    assert value["shots"][1]["prop_ids"] == []
    assert len(meta["row_repairs"]) == 1
    count = len(model.calls)
    again, _ = asyncio.run(engine.chat(SHOTS, data, checker=check))
    assert again == value and len(model.calls) == count


def test_two_bad_row_repairs_are_durable_and_cannot_be_reset_by_resume(tmp_path):
    class Broken:
        calls = 0

        def call(self, role, context, images=()):
            self.calls += 1
            bad = shot(2, 2)
            bad["prop_ids"] = ["unregistered"]
            return ({"shots": [shot(), bad], "plan_challenges": []} if role == SHOTS else
                    {"replacements": [{"shot_index": 1, "shots": [bad]}], "plan_challenges": []}), {}

    model = Broken()
    engine, data, check = chat_fixture(tmp_path, model)
    for attempt in range(2):
        if attempt:
            engine.state["text_network_retry_override"] = 5
        with pytest.raises(EngineError):
            asyncio.run(engine.chat(SHOTS, data, checker=check))
    assert model.calls == 3


def test_invalid_transport_json_gets_the_same_two_repair_opportunities(tmp_path):
    class BadFirst:
        calls = 0

        def call(self, role, context, images=()):
            self.calls += 1
            if self.calls == 1:
                raise EngineError("MODEL_OUTPUT", "Malformed JSON")
            assert context["format_recovery"]["previous_error"]["code"] == "MODEL_OUTPUT"
            return {"shots": [shot(1, 2)], "plan_challenges": []}, {}

    model = BadFirst()
    engine, data, check = chat_fixture(tmp_path, model)
    value, _ = asyncio.run(engine.chat(SHOTS, data, checker=check))
    assert len(value["shots"]) == 1 and model.calls == 2


def test_generator_focus_keeps_every_visible_actor_but_does_not_send_the_cast_grid():
    from story_manhua.conditioning import generator_references

    people = [{"reference_number": i + 1, "character": {"id": name}} for i, name in enumerate(("child", "mother", "father", "guard"))]
    references = [{"path": name + ".png"} for name in ("child", "mother", "father", "guard")]
    visual = {"locked_cast_and_reference_order": people, "shot": {"conditioning_focus": ["child", "mother"]}}
    selected, target = generator_references(references, visual)
    assert [r["path"] for r in selected] == ["child.png", "mother.png"]
    assert len(target["locked_cast_and_reference_order"]) == 4
    assert [p["reference_number"] for p in target["locked_cast_and_reference_order"]] == [1, 2, None, None]
    assert target["reference_selection"]["text_only_character_ids"] == ["father", "guard"]
    assert people[-1]["reference_number"] == 4
