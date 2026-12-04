"""Resumable scene writing; literary assessment precedes one final state extraction."""

from copy import deepcopy

from .canon import assess, foundation, prose_metrics
from .context import chapter_context, fingerprint
from .editorial import load_checked, needs_revision, save_checked
from .final_revision import saved_call
from .plan_integrity import (
    inspect,
    inspect_arc,
    inspect_world,
    legacy_last_good,
    read_cached,
    record_candidate,
    repair_data,
)
from .prose_patch import paragraphs
from .reader_quality import with_reader_quality
from .release_quality import enabled as release_enabled
from .revision_references import missing_declarations
from .scene_boundary import candidates as boundary_candidates
from .scene_boundary import editorial_hints, revised_beats
from .source_memory import POLICIES as FOCUSED_POLICIES
from .source_memory import TARGETED_POLICY
from .state_integrity import (
    CONTRACT,
    POLICY,
    pending_items,
    reference_issues,
    registry,
    restore_referenced_declarations,
)
from .util import EngineError, atomic_write, clean_prose, digest, dumps, response_text_error


def shared_context(store, state=None):
    config = store.config()
    return {
        "seed": store.seed(), "language": config["language"], "base_genres": config["base_genres"],
        "custom_rules": config["custom_rules"], "total_chapters": config["total_chapters"],
        "duration": config["duration"], "chapter_target": config["chapter_target"], "counting_unit": config["unit"],
        "channel_profile": config.get("channel_profile", {}), "channel_history": config.get("channel_history", []),
        "static_world": deepcopy(state["world"]) if state else {},
    }


def upsert(values, updates, key="id"):
    table = {x[key]: deepcopy(x) for x in values}
    for value in updates:
        table[value[key]] = deepcopy(value)
    return list(table.values())


def apply_patch(blueprint, patch):
    result = deepcopy(blueprint)
    if patch["updated_contract"]["apply"]:
        result["story_contract"] = deepcopy(patch["updated_contract"]["contract"])
    for target in ("characters", "locations", "facts", "threads", "chapters"):
        if target == "facts":
            result["initial_state"]["facts"] = upsert(result["initial_state"]["facts"], patch["upserted_facts"])
        else:
            result[target] = upsert(result[target], patch["upserted_" + target], "chapter" if target == "chapters" else "id")
    initial = result["initial_state"]
    initial["characters"] = upsert(initial["characters"], patch["initial_character_statuses"], "character_id")
    initial["knowledge"] = upsert(initial["knowledge"], patch["initial_knowledge"], "character_id")
    initial["items"] = upsert(initial["items"], patch["initial_items"])
    result["chapters"].sort(key=lambda c: c["chapter"])
    return result


