"""Agent editorial decisions with bounded planning repairs and complete text coverage."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from .audio import review_role
from .prose_patch import paragraphs
from .reader_quality import with_reader_quality
from .release_quality import enabled as release_enabled
from .schemas import EDITORIAL_ISSUE
from .source_ranges import catalog, index_chapters, source_rows, validate_ranges
from .util import EngineError, atomic_write, digest, dumps, load_json, response_text_error

POLICY = "agent_reviews_v1"


def needs_revision(report):
    """Follow the agent's verdict/severity; never score literary content in code."""
    return report["verdict"] != "PASS" or any(
        issue["severity"] in ("major", "critical") for issue in report["issues"]
    )


def save_checked(path, value):
    atomic_write(path, dumps({"data": value, "sha256": digest(dumps(value))}))


def load_checked(path):
    if not path.exists():
        return None
    wrapper = load_json(path)
    if not isinstance(wrapper, dict) or digest(dumps(wrapper.get("data"))) != wrapper.get("sha256"):
        raise EngineError("CORRUPT", "Editorial checkpoint checksum mismatch")
    return wrapper["data"]


def reviewed_blueprint(engine, context):
    store, config = engine.store, engine.store.config()
    path = store.root / "temp/design/checkpoint.json"
    checkpoint = load_checked(path) or {}
    deliver = config.get("completion_policy") == "deliver_draft_v1"
    if checkpoint.get("exhausted") and checkpoint.get("epoch") == engine.epoch and not deliver:
        raise EngineError(
            "PLAN_QUALITY_GATE", "Plan repair budget exhausted; inspect temp/design/checkpoint.json"
        )
    identity = digest(dumps(context))
    if checkpoint and checkpoint.get("epoch") == engine.epoch:
        if checkpoint["input_sha256"] != identity:
            raise EngineError("CORRUPT", "Design inputs changed during the same attempt")
    else:
        checkpoint = {"epoch": engine.epoch, "input_sha256": identity, "repairs_used": 0}
    if "blueprint" not in checkpoint:
        value, metadata = engine.call("blueprint", context)
        checkpoint.update(blueprint=value, blueprint_call=metadata)
        save_checked(path, checkpoint)
    while True:
        engine.check_cancel()
        if checkpoint.get("repair_pending"):
            store.set_status("RUNNING", "Revising story design", stage="plan_repair")
            value, metadata = engine.call(
                "plan_repair",
                {
                    **context,
                    "blueprint": checkpoint["blueprint"],
                    "review": checkpoint["review"],
                },
            )
            checkpoint.update(blueprint=value, blueprint_call=metadata, repair_pending=False)
            checkpoint.pop("reviewed_blueprint_sha256", None)
            save_checked(path, checkpoint)
        plan_hash = digest(dumps(checkpoint["blueprint"]))
        if checkpoint.get("reviewed_blueprint_sha256") != plan_hash:
            store.set_status("RUNNING", "Reviewing seed promises and ending mechanism", stage="plan_review")
            review_input = {**context, "blueprint": checkpoint["blueprint"]}
            if checkpoint.get("review"):
                review_input["prior_review"] = checkpoint["review"]
            report, metadata = engine.call("plan_review", review_input)
            checkpoint.update(review=report, review_call=metadata, reviewed_blueprint_sha256=plan_hash)
            save_checked(path, checkpoint)
        if not needs_revision(checkpoint["review"]):
            return checkpoint
        limit = config["max_repairs"] if deliver else min(1, config["max_repairs"])
        if checkpoint["repairs_used"] >= limit:
            checkpoint["exhausted"] = True
            if deliver:
                checkpoint["delivery_decision"] = "continue_with_findings"
                save_checked(path, checkpoint)
                engine.progress("[design] repair budget used; continuing with recorded findings")
                return checkpoint
            save_checked(path, checkpoint)
            raise EngineError(
                "PLAN_QUALITY_GATE", "Design needs revision after its bounded repair; inspect design QA"
            )
        checkpoint.update(repairs_used=checkpoint["repairs_used"] + 1, repair_pending=True)
        save_checked(path, checkpoint)


def audit_contexts(shared, chapters):
    """A whole-story task receives every requested raw chapter without a size gate."""
    return [{**shared, "mode": "full", "chapters": chapters}]


def review_groups(chapters):
    """Review every chapter in order. Group by chapter, never by prompt size."""
    return [chapters[start:start + 4] for start in range(0, len(chapters), 4)]


