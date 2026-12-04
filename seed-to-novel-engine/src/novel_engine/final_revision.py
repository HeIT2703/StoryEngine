"""One whole-story editing pass, rebuilding canon on a separate immutable branch."""

from copy import deepcopy

from .canon import assess, prose_metrics
from .context import chapter_context, fingerprint
from .editorial import audit_manuscript, load_checked, save_checked
from .reader_quality import with_reader_quality
from .schemas import validate
from .storage import FILES, Store
from .util import EngineError, atomic_write, clean_prose, digest, dumps, load_json, response_text_error


def saved_call(engine, role, context, root, check=None):
    identity = {"role": role, "context": context}
    # These tasks can pass schema yet fail the later canon assessment. Explicit
    # retry refreshes them without discarding existing prose and committed work.
    epoch = getattr(engine, "epoch", 0)
    if epoch and role in {"state_extractor", "state_extractor_patch_v1", "state_repair_v2"}:
        identity["retry_epoch"] = epoch
    key = digest(dumps(identity))
    path = root / "calls" / (key + ".json")
    saved = load_checked(path)
    if saved is not None and response_text_error(saved["value"]):
        saved = None
    if saved is not None:
        try:
            validate(role, saved["value"])
            if check:
                check(saved["value"])
        except EngineError as error:
            if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                raise
        else:
            return saved["value"], saved["call"]
    value, metadata = engine.call(role, context, check=check) if check else engine.call(role, context)
    validate(role, value)
    if check:
        check(value)
    save_checked(path, {"value": value, "call": metadata})
    return value, metadata


def check_edit_plan(plan, total_chapters):
    if [row["chapter"] for row in plan["chapters"]] != list(range(1, total_chapters + 1)):
        raise EngineError("MODEL_SCHEMA", "Final edit plan must cover every chapter exactly once in order")


