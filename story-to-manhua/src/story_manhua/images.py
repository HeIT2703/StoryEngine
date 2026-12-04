"""Official MCP client: use inline bytes, never a Windows path from inside Docker."""

import base64
import binascii
import io
import re
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from PIL import Image

from .backend import MODEL_ALIAS, MODEL_ID
from .util import EngineError, digest


@asynccontextmanager
async def connect(url):
    parsed = urlsplit(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost", "host.docker.internal"}
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise EngineError("MCP_CONFIG", "Use the local Image MCP HTTP endpoint without credentials")
    headers = {"Host": f"127.0.0.1:{parsed.port or 80}"} if parsed.hostname == "host.docker.internal" else {}
    # Expected engine errors must leave the MCP task group normally. Otherwise its
    # __aexit__ wraps the caller's error in ExceptionGroup and hides the domain code.
    caller_error = None
    try:
        async with httpx2.AsyncClient(headers=headers, trust_env=False, timeout=None) as http:
            transport = streamable_http_client(url, http_client=http, max_sse_event_size=80000000)
            async with Client(transport, read_timeout_seconds=None) as client:
                try:
                    yield LocalImages(client)
                except EngineError as error:
                    caller_error = error
    except Exception as cleanup_error:
        if caller_error is not None:
            raise caller_error from cleanup_error
        raise EngineError("MCP_TRANSPORT", "Cannot connect to the local Image MCP; saved work is retained") from cleanup_error
    if caller_error is not None:
        raise caller_error


class LocalImages:
    def __init__(self, client):
        self.client = client

    async def preflight(self):
        result = await self.invoke("get_status", {})
        value = result.structured_content or {}
        if result.is_error or value.get("backend") != "comfyui" or value.get("closing") is not False:
            raise EngineError("MCP_PREFLIGHT", "Image MCP is unavailable or closing; generation has not been dispatched")
        # A cold/unloaded/different profile is legitimate: generate(model=moss)
        # selects/loads it. get_status is advisory, not an atomic reservation.
        return value

    async def capabilities(self):
        tools = await self.client.list_tools()
        tool = next((t for t in tools.tools if t.name == "generate_image"), None)
        status = await self.client.call_tool("get_status")
        if status.is_error:
            raise EngineError("MCP_STATUS", "Image MCP status failed")
        value = status.structured_content or {}
        models = await self.client.call_tool("list_models")
        if models.is_error:
            raise EngineError("MCP_STATUS", "Cannot inspect available image models")
        details = {m["model"]: m for m in (models.structured_content or {}).get("models", [])}
        return {
            "request_id_parameter": bool(tool and "request_id" in tool.input_schema.get("properties", {})),
            "request_recovery": any(t.name == "get_generation" for t in tools.tools),
            "reference_parameter": bool(
                tool and "reference_image_ids" in tool.input_schema.get("properties", {})
            ),
            **value,
            "reference_import": any(t.name == "import_reference_image" for t in tools.tools),
            "model_details": details,
            "available_models": list(details),
        }

    async def import_reference(self, png):
        result = await self.invoke("import_reference_image", {"image_base64": base64.b64encode(png).decode("ascii")})
        metadata = result.structured_content or {}
        if result.is_error or metadata.get("sha256") != digest(png) or not re.fullmatch(r"[a-f0-9]{32}", metadata.get("image_id", "")):
            raise EngineError("MCP_REFERENCE_IMPORT", "Imported reference ID/hash did not match the original PNG")
        return metadata

    async def invoke(self, tool, arguments):
        try:
            return await self.client.call_tool(tool, arguments)
        except Exception as error:
            raise EngineError("MCP_TRANSPORT", "Image MCP response was interrupted; use request lookup, never regenerate") from error

    async def generate(self, prompt, width, height, seed, reference_ids, request_id=None):
        if len(reference_ids) > 2 or len(set(reference_ids)) != len(reference_ids):
            raise EngineError("REFERENCE_LIMIT", "MOSS accepts at most two distinct reference IDs")
        arguments = {
            "prompt": prompt, "model": MODEL_ALIAS, "width": width, "height": height,
            "seed": seed, "reference_image_ids": reference_ids,
        }
        if request_id:
            arguments["request_id"] = request_id
        result = await self.invoke(
            "generate_image",
            arguments,
        )
        return self.decode(result, width, height, reference_ids, request_id)

    async def recover(self, request_id, width, height, reference_ids=()):
        result = await self.invoke("get_generation", {"request_id": request_id})
        status = (result.structured_content or {}).get("status")
        if not result.is_error and status == "not_found":
            raise EngineError("MCP_REQUEST_NOT_FOUND", "MCP has not accepted this request; it is not a running GPU job",
                              {"request_id": request_id, "status": status, "automatic_resume": False})
        if not result.is_error and status in {"started", "pending", "queued", "running", "rendering"}:
            raise EngineError("MCP_PENDING", "Original image request is still pending; waiting for its receipt",
                              {"request_id": request_id, "status": status})
        if not result.is_error and status == "failed_or_interrupted":
            raise EngineError("MCP_REQUEST_FAILED", "Original image request failed; its one generation is retained, not reissued",
                              {"request_id": request_id, "status": status, "automatic_resume": False})
        if not result.is_error and (result.structured_content or {}).get("status") != "completed":
            return None
        return self.decode(result, width, height, list(reference_ids), request_id)

    def decode(self, result, width, height, reference_ids, request_id):
        try:
            return self._decode(result, width, height, reference_ids, request_id)
        except (binascii.Error, ValueError, OSError) as error:
            raise EngineError("MCP_OUTPUT", "Image response is not a valid complete PNG") from error

    def _decode(self, result, width, height, reference_ids, request_id):
        if result.is_error:
            error = (result.structured_content or {}).get("error")
            if isinstance(error, dict) and error.get("code") in {"MCP_INPUT", "MCP_PENDING", "MCP_REQUEST_FAILED", "MCP_REQUEST_CONFLICT", "MCP_GENERATION"}:
                raise EngineError(error["code"], error["message"], error.get("details"))
            detail = " ".join(c.text for c in result.content if c.type == "text")[:1000]
            raise EngineError("MCP_GENERATION", detail)
        metadata = result.structured_content
        block = next((c for c in result.content if c.type == "image"), None)
        if not metadata or block is None:
            raise EngineError("MCP_OUTPUT", "Missing structured metadata or inline image")
        if metadata.get("model") != MODEL_ALIAS or metadata.get("model_id") != MODEL_ID:
            raise EngineError("MCP_OUTPUT", "Image backend must be the selected MOSS Anime Turbo AIO")
        info = metadata.get("generation_info") or {}
        if (info.get("steps") != 4 or info.get("cfg") != 1 or info.get("sampler") != "res_multistep"
                or info.get("scheduler") != "simple" or info.get("image_strength") != 1):
            raise EngineError("MCP_OUTPUT", "Image sampling metadata does not match the approved MOSS preset")
        if info.get("reference_mode") != "semantic_whole_image":
            raise EngineError("REFERENCE_UNUSED", "MOSS must report its actual whole-image reference mode")
        if bool(info.get("reference_conditioning")) != bool(reference_ids):
            raise EngineError("REFERENCE_UNUSED", "MOSS did not confirm the actual reference-conditioning path")
        if request_id and metadata.get("request_id") != request_id:
            raise EngineError("MCP_OUTPUT", "Image result belongs to a different request_id")
        png = base64.b64decode(block.data, validate=True)
        if digest(png) != metadata.get("sha256"):
            raise EngineError("MCP_OUTPUT", "Image hash does not match MCP metadata")
        with Image.open(io.BytesIO(png)) as image:
            if image.format != "PNG" or image.size != (width, height):
                raise EngineError("MCP_OUTPUT", "Unexpected image dimensions/format")
            image.verify()
        actual_ids = [r["image_id"] for r in metadata.get("reference_images", [])]
        if actual_ids != reference_ids:
            raise EngineError("REFERENCE_UNUSED", "MCP did not confirm every requested reference image")
        return metadata, png
