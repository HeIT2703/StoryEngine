"""Source coordinates, batch layout and visibility; no artistic verdicts."""

import re

from .shot_policy import unit_guidance
from .util import EngineError

POLICY = "visual_beats_v2"
HIDDEN_FACE = {"hands_only", "feet_only", "rear_view", "silhouette"}


def enabled(config):
    return config.get("visual_beat_policy") == POLICY


def face_reference(ref):
    return ref.get("face_visible_in_shot", True) and ref.get("framing_part") not in HIDDEN_FACE


def batches(units, config):
    """Deterministic boundaries keep partial runs/resumes on the same board IDs."""
    if not enabled(config):
        size = config["batch_units"]
        return [units[i:i + size] for i in range(0, len(units), size)]
    guidance = unit_guidance(units, config)
    result, batch, budget, kind = [], [], 0, None
    for unit, guide in zip(units, guidance, strict=True):
        limit = min(config["batch_units"], 6) if guide["segment_kind"] == "intro" else config["batch_units"]
        count = guide.get("suggested_shots", 0)
        if batch and (kind != guide["segment_kind"] or len(batch) >= limit or budget + count > 40):
            result.append(batch)
            batch, budget = [], 0
        batch.append(unit)
        budget += count
        kind = guide["segment_kind"]
    if batch:
        result.append(batch)
    return result


def anchor_shots(shots, units, config):
    """Resolve exact quotes into Python offsets; repeated views may share a phrase."""
    lookup = {u["id"]: u for u in units}
    previous, counts = {}, {}
    for shot in shots:
        unit = lookup[shot["source_start"]]
        quote = shot["idea_source_quote"]
        start, end = shot["idea_char_start"], shot["idea_char_end"]
        floor = previous.get(unit["id"], 0)
        if not (floor <= start < end <= len(unit["text"]) and unit["text"][start:end] == quote):
            matches = [m.start() for m in re.finditer(re.escape(quote), unit["text"]) if m.start() >= floor]
            if len(matches) != 1:
                raise EngineError("MODEL_SCHEMA", "Each visual idea needs an unambiguous verbatim source quote in order",
                                  {"source_unit": unit["id"], "quote": quote, "minimum_character_start": floor,
                                   "match_count": len(matches), "expected": "An exact unique passage inside this source unit at or after the previous idea"})
            start, end = matches[0], matches[0] + len(quote)
        shot.update(idea_char_start=start, idea_char_end=end)
        previous[unit["id"]] = start
        counts[unit["id"]] = counts.get(unit["id"], 0) + 1
        for ref in shot["character_refs"]:
            if ref["framing_part"] in HIDDEN_FACE and ref["face_visible_in_shot"]:
                raise EngineError("MODEL_SCHEMA", "A hidden-face crop must set face_visible_in_shot=false")
    for guide in unit_guidance(units, config):
        # Image layout only: this never accepts/rejects a novel for estimated length.
        if guide["segment_kind"] == "intro" and counts.get(guide["source_unit"], 0) < guide.get("suggested_shots", 0):
            raise EngineError("MODEL_SCHEMA", "Intro layout must supply its requested visual beats without inventing events")


def idea_weights(unit, shots):
    fallback = [float(s.get("duration_weight", 1)) for s in shots]
    spans = [(s.get("idea_char_start"), s.get("idea_char_end")) for s in shots]
    previous, lengths = 0, []
    for start, end in spans:
        if type(start) is not int or type(end) is not int or not previous <= start < end <= len(unit["text"]):
            return fallback
        lengths.append(len(unit["text"][start:end].split()))
        previous = start
    total_l, total_w = sum(lengths), sum(fallback)
    if not total_l:
        return fallback
    return [0.7 * length / total_l + 0.3 * weight / total_w
            for length, weight in zip(lengths, fallback, strict=True)]
