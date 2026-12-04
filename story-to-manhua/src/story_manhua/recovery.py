"""Operational scope, stable task identity and durable shared repair reservations."""

from copy import deepcopy

from .util import EngineError, digest, dumps

TRANSIENT = {"UPSTREAM_TIMEOUT", "UPSTREAM_NETWORK", "UPSTREAM_UNAVAILABLE", "RATE_LIMIT",
             "MCP_TRANSPORT", "MCP_STATUS", "MCP_NOT_READY", "MCP_PREFLIGHT", "MCP_PENDING"}
LOCAL = {"PLAN_CHALLENGE", "PLAN_UNRESOLVED", "STORYBOARD_BLOCKED"}


def task_local(error):
    return isinstance(error, EngineError) and error.code in LOCAL


def stable_task(data):
    value = deepcopy(data)
    for key in ("format_recovery", "plan_sha256", "plan_resolution_feedback"):
        value.pop(key, None)
    if isinstance(value.get("source_task"), dict):
        value["source_task"].pop("repair_case", None)
    return value


def shape_failure(error):
    details = error.details or {}
    if error.code == "MODEL_OUTPUT":
        return True
    return (details.get("validator") in {"type", "required", "additionalProperties", "minItems"}
            and len(details.get("path", [])) <= 1)


def dependent_ranges(plan, error):
    """Conservative structural dependencies; source meaning remains the editor's."""
    details = error.details or {}
    spans = [(r["source_start"], r["source_end"]) for r in details.get("challenges", [])]
    task = details.get("source_task")
    if not spans and task:
        spans = [(task["source_start"], task["source_end"])]
    selected, entities = [], {}
    for scene in plan["scenes"]:
        timeline = scene["timeline_id"]
        ids = {"character:" + c["character_id"] for c in scene["cast"]}
        ids.update("prop:" + p for p in scene["prop_ids"])
        ids.add("location:" + scene["location_id"])
        direct = any(scene["source_start"] <= end and scene["source_end"] >= start for start, end in spans)
        if direct or ids & entities.get(timeline, set()):
            selected.append([scene["source_start"], scene["source_end"]])
            entities.setdefault(timeline, set()).update(ids)
    return selected


def case_reference(engine, task, role):
    from .model_routing import request_settings

    runtime = request_settings(engine.effective_runtime(), role)
    for key in ("request_max_retries", "stream_max_retries"):
        runtime.get("provider", {}).pop(key, None)
    key = digest(dumps({"policy": "source_repair_case_v1", "config": engine.state["config_sha256"],
                        "task": task, "runtime": runtime}))
    return {"id": key, "root_range": [task["source_start"], task["source_end"]]}


def reserve_repair(engine, data, journal_path, attempt):
    """Two repair opportunities shared by descendants; reconnect retains its slot."""
    from .engine import load, save

    case = data.get("source_task", {}).get("repair_case")
    if not case:
        return True
    identifier = case.get("id", "")
    if len(identifier) != 64 or any(c not in "0123456789abcdef" for c in identifier):
        raise EngineError("CORRUPT", "Invalid source repair case ID")
    path = engine.project.root / "calls/recovery-cases" / (identifier + ".json")
    record = load(path) if path.exists() else {"policy": "source_repair_case_v1", "case": case, "reservations": {}}
    if record["case"] != case:
        raise EngineError("CORRUPT", "Repair case identity changed")
    reservation = journal_path.stem + ":" + str(attempt)
    slots = record["reservations"]
    if reservation not in slots:
        if len(slots) >= 2:
            return False
        slots[reservation] = {"status": "reserved", "attempt": attempt,
                              "journal": journal_path.relative_to(engine.project.root).as_posix()}
        save(path, record)
    return True


def finish_repair(engine, data, journal_path, attempt):
    from .engine import load, save

    case = data.get("source_task", {}).get("repair_case")
    if not case or not attempt:
        return
    path = engine.project.root / "calls/recovery-cases" / (case["id"] + ".json")
    if path.exists():
        record = load(path)
        record["reservations"][journal_path.stem + ":" + str(attempt)]["status"] = "returned"
        save(path, record)


def record_editor(engine, challenge, resolution):
    from .engine import load, save

    case = (challenge.get("source_task") or {}).get("repair_case")
    if not case:
        return
    path = engine.project.root / "calls/recovery-cases" / (case["id"] + ".json")
    record = load(path) if path.exists() else {"policy": "source_repair_case_v1", "case": case, "reservations": {}}
    event = {k: resolution.get(k) for k in ("issue_id", "round", "input_plan_sha256", "output_plan_sha256")}
    event["decision"] = resolution["resolution"]["decision"]
    events = record.setdefault("editor_resolutions", [])
    if event not in events:
        events.append(event)
        save(path, record)
