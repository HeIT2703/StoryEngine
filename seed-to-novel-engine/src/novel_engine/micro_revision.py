"""Selective immutable edition rebuild and agent-owned regression decisions."""

from copy import deepcopy

from .canon import check_state
from .editorial import audit_manuscript, load_checked, save_checked
from .final_revision import check_edit_plan, saved_call
from .micro import chapter_prefix, final_extract, shared_context
from .prose_patch import paragraphs, remap_beat_spans
from .reader_quality import with_reader_quality
from .revision_references import recover_candidate, source_requirements
from .storage import FILES, Store
from .util import EngineError, atomic_write, clean_prose, dumps, load_json


def save_result(store, path, checkpoint, result):
    checkpoint.update(exhausted=True, result=result)
    save_checked(path, checkpoint)
    atomic_write(store.root / "output/final_revision_report.json", dumps(result))
    return result


def promotion_journal(store):
    return store.root / "temp/final_revision_promotion.json"


def recover_promotion(store):
    """Finish the existing internal receipt if CURRENT switched before it was saved."""
    pending = load_checked(promotion_journal(store))
    if pending is None or store.pointer() != pending["target"]:
        return None
    result = pending["result"]
    path = store.root / "temp/final_revision" / pending["manuscript_sha256"][:16] / f"round_{result['round']}" / "checkpoint.json"
    checkpoint = load_checked(path)
    if (not checkpoint or checkpoint["source_revision"] != result["source_revision"]
            or checkpoint.get("promotion_target") != pending["target"]):
        raise EngineError("CORRUPT", "Promoted edition does not match the internal revision checkpoint")
    return save_result(store, path, checkpoint, result)


def source_chapters(store, head=None):
    result, previous = {}, None
    for path, manifest in store.history(head):
        state = {k: load_json(path / name) for k, name in FILES.items()}
        if manifest["kind"] == "chapter":
            result[manifest["chapter"]] = {
                "before": previous, "after": state, "qa": load_json(path / "qa.json"),
                "text": (path / "chapter.txt").read_text(encoding="utf-8"),
                "revision": manifest["revision"], "parent": manifest["parent"],
            }
        previous = state
    return result


def comparison_audit(audit, chapters):
    """Keep the full-story conclusion and actual findings relevant to this group."""
    report = audit["report"]
    scoped = {key: report[key] for key in ("verdict", "summary") if key in report}
    scoped["issues"] = []
    seen = set()
    for issue in report["issues"]:
        affected = issue.get("chapters", [])
        key = dumps(issue)
        if (not affected or chapters.intersection(affected)) and key not in seen:
            scoped["issues"].append(issue)
            seen.add(key)
    causal = audit.get("causality_audit")
    if causal:
        scoped["causality_conclusion"] = {key: causal[key] for key in ("verdict", "summary")}
    return scoped


