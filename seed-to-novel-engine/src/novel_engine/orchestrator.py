from __future__ import annotations

import threading
import time
from copy import deepcopy

from .audio import with_spoken_sound_guidance
from .canon import arc_plan, assess, foundation, prose_metrics
from .context import chapter_context, equivalent_context, fingerprint
from .editorial import POLICY, audit_manuscript, reviewed_blueprint
from .llm_client import CodexClient
from .memory import request_view
from .provider_routing import pin_profile
from .reader_quality import with_reader_quality
from .release_quality import release_review
from .schemas import validate
from .source_memory import POLICIES as FOCUSED_POLICIES
from .source_memory import ROLES as FOCUSED_ROLES
from .source_memory import TARGETED_POLICY, expand_ranges, validate_request
from .util import EngineError, atomic_write, clean_prose, digest, dumps, load_json, project_lock


class Engine:
    def __init__(self, store, client=None, progress=print):
        self.store, self.client = store, client
        self.progress = (lambda message: print(message, flush=True)) if progress is print else progress
        self.interrupted = threading.Event()
        self.epoch = 0
        self.finishing_draft = False
        self._client_lock = threading.RLock()
        self._routing = None

    def cancelled(self):
        return self.interrupted.is_set() or (self.store.root / "temp/STOP").exists()

    def check_cancel(self):
        if self.cancelled():
            raise EngineError("PAUSED", "Pause requested; use resume to continue")

    def call(self, role, context, check=None):
        self.check_cancel()
        config = self.store.config()
        memory_policy = config.get("request_memory_policy")
        focused = memory_policy in FOCUSED_POLICIES
        targeted = memory_policy == TARGETED_POLICY
        view = request_view(self.store, context, focused=focused and role in FOCUSED_ROLES, targeted=targeted)
        if focused and role == "state_extractor_patch_v1":
            from .source_memory import extraction_view

            view = extraction_view(view)
        try:
            value, metadata = self._dispatch(role, view, config, check)
        except EngineError as exc:
            if (exc.code != "UPSTREAM_CONTEXT" or role != "final_scene_patch"
                    or view.get("source_memory_contract") in FOCUSED_POLICIES):
                raise
            narrowed = request_view(self.store, context, focused=True, targeted=targeted)
            if narrowed.get("source_memory_contract") not in FOCUSED_POLICIES:
                raise
            self.progress(f"[{role}] full source rejected; retrying with linked source excerpts")
            value, metadata = self._dispatch(role, narrowed, config, check)
            if metadata.get("missing_source_ranges"):
                value, metadata = self._expand_requested_ranges(role, narrowed, config, check, metadata)
            if metadata.get("missing_source"):
                raise EngineError(
                    "UPSTREAM_CONTEXT",
                    f"Provider rejected full revision context; editor needs omitted source: {metadata['missing_source']}",
                ) from exc
            return value, {**metadata, "source_context_recovery": "UPSTREAM_CONTEXT"}
        if not metadata.get("missing_source"):
            return value, metadata
        if metadata.get("missing_source_ranges"):
            value, metadata = self._expand_requested_ranges(role, view, config, check, metadata)
            if not metadata.get("missing_source"):
                return value, metadata
        self.progress(f"[{role}] expanding to the full committed source")
        full = request_view(self.store, context)
        value, expanded = self._dispatch(role, full, config, check)
        return value, {**expanded, "expanded_from_request_sha256": metadata.get("request_sha256"),
                       "source_expansion_reason": metadata["missing_source"]}

    def _expand_requested_ranges(self, role, view, config, check, metadata):
        ranges, reason = metadata["missing_source_ranges"], metadata["missing_source"]
        expanded = expand_ranges(self.store, view, ranges, reason)
        self.progress(f"[{role}] reading requested source ranges in chapters {sorted({row['chapter'] for row in ranges})}")
        value, receipt = self._dispatch(role, expanded, config, check)
        return value, {**receipt, "expanded_from_request_sha256": metadata.get("request_sha256"),
                       "source_expansion_reason": reason, "supplied_source_ranges": ranges}

    def _dispatch(self, role, context, config, check):
        context = with_spoken_sound_guidance(context, config, role)
        micro = config.get("call_policy") == "micro_scene_v1" or (
            config.get("audio_policy") == "audio_script_3part_v1" and role in ("intro_hook", "outro_cta")
        )
        ledger_root = getattr(self, "ledger_root", self.store.root)
        with self._client_lock:
            if self.client is None:
                runtime = deepcopy(config["runtime"])
                if micro:
                    runtime.update(call_policy="micro_scene_v1", force_uniform_effort=config.get("force_uniform_effort", False))
                self.client = CodexClient(
                    self.store.root / "temp/calls", runtime,
                    cancel=self.cancelled, progress=self.progress,
                )
            if self._routing is None and isinstance(self.client, CodexClient):
                self._routing = pin_profile(ledger_root)
            routing = self._routing
        recovery_budget = 2 if config.get("completion_policy") == "deliver_draft_v1" else 0
        payload = context
        ledger = None
        circuit_scope = role if self.finishing_draft else None
        if micro:
            from .operations import Ledger, circuit

            ledger = Ledger(ledger_root, config.get("channel_profile", {}).get("pricing"))

        def accept(value, metadata):
            expanding = bool(context.get("source_memory_contract") in FOCUSED_POLICIES
                             and metadata.get("missing_source"))
            if expanding and context.get("source_memory_contract") == TARGETED_POLICY:
                validate_request(context, metadata.get("missing_source_ranges", []))
            elif not expanding:
                validate(role, value)
                if check:
                    check(value)
            return expanding

        scope = {key: context[key] for key in ("chapter", "beat_index", "beat_indices", "segment", "chapter_scope")
                 if key in context}
        if "chapter" not in scope:
            chapter = context.get("chapter_prefix", {}).get("chapter")
            if type(chapter) is int:
                scope["chapter"] = chapter
        for recovery in range(recovery_budget + 1):
            if micro and circuit(ledger_root, scope=circuit_scope) >= 5:
                raise EngineError("CIRCUIT_OPEN", "Five consecutive failed calls; real draft preserved. Resume --retry-failed after checking the provider")
            ident = ledger.start(role, self.epoch, {**scope, "technical_recovery": recovery,
                                 **({"routing_sha256": routing["sha256"]} if routing else {})}) if ledger else None
            started = time.monotonic()
            metadata = None
            value = None
            try:
                if isinstance(self.client, CodexClient):
                    value, metadata = self.client.call(role, payload, attempt=self.epoch, accept=accept,
                                                      ledger=ledger, dispatch_id=ident, routing=routing["profile"])
                else:
                    value, metadata = self.client.call(role, payload, attempt=self.epoch)
                    accept(value, metadata)
                expanding = bool(context.get("source_memory_contract") in FOCUSED_POLICIES
                                 and metadata.get("missing_source"))
                self.check_cancel()
                if ledger:
                    ledger.finish(ident, "expanded" if expanding else "success", metadata,
                                  elapsed=round(time.monotonic() - started, 3))
                    circuit(ledger_root, success=True, scope=circuit_scope)
                return value, metadata
            except EngineError as exc:
                value = getattr(exc, "previous_response", value)
                if value == {} and metadata and metadata.get("missing_source_ranges"):
                    value = {"result": None, "missing_source": metadata.get("missing_source"),
                             "source_ranges": metadata["missing_source_ranges"]}
                attempt_meta = metadata or getattr(self.client, "last_attempt", {})
                if ledger:
                    if metadata and exc.code in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                        attempt_meta = {**metadata, "response_error": str(exc)}
                    ledger.finish(ident, "paused" if exc.code == "PAUSED" else "failed", attempt_meta, error=exc.code, elapsed=round(time.monotonic() - started, 3))
                    if exc.code not in {"PAUSED", "UPSTREAM_TIMEOUT", "UPSTREAM_NETWORK", "UPSTREAM_UNAVAILABLE", "RATE_LIMIT", "UPSTREAM_AUTH"}:
                        circuit(ledger_root, success=False, scope=circuit_scope)
                if recovery == recovery_budget or exc.code not in {
                    "MODEL_FAILED",
                    "MODEL_TIMEOUT",
                    "MODEL_OUTPUT",
                    "MODEL_SCHEMA",
                    "MODEL_OUTPUT_LIMIT",
                    "INVALID_FILE",
                }:
                    raise
                self.check_cancel()
                self.progress(f"[{role}] technical recovery {recovery + 1}/2 after {exc.code}")
                payload = {
                    **context,
                    "format_recovery": {
                        "attempt": recovery + 1,
                        "previous_error_code": exc.code,
                        "previous_error_detail": str(exc),
                        "previous_response": value,
                        "instruction": (
                            "Repair the reported fields in previous_response when available. Preserve valid prose, "
                            "facts and structure. If a Unicode character is damaged, restore only the affected word "
                            "or rephrase that small span from its source. Do not copy the damaged character into "
                            "the response. Return complete JSON matching the supplied schema; no Markdown or trailing text."
                        ),
                    },
                }
            except KeyboardInterrupt:
                if ledger:
                    ledger.finish(ident, "paused", metadata or getattr(self.client, "last_attempt", {}), error="PAUSED", elapsed=round(time.monotonic() - started, 3))
                raise
            except Exception as exc:
                if ledger:
                    # A local crash can happen after the provider has returned billable usage.
                    try:
                        ledger.finish(ident, "failed", metadata or getattr(self.client, "last_attempt", {}),
                                      error="INTERNAL", elapsed=round(time.monotonic() - started, 3))
                    except (EngineError, OSError, ValueError):
                        exc.add_note("Could not record the failed model dispatch in the ledger.")
                raise

    def _record_interruption(self, config, error, **status):
        paused = error.code == "PAUSED"
        detail = status.pop("detail", str(error))
        self.store.set_status("PAUSED" if paused else "NEEDS_ATTENTION", detail, code=error.code, **status)
        if config.get("completion_policy") == "deliver_draft_v1" and not paused:
            try:
                self.store.export_interruption(error)
            except (EngineError, OSError, ValueError):
                pass  # Preserve the original failure, especially corruption/I/O errors.

    def run(self, retry_failed=False, stop_after_plan=False):
        store = self.store
        with project_lock(store.root):
            config = store.config()
            if config.get("call_policy") == "micro_scene_v1" or config.get("audio_policy") == "audio_script_3part_v1":
                from .operations import Ledger

                recovered = Ledger(store.root, config.get("channel_profile", {}).get("pricing")).reconcile()
                if recovered:
                    self.progress(f"Reconciled {recovered} interrupted dispatch receipts")
            control_path = store.root / "temp/control.json"
            control = load_json(control_path) if control_path.exists() else {"epoch": 0}
            if retry_failed:
                control["epoch"] += 1
                atomic_write(control_path, dumps(control))
                if config.get("call_policy") == "micro_scene_v1" or config.get("audio_policy") == "audio_script_3part_v1":
                    from .operations import circuit

                    circuit(store.root, reset=True)
            self.epoch = control["epoch"]
            # Resuming is an explicit request to clear the persistent pause request.
            (store.root / "temp/STOP").unlink(missing_ok=True)
            try:
                store.set_status("RUNNING", "Validating committed history")
                state = store.read()
                if config.get("workflow_policy") == "micro_scene_v1":
                    from .micro import run_pipeline

                    return run_pipeline(self, state, stop_after_plan=stop_after_plan)
                if state is None:
                    store.set_status("RUNNING", "Designing story contract and blueprint", stage="blueprint")
                    blueprint_context = {
                        "seed": store.seed(),
                        "language": config["language"],
                        "base_genres": config["base_genres"],
                        "custom_rules": config["custom_rules"],
                        "total_chapters": config["total_chapters"],
                        "duration": config["duration"],
                        "chapter_target": config["chapter_target"],
                        "counting_unit": config["unit"],
                    }
                    design = None
                    with_reader_quality(blueprint_context, config)
                    if config.get("editorial_policy") == POLICY:
                        design = reviewed_blueprint(self, blueprint_context)
                        blueprint, metadata = design["blueprint"], design["blueprint_call"]
                    else:
                        blueprint, metadata = self.call("blueprint", blueprint_context)
                    state = foundation(blueprint, config)
                    if design is not None:
                        state["world"]["seed_promises"] = design["review"]["seed_promises"]
                        state["world"]["seed_anchors"] = design["review"]["seed_anchors"]
                        if config.get("completion_policy") == "deliver_draft_v1":
                            state["world"]["design_review"] = design["review"]
                            state["world"]["design_findings"] = design["review"]["issues"]
                    atomic_write(
                        store.root / "temp/blueprint.json",
                        dumps({"blueprint": blueprint, "call": metadata, "design_review": design}),
                    )
                    self.check_cancel()
                    store.commit(state, None, "foundation")
                store.export()  # Rebuild views first, including after an interrupted export.
                while state["active"]["chapter"] < config["total_chapters"]:
                    self.check_cancel()
                    chapter = state["active"]["chapter"] + 1
                    if not state["roadmap"]["chapters"][str(chapter)]["beats"]:
                        first = ((chapter - 1) // 10) * 10 + 1
                        last = min(first + 9, config["total_chapters"])
                        if first != chapter:
                            raise EngineError("PLAN", "Incomplete arc in committed plan")
                        store.set_status(
                            "RUNNING", f"Detailing chapters {first}–{last}", stage="arc", chapter=chapter
                        )
                        result, _ = self.call(
                            "arc",
                            with_reader_quality(
                                {
                                    "language": config["language"],
                                    "custom_rules": config["custom_rules"],
                                    "first": first,
                                    "last": last,
                                    "world": state["world"],
                                    "characters": state["characters"],
                                    "prior_canon": state["active"],
                                    "locked_chapters": [
                                        state["roadmap"]["chapters"][str(k)] for k in range(first, last + 1)
                                    ],
                                },
                                config,
                            ),
                        )
                        state = arc_plan(state, result, first, last)
                        store.commit(state, store.pointer(), "arc")
                        store.export()
                    state = self.write_chapter(state, chapter, config)
                    store.export()
                return self.finish(state, required=config.get("editorial_policy") == POLICY)
            except KeyboardInterrupt:
                self.interrupted.set()
                store.set_status("PAUSED", "Keyboard interruption; committed prefix preserved", code="PAUSED")
                raise EngineError("PAUSED", "Interrupted; resume the same project") from None
            except EngineError as exc:
                self._record_interruption(config, exc)
                raise
            except OSError as exc:
                store.set_status(
                    "NEEDS_ATTENTION",
                    "Filesystem operation failed; committed history is preserved",
                    code="FILESYSTEM",
                )
                raise EngineError("FILESYSTEM", "Filesystem operation failed; validate then resume") from exc
            except Exception as exc:
                error = EngineError(
                    "INTERNAL", f"Unexpected {type(exc).__name__}; validate the project before resuming"
                )
                self._record_interruption(config, error, error_type=type(exc).__name__,
                                          detail="Unexpected runtime error; committed history preserved")
                raise error from exc

    def finish(self, state, required=True, revision_budget=None):
        if self.store.config().get("completion_policy") == "deliver_draft_v1":
            return self.finish_draft(state, required, revision_budget)
        store = self.store
        audit = store.editorial_review()
        if required and audit is None:
            audit = audit_manuscript(self, state)
            self.check_cancel()
            store.commit(state, store.pointer(), "editorial", editorial=audit)
        budget = (
            store.config().get("final_revision_budget", 0) if revision_budget is None else revision_budget
        )
        revision_result = None
        all_findings = store.config().get("final_revision_scope") == "all_findings_v1"
        reported_findings = audit and (audit["report"]["issues"] or store.chapter_findings())
        revision_requested = audit and (
            audit["effective_verdict"] != "PASS" or (all_findings and reported_findings)
        )
        if revision_requested and budget and not store.final_revision_used():
            from .final_revision import revise_once

            revision_result = revise_once(self, state, audit)
            audit = store.editorial_review()
        if store.config().get("audio_policy") == "audio_script_3part_v1":
            from .framing import ensure_framing

            try:
                ensure_framing(self)
            except EngineError as exc:
                if exc.code == "PAUSED":
                    raise
                atomic_write(store.root / "output/framing_interruption.json", dumps({"code": exc.code, "body_preserved": True}))
        store.export()
        if audit and audit["effective_verdict"] != "PASS":
            store.set_status(
                "EDITORIAL_REVIEW_NEEDED",
                "Full manuscript exported; editor requests substantive revision",
                final_revision=revision_result,
            )
        else:
            store.set_status("COMPLETED", "All chapters verified and exported")
        return store.status()

    def finish_draft(self, state, required=True, revision_budget=None):
        was_finishing = self.finishing_draft
        self.finishing_draft = True
        try:
            return self._finish_draft(state, required, revision_budget)
        finally:
            self.finishing_draft = was_finishing

    def _finish_draft(self, state, required=True, revision_budget=None):
        """Editorial findings never withhold a complete manuscript from delivery."""
        store, config = self.store, self.store.config()
        progress_path = store.root / "temp/final_revision_progress.json"
        interruption_path = store.root / "output/editorial_interruption.json"
        progress = load_json(progress_path) if progress_path.exists() else {"results": []}
        micro = config.get("workflow_policy") == "micro_scene_v1"
        if micro:
            from .micro_revision import promotion_journal, recover_promotion

            recovered = recover_promotion(store)
            if recovered is not None:
                if recovered not in progress["results"]:
                    progress["results"].append(recovered)
                    atomic_write(progress_path, dumps(progress))
                interruption_path.unlink(missing_ok=True)
                promotion_journal(store).unlink(missing_ok=True)
        budget = config.get("final_revision_budget", 2) if revision_budget is None else revision_budget
        # Older editions conflated rejecting a candidate with exhausting editing.
        # An explicit resume can use the remainder, without resetting consumed rounds.
        results = progress.get("results", [])
        if (progress.get("finished") and results and results[-1].get("retained_original")
                and store.final_revision_count() < budget):
            progress.pop("finished", None)
            atomic_write(progress_path, dumps(progress))
        store.export()  # The complete first edition exists before any editorial model call.
        editorial_failed = False
        try:
            audit = store.editorial_review()
            if required and audit is None:
                audit = audit_manuscript(self, state)
                store.commit(state, store.pointer(), "editorial", editorial=audit)
            while audit and store.final_revision_count() < budget and not progress.get("finished"):
                requested = audit["effective_verdict"] != "PASS" or (
                    config.get("final_revision_scope") == "all_findings_v1"
                    and (audit["report"]["issues"] or store.chapter_findings())
                )
                if not requested:
                    break
                from .final_revision import revise_once

                if micro:
                    from .micro_revision import revise_once

                round_number = store.final_revision_count() + 1
                result = revise_once(self, state, audit, round_number=round_number)
                progress["results"].append(result)
                atomic_write(progress_path, dumps(progress))
                interruption_path.unlink(missing_ok=True)
                if micro and result["applied"]:
                    promotion_journal(store).unlink(missing_ok=True)
                state, audit = store.read(), store.editorial_review()
                if "no actionable corrections" in result["reason"]:
                    progress["finished"] = True
                    atomic_write(progress_path, dumps(progress))
                    break
                # A rejected candidate consumes this round, not the remaining budget.
        except EngineError as exc:
            if exc.code == "PAUSED":
                raise
            editorial_failed = True
            atomic_write(
                interruption_path,
                dumps(
                    {
                        "code": exc.code,
                        "error": str(exc),
                        "manuscript_preserved": True,
                        "source_revision": store.pointer(),
                    }
                ),
            )
            self.progress(f"[delivery] complete manuscript preserved after editorial error {exc.code}")
        if config.get("audio_policy") == "audio_script_3part_v1":
            from .framing import ensure_framing

            try:
                ensure_framing(self)
            except EngineError as exc:
                if exc.code == "PAUSED":
                    raise
                atomic_write(store.root / "output/framing_interruption.json", dumps({
                    "code": exc.code, "error": str(exc), "body_preserved": True,
                    "source_revision": store.pointer(),
                }))
        store.export()
        script_audit = release_review(store)
        if (not editorial_failed and script_audit and script_audit["report"]["body_issues"]
                and store.final_revision_count() < budget and not progress.get("finished")):
            # The last listen can find a chapter problem invisible in raw prose.
            # Use only the remaining whole-story budget; never disguise it as a
            # framing correction or reset a consumed/declined revision round.
            audit = deepcopy(store.editorial_review())
            if audit:
                issues = audit["report"]["issues"]
                known = {dumps(issue) for issue in issues}
                new = []
                for issue in script_audit["report"]["body_issues"]:
                    key = dumps(issue)
                    if key not in known:
                        new.append(issue)
                        known.add(key)
                if new:
                    audit["evaluated_revision"] = store.pointer()
                    issues.extend(new)
                    audit["assembled_script_findings"] = script_audit
                    if any(issue["severity"] in ("major", "critical") for issue in new):
                        audit["report"]["verdict"] = "REPAIR_NEEDED"
                    from .editorial import needs_revision

                    audit["effective_verdict"] = "REPAIR_NEEDED" if needs_revision(audit["report"]) else "PASS"
                    store.commit(store.read(), store.pointer(), "editorial", editorial=audit)
                    return self.finish_draft(store.read(), required, revision_budget=budget)
        audit = store.editorial_review()
        ready = store.editorial_ready(audit)
        pending = store.status().get("script_complete") is False
        store.set_status(
            "AUDIO_SCRIPT_PENDING" if pending else ("COMPLETED" if ready else "COMPLETED_WITH_FINDINGS"),
            ("Chapter body exported; intro or outro still pending" if pending else
             "Full manuscript exported; outstanding editorial findings are included in delivery_report.json"),
        )
        return store.status()

    def editorial_review(self, revise_once=False):
        """Review a completed legacy project; revision requires a pinned budget or explicit opt-in."""
        with project_lock(self.store.root):
            state = self.store.read()
            if state is None or state["active"]["chapter"] != self.store.config()["total_chapters"]:
                raise EngineError("EDITORIAL_INPUT", "Complete the manuscript before whole-story review")
            return self.finish(state, revision_budget=1 if revise_once else None)

    def write_chapter(self, state, chapter, config):
        store = self.store
        parent = store.pointer()
        context = chapter_context(store, state, chapter, config)
        context_hash = fingerprint(context)
        checkpoint_path = store.checkpoint_path(chapter)
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint = load_json(checkpoint_path) if checkpoint_path.exists() else {}
        deliver = config.get("completion_policy") == "deliver_draft_v1"
        if checkpoint.get("exhausted") and checkpoint.get("epoch") == self.epoch and not deliver:
            raise EngineError(
                "QUALITY_GATE", "Repair budget exhausted; a fresh attempt requires --retry-failed"
            )
        context_path = checkpoint_path.parent / "context.json"
        if context_path.exists() and checkpoint.get("epoch") == self.epoch:
            saved_context = load_json(context_path)
            if fingerprint(saved_context) == checkpoint.get("context_sha256") and equivalent_context(
                saved_context, context
            ):
                context, context_hash = saved_context, fingerprint(saved_context)
        atomic_write(context_path, dumps(context))
        if checkpoint.get("context_sha256") != context_hash or checkpoint.get("epoch") != self.epoch:
            checkpoint = {
                "context_sha256": context_hash,
                "epoch": self.epoch,
                "draft": None,
                "repairs_used": 0,
                "exhausted": False,
                "gate_errors": [],
            }
        if checkpoint["exhausted"] and not deliver:
            raise EngineError(
                "QUALITY_GATE",
                "Repair budget exhausted; inspect QA then resume --retry-failed for a fresh attempt",
            )
        if checkpoint["draft"] is None:
            store.set_status(
                "RUNNING",
                f"Writing chapter {chapter}/{config['total_chapters']}",
                stage="writer",
                chapter=chapter,
            )
            draft, metadata = self.call("writer", context)
            draft["text"] = clean_prose(draft["text"])
            checkpoint.update(draft=draft, writer_call=metadata)
            atomic_write(checkpoint_path, dumps(checkpoint))
        while True:
            draft = checkpoint["draft"]
            validate("writer", draft)
            atomic_write(checkpoint_path.parent / "draft.md", draft["text"])
            review_input = {"context": context, "draft": draft}
            if checkpoint.get("state_data_errors"):
                review_input["state_data_errors"] = checkpoint["state_data_errors"]
            store.set_status("RUNNING", f"Reviewing chapter {chapter}", stage="review", chapter=chapter)
            report, metadata = self.call("review", review_input)
            problems, candidate = assess(state, report, draft["text"], chapter, config)
            qa = {
                "draft_sha256": digest(draft["text"]),
                "context_sha256": context_hash,
                "report": report,
                "gate_errors": problems,
                "effective_verdict": "REPAIR_NEEDED" if problems else "PASS",
                "literary_review_authority": "reviewer_agent",
                "metrics": prose_metrics(draft["text"], config),
                "call": metadata,
                "repairs_used": checkpoint["repairs_used"],
                "review_corrections_used": checkpoint.get("review_corrections_used", 0),
            }
            atomic_write(checkpoint_path.parent / "qa.json", dumps(qa))
            if not problems:
                self.check_cancel()
                store.commit(candidate, parent, "chapter", text=draft["text"], qa=qa)
                self.progress(f"[commit] chapter {chapter}/{config['total_chapters']} accepted")
                return candidate
            checkpoint["gate_errors"] = problems
            if checkpoint["repairs_used"] >= config["max_repairs"]:
                if deliver and candidate is None:
                    # Keep prose and the literary verdict; ask an agent to fix extraction only.
                    for correction in range(2):
                        report["state_delta"], state_metadata = self.call(
                            "state_repair",
                            {
                                "context": context,
                                "draft": draft,
                                "state_delta": report["state_delta"],
                                "state_data_errors": problems,
                            },
                        )
                        problems, candidate = assess(state, report, draft["text"], chapter, config)
                        qa.update(
                            report=report,
                            gate_errors=problems,
                            state_repair_call=state_metadata,
                            state_repairs_used=correction + 1,
                        )
                        if candidate is not None:
                            break
                if deliver and candidate is not None:
                    qa.update(
                        delivery_override="draft_with_findings",
                        effective_verdict="REPAIR_NEEDED" if problems else "PASS",
                    )
                    atomic_write(checkpoint_path.parent / "qa.json", dumps(qa))
                    self.check_cancel()
                    store.commit(candidate, parent, "chapter", text=draft["text"], qa=qa)
                    self.progress(
                        f"[commit] chapter {chapter}/{config['total_chapters']} delivered with QA findings"
                    )
                    return candidate
                checkpoint["exhausted"] = True
                atomic_write(checkpoint_path, dumps(checkpoint))
                raise EngineError(
                    "QUALITY_GATE",
                    f"Chapter {chapter} rejected after {checkpoint['repairs_used']} repair(s); inspect {checkpoint_path.parent / 'qa.json'}",
                )
            if (
                candidate is None
                and report["verdict"] == "PASS"
                and not any(issue["severity"] in ("major", "critical") for issue in report["issues"])
            ):
                # A good chapter with malformed state references needs corrected
                # extraction, not rewritten prose. Share the same bounded budget.
                self.progress(f"[review correction] chapter {chapter}: fix state references only")
                checkpoint.update(
                    state_data_errors=problems,
                    repairs_used=checkpoint["repairs_used"] + 1,
                    review_corrections_used=checkpoint.get("review_corrections_used", 0) + 1,
                )
                atomic_write(checkpoint_path, dumps(checkpoint))
                continue
            store.set_status("RUNNING", f"Repairing chapter {chapter}", stage="repair", chapter=chapter)
            self.progress(f"[repair] chapter {chapter}: {len(problems)} gate issue(s)")
            fixed, repair_metadata = self.call(
                "repair", {"context": context, "draft": draft, "gate_errors": problems, "review": report}
            )
            fixed["text"] = clean_prose(fixed["text"])
            checkpoint.update(
                draft=fixed, repairs_used=checkpoint["repairs_used"] + 1, repair_call=repair_metadata
            )
            checkpoint.pop("state_data_errors", None)
            atomic_write(checkpoint_path, dumps(checkpoint))
            # Deliberately loop through NEW QA/extraction. Old deltas are never reused.
