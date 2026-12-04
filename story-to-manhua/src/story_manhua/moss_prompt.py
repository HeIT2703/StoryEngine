"""Compile AI-authored visible staging into MOSS captions or native Layout JSON."""

import json
import math
from collections import Counter
from copy import deepcopy

from .util import EngineError

POLICY = "moss_caption_layout_v1"
ROLE = "scene_shots_v5"


def enabled(config):
    return config.get("drawing_prompt_policy") == POLICY


def schema(base, obj, text, items):
    result = deepcopy(base)
    shot = result["properties"]["shots"]["items"]
    shot["properties"].update(
        prompt_format={"type": "string", "enum": ["caption", "layout"]},
        layout_items=items(obj(
            label={"type": "string", "enum": ["object", "text"]},
            caption=text(None), text=text(None, 0),
            bbox={"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4},
        ), None),
    )
    shot["required"] = list(shot["properties"])
    return result


def check_draft(shot, width, height):
    """Check data/geometry/literal strings only; the AI owns composition and meaning."""
    mode, entries = shot["prompt_format"], shot["layout_items"]
    if mode == "caption":
        if entries:
            raise EngineError("MODEL_SCHEMA", "Caption staging requires an empty layout_items array")
        return
    if mode != "layout" or not entries:
        raise EngineError("MODEL_SCHEMA", "Layout staging needs positioned elements")
    expected = Counter(item["text"] for item in shot["text_elements"])
    actual = Counter()
    for index, item in enumerate(entries):
        box = item["bbox"]
        if (len(box) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) for v in box)
                or not 0 <= box[0] < box[2] <= width or not 0 <= box[1] < box[3] <= height):
            raise EngineError("MODEL_SCHEMA", "Layout bbox must be finite top-left pixel xyxy inside the canvas",
                              {"field": f"layout_items.{index}.bbox", "actual": box, "canvas": [width, height]})
        if item["label"] == "text":
            actual[item["text"]] += 1
        elif item["label"] != "object" or item["text"]:
            raise EngineError("MODEL_SCHEMA", "Layout object elements use text=''; literal wording belongs to text elements")
    if actual != expected:
        raise EngineError("MODEL_SCHEMA", "Layout text strings must exactly match text_elements, including multiplicity",
                          {"expected": dict(expected), "actual": dict(actual)})


def reference_cue(layout, visual):
    """MCP 0.7 merges reference inputs; the MOSS VLM receives one Picture 1."""
    actors = {actor["reference_number"]: actor["character"]["name"]
              for actor in visual["locked_cast_and_reference_order"] if actor.get("reference_number") is not None}
    cues = []
    slots = {row["conditioning_reference_number"] for row in layout}
    if not slots <= {1, 2}:
        raise EngineError("MODEL_SCHEMA", "MOSS MCP reference transport supports at most two packed inputs")
    for row in layout:
        name = actors.get(row["prompt_reference_number"])
        if name:
            position = row["position"]
            slot = row["conditioning_reference_number"]
            if len(slots) == 2:
                place = ("the left side" if slot == 1 else "the right side") + " of Picture 1"
            else:
                place = "Picture 1" if position in {"whole reference", "left reference", "right reference"} else f"{position} of Picture 1"
            cues.append(f"{name}'s facial appearance and hair follow {place}.")
    return " ".join(cues)


