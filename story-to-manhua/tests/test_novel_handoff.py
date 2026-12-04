"""Canonical identity, sentence layouts, one-generation delivery and source integrity."""

import asyncio
from copy import deepcopy
from unittest.mock import patch

import pytest
from test_workflow import Images, Model, bible, shot

from story_manhua.cli import initialize, parser
from story_manhua.engine import Engine, save, source_units
from story_manhua.novel_source import check_cast, load_novel
from story_manhua.shot_policy import check_dense, unit_guidance
from story_manhua.timing import timeline
from story_manhua.util import EngineError, atomic_write, digest, dumps, load_json


def novel(tmp_path):
    root = tmp_path / "novel"
    text = "He lifts the bowl. Mother speaks."
    units = source_units(text)
    characters = {c["id"]: {"id": c["id"], "name": c["name"], "role": "family",
                            "motivation": "protect family", "flaw": "withholds fear", "voice": "gentle", "arc": "learn trust"}
                  for c in bible()["characters"]}
    revision = root / "ssot/revisions/000000-0123456789ab"
    atomic_write(revision / "characters.json", dumps(characters))
    atomic_write(revision / "commit.json", dumps({"files": {"characters.json": digest(dumps(characters))}}))
    pointer = {"revision": revision.name, "manifest_sha256": digest((revision / "commit.json").read_bytes())}
    atomic_write(root / "ssot/CURRENT", dumps(pointer))
    segments = [{"id": "intro", "kind": "intro", "start": 0, "end": units[0]["end"]},
                {"id": "chapter_01", "kind": "chapter", "chapter": 1, "start": units[1]["start"], "end": len(text)}]
    value = {"policy": "storyengine_visual_handoff_v1", "version": 1, "source_revision": pointer,
             "source_sha256": digest(text), "characters": characters, "world": {"title": "Family"},
             "chapter_boundaries": [{"chapter": 0, "characters": {}, "items": {}, "time_mark": "morning"}],
             "source_segments": segments, "state_scope": "Later boundaries are end states.",
             "appearance_scope": "A owns identities; B derives visual designs."}
    atomic_write(root / "output/full_novel_audio.txt", text)
    atomic_write(root / "output/visual_handoff.json", dumps(value))
    atomic_write(root / "output/export.json", dumps({"visual_handoff_sha256": digest(dumps(value))}))
    atomic_write(root / "output/audio_manifest.json", dumps({"policy": "audio_script_3part_v1", "complete": True,
                 "script_complete": True, "audio_text_sha256": digest(text), "segments": segments, "narration_rate": 195}))
    return root, value


class NovelModel(Model):
    def call(self, role, context, attempt=0, images=()):
        if role != "bible_from_novel":
            return super().call(role, context, attempt, images)
        self.calls.append((role, deepcopy(context), list(images)))
        value = bible()
        for character in value["characters"]:
            character.update(source_character_id=character["id"], drawable=True, not_drawn_reason="",
                             appearance_sources=[{"source_start": 1, "source_end": 2, "detail": "Fixture source appearance"}],
                             design_choices=["Teal robe is an unspecified production choice."])
        return value, {"fixture": True}


def illustration(tmp_path, source):
    args = parser().parse_args(["init", "--project", str(tmp_path / "visual"), "--novel-project", str(source), "--shot-policy", "sentence_idea_v1", "--target-seconds-per-shot", "4"])
    with patch("story_manhua.cli.read_settings", return_value={}):
        project = initialize(args)
    # This suite pins the 2.0 contract to exercise backward-compatible resume.
    # New 2.1 orchestration/visibility is covered in test_visual_v21.py.
    config, _, state = project.read()
    config.pop("visual_beat_policy")
    config.pop("conditioning_policy")
    config.pop("workflow_policy")
    save(project.root / "project.json", config)
    state["config_sha256"] = digest(dumps(config))
    save(project.root / "state.json", state)
    return project


