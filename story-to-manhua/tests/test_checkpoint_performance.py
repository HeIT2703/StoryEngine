"""Crash-safe receipts and inexpensive, source-preserving resume."""

import errno
import json
import time
from copy import deepcopy
from unittest.mock import patch

import pytest
from test_pipeline_v3 import PipelineModel, run, target
from test_visual_v21 import VisualImages

from story_manhua.engine import Engine, save
from story_manhua.util import EngineError, atomic_write


def test_asset_receipt_recovers_dispatch_marker_without_full_snapshot(tmp_path):
    project = target(tmp_path)
    _, _, state = project.read()
    entry = {"attempts": [{"request_id": "a" * 32, "generation_started": True}], "selected": None}
    state["assets"]["shot_00001"] = entry
    project.write_asset(state, "shot_00001")
    assert project.read()[2]["assets"]["shot_00001"] == entry
    # A later snapshot is authoritative; the older receipt cannot undo it.
    state["assets"]["shot_00001"]["attempts"][0]["generation_error"] = "original receipt missing"
    project.write(state)
    assert project.read()[2]["assets"] == state["assets"]


def test_receipts_fail_closed_when_project_binding_is_changed(tmp_path):
    project = target(tmp_path)
    _, _, state = project.read()
    save(project.root / ".asset-checkpoints/shot_00001.json", {
        "config_sha256": "wrong", "key": "shot_00001", "sequence": 100,
        "entry": {"attempts": []}, "updated_at": "2026-11-13T00:00:00+00:00",
    })
    with pytest.raises(EngineError, match="another project"):
        project.read()


@pytest.mark.parametrize("changed", [{"sequence": -1}, {"sequence": True}, {"entry": []}])
def test_malformed_receipt_is_reported_as_corrupt_before_overlay(tmp_path, changed):
    project = target(tmp_path)
    _, _, state = project.read()
    receipt = {"config_sha256": state["config_sha256"], "key": "shot_00001", "sequence": 1,
               "entry": {"attempts": []}, "updated_at": "2026-11-13T00:00:00+00:00", **changed}
    save(project.root / ".asset-checkpoints/shot_00001.json", receipt)
    with pytest.raises(EngineError, match="Invalid asset checkpoint"):
        project.read()


def test_completed_resume_never_rewrites_unchanged_asset_entries(tmp_path):
    project, model, images = target(tmp_path), PipelineModel(), VisualImages()
    run(project, model, images)
    before = deepcopy(project.read()[2]["assets"])
    calls = len(images.calls), len(model.calls)
    with patch.object(project, "write_asset", wraps=project.write_asset) as receipt:
        run(project, model, images)
    assert receipt.call_count == 0
    assert before == project.read()[2]["assets"]
    assert calls == (len(images.calls), len(model.calls))


def test_each_request_marker_is_durable_before_gpu_dispatch(tmp_path):
    project, model = target(tmp_path), PipelineModel()

    class CheckDurability(VisualImages):
        async def capabilities(self):
            return {**await super().capabilities(), "request_id_parameter": True}

        async def generate(self, *args, **kwargs):
            request_id = kwargs.get("request_id")
            state = project.read()[2]
            assert any(a.get("request_id") == request_id and a.get("generation_started")
                       for e in state["assets"].values() for a in e["attempts"])
            return await super().generate(*args, **kwargs)

    run(project, model, CheckDurability())


def test_failed_predispatch_write_does_not_spend_generation_on_resume(tmp_path):
    project, model, images = target(tmp_path), PipelineModel(), VisualImages()
    write = project.write_asset
    failed = False

    def fault(state, key):
        nonlocal failed
        if not failed and state["assets"][key]["attempts"][0].get("generation_started"):
            failed = True
            raise PermissionError(errno.EACCES, "Checkpoint failed before generator call")
        write(state, key)

    with patch.object(project, "write_asset", side_effect=fault):
        with pytest.raises(PermissionError):
            run(project, model, images)
    assert not images.calls
    assets = project.read()[2]["assets"]
    key, entry = next(iter(assets.items()))
    request_id = entry["attempts"][0]["request_id"]
    assert not entry["attempts"][0].get("generation_started")
    assert entry["attempts"][0]["dispatch_not_sent"]["reason"] == "checkpoint_write_failed"
    result = run(project, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert len(images.calls) == 5
    assert result["assets"][key]["attempts"][0]["request_id"] == request_id
    assert len(result["assets"][key]["attempts"]) == 1


def test_asset_persist_uses_receipt_between_snapshots(tmp_path):
    project = target(tmp_path)
    engine = Engine(project, None, progress=lambda _: None)
    engine.config, engine.source, engine.state = project.read()
    engine._last_export = engine._last_snapshot = time.monotonic()
    engine.state["assets"]["shot_00001"] = {"attempts": [], "selected": None}
    with patch.object(project, "write", wraps=project.write) as full, patch.object(engine, "export") as export:
        for _ in range(25):
            engine.persist(asset="shot_00001")
    assert full.call_count == export.call_count == 0
    assert project.read()[2]["assets"] == engine.state["assets"]


def test_missing_v3_frame_does_not_substitute_another_source_moment(tmp_path):
    project = target(tmp_path)

    class LostFrame(VisualImages):
        async def generate(self, *args, **kwargs):
            result = await super().generate(*args, **kwargs)
            if len(self.calls) == 3:
                raise EngineError("MCP_TRANSPORT", "One result unavailable")
            return result

    images = LostFrame()
    with pytest.raises(EngineError, match="One result unavailable"):
        run(project, PipelineModel(), images)
    state = project.read()[2]
    manifest = json.loads((project.root / "output/video_manifest.json").read_text(encoding="utf-8"))
    missing = [clip for clip in manifest["clips"] if clip["status"] == "MISSING"]
    assert state["phase"] == "INTERRUPTED"
    assert missing and all(clip["image"] is None and clip["fallback_image"] is None for clip in missing)
    assert len(images.calls) == 3  # supervisor must recover this original dispatch before proceeding


def test_atomic_write_retries_only_transient_sharing_errors(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("previous")
    import os

    replace = os.replace
    with patch("story_manhua.util.os.replace") as mocked, patch("story_manhua.util.time.sleep"):
        def attempt(src, dst):
            if mocked.call_count <= 2:
                raise PermissionError(errno.EACCES, "sharing violation")
            return replace(src, dst)
        mocked.side_effect = attempt
        atomic_write(path, "complete")
        assert mocked.call_count == 3
    assert path.read_text() == "complete"
    with patch("story_manhua.util.os.replace", side_effect=OSError(errno.ENOSPC, "disk full")) as mocked:
        with pytest.raises(OSError):
            atomic_write(path, "partial")
        assert mocked.call_count == 1
    assert path.read_text() == "complete"
    assert not list(tmp_path.glob(".write-*"))
