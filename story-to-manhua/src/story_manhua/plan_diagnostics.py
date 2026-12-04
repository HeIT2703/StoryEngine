"""Collect independent plan relationship errors with paths into the raw candidate."""

from .plan_repair import PLAN_ROLES


def enrich(role, candidate, error, data):
    if role not in PLAN_ROLES or not isinstance(candidate, dict) or not data.get("bible"):
        return
    bible = data["bible"]
    ids = {kind: {r["id"] for r in bible[collection]}
           for kind, collection in (("character", "characters"), ("prop", "props"), ("location", "locations"))}
    variants = {c["id"]: {v["id"] for v in c["variants"]} for c in bible["characters"]}
    issues = []

    def issue(path, actual, rule, **allowed):
        issues.append({"path": path, "actual": actual, "rule": rule, **allowed})

    def scene(row, prefix):
        start, end = row["source_start"], row["source_end"]
        eligible = {"character": {actor["character_id"] for actor in row["cast"]},
                    "prop": set(row["prop_ids"]), "location": {row["location_id"]}}
        referenced = {(item["entity_type"], item["entity_id"]) for item in row.get("referenced_entities", [])}
        if row["location_id"] not in ids["location"]:
            issue(prefix + ["location_id"], row["location_id"], "Registered location ID required", allowed_ids=sorted(ids["location"]))
        for n, prop in enumerate(row["prop_ids"]):
            if prop not in ids["prop"]:
                issue(prefix + ["prop_ids", n], prop, "Registered prop ID required", allowed_ids=sorted(ids["prop"]))
        for n, actor in enumerate(row["cast"]):
            if actor["character_id"] not in variants:
                issue(prefix + ["cast", n, "character_id"], actor["character_id"], "Registered character ID required", allowed_ids=sorted(variants))
            elif actor["variant_id"] not in variants[actor["character_id"]]:
                issue(prefix + ["cast", n, "variant_id"], actor["variant_id"], "Use this character's registered active variant", allowed_ids=sorted(variants[actor["character_id"]]))
        for field in ("referenced_entities", "state_updates", "entry_state", "events"):
            for n, item in enumerate(row.get(field, [])):
                kind, identifier = item["entity_type"], item["entity_id"]
                if identifier not in ids.get(kind, set()):
                    issue(prefix + [field, n, "entity_id"], item["entity_id"], "Use a registered entity of the declared type", allowed_ids=sorted(ids.get(item["entity_type"], set())))
                elif field != "referenced_entities" and identifier not in eligible[kind] and (kind, identifier) not in referenced:
                    issue(prefix + [field, n], item,
                          "State must be linked to an eligible scene entity or an evidenced offscreen reference. "
                          "Use the source to add the correct relationship or remove/move this state, without inventing a visible actor.")
                low = start if field == "events" else 1
                high = start if field == "entry_state" else end
                if not low <= item["source_unit"] <= high:
                    issue(prefix + [field, n, "source_unit"], item["source_unit"],
                          "Read actual disclosure time; move/remove the relationship or correct the scene, never clamp its number",
                          allowed_range=[low, high], scene_range=[start, end])
        for field in ("screen_moments", "opening_cuts"):
            for n, item in enumerate(row.get(field, [])):
                if not start <= item["source_unit"] <= end:
                    issue(prefix + [field, n, "source_unit"], item["source_unit"], "Anchor belongs inside this scene", allowed_range=[start, end])

    try:
        if role.startswith("scene_director"):
            for n, row in enumerate(candidate.get("scenes", [])):
                scene(row, ["scenes", n])
        else:
            for n, replacement in enumerate(candidate.get("replacements", [])):
                for k, row in enumerate(replacement["scenes"]):
                    scene(row, ["replacements", n, "scenes", k])
    except (KeyError, TypeError, ValueError):
        # An outer schema error already carries its exact schema path. Partial
        # diagnostics must never obscure that original failure.
        pass
    if issues:
        original = error.details if isinstance(error.details, dict) else {}
        error.details = {**original, "issues": issues, "paths_address": "raw_candidate"}
