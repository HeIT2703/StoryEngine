"""Regressions for the impossible schema and stopped 2026-11-15 production run."""

import asyncio
import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from jsonschema import Draft202012Validator
from test_cinematic_coverage import config, frame
from test_coherent_cast import owned_shot, visual
from test_source_contracts import scene_plan, settings
from test_workflow import bible

from story_manhua import cinematic, scene_tasks, source_contracts
from story_manhua.engine import Engine, save, source_units
from story_manhua.image_reuse import find, signature
from story_manhua.model_routing import role_settings
from story_manhua.moss_prompt import compile_prompt
from story_manhua.response_contract import MARKER, render
from story_manhua.response_examples import example
from story_manhua.schemas import SCHEMAS, request_schema
from story_manhua.util import EngineError, digest


@pytest.mark.parametrize("role", ["scene_director_v6", "scene_plan_review_v2"])
def test_registry_schema_has_independent_person_variant_and_scene_fields(role):
    registry = bible()
    person = registry["characters"][0]
    assert person["id"] != person["variants"][0]["id"]
    before = deepcopy(SCHEMAS[role])
    schema = request_schema(role, {"bible": registry})
    props = schema["properties"]
    scene = props["scenes"]["items"] if role == "scene_director_v6" else props["replacements"]["items"]["properties"]["scenes"]["items"]
    fields = scene["properties"]
    actor = fields["cast"]["items"]["properties"]
    assert set(actor["character_id"]["enum"]) == {p["id"] for p in registry["characters"]}
    assert set(actor["variant_id"]["enum"]) == {v["id"] for p in registry["characters"] for v in p["variants"]}
    assert "enum" not in fields["scene_id"] and "enum" not in fields["timeline_id"]
    assert set(fields["location_id"]["enum"]) == {p["id"] for p in registry["locations"]}
    assert SCHEMAS[role] == before
    actor["variant_id"]["enum"].append("one_variant_only")
    assert "one_variant_only" not in actor["character_id"]["enum"]


def test_row_patch_schema_binds_the_original_task_registry():
    registry = bible()
    schema = request_schema(cinematic.PATCH, {"original_task": {"bible": registry}})
    actor = schema["properties"]["replacements"]["items"]["properties"]["shots"]["items"]["properties"]["character_refs"]["items"]["properties"]
    assert actor["character_id"]["enum"] == sorted(p["id"] for p in registry["characters"])


@pytest.mark.parametrize("role", sorted(SCHEMAS))
def test_every_output_shape_example_passes_its_actual_native_schema(role):
    context = {"bible": bible(), "source_units": [{"id": 1499, "text": "Example source."}]}
    schema = request_schema(role, context)
    value = example(schema, context)
    Draft202012Validator(schema).validate(value)


@pytest.mark.parametrize("policy", ["coherent_cast_caption_v2", "actor_regions_v1"])
@pytest.mark.parametrize("role", [cinematic.SHOTS, cinematic.PATCH])
def test_examples_follow_the_actual_pinned_reference_policy(policy, role):
    task = {"bible": bible(), "reference_composition_policy": policy,
            "source_units": [{"id": 1499, "text": "Example source."}]}
    context = {"original_task": {"original_task": task}} if role == cinematic.PATCH else task
    schema = request_schema(role, context)
    sample = example(schema, context)
    Draft202012Validator(schema).validate(sample)
    if policy == "actor_regions_v1" and role == cinematic.SHOTS:
        shot = sample["shots"][0]
        for item, actor in zip(shot["layout_items"], shot["character_refs"], strict=True):
            assert item["caption"].startswith("@actor(" + actor["character_id"] + ")")
            left, top, right, bottom = item["bbox"]
            assert 0 <= left < right <= 1536 and 0 <= top < bottom <= 864


def test_complete_schema_example_and_field_instructions_reach_the_prompt():
    context = {"bible": bible(), "source_units": [{"id": 1499, "text": "Example source."}]}
    schema = request_schema(cinematic.SHOTS, context)
    suffix = "\nDATA_JSON:\n" + json.dumps(context)
    prompt = render("Instructions" + suffix, schema, context=context)
    sent, _ = json.JSONDecoder().raw_decode(prompt.split(MARKER, 1)[1])
    assert sent == schema and prompt.endswith(suffix)
    shape, _ = json.JSONDecoder().raw_decode(prompt.split("RESPONSE_EXAMPLE_JSON (shape illustration, NOT the task answer):\n", 1)[1])
    Draft202012Validator(schema).validate(shape)
    assert shape["shots"][0]["source_start"] == 1499
    for ref in shape["shots"][0]["character_refs"]:
        assert "@actor(" + ref["character_id"] + ")" in shape["shots"][0]["scene_caption_en"]
    assert "canonical person ID" in prompt and "GLOBAL source_units.id" in prompt


