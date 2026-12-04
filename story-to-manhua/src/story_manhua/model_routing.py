"""Pinned text-model profiles; scene drawing still uses the separate MOSS backend."""

from copy import deepcopy

from .util import EngineError

WORKER_ROLES = ("scene_shots_v3", "scene_shots_v4", "scene_shots_v5", "scene_shots_v6", "scene_shots_v7", "scene_shots_v8",
                "scene_shot_patch_v1", "scene_shot_patch_v2", "scene_shot_patch_v3", "scene_shot_patch_v4")
DEFAULT_PROFILE = "sol-workers-v1"
TIERED_PROFILE = "ntt-sol-tiered-v1"
TIERED_RETRY_POLICY = {"request_max_retries": 2, "stream_max_retries": 1,
                       "director_and_review_stream_max_retries": 0}
PROFILES = {
    "inherit": {},
    "luna-workers-v1": {role: {"model": "gpt-6-luna", "effort": "high"} for role in WORKER_ROLES},
    DEFAULT_PROFILE: {role: {"model": "gpt-6.1-sol", "effort": "medium"} for role in WORKER_ROLES},
    TIERED_PROFILE: {},
}


def validate_profile(profile):
    if not isinstance(profile, str) or profile not in PROFILES:
        raise EngineError("MODEL_CONFIG", "Unknown text-model profile; choose " + ", ".join(PROFILES))
    return profile


def role_settings(settings, role):
    """Resolve one call without changing shared settings or unrelated cache identities."""
    result = deepcopy(settings)
    profile = validate_profile(result.pop("text_model_profile", "inherit"))
    uniform = result.get("force_uniform_effort", False)
    if result.get("effort_policy") == "roles_v1" and not uniform:
        from .pipeline import ROLE_EFFORTS

        result["effort"] = ROLE_EFFORTS.get(role, "medium")
    override = PROFILES[profile].get(role, {})
    if override:
        result["model"] = override["model"]
        if not uniform:
            result["effort"] = override["effort"]
    return result


def runtime_profile(config, state):
    # Existing projects keep their model until the user explicitly opts in on resume.
    return validate_profile(state.get("text_model_profile_override", config.get("text_model_profile", "inherit")))


def request_settings(settings, role, context=None):
    """One effective identity for dispatch, durable repair journals and cache reuse."""
    from .design_context import CATEGORY_ROLES, EVIDENCE
    from .provider_routing import resolve

    task = context or {}
    route_role = task["design_role"] if role == EVIDENCE and task.get("design_role") in CATEGORY_ROLES else role
    result = resolve(role_settings(settings, route_role), route_role, "B", task)
    retry_override = result.pop("network_retry_override", None)
    if settings.get("text_model_profile") == TIERED_PROFILE:
        apply_tiered_route(result, role, task, evidence=role == EVIDENCE)
    if retry_override is not None:
        result.setdefault("provider", {}).update(request_max_retries=retry_override, stream_max_retries=retry_override)
    return result


def apply_tiered_route(result, role, task, *, evidence):
    if result.get("provider_id") != "nttcodex":
        raise EngineError("MODEL_CONFIG", f"{TIERED_PROFILE} requires the configured NTT Codex route")

    guidance = task.get("unit_visual_guidance", [])
    opening = ((task.get("source_task") or {}).get("segment_kind") == "intro"
               or bool(task.get("intro_visual_requests"))
               or (isinstance(guidance, list) and any(row.get("segment_kind") == "intro" for row in guidance)))
    crowded = len((task.get("bible") or {}).get("characters", [])) >= 3
    routine_shots = role.startswith("scene_shots_v") and not (opening or crowded or task.get("format_recovery"))
    director_or_review = role.startswith(("scene_director_v", "scene_plan_review_v"))
    result["model"] = "gpt-6-sol" if evidence or routine_shots else "gpt-6.1-sol"
    if not result.get("force_uniform_effort"):
        result["effort"] = "medium"
    result["compact_task_packet"] = True
    # The supervisor owns restart. A critical plan should not nest five stream
    # reconnects inside each restart of the same durable task.
    result["provider"].update(
        request_max_retries=TIERED_RETRY_POLICY["request_max_retries"],
        stream_max_retries=TIERED_RETRY_POLICY["director_and_review_stream_max_retries" if director_or_review
                                            else "stream_max_retries"],
    )