def design(engine):
    store, config = engine.store, engine.store.config()
    root = store.root / "temp/micro_design"
    context = with_reader_quality(shared_context(store), config)
    world, world_meta = saved_call(engine, "world_and_cast", {"shared_prefix": context}, root)
    path = root / "validated_checkpoint.json"
    checkpoint = load_checked(path)
    if checkpoint is None:
        legacy = load_checked(root / "checkpoint.json")
        if legacy is None:
            _, _, _, world_errors = inspect_world(world, config)
            if world_errors:
                world, _, remaining, _ = repair_data(engine, root, world, config, inspect_world, saved_call)
                if world is None:
                    raise EngineError("PLAN_DATA", "World references need attention: " + (remaining or world_errors)[0]["message"])
        roadmap_context = {"shared_prefix": context, "world_and_cast": world}
        if legacy is None and read_cached(root, "chapter_roadmap", roadmap_context) is None:
            roadmap_context["roadmap_registry"] = {
                name: [row["id"] for row in world[name]] for name in ("characters", "locations")
            }
        roadmap, _ = saved_call(engine, "chapter_roadmap", roadmap_context, root)
        base = {**world, **roadmap}
        checkpoint = {"accepted": None, "pending": legacy["blueprint"] if legacy else base,
                      "repairs_used": legacy["repairs_used"] if legacy else 0}
        if legacy:
            checkpoint["accepted"] = legacy_last_good(root, base, context, config, checkpoint["repairs_used"], apply_patch)
        save_checked(path, checkpoint)
    while True:
        raw = checkpoint["pending"]
        if raw is not None:
            candidate, _, additions, problems = inspect(raw, config)
            receipt = {"raw_blueprint": raw, "repair_round": checkpoint["repairs_used"],
                       "index_additions": additions, "data_errors": problems}
            if problems:
                candidate, repaired_additions, remaining, attempts = repair_data(
                    engine, root, candidate, config, inspect, saved_call,
                )
                receipt.update(reference_repair_attempts=[
                    {key: value for key, value in attempt.items() if key != "accepted"}
                    | {"accepted": attempt["accepted"] is not None} for attempt in attempts
                ], repaired_index_additions=repaired_additions, remaining_errors=remaining)
            receipt["accepted"] = candidate is not None
            if candidate is not None:
                receipt["validated_sha256"] = digest(dumps(candidate))
            if additions or problems:
                receipt_file = record_candidate(root, receipt).relative_to(store.root).as_posix()
            if candidate is None and checkpoint["accepted"] is None:
                raise EngineError("PLAN_DATA", "No structurally valid plan: " + (remaining or problems)[0]["message"])
            if candidate is None:
                engine.progress("[plan] data correction rejected; keeping the last valid plan")
                checkpoint.setdefault("rejected_repairs", []).append({"round": checkpoint["repairs_used"],
                              "receipt": receipt_file, "errors": remaining or problems})
            checkpoint.update(accepted=candidate if candidate is not None else checkpoint["accepted"], pending=None)
            save_checked(path, checkpoint)
        bp = checkpoint["accepted"]
        state = foundation(bp, config)
        review, metadata = saved_call(engine, "plan_review", {"shared_prefix": context, "blueprint": bp}, root)
        if not needs_revision(review) or checkpoint["repairs_used"] >= config["max_repairs"]:
            state["world"].update(seed_promises=review["seed_promises"], seed_anchors=review["seed_anchors"], design_review=review, design_findings=review["issues"])
            if checkpoint.get("rejected_repairs"):
                state["world"]["plan_rejected_repairs"] = checkpoint["rejected_repairs"]
            store.commit(state, None, "foundation")
            atomic_write(store.root / "temp/blueprint.json", dumps({"blueprint": bp, "call": world_meta,
                         "design_review": review, "design_review_call": metadata, "reviewed_blueprint_sha256": digest(dumps(bp))}))
            return state
        patch, _ = saved_call(engine, "plan_patch", {"shared_prefix": context, "blueprint": bp, "review": review,
                             "state_data_errors": [], "repair_round": checkpoint["repairs_used"] + 1}, root)
        checkpoint.update(pending=apply_patch(bp, patch), repairs_used=checkpoint["repairs_used"] + 1)
        save_checked(path, checkpoint)


def plan_preview(store, state):
    lines = [f"# {state['world']['title']}", "", state["world"]["story_contract"]["central_question"], "", "Thời lượng là ước tính. Chưa viết văn, chưa tạo audio."]
    for chapter in state["roadmap"]["chapters"].values():
        lines += ["", f"## {chapter['chapter']}. {chapter['title']}", chapter["goal"], "Hệ quả: " + chapter["consequence"]]
        lines += [f"- {beat['objective']} → {beat['change']}" for beat in chapter["beats"]]
    atomic_write(store.root / "output/plan_preview.md", "\n".join(lines) + "\n")


def chapter_prefix(store, state, chapter, config):
    return {"shared_prefix": shared_context(store, state), "chapter_prefix": chapter_context(store, state, chapter, config)}


