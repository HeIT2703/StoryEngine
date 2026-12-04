"""Semantic ranges retain narration, source identity, timing and single-pass assets."""

from copy import deepcopy

import pytest
from test_pipeline_v3 import PipelineModel, run, target
from test_visual_v21 import VisualImages
from test_workflow import bible

from story_manhua.cli import initialize, parser
from story_manhua.engine import save, source_units, validate_board
from story_manhua.model_routing import DEFAULT_PROFILE, role_settings
from story_manhua.pipeline import drawing_prompt, expand_shots
from story_manhua.prompt_guard import finalize
from story_manhua.schemas import validate
from story_manhua.semantic_shots import POLICY, ROLE, check_layout
from story_manhua.shot_policy import unit_guidance
from story_manhua.timing import timeline
from story_manhua.util import EngineError, digest, dumps, load_json


class SemanticModel(PipelineModel):
    def call(self, role, context, attempt=0, images=()):
        from story_manhua import cinematic, visible_scene

        if role == visible_scene.SHOTS:
            value, meta = self.call(cinematic.SHOTS, context, attempt, images)
            for shot in value["shots"]:
                shot.update(scene_subject="people_scene", anonymous_visible_count=0)
                if "@actor(" not in shot["scene_caption_en"]:
                    key = shot["character_refs"][0]["character_id"]
                    shot["scene_caption_en"] = f"@actor({key}) " + shot["scene_caption_en"]
            self.calls[-1] = role, self.calls[-1][1], self.calls[-1][2]
            return value, {**meta, "role": role}

        if role in cinematic.ROLE_MAP.values():
            legacy = next(old for old, new in cinematic.ROLE_MAP.items() if new == role)
            value, meta = self.call(legacy, context, attempt, images)
            if role == cinematic.DIRECTOR:
                for scene in value["scenes"]:
                    scene["screen_moments"] = []
            elif role == cinematic.REVIEW:
                value["screen_readback"] = {"opening_impact": "Fixture hook", "opening_rhythm": "Fixture views",
                    "main_story_transitions": "Fixture continuous scene", "remaining_risks": []}
            elif role == cinematic.SHOTS:
                for shot in value["shots"]:
                    shot["scene_caption_en"] = shot.pop("prompt")
                    shot.update(screen_moment_ids=[], frozen_instant_en="The herbalist studies the bowl.",
                                viewer_takeaway_en="The bowl matters.", hold_rationale="One unchanged moment.",
                                editing_cue={"motion": "none", "transition": "cut", "visual_effect": "none", "sound_effect": "none"})
            self.calls[-1] = role, self.calls[-1][1], self.calls[-1][2]
            return value, {**meta, "role": role}
        if role == "scene_director_v5":
            value, meta = self.call("scene_director_v4", context, attempt, images)
            for scene in value["scenes"]:
                scene.update(referenced_entities=[], boundary_evidence="Fixture continuous present scene", opening_cuts=[])
                scene["state_updates"] = scene.pop("entry_state") + scene.pop("events")
            _, data, attached = self.calls[-1]
            self.calls[-1] = role, data, attached
            return value, {**meta, "role": role}
        if role == "scene_plan_review_v1":
            self.calls.append((role, deepcopy(context), list(images)))
            return {"decision": "KEEP", "reason": "Fixture source verification", "evidence_source_units": [],
                    "replacements": []}, {"role": role}
        if role == "scene_shots_v6":
            value, meta = self.call(ROLE, context, attempt, images)
            for shot in value["shots"]:
                for field in ("scene_id", "idea_source_quote", "idea_index"):
                    shot.pop(field)
                shot.update(prompt_format="caption", layout_items=[], opening_cut_ids=[], conditioning_focus=[])
            value["plan_challenges"] = []
            _, data, attached = self.calls[-1]
            self.calls[-1] = role, data, attached
            return value, {**meta, "role": role}
        if role == "scene_director_v4":
            value, meta = super().call("scene_director_v3", context, attempt, images)
            for scene in value["scenes"]:
                scene.update(emotional_direction="Focused, source-faithful concern",
                             visual_focus_strategy="Anchor on the protagonist and the bowl")
            _, data, attached = self.calls[-1]
            self.calls[-1] = role, data, attached
            return value, {**meta, "role": role}
        if role != ROLE:
            return super().call(role, context, attempt, images)
        self.calls.append((role, deepcopy(context), list(images)))
        units = context["source_units"]
        scene = context["scene_contracts"][0]
        value = {"shots": [row(units[0]["id"], units[-1]["id"], units[0]["text"], scene["scene_id"])]}
        return value, {"role": role, "usage": {"input_tokens": 20, "output_tokens": 10}}


