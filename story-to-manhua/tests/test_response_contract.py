"""Provider compatibility preserves strict data contracts and cache isolation."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from story_manhua.provider import CodexClient
from story_manhua.response_contract import MARKER, parse
from story_manhua.schemas import SCHEMAS
from story_manhua.util import EngineError


class ResponseContractTests(unittest.TestCase):
    def run_fixture(self, root, *, raw=None, model="model-a", provider="fixture", image=None):
        commands = self.commands
        class Process:
            returncode = 0
            def __init__(self, args, **kwargs):
                self.args = args
                commands.append(args)
            def communicate(self, input=None):
                embedded, _ = json.JSONDecoder().raw_decode(input.split(MARKER, 1)[1]) if MARKER in input else ({}, 0)
                self_schema = SCHEMAS["prompt_compose_visual"]
                text = raw if raw is not None else json.dumps({"prompt": "Keep all staging."} if embedded == self_schema else {"error": "schema missing"})
                Path(self.args[self.args.index("--output-last-message") + 1]).write_text(text, encoding="utf-8")
                return json.dumps({"type": "turn.completed", "usage": {"input_tokens": 13, "output_tokens": 7}}), ""
        settings = {"provider_id": provider, "provider": {}, "model": model, "effort": "high", "summary": "auto"}
        caps = {"binary": "codex", "version": "fixture", "disabled_features": []}
        with patch("story_manhua.provider.capabilities", return_value=caps), patch("story_manhua.provider.subprocess.Popen", Process):
            return CodexClient(root, settings, progress=lambda _: None).call("prompt_compose_visual", {"source": "fixed"}, images=[image] if image else [])

    def setUp(self):
        self.commands = []

    def test_schema_reaches_prompt_and_api_even_when_provider_only_reads_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            value, metadata = self.run_fixture(tmp)
            self.assertEqual(value, {"prompt": "Keep all staging."})
            self.assertIn("--output-schema", self.commands[0])
            self.assertEqual(metadata["response_contract_policy"], "explicit_json_contract_v3")

    def test_fence_is_retained_raw_and_validated_without_rewording(self):
        with tempfile.TemporaryDirectory() as tmp:
            value, metadata = self.run_fixture(tmp, raw='```json\n{"prompt":"Keep ; and ``` inside prose."}\n```')
            self.assertEqual(value["prompt"], "Keep ; and ``` inside prose.")
            self.assertEqual(metadata["response_parse_mode"], "json_fence")
            self.assertTrue(next(Path(tmp).rglob("response.raw.txt")).read_text().startswith("```json"))

    def test_bad_field_names_fail_with_original_and_usage_available_for_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(EngineError) as error:
                self.run_fixture(tmp, raw='{"frames":[]}')
            self.assertEqual(error.exception.code, "MODEL_SCHEMA")
            self.assertEqual(error.exception.previous_response, {"frames": []})
            record = json.loads(next((Path(tmp)/"attempts").glob("*.json")).read_text())
            self.assertEqual(record["usage"]["output_tokens"], 7)
            self.assertFalse(list(Path(tmp).rglob("metadata.json")))

    def test_exact_legacy_cache_reused_but_model_provider_and_reference_changes_are_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp)/"reference.png"
            image.write_bytes(b"reference-one")
            with patch("story_manhua.provider.render", side_effect=lambda prompt, schema, **kwargs: prompt):
                self.run_fixture(tmp, raw='{"prompt":"old genuine response"}', image=image)
            value, metadata = self.run_fixture(tmp, image=image)
            self.assertEqual(value["prompt"], "old genuine response")
            self.assertTrue(metadata["cache_hit"])
            self.assertEqual(len(self.commands), 1)
            self.run_fixture(tmp, model="model-b", image=image)
            self.run_fixture(tmp, provider="other-provider", image=image)
            image.write_bytes(b"reference-two")
            self.run_fixture(tmp, image=image)
            self.assertEqual(len(self.commands), 4)

    def test_incomplete_or_ambiguous_json_is_rejected_without_field_guessing(self):
        for raw in ('{"prompt":', '{} {}', 'commentary\n{"prompt":"text"}'):
            with self.subTest(raw=raw), self.assertRaises(EngineError):
                parse(raw)
