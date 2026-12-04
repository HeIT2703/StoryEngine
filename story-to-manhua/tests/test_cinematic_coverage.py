"""Visible-state contracts prevent silent grouping loss without content/time ceilings."""

import asyncio
from copy import deepcopy

import pytest
from test_pipeline_v3 import run
from test_semantic_shots import SemanticModel
from test_source_contracts import scene_plan, settings, shot, source_project
from test_visual_v21 import VisualImages
from test_workflow import bible

from story_manhua import cinematic
from story_manhua.engine import Engine, source_units
from story_manhua.model_routing import DEFAULT_PROFILE, role_settings
from story_manhua.moss_prompt import compile_prompt
from story_manhua.pipeline import check_plan
from story_manhua.schemas import validate
from story_manhua.shot_policy import unit_guidance
from story_manhua.source_contracts import compile_shots
from story_manhua.timing import timeline
from story_manhua.util import EngineError, load_json


def config():
    return {**settings(), "screen_coverage_policy": cinematic.POLICY}


def moment(identifier, unit):
    return {"moment_id": identifier, "source_unit": unit,
            "frozen_instant_en": "The herbalist recoils, gripping a strained wrist.",
            "viewer_takeaway_en": "The power has a painful cost."}


def plan(units, moments=()):
    value = scene_plan(units)
    value["scenes"][0]["screen_moments"] = list(deepcopy(moments))
    return value


def frame(first, last, moment_id=None, *, anchor=None):
    value = shot(first, last)
    value["scene_caption_en"] = value.pop("prompt")
    value.update(screen_moment_ids=[moment_id] if moment_id else [],
                 frozen_instant_en="The herbalist grips a wrist, brow pinched with pain.",
                 viewer_takeaway_en="The herbalist feels the immediate cost.",
                 hold_rationale="The covered lines describe this same painful reaction.",
                 editing_cue={"motion": "push_in", "transition": "cut", "visual_effect": "none", "sound_effect": "none"})
    value["depicted_source_unit"] = anchor or first
    return value


def compile_frames(rows, units, moments=()):
    return compile_shots({"shots": rows, "plan_challenges": []}, plan(units, moments), units, config(), bible())


def test_one_sentence_can_need_two_distinct_states_and_two_images():
    units = source_units("His wrist recoils from the array, and he chooses to sacrifice blood.")
    moments = [moment("backlash", 1), moment("sacrifice", 1)]
    merged = frame(1, 1)
    merged["screen_moment_ids"] = ["backlash", "sacrifice"]
    with pytest.raises(EngineError, match="separate frozen"):
        compile_frames([merged], units, moments)
    result = compile_frames([frame(1, 1, "backlash"), frame(1, 1, "sacrifice")], units, moments)
    validate(cinematic.SHOTS, {"shots": [frame(1, 1, "backlash")], "plan_challenges": []})
    clips = timeline(units, result, 195, semantic=True)
    assert len(clips) == 2
    assert sum(c["duration_seconds"] for c in clips) == pytest.approx(len(units[0]["text"].split()) * 60 / 195)
    assert result[0]["idea_index"] == 1 and result[1]["idea_index"] == 2


@pytest.mark.parametrize("case", ["missing", "wrong_anchor", "duplicate", "reversed"])
def test_planned_moments_cannot_be_lost_moved_duplicated_or_reversed(case):
    units = source_units("The searchers enter. The father is seized. The child restrains himself.")
    moments = [moment("raid", 1), moment("seized", 2), moment("restraint", 3)]
    rows = [frame(1, 3, m["moment_id"], anchor=m["source_unit"]) for m in moments]
    if case == "missing":
        rows[1]["screen_moment_ids"] = []
    elif case == "wrong_anchor":
        rows[1]["depicted_source_unit"] = 1
    elif case == "duplicate":
        rows[1]["screen_moment_ids"] = ["raid"]
        rows[1]["depicted_source_unit"] = 1
    else:
        rows.reverse()
    with pytest.raises(EngineError):
        compile_frames(rows, units, moments)