def select_edition(engine, root, original_records, candidate_records, original_audit, candidate_audit):
    base = {
        "shared_prefix": shared_context(engine.store),
        "comparison_policy": (
            "Judge the complete changed chapter in this group and the exact transitions supplied. "
            "Use the conclusions and applicable findings from both whole-story audits for linked consequences. "
            "Unchanged chapters were already "
            "read by the audit agents. Do not treat an unaddressed finding outside this group's "
            "scope as a new regression, or claim to have reread absent prose."
        ),
    }
    if [row["chapter"] for row in original_records] != [row["chapter"] for row in candidate_records]:
        raise EngineError("UNVERIFIED_COMMIT", "Compared editions do not cover the same chapter sequence")
    changed = [
        index for index, (old, new) in enumerate(zip(original_records, candidate_records, strict=True))
        if old["text"] != new["text"]
    ]
    decisions = []
    for group, index in enumerate(changed, 1):
        old, new = original_records[index], candidate_records[index]
        scope = {old["chapter"]}
        boundaries = []
        for neighbor, part in ((index - 1, "ending"), (index + 1, "opening")):
            if not 0 <= neighbor < len(original_records):
                continue
            paragraph_index = -1 if part == "ending" else 0
            original = paragraphs(original_records[neighbor]["text"])[paragraph_index]["text"]
            candidate = paragraphs(candidate_records[neighbor]["text"])[paragraph_index]["text"]
            boundary = {"chapter": original_records[neighbor]["chapter"], "boundary": part}
            scope.add(boundary["chapter"])
            if original == candidate:
                boundary["shared_text"] = original
            else:
                boundary.update(original=original, candidate=candidate)
            boundaries.append(boundary)
        value, meta = saved_call(engine, "edition_selection", {
            **base, "comparison_group": group, "total_groups": len(changed),
            "original_audit": comparison_audit(original_audit, scope),
            "candidate_audit": comparison_audit(candidate_audit, scope),
            "changed_chapters": [original_records[item]["chapter"] for item in changed],
            "paired_passages": [{"chapter": old["chapter"], "part": 1, "parts": 1,
                                 "original": old["text"], "candidate": new["text"]}],
            "neighbor_boundaries": boundaries,
        }, root)
        decisions.append({"decision": value, "call": meta, "chapters": [old["chapter"]]})
    save_checked(root / "edition_selection.json", decisions)
    return bool(decisions) and all(x["decision"]["selected"] == "candidate" for x in decisions), decisions


