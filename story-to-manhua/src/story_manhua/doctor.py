"""Read-only operational provenance; no creative model call or image generation."""

import json
import os
import sys
from pathlib import Path

from .model_routing import request_settings, runtime_profile
from .util import digest


def inspect(settings, project=None):
    from . import visible_scene

    runtime = dict(settings)
    result = {"creative_model_calls": 0, "image_generations": 0,
              "active_request_timeout_seconds": 0, "supervisor_command": "supervise",
              "primary_scene_role": visible_scene.SHOTS}
    if project:
        config, source, state = project.read()
        runtime = {**config["runtime"], "text_model_profile": runtime_profile(config, state)}
        if state.get("text_network_retry_override") is not None:
            runtime["network_retry_override"] = state["text_network_retry_override"]
        result["primary_scene_role"] = visible_scene.SHOTS if visible_scene.enabled(config) else "scene_shots_v7"
        result.update(project=str(project.root), project_phase=state["phase"],
                      source_sha256=config["source_sha256"], source_chars=len(source),
                      project_locked_source_verified=True)
    routes = {}
    for role in ("visual_cast_design_v1", "visual_cast_design_v2", "scene_director_v6", "scene_plan_review_v2",
                 "scene_shots_v7", "scene_shot_patch_v3", "scene_shots_v8", "scene_shot_patch_v4"):
        selected = request_settings(runtime, role)
        provider = selected.get("provider", {})
        key = provider.get("env_key")
        routes[role] = {"provider": selected.get("provider_id"), "model": selected.get("model"),
                        "effort": selected.get("effort"), "environment_key_available": bool(key and os.environ.get(key)),
                        "retry_policy": {name: provider.get(name) for name in ("request_max_retries", "stream_max_retries")}}
    result["effective_routes"] = routes
    candidates = [Path(sys.argv[0]).resolve().parent.parent, Path(__file__).resolve().parents[2]]
    package = next((p for p in candidates if (p / "RELEASE-FILES.json").is_file()), None)
    if package:
        hashes = json.loads((package / "RELEASE-FILES.json").read_text(encoding="utf-8"))
        bad = [name for name, sha in hashes.items()
               if not (package / name).is_file() or digest((package / name).read_bytes()) != sha]
        result["release_integrity"] = {"verified": not bad, "files": len(hashes), "mismatched": bad}
    else:
        result["release_integrity"] = {"verified": None, "reason": "Development checkout has no release manifest"}
    return result
