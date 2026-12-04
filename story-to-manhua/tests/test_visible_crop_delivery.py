"""Evidence-based regressions: crop/anchor ownership, live delivery and safe prefetch."""

import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from test_coherent_cast import owned_shot, visual
from test_partition_planning import Model, project
from test_pipeline_v3 import run, target
from test_visual_v21 import VisualImages

from story_manhua import anchor_identity, cinematic, visible_scene
from story_manhua.engine import Engine, load, save, source_units
from story_manhua.live_status import POLICY as EXPORT_POLICY
from story_manhua.live_status import counts as live_counts
from story_manhua.live_status import image_errors
from story_manhua.moss_prompt import compile_prompt
from story_manhua.partition_plan import extend as extend_partition
from story_manhua.partition_plan import review_history
from story_manhua.planning_prefetch import POLICY as PREFETCH_POLICY
from story_manhua.planning_prefetch import Planner
from story_manhua.planning_prefetch import folder as prefetch_folder
from story_manhua.response_examples import example
from story_manhua.schemas import request_schema, validate
from story_manhua.util import EngineError, digest, dumps


def anchored_person():
    variants = [{"id": key, "age_identity": key + " male", "appearance_by_crop": {
        "face": key + " face/hair", "bust": key + " face and upper shirt", "full": key + " full outfit"}}
        for key in ("old_70", "child_9", "child_10")]
    return {"id": "hero", "anchor_variant_id": "child_9", "variants": variants}


def test_anchor_order_and_references_do_not_follow_the_first_age_in_array(tmp_path):
    person = anchored_person()
    assert [v["id"] for v in anchor_identity.ordered_variants(person)] == ["child_9", "old_70", "child_10"]
    assert [v["id"] for v in anchor_identity.ordered_variants(person, {("hero", "child_10")})] == ["child_9", "child_10"]
    original = deepcopy(person)
    for v in person["variants"]:
        v.update(age_appearance=v["id"], hair="target hair", costume="target clothes", persistent_visual_markers="")
    person.update(immutable_identity="one male face")
    engine = Engine(target(tmp_path), None, progress=lambda _: None)
    engine.config, engine.source, engine.state = engine.project.read()
    engine.config["canonical_prompt_policy"] = anchor_identity.POLICY
    engine.state["bible"] = {"characters": [person], "art_direction": "Anime"}
    calls = []

    async def capture(key, prompt, references, *args):
        calls.append((key, references))
        return {"id": key}

    engine.asset = capture
    with patch.object(engine, "persist"):
        asyncio.run(engine.characters({("hero", "child_10")}))
    assert calls == [("character_hero_child_9", []),
                     ("character_hero_child_10", [{"id": "character_hero_child_9"}])]
    assert original["variants"][0]["id"] == "old_70"
    with pytest.raises(EngineError, match="owned variant"):
        anchor_identity.check([{**person, "anchor_variant_id": "someone_else"}])


def test_closeup_compiler_uses_only_authored_visible_identity_and_preserves_acting():
    shot = owned_shot()
    shot.update(scene_prompt_policy=visible_scene.POLICY, scene_subject="people_scene", anonymous_visible_count=0)
    packet = visual(shot)
    for person in packet["locked_cast_and_reference_order"]:
        person["framing_part"] = "face_extreme_closeup"
        person["character"]["immutable_identity"] = "HIDDEN_FULL_BODY_POISON"
        person["active_variant"].update(age_identity="an adult", appearance_by_crop={
            "face": "VISIBLE_FACE_GEOMETRY", "bust": "UNUSED_SHIRT", "full": "UNUSED_SHOES"})
    prompt = compile_prompt(shot, {"width": 1536, "height": 864, "scene_prompt_policy": visible_scene.POLICY}, [], packet)
    assert "VISIBLE_FACE_GEOMETRY" in prompt
    assert all(value not in prompt for value in ("HIDDEN_FULL_BODY_POISON", "UNUSED_SHOES", "UNUSED_SHIRT", "@actor("))
    assert "presses a palm onto the silver" in prompt


def test_subject_kind_does_not_infer_empty_scene_from_an_empty_named_cast():
    raw = {"scene_subject": "people_scene", "character_refs": [], "anonymous_visible_count": 5}
    visible_scene.check(raw)
    with pytest.raises(EngineError):
        visible_scene.check({**raw, "scene_subject": "object_insert"})
    visible_scene.check({**raw, "scene_subject": "object_insert", "anonymous_visible_count": 0})
    partial = {"scene_subject": "partial_body_insert", "anonymous_visible_count": 0,
               "character_refs": [{"face_visible_in_shot": False}]}
    visible_scene.check(partial)
    with pytest.raises(EngineError):
        visible_scene.check({**partial, "character_refs": [{"face_visible_in_shot": True}]})