def compile_prompt(shot, config, layout=(), visual=None):
    from . import coherent_cast

    width, height = config["width"], config["height"]
    check_draft(shot, width, height)
    caption = coherent_cast.authored_text(shot).strip()
    if not caption:
        raise EngineError("MODEL_SCHEMA", "MOSS staging needs a nonempty visible scene description")
    from .cinematic import caption as instant_caption
    from .cinematic import enabled as cinematic

    coherent = coherent_cast.enabled(shot)
    if coherent:
        coherent_cast.check(shot)
        if shot["prompt_format"] == "caption":
            return coherent_cast.caption(shot, config, layout, visual)
    if cinematic(config) and not coherent:
        caption = instant_caption(shot, caption)
    elif coherent:
        caption = coherent_cast.scene_rendering(shot, config, caption)
    from .actor_regions import split as split_actor_region

    tagged = shot["prompt_format"] == "layout" and any(split_actor_region(i["caption"])[0] for i in shot["layout_items"])
    if visual is not None and not coherent:
        people = visual["locked_cast_and_reference_order"]
        names = [p["character"]["name"] for p in people]
        faces = [p["character"]["name"] for p in people if p.get("face_visible_in_shot", True)]
        if cinematic(config) and people and not faces:
            caption = "Camera crop: all heads are beyond the frame; only the described hands, sleeves and torso portions are visible.\n" + caption
        elif cinematic(config) and len(faces) == 1 and any(
                p.get("framing_part") == "face_extreme_closeup" and p.get("face_visible_in_shot", True) for p in people):
            caption = ("Camera crop: an extreme close-up of " + faces[0]
                       + "'s single face fills most of the canvas; the rest of the body is outside the frame.\n" + caption)
        if people and cinematic(config):
            caption += (f"\nCast inventory for this single shot: {len(people)} distinct story participants, "
                        + ", ".join(names) + ". Each is one physical person in the scene. "
                        + f"Visible faces: {len(faces)}" + (" — " + ", ".join(faces) if faces else "") + ".")
        for person in people:
            variant = person.get("active_variant")
            if not variant or not cinematic(config) or tagged:
                continue  # legacy mapping-only callers have no canonical wardrobe packet
            if not person.get("face_visible_in_shot", True) or person.get("reference_number") is None:
                caption += (f"\n{person['character']['name']}, {variant['age_appearance']}: "
                            f"current clothing is {variant['costume']}. "
                            f"Only the body parts specified by the scene crop are visible ({person.get('framing_part', 'as staged')}).")
        cue = reference_cue(layout, visual)
        if cue and not tagged:
            caption += "\n" + cue
            if cinematic(config):
                caption += (" Use those facial and hair appearances for the people acting in the scene above. "
                            "The reference crops are identity lookup only, not extra people or scene panels. "
                            "Their left/right positions do not set scene positions. "
                            "Use the caption's body pose, gaze, expression, clothing and setting. "
                            "Place each person once in that setting, with the described action and expression.")
    if shot["prompt_format"] == "caption":
        # Preserve exact supplied lettering if the author omitted a literal string.
        # Do not append the purpose/reason, duplicate an existing string, or paraphrase it.
        for item in shot["text_elements"]:
            if item["text"] not in caption:
                caption += "\n" + item["placement"] + ": " + json.dumps(item["text"], ensure_ascii=False) + "."
        return caption
    entries = []
    for item in shot["layout_items"]:
        left, top, right, bottom = item["bbox"]
        actor_id, region_caption = split_actor_region(item["caption"])
        if actor_id and visual is not None:
            person = next((p for p in visual["locked_cast_and_reference_order"] if p["character"]["id"] == actor_id), None)
            if person is None:
                raise EngineError("MODEL_SCHEMA", "Actor region has no declared identity", {"actor_id": actor_id})
            if coherent:
                region_caption = coherent_cast.expand_actor(actor_id, visual, layout) + region_caption
            else:
                variant = person["active_variant"]
                region_caption += f" Apparent age: {variant['age_appearance']}. Current wardrobe: {variant['costume']}."
                cue = reference_cue(layout, {"locked_cast_and_reference_order": [person]})
                if cue:
                    region_caption += " " + cue + " Use that face/hair only for this one actor inside this region; pose and emotion follow this scene."
        value = {"label": "character" if coherent and actor_id else item["label"], "caption": region_caption,
                 "bbox": [math.floor(top) - height // 2, math.floor(left) - width // 2,
                          math.ceil(bottom) - height // 2, math.ceil(right) - width // 2]}
        if item["label"] == "text":
            value["text"] = item["text"]
        entries.append(value)
    return json.dumps({"summary": {"canvas": "single", "caption": caption}, "items": entries,
                       "bbox_coord_space": "abs_centralized", "bbox_format": "yxyx"},
                      ensure_ascii=False, separators=(",", ":"), allow_nan=False)


SHOTS = """
MOSS CAPTION/LAYOUT AUTHORING
You write the final MOSS input in this same shot task. No extra prompt-writing API pass
follows. Keep grouping_reason, performance_direction, cut_reason, continuity_updates,
source quotes/IDs, text purposes and all planning rationale in their metadata fields.
The image description contains visible choices: subject/action first, framing and
relative positions, distinctive visible appearance/current clothes, individual acting
and gaze, relevant hand/object contact, setting/light/materials, and a coherent anime
rendering. Apply the supplied rendering profile without reprinting it as generic tags.
Choose detail for this actual crop. A face outside the crop needs no list of facial
features. Stable identity anchors must not freeze the mouth/pose/expression. Describe
observable acting (brows, eyelids, jaw, grip, posture), including heightened opening
emotion. An object or empty-room insert must still communicate its actual source beat.

Use cohesive English prose. Avoid repeated quality slogans, model/sampler names,
canonical/registry/source-grounded terminology, process instructions, invisible story
explanations, optional 'may suggest' additions and long lists of forbidden things.
Use concrete desired composition and counts, spatial relationships and crop boundaries.
For reflection, specify which real body parts and which reflected face are visible;
prefer a basin-dominant crop showing the real hands/sleeves and the reflected face,
with the real head outside the crop, unless the source needs both views. This avoids
asking the generator for two large faces of one person. A thought about money can visibly connect
the thinking protagonist to imagined currency; avoid unrelated silhouettes or extra
symbols that compete with the source's key idea. Make the currency concrete and
era-appropriate: e.g. source-supported coins, silver or gold ingots and spirit stones
in an ancient setting, rather than generic modern dollar notes. Preserve the full needed detail;
there is no word/token budget, clipping or automatic prompt summarizer.

References are whole-image semantic guidance, not an identity lock. Specify the new
setting, clothes, pose and expression directly. Name visible canonical people normally,
but do not put reference-image numbers or contact-sheet cell locations in prompt or
layout_items: the actual generator mapping is added once after crop/packing. Its slots
may differ from the batch images you see. A hand/rear-view insert must work without a
face reference. Keep age and source-supported wardrobe exact.

When reference_composition_policy=actor_regions_v1, use the owned Layout rules below
for every frame. The following caption/optional Layout choices apply only without
that policy. Choose prompt_format='caption' for ordinary illustrations. Write the complete scene
once in prompt, including exact useful visible lettering in quotation marks. Return
layout_items=[]. Do not imitate a JSON layout inside a caption.

Choose prompt_format='layout' when explicit placement meaningfully helps, such as a
system window beside the hero, independently positioned text, or multiple actors with
important object/contact relationships. This is optional, not mandatory for every
detailed scene. prompt is the overall coherent single-frame scene/style description.
layout_items positions only the elements needing independent placement; don't reprint
their detailed descriptions in prompt. Each entry uses label='object' or 'text', a
visible caption, text (empty for objects), and bbox=[left,top,right,bottom] in actual
pixels from the canvas TOP LEFT using image_spec.width/height. All edges stay within
the canvas; positive width/height. Natural overlaps and occlusion are allowed. A box
annotates placement; it does not mean draw a border or a comic panel. Group coherent
visual elements rather than boxing every eye, finger or adjective. Do not add canvas
coordinates or conversion instructions to caption text. Code will compile the native
MOSS centered yxyx format; do not center or reorder coordinates yourself.

For layout, exact visible strings belong in text entries, matching text_elements once
each. Do not repeat their literal wording in the global prompt or object captions.
An object caption describes the visible container/material/geometry. A text caption
describes typography (size, color, weight, alignment, contrast), e.g. 'Large dark-blue
Vietnamese lettering centered on the translucent panel.' Do not use semantic labels
such as 'System name', 'Title' or 'Activation notice' as captions: MOSS may draw those
English words as extra text. Such role explanations belong only in metadata purpose,
unless that wording itself is explicitly requested by the source.
Keep original language, accents, names and requested line breaks; prefer concise,
readable notices appropriate to the source. No invented balances or quests. A system
window and a clearly imagined thought element can sit inside one continuous frame.
Choose the prompt_format and useful boxes yourself; code checks data and geometry,
not artistic meaning. Self-check the scene description and placement together before
returning the shot batch. No new review or image-regeneration loop is added.
"""
