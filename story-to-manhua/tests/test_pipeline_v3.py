"""Observable pipeline scheduling, source/canon binding and one-pass resume."""

import asyncio
import sys
import threading
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from test_visual_v21 import VisualImages, VisualModel, project
from test_workflow import bible

from story_manhua.engine import Engine, save
from story_manhua.pipeline import check_plan, expand_shots
from story_manhua.util import EngineError, digest, dumps


class PipelineModel(VisualModel):
    def __init__(self, first_frame=None, fail_unit=None):
        super().__init__()
        self.first_frame = first_frame
        self.fail_unit = fail_unit
        self.started = threading.Barrier(2) if first_frame else None

    def call(self, role, context, attempt=0, images=()):
        if role not in {"scene_director_v3", "scene_shots_v3"}:
            return super().call(role, context, attempt, images)
        self.calls.append((role, deepcopy(context), list(images)))
        if role == "scene_director_v3":
            return {"scenes": [{
                "scene_id": "kitchen", "timeline_id": "present", "source_start": context["source_units"][0]["id"],
                "source_end": context["source_units"][-1]["id"], "location_id": "kitchen",
                "cast": [{"character_id": "herbalist", "variant_id": "usual"}],
                "prop_ids": ["bowl"], "visual_setup": "Kitchen window on the left, wood table in front.",
                "entry_state": [], "events": [],
            }]}, {"fixture": True, "role": role}
        units = context["source_units"]
        first = units[0]["id"]
        if self.started and first in (1, 2):
            self.started.wait(timeout=10)
            if first == 2:
                assert self.first_frame.wait(timeout=10), "GPU must start before the second text job finishes"
        if first == self.fail_unit:
            raise EngineError("FIXTURE_CONNECTION", "Interrupted text task")
        return {"shots": [{
            "scene_id": "kitchen", "source_start": u["id"], "source_end": u["id"],
            "idea_source_quote": u["text"], "idea_index": 1, "shot_role": "action",
            "action": "Herbalist lifts the bowl", "camera": "medium view from table height",
            "cut_reason": "Follow this source moment", "duration_weight": 1,
            "character_refs": [{"character_id": "herbalist", "variant_id": "usual",
                                "framing_part": "upper_body_bust", "face_visible_in_shot": True}],
            "prop_ids": ["bowl"], "continuity_updates": [], "directing_request_ids": [],
            "prompt": "Herbalist on screen right, right hand supporting a brown bowl; tense eyelids and a closed mouth, gaze down at its rim. Window light falls from the left across the robe; wood grain stays behind the hand, shallow depth keeps the bowl readable.",
        } for u in units]}, {"fixture": True, "role": role}


def target(tmp_path, text="He lifts the bowl. He pauses. He looks down. He lowers it.", workers=None):
    p = project(tmp_path, text)
    c, _, s = p.read()
    c["batch_units"] = 1
    c["workflow_policy"] = "scene_pipeline_v3"
    if workers is not None:
        c["pipeline_workers"] = workers
    save(p.root / "project.json", c)
    s["config_sha256"] = digest(dumps(c))
    save(p.root / "state.json", s)
    return p


def run(p, m, images, **kw):
    return asyncio.run(Engine(p, images, m, progress=lambda _: None).run(**kw))


