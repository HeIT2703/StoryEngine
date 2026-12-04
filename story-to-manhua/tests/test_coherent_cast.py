"""Cast ownership, exact reference mapping and one-pass resume; no image grading."""

import io
import json
from copy import deepcopy

import pytest
from PIL import Image
from test_cinematic_coverage import config, frame
from test_pipeline_v3 import run
from test_semantic_shots import SemanticModel
from test_source_contracts import source_project
from test_visual_v21 import VisualImages

from story_manhua import cinematic, coherent_cast
from story_manhua.conditioning import generator_references, reference_pack
from story_manhua.moss_prompt import compile_prompt
from story_manhua.schemas import request_schema
from story_manhua.util import EngineError, digest


def owned_shot():
    raw = frame(1, 1)
    raw.update(reference_composition_policy=coherent_cast.POLICY, text_elements=[],
               scene_caption_en="A single family scene around one table.\n"
               "@actor(mother) On the left, watching the child's hand.\n"
               "@actor(herbalist) In the center, presses a palm onto the silver.\n"
               "@actor(father) On the right, listening with a tense jaw.")
    template = raw["character_refs"][0]
    raw["character_refs"] = [{**template, "character_id": key} for key in ("herbalist", "father", "mother")]
    raw["conditioning_focus"] = ["mother", "herbalist", "father"]
    return raw


def visual(raw):
    return {"shot": raw, "locked_cast_and_reference_order": [
        {"character": {"id": key, "name": key.title(), "immutable_identity": key + " unique facial structure"},
         "active_variant": {"age_appearance": key + " current age", "hair": key + " current hair",
                            "costume": key + " distinct clothing"},
         "reference_number": index + 1, "face_visible_in_shot": True, "framing_part": "upper_body_bust"}
        for index, key in enumerate(("herbalist", "father", "mother"))]}


@pytest.mark.parametrize("change", ["missing", "duplicate", "unknown", "malformed"])
def test_caption_actor_ownership_is_structural_and_row_repairable(change):
    raw = owned_shot()
    coherent_cast.check(raw)
    text = raw["scene_caption_en"]
    if change == "missing":
        text = text.replace("@actor(mother)", "Mother")
    elif change == "duplicate":
        text += "\n@actor(mother) A second portrait."
    elif change == "unknown":
        text = text.replace("@actor(father)", "@actor(outsider)")
    else:
        text = text.replace("@actor(father)", "@actor(father")
    raw["scene_caption_en"] = text
    with pytest.raises(EngineError) as caught:
        coherent_cast.check(raw)
    assert caught.value.code == "MODEL_SCHEMA"
    assert caught.value.details["field"] == "scene_caption_en"


def test_all_three_reference_bytes_follow_authored_order_and_identities_expand_once(tmp_path):
    raw = owned_shot()
    refs = []
    for key, color in (("herbalist", "red"), ("father", "blue"), ("mother", "green")):
        path = tmp_path / (key + ".png")
        Image.new("RGB", (64, 64), color).save(path)
        refs.append({"path": path.name, "metadata": {"sha256": digest(path.read_bytes())}})
    selected, packet = generator_references(refs, visual(raw))
    assert [r["path"] for r in selected] == ["mother.png", "herbalist.png", "father.png"]
    assert packet["reference_selection"]["conditioned_character_ids"] == ["mother", "herbalist", "father"]
    assert len(refs) == 3 and visual(raw)["locked_cast_and_reference_order"][0]["reference_number"] == 1
    packed, mapping = reference_pack(tmp_path, selected, {"arrangement": "authored_cast_order"})
    assert len(packed) == 1
    with Image.open(io.BytesIO(packed[0])) as image:
        assert image.size == (2304, 768)
        assert [image.getpixel((x, 384)) for x in (384, 1152, 1920)] == [(0, 128, 0), (255, 0, 0), (0, 0, 255)]
    prompt = compile_prompt(raw, config(), mapping, packet)
    assert "@actor" not in prompt and not prompt.startswith("{")
    for key in ("herbalist", "father", "mother"):
        assert prompt.count(key + " unique facial structure") == 1
        assert prompt.count(key + " distinct clothing") == 1
    assert "Mother's facial appearance and hair follow left face of Picture 1" in prompt
    assert "Herbalist's facial appearance and hair follow middle face of Picture 1" in prompt
    assert "Father's facial appearance and hair follow right face of Picture 1" in prompt
    assert raw["scene_caption_en"] in compile_prompt(raw, config())