def test_source_issues_in_one_storage_batch_have_separate_durable_rounds(tmp_path):
    units = source_units("He lifts a bowl. He opens a door. He walks away.")
    plan = scene_plan(units)

    class Owner:
        project = SimpleNamespace(root=tmp_path)
        state = {"scene_plan": deepcopy(plan), "bible": bible()}
        config = settings()

        def shots(self):
            return []

        def persist(self, *args):
            pass

        async def chat(self, role, packet, checker):
            value = {"decision": "KEEP", "reason": "The supplied source agrees.", "evidence_source_units": [], "replacements": []}
            checker(value)
            return value, {"role": role}

    engine = Owner()
    one = {"batch_id": "68", "challenges": [{"source_start": 1, "source_end": 1}]}
    two = {"batch_id": "68", "challenges": [{"source_start": 2, "source_end": 3}]}
    # Two legacy rounds for a different source issue may not block the new one.
    engine.state["plan_resolutions"] = [{"batch_id": "68", "round": n, "status": "completed", "challenge": deepcopy(one)} for n in (1, 2)]
    asyncio.run(source_contracts.resolve(engine, units, two))
    assert engine.state["plan_resolutions"][-1]["round"] == 1
    assert engine.state["plan_resolutions"][-1]["issue_id"] == source_contracts.issue_identity(two)
    with pytest.raises(EngineError, match="same source issue"):
        asyncio.run(source_contracts.resolve(engine, units, one))


@pytest.mark.parametrize("invalid_prefix", [[], [None, "malformed row"]])
def test_recovery_preserves_both_valid_views_of_the_same_source_instant(tmp_path, invalid_prefix):
    units = source_units("He lifts and slips.")
    plan = scene_plan(units)
    plan["scenes"][0]["screen_moments"] = [
        {"moment_id": key, "source_unit": 1, "frozen_instant_en": "One instant.", "viewer_takeaway_en": "One fact."}
        for key in ("lift", "slip")]
    cfg = config()
    rows = []
    for key in ("lift", "slip"):
        row = frame(1, 1)
        row["screen_moment_ids"] = [key]
        row.pop("scene_id", None)
        row.pop("idea_source_quote", None)
        row.pop("idea_index", None)
        rows.append(row)
    task = scene_tasks.contract("68", units, plan, cfg)
    journal = tmp_path / "calls/row-repairs/valid-group.json"
    save(journal, {"task": {"source_task": task}, "value": {"shots": invalid_prefix + rows, "plan_challenges": []}, "metadata": {}, "chain": []})
    engine = SimpleNamespace(project=SimpleNamespace(root=tmp_path), config=cfg, state={"bible": bible()})
    error = EngineError("MODEL_SCHEMA", "A different row failed", {"row_repair": {"journal": "calls/row-repairs/valid-group.json"}})
    kept, covered = scene_tasks.preserve(engine, error, task, units, plan)
    assert len(kept) == 2 and covered == {1}
    assert [s["screen_moment_ids"] for s in kept] == [["lift"], ["slip"]]


def test_final_coherent_prompt_keeps_rendering_instant_and_acting_before_identity():
    raw = owned_shot()
    prompt = compile_prompt(raw, config(), visual=visual(raw))
    assert "full-color 2D anime" in prompt and raw["frozen_instant_en"] in prompt
    assert prompt.index("watching the child's hand") < prompt.index("mother unique facial structure")
    assert "@actor" not in prompt


def test_effective_moss_input_reuse_does_not_depend_on_staging_metadata(tmp_path):
    png = b"original saved pixels"
    (tmp_path / "original.png").write_bytes(png)
    attempt = {"path": "original.png", "prompt": "One actual scene", "conditioning_reference_hashes": ["face-sha"],
               "metadata": {"model_id": "moss_anime_turbo_aio", "image_id": "original-image", "width": 1536, "height": 864, "sha256": digest(png),
                            "reference_images": [{"sha256": "face-sha"}],
                            "generation_info": {"steps": 4, "cfg": 1, "sampler": "res_multistep", "scheduler": "simple", "image_strength": 1}}}
    engine = SimpleNamespace(project=SimpleNamespace(root=tmp_path), state={"assets": {"old_staged": {"attempts": [attempt]}}})
    assert find(engine, "One actual scene", ["face-sha"], 1536, 864)["attempt"] == attempt
    assert find(engine, "Different actual scene", ["face-sha"], 1536, 864) is None
    assert find(engine, "One actual scene", ["different-face"], 1536, 864) is None
    assert signature("One actual scene", ["face-sha"], 1536, 864) != signature("One actual scene", [], 1536, 864)


def test_new_sol_profile_and_legacy_luna_profile_are_both_explicit():
    for role in (cinematic.SHOTS, cinematic.PATCH):
        sol = role_settings({"text_model_profile": "sol-workers-v1"}, role)
        luna = role_settings({"text_model_profile": "luna-workers-v1"}, role)
        assert (sol["model"], sol["effort"]) == ("gpt-6.1-sol", "medium")
        assert (luna["model"], luna["effort"]) == ("gpt-6-luna", "high")


