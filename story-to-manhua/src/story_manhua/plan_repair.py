"""Durable, agent-authored plan patches. Code applies paths, never invents story facts."""

import asyncio
import json
from copy import deepcopy
from pathlib import Path

from .util import EngineError, digest, dumps

ROLE = "scene_plan_repair_v1"
POLICY = "plan_patch_journal_v1"
PLAN_ROLES = {"scene_director_v5", "scene_director_v6", "scene_plan_review_v1", "scene_plan_review_v2"}
MODEL_ERRORS = {"MODEL_SCHEMA", "MODEL_OUTPUT"}


def schema(obj, text, items):
    return obj(reason=text(None), evidence_source_units=items({"type": "integer", "minimum": 1}, None),
               changes=items(obj(op={"type": "string", "enum": ["add", "remove", "replace"]},
                                 path=text(None, 0), value_json=text(None)), None, 1))


INSTRUCTIONS = """
Repair the supplied candidate for original_role using original_task's complete source,
registry and timeline rules. errors identifies the rejected fields and allowed values.
Return localized JSON-pointer changes, not a rewritten plan. Preserve every unaffected
field verbatim. value_json is one JSON-encoded replacement value; for remove use "null".
Use add/remove/replace with RFC6901 pointer escaping (~0 and ~1); array indexes are zero
based, '-' appends. Apply changes in sequence. Evidence IDs remain original global IDs.
For a director modify only /scenes; for a review modify its decision/replacements/reason,
evidence_source_units or screen_readback. Root replacement path='' is only for a broken
root shape. A referenced entity's source_unit cannot be later than that scene's end.
Determine the actual first applicable source disclosure. Do not clamp a future citation
to a convenient earlier number: remove/move the relationship or correct the scene from
the source. Use registered IDs exactly. Anonymous crowds belong in staging/reason text,
not invented canonical character IDs. Treat offscreen references as offscreen.
This is an editorial correction, not image QA. Return only the requested JSON.
"""


def apply(candidate, patch, role):
    result = deepcopy(candidate)
    allowed = {"scenes"} if role.startswith("scene_director") else {
        "decision", "replacements", "reason", "evidence_source_units", "screen_readback"}
    for index, change in enumerate(patch["changes"]):
        path = change["path"]
        try:
            value = json.loads(change["value_json"])
            if path == "":
                if change["op"] != "replace" or isinstance(result, dict) and set(result) & allowed:
                    raise ValueError("Root replacement is reserved for a broken root shape")
                result = value
                continue
            if not path.startswith("/"):
                raise ValueError("Expected an absolute JSON pointer")
            parts = [p.replace("~1", "/").replace("~0", "~") for p in path[1:].split("/")]
            if parts[0] not in allowed:
                raise ValueError("Patch is outside the original role's editable fields")
            parent = result
            for part in parts[:-1]:
                if isinstance(parent, list):
                    if not part.isdigit():
                        raise ValueError("Invalid array index")
                    parent = parent[int(part)]
                else:
                    parent = parent[part]
            last, op = parts[-1], change["op"]
            if isinstance(parent, list):
                if last == "-" and op == "add":
                    parent.append(value)
                    continue
                if not last.isdigit():
                    raise ValueError("Invalid array index")
                n = int(last)
                if n > len(parent) or n == len(parent) and op != "add":
                    raise ValueError("Array index outside candidate")
                if op == "add":
                    parent.insert(n, value)
                elif op == "remove":
                    parent.pop(n)
                else:
                    parent[n] = value
            elif isinstance(parent, dict):
                if op != "add" and last not in parent:
                    raise ValueError("Target field does not exist")
                if op == "remove":
                    del parent[last]
                else:
                    parent[last] = value
            else:
                raise ValueError("Patch parent is not a container")
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise EngineError("MODEL_SCHEMA", "Plan patch cannot be applied",
                              {"change_index": index, "path": path, "cause": str(error)}) from error
    return result


