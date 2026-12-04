"""Image attachments and input hashes reach isolated Codex; no real API calls."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from test_workflow import review

from story_manhua.provider import CodexClient, read_settings
from story_manhua.util import dumps


class ProviderTests(unittest.TestCase):
    def test_live_child_events_and_auth_use_effective_route(self):
        with tempfile.TemporaryDirectory(prefix="visual-live-events-") as tmp:
            settings = {"provider_id": "fixture", "provider": {"env_key": "UNUSED_BASE_KEY"},
                        "model": "fixture", "effort": "", "summary": "none"}
            resolved = {**settings, "provider_id": "selected", "provider": {"env_key": "SELECTED_KEY"}}
            caps = {"binary": "codex", "version": "fixture", "disabled_features": []}
            popen = subprocess.Popen
            script = """import sys, time
from pathlib import Path
sys.stdin.read()
print('{"type":"turn.started"}', flush=True)
time.sleep(0.55)
print('{"type":"item.completed","item":{"type":"agent_message","text":"result"}}', flush=True)
Path(sys.argv[1]).write_text(sys.argv[2], encoding='utf-8')
print('{"type":"turn.completed","usage":{"input_tokens":40,"output_tokens":20}}', flush=True)
"""

            def start(args, **kwargs):
                output = args[args.index("--output-last-message") + 1]
                return popen([sys.executable, "-c", script, output, dumps(review())], **kwargs)

            with (patch("story_manhua.provider.capabilities", return_value=caps),
                  patch("story_manhua.model_routing.request_settings", return_value=resolved),
                  patch("story_manhua.provider.subprocess.Popen", side_effect=start),
                  patch.dict(os.environ, {"SELECTED_KEY": "fixture-only"})):
                result, metadata = CodexClient(tmp, settings).call("scene_review", {})
            receipt = json.loads((Path(tmp) / "attempts" / (metadata["dispatch_attempt_id"] + ".json")).read_text())
            self.assertEqual(result, review())
            self.assertEqual(receipt["provider"], "selected")
            self.assertEqual(receipt["last_cli_event"], "turn.completed")
            self.assertLess(receipt["first_cli_event_seconds"], receipt["first_cli_visible_model_output_seconds"])

    def test_completed_stream_may_have_reconnecting_progress_events(self):
        with tempfile.TemporaryDirectory(prefix="visual-retry-reconnected-") as tmp:
            class Process:
                returncode = 0
                def __init__(self, args, **kwargs):
                    self.args = args
                def communicate(self, input=None):
                    Path(self.args[self.args.index("--output-last-message") + 1]).write_text(dumps(review()), encoding="utf-8")
                    events = [
                        {"type": "error", "message": "Reconnecting... 1/5 (stream disconnected before completion)"},
                        {"type": "turn.completed", "usage": {"input_tokens": 40, "output_tokens": 20}},
                    ]
                    return "\n".join(json.dumps(e) for e in events), ""
            settings = {"provider_id": "fixture", "provider": {}, "model": "fixture", "effort": "", "summary": "none"}
            caps = {"binary": "codex", "version": "fixture", "disabled_features": []}
            with patch("story_manhua.provider.capabilities", return_value=caps), patch("story_manhua.provider.subprocess.Popen", Process):
                result, metadata = CodexClient(tmp, settings).call("scene_review", {})
            self.assertEqual(result, review())
            self.assertEqual(metadata["usage"], {"input_tokens": 40, "output_tokens": 20})
            self.assertEqual(metadata["codex_reported_stream_reconnects"], 1)

    def test_reconnect_without_later_completion_is_not_accepted(self):
        with tempfile.TemporaryDirectory(prefix="visual-retry-incomplete-") as tmp:
            class Process:
                returncode = 0
                def __init__(self, args, **kwargs):
                    self.args = args
                def communicate(self, input=None):
                    Path(self.args[self.args.index("--output-last-message") + 1]).write_text(dumps(review()), encoding="utf-8")
                    return json.dumps({"type": "error", "message": "Reconnecting... 1/5 (stream disconnected)"}), ""
            settings = {"provider_id": "fixture", "provider": {}, "model": "fixture", "effort": "", "summary": "none"}
            caps = {"binary": "codex", "version": "fixture", "disabled_features": []}
            with patch("story_manhua.provider.capabilities", return_value=caps), patch("story_manhua.provider.subprocess.Popen", Process):
                from story_manhua.util import EngineError
                with self.assertRaises(EngineError):
                    CodexClient(tmp, settings).call("scene_review", {})
            record = json.loads(next((Path(tmp)/"attempts").glob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual(record["codex_reported_stream_reconnects"], 1)
            self.assertEqual(record["status"], "failed")

    def test_non_reconnect_error_is_not_hidden_by_completion(self):
        with tempfile.TemporaryDirectory(prefix="visual-retry-terminal-") as tmp:
            class Process:
                returncode = 0
                def __init__(self, args, **kwargs):
                    self.args = args
                def communicate(self, input=None):
                    Path(self.args[self.args.index("--output-last-message") + 1]).write_text(dumps(review()), encoding="utf-8")
                    events = [{"type": "error", "message": "401 authentication failure"},
                              {"type": "turn.completed", "usage": {"input_tokens": 1, "output_tokens": 1}}]
                    return "\n".join(json.dumps(e) for e in events), ""
            settings = {"provider_id": "fixture", "provider": {}, "model": "fixture", "effort": "", "summary": "none"}
            caps = {"binary": "codex", "version": "fixture", "disabled_features": []}
            with patch("story_manhua.provider.capabilities", return_value=caps), patch("story_manhua.provider.subprocess.Popen", Process):
                from story_manhua.util import EngineError
                with self.assertRaises(EngineError) as error:
                    CodexClient(tmp, settings).call("scene_review", {})
            self.assertEqual(error.exception.code, "UPSTREAM_AUTH")

    def test_default_retry_counts_for_new_project(self):
        with tempfile.TemporaryDirectory(prefix="visual-retry-config-") as tmp:
            Path(tmp, "config.toml").write_text(
                'model_provider = "fixture"\nmodel = "model-x"\n'
                '[model_providers.fixture]\nbase_url = "http://localhost:8317/v1"\n'
                'env_key = "VISUAL_FIXTURE_KEY"\nwire_api = "responses"\n', encoding="utf-8")
            with patch.dict(os.environ, {"CODEX_HOME": tmp}):
                settings = read_settings()
            self.assertEqual(settings["provider"]["request_max_retries"], 5)
            self.assertEqual(settings["provider"]["stream_max_retries"], 5)

    def test_retry_change_reuses_only_an_exact_verified_zero_retry_cache(self):
        with tempfile.TemporaryDirectory(prefix="visual-retry-cache-") as tmp:
            commands = []

            class Process:
                returncode = 0
                def __init__(self, args, **kwargs):
                    self.args = args
                    commands.append(args)
                def communicate(self, input=None):
                    Path(self.args[self.args.index("--output-last-message") + 1]).write_text(dumps(review()), encoding="utf-8")
                    return json.dumps({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 2}}), ""

            provider = {"base_url": "http://localhost/v1", "request_max_retries": 0, "stream_max_retries": 0}
            old = {"provider_id": "fixture", "provider": provider, "model": "model-a", "effort": "", "summary": "none"}
            new = {**old, "provider": {**provider, "request_max_retries": 5, "stream_max_retries": 5}}
            caps = {"binary": "codex", "version": "0.166.0", "disabled_features": []}
            with patch("story_manhua.provider.capabilities", return_value=caps), patch("story_manhua.provider.subprocess.Popen", Process):
                root = Path(tmp)
                CodexClient(root, old).call("scene_review", {"source": "A"})
                CodexClient(root, new).call("scene_review", {"source": "A"})
                self.assertEqual(len(commands), 1)
                CodexClient(root, {**new, "model": "model-b"}).call("scene_review", {"source": "A"})
                CodexClient(root, new).call("scene_review", {"source": "B"})
            self.assertEqual(len(commands), 3)
            command_text = " ".join(commands[-1])
            self.assertIn('"request_max_retries" = 5', command_text)
            self.assertIn('"stream_max_retries" = 5', command_text)
            attempts = [json.loads(p.read_text(encoding="utf-8")) for p in (root / "attempts").glob("*.json")]
            self.assertEqual(sum(a["status"] == "cache_hit" for a in attempts), 1)
            self.assertEqual(sum(a["dispatched"] for a in attempts), 3)

    def test_actual_image_arguments_isolation_and_hash_sensitive_cache(self):
        with tempfile.TemporaryDirectory(prefix="manhua-transport-") as tmp:
            root = Path(tmp)
            image = root / "candidate.png"
            image.write_bytes(b"synthetic-image-input-one")
            commands = []

            class Process:
                returncode = 0

                def __init__(self, args, **kwargs):
                    commands.append((args, kwargs))
                    self.args = args

                def communicate(self, input=None):
                    output = Path(self.args[self.args.index("--output-last-message") + 1])
                    output.write_text(dumps(review()), encoding="utf-8")
                    event = {"type": "turn.completed", "usage": {"input_tokens": 12, "output_tokens": 8}}
                    return json.dumps(event), ""

            settings = {
                "provider_id": "fixture",
                "provider": {"env_key": "MANHUA_TEST_KEY", "base_url": "http://localhost/v1"},
                "model": "fixture-model",
                "effort": "xhigh",
                "summary": "none",
            }
            caps = {
                "binary": "codex",
                "version": "codex-cli 0.166.0",
                "disabled_features": ["shell_tool", "plugins", "hooks", "multi_agent"],
            }
            with (
                patch("story_manhua.provider.capabilities", return_value=caps),
                patch("story_manhua.provider.subprocess.Popen", Process),
                patch.dict(os.environ, {"MANHUA_TEST_KEY": "synthetic-test-key"}),
            ):
                client = CodexClient(root / "calls", settings)
                client.call("scene_review", {"fixture": True}, images=[image])
                client.call("scene_review", {"fixture": True}, images=[image])
                self.assertEqual(len(commands), 1)
                image.write_bytes(b"synthetic-image-input-two")
                client.call("scene_review", {"fixture": True}, images=[image])
            self.assertEqual(len(commands), 2)
            args, kwargs = commands[0]
            self.assertIn("--image", args)
            self.assertEqual(args[args.index("--image") + 1], str(image.resolve()))
            self.assertIn("--ignore-user-config", args)
            self.assertIn("--ignore-rules", args)
            self.assertIn("--ephemeral", args)
            self.assertEqual(kwargs["env"]["NOVEL_ENGINE_CHILD"], "1")
            self.assertNotEqual(kwargs["env"]["CODEX_HOME"], os.environ.get("CODEX_HOME"))
            requests = list((root / "calls").glob("*/request.json"))
            self.assertEqual(len(requests), 2)
            self.assertTrue(
                all(json.loads(p.read_text(encoding="utf-8"))["attached_images"] for p in requests)
            )
            self.assertTrue(all("synthetic-test-key" not in p.read_text(encoding="utf-8") for p in requests))
            attempts = [json.loads(p.read_text(encoding="utf-8")) for p in (root / "calls/attempts").glob("*.json")]
            self.assertEqual(len(attempts), 3)
            self.assertEqual(sum(a["dispatched"] for a in attempts), 2)
            self.assertEqual(sum(a["status"] == "cache_hit" for a in attempts), 1)

    def test_invalid_output_still_records_provider_usage_and_failed_status(self):
        with tempfile.TemporaryDirectory(prefix="manhua-failure-") as tmp:
            root = Path(tmp)
            class Process:
                returncode = 0
                def __init__(self, args, **kwargs):
                    self.args = args
                def communicate(self, input=None):
                    Path(self.args[self.args.index("--output-last-message") + 1]).write_text('{"wrong": true}', encoding="utf-8")
                    return json.dumps({"type": "turn.completed", "usage": {"input_tokens": 100, "output_tokens": 20}}), ""
            settings = {"provider_id": "fixture", "provider": {}, "model": "fixture", "effort": "", "summary": "none"}
            caps = {"binary": "codex", "version": "fixture", "disabled_features": []}
            with patch("story_manhua.provider.capabilities", return_value=caps), patch("story_manhua.provider.subprocess.Popen", Process):
                from story_manhua.util import EngineError
                with self.assertRaises(EngineError):
                    CodexClient(root, settings).call("prompt_compose", {})
            record = json.loads(next((root / "attempts").glob("*.json")).read_text(encoding="utf-8"))
            self.assertEqual(record["status"], "failed")
            self.assertTrue(record["dispatched"])
            self.assertEqual(record["usage"], {"input_tokens": 100, "output_tokens": 20})


if __name__ == "__main__":
    unittest.main()
