"""Separate dispatched attempts, cache reuse and unknown billing data."""

from datetime import datetime

from .util import atomic_write, digest, dumps, load_json, utc_now

TOKEN_KEYS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")


def model_breakdown(measured, calls):
    metadata = {c.get("request_sha256"): c for c in calls}
    result = {}
    for record in measured:
        model = record.get("model") or metadata.get(record.get("request_sha256"), {}).get("model") or "unknown"
        row = result.setdefault(model, {"dispatched_attempts": 0, "attempts_with_unknown_usage": 0,
                                      "elapsed_model_seconds": 0, "usage": dict.fromkeys(TOKEN_KEYS, 0)})
        row["dispatched_attempts"] += 1
        row["attempts_with_unknown_usage"] += record.get("usage") is None
        row["elapsed_model_seconds"] += record.get("elapsed_seconds") or 0
        for key in TOKEN_KEYS:
            row["usage"][key] += (record.get("usage") or {}).get(key, 0) or 0
    for row in result.values():
        row["elapsed_model_seconds"] = round(row["elapsed_model_seconds"], 3)
        row["usage"]["total_tokens"] = row["usage"]["input_tokens"] + row["usage"]["output_tokens"]
    return result


def reconcile_attempts(root):
    """Called only after acquiring the project lock: no previous owner is live."""
    for path in (root / "calls/attempts").glob("*.json"):
        record = load_json(path)
        if record.get("status") != "running":
            continue
        key = record.get("request_sha256")
        directory = root / "calls" / key if key else None
        if directory and (directory / "metadata.json").is_file() and (directory / "response.json").is_file():
            meta = load_json(directory / "metadata.json")
            same_attempt = meta.get("dispatch_attempt_id") == path.stem
            if not meta.get("dispatch_attempt_id") and meta.get("created_at") and record.get("started_at"):
                same_attempt = datetime.fromisoformat(meta["created_at"]) >= datetime.fromisoformat(record["started_at"])
            if (meta.get("request_sha256") == key
                    and same_attempt
                    and meta.get("response_sha256") == digest((directory / "response.json").read_bytes())):
                record.update(status="succeeded", dispatched=True, usage=meta.get("usage"),
                              elapsed_seconds=meta.get("elapsed_seconds"), finished_at=meta.get("created_at"),
                              recovered_on_resume=True)
                atomic_write(path, dumps(record))
                continue
        record.update(status="interrupted", error_code="PRIOR_PROCESS_INTERRUPTED", finished_at=utc_now(),
                      elapsed_seconds=None, recovered_on_resume=True)
        atomic_write(path, dumps(record))


