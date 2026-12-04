"""Machine-readable actor ownership inside agent-authored MOSS Layout captions."""

import re

from .util import EngineError

POLICY = "actor_regions_v1"
MARKER = re.compile(r"^@actor\(([a-z][a-z0-9_]{0,47})\)\s*")


def split(caption):
    match = MARKER.match(caption)
    return (match[1], caption[match.end():]) if match else (None, caption)


def check(shot):
    if shot.get("prompt_format") != "layout":
        return
    expected = [r["character_id"] for r in shot["character_refs"]]
    actual = []
    for index, row in enumerate(shot["layout_items"]):
        actor, caption = split(row["caption"])
        if "@actor" in row["caption"] and actor is None:
            raise EngineError("MODEL_SCHEMA", "Actor region marker must begin its object caption",
                              {"layout_item": index, "allowed_actor_ids": expected})
        if actor:
            if row["label"] != "object" or not caption.strip():
                raise EngineError("MODEL_SCHEMA", "An actor region needs a nonempty object caption", {"layout_item": index})
            actual.append(actor)
    if sorted(actual) != sorted(expected):
        raise EngineError("MODEL_SCHEMA", "Layout needs exactly one owned region for each declared actor",
                          {"expected_actor_ids": expected, "actual_actor_ids": actual,
                           "instruction": "Prefix each actor's single object caption with @actor(exact_id). Keep props/text untagged; do not duplicate a person."})
