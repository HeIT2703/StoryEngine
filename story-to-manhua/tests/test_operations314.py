"""Fault isolation, shared repair cases, service waits and one-generation recovery."""

import asyncio
import json
from contextlib import asynccontextmanager
from copy import deepcopy
from unittest.mock import patch

import pytest
from test_semantic_shots import project
from test_source_contracts import scene_plan, settings, shot, source_project
from test_visual_v21 import VisualImages
from test_workflow import bible

from story_manhua import scene_tasks, source_contracts
from story_manhua.engine import Engine, load, source_units
from story_manhua.pipeline import TextWorkers
from story_manhua.recovery import case_reference, dependent_ranges, reserve_repair
from story_manhua.render_staging import ReadyRenderer
from story_manhua.row_repair import journal_path
from story_manhua.supervision import run as supervise
from story_manhua.task_brief import build
from story_manhua.util import EngineError, digest, dumps


def owner(tmp_path, text="One. Two. Three. Four. Five. Six. Seven. Eight."):
    p = project(tmp_path, text)
    e = Engine(p, object())
    e.config, e.source, e.state = p.read()
    e.config.update(settings())
    e.state.update(config_sha256=digest(dumps(e.config)), bible=bible())
    return e


def test_local_failure_keeps_independent_text_jobs_running():
    async def check():
        called = []

        async def prepare(value):
            called.append(value)
            if value == 1:
                raise EngineError("PLAN_CHALLENGE", "Local source dispute")
            return value

        workers = TextWorkers([(str(n), n) for n in range(1, 5)], prepare, 1, lambda _: None)
        workers.start()
        await workers.close(drain=True)
        assert called == [1, 2, 3, 4]
        assert await workers.take("4") == 4
        assert workers.snapshot()["text_dispatch_stopped"] is False
        assert workers.failures["1"]["scope"] == "task"

    asyncio.run(check())


def test_integrity_failure_stops_new_dispatches():
    async def check():
        called = []

        async def prepare(value):
            called.append(value)
            raise EngineError("CORRUPT", "Wrong source checksum")

        workers = TextWorkers([(str(n), n) for n in range(1, 5)], prepare, 1, lambda _: None)
        workers.start()
        await workers.close(drain=True)
        assert called == [1] and workers.halted_by_error

    asyncio.run(check())


def test_repeated_root_shape_is_not_retried_through_binary_source_splits(tmp_path):
    e = owner(tmp_path)
    units = source_units(e.source)
    plan = scene_plan(units)
    calls = []

    class Model:
        def call(self, role, data, images=()):
            calls.append(data)
            return {"shots": [], "plan_challenges": []}, {"role": role}

    e.client = Model()

    async def author(batch, key, source_task):
        data = {"source_units": batch, "source_task": source_task, "batch_id": key,
                "scene_contracts": plan["scenes"]}
        value, call = await e.chat(source_contracts.SHOTS, data)
        return source_contracts.compile_shots(value, plan, batch, e.config, e.state["bible"]), call

    with pytest.raises(EngineError, match="Output shape"):
        asyncio.run(scene_tasks.prepare(e, "1", units, plan, author))
    assert len(calls) == 3
    with pytest.raises(EngineError):
        asyncio.run(scene_tasks.prepare(e, "1", units, plan, author))
    assert len(calls) == 3  # resume does not reset exhausted repairs


def test_keep_feedback_does_not_reset_repair_identity_and_children_share_slots(tmp_path):
    e = owner(tmp_path)
    units = source_units(e.source)
    task = scene_tasks.contract("1", units, scene_plan(units), e.config)
    case = case_reference(e, task, source_contracts.SHOTS)
    task["repair_case"] = case
    data = {"source_task": task, "source_units": units, "plan_sha256": "one", "plan_resolution_feedback": []}
    other = deepcopy(data)
    other.update(plan_sha256="two", plan_resolution_feedback=[{"decision": "KEEP"}])
    path = journal_path(e, source_contracts.SHOTS, data, [])
    assert path == journal_path(e, source_contracts.SHOTS, other, [])
    assert reserve_repair(e, data, path, 1) and reserve_repair(e, data, path, 1)
    assert reserve_repair(e, data, path, 2)
    child = deepcopy(data)
    child["source_task"]["source_end"] = 1
    child["source_units"] = units[:1]
    child_path = journal_path(e, source_contracts.SHOTS, child, [])
    assert not reserve_repair(e, child, child_path, 1)