def reconcile_findings(value, material, source, review):
    """Keep each material finding unless a verified model decision accounts for it."""
    report = deepcopy(value["report"])
    final = {}
    claims = defaultdict(list)
    for number, issue in enumerate(report["issues"], 1):
        ident = f"s-{digest(dumps(issue))[:16]}-{number}"
        for original in issue.pop("source_issue_ids"):
            claims[original].append({
                "action": "link", "target_id": ident, "reason": "Linked by synthesis",
            })
        final[ident] = issue
    for row in value["dismissed"]:
        claims[row["id"]].append({"action": "dismiss", "target_id": "", "reason": row["reason"]})

    targets = {key: issue for key, issue in final.items() if issue["severity"] in {"major", "critical"}}
    decisions = {}
    for ident in material:
        rows = claims[ident]
        if len(rows) != 1:
            continue
        row = rows[0]
        valid_link = row["action"] == "link" and row["target_id"] in targets
        valid_dismissal = row["action"] == "dismiss" and bool(row["reason"].strip())
        if valid_link or valid_dismissal:
            decisions[ident] = row

    remaining = sorted(material.keys() - decisions.keys())
    extra_calls = []
    patch_error = None
    if remaining:
        evidence_ids = {key for ident in remaining for key in material[ident]["source_ids"]}
        # Include linked evidence for the frozen targets as well, if a target
        # retained an original finding elsewhere in the same synthesis.
        for ident, row in decisions.items():
            if row["target_id"] in targets:
                evidence_ids.update(material[ident]["source_ids"])

        def check_decisions(patch):
            rows = patch["decisions"]
            if len(rows) != len(remaining) or {row["id"] for row in rows} != set(remaining):
                raise EngineError("MODEL_SCHEMA", "Repair must decide each unresolved finding exactly once")
            for row in rows:
                if not row["reason"].strip() or (
                    row["target_id"] not in targets if row["action"] == "link" else bool(row["target_id"])
                ):
                    raise EngineError("MODEL_SCHEMA", f"Invalid reconcile decision for {row['id']}")

        try:
            patch, call = review({
                "unresolved": {key: material[key] for key in remaining},
                "available_targets": targets,
                "source_paragraphs": {key: source[key] for key in sorted(evidence_ids) if key in source},
            }, "audit_finding_reconcile", False, check=check_decisions)
            extra_calls.append(call)
            for row in patch["decisions"]:
                decisions[row["id"]] = {key: row[key] for key in ("action", "target_id", "reason")}
        except EngineError as exc:
            if exc.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT", "MODEL_OUTPUT_LIMIT", "UPSTREAM_CONTEXT", "CIRCUIT_OPEN"}:
                raise
            patch_error = exc.code

    for ident, issue in material.items():
        decision = decisions.setdefault(ident, {
            "action": "retain", "target_id": "",
            "reason": "No validated disposition; the original finding is preserved.",
        })
        if decision["action"] == "retain":
            report["issues"].append({key: value for key, value in issue.items() if key != "source_ids"})
    if needs_revision(report):
        report["verdict"] = "REPAIR_NEEDED"
    return report, {
        "material_dispositions": [{"id": key, **row} for key, row in sorted(decisions.items())],
        "synthesis_targets": targets,
        "unresolved_after_synthesis": remaining,
        "unknown_source_issue_ids": sorted(claims.keys() - material.keys()),
        **({"reconcile_error": patch_error} if patch_error else {}),
    }, extra_calls


