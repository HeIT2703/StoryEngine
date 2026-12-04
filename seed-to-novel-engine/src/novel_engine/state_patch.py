"""Expand explicit field patches using the exact prior state, never inferred facts."""

from copy import deepcopy

from .util import EngineError

POLICY = "character_field_patch_v1"
ROLE = "state_extractor_patch_v1"
FIELDS = ("location_id", "condition", "alive", "rank", "skills")


def expand(value, state):
    result = deepcopy(value)
    for change in result["state_delta"]["character_changes"]:
        previous = state["active"]["characters"].get(change["character_id"])
        for field in FIELDS:
            if change[field] is None:
                if previous is None or field not in previous:
                    raise EngineError("MODEL_SCHEMA", "A new character needs explicit status; null cannot invent it")
                change[field] = deepcopy(previous[field])
    return result
