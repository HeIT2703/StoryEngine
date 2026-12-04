import asyncio
from types import SimpleNamespace

import pytest

from story_manhua.image_dispatch import recover
from story_manhua.images import LocalImages
from story_manhua.util import EngineError, digest


def test_absent_receipt_is_not_running():
    class Client:
        async def call_tool(self, *args):
            return SimpleNamespace(is_error=False, structured_content={"status": "not_found"})

    with pytest.raises(EngineError) as error:
        asyncio.run(LocalImages(Client()).recover("a" * 32, 1536, 864))
    assert error.value.code == "MCP_REQUEST_NOT_FOUND"
    assert error.value.details["automatic_resume"] is False


def test_legacy_adopted_asset_resubmits_original_parameters_once():
    class Images:
        saved = None
        generates = []

        async def recover(self, *args, **kwargs):
            if self.saved:
                return self.saved
            raise EngineError("MCP_REQUEST_NOT_FOUND", "absent")

        async def generate(self, *args, **kwargs):
            self.generates.append((args, kwargs))
            self.saved = ({"sha256": "saved"}, b"png")
            return self.saved

    images = Images()
    e = SimpleNamespace(images=images, image_capabilities={"request_recovery_policy": "durable_claim_v1"},
                        persist=lambda **kwargs: None)
    p = {"path": "images/staged_original_1/attempt_1.png", "prompt": "x" * 12477,
         "request_id": "a" * 32, "conditioning_reference_ids": ["ref"]}
    first = asyncio.run(recover(e, p, 1536, 864, "shot_00646"))
    second = asyncio.run(recover(e, p, 1536, 864, "shot_00646"))
    assert first == second and len(images.generates) == 1
    args, kwargs = images.generates[0]
    assert args == (p["prompt"], 1536, 864, int(digest("staged_original_1" + "0")[:8], 16), ["ref"])
    assert kwargs == {"request_id": p["request_id"]} and len(p["dispatch_history"]) == 1


def test_unknown_server_does_not_resubmit():
    class Images:
        async def recover(self, *args, **kwargs):
            raise EngineError("MCP_REQUEST_NOT_FOUND", "absent")

    e = SimpleNamespace(images=Images(), image_capabilities={})
    with pytest.raises(EngineError, match="absent"):
        asyncio.run(recover(e, {"request_id": "a" * 32}, 1536, 864, "shot"))


def test_structured_validation_failure_is_not_transport_retry():
    result = SimpleNamespace(is_error=True, structured_content={"error": {
        "code": "MCP_INPUT", "message": "invalid input", "details": {"dispatch_accepted": False}}})
    with pytest.raises(EngineError) as error:
        LocalImages(None).decode(result, 1536, 864, [], "a" * 32)
    assert error.value.code == "MCP_INPUT" and error.value.details["dispatch_accepted"] is False
