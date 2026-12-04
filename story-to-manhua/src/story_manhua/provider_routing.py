"""Explicit per-role providers; credentials stay in the Docker environment."""

import json
import os
import re
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit

from .util import EngineError

ENV = "STORYENGINE_ROUTING_FILE"
POLICY = "provider_roles_v1"
PROVIDER_FIELDS = {"name", "base_url", "env_key", "wire_api", "requires_openai_auth", "supports_websockets"}


def resolve(settings, role, plugin, context=None):
    result = deepcopy(settings)
    filename = os.environ.get(ENV)
    if not filename:
        return result
    try:
        profile = json.loads(Path(filename).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise EngineError("MODEL_CONFIG", "Cannot read the explicit provider-routing profile") from error
    if profile.get("policy") != POLICY:
        raise EngineError("MODEL_CONFIG", "Unsupported provider-routing policy")
    rule = profile.get("plugins", {}).get(plugin, {})
    route = rule.get("roles", {}).get(role, rule.get("default"))
    if (context or {}).get("planning_scope", {}).get("kind") == "intro":
        route = rule.get("opening_roles", {}).get(role, route)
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
