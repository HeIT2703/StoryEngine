"""VieNeu MCP audio crosses the host/container boundary as bytes, never a host path."""

from __future__ import annotations

import base64
from contextlib import AsyncExitStack
from urllib.parse import urlsplit

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from .util import EngineError, atomic_write


def resource_bytes(result):
    for item in result.contents:
        blob = getattr(item, "blob", None)
        if blob:
            return base64.b64decode(blob, validate=True)
    return None


class VieNeu:
    def __init__(self, url):
        self.url = url
        self.stack = AsyncExitStack()

    async def __aenter__(self):
        host = urlsplit(self.url).hostname
        if host not in ("127.0.0.1", "localhost", "host.docker.internal"):
            raise EngineError("TTS_ENDPOINT", "VieNeu adapter expects the local MCP service")
        headers = {"Host": "127.0.0.1:8779"} if host == "host.docker.internal" else {}
        client = await self.stack.enter_async_context(
            httpx2.AsyncClient(headers=headers, trust_env=False, timeout=1200)
        )
        transport = streamable_http_client(self.url, http_client=client, max_sse_event_size=24000000)
        self.session = await self.stack.enter_async_context(Client(transport, read_timeout_seconds=1200))
        result = await self.session.call_tool("get_status")
        status = result.structured_content or {}
        if (
            result.is_error
            or status.get("model") != "VieNeu-TTS-v3-Turbo"
            or status.get("speed") != 1.1
            or status.get("pitch_semitones") != 3
        ):
            await self.stack.aclose()
            raise EngineError("TTS_PRESET", "VieNeu MCP must retain its model, speed 1.1 and pitch +3")
        return self

    async def __aexit__(self, *args):
        await self.stack.aclose()

    async def recover(self, ident):
        try:
            result = await self.session.read_resource(f"tts://audio/{ident}")
            return resource_bytes(result)
        except Exception:
            return None

    async def generate(self, text, voice, ident, target, dispatched=False):
        found = await self.recover(ident)
        if found:
            atomic_write(target, found)
            return {"recovered": True, "generated": False}
        if dispatched:
            raise EngineError(
                "TTS_UNCERTAIN",
                "Previous speech request has no published audio yet; inspect MCP status, then resume",
            )
        result = await self.session.call_tool(
            "generate_speech",
            {"text": text, "voice": voice, "id": ident, "overwrite": False, "include_audio": True},
        )
        if not result.is_error:
            for item in result.content:
                if item.type == "audio":
                    atomic_write(target, base64.b64decode(item.data, validate=True))
                    return {"recovered": False, "generated": True, "server": result.structured_content}
        found = await self.recover(ident)
        if found:
            atomic_write(target, found)
            return {"recovered": True, "generated": True, "server": result.structured_content}
        raise EngineError(
            "TTS_FAILED", "VieNeu did not publish usable audio; check MCP status and saved request ID"
        )