def final_extract(engine, state, chapter, text, literary, prefix, root, repairs_used=0, extra=None,
                  *, source_references=(), reusable_source=None):
    config = engine.store.config()
    from .state_patch import POLICY as PATCH_POLICY
    from .state_patch import ROLE as PATCH_ROLE
    from .state_patch import expand

    patch = config.get("state_patch_policy") == PATCH_POLICY
    reference_context = {"required_source_declarations": source_references} if source_references else {}
    payload = {**prefix, "final_chapter_text": text}
    reuse_key = None
    extraction = None
    reuse_revision = None
    if patch and config.get("request_memory_policy") in FOCUSED_POLICIES:
        from .request_context import prepare
        from .source_memory import extraction_view

        semantic_request, _ = prepare(PATCH_ROLE, extraction_view(payload))
        reuse_key = fingerprint(semantic_request)
        if reusable_source:
            source_qa = reusable_source["qa"]
            source_report = source_qa["report"]
            if (source_qa.get("extraction_input_sha256") == reuse_key
                    and source_qa.get("state_integrity", {}).get("ready")
                    and not source_qa.get("state_repair_call")
                    and not missing_declarations(state, source_references, source_report["state_delta"])):
                _, source_candidate = assess(state, source_report, text, chapter, config)
                if source_candidate is not None:
                    extraction = {key: source_report[key] for key in ("summary", "memory_summary", "state_delta")}
                    extraction_meta = {**source_qa["extraction_call"], "cache_hit": True}
                    reuse_revision = reusable_source["revision"]
    if extraction is None:
        extraction, extraction_meta = saved_call(
            engine, PATCH_ROLE if patch else "state_extractor", {**payload, **reference_context}, root,
            check=(lambda value: expand(value, state)) if patch else None,
        )
        if patch:
            extraction = expand(extraction, state)
    report = {key: deepcopy(value) for key, value in literary.items() if key not in ("failed_beat_indices", "pause_after_beat_indices", "audio_clear")}
    report.update(deepcopy(extraction))
    state_call = None
    restored_items = []
    for correction in range(3):
        diagnostics = []
        deferred = False
        errors, candidate = assess(state, report, text, chapter, config)
        if candidate is None and correction == 2 and config.get("completion_policy") == "deliver_draft_v1":
            # Preserve only unresolved item references as explicit data, never
            # fabricate a person, a transfer or a successful literary review.
            errors, candidate = assess(state, report, text, chapter, config, defer_item_references=True)
            deferred = candidate is not None
        missing = missing_declarations(state, source_references, report["state_delta"])
        if missing:
            diagnostics = [
                {"path": f"state_delta.{entry['field']}", "value": entry["declaration"]["id"],
                 "expected": "Preserve this source-backed identity used by later chapters"}
                for entry in missing
            ]
            ids = ", ".join(row["value"] for row in diagnostics)
            errors.append(f"Chapter {chapter} lost required source IDs: {ids}")
            candidate = None
        if candidate is not None:
            unresolved = pending_items(candidate)
            qa = {
                "draft_sha256": digest(text), "context_sha256": fingerprint(prefix), "report": report,
                "literary_report": deepcopy(literary), "call": extraction_meta,
                "extraction_call": extraction_meta, "state_repair_call": state_call,
                "effective_verdict": "REPAIR_NEEDED" if errors else "PASS", "gate_errors": errors,
                "metrics": prose_metrics(text, config), "repairs_used": repairs_used,
                "review_corrections_used": correction, "literary_review_authority": "reviewer_agent",
                "state_integrity": {"policy": POLICY, "ready": not unresolved,
                                    "deferred_at_budget": deferred,
                                    "pending_items": unresolved, "restored_item_declarations": restored_items},
                **(extra or {}),
            }
            if errors:
                qa["delivery_override"] = "draft_with_findings"
            if reuse_key is not None:
                qa["extraction_input_sha256"] = reuse_key
            if reuse_revision is not None:
                qa["reused_extraction_from_revision"] = reuse_revision
            return candidate, qa
        if correction == 2:
            raise EngineError("STATE_DATA", "State references remain invalid; completed prose is preserved in the chapter checkpoint. " + errors[-1])
        previous = report["state_delta"]
        diagnostics.extend(reference_issues(state, previous))
        # A contract version in this task's key bypasses obsolete failed repair
        # responses without invalidating any saved prose or immutable inputs.
        revised, state_call = saved_call(engine, "state_repair_v2", {
            **prefix, **reference_context, "draft": {"text": text}, "state_delta": previous,
            "state_data_errors": diagnostics or [{"path": "state_delta", "message": errors[-1]}],
            "reference_registry": registry(state), "state_contract": CONTRACT,
            "correction": correction + 1,
        }, root)
        report["state_delta"], restored = restore_referenced_declarations(state, previous, revised)
        restored_items.extend(x for x in restored if x not in restored_items)
    raise AssertionError("unreachable")


