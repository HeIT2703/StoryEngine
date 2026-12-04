"""Regressions derived from the 2026-11-14 stopped production run."""

import asyncio
import io
from copy import deepcopy
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw
from test_source_contracts import scene_plan
from test_workflow import bible

from story_manhua import plan_repair, row_repair
from story_manhua.conditioning import identity_derivative
from story_manhua.engine import save, source_units
from story_manhua.pipeline import TextWorkers, check_plan
from story_manhua.render_staging import ReadyRenderer
from story_manhua.schemas import request_schema
from story_manhua.util import EngineError


def test_reference_diagnostics_collect_future_and_unknown_ids_across_scenes():
    units = source_units("First scene. Next scene. Last line.")
    value = scene_plan(units)
    character = bible()["characters"][0]["id"]
    first = value["scenes"][0]
    first.update(source_end=1, referenced_entities=[{"entity_type": "character", "entity_id": character,
                 "source_unit": 3, "reason": "Disclosed later"}])
    second = deepcopy(first)
    second.update(scene_id="second", source_start=2, source_end=3,
                  referenced_entities=[{"entity_type": "character", "entity_id": "invented_workers",
                                        "source_unit": 3, "reason": "An anonymous group"}])
    value["scenes"].append(second)
    with pytest.raises(EngineError) as caught:
        check_plan(value, units, bible())
    issues = caught.value.details["issues"]
    assert len(issues) == 2
    assert issues[0]["path"] == ["scenes", 0, "referenced_entities", 0, "source_unit"]
    assert issues[0]["actual"] == 3 and issues[0]["allowed_range"] == [1, 1]
    assert character in issues[1]["allowed_ids"]


def test_model_schema_contains_the_same_entity_registry_as_checker():
    schema = request_schema("scene_director_v6", {"bible": bible()})
    fields = schema["properties"]["scenes"]["items"]["properties"]
    assert fields["referenced_entities"]["items"]["properties"]["entity_id"]["enum"]
    assert "invented_workers" not in fields["referenced_entities"]["items"]["properties"]["entity_id"]["enum"]


def fake_engine(tmp_path, client):
    return SimpleNamespace(project=SimpleNamespace(root=tmp_path), state={"config_sha256": "config"},
                           effective_runtime=lambda: {"model": "test"}, cancelled=lambda: False, client=client)


def test_editorial_patch_survives_network_failure_without_restarting_director(tmp_path):
    candidate = {"scenes": [{"source_end": 1, "note": "untouched", "referenced_entities": [
        {"entity_id": "alice", "source_unit": 3}]}]}
    calls = []

    class Client:
        fail = True

        def call(self, role, context, images=()):
            calls.append(role)
            if role == "scene_director_v6":
                return deepcopy(candidate), {}
            assert context["errors"]["details"]["path"][-1] == "source_unit"
            if self.fail:
                raise EngineError("UPSTREAM_NETWORK", "disconnected")
            return {"reason": "This relationship is first disclosed later", "evidence_source_units": [3],
                    "changes": [{"op": "remove", "path": "/scenes/0/referenced_entities/0", "value_json": "null"}]}, {}

    def check(value, metadata, *args, **kwargs):
        if value["scenes"][0]["referenced_entities"]:
            raise EngineError("MODEL_SCHEMA", "future reference", {"path": ["scenes", 0, "referenced_entities", 0, "source_unit"]})
        return value, metadata

    client = Client()
    engine = fake_engine(tmp_path, client)
    with pytest.raises(EngineError, match="disconnected"):
        asyncio.run(plan_repair.chat(engine, "scene_director_v6", {"source_units": []}, (), check))
    client.fail = False
    value, _ = asyncio.run(plan_repair.chat(engine, "scene_director_v6", {"source_units": []}, (), check))
    assert value["scenes"][0]["note"] == "untouched"
    assert calls.count("scene_director_v6") == 1
    before = len(calls)
    asyncio.run(plan_repair.chat(engine, "scene_director_v6", {"source_units": []}, (), check))
    assert len(calls) == before


def test_exhausted_plan_budget_does_not_reset_on_unchanged_resume(tmp_path):
    calls = []

    class Client:
        def call(self, role, context, images=()):
            calls.append(role)
            if role == "scene_director_v6":
                return {"scenes": [{"wrong": 1}]}, {}
            return {"reason": "still wrong", "evidence_source_units": [], "changes": [
                {"op": "replace", "path": "/scenes/0/wrong", "value_json": "1"}]}, {}

    def reject(*args, **kwargs):
        raise EngineError("MODEL_SCHEMA", "Wrong source relationship", {"path": ["scenes", 0, "wrong"]})

    engine = fake_engine(tmp_path, Client())
    for _ in range(2):
        with pytest.raises(EngineError) as caught:
            asyncio.run(plan_repair.chat(engine, "scene_director_v6", {}, (), reject))
        assert caught.value.code == "PLAN_REPAIR_EXHAUSTED"
        assert caught.value.details["automatic_resume"] is False
    assert len(calls) == 3


