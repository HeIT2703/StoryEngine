"""New visual layout, bounded execution and dispatch invariants; all offline."""

import asyncio
import io
from copy import deepcopy
from unittest.mock import patch

import pytest
from PIL import Image, ImageDraw
from test_novel_handoff import novel
from test_workflow import Images, Model, shot

from story_manhua.cli import initialize, parser
from story_manhua.conditioning import derivative, reference_pack
from story_manhua.engine import Engine, load, save, source_units
from story_manhua.novel_source import load_portable
from story_manhua.prompt_guard import PORTRAIT_TAIL, SCENE_TAIL, finalize
from story_manhua.timing import timeline
from story_manhua.util import EngineError, atomic_write, digest, dumps, load_json
from story_manhua.visual_beats import anchor_shots, face_reference


class VisualModel(Model):
    def call(self, role, context, attempt=0, images=()):
        if role.startswith("prompt_compose_visual"):
            self.calls.append((role, deepcopy(context), list(images)))
            if role.endswith("_batch"):
                return {"prompts": [{"asset_id": s["asset_id"], "prompt": "A coherent scene."} for s in context["shots"]]}, {"fixture": True}
            return {"prompt": "A single person."}, {"fixture": True}
        if not role.startswith("storyboard_visual"):
            return super().call(role, context, attempt, images)
        self.calls.append((role, deepcopy(context), list(images)))
        shots = []
        for unit, guide in zip(context["source_units"], context["unit_visual_guidance"], strict=True):
            for idea in range(guide["suggested_shots"]):
                value = shot(unit["id"])
                value.update(idea_index=idea + 1, idea_summary="Source moment", idea_char_start=0,
                             idea_char_end=len(unit["text"]), idea_source_quote=unit["text"],
                             textless_surface_strategy="Wordless wooden surface.")
                for ref in value["character_refs"]:
                    ref.update(character_id="mother" if "Mother" in unit["text"] else "herbalist",
                               framing_part="upper_body_bust", face_visible_in_shot=True,
                               gaze_direction="toward the bowl", hand_interaction="right hand supports the bowl")
                if role.endswith("_directed"):
                    value["directing_request_ids"] = []
                shots.append(value)
        return {"shots": shots}, {"fixture": True}


class VisualImages(Images):
    def __init__(self, fail=False):
        super().__init__()
        self.fail = fail
        self.preflights = 0

    async def preflight(self):
        self.preflights += 1
        if self.fail:
            raise EngineError("MCP_PREFLIGHT", "Fixture disconnected before dispatch")
        return {"backend": "comfyui", "closing": False}


def project(tmp_path, text="He lifts the bowl. He stops. Mother speaks. She smiles. He walks. He returns."):
    source = tmp_path / "story.txt"
    atomic_write(source, text)
    args = parser().parse_args(["init", "--project", str(tmp_path / "visual"), "--story-file", str(source), "--batch-units", "2", "--shot-policy", "sentence_idea_v1"])
    with patch("story_manhua.cli.read_settings", return_value={}):
        target = initialize(args)
    # These protocol fixtures retain the pre-v3 checkpoint execution path.
    config, _, state = target.read()
    config.pop("workflow_policy")
    save(target.root / "project.json", config)
    state["config_sha256"] = digest(dumps(config))
    save(target.root / "state.json", state)
    return target


def run(project, model, images, **options):
    return asyncio.run(Engine(project, images, model, progress=lambda _: None).run(**options))


def test_windowed_execution_and_resume_generate_only_needed_variants(tmp_path):
    target, model, images = project(tmp_path), VisualModel(), VisualImages()
    result = run(target, model, images, max_shots=2)
    assert result["phase"] == "BATCH_COMPLETE"
    assert len([r for r, _, _ in model.calls if r == "storyboard_visual"]) == 1
    assert set(result["assets"]) == {"character_herbalist_usual", "shot_00001", "shot_00002"}
    receipts = {k: deepcopy(v) for k, v in result["assets"].items()}
    run(target, model, images)
    assert len(images.calls) == 8  # two portraits + six scene assets, once each
    assert all(len(v["attempts"]) == 1 for v in target.read()[2]["assets"].values())
    for key, receipt in receipts.items():
        assert dumps(target.read()[2]["assets"][key]["attempts"]) == dumps(receipt["attempts"])
    assert load_json(target.root / "output/video_manifest.json")["all_source_units_planned"]
    before = len(images.calls), len(model.calls)
    run(target, model, images)
    assert before == (len(images.calls), len(model.calls))


