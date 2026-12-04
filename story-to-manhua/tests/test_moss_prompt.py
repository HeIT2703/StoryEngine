"""Observe model-facing prompts, native layout geometry and single-pass resume."""

import json
from copy import deepcopy

import pytest
from test_pipeline_v3 import run
from test_semantic_shots import SemanticModel, project, row
from test_visual_v21 import VisualImages

from story_manhua.engine import save
from story_manhua.model_routing import DEFAULT_PROFILE, role_settings
from story_manhua.moss_prompt import POLICY, ROLE, check_draft, compile_prompt
from story_manhua.schemas import validate
from story_manhua.util import EngineError, digest, dumps, load_json

CANVAS = {"width": 1536, "height": 864, "drawing_prompt_policy": POLICY}


def caption():
    return {**row(), "prompt_format": "caption", "layout_items": [],
            "prompt": 'A full-color anime close view of the herbalist. Her hands clutch the bowl; wide wet eyes stare at a floating window reading "ĐÃ KÍCH HOẠT".'}


def positioned():
    value = {**caption(), "prompt_format": "layout",
             "prompt": "A single full-color anime scene with the worried herbalist on the left facing a luminous fantasy window on the right.",
             "layout_items": [
                 {"label": "object", "caption": "The herbalist grips a bowl and stares with wide wet eyes.",
                  "text": "", "bbox": [100, 40, 700, 820]},
                 {"label": "object", "caption": "A translucent blue fantasy interface floats in the courtyard.",
                  "text": "", "bbox": [750, 150, 1450, 600]},
                 {"label": "text", "caption": "Large luminous Vietnamese lettering centered inside the blue window.",
                  "text": "ĐÃ KÍCH HOẠT", "bbox": [850, 250, 1350, 350]},
             ]}
    return value


def test_caption_is_the_visible_description_without_metadata_or_style_boilerplate():
    shot = caption()
    shot.update(grouping_reason="PRIVATE_GROUPING_REASON", performance_direction="PRIVATE_DIRECTOR_NOTE",
                scene_state=[{"state": "OFFSCREEN_FUTURE_EVENT"}])
    assert compile_prompt(shot, CANVAS) == shot["prompt"]


def test_missing_literal_is_preserved_once_without_adding_its_purpose():
    shot = caption()
    shot["prompt"] = "The herbalist studies a luminous system window."
    shot["text_elements"][0]["purpose"] = "PRIVATE_TEXT_RATIONALE"
    prompt = compile_prompt(shot, CANVAS)
    assert prompt.count("ĐÃ KÍCH HOẠT") == 1 and "PRIVATE_TEXT_RATIONALE" not in prompt
    assert compile_prompt(caption(), CANVAS).count("ĐÃ KÍCH HOẠT") == 1


def test_native_layout_matches_official_centered_yxyx_format_and_exact_text():
    shot = positioned()
    original = deepcopy(shot)
    encoded = compile_prompt(shot, CANVAS)
    value = json.loads(encoded)
    assert value["summary"] == {"canvas": "single", "caption": shot["prompt"]}
    assert value["items"][0]["bbox"] == [-392, -668, 388, -68]
    assert value["items"][2]["bbox"] == [-182, 82, -82, 582]
    assert value["bbox_coord_space"] == "abs_centralized" and value["bbox_format"] == "yxyx"
    assert encoded.count("ĐÃ KÍCH HOẠT") == 1
    assert "width" not in value and "height" not in value and "purpose" not in value
    assert shot == original


def test_fractional_boxes_are_enclosed_not_clipped_and_use_the_requested_canvas():
    shot = positioned()
    shot["layout_items"][0]["bbox"] = [100.4, 40.2, 699.5, 819.1]
    result = json.loads(compile_prompt(shot, CANVAS))
    assert result["items"][0]["bbox"] == [-392, -668, 388, -68]


@pytest.mark.parametrize("box", [[-1, 20, 100, 200], [0, 0, 1600, 200], [0, 0, 100, 900],
                                 [100, 20, 100, 200], [100, 200, 20, 50], [True, 0, 20, 30],
                                 [0, 0, float("inf"), 30], [0, 0, float("nan"), 30]])
def test_invalid_geometry_fails_before_generation_without_silent_coordinate_repair(box):
    shot = positioned()
    shot["layout_items"][0]["bbox"] = box
    with pytest.raises(EngineError, match="bbox"):
        check_draft(shot, 1536, 864)


@pytest.mark.parametrize("change", ["wrong_text", "duplicate_text", "object_text", "caption_boxes", "empty_layout"])
def test_layout_contract_does_not_silently_lose_or_multiply_wording(change):
    shot = positioned()
    if change == "wrong_text":
        shot["layout_items"][-1]["text"] = "ACTIVATED"
    elif change == "duplicate_text":
        shot["layout_items"].append(deepcopy(shot["layout_items"][-1]))
    elif change == "object_text":
        shot["layout_items"][0]["text"] = "Unintended label"
    elif change == "caption_boxes":
        shot["prompt_format"] = "caption"
    else:
        shot["layout_items"] = []
    with pytest.raises(EngineError):
        check_draft(shot, 1536, 864)