def test_accepted_row_cache_ignores_only_feedback_and_revalidates(tmp_path):
    engine = fake_engine(tmp_path, None)
    task = {"plan_sha256": "same", "scene_contracts": [{"source_start": 1}],
            "plan_resolution_feedback": [], "source_units": [{"id": 1, "text": "Exact source"}]}
    path = row_repair.journal_path(engine, "scene_shots_v7", task, ())
    save(path, {"status": "complete", "task": task, "value": {"shots": []}, "metadata": {}, "chain": []})
    checked = []

    def checker(value, metadata, *args, **kwargs):
        checked.append(kwargs["origin"])
        return value, metadata

    changed = {**task, "plan_resolution_feedback": [{"reason": "An unrelated scene changed"}]}
    assert asyncio.run(row_repair.chat(engine, "scene_shots_v7", changed, (), checker, cache_only=True))
    assert checked == ["repaired_job_cache"]  # stable task key now ignores KEEP-only metadata directly
    changed["scene_contracts"] = [{"source_start": 2}]
    assert asyncio.run(row_repair.chat(engine, "scene_shots_v7", changed, (), checker, cache_only=True)) is None


def test_head_reference_crop_excludes_pose_and_preserves_original():
    portrait = Image.new("RGB", (300, 600), "white")
    draw = ImageDraw.Draw(portrait)
    draw.ellipse((110, 20, 190, 110), fill="black")
    draw.rectangle((80, 120, 220, 580), fill="blue")
    draw.rectangle((5, 220, 295, 250), fill="red")  # wide arm pose
    data = io.BytesIO()
    portrait.save(data, format="PNG")
    original = data.getvalue()
    crop, details = identity_derivative(original)
    assert details["scope"] == "face_hair_only" and details["crop_box"][3] < 220
    assert original == data.getvalue()
    with Image.open(io.BytesIO(crop)) as result:
        assert result.size == (768, 768)
        assert (255, 0, 0) not in result.get_flattened_data()


def test_gpu_renders_ready_second_batch_before_slow_first_but_commits_source_order(tmp_path):
    async def scenario():
        gate, second_rendered = asyncio.Event(), asyncio.Event()
        order = []
        class Engine:
            state = {"scene_plan": {"scenes": [{"scene_id": "s", "source_start": 1, "source_end": 2}]},
                     "config_sha256": "same", "bible": {}, "assets": {}}
            project = SimpleNamespace(write=lambda state: None)
            progress = staticmethod(lambda msg: None)

            async def render(self, **kwargs):
                for s, key in zip(kwargs["prepared_shots"], kwargs["prepared_keys"], strict=True):
                    order.append(s["source_start"])
                    self.state["assets"][key] = {"source": s["source_start"]}
                if order[-1] == 2:
                    second_rendered.set()

            def reusable_asset(self, key):
                return key in self.state["assets"]

        engine = Engine()
        renderer = ReadyRenderer(engine)
        async def prepare(batch):
            if batch == 1:
                await gate.wait()
            return [{"source_start": batch, "source_end": batch}], {}
        workers = TextWorkers([("1", 1), ("2", 2)], prepare, 2, engine.progress, renderer.submit)
        workers.start()
        try:
            await asyncio.wait_for(second_rendered.wait(), 2)
            assert order == [2]
            gate.set()
            for key in ("1", "2"):
                result = await workers.take(key)
                record = await renderer.take(key, result)
                renderer.adopt(key, result[0], int(key), record)
            assert engine.state["assets"]["shot_00001"]["source"] == 1
            assert engine.state["assets"]["shot_00002"]["source"] == 2
            assert len(order) == 2
        finally:
            gate.set()
            await workers.close()
            await renderer.close()
    asyncio.run(scenario())


