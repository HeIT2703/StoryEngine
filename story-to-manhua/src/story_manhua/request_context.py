"""Visual task packets preserve source facts and share repeated structured profiles."""

import json
from copy import deepcopy

from .design_context import guarded_role
from .util import digest, dumps

POLICY = "source_context_v1"
GUIDANCE = """
REQUEST CONTEXT: source_context_v1. An object containing only $ref is a JSON pointer
to information included once elsewhere in DATA_JSON. Resolve it within this request;
it is not a missing fact or external file. Shared identity/profile data never shares
another shot's action, timeline state, pose, expression or reference-image order.
Large unit_visual_guidance tables may use unit_guidance_rows_v1: fields contains the
column names once, and each rows entry contains one value per field in that order.
Decode every row by that mapping; all source units and exact guidance values remain
present. This is a lossless compact representation, not a summary or sampling.
For a structured scene target, derive the prompt directly from target_visual and
image_spec; a mechanically duplicated full_prompt scaffold may be omitted. Keep all
source-supported detail, active age, gaze, hand/prop contact, composition and lighting.
"""


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


COMPACT_GUIDANCE = """
COMPACT TABLES: For source_unit_rows_v1, each row contains the exact source ID and
text (and offsets when present), using the supplied fields in order. For
unit_guidance_rows_v2, combine shared with each row decoded using fields. The
result is the original record for that source unit. Read every source row.
"""


def table(rows, fields, version, *, share_constants=False):
    shared = {}
    if share_constants:
        shared = {field: rows[0][field] for field in fields
                  if all(row[field] == rows[0][field] for row in rows)}
    fields = [field for field in fields if field not in shared]
    value = {"format": version, "fields": fields, "rows": [[row[field] for field in fields] for row in rows]}
    if shared:
        value["shared"] = shared
    return value


def prepare(role, context, *, compact_task=False):
    packet = deepcopy(context)
    changes = []
    units = packet.get("source_units", [])
    if guarded_role(role) and len(units) >= 64:
        fields = ["id", "start", "end", "text"]
        if all(set(unit) == set(fields) for unit in units):
            packet["source_units"] = {"format": "source_unit_rows_v1", "fields": fields,
                                      "rows": [[unit[field] for field in fields] for unit in units]}
            changes.append({"action": "pack_design_source_units", "row_count": len(units)})
    if role in {"scene_director_v3", "scene_director_v5", "scene_director_v6", "scene_plan_review_v1", "scene_plan_review_v2",
                "scene_shots_v3", "scene_shots_v6", "scene_shots_v7", "scene_shots_v8", "scene_shot_patch_v1", "scene_shot_patch_v2", "scene_shot_patch_v3", "scene_shot_patch_v4"}:
        def local_offsets(node):
            if isinstance(node, dict):
                for unit in node.get("source_units", []):
                    for field in ("start", "end"):
                        if field in unit:
                            del unit[field]
                            changes.append({"action": "keep_document_offsets_local", "source_unit": unit["id"], "field": field})
                for child in node.values():
                    local_offsets(child)
            elif isinstance(node, list):
                for child in node:
                    local_offsets(child)
        local_offsets(packet)
    guidance = packet.get("unit_visual_guidance")
    if isinstance(guidance, list) and len(guidance) >= (8 if compact_task else 64) and all(
        isinstance(row, dict) for row in guidance
    ):
        fields = list(guidance[0])
        if fields and all(set(row) == set(fields) for row in guidance):
            version = "unit_guidance_rows_v2" if compact_task else "unit_guidance_rows_v1"
            if compact_task or all(list(row) == fields for row in guidance):
                packet["unit_visual_guidance"] = table(guidance, fields, version, share_constants=compact_task)
        if isinstance(packet.get("unit_visual_guidance"), dict):
            changes.append({
                "action": "pack_unit_visual_guidance_rows",
                "path": "#/unit_visual_guidance",
                "format": version,
                "row_count": len(guidance),
                "fields": fields,
            })
    if compact_task and len(units) >= 8 and all(set(unit) == {"id", "text"} for unit in units):
        packet["source_units"] = table(units, ["id", "text"], "source_unit_rows_v1")
        changes.append({"action": "pack_exact_source_units", "row_count": len(units)})
    entries = packet.get("shots", [packet])
    if not isinstance(entries, list):
        entries = [packet]
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        path = f"#/shots/{index}" if "shots" in packet else "#"
        visual = entry.get("target_visual", {})
        if not isinstance(visual, dict):
            continue
        required = {"shot", "location", "props", "locked_cast_and_reference_order", "art_direction"}
        if role.startswith("prompt_compose_visual") and entry.get("purpose") == "scene" and required <= visual.keys() and "full_prompt" in entry:
            del entry["full_prompt"]
            changes.append({"action": "omit_derived_scene_scaffold", "path": path + "/full_prompt", "source": path + "/target_visual"})
        char, variant = visual.get("character"), visual.get("variant")
        if isinstance(char, dict) and isinstance(variant, dict) and variant in char.get("variants", []):
            del char["variants"]
            changes.append({"action": "use_explicit_active_variant", "path": path + "/target_visual/character/variants"})
    world = packet.get("novel_canon", {}).get("world", {})
    if isinstance(world, dict):
        for key in ("design_review", "design_findings"):
            if key in world:
                del world[key]
                changes.append({"action": "omit_prose_editorial_history", "path": "#/novel_canon/world/" + key})
    seen = {}
    shareable = {"character", "active_variant", "variant", "identity_anchor", "location", "props", "art_direction", "source_passage"}

    def walk(node, path):
        if isinstance(node, dict):
            for key, value in list(node.items()):
                child = path + "/" + key.replace("~", "~0").replace("/", "~1")
                if key in shareable and value and isinstance(value, (dict, list, str)):
                    identity = (key, compact(value))
                    if identity in seen:
                        node[key] = {"$ref": seen[identity]}
                        changes.append({"action": "reference_duplicate", "path": child, "target": seen[identity]})
                        continue
                    seen[identity] = child
                walk(value, child)
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, path + "/" + str(index))

    walk(packet, "#")
    return packet, {
        "policy": POLICY, "role": role, "logical_context_sha256": digest(dumps(context)),
        "packed_context_sha256": digest(dumps(packet)), "logical_json_chars": len(dumps(context)),
        "packed_json_chars": len(compact(packet)), "changes": changes,
    }