def test_dependencies_follow_declared_timeline_entities_not_every_scene():
    units = source_units("One. Two. Three.")
    base = scene_plan(units)["scenes"][0]
    scenes = []
    for number in (1, 2, 3):
        row = deepcopy(base)
        row.update(source_start=number, source_end=number, scene_id=f"s_{number}")
        if number == 3:
            row["timeline_id"] = "another_time"
        scenes.append(row)
    error = EngineError("PLAN_CHALLENGE", "One disputed fact", {"challenges": [{"source_start": 1, "source_end": 1}]})
    assert dependent_ranges({"scenes": scenes}, error) == [[1, 1], [2, 2]]


def test_render_queue_uses_frozen_plan_and_refuses_adoption_after_plan_change(tmp_path):
    e = owner(tmp_path, "One.")
    units = source_units(e.source)
    e.state["scene_plan"] = scene_plan(units)
    frame = source_contracts.compile_shots({"shots": [shot()], "plan_challenges": []},
                                           e.state["scene_plan"], units, e.config, e.state["bible"])[0]
    seen = []

    async def render(**kwargs):
        seen.append(kwargs["prepared_plan"]["scenes"][0]["timeline_id"])

    e.render = render
    e.reusable_asset = lambda key: True

    async def check():
        renderer = ReadyRenderer(e)
        renderer.submit("1", ([frame], {}))
        old_time = e.state["scene_plan"]["scenes"][0]["timeline_id"]
        e.state["scene_plan"]["scenes"][0]["timeline_id"] = "changed_after_submission"
        record = await renderer.take("1", ([frame], {}))
        assert seen == [old_time]
        with pytest.raises(EngineError, match="do not match"):
            renderer.adopt("1", [frame], 1, record)
        await renderer.close(drain=True)

    asyncio.run(check())


def test_supervisor_waits_then_resumes_without_resetting_project(tmp_path):
    p = source_project(tmp_path)
    original = (p.root / "project.json").read_bytes()
    calls, waits = [], []

    async def execute():
        calls.append(1)
        if len(calls) == 1:
            raise EngineError("UPSTREAM_NETWORK", "Injected disconnect")
        return {"phase": "COMPLETED_UNREVIEWED", "shots_missing": 0}

    async def sleep(seconds):
        waits.append(seconds)

    result = asyncio.run(supervise(p, execute, sleep=sleep, progress=lambda _: None))
    assert len(calls) == 2 and sum(waits) == 5 and result["phase"] == "COMPLETED_UNREVIEWED"
    assert (p.root / "project.json").read_bytes() == original
    assert load(p.root / "supervision/status.json")["status"] == "COMPLETED"


@pytest.mark.parametrize("code", ["UPSTREAM_AUTH", "CORRUPT", "PLAN_UNRESOLVED", "PAUSED"])
def test_supervisor_does_not_blind_retry_permanent_errors_or_pause(tmp_path, code):
    p = source_project(tmp_path)
    calls = []

    async def execute():
        calls.append(1)
        raise EngineError(code, "Expected stop")

    with pytest.raises(EngineError):
        asyncio.run(supervise(p, execute))
    assert len(calls) == 1


def test_pause_before_supervisor_does_not_start_work(tmp_path):
    p = source_project(tmp_path)
    (p.root / "STOP").write_text("pause")

    async def execute():
        raise AssertionError("Pause must be honored")

    with pytest.raises(EngineError, match="pause"):
        asyncio.run(supervise(p, execute))


def test_missing_timeout_field_never_reintroduces_a_model_deadline(tmp_path):
    e = owner(tmp_path)
    observed = []

    class Model:
        def call(self, role, data, images=()):
            return {"notes": "Fixture"}, {"role": role}

    def factory(*args, **kwargs):
        observed.append(kwargs["timeout"])
        return Model()

    with patch("story_manhua.engine.CodexClient", side_effect=factory):
        for setting in (None, 300, 0):
            e.config.pop("model_timeout_seconds", None)
            if setting is not None:
                e.config["model_timeout_seconds"] = setting
            e.client = None
            asyncio.run(e.chat("cast_extract", {}))
    assert observed == [0, 0, 0]


