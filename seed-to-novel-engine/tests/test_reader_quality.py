"""Reader criteria reach creative roles without becoming mechanical content gates."""

import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixtures import config
from test_editorial import editorial_report
from test_final_revision import RevisionClient

from novel_engine.config import make_config
from novel_engine.orchestrator import Engine
from novel_engine.reader_quality import CRITERIA, DIAGNOSTICS, POLICY, with_reader_quality
from novel_engine.storage import Store
from novel_engine.util import EngineError, atomic_write, dumps


def reader_report(major=False, scope="full"):
    value = editorial_report(major)
    check = {
        "assessment": "concern",
        "observation": "Fixture reader observation",
        "evidence": "Scene reference",
    }
    value["reader_experience"] = {
        "genre_lens": "Fixture healing story without an external villain or forced twist",
        "criteria": {k: deepcopy(check) for k in CRITERIA},
        "diagnostics": {k: deepcopy(check) for k in DIAGNOSTICS},
        "pitch": "A faithful fixture pitch.",
        "discussion_prompt": "",
    }
    value["reader_experience"]["diagnostics"]["opposition_credibility"]["assessment"] = "not_applicable"
    if scope == "segment":
        value["reader_experience"]["diagnostics"]["first_comment"]["assessment"] = "insufficient_scope"
    return value


class ReaderClient(RevisionClient):
    def __init__(self, needs_edit=False, remain_major=False, malformed=False):
        super().__init__(remain_major=remain_major)
        self.needs_edit, self.malformed = needs_edit, malformed

    def call(self, role, context, attempt=0):
        if role == "reader_review":
            self.calls.append((role, attempt))
            self.contexts.append((role, deepcopy(context)))
            self.audits += 1
            value = reader_report(
                self.remain_major or (self.needs_edit and self.audits == 1), context["mode"]
            )
            if self.malformed:
                del value["reader_experience"]["diagnostics"]["why_not_simpler"]
            return value, {"role": role, "fixture": True}
        return super().call(role, context, attempt)


class ReaderQualityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="novel-reader-")
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "project")
        self.config = config(editorial=True)
        self.config["reader_quality_policy"] = POLICY
        self.store.initialize(self.config, b"Technical fixture only.")

    def run_engine(self, client):
        return Engine(self.store, client, progress=lambda _: None).run()

    def test_criteria_reach_plan_writer_reviewer_and_whole_book_without_extra_calls(self):
        client = ReaderClient()
        self.assertEqual(self.run_engine(client)["phase"], "COMPLETED")
        self.assertEqual(len(client.calls), 7)
        for role, context in client.contexts:
            if role in ("blueprint", "plan_review", "writer", "reader_review"):
                quality = context["reader_quality"]
            elif role == "review":
                quality = context["context"]["reader_quality"]
            else:
                continue
            self.assertEqual(set(quality["criteria"]), set(CRITERIA))
            self.assertEqual(set(quality["diagnostics"]), set(DIAGNOSTICS))
        audit = self.store.editorial_review()
        self.assertIn("reader_experience", audit["report"])
        output = (self.store.root / "output/editorial_review.md").read_text(encoding="utf-8")
        self.assertIn("Fixture reader observation", output)
        self.assertIn("A faithful fixture pitch.", output)
        count = len(client.calls)
        self.run_engine(client)
        self.assertEqual(len(client.calls), count)

    def test_diagnostic_concerns_low_scores_and_no_discussion_device_are_not_content_gates(self):
        client = ReaderClient()
        status = self.run_engine(client)
        self.assertTrue(status["editorial_ready"])
        report = self.store.editorial_review()["report"]
        self.assertTrue(all(score == 1 for score in report["scores"].values()))
        self.assertEqual(report["reader_experience"]["discussion_prompt"], "")
        self.assertNotIn("repair", [r for r, _ in client.calls])

    def test_one_final_edit_retains_guidance_and_stops_after_remaining_material_findings(self):
        self.config["final_revision_budget"] = 1
        atomic_write(self.store.config_path, dumps(self.config))
        client = ReaderClient(needs_edit=True, remain_major=True)
        self.assertEqual(self.run_engine(client)["phase"], "EDITORIAL_REVIEW_NEEDED")
        self.assertEqual(client.audits, 2)
        for role, context in client.contexts:
            if role == "manuscript_edit_plan":
                self.assertEqual(context["reader_quality"]["policy"], POLICY)
            if role == "final_chapter_repair":
                self.assertEqual(context["context"]["reader_quality"]["policy"], POLICY)
        count = len(client.calls)
        self.run_engine(client)
        self.assertEqual(len(client.calls), count)
        self.assertTrue(self.store.final_revision_used())

    def test_full_review_retains_all_text_guidance_and_ignores_obsolete_cap(self):
        self.config["editorial_context_char_limit"] = 1
        atomic_write(self.store.config_path, dumps(self.config))
        client = ReaderClient()
        client.long_text = True
        self.assertEqual(self.run_engine(client)["phase"], "COMPLETED")
        reviews = [c for r, c in client.contexts if r == "reader_review"]
        self.assertEqual([c["mode"] for c in reviews], ["full"])
        covered = reviews[0]["chapters"]
        self.assertEqual(
            covered, [{"chapter": r["chapter"], "text": r["text"]} for r in self.store.chapter_records()]
        )
        self.assertTrue(all(c["reader_quality"]["policy"] == POLICY for c in reviews))
        self.assertIn("reader_experience", self.store.editorial_review()["report"])

    def test_missing_diagnostic_is_a_format_error_and_never_commits_a_partial_report(self):
        with self.assertRaises(EngineError) as error:
            self.run_engine(ReaderClient(malformed=True))
        self.assertEqual(error.exception.code, "MODEL_SCHEMA")
        self.assertEqual(self.store.read()["active"]["chapter"], 2)
        self.assertIsNone(self.store.editorial_review())

    def test_old_config_context_is_unchanged(self):
        settings = config(editorial=True)
        context = {"seed": "fixture", "custom_rules": "quiet ending"}
        before = deepcopy(context)
        self.assertEqual(with_reader_quality(context, settings), before)

    def test_all_duration_profiles_keep_the_requested_narration_rate_and_unit(self):
        for duration in ("30m", "1h", "3h", "10h"):
            with self.subTest(duration=duration):
                settings = make_config(b"fixture", "vi", ["Healing", "Family"], duration, rate=173)
                before = deepcopy(settings)
                quality = with_reader_quality({}, settings)["reader_quality"]
                self.assertEqual(settings, before)
                self.assertEqual(quality["duration"]["target"], duration)
                self.assertEqual(quality["duration"]["narration_rate"], 173)
                self.assertEqual(quality["duration"]["counting_unit"], "space-separated syllables")


if __name__ == "__main__":
    unittest.main()
