"""Repair invalid source-linked rows without regenerating accepted prompt text."""

import asyncio
from copy import deepcopy
from pathlib import Path

from .schemas import validate
from .source_contracts import PATCH
from .util import EngineError, digest, dumps
from .validation_log import record

PROTOCOL = "row_splice_v2"


def journal_path(engine, role, data, images, *, legacy=False, original=False):
    """An unchanged task keeps its repair budget across processes and network settings."""
    from .model_routing import request_settings
    from .recovery import stable_task

    runtime = request_settings(engine.effective_runtime(), role, data)
    for key in ("request_max_retries", "stream_max_retries"):
        runtime.get("provider", {}).pop(key, None)
    if not runtime.get("provider"):
        runtime.pop("provider", None)
    identity = {"role": role, "data": data if legacy or original else stable_task(data), "config": engine.state["config_sha256"],
                "runtime": runtime, "images": [digest(Path(p).read_bytes()) for p in images]}
    if not legacy:
        identity["repair_protocol"] = PROTOCOL
    return engine.project.root / "calls/row-repairs" / (digest(dumps(identity)) + ".json")


def exhausted(error, engine, path, data):
    details = deepcopy(error.details) if isinstance(error.details, dict) else {"cause_details": error.details}
    details["row_repair"] = {"status": "exhausted", "protocol": PROTOCOL,
                             "journal": path.relative_to(engine.project.root).as_posix(),
                             "batch_id": data.get("batch_id"), "source_task": data.get("source_task"),
                             "repair_attempts_used": 2}
    return EngineError(error.code, str(error), details)


def task_data(journal):
    """Recover the original packet from both legacy and versioned repair journals."""
    task = journal.get("task")
    if task is None:
        payload = journal.get("payload", {})
        task = payload.get("original_task", payload)
    return {key: value for key, value in task.items() if key != "format_recovery"}


def local_identity(data):
    # Feedback explains an edit; exact local source/scene contracts remain the
    # authority. Every candidate is still checked against today's complete task.
    from .recovery import stable_task

    return digest(dumps(stable_task(data)))


def compatible_jobs(engine, role, data, images):
    """Only a global plan stamp may differ; local source/contracts/config/refs may not."""
    from .engine import load

    index = getattr(engine, "_scene_cache_index", None)
    stamp = data.get("plan_sha256")
    if index is None or index["plan_sha256"] != stamp:
        index = {"plan_sha256": stamp, "entries": {}}
        for path in (engine.project.root / "calls/row-repairs").glob("*.json"):
            prior = load(path)
            if prior["status"] == "complete":
                original = task_data(prior)
                index["entries"].setdefault(local_identity(original), []).append((path, prior, original))
        engine._scene_cache_index = index
    for path, prior, original in index["entries"].get(local_identity(data), []):
        # The filename certifies the exact config/runtime and reference-image hashes
        # used by the original job. A similar-looking raw prompt is insufficient.
        if path in (journal_path(engine, role, original, images),
                    journal_path(engine, role, original, images, original=True),
                    journal_path(engine, role, original, images, legacy=True)):
            yield prior, original


def row_indices(error):
    details = error.details or {}
    if details.get("row_errors"):
        return sorted({item["shot_index"] for item in details["row_errors"]})
    if type(details.get("shot_index")) is int:
        return [details["shot_index"]]
    path = details.get("path", [])
    if len(path) > 1 and path[0] == "shots" and type(path[1]) is int:
        return [path[1]]
    return []


