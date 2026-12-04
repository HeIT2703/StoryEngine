"""Apply agent-reviewed state with structural integrity checks."""

from __future__ import annotations

from copy import deepcopy
from difflib import get_close_matches

from .config import count_units
from .state_integrity import PENDING_MESSAGE, custody_ref, pending_items, stamp_custody
from .util import EngineError


def require(condition, message):
    if not condition:
        raise EngineError("CANON", message)


def registered(value, registry, label):
    hints = get_close_matches(str(value), sorted(registry), n=3, cutoff=0.6)
    require(value in registry, f"Unknown {label}: {value}; similar registered IDs: {hints}")


def index(values, key="id"):
    result = {}
    for value in values:
        require(value[key] not in result, f"Duplicate identifier: {value[key]}")
        result[value[key]] = deepcopy(value)
    return result


def check_chapters(chapters, state, expected, detailed=False):
    require([c["chapter"] for c in chapters] == list(expected), "Chapter coverage/order is incorrect")
    characters, locations = state["characters"], state["world"]["locations"]
    threads = state["active"]["threads"]
    for chapter in chapters:
        require(set(chapter["character_ids"]) <= characters.keys(), "Outline references an unknown character")
        require(set(chapter["location_ids"]) <= locations.keys(), "Outline references an unknown location")
        require(set(chapter["thread_ids"]) <= threads.keys(), "Outline references an unknown thread")
        if detailed:
            require(3 <= len(chapter["beats"]) <= 5, "A detailed chapter needs 3–5 beats")
        for beat in chapter["beats"]:
            require(beat["location_id"] in chapter["location_ids"], "Beat location is outside its chapter")
            require(
                set(beat["character_ids"]) <= set(chapter["character_ids"]),
                "Beat character is outside its chapter",
            )


def check_state(state):
    active = state["active"]
    characters, locations = state["characters"], state["world"]["locations"]
    require(len(characters) <= 80 and len(locations) <= 80, "Entity limit reached; revise the plan")
    require(
        len(active["items"]) <= 160 and len(active["facts"]) <= (400 if state["world"].get("canon_policy") == "extended_v1" else 240) and len(active["threads"]) <= 60,
        "Canon context capacity reached; do not silently discard facts",
    )
    require(set(active["characters"]) == set(characters), f"Every character needs explicit current status; missing={sorted(set(characters) - set(active['characters']))}. Extract status from prose; do not guess alive, condition, rank or location")
    for cid, status in active["characters"].items():
        require(
            status["character_id"] == cid and status["location_id"] in locations,
            f"Invalid character status reference: {cid}, character_id={status['character_id']}, "
            f"location_id={status['location_id']}; location must be registered",
        )
    for item in active["items"].values():
        ref = custody_ref(item["owner_id"], characters, locations)
        extended = state["world"].get("canon_policy") == "extended_v1"
        valid_holder = (ref["kind"] in {"character", "location", "unowned"}
                        or (ref["kind"] == "unresolved" and item.get("custody_ref") == ref)) if extended else (
                            item["owner_id"] in characters or item["owner_id"] == "unowned")
        require(valid_holder,
                f"Unknown item holder: item={item['id']}, owner_id={item['owner_id']}; use a registered character or storage location, or unowned when actually ownerless")
        require(type(item["quantity"]) is int and item["quantity"] >= 0, "Invalid item quantity")
        if state["world"].get("canon_policy") == "extended_v1":
            require(item["quantity"] <= 1_000_000_000, "Quantity exceeds the extended schema capacity")
    fact_ids = active["facts"].keys() | active.get("archived_facts", {}).keys()
    for knowledge in (active["knowledge"], active.get("archived_knowledge", {})):
        for cid, facts in knowledge.items():
            registered(cid, characters, "character in knowledge")
            for fid in facts:
                registered(fid, fact_ids, "knowledge fact")
    if state["world"].get("canon_policy") == "extended_v1":
        require(all(len(facts) <= 200 for facts in active["knowledge"].values()), "Active character knowledge exceeds 200 fact references; archive obsolete temporary facts explicitly")
    require(set(active["audience_known"]) <= fact_ids, "Unknown audience fact")
    for pending in active.get("pending_item_changes", []):
        require(pending.get("kind") == "unresolved_item_change"
                and type(pending.get("chapter")) is int and 1 <= pending["chapter"] <= active["chapter"]
                and isinstance(pending.get("change"), dict) and pending["change"].get("item_id"),
                "Malformed pending item-reference receipt")
    for thread in active["threads"].values():
        require(
            1 <= thread["setup_chapter"] <= thread["payoff_chapter"] <= state["roadmap"]["total_chapters"],
            "Invalid promise/payoff schedule",
        )


