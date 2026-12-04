"""AI-owned screen moments; structural coverage and nonblocking rhythm diagnostics."""

from collections import Counter
from copy import deepcopy

from .coherent_cast import AUTHORING as COHERENT_CAST_AUTHORING
from .util import EngineError

POLICY = "cinematic_readability_v1"
DIRECTOR = "scene_director_v6"
SHOTS = "scene_shots_v7"
PATCH = "scene_shot_patch_v3"
REVIEW = "scene_plan_review_v2"
ROLE_MAP = {"scene_director_v5": DIRECTOR, "scene_shots_v6": SHOTS,
            "scene_shot_patch_v2": PATCH, "scene_plan_review_v1": REVIEW}


def enabled(config):
    return config.get("screen_coverage_policy") == POLICY


def role(config, legacy):
    from . import visible_scene

    selected = ROLE_MAP.get(legacy, legacy) if enabled(config) else legacy
    if visible_scene.enabled(config):
        return {SHOTS: visible_scene.SHOTS, PATCH: visible_scene.PATCH}.get(selected, selected)
    return selected


def schemas(legacy, obj, text, items, identifier):
    """Separate roles leave stored legacy tasks, schemas and repair journals intact."""
    result = {new: deepcopy(legacy[old]) for old, new in ROLE_MAP.items()}
    moment = obj(moment_id=identifier, source_unit={"type": "integer", "minimum": 1},
                 frozen_instant_en=text(None), viewer_takeaway_en=text(None))

    def scene_fields(scene):
        scene["properties"]["screen_moments"] = items(moment, None)
        scene["required"].append("screen_moments")

    scene_fields(result[DIRECTOR]["properties"]["scenes"]["items"])
    scene_fields(result[REVIEW]["properties"]["replacements"]["items"]["properties"]["scenes"]["items"])
    result[REVIEW]["properties"]["screen_readback"] = obj(
        opening_impact=text(None), opening_rhythm=text(None),
        main_story_transitions=text(None), remaining_risks=items(text(None), None))
    result[REVIEW]["required"].append("screen_readback")

    def shot_fields(shot):
        shot["properties"].pop("prompt")
        shot["properties"].update(
            scene_caption_en=text(None), screen_moment_ids=items(identifier, None),
            frozen_instant_en=text(None), viewer_takeaway_en=text(None), hold_rationale=text(None),
            editing_cue=obj(motion=text(None), transition=text(None), visual_effect=text(None),
                            sound_effect=text(None)),
        )
        shot["required"] = list(shot["properties"])

    shot_fields(result[SHOTS]["properties"]["shots"]["items"])
    shot_fields(result[PATCH]["properties"]["replacements"]["items"]["properties"]["shots"]["items"])
    from .visible_scene import schemas as visible_schemas

    result.update(visible_schemas(result, obj, text, items))
    return result


def check_scene(scene):
    """Validate declared IDs and source anchors, never infer a story's missing beats."""
    seen, previous = set(), scene["source_start"]
    for moment in scene.get("screen_moments", []):
        anchor = moment["source_unit"]
        if (moment["moment_id"] in seen or type(anchor) is not int
                or not previous <= anchor <= scene["source_end"]):
            raise EngineError("MODEL_SCHEMA", "Screen moments need unique IDs and ordered anchors inside their scene",
                              {"scene_id": scene["scene_id"], "moment": moment})
        seen.add(moment["moment_id"])
        previous = anchor


def check_shots(shots, plan, batch):
    """One frame per AI-declared distinct moment; compatible narration may share it."""
    allowed = {u["id"] for u in batch}
    expected = [(s["scene_id"], m["moment_id"]) for s in plan["scenes"]
                for m in s.get("screen_moments", []) if m["source_unit"] in allowed]
    anchors = {(s["scene_id"], m["moment_id"]): m["source_unit"]
               for s in plan["scenes"] for m in s.get("screen_moments", [])}
    actual, previous_range, previous_anchor = [], None, 0
    for index, shot in enumerate(shots):
        if shot.get("prompt_format") == "layout":
            from .actor_regions import check as check_actor_regions

            try:
                check_actor_regions(shot)
            except EngineError as error:
                error.details = {**(error.details or {}), "shot_index": index}
                raise
        source_range = shot["source_start"], shot["source_end"]
        if source_range == previous_range and shot["depicted_source_unit"] < previous_anchor:
            raise EngineError("MODEL_SCHEMA", "Views sharing narration must follow their source anchors",
                              {"shot_index": index, "source_range": source_range})
        previous_range, previous_anchor = source_range, shot["depicted_source_unit"]
        ids = shot["screen_moment_ids"]
        if len(ids) > 1:
            raise EngineError("MODEL_SCHEMA", "Distinct planned screen moments need separate frozen frames",
                              {"shot_index": index, "moment_ids": ids})
        for identifier in ids:
            key = shot["scene_id"], identifier
            if key not in anchors or anchors[key] != shot["depicted_source_unit"]:
                raise EngineError("MODEL_SCHEMA", "Frame must depict its screen moment's exact source anchor",
                                  {"shot_index": index, "moment_id": identifier,
                                   "expected_source_unit": anchors.get(key)})
            actual.append(key)
    if actual != expected:
        raise EngineError("MODEL_SCHEMA", "Implement all declared screen moments once in source order",
                          {"expected_moments": expected, "actual_moments": actual})


