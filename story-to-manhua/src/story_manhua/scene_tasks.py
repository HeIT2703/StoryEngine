"""Scene-bounded text work inside stable, already published board numbers."""

from copy import deepcopy
from itertools import groupby

from . import source_contracts as resolved
from .schemas import validate
from .shot_policy import unit_guidance
from .util import EngineError, digest, dumps

POLICY = "scene_bounded_v2"


def partitions(units, plan, config):
    from .pipeline import scene_for

    result, current, previous = [], [], None
    for unit, guidance in zip(units, unit_guidance(units, config), strict=True):
        scene = scene_for(plan, unit["id"])
        identity = scene["scene_id"], guidance["segment_id"], guidance["segment_kind"]
        if current and identity != previous:
            result.append(current)
            current = []
        current.append(unit)
        previous = identity
    if current:
        result.append(current)
    return result


def contract(batch_id, units, plan, config):
    from .pipeline import scene_for

    scene = scene_for(plan, units[0]["id"])
    guidance = unit_guidance(units, config)[0]
    return {"policy": POLICY, "task_id": f"{batch_id}:{units[0]['id']}-{units[-1]['id']}",
            "batch_id": batch_id, "source_start": units[0]["id"], "source_end": units[-1]["id"],
            "scene_id": scene["scene_id"], "timeline_id": scene["timeline_id"],
            "scene_contract_sha256": digest(dumps(scene)),
            "segment_id": guidance["segment_id"], "segment_kind": guidance["segment_kind"]}


def preserve(engine, error, task, units, plan):
    """Reuse only unchanged rows that independently satisfy today's complete contract."""
    from .engine import load

    relative = (error.details or {}).get("row_repair", {}).get("journal")
    if not relative:
        return [], set()
    root = (engine.project.root / "calls/row-repairs").resolve()
    path = (engine.project.root / relative).resolve()
    if not path.is_relative_to(root):
        raise EngineError("CORRUPT", "Row-repair journal is outside the project's call records")
    journal = load(path)
    if journal.get("task", {}).get("source_task") != task:
        raise EngineError("CORRUPT", "Failed row-repair task no longer matches its recovery partition")
    value = journal.get("value")
    if not isinstance(value, dict) or value.get("plan_challenges"):
        return [], set()
    allowed = {u["id"] for u in units}
    accepted, covered, previous = [], set(), units[0]["id"]
    # A source range can own several distinct frozen views. Check the group;
    # each row alone intentionally covers only one of its required moments.
    raw_rows = value.get("shots")
    if not isinstance(raw_rows, list):
        return [], set()
    groups = groupby(raw_rows, key=lambda row: (row.get("source_start"), row.get("source_end"))
                     if isinstance(row, dict) else None)
    for _, group in groups:
        rows = list(group)
        try:
            from .cinematic import role

            validate(role(engine.config, resolved.SHOTS), {"shots": rows, "plan_challenges": []})
            start, end = rows[0]["source_start"], rows[0]["source_end"]
            if start < units[0]["id"] or end > units[-1]["id"] or end < start:
                continue
            span = set(range(start, end + 1))
            if start < previous or not span or not span <= allowed or span & covered:
                continue
            local = [u for u in units if u["id"] in span]
            shots = resolved.compile_shots({"shots": rows, "plan_challenges": []}, plan, local,
                                          engine.config, engine.state["bible"])
        except EngineError as failure:
            if failure.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                raise
            continue
        call = {**journal["metadata"], "row_repairs": journal["chain"],
                "preserved_after_exhaustion": True, "source_task": deepcopy(task)}
        for shot in shots:
            shot["prompt_author_call"] = call
        accepted.extend(shots)
        covered.update(span)
        previous = start
    return accepted, covered


def missing_groups(units, covered):
    groups, current = [], []
    for unit in units:
        if unit["id"] in covered:
            if current:
                groups.append(current)
                current = []
        else:
            current.append(unit)
    if current:
        groups.append(current)
    return groups


async def prepare(engine, batch_id, batch, plan, author):
    """Narrow failed work strictly by source range; never reset an identical task."""
    from .engine import save, validate_board
    from .shot_policy import check_dense
    from .visual_beats import anchor_shots

    calls = []

    async def generate(units, repair_case=None):
        task = contract(batch_id, units, plan, engine.config)
        from .cinematic import role
        from .recovery import case_reference, shape_failure

        repair_case = repair_case or case_reference(engine, task, role(engine.config, resolved.SHOTS))
        task["repair_case"] = repair_case
        try:
            shots, call = await author(units, batch_id, source_task=task)
            calls.append(call)
            return shots
        except EngineError as error:
            if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                raise
            if shape_failure(error):
                raise EngineError("STORYBOARD_BLOCKED", "Output shape still fails after two repairs; source splitting cannot correct its format",
                                  {"source_task": task, "failure_kind": "output_shape", "automatic_resume": False,
                                   "cause": {"code": error.code, "message": str(error), "details": error.details}}) from error
            kept, covered = preserve(engine, error, task, units, plan)
            groups = missing_groups(units, covered)
            if not covered and len(units) > 1:
                middle = len(units) // 2
                groups = [units[:middle], units[middle:]]
            if groups and len(units) == 1:
                raise EngineError("STORYBOARD_BLOCKED", "A single source unit still fails after two text repairs",
                                  {"source_task": task, "cause": {"code": error.code, "message": str(error),
                                   "details": error.details}, "automatic_resume": False,
                                   "required_action": "Correct the evidenced plan/input or upgrade the authoring protocol; an unchanged resume preserves the consumed repair budget."}) from error
            record = {"policy": POLICY, "source_task": task, "status": "running",
                      "cause": {"code": error.code, "message": str(error), "details": error.details},
                      "preserved_rows": [{"source_start": s["source_start"], "source_end": s["source_end"],
                                          "prompt_sha256": digest(s["draw_prompt"].encode())} for s in kept],
                      "children": [contract(batch_id, group, plan, engine.config) for group in groups]}
            path = engine.project.root / "calls/task-recoveries" / (digest(dumps(task)) + ".json")
            save(path, record)
            engine.progress(f"[scene_task] batch {batch_id} narrowed {units[0]['id']}-{units[-1]['id']} "
                            f"to {len(groups)} source tasks; preserved {len(kept)} valid rows")
            result = list(kept)
            for group in groups:
                result.extend(await generate(group, repair_case))
            result.sort(key=lambda s: s["source_start"])
            validate_board(result, units, engine.state["bible"])
            check_dense(result, engine.config)
            anchor_shots(result, units, engine.config)
            record["status"] = "complete"
            save(path, record)
            return result

    shots = []
    for part in partitions(batch, plan, engine.config):
        shots.extend(await generate(part))
    validate_board(shots, batch, engine.state["bible"])
    check_dense(shots, engine.config)
    anchor_shots(shots, batch, engine.config)
    from .cinematic import role

    return shots, {"role": role(engine.config, resolved.SHOTS), "source_task_policy": POLICY, "task_calls": calls}