def test_independent_text_and_gpu_overlap_with_ordered_commits_and_no_second_prompt_pass(tmp_path):
    frame = threading.Event()

    class ObservedImages(VisualImages):
        async def generate(self, prompt, *args, **kw):
            if self.calls:  # the first call is the canonical portrait
                frame.set()
            return await super().generate(prompt, *args, **kw)

    p, m, images = target(tmp_path), PipelineModel(frame), ObservedImages()
    result = run(p, m, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert list(result["boards"]) == ["1", "2", "3", "4"]
    assert [b[0]["source_start"] for b in result["boards"].values()] == [1, 2, 3, 4]
    assert len(images.calls) == 5
    assert sum(role == "scene_shots_v3" for role, _, _ in m.calls) == 4
    assert sum(role.startswith("prompt_compose") for role, _, _ in m.calls) == 1
    assert all(refs for _, refs in images.calls[1:])
    assert all("right hand" in prompt and "teal robe" in prompt for prompt, _ in images.calls[1:])
    before = len(images.calls), len(m.calls)
    m.started = None
    run(p, m, images)
    assert before == (len(images.calls), len(m.calls))


def test_resume_keeps_committed_frames_and_source_after_text_interruption(tmp_path):
    p, m, images = target(tmp_path), PipelineModel(fail_unit=3), VisualImages()
    with pytest.raises(EngineError, match="Interrupted"):
        run(p, m, images)
    old = deepcopy(p.read()[2]["assets"])
    raw_config = (p.root / "project.json").read_bytes()
    m.fail_unit = None
    result = run(p, m, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    for key, value in old.items():
        assert result["assets"][key] == value
    assert len(images.calls) == 5
    assert (p.root / "project.json").read_bytes() == raw_config


def test_plan_only_never_touches_gpu_and_uses_complete_source(tmp_path):
    p, m = target(tmp_path), PipelineModel()
    result = run(p, m, None, plan_only=True)
    assert result["phase"] == "PLANNED" and result["assets"] == {}
    assert sum(len(b) for b in result["boards"].values()) == 4
    assert all(not refs for role, _, refs in m.calls if role == "scene_shots_v3")


def test_contracts_reject_gaps_and_cross_scene_identity_without_semantic_scoring():
    b = bible()
    units = [{"id": 1, "text": "He waits."}, {"id": 2, "text": "He speaks."}]
    plan = {"scenes": [{"scene_id": "one", "timeline_id": "past", "source_start": 2,
                        "source_end": 2, "location_id": "kitchen", "cast": [],
                        "prop_ids": [], "entry_state": [], "events": [], "visual_setup": "Kitchen"}]}
    with pytest.raises(EngineError, match="contiguous"):
        check_plan(plan, units, b)
    with pytest.raises(EngineError, match="outside"):
        expand_shots({"shots": [{"source_start": 8}]}, plan, units, {}, b)


def test_legacy_prefix_upgrades_without_changing_config_or_regenerating_assets(tmp_path):
    p, images = target(tmp_path), VisualImages()
    c, _, s = p.read()
    c.pop("workflow_policy")
    save(p.root / "project.json", c)
    s["config_sha256"] = digest(dumps(c))
    save(p.root / "state.json", s)
    run(p, VisualModel(), images, max_shots=1)
    before_config = (p.root / "project.json").read_bytes()
    before = deepcopy(p.read()[2]["assets"])
    result = run(p, PipelineModel(), images, upgrade_workflow=True)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert (p.root / "project.json").read_bytes() == before_config
    assert all(result["assets"][key] == entry for key, entry in before.items())
    assert len(images.calls) == 5


def test_role_efforts_are_request_local_and_uniform_effort_remains_explicit(monkeypatch):
    from story_manhua.provider import CodexClient

    client = object.__new__(CodexClient)
    client.settings = {"effort": "xhigh", "effort_policy": "roles_v1"}
    observed = []

    def fake(worker, role, context, attempt, images):
        observed.append(worker.settings["effort"])
        return {}, {}

    monkeypatch.setattr(CodexClient, "_recorded_call", fake)
    client.call("scene_director_v3", {})
    client.call("scene_shots_v3", {})
    assert observed == ["high", "medium"]
    assert client.settings["effort"] == "xhigh"
    client.settings["force_uniform_effort"] = True
    client.call("scene_shots_v3", {})
    assert observed[-1] == "xhigh"


def test_new_default_pipeline_imports_A_canon_and_preserves_source_tree(tmp_path):
    from test_novel_handoff import NovelModel, novel

    from story_manhua.cli import initialize, parser

    source, canonical = novel(tmp_path)
    before = {str(f.relative_to(source)): digest(f.read_bytes()) for f in source.rglob("*") if f.is_file()}

    class NovelPipeline(PipelineModel):
        def call(self, role, context, attempt=0, images=()):
            if role == "bible_from_novel":
                return NovelModel.call(self, role, context, attempt, images)
            value, metadata = super().call(role, context, attempt, images)
            if role == "scene_director_v3":
                value["scenes"][0]["cast"].append({"character_id": "mother", "variant_id": "usual"})
            if role == "scene_shots_v3":
                for row in value["shots"]:
                    if row["source_start"] == 2:
                        row["character_refs"][0]["character_id"] = "mother"
            return value, metadata

    args = parser().parse_args(["init", "--project", str(tmp_path / "v3"), "--novel-project", str(source), "--shot-policy", "sentence_idea_v1"])
    with patch("story_manhua.cli.read_settings", return_value={}):
        p = initialize(args)
    assert p.read()[0]["workflow_policy"] == "scene_pipeline_v3"
    m, images = NovelPipeline(), VisualImages()
    result = run(p, m, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    context = next(data for role, data, _ in m.calls if role == "bible_from_novel")
    assert context["novel_canon"]["characters"] == canonical["characters"]
    assert set(c["id"] for c in result["bible"]["characters"]) == set(canonical["characters"])
    assert before == {str(f.relative_to(source)): digest(f.read_bytes()) for f in source.rglob("*") if f.is_file()}


def test_uncertain_GPU_dispatch_remains_single_pass_after_pipeline_resume(tmp_path):
    class LostResponse(VisualImages):
        async def generate(self, *args, **kwargs):
            self.calls.append(args)
            raise EngineError("MCP_INTERRUPTED", "Lost GPU reply")

    p, m, images = target(tmp_path), PipelineModel(), LostResponse()
    result = run(p, m, images)
    assert result["phase"] == "COMPLETED_WITH_MISSING_IMAGES"
    count = len(images.calls), len(m.calls)
    run(p, m, images)
    assert count == (len(images.calls), len(m.calls))
    assert all(len(a["attempts"]) == 1 for a in p.read()[2]["assets"].values())


def test_dead_text_attempt_is_reported_unknown_instead_of_running_forever(tmp_path):
    from story_manhua.reporting import reconcile_attempts, usage_report
    from story_manhua.util import atomic_write, load_json

    path = tmp_path / "calls/attempts/stale.json"
    atomic_write(path, dumps({"status": "running", "dispatched": True, "usage": None, "elapsed_seconds": 0}))
    reconcile_attempts(tmp_path)
    assert load_json(path)["status"] == "interrupted"
    result = usage_report(tmp_path, {})
    assert result["failed_or_interrupted_attempts"] == 1
    assert result["attempts_with_unknown_usage"] == 1
    assert result["usage_complete"] is False and result["elapsed_time_complete"] is False


def test_hidden_face_direct_prompt_does_not_inject_face_anchors():
    from story_manhua.pipeline import drawing_prompt

    registry = bible()
    char = registry["characters"][0]
    char["immutable_identity"] = "Distinct almond eyes and a cheek mole"
    actor = {"character": char, "active_variant": char["variants"][0],
             "framing_part": "hands_only", "face_visible_in_shot": False}
    shot = {"draw_prompt": "A close view of the right hand supporting the bowl.",
            "scene_setup": "Kitchen table.", "scene_state": [], "continuity_updates": []}
    prompt = drawing_prompt(shot, [actor], registry["locations"][0], [], registry, {})
    assert "almond eyes" not in prompt and "cheek mole" not in prompt and "brow scar" not in prompt
    assert "right hand" in prompt and "teal robe" in prompt


def test_text_workers_replenish_while_first_batch_waits_for_ordered_commit(tmp_path):
    sixth_started = threading.Event()
    finished = []

    class SlowHead(PipelineModel):
        def call(self, role, context, attempt=0, images=()):
            if role == "scene_shots_v3":
                first = context["source_units"][0]["id"]
                if first == 1:
                    assert sixth_started.wait(10), "Later jobs must run without waiting for batch 1 to commit"
                if first == 6:
                    sixth_started.set()
                result = super().call(role, context, attempt, images)
                finished.append(first)
                return result
            return super().call(role, context, attempt, images)

    p, images = target(tmp_path, "He waits. " * 8, workers=2), VisualImages()
    result = run(p, SlowHead(), images)
    assert finished.index(6) < finished.index(1)
    assert list(result["boards"]) == [str(i) for i in range(1, 9)]
    assert [b[0]["source_start"] for b in result["boards"].values()] == list(range(1, 9))
    assert result["pipeline_progress"]["peak_active_text_jobs"] == 2
    assert len(images.calls) == 9


def test_text_workers_replenish_during_a_blocked_gpu_call(tmp_path):
    frame, sixth_started = threading.Event(), threading.Event()

    class DuringGPU(PipelineModel):
        def call(self, role, context, attempt=0, images=()):
            if role == "scene_shots_v3":
                first = context["source_units"][0]["id"]
                if first >= 2:
                    assert frame.wait(10), "First scene must enter the GPU before these text jobs finish"
                if first == 6:
                    sixth_started.set()
            return super().call(role, context, attempt, images)

    class BlockedGPU(VisualImages):
        active, peak = 0, 0

        async def generate(self, *args, **kw):
            self.active += 1
            self.peak = max(self.peak, self.active)
            try:
                if len(self.calls) == 1:  # canonical portrait exists, first scene still drawing
                    frame.set()
                    assert await asyncio.to_thread(sixth_started.wait, 10), "GPU must not block text job replenishment"
                return await super().generate(*args, **kw)
            finally:
                self.active -= 1

    p, images = target(tmp_path, "He waits. " * 8, workers=2), BlockedGPU()
    result = run(p, DuringGPU(), images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert images.peak == 1 and len(images.calls) == 9
    assert result["pipeline_progress"]["text_jobs_completed"] == 8
    assert result["pipeline_progress"]["text_jobs_in_flight"] == []
    assert result["pipeline_progress"]["text_jobs_ready"] == []


def test_four_default_workers_run_independently_and_keep_the_configured_width(tmp_path):
    class FourWorkers(PipelineModel):
        def __init__(self):
            super().__init__()
            self.barrier, self.lock = threading.Barrier(4), threading.Lock()
            self.active = self.peak = 0

        def call(self, role, context, attempt=0, images=()):
            if role != "scene_shots_v3":
                return super().call(role, context, attempt, images)
            with self.lock:
                self.active += 1
                self.peak = max(self.peak, self.active)
            try:
                if context["source_units"][0]["id"] <= 4:
                    self.barrier.wait(10)
                return super().call(role, context, attempt, images)
            finally:
                with self.lock:
                    self.active -= 1

    p, model = target(tmp_path, "He waits. " * 8), FourWorkers()
    assert p.read()[0]["pipeline_workers"] == 4
    result = run(p, model, None, plan_only=True)
    assert model.peak == 4 and model.active == 0
    assert result["pipeline_progress"]["peak_active_text_jobs"] == 4
    assert result["pipeline_progress"]["batches_committed"] == 8


def test_worker_failure_stops_new_dispatch_and_drains_other_inflight_results():
    from story_manhua.pipeline import TextWorkers

    async def exercise():
        released, started, cached = asyncio.Event(), [], []

        async def prepare(batch):
            started.append(batch)
            if batch == 1:
                await released.wait()
                cached.append(batch)
                return batch
            released.set()
            raise EngineError("FIXTURE_NETWORK", "Connection failed")

        workers = TextWorkers([(str(n), n) for n in range(1, 9)], prepare, 2, lambda _: None)
        workers.start()
        try:
            assert await workers.take("1") == 1
            with pytest.raises(EngineError, match="Connection failed"):
                await workers.take("2")
        finally:
            await workers.close()
        assert started == [1, 2] and cached == [1]
        assert workers.snapshot()["text_jobs_queued"] == 6
        assert not workers.active and all(t.done() for t in workers.tasks)

    asyncio.run(exercise())


def test_resume_worker_override_preserves_original_config_and_existing_images(tmp_path):
    from story_manhua.cli import parser

    p, model, images = target(tmp_path, workers=2), PipelineModel(), VisualImages()
    run(p, model, images)
    original = (p.root / "project.json").read_bytes()
    old_assets = deepcopy(p.read()[2]["assets"])
    calls = len(model.calls), len(images.calls)
    args = parser().parse_args(["resume", "--project", str(p.root), "--pipeline-workers", "4"])
    result = run(p, model, images, pipeline_workers=args.pipeline_workers)
    assert (p.root / "project.json").read_bytes() == original
    assert result["assets"] == old_assets
    assert calls == (len(model.calls), len(images.calls))
    assert result["pipeline_workers_override"] == 4
    assert result["pipeline_progress"]["workers"] == 4
