from copy import deepcopy

from jsonschema import Draft202012Validator

from .util import EngineError


def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def text(size=800, minimum=1):
    return {"type": "string", "minLength": minimum, "maxLength": size}


def array(schema, size=30):
    return {"type": "array", "items": schema, "maxItems": size}


def choice(*values):
    return {"type": "string", "enum": list(values)}


MOTION = choice("push_in", "pull_out", "pan_left", "pan_right", "still")
EFFECT = choice("none", "rain", "embers", "lightning")
MOOD = choice("calm", "warm", "mystery", "tension", "sorrow", "wonder", "resolve")
SFX = choice("none", "rain", "fire", "thunder", "wind", "whoosh", "chime")
SCHEMAS = {
    "video_hook": obj(
        intro_script=text(2500),
        voice_direction=text(900),
        hook_focus=text(800),
        intro_beats=array(
            obj(
                shot={"type": "integer", "minimum": 1},
                weight={"type": "number", "minimum": 0.2, "maximum": 5},
                motion=MOTION,
                effect=EFFECT,
                sfx=SFX,
                rationale=text(350),
            ),
            30,
        ),
        content_notes=text(1000),
    ),
    "video_chapter": obj(
        chapter={"type": "integer", "minimum": 1},
        music_blocks=array(
            obj(
                first_chunk=text(64),
                last_chunk=text(64),
                mood=MOOD,
                music_db={"type": "number", "minimum": -42, "maximum": -20},
            ),
            20,
        ),
        visual_cues=array(
            obj(
                shot={"type": "integer", "minimum": 1},
                motion=MOTION,
                effect=EFFECT,
                section_label=text(90, 0),
            ),
            100,
        ),
        sound_cues=array(
            obj(chunk=text(64), kind=SFX, gain_db={"type": "number", "minimum": -36, "maximum": -10}), 30
        ),
        editorial_notes=text(1500),
    ),
}

SCHEMAS["video_chapter_v2"] = deepcopy(SCHEMAS["video_chapter"])
SCHEMAS["video_chapter_v2"]["properties"]["pause_cues"] = array(
    obj(
        chunk=text(64),
        pause_after={"type": "number", "minimum": 0, "maximum": 4},
        reason=choice("scene", "time", "pov", "paragraph", "breath", "chapter"),
    ),
    300,
)
SCHEMAS["video_chapter_v2"]["required"].append("pause_cues")
SCHEMAS["video_hook_v2"] = deepcopy(SCHEMAS["video_hook"])
hook = SCHEMAS["video_hook_v2"]
beat = hook["properties"]["intro_beats"]["items"]
beat["properties"]["shot"]["minimum"] = 0
beat["properties"]["visual_request_id"] = text(64, 0)
beat["required"].append("visual_request_id")
hook["properties"]["visual_requests"] = array(
    obj(
        id={"type": "string", "pattern": "^[a-z][a-z0-9_]{0,63}$"},
        source_character_start={"type": "integer", "minimum": 0},
        source_character_end={"type": "integer", "minimum": 1},
        visual_brief=text(1600),
        framing=text(300),
        purpose=text(350),
    ),
    30,
)
hook["required"].append("visual_requests")

# The director selects immutable IDs; code computes offsets instead of asking a model to count.
SCHEMAS["video_hook_chunked"] = deepcopy(SCHEMAS["video_hook_v2"])
request = SCHEMAS["video_hook_chunked"]["properties"]["visual_requests"]["items"]
for field in ("source_character_start", "source_character_end"):
    request["properties"].pop(field)
    request["required"].remove(field)
for field in ("first_chunk", "last_chunk"):
    request["properties"][field] = text(64)
    request["required"].append(field)


def validate(role, value):
    errors = list(Draft202012Validator(SCHEMAS[role]).iter_errors(value))
    if errors:
        error = errors[0]
        raise EngineError("MODEL_SCHEMA", f"{role}: {list(error.path)} ({error.validator})")
    return value
