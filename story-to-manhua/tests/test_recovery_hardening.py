"""Per-asset failures must preserve other work and the single-generation budget."""

from copy import deepcopy

import pytest
from test_visual_v21 import VisualImages, VisualModel, project, run

from story_manhua.engine import selected_index
from story_manhua.util import EngineError, digest, dumps, load_json


class BrokenBatch(VisualModel):
    def call(self, role, context, attempt=0, images=()):
        value, metadata = super().call(role, context, attempt, images)
        if role == "prompt_compose_visual_batch":
            value["prompts"] = value["prompts"][:-1]
        return value, metadata


def test_bad_prompt_batch_is_isolated_before_any_gpu_dispatch(tmp_path):
    target, model, images = project(tmp_path, "He lifts the bowl. He stops."), BrokenBatch(), VisualImages()
    result = run(target, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert len(result["prompt_batch_errors"]) == 1
    assert len(images.calls) == 3
    assert sum(role == "prompt_compose_visual_batch" for role, _, _ in model.calls) == 3
    assert all(len(entry["attempts"]) == 1 for entry in result["assets"].values())


def test_exhausted_one_shot_prompt_does_not_break_other_images(tmp_path):
    class BrokenShot(BrokenBatch):
        def call(self, role, context, attempt=0, images=()):
            value, metadata = super().call(role, context, attempt, images)
            if (role == "prompt_compose_visual" and context["purpose"] == "scene"
                    and context["target_visual"]["shot"]["source_start"] == 1):
                value["prompt"] = ""  # Missing required text, regardless of prompt length policy.
            return value, metadata

    target, model, images = project(tmp_path, "He lifts the bowl. He stops."), BrokenShot(), VisualImages()
    result = run(target, model, images)
    assert result["phase"] == "COMPLETED_WITH_MISSING_IMAGES"
    assert len(images.calls) == 2  # portrait + the unaffected second scene
    first = result["assets"]["shot_00001"]["attempts"][0]
    assert first["preparation_error"]["code"] == "MODEL_SCHEMA"
    assert not first.get("generation_started")
    frames = load_json(target.root / "output/video_manifest.json")["frames"]
    assert frames[0]["status_reason"] == "preparation_failed_before_generation"
    assert frames[0]["image"] is None and frames[1]["image"]


def test_reference_metadata_error_marks_one_image_missing_without_regeneration(tmp_path):
    class RejectOne(VisualImages):
        def __init__(self):
            super().__init__()
            self.sent = 0

        async def generate(self, *args, **kwargs):
            self.sent += 1
            if self.sent == 2:
                raise EngineError("REFERENCE_UNUSED", "Fixture backend did not confirm its reference")
            return await super().generate(*args, **kwargs)

    target, model, images = project(tmp_path, "He lifts the bowl. He stops."), VisualModel(), RejectOne()
    first = run(target, model, images)
    assert first["phase"] == "COMPLETED_WITH_MISSING_IMAGES" and images.sent == 3
    receipt = deepcopy(first["assets"]["shot_00001"]["attempts"])
    second = run(target, model, images)
    assert images.sent == 3 and dumps(second["assets"]["shot_00001"]["attempts"]) == dumps(receipt)
    assert all("review" not in role for role, _, _ in model.calls)


@pytest.mark.parametrize("available", [False, True])
def test_missing_saved_png_recovers_original_request_or_reports_missing(tmp_path, available):
    class Recoverable(VisualImages):
        def __init__(self):
            super().__init__()
            self.saved = {}
            self.lookups = []

        async def capabilities(self):
            return {**await super().capabilities(), "request_recovery": True, "request_id_parameter": True}

        async def generate(self, *args, request_id=None, **kwargs):
            value = await super().generate(*args, request_id=request_id, **kwargs)
            self.saved[request_id] = value
            return value

        async def recover(self, request_id, *args, **kwargs):
            self.lookups.append(request_id)
            return self.saved.get(request_id) if available else None

    target, model, images = project(tmp_path, "He lifts the bowl."), VisualModel(), Recoverable()
    first = run(target, model, images)
    image = first["assets"]["shot_00001"]["attempts"][0]
    path = target.root / image["path"]
    original = path.read_bytes()
    path.unlink()
    second = run(target, model, images)
    assert len(images.calls) == 2 and images.lookups == [image["request_id"]]
    if available:
        assert path.read_bytes() == original and digest(original) == image["metadata"]["sha256"]
        assert second["phase"] == "COMPLETED_UNREVIEWED"
    else:
        assert second["phase"] == "COMPLETED_WITH_MISSING_IMAGES"
        assert selected_index(second["assets"]["shot_00001"]) is None
        assert load_json(target.root / "output/video_manifest.json")["frames"][0]["status_reason"] == "local_file_missing"


def test_gallery_distinguishes_unused_sample_character_from_failure(tmp_path):
    target = project(tmp_path, "He lifts the bowl. Mother speaks.")
    run(target, VisualModel(), VisualImages(), max_shots=1)
    html = (target.root / "output/gallery.html").read_text(encoding="utf-8")
    assert "NOT_REQUESTED_IN_SAMPLE" in html
    assert "PENDING / MISSING" not in html
