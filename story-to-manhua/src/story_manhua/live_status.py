"""Small rebuildable progress views; durable asset receipts remain recovery truth."""


POLICY = "durable_status_periodic_exports_v1"
FINAL_PHASES = {"COMPLETED", "COMPLETED_UNREVIEWED", "COMPLETED_WITH_MISSING_IMAGES",
                "BATCH_COMPLETE", "PLANNED", "STORYBOARD_PARTIAL", "INTERRUPTED", "PAUSED"}


def image_errors(state):
    active, history = [], []
    for key, entry in state.get("assets", {}).items():
        selected = entry.get("approved") if entry.get("approved") is not None else entry.get("selected")
        complete = selected is not None and not entry.get("local_image_missing")
        for attempt in entry.get("attempts", []):
            error = attempt.get("recovery_error") or attempt.get("generation_error") or attempt.get("preparation_error")
            if error:
                row = {"asset": key, "error": error, "resolved": complete}
                (history if complete else active).append(row)
    return active, history


def counts(state, config=None):
    from .anchor_identity import enabled as anchored
    from .engine import selected_index

    boards = state.get("boards", {})
    shots = [shot for key in sorted(boards, key=int) for shot in boards[key]]
    assets = state.get("assets", {})
    entries = [assets.get(f"shot_{n:05d}", {}) for n in range(1, len(shots)+1)]
    generated = sum(selected_index(entry) is not None for entry in entries)
    approved = sum(selected_index(entry) is not None and entry.get("approved") is not None for entry in entries)
    missing = sum(selected_index(entry) is None and (entry.get("local_image_missing") or any(
        a.get("generation_started") or a.get("preparation_error") for a in entry.get("attempts", []))) for entry in entries)
    refs = {(r["character_id"], r["variant_id"]) for shot in shots for r in shot.get("character_refs", [])}
    for char in state.get("bible", {}).get("characters", []):
        if char["variants"] and any(c == char["id"] for c, _ in refs):
            root = char["anchor_variant_id"] if anchored(config or {}) else char["variants"][0]["id"]
            refs.add((char["id"], root))
    missing_refs = sum(selected_index(assets.get(f"character_{c}_{v}", {})) is None for c, v in refs)
    return {"shots_planned": len(shots), "shots_generated": generated, "shots_missing": missing,
            "shots_pending": len(shots)-generated-missing, "shots_remaining": len(shots)-generated,
            "shots_approved": approved, "shots_unreviewed": generated-approved,
            "character_variants_missing": missing_refs}


def view(state, config=None):
    active, history = image_errors(state)
    return {"policy": POLICY, "config_sha256": state["config_sha256"],
            "checkpoint_sequence": state.get("checkpoint_sequence", 0),
            "updated_at": state.get("updated_at"), "phase": state["phase"], **counts(state, config),
            "pipeline_progress": state.get("pipeline_progress"), "planning_progress": state.get("planning_progress"),
            "visual_design_progress": state.get("visual_design_progress"),
            "planning_prefetch": state.get("planning_prefetch"), "last_error": state.get("last_error"),
            "image_errors": active, "image_error_history": history,
            "image_content_verified": False}
