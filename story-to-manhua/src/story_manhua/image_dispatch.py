"""Recover by receipt; resubmit only the exact unaccepted request under durable claims."""

from pathlib import PurePosixPath

from .util import EngineError, digest, utc_now


async def recover(engine, pending, width, height, key):
    try:
        return await engine.images.recover(pending["request_id"], width, height,
                                           reference_ids=pending.get("conditioning_reference_ids", []))
    except EngineError as error:
        if error.code != "MCP_REQUEST_NOT_FOUND":
            raise
        if engine.image_capabilities.get("request_recovery_policy") != "durable_claim_v1":
            raise
        # Legacy 3.14 derived seed from the original asset key before staged assets
        # were adopted as shot_N. The saved path retains that original key.
        original_key = PurePosixPath(pending["path"]).parent.name
        if not pending.get("prompt") or not original_key:
            raise EngineError("CORRUPT", "Cannot prove the original image request parameters") from error
        seed = pending.get("generation_seed", int(digest(original_key + "0")[:8], 16))
        event = {"at": utc_now(), "event": "resubmit_unaccepted_same_request",
                 "request_id": pending["request_id"], "prompt_sha256": digest(pending["prompt"]),
                 "seed": seed, "policy": "durable_claim_v1",
                 "previous_generation_error": pending.get("generation_error")}
        pending.setdefault("dispatch_history", []).append(event)
        pending["generation_seed"] = seed
        engine.persist(asset=key)
        # Same ID + same parameters: server atomically claims once. A delayed
        # original request cannot cause a second GPU job. Never use a new ID.
        return await engine.images.generate(pending["prompt"], width, height, seed,
                                             pending.get("conditioning_reference_ids", []),
                                             request_id=pending["request_id"])
