"""Preserve source-backed identities used later in the rebuilt edition."""

from .editorial import load_checked, save_checked
from .util import EngineError, atomic_write, dumps


def entities(state):
    return {
        "new_characters": state["characters"],
        "new_locations": state["world"]["locations"],
        "new_items": state["active"]["items"],
    }


def source_requirements(chapters, roadmap):
    """Index declarations from the verified source by later outline and delta usage."""
    people, places, items = set(), set(), set()
    result = {}
    for number, row in reversed(list(chapters.items())):
        delta = row["qa"]["report"]["state_delta"]
        required = {
            "new_characters": people.copy(), "new_locations": places.copy(), "new_items": items.copy(),
        }
        statuses = {change["character_id"]: change for change in delta["character_changes"]}
        for item in delta["new_items"]:
            if item["id"] in items:
                required["new_characters"].add(item["owner_id"])
                required["new_locations"].add(item["owner_id"])
        for change in statuses.values():
            if change["character_id"] in required["new_characters"]:
                required["new_locations"].add(change["location_id"])
        references = []
        for field, identifiers in required.items():
            for declaration in delta[field]:
                identifier = declaration["id"]
                if identifier in identifiers and declaration.get("evidence"):
                    reference = {"field": field, "declaration": declaration}
                    if field == "new_characters" and identifier in statuses:
                        reference["source_status"] = statuses[identifier]
                    references.append(reference)
        if references:
            result[number] = references

        outline = roadmap["chapters"][str(number)]
        people.update(outline["character_ids"])
        places.update(outline["location_ids"])
        people.update(statuses)
        places.update(change["location_id"] for change in statuses.values())
        people.update(change["character_id"] for change in delta["knowledge_additions"])
        items.update(change["item_id"] for change in delta["item_changes"])
        for item in [*delta["new_items"], *delta["item_changes"]]:
            people.add(item["owner_id"])
            places.add(item["owner_id"])
    return result


def missing_declarations(state, requirements, delta=None):
    if not requirements:
        return []
    known = entities(state)
    declared = {
        field: {row["id"] for row in (delta or {}).get(field, [])}
        for field in known
    }
    return [
        row for row in requirements
        if row["declaration"]["id"] not in known[row["field"]]
        and row["declaration"]["id"] not in declared[row["field"]]
    ]


def recover_candidate(candidate, rebuilt, requirements, root, source):
    """Fork from the first old omission without deleting any candidate revision."""
    path = root / "reference_recovery.json"
    recovery = load_checked(path)
    if recovery and recovery["source_revision"] != source:
        raise EngineError("STALE_STATE", "Candidate recovery belongs to another source edition")
    if recovery is None or recovery["applied"]:
        for chapter, row in rebuilt.items():
            missing = missing_declarations(row["after"], requirements.get(chapter, []))
            if missing:
                prior_heads = (
                    [*recovery.get("prior_candidate_heads", []), recovery["candidate_head"]]
                    if recovery else []
                )
                recovery = {
                    "source_revision": source, "candidate_head": candidate.pointer(),
                    "restart_parent": row["parent"], "first_chapter": chapter,
                    "missing_ids": [entry["declaration"]["id"] for entry in missing],
                    "applied": False, "prior_candidate_heads": prior_heads,
                }
                save_checked(path, recovery)
                break
    if recovery is None:
        return None
    if not recovery["applied"]:
        historical = candidate.history(recovery["candidate_head"])
        restart = next(
            (commit["parent"] for _, commit in historical
             if commit["kind"] == "chapter" and commit["chapter"] == recovery["first_chapter"]),
            None,
        )
        if restart is None or restart != recovery["restart_parent"]:
            raise EngineError("CORRUPT", "Candidate recovery parent changed")
        current = candidate.pointer()
        if current == recovery["candidate_head"]:
            atomic_write(candidate.root / "ssot/CURRENT", dumps(restart))
        elif current != restart:
            raise EngineError("STALE_STATE", "Candidate changed before reference recovery")
        recovery["applied"] = True
        save_checked(path, recovery)
    return recovery