def revise_once(engine, original_state, original_audit, round_number=1, external_review=None):
    store, config = engine.store, engine.store.config()
    root = store.root / "temp/final_revision" / original_audit["manuscript_sha256"][:16] / f"round_{round_number}"
    if external_review:
        root = store.root / "temp/external_revision" / external_review["id"]
    path = root / "checkpoint.json"
    checkpoint = load_checked(path) or {"source_revision": store.pointer(), "round": round_number, "manuscript_sha256": original_audit["manuscript_sha256"]}
    if checkpoint.get("exhausted"):
        return checkpoint["result"]
    source = checkpoint["source_revision"]

    def result_for(applied, reason, retained=False, feedback=None):
        result = {"round": round_number, "applied": applied, "reason": reason, "source_revision": source, "retained_original": retained, "revision_scope": "all_findings_v1", "selection_authority": "editor_agent"}
        if external_review:
            result.update(external_review_id=external_review["id"], resulting_revision=store.pointer())
        if feedback is not None:
            result["rejection_feedback"] = feedback
        return result

    def finish(applied, reason, retained=False, feedback=None):
        return save_result(store, path, checkpoint, result_for(applied, reason, retained, feedback))

    if external_review and checkpoint.get("promotion_target") == store.pointer():
        return finish(True, "Recovered the promoted external-review edition")
    if store.pointer() != source or checkpoint["manuscript_sha256"] != original_audit["manuscript_sha256"]:
        raise EngineError("STALE_STATE", "Edition source changed")
    save_checked(path, checkpoint)

    records = store.chapter_records()
    previous_results = previous_revision_feedback(store, root)
    context = with_reader_quality({
        **shared_context(store), "story_contract": original_state["world"]["story_contract"],
        "seed_anchors": original_state["world"].get("seed_anchors", []),
        "seed_promises": original_state["world"].get("seed_promises", []),
        "editorial_findings": original_audit["report"], "chapter_findings": store.chapter_findings(),
        "revision_scope": "all_findings_v1", "chapters": records, "planning_text_scope": "full",
        "previous_revision_results": previous_results,
    }, config)
    if external_review:
        context["external_editorial_notes"] = external_review["notes"]
        context["external_review_policy"] = (
            "Treat these user-supplied notes as evidence to verify against the pinned novel. "
            "Address supported findings with the smallest coherent edits. Preserve original "
            "canon where the notes do not justify a change."
        )
    plan, _ = saved_call(engine, "manuscript_edit_plan", context, root,
                         check=lambda value: check_edit_plan(value, config["total_chapters"]))
    if not any(c["revise"] for c in plan["chapters"]):
        return finish(False, "Editor found no actionable corrections after considering all findings")
    candidate = Store(root / "candidate")
    if not candidate.root.exists():
        candidate.initialize(config, (store.root / "seed.txt").read_bytes())
        atomic_write(candidate.config_path, store.config_path.read_bytes())
        for name in ("completion-policy.json", "audio-policy.json"):
            override = store.root / "temp" / name
            if override.exists():
                atomic_write(candidate.root / "temp" / name, override.read_bytes())
    if candidate.read() is None:
        initial = {k: load_json(store.history()[0][0] / name) for k, name in FILES.items()}
        initial["world"]["story_contract"] = deepcopy(plan["story_contract"])
        initial["world"]["seed_anchors"] = deepcopy(plan["seed_anchors"])
        initial["roadmap"] = deepcopy(original_state["roadmap"])
        check_state(initial)
        candidate.commit(initial, None, "foundation", source_revision=source, revision_round=round_number)
    candidate_engine = type(engine)(candidate, client=engine.client, progress=engine.progress)
    candidate_engine.epoch, candidate_engine.interrupted = engine.epoch, engine.interrupted
    candidate_engine.ledger_root = getattr(engine, "ledger_root", store.root)
    candidate_engine.finishing_draft = engine.finishing_draft
    original = source_chapters(store)
    requirements = source_requirements(original, original_state["roadmap"])
    engine.check_cancel()
    recovery = recover_candidate(candidate, source_chapters(candidate), requirements, root, source)
    retained = {}
    if recovery:
        for head in [*recovery.get("prior_candidate_heads", []), recovery["candidate_head"]]:
            retained.update(source_chapters(candidate, head))
    state = candidate.read()
    while state["active"]["chapter"] < config["total_chapters"]:
        engine.check_cancel()
        chapter = state["active"]["chapter"] + 1
        store.set_status("RUNNING", f"Final revision round {round_number}: chapter {chapter}",
                         stage="final_revision", chapter=chapter, round=round_number)
        entry, source_chapter = plan["chapters"][chapter - 1], original[chapter]
        # Exact semantic dependency equality is stronger than checking valid IDs.
        # This makes prefix reuse safe and also permits converged later canon.
        preceding_text = original[chapter - 1]["text"] if chapter > 1 else ""
        if not entry["revise"] and state == source_chapter["before"] and candidate.last_text() == preceding_text:
            qa = deepcopy(source_chapter["qa"])
            qa.update(reused_from_revision=source_chapter["revision"], final_revision_round=round_number, reuse_reason="identical_prose_and_complete_prior_state")
            candidate.commit(source_chapter["after"], candidate.pointer(), "chapter", text=source_chapter["text"], qa=qa)
            state = deepcopy(source_chapter["after"])
            continue
        prefix = chapter_prefix(candidate, state, chapter, config)
        brief = {"summary": plan["summary"], "current_change": entry,
                 "following_changes": plan["chapters"][chapter:chapter + 2],
                 "previous_revision_results": previous_results}
        source_references = requirements.get(chapter, ())
        if source_references:
            brief["later_source_dependencies"] = source_references
        prefix["chapter_prefix"]["editorial_revision"] = brief
        draft = {"title": original_state["roadmap"]["chapters"][str(chapter)]["title"], "text": source_chapter["text"]}
        is_final = chapter == config["total_chapters"]
        writer_meta = None
        if chapter in retained:
            draft["text"] = retained[chapter]["text"]
            writer_meta = retained[chapter]["qa"].get("writer_call")
        elif entry["revise"]:
            if config.get("revision_policy") == "paragraph_edits_v1":
                from .prose_patch import apply_edits, paragraphs

                patch, writer_meta = saved_call(candidate_engine, "final_scene_patch", {
                    "chapter_prefix": prefix["chapter_prefix"], "shared_prefix": prefix["shared_prefix"],
                    "chapter": chapter, "title": draft["title"], "is_final_chapter": is_final,
                    "paragraphs": [{"id": b["id"], "text": b["text"]} for b in paragraphs(draft["text"])],
                    "following_original_passage": records[chapter]["text"] if chapter < len(records) else "",
                }, root, check=lambda value, original=draft["text"], expected=chapter: (
                    apply_edits(original, value["edits"])
                    if value["chapter"] == expected else _wrong_chapter()
                ))
                draft = {"title": patch["title"], "text": apply_edits(draft["text"], patch["edits"])}
            else:
                draft, writer_meta = saved_call(candidate_engine, "final_chapter_repair", {"context": prefix["chapter_prefix"], "shared_prefix": prefix["shared_prefix"], "draft": draft, "seed": store.seed(), "is_final_chapter": is_final, "following_original_passage": records[chapter]["text"] if chapter < len(records) else ""}, root)
            draft["text"] = clean_prose(draft["text"])
        save_checked(root / f"chapter_{chapter:02d}_draft.json", draft)
        literary, qa_meta = saved_call(candidate_engine, "literary_qa", {**prefix, "chapter_text": draft["text"], "beat_layout_unavailable": True}, root)
        state, qa = final_extract(
            candidate_engine, state, chapter, draft["text"], literary, prefix, root,
            extra={"final_revision_round": round_number, "writer_call": writer_meta, "literary_call": qa_meta,
                   "beat_spans": remap_beat_spans(source_chapter["text"], draft["text"],
                                                  source_chapter["qa"].get("beat_spans", []))},
            source_references=source_references,
            reusable_source=source_chapter if draft["text"] == source_chapter["text"] else None,
        )
        candidate.commit(state, candidate.pointer(), "chapter", text=draft["text"], qa=qa)
    audit = candidate.editorial_review()
    if audit is None:
        audit = audit_manuscript(candidate_engine, state, prior_findings=original_audit["report"]["issues"])
        candidate.commit(state, candidate.pointer(), "editorial", editorial=audit)
    selected, decisions = select_edition(engine, root, records, candidate.chapter_records(), original_audit, audit)
    engine.check_cancel()
    if not decisions:
        return finish(False, "Editor found no actionable corrections that changed the chapter prose")
    if not selected:
        return finish(False, "Editor retained original after comparing the changed chapters and both audits", retained=True,
                      feedback={"candidate_audit": audit["report"],
                                "selection_decisions": [entry["decision"] for entry in decisions]})
    target = candidate.pointer()
    checkpoint["promotion_target"] = target
    save_checked(path, checkpoint)
    result = result_for(True, "Editor selected revised edition after comparing the changed chapters and both audits")
    result["resulting_revision"] = target
    if not external_review:
        save_checked(promotion_journal(store), {
            "target": target, "result": result, "manuscript_sha256": original_audit["manuscript_sha256"],
        })
    store.promote_edition(candidate, source)
    return save_result(store, path, checkpoint, result)


def _wrong_chapter():
    raise EngineError("MODEL_SCHEMA", "Prose patch chapter does not match the requested chapter")


def previous_revision_feedback(store, root):
    """Keep agent-owned rejection evidence available on the next round and resume."""
    path = store.root / "temp/final_revision_progress.json"
    results = deepcopy(load_json(path).get("results", [])) if path.exists() else []
    for result in results:
        if not result.get("retained_original") or result.get("rejection_feedback"):
            continue
        # Recover evidence from a pre-upgrade rejected edition without promoting it.
        prior = root.parent / f"round_{result['round']}"
        checkpoint = load_checked(prior / "checkpoint.json")
        if not checkpoint or checkpoint.get("source_revision") != result.get("source_revision"):
            continue
        decisions = load_checked(prior / "edition_selection.json") or []
        candidate = Store(prior / "candidate")
        audit = candidate.editorial_review() if candidate.root.exists() else None
        result["rejection_feedback"] = {"selection_decisions": [entry["decision"] for entry in decisions],
                                        "candidate_audit": audit["report"] if audit else None}
    return results
