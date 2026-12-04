"""Optional C introduction brief; only source/ID checks, no image QA."""

import re

from .util import EngineError, digest, load_json


def load_brief(path, source_bytes, source_text):
    brief = load_json(path)
    if brief.get("version") != 2 or brief.get("source_sha256") != digest(source_bytes):
        raise EngineError("SOURCE_MISMATCH", "Intro brief must match the exact story source")
    requests = brief.get("visual_requests")
    if not isinstance(requests, list) or len(requests) > 30:
        raise EngineError("INPUT", "Intro brief needs at most 30 visual requests")
    seen = set()
    for r in requests:
        ident = r.get("id", "")
        a, b = r.get("source_character_start"), r.get("source_character_end")
        if (
            not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", ident)
            or ident in seen
            or type(a) is not int
            or type(b) is not int
            or not 0 <= a < b <= len(source_text)
            or any(
                not isinstance(r.get(k), str) or not r[k].strip()
                for k in ("visual_brief", "framing", "purpose")
            )
        ):
            raise EngineError("INPUT", "Invalid intro request ID, source range or description")
        seen.add(ident)
    return brief


def batch_requests(brief, units, batch):
    # Anchor each request to exactly one batch, including whitespace between source units.
    a = 0 if batch[0]["id"] == 1 else batch[0]["start"]
    next_id = batch[-1]["id"]
    b = units[next_id]["start"] if next_id < len(units) else float("inf")
    return [r for r in brief["visual_requests"] if a <= r["source_character_start"] < b]


def check_requests(shots, requests, units=None):
    allowed = {r["id"] for r in requests}
    by_id = {r["id"]: r for r in requests}
    used = set()
    for shot in shots:
        ids = shot["directing_request_ids"]
        if len(ids) != len(set(ids)) or not set(ids) <= allowed:
            raise EngineError("MODEL_SCHEMA", "Unknown or duplicate C request ID in shot")
        if units:
            span = [u for u in units if shot["source_start"] <= u["id"] <= shot["source_end"]]
            for ident in ids:
                r = by_id[ident]
                if not span or not (
                    span[0]["start"] < r["source_character_end"]
                    and r["source_character_start"] < span[-1]["end"]
                ):
                    raise EngineError("MODEL_SCHEMA", "C request and shot source ranges do not overlap")
        used.update(ids)
    if used != allowed:
        raise EngineError("MODEL_SCHEMA", "Storyboard must map every supplied C request to a source shot")
