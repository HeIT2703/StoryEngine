"""Immutable JSON revisions plus one atomic CURRENT pointer.

An interrupted multi-file write is an unreachable revision, never half a commit.
Exports and the four top-level JSON files are rebuildable views, not authorities.
"""

from __future__ import annotations

import json
import re
import uuid

from .audio import audio_exports_current, export_audio, is_audio_first, render_audio_review, review_role
from .canon import assess, check_state
from .config import count_units, validate_project_path
from .editorial import POLICY, needs_revision
from .reader_quality import render_reader_experience
from .release_quality import enabled as release_enabled
from .release_quality import release_ready, release_review
from .schemas import validate
from .state_integrity import PENDING_MESSAGE, pending_items
from .state_integrity import POLICY as STATE_INTEGRITY_POLICY
from .util import EngineError, atomic_write, digest, dumps, load_json, project_lock, response_text_error, sync_directory, utc_now

FILES = {
    "world": "world_and_style.json",
    "characters": "characters.json",
    "active": "active_state.json",
    "roadmap": "story_roadmap.json",
}
REVISION = re.compile(r"^[0-9]{6}-[a-f0-9]{12}$")


class Store:
    def __init__(self, root, fault=None):
        self.root = validate_project_path(root)
        self.fault = fault or (lambda stage: None)
        self.config_path = self.root / "project_config.json"

    def initialize(self, config, seed):
        # mkdir without exist_ok is the exclusive initialization boundary.
        try:
            self.root.mkdir(parents=True, exist_ok=False)
        except FileExistsError as exc:
            raise EngineError("PROJECT_EXISTS", "Project already exists; use resume or a new path") from exc
        for name in ("ssot/revisions", "temp/calls", "temp/work", "output/chapters"):
            (self.root / name).mkdir(parents=True)
        atomic_write(self.root / "seed.txt", seed)
        atomic_write(self.config_path, dumps(config))
        self.set_status("INITIALIZED", "No model calls made")

    def config(self):
        config = load_json(self.config_path)
        if config.get("format_version") != 3:
            raise EngineError("LEGACY_PROJECT", "Only V3 projects can be read by this engine")
        try:
            seed = (self.root / "seed.txt").read_bytes()
        except OSError as exc:
            raise EngineError("CORRUPT", "Seed file is missing") from exc
        if digest(seed) != config.get("seed_sha256"):
            raise EngineError("CORRUPT", "Seed no longer matches project configuration")
        override = self.root / "temp/completion-policy.json"
        if override.exists():
            policy = load_json(override)
            expected = {"completion_policy": "deliver_draft_v1", "max_repairs": 2, "final_revision_budget": 2}
            if policy != expected:
                raise EngineError("CORRUPT", "Invalid completion-policy override")
            config.update(policy)
        audio_override = self.root / "temp/audio-policy.json"
        if audio_override.exists():
            policy = load_json(audio_override)
            if policy != {"audio_policy": "audio_script_3part_v1"}:
                raise EngineError("CORRUPT", "Invalid explicit audio-policy upgrade")
            config.update(policy)
        return config

    def seed(self):
        return (self.root / "seed.txt").read_bytes().decode("utf-8-sig")

    def pointer(self):
        path = self.root / "ssot/CURRENT"
        return load_json(path) if path.is_file() else None

    def _revision(self, pointer):
        if not isinstance(pointer, dict) or not REVISION.fullmatch(str(pointer.get("revision", ""))):
            raise EngineError("CORRUPT", "Invalid revision pointer")
        path = self.root / "ssot/revisions" / pointer["revision"]
        try:
            raw = (path / "commit.json").read_bytes()
            if digest(raw) != pointer.get("manifest_sha256"):
                raise EngineError("CORRUPT", "Revision manifest checksum mismatch")
            manifest = json.loads(raw)
            if manifest["revision"] != pointer["revision"]:
                raise EngineError("CORRUPT", "Manifest points to a different revision")
            if manifest["input_sha256"] != digest(self.config_path.read_bytes()):
                raise EngineError("CORRUPT", "Project inputs changed after initialization")
            expected = set(FILES.values()) | (
                {"chapter.txt", "qa.json"} if manifest["kind"] == "chapter" else set()
            )
            if manifest["kind"] == "editorial":
                expected.add("editorial_review.json")
            if set(manifest["files"]) != expected:
                raise EngineError("CORRUPT", "Unexpected files in revision manifest")
            for name, sha in manifest["files"].items():
                if digest((path / name).read_bytes()) != sha:
                    raise EngineError("CORRUPT", f"Revision checksum mismatch: {name}")
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise EngineError("CORRUPT", "Incomplete or malformed revision") from exc
        return path, manifest

    def history(self, head=None):
        self.config()
        pointer = self.pointer() if head is None else head
        result, seen = [], set()
        while pointer:
            path, manifest = self._revision(pointer)
            if manifest["revision"] in seen or len(seen) > 200:
                raise EngineError("CORRUPT", "Revision history cycle or excessive depth")
            seen.add(manifest["revision"])
            result.append((path, manifest))
            pointer = manifest["parent"]
        result.reverse()
        chapters = [m["chapter"] for _, m in result if m["kind"] == "chapter"]
        if chapters != list(range(1, len(chapters) + 1)):
            raise EngineError("CORRUPT", "Committed chapters are not a contiguous prefix")
        return result

    def read(self):
        history = self.history()
        if not history:
            return None
        path, manifest = history[-1]
        state = {key: load_json(path / name) for key, name in FILES.items()}
        check_state(state)
        if state["active"]["chapter"] != sum(m["kind"] == "chapter" for _, m in history):
            raise EngineError("CORRUPT", "State and committed manuscript disagree")
        return state

    def commit(
        self,
        state,
        parent,
        kind,
        text=None,
        qa=None,
        editorial=None,
        source_revision=None,
        revision_round=None,
    ):
        if self.pointer() != parent:
            raise EngineError("STALE_STATE", "Revision changed; reload before committing")
        check_state(state)
        if kind == "editorial":
            if state != self.read() or state["active"]["chapter"] != self.config()["total_chapters"]:
                raise EngineError(
                    "UNVERIFIED_COMMIT", "Editorial review cannot change canon or review a partial book"
                )
            if (
                not editorial
                or editorial.get("evaluated_revision") != parent
                or editorial.get("manuscript_sha256") != digest(self.manuscript())
                or editorial.get("chapter_count") != state["active"]["chapter"]
            ):
                raise EngineError(
                    "UNVERIFIED_COMMIT", "Editorial review must be bound to the committed manuscript"
                )
            role = review_role(self.config())
            if release_enabled(self.config()):
                role = "release_body_review"
                validate("causality_audit_stored", editorial["causality_audit"])
            validate(role, editorial["report"])
            covered = [n for group in editorial.get("coverage", []) for n in group]
            if covered != list(range(1, state["active"]["chapter"] + 1)):
                raise EngineError(
                    "UNVERIFIED_COMMIT", "Editorial coverage must include every chapter exactly once"
                )
            expected_verdict = "REPAIR_NEEDED" if needs_revision(editorial["report"]) else "PASS"
            if editorial.get("effective_verdict") != expected_verdict:
                raise EngineError(
                    "UNVERIFIED_COMMIT", "Editorial verdict disagrees with the agent's decision"
                )
        sequence = len(self.history())
        revision = f"{sequence:06d}-{uuid.uuid4().hex[:12]}"
        root = self.root / "ssot/revisions"
        staging = root / (".staging-" + uuid.uuid4().hex)
        files = {name: dumps(state[key]).encode("utf-8") for key, name in FILES.items()}
        if kind == "editorial":
            files["editorial_review.json"] = dumps(editorial).encode("utf-8")
        if kind == "chapter":
            if text is None or qa is None or qa.get("draft_sha256") != digest(text):
                raise EngineError("UNVERIFIED_COMMIT", "QA must be bound to the exact committed text")
            if qa["report"]["verdict"] != "PASS" or qa.get("gate_errors") != []:
                permitted = (
                    self.config().get("completion_policy") == "deliver_draft_v1"
                    and qa.get("delivery_override") == "draft_with_findings"
                )
                if not permitted:
                    raise EngineError("UNVERIFIED_COMMIT", "Rejected prose cannot be committed")
                integrity = qa.get("state_integrity", {})
                deferred = integrity.get("deferred_at_budget") is True
                if deferred and (integrity.get("policy") != STATE_INTEGRITY_POLICY
                                 or qa.get("review_corrections_used") != 2
                                 or self.config().get("workflow_policy") != "micro_scene_v1"):
                    raise EngineError("UNVERIFIED_COMMIT", "Item deferral requires the bounded micro-state recovery receipt")
                problems, candidate = assess(
                    self.read(), qa["report"], text, state["active"]["chapter"], self.config(),
                    defer_item_references=deferred,
                )
                if candidate is None or candidate != state or problems != qa.get("gate_errors"):
                    raise EngineError(
                        "UNVERIFIED_COMMIT",
                        "Draft delivery still requires valid extracted state and honest QA",
                    )
            files.update({"chapter.txt": text.encode("utf-8"), "qa.json": dumps(qa).encode("utf-8")})
        staging.mkdir()
        for name, raw in files.items():
            atomic_write(staging / name, raw)
        manifest = {
            "format_version": 3,
            "revision": revision,
            "parent": parent,
            "kind": kind,
            "chapter": state["active"]["chapter"],
            "created_at": utc_now(),
            "input_sha256": digest(self.config_path.read_bytes()),
            "files": {name: digest(raw) for name, raw in files.items()},
        }
        raw = dumps(manifest)
        if source_revision is not None:
            manifest.update(source_revision=source_revision, revision_round=revision_round)
            raw = dumps(manifest)
        atomic_write(staging / "commit.json", raw)
        sync_directory(staging)
        final = root / revision
        staging.rename(final)
        sync_directory(root)
        self.fault("revision_ready")
        pointer = {"revision": revision, "manifest_sha256": digest(raw)}
        atomic_write(self.root / "ssot/CURRENT", dumps(pointer))
        self.fault("pointer_switched")
        return pointer

    def final_revision_used(self):
        return self.final_revision_count() > 0

    def final_revision_count(self):
        rounds = [m.get("revision_round", 0) for _, m in self.history()]
        path = self.root / "temp/final_revision_progress.json"
        if path.exists():
            rounds.extend(entry["round"] for entry in load_json(path).get("results", []))
        return max(rounds, default=0)

    def promote_edition(self, candidate, expected_parent):
        """Copy a complete verified branch, then atomically switch CURRENT; retain the old branch."""
        if self.pointer() == candidate.pointer():
            return self.pointer()
        if self.pointer() != expected_parent:
            raise EngineError("STALE_STATE", "Source manuscript changed during final revision")
        if (
            self.config_path.read_bytes() != candidate.config_path.read_bytes()
            or (self.root / "seed.txt").read_bytes() != (candidate.root / "seed.txt").read_bytes()
        ):
            raise EngineError("CORRUPT", "Final revision changed the pinned inputs")
        history = candidate.history()
        state = candidate.read()
        if (
            not history
            or state["active"]["chapter"] != self.config()["total_chapters"]
            or candidate.editorial_review() is None
            or history[0][1].get("source_revision") != expected_parent
            or history[0][1].get("revision_round") not in (1, 2)
        ):
            raise EngineError(
                "UNVERIFIED_COMMIT", "Final revision branch is incomplete or has wrong provenance"
            )
        root = self.root / "ssot/revisions"
        for path, manifest in history:
            raw = (path / "commit.json").read_bytes()
            pointer = {"revision": manifest["revision"], "manifest_sha256": digest(raw)}
            destination = root / manifest["revision"]
            if destination.exists():
                self._revision(pointer)
                continue
            staging = root / (".staging-" + uuid.uuid4().hex)
            staging.mkdir()
            for name in (*manifest["files"], "commit.json"):
                atomic_write(staging / name, (path / name).read_bytes())
            sync_directory(staging)
            staging.rename(destination)
            sync_directory(root)
        self.fault("edition_copied")
        if self.pointer() != expected_parent:
            raise EngineError("STALE_STATE", "Source changed before edition promotion")
        atomic_write(self.root / "ssot/CURRENT", dumps(candidate.pointer()))
        self.fault("edition_promoted")
        return self.pointer()

    def last_text(self):
        for path, manifest in reversed(self.history()):
            if manifest["kind"] == "chapter":
                return (path / "chapter.txt").read_text(encoding="utf-8")
        return ""

    def chapter_findings(self):
        """Return the agent's committed findings without classifying their content."""
        findings = []
        for path, manifest in self.history():
            if manifest["kind"] == "chapter":
                qa = load_json(path / "qa.json")
                report = qa.get("literary_report", qa["report"])
                if report.get("issues"):
                    findings.append({"chapter": manifest["chapter"], "issues": report["issues"]})
        return findings

    def chapter_records(self):
        records = []
        for path, manifest in self.history():
            if manifest["kind"] == "chapter":
                qa = load_json(path / "qa.json")
                records.append(
                    {
                        "chapter": manifest["chapter"],
                        "text": (path / "chapter.txt").read_text(encoding="utf-8"),
                        "summary": qa["report"].get("summary", ""),
                    }
                )
        return records

    def manuscript(self):
        texts = [r["text"] for r in self.chapter_records()]
        return "\n\n".join(text.rstrip() for text in texts) + ("\n" if texts else "")

    def editorial_review(self):
        for path, manifest in reversed(self.history()):
            if manifest["kind"] == "editorial":
                audit = load_json(path / "editorial_review.json")
                if audit.get("manuscript_sha256") != digest(self.manuscript()):
                    raise EngineError("CORRUPT", "Editorial review does not match the manuscript")
                return audit
        return None

    def delivery_findings(self):
        result = []
        pending_now = pending_items(self.read())
        for path, manifest in self.history():
            if manifest["kind"] == "chapter":
                qa = load_json(path / "qa.json")
                if (not pending_now and qa.get("state_integrity", {}).get("pending_items")
                        and qa.get("gate_errors") == [PENDING_MESSAGE]
                        and qa["report"]["verdict"] == "PASS"):
                    continue  # A later agent resolved the data; historical QA stays intact.
                if qa.get("effective_verdict") != "PASS":
                    result.append({"chapter": manifest["chapter"], "qa": qa})
        return result

    def editorial_interruption(self):
        path = self.root / "output/editorial_interruption.json"
        receipt = load_json(path) if path.is_file() else None
        return receipt if receipt and receipt.get("source_revision") == self.pointer() else None

    def framing_interruption(self):
        path = self.root / "output/framing_interruption.json"
        receipt = load_json(path) if path.is_file() else None
        return receipt if receipt and receipt.get("source_revision", self.pointer()) == self.pointer() else None

    def editorial_ready(self, audit, *, findings=None, state_pending=None):
        if not audit or audit["effective_verdict"] != "PASS" or self.editorial_interruption():
            return False
        if findings is None:
            findings = self.delivery_findings()
        if state_pending is None:
            state_pending = pending_items(self.read())
        return not findings and not state_pending and not self.text_integrity_error() and release_ready(self)

    def text_integrity_error(self):
        from .framing import current_framing

        problem = response_text_error(self.manuscript(), "$.body")
        if problem or self.config().get("audio_policy") != "audio_script_3part_v1":
            return problem
        framing = current_framing(self)
        if framing:
            return response_text_error({"intro": framing["intro"]["hook_text"],
                                        "outro": framing["outro"]["outro_text"]})
        return None

    def export_interruption(self, error):
        """Always leave a useful delivery receipt and any real prose, never invent missing chapters."""
        self.export()
        texts = {r["chapter"]: r["text"] for r in self.chapter_records()}
        for path in sorted((self.root / "temp/work").glob("ch_*/checkpoint.json")):
            saved = load_json(path)
            if "sha256" in saved and "data" in saved:
                from .editorial import load_checked

                saved = load_checked(path)
            if saved.get("draft"):
                chapter = int(path.parent.name.split("_")[1].split("-")[0])
                texts.setdefault(chapter, saved["draft"]["text"])
        atomic_write(self.root / "output/available_draft.txt", "\n\n".join(texts[n] for n in sorted(texts)))
        atomic_write(
            self.root / "output/interruption_report.json",
            dumps(
                {
                    "complete": False,
                    "code": error.code,
                    "error": str(error),
                    "available_chapters": sorted(texts),
                    "chapters_total": self.config()["total_chapters"],
                }
            ),
        )

    def export(self):
        config, history = self.config(), self.history()
        if not history:
            return None
        state = self.read()
        chapter_data = []
        for path, manifest in history:
            if manifest["kind"] != "chapter":
                continue
            text = (path / "chapter.txt").read_text(encoding="utf-8")
            chapter_data.append(text)
            atomic_write(self.root / f"output/chapters/chapter_{manifest['chapter']:02d}.txt", text)
        full = "\n\n".join(text.rstrip() for text in chapter_data) + ("\n" if chapter_data else "")
        audio_metadata = {}
        if is_audio_first(config):
            entries = [
                {"chapter": n, "title": state["roadmap"]["chapters"][str(n)]["title"], "text": text}
                for n, text in enumerate(chapter_data, 1)
            ]
            if config.get("audio_policy") == "audio_script_3part_v1":
                for path, manifest in history:
                    if manifest["kind"] == "chapter":
                        entries[manifest["chapter"] - 1]["beat_spans"] = load_json(path / "qa.json").get("beat_spans", [])
            full, audio_metadata = export_audio(self.root / "output", config, entries, full)
        atomic_write(self.root / "output/full_novel_audio.txt", full)
        from .visual_handoff import snapshot

        visual = snapshot(self, audio_text=full)
        if visual is not None:
            atomic_write(self.root / "output/visual_handoff.json", dumps(visual))
        units = count_units(full, config["language"])
        completed = state["active"]["chapter"] == config["total_chapters"]
        audit = self.editorial_review()
        editorial_enabled = config.get("editorial_policy") == POLICY or audit is not None
        findings = self.delivery_findings()
        state_pending = pending_items(state)
        deliver = config.get("completion_policy") == "deliver_draft_v1"
        script_review = release_review(self)
        interruption = self.editorial_interruption()
        framing_interruption = self.framing_interruption()
        editorial_ready = self.editorial_ready(audit, findings=findings, state_pending=state_pending)
        text_error = response_text_error(full, "$.audio_script")
        if text_error:
            editorial_ready = False
        phase = "COMPLETED" if completed else "PARTIAL"
        if completed and editorial_enabled:
            phase = (
                ("COMPLETED_WITH_FINDINGS" if deliver else "EDITORIAL_PENDING")
                if audit is None
                else (
                    "COMPLETED"
                    if editorial_ready
                    else "COMPLETED_WITH_FINDINGS"
                    if deliver
                    else "EDITORIAL_REVIEW_NEEDED"
                )
            )
        overview = (
            f"# {state['world']['title']}\n\n"
            f"Status: {phase}\n\n"
            f"Chapters: {len(chapter_data)}/{config['total_chapters']}\n\n"
            f"Length: {units} {config['unit']}\n\n"
            f"Estimated narration: {units / config['narration_rate']:.1f} minutes. "
            f"Rate: {config['narration_rate']} units/minute ({config['rate_status']}). "
            "No TTS audio has been measured.\n\n"
            + "Characters: "
            + ", ".join(c["name"] for c in state["characters"].values())
            + "\n"
        )
        atomic_write(self.root / "output/story_overview.md", overview)
        if deliver:
            atomic_write(
                self.root / "output/delivery_report.json",
                dumps(
                    {
                        "complete": completed and audio_metadata.get("script_complete", True),
                        "body_complete": completed,
                        "script_complete": completed and audio_metadata.get("script_complete", True),
                        "framing_status": audio_metadata.get("framing_status"),
                        "editorial_ready": editorial_ready,
                        **({"text_integrity": {"ready": False, "detail": text_error}} if text_error else {}),
                        "state_integrity": {"policy": STATE_INTEGRITY_POLICY, "ready": not state_pending, "pending_items": state_pending},
                        "completion_policy": "deliver_draft_v1",
                        "chapter_findings": findings,
                        "design_review": state["world"].get("design_review"),
                        **({"plan_rejected_repairs": state["world"]["plan_rejected_repairs"]}
                           if state["world"].get("plan_rejected_repairs") else {}),
                        "editorial_review": audit,
                        **({"editorial_interruption": interruption} if interruption else {}),
                        **({"framing_interruption": framing_interruption} if framing_interruption else {}),
                        **({"script_review": script_review, "script_review_verdict": script_review["effective_verdict"] if script_review else "PENDING"}
                           if config.get("release_review_policy") else {}),
                        "final_revision_rounds_used": self.final_revision_count(),
                    }
                ),
            )
        if audit:
            atomic_write(self.root / "output/editorial_review.json", dumps(audit))
            report = audit["report"]
            rendered = f"# Editorial review: {audit['effective_verdict']}\n\n{report['summary']}\n"
            for issue in report["issues"]:
                rendered += (
                    f"\n- {issue['severity']} / {issue['category']} / chapters {issue['chapters']}: "
                    f"{issue['description']}\n  Evidence: {issue['evidence']}\n"
                    f"  Suggested edit: {issue['recommendation']}\n"
                )
            rendered += render_reader_experience(report, config["language"])
            rendered += render_audio_review(report, config["language"])
            if audit.get("causality_audit"):
                rendered += "\n## Kiểm tra nhân quả độc lập\n\n" + audit["causality_audit"]["summary"] + "\n"
                for kind, trace in audit["causality_audit"]["traces"].items():
                    rendered += f"\n- {kind} / {trace['subject']}: {trace['conclusion']}\n  {trace['bridge_evidence']}\n"
            atomic_write(self.root / "output/editorial_review.md", rendered)
        if script_review:
            atomic_write(self.root / "output/script_review.json", dumps(script_review))
            report = script_review["report"]
            rendered = f"# Assembled script review: {script_review['effective_verdict']}\n\n{report['summary']}\n"
            for issue in report["framing_issues"] + report["body_issues"]:
                rendered += f"\n- {issue['severity']}: {issue['description']}\n  {issue['evidence']}\n  {issue['recommendation']}\n"
            atomic_write(self.root / "output/script_review.md", rendered)
        elif release_enabled(config):
            atomic_write(self.root / "output/script_review.json", dumps({"policy": config["release_review_policy"], "effective_verdict": "PENDING", "body_sha256": digest(self.manuscript())}))
            atomic_write(self.root / "output/script_review.md", "# Assembled script review: PENDING\n\nThe current complete spoken script has not received a release review.\n")
        for key, name in FILES.items():
            atomic_write(self.root / "ssot" / name, dumps(state[key]))
        # The marker is written LAST. Its hash detects a crash during view rebuilding.
        metadata = {
            "revision": self.pointer(),
            "chapter_count": len(chapter_data),
            "units": units,
            "estimated_minutes": units / config["narration_rate"],
            "complete": completed and audio_metadata.get("script_complete", True),
            "body_complete": completed,
            "state_integrity_ready": not state_pending,
            "manuscript_sha256": digest(full),
            "updated_at": utc_now(),
            **audio_metadata,
        }
        if visual is not None:
            metadata["visual_handoff_sha256"] = digest(dumps(visual))
        if editorial_enabled:
            metadata.update(
                editorial_ready=editorial_ready,
                editorial_verdict=audit["effective_verdict"] if audit else "PENDING",
                final_revision_round=self.final_revision_count(),
            )
            if history[0][1].get("source_revision"):
                metadata["previous_edition_revision"] = history[0][1]["source_revision"]
        atomic_write(self.root / "output/export.json", dumps(metadata))
        return metadata

    def set_status(self, phase, detail="", **extra):
        atomic_write(
            self.root / "temp/run_status.json",
            dumps({"phase": phase, "detail": detail, "updated_at": utc_now(), **extra}),
        )

    def status(self):
        config = self.config()
        state = self.read()
        path = self.root / "temp/run_status.json"
        run = load_json(path) if path.exists() else {"phase": "INITIALIZED"}
        exported = False
        export_path = self.root / "output/export.json"
        if export_path.exists():
            metadata = load_json(export_path)
            manuscript = self.root / "output/full_novel_audio.txt"
            exported = (
                metadata["revision"] == self.pointer()
                and manuscript.exists()
                and digest(manuscript.read_bytes()) == metadata["manuscript_sha256"]
            )
            if exported and is_audio_first(config):
                exported = metadata.get("audio_policy") == config["audio_policy"] and audio_exports_current(
                    self.root / "output", metadata
                )
        chapter = state["active"]["chapter"] if state else 0
        runner_active = False
        try:
            with project_lock(self.root):
                pass
        except EngineError as exc:
            if exc.code != "PROJECT_BUSY":
                raise
            runner_active = True
        if run["phase"] == "RUNNING" and not runner_active:
            run["phase"] = "INTERRUPTED"
        if chapter == config["total_chapters"]:
            audit = self.editorial_review()
            editorial_enabled = config.get("editorial_policy") == POLICY or audit is not None
            ready = self.editorial_ready(audit)
            if runner_active and run["phase"] == "RUNNING":
                pass
            elif not exported:
                run["phase"] = "EXPORT_PENDING"
            elif editorial_enabled and audit is None:
                run["phase"] = (
                    "COMPLETED_WITH_FINDINGS"
                    if config.get("completion_policy") == "deliver_draft_v1"
                    else "EDITORIAL_PENDING"
                )
            elif audit and not ready:
                run["phase"] = (
                    "COMPLETED_WITH_FINDINGS"
                    if config.get("completion_policy") == "deliver_draft_v1"
                    else "EDITORIAL_REVIEW_NEEDED"
                )
            else:
                run["phase"] = "COMPLETED"
            if config.get("audio_policy") == "audio_script_3part_v1" and export_path.exists():
                run["body_complete"] = True
                run["script_complete"] = bool(metadata.get("script_complete"))
                run["framing_status"] = metadata.get("framing_status")
                framing_interruption = self.framing_interruption()
                if framing_interruption:
                    run["framing_interruption"] = framing_interruption
                if not run["script_complete"] and not (run["phase"] == "RUNNING" and runner_active):
                    run["phase"] = "AUDIO_SCRIPT_PENDING"
            if editorial_enabled:
                run["editorial_verdict"] = audit["effective_verdict"] if audit else "PENDING"
                run["editorial_ready"] = ready
                interruption = self.editorial_interruption()
                if interruption:
                    run["editorial_interruption"] = interruption
                if config.get("release_review_policy"):
                    script_review = release_review(self)
                    run["script_review_verdict"] = script_review["effective_verdict"] if script_review else "PENDING"
                run["final_revision_round"] = self.final_revision_count()
        elif run["phase"] == "COMPLETED":
            run["phase"] = "NEEDS_ATTENTION"
        return {
            **run,
            "project": str(self.root),
            "chapters_committed": chapter,
            "chapters_total": config["total_chapters"],
            "exports_current": exported,
            "revision": self.pointer(),
            "runner_active": runner_active,
            "pause_requested": (self.root / "temp/STOP").exists(),
        }

    def checkpoint_path(self, chapter):
        parent = self.pointer()
        suffix = parent["manifest_sha256"][:16] if parent else "initial"
        return self.root / f"temp/work/ch_{chapter:02d}-{suffix}/checkpoint.json"
