"""One-pass editing, canon rebuilding and atomic promotion of complete manuscripts."""

import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixtures import blueprint, config, draft
from test_editorial import EditorialClient, editorial_report

from novel_engine.orchestrator import Engine
from novel_engine.storage import Store
from novel_engine.util import EngineError, digest


class RevisionClient(EditorialClient):
    def __init__(self, remain_major=False, reject_revised_chapter=False, interrupt_edit=False):
        super().__init__()
        self.audits = 0
        self.remain_major = remain_major
        self.reject_revised_chapter = reject_revised_chapter
        self.interrupt_edit = interrupt_edit

    def call(self, role, context, attempt=0):
        if role in ("manuscript_edit_plan", "final_chapter_repair"):
            self.contexts.append((role, context))
            self.calls.append((role, attempt))
            if role == "manuscript_edit_plan":
                value = {
                    "summary": "Fixture whole-story edit",
                    "story_contract": blueprint()["story_contract"],
                    "seed_anchors": [],
                    "chapters": [
                        {"chapter": n, "revise": True, "change_brief": "Fixture material fix"} for n in (1, 2)
                    ],
                }
            else:
                chapter = context["context"]["chapter"]
                if chapter == 2 and self.interrupt_edit:
                    self.interrupt_edit = False
                    raise EngineError("NETWORK_FIXTURE", "Interrupted second final edit")
                value = draft(chapter, repaired=True)
            return value, {"role": role, "fixture": True}
        value, metadata = super().call(role, context, attempt)
        if role == "manuscript_review":
            self.audits += 1
            value = editorial_report(self.audits == 1 or self.remain_major)
        if role == "review" and context.get("editorial_revision"):
            chapter = context["context"]["chapter"]
            if chapter == 1:
                value["state_delta"]["new_facts"] = [
                    {"id": "edited_fact", "description": "Revised event", "evidence": "REPAIRED_EVIDENCE"}
                ]
            else:
                value["state_delta"]["knowledge_additions"] = [
                    {"character_id": "tester", "fact_ids": ["edited_fact"], "evidence": "REPAIRED_EVIDENCE"}
                ]
                if self.reject_revised_chapter:
                    value["verdict"] = "REPAIR_NEEDED"
                    value["issues"] = [
                        {
                            "severity": "major",
                            "category": "causality",
                            "description": "Fixture substantive failure",
                            "evidence": "",
                            "recommendation": "Needs a new user-directed edit",
                        }
                    ]
        return value, metadata


class FinalRevisionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="novel-final-edit-")
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "project")
        settings = config(editorial=True)
        settings["final_revision_budget"] = 1
        self.store.initialize(settings, b"Technical fixture only.")

    def run_engine(self, client):
        return Engine(self.store, client, progress=lambda _: None).run()

    def test_single_pass_rebuilds_canon_and_keeps_the_original_edition(self):
        client = RevisionClient()
        status = self.run_engine(client)
        self.assertEqual(status["phase"], "COMPLETED")
        self.assertTrue(status["editorial_ready"])
        self.assertEqual(client.audits, 2)
        self.assertEqual([r for r, _ in client.calls].count("manuscript_edit_plan"), 1)
        self.assertEqual([r for r, _ in client.calls].count("final_chapter_repair"), 2)
        self.assertTrue(self.store.final_revision_used())
        self.assertIn("edited_fact", self.store.read()["active"]["facts"])
        self.assertIn("edited_fact", self.store.read()["active"]["knowledge"]["tester"])
        old_pointer = self.store.history()[0][1]["source_revision"]
        old_path, old_manifest = self.store._revision(old_pointer)
        self.assertEqual(old_manifest["kind"], "editorial")
        self.assertTrue((old_path / "editorial_review.json").is_file())
        self.assertTrue(all(r["text"].startswith("REPAIRED") for r in self.store.chapter_records()))
        before = len(client.calls), self.store.pointer()
        self.run_engine(client)
        self.assertEqual((len(client.calls), self.store.pointer()), before)

    def test_material_failure_after_reread_does_not_start_a_second_edit(self):
        client = RevisionClient(remain_major=True)
        status = self.run_engine(client)
        self.assertEqual(status["phase"], "EDITORIAL_REVIEW_NEEDED")
        self.assertEqual(client.audits, 2)
        count = len(client.calls)
        self.run_engine(client)
        self.assertEqual(len(client.calls), count)
        self.assertTrue(self.store.final_revision_used())

    def test_rejected_candidate_keeps_the_original_complete_manuscript(self):
        client = RevisionClient(reject_revised_chapter=True)
        status = self.run_engine(client)
        self.assertEqual(status["phase"], "EDITORIAL_REVIEW_NEEDED")
        self.assertFalse(self.store.final_revision_used())
        self.assertTrue(self.store.chapter_records()[0]["text"].startswith("CHAPTER_1"))
        self.assertNotIn("edited_fact", self.store.read()["active"]["facts"])
        count = len(client.calls)
        self.run_engine(client)
        self.assertEqual(len(client.calls), count)

    def test_interruption_reuses_completed_edited_chapters(self):
        client = RevisionClient(interrupt_edit=True)
        with self.assertRaises(EngineError):
            self.run_engine(client)
        self.assertFalse(self.store.final_revision_used())
        self.assertTrue(self.store.chapter_records()[0]["text"].startswith("CHAPTER_1"))
        status = self.run_engine(client)
        self.assertEqual(status["phase"], "COMPLETED")
        chapter_one_edits = [
            c for r, c in client.contexts if r == "final_chapter_repair" and c["context"]["chapter"] == 1
        ]
        self.assertEqual(len(chapter_one_edits), 1)

    def test_crash_before_promotion_reuses_review_and_keeps_the_source_pointer(self):
        client = RevisionClient()

        def crash(stage):
            if stage == "edition_copied":
                raise OSError("Simulated crash before edition promotion")

        self.store.fault = crash
        with self.assertRaises(EngineError):
            self.run_engine(client)
        self.assertFalse(self.store.final_revision_used())
        count = len(client.calls)
        self.store.fault = lambda _: None
        self.assertEqual(self.run_engine(client)["phase"], "COMPLETED")
        self.assertEqual(len(client.calls), count)

    def test_crash_after_promotion_never_repeats_a_completed_edit_round(self):
        client = RevisionClient(remain_major=True)

        def crash(stage):
            if stage == "edition_promoted":
                raise OSError("Simulated crash after edition promotion")

        self.store.fault = crash
        with self.assertRaises(EngineError):
            self.run_engine(client)
        self.assertTrue(self.store.final_revision_used())
        count = len(client.calls)
        self.store.fault = lambda _: None
        self.assertEqual(self.run_engine(client)["phase"], "EDITORIAL_REVIEW_NEEDED")
        self.assertEqual(len(client.calls), count)

    def test_every_promoted_chapter_has_fresh_text_bound_review(self):
        self.run_engine(RevisionClient())
        for path, manifest in self.store.history():
            if manifest["kind"] == "chapter":
                import json

                qa = json.loads((path / "qa.json").read_text())
                self.assertEqual(qa["draft_sha256"], digest((path / "chapter.txt").read_bytes()))
                self.assertEqual(qa["final_revision_round"], 1)

    def test_state_repair_preserves_literary_judgment_and_never_rewrites_prose(self):
        class StateClient(RevisionClient):
            def call(self, role, context, attempt=0):
                if role == "state_repair":
                    self.calls.append((role, attempt))
                    self.assertion = context["state_data_errors"]
                    return self.correct_delta, {"role": role, "fixture": True}
                value, metadata = super().call(role, context, attempt)
                if role == "review" and context.get("editorial_revision"):
                    if context["context"]["chapter"] == 2:
                        self.correct_delta = deepcopy(value["state_delta"])
                        value["state_delta"]["character_changes"] = [
                            dict(
                                blueprint()["initial_state"]["characters"][0],
                                location_id="missing_place",
                                evidence="REPAIRED_EVIDENCE",
                            )
                        ]
                return value, metadata

        client = StateClient()
        self.assertEqual(self.run_engine(client)["phase"], "COMPLETED")
        self.assertEqual([r for r, _ in client.calls].count("state_repair"), 1)
        self.assertEqual([r for r, _ in client.calls].count("final_chapter_repair"), 2)
        self.assertIn("missing_place", " ".join(client.assertion))
        path = self.store.history()[-2][0]
        from novel_engine.util import load_json

        qa = load_json(path / "qa.json")
        self.assertEqual(qa["review_corrections_used"], 1)
        for key in ("verdict", "issues", "scores", "summary", "memory_summary"):
            self.assertEqual(qa["report"][key], qa["literary_report"][key])

    def test_failed_state_repair_stops_once_and_keeps_the_source(self):
        class StateClient(RevisionClient):
            def call(self, role, context, attempt=0):
                if role == "state_repair":
                    self.calls.append((role, attempt))
                    return context["state_delta"], {"role": role, "fixture": True}
                value, metadata = super().call(role, context, attempt)
                if role == "review" and context.get("editorial_revision"):
                    value["state_delta"]["character_changes"] = [
                        dict(
                            blueprint()["initial_state"]["characters"][0],
                            location_id="missing_place",
                            evidence="REPAIRED_EVIDENCE",
                        )
                    ]
                return value, metadata

        client = StateClient()
        self.assertEqual(self.run_engine(client)["phase"], "EDITORIAL_REVIEW_NEEDED")
        self.assertFalse(self.store.final_revision_used())
        calls = len(client.calls)
        self.run_engine(client)
        self.assertEqual(len(client.calls), calls)
        self.assertEqual([r for r, _ in client.calls].count("state_repair"), 1)

    def test_all_findings_scope_edits_an_audit_pass_with_minor_findings(self):
        class MinorClient(RevisionClient):
            def call(self, role, context, attempt=0):
                value, metadata = super().call(role, context, attempt)
                if role == "manuscript_review":
                    value = editorial_report(False)
                    if self.audits > 1:
                        value["issues"] = []
                return value, metadata

        from novel_engine.util import atomic_write, dumps

        settings = self.store.config()
        settings["final_revision_scope"] = "all_findings_v1"
        atomic_write(self.store.config_path, dumps(settings))
        client = MinorClient()
        self.assertEqual(self.run_engine(client)["phase"], "COMPLETED")
        plan = next(c for r, c in client.contexts if r == "manuscript_edit_plan")
        self.assertEqual(plan["editorial_findings"]["issues"][0]["severity"], "minor")
        self.assertEqual(plan["revision_scope"], "all_findings_v1")
        self.assertEqual([r for r, _ in client.calls].count("final_chapter_repair"), 2)
        audits = [c for r, c in client.contexts if r == "manuscript_review"]
        self.assertEqual(audits[-1]["previous_findings"][0]["severity"], "minor")

    def test_chapter_minor_reaches_editors_when_whole_story_audit_has_no_issues(self):
        issue = {
            "severity": "minor", "category": "continuity", "description": "Conflicting custody",
            "evidence": "Fixture scene reference", "recommendation": "Repair scene transition",
        }

        class ChapterClient(RevisionClient):
            def call(self, role, context, attempt=0):
                value, metadata = super().call(role, context, attempt)
                if role == "manuscript_review":
                    value = editorial_report(False)
                    value["issues"] = []
                if role == "review" and not context.get("editorial_revision"):
                    if context["context"]["chapter"] == 1:
                        value["issues"] = [deepcopy(issue)]
                return value, metadata

        from novel_engine.util import atomic_write, dumps

        settings = self.store.config()
        settings["final_revision_scope"] = "all_findings_v1"
        atomic_write(self.store.config_path, dumps(settings))
        client = ChapterClient()
        self.assertEqual(self.run_engine(client)["phase"], "COMPLETED")
        plan = next(c for r, c in client.contexts if r == "manuscript_edit_plan")
        self.assertEqual(plan["chapter_findings"], [{"chapter": 1, "issues": [issue]}])
        edits = [c for r, c in client.contexts if r == "final_chapter_repair"]
        self.assertEqual(edits[0]["context"]["editorial_revision"]["chapter_findings"],
                         [{"chapter": 1, "issues": [issue]}])
        audits = [c for r, c in client.contexts if r == "manuscript_review"]
        self.assertEqual(audits[-1]["previous_findings"][0]["description"], issue["description"])

    def test_no_actionable_findings_preserve_edition_and_do_not_repeat_planning(self):
        class NoActionClient(RevisionClient):
            def call(self, role, context, attempt=0):
                value, metadata = super().call(role, context, attempt)
                if role == "manuscript_review":
                    value = editorial_report(False)
                if role == "manuscript_edit_plan":
                    for entry in value["chapters"]:
                        entry["revise"] = False
                return value, metadata

        from novel_engine.util import atomic_write, dumps

        settings = self.store.config()
        settings["final_revision_scope"] = "all_findings_v1"
        atomic_write(self.store.config_path, dumps(settings))
        client = NoActionClient()
        self.assertEqual(self.run_engine(client)["phase"], "COMPLETED")
        pointer = self.store.pointer()
        count = len(client.calls)
        self.assertFalse(self.store.final_revision_used())
        self.assertNotIn("final_chapter_repair", [r for r, _ in client.calls])
        self.run_engine(client)
        self.assertEqual(self.store.pointer(), pointer)
        self.assertEqual(len(client.calls), count)


if __name__ == "__main__":
    unittest.main()
