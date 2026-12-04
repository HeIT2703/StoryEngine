"""Separate successful transport from accepted source-linked model output."""

import uuid
from pathlib import Path

from .source_links import POLICY
from .util import atomic_write, digest, dumps, utc_now


def record(root, role, metadata, raw, *, attempt=0, changes=(), error=None, origin="dispatch"):
    key = metadata.get("request_sha256")
    if not key:
        return
    row = {"request_sha256": key, "response_sha256": metadata.get("response_sha256"),
           "role": role, "contract": "source_resolved_v1" if role in {"scene_shots_v6", "scene_shots_v7", "scene_shots_v8", "scene_shot_patch_v1", "scene_shot_patch_v2", "scene_shot_patch_v3", "scene_shot_patch_v4"} else POLICY, "checked_at": utc_now(),
           "status": "rejected" if error else "accepted", "origin": origin,
           "format_recovery_attempt": attempt, "normalizations": list(changes),
           "dispatch_attempt_id": metadata.get("dispatch_attempt_id")}
    if metadata.get("row_repairs"):
        row["row_repairs"] = metadata["row_repairs"]
    if error:
        row["error"] = {"code": error.code, "message": str(error), "details": error.details}
        # Keep every rejected raw response even if a fresh dispatch replaces the
        # hot cache for this exact request. Transport token ledgers remain intact.
        row["raw_response"] = raw
    else:
        row["normalized_response_sha256"] = digest(dumps(raw))
    root = Path(root)
    atomic_write(root / "validations" / (uuid.uuid4().hex + ".json"), dumps(row))
    marker = {k: v for k, v in row.items() if k != "raw_response"}
    atomic_write(root / key / "validation.json", dumps(marker))