def write_chapter(engine, state, chapter):
    store, config = engine.store, engine.store.config()
    prefix = chapter_prefix(store, state, chapter, config)
    path = store.checkpoint_path(chapter)
    root = path.parent
    checkpoint = load_checked(path) or {"context_sha256": fingerprint(prefix), "beats": {}, "repairs_used": 0, "pending_repairs": []}
    if checkpoint["context_sha256"] != fingerprint(prefix):
        raise EngineError("CORRUPT", "Scene checkpoint inputs changed")
    outline = state["roadmap"]["chapters"][str(chapter)]
    beats = outline["beats"]
    scoped_repair = config.get("request_memory_policy") == TARGETED_POLICY

    def assembled():
        return clean_prose("\n\n".join(checkpoint["beats"][str(k)]["beat_text"].strip() for k in sorted(map(int, checkpoint["beats"]))))

    def save():
        checkpoint["draft"] = {"title": outline["title"], "text": assembled()}
        save_checked(path, checkpoint)

    def prior_text(index):
        return "\n\n".join(
            checkpoint["beats"][str(k)]["beat_text"] for k in range(1, index) if str(k) in checkpoint["beats"]
        )

    def generate(index, repairing=False):
        payload = {
            **prefix, "chapter": chapter, "beat_index": index, "beat_plan": beats[index - 1],
            "target_units_estimate": round(config["chapter_target"] / len(beats)),
            "is_chapter_ending_beat": index == len(beats), "is_final_chapter": chapter == config["total_chapters"],
            "previous_beats_text": prior_text(index),
        }
        if repairing:
            payload.update(original_beat=checkpoint["beats"][str(index)], literary_qa=checkpoint["qa"], repair_round=checkpoint["repairs_used"], following_beat=checkpoint["beats"].get(str(index + 1)))
        if release_enabled(config):
            if repairing:
                payload["following_beats"] = [checkpoint["beats"][str(k)] for k in range(index + 1, len(beats) + 1)]
        def check_indices(value):
            if value["chapter"] != chapter or value["beat_index"] != index:
                raise EngineError("MODEL_SCHEMA", "Beat output indices differ from the requested scene")

        value, metadata = saved_call(engine, "beat_repair" if repairing else "beat_writer", payload, root, check=check_indices)
        value["beat_text"] = clean_prose(value["beat_text"])
        checkpoint["beats"][str(index)] = value
        checkpoint.setdefault("beat_calls", []).append(metadata)

    def try_pair(index):
        following = index + 1
        if (config.get("beat_writing_policy") != "adjacent_pair_v1"
                or checkpoint.get("pairing_disabled") or following > len(beats)
                or str(following) in checkpoint["beats"] or chapter == config["total_chapters"]):
            return False
        first, second = beats[index - 1:following]
        if first["location_id"] != second["location_id"] or set(first["character_ids"]) != set(second["character_ids"]):
            return False

        def check_pair(value):
            actual = [(beat["chapter"], beat["beat_index"]) for beat in value["beats"]]
            if actual != [(chapter, index), (chapter, following)]:
                raise EngineError("MODEL_SCHEMA", "Paired beat indices differ from the requested scenes")
            if any(not clean_prose(beat["beat_text"]).strip() for beat in value["beats"]):
                raise EngineError("MODEL_SCHEMA", "Each paired scene needs nonempty prose")

        try:
            value, metadata = saved_call(engine, "beat_pair", {
                **prefix, "chapter": chapter, "beat_indices": [index, following],
                "beat_plans": [first, second], "previous_beats_text": prior_text(index),
                "target_units_estimate": round(config["chapter_target"] / len(beats)),
                "is_chapter_ending_beat": following == len(beats), "is_final_chapter": False,
            }, root, check=check_pair)
        except EngineError as error:
            if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT", "MODEL_OUTPUT_LIMIT", "UPSTREAM_CONTEXT"}:
                raise
            checkpoint["pairing_disabled"] = True
            engine.progress(f"[beat_pair] chapter {chapter} continuing with individual scenes after {error.code}")
            save()
            return False
        for beat in value["beats"]:
            checkpoint["beats"][str(beat["beat_index"])] = {**beat, "beat_text": clean_prose(beat["beat_text"])}
        checkpoint.setdefault("beat_calls", []).append(metadata)
        return True

    def patch_boundary(index):
        if not release_enabled(config):
            return False
        processed = checkpoint.setdefault("boundary_attempts", {}).setdefault(str(checkpoint["repairs_used"]), [])
        if scoped_repair and any(index in group for group in processed):
            return False  # The agent already requested the normal full-scene fallback.
        pair = next((p for p in boundary_candidates(checkpoint["beats"])
                     if index in p["beat_indices"] and p["beat_indices"] not in processed
                     and not (scoped_repair and any(set(p["beat_indices"]) & set(group) for group in processed))), None)
        if not pair and not scoped_repair:
            return False
        if scoped_repair and checkpoint.get("whole_chapter_repair_round") == checkpoint["repairs_used"]:
            pair = {"beat_indices": list(range(1, len(beats) + 1))}
        elif not pair:
            pair = {"beat_indices": [index]}
        indices = pair["beat_indices"]
        current = checkpoint["beats"]
        patch_context = {
            **prefix, "chapter": chapter, **pair, "repair_round": checkpoint["repairs_used"],
            "boundary_beats": [{"beat_index": n, "plan": beats[n - 1],
                                "paragraphs": [{"id": p["id"], "text": p["text"]}
                                               for p in paragraphs(current[str(n)]["beat_text"])]}
                               for n in indices],
            "previous_beats_text": prior_text(indices[0]),
            "following_beat": current.get(str(indices[-1] + 1)),
            "literary_qa": checkpoint["qa"],
            **({"is_final_chapter": chapter == config["total_chapters"],
                "pending_beat_indices": [n for n in checkpoint["pending_repairs"] if n in indices]} if scoped_repair else {}),
        }

        def check_patch(value):
            revised_beats(current, indices, value["edits"])
            if scoped_repair:
                rewrite = value["needs_full_rewrite"]
                edited = {row["beat_index"] for row in value["edits"]}
                if len(set(rewrite)) != len(rewrite) or set(rewrite) - set(indices) or set(rewrite) & edited:
                    raise EngineError("MODEL_SCHEMA", "Full rewrites must refer to distinct, unedited scenes in scope")

        role = "scene_repair_patch_v2" if scoped_repair else "scene_boundary_patch"
        try:
            result, receipt = saved_call(engine, role, patch_context, root, check=check_patch)
        except EngineError as exc:
            if exc.code not in {"MODEL_OUTPUT", "MODEL_SCHEMA", "MODEL_OUTPUT_LIMIT", "UPSTREAM_CONTEXT"}:
                raise
            processed.append(indices)
            return False
        processed.append(indices)
        checkpoint.setdefault("beat_calls", []).append(receipt)
        if not result["edits"] and not scoped_repair:
            return False
        if result["edits"]:
            current.update(revised_beats(current, indices, result["edits"]))
        pending = set(checkpoint["pending_repairs"]) - set(indices)
        checkpoint["pending_repairs"] = sorted(pending | set(result.get("needs_full_rewrite", [])))
        return True

    for index in range(1, len(beats) + 1):
        saved_beat = checkpoint["beats"].get(str(index))
        if saved_beat is not None and response_text_error(saved_beat["beat_text"]):
            # Completed revisions are immutable. Recover only the damaged scene in
            # an unfinished chapter, keeping the later scenes and repair budget.
            engine.progress(f"[beat_writer] replacing damaged checkpoint scene {chapter}/{index}")
            generate(index)
            save()
        elif saved_beat is None:
            store.set_status("RUNNING", f"Writing chapter {chapter}, beat {index}/{len(beats)}", stage="beat_writer", chapter=chapter, beat=index)
            if not try_pair(index):
                generate(index)
            save()
    while True:
        while checkpoint["pending_repairs"]:
            index = checkpoint["pending_repairs"][0]
            store.set_status("RUNNING", f"Repairing chapter {chapter}, beat {index}", stage="beat_repair", chapter=chapter, beat=index)
            if not patch_boundary(index):
                generate(index, repairing=True)
                checkpoint["pending_repairs"].pop(0)
            save()
        text = assembled()
        if scoped_repair and checkpoint.get("repair_started_sha256") == digest(text):
            # Re-checking identical prose with identical evidence cannot advance
            # this round. Keep the last agent's findings on this draft.
            literary, literary_meta = checkpoint["qa"], checkpoint["literary_call"]
            engine.progress(f"[literary_qa] Chapter {chapter} repair left prose unchanged; retaining findings")
            break
        def check_indices(value):
            if any(k > len(beats) for k in value["failed_beat_indices"] + value["pause_after_beat_indices"]):
                raise EngineError("MODEL_SCHEMA", "QA refers to a nonexistent beat")

        qa_input = {**prefix, "chapter_beats": [checkpoint["beats"][str(k)] for k in range(1, len(beats) + 1)]}
        if release_enabled(config):
            hints = editorial_hints(checkpoint["beats"], store.last_text())
            if hints:
                qa_input["passage_replay_hints"] = hints
        literary, literary_meta = saved_call(engine, "literary_qa", qa_input, root, check=check_indices)
        failed = sorted(set(literary["failed_beat_indices"]))
        checkpoint.update(qa=literary, literary_call=literary_meta)
        save()
        if not needs_revision(literary) or checkpoint["repairs_used"] >= config["max_repairs"]:
            break
        checkpoint["repairs_used"] += 1
        if scoped_repair:
            checkpoint["repair_started_sha256"] = digest(text)
        # A chapter-wide finding without localized indices needs the complete scene
        # group; otherwise only the agent-selected beats are changed.
        checkpoint["pending_repairs"] = failed or list(range(1, len(beats) + 1))
        if scoped_repair and not failed:
            checkpoint["whole_chapter_repair_round"] = checkpoint["repairs_used"]
        save()
    spans, cursor = [], 0
    for index, beat in enumerate(beats, 1):
        piece = checkpoint["beats"][str(index)]["beat_text"].strip()
        start = text.find(piece, cursor)
        if start < 0:
            raise EngineError("CORRUPT", "Final beat does not map to assembled chapter")
        cursor = start + len(piece)
        spans.append({"beat_index": index, "source_start": start, "source_end": cursor, "ad_break_hook": beat["ad_break_hook"], "pause_after_seconds": 1.3 if index in literary["pause_after_beat_indices"] else 0})
    candidate, qa = final_extract(engine, state, chapter, text, literary, prefix, root, checkpoint["repairs_used"], {"literary_call": literary_meta, "beat_calls": checkpoint.get("beat_calls", []), "beat_spans": spans})
    store.commit(candidate, store.pointer(), "chapter", text=text, qa=qa)
    return candidate


