"""Crop-aware MOSS captions. Source/cast decisions remain with the authoring agent."""

from copy import deepcopy

from .util import EngineError

POLICY = "visible_crop_scene_v1"
SHOTS = "scene_shots_v8"
PATCH = "scene_shot_patch_v4"
KINDS = ["people_scene", "partial_body_insert", "object_insert", "environment_insert"]


def enabled(config):
    return config.get("scene_prompt_policy") == POLICY


def schemas(legacy, obj, text, items):
    from . import cinematic

    result = {SHOTS: deepcopy(legacy[cinematic.SHOTS]), PATCH: deepcopy(legacy[cinematic.PATCH])}
    shots = [result[SHOTS]["properties"]["shots"]["items"],
             result[PATCH]["properties"]["replacements"]["items"]["properties"]["shots"]["items"]]
    for shot in shots:
        shot["properties"].update(scene_subject={"type": "string", "enum": KINDS},
                                  anonymous_visible_count={"type": "integer", "minimum": 0})
        shot["properties"]["continuity_updates"]["description"] = (
            "At most one final state per (entity_type, entity_id) in this frame. "
            "Combine compatible assertions in that one state; use its actual source anchor.")
        shot["required"] = list(shot["properties"])
    return result


def check(shot):
    kind, actors, anonymous = shot.get("scene_subject"), shot["character_refs"], shot.get("anonymous_visible_count")
    if kind not in KINDS or type(anonymous) is not int or anonymous < 0:
        raise EngineError("MODEL_SCHEMA", "Declare scene_subject and a nonnegative anonymous_visible_count")
    if kind in {"object_insert", "environment_insert"} and (actors or anonymous):
        raise EngineError("MODEL_SCHEMA", "An object/environment-only crop cannot declare visible people",
                          {"field": "scene_subject", "scene_subject": kind})
    if kind == "people_scene" and not actors and not anonymous:
        raise EngineError("MODEL_SCHEMA", "A people scene must declare its named or anonymous visible cast")
    if kind == "partial_body_insert" and (not actors and not anonymous or any(a["face_visible_in_shot"] for a in actors)):
        raise EngineError("MODEL_SCHEMA", "Partial-body inserts declare visible bodies and keep faces outside the crop")


def rendering(shot):
    kind = shot["scene_subject"]
    common = "Full-color 2D anime illustration, precise clean linework, coherent perspective and dimensional color shading. "
    if kind == "environment_insert":
        return common + "Architectural/environment detail; readable spatial depth, weathered materials and scene-appropriate light."
    if kind == "object_insert":
        return common + "Object still life; legible silhouettes, tactile materials, contact shadows and scene-appropriate light."
    if kind == "partial_body_insert":
        return common + "Physical detail crop; anatomically coherent visible parts and readable contact with the described objects."
    return common + "Expressive source-appropriate acting, readable body contact and scene-appropriate light."


def lead(shot):
    kind = shot["scene_subject"]
    if kind == "object_insert":
        crop = "An object-only detail crop, occupied by the specified inanimate objects."
    elif kind == "environment_insert":
        crop = "An unoccupied environment crop; architecture and the described natural elements fill the image."
    elif kind == "partial_body_insert":
        crop = "A physical detail crop of the described body parts; all heads remain beyond the image edges."
    else:
        count = len(shot["character_refs"]) + shot["anonymous_visible_count"]
        crop = f"One physical scene containing {count} visible people, each with one body in the staged action."
    return crop + " One continuous horizontal 16:9 image."


def finish(shot, value):
    check(shot)
    return lead(shot) + "\n" + value.strip() + "\n" + rendering(shot)


AUTHORING = """
VISIBLE-CROP CONTRACT (scene_shots_v8)
Choose scene_subject yourself from the source and camera: people_scene for visible
faces/bodies (named and/or anonymous), partial_body_insert for hands/feet/body parts
with heads outside the crop, object_insert for an inanimate detail without any people,
or environment_insert for an unoccupied setting/sky/doorway. anonymous_visible_count
counts only physically visible UNNAMED people, not offscreen mentions; declare named
people exactly once in character_refs. An empty canonical cast does not prove an empty
scene: source-required witnesses or guards are anonymous people. For people_scene with
no named cast, describe those anonymous people explicitly and set their actual count.
For object/environment inserts both character_refs and anonymous_visible_count are empty/0.

Write the actual subject, action and its relation to the other visible elements first.
The compiler supplies only the current variant's visible identity packet for each crop,
not an all-body portrait. Put @actor(id) once in each named actor's owned paragraph;
describe current acting, gaze and contact. Hidden-face inserts need exact current
sleeves/garments, age/sex cues and hand/object geometry in that paragraph. Keep another
character's face, a standing portrait and extra people outside a close-up. A vacant
chair/doorway stays vacant when absence is the narrative point. For object inserts,
make the actual pin, groove, lock, water route or evidence occupy the composition.
Use era-specific physical forms: metallic coins/ingots/registered spirit stones when
the source/canon supports them; 'money/payment' alone does not define their appearance.
Do not make ancient mechanisms into electronic controls, printed forms or banknotes.
Make the source era readable in unreferenced interiors and inserts as well: specify
the actual wall/door hardware, vessel material and illumination from the location/prop
profiles, not a generic modern room/kitchen. Never change a modern story into an ancient one.
Keep useful lettering exact in text_elements; never promise perfect glyph generation.

When contact is the story point, describe its physically testable geometry before
decorative detail. A child supporting a hurt forearm has the sound hand cupped UNDER
that forearm and bearing its weight; extending a free hand is a different action.
Shoulder-to-chest pressure names the contacting shoulder and chest, the trapped
forearm against the wall and the planted feet, rather than substituting a punch.
These are shape examples, not events to add. Keep the authored source-supported
contact and needed surrounding clearance in one readable crop; garment detail must
not replace the primary pose. Describe uninterrupted source-location surfaces behind
all people, rather than a portrait lineup pasted on blank reference-sheet space.

Write one state per entity in continuity_updates: unique (entity_type,entity_id), not
one entry per fact about that entity. A single state can hold all compatible facts at
the correct depicted source time. Do not delete facts or invent transitions to avoid
duplicates. Example shape: [{entity_type:'prop',entity_id:'registered_book',source_unit:308,
state:'Held open on the table; the existing seal is intact.'}]. Replace all example
values from the source. IDs use lowercase ASCII snake_case, e.g. hand_releases_pin;
spaces and accents are forbidden in IDs (display names and quoted text keep accents).

Opening acting must make the threat or emotional reversal readable in a single glance:
specific eye/jaw/shoulder/hand tension, legible threat-to-victim distance and purposeful
contrast. Do not add people, injuries, sexualization, props or spectacle to intensify it.
All supplied source, full schema, examples and canon remain authoritative. No prose
ceiling, truncation, image QA, extra prompt-writing call or automatic reroll is added.
"""