def row(first=1, last=1, quote="He lifts the bowl.", scene="fixture_scene"):
    return {"scene_id": scene, "source_start": first, "source_end": last,
            "idea_source_quote": quote, "idea_index": 1, "shot_role": "reaction",
            "action": "The herbalist considers the bowl", "camera": "Close view", "cut_reason": "Hold this coherent thought",
            "duration_weight": 1, "character_refs": [{"character_id": "herbalist", "variant_id": "usual",
                "framing_part": "upper_body_bust", "face_visible_in_shot": True}],
            "prop_ids": [], "continuity_updates": [], "directing_request_ids": [],
            "prompt": "The herbalist looks at the bowl with a strained brow and trembling lip; a clear source-supported window says \"ĐÃ KÍCH HOẠT\".",
            "depicted_source_unit": first, "grouping_reason": "One thought with compatible consecutive descriptions",
            "representation": "system_interface", "performance_direction": "Heightened source-appropriate uncertainty",
            "text_elements": [{"text": "ĐÃ KÍCH HOẠT", "placement": "in the system window", "purpose": "activation notice"}]}


def plan(units):
    return {"scenes": [{"scene_id": "fixture_scene", "timeline_id": "present", "source_start": units[0]["id"],
                        "source_end": units[-1]["id"], "location_id": "kitchen",
                        "cast": [{"character_id": "herbalist", "variant_id": "usual"}], "prop_ids": [],
                        "entry_state": [], "events": [],
                        "visual_setup": "OFFSCREEN_FUTURE_PERSON arrives later, not in this image."}]}


def config():
    return {"shot_policy": POLICY, "target_seconds_per_shot": 8, "narration_rate": 195}


def project(tmp_path, text="He lifts the bowl. He looks down. He pauses. He holds his breath."):
    p = target(tmp_path, text=text)
    c, _, s = p.read()
    c["shot_policy"] = POLICY
    c["batch_units"] = 2
    save(p.root / "project.json", c)
    s["config_sha256"] = digest(dumps(c))
    save(p.root / "state.json", s)
    return p


def test_a_group_can_cover_several_sentences_without_losing_quotes_or_narration():
    units = source_units("He lifts the bowl. He looks down.")
    value = {"shots": [row(1, 2, units[0]["text"])]}
    assert validate(ROLE, value) == value
    shots = expand_shots(value, plan(units), units, config(), bible())
    assert len(shots) == 1 and shots[0]["source_end"] == 2
    assert shots[0]["idea_char_start"] == 0
    assert units[0]["text"][shots[0]["idea_char_start"]:shots[0]["idea_char_end"]] == value["shots"][0]["idea_source_quote"]
    clips = timeline(units, shots, 195, semantic=True)
    assert len(clips) == 1 and clips[0]["source_units"] == [1, 2]
    assert clips[0]["duration_seconds"] == pytest.approx(sum(len(u["text"].split()) for u in units) / 195 * 60)


@pytest.mark.parametrize("case", ["partial_overlap", "wrong_view", "future_instant"])
def test_range_structure_never_guesses_or_silently_relinks(case):
    first, second = row(1, 2), row(3, 3)
    if case == "partial_overlap":
        second.update(source_start=2, source_end=3, depicted_source_unit=2)
    elif case == "wrong_view":
        second["idea_index"] = 2
    else:
        first["depicted_source_unit"] = 3
    with pytest.raises(EngineError):
        check_layout([first, second])