def chapter_audits(engine, shared, chapters, review):
    """Both lanes read every chapter. Checkpoint each segment and each synthesis."""
    indexed = {
        row["chapter"]: [{"id": f"c{row['chapter']:02d}-{p['id']}", "text": p["text"]}
                         for p in paragraphs(row["text"])]
        for row in chapters
    }
    groups = review_groups([row["chapter"] for row in chapters])
    valid_chapters = set(indexed)
    range_index = index_chapters(chapters)
    chapter_paragraph_counts = catalog(range_index)
    base = {k: v for k, v in shared.items() if k not in {"chapter_findings", "seed"}}
    base["issue_categories"] = EDITORIAL_ISSUE["properties"]["category"]["enum"]
    prior = shared.get("chapter_findings", [])

    def lane(segment_role, synthesis_role):
        parts, calls, cited = [], [], {}
        for index, group in enumerate(groups, 1):
            engine.progress(f"[{segment_role}] group {index}/{len(groups)} chapters {group[0]}–{group[-1]}")
            passages = [{"chapter": n, "paragraphs": indexed[n]} for n in group]
            source = {p["id"]: p["text"] for row in passages for p in row["paragraphs"]}

            def check_segment(value, group=group, source=source):
                ids = [a["source_id"] for a in value["anchors"]]
                for issue in value["issues"]:
                    if not issue["chapters"] or not set(issue["chapters"]).issubset(group):
                        raise EngineError("MODEL_SCHEMA", "Segment issue chapters must belong to its reviewed group")
                    ids.extend(issue["source_ids"])
                if any(key not in source for key in ids):
                    raise EngineError("MODEL_SCHEMA", "Segment cites an unknown paragraph ID")

            context = {
                **base, "mode": "segment", "segment": index, "chapter_scope": group,
                "chapters": passages,
                "chapter_findings": [row for row in prior if row["chapter"] in group],
            }
            report, call = review(context, segment_role, False, check=check_segment)
            parts.append({"chapters": group, "report": report})
            calls.append(call)
            refs = {a["source_id"] for a in report["anchors"]}
            refs.update(key for i in report["issues"] for key in i["source_ids"])
            cited.update({key: source[key] for key in sorted(refs)})

        material = {
            f"g{group_index}-i{issue_index}": issue
            for group_index, part in enumerate(parts, 1)
            for issue_index, issue in enumerate(part["report"]["issues"], 1)
            if issue["severity"] in {"critical", "major"}
        }
        linked_parts = deepcopy(parts)
        for group_number, part in enumerate(linked_parts, 1):
            for issue_number, issue in enumerate(part["report"]["issues"], 1):
                key = f"g{group_number}-i{issue_number}"
                if key in material:
                    issue["source_issue_id"] = key

        def synthesize(reread):
            def check_synthesis(value):
                requested = value["reread"]
                if (value["report"] is None) == (not requested):
                    raise EngineError("MODEL_SCHEMA", "Return either a final report or exact paragraph ranges to reread")
                if requested:
                    if reread or value["dismissed"]:
                        raise EngineError("MODEL_SCHEMA", "Read additional evidence once, before any issue dispositions")
                    validate_ranges(requested, chapter_paragraph_counts)
                if value["report"] and any(not issue["chapters"] or not set(issue["chapters"]).issubset(valid_chapters)
                                           for issue in value["report"]["issues"]):
                    raise EngineError("MODEL_SCHEMA", "Synthesis references an unknown chapter")

            extra = source_rows(range_index, reread)
            extra_ids = {p["id"] for row in extra for p in row["paragraphs"]}
            value, call = review({
                **base, "mode": "synthesis", "seed": shared["seed"],
                "segment_reports": linked_parts, "coverage": groups,
                "material_source_index": {
                    key: {field: issue[field] for field in ("severity", "chapters", "source_ids")}
                    for key, issue in material.items()
                },
                "chapter_paragraph_counts": chapter_paragraph_counts,
                "source_paragraphs": {k: v for k, v in cited.items() if k not in extra_ids},
                "reread_sources": extra, "reread_available": not reread,
            }, synthesis_role + "_v2", False, check=check_synthesis)
            calls.append(call)
            return value, {p["id"]: p["text"] for row in extra for p in row["paragraphs"]}

        value, supplied = synthesize([])
        if value["reread"]:
            value, supplied = synthesize(value["reread"])
        final, dispositions, reconciled = reconcile_findings(value, material, {**cited, **supplied}, review)
        return final, {"segments": parts, "synthesis_policy": "source_issue_ids_v2", **dispositions}, calls + reconciled

    engine.store.set_status("RUNNING", "Auditing all chapters in independently saved groups",
                            stage="chapter_group_audit")
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="novel-audit-group") as pool:
        audio = pool.submit(lane, "audio_audit_segment", "audio_audit_synthesis")
        causal = pool.submit(lane, "causal_audit_segment", "causal_audit_synthesis")
        final, audio_parts, audio_calls = audio.result()
        forensic, causal_parts, causal_calls = causal.result()
    final = {**final, "issues": [*final["issues"], *forensic["issues"]]}
    if needs_revision(forensic):
        final["verdict"] = "REPAIR_NEEDED"
    return final, forensic, groups, audio_calls + causal_calls, {
        "audio": audio_parts, "causality": causal_parts,
    }


