"""Store AI-authored continuity facts; code checks IDs, never story correctness."""

from copy import deepcopy


def timeline_of(shot):
    return shot.get("timeline_id", "present")


def apply_shot(memory, shot, number):
    timeline = timeline_of(shot)
    world = memory.setdefault(timeline, {"entities": {}, "scene_context": ""})
    world["scene_context"] = shot.get("scene_context", shot.get("environment_details", ""))
    world["location_id"] = shot["location_id"]
    world["last_shot"] = number
    for update in shot.get("continuity_updates", []):
        key = update["entity_type"] + ":" + update["entity_id"]
        world["entities"][key] = {**deepcopy(update), "last_shot": number}
    return memory


def memory_after(shots):
    memory = {}
    for number, shot in enumerate(shots, 1):
        apply_shot(memory, shot, number)
    return memory


def identity_anchor(character, variant):
    """Legacy projects keep their existing bible; new variants carry a short anchor."""
    return variant.get("identity_anchor") or (
        f"{variant['age_appearance']}; {character['immutable_identity']}; "
        f"hair: {variant['hair']}; costume: {variant['costume']}"
    )


def state_for_shot(memory, shot):
    world = deepcopy(memory.get(timeline_of(shot), {}))
    keys = {"character:" + ref["character_id"] for ref in shot["character_refs"]}
    keys.update("prop:" + identifier for identifier in shot["prop_ids"])
    keys.add("location:" + shot["location_id"])
    world["entities"] = {key: value for key, value in world.get("entities", {}).items() if key in keys}
    return world
