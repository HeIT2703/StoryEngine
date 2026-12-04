"""Protocol/recovery tests; synthetic text is not a literary quality benchmark."""

import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixtures import FixtureClient, blueprint, config

from novel_engine.editorial import audit_contexts
from novel_engine.orchestrator import Engine
from novel_engine.storage import Store
from novel_engine.util import EngineError, atomic_write, dumps


def editorial_report(major=False):
    return {
        "verdict": "PASS",
        "summary": "Synthetic editorial result",
        "scores": {k: 1 for k in ("seed_fidelity", "causality", "character_voice", "pacing", "payoff")},
        "issues": [
            {
                "severity": "major" if major else "minor",
                "category": "causality",
                "chapters": [2],
                "description": "Synthetic finding",
                "evidence": "A paraphrased scene reference",
                "recommendation": "A bounded edit",
            }
        ],
    }


class EditorialClient(FixtureClient):
    def __init__(
        self,
        bad_plan=False,
        always_bad_plan=False,
        final_major=False,
        interrupt_plan=False,
        long_text=False,
        interrupt_synthesis=False,
    ):
        super().__init__()
        self.bad_plan, self.always_bad_plan = bad_plan, always_bad_plan
        self.final_major, self.interrupt_plan = final_major, interrupt_plan
        self.long_text, self.interrupt_synthesis = long_text, interrupt_synthesis
        self.contexts = []
        self.plan_revised = False

    def call(self, role, context, attempt=0):
        self.contexts.append((role, deepcopy(context)))
        if role in ("plan_review", "plan_repair", "manuscript_review"):
            self.calls.append((role, attempt))
            if role == "plan_review":
                if self.interrupt_plan:
                    self.interrupt_plan = False
                    raise EngineError("NETWORK_FIXTURE", "Interrupted design review")
                value = {
                    "verdict": "PASS",
                    "summary": "Fixture plan review",
                    "seed_anchors": [],
                    "seed_promises": [
                        {
                            "id": "reader_promise",
                            "promise": "Preserve fixture promise",
                            "importance": "core",
                            "planned_delivery": "An earned final action",
                        }
                    ],
                    "issues": [],
                }
                if self.always_bad_plan or (self.bad_plan and not self.plan_revised):
                    value["verdict"] = "REPAIR_NEEDED"
                    value["issues"] = editorial_report(True)["issues"]
            elif role == "plan_repair":
                self.plan_revised = True
                value = blueprint()
                value["title"] = "Reviewed repaired plan"
            else:
                if context["mode"] == "synthesis" and self.interrupt_synthesis:
                    self.interrupt_synthesis = False
                    raise EngineError("NETWORK_FIXTURE", "Interrupted synthesis")
                value = editorial_report(self.final_major)
            return value, {"role": role, "fixture": True}
        value, metadata = super().call(role, context, attempt)
        if role == "writer" and self.long_text:
            value["text"] = "synthetic unit " * 1600 + "\n"
        return value, metadata


class EditorialTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="novel-editorial-")
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "project")
        self.config = config(editorial=True)
        self.store.initialize(self.config, b"Technical fixture only.")

    def run_engine(self, client, retry=False):
        return Engine(self.store, client, progress=lambda _: None).run(retry)

    def test_new_project_reviews_design_and_full_text_without_score_or_length_gates(self):
        self.config["chapter_target"] = 4800
        atomic_write(self.store.config_path, dumps(self.config))
        client = EditorialClient()
        status = self.run_engine(client)
        self.assertEqual(status["phase"], "COMPLETED")
        self.assertTrue(status["editorial_ready"])
        self.assertEqual(
            [r for r, _ in client.calls],
            [
                "blueprint",
                "plan_review",
                "writer",
                "review",
                "writer",
                "review",
                "manuscript_review",
            ],
        )
        writer = next(c for r, c in client.contexts if r == "writer")
        self.assertEqual(writer["world"]["seed_promises"][0]["id"], "reader_promise")
        final = next(c for r, c in client.contexts if r == "manuscript_review")
        self.assertEqual([c["chapter"] for c in final["chapters"]], [1, 2])
        self.assertEqual(final["seed"], "Technical fixture only.")
        self.assertNotIn("scores", final)
        self.assertEqual(len(self.store.history()), 4)
        count = len(client.calls)
        self.run_engine(client)
        self.assertEqual(len(client.calls), count)

    def test_plan_is_repaired_before_any_prose_is_written(self):
        client = EditorialClient(bad_plan=True)
        self.run_engine(client)
        self.assertEqual(
            [r for r, _ in client.calls][:5],
            [
                "blueprint",
                "plan_review",
                "plan_repair",
                "plan_review",
                "writer",
            ],
        )
        self.assertEqual(self.store.read()["world"]["title"], "Reviewed repaired plan")

    def test_exhausted_plan_does_not_loop_or_commit_foundation(self):
        client = EditorialClient(always_bad_plan=True)
        with self.assertRaises(EngineError) as error:
            self.run_engine(client)
        self.assertEqual(error.exception.code, "PLAN_QUALITY_GATE")
        self.assertEqual(self.store.history(), [])
        before = len(client.calls)
        with self.assertRaises(EngineError):
            self.run_engine(client)
        self.assertEqual(len(client.calls), before)
        healthy = EditorialClient()
        self.run_engine(healthy, retry=True)
        self.assertTrue(all(attempt == 1 for _, attempt in healthy.calls))

    def test_interrupted_design_review_reuses_the_saved_blueprint(self):
        client = EditorialClient(interrupt_plan=True)
        with self.assertRaises(EngineError):
            self.run_engine(client)
        self.run_engine(client)
        self.assertEqual([r for r, _ in client.calls].count("blueprint"), 1)

    def test_final_major_finding_exports_full_draft_and_returns_a_review_checkpoint(self):
        client = EditorialClient(final_major=True)
        status = self.run_engine(client)
        self.assertEqual(status["phase"], "EDITORIAL_REVIEW_NEEDED")
        self.assertFalse(status["editorial_ready"])
        export = json.loads((self.store.root / "output/export.json").read_text())
        self.assertTrue(export["complete"])
        self.assertEqual(export["editorial_verdict"], "REPAIR_NEEDED")
        before = self.store.manuscript(), len(client.calls), self.store.pointer()
        self.run_engine(client)
        self.assertEqual((self.store.manuscript(), len(client.calls), self.store.pointer()), before)
        self.assertTrue((self.store.root / "output/editorial_review.md").is_file())

    def test_large_full_review_covers_all_text_and_resume_reuses_completed_audit(self):
        self.config["editorial_context_char_limit"] = 1
        atomic_write(self.store.config_path, dumps(self.config))
        client = EditorialClient(long_text=True)
        self.run_engine(client)
        self.assertEqual(self.store.read()["active"]["chapter"], 2)
        calls = len(client.calls)
        self.run_engine(client)
        self.assertEqual(len(client.calls), calls)
        contexts = [c for r, c in client.contexts if r == "manuscript_review"]
        self.assertEqual([c["mode"] for c in contexts], ["full"])
        covered = contexts[0]["chapters"]
        self.assertEqual([c["chapter"] for c in covered], [1, 2])
        self.assertTrue(
            all(c["text"] == r["text"] for c, r in zip(covered, self.store.chapter_records(), strict=True))
        )
        self.assertEqual(self.store.status()["phase"], "COMPLETED")

    def test_large_chapter_is_never_rejected_or_silently_truncated_by_size(self):
        chapters = [{"chapter": 1, "text": "x" * 240001}]
        self.assertEqual(audit_contexts({"seed": "fixture"}, chapters)[0]["chapters"], chapters)

    def test_editorial_report_tamper_is_detected_before_resume(self):
        client = EditorialClient()
        self.run_engine(client)
        path = self.store.history()[-1][0] / "editorial_review.json"
        atomic_write(path, "{}")
        before = len(client.calls)
        with self.assertRaises(EngineError) as error:
            self.run_engine(client)
        self.assertEqual(error.exception.code, "CORRUPT")
        self.assertEqual(len(client.calls), before)

    def test_explicit_audit_adds_editorial_review_to_completed_legacy_project(self):
        self.config.pop("editorial_policy")
        atomic_write(self.store.config_path, dumps(self.config))
        client = EditorialClient()
        self.run_engine(client)
        before = self.store.manuscript()
        status = Engine(self.store, client, progress=lambda _: None).editorial_review()
        self.assertEqual(status["phase"], "COMPLETED")
        self.assertEqual(before, self.store.manuscript())
        self.assertEqual([r for r, _ in client.calls].count("manuscript_review"), 1)

    def test_crash_after_editorial_pointer_does_not_repeat_the_paid_review(self):
        client = EditorialClient()

        def crash(stage):
            pointer = self.store.pointer()
            if stage == "pointer_switched" and pointer:
                manifest = self.store.history()[-1][1]
                if manifest["kind"] == "editorial":
                    raise OSError("Simulated failure after editorial commit")

        self.store.fault = crash
        with self.assertRaises(EngineError):
            self.run_engine(client)
        self.store.fault = lambda _: None
        count = len(client.calls)
        self.assertEqual(self.run_engine(client)["phase"], "COMPLETED")
        self.assertEqual(len(client.calls), count)

    def test_editorial_commit_rejects_missing_coverage_or_a_canon_change(self):
        self.run_engine(EditorialClient())
        state, parent = self.store.read(), self.store.pointer()
        audit = self.store.editorial_review()
        audit["evaluated_revision"] = parent
        audit["coverage"] = [[1]]
        with self.assertRaises(EngineError) as error:
            self.store.commit(state, parent, "editorial", editorial=audit)
        self.assertEqual(error.exception.code, "UNVERIFIED_COMMIT")
        audit["coverage"] = [[1, 2]]
        state["active"]["memory_summary"] = "Changed by an editorial-only operation"
        with self.assertRaises(EngineError):
            self.store.commit(state, parent, "editorial", editorial=audit)
        self.assertEqual(self.store.pointer(), parent)


if __name__ == "__main__":
    unittest.main()
