"""Keep long visual design tasks source-bound and recoverable across requests."""

import json

from .util import EngineError, digest, dumps

EVIDENCE = "visual_design_evidence_v1"
CATEGORY_ROLES = {"visual_cast_design_v1", "visual_cast_design_v2", "visual_world_design_v1", "visual_prop_design_v1"}
SPLIT_ERRORS = {"DESIGN_INPUT_BUDGET", "UPSTREAM_CONTEXT", "CLI_INPUT_LIMIT"}
INPUT_BUDGET = 200_000
WRAPPER_RESERVE = 16_000
SOURCE_BATCH_BYTES = 120_000


def guarded_role(role):
    return role == EVIDENCE or role in CATEGORY_ROLES


def budget(role, prompt, schema):
    if not guarded_role(role):
        return None
    # Byte-level tokenizers can represent the text with at most one token per
    # UTF-8 byte. Reserve space for CLI/provider instructions and formatting.
    payload_bytes = len(prompt.encode("utf-8")) + len(json.dumps(schema, ensure_ascii=False).encode("utf-8"))
    return {"policy": "utf8_bytes_with_reserve_v1", "role": role, "payload_bytes": payload_bytes,
            "reserve_tokens": WRAPPER_RESERVE, "conservative_tokens": payload_bytes + WRAPPER_RESERVE,
            "budget_tokens": INPUT_BUDGET}


def guidance(role, packet):
    notes = ""
    if guarded_role(role) and isinstance(packet.get("source_units"), dict):
        notes += (
            "\nsource_unit_rows_v1: each row is one original source unit. Read columns in the order listed in fields. "
            "The id column is the GLOBAL source ID. All document offsets and exact text are preserved.\n"
        )
    if role in CATEGORY_ROLES and "visual_evidence" in packet:
        notes += (
            "\nVISUAL_EVIDENCE: completed source tasks span the entire story with no gaps. Use visual_evidence plus "
            "the canonical registry for this design. Each entry ties a concrete observed detail to an exact quote and "
            "GLOBAL source_unit. Reconcile aliases and time layers, separate durable variants from temporary scene "
            "state, and preserve all evidenced physical constraints. Return the usual complete category. "
            "Cite only actual evidence IDs. Do not invent additional source facts.\n"
        )
    return notes


def upstream_context_details(role, request_hash, events, estimate):
    details = {"role": role, "request_sha256": request_hash}
    if estimate:
        details["input_budget"] = estimate
    for event in events:
        if event.get("type") != "error":
            continue
        try:
            body = json.loads(event.get("message", ""))
        except (TypeError, ValueError):
            continue
        if isinstance(body, dict) and isinstance(body.get("request_id"), str):
            details["upstream_request_id"] = body["request_id"]
    return details


EVIDENCE_INSTRUCTIONS = """
Extract source evidence for the assigned visual category. Read all assigned source units and their adjacent
boundary context where supplied. Return evidence only, never a portrait, a location design, or an asset list.
For each materially relevant fact give the actual global source_unit, a short exact substring from that unit
as quote, and a concise factual detail. Use entity_name and the supplied entity_id when established. Leave
entity_id empty for unnamed or unregistered entities. Avoid duplicate mentions and generic plot summaries.
Cast: distinguish names, sex/species/age, clothing, silhouettes, timeline changes and stable vs temporary details.
Locations: track entrances, adjacency, obstruction, orientation, time layers and defining materials.
Props: track distinctive physical form, material, true vs counterfeit and consequential state changes.
Allow an empty evidence list when a range contains nothing relevant. Facts may span adjacent units, but quote
the particular unit being cited and describe what the surrounding evidence establishes accurately.
When evidence_to_reconcile is supplied instead of source_units, reconcile only those existing evidence rows.
Preserve distinct durable visual facts, variants, route connections and contradictions. Combine duplicates,
retain the strongest actual citation for each fact, and leave competing source observations distinguishable.
Keep the original source_unit and exact quote for each surviving citation.
"""


def source_batches(units, config):
    from .partition_plan import partitions

    def estimate(unit):
        return len(json.dumps(list(unit.values()), ensure_ascii=False).encode("utf-8")) + 1

    batch, size = [], 0
    for part in partitions(units, config):
        rows = part["units"]
        width = sum(map(estimate, rows))
        if batch and size + width > SOURCE_BATCH_BYTES:
            yield batch
            batch, size = [], 0
        batch.extend(rows)
        size += width
    if batch:
        yield batch


