"""Regressions for the production 725/726 scene boundary and exhausted checkpoints."""

import asyncio
import threading
from copy import deepcopy

import pytest
from test_pipeline_v3 import run
from test_semantic_shots import SemanticModel, project
from test_source_contracts import scene_plan, settings, shot, source_project
from test_visual_v21 import VisualImages
from test_workflow import bible

from story_manhua.engine import Engine, load, save, source_units
from story_manhua.pipeline import check_plan
from story_manhua.row_repair import journal_path
from story_manhua.scene_tasks import partitions
from story_manhua.source_contracts import PATCH, SHOTS, compile_shots, review_context
from story_manhua.util import EngineError, digest, dumps
from story_manhua.visual_style import attach_guidance


def two_scenes(units, boundary):
    result = scene_plan(units)
    old = result["scenes"][0]
    new = deepcopy(old)
    old["source_end"] = boundary
    new.update(scene_id="family_home", source_start=boundary + 1, timeline_id="next_chapter")
    result["scenes"].append(new)
    return result


def test_partitions_obey_both_scene_and_spoken_segment_without_rewriting_source():
    units = source_units("He arrives. Chapter three. He closes the door. He listens.")
    plan = two_scenes(units, 1)
    config = settings()
    config["source_segments"] = [
        {"id": "old", "kind": "chapter", "start": 0, "end": units[2]["end"]},
        {"id": "new", "kind": "chapter", "start": units[3]["start"], "end": units[3]["end"]},
    ]
    original = deepcopy(units)
    groups = partitions(units, plan, config)
    assert [[u["id"] for u in group] for group in groups] == [[1], [2, 3], [4]]
    assert [u for group in groups for u in group] == original == units


def test_targeted_plan_review_keeps_full_disputed_scene_and_marks_neighbors_as_context():
    units = source_units("One. Two. Three. Four. Five. Six.")
    plan = two_scenes(units, 3)
    challenge = {"challenges": [{"source_start": 5, "source_end": 5}]}
    source, excerpt, protected, scope = review_context(plan, units, challenge, 2, False)
    assert [u["id"] for u in source] == [3, 4, 5, 6]
    assert excerpt["scenes"] == [plan["scenes"][1]]
    assert protected == [] and scope["context_only_source_units"] == [3]
    assert scope["editable_ranges"] == [[4, 6]]


def test_editing_one_scene_reuses_a_finished_future_task_from_another_scene(tmp_path, monkeypatch):
    from story_manhua.source_contracts import REVIEW

    p = project(tmp_path, "One. Two. Three. Four. Five. Six.")
    config, text, state = p.read()
    config.update(settings(), pipeline_workers=3)
    state["config_sha256"] = digest(dumps(config))
    state["bible"] = bible()
    units = source_units(text)
    base = scene_plan(units)["scenes"][0]
    scenes = []
    for start, end in ((1, 2), (3, 4), (5, 6)):
        scene = deepcopy(base)
        scene.update(scene_id=f"scene_{start}", source_start=start, source_end=end)
        scenes.append(scene)
    state["scene_plan"] = {"scenes": scenes}
    save(p.root / "project.json", config)
    save(p.root / "state.json", state)
    future_finished = threading.Event()
    original_chat = Engine.chat

    async def observed(engine, role, data, *args, **kwargs):
        result = await original_chat(engine, role, data, *args, **kwargs)
        if role == SHOTS and data["source_units"][0]["id"] == 5 and not kwargs.get("cache_only"):
            future_finished.set()
        return result

    monkeypatch.setattr(Engine, "chat", observed)

    class Model(SemanticModel):
        challenged = False

        def call(self, role, context, attempt=0, images=()):
            if role == SHOTS and context["source_units"][0]["id"] == 3 and not self.challenged:
                assert future_finished.wait(5)
                self.challenged = True
                self.calls.append((role, deepcopy(context), list(images)))
                return {"shots": [], "plan_challenges": [{"source_start": 3, "source_end": 4,
                        "evidence_source_units": [3], "reason": "Scene two has the wrong time",
                        "requested_change": "Correct only scene two"}]}, {"role": role}
            if role == REVIEW and context["mode"] == "resolve_worker_challenge":
                self.calls.append((role, deepcopy(context), list(images)))
                revised = deepcopy(context["scene_plan"]["scenes"][0])
                revised["timeline_id"] = "corrected_time"
                return {"decision": "REVISE", "reason": "Source-backed change", "evidence_source_units": [3],
                        "replacements": [{"source_start": 3, "source_end": 4, "scenes": [revised]}]}, {"role": role}
            return super().call(role, context, attempt, images)

    model, images = Model(), VisualImages()
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert result["boards"]["2"][0]["timeline_id"] == "corrected_time"
    future_calls = [data for role, data, _ in model.calls if role == SHOTS and data["source_units"][0]["id"] == 5]
    assert len(future_calls) == 1
    assert len(images.calls) == 4