def test_a_group_cannot_cross_scene_or_timeline_boundaries():
    units = source_units("He lifts the bowl. He looks down.")
    scenes = plan(units)
    second = deepcopy(scenes["scenes"][0])
    scenes["scenes"][0]["source_end"] = 1
    second.update(scene_id="later", source_start=2, timeline_id="past")
    scenes["scenes"].append(second)
    with pytest.raises(EngineError, match="cannot cross"):
        expand_shots({"shots": [row(1, 2)]}, scenes, units, config(), bible())


def test_opening_timing_hint_does_not_force_extra_images():
    units = source_units("He lifts the bowl and sees his own exhausted eyes reflected in the water.")
    c = {**config(), "source_segments": [{"kind": "intro", "start": 0, "end": units[-1]["end"]}],
         "intro_seconds_per_shot": 1}
    assert "suggested_shots" not in unit_guidance(units, c)[0]
    assert len(expand_shots({"shots": [row(1, 1, units[0]["text"])]}, plan(units), units, c, bible())) == 1


def test_a_group_cannot_join_two_different_chapters_even_in_the_same_location():
    units = source_units("He lifts the bowl. He looks down.")
    c = {**config(), "source_segments": [{"kind": "chapter", "id": "chapter_01", "start": 0, "end": units[0]["end"]},
                                         {"kind": "chapter", "id": "chapter_02", "start": units[1]["start"], "end": units[1]["end"]}]}
    with pytest.raises(EngineError, match="segment boundaries"):
        expand_shots({"shots": [row(1, 2)]}, plan(units), units, c, bible())


def test_text_and_current_frame_survive_prompt_assembly_without_offscreen_context():
    units = source_units("He lifts the bowl.")
    shot = expand_shots({"shots": [row()]}, plan(units), units, config(), bible())[0]
    b = bible()
    prompt = drawing_prompt(shot, [], b["locations"][0], [], b, config())
    final = finalize(prompt, allow_text=True)
    assert "ĐÃ KÍCH HOẠT" in final
    assert "OFFSCREEN_FUTURE_PERSON" not in final
    assert "surfaces are blank" not in final and "Typography, captions" not in final
    assert "trembling lip" in final
    portrait = finalize("One character", portrait=True, allow_text=True)
    assert "without labels, lettering" in portrait


def test_multiple_views_of_a_group_play_once_across_its_whole_narration():
    units = source_units("He lifts the bowl. He looks down.")
    shots = [row(1, 2), {**row(1, 2), "idea_index": 2}]
    audio = {"units": [{"source_unit": 1, "start_seconds": 0, "end_seconds": 4},
                       {"source_unit": 2, "start_seconds": 5, "end_seconds": 10}], "duration_seconds": 12}
    clips = timeline(units, shots, 195, audio, semantic=True)
    assert [c["shot"] for c in clips] == [1, 2, 2]
    assert [(c["start_seconds"], c["end_seconds"]) for c in clips] == [(0, 5), (5, 10), (10, 12)]
    assert sum(c["duration_seconds"] for c in clips) == 12


