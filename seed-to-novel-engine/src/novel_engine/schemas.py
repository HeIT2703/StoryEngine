"""Closed, fully required JSON Schemas for structured Codex output."""

from copy import deepcopy

from jsonschema import Draft202012Validator

from .audio import CHECKS as AUDIO_CHECKS
from .reader_quality import CRITERIA, DIAGNOSTICS
from .util import EngineError


def string(limit=1200, minimum=1):
    result = {"type": "string", "minLength": minimum}
    if limit is not None:
        result["maxLength"] = limit
    return result


def integer(low=0, high=10000):
    return {"type": "integer", "minimum": low, "maximum": high}


def array(item, limit=80, minimum=0):
    result = {"type": "array", "items": deepcopy(item), "minItems": minimum}
    if limit is not None:
        result["maxItems"] = limit
    return result


def obj(**fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


ID = {"type": "string", "pattern": "^[a-z][a-z0-9_]{0,47}$"}
BOOL = {"type": "boolean"}
QUOTE = string(700, 8)
CHARACTER = obj(
    id=ID,
    name=string(100),
    role=string(100),
    motivation=string(500),
    flaw=string(400),
    voice=string(400),
    arc=string(600),
)
LOCATION = obj(id=ID, name=string(100), description=string(500))
STATUS = obj(
    character_id=ID,
    location_id=ID,
    condition=string(400),
    alive=BOOL,
    rank=string(100),
    skills=array(string(120), 20),
)
ITEM = obj(id=ID, name=string(100), owner_id=ID, quantity=integer(0, 1000))
FACT = obj(id=ID, description=string(600))
KNOWLEDGE = obj(character_id=ID, fact_ids=array(ID, 80))
THREAD = obj(
    id=ID, promise=string(600), setup_chapter=integer(1, 40), payoff_chapter=integer(1, 40), mandatory=BOOL
)
BEAT = obj(
    location_id=ID,
    character_ids=array(ID, 12, 1),
    objective=string(400),
    obstacle=string(400),
    change=string(400),
    emotional_shift=string(300),
)
CHAPTER = obj(
    chapter=integer(1, 40),
    title=string(None),
    goal=string(500),
    conflict=string(500),
    turn=string(500),
    consequence=string(500),
    character_ids=array(ID, 12, 1),
    location_ids=array(ID, 8, 1),
    thread_ids=array(ID, 20),
    beats=array(BEAT, 5),
)
CONTRACT = obj(
    central_question=string(500),
    central_conflict=string(800),
    ending_type=string(100),
    ending_summary=string(1200),
    protagonist_arc=string(800),
    emotional_promise=string(500),
)
BLUEPRINT = obj(
    title=string(None),
    sub_genres=array(string(80), 4),
    story_contract=CONTRACT,
    world_rules=array(string(600), 12, 1),
    allows_resurrection=BOOL,
    style=obj(pov=string(200), tone=string(300), dialogue_notes=array(string(300), 12)),
    characters=array(CHARACTER, 40, 1),
    locations=array(LOCATION, 40, 1),
    initial_state=obj(
        time_mark=string(200),
        characters=array(STATUS, 40, 1),
        items=array(ITEM, 80),
        facts=array(FACT, 120),
        knowledge=array(KNOWLEDGE, 40),
        audience_known=array(ID, 120),
    ),
    threads=array(THREAD, 40, 1),
    chapters=array(CHAPTER, 40, 2),
)
ARC = obj(chapters=array(CHAPTER, 10, 1))
DRAFT = obj(title=string(None), text=string(None))


def with_evidence(schema):
    return obj(**deepcopy(schema["properties"]), evidence=QUOTE)


DELTA = obj(
    time_mark=string(200),
    new_characters=array(with_evidence(CHARACTER), 8),
    new_locations=array(with_evidence(LOCATION), 8),
    character_changes=array(with_evidence(STATUS), 40),
    new_items=array(with_evidence(ITEM), 15),
    item_changes=array(obj(item_id=ID, owner_id=ID, quantity=integer(0, 1000), evidence=QUOTE), 40),
    new_facts=array(with_evidence(FACT), 20),
    knowledge_additions=array(with_evidence(KNOWLEDGE), 40),
    audience_additions=array(obj(fact_id=ID, evidence=QUOTE), 40),
    new_threads=array(with_evidence(THREAD), 5),
    thread_changes=array(
        obj(thread_id=ID, status={"type": "string", "enum": ["open", "resolved"]}, evidence=QUOTE), 40
    ),
)
SCORE = integer(1, 5)
REVIEW = obj(
    verdict={"type": "string", "enum": ["PASS", "REPAIR_NEEDED"]},
    issues=array(
        obj(
            severity={"type": "string", "enum": ["critical", "major", "minor"]},
            category={
                "type": "string",
                "enum": [
                    "continuity",
                    "causality",
                    "pacing",
                    "voice",
                    "emotion",
                    "closure",
                    "grounding",
                    "user_rules",
                    "style",
                ],
            },
            description=string(600),
            evidence=string(700, 0),
            recommendation=string(600),
        ),
        20,
    ),
    scores=obj(
        causality=SCORE,
        character_voice=SCORE,
        emotional_progression=SCORE,
        pacing=SCORE,
        prose_specificity=SCORE,
    ),
    opening_grounded=BOOL,
    central_conflict_resolved=BOOL,
    ending_earned=BOOL,
    summary=string(None),
    memory_summary=string(None),
    state_delta=DELTA,
)
SMOKE = obj(ok=BOOL, marker={"type": "string", "enum": ["NOVEL_V3"]})
EDITORIAL_ISSUE = obj(
    severity={"type": "string", "enum": ["critical", "major", "minor"]},
    category={
        "type": "string",
        "enum": [
            "seed_fidelity",
            "causality",
            "continuity",
            "resource_setup",
            "payoff",
            "character",
            "pacing",
            "voice",
            "other",
        ],
    },
    chapters=array(integer(1, 40), 40),
    description=string(800),
    evidence=string(1000, 0),
    recommendation=string(800),
)
SEED_PROMISE = obj(
    id=ID,
    promise=string(700),
    importance={"type": "string", "enum": ["core", "supporting"]},
    planned_delivery=string(900),
)
SEED_ANCHOR = obj(fact=string(700), planned_treatment=string(900))
PLAN_REVIEW = obj(
    verdict={"type": "string", "enum": ["PASS", "REPAIR_NEEDED"]},
    summary=string(1500),
    seed_promises=array(SEED_PROMISE, 20, 1),
    seed_anchors=array(SEED_ANCHOR, 12),
    issues=array(EDITORIAL_ISSUE, 12),
)
MANUSCRIPT_REVIEW = obj(
    verdict={"type": "string", "enum": ["PASS", "REPAIR_NEEDED"]},
    summary=string(1800),
    scores=obj(seed_fidelity=SCORE, causality=SCORE, character_voice=SCORE, pacing=SCORE, payoff=SCORE),
    issues=array(EDITORIAL_ISSUE, 12),
)
READER_CHECK = obj(
    assessment={
        "type": "string",
        "enum": ["strong", "adequate", "concern", "not_applicable", "insufficient_scope"],
    },
    observation=string(600),
    evidence=string(700, 0),
)
READER_REVIEW = obj(
    **deepcopy(MANUSCRIPT_REVIEW["properties"]),
    reader_experience=obj(
        genre_lens=string(900),
        criteria=obj(**{key: deepcopy(READER_CHECK) for key in CRITERIA}),
        diagnostics=obj(**{key: deepcopy(READER_CHECK) for key in DIAGNOSTICS}),
        pitch=string(500),
        discussion_prompt=string(500, 0),
    ),
)
MANUSCRIPT_EDIT_PLAN = obj(
    summary=string(1500),
    story_contract=CONTRACT,
    seed_anchors=array(SEED_ANCHOR, 12),
    chapters=array(obj(chapter=integer(1, 40), revise=BOOL, change_brief=string(1500)), 40, 2),
)
AUDIO_READER_REVIEW = obj(
    **deepcopy(READER_REVIEW["properties"]),
    audio_experience=obj(
        checks=obj(**{key: deepcopy(READER_CHECK) for key in AUDIO_CHECKS}),
        continuity_anchors=array(
            obj(
                kind={
                    "type": "string",
                    "enum": ["economy", "ability", "calendar", "setup", "identity", "movement"],
                },
                subject=string(120),
                chapter=integer(1, 40),
                claim=string(400),
                evidence=string(500, 8),
            ),
            32,
        ),
    ),
)
SCHEMAS = {
    "blueprint": BLUEPRINT,
    "plan_review": PLAN_REVIEW,
    "plan_repair": BLUEPRINT,
    "manuscript_review": MANUSCRIPT_REVIEW,
    "reader_review": READER_REVIEW,
    "audio_reader_review": AUDIO_READER_REVIEW,
    "manuscript_edit_plan": MANUSCRIPT_EDIT_PLAN,
    "final_chapter_repair": DRAFT,
    "state_repair": DELTA,
    "arc": ARC,
    "writer": DRAFT,
    "repair": DRAFT,
    "review": REVIEW,
    "smoke": SMOKE,
}

from .micro_schemas import schemas as micro_schemas  # noqa: E402

SCHEMAS.update(micro_schemas(SCHEMAS))


def validate(role, value, schema=None):
    errors = sorted(Draft202012Validator(schema or SCHEMAS[role]).iter_errors(value), key=lambda e: str(e.path))
    if errors:
        first = errors[0]
        # For a nullable object union, report the object error instead of the generic
        # "anyOf" error and the expected failure of the null branch.
        if first.validator == "anyOf" and isinstance(first.instance, dict):
            object_errors = [error for error in first.context if error.validator != "type"]
            if object_errors:
                first = object_errors[0]
        path = ".".join(map(str, first.absolute_path)) or "root"
        detail = str(first.validator)
        if first.validator == "required":
            absent = [key for key in first.validator_value if key not in first.instance]
            detail += ": missing " + ", ".join(absent)
        elif first.validator == "maxItems":
            detail += f": {len(first.instance)} items; maximum {first.validator_value}"
        # Do not echo provider output into a terminal or error log.
        raise EngineError("MODEL_SCHEMA", f"{role}: invalid {path} ({detail})")
    return value
