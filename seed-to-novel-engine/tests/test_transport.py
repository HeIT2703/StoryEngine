"""Exercise real child processes; no provider calls and no fiction generation."""

import os
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from novel_engine.llm_client import CodexClient, classify_failure, read_settings, toml_value
from novel_engine.operations import Ledger
from novel_engine.util import EngineError

CHILD = r"""
import json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
prompt = sys.stdin.read()
secret = os.environ.get("TEST_NOVEL_SECRET", "")
if not os.environ.get("FIXTURE_SILENT"):
    print(secret, file=sys.stderr, flush=True)
    print(json.dumps({"type":"fixture", "secret": secret}), flush=True)
if os.environ.get("FIXTURE_DELAY"):
    time.sleep(float(os.environ["FIXTURE_DELAY"]))
if os.environ.get("FIXTURE_SLEEP"):
    time.sleep(30)
target = Path(args[args.index("--output-last-message") + 1])
value = json.loads(os.environ.get("FIXTURE_RESPONSE", '{"ok": true, "marker": "NOVEL_V3"}'))
if os.environ.get("FIXTURE_INVALID"):
    value = {"ok": True}
if os.environ.get("FIXTURE_REQUIRE_SCHEMA") and "RESPONSE_SCHEMA_JSON:\n" not in prompt:
    value = {"error": "Native schema was dropped by provider"}
raw = json.dumps(value)
if os.environ.get("FIXTURE_FENCE"):
    raw = "```json\n" + raw + "\n```"
if os.environ.get("FIXTURE_BAD_BYTES"):
    target.write_bytes(raw.encode("utf-8").replace(b"BADBYTE", b"\xc3"))
else:
    target.write_text(raw, encoding="utf-8")
if os.environ.get("FIXTURE_RECONNECT"):
    print(json.dumps({"type":"error", "message":"Reconnecting... 1/5 (stream disconnected)"}))
if os.environ.get("FIXTURE_AUTH_ERROR"):
    print(json.dumps({"type":"error", "message":"401 authentication failure"}))
if os.environ.get("FIXTURE_TOOL"):
    print(json.dumps({"type":"item.completed", "item":{"type":"command_execution"}}))
print(json.dumps({"type":"turn.completed", "usage":{"input_tokens":17,"output_tokens":8}}))
"""


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="novel-transport-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.child = self.root / "fake_codex.py"
        self.child.write_text(CHILD, encoding="utf-8")
        self.settings = {
            "provider_id": "fixture",
            "provider": {
                "name": "fixture",
                "base_url": "http://localhost:9999/v1",
                "env_key": "TEST_NOVEL_SECRET",
                "wire_api": "responses",
                "request_max_retries": 0,
                "stream_max_retries": 0,
            },
            "model": "keep-this-model",
            "effort": "xhigh",
            "summary": "none",
        }
        self.env = patch.dict(
            os.environ, {"TEST_NOVEL_SECRET": "fixture-secret-do-not-store", "CODEX_API_KEY": "unrelated-key"}
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.caps = patch(
            "novel_engine.llm_client.capabilities",
            return_value={
                "binary": "fixture-codex",
                "version": "codex-cli 0.166.0",
                "disabled_features": ["shell_tool", "hooks", "plugins", "multi_agent"],
            },
        )
        self.caps.start()
        self.addCleanup(self.caps.stop)
        self.processes, self.invocations = [], []
        real_popen = subprocess.Popen

        def start(args, **kwargs):
            if args[0] != "fixture-codex":
                return real_popen(args, **kwargs)
            self.invocations.append((args, kwargs))
            process = real_popen([sys.executable, str(self.child), *args[1:]], **kwargs)
            self.processes.append(process)
            return process

        self.popen = patch("novel_engine.llm_client.subprocess.Popen", side_effect=start)
        self.popen.start()
        self.addCleanup(self.popen.stop)

    def client(self, **kwargs):
        return CodexClient(self.root / "calls", self.settings, progress=lambda _: None, **kwargs)

    def test_cache_usage_and_credentials_are_not_persisted(self):
        client = self.client()
        value, metadata = client.call("smoke", {})
        self.assertEqual(value, {"ok": True, "marker": "NOVEL_V3"})
        self.assertEqual(metadata["usage"]["input_tokens"], 17)
        client.call("smoke", {})
        self.assertEqual(len(self.invocations), 1)
        for path in (self.root / "calls").rglob("*"):
            if path.is_file():
                self.assertNotIn("fixture-secret-do-not-store", path.read_text(encoding="utf-8"))

    def test_interruption_after_receipt_preserves_usage_and_reuses_response(self):
        from novel_engine.util import atomic_write

        client, ledger = self.client(), Ledger(self.root)
        ident = ledger.start("smoke", 0)

        def stop_after_journal(path, data):
            if path.name == "events.jsonl":
                raise OSError("simulated process interruption")
            atomic_write(path, data)

        with patch("novel_engine.llm_client.atomic_write", side_effect=stop_after_journal):
            with self.assertRaises(OSError):
                client.call("smoke", {}, ledger=ledger, dispatch_id=ident)
        self.assertEqual(ledger.reconcile(), 1)
        self.assertEqual(ledger.reconcile(), 0)
        new_id = ledger.start("smoke", 0)
        value, meta = client.call("smoke", {}, ledger=ledger, dispatch_id=new_id)
        ledger.finish(new_id, "success", meta)
        self.assertTrue(value["ok"])
        self.assertTrue(meta["cache_hit"])
        self.assertEqual(len(self.invocations), 1)
        self.assertEqual(ledger.read()["summary"]["input_tokens"], 17)
        self.assertEqual(ledger.read()["attempts"][0]["status"], "interrupted")

    def test_business_check_failure_does_not_create_reusable_success_cache(self):
        client = self.client()
        fail = True

        def accept(value, metadata):
            if fail:
                raise EngineError("MODEL_SCHEMA", "This response cites an unavailable paragraph")

        for _ in range(2):
            with self.assertRaises(EngineError):
                client.call("smoke", {}, accept=accept)
        self.assertEqual(len(self.invocations), 2)
        self.assertFalse(list((self.root / "calls").rglob("metadata.json")))
        fail = False
        self.assertTrue(client.call("smoke", {}, accept=accept)[1]["cache_hit"])
        self.assertEqual(len(self.invocations), 2)

    def test_child_isolation_and_selected_model_are_preserved(self):
        self.client().call("smoke", {})
        args, kwargs = self.invocations[0]
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", args)
        self.assertEqual(args[args.index("--sandbox") + 1], "read-only")
        self.assertEqual(args[args.index("--model") + 1], "keep-this-model")
        self.assertIn("--ignore-user-config", args)
        self.assertIn("--ignore-rules", args)
        self.assertNotIn("CODEX_API_KEY", kwargs["env"])
        self.assertNotEqual(kwargs["env"]["CODEX_HOME"], os.environ.get("CODEX_HOME"))
        self.assertNotEqual(kwargs["env"]["HOME"], os.environ.get("HOME"))
        self.assertFalse(Path(kwargs["env"]["CODEX_HOME"]).exists())

    def test_schema_failure_has_no_success_cache(self):
        with patch.dict(os.environ, {"FIXTURE_INVALID": "1"}):
            with self.assertRaises(EngineError) as error:
                self.client().call("smoke", {})
        self.assertEqual(error.exception.code, "MODEL_SCHEMA")
        self.assertEqual(list((self.root / "calls").rglob("metadata.json")), [])
        self.assertEqual(error.exception.previous_response, {"ok": True})
        self.assertTrue(next((self.root / "calls").rglob("response.raw.txt")).exists())

    def test_damaged_unicode_in_schema_valid_prose_cannot_enter_success_cache(self):
        client = self.client()
        for word, marker in (("kh\ufffd\ufffdng", "U+FFFD"), ("t\ud800n", "U+D800"), ("ch\x00ữ", "U+0000")):
            with self.subTest(word=word):
                value = {"title": "Chương một", "text": word}
                with patch.dict(os.environ, {"FIXTURE_RESPONSE": json.dumps(value)}), self.assertRaises(EngineError) as cm:
                    client.call("writer", {})
                self.assertEqual(cm.exception.code, "MODEL_OUTPUT")
                self.assertIn(marker + " at $.text", client.last_attempt["response_error"])
                self.assertEqual(hasattr(cm.exception, "previous_response"), marker != "U+D800")
        self.assertFalse(list((self.root / "calls").rglob("metadata.json")))
        fixed = {"title": "Chương một", "text": "Không. Hạnh giữ chìa khóa. 🍵"}
        with patch.dict(os.environ, {"FIXTURE_RESPONSE": json.dumps(fixed)}):
            self.assertEqual(client.call("writer", {})[0], fixed)
        self.assertTrue(client.call("writer", {})[1]["cache_hit"])

    def test_bad_utf8_bytes_are_distinguishable_from_literal_replacement_character(self):
        client = self.client()
        value = {"title": "Chapter", "text": "BADBYTE"}
        with patch.dict(os.environ, {"FIXTURE_RESPONSE": json.dumps(value), "FIXTURE_BAD_BYTES": "1"}):
            with self.assertRaises(EngineError) as error:
                client.call("writer", {})
        self.assertEqual(str(error.exception), "Final message is not valid UTF-8")
        trace = client.root / client.last_attempt["trace_path"] / "response.raw.txt"
        self.assertIn(r"\xc3", trace.read_text(encoding="utf-8"))

    def test_older_checksummed_but_damaged_cache_is_refreshed(self):
        from novel_engine.util import digest, dumps

        client = self.client()
        clean = {"title": "Chương hai", "text": "Thương Nguyệt không trả lời ngay."}
        with patch.dict(os.environ, {"FIXTURE_RESPONSE": json.dumps(clean)}):
            _, meta = client.call("writer", {})
            directory = client.root / meta["request_sha256"]
            (client.root / meta["trace_path"] / "received.json").unlink()
            outcome = dumps({**clean, "text": "Thương Nguyệt kh\ufffd\ufffdng trả lời ngay."})
            (directory / "response.json").write_bytes(outcome.encode("utf-8"))
            (directory / "metadata.json").write_bytes(dumps({**meta, "response_sha256": digest(outcome)}).encode("utf-8"))
            result, receipt = client.call("writer", {})
        self.assertEqual(result, clean)
        self.assertFalse(receipt["cache_hit"])
        self.assertEqual(len(self.invocations), 2)

    def test_dynamic_reference_schema_accepts_plain_child_output_and_reuses_cache(self):
        import json

        context = {
            "reference_issues": {"R01": {"catalog": "fact", "related_sources": ["E01"], "may_remove": False}},
            "choices": {"fact": {"C01": {"id": "fact_id", "source": "E02"}}},
        }
        decisions = {"decisions": {"R01": {"choice": "C01", "evidence": "E02", "reason": "Matching source."}}}
        self.settings["call_policy"] = "micro_scene_v1"
        client = self.client()
        with patch.dict(os.environ, {"FIXTURE_RESPONSE": json.dumps(decisions)}):
            value, metadata = client.call("plan_reference_patch_v2", context)
        self.assertEqual(value, decisions)
        self.assertFalse(metadata["cache_hit"])
        self.assertEqual(metadata["usage"]["input_tokens"], 17)
        self.assertTrue(client.call("plan_reference_patch_v2", context)[1]["cache_hit"])
        self.assertEqual(len(self.invocations), 1)

    def test_scoped_child_output_still_requires_a_result_or_a_missing_source_reason(self):
        import json

        from novel_engine.source_memory import POLICY

        client = self.client()
        context = {"source_memory_contract": POLICY}
        with patch.dict(os.environ, {"FIXTURE_RESPONSE": json.dumps({"result": None, "missing_source": ""})}):
            with self.assertRaises(EngineError) as error:
                client.call("smoke", context)
        self.assertEqual(error.exception.code, "MODEL_SCHEMA")
        self.assertFalse(list((self.root / "calls").rglob("metadata.json")))
        wrapped = {"result": None, "missing_source": "Need the full passage."}
        with patch.dict(os.environ, {"FIXTURE_RESPONSE": json.dumps(wrapped)}):
            value, metadata = client.call("smoke", context)
        self.assertEqual(value, {})
        self.assertEqual(metadata["missing_source"], wrapped["missing_source"])

    def test_provider_without_native_schema_sees_explicit_contract(self):
        import json

        from novel_engine.schemas import SCHEMAS
        with patch.dict(os.environ, {"FIXTURE_REQUIRE_SCHEMA": "1"}):
            value, metadata = self.client().call("smoke", {"story": "do not rename this data"})
        self.assertTrue(value["ok"])
        self.assertIn("--output-schema", self.invocations[0][0])
        request = json.loads(next((self.root / "calls").rglob("request.json")).read_text(encoding="utf-8"))
        schema, _ = json.JSONDecoder().raw_decode(request["prompt"].split("RESPONSE_SCHEMA_JSON:\n", 1)[1])
        self.assertEqual(schema, SCHEMAS["smoke"])
        self.assertEqual(metadata["response_contract_policy"], "explicit_json_contract_v1")

    def test_fenced_json_is_losslessly_read_and_original_retained(self):
        with patch.dict(os.environ, {"FIXTURE_FENCE": "1"}):
            value, metadata = self.client().call("smoke", {})
        self.assertTrue(value["ok"])
        self.assertEqual(metadata["response_parse_mode"], "json_fence")
        raw = next((self.root / "calls").rglob("response.raw.txt")).read_text(encoding="utf-8")
        self.assertTrue(raw.startswith("```json"))

    def test_legacy_cache_revalidates_without_repeating_model_or_crossing_provider(self):
        with patch("novel_engine.llm_client.render", side_effect=lambda prompt, schema: prompt):
            self.client().call("smoke", {"source": "A"})
        _, metadata = self.client().call("smoke", {"source": "A"})
        self.assertTrue(metadata["legacy_contract_cache"])
        self.assertEqual(len(self.invocations), 1)
        self.settings["provider_id"] = "another-provider"
        self.client().call("smoke", {"source": "A"})
        self.client().call("smoke", {"source": "B"})
        self.assertEqual(len(self.invocations), 3)

    def test_completed_reconnect_is_accepted_but_auth_error_is_not(self):
        with patch.dict(os.environ, {"FIXTURE_RECONNECT": "1"}):
            _, metadata = self.client().call("smoke", {})
        self.assertEqual(metadata["codex_reported_stream_reconnects"], 1)
        with patch.dict(os.environ, {"FIXTURE_AUTH_ERROR": "1"}):
            with self.assertRaises(EngineError) as error:
                self.client().call("smoke", {"new": "task"})
        self.assertEqual(error.exception.code, "UPSTREAM_AUTH")

    def test_retry_preserves_both_traces_for_the_same_request(self):
        client = self.client()
        with patch.dict(os.environ, {"FIXTURE_INVALID": "1"}):
            with self.assertRaises(EngineError):
                client.call("smoke", {})
        failed = client.last_attempt
        with patch.dict(os.environ, {"FIXTURE_RECONNECT": "1"}):
            _, completed = client.call("smoke", {})
        self.assertEqual(failed["request_sha256"], completed["request_sha256"])
        self.assertNotEqual(failed["trace_path"], completed["trace_path"])
        self.assertIn("required", failed["response_error"])
        f = self.root / "calls" / failed["trace_path"] / "response.raw.txt"
        c = self.root / "calls" / completed["trace_path"] / "response.raw.txt"
        self.assertNotEqual(f.read_bytes(), c.read_bytes())
        self.assertEqual(completed["codex_reported_stream_reconnects"], 1)

    def test_cache_tamper_does_not_trigger_a_replacement_model_call(self):
        client = self.client()
        client.call("smoke", {})
        response = next((self.root / "calls").rglob("response.json"))
        response.write_text('{"ok":false,"marker":"NOVEL_V3"}', encoding="utf-8")
        with self.assertRaises(EngineError) as error:
            client.call("smoke", {})
        self.assertEqual(error.exception.code, "CALL_CACHE")
        self.assertEqual(len(self.invocations), 1)

    def test_silent_model_can_finish_beyond_former_idle_and_total_deadlines(self):
        real_clock = time.monotonic
        accelerated_clock = SimpleNamespace(monotonic=lambda: real_clock() * 100_000)
        for micro in (False, True):
            with self.subTest(micro=micro):
                if micro:
                    self.settings["call_policy"] = "micro_scene_v1"
                with patch.dict(os.environ, {"FIXTURE_SILENT": "1", "FIXTURE_DELAY": "0.6"}), patch(
                    "novel_engine.llm_client.time", accelerated_clock
                ):
                    value, metadata = self.client().call("smoke", {})
                self.assertEqual(value, {"ok": True, "marker": "NOVEL_V3"})
                self.assertGreater(metadata["elapsed_seconds"], 900)
                self.assertEqual(metadata["model_wait_policy"], "no_plugin_deadline")
                self.assertEqual(self.processes[-1].returncode, 0)
        self.assertEqual(len(self.processes), 2)

    def test_pause_terminates_active_child(self):
        import time

        started = time.monotonic()
        with patch.dict(os.environ, {"FIXTURE_SLEEP": "1"}):
            with self.assertRaises(EngineError) as error:
                self.client(cancel=lambda: time.monotonic() - started > 0.2).call("smoke", {})
        self.assertEqual(error.exception.code, "PAUSED")
        self.assertIsNotNone(self.processes[0].poll())

    def test_unexpected_tool_use_is_rejected(self):
        with patch.dict(os.environ, {"FIXTURE_TOOL": "1"}):
            with self.assertRaises(EngineError) as error:
                self.client().call("smoke", {})
        self.assertEqual(error.exception.code, "CHILD_TOOL_USE")


class SettingsTests(unittest.TestCase):
    def test_provider_settings_are_whitelisted_and_model_is_not_substituted(self):
        with tempfile.TemporaryDirectory() as temp:
            Path(temp, "config.toml").write_text(
                """model="exact-model"
model_provider="fixture"
model_reasoning_effort="xhigh"
[model_providers.fixture]
name="Fixture"
base_url="http://localhost:9999/v1"
env_key="TEST_NOVEL_SECRET"
wire_api="responses"
requires_openai_auth=false
[mcp_servers.unrelated]
command="do-not-inherit"
""",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"CODEX_HOME": temp}):
                settings = read_settings()
            self.assertEqual(settings["model"], "exact-model")
            self.assertEqual(settings["effort"], "xhigh")
            self.assertNotIn("mcp_servers", settings)
            self.assertEqual(settings["provider"]["request_max_retries"], 0)

    def test_output_token_limit_is_classified_separately(self):
        code, message = classify_failure("Incomplete response returned, reason: max_output_tokens")
        self.assertEqual(code, "MODEL_OUTPUT_LIMIT")
        self.assertIn("output-token limit", message)

    def test_provider_timeout_notice_is_not_mislabeled_as_http_524(self):
        code, message = classify_failure(
            "stream disconnected before completion: Dịch vụ AI phản hồi quá thời gian. Vui lòng thử lại sau."
        )
        self.assertEqual(code, "UPSTREAM_TIMEOUT")
        self.assertNotIn("524", message)

    def test_toml_serialization_is_data_not_shell_escaping(self):
        import tomllib

        value = {"name": 'quote " and ` and $(not-a-command)', "flag": False, "count": 0}
        self.assertEqual(tomllib.loads("provider=" + toml_value(value))["provider"], value)


if __name__ == "__main__":
    unittest.main()