def test_a_long_unchanged_conversation_still_uses_one_frame_without_truncating_prompt():
    units = source_units("Mother explains the same precautions at the table. " * 40)
    raw = frame(1, len(units))
    raw["scene_caption_en"] = "The herbalist listens across the dinner table. " * 180
    result = compile_frames([raw], units)
    assert len(result) == 1 and result[0]["source_end"] == len(units)
    assert result[0]["draw_prompt"] == raw["scene_caption_en"]
    assert len(compile_prompt(result[0], config())) > len(raw["scene_caption_en"])


def test_different_sentence_moments_follow_spoken_anchors_instead_of_equal_group_slices():
    units = source_units("He recoils. He chooses the costly response and explains the reason for a long time.")
    moments = [moment("recoil", 1), moment("choice", 2)]
    shots = compile_frames([frame(1, 2, "recoil", anchor=1), frame(1, 2, "choice", anchor=2)], units, moments)
    audio = {"duration_seconds": 22, "units": [{"source_unit": 1, "start_seconds": 0, "end_seconds": 2},
                       {"source_unit": 2, "start_seconds": 2, "end_seconds": 22}]}
    clips = timeline(units, shots, 195, audio, semantic=True)
    assert [(c["shot"], c["start_seconds"], c["end_seconds"]) for c in clips] == [(1, 0, 2), (2, 2, 22)]
    assert sum(c["duration_seconds"] for c in clips) == 22


def test_extra_views_cannot_reverse_source_time_inside_a_shared_group():
    units = source_units("He waits. He reacts.")
    rows = [frame(1, 2, anchor=2), frame(1, 2, anchor=1)]
    with pytest.raises(EngineError, match="source anchors"):
        compile_frames(rows, units)


def test_screen_plan_checks_anchors_without_inventing_semantic_moments():
    units = source_units("The pin releases. The water surges.")
    empty = plan(units)
    check_plan(empty, units, bible())  # Only the AI can say whether this plan is adequate.
    bad = plan(units, [moment("water", 3)])
    with pytest.raises(EngineError, match="anchors"):
        check_plan(bad, units, bible())
    valid = plan(units, [moment("pin", 1), moment("water", 2)])
    check_plan(valid, units, bible())
    assert empty["scenes"][0]["screen_moments"] == []


def test_row_patch_v3_splits_an_invalid_multi_moment_frame_and_preserves_source(tmp_path):
    units = source_units("The wrist recoils. He chooses the costly response.")
    moments = [moment("recoil", 1), moment("choice", 2)]
    merged = frame(1, 2)
    merged["screen_moment_ids"] = ["recoil", "choice"]
    p = source_project(tmp_path, screen_coverage_policy=cinematic.POLICY)

    class Model:
        calls = []

        def call(self, role, context, images=()):
            self.calls.append(role)
            if role == cinematic.SHOTS:
                return {"shots": [merged], "plan_challenges": []}, {"role": role}
            assert role == cinematic.PATCH and context["shot_indices"] == [0]
            return {"replacements": [{"shot_index": 0, "shots": [frame(1, 1, "recoil"), frame(2, 2, "choice")]}],
                    "plan_challenges": []}, {"role": role}

    model = Model()
    engine = Engine(p, object(), model)
    engine.config, engine.source, engine.state = p.read()

    def check(value):
        return compile_shots(value, plan(units, moments), units, config(), bible())
    packet = {"batch_id": "raid", "plan_sha256": "test", "source_units": units}
    value, _ = asyncio.run(engine.chat(cinematic.SHOTS, packet, checker=check))
    assert len(value["shots"]) == 2 and model.calls == [cinematic.SHOTS, cinematic.PATCH]
    before = list(model.calls)
    asyncio.run(engine.chat(cinematic.SHOTS, packet, checker=check))
    assert model.calls == before  # An accepted repair is durably reused.


