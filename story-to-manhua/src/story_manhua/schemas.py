import json
from copy import deepcopy

from jsonschema import Draft202012Validator

from .util import EngineError


def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def text(limit=1200, minimum=1):
    result = {"type": "string", "minLength": minimum}
    if limit is not None:
        result["maxLength"] = limit
    return result


def items(schema, limit=40, minimum=0):
    result = {"type": "array", "items": deepcopy(schema), "minItems": minimum}
    if limit is not None:
        result["maxItems"] = limit
    return result


ID = {"type": "string", "pattern": "^[a-z][a-z0-9_]{0,47}$"}
BOOL = {"type": "boolean"}
VARIANT = obj(
    id=ID,
    label=text(150),
    age_appearance=text(300),
    costume=text(700),
    hair=text(400),
    persistent_visual_markers=text(700, 0),
    identity_anchor=text(400),
)
CHARACTER = obj(id=ID, name=text(120), immutable_identity=text(1400), variants=items(VARIANT, 4, 1))
BIBLE = obj(
    title=text(180),
    art_direction=text(1800),
    characters=items(CHARACTER, 40),
    locations=items(obj(id=ID, name=text(120), visual_description=text(1200)), 40, 1),
    props=items(obj(id=ID, name=text(120), visual_description=text(800)), 40),
)
SHOT = obj(
    scene_id=ID,
    timeline_id=ID,
    scene_context=text(None),
    shot_role={"type": "string", "enum": ["establishing", "action", "reaction", "detail", "transition"]},
    visual_focus=text(None),
    cut_reason=text(None),
    duration_weight={"type": "number", "exclusiveMinimum": 0},
    continuity_updates=items(obj(
        entity_type={"type": "string", "enum": ["character", "prop", "location"]},
        entity_id=ID,
        source_unit={"type": "integer", "minimum": 1},
        state=text(None),
    ), None),
    source_start={"type": "integer", "minimum": 1},
    source_end={"type": "integer", "minimum": 1},
    character_refs=items(obj(character_id=ID, variant_id=ID, pose=text(None), expression=text(None)), None),
    location_id=ID,
    prop_ids=items(ID, None),
    action=text(None),
    camera=text(None),
    lighting=text(None),
    environment_details=text(None),
    continuity_notes=text(None, 0),
)
REVIEW = obj(
    verdict={"type": "string", "enum": ["PASS", "REGENERATE"]},
    identity_match=BOOL,
    costume_match=BOOL,
    source_action_match=BOOL,
    image_usable=BOOL,
    observations=text(1800),
    issues=items(text(800), 12),
    correction=text(1600, 0),
)
SCHEMAS = {
    "bible": BIBLE,
    "cast_extract": obj(notes=text(8000)),
    "storyboard": obj(shots=items(SHOT, None, 1)),
    "character_review": REVIEW,
    "scene_review": REVIEW,
    "character_style_review": obj(
        **deepcopy(REVIEW["properties"]), style_match=BOOL, style_observations=text(1000)
    ),
    "scene_style_review": obj(
        **deepcopy(REVIEW["properties"]), style_match=BOOL, style_observations=text(1000)
    ),
    "prompt_compose": obj(prompt=text(None)),
    "prompt_compose_batch": obj(prompts=items(obj(asset_id=text(80), prompt=text(None)), 6, 1)),
}


DIRECTED_SHOT = deepcopy(SHOT)
DIRECTED_SHOT["properties"]["directing_request_ids"] = items(text(64), None)
DIRECTED_SHOT["required"].append("directing_request_ids")
SCHEMAS["storyboard_directed"] = obj(shots=items(DIRECTED_SHOT, None, 1))

NOVEL_CHARACTER = deepcopy(CHARACTER)
NOVEL_CHARACTER["properties"]["variants"].update(minItems=0, maxItems=8)
NOVEL_CHARACTER["properties"].update(
    source_character_id=ID, drawable=BOOL, not_drawn_reason=text(400, 0),
    appearance_sources=items(obj(source_start={"type": "integer", "minimum": 1},
                                 source_end={"type": "integer", "minimum": 1},
                                 detail=text(700)), 30),
    design_choices=items(text(500), 20),
)
NOVEL_CHARACTER["required"] = list(NOVEL_CHARACTER["properties"])
NOVEL_BIBLE = deepcopy(BIBLE)
NOVEL_BIBLE["properties"].update(characters=items(NOVEL_CHARACTER, 80),
                                   locations=items(BIBLE["properties"]["locations"]["items"], 80, 1),
                                   props=items(BIBLE["properties"]["props"]["items"], 160))
SCHEMAS["bible_from_novel"] = NOVEL_BIBLE
from .staged_design import schemas as design_schemas  # noqa: E402

SCHEMAS.update(design_schemas(obj, text, items, ID, NOVEL_CHARACTER, NOVEL_BIBLE))
DENSE_SHOT = deepcopy(SHOT)
DENSE_SHOT["properties"].update(idea_index={"type": "integer", "minimum": 1}, idea_summary=text(None))
DENSE_SHOT["required"] = list(DENSE_SHOT["properties"])
SCHEMAS["storyboard_dense"] = obj(shots=items(DENSE_SHOT, None, 1))
DIRECTED_DENSE_SHOT = deepcopy(DENSE_SHOT)
DIRECTED_DENSE_SHOT["properties"]["directing_request_ids"] = items(text(64), None)
DIRECTED_DENSE_SHOT["required"].append("directing_request_ids")
SCHEMAS["storyboard_dense_directed"] = obj(shots=items(DIRECTED_DENSE_SHOT, None, 1))
SCHEMAS["prompt_compose_dense"] = obj(prompt=text(None))
SCHEMAS["prompt_compose_dense_batch"] = obj(prompts=items(obj(asset_id=text(80), prompt=text(None)), 6, 1))

