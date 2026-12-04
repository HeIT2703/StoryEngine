"""Typed custody and actionable reference diagnostics, never literary judgments."""

from copy import deepcopy

POLICY = "item_custody_v1"
PENDING_MESSAGE = "Item custody references remain unresolved; see state_integrity findings"

CONTRACT = {
    "policy": POLICY,
    "owner_id": "Legacy field for the current recorded holder, not proof of legal ownership. Use a registered character ID, a registered storage-location ID, or unowned only when the prose establishes no holder.",
    "new_items": "Prior canon is the state BEFORE this chapter. Declare every newly introduced item here, even if an earlier extraction attempt already mentioned it. Attempts have not been committed.",
    "item_changes": "An update target must exist in prior_canon.items or this corrected delta.new_items. Return the complete delta; preserve supported declarations and evidence.",
    "uncertainty": "Do not invent a person, transfer, ownership claim or location to satisfy validation. Read the supplied prose. Unresolved item references can be reported honestly after the bounded repair budget.",
}


def custody_ref(holder, characters, locations):
    kind = ("unowned" if holder == "unowned" else "unresolved" if holder in characters and holder in locations
            else "character" if holder in characters
            else "location" if holder in locations else "unresolved")
    return {"kind": kind, "id": holder}


def stamp_custody(state, defer=False):
    if state["world"].get("canon_policy") != "extended_v1":
        return
    for item in state["active"]["items"].values():
        ref = custody_ref(item["owner_id"], state["characters"], state["world"]["locations"])
        if ref["kind"] != "unresolved" or defer or item.get("custody_ref") == ref:
            item["custody_ref"] = ref
        else:
            item.pop("custody_ref", None)


def pending_items(state):
    result = []
    if state is None:
        return result
    for identifier, item in state["active"]["items"].items():
        if item.get("custody_ref", {}).get("kind") == "unresolved":
            result.append({"kind": "unresolved_item_holder", "item_id": identifier,
                           "reported_id": item["owner_id"]})
    result += deepcopy(state["active"].get("pending_item_changes", []))
    return result


def registry(state):
    return {"character_ids": sorted(state["characters"]),
            "location_ids": sorted(state["world"]["locations"]),
            "existing_item_ids": sorted(state["active"]["items"]),
            "unowned_sentinel": "unowned"}


def reference_issues(state, delta):
    """Locate bad references precisely; a prose reviewer is a separate authority."""
    people = set(state["characters"]) | {x["id"] for x in delta["new_characters"]}
    places = set(state["world"]["locations"]) | {x["id"] for x in delta["new_locations"]}
    items = set(state["active"]["items"]) | {x["id"] for x in delta["new_items"]}
    facts = (set(state["active"]["facts"]) | set(state["active"].get("archived_facts", {}))
             | {x["id"] for x in delta["new_facts"]})
    threads = set(state["active"]["threads"]) | {x["id"] for x in delta["new_threads"]}
    holders = people | {"unowned"}
    if state["world"].get("canon_policy") == "extended_v1":
        holders |= places
        holders -= people & places  # The legacy field cannot disambiguate colliding namespaces.
    issues = []

    def check(value, allowed, path, expected):
        if value not in allowed:
            issues.append({"path": "state_delta." + path, "value": value,
                           "expected": expected, "allowed_ids": sorted(allowed)})

    for i, item in enumerate(delta["new_items"]):
        check(item["owner_id"], holders, f"new_items[{i}].owner_id", "registered holder or unowned")
    for i, change in enumerate(delta["item_changes"]):
        check(change["item_id"], items, f"item_changes[{i}].item_id", "prior or newly declared item")
        check(change["owner_id"], holders, f"item_changes[{i}].owner_id", "registered holder or unowned")
    statuses = {x["character_id"] for x in delta["character_changes"]}
    for i, person in enumerate(delta["new_characters"]):
        if person["id"] not in statuses:
            issues.append({"path": f"state_delta.new_characters[{i}]", "value": person["id"],
                           "expected": "explicit initial character_changes status extracted from prose"})
    for i, change in enumerate(delta["character_changes"]):
        check(change["character_id"], people, f"character_changes[{i}].character_id", "registered character")
        check(change["location_id"], places, f"character_changes[{i}].location_id", "registered location")
    for i, change in enumerate(delta["knowledge_additions"]):
        check(change["character_id"], people, f"knowledge_additions[{i}].character_id", "registered character")
        for j, fid in enumerate(change["fact_ids"]):
            check(fid, facts, f"knowledge_additions[{i}].fact_ids[{j}]", "registered fact")
    for i, change in enumerate(delta["audience_additions"]):
        check(change["fact_id"], facts, f"audience_additions[{i}].fact_id", "registered fact")
    for i, change in enumerate(delta["thread_changes"]):
        check(change["thread_id"], threads, f"thread_changes[{i}].thread_id", "registered thread")
    return issues


def restore_referenced_declarations(prior, previous, revised):
    """An update to an agent-declared new ID must retain that exact declaration."""
    result = deepcopy(revised)
    known = set(prior["active"]["items"]) | {x["id"] for x in result["new_items"]}
    declarations = {x["id"]: x for x in previous["new_items"]}
    restored = []
    for change in result["item_changes"]:
        identifier = change["item_id"]
        if identifier not in known and identifier in declarations:
            result["new_items"].append(deepcopy(declarations[identifier]))
            restored.append(identifier)
            known.add(identifier)
    return result, restored