def test_A_cast_becomes_white_character_references_then_sentence_images_once(tmp_path):
    source, canonical = novel(tmp_path)
    source_before = {p.relative_to(source): digest(p.read_bytes()) for p in source.rglob("*") if p.is_file()}
    project, images, model = illustration(tmp_path, source), Images(), NovelModel()
    config, _, _ = project.read()
    assert config["image_backend"]["model"] == "moss"
    state = asyncio.run(Engine(project, images, model, progress=lambda _: None).run())
    assert state["phase"] == "COMPLETED_UNREVIEWED"
    received = next(c for r, c, _ in model.calls if r == "bible_from_novel")
    assert received["novel_canon"]["characters"] == canonical["characters"]
    assert load_json(project.root / "output/source_character_profile.json")["characters"] == canonical["characters"]
    portraits = [c for r, c, _ in model.calls if r == "prompt_compose_dense" and c["purpose"] == "character_reference"]
    assert len(portraits) == 2
    assert all(c["image_spec"] == {"width": 1024, "height": 1536} for c in portraits)
    assert all("WHITE background" in c["full_prompt"] for c in portraits)
    board = next(c for r, c, _ in model.calls if r == "storyboard_dense")
    assert [u["target_seconds_per_shot"] for u in board["unit_visual_guidance"]] == [2.5, 4.0]
    output = load_json(project.root / "output/video_manifest.json")
    assert [f["source_start"] for f in output["frames"]] == [1, 1, 2]
    assert all(f["source_start"] == f["source_end"] for f in output["frames"])
    assert [f["idea_index"] for f in output["frames"]] == [1, 2, 1]
    assert len(images.calls) == 5 and all(len(f["candidates"]) == 1 for f in output["frames"])
    counts = len(images.calls), len(model.calls)
    asyncio.run(Engine(project, images, model, progress=lambda _: None).run())
    assert counts == (len(images.calls), len(model.calls))
    assert source_before == {p.relative_to(source): digest(p.read_bytes()) for p in source.rglob("*") if p.is_file()}


@pytest.mark.parametrize("change", ["source", "pointer", "cast"])
def test_stale_or_changed_A_handoff_is_rejected_before_image_work(tmp_path, change):
    source, value = novel(tmp_path)
    raw = (source / "output/full_novel_audio.txt").read_bytes()
    if change == "source":
        raw += b"Changed words."
    elif change == "pointer":
        pointer = deepcopy(value["source_revision"])
        pointer["revision"] = "000001-0123456789ab"
        atomic_write(source / "ssot/CURRENT", dumps(pointer))
    else:
        value["characters"]["mother"]["role"] = "another identity"
        atomic_write(source / "output/visual_handoff.json", dumps(value))
        atomic_write(source / "output/export.json", dumps({"visual_handoff_sha256": digest(dumps(value))}))
    with pytest.raises(EngineError):
        load_novel(source, raw)


def test_visual_AI_cannot_rename_canon_or_draw_a_bodiless_voice_as_a_person(tmp_path):
    _, value = novel(tmp_path)
    visual, _ = NovelModel().call("bible_from_novel", {})
    units = source_units("He lifts the bowl. Mother speaks.")
    check_cast(visual, value, units)
    visual["characters"][0]["name"] = "Another name"
    with pytest.raises(EngineError):
        check_cast(visual, value, units)
    visual["characters"][0]["name"] = value["characters"]["herbalist"]["name"]
    visual["characters"][0]["drawable"] = False
    visual["characters"][0]["variants"] = []
    check_cast(visual, value, units)


def test_dense_layout_does_not_merge_sentences_and_multi_idea_audio_is_not_repeated():
    merged = {**shot(1, 2), "idea_index": 1, "idea_summary": "Two sentences"}
    with pytest.raises(EngineError):
        check_dense([merged])
    shots = [{**shot(1), "idea_index": 1}, {**shot(1), "idea_index": 2}, {**shot(2), "idea_index": 1}]
    check_dense(shots)
    units = source_units("He lifts the bowl. Mother speaks.")
    audio = {"units": [{"source_unit": 1, "start_seconds": 0, "end_seconds": 4},
                       {"source_unit": 2, "start_seconds": 4, "end_seconds": 6}], "duration_seconds": 6}
    clips = timeline(units, shots, 195, audio)
    assert sum(c["duration_seconds"] for c in clips) == 6
    guidance = unit_guidance(units, {"source_segments": [{"kind": "intro", "start": 0, "end": 18}],
                                   "target_seconds_per_shot": 4, "intro_seconds_per_shot": 2.5, "narration_rate": 195})
    assert guidance[0]["segment_kind"] == "intro"


def test_uncertain_A_item_custody_reaches_visual_agent_without_inventing_cast(tmp_path):
    source, canonical = novel(tmp_path)
    uncertainty = {"kind": "unresolved_item_holder", "item_id": "bowl", "reported_id": "unresolved_keeper"}
    canonical.update(state_uncertainties=[uncertainty], item_custody_scope="Holder uncertainty is not legal ownership.")
    atomic_write(source / "output/visual_handoff.json", dumps(canonical))
    atomic_write(source / "output/export.json", dumps({"visual_handoff_sha256": digest(dumps(canonical))}))
    target, model, images = illustration(tmp_path, source), NovelModel(), Images()
    result = asyncio.run(Engine(target, images, model, progress=lambda _: None).run())
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    context = next(c for r, c, _ in model.calls if r == "bible_from_novel")["novel_canon"]
    assert context["state_uncertainties"] == [uncertainty]
    assert set(context["characters"]) == set(canonical["characters"])
    assert "unresolved_keeper" not in {c["id"] for c in result["bible"]["characters"]}
