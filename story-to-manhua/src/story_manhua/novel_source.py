"""Pin A's canonical cast and source revision; B never reconstructs that identity list."""

import re
from copy import deepcopy

from .util import EngineError, digest, dumps, load_json

POLICY = "storyengine_visual_handoff_v1"


def validate_handoff(value, raw):
    if (not isinstance(value, dict) or value.get("policy") != POLICY or value.get("version") != 1
            or value.get("source_sha256") != digest(raw) or not isinstance(value.get("characters"), dict)
            or not isinstance(value.get("world"), dict) or not isinstance(value.get("chapter_boundaries"), list)):
        raise EngineError("SOURCE_MISMATCH", "Handoff must identify the exact spoken text and supported canonical contract")
    text_length = len(raw.decode("utf-8-sig"))
    previous = 0
    for segment in value.get("source_segments", []):
        if not isinstance(segment, dict):
            raise EngineError("SOURCE_MISMATCH", "Handoff segment must be an object")
        start, end = segment.get("start"), segment.get("end")
        if type(start) is not int or type(end) is not int or not previous <= start < end <= text_length:
            raise EngineError("SOURCE_MISMATCH", "Handoff segments must be ordered Python character ranges within the source")
        previous = end
    for identifier, character in value["characters"].items():
        if not isinstance(character, dict) or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", identifier) or character.get("id") != identifier or not character.get("name"):
            raise EngineError("NOVEL_HANDOFF", "A's character IDs/names are invalid")
    for required in ("source_revision", "source_segments", "state_scope", "appearance_scope"):
        if required not in value:
            raise EngineError("NOVEL_HANDOFF", "Handoff lacks required canonical metadata")
    return value


def load_portable(path, raw):
    # Portable mode verifies source binding, not authenticity against an absent A
    # revision tree. The project pins the imported snapshot for future resumes.
    return validate_handoff(load_json(path), raw)


def load_novel(path, raw):
    handoff = path / "output/visual_handoff.json"
    if handoff.is_file():
        value = load_json(handoff)
        marker = load_json(path / "output/export.json")
        if marker.get("visual_handoff_sha256") != digest(handoff.read_bytes()):
            raise EngineError("SOURCE_MISMATCH", "A's handoff export is incomplete or changed")
    else:
        try:
            from novel_engine.visual_handoff import read_project

            value = read_project(path)
        except ImportError as error:
            raise EngineError("NOVEL_HANDOFF", "Export visual_handoff.json with Novel 4.2+ before importing this project") from error
        except Exception as error:
            raise EngineError("NOVEL_HANDOFF", "A's verified canonical character snapshot could not be read") from error
    pointer = load_json(path / "ssot/CURRENT")
    if (value.get("policy") != POLICY or value.get("source_sha256") != digest(raw)
            or value.get("source_revision") != pointer or not isinstance(value.get("characters"), dict)):
        raise EngineError("SOURCE_MISMATCH", "A's character handoff must match the current edition and exact spoken text")
    if not re.fullmatch(r"[0-9]{6}-[a-f0-9]{12}", pointer.get("revision", "")):
        raise EngineError("SOURCE_MISMATCH", "A revision identifier is invalid")
    revision = path / "ssot/revisions" / pointer["revision"]
    commit = load_json(revision / "commit.json")
    if (digest((revision / "commit.json").read_bytes()) != pointer["manifest_sha256"]
            or digest((revision / "characters.json").read_bytes()) != commit.get("files", {}).get("characters.json")
            or load_json(revision / "characters.json") != value["characters"]):
        raise EngineError("SOURCE_MISMATCH", "Visual character identities differ from A's committed canon")
    if "world.json" in commit.get("files", {}) and (
        digest((revision / "world.json").read_bytes()) != commit["files"]["world.json"]
        or load_json(revision / "world.json") != value["world"]
    ):
        raise EngineError("SOURCE_MISMATCH", "Visual world differs from A's committed canon")
    return validate_handoff(value, raw)


def pinned(project, config):
    spec = config.get("novel_source")
    if not spec:
        return None
    value = load_json(project.root / "novel_source.json")
    if digest(dumps(value)) != spec["snapshot_sha256"] or value["source_sha256"] != config["source_sha256"]:
        raise EngineError("CORRUPT", "Pinned A character profile changed")
    return value


def bible_context(value):
    return {"source_revision": value["source_revision"], "characters": value["characters"],
            "world": value["world"], "state_scope": value["state_scope"],
            "appearance_scope": value["appearance_scope"],
            "initial_boundary": next((b for b in value["chapter_boundaries"] if b["chapter"] == 0), None),
            "visual_cues": value.get("visual_cues", {}), "entity_registry": value.get("entity_registry", {}),
            "cast_diagnostics": value.get("cast_diagnostics", {}),
            "state_uncertainties": value.get("state_uncertainties", []),
            "item_custody_scope": value.get("item_custody_scope", "Read item custody from the exact source moment.")}


def check_cast(bible, value, units):
    actual = {c["id"]: c for c in bible["characters"]}
    if set(actual) != set(value["characters"]):
        raise EngineError("MODEL_SCHEMA", "Visual profiles must preserve every A character ID, without adding another named identity")
    for identifier, character in actual.items():
        if character["name"] != value["characters"][identifier]["name"] or character["source_character_id"] != identifier:
            raise EngineError("MODEL_SCHEMA", "Visual profile renamed or remapped an A character")
        if bool(character["variants"]) != character["drawable"]:
            raise EngineError("MODEL_SCHEMA", "Drawable characters need variants; nonvisual identities must have none")
        for evidence in character["appearance_sources"]:
            if not 1 <= evidence["source_start"] <= evidence["source_end"] <= len(units):
                raise EngineError("MODEL_SCHEMA", "Appearance evidence must cite valid source-unit IDs")
    registry = value.get("entity_registry", {})
    for collection, registry_key in (("locations", "locations"), ("props", "props")):
        source = registry.get(registry_key, {})
        generated = {row["id"]: row for row in bible[collection]}
        for identifier, entity in source.items():
            if identifier not in generated or generated[identifier]["name"] != entity["name"]:
                raise EngineError("MODEL_SCHEMA", "Preserve A's registered location/prop IDs and names; add only genuinely new visual staging IDs")


def boundary_context(value, units):
    """Supply only preceding chapter checkpoints; never turn an ending state into an opening."""
    chapters = set()
    for segment in value["source_segments"]:
        if segment.get("kind") == "chapter" and any(u["start"] < segment["end"] and u["end"] > segment["start"] for u in units):
            chapters.add(segment["chapter"])
    return {"chapter_numbers": sorted(chapters), "preceding_boundaries": [deepcopy(b) for b in value["chapter_boundaries"] if b["chapter"] in {n - 1 for n in chapters}],
            "scope": value["state_scope"]}