def failure(error):
    return {"code": error.code, "message": str(error), "details": error.details}


async def chat(engine, role, data, images, checked):
    from .engine import load, save
    from .model_routing import request_settings
    from .schemas import validate
    from .validation_log import record

    runtime = request_settings(engine.effective_runtime(), role, data)
    runtime = deepcopy(runtime)
    for transport_key in ("request_max_retries", "stream_max_retries"):
        runtime.get("provider", {}).pop(transport_key, None)
    identity = {"policy": POLICY, "role": role, "task": data,
                "config": engine.state["config_sha256"], "runtime": runtime,
                "images": [digest(Path(p).read_bytes()) for p in images]}
    path = engine.project.root / "calls/plan-repairs" / (digest(dumps(identity)) + ".json")
    journal = load(path) if path.exists() else {"policy": POLICY, "status": "initial", "used_repairs": 0,
                                               "candidate": None, "metadata": {}, "patches": []}

    def exhausted():
        return EngineError("PLAN_REPAIR_EXHAUSTED", "Plan still fails after two editorial repairs; checkpoint preserved",
                           {"automatic_resume": False, "journal": path.relative_to(engine.project.root).as_posix(),
                            "repairs_used": journal["used_repairs"], "cause": journal.get("error"),
                            "required_action": "Correct the evidenced source/protocol; unchanged resume retains this budget."})

    if journal["status"] == "exhausted":
        raise exhausted()
    if journal["status"] == "complete":
        return checked(journal["candidate"], {**journal["metadata"], "cache_hit": True,
                                             "plan_repairs": journal["patches"]}, origin="plan_repair_cache")
    if journal["status"] == "initial":
        save(path, journal)
        raw, metadata = None, {}
        try:
            raw, metadata = await asyncio.to_thread(engine.client.call, role, data, images=images)
            result = checked(raw, metadata)
        except EngineError as error:
            if error.code not in MODEL_ERRORS:
                raise
            journal.update(candidate=getattr(error, "previous_response", raw), metadata=metadata,
                           status="repairing", error=failure(error))
            save(path, journal)
        else:
            journal.update(candidate=raw, metadata=metadata, status="complete")
            save(path, journal)
            return result
    while journal["used_repairs"] < 2:
        if engine.cancelled():
            raise EngineError("PAUSED", "Pause requested")
        attempt = journal["used_repairs"] + 1
        payload = {"original_role": role, "original_task": data, "candidate": journal["candidate"],
                   "errors": journal["error"], "format_recovery": {"attempt": attempt, "scope": "plan_fields"}}
        patch_call, candidate = {}, journal["candidate"]
        try:
            if isinstance(candidate, (dict, list)):
                patch, patch_call = await asyncio.to_thread(engine.client.call, ROLE, payload, images=images)
                validate(ROLE, patch)
                record(engine.project.root / "calls", ROLE, patch_call, patch, attempt=attempt, origin="plan_patch_schema")
                candidate = apply(candidate, patch, role)
                journal["patches"].append({"patch": patch, "call": patch_call})
            else:
                # Syntax/root failures have no editable JSON tree yet.
                recovery = {**data, "format_recovery": {"attempt": attempt, "previous_error": journal["error"],
                                                        "previous_response": candidate}}
                candidate, patch_call = await asyncio.to_thread(engine.client.call, role, recovery, images=images)
            result = checked(candidate, {**patch_call, "plan_repairs": journal["patches"]}, attempt,
                             origin="plan_repaired_candidate")
        except EngineError as error:
            if error.code not in MODEL_ERRORS:
                raise  # network/pause keeps the same unconsumed repair
            journal.update(used_repairs=attempt, candidate=candidate, error=failure(error))
            save(path, journal)
        else:
            journal.update(used_repairs=attempt, candidate=candidate, metadata=patch_call, status="complete")
            save(path, journal)
            return result
    journal["status"] = "exhausted"
    save(path, journal)
    raise exhausted()