def test_existing_plan_review_receives_concrete_opening_rhythm_not_a_time_gate(tmp_path):
    from story_manhua.source_contracts import resolve

    units = source_units("She wakes in alarm. She sees her family. She recognizes the threat. She makes a choice.")
    p = source_project(tmp_path, screen_coverage_policy=cinematic.POLICY,
                       source_segments=[{"id": "intro", "kind": "intro", "start": 0, "end": units[-1]["end"]}])
    scene = plan(units)
    scene["scenes"][0]["opening_cuts"] = [{"cut_id": f"view_{u['id']}", "source_unit": u["id"],
        "camera": "Close view", "emotional_focus": "Concern", "purpose": "Show the decision"} for u in units]

    class Editor:
        def call(self, role, context, images=()):
            assert role == cinematic.REVIEW
            expected = cinematic.plan_rhythm(scene, unit_guidance(units, engine.config))
            assert context["rhythm_diagnostics"] == expected
            return {"decision": "KEEP", "reason": "Agent fixture keeps its quiet source-supported hook",
                    "evidence_source_units": [], "replacements": [], "screen_readback": {
                        "opening_impact": "A personal choice", "opening_rhythm": "A deliberate quiet hook",
                        "main_story_transitions": "Not in this excerpt", "remaining_risks": ["Needs human image review"]}}, {}

    engine = Engine(p, object(), Editor())
    engine.config, engine.source, engine.state = p.read()
    engine.state.update(bible=bible(), scene_plan=scene)
    asyncio.run(resolve(engine, units, {"mode": "preflight"}, preflight=True))
    assert engine.state["scene_plan_review"]["screen_readback"]["remaining_risks"]


def test_new_roles_route_workers_to_sol_medium_and_retain_base_editor():
    runtime = {"model": "gpt-5.6-terra", "effort": "xhigh", "text_model_profile": DEFAULT_PROFILE,
               "effort_policy": "roles_v1"}
    assert role_settings(runtime, cinematic.SHOTS)["model"] == "gpt-6.1-sol"
    assert role_settings(runtime, cinematic.PATCH)["effort"] == "medium"
    assert role_settings(runtime, cinematic.REVIEW)["model"] == "gpt-5.6-terra"


def test_cinematic_pipeline_exports_instant_cues_rhythm_and_resumes_without_extra_generation(tmp_path):
    class Model(SemanticModel):
        def call(self, role, context, attempt=0, images=()):
            if role == cinematic.DIRECTOR:
                value, meta = super().call("scene_director_v5", context, attempt, images)
                for scene in value["scenes"]:
                    scene["screen_moments"] = [moment("important_action", scene["source_start"])]
            elif role == cinematic.REVIEW:
                value, meta = super().call("scene_plan_review_v1", context, attempt, images)
                value["screen_readback"] = {"opening_impact": "Not present", "opening_rhythm": "Not present",
                    "main_story_transitions": "The bowl is lifted", "remaining_risks": []}
            elif role == cinematic.SHOTS:
                first, last = context["source_units"][0]["id"], context["source_units"][-1]["id"]
                self.calls.append((role, deepcopy(context), list(images)))
                moments = context["scene_contracts"][0]["screen_moments"]
                identifier = moments[0]["moment_id"] if moments else None
                return {"shots": [frame(first, last, identifier)], "plan_challenges": []}, {"role": role}
            else:
                return super().call(role, context, attempt, images)
            self.calls[-1] = role, self.calls[-1][1], self.calls[-1][2]
            return value, {**meta, "role": role}

    p = source_project(tmp_path, screen_coverage_policy=cinematic.POLICY)
    model, images = Model(), VisualImages()
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    manifest = load_json(p.root / "output/video_manifest.json")
    first = manifest["frames"][0]
    assert first["screen_moment_ids"] == ["important_action"]
    assert first["editing_cue"]["motion"] == "push_in"
    assert first["screen_anchor_character_start"] == 0 and first["screen_duration_weight"] == 1
    assert first["candidates"][0]["prompt"].startswith("One continuous full-color anime scene. Freeze this instant:")
    assert manifest["screen_coverage"]["image_content_verified"] is False
    assert (p.root / "output/screen_coverage_report.json").exists()
    page = (p.root / "output/manual_review.html").read_text(encoding="utf-8")
    assert "viewer_takeaway_en" in page and "hold_rationale" in page
    before = len(model.calls), len(images.calls), p.read()[2]["boards"]
    run(p, model, images)
    assert (len(model.calls), len(images.calls), p.read()[2]["boards"]) == before
