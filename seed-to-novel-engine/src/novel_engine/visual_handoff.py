"""Publish verified novel canon for Visual without another model call."""

from copy import deepcopy

from .state_integrity import pending_items
from .util import EngineError, digest, load_json
from .visual_metadata import cast_candidates, entity_registry, visual_cues

POLICY = "storyengine_visual_handoff_v1"


def snapshot(store, audio_text=None, manifest=None):
    state, config = store.read(), store.config()
    if not state or state["active"]["chapter"] != config["total_chapters"]:
        return None
    output = store.root / "output"
    if audio_text is None:
        audio_text = (output / "full_novel_audio.txt").read_bytes()
    if manifest is None:
        path = output / "audio_manifest.json"
        manifest = load_json(path) if path.exists() else {}
    if manifest.get("policy") == "audio_script_3part_v1" and not manifest.get("script_complete"):
        return None
    sha = digest(audio_text)
    if manifest.get("audio_text_sha256", sha) != sha:
        raise EngineError("SOURCE_MISMATCH", "Visual handoff must bind the exact final spoken text")
    history = store.history()
    spoken = audio_text.decode("utf-8-sig") if isinstance(audio_text, bytes) else audio_text
    boundaries = []
    for path, commit in history:
        if commit["kind"] not in ("foundation", "chapter") and commit["chapter"] != 0:
            continue
        active = load_json(path / "active_state.json")
        if any(row["chapter"] == active["chapter"] for row in boundaries):
            continue
        boundaries.append({"chapter": active["chapter"], "time_mark": active["time_mark"],
                           "characters": active["characters"], "items": active["items"]})
    return {
        "policy": POLICY, "version": 1, "handoff_schema_extension": "v1.1_visual_metadata", "source_revision": store.pointer(),
        "source_sha256": sha, "body_sha256": digest(store.manuscript()),
        "seed_sha256": config["seed_sha256"], "language": config["language"],
        "characters": deepcopy(state["characters"]), "world": deepcopy(state["world"]),
        "visual_cues": visual_cues(spoken, state["characters"]),
        "entity_registry": entity_registry(deepcopy(state["world"]), boundaries),
        "cast_diagnostics": cast_candidates(spoken, state["characters"], state["world"]),
        "narration_rate": manifest.get("narration_rate", config.get("narration_rate", 160)),
        "chapter_boundaries": boundaries, "source_segments": deepcopy(manifest.get("segments", [])),
        "state_scope": "Chapter 0 is the initial state. Other boundaries are END-of-chapter states, never the appearance at every earlier sentence. Read the source for aging, flashbacks, clothes and injuries.",
        "appearance_scope": "A owns identity, names, role, motivation and established facts. B derives visual profiles from that canon and the final prose; unspecified visual design choices are not new story facts.",
        "state_uncertainties": pending_items(state),
        "item_custody_scope": "Legacy owner_id records the current holder anchor, not legal ownership. custody_ref distinguishes character, storage location, unowned and unresolved. An unresolved reference is not an established holder; use the exact source moment, never invent a transfer.",
    }


def read_project(path):
    """Read older complete projects through verified revisions, without exporting/mutating A."""
    from .storage import Store

    value = snapshot(Store(path))
    if value is None:
        raise EngineError("SOURCE_INCOMPLETE", "Complete the novel and its framing before illustrating")
    return value
