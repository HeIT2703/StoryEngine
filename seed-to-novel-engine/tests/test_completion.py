"""Delivery must survive literary rejection without falsifying the reviewer or canon."""

import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixtures import config, draft, report
from test_editorial import EditorialClient
from test_final_revision import RevisionClient

from novel_engine.orchestrator import Engine
from novel_engine.storage import Store
from novel_engine.util import EngineError, atomic_write, digest, dumps


class CompletionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="novel-delivery-")
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "project")
        settings = config(editorial=True)
        settings.update(completion_policy="deliver_draft_v1", max_repairs=2, final_revision_budget=0)
        self.store.initialize(settings, b"Technical fixture only.")

    def run_engine(self, client):
        return Engine(self.store, client, progress=lambda _: None).run()

    def test_format_repair_receives_prior_response_without_rewriting_valid_prose_blindly(self):
        previous = draft()
        contexts = []

        class Client:
            def call(inner, role, context, attempt=0):
                contexts.append(deepcopy(context))
                return deepcopy(previous), {}

        def checker(value):
            if len(contexts) == 1:
                raise EngineError("MODEL_SCHEMA", "Incorrect target chapter field")

        value, _ = Engine(self.store, Client(), progress=lambda _: None).call("writer", {}, check=checker)
        self.assertEqual(value, previous)
        self.assertEqual(len(contexts), 2)
        self.assertEqual(contexts[1]["format_recovery"]["previous_response"], previous)

    def test_two_design_repairs_then_writes_all_chapters_with_raw_findings(self):
        client = EditorialClient(always_bad_plan=True, final_major=True)
        status = self.run_engine(client)
        roles = [r for r, _ in client.calls]
        self.assertEqual(roles.count("plan_repair"), 2)
        self.assertEqual(roles.count("plan_review"), 3)
        self.assertEqual(status["chapters_committed"], 2)
        self.assertEqual(status["phase"], "COMPLETED_WITH_FINDINGS")
        delivery = json.loads((self.store.root / "output/delivery_report.json").read_text())
        self.assertEqual(delivery["design_review"]["verdict"], "REPAIR_NEEDED")
        self.assertTrue(delivery["complete"])
        self.assertFalse(delivery["editorial_ready"])
        self.assertIn("CHAPTER_2", self.store.manuscript())

    def test_rejected_chapters_continue_after_two_repairs_without_forged_pass(self):
        client = EditorialClient()
        client.always_bad = True
        status = self.run_engine(client)
        self.assertEqual([r for r, _ in client.calls].count("repair"), 4)
        self.assertEqual(status["chapters_committed"], 2)
        self.assertEqual(status["phase"], "COMPLETED_WITH_FINDINGS")
        for path, manifest in self.store.history():
            if manifest["kind"] == "chapter":
                qa = json.loads((path / "qa.json").read_text())
                self.assertEqual(qa["report"]["verdict"], "REPAIR_NEEDED")
                self.assertEqual(qa["effective_verdict"], "REPAIR_NEEDED")
                self.assertEqual(qa["repairs_used"], 2)
                self.assertEqual(qa["delivery_override"], "draft_with_findings")
        count = len(client.calls)
        self.run_engine(client)
        self.assertEqual(len(client.calls), count)

    def test_two_global_rounds_promote_full_editions_and_do_not_repeat(self):
        settings = self.store.config()
        settings["final_revision_budget"] = 2
        atomic_write(self.store.config_path, dumps(settings))
        client = RevisionClient(remain_major=True, reject_revised_chapter=True)
        status = self.run_engine(client)
        self.assertEqual(status["phase"], "COMPLETED_WITH_FINDINGS")
        self.assertEqual(self.store.final_revision_count(), 2)
        self.assertEqual([r for r, _ in client.calls].count("manuscript_edit_plan"), 2)
        self.assertEqual(len(self.store.chapter_records()), 2)
        self.assertTrue(status["exports_current"])
        count = len(client.calls)
        self.run_engine(client)
        self.assertEqual(len(client.calls), count)

    def test_agent_repairs_state_extraction_without_changing_literary_verdict(self):
        class Client(EditorialClient):
            def call(self, role, context, attempt=0):
                if role == "state_repair":
                    self.calls.append((role, attempt))
                    return deepcopy(report(context["context"]["chapter"])["state_delta"]), {"role": role}
                value, meta = super().call(role, context, attempt)
                if role == "review":
                    value["state_delta"]["item_changes"][0]["item_id"] = "unknown_item"
                return value, meta

        client = Client()
        client.always_bad = True
        status = self.run_engine(client)
        self.assertEqual(status["chapters_committed"], 2)
        self.assertEqual([r for r, _ in client.calls].count("state_repair"), 2)
        self.assertTrue(
            all(
                entry["qa"]["report"]["verdict"] == "REPAIR_NEEDED"
                for entry in self.store.delivery_findings()
            )
        )

    def test_exhausted_legacy_plan_can_upgrade_without_changing_pinned_inputs(self):
        settings = self.store.config()
        settings.pop("completion_policy")
        settings["max_repairs"] = 1
        atomic_write(self.store.config_path, dumps(settings))
        original = digest(self.store.config_path.read_bytes())
        client = EditorialClient(always_bad_plan=True)
        with self.assertRaises(EngineError):
            self.run_engine(client)
        atomic_write(
            self.store.root / "temp/completion-policy.json",
            dumps(
                {
                    "completion_policy": "deliver_draft_v1",
                    "max_repairs": 2,
                    "final_revision_budget": 2,
                }
            ),
        )
        # Avoid unrelated paid-equivalent final fixtures in this migration regression.
        client.final_major = False
        result = self.run_engine(client)
        self.assertEqual(result["chapters_committed"], 2)
        self.assertEqual(digest(self.store.config_path.read_bytes()), original)
        self.assertEqual([r for r, _ in client.calls].count("plan_repair"), 2)
        self.assertEqual([r for r, _ in client.calls].count("blueprint"), 1)

    def test_transport_failure_exports_honest_receipt_after_bounded_recovery(self):
        class Client(EditorialClient):
            def call(self, role, context, attempt=0):
                if role == "writer":
                    self.calls.append((role, attempt))
                    raise EngineError("MODEL_FAILED", "Synthetic upstream unavailable")
                return super().call(role, context, attempt)

        client = Client()
        with self.assertRaises(EngineError):
            self.run_engine(client)
        self.assertEqual([r for r, _ in client.calls].count("writer"), 3)
        receipt = json.loads((self.store.root / "output/interruption_report.json").read_text())
        self.assertFalse(receipt["complete"])
        self.assertEqual(receipt["available_chapters"], [])
        self.assertTrue((self.store.root / "output/available_draft.txt").exists())

    def test_no_actionable_edit_is_durable_and_does_not_repeat_on_resume(self):
        settings = self.store.config()
        settings.update(final_revision_budget=2, final_revision_scope="all_findings_v1")
        atomic_write(self.store.config_path, dumps(settings))

        class Client(RevisionClient):
            def call(self, role, context, attempt=0):
                value, metadata = super().call(role, context, attempt)
                if role == "manuscript_edit_plan":
                    for entry in value["chapters"]:
                        entry["revise"] = False
                return value, metadata

        client = Client(remain_major=True)
        self.run_engine(client)
        count = len(client.calls)
        self.run_engine(client)
        self.assertEqual(len(client.calls), count)
        self.assertEqual(self.store.final_revision_count(), 1)


if __name__ == "__main__":
    unittest.main()
