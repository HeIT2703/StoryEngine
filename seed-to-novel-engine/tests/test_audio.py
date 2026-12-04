"""Audio delivery preserves prose, agent authority, bounded edits and legacy checkpoints."""

import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixtures import config
from test_reader_quality import ReaderClient, reader_report

from novel_engine.audio import CHECKS, GUIDANCE, GUIDANCE_V1, LEGACY_POLICY, POLICY, with_audio_guidance
from novel_engine.config import count_units, make_config
from novel_engine.orchestrator import Engine
from novel_engine.storage import Store
from novel_engine.util import EngineError, digest


class AudioClient(ReaderClient):
    def call(self, role, context, attempt=0):
        if role != "audio_reader_review":
            return super().call(role, context, attempt)
        self.calls.append((role, attempt))
        self.contexts.append((role, deepcopy(context)))
        self.audits += 1
        report = reader_report(self.remain_major or (self.needs_edit and self.audits == 1))
        report["audio_experience"] = {
            "checks": {
                key: {
                    "assessment": "concern",
                    "observation": "Fixture diagnostic concern, not a rejection.",
                    "evidence": "Fixture scene reference.",
                }
                for key in CHECKS
            },
            "continuity_anchors": [
                {
                    "kind": "economy",
                    "subject": "Fixture benchmark",
                    "chapter": c["chapter"],
                    "claim": "Fixture source claim",
                    "evidence": "Fixture scene reference",
                }
                for c in context["chapters"]
            ],
        }
        if self.malformed:
            del report["audio_experience"]["checks"]["economic_scale"]
        return report, {"role": role, "fixture": True}


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="novel-audio-")
        self.addCleanup(self.temp.cleanup)

    def project(self, **changes):
        settings = config(editorial=True)
        settings.update(reader_quality_policy="reader_experience_v1", audio_policy=POLICY)
        settings.update(changes)
        store = Store(Path(self.temp.name) / "project")
        store.initialize(settings, b"Technical fixture only.")
        return store

    def run_engine(self, store, client):
        return Engine(store, client, progress=lambda _: None).run()

    def test_new_projects_pin_audio_without_changing_repair_or_duration_policy(self):
        for duration in ("30m", "1h", "3h", "10h"):
            settings = make_config(b"fixture", "vi", ["Family", "Healing"], duration)
            self.assertEqual(settings["audio_policy"], "audio_script_3part_v1")
            self.assertEqual(settings["max_repairs"], 2)
            self.assertEqual(settings["final_revision_budget"], 2)
            self.assertEqual(settings["length_policy"], "estimate_only")

    def test_v2_listening_guidance_is_selective_and_legacy_context_is_unchanged(self):
        self.assertEqual(len(GUIDANCE["checks"]), 7)
        self.assertIn("selectively", GUIDANCE["writing"])
        self.assertIn("never a quota", GUIDANCE["writing"])
        legacy = with_audio_guidance({}, {"audio_policy": LEGACY_POLICY})
        self.assertEqual(legacy["audio_production"], GUIDANCE_V1)
        legacy["audio_production"]["checks"].clear()
        self.assertEqual(len(GUIDANCE_V1["checks"]), 7)

    def test_v1_project_keeps_policy_and_exports_across_resume(self):
        store, client = self.project(audio_policy=LEGACY_POLICY), AudioClient()
        self.run_engine(store, client)
        stable = ("audio_manifest.json", "full_novel.txt", "full_novel_audio.txt", "narration_guide.md")
        before = {name: (store.root / "output" / name).read_bytes() for name in stable}
        calls = len(client.calls)
        self.run_engine(store, client)
        self.assertEqual(calls, len(client.calls))
        self.assertTrue(store.status()["exports_current"])
        self.assertEqual(before, {name: (store.root / "output" / name).read_bytes() for name in stable})
        for role, context in client.contexts:
            context = context["context"] if role == "review" else context
            self.assertEqual(context["audio_production"], GUIDANCE_V1)

    def test_guidance_reaches_all_creative_stages_without_extra_calls_or_diagnostic_gates(self):
        store, client = self.project(), AudioClient()
        status = self.run_engine(store, client)
        self.assertEqual(status["phase"], "COMPLETED")
        self.assertTrue(status["editorial_ready"])
        self.assertEqual(len(client.calls), 7)
        for role, context in client.contexts:
            if role == "review":
                context = context["context"]
            self.assertEqual(context["audio_production"]["policy"], POLICY)
        audit = store.editorial_review()
        self.assertEqual(audit["manuscript_sha256"], digest(store.manuscript()))
        self.assertTrue(
            all(c["assessment"] == "concern" for c in audit["report"]["audio_experience"]["checks"].values())
        )
        rendered = (store.root / "output/editorial_review.md").read_text(encoding="utf-8")
        self.assertIn("Thang kinh tế", rendered)
        count = len(client.calls)
        self.run_engine(store, client)
        self.assertEqual(len(client.calls), count)

    def test_spoken_chapters_manifest_and_source_have_separate_verified_hashes(self):
        store, client = self.project(), AudioClient()
        self.run_engine(store, client)
        root = store.root / "output"
        raw = store.manuscript()
        self.assertEqual((root / "full_novel.txt").read_text(encoding="utf-8"), raw)
        audio = (root / "full_novel_audio.txt").read_text(encoding="utf-8")
        self.assertTrue(audio.startswith("Chương 1. Test 1.\n\n"))
        self.assertIn("\n\nChương 2. Test 2.\n\n", audio)
        manifest = json.loads((root / "audio_manifest.json").read_text(encoding="utf-8"))
        self.assertFalse(manifest["effects_required"])
        self.assertFalse(manifest["tts_generated"])
        self.assertTrue(manifest["complete"])
        self.assertEqual(manifest["source_manuscript_sha256"], digest(raw))
        self.assertEqual(manifest["audio_text_sha256"], digest(audio))
        for entry, original in zip(manifest["chapters"], store.chapter_records(), strict=True):
            source = (root / entry["source_path"]).read_text(encoding="utf-8")
            spoken = (root / entry["audio_text_path"]).read_text(encoding="utf-8")
            self.assertEqual(source, original["text"])
            self.assertEqual(spoken, entry["spoken_heading"] + "\n\n" + source.rstrip() + "\n")
            self.assertEqual(entry["audio_text_sha256"], digest(spoken))
        metadata = json.loads((root / "export.json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["units"], count_units(audio, "vi"))
        self.assertEqual(metadata["source_units"], count_units(raw, "vi"))
        self.assertTrue(store.status()["exports_current"])

    def test_broken_audio_export_rebuilds_without_model_calls_or_canon_changes(self):
        store, client = self.project(), AudioClient()
        self.run_engine(store, client)
        pointer, calls = store.pointer(), len(client.calls)
        path = store.root / "output/audio/chapters/chapter_02.txt"
        path.write_text("Damaged derived export", encoding="utf-8")
        self.assertFalse(store.status()["exports_current"])
        status = self.run_engine(store, client)
        self.assertTrue(status["exports_current"])
        self.assertEqual(store.pointer(), pointer)
        self.assertEqual(len(client.calls), calls)

    def test_full_audio_review_receives_all_anchor_handoffs_despite_obsolete_cap(self):
        store = self.project(editorial_context_char_limit=1)
        client = AudioClient()
        client.long_text = True
        self.assertEqual(self.run_engine(store, client)["phase"], "COMPLETED")
        contexts = [c for r, c in client.contexts if r == "audio_reader_review"]
        self.assertEqual([c["mode"] for c in contexts], ["full"])
        self.assertEqual(
            [a["chapter"] for a in store.editorial_review()["report"]["audio_experience"]["continuity_anchors"]],
            [1, 2],
        )
        self.assertEqual(
            contexts[0]["chapters"],
            [{"chapter": r["chapter"], "text": r["text"]} for r in store.chapter_records()],
        )

    def test_two_final_rounds_keep_audio_evidence_and_deliver_remaining_findings(self):
        store = self.project(
            completion_policy="deliver_draft_v1",
            final_revision_budget=2,
            final_revision_scope="all_findings_v1",
        )
        client = AudioClient(needs_edit=True, remain_major=True)
        self.assertEqual(self.run_engine(store, client)["phase"], "COMPLETED_WITH_FINDINGS")
        self.assertEqual(store.final_revision_count(), 2)
        self.assertEqual(client.audits, 3)
        for role, context in client.contexts:
            if role == "manuscript_edit_plan":
                self.assertIn("audio_experience", context)
                self.assertEqual(context["audio_production"]["policy"], POLICY)
            elif role == "final_chapter_repair":
                self.assertEqual(context["context"]["audio_production"]["policy"], POLICY)
        self.assertTrue((store.root / "output/full_novel_audio.txt").is_file())
        count = len(client.calls)
        self.run_engine(store, client)
        self.assertEqual(len(client.calls), count)

    def test_malformed_audit_preserves_full_first_edition_and_does_not_forge_acceptance(self):
        store = self.project()
        with self.assertRaises(EngineError) as error:
            self.run_engine(store, AudioClient(malformed=True))
        self.assertEqual(error.exception.code, "MODEL_SCHEMA")
        self.assertEqual(store.read()["active"]["chapter"], 2)
        self.assertIsNone(store.editorial_review())
        self.assertTrue((store.root / "output/full_novel_audio.txt").is_file())
        self.assertTrue((store.root / "output/audio_manifest.json").is_file())

    def test_legacy_project_keeps_context_schema_and_plain_export(self):
        store = Store(Path(self.temp.name) / "project")
        settings = config(editorial=True)
        settings["reader_quality_policy"] = "reader_experience_v1"
        store.initialize(settings, b"Technical fixture only.")
        client = ReaderClient()
        self.assertEqual(self.run_engine(store, client)["phase"], "COMPLETED")
        self.assertNotIn("audio_reader_review", [r for r, _ in client.calls])
        for _, context in client.contexts:
            self.assertNotIn("audio_production", context.get("context", context))
        self.assertEqual(
            (store.root / "output/full_novel_audio.txt").read_text(encoding="utf-8"), store.manuscript()
        )
        self.assertFalse((store.root / "output/audio_manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