def caption(shot, base):
    """Use the authored instant as the lead, with no automatic prose truncation."""
    if " ".join(shot["frozen_instant_en"].split()) in " ".join(base.split()):
        return "One continuous full-color anime scene. " + base
    return ("One continuous full-color anime scene. Freeze this instant: "
            + shot["frozen_instant_en"].strip() + "\n" + base)


def plan_rhythm(plan, guidance):
    """Give the existing AI editor actual timing arithmetic, not a pass/fail quota."""
    intro = [g for g in guidance if g["segment_kind"] == "intro"]
    ids = {g["source_unit"] for g in intro}
    cuts = [c for s in plan["scenes"] for c in s.get("opening_cuts", []) if c["source_unit"] in ids]
    seconds = sum(g["estimated_seconds"] for g in intro)
    target = intro[0]["target_seconds_per_shot"] if intro else None
    main = [g for g in guidance if g["segment_kind"] == "chapter"]
    main_seconds = sum(g["estimated_seconds"] for g in main)
    main_target = main[0]["target_seconds_per_shot"] if main else None
    return {"timing_is_estimated": True, "not_an_image_quota": True,
            "intro_estimated_seconds": seconds, "intro_planned_views": len(cuts),
            "intro_mean_hold_seconds": seconds / len(cuts) if cuts else None,
            "intro_target_seconds_per_view": target,
            "intro_rhythm_reference_views": seconds / target if target else None,
            "main_estimated_seconds": main_seconds, "main_target_seconds_per_view": main_target,
            "main_rhythm_reference_views": main_seconds / main_target if main_target else None,
            "main_planned_screen_moments": sum(len(s.get("screen_moments", [])) for s in plan["scenes"]),
            "instruction": "Judge meaningful coverage and rhythm from source. Revise a sparse or monotonous plan before accepting it; timing alone never rejects work."}


def delivery(frames, config, *, audio_aligned=False):
    """Expose hold lengths and evidence to people/C; never certify unseen PNGs."""
    groups = {}
    for frame in frames:
        offset = frame["source_character_start"]
        segment = next((s for s in config.get("source_segments", [])
                        if s["start"] <= offset < s["end"]), {})
        name = segment.get("id", "main")
        groups.setdefault(name, []).append(frame)
    result = {"policy": config.get("screen_coverage_policy", "legacy"),
              "metrics_scope": "storyboard_frames_not_visual_approval",
              "timing": "imported_audio_timing" if audio_aligned else "estimate_only",
              "narration_rate_estimate": config["narration_rate"],
              "image_content_verified": False, "effects_rendered": False, "segments": {}}
    for name, group in groups.items():
        holds = [f["duration_seconds"] for f in group]
        total = sum(holds)
        moment_ids = Counter((f["scene_id"], identifier) for f in group for identifier in f.get("screen_moment_ids", []))
        result["segments"][name] = {"frames_planned": len(group),
            "images_generated": sum(bool(f.get("image")) for f in group), "duration_seconds": total,
            "mean_hold_seconds": total / len(group), "max_hold_seconds": max(holds),
            "images_per_minute": len(group) * 60 / total if total else None,
            "screen_moments_implemented": len(moment_ids),
            "holds_longer_than_20_seconds": [{"shot": f["shot"], "seconds": f["duration_seconds"],
                "source_range": [f["source_start"], f["source_end"]],
                "hold_rationale": f.get("hold_rationale", "Not recorded by this edition")}
                for f in group if f["duration_seconds"] > 20]}
    return result


DIRECTING = """
SCREEN COVERAGE: cinematic_readability_v1
Plan what must become VISIBLE, not just what shares a room. For each MAIN scene,
screen_moments records consequential, source-supported action/state changes, discoveries,
costs and emotional reversals whose omission would make the narrated scene unclear.
Use unique moment_id within the scene and exact source_unit anchors in narration order.
frozen_instant_en is ONE observable instant; viewer_takeaway_en says what the audience
learns from seeing it. A repeated warning or several lines of one unchanged conversation
do not automatically create new moments. A new clue, an assault followed by restraint,
a hand's backlash followed by a deliberate sacrifice, or a collapse followed by escape
usually do. Do not list every clause or write hundreds of final image prompts here.

For INTRO scenes, use opening_cuts and screen_moments=[]. Design an actual cut sequence
around the hook's human stake, concrete danger, cost and unresolved pressure. One long
sentence can need action, detail and reaction views. The supplied timing is an editing
reference: a 24-second hook with four quiet seven-second tableaux is not dense merely
because every sentence has an image. A short quiet insert can contrast with a strong
reaction, but the whole hook must not stay in restrained domestic establishing views.
Reveal why the source's red flag matters visually; do not replace a threat with a
generic worried face. Interpret relief, fear or resolve through unmistakable acting.
Preview or memory imagery must be supported by the source and explicitly assigned its
true time/presentation. A future threat is not a current injury or already-poisoned well.
Do not fabricate spectacle. Use cut composition, contrast and acting to heighten emotion.
"""

