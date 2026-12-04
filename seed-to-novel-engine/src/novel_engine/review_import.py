"""Bind a user-supplied body review to the exact audio script they reviewed."""

from .editorial import audit_manuscript, load_checked, save_checked
from .framing import ensure_framing
from .micro_revision import revise_once
from .util import EngineError, atomic_write, digest, dumps, load_json, project_lock


def apply_review(engine, review_path, audio_hash):
    store = engine.store
    raw_notes = review_path.read_bytes()
    notes = raw_notes.decode("utf-8-sig").strip()
    if not notes:
        raise EngineError("EDITORIAL_INPUT", "The external review is empty")
    review_id = digest(dumps([audio_hash, digest(raw_notes)]))
    root = store.root / "temp/external_revision" / review_id
    with project_lock(store.root):
        state, config = store.read(), store.config()
        if (not state or state["active"]["chapter"] != config["total_chapters"]
                or config.get("workflow_policy") != "micro_scene_v1"):
            raise EngineError("EDITORIAL_INPUT", "External review needs a complete micro-scene novel")
        checkpoint = load_checked(root / "checkpoint.json")
        approved = store.root / "output/full_novel_audio.txt"
        manifest = load_json(store.root / "output/audio_manifest.json")
        current = store.pointer()
        candidates = (checkpoint.get("source_revision"), checkpoint.get("promotion_target")) if checkpoint else ()
        if current not in candidates and (
            not manifest.get("script_complete") or manifest.get("audio_text_sha256") != audio_hash
            or digest(approved.read_bytes()) != audio_hash
        ):
            raise EngineError("STALE_STATE", "Supplied review hash does not match a complete audio export")
        audit = store.editorial_review()
        if audit is None:
            audit = audit_manuscript(engine, state)
            store.commit(state, current, "editorial", editorial=audit)
        notes_copy = root / "external_review.md"
        if not notes_copy.is_file():
            atomic_write(notes_copy, raw_notes)
        result = revise_once(engine, state, audit, external_review={"id": review_id, "notes": notes})
        if result.get("resulting_revision") != store.pointer():
            raise EngineError("STALE_STATE", "Another revision replaced this review's result")
        if result["applied"]:
            ensure_framing(engine)
        store.export()
        finished_manifest = load_json(store.root / "output/audio_manifest.json")
        if not finished_manifest.get("script_complete"):
            raise EngineError("FRAMING_INPUT", "Revised body retained; the audio script still needs framing")
        ready = store.editorial_ready(store.editorial_review())
        store.set_status("COMPLETED" if ready else "COMPLETED_WITH_FINDINGS",
                         "External review processed. See external_review_result.json")
        receipt = {**result, "reviewed_audio_sha256": audio_hash,
                   "resulting_audio_sha256": finished_manifest["audio_text_sha256"]}
        save_checked(root / "result.json", receipt)
        atomic_write(store.root / "output/external_review_result.json", dumps(receipt))
        return receipt