def foundation(blueprint, config):
    initial = blueprint["initial_state"]
    threads = index(blueprint["threads"])
    for thread in threads.values():
        thread["status"] = "pending"
    characters = index(blueprint["characters"])
    state = {
        "world": {
            key: deepcopy(blueprint[key])
            for key in (
                "title",
                "sub_genres",
                "story_contract",
                "world_rules",
                "allows_resurrection",
                "style",
            )
        },
        "characters": characters,
        "active": {
            "chapter": 0,
            "time_mark": initial["time_mark"],
            "characters": index(initial["characters"], "character_id"),
            "items": index(initial["items"]),
            "facts": index(initial["facts"]),
            "knowledge": {c: [] for c in characters},
            "audience_known": initial["audience_known"],
            "threads": threads,
            "memory_summary": "",
            "recent_summaries": [],
        },
        "roadmap": {
            "total_chapters": config["total_chapters"],
            "chapters": {str(c["chapter"]): deepcopy(c) for c in blueprint["chapters"]},
        },
    }
    state["world"]["locations"] = index(blueprint["locations"])
    if config.get("workflow_policy") == "micro_scene_v1":
        state["world"].update(canon_policy="extended_v1", narrative_frame=blueprint.get("narrative_frame", "chronological"))
        state["active"].update(archived_facts={}, archived_knowledge={})
    for knowledge in index(initial["knowledge"], "character_id").values():
        state["active"]["knowledge"][knowledge["character_id"]] = knowledge["fact_ids"]
    stamp_custody(state)
    check_state(state)
    check_chapters(
        blueprint["chapters"],
        state,
        range(1, config["total_chapters"] + 1),
        # A micro roadmap may still be a chapter spine. The micro_arc stage must
        # expand it before writing; checking detailed density here skips that stage.
        detailed=config["duration"] != "10h" and config.get("workflow_policy") != "micro_scene_v1",
    )
    return state


def arc_plan(state, result, first, last):
    check_chapters(result["chapters"], state, range(first, last + 1), detailed=True)
    changed = deepcopy(state)
    for chapter in result["chapters"]:
        changed["roadmap"]["chapters"][str(chapter["chapter"])] = deepcopy(chapter)
    return changed


def strip_evidence(value):
    return {k: deepcopy(v) for k, v in value.items() if k != "evidence"}


