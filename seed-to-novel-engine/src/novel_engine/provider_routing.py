"""Explicit per-role providers; credentials stay in the Docker environment."""

import json
import os
import re
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit

from .util import EngineError, atomic_write, digest, dumps, load_json

ENV = "STORYENGINE_ROUTING_FILE"
POLICY = "provider_roles_v1"
LIVE_PROFILE = object()
PROVIDER_FIELDS = {"name", "base_url", "env_key", "wire_api", "requires_openai_auth", "supports_websockets"}
A_ROLE_ALIASES = {
    "audio_audit_segment": "audio_reader_review", "audio_audit_synthesis": "audio_reader_review",
    "causal_audit_segment": "causality_audit", "causal_audit_synthesis": "causality_audit",
    "scene_boundary_patch": "beat_repair",
    "scene_repair_patch_v2": "scene_boundary_patch",
    "audio_audit_synthesis_v2": "audio_audit_synthesis",
    "causal_audit_synthesis_v2": "causal_audit_synthesis",
    "plan_reference_patch_v2": "plan_reference_patch_v1",
}


def load_profile():
    filename = os.environ.get(ENV)
    if not filename:
        return None
    try:
        profile = json.loads(Path(filename).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise EngineError("MODEL_CONFIG", "Cannot read the explicit provider-routing profile") from error
    if not isinstance(profile, dict) or profile.get("policy") != POLICY:
        raise EngineError("MODEL_CONFIG", "Unsupported provider-routing policy")
    return profile


def pin_profile(root):
    path = root / "temp/provider-routing.snapshot.json"
    if path.exists():
        saved = load_json(path)
        if digest(dumps(saved["profile"])) != saved["sha256"]:
            raise EngineError("MODEL_CONFIG", "Project routing snapshot checksum mismatch")
        return saved
    profile = load_profile()
    # Resolve all routes used by A before persisting the profile.
    rule = (profile or {}).get("plugins", {}).get("A", {})
    resolve({}, "default", "A", profile=profile)
    for field, context in (("roles", None), ("opening_roles", {"planning_scope": {"kind": "intro"}}),
                           ("closing_roles", {"is_final_chapter": True})):
        for role in rule.get(field, {}):
            resolve({}, role, "A", context, profile=profile)
    if profile is not None:
        role_tables = ("roles", "opening_roles", "closing_roles")
        names = {name for table in role_tables for name in rule.get(table, {}).values()}
        if rule.get("default"):
            names.add(rule["default"])
        names.discard(None)
        routes = {name: profile["routes"][name] for name in sorted(names)}
        profile = {
            "policy": POLICY, "network_retries": profile.get("network_retries", 5),
            "plugins": {"A": {key: rule[key] for key in ("default", *role_tables) if key in rule}},
            "routes": {name: {field: route[field] for field in ("provider_id", "model", "effort")}
                       for name, route in routes.items()},
            "providers": {name: profile["providers"][name]
                          for name in sorted({route["provider_id"] for route in routes.values()})},
        }
    saved = {"profile": profile, "sha256": digest(dumps(profile))}
    atomic_write(path, dumps(saved))
    return saved


def resolve(settings, role, plugin, context=None, *, profile=LIVE_PROFILE):
    result = deepcopy(settings)
    if profile is LIVE_PROFILE:
        profile = load_profile()
    if profile is None:
        return result
    rule = profile.get("plugins", {}).get(plugin, {})
    roles = rule.get("roles", {})
    inherited_role = role
    while plugin == "A" and inherited_role not in roles and inherited_role in A_ROLE_ALIASES:
        inherited_role = A_ROLE_ALIASES[inherited_role]
    route = roles.get(inherited_role, rule.get("default"))
    if (context or {}).get("planning_scope", {}).get("kind") == "intro":
        route = rule.get("opening_roles", {}).get(role, route)
    if plugin == "A" and (context or {}).get("is_final_chapter") is True:
        closing = rule.get("closing_roles", {})
        closing_role = role
        while closing_role not in closing and closing_role in A_ROLE_ALIASES:
            closing_role = A_ROLE_ALIASES[closing_role]
        route = closing.get(closing_role, route)
    if route is None:
        return result
    try:
        selected = profile["routes"][route]
        provider_id = selected["provider_id"]
        provider = deepcopy(profile["providers"][provider_id])
        model, effort = selected["model"], selected["effort"]
    except (KeyError, TypeError) as error:
        raise EngineError("MODEL_CONFIG", "Routing profile has an incomplete role/provider mapping") from error
    if (not re.fullmatch(r"[A-Za-z0-9_-]+", provider_id)
            or not isinstance(model, str) or not model.strip()
            or effort not in {"low", "medium", "high", "xhigh", "max"}
            or set(provider) - PROVIDER_FIELDS):
        raise EngineError("MODEL_CONFIG", "Routing needs a provider ID, model, effort and env-key provider")
    parsed = urlsplit(provider.get("base_url", ""))
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or provider.get("wire_api") != "responses"
            or provider.get("requires_openai_auth", False)
            or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", provider.get("env_key", ""))):
        raise EngineError("MODEL_CONFIG", "Route must use Responses and an environment key without embedded secrets")
    retries = profile.get("network_retries", 5)
    if type(retries) is not int or retries < 0:
        raise EngineError("MODEL_CONFIG", "network_retries must be a nonnegative integer")
    provider.update(request_max_retries=retries, stream_max_retries=retries)
    result.update(provider_id=provider_id, provider=provider, model=model, effort=effort)
    # Only effective request settings enter cache identity, not the unrelated routes.
    return result
