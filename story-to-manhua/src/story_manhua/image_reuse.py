"""Reuse exact MOSS inputs across re-planning, retaining the original PNG receipt."""

from .backend import MODEL_ID
from .util import digest, dumps


def signature(prompt, references, width, height):
    return digest(dumps({"policy": "moss_effective_input_v1", "model_id": MODEL_ID,
                         "preset": [4, 1, "res_multistep", "simple", 1],
                         "prompt": prompt, "reference_sha256": list(references),
                         "width": width, "height": height}))


def saved_signature(attempt):
    meta = attempt.get("metadata", {})
    info = meta.get("generation_info", {})
    if (meta.get("model_id") != MODEL_ID or info.get("steps") != 4 or info.get("cfg") != 1
            or info.get("sampler") != "res_multistep" or info.get("scheduler") != "simple"
            or info.get("image_strength") != 1 or not attempt.get("prompt")
            or type(meta.get("width")) is not int or type(meta.get("height")) is not int
            or not meta.get("image_id") or not meta.get("sha256")):
        return None
    hashes = [r["sha256"] for r in meta.get("reference_images", [])]
    if hashes != attempt.get("conditioning_reference_hashes", []):
        return None
    return signature(attempt["prompt"], hashes, meta["width"], meta["height"])


def remember(engine, asset, attempt):
    stamp = saved_signature(attempt)
    if stamp:
        engine._image_input_index.setdefault(stamp, {"asset": asset, "attempt": attempt})


def find(engine, prompt, references, width, height):
    if getattr(engine, "_image_input_index", None) is None:
        engine._image_input_index = {}
        for asset, entry in engine.state["assets"].items():
            for attempt in entry.get("attempts", []):
                if "metadata" in attempt:
                    remember(engine, asset, attempt)
    found = engine._image_input_index.get(signature(prompt, references, width, height))
    if found:
        attempt = found["attempt"]
        path = engine.project.root / attempt["path"]
        if path.is_file() and digest(path.read_bytes()) == attempt["metadata"]["sha256"]:
            return found
    return None