def run_pipeline(engine, state=None, stop_after_plan=False):
    store, config = engine.store, engine.store.config()
    if state is None:
        store.set_status("RUNNING", "Designing world and chapter roadmap", stage="world_and_cast")
        state = design(engine)
    plan_preview(store, state)
    if stop_after_plan and state["active"]["chapter"] == 0:
        store.export()
        store.set_status("PLAN_READY", "Plan exported; resume writes chapters without redesign")
        return store.status()
    store.export()
    while state["active"]["chapter"] < config["total_chapters"]:
        engine.check_cancel()
        chapter = state["active"]["chapter"] + 1
        if not 3 <= len(state["roadmap"]["chapters"][str(chapter)]["beats"]) <= 5:
            first = chapter
            last = min(((chapter - 1) // 10 + 1) * 10, config["total_chapters"])

            def check_arc(value, before=state, arc_first=first, arc_last=last):
                inspect_arc(before, value, arc_first, arc_last)

            store.set_status("RUNNING", f"Detailing chapters {first}–{last}", stage="micro_arc", chapter=chapter)
            result, metadata = engine.call("micro_arc", {"shared_prefix": shared_context(store, state), "characters": state["characters"], "prior_canon": state["active"], "first": first, "last": last, "locked_chapters": [state["roadmap"]["chapters"][str(k)] for k in range(first, last + 1)]}, check=check_arc)
            state, additions = inspect_arc(state, result, first, last)
            if additions:
                record_candidate(store.root / "temp/micro_design", {"arc": [first, last], "raw_response": result,
                                 "request_sha256": metadata.get("request_sha256"), "index_additions": additions})
            store.commit(state, store.pointer(), "arc")
        state = write_chapter(engine, state, chapter)
        store.export()
    return engine.finish(state)