def revise_once(engine, original_state, original_audit, round_number=1):
    store, config = engine.store, engine.store.config()
    deliver = config.get("completion_policy") == "deliver_draft_v1"
    all_findings = config.get("final_revision_scope") == "all_findings_v1"
    chapter_findings = store.chapter_findings() if all_findings else []
    root = store.root / "temp/final_revision" / original_audit["manuscript_sha256"][:16]
    if deliver:
        root = root / f"round_{round_number}"
    checkpoint_path = root / "checkpoint.json"
    checkpoint = load_checked(checkpoint_path) or {
        "source_revision": store.pointer(),
        "round": round_number,
        "manuscript_sha256": original_audit["manuscript_sha256"],
    }
    if checkpoint.get("manuscript_sha256") != original_audit["manuscript_sha256"]:
        raise EngineError("CORRUPT", "Final revision checkpoint input mismatch")
    if checkpoint.get("exhausted"):
        return checkpoint["result"]
    source = checkpoint["source_revision"]
    if store.pointer() != source:
        raise EngineError("STALE_STATE", "Final revision source no longer matches CURRENT")
    save_checked(checkpoint_path, checkpoint)

    def finish_result(applied, reason):
        result = {"round": round_number, "applied": applied, "reason": reason, "source_revision": source}
        if all_findings:
            result.update(
                revision_scope="all_findings_v1",
                findings_submitted={
                    "whole_story": len(original_audit["report"]["issues"]),
                    "chapter": sum(len(entry["issues"]) for entry in chapter_findings),
                },
            )
        checkpoint.update(exhausted=True, result=result)
        save_checked(checkpoint_path, checkpoint)
        atomic_write(store.root / "output/final_revision_report.json", dumps(result))
        return result

    records = store.chapter_records()
    plan_input = {
        "language": config["language"],
        "base_genres": config["base_genres"],
        "custom_rules": config["custom_rules"],
        "seed": store.seed(),
        "story_contract": original_state["world"]["story_contract"],
        "seed_promises": original_state["world"].get("seed_promises", []),
        "seed_anchors": original_state["world"].get("seed_anchors", []),
        "editorial_findings": {
            "summary": original_audit["report"]["summary"],
            "issues": original_audit["report"]["issues"],
        },
        "chapter_summaries": [{"chapter": r["chapter"], "summary": r["summary"]} for r in records],
        "total_chapters": config["total_chapters"],
        "planning_text_scope": "full",
        "chapters": records,
    }
    with_reader_quality(plan_input, config)
    progress_path = store.root / "temp/final_revision_progress.json"
    if progress_path.exists():
        plan_input["previous_revision_results"] = load_json(progress_path).get("results", [])
    if "audio_experience" in original_audit["report"]:
        plan_input["audio_experience"] = original_audit["report"]["audio_experience"]
    if all_findings:
        plan_input["revision_scope"] = "all_findings_v1"
        plan_input["chapter_findings"] = chapter_findings
    store.set_status("RUNNING", f"Planning final manuscript revision {round_number}", stage="final_edit_plan")
    plan, _ = saved_call(engine, "manuscript_edit_plan", plan_input, root,
                         check=lambda value: check_edit_plan(value, config["total_chapters"]))
    if all_findings and not any(entry["revise"] for entry in plan["chapters"]):
        return finish_result(False, "Editor found no actionable corrections after considering all findings")
    candidate = Store(root / "candidate")
    if not candidate.root.exists():
        candidate.initialize(config, (store.root / "seed.txt").read_bytes())
        atomic_write(candidate.config_path, store.config_path.read_bytes())
        override = store.root / "temp/completion-policy.json"
        if override.exists():
            atomic_write(candidate.root / "temp/completion-policy.json", override.read_bytes())
    if candidate.read() is None:
        initial_path = store.history()[0][0]
        initial = {key: load_json(initial_path / name) for key, name in FILES.items()}
        initial["world"]["story_contract"] = plan["story_contract"]
        initial["world"]["seed_anchors"] = plan["seed_anchors"]
        initial["world"]["locations"] = deepcopy(original_state["world"]["locations"])
        initial["roadmap"] = deepcopy(original_state["roadmap"])
        candidate.commit(initial, None, "foundation", source_revision=source, revision_round=round_number)
    candidate_engine = type(engine)(candidate, client=engine.client, progress=engine.progress)
    candidate_engine.epoch = engine.epoch
    candidate_engine.interrupted = engine.interrupted
    state = candidate.read()
    while state["active"]["chapter"] < config["total_chapters"]:
        engine.check_cancel()
        chapter = state["active"]["chapter"] + 1
        entry = plan["chapters"][chapter - 1]
        brief = {
            "summary": plan["summary"],
            "current_change": entry,
            "following_changes": plan["chapters"][chapter : chapter + 2],
        }
        if all_findings:
            brief.update(
                revision_scope="all_findings_v1",
                chapter_findings=[entry for entry in chapter_findings if entry["chapter"] == chapter],
                whole_story_findings=[
                    issue for issue in original_audit["report"]["issues"] if chapter in issue["chapters"]
                ],
            )
        context = chapter_context(
            candidate, state, chapter, config, profile_hints=original_state["characters"]
        )
        context["editorial_revision"] = brief
        context["original_entity_registry"] = original_state["characters"]
        draft = {
            "title": original_state["roadmap"]["chapters"][str(chapter)]["title"],
            "text": records[chapter - 1]["text"],
        }
        writer_call = None
        if entry["revise"]:
            store.set_status(
                "RUNNING",
                f"Final revision: editing chapter {chapter}",
                stage="final_chapter_repair",
                chapter=chapter,
            )
            next_text = records[chapter]["text"] if chapter < len(records) else ""
            draft, writer_call = saved_call(
                candidate_engine,
                "final_chapter_repair",
                {
                    "context": context,
                    "draft": draft,
                    "seed": store.seed(),
                    "following_original_passage": next_text,
                },
                root,
            )
            draft["text"] = clean_prose(draft["text"])
        review_input = {"context": context, "draft": draft, "editorial_revision": brief}
        store.set_status(
            "RUNNING",
            f"Final revision: verifying chapter {chapter}",
            stage="final_revision_review",
            chapter=chapter,
        )
        report, metadata = saved_call(candidate_engine, "review", review_input, root)
        literary_report = deepcopy(report)
        state_repair_call = None
        for correction in range(2):
            problems, revised_state = assess(state, report, draft["text"], chapter, config)
            qa = {
                "draft_sha256": digest(draft["text"]),
                "context_sha256": fingerprint(context),
                "report": report,
                "call": metadata,
                "gate_errors": problems,
                "effective_verdict": "REPAIR_NEEDED" if problems else "PASS",
                "metrics": prose_metrics(draft["text"], config),
                "repairs_used": 0,
                "final_revision_round": round_number,
                "writer_call": writer_call,
                "review_corrections_used": correction,
                "literary_report": literary_report,
                "state_repair_call": state_repair_call,
                "literary_review_authority": "reviewer_agent",
            }
            atomic_write(root / f"chapter_{chapter:02d}_qa.json", dumps(qa))
            if not problems:
                candidate.commit(revised_state, candidate.pointer(), "chapter", text=draft["text"], qa=qa)
                state = revised_state
                break
            if deliver and revised_state is not None:
                qa["delivery_override"] = "draft_with_findings"
                candidate.commit(revised_state, candidate.pointer(), "chapter", text=draft["text"], qa=qa)
                state = revised_state
                break
            data_only = revised_state is None and (
                deliver
                or (
                    report["verdict"] == "PASS"
                    and not any(i["severity"] in ("major", "critical") for i in report["issues"])
                )
            )
            if data_only and correction == 0:
                store.set_status(
                    "RUNNING",
                    f"Final revision: correcting chapter {chapter} state references only",
                    stage="state_repair",
                    chapter=chapter,
                )
                report["state_delta"], state_repair_call = saved_call(
                    candidate_engine,
                    "state_repair",
                    {
                        "context": context,
                        "draft": draft,
                        "state_delta": report["state_delta"],
                        "state_data_errors": problems,
                    },
                    root,
                )
                continue
            return finish_result(
                False, f"Revised chapter {chapter} still needs attention; inspect final-revision QA"
            )
    audit = candidate.editorial_review()
    if audit is None:
        store.set_status("RUNNING", "Reading the revised whole manuscript once more", stage="final_reread")
        previous_findings = deepcopy(original_audit["report"]["issues"])
        for entry in chapter_findings:
            previous_findings.extend(
                {**deepcopy(issue), "chapters": [entry["chapter"]]} for issue in entry["issues"]
            )
        audit = audit_manuscript(candidate_engine, state, prior_findings=previous_findings)
        candidate.commit(state, candidate.pointer(), "editorial", editorial=audit)
    candidate.export()
    engine.check_cancel()
    store.promote_edition(candidate, source)
    return finish_result(
        True, "Single final revision promoted; whole-story verdict: " + audit["effective_verdict"]
    )