def usage_report(root, assets):
    from .billing import estimate

    images = [a["metadata"] for e in assets.values() for a in e["attempts"]
              if "metadata" in a and not a.get("image_content_reuse")]
    image_times = [m["generation_seconds"] for m in images if isinstance(m.get("generation_seconds"), (int, float))]
    calls = [load_json(path) for path in (root / "calls").glob("*/metadata.json")]
    attempts = [load_json(path) for path in (root / "calls/attempts").glob("*.json")]
    dispatched = [a for a in attempts if a.get("dispatched")]
    recorded = {a.get("request_sha256") for a in dispatched}
    legacy = [c for c in calls if c.get("request_sha256") not in recorded]
    measured = dispatched + legacy
    validations = [load_json(p) for p in (root / "calls/validations").glob("*.json")]
    refinements = [load_json(p)["data"] for p in (root / "calls/task-recoveries").glob("*.json")]
    cases = [load_json(p)["data"] for p in (root / "calls/recovery-cases").glob("*.json")]
    supervisors = [load_json(p)["data"] for p in (root / "supervision/attempts").glob("*.json")]
    validated_pairs = {(v.get("request_sha256"), v.get("response_sha256")) for v in validations}
    uncertain = [a for a in attempts if a.get("status") == "interrupted" and not a.get("dispatched")]
    totals = {key: sum((c.get("usage") or {}).get(key, 0) or 0 for c in measured) for key in TOKEN_KEYS}
    totals["total_tokens"] = totals["input_tokens"] + totals["output_tokens"]
    legacy_missing = sum(
        not (p.parent / "metadata.json").exists() and p.parent.name not in recorded
        for p in (root / "calls").glob("*/request.json")
    )
    return {
        "by_model": model_breakdown(measured, calls),
        "by_role": model_breakdown([{**row, "model": row.get("role")} for row in measured], []),
        "by_provider_model_effort": model_breakdown([
            {**row, "model": "/".join(str(row.get(k) or "unknown") for k in ("provider", "model", "effort"))}
            for row in measured], []),
        "local_rejections": sum(a.get("error_code") == "CLI_INPUT_LIMIT" or bool(a.get("local_rejection")) for a in attempts),
        "codex_successful_logical_calls": sum(a.get("status") == "succeeded" for a in dispatched) + len(legacy),
        "success_count_note": "Successful logical calls returned JSON at transport level; source acceptance is reported separately.",
        "source_validation_checks_accepted": sum(v["status"] == "accepted" for v in validations),
        "source_validation_checks_rejected": sum(v["status"] == "rejected" for v in validations),
        "normalized_responses_accepted": sum(v["status"] == "accepted" and bool(v.get("normalizations")) for v in validations),
        "format_recovery_dispatches": sum(bool(a.get("format_recovery_attempt")) for a in dispatched),
        "row_patch_dispatches": sum(a.get("role") in {"scene_shot_patch_v1", "scene_shot_patch_v2", "scene_shot_patch_v3", "scene_shot_patch_v4"} for a in dispatched),
        "repaired_job_cache_reuses": sum(v.get("origin") == "repaired_job_cache" for v in validations),
        "compatible_scene_cache_reuses": sum(v.get("origin") == "compatible_scene_cache" for v in validations),
        "source_task_refinements": len(refinements),
        "source_repair_cases": len(cases),
        "shared_repair_opportunities_reserved": sum(len(c["reservations"]) for c in cases),
        "shared_repair_responses_returned": sum(v["status"] == "returned" for c in cases for v in c["reservations"].values()),
        "case_editor_resolutions": sum(len(c.get("editor_resolutions", [])) for c in cases),
        "supervisor_process_attempts": len(supervisors),
        "supervisor_service_waits": sum(c.get("status", "").startswith("WAITING_") for c in supervisors),
        "source_task_refinements_completed": sum(r["status"] == "complete" for r in refinements),
        "source_task_rows_preserved": sum(len(r["preserved_rows"]) for r in refinements),
        "plan_challenges_reported": sum((v.get("error") or {}).get("code") == "PLAN_CHALLENGE" for v in validations),
        "plan_editor_dispatches": sum(a.get("role") in {"scene_plan_review_v1", "scene_plan_review_v2"} for a in dispatched),
        "format_recovery_dispatches_unmeasured": sum("format_recovery_attempt" not in a for a in dispatched),
        "source_validation_responses_unmeasured": sum(
            (c.get("request_sha256"), c.get("response_sha256")) not in validated_pairs
            for c in calls),
        "validation_history_note": "Checks include cache revalidation. Legacy dispatches without validation records are unmeasured, not accepted by inference.",
        "codex_dispatched_attempts": len(measured),
        "failed_or_interrupted_attempts": sum(a.get("status") in {"failed", "running", "interrupted"} for a in dispatched),
        "uncertain_dispatch_attempts": len(uncertain),
        "cached_response_reuses": sum(a.get("status") == "cache_hit" for a in attempts),
        "attempts_with_unknown_usage": sum(c.get("usage") is None for c in measured) + len(uncertain),
        "unmeasured_legacy_requests": legacy_missing,
        "http_transaction_count": None,
        "codex_reported_stream_reconnects": sum(a.get("codex_reported_stream_reconnects", 0) for a in dispatched),
        "cli_activity": {
            "first_event_measured": sum(a.get("first_cli_event_seconds") is not None for a in dispatched),
            "first_visible_output_measured": sum(a.get("first_cli_visible_model_output_seconds") is not None for a in dispatched),
            "note": "Per-dispatch timestamps and effective retry policies are in calls/attempts. CLI events are not upstream HTTP first-byte timings.",
        },
        "cli_image_attachments": {
            "measured_dispatches": sum("attached_image_count" in row for row in dispatched),
            "attachment_count": sum(row.get("attached_image_count", 0) for row in dispatched),
            "local_file_bytes": sum(row.get("attached_image_file_bytes", 0) for row in dispatched),
            "note": "Counts local files passed to dispatched CLI calls. This is not transmitted bytes or billable image tokens.",
        },
        "http_count_note": "Logical Codex dispatches are measured; wire-level HTTP count is unavailable.",
        "elapsed_model_seconds": round(sum(c.get("elapsed_seconds") or 0 for c in measured), 3),
        "elapsed_time_complete": not uncertain and all(c.get("status") != "running" and c.get("elapsed_seconds") is not None for c in measured),
        "calls_over_two_minutes": sum((c.get("elapsed_seconds") or 0) > 120 for c in measured),
        "usage": totals,
        "billing_estimate": estimate(measured),
        "usage_complete": not legacy_missing and not uncertain and all(c.get("usage") is not None for c in measured),
        "subset_note": "Cached input is part of input; reasoning output is part of output. Unknown usage is not zero cost.",
        "image_generations_completed": len(images),
        "image_effective_input_reuses": sum(bool(a.get("image_content_reuse")) for e in assets.values() for a in e["attempts"]),
        "image_backend_timing": {"measured_images": len(image_times),
                                 "generation_seconds_sum": round(sum(image_times), 3),
                                 "generation_seconds_mean": round(sum(image_times) / len(image_times), 3) if image_times else None,
                                 "generation_seconds_max": max(image_times) if image_times else None,
                                 "note": "Backend generation time; excludes client transport, PNG saves and checkpoint/export I/O."},
        "image_requests_started": sum(a.get("generation_started", False) for e in assets.values() for a in e["attempts"]),
        "ai_image_review_calls": sum(c.get("role") in {"character_review", "scene_review", "character_style_review", "scene_style_review"} for c in measured),
    }