def test_preflight_failure_preserves_generation_slot(tmp_path):
    target, model, images = project(tmp_path), VisualModel(), VisualImages(fail=True)
    with pytest.raises(EngineError, match="disconnected"):
        run(target, model, images, max_shots=1)
    attempt = target.read()[2]["assets"]["character_herbalist_usual"]["attempts"][0]
    assert not attempt.get("generation_started") and images.calls == []
    request = attempt["request_id"]
    images.fail = False
    run(target, model, images, max_shots=1)
    attempt = target.read()[2]["assets"]["character_herbalist_usual"]["attempts"][0]
    assert attempt["generation_started"] and attempt["request_id"] == request
    assert len(images.calls) == 2


def test_resume_retry_override_preserves_config_and_generated_images(tmp_path):
    target, model, images = project(tmp_path, "He lifts the bowl. He stops."), VisualModel(), VisualImages()
    before_config = (target.root / "project.json").read_bytes()
    first = run(target, model, images, max_shots=1)
    first_images = {key: deepcopy(value["attempts"]) for key, value in first["assets"].items()}
    second = run(target, model, images, max_shots=2, network_retries=5)
    assert second["text_network_retry_override"] == 5
    assert (target.root / "project.json").read_bytes() == before_config
    assert all(dumps(second["assets"][key]["attempts"]) == dumps(value) for key, value in first_images.items())
    assert all(len(value["attempts"]) == 1 for value in second["assets"].values())
    report = load_json(target.root / "output/usage_report.json")
    assert report["text_network_retry_policy"] == {"request_max_retries": 5, "stream_max_retries": 5}


@pytest.mark.parametrize("framing", ["hands_only", "feet_only", "rear_view", "silhouette"])
def test_hidden_face_has_no_reference(framing):
    assert not face_reference({"framing_part": framing, "face_visible_in_shot": False})
    assert not face_reference({"framing_part": "full_body", "face_visible_in_shot": False})


def test_hidden_face_filter_reaches_image_dispatch_and_prompt_editor(tmp_path):
    class Hands(VisualModel):
        def call(self, role, context, attempt=0, images=()):
            value, metadata = super().call(role, context, attempt, images)
            if role.startswith("storyboard_visual"):
                for item in value["shots"]:
                    for ref in item["character_refs"]:
                        ref.update(framing_part="hands_only", face_visible_in_shot=False)
            return value, metadata

    target, model, images = project(tmp_path, "He lifts the bowl."), Hands(), VisualImages()
    run(target, model, images)
    assert len(images.calls) == 2 and images.calls[-1][1] == []
    prompt_calls = [(c, pictures) for r, c, pictures in model.calls if r == "prompt_compose_visual" and c["purpose"] == "scene"]
    assert len(prompt_calls) == 1 and prompt_calls[0][1] == []
    assert prompt_calls[0][0]["target_visual"]["locked_cast_and_reference_order"][0]["reference_number"] is None


def test_cpu_derivatives_keep_original_and_record_hashes(tmp_path):
    image = Image.new("RGB", (1024, 1536), "white")
    ImageDraw.Draw(image).rectangle((400, 100, 600, 1400), fill="navy")
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    raw = stream.getvalue()
    data, info = derivative(raw, bust=True)
    with Image.open(io.BytesIO(data)) as cropped:
        assert cropped.size == (768, 768) and cropped.getpixel((0, 0)) == (207, 212, 216)
    assert info["crop_box"] == (128, 0, 896, 768)
    preserved, _ = derivative(raw, bust=True, matte=False)
    with Image.open(io.BytesIO(preserved)) as unchanged:
        assert unchanged.getpixel((0, 0)) == (255, 255, 255)
    refs = []
    for n in range(4):
        path = f"r{n}.png"
        atomic_write(tmp_path / path, raw)
        refs.append({"path": path, "metadata": {"sha256": digest(raw)}})
    packed, layout = reference_pack(tmp_path, refs, {"matte": True})
    with Image.open(io.BytesIO(packed[0])) as grid:
        assert grid.size == (1024, 1024)
    assert all(row["original_sha256"] == digest(raw) and row["packaging"] == "grid_2x2_bust" for row in layout)
    assert (tmp_path / refs[0]["path"]).read_bytes() == raw


