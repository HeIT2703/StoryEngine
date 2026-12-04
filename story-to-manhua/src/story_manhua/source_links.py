"""Mechanical source metadata only; never infer or rewrite image content."""

from collections import Counter, defaultdict
from copy import deepcopy

from .util import EngineError

POLICY = "visual_source_ids_v2"


def source_error(message, **details):
    raise EngineError("MODEL_SCHEMA", message, details)


def normalize_shots(value, units, *, ranges=False):
    """Recover exact legacy document offsets and derive per-unit idea ordinals.

    A range is converted only if it matches one entire input unit AND its quote
    is in that unit. Ambiguous, crossed, guessed or paraphrased links stay errors.
    Raw provider responses are retained; only this deep copy can be normalized.
    """
    result, changes = deepcopy(value), []
    if not isinstance(result, dict) or not isinstance(result.get("shots"), list):
        return result, changes
    allowed = {u["id"] for u in units}
    offsets = defaultdict(list)
    for unit in units:
        if "start" in unit and "end" in unit:
            offsets[(unit["start"], unit["end"])].append(unit)
    counts = Counter()
    for index, shot in enumerate(result["shots"]):
        if not isinstance(shot, dict):
            continue
        start, end = shot.get("source_start"), shot.get("source_end")
        if type(start) is not int or type(end) is not int:
            continue
        # Valid unit IDs always take precedence over possible character offsets.
        if not (start in allowed and end in allowed):
            matches = offsets.get((start, end), [])
            quote = shot.get("idea_source_quote")
            if len(matches) == 1 and isinstance(quote, str) and quote and quote in matches[0]["text"]:
                unit = matches[0]["id"]
                shot["source_start"] = shot["source_end"] = unit
                changes.append({"shot_index": index, "field": "source_start/end",
                                "before": [start, end], "after": [unit, unit],
                                "reason": "exact_unique_document_span_and_quote"})
                updates = shot.get("continuity_updates", [])
                if isinstance(updates, list):
                    for n, update in enumerate(updates):
                        if (isinstance(update, dict) and type(update.get("source_unit")) is int
                                and update["source_unit"] == start):
                            update["source_unit"] = unit
                            changes.append({"shot_index": index, "field": f"continuity_updates/{n}/source_unit",
                                            "before": start, "after": unit,
                                            "reason": "same_exact_document_span"})
                start = end = unit
        if (start == end and start in allowed) or (ranges and start in allowed and end in allowed and start <= end):
            ordinal_key = (start, end) if ranges else start
            counts[ordinal_key] += 1
            # Missing/malformed fields remain schema errors; valid integers are
            # metadata derived from the ordered list, never creative decisions.
            if type(shot.get("idea_index")) is int and shot["idea_index"] > 0 and shot["idea_index"] != counts[ordinal_key]:
                changes.append({"shot_index": index, "field": "idea_index", "before": shot["idea_index"],
                                "after": counts[ordinal_key], "reason": "ordered_views_within_source_range" if ranges else "ordered_ideas_within_source_unit"})
                shot["idea_index"] = counts[ordinal_key]
    return result, changes