async def recover(engine, role, packet, checker, repair, save_parent, folder, identity):
    from .engine import load, save
    from .model_routing import request_settings
    from .novel_source import boundary_context, pinned
    from .schemas import validate

    units = packet["source_units"]
    base = {k: v for k, v in packet.items() if k != "source_units"}
    novel = pinned(engine.project, engine.config)
    registry = (base.get("canonical_characters") or base.get("registered_locations")
                or base.get("registered_props") or {})
    unit_index = {unit["id"]: index for index, unit in enumerate(units)}
    folder.mkdir(parents=True, exist_ok=True)

    async def collect(task, owned, label, accepted_citations=None):
        task.update(base, design_role=role)
        span = [owned[0]["id"], owned[-1]["id"]]
        task["source_task"] = {"source_start": span[0], "source_end": span[1], "mode": label}
        stamp = {"parent": identity, "task_sha256": digest(dumps(task)),
                 "effective_settings": request_settings(engine.effective_runtime(), EVIDENCE, task)}
        path = folder / f"{label}-{span[0]}-{span[1]}-{stamp['task_sha256']}.json"
        state = load(path) if path.exists() else {"identity": stamp, "status": "pending",
                                                 "repair": {"next_attempt": 0, "last_error": None, "previous_response": None}}
        if state["identity"] != stamp:
            raise EngineError("STALE_STATE", "Visual evidence receipt no longer matches its task")
        source = {row["id"]: row["text"] for row in owned}

        def check(value):
            for row in value["evidence"]:
                key = (row["source_unit"], row["quote"])
                if (not row["quote"].strip() or row["quote"] not in source.get(row["source_unit"], "")
                        or (accepted_citations is not None and key not in accepted_citations)):
                    raise EngineError("MODEL_SCHEMA", "Visual evidence must quote its exact owned source unit",
                                      {"source_unit": row["source_unit"], "scope": span, "quote": row["quote"]})
                if row["entity_id"] and row["entity_id"] not in registry:
                    raise EngineError("MODEL_SCHEMA", "Visual evidence references an unknown registry ID",
                                      {"entity_id": row["entity_id"], "scope": span, "expected_ids": sorted(registry)})

        if state["status"] == "complete":
            validate(EVIDENCE, state["value"])
            check(state["value"])
            return state["value"]["evidence"]
        if state["status"] == "split":
            return None
        save(path, state)
        try:
            value, call = await engine.chat(EVIDENCE, task, checker=check, repair_state=state["repair"],
                                            save_repair_state=lambda: save(path, state))
        except EngineError as error:
            if (label == "read" and error.code in SPLIT_ERRORS and len(owned) > 1
                    and state["repair"]["next_attempt"] == 0):
                state.update(status="split", error={"code": error.code, "details": error.details})
                save(path, state)
                return None
            raise
        state.update(status="complete", value=value, call=call)
        save(path, state)
        return value["evidence"]

    async def read(owned):
        start, end = unit_index[owned[0]["id"]], unit_index[owned[-1]["id"]]
        context = {"source_units": owned, "novel_boundary_context": boundary_context(novel, owned),
                   "adjacent_units_for_context_only": [*units[max(0, start - 1):start], *units[end + 1:end + 2]]}
        rows = await collect(context, owned, "read")
        if rows is not None:
            return [(owned, rows)]
        midpoint = len(owned) // 2
        return await read(owned[:midpoint]) + await read(owned[midpoint:])

    groups = []
    for owned in source_batches(units, engine.config):
        groups.extend(await read(owned))
    if [unit["id"] for owned, _ in groups for unit in owned] != [unit["id"] for unit in units]:
        raise EngineError("CORRUPT", "Visual evidence scopes do not cover the exact story")

    def unique(rows):
        return list({digest(dumps(row)): row for row in rows}.values())

    evidence = unique(row for _, rows in groups for row in rows)
    source_range = {"source_start": units[0]["id"], "source_end": units[-1]["id"], "mode": "compose_from_evidence"}
    while True:
        composition = {**base, "visual_evidence": evidence, "source_task": source_range}
        split_receipt = folder / f"compose-{digest(dumps(composition))}.json"
        if not split_receipt.exists():
            try:
                return await engine.chat(role, composition, checker=checker, repair_state=repair,
                                         save_repair_state=save_parent)
            except EngineError as error:
                if error.code not in SPLIT_ERRORS or len(groups) < 2 or repair["next_attempt"] != 0:
                    raise
                save(split_receipt, {"identity": identity, "status": "split",
                                     "error": {"code": error.code, "details": error.details}})
        elif load(split_receipt)["identity"] != identity:
            raise EngineError("STALE_STATE", "Visual composition receipt no longer matches its inputs")
        elif len(groups) < 2:
            previous = load(split_receipt)["error"]
            raise EngineError(previous["code"], "Visual evidence still exceeds the composition budget",
                              previous["details"])
        merged = []
        for index in range(0, len(groups), 2):
            pair = groups[index:index + 2]
            owned = [unit for scope, _ in pair for unit in scope]
            rows = unique(row for _, values in pair for row in values)
            if len(pair) == 2 and rows:
                citations = {(row["source_unit"], row["quote"]) for row in rows}
                rows = await collect({"evidence_to_reconcile": rows}, owned, "reconcile", citations)
            merged.append((owned, rows))
        groups = merged
        evidence = unique(row for _, rows in groups for row in rows)
