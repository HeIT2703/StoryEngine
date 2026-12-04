"""Agent-chosen reference roots and authored appearance packets for visible crops."""

from copy import deepcopy

from .util import EngineError

POLICY = "agent_anchor_crop_identity_v2"
DESIGN_POLICY = "parallel_visual_categories_v2"
CAST = "visual_cast_design_v2"
ASSEMBLED = "visual_bible_assembled_v2"


def enabled(config):
    return config.get("canonical_prompt_policy") == POLICY


def schemas(character, bible, obj, text, items, identifier):
    person = deepcopy(character)
    person["properties"]["anchor_variant_id"] = text(None, 0)
    person["required"].append("anchor_variant_id")
    variant = person["properties"]["variants"]["items"]
    variant["properties"].update(
        age_identity=text(None),
        appearance_by_crop=obj(face=text(None), bust=text(None), full=text(None)),
    )
    variant["required"] = list(variant["properties"])
    assembled = deepcopy(bible)
    assembled["properties"]["characters"] = items(person, None)
    return {CAST: obj(characters=items(person, None)), ASSEMBLED: assembled}


def check(characters):
    for person in characters:
        variants = {v["id"]: v for v in person["variants"]}
        anchor = person.get("anchor_variant_id")
        if (variants and anchor not in variants) or (not variants and anchor != ""):
            raise EngineError("MODEL_SCHEMA", "Reference anchor must be an owned variant, or empty for a nondrawable person",
                              {"character_id": person["id"], "anchor_variant_id": anchor,
                               "allowed_variant_ids": sorted(variants)})


def ordered_variants(person, required=None):
    """A star-shaped reference graph; list order never chooses a person's root."""
    check([person])
    anchor = person["anchor_variant_id"]
    chosen = [v for v in person["variants"] if required is None or (person["id"], v["id"]) in required]
    if not chosen:
        return []
    root = next(v for v in person["variants"] if v["id"] == anchor)
    return [root] + [v for v in chosen if v["id"] != anchor]


def packet(person):
    variant = person["active_variant"]
    if not person.get("face_visible_in_shot", True):
        return variant["age_identity"] + ". "
    framing = person.get("framing_part", "full_body")
    scope = "face" if framing == "face_extreme_closeup" else "bust" if framing == "upper_body_bust" else "full"
    return variant["appearance_by_crop"][scope].strip() + " "


AUTHORING = """
REFERENCE ROOT AND VISIBLE IDENTITY PACKETS
For each drawable person return anchor_variant_id: choose the variant best representing
the story's principal on-screen identity, not whichever age appears earliest in the source
or variants array. For a reborn child who occupies most of the story, normally root the
reference graph at that child. Other ages/costumes derive directly from that root; code
never chooses the oldest or first listed variant for you. Nondrawable people use ''.
Keep all genuinely required variants and all source evidence, without a count ceiling.

Every variant also returns age_identity and appearance_by_crop with face, bust and full.
age_identity is the literal current age/species/sex, e.g. 'A nine-year-old human boy'.
face: that age/sex, facial geometry, skin, eyes and target hair only; no torso, hands,
legs, shoes, stance, smile or instructions about another age. bust: the same identity
and only the visible upper-body proportions, collar and upper garments, without feet,
trousers or a standing pose. full: the complete target body, hair and baseline outfit.
These are independent renderable packets for ONE person in ONE current age. Their
facts must agree with immutable_identity and this variant's hair/costume. None may
mention another person's name, a portrait sheet, multiple views, body transformation,
neutral gaze/expression/pose, or a future/temporary injury. Stage-specific acting and
costume changes are authored by the scene worker. Hidden-face inserts receive only
age_identity plus the worker's actually visible sleeves/hands/feet description.
"""
