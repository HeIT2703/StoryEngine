import asyncio
import json
import os
import sys
import tomllib
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from story_manhua.task_files import decode, encode, verify_reads, write


def test_pages_preserve_every_unicode_value_and_long_string(tmp_path):
    value = {"source_units": [{"id": n, "text": f"Câu {n}: mẹ gọi về ăn cơm."} for n in range(4000)],
             "bible": {"name": "Lâm Huyền", "description": "Ánh mắt mệt mỏi. " * 2000},
             "nested": [True, False, None, 1.25]}
    root, pages = encode(value)
    assert decode(root, pages) == value
    manifest = write(tmp_path, value)
    assert set(manifest["pages"]) == verify_reads(tmp_path)
    assert len(json.dumps(manifest, ensure_ascii=False)) < len(json.dumps(value, ensure_ascii=False))


def test_stdio_reader_has_one_read_only_tool_and_rejects_arbitrary_paths(tmp_path):
    manifest = write(tmp_path, {"source_units": [{"id": 51, "text": "Cha vẫn ở nhà."}]})

    async def exercise():
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
        spec = StdioServerParameters(command=sys.executable,
                                    args=["-m", "story_manhua.task_files", str(tmp_path)], env=env)
        async with stdio_client(spec) as (read, send), ClientSession(read, send) as client:
            await client.initialize()
            assert [t.name for t in (await client.list_tools()).tools] == ["read_page"]
            failure = await client.call_tool("read_page", {"page_id": "../../secret"})
            assert failure.is_error
            for page in manifest["pages"]:
                result = await client.call_tool("read_page", {"page_id": page})
                assert not result.is_error
                assert json.loads(result.content[0].text) is not None
    asyncio.run(exercise())
    assert not verify_reads(tmp_path)


@pytest.mark.parametrize("read_all", [True, False])
def test_provider_uses_only_authorized_file_reader_and_rejects_incomplete_reads(tmp_path, monkeypatch, read_all):
    from story_manhua.provider import CodexClient
    from story_manhua.task_files import compact
    from story_manhua.util import EngineError

    context = {"full_prompt": "Nội dung nguyên vẹn. " * 900, "purpose": "character_reference"}
    monkeypatch.setenv("STORYENGINE_FORCE_TASK_FILES", "1")
    monkeypatch.delenv("STORYENGINE_ROUTING_FILE", raising=False)
    monkeypatch.setattr("story_manhua.provider.capabilities", lambda: {
        "binary": "codex", "version": "0.166.0", "disabled_features": ["shell_tool"]})

    class Process:
        returncode = 0

        def __init__(self, args, **kwargs):
            self.args = args
            entry = next(arg for arg in args if arg.startswith("mcp_servers.story_task="))
            config = tomllib.loads(entry)["mcp_servers"]["story_task"]
            assert config["enabled_tools"] == ["read_page"]
            assert config["tools"]["read_page"]["approval_mode"] == "approve"
            assert "PYTHONPATH" in config["env"]
            self.pages = Path(config["args"][-1])
            assert "read-only" in args and "shell_tool" in args

        def communicate(self, input=None):
            assert "TASK_FILES_MANIFEST" in input and "\nDATA_JSON:\n" not in input
            assert "commentary or tool calls" not in input
            manifest = json.loads((self.pages / "manifest.json").read_text(encoding="utf-8"))
            assert len(manifest["pages"]) > 1
            if read_all:
                (self.pages / "reads.jsonl").write_text("".join(compact({"page_id": key, "sha256": stamp}) + "\n"
                    for key, stamp in manifest["pages"].items()), encoding="utf-8")
            Path(self.args[self.args.index("--output-last-message") + 1]).write_text(
                '{"prompt":"A single person in a blue robe."}', encoding="utf-8")
            events = [{"type": "item.completed", "item": {"type": "mcp_tool_call", "server": "story_task",
                       "tool": "read_page"}}, {"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 4}}]
            return "\n".join(json.dumps(e) for e in events), ""

    monkeypatch.setattr("story_manhua.provider.subprocess.Popen", Process)
    settings = {"provider_id": "fixture", "provider": {}, "model": "fixture", "effort": "medium", "summary": "auto"}
    client = CodexClient(tmp_path / "calls", settings, progress=lambda _: None)
    if read_all:
        value, meta = client.call("prompt_compose", context)
        assert "blue robe" in value["prompt"] and meta["usage"]["input_tokens"] == 10
    else:
        with pytest.raises(EngineError, match="read all immutable task pages"):
            client.call("prompt_compose", context)