def test_interruption_after_staged_generation_resumes_without_drawing_again(tmp_path, monkeypatch):
    from test_pipeline_v3 import run
    from test_semantic_shots import SemanticModel
    from test_source_contracts import source_project
    from test_visual_v21 import VisualImages

    from story_manhua import cinematic

    project = source_project(tmp_path, screen_coverage_policy=cinematic.POLICY)
    images, model = VisualImages(), SemanticModel()
    original = ReadyRenderer.adopt

    def fail_commit(*args, **kwargs):
        raise EngineError("UPSTREAM_NETWORK", "Simulated interruption after image persistence")

    monkeypatch.setattr(ReadyRenderer, "adopt", fail_commit)
    with pytest.raises(EngineError, match="after image persistence"):
        run(project, model, images)
    generated = len(images.calls)
    staged = {k: deepcopy(v) for k, v in project.read()[2]["assets"].items() if k.startswith("staged_")}
    assert staged
    monkeypatch.setattr(ReadyRenderer, "adopt", original)
    result = run(project, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    frame_count = sum(len(v) for v in result["boards"].values())
    assert len(images.calls) == generated + frame_count - len(staged)
    selected_paths = {a["path"] for v in result["assets"].values() for a in v["attempts"]}
    assert all(a["path"] in selected_paths for v in staged.values() for a in v["attempts"])
    assert not any(k.startswith("staged_") for k in result["assets"])


def test_hidden_face_caption_keeps_canonical_age_and_clothing_without_face_reference():
    from test_cinematic_coverage import config, frame

    from story_manhua.moss_prompt import compile_prompt

    raw = frame(1, 1)
    raw["draw_prompt"] = raw.pop("scene_caption_en")
    visual = {"locked_cast_and_reference_order": [{"character": {"name": "Huyền"}, "reference_number": None,
              "face_visible_in_shot": False, "framing_part": "hands_only",
              "active_variant": {"age_appearance": "nine-year-old boy", "costume": "indigo cotton tunic"}}]}
    prompt = compile_prompt(raw, config(), visual=visual)
    assert "nine-year-old boy" in prompt and "indigo cotton tunic" in prompt and "Visible faces: 0" in prompt


def test_actor_owned_layout_refuses_duplicates_and_strips_machine_tags():
    import json

    from test_cinematic_coverage import config, frame

    from story_manhua.actor_regions import check
    from story_manhua.moss_prompt import compile_prompt

    raw = frame(1, 1)
    raw['draw_prompt'] = raw.pop('scene_caption_en')
    actor = raw['character_refs'][0]['character_id']
    raw.update(prompt_format='layout', text_elements=[], layout_items=[{'label':'object','caption':f'@actor({actor}) One worried person.',
                                                     'text':'','bbox':[100,0,1500,864]}])
    check(raw)
    person={'character':{'id':actor,'name':'Herbalist'},'active_variant':{'age_appearance':'adult woman','costume':'green robe'},
            'reference_number':1,'face_visible_in_shot':True}
    mapping=[{'prompt_reference_number':1,'conditioning_reference_number':1,'position':'whole reference'}]
    compiled=json.loads(compile_prompt(raw,config(),mapping,{'locked_cast_and_reference_order':[person]}))
    assert '@actor' not in json.dumps(compiled)
    assert 'facial appearance' in compiled['items'][0]['caption']
    assert 'facial appearance' not in compiled['summary']['caption']
    raw['layout_items'].append(deepcopy(raw['layout_items'][0]))
    with pytest.raises(EngineError,match='exactly one owned region'):
        check(raw)


def test_region_authoring_native_contract_requests_layout_without_removing_source():
    context={'reference_composition_policy':'actor_regions_v1','source_units':[{'id':1,'text':'complete source'}]}
    before=deepcopy(context)
    schema=request_schema('scene_shots_v7',context)
    assert schema['properties']['shots']['items']['properties']['prompt_format']['enum']==['layout']
    assert context==before


def test_dynamic_contract_rejects_a_caption_when_provider_ignores_owned_layout():
    from test_cinematic_coverage import frame

    from story_manhua.schemas import validate

    raw = {'shots': [frame(1, 1)], 'plan_challenges': []}
    schema = request_schema('scene_shots_v7', {'reference_composition_policy': 'actor_regions_v1'})
    with pytest.raises(EngineError) as caught:
        validate('scene_shots_v7', raw, schema=schema)
    assert caught.value.code == 'MODEL_SCHEMA'


def test_existing_prefix_and_ready_batches_share_one_gpu_owner():
    async def scenario():
        entered, release = asyncio.Event(), asyncio.Event()
        calls = []

        class Engine:
            state = {'scene_plan': {'scenes': [{'scene_id': 's', 'source_start': 1, 'source_end': 2}]},
                     'config_sha256': 'same', 'bible': {}, 'assets': {}}
            project = SimpleNamespace(write=lambda state: None)
            progress = staticmethod(lambda msg: None)

            async def render(self, *args, **kwargs):
                if 'prepared_keys' not in kwargs:
                    calls.append('prefix')
                    entered.set()
                    await release.wait()
                else:
                    calls.append('ready')
                    for key in kwargs['prepared_keys']:
                        self.state['assets'][key] = {}

            def reusable_asset(self, key):
                return key in self.state['assets']

        renderer = ReadyRenderer(Engine())
        prefix = asyncio.create_task(renderer.render_existing())
        try:
            await entered.wait()
            renderer.submit('2', ([{'source_start': 2, 'source_end': 2}], {}))
            await asyncio.sleep(0)
            assert calls == ['prefix']
            release.set()
            await prefix
            await renderer.take('2', ([{'source_start': 2, 'source_end': 2}], {}))
            assert calls == ['prefix', 'ready']
        finally:
            release.set()
            await prefix
            await renderer.close()
    asyncio.run(scenario())
