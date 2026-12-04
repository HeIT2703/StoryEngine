"""Visual completeness and read-only handoff verification."""

import hashlib
import json
import re
from pathlib import PurePosixPath

from .recovery import TRANSIENT
from .util import EngineError, digest, load_json


def interruption(state):
    error = state.get("last_error") or state.get("pipeline_error")
    if not error:
        return None
    details = error.get("details") or {}
    return {**error, "automatic_resume": error.get("code") in TRANSIENT
            and details.get("automatic_resume") is not False}


def readiness(manifest):
    reasons = []
    if manifest.get("phase") not in {"COMPLETED", "COMPLETED_UNREVIEWED"}:
        reasons.append("execution_not_complete")
    if not manifest.get("storyboard_complete") or not manifest.get("all_source_units_planned"):
        reasons.append("incomplete_source_coverage")
    frames = manifest.get("frames") or []
    if not frames or manifest.get("shots_planned") != len(frames) or any(
        frame.get("shot") != n or not frame.get("image") or not frame.get("sha256")
        for n, frame in enumerate(frames, 1)
    ):
        reasons.append("missing_frame_images")
    if manifest.get("character_variants_missing", 0):
        reasons.append("missing_character_references")
    if manifest.get("pipeline_error"):
        reasons.append("interruption")
    return {"ready_for_video": not reasons, "reasons": reasons,
            "files_verified_at_handoff": False,
            "audio_aligned": manifest.get("timing_policy") == "audio_cues_source_aligned",
            "image_content_verified": False, "image_review_policy": "single_pass_unreviewed"}


def verified_manifest(root, expected_sha256):
    from .engine import selected_index

    path = root / "output/video_manifest.json"
    raw = path.read_bytes()
    manifest_sha256 = digest(raw)
    if expected_sha256 and manifest_sha256 != expected_sha256.lower():
        raise EngineError("SOURCE_MISMATCH", "The visual manifest differs from the approved hash")
    manifest = json.loads(raw)
    if not isinstance(manifest, dict):
        raise EngineError("VISUAL_ASSET", "B manifest must be a JSON object")
    status = readiness(manifest)
    if not status["ready_for_video"]:
        raise EngineError("VISUAL_INCOMPLETE", "Visual handoff is incomplete", status)
    root = root.resolve()
    checked = {}

    def verify(asset, expected):
        relative = PurePosixPath(asset or ".")
        target = root.joinpath(*relative.parts).resolve()
        if (not asset or relative.is_absolute() or ".." in relative.parts or "\\" in asset
                or ":" in asset or root not in target.parents or target.suffix.lower() != ".png"
                or not re.fullmatch(r"[a-fA-F0-9]{64}", expected or "")):
            raise EngineError("VISUAL_ASSET", "Invalid visual asset path or checksum", {"image": asset})
        if target not in checked:
            try:
                with target.open("rb") as stream:
                    checked[target] = hashlib.file_digest(stream, "sha256").hexdigest()
            except OSError as error:
                raise EngineError("VISUAL_ASSET", "Visual asset unavailable", {"image": asset}) from error
        if checked[target] != expected.lower():
            raise EngineError("VISUAL_ASSET", "Visual asset checksum mismatch", {"image": asset})

    frames = manifest["frames"]
    for frame in frames:
        verify(frame["image"], frame["sha256"])
    clips = manifest.get("clips") or []
    if not clips:
        raise EngineError("VISUAL_ASSET", "Visual timeline is empty")
    for clip in clips:
        slot = clip.get("shot")
        if type(slot) is not int or not 1 <= slot <= len(frames) or clip.get("image") != frames[slot - 1]["image"]:
            raise EngineError("VISUAL_ASSET", "Clip does not reference the PNG of its shot", {"shot": slot})

    required = manifest.get("required_character_variants") or []
    if required:
        references = load_json(root / "output/character_manifest.json")
        if references.get("bible_sha256") != manifest.get("bible_sha256"):
            raise EngineError("VISUAL_ASSET", "Character manifest points to a different visual bible")
        for item in required:
            key = "character_" + item["character_id"] + "_" + item["variant_id"]
            entry = references["characters"].get(key, {})
            index = selected_index(entry)
            attempts = entry.get("attempts", [])
            if type(index) is not int or not 0 <= index < len(attempts):
                raise EngineError("VISUAL_ASSET", "Missing required character reference", {"reference": key})
            asset = attempts[index]
            verify(asset.get("path"), (asset.get("metadata") or {}).get("sha256"))
    return manifest, {
        **status, "files_verified_at_handoff": True, "manifest_sha256": manifest_sha256,
        "verified_unique_pngs": len(checked), "frame_count": len(frames), "required_references": len(required),
    }