def test_cross_scene_row_splits_in_place_and_keeps_the_following_prompt_verbatim(tmp_path):
    p = source_project(tmp_path)
    engine = Engine(p, None, progress=lambda _: None)
    engine.config, engine.source, engine.state = p.read()
    units = source_units("He arrives. He closes the door. He listens.")
    plan = two_scenes(units, 1)
    good = shot(3, 3)
    good["prompt"] = "KEEP THE VALID COMPOSITION. " + good["prompt"]

    class Model:
        calls = []

        def call(self, role, context, images=()):
            self.calls.append(role)
            if role == SHOTS:
                return {"shots": [shot(1, 2), good], "plan_challenges": []}, {"role": role}
            assert role == PATCH and context["shot_indices"] == [0]
            return {"replacements": [{"shot_index": 0, "shots": [shot(1, 1), shot(2, 2)]}],
                    "plan_challenges": []}, {"role": role}

    model = Model()
    engine.client = model
    data = {"source_units": units, "scene_contracts": plan["scenes"], "batch_id": "32"}
    def checker(value):
        return compile_shots(value, plan, units, engine.config, bible())
    value, _ = asyncio.run(engine.chat(SHOTS, data, checker=checker))
    assert [(s["source_start"], s["source_end"]) for s in value["shots"]] == [(1, 1), (2, 2), (3, 3)]
    assert value["shots"][2] == good
    assert len(model.calls) == 2
    assert asyncio.run(engine.chat(SHOTS, data, checker=checker))[0] == value
    assert len(model.calls) == 2


def test_scene_bounded_resume_keeps_board_numbers_and_all_preexisting_images(tmp_path):
    p = source_project(tmp_path, pipeline_workers=1)
    config, text, state = p.read()
    units = source_units(text)
    state["bible"] = bible()
    state["scene_plan"] = two_scenes(units, 3)  # outer batch 2 contains units 3 AND 4
    check_plan(state["scene_plan"], units, state["bible"])
    save(p.root / "state.json", state)
    model, images = SemanticModel(), VisualImages()
    partial = run(p, model, images, max_shots=1)
    prefix = deepcopy(partial["boards"]["1"])
    original_asset = digest(dumps(partial["assets"]["shot_00001"]))
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert result["boards"]["1"] == prefix
    assert digest(dumps(result["assets"]["shot_00001"])) == original_asset
    assert [(s["source_start"], s["source_end"]) for s in result["boards"]["2"]] == [(3, 3), (4, 4)]
    for role, data, _ in model.calls:
        if role == SHOTS:
            assert len(data["scene_contracts"]) == 1
            assert data["source_task"]["source_start"] == data["source_units"][0]["id"]
    assert len(images.calls) == 4  # one canonical character + three frames, each once
    before = len(model.calls), len(images.calls)
    run(p, model, images)
    assert before == (len(model.calls), len(images.calls))


def test_exhausted_parent_preserves_good_rows_and_authors_only_missing_source(tmp_path):
    p = source_project(tmp_path, batch_units=4, pipeline_workers=1)
    keep = shot(1, 2)
    keep["prompt"] = "PRESERVE THIS PROMPT EXACTLY. " + keep["prompt"]

    class Model(SemanticModel):
        def call(self, role, context, attempt=0, images=()):
            if role == SHOTS and context["source_task"]["source_start"] == 1:
                self.calls.append((role, deepcopy(context), list(images)))
                bad = shot(3, 4)
                bad["prop_ids"] = ["unregistered"]
                return {"shots": [keep, bad], "plan_challenges": []}, {"role": role}
            if role == PATCH:
                self.calls.append((role, deepcopy(context), list(images)))
                bad = shot(3, 4)
                bad["prop_ids"] = ["unregistered"]
                return {"replacements": [{"shot_index": 1, "shots": [bad]}], "plan_challenges": []}, {"role": role}
            return super().call(role, context, attempt, images)

    model, images = Model(), VisualImages()
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert result["boards"]["1"][0]["draw_prompt"] == keep["prompt"]
    tasks = [data["source_task"] for role, data, _ in model.calls if role == SHOTS]
    assert [(t["source_start"], t["source_end"]) for t in tasks] == [(1, 4), (3, 4)]
    recoveries = [load(path) for path in (p.root / "calls/task-recoveries").glob("*.json")]
    assert len(recoveries) == 1 and recoveries[0]["status"] == "complete"
    assert recoveries[0]["preserved_rows"][0]["source_end"] == 2
    assert len(images.calls) == 3
    before = len(model.calls), len(images.calls)
    run(p, model, images)
    assert before == (len(model.calls), len(images.calls))


