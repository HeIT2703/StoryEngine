import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from novel_engine.response_contract import MARKER, parse, render
from novel_engine.util import EngineError


class ResponseContractTests(unittest.TestCase):
    def test_nested_schema_is_complete_and_data_suffix_is_unchanged(self):
        schema = {"type": "object", "properties": {"shots": {"type": "array", "items": {
            "type": "object", "properties": {"state": {"enum": ["unseen", "visible"]}},
            "required": ["state"], "additionalProperties": False}}}, "required": ["shots"]}
        data = '{"story":"literal frames is not an alias", "prose":"' + "truyện " * 10000 + '"}'
        prompt = render("SHARED\nROLE\nDATA_JSON:\n" + data, schema)
        self.assertEqual(json.JSONDecoder().raw_decode(prompt.split(MARKER, 1)[1])[0], schema)
        self.assertTrue(prompt.startswith("SHARED\nROLE"))
        self.assertEqual(prompt.split("\nDATA_JSON:\n", 1)[1], data)

    def test_only_outer_fence_changes_and_no_domain_fields_are_renamed(self):
        original = {"frames": [{"text": "Giữ ``` và dấu ; bên trong nguyên văn."}]}
        value, mode = parse("```json\n" + json.dumps(original, ensure_ascii=False) + "\n```")
        self.assertEqual(value, original)
        self.assertEqual(mode, "json_fence")
        self.assertNotIn("shots", value)

    def test_truncated_ambiguous_or_commentary_outputs_are_not_salvaged(self):
        for raw in ('{"shots": [', 'explanation\n{"shots": []}', '{} {}', '```json\n{}\n```\nextra'):
            with self.subTest(raw=raw), self.assertRaises(EngineError) as error:
                parse(raw)
            self.assertEqual(error.exception.code, "MODEL_OUTPUT")