def test_geometry_and_schema_have_no_subject_element_or_caption_content_ceiling():
    shot = positioned()
    shot["layout_items"] += [deepcopy(shot["layout_items"][0]) for _ in range(120)]
    shot["prompt"] = ("Distinct source-relevant materials and spatial detail. " * 500)
    validate(ROLE, {"shots": [shot]})
    result = json.loads(compile_prompt(shot, CANVAS))
    assert len(result["items"]) == 123 and result["summary"]["caption"] == shot["prompt"].strip()


@pytest.mark.parametrize("mode", ["caption", "layout"])
def test_reference_mapping_uses_actual_generator_slots_once_and_preserves_json(mode):
    shot = positioned() if mode == "layout" else caption()
    visual = {"locked_cast_and_reference_order": [{"reference_number": 3, "character": {"name": "Herbalist"}},
                                                {"reference_number": None, "character": {"name": "Hidden-face actor"}}]}
    mapping = [{"prompt_reference_number": 3, "conditioning_reference_number": 1, "position": "bottom-right"}]
    output = compile_prompt(shot, CANVAS, mapping, visual)
    text = json.loads(output)["summary"]["caption"] if mode == "layout" else output
    assert "bottom-right of Picture 1" in text and "Picture 3" not in text
    assert text.count("Herbalist's facial appearance") == 1
    assert "Hidden-face actor" not in text and "supplies the identity" not in text


def test_two_mcp_inputs_are_left_and_right_of_one_vlm_picture_not_two_pictures():
    visual = {"locked_cast_and_reference_order": [{"reference_number": 1, "character": {"name": "Mother"}},
                                                {"reference_number": 2, "character": {"name": "Son"}}]}
    mapping = [{"prompt_reference_number": 1, "conditioning_reference_number": 1, "position": "left reference"},
               {"prompt_reference_number": 2, "conditioning_reference_number": 2, "position": "right reference"}]
    value = json.loads(compile_prompt(positioned(), CANVAS, mapping, visual))
    caption = value['summary']['caption']
    assert "Mother's facial appearance and hair follow the left side of Picture 1" in caption
    assert "Son's facial appearance and hair follow the right side of Picture 1" in caption
    assert 'Picture 2' not in caption and 'reference image 2' not in caption


def test_source_reference_ordinal_is_not_treated_as_an_extra_vlm_input():
    visual = {"locked_cast_and_reference_order": [{"reference_number": 7, "character": {"name": "Seventh actor"}}]}
    mapping = [{"prompt_reference_number": 7, "conditioning_reference_number": 1, "position": "row 3, column 1 of 3x3"}]
    value = compile_prompt(caption(), CANVAS, mapping, visual)
    assert 'row 3, column 1 of 3x3 of Picture 1' in value and 'Picture 7' not in value


class MossModel(SemanticModel):
    def call(self, role, context, attempt=0, images=()):
        if role != ROLE:
            return super().call(role, context, attempt, images)
        self.calls.append((role, deepcopy(context), list(images)))
        units, scene = context["source_units"], context["scene_contracts"][0]
        shot = caption() if units[0]["id"] == 1 else positioned()
        shot.update(source_start=units[0]["id"], source_end=units[-1]["id"],
                    depicted_source_unit=units[0]["id"], idea_source_quote=units[0]["text"], scene_id=scene["scene_id"])
        return {"shots": [shot]}, {"role": role, "usage": {"input_tokens": 20, "output_tokens": 10}}


def test_whole_pipeline_sends_native_layout_and_clean_caption_once_then_reuses_everything(tmp_path):
    p = project(tmp_path)
    config, _, state = p.read()
    config["drawing_prompt_policy"] = POLICY
    save(p.root / "project.json", config)
    state["config_sha256"] = digest(dumps(config))
    save(p.root / "state.json", state)
    model, images = MossModel(), VisualImages()
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    actual = [attempt["prompt"] for key, entry in result["assets"].items() if key.startswith("shot_") for attempt in entry["attempts"]]
    assert len(actual) == 2
    assert actual[0].startswith(caption()["prompt"])
    native = json.loads(actual[1])
    assert native["items"][-1]["text"] == "ĐÃ KÍCH HOẠT"
    assert not any("Current physical continuity:" in prompt or "Narrative purpose:" in prompt for prompt in actual)
    calls = [role for role, _, _ in model.calls]
    assert calls.count(ROLE) == 2 and calls.count("prompt_compose_visual") == 1  # portrait only
    assert not any("review" in role for role in calls)
    for role, context, _ in model.calls:
        if role == ROLE:
            assert context["image_spec"] == {"width": 1536, "height": 864}
    manifest = load_json(p.root / "output/video_manifest.json")
    assert manifest["drawing_prompt_policy"] == POLICY
    assert [f["prompt_format"] for f in manifest["frames"]] == ["caption", "layout"]
    page = (p.root / "output/manual_review.html").read_text(encoding="utf-8")
    assert "layout_items" in page and "abs_centralized" in page and "ĐÃ KÍCH HOẠT" in page
    original = len(model.calls), len(images.calls), (p.root / "project.json").read_bytes()
    run(p, model, images)
    assert original == (len(model.calls), len(images.calls), (p.root / "project.json").read_bytes())


def test_v5_uses_the_selected_sol_medium_worker_route():
    settings = role_settings({"model": "base", "effort": "xhigh", "text_model_profile": DEFAULT_PROFILE}, ROLE)
    assert settings["model"] == "gpt-6.1-sol" and settings["effort"] == "medium"