@pytest.mark.parametrize("defect", ["unregistered_prop", "outside_source"])
def test_single_unit_failure_is_actionable_and_unchanged_resume_spends_nothing(tmp_path, defect):
    p = source_project(tmp_path, pipeline_workers=1)

    class Model(SemanticModel):
        def call(self, role, context, attempt=0, images=()):
            if role in {SHOTS, PATCH}:
                self.calls.append((role, deepcopy(context), list(images)))
                task = context if role == SHOTS else context["original_task"]
                units = task["source_units"]
                bad = shot(units[0]["id"], units[-1]["id"])
                if defect == "outside_source":
                    bad["source_end"] = 10**15
                else:
                    bad["prop_ids"] = ["unregistered"]
                return ({"shots": [bad], "plan_challenges": []} if role == SHOTS else
                        {"replacements": [{"shot_index": 0, "shots": [bad]}], "plan_challenges": []}), {"role": role}
            return super().call(role, context, attempt, images)

    model, images = Model(), VisualImages()
    with pytest.raises(EngineError) as first:
        run(p, model, images)
    assert first.value.code == "STORYBOARD_BLOCKED"
    assert first.value.details["automatic_resume"] is False
    assert first.value.details["source_task"]["source_start"] == first.value.details["source_task"]["source_end"] == 1
    before = len(model.calls), len(images.calls)
    with pytest.raises(EngineError, match="single source unit"):
        run(p, model, images)
    assert before == (len(model.calls), len(images.calls))


def test_valid_legacy_future_job_is_reused_but_exhausted_legacy_budget_stays_as_evidence(tmp_path):
    p = source_project(tmp_path)
    engine = Engine(p, None, progress=lambda _: None)
    engine.config, engine.source, engine.state = p.read()
    units = source_units("He lifts the bowl. He looks down.")
    plan = scene_plan(units)
    data = {"source_units": units, "scene_contracts": plan["scenes"], "batch_id": "32", "plan_sha256": "old_global_plan"}
    data, _, _ = attach_guidance(engine.config, p.root, SHOTS, data, ())
    path = journal_path(engine, SHOTS, data, (), legacy=True)
    value = {"shots": [shot(1, 2)], "plan_challenges": []}
    prior = {"status": "complete", "value": value, "metadata": {}, "chain": [], "payload": data}
    save(path, prior)
    def checker(result):
        return compile_shots(result, plan, units, engine.config, bible())
    result = asyncio.run(engine.chat(SHOTS, data, checker=checker, cache_only=True))
    assert result[0] == value
    assert load(path) == prior
    changed_elsewhere = {**data, "plan_sha256": "unrelated_scene_edited"}
    reused = asyncio.run(engine.chat(SHOTS, changed_elsewhere, checker=checker, cache_only=True))
    assert reused[0] == value and reused[1]["cache_revalidation"]["local_packet_unchanged"]
    changed_here = deepcopy(changed_elsewhere)
    changed_here["scene_contracts"][0]["visual_setup"] = "A materially changed scene contract"
    assert asyncio.run(engine.chat(SHOTS, changed_here, checker=checker, cache_only=True)) is None
    prior.update(status="exhausted", error={"code": "MODEL_SCHEMA", "message": "Old crossing", "details": {}})
    save(path, prior)
    assert asyncio.run(engine.chat(SHOTS, data, checker=checker, cache_only=True)) is None
    assert load(path) == prior


def test_mcp_cleanup_preserves_the_callers_domain_error(monkeypatch):
    from story_manhua import images

    exits = []

    class GroupingContext:
        async def __aenter__(self):
            return self

        async def __aexit__(self, kind, error, traceback):
            exits.append(kind)
            if error:
                raise ExceptionGroup("MCP context", [error])

    monkeypatch.setattr(images.httpx2, "AsyncClient", lambda **kwargs: GroupingContext())
    monkeypatch.setattr(images, "streamable_http_client", lambda *args, **kwargs: object())
    monkeypatch.setattr(images, "Client", lambda *args, **kwargs: GroupingContext())

    async def fail():
        async with images.connect("http://localhost:8777/mcp"):
            raise EngineError("STORYBOARD_BLOCKED", "Precise batch error", {"batch": "32"})

    with pytest.raises(EngineError) as failure:
        asyncio.run(fail())
    assert failure.value.code == "STORYBOARD_BLOCKED" and failure.value.details == {"batch": "32"}
    assert exits == [None, None]


def test_cancellation_during_mcp_cleanup_is_not_hidden_by_a_prior_engine_error(monkeypatch):
    from story_manhua import images

    class Http:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class CancellingClient(Http):
        async def __aexit__(self, *args):
            raise asyncio.CancelledError

    monkeypatch.setattr(images.httpx2, "AsyncClient", lambda **kwargs: Http())
    monkeypatch.setattr(images, "streamable_http_client", lambda *args, **kwargs: object())
    monkeypatch.setattr(images, "Client", lambda *args, **kwargs: CancellingClient())

    async def fail():
        async with images.connect("http://localhost:8777/mcp"):
            raise EngineError("STORYBOARD_BLOCKED", "Original error")

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(fail())
