"""Large boards and multi-person packed references keep all source data."""

import io
from copy import deepcopy

from PIL import Image
from test_workflow import bible, shot

from story_manhua.conditioning import prompt_references, reference_pack
from story_manhua.engine import source_units, validate_board
from story_manhua.prompt_guard import SCENE_TAIL, finalize
from story_manhua.schemas import validate
from story_manhua.util import digest


def test_storyboard_accepts_over_eighty_shots_and_more_than_four_registered_actors():
    cast = bible()
    template = cast["characters"][0]
    cast["characters"] = [{**deepcopy(template), "id": f"actor_{n}", "name": f"Actor {n}"} for n in range(6)]
    units = source_units("The whole source.")
    base = shot(1)
    ref = base["character_refs"][0]
    base["character_refs"] = [{**ref, "character_id": c["id"], "pose": "Detailed pose " * 1000,
                              "framing_part": "full_body", "face_visible_in_shot": True,
                              "gaze_direction": "toward the table", "hand_interaction": "Hands resting"}
                             for c in cast["characters"]]
    base.update(idea_summary="Complete source-grounded moment", idea_source_quote=units[0]["text"],
                idea_char_start=0, idea_char_end=len(units[0]["text"]), textless_surface_strategy="wordless",
                action="Detailed action " * 1000)
    board = {"shots": [{**deepcopy(base), "idea_index": n} for n in range(1, 82)]}
    validate("storyboard_visual", board)
    validate_board(board["shots"], units, cast)
    assert len(board["shots"]) == 81 and len(board["shots"][-1]["character_refs"]) == 6


def test_prompt_schema_and_finalizer_keep_long_complete_prompts():
    raw = "A source-specific visual description. " * 400
    for role in ("prompt_compose", "prompt_compose_dense", "prompt_compose_visual"):
        assert validate(role, {"prompt": raw})["prompt"] == raw
    result = finalize(raw)
    assert result == raw.strip() + " " + SCENE_TAIL
    assert finalize(result) == result and len(result) > 4000


def test_adaptive_contact_sheet_preserves_every_actor_pixel_and_editor_mapping(tmp_path):
    colors = [(240, n * 20, 10 + n * 20) for n in range(7)]
    refs = []
    for index, color in enumerate(colors):
        path = tmp_path / f"actor_{index}.png"
        Image.new("RGB", (64, 64), color).save(path)
        refs.append({"path": path.name, "metadata": {"sha256": digest(path.read_bytes())}})
    packed, layout = reference_pack(tmp_path, refs)
    assert len(packed) == 1 and len(layout) == 7
    with Image.open(io.BytesIO(packed[0])) as sheet:
        assert sheet.size == (1536, 1536)
        assert [sheet.getpixel(((n % 3) * 512 + 256, (n // 3) * 512 + 256)) for n in range(7)] == colors
    paths, mapping = prompt_references(tmp_path, packed, layout)
    assert paths[0].read_bytes() == packed[0]
    assert [row["source_reference_number"] for row in mapping] == list(range(1, 8))
    assert all(row["prompt_image_number"] == 1 for row in mapping)