async def chat(engine, role, data, images, checked, *, cache_only=False):
    from . import cinematic, visible_scene
    from .engine import load, save

    patch_role = visible_scene.PATCH if role == visible_scene.SHOTS else cinematic.PATCH if role == cinematic.SHOTS else PATCH
    path = journal_path(engine, role, data, images)
    if cache_only:
        for candidate in (path, journal_path(engine, role, data, images, legacy=True),
                          journal_path(engine, role, data, images, original=True)):
            if not candidate.exists():
                continue
            prior = load(candidate)
            if prior["status"] != "complete":
                continue
            try:
                result = checked(prior["value"], {**prior["metadata"], "cache_hit": True,
                                 "row_repairs": prior["chain"]}, origin="repaired_job_cache")
            except EngineError as error:
                if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT", "PLAN_CHALLENGE"}:
                    raise
                continue
            return result
        for prior, original in compatible_jobs(engine, role, data, images):
            try:
                return checked(prior["value"], {**prior["metadata"], "cache_hit": True,
                               "row_repairs": prior["chain"],
                               "cache_revalidation": {"original_plan_sha256": original.get("plan_sha256"),
                                                      "current_plan_sha256": data.get("plan_sha256"),
                                                      "local_packet_unchanged": True}}, origin="compatible_scene_cache")
            except EngineError as error:
                if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT", "PLAN_CHALLENGE"}:
                    raise
        return None
    if not path.exists():
        # Migrate an exact-facts receipt, including exhausted/pending budgets.
        # Its original filename must prove config/runtime/reference identity.
        from .engine import save

        index = getattr(engine, "_repair_migration_index", None)
        if index is None:
            index = {}
            for old_path in (engine.project.root / "calls/row-repairs").glob("*.json"):
                prior = load(old_path)
                old_task = task_data(prior)
                index.setdefault(local_identity(old_task), []).append((old_path, prior, old_task))
            engine._repair_migration_index = index
        for old_path, saved, old_task in index.get(local_identity(data), []):
            prior = deepcopy(saved)
            if old_path not in (journal_path(engine, role, old_task, images, original=True),
                                journal_path(engine, role, old_task, images, legacy=True)):
                continue
            prior["migrated_from"] = old_path.relative_to(engine.project.root).as_posix()
            save(path, prior)
            break
    journal = load(path) if path.exists() else {"attempt": 0, "value": None, "metadata": {},
                "chain": [], "payload": data, "role": role, "indices": [], "status": "running",
                "task": data, "repair_protocol": PROTOCOL}
    if journal["status"] == "complete":
        return checked(journal["value"], {**journal["metadata"], "cache_hit": True,
                       "row_repairs": journal["chain"]}, origin="repaired_job_cache")
    from .recovery import finish_repair, reserve_repair

    for used in range(1, journal["attempt"] + 1):
        reserve_repair(engine, data, path, used)
    old_feedback = digest(dumps(task_data(journal).get("plan_resolution_feedback", [])))
    new_feedback = digest(dumps(data.get("plan_resolution_feedback", [])))
    if journal["status"] == "challenged" and old_feedback != new_feedback:
        # An editor has answered the dispute. Continue this same case/budget,
        # rather than replaying the old challenge or manufacturing a new task.
        journal["status"] = "running"
        journal.setdefault("editor_handoffs", []).append({"previous": old_feedback, "current": new_feedback})
    if journal["status"] == "running":
        if journal["role"] == role:
            journal["payload"] = {**data, **{k: v for k, v in journal["payload"].items()
                                           if k in {"format_recovery"}}}
        else:
            journal["payload"] = {**journal["payload"], "original_task": data}
        journal["task"] = data
    if journal["status"] in {"exhausted", "challenged"}:
        error = journal["error"]
        failure = EngineError(error["code"], error["message"], error["details"])
        raise exhausted(failure, engine, path, data) if journal["status"] == "exhausted" else failure
    value, metadata, chain = journal["value"], journal["metadata"], journal["chain"]
    payload, dispatch_role, indices = journal["payload"], journal["role"], journal["indices"]

    def checkpoint(attempt, status="running", error=None):
        journal.update(attempt=attempt, value=value, metadata=metadata, chain=chain,
                       payload=payload, role=dispatch_role, indices=indices, status=status)
        if error:
            journal["error"] = {"code": error.code, "message": str(error), "details": error.details}
        save(path, journal)
        if status == "complete":
            engine._scene_cache_index = None

    for attempt in range(journal["attempt"], 3):
        if engine.cancelled():
            raise EngineError("PAUSED", "Pause requested")
        if attempt and not reserve_repair(engine, data, path, attempt):
            error = EngineError("MODEL_SCHEMA", "This source case has used its two shared repair opportunities",
                                {"repair_case": data.get("source_task", {}).get("repair_case"),
                                 "failure_kind": "repair_budget", "automatic_resume": False})
            checkpoint(attempt, "exhausted", error)
            raise exhausted(error, engine, path, data)
        checkpoint(attempt)
        try:
            raw, call = await asyncio.to_thread(engine.client.call, dispatch_role, payload, images=images)
        except EngineError as error:
            if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                raise  # transport/pause resumes the same attempt, with its own retry policy
            finish_repair(engine, data, path, attempt)
            if attempt == 2:
                checkpoint(attempt, "exhausted", error)
                raise exhausted(error, engine, path, data) from error
            dispatch_role = role
            payload = {**data, "format_recovery": {"attempt": attempt + 1,
                       "previous_error": {"code": error.code, "message": str(error), "details": error.details},
                       "previous_response": getattr(error, "previous_response", value), "instruction": "Return the complete required JSON, preserving valid staging."}}
            checkpoint(attempt + 1)
            continue
        finish_repair(engine, data, path, attempt)
        if dispatch_role == patch_role:
            try:
                validate(patch_role, raw)
                if raw["plan_challenges"]:
                    raise EngineError("PLAN_CHALLENGE", "Repair agent challenges its source plan",
                                      {"batch_id": data["batch_id"], "plan_sha256": data["plan_sha256"],
                                       "challenges": raw["plan_challenges"]})
                actual = [row["shot_index"] for row in raw["replacements"]]
                if sorted(actual) != indices:
                    raise EngineError("MODEL_SCHEMA", "Row patch must replace exactly the requested indices",
                                      {"expected_indices": indices, "actual_indices": actual})
                candidate = deepcopy(value)
                replacements = {row["shot_index"]: row["shots"] for row in raw["replacements"]}
                candidate["shots"] = [deepcopy(shot) for index, original in enumerate(value["shots"])
                                      for shot in replacements.get(index, [original])]
                record(engine.project.root / "calls", patch_role, call, raw, attempt=attempt, origin="row_patch_schema")
                value = candidate
                chain.append({"request_sha256": call.get("request_sha256"),
                              "response_sha256": call.get("response_sha256"), "shot_indices": indices,
                              "replacement_counts": {str(i): len(replacements[i]) for i in indices}})
            except EngineError as error:
                record(engine.project.root / "calls", patch_role, call, raw, attempt=attempt, error=error, origin="row_patch_schema")
                if error.code == "PLAN_CHALLENGE" or attempt == 2:
                    checkpoint(attempt, "challenged" if error.code == "PLAN_CHALLENGE" else "exhausted", error)
                    if error.code == "PLAN_CHALLENGE":
                        raise
                    raise exhausted(error, engine, path, data) from error
                payload = {**payload, "patch_error": {"code": error.code, "message": str(error), "details": error.details},
                           "previous_patch": raw, "format_recovery": {"attempt": attempt + 1, "scope": "rows"}}
                checkpoint(attempt + 1)
                continue
        else:
            value, metadata = raw, call
        try:
            result = checked(value, {**metadata, "row_repairs": deepcopy(chain)}, attempt,
                             origin="repaired_candidate" if chain else "dispatch")
            checkpoint(attempt, "complete")
            return result
        except EngineError as error:
            if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT"} or attempt == 2:
                checkpoint(attempt, "challenged" if error.code == "PLAN_CHALLENGE" else "exhausted", error)
                if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                    raise
                raise exhausted(error, engine, path, data) from error
            indices = row_indices(error)
            indices = [i for i in indices if isinstance(value, dict) and 0 <= i < len(value.get("shots", []))]
            failure = {"code": error.code, "message": str(error), "details": error.details}
            if indices:
                dispatch_role = patch_role
                payload = {"original_task": data, "shot_indices": indices, "errors": failure,
                           "format_recovery": {"attempt": attempt + 1, "scope": "rows"},
                           "invalid_rows": [{"shot_index": i, "shot": value["shots"][i]} for i in indices],
                           "unchanged_coverage": [{"shot_index": i, "source_start": row.get("source_start"),
                               "source_end": row.get("source_end"), "action": row.get("action"),
                               "sha256": digest(dumps(row))} for i, row in enumerate(value["shots"]) if i not in indices]}
            else:
                # Structural regrouping (gaps/overlap/root shape) can require a whole board.
                dispatch_role = role
                payload = {**data, "format_recovery": {"attempt": attempt + 1, "previous_error": failure,
                           "previous_response": value, "instruction": "Repair the grouping/shape, preserving valid prompts. Return complete JSON with plan_challenges."}}
            checkpoint(attempt + 1)
    raise AssertionError("unreachable")