@pytest.mark.parametrize("kind", ["object_insert", "environment_insert"])
def test_unoccupied_insert_never_receives_a_character_beauty_rendering(kind):
    shot = owned_shot()
    shot.update(character_refs=[], scene_subject=kind, anonymous_visible_count=0,
                scene_prompt_policy=visible_scene.POLICY, scene_caption_en="An empty stone doorway, closed wood and afternoon light.")
    result = compile_prompt(shot, {"width": 1536, "height": 864, "scene_prompt_policy": visible_scene.POLICY}, [],
                            {"shot": shot, "locked_cast_and_reference_order": []})
    assert "empty stone doorway" in result
    assert all(token not in result for token in ("facial", "hair", "eyes", "costume", "MOSS Anime Turbo"))


def test_new_schema_example_roundtrips_with_crop_fields_and_legacy_schema_stays_pinned():
    cast_example = example(request_schema(anchor_identity.CAST, {}), {})
    anchor_identity.check(cast_example['characters'])
    data = {"source_units": [{"id": 5, "text": "A door opens."}], "reference_composition_policy": "coherent_cast_caption_v2"}
    for role in (visible_scene.SHOTS, visible_scene.PATCH):
        schema = request_schema(role, data)
        validate(role, example(schema, data), schema=schema)
    old = request_schema(cinematic.SHOTS, data)
    assert "scene_subject" not in old["properties"]["shots"]["items"]["properties"]


def test_many_progress_phases_preserve_receipts_without_rebuilding_the_delivery(tmp_path):
    engine = Engine(target(tmp_path), None, progress=lambda _: None)
    engine.config, engine.source, engine.state = engine.project.read()
    engine.config["export_policy"] = EXPORT_POLICY
    engine._last_export = 100
    with patch("story_manhua.engine.time.monotonic", return_value=101), patch.object(engine, "export") as export:
        for _ in range(80):
            engine.persist("PIPELINING")
            engine.persist("RENDERING_SCENES")
        assert export.call_count == 0
        live = json.loads((engine.project.root / "output/progress.json").read_text("utf-8"))
        assert live["phase"] == "RENDERING_SCENES" and live["shots_planned"] == 0
        engine.persist("COMPLETED_UNREVIEWED")
        assert export.call_count == 1


def test_old_pending_error_is_historical_after_the_same_attempt_has_a_selected_png():
    attempt = {"recovery_error": {"code": "MCP_PENDING"}, "metadata": {"sha256": "original"}}
    state = {"assets": {"shot_00646": {"selected": 0, "approved": None, "attempts": [attempt]}}}
    active, history = image_errors(state)
    assert not active and len(history) == 1 and history[0]["resolved"]
    state["assets"]["shot_00646"]["local_image_missing"] = True
    assert len(image_errors(state)[0]) == 1


def test_live_counts_distinguish_waiting_from_known_missing_without_stale_manifest():
    state = {'boards': {'1': [{'character_refs': []} for _ in range(3)]}, 'assets': {
        'shot_00001': {'selected': 0, 'attempts': [{'metadata': {'sha256': 'complete'}}]},
        'shot_00002': {'attempts': [{'generation_started': True}]}}}
    counts = live_counts(state)
    assert counts['shots_generated'] == 1 and counts['shots_missing'] == 1 and counts['shots_pending'] == 1
    assert counts['shots_remaining'] == 2


def test_all_partition_reviews_keep_scope_instead_of_outro_overwriting_opening(tmp_path):
    p = target(tmp_path)
    for n, kind in ((1, "intro"), (20, "outro")):
        save(p.root / f"scene-plans/part_{n}.json", {
            "status": "reviewed", "identity": {"scope": {"partition_id": f"part_{n}",
                "source_start": n, "source_end": n+2, "kind": kind}},
            "review": {"screen_readback": {"opening_impact": kind}}, "review_call": {"role": cinematic.REVIEW}})
    result = review_history(SimpleNamespace(project=p))
    assert [r["kind"] for r in result] == ["intro", "outro"]
    assert [r["screen_readback"]["opening_impact"] for r in result] == ["intro", "outro"]


