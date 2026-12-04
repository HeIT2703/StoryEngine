import json
import os
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixtures import FixtureClient, blueprint, config, draft, report

from novel_engine.canon import apply_delta, arc_plan, assess, foundation, prose_metrics
from novel_engine.config import count_units
from novel_engine.context import equivalent_context
from novel_engine.orchestrator import Engine
from novel_engine.schemas import SCHEMAS, validate
from novel_engine.storage import Store
from novel_engine.util import EngineError, atomic_write, clean_prose, digest, dumps, project_lock


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="novel-fixture-")
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "project")
        self.config = config()
        self.store.initialize(self.config, b"Technical fixture only.")

    def engine(self, client=None):
        return Engine(self.store, client or FixtureClient(), progress=lambda _: None)

    def test_complete_pipeline_and_no_calls_on_completed_resume(self):
        client = FixtureClient()
        result = self.engine(client).run()
        self.assertEqual(result["phase"], "COMPLETED")
        self.assertEqual([r for r, _ in client.calls], ["blueprint", "writer", "review", "writer", "review"])
        self.assertEqual(self.store.read()["active"]["chapter"], 2)
        self.assertTrue(self.store.status()["exports_current"])
        self.engine(client).run()
        self.assertEqual(len(client.calls), 5)

    def test_repair_gets_fresh_qa_and_old_delta_is_discarded(self):
        client = FixtureClient(repair=True)
        self.engine(client).run()
        roles = [r for r, _ in client.calls]
        self.assertEqual(roles, ["blueprint", "writer", "review", "repair", "review", "writer", "review"])
        self.assertEqual(self.store.read()["active"]["items"]["sample"]["quantity"], 1)
        first_path = [p for p, m in self.store.history() if m["kind"] == "chapter"][0]
        self.assertTrue((first_path / "chapter.txt").read_text().startswith("REPAIRED"))
        qa = json.loads((first_path / "qa.json").read_text())
        self.assertEqual(qa["draft_sha256"], digest((first_path / "chapter.txt").read_bytes()))

    def test_interruption_after_writer_reuses_checkpoint(self):
        client = FixtureClient(fail_review_once=True)
        with self.assertRaisesRegex(EngineError, "Simulated"):
            self.engine(client).run()
        self.assertEqual(self.store.read()["active"]["chapter"], 0)
        self.engine(client).run()
        self.assertEqual([r for r, _ in client.calls].count("writer"), 2)
        self.assertEqual(self.store.status()["phase"], "COMPLETED")

    def test_exhausted_gate_never_commits_and_resume_does_not_loop(self):
        client = FixtureClient(always_bad=True)
        with self.assertRaises(EngineError) as error:
            self.engine(client).run()
        self.assertEqual(error.exception.code, "QUALITY_GATE")
        self.assertEqual(self.store.read()["active"]["chapter"], 0)
        calls = len(client.calls)
        with self.assertRaises(EngineError):
            self.engine(client).run()
        self.assertEqual(len(client.calls), calls)
        healthy = FixtureClient()
        self.engine(healthy).run(retry_failed=True)
        self.assertTrue(all(attempt == 1 for _, attempt in healthy.calls))

    def test_length_and_paraphrased_evidence_never_spend_repair_budget(self):
        self.config["chapter_target"] = 4800
        atomic_write(self.store.config_path, dumps(self.config))

        class AdvisoryClient(FixtureClient):
            def call(self, role, context, attempt=0):
                value, metadata = super().call(role, context, attempt)
                if role == "review":
                    value["state_delta"]["thread_changes"][0]["evidence"] = "A paraphrased scene reference"
                return value, metadata

        client = AdvisoryClient()
        self.engine(client).run()
        self.assertEqual([r for r, _ in client.calls], ["blueprint", "writer", "review", "writer", "review"])
        path = [p for p, m in self.store.history() if m["kind"] == "chapter"][0]
        qa = json.loads((path / "qa.json").read_text())
        self.assertEqual(qa["effective_verdict"], "PASS")
        self.assertEqual(qa["repairs_used"], 0)
        self.assertEqual(qa["metrics"]["units"], 48)
        self.assertEqual(qa["metrics"]["target_units"], 4800)
        self.assertEqual((path / "chapter.txt").read_text(), draft(1)["text"])

    def test_bad_state_reference_corrects_review_without_rewriting_chapter(self):
        class DataCorrectionClient(FixtureClient):
            def call(self, role, context, attempt=0):
                value, metadata = super().call(role, context, attempt)
                if role == "review" and context["context"]["chapter"] == 1:
                    if not context.get("state_data_errors"):
                        value["state_delta"]["knowledge_additions"] = [
                            {"character_id": "tester", "fact_ids": ["missing"], "evidence": "Scene reference"}
                        ]
                return value, metadata

        client = DataCorrectionClient()
        self.engine(client).run()
        self.assertEqual(
            [r for r, _ in client.calls], ["blueprint", "writer", "review", "review", "writer", "review"]
        )
        path = [p for p, m in self.store.history() if m["kind"] == "chapter"][0]
        qa = json.loads((path / "qa.json").read_text())
        self.assertEqual(qa["review_corrections_used"], 1)
        self.assertEqual((path / "chapter.txt").read_text(), draft(1)["text"])

    def test_pause_cancels_before_commit(self):
        store = self.store
        base = FixtureClient()

        class PausingClient:
            def call(self, role, context, attempt=0):
                value = base.call(role, context, attempt)
                if role == "review":
                    atomic_write(store.root / "temp/STOP", "pause")
                return value

        with self.assertRaises(EngineError) as error:
            self.engine(PausingClient()).run()
        self.assertEqual(error.exception.code, "PAUSED")
        self.assertEqual(self.store.read()["active"]["chapter"], 0)
        self.engine().run()
        self.assertEqual(self.store.status()["phase"], "COMPLETED")

    def test_context_changes_cannot_reset_exhausted_repair_budget(self):
        client = FixtureClient(always_bad=True)
        with self.assertRaises(EngineError):
            self.engine(client).run()
        calls = len(client.calls)
        with patch("novel_engine.orchestrator.chapter_context", return_value={"updated_context": True}):
            with self.assertRaisesRegex(EngineError, "budget exhausted"):
                self.engine(client).run()
        self.assertEqual(len(client.calls), calls)

    def test_legacy_context_registry_order_is_not_a_semantic_change(self):
        original = {"chapter": 1, "identity_registry": [{"id": "z", "name": "Z"}, {"id": "a", "name": "A"}]}
        restored = deepcopy(original)
        restored["identity_registry"].reverse()
        self.assertTrue(equivalent_context(original, restored))
        restored["chapter"] = 2
        self.assertFalse(equivalent_context(original, restored))

    def test_initialization_does_not_overwrite(self):
        before = self.store.config_path.read_bytes()
        with self.assertRaises(EngineError):
            self.store.initialize(self.config, b"replacement")
        self.assertEqual(self.store.config_path.read_bytes(), before)

    def test_seed_bytes_preserved_and_tampering_detected(self):
        self.assertEqual((self.store.root / "seed.txt").read_bytes(), b"Technical fixture only.")
        atomic_write(self.store.root / "seed.txt", "changed")
        with self.assertRaises(EngineError) as error:
            self.store.read()
        self.assertEqual(error.exception.code, "CORRUPT")

    def test_config_change_after_foundation_is_detected(self):
        self.store.commit(foundation(blueprint(), self.config), None, "foundation")
        changed = self.config | {"custom_rules": "changed"}
        atomic_write(self.store.config_path, dumps(changed))
        with self.assertRaises(EngineError) as error:
            self.store.read()
        self.assertEqual(error.exception.code, "CORRUPT")

    def test_corrupt_revision_fails_before_new_calls(self):
        self.engine().run()
        last = self.store.history()[-1][0]
        atomic_write(last / "active_state.json", "{}")
        client = FixtureClient()
        with self.assertRaises(EngineError) as error:
            self.engine(client).run()
        self.assertEqual(error.exception.code, "CORRUPT")
        self.assertEqual(client.calls, [])

    def test_crash_before_pointer_leaves_old_revision_authoritative(self):
        state = foundation(blueprint(), self.config)
        parent = self.store.commit(state, None, "foundation")
        changed = deepcopy(state)
        changed["active"]["memory_summary"] = "Uncommitted change"

        def crash(stage):
            if stage == "revision_ready":
                raise OSError("simulated power loss")

        faulty = Store(self.store.root, fault=crash)
        with self.assertRaises(OSError):
            faulty.commit(changed, parent, "arc")
        self.assertEqual(self.store.pointer(), parent)
        self.assertEqual(self.store.read()["active"]["memory_summary"], "")
        self.engine().run()
        self.assertEqual(self.store.status()["phase"], "COMPLETED")

    def test_crash_after_pointer_can_rebuild_exports(self):
        state = foundation(blueprint(), self.config)
        self.store.commit(state, None, "foundation")
        parent = self.store.pointer()
        candidate = apply_delta(state, report(1), draft(1)["text"], 1, self.config)
        qa = {"draft_sha256": digest(draft(1)["text"]), "report": report(1), "gate_errors": []}

        def crash(stage):
            if stage == "pointer_switched":
                raise OSError("simulated export interruption")

        with self.assertRaises(OSError):
            Store(self.store.root, fault=crash).commit(candidate, parent, "chapter", draft(1)["text"], qa)
        self.assertEqual(self.store.read()["active"]["chapter"], 1)
        self.assertFalse(self.store.status()["exports_current"])
        self.store.export()
        self.assertEqual((self.store.root / "output/chapters/chapter_01.txt").read_text(), draft(1)["text"])
        client = FixtureClient()
        self.engine(client).run()
        self.assertEqual([r for r, _ in client.calls], ["writer", "review"])

    def test_projection_edits_do_not_change_canon(self):
        self.engine().run()
        atomic_write(self.store.root / "ssot/active_state.json", "{}")
        atomic_write(self.store.root / "output/full_novel_audio.txt", "tampered")
        self.assertEqual(self.store.read()["active"]["chapter"], 2)
        self.assertFalse(self.store.status()["exports_current"])
        self.store.export()
        self.assertTrue(self.store.status()["exports_current"])

    def test_stale_running_status_is_reported_as_interrupted(self):
        self.store.set_status("RUNNING", "Simulated terminated runner")
        self.assertEqual(self.store.status()["phase"], "INTERRUPTED")
        self.assertFalse(self.store.status()["runner_active"])

    def test_cross_process_lock_excludes_second_writer(self):
        code = (
            "from novel_engine.util import project_lock, EngineError; import sys\n"
            "try:\n with project_lock(sys.argv[1]): pass\n"
            "except EngineError as e:\n print(e.code); sys.exit(7)\n"
        )
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
        with project_lock(self.store.root):
            result = subprocess.run(
                [sys.executable, "-c", code, str(self.store.root)],
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertIn("PROJECT_BUSY", result.stdout)

    def test_unverified_commit_is_rejected(self):
        state = foundation(blueprint(), self.config)
        parent = self.store.commit(state, None, "foundation")
        qa = {"draft_sha256": "incorrect", "report": report(1), "gate_errors": []}
        with self.assertRaises(EngineError):
            self.store.commit(state, parent, "chapter", draft(1)["text"], qa)
        self.assertEqual(self.store.pointer(), parent)


class CanonTests(unittest.TestCase):
    def setUp(self):
        self.config = config()
        self.state = foundation(blueprint(), self.config)

    def test_evidence_wording_is_reviewed_by_agent(self):
        value = report(1)
        value["state_delta"]["thread_changes"][0]["evidence"] = "Absent evidence quotation"
        problems, candidate = assess(self.state, value, draft(1)["text"], 1, self.config)
        self.assertEqual(problems, [])
        self.assertEqual(candidate["active"]["chapter"], 1)

    def test_multiple_learning_events_for_same_character_are_merged(self):
        value = report(1)
        value["state_delta"]["new_facts"] = [
            {"id": "second_fact", "description": "Second fact", "evidence": "Scene reference"}
        ]
        value["state_delta"]["knowledge_additions"] = [
            {"character_id": "tester", "fact_ids": ["private_fact"], "evidence": "First scene"},
            {
                "character_id": "tester",
                "fact_ids": ["second_fact", "private_fact"],
                "evidence": "Second scene",
            },
        ]
        problems, candidate = assess(self.state, value, draft(1)["text"], 1, self.config)
        self.assertEqual(problems, [])
        self.assertEqual(candidate["active"]["knowledge"]["tester"], ["private_fact", "second_fact"])

    def test_audience_revelation_does_not_inform_character(self):
        value = report(1)
        value["state_delta"]["audience_additions"] = [
            {"fact_id": "private_fact", "evidence": "CHAPTER_1_EVIDENCE"}
        ]
        state = apply_delta(self.state, value, draft(1)["text"], 1, self.config)
        self.assertIn("private_fact", state["active"]["audience_known"])
        self.assertNotIn("private_fact", state["active"]["knowledge"]["tester"])

    def test_unknown_fact_reference_fails(self):
        value = report(1)
        value["state_delta"]["knowledge_additions"] = [
            {"character_id": "tester", "fact_ids": ["missing"], "evidence": "CHAPTER_1_EVIDENCE"}
        ]
        with self.assertRaises(EngineError):
            apply_delta(self.state, value, draft(1)["text"], 1, self.config)

    def test_major_issue_rejects_even_when_model_says_pass(self):
        value = report(1)
        value["issues"] = [
            {
                "severity": "major",
                "category": "voice",
                "description": "Indistinct voice",
                "evidence": "",
                "recommendation": "Differentiate speech",
            }
        ]
        problems, _ = assess(self.state, value, draft(1)["text"], 1, self.config)
        self.assertTrue(problems)

    def test_reviewer_decides_when_missing_closure_requires_repair(self):
        prior = apply_delta(self.state, report(1), draft(1)["text"], 1, self.config)
        value = report(2, final=False)
        value["verdict"] = "REPAIR_NEEDED"
        value["issues"] = [
            {
                "severity": "major",
                "category": "closure",
                "description": "Missing ending",
                "evidence": "Scene reference",
                "recommendation": "Resolve the central conflict",
            }
        ]
        problems, _ = assess(prior, value, draft(2)["text"], 2, self.config)
        self.assertTrue(any("Missing ending" in p for p in problems))

    def test_code_does_not_override_agent_semantic_judgment(self):
        self.state["active"]["characters"]["tester"]["alive"] = False
        value = report(1)
        change = deepcopy(self.state["active"]["characters"]["tester"])
        change.update(alive=True, evidence="CHAPTER_1_EVIDENCE")
        value["state_delta"]["character_changes"] = [change]
        value["opening_grounded"] = False
        value["scores"]["pacing"] = 2
        problems, candidate = assess(self.state, value, draft(1)["text"], 1, self.config)
        self.assertEqual(problems, [])
        self.assertTrue(candidate["active"]["characters"]["tester"]["alive"])

    def test_revival_can_follow_a_predeclared_world_rule(self):
        self.state["world"]["allows_resurrection"] = True
        self.state["active"]["characters"]["tester"]["alive"] = False
        value = report(1)
        change = deepcopy(self.state["active"]["characters"]["tester"])
        change.update(alive=True, evidence="CHAPTER_1_EVIDENCE")
        value["state_delta"]["character_changes"] = [change]
        candidate = apply_delta(self.state, value, draft(1)["text"], 1, self.config)
        self.assertTrue(candidate["active"]["characters"]["tester"]["alive"])

    def test_length_is_measured_without_rejecting_prose(self):
        text = "CHAPTER_1_EVIDENCE short text\n"
        problems, candidate = assess(self.state, report(1), text, 1, self.config)
        self.assertEqual(problems, [])
        self.assertIsNotNone(candidate)
        metrics = prose_metrics(text, self.config)
        self.assertEqual(metrics["units"], 3)
        self.assertEqual(metrics["length_policy"], "estimate_only")

    def test_duplicate_ids_fail(self):
        value = blueprint()
        value["characters"].append(deepcopy(value["characters"][0]))
        with self.assertRaisesRegex(EngineError, "Duplicate"):
            foundation(value, self.config)

    def test_rolling_plan_wording_is_not_a_code_gate(self):
        cfg = self.config | {"duration": "10h", "total_chapters": 40}
        plan = blueprint(40, rolling=True)
        state = foundation(plan, cfg)
        detailed = blueprint(40)["chapters"][:10]
        arc_plan(state, {"chapters": detailed}, 1, 10)
        detailed[0]["consequence"] = "Replace locked ending direction"
        candidate = arc_plan(state, {"chapters": detailed}, 1, 10)
        self.assertEqual(
            candidate["roadmap"]["chapters"]["1"]["consequence"], "Replace locked ending direction"
        )

    def test_shared_names_and_role_wording_do_not_break_blueprint(self):
        value = blueprint()
        character = deepcopy(value["characters"][0])
        character["id"] = "another_tester"
        value["characters"].append(character)
        value["characters"][0]["role"] = "main viewpoint"
        status = deepcopy(value["initial_state"]["characters"][0])
        status["character_id"] = "another_tester"
        value["initial_state"]["characters"].append(status)
        candidate = foundation(value, self.config)
        self.assertEqual(len(candidate["characters"]), 2)

    def test_schema_rejects_extra_keys_and_invalid_quantities(self):
        value = blueprint()
        value["unexpected"] = True
        with self.assertRaises(EngineError):
            validate("blueprint", value)
        value = report(1)
        value["state_delta"]["item_changes"] = [
            {"item_id": "sample", "owner_id": "tester", "quantity": -1, "evidence": "CHAPTER_1_EVIDENCE"}
        ]
        with self.assertRaises(EngineError):
            validate("review", value)

    def test_language_units_and_cleaning(self):
        self.assertEqual(count_units("một người thợ rèn", "vi"), 4)
        self.assertEqual(count_units("日本語 ABC 123", "ja"), 5)
        self.assertEqual(clean_prose("## Title\r\n\r\n**Text**"), "Title\n\nText\n")

    def test_all_schemas_are_valid_and_closed(self):
        from jsonschema import Draft202012Validator

        def walk(schema):
            if schema.get("type") == "object":
                self.assertFalse(schema["additionalProperties"])
                self.assertEqual(set(schema["required"]), set(schema["properties"]))
                for child in schema["properties"].values():
                    walk(child)
            if schema.get("type") == "array":
                walk(schema["items"])

        for schema in SCHEMAS.values():
            Draft202012Validator.check_schema(schema)
            walk(schema)


if __name__ == "__main__":
    unittest.main()
