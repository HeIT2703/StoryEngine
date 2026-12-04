"""Sentence coverage is layout; agents choose the actual visual ideas and staging."""

import math

from .semantic_shots import POLICY as SEMANTIC_POLICY
from .semantic_shots import enabled as semantic
from .util import EngineError

POLICY = "sentence_idea_v1"


def dense(config):
    return config.get("shot_policy") in (POLICY, SEMANTIC_POLICY)


def unit_guidance(units, config):
    result = []
    for unit in units:
        segment = next((s for s in config.get("source_segments", []) if unit["start"] < s["end"] and unit["end"] > s["start"]), {})
        kind = segment.get("kind", "chapter")
        target = config.get("intro_seconds_per_shot", 2.5) if kind == "intro" else config["target_seconds_per_shot"]
        estimated = len(unit["text"].split()) * 60 / config["narration_rate"]
        row = {"source_unit": unit["id"], "segment_kind": kind,
                       "estimated_seconds": estimated, "target_seconds_per_shot": target,
                       "timing_is_estimated": True}
        if semantic(config):
            row["segment_id"] = segment.get("id", f"{kind}_{segment.get('chapter', '')}")
            row["rhythm"] = "heightened_opening" if kind == "intro" else "hold_compatible_sentences_together"
            if config.get("screen_coverage_policy") == "cinematic_readability_v1" and kind != "intro":
                row["rhythm"] = "follow_observable_scene_changes"
        else:
            row["suggested_shots"] = max(1, math.ceil(estimated / target))
        result.append(row)
    return result


def check_dense(shots, config=None):
    if semantic(config or {}):
        from .semantic_shots import check_layout

        return check_layout(shots)
    indices = {}
    for shot in shots:
        unit = shot["source_start"]
        if shot["source_end"] != unit:
            raise EngineError("MODEL_SCHEMA", "Each dense storyboard image must map to one sentence/unit; never merge different sentences")
        indices[unit] = indices.get(unit, 0) + 1
        if shot["idea_index"] != indices[unit]:
            raise EngineError("MODEL_SCHEMA", "Idea indices must be ordered 1..N separately within each source sentence")
