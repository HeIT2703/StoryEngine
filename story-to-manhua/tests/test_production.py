"""Continuity, source-linked timing, recovery and attempt accounting; no paid calls."""

import asyncio
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import test_workflow as fixtures
from test_workflow import Images, Model, bible, shot

from story_manhua.continuity import memory_after
from story_manhua.engine import Engine, save, source_units, validate_board
from story_manhua.reporting import usage_report
from story_manhua.timing import import_timing, timeline, validate_timing
from story_manhua.util import EngineError, atomic_write, digest, dumps


class ProductionTests(unittest.TestCase):
    setUp = fixtures.WorkflowTests.setUp
    run_engine = fixtures.WorkflowTests.run_engine
    output = fixtures.WorkflowTests.output

    def test_timeline_memory_survives_flashback_and_reaches_next_batch(self):
        class Stateful(Model):
            def call(inner, role, context, attempt=0, images=()):
                if role != "storyboard":
                    return super().call(role, context, attempt, images)
                inner.calls.append((role, deepcopy(context), list(images)))
                n = context["source_units"][0]["id"]
                current = shot(n)
                if n == 1:
                    memory = shot(n)
                    memory["timeline_id"] = "old_memory"
                    memory["continuity_updates"][0]["state"] = "Bowl resting on a shelf"
                    return {"shots": [current, memory]}, {"fixture": True}
                current["continuity_updates"] = []
                return {"shots": [current]}, {"fixture": True}
        config, _, state = self.project.read()
        config["batch_units"] = 1
        save(self.project.root / "project.json", config)
        state["config_sha256"] = digest(dumps(config))
        self.project.write(state)
        model = Stateful()
        self.run_engine(model)
        second_batch = [c for r, c, _ in model.calls if r == "storyboard"][1]
        self.assertEqual(second_batch["continuity_state"]["present"]["entities"]["prop:bowl"]["state"], "Held by the herbalist")
        self.assertEqual(second_batch["continuity_state"]["old_memory"]["entities"]["prop:bowl"]["state"], "Bowl resting on a shelf")
        scene = [c for r, c, _ in model.calls if r == "prompt_compose" and c["purpose"] == "scene"][-1]
        self.assertEqual(scene["target_visual"]["continuity_state"]["entities"]["prop:bowl"]["state"], "Held by the herbalist")
        self.assertIn("identity_anchor", scene["target_visual"]["locked_cast_and_reference_order"][0])

    def test_invalid_continuity_ids_are_structural_errors(self):
        current = shot(1)
        current["continuity_updates"][0]["entity_id"] = "unknown_prop"
        with self.assertRaises(EngineError):
            validate_board([current], source_units("One."), bible())
        current = shot(1)
        current["continuity_updates"][0]["source_unit"] = 2
        with self.assertRaises(EngineError):
            validate_board([current], source_units("One."), bible())
        self.assertEqual(memory_after([]), {})

    def test_timeout_and_provider_failure_are_not_retried_but_format_can_recover(self):
        class Failure(Model):
            def __init__(inner, code):
                super().__init__()
                inner.code = code
            def call(inner, *args, **kwargs):
                inner.calls.append(args)
                raise EngineError(inner.code, "Fixture failure")
        for code, expected in (("MODEL_TIMEOUT", 1), ("MODEL_FAILED", 1), ("MODEL_OUTPUT_LIMIT", 1), ("MODEL_SCHEMA", 3)):
            model = Failure(code)
            engine = Engine(self.project, self.images, model)
            engine.config = {}
            with self.assertRaises(EngineError):
                asyncio.run(engine.chat("prompt_compose", {}))
            self.assertEqual(len(model.calls), expected)

    def test_lost_image_response_is_recovered_without_any_second_generation(self):
        class Recoverable(Images):
            def __init__(inner):
                super().__init__()
                inner.saved, inner.lookups = {}, []
            async def capabilities(inner):
                return {**await super().capabilities(), "request_id_parameter": True, "request_recovery": True}
            async def generate(inner, prompt, width, height, seed, reference_ids, request_id=None):
                result = await super().generate(prompt, width, height, seed, reference_ids, request_id)
                inner.saved[request_id] = result
                if len(inner.calls) == 3:
                    raise EngineError("MCP_TRANSPORT", "Response lost after saved PNG")
                return result
            async def recover(inner, request_id, width, height, reference_ids=()):
                inner.lookups.append(request_id)
                return inner.saved.get(request_id)
        self.images = Recoverable()
        model = Model()
        self.assertEqual(self.run_engine(model)["phase"], "COMPLETED_UNREVIEWED")
        self.assertEqual(self.output()["shots_generated"], 3)
        before = len(model.calls), len(self.images.calls)
        self.assertEqual(self.run_engine(model)["phase"], "COMPLETED_UNREVIEWED")
        self.assertEqual((len(model.calls), len(self.images.calls)), before)
        self.assertEqual(len(self.images.lookups), 1)
        self.assertEqual(self.output()["shots_generated"], 3)

    def test_subtitle_alignment_and_export_preserve_one_continuous_audio_track(self):
        self.run_engine(Model())
        _, source, _ = self.project.read()
        units = source_units(source)
        srt = self.project.root / "spoken.srt"
        srt.write_text("1\n00:00:01,000 --> 00:00:05,000\nHe lifts the bowl.\n\n2\n00:00:06,000 --> 00:00:08,000\nMother speaks.\n", encoding="utf-8")
        timing = import_timing(srt, units, digest(source))
        timing["duration_seconds"] = 9
        save(self.project.root / "audio_timing.json", timing)
        before = len(self.images.calls)
        self.run_engine(Model())
        output = self.output()
        self.assertEqual(output["timing_policy"], "audio_cues_source_aligned")
        self.assertEqual(len(self.images.calls), before)
        self.assertAlmostEqual(sum(c["duration_seconds"] for c in output["clips"]), 9)
        self.assertTrue(any(c["kind"] == "hold" for c in output["clips"]))
        self.assertTrue(all(not c["narration_repeated"] for c in output["clips"]))
        self.assertIsNone(output["frames"][0]["duration_seconds_estimate"])
        srt.write_text(srt.read_text().replace("bowl", "sword"), encoding="utf-8")
        with self.assertRaises(EngineError):
            import_timing(srt, units, digest(source))

    def test_overlapping_shot_spans_form_ordered_clips_with_weighted_duration(self):
        units = source_units("One. Two.")
        first, second, third = shot(1, 2), shot(1), shot(2)
        first["duration_weight"] = 3
        audio = validate_timing({"source_sha256": "fixture", "duration_seconds": 8,
            "units": [{"source_unit": 1, "start_seconds": 0, "end_seconds": 4},
                      {"source_unit": 2, "start_seconds": 4, "end_seconds": 8}]}, units, "fixture")
        clips = timeline(units, [first, second, third], 160, audio)
        self.assertEqual([c["shot"] for c in clips], [1, 2, 1, 3])
        self.assertEqual([c["duration_seconds"] for c in clips], [3, 1, 3, 1])
        self.assertEqual([c["start_seconds"] for c in clips], [0, 3, 4, 7])
        invalid = deepcopy(audio)
        invalid["units"][1]["start_seconds"] = 2
        with self.assertRaises(EngineError):
            validate_timing(invalid, units, "fixture")

    def test_usage_counts_failed_attempts_and_cache_hits_without_double_billing(self):
        root = self.project.root
        records = [
            {"request_sha256": "ok", "status": "succeeded", "dispatched": True, "elapsed_seconds": 3,
             "usage": {"input_tokens": 12, "cached_input_tokens": 4, "output_tokens": 8}},
            {"request_sha256": "ok", "status": "cache_hit", "dispatched": False, "elapsed_seconds": 1, "usage": None},
            {"request_sha256": "bad", "status": "failed", "dispatched": True, "elapsed_seconds": 125, "usage": None},
        ]
        for i, record in enumerate(records):
            atomic_write(root / f"calls/attempts/{i}.json", dumps(record))
        atomic_write(root / "calls/ok/metadata.json", dumps(records[0]))
        usage = usage_report(root, {})
        self.assertEqual(usage["codex_dispatched_attempts"], 2)
        self.assertEqual(usage["cached_response_reuses"], 1)
        self.assertEqual(usage["failed_or_interrupted_attempts"], 1)
        self.assertEqual(usage["attempts_with_unknown_usage"], 1)
        self.assertEqual(usage["usage"]["total_tokens"], 20)
        self.assertEqual(usage["elapsed_model_seconds"], 128)
        self.assertFalse(usage["usage_complete"])
        self.assertIsNone(usage["http_transaction_count"])