AUTHORING = """
SCREEN COVERAGE AND MOSS DELIVERY
When reference_composition_policy=actor_regions_v1, use prompt_format='layout'.
Author one object region per declared character_refs actor, including partial-body
actors. Begin its caption with @actor(exact_character_id), followed by the name and
the one visible body/face/action. Give that person one bounding box, not one box for
their portrait plus another for their acting body. Tags are ownership metadata that
the compiler removes; they are never lettering to draw. Props and literal text use
separate untagged regions. Choose boxes from this source moment, not from left/right
reference positions. One continuous scene, all referenced identities used only inside
their owned actor region. Preserve canonical age/gender/current sleeves/clothes even
when the intended crop hides the face. Prefer precise visible-region staging over a
second verbal portrait in the scene summary. Layout is authored in this same task.
Use scene_caption_en instead of prompt. All scene_caption_en, frozen_instant_en,
viewer_takeaway_en, text_elements placements, layout captions and editing cues are ENGLISH; names and exact
quoted text_elements retain their original spelling. Reports/rationale may be Vietnamese.
Before returning, translate any Vietnamese descriptive staging into English yourself.

Each planned screen_moment gets its own image with that one screen_moment_id and its
exact depicted_source_unit. Use screen_moment_ids=[] for additional purposeful views,
opening cuts, source-supported additional actions/reactions and compatible holds. Never
put distinct planned states into one frame. A missing useful view can be added with []
in this response when source and plan agree on facts. A plan_challenge is reserved for
a factual contradiction in time, age, cast, props or state that prevents faithful staging.
All source still needs coverage; several compatible sentences may share a frame.

Reason through the covered passage: identify its actions, discoveries, physical states
and emotional reversals, then select one drawable instant per needed view. Re-reading
the same room/people is not proof that the action is unchanged. A raid, a parent's
struggle and the child's suppressed reaction have different focal moments even inside
one scene. An explanatory mechanism needs a readable detail of the actual pin, mark,
water route or evidence, not only a character looking serious.

frozen_instant_en describes what is visibly true at exposure time. viewer_takeaway_en
states what that picture lets the listener understand. hold_rationale explains why all
covered narration can remain over this picture; for a long quiet conversation this
may be valid. If it cannot, split the group in this same response. Use the rhythm hint
as an editing aid, never as a ceiling or a demand for redundant pictures. Intro views
normally move every 2-3s; ordinary dialogue often 8-12s, rapid action/discovery often
3-6s. A quiet meaningful hold may be longer. Recheck extended groups by meaning, not
by punctuation. Compatible lines stay together; changing state gets a useful new view.

Compose ONE instantaneous ENGLISH caption: current setting and action first, then
explicit actor placement, object contact, visible clothing, distinct facial acting and
light. Describe the selected instant without 'then/after/before' sequences of poses.
Use concrete observable expression (brow, eyelids, jaw, grip, shoulder tension). Count
each visible person once. A person cannot be both inside and outside the doorway.
For a reaction close-up, crop other actors out rather than appending their portraits.
For a mechanism detail, a hand/sleeve is enough; do not force faces into the crop.
Reference faces guide appearance; the scene has its own pose, emotion and environment.
Do not reproduce the reference's white backing, gallery arrangement or extra people.

editing_cue is a SOURCE-SUPPORTED editing proposal for C, not an already rendered effect.
Choose camera motion/transition and visual_effect/sound_effect suited to this instant;
write 'none' where appropriate. Opening can use purposeful stronger light, impact cuts
and sound accents, while main-story effects remain quieter. Do not prescribe fire,
rain, lightning or screams that would fabricate a story event. Never use motion/effects
as a substitute for a missing action image. No new image QA, reroll or prompt-writing
API pass follows: self-check coverage, English, one-instant staging and cast now.
""" + COHERENT_CAST_AUTHORING

REVIEWING = """
SCREEN READBACK BEFORE RENDERING
Use rhythm_diagnostics and the exact source to judge the opening cut plan: can a new
viewer see the human stake, the concrete source of danger, an escalation and an open
loop, with purposeful rapid changes? Do not KEEP a four-view domestic hook merely
because its four sentences have source IDs. Add useful source-backed action/detail/
reaction cuts when the same narrator sentence carries several important visual ideas.
Judge the MAIN screen_moments against every consequential physical or emotional
transition: clue detail, changed ownership/state, attack, resistance, choice and result.
Neither room-level coverage nor a fluent summary proves these moments were covered.
Return screen_readback with opening_impact, opening_rhythm, main_story_transitions and
remaining_risks. If coverage is weak, REVISE the relevant scene contracts in this existing
review. Timing alone is not a rejection, and a quiet scene is allowed to stay quiet.
Never certify the image model's future output or promise flawless reference adherence.
"""