def test_whole_pipeline_exports_grouped_frames_real_prompts_html_and_reuses_assets(tmp_path):
    p, m, images = project(tmp_path), SemanticModel(), VisualImages()
    result = run(p, m, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    manifest = load_json(p.root / "output/video_manifest.json")
    assert manifest["all_source_units_planned"] and len(manifest["frames"]) == 2
    assert [c["source_units"] for c in manifest["clips"]] == [[1, 2], [3, 4]]
    assert [f["representation"] for f in manifest["frames"]] == ["system_interface"] * 2
    page = (p.root / "output/manual_review.html").read_text(encoding="utf-8")
    assert "He lifts the bowl. He looks down." in page and "He pauses. He holds his breath." in page
    assert "ĐÃ KÍCH HOẠT" in page and "Prompt MOSS" in page
    before = len(m.calls), len(images.calls), (p.root / "project.json").read_bytes()
    run(p, m, images)
    assert before == (len(m.calls), len(images.calls), (p.root / "project.json").read_bytes())
    assert not any("review" in role for role, _, _ in m.calls)
    assert all(len(e["attempts"]) == 1 for e in p.read()[2]["assets"].values())


def test_sample_uses_semantic_workers_and_never_falls_back_to_legacy_storyboarding(tmp_path):
    p, m, images = project(tmp_path), SemanticModel(), VisualImages()
    run(p, m, images, max_shots=1)
    roles = [role for role, _, _ in m.calls]
    assert ROLE in roles and not any(role.startswith("storyboard") for role in roles)


def test_new_cli_defaults_and_model_routing_are_explicit(tmp_path):
    from unittest.mock import patch

    from story_manhua.moss_prompt import POLICY as MOSS_POLICY

    source = tmp_path / "source.txt"
    source.write_text("He waits.", encoding="utf-8")
    args = parser().parse_args(["init", "--project", str(tmp_path / "p"), "--story-file", str(source)])
    with patch("story_manhua.cli.read_settings", return_value={}):
        p = initialize(args)
    c = p.read()[0]
    assert c["shot_policy"] == POLICY and c["batch_units"] == 24 and c["target_seconds_per_shot"] == 8
    assert c["drawing_prompt_policy"] == MOSS_POLICY
    settings = role_settings({"model": "strong", "effort": "medium", "text_model_profile": DEFAULT_PROFILE}, ROLE)
    assert settings["model"] == "gpt-6.1-sol" and settings["effort"] == "medium"


def test_invalid_huge_source_range_is_rejected_without_materializing_it():
    units = source_units("He lifts the bowl.")
    shot = {**row(1, 10**12), "location_id": "kitchen"}
    with pytest.raises(EngineError, match="outside"):
        validate_board([shot], units, bible())


def test_new_semantic_pipeline_receives_A_people_and_keeps_the_A_source_unchanged(tmp_path):
    from unittest.mock import patch

    from design_fixtures import DesignMixin
    from test_novel_handoff import NovelModel, novel

    from story_manhua.moss_prompt import ROLE as MOSS_ROLE

    class NovelSemanticModel(DesignMixin, SemanticModel):
        def call(self, role, context, attempt=0, images=()):
            if role == "bible_from_novel":
                return NovelModel.call(self, role, context, attempt, images)
            if role == "scene_shots_v7" and context.get("reference_composition_policy") == "coherent_cast_caption_v2":
                value, meta = super().call(role, context, attempt, images)
                for shot in value["shots"]:
                    actor = shot["character_refs"][0]["character_id"]
                    shot["scene_caption_en"] = f"@actor({actor}) " + shot["scene_caption_en"]
                return value, meta
            if role == MOSS_ROLE:
                value, meta = super().call(ROLE, context, attempt, images)
                for shot in value["shots"]:
                    shot.update(prompt_format="caption", layout_items=[])
                _, data, attached = self.calls[-1]
                self.calls[-1] = role, data, attached
                return value, {**meta, "role": role}
            return super().call(role, context, attempt, images)

    source, canonical = novel(tmp_path)
    original = {p: p.read_bytes() for p in source.rglob("*") if p.is_file()}
    args = parser().parse_args(["init", "--project", str(tmp_path / "visual"), "--novel-project", str(source)])
    with patch("story_manhua.cli.read_settings", return_value={}):
        p = initialize(args)
    model = NovelSemanticModel()
    assert p.read()[0]["screen_coverage_policy"] == "cinematic_readability_v1"
    run(p, model, VisualImages())
    context = next(c for role, c, _ in model.calls if role == "scene_director_v6")
    assert context["source_character_profiles"] == canonical["characters"]
    worker = next(c for role, c, _ in model.calls if role == "scene_shots_v8")
    assert worker["scene_contracts"][0]["emotional_direction"] == "Focused, source-faithful concern"
    assert all(path.read_bytes() == raw for path, raw in original.items())
