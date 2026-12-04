"""Reject partial B production handoffs before writing a C project."""

from .util import EngineError


def validate(board, source, *, allow_partial=False):
    reasons = []
    if board.get("phase") not in (None, "COMPLETED", "COMPLETED_UNREVIEWED"):
        reasons.append("B phase is " + str(board["phase"]))
    for field in ("storyboard_complete", "all_source_units_planned"):
        if board.get(field) is False:
            reasons.append(field + " is false")
    if board.get("pipeline_error"):
        reasons.append("B has a recorded interruption")
    frames = board.get("frames", [])
    spans = sorted((f.get("source_character_start"), f.get("source_character_end"))
                   for f in frames if f.get("image") and type(f.get("source_character_start")) is int
                   and type(f.get("source_character_end")) is int)
    cursor, missing = 0, []
    for start, end in spans:
        if not 0 <= start < end <= len(source):
            raise EngineError("VISUAL_OFFSETS", "Visual source range is outside this manuscript")
        if start > cursor and source[cursor:start].strip():
            missing.append([cursor, start])
        cursor = max(cursor, end)
    if source[cursor:].strip():
        missing.append([cursor, len(source)])
    if missing:
        reasons.append("Spoken source is not fully illustrated")
    result = {"ready_for_production": not reasons, "reasons": reasons,
              "missing_source_ranges": missing, "mode": "partial_preview" if allow_partial else "production"}
    if reasons and not allow_partial:
        raise EngineError("VISUAL_INCOMPLETE", "B is incomplete; production video import refused", result)
    return result
