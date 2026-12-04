"""Owned actor spans in a single agent-authored scene; no content inference or QA."""

import re
from collections import Counter

from .util import EngineError

POLICY = "coherent_cast_caption_v2"
COMPILE_POLICY = "current_instant_rendering_v3"
MARKER = re.compile(r"@actor\(([a-z][a-z0-9_]{0,47})\)")


def enabled(config):
    return config.get("reference_composition_policy") == POLICY


def authored_text(shot):
    return shot.get("draw_prompt", shot.get("scene_caption_en", shot.get("prompt", "")))


def actor_order(shot):
    if shot.get("prompt_format") == "layout":
        text = "\n".join(row["caption"] for row in shot["layout_items"])
    else:
        text = authored_text(shot)
    return MARKER.findall(text)


def check(shot):
    """Only validate ID ownership. The agent chooses cast, staging and meaning."""
    if not enabled(shot):
        return
    expected = [r["character_id"] for r in shot["character_refs"]]
    actual = actor_order(shot)
    if shot["prompt_format"] == "layout":
        from .actor_regions import check as check_regions

        check_regions(shot)
        text = "\n".join(row["caption"] for row in shot["layout_items"])
        # A second group/portrait does not belong in the global layout summary.
        if "@actor" in authored_text(shot):
            raise EngineError("MODEL_SCHEMA", "Layout actor markers belong only in their owned items")
    else:
        text = authored_text(shot)
    if ("@actor" in MARKER.sub("", text) or Counter(actual) != Counter(expected)
            or len(expected) != len(set(expected))):
        raise EngineError("MODEL_SCHEMA", "Use exactly one actor marker for each declared person",
                          {"field": "scene_caption_en" if shot["prompt_format"] == "caption" else "layout_items",
                           "expected_actor_ids": expected, "actual_actor_ids": actual,
                           "instruction": "Use @actor(exact_id) once at the start of each person's staged description, in screen order. Keep every source-required actor; do not add a second portrait of the same person."})


def identity_packet(person):
    """Copy the pinned identity once into its authored span, never infer gender."""
    char, variant = person["character"], person["active_variant"]
    face = person.get("face_visible_in_shot", True)
    if not face:
        # Full facial/hair/footwear descriptions compete with a hand/torso crop.
        # The author supplies actual visible sleeves/garments from the full bible.
        return (f"{char['name']}, {variant['age_appearance']}. "
                f"Only the authored {person.get('framing_part', 'partial-body')} parts are visible. ")
    return (f"{char['name']}. {char['immutable_identity']} "
            f"Present appearance: {variant['age_appearance']}. Hair: {variant['hair']}. "
            f"Clothing baseline: {variant['costume']}. ")


def expand_actor(actor_id, visual, layout):
    from . import anchor_identity, visible_scene
    from .moss_prompt import reference_cue

    person = next((p for p in visual["locked_cast_and_reference_order"] if p["character"]["id"] == actor_id), None)
    if person is None:
        raise EngineError("MODEL_SCHEMA", "Actor marker has no canonical person", {"actor_id": actor_id})
    cue = reference_cue(layout, {"locked_cast_and_reference_order": [person]})
    packet = anchor_identity.packet(person) if visible_scene.enabled(visual["shot"]) else identity_packet(person)
    return packet + (cue + " " if cue else "")


def caption(shot, config, layout, visual):
    """Expand metadata in place; do not append another portrait/family description."""
    check(shot)
    value = authored_text(shot).strip()
    if visual is None:
        return scene_rendering(shot, config, value)
    # Put acting before the descriptive identity packet within every owned span.
    # Long canon descriptions must not precede the action they are meant to guide.
    matches = list(MARKER.finditer(value))
    parts = [value[:matches[0].start()]] if matches else [value]
    people_by_id = {p["character"]["id"]: p for p in visual["locked_cast_and_reference_order"]}
    for index, marker in enumerate(matches):
        stop = matches[index + 1].start() if index + 1 < len(matches) else len(value)
        acting = value[marker.end():stop].strip()
        name = people_by_id[marker[1]]["character"]["name"]
        if not acting.startswith(name):
            acting = name + ": " + acting
        parts.append(acting + "\nAppearance attributes of this SAME already-staged person: "
                     + expand_actor(marker[1], visual, layout))
    value = "\n".join(parts)
    for item in shot["text_elements"]:
        if item["text"] not in value:
            import json

            value += "\n" + item["placement"] + ": " + json.dumps(item["text"], ensure_ascii=False) + "."
    people = visual["locked_cast_and_reference_order"]
    from . import visible_scene

    if people and not visible_scene.enabled(config):
        names = ", ".join(p["character"]["name"] for p in people)
        value += (f"\nDeclared story cast: {len(people)} distinct participants ({names}), each appearing once "
                  "in this one scene. Anonymous background people appear only as explicitly staged. "
                  "The reference supplies face and hair appearance to those same people; current action, "
                  "gaze, expression, clothing changes and environment follow the scene above.")
    return scene_rendering(shot, config, value)


def scene_rendering(shot, config, value):
    from . import visible_scene
    from .visual_style import style_prompt

    if visible_scene.enabled(config):
        return visible_scene.finish(shot, value)
    lead = "Single continuous full-color 2D anime illustration, one horizontal 16:9 frame. "
    lead += "Rendering: " + style_prompt(config) + "\n"
    if shot.get("frozen_instant_en"):
        lead += "Draw this exact current instant: " + shot["frozen_instant_en"].strip() + "\n"
    return lead + value


AUTHORING = """
COHERENT CAST CAPTION POLICY
When reference_composition_policy=coherent_cast_caption_v2, prefer prompt_format='caption'
for an ordinary story scene, including multi-person action/dialogue; layout_items=[].
Write ONE physical scene and one instant. Relate every actor to the same action and
environment. Do not stage a background family/group and then add another foreground
portrait/body of the same child or parent. Do not repeat detailed portraits in a global
summary. Do not copy the reference atlas or neutral pose as a scene.

Put @actor(exact_character_id) once at the start of each actor's paragraph, in projected
screen order from left to right. This is ownership metadata, not visible lettering. The
compiler inserts that person's exact pinned face/body identity, current age variant,
hair and clothing baseline at that point, then maps the real packed face reference.
Do not reprint those fixed packets. In your paragraph describe placement, CURRENT
posture, hands/prop contact, individual eyes/brows/mouth/shoulders and gaze. Explicitly
describe source-current costume changes and visible damage/wetness; the scene's current
changes override baseline clothing. Partial-body crops need their visible sleeves,
garments, age/gender/proportions stated directly, without a second full facial portrait.
Mention the common setting/light/materials once, and preserve all needed scene detail.

Each character_refs actor gets exactly one marker, including hidden-face actors; no
extra/unknown/repeated IDs. conditioning_focus may list all visible face IDs in this
same screen order. There is no two-person limit: their canonical head crops are packed
into an actual image with truthful mappings. Hands/rear-view/silhouette actors keep
their source-required bodies and clothes but do not acquire face reference pixels.
Reference atlas position identifies a face, not the pose or scene environment.

Use Layout only when independent spatial placement is useful, such as a system UI or
critical lettering. Each actor gets one object item prefixed @actor(id), in screen order;
the global scene summary has only common staging/light, not duplicate portraits. Props
and text stay untagged. Exact names are optional small editorial tags, never new people.
SFX/stress marks/tears/flushing may heighten source-supported acting; do not invent events.

Self-check cast count, age/gender/clothes, visible limbs and source action in this same
author call. One MOSS generation follows; no extra prompt-author/image-QA/reroll lane,
no context or word ceiling and no preset change.
"""