def apply_delta(state, report, text, chapter, config, *, defer_item_references=False):
    changed = deepcopy(state)
    active = changed["active"]
    delta = report["state_delta"]
    require(chapter == active["chapter"] + 1, "Nonsequential chapter commit")
    for field, target in (
        ("new_characters", changed["characters"]),
        ("new_locations", changed["world"]["locations"]),
        ("new_items", active["items"]),
        ("new_facts", active["facts"]),
        ("new_threads", active["threads"]),
    ):
        for entity in index(delta[field]).values():
            require(entity["id"] not in target, f"Entity already exists: {entity['id']}")
            if field == "new_facts":
                require(entity["id"] not in active.get("archived_facts", {}), "Archived fact ID cannot be redefined")
            target[entity["id"]] = strip_evidence(entity)
            if field == "new_characters":
                active["knowledge"][entity["id"]] = []
            if field == "new_threads":
                target[entity["id"]]["status"] = "pending"
    for change in index(delta["character_changes"], "character_id").values():
        cid = change["character_id"]
        registered(cid, changed["characters"], "character in status change")
        registered(change["location_id"], changed["world"]["locations"], "location in status change")
        active["characters"][cid] = strip_evidence(change)
    for change in index(delta["item_changes"], "item_id").values():
        if change["item_id"] not in active["items"] and defer_item_references:
            receipt = {"kind": "unresolved_item_change", "chapter": chapter, "change": deepcopy(change)}
            pending = active.setdefault("pending_item_changes", [])
            if receipt not in pending:
                pending.append(receipt)
            continue
        require(change["item_id"] in active["items"], f"Item change refers to an unknown item: item_id={change['item_id']}; declare it in new_items before updating")
        active["items"][change["item_id"]].update(owner_id=change["owner_id"], quantity=change["quantity"])
        if "pending_item_changes" in active:
            active["pending_item_changes"] = [p for p in active["pending_item_changes"] if p["change"]["item_id"] != change["item_id"]]
    # One person may learn several facts in separate scenes. These are additive
    # records, not conflicting definitions of the same entity.
    for change in delta["knowledge_additions"]:
        require(change["character_id"] in changed["characters"], "Unknown character learning a fact")
        cid = change["character_id"]
        archived = set(change["fact_ids"]) & active.get("archived_facts", {}).keys()
        known = active["knowledge"].setdefault(cid, [])
        active["knowledge"][cid] = sorted(set(known) | (set(change["fact_ids"]) - archived))
        if archived:
            remembered = active.setdefault("archived_knowledge", {}).setdefault(cid, [])
            active["archived_knowledge"][cid] = sorted(set(remembered) | archived)
    for change in delta["audience_additions"]:
        if change["fact_id"] not in active["audience_known"]:
            active["audience_known"].append(change["fact_id"])
    for change in index(delta["thread_changes"], "thread_id").values():
        require(change["thread_id"] in active["threads"], "Unknown promise/payoff")
        thread = active["threads"][change["thread_id"]]
        thread.update(status=change["status"], last_evidence=change["evidence"], last_chapter=chapter)
    if delta.get("archived_fact_ids"):
        require(changed["world"].get("canon_policy") == "extended_v1", "Fact archival requires extended canon policy")
        archive = active.setdefault("archived_facts", {})
        for fid in delta["archived_fact_ids"]:
            registered(fid, active["facts"], "fact to archive")
            archive[fid] = active["facts"].pop(fid)
            for cid, known in active["knowledge"].items():
                if fid in known:
                    known.remove(fid)
                    remembered = active.setdefault("archived_knowledge", {}).setdefault(cid, [])
                    if fid not in remembered:
                        remembered.append(fid)
    active.update(chapter=chapter, time_mark=delta["time_mark"], memory_summary=report["memory_summary"])
    active["recent_summaries"] = active["recent_summaries"] + [{"chapter": chapter, "text": report["summary"]}]
    stamp_custody(changed, defer=defer_item_references)
    check_state(changed)
    return changed


def prose_metrics(text, config):
    """Measure narration estimates without deciding literary acceptance."""
    units = count_units(text, config["language"])
    return {
        "units": units,
        "unit": config["unit"],
        "target_units": config["chapter_target"],
        "estimated_minutes": round(units / config["narration_rate"], 2),
        "length_policy": "estimate_only",
    }


def assess(state, report, text, chapter, config, *, defer_item_references=False):
    problems = []
    if report["verdict"] != "PASS":
        problems.append("Verifier requests repair")
    for issue in report["issues"]:
        if issue["severity"] in ("critical", "major"):
            problems.append(f"{issue['category']}: {issue['description']} — {issue['recommendation']}")
    try:
        candidate = apply_delta(state, report, text, chapter, config, defer_item_references=defer_item_references)
        if pending_items(candidate):
            problems.append(PENDING_MESSAGE)
    except EngineError as exc:
        problems.append(str(exc))
        candidate = None
    return problems, candidate