def test_pending_image_receipt_waits_and_recovers_exactly_one_generation(tmp_path):
    p = source_project(tmp_path)

    class Images(VisualImages):
        saved = None

        async def generate(self, *args, **kwargs):
            self.saved = await super().generate(*args, **kwargs)
            raise EngineError("MCP_TRANSPORT", "Reply lost after dispatch")

        async def recover(self, request_id, width, height, reference_ids=()):
            if self.saved:
                saved, self.saved = self.saved, None
                self.original = saved
                raise EngineError("MCP_PENDING", "Still queued", {"request_id": request_id})
            return self.original

    images = Images()
    e = Engine(p, images)
    e.config, e.source, e.state = p.read()
    e.state["bible"] = bible()
    e.image_capabilities = {"request_id_parameter": True, "request_recovery": True}
    e.prepared_prompts["portrait"] = ({"prompt": "One neutral person on white."}, {})
    with pytest.raises(EngineError, match="Still queued"):
        asyncio.run(e.asset("portrait", "unused", [], {}, "character_reference", 1024, 1536))
    resumed = Engine(p, images)
    resumed.config, resumed.source, resumed.state = p.read()
    resumed.image_capabilities = e.image_capabilities
    recovered = asyncio.run(resumed.asset("portrait", "unused", [], {}, "character_reference", 1024, 1536))
    assert len(images.calls) == 1 and recovered["metadata"]["sha256"] == images.original[0]["sha256"]
    assert len(e.state["assets"]["portrait"]["attempts"]) == 1


def test_role_brief_explains_scope_reference_use_and_escalation():
    brief = build("scene_shots_v7", {"source_units": [{"id": 1499}, {"id": 1502}]})
    assert brief["owned_source_range"] == [1499, 1502]
    assert "not the novel" in brief["downstream"]
    assert len(brief["operational_examples"]) == 4


def test_keep_review_preserves_independent_render_and_reopens_same_case(tmp_path):
    from test_pipeline_v3 import run
    from test_semantic_shots import SemanticModel

    from story_manhua.engine import save

    p = project(tmp_path, "One. Two. Three. Four.")
    cfg, text, state = p.read()
    cfg.update(settings(), pipeline_workers=1, batch_units=1)
    units = source_units(text)
    base = scene_plan(units)["scenes"][0]
    scenes = []
    for n in range(1, 5):
        row = deepcopy(base)
        row.update(scene_id=f"scene_{n}", source_start=n, source_end=n,
                   timeline_id="disputed_time" if n in (2, 4) else f"independent_{n}")
        scenes.append(row)
    state.update(bible=bible(), scene_plan={"scenes": scenes}, config_sha256=digest(dumps(cfg)))
    save(p.root / "project.json", cfg)
    save(p.root / "state.json", state)
    images = VisualImages()
    review_observed = []

    class Model(SemanticModel):
        challenged = False

        def call(self, role, data, attempt=0, images=()):
            if role == source_contracts.SHOTS and data["source_units"][0]["id"] == 2 and not self.challenged:
                self.challenged = True
                self.calls.append((role, deepcopy(data), list(images)))
                return {"shots": [], "plan_challenges": [{"source_start": 2, "source_end": 2,
                        "evidence_source_units": [2], "reason": "Check this time", "requested_change": "Review this time"}]}, {"role": role}
            if role == source_contracts.REVIEW and data["mode"] == "resolve_worker_challenge":
                # Independent future source 3 has genuinely finished before the review;
                # dependent source 4 must not have been rendered yet.
                snapshot = p.read()[2]
                review_observed.append(snapshot["render_staging"]["3"]["status"])
                assert "3" not in snapshot["boards"]
                assert "4" not in snapshot["render_staging"]
                return {"decision": "KEEP", "reason": "Source confirms the planned time", "evidence_source_units": [2], "replacements": []}, {"role": role}
            return super().call(role, data, attempt, images)

    model = Model()
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED" and review_observed == ["rendered"]
    assert len(images.calls) == 5  # one reference and four shots, independent work not regenerated
    future = [data for role, data, _ in model.calls if role == source_contracts.SHOTS and data["source_units"][0]["id"] == 3]
    assert len(future) == 1 and len(result["boards"]) == 4


def test_supervisor_restart_preserves_unknown_crash_and_continues(tmp_path):
    p = source_project(tmp_path)

    async def crash():
        raise OSError("Injected process interruption")

    with pytest.raises(OSError):
        asyncio.run(supervise(p, crash))
    first = load(p.root / "supervision/status.json")

    async def complete():
        return {"phase": "COMPLETED_UNREVIEWED"}

    asyncio.run(supervise(p, complete))
    old = load(p.root / "supervision/attempts" / (first["id"] + ".json"))
    assert old["status"] == "INTERRUPTED" and old["elapsed_seconds"] is None