def test_prefetch_uses_released_slot_and_receipt_without_mutating_active_plan(tmp_path):
    p = project(tmp_path)
    config, source, state = p.read()
    config["planning_prefetch_policy"] = PREFETCH_POLICY
    save(p.root / "project.json", config)
    state["config_sha256"] = digest(dumps(config))
    save(p.root / "state.json", state)
    images = VisualImages()

    class PrefetchModel(Model):
        def call(self, role, context, attempt=0, images=()):
            if role == cinematic.DIRECTOR and context["source_units"][0]["id"] > 1:
                # Bypass the legacy fixture's demand that the previous GPU must finish.
                from test_semantic_shots import SemanticModel
                self.directed.append(context["source_units"][0]["id"])
                return SemanticModel.call(self, role, context, attempt, images)
            return super().call(role, context, attempt, images)

    model = PrefetchModel(images)
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert model.directed.count(2) == 1
    assert load(p.root / "scene-plans/part_2.json")["status"] == "reviewed"
    assert result["planning_prefetch"]["status"] == "ADOPTED"


def test_prefetch_does_not_start_without_a_free_slot(tmp_path):
    p = target(tmp_path)
    engine = Engine(p, None, progress=lambda _: None)
    engine.config, engine.source, engine.state = p.read()
    engine.config["planning_prefetch_policy"] = PREFETCH_POLICY
    manager = Planner(engine, [])
    manager.consider(SimpleNamespace(failures={}, cursor=4, jobs=[1]*4, active={1:1,2:2,3:3,4:4}, count=4))
    assert manager.task is None


def test_sample_required_variants_follow_explicit_root_without_generating_unused_old_age(tmp_path):
    p = target(tmp_path)
    engine = Engine(p, None, progress=lambda _: None)
    engine.config, engine.source, engine.state = p.read()
    engine.config['canonical_prompt_policy'] = anchor_identity.POLICY
    engine.state['bible'] = {'characters': [anchored_person()]}
    engine.state['boards'] = {'1': [{'character_refs': [{'character_id': 'hero', 'variant_id': 'child_10'}]}]}
    assert engine.required_variants() == {('hero', 'child_9'), ('hero', 'child_10')}


@pytest.mark.parametrize("fail_review", [False, True])
def test_prefetched_receipt_cannot_publish_active_plan_and_failure_preserves_director(tmp_path, fail_review):
    async def scenario():
        p, images = project(tmp_path), VisualImages()

        class PlanningModel(Model):
            def call(self, role, context, attempt=0, images=()):
                if role == cinematic.DIRECTOR:
                    self.directed.append(context['source_units'][0]['id'])
                    from test_semantic_shots import SemanticModel
                    return SemanticModel.call(self, role, context, attempt, images)
                return super().call(role, context, attempt, images)

        model = PlanningModel(images, fail_review=2 if fail_review else None)
        engine = Engine(p, None, client=model, progress=lambda _: None)
        engine.config, engine.source, engine.state = p.read()
        engine.config['planning_prefetch_policy'] = PREFETCH_POLICY
        await engine.bible()
        units = source_units(engine.source)
        await extend_partition(engine, units)
        prefix = deepcopy(engine.state['scene_plan'])
        manager = Planner(engine, units)
        manager.consider(SimpleNamespace(failures={}, cursor=4, jobs=[1]*4, active={}, count=4))
        await manager.finish()
        assert engine.state['scene_plan'] == prefix
        assert not (p.root / 'scene-plans/part_2.json').exists()
        saved = load(prefetch_folder(p.root, prefix) / 'part_2.json')
        assert saved['status'] == ('planned' if fail_review else 'reviewed')
        assert engine.state['planning_prefetch']['status'] == ('FAILED' if fail_review else 'PREPARED')
        model.fail_review = None
        await extend_partition(engine, units)
        assert model.directed.count(2) == 1
        assert engine.state['planning_prefetch']['status'] == 'ADOPTED'
        assert engine.state['scene_plan']['scenes'][:len(prefix['scenes'])] == prefix['scenes']

    asyncio.run(scenario())


def test_stale_optimization_receipt_is_retained_but_not_applied(tmp_path):
    async def scenario():
        p, images = project(tmp_path), VisualImages()
        engine = Engine(p, None, client=Model(images), progress=lambda _: None)
        engine.config, engine.source, engine.state = p.read()
        engine.config['planning_prefetch_policy'] = PREFETCH_POLICY
        await engine.bible()
        units = source_units(engine.source)
        prefix = {'scenes': []}
        candidate = prefetch_folder(p.root, prefix) / 'part_1.json'
        save(candidate, {'identity': {'bible_sha256': 'different-bible'}, 'status': 'planned'})
        original = candidate.read_bytes()
        await extend_partition(engine, units)
        assert candidate.read_bytes() == original
        assert engine.state['scene_plan']['scenes'][0]['source_start'] == 1
        assert engine.state['planning_prefetch']['status'] == 'STALE_NOT_APPLIED'

    asyncio.run(scenario())