def audit_manuscript(engine, state, prior_findings=None):
    store, config = engine.store, engine.store.config()
    records = store.chapter_records()
    if len(records) != config["total_chapters"]:
        raise EngineError("EDITORIAL_INPUT", "Whole-story review requires all committed chapters")
    shared = {
        "language": config["language"],
        "base_genres": config["base_genres"],
        "custom_rules": config["custom_rules"],
        "duration": config["duration"],
        "seed": store.seed(),
        "story_contract": state["world"]["story_contract"],
        "seed_promises": state["world"].get("seed_promises", []),
        "seed_anchors": state["world"].get("seed_anchors", []),
        "chapter_summaries": [{"chapter": r["chapter"], "summary": r["summary"]} for r in records],
    }
    if config.get("final_revision_scope") == "all_findings_v1":
        shared["chapter_findings"] = store.chapter_findings()
    if prior_findings:
        key = (
            "previous_findings"
            if config.get("final_revision_scope") == "all_findings_v1"
            else "previous_material_findings"
        )
        shared[key] = prior_findings
    with_reader_quality(shared, config)
    role = review_role(config)
    chapters = [{"chapter": r["chapter"], "text": r["text"]} for r in records]
    contexts = audit_contexts(shared, chapters)
    manuscript_hash = digest(store.manuscript())
    root = store.root / "temp/editorial" / manuscript_hash[:16]
    calls, reports, coverage = [], [], []

    def review(context, review_role=role, record=True, check=None):
        # Existing projects retain their exact saved-call names.
        context_hash = digest(dumps({"role": review_role, "context": context})) if review_role != role else digest(dumps(context))
        path = root / (context_hash[:24] + ".json")
        saved = load_checked(path)
        if saved is not None and saved.get("input_sha256") != context_hash:
            raise EngineError("CORRUPT", "Editorial cache input mismatch")
        if saved is not None and response_text_error(saved["report"]):
            saved = None
        if saved is None:
            report, metadata = (engine.call(review_role, context, check=check) if check else
                                engine.call(review_role, context))
            saved = {"report": report, "call": metadata, "input_sha256": context_hash}
            save_checked(path, saved)
        elif check:
            check(saved["report"])
        if record:
            calls.append(saved["call"])
            return saved["report"]
        return saved["report"], saved["call"]

    if (len(chapters) > 4 and release_enabled(config)
            and config.get("editorial_execution") == "parallel_snapshot_v1"):
        final, forensic, coverage, calls, parts = chapter_audits(engine, shared, chapters, review)
        return {
            "policy": POLICY, "evaluated_revision": store.pointer(), "manuscript_sha256": manuscript_hash,
            "chapter_count": len(records), "coverage": coverage, "report": final, "calls": calls,
            "effective_verdict": "REPAIR_NEEDED" if needs_revision(final) else "PASS",
            "causality_audit": forensic, "causality_coverage": coverage, "segment_reviews": parts,
        }

    parallel = None
    if release_enabled(config) and config.get("editorial_execution") == "parallel_snapshot_v1":
        store.set_status("RUNNING", "Independent audio and causality agents reading the same snapshot", stage="parallel_manuscript_review")
        # Workers write distinct hash-bound cache files; commits and report merging
        # stay on this thread. Await both lanes even when one fails, preserving caches.
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="novel-review") as pool:
            paired = [(pool.submit(review, deepcopy(c), role, False),
                       pool.submit(review, deepcopy(c), "causality_audit", False)) for c in contexts]
            parallel = [(a.result(), b.result()) for a, b in paired]

    for index, context in enumerate(contexts):
        covered = [c["chapter"] for c in context["chapters"]]
        store.set_status(
            "RUNNING",
            "Reading manuscript for editorial acceptance",
            stage="manuscript_review",
            chapters=covered,
        )
        if parallel is None:
            report = review(context)
        else:
            report, call = parallel[index][0]
            calls.append(call)
        coverage.append(covered)
        reports.append({"chapters": covered, "report": report})
    if len(reports) == 1:
        final = reports[0]["report"]
    else:
        store.set_status("RUNNING", "Reconciling whole-story editorial findings", stage="editorial_synthesis")
        final = review({**shared, "mode": "synthesis", "segment_reports": reports, "chapters": chapters[-1:]})
    forensic = None
    if release_enabled(config):
        parts = []
        for index, context in enumerate(contexts):
            store.set_status("RUNNING", "Tracing causal and continuity evidence", stage="causality_audit")
            if parallel is None:
                report = review(context, "causality_audit")
            else:
                report, call = parallel[index][1]
                calls.append(call)
            parts.append({"chapters": [c["chapter"] for c in context["chapters"]], "report": report})
        forensic = parts[0]["report"] if len(parts) == 1 else review(
            {**shared, "mode": "synthesis", "segment_reports": parts, "chapters": chapters[-1:]}, "causality_audit"
        )
        # Preserve both agents' judgments. No prose scoring, semantic deduplication
        # or silent dismissal of one lane's finding in Python.
        final["issues"] = [*final["issues"], *forensic["issues"]]
        if needs_revision(forensic):
            final["verdict"] = "REPAIR_NEEDED"
    return {
        "policy": POLICY,
        "evaluated_revision": store.pointer(),
        "manuscript_sha256": manuscript_hash,
        "chapter_count": len(records),
        "coverage": coverage,
        "report": final,
        "calls": calls,
        "effective_verdict": "REPAIR_NEEDED" if needs_revision(final) else "PASS",
        **({"causality_audit": forensic, "causality_coverage": coverage} if forensic else {}),
    }
