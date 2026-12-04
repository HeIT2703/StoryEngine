from copy import deepcopy

from .reader_quality import with_reader_quality
from .util import EngineError, digest, dumps


def chapter_context(store, state, chapter, config, profile_hints=None):
    outline = state["roadmap"]["chapters"][str(chapter)]
    relevant = set(outline["character_ids"])
    active = state["active"]
    profiles = {**(profile_hints or {}), **state["characters"]}
    missing = {
        "characters": sorted(relevant - profiles.keys()),
        "locations": sorted(set(outline["location_ids"]) - state["world"]["locations"].keys()),
        "threads": sorted(set(outline["thread_ids"]) - active["threads"].keys()),
    }
    detail = ", ".join(f"{kind}={ids}" for kind, ids in missing.items() if ids)
    if detail:
        raise EngineError("CANON_REFERENCE", f"Chapter {chapter} has missing roadmap references: {detail}")
    previous = store.last_text()
    target = config["chapter_target"]
    context = {
        "language": config["language"],
        "base_genres": config["base_genres"],
        "custom_rules": config["custom_rules"],
        "chapter": chapter,
        "total_chapters": config["total_chapters"],
        "counting_unit": config["unit"],
        "world": deepcopy(state["world"]),
        "current_chapter": deepcopy(outline),
        "next_chapters": [
            deepcopy(state["roadmap"]["chapters"][str(k)])
            for k in range(chapter + 1, min(chapter + 3, config["total_chapters"] + 1))
        ],
        "character_profiles": {cid: deepcopy(profiles[cid]) for cid in sorted(relevant)},
        "identity_registry": [
            {"id": cid, "name": profile["name"], "status": deepcopy(active["characters"][cid])}
            for cid, profile in sorted(state["characters"].items())
        ],
        "prior_canon": {
            key: deepcopy(active[key])
            for key in ("time_mark", "items", "facts", "knowledge", "audience_known", "threads")
        },
        "memory_summary": active["memory_summary"],
        "recent_summaries": active["recent_summaries"],
        "previous_passage": previous,
    }
    if config.get("length_policy") == "estimate_only":
        context.update(length_target=target, length_policy="estimate_only")
    else:
        # Keep pre-3.2 checkpoint fingerprints stable. The reviewer treats this
        # legacy field as an estimate too; it is never an acceptance boundary.
        tolerance = config.get("length_tolerance", 0.09)
        context["length_range"] = [round(target * (1 - tolerance)), round(target * (1 + tolerance))]
    if state["world"].get("design_findings"):
        context["design_findings"] = deepcopy(state["world"]["design_findings"])
    if config.get("workflow_policy") == "micro_scene_v1":
        context["archived_canon"] = {
            "facts": deepcopy(active.get("archived_facts", {})),
            "knowledge": deepcopy(active.get("archived_knowledge", {})),
            "policy": "Archived truth and remembered knowledge remain authoritative; archival is not amnesia",
        }
    if config.get("completion_policy") == "deliver_draft_v1":
        context["completion_policy"] = "deliver_draft_v1"
    if active.get("pending_item_changes"):
        context["unresolved_item_changes"] = deepcopy(active["pending_item_changes"])
        context["unresolved_state_guidance"] = "These source-backed updates have unresolved IDs. Read their evidence and prior prose; do not treat an unresolved reference as proof of a holder or discard the underlying event. Resolve supported identities in the normal state extraction."
    with_reader_quality(context, config)
    if config.get("memory_policy") != "full_history_v1":
        # Compatibility identity only: preserve old saved checkpoint fingerprints.
        # Engine.call replaces this view with complete committed prose/summaries
        # before dispatch. It is never the memory window sent to a model.
        context["previous_passage"] = " ".join(previous.split()[-300:])
    return context


def fingerprint(context):
    return digest(dumps(context))


def equivalent_context(left, right):
    """Pre-3.2 registry order depended on whether state was loaded from disk."""

    def stable(value):
        value = deepcopy(value)
        value["identity_registry"] = sorted(value.get("identity_registry", []), key=lambda item: item["id"])
        return value

    return stable(left) == stable(right)