# New projects opt into this contract. Never validate saved 2.0 boards against it.
VISUAL_SHOT = deepcopy(DENSE_SHOT)
VISUAL_SHOT["properties"].update(
    idea_source_quote=text(None),
    idea_char_start={"type": "integer", "minimum": 0},
    idea_char_end={"type": "integer", "minimum": 1},
    textless_surface_strategy=text(None),
)
VISUAL_SHOT["properties"]["character_refs"] = items(obj(
    character_id=ID, variant_id=ID, pose=text(None), expression=text(None),
    framing_part={"type": "string", "enum": ["full_body", "medium_full", "upper_body_bust",
        "face_extreme_closeup", "hands_only", "feet_only", "rear_view", "silhouette"]},
    face_visible_in_shot=BOOL, gaze_direction=text(None), hand_interaction=text(None),
), None)
VISUAL_SHOT["required"] = list(VISUAL_SHOT["properties"])
SCHEMAS["storyboard_visual"] = obj(shots=items(VISUAL_SHOT, None, 1))
DIRECTED_VISUAL_SHOT = deepcopy(VISUAL_SHOT)
DIRECTED_VISUAL_SHOT["properties"]["directing_request_ids"] = items(text(64), None)
DIRECTED_VISUAL_SHOT["required"].append("directing_request_ids")
SCHEMAS["storyboard_visual_directed"] = obj(shots=items(DIRECTED_VISUAL_SHOT, None, 1))
SCHEMAS["prompt_compose_visual"] = obj(prompt=text(None))
SCHEMAS["prompt_compose_visual_batch"] = obj(prompts=items(obj(asset_id=text(80), prompt=text(None)), 6, 1))

from .pipeline import contracts as pipeline_contracts  # noqa: E402

SCHEMAS.update(pipeline_contracts(obj, text, items, ID, BOOL))

from .plan_repair import ROLE as PLAN_REPAIR_ROLE  # noqa: E402
from .plan_repair import schema as plan_repair_schema  # noqa: E402

SCHEMAS[PLAN_REPAIR_ROLE] = plan_repair_schema(obj, text, items)


def request_schema(role, context):
    """Expose the same registry IDs to the model that domain validation enforces."""
    # A schema is a JSON tree, not a Python object graph. deepcopy preserves
    # aliases between identifier nodes (character/variant/scene/location); binding
    # one enum would then overwrite another field's contract. Detach every node.
    schema = json.loads(json.dumps(SCHEMAS[role]))
    from .response_examples import base_task

    task = base_task(context)
    if role in {"scene_shots_v7", "scene_shots_v8", "scene_shot_patch_v3", "scene_shot_patch_v4"} and task.get("reference_composition_policy") == "coherent_cast_caption_v2":
        def owned_caption(node):
            if isinstance(node, dict):
                props = node.get("properties", {})
                if "scene_caption_en" in props:
                    props["scene_caption_en"]["description"] = (
                        "One English scene. Prefer caption; use @actor(exact_character_id) once at the start "
                        "of each actor paragraph in screen order. The compiler inserts that actor's identity, "
                        "crop-specific age, hair, visible clothing and actual reference cue there. Stage current action, "
                        "expression and costume changes. For optional Layout, put markers only in actor object items.")
                for child in node.values():
                    owned_caption(child)
            elif isinstance(node, list):
                for child in node:
                    owned_caption(child)
        owned_caption(schema)
    if role in {"scene_shots_v7", "scene_shots_v8", "scene_shot_patch_v3", "scene_shot_patch_v4"} and task.get("reference_composition_policy") == "actor_regions_v1":
        def regions(node):
            if isinstance(node, dict):
                props = node.get("properties", {})
                if "prompt_format" in props and "layout_items" in props:
                    props["prompt_format"]["enum"] = ["layout"]
                    props["layout_items"]["minItems"] = 1
                for child in node.values():
                    regions(child)
            elif isinstance(node, list):
                for child in node:
                    regions(child)
        regions(schema)
    bible = task.get("bible", {})
    if not role.startswith(("scene_director", "scene_plan_review", "scene_shots", "scene_shot_patch")) or not bible:
        return schema
    ids = {kind: [r["id"] for r in bible.get(collection, [])]
           for kind, collection in (("character", "characters"), ("prop", "props"), ("location", "locations"))}
    variants = [v["id"] for c in bible.get("characters", []) for v in c["variants"]]

    def walk(node):
        if isinstance(node, dict):
            props = node.get("properties", {})
            for name, values in (("entity_id", sum(ids.values(), [])), ("character_id", ids["character"]),
                                 ("variant_id", variants), ("location_id", ids["location"])):
                if name in props and values:
                    props[name]["enum"] = sorted(set(values))
            if "prop_ids" in props and ids["prop"]:
                props["prop_ids"]["items"]["enum"] = sorted(set(ids["prop"]))
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)
    walk(schema)
    return schema


def validate(role, value, *, schema=None):
    errors = sorted(Draft202012Validator(schema if schema is not None else SCHEMAS[role]).iter_errors(value), key=lambda e: str(e.path))
    if errors:
        first = errors[0]
        raise EngineError(
            "MODEL_SCHEMA", f"{role}: invalid {'.'.join(map(str, first.path)) or 'root'} ({first.validator})",
            {"path": list(first.path), "validator": first.validator, "expected": first.validator_value},
        )
    return value