def test_hidden_faces_keep_the_actor_without_copying_full_facial_portrait_into_crop():
    raw = owned_shot()
    data = visual(raw)
    person = data["locked_cast_and_reference_order"][1]
    person.update(face_visible_in_shot=False, framing_part="hands_only")
    selected, packet = generator_references([1, 2, 3], data)
    assert selected == [3, 1]
    assert packet["reference_selection"]["text_only_character_ids"] == ["father"]
    prompt = compile_prompt(raw, config(), visual=packet)
    assert "father current age" in prompt and "father unique facial structure" not in prompt
    assert "On the right, listening" in prompt  # staging stays verbatim, code does not judge its meaning


def test_new_policy_keeps_optional_ui_layout_and_exact_lettering():
    raw = owned_shot()
    raw.update(prompt_format="layout", scene_caption_en="A continuous table scene with one system window.",
               text_elements=[{"text": "ĐÃ KÍCH HOẠT", "placement": "in the window", "purpose": "PRIVATE_REASON"}])
    raw["layout_items"] = [{"label": "object", "caption": f"@actor({key}) Seated at this one table.",
                            "text": "", "bbox": [index * 450, 50, index * 450 + 440, 850]}
                           for index, key in enumerate(("mother", "herbalist", "father"))]
    raw["layout_items"].append({"label": "text", "caption": "Small cream lettering in the panel.",
                                "text": "ĐÃ KÍCH HOẠT", "bbox": [600, 20, 1000, 100]})
    value = json.loads(compile_prompt(raw, config(), visual=visual(raw)))
    assert [r["label"] for r in value["items"]] == ["character", "character", "character", "text"]
    assert value["items"][-1]["text"] == "ĐÃ KÍCH HOẠT"
    assert "@actor" not in json.dumps(value) and "PRIVATE_REASON" not in json.dumps(value)
    schema = request_schema(cinematic.SHOTS, {"reference_composition_policy": coherent_cast.POLICY})
    assert schema["properties"]["shots"]["items"]["properties"]["prompt_format"]["enum"] == ["caption", "layout"]


def test_new_pipeline_packs_three_faces_without_extra_scene_authoring_or_resume_generation(tmp_path):
    class CastModel(SemanticModel):
        def call(self, role, context, attempt=0, images=()):
            value, meta = super().call(role, context, attempt, images)
            if role == "bible":
                father = deepcopy(value["characters"][0])
                father.update(id="father", name="Father", immutable_identity="Male human with a square jaw")
                value["characters"].append(father)
            elif role == cinematic.DIRECTOR:
                for scene in value["scenes"]:
                    scene["cast"] = [{"character_id": key, "variant_id": "usual"}
                                     for key in ("herbalist", "mother", "father")]
            elif role == cinematic.SHOTS:
                assert context["reference_composition_policy"] == coherent_cast.POLICY
                for row in value["shots"]:
                    owner = owned_shot()
                    for field in ("scene_caption_en", "character_refs", "conditioning_focus", "text_elements"):
                        row[field] = owner[field]
            return value, meta

    p = source_project(tmp_path, screen_coverage_policy=cinematic.POLICY,
                       reference_composition_policy=coherent_cast.POLICY)
    model, images = CastModel(), VisualImages()
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    scene_assets = [a for key, entry in result["assets"].items() if key.startswith("shot_") for a in entry["attempts"]]
    assert scene_assets
    for asset in scene_assets:
        assert asset["reference_selection"]["conditioned_character_ids"] == ["mother", "herbalist", "father"]
        assert len(asset["reference_hashes"]) == 3 and len(asset["conditioning_reference_ids"]) == 1
        assert "@actor" not in asset["prompt"] and "square jaw" in asset["prompt"]
    assert not any(role.startswith("prompt_compose") and task.get("purpose") == "scene"
                   for role, task, _ in model.calls)
    assert all(len(entry["attempts"]) == 1 for entry in result["assets"].values())
    config_bytes = (p.root / "project.json").read_bytes()
    before = len(model.calls), len(images.calls)
    run(p, model, images)
    assert (len(model.calls), len(images.calls)) == before
    assert (p.root / "project.json").read_bytes() == config_bytes