def test_network_loss_during_repair_reuses_reserved_slot_and_keeps_feedback(tmp_path):
    from story_manhua.engine import save

    e = owner(tmp_path, "One.")
    units = source_units(e.source)
    plan = scene_plan(units)
    task = scene_tasks.contract("1", units, plan, e.config)
    task["repair_case"] = case_reference(e, task, source_contracts.SHOTS)
    data = {"source_task": task, "source_units": units, "scene_contracts": plan["scenes"], "batch_id": "1"}
    save(e.project.root / "project.json", e.config)
    save(e.project.root / "state.json", e.state)

    class Broken:
        calls = 0

        def call(self, role, packet, images=()):
            self.calls += 1
            if self.calls == 1:
                return {"shots": [], "plan_challenges": []}, {"role": role}
            raise EngineError("UPSTREAM_NETWORK", "Network interrupted the pending repair")

    e.client = Broken()
    with pytest.raises(EngineError, match="Network interrupted"):
        asyncio.run(e.chat(source_contracts.SHOTS, data))
    resumed = Engine(e.project, object())
    resumed.config, resumed.source, resumed.state = e.project.read()
    data["plan_resolution_feedback"] = [{"decision": "KEEP", "reason": "Same local facts"}]

    class Good:
        def call(self, role, packet, images=()):
            assert packet["plan_resolution_feedback"] == data["plan_resolution_feedback"]
            return {"shots": [shot()], "plan_challenges": []}, {"role": role}

    resumed.client = Good()
    asyncio.run(resumed.chat(source_contracts.SHOTS, data))
    case = load(e.project.root / "calls/recovery-cases" / (task["repair_case"]["id"] + ".json"))
    assert len(case["reservations"]) == 1
    assert next(iter(case["reservations"].values()))["status"] == "returned"


def test_cli_resume_supervises_initial_mcp_disconnect_before_engine_starts(tmp_path):
    from unittest.mock import AsyncMock

    from story_manhua.cli import execute, parser

    p = source_project(tmp_path)
    output = p.root / "output"
    output.mkdir(exist_ok=True)
    (output / "video_manifest.json").write_text(json.dumps({
        "shots_planned": 1, "shots_approved": 0, "shots_generated": 1,
        "shots_unreviewed": 1, "shots_missing": 0, "character_variants_missing": 0}), encoding="utf-8")
    connects = []

    @asynccontextmanager
    async def connect(url):
        connects.append(url)
        if len(connects) == 1:
            raise EngineError("MCP_TRANSPORT", "Service still starting")
        yield object()

    args = parser().parse_args(["resume", "--project", str(p.root)])
    with patch("story_manhua.cli.connect", connect), patch.object(Engine, "run", new=AsyncMock(return_value={"phase": "COMPLETED_UNREVIEWED"})) as run:
        with patch("story_manhua.supervision.asyncio.sleep", new=AsyncMock()):
            result = asyncio.run(execute(args))
    assert len(connects) == 2 and run.await_count == 1
    assert result["phase"] == "COMPLETED_UNREVIEWED"


@pytest.mark.parametrize("status", ["started", "running"])
def test_mcp_running_receipt_is_a_wait_state_not_a_new_generation(status):
    from types import SimpleNamespace

    from story_manhua.images import LocalImages

    class Client:
        async def call_tool(self, name, arguments):
            assert name == "get_generation" and arguments == {"request_id": "original"}
            return SimpleNamespace(is_error=False, structured_content={"status": status})

    with pytest.raises(EngineError) as caught:
        asyncio.run(LocalImages(Client()).recover("original", 1536, 864))
    assert caught.value.code == "MCP_PENDING" and caught.value.details["request_id"] == "original"


def test_doctor_reports_effective_worker_not_unrelated_base_model(tmp_path, monkeypatch):
    from story_manhua.cli import execute, parser
    from story_manhua.engine import save

    monkeypatch.delenv("STORYENGINE_ROUTING_FILE", raising=False)
    p = source_project(tmp_path)
    config, _, state = p.read()
    runtime = {"provider_id": "fixture", "provider": {}, "model": "old-base", "effort": "xhigh"}
    config.update(runtime=runtime, text_model_profile="sol-workers-v1")
    state["config_sha256"] = digest(dumps(config))
    save(p.root / "project.json", config)
    save(p.root / "state.json", state)

    class Images:
        async def capabilities(self):
            return {"fixture": True}

    @asynccontextmanager
    async def connect(url):
        yield Images()

    args = parser().parse_args(["doctor", "--project", str(p.root)])
    with patch("story_manhua.cli.connect", connect), patch("story_manhua.cli.read_settings", return_value=runtime):
        with patch("story_manhua.cli.capabilities", return_value={"version": "codex-cli 0.166.0"}):
            result = asyncio.run(execute(args))
    assert result["model"] == "gpt-6.1-sol" and result["effort"] == "medium"
    assert result["base_runtime"]["model"] == "old-base" and result["creative_model_calls"] == 0