def test_historical_recovery_compares_effective_provider_route(tmp_path, monkeypatch):
    from unittest.mock import patch

    from test_model_routing import CAPS, settings
    from test_source_recovery import fixture

    from story_manhua.provider import CodexClient
    from story_manhua.provider_routing import resolve
    from story_manhua.util import atomic_write, dumps

    routing = {"policy": "provider_roles_v1", "network_retries": 5,
               "providers": {"nttcodex": {"name": "NTT", "base_url": "https://nttcodex.com/v1",
                                           "env_key": "NTTCODEX_API_KEY", "wire_api": "responses"}},
               "routes": {"paid": {"provider_id": "nttcodex", "model": "gpt-6.1-sol", "effort": "medium"}},
               "plugins": {"B": {"default": "paid"}}}
    path = tmp_path / "routing.json"
    path.write_text(json.dumps(routing))
    monkeypatch.setenv("STORYENGINE_ROUTING_FILE", str(path))
    units, plan, _, response = fixture()
    context = {"source_units": units, "scene_contracts": plan["scenes"]}
    role = "scene_shots_v3"
    expected = resolve(role_settings(settings(), role), role, "B", context)
    request = {"role": role, "prompt": "Old prompt\n\nDATA_JSON:\n" + json.dumps(context),
               "settings": expected, "codex": CAPS["version"], "attached_images": []}
    key = digest(dumps(request))
    calls = tmp_path / "calls"
    atomic_write(calls / key / "request.json", dumps(request))
    atomic_write(calls / key / "response.json", dumps(response))
    atomic_write(calls / key / "metadata.json", dumps({"request_sha256": key, "response_sha256": digest(dumps(response))}))
    with patch("story_manhua.provider.capabilities", return_value=CAPS):
        client = CodexClient(calls, settings())
        assert client.recovery_candidates(role, context)
        from story_manhua.row_repair import journal_path

        owner = SimpleNamespace(project=SimpleNamespace(root=tmp_path), state={"config_sha256": "same"},
                                effective_runtime=lambda: settings("luna-workers-v1"))
        medium_journal = journal_path(owner, role, context, [])
        owner.effective_runtime = lambda: settings("sol-workers-v1")
        assert journal_path(owner, role, context, []) == medium_journal
        routing["routes"]["paid"]["effort"] = "high"
        path.write_text(json.dumps(routing))
        assert not client.recovery_candidates(role, context)
        assert journal_path(owner, role, context, []) != medium_journal


def test_image_reuse_retains_original_receipt_and_does_not_dispatch_or_count_twice(tmp_path):
    from PIL import Image
    from test_source_contracts import source_project
    from test_visual_v21 import VisualImages

    from story_manhua import coherent_cast
    from story_manhua.reporting import usage_report

    class MeasuredImages(VisualImages):
        async def import_reference(self, png):
            identifier = f"{len(self.imports) + 1:032x}"
            self.images[identifier] = digest(png)
            self.imports.append(identifier)
            return {"image_id": identifier, "sha256": digest(png)}

        async def generate(self, prompt, width, height, seed, reference_ids, request_id=None):
            metadata, png = await super().generate(prompt, width, height, seed, reference_ids, request_id)
            metadata.update(width=width, height=height, generation_seconds=3.0)
            return metadata, png

    project = source_project(tmp_path, screen_coverage_policy=cinematic.POLICY,
                             reference_composition_policy=coherent_cast.POLICY)
    images = MeasuredImages()
    engine = Engine(project, images, object())
    engine.config, engine.source, engine.state = project.read()
    engine.state["bible"] = bible()
    raw = owned_shot()
    data = visual(raw)
    references = []
    for index in range(3):
        path = project.root / f"person-{index}.png"
        Image.new("RGB", (100, 150), (index * 50, 100, 200)).save(path)
        references.append({"path": path.name, "metadata": {"sha256": digest(path.read_bytes())}})

    async def draw():
        for key in ("staged_old", "staged_new"):
            engine.prepared_prompts[key] = ({"prompt": "unused: directly compiled"}, {})
        first = await engine.asset("staged_old", "unused", references, data, "scene", 1536, 864)
        # The MCP can assign a fresh import ID to identical PNG bytes on reconnect.
        engine.reference_imports.clear()
        second = await engine.asset("staged_new", "unused", references, data, "scene", 1536, 864)
        assert first["metadata"] == second["metadata"] and first["path"] == second["path"]
        assert first["request_id"] == second["request_id"]
        assert second["image_content_reuse"]["source_asset"] == "staged_old"
        assert second["conditioning_reference_ids"] == [r["image_id"] for r in second["metadata"]["reference_images"]]

    asyncio.run(draw())
    assert len(images.calls) == 1
    report = usage_report(project.root, engine.state["assets"])
    assert report["image_generations_completed"] == report["image_requests_started"] == 1
    assert report["image_effective_input_reuses"] == 1
    assert report["image_backend_timing"]["generation_seconds_sum"] == 3.0