def test_prompt_guard_reserves_tail_without_truncating_content():
    result = finalize("A storm. No inset portrait. One reference sheet.")
    assert result.endswith(SCENE_TAIL) and "inset portrait" not in result and "reference sheet" not in result
    assert finalize(result) == result
    assert finalize("One person.", portrait=True).endswith(PORTRAIT_TAIL)
    assert finalize("x" * 8000) == "x" * 8000 + " " + SCENE_TAIL
    assert finalize("x" * 8000 + SCENE_TAIL) == "x" * 8000 + SCENE_TAIL


def test_exact_anchors_and_subsentence_timing_are_continuous():
    units = source_units("One two three four five six.")
    shots = []
    for n, (quote, weight) in enumerate((("One two", 1), ("three", 2), ("four five six.", 1)), 1):
        shots.append({**shot(1), "idea_index": n, "idea_source_quote": quote,
                      "idea_char_start": 0, "idea_char_end": 1, "duration_weight": weight,
                      "character_refs": []})
    anchor_shots(shots, units, {"narration_rate": 160, "target_seconds_per_shot": 4})
    assert shots[1]["idea_char_start"] == 8
    audio = {"units": [{"source_unit": 1, "start_seconds": 0, "end_seconds": 6}], "duration_seconds": 6}
    clips = timeline(units, shots, 160, audio)
    assert clips[-1]["end_seconds"] == 6
    assert all(a["end_seconds"] == b["start_seconds"] for a, b in zip(clips, clips[1:], strict=False))
    assert clips[1]["duration_seconds"] == pytest.approx(1.6)
    shots[1]["idea_source_quote"] = "fabricated words"
    with pytest.raises(EngineError):
        anchor_shots(shots, units, {"narration_rate": 160, "target_seconds_per_shot": 4})


def test_intro_minimum_and_short_sentence_budget():
    units = source_units("A threat approaches the family while the father clutches his only weapon. Run!")
    cfg = {"narration_rate": 160, "target_seconds_per_shot": 4,
           "source_segments": [{"kind": "intro", "start": 0, "end": units[-1]["end"]}]}
    shots = [{**shot(u["id"]), "idea_source_quote": u["text"], "idea_char_start": 0,
              "idea_char_end": len(u["text"]), "character_refs": []} for u in units]
    with pytest.raises(EngineError, match="requested visual beats"):
        anchor_shots(shots, units, cfg)
    anchor_shots([shots[-1]], [units[-1]], cfg)  # one short word does not demand two images


def test_portable_handoff_requires_exact_source_but_not_ssot(tmp_path):
    source, value = novel(tmp_path)
    raw = (source / "output/full_novel_audio.txt").read_bytes()
    path = tmp_path / "portable.json"
    atomic_write(path, dumps(value))
    assert load_portable(path, raw)["characters"] == value["characters"]
    with pytest.raises(EngineError):
        load_portable(path, raw + b"changed")
    args = parser().parse_args(["init", "--project", str(tmp_path / "portable-visual"), "--story-file", str(source / "output/full_novel_audio.txt"), "--handoff-file", str(path)])
    with patch("story_manhua.cli.read_settings", return_value={}):
        target = initialize(args)
    assert target.read()[0]["novel_source"]["verification"] == "portable_source_bound"


def test_reference_clustering_uses_existing_source_neighbors(tmp_path):
    target = project(tmp_path, "He lifts the bowl. Mother speaks. He stops. Mother waits. He returns. Mother smiles.")
    model, images = VisualModel(), VisualImages()
    run(target, model, images)
    groups = [c for r, c, _ in model.calls if r == "prompt_compose_visual_batch"]
    assert [len(g["shots"]) for g in groups] == [3, 3]
    assert all(len({s["target_visual"]["shot"]["character_refs"][0]["character_id"] for s in g["shots"]}) == 1 for g in groups)
    manifest = load_json(target.root / "output/video_manifest.json")
    assert [c["shot"] for c in manifest["clips"]] == list(range(1, 7))
    assert all("shot_role" in c and "idea_char_start" in c for c in manifest["clips"])


def test_plan_does_not_need_image_mcp(tmp_path):
    target = project(tmp_path)
    result = run(target, VisualModel(), None, plan_only=True)
    assert result["phase"] == "PLANNED" and not result["assets"]
    assert load(target.root / "state.json")["storyboard_complete"]
