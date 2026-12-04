import json
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from novel_engine.provider_routing import pin_profile, resolve
from novel_engine.state_patch import expand
from novel_engine.util import EngineError


def profile():
    return {"policy": "provider_roles_v1", "network_retries": 5,
            "providers": {name: {"name": name, "base_url": url, "wire_api": "responses",
                                  "env_key": name.upper() + "_API_KEY", "requires_openai_auth": False}
                          for name, url in [("nttcodex", "https://nttcodex.com/v1"),
                                            ("proxypal", "http://host.docker.internal:8317/v1")]},
            "routes": {"paid": {"provider_id": "nttcodex", "model": "gpt-6.1-sol", "effort": "medium"},
                       "bulk": {"provider_id": "proxypal", "model": "gpt-6-luna", "effort": "high"}},
            "plugins": {"A": {"default": "paid", "roles": {"state_extractor_patch_v1": "bulk"}},
                        "B": {"default": "bulk", "opening_roles": {"scene_director_v6": "paid"}}}}


def test_roles_switch_endpoint_and_effort_without_mutating_shared_settings(tmp_path, monkeypatch):
    p = tmp_path / "routing.json"
    p.write_text(json.dumps(profile()), encoding="utf-8")
    monkeypatch.setenv("STORYENGINE_ROUTING_FILE", str(p))
    settings = {"model": "old", "effort": "xhigh", "force_uniform_effort": True}
    before = deepcopy(settings)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda r: resolve(settings, r, "A"),
                                ["beat_writer", "state_extractor_patch_v1"] * 12))
    assert settings == before
    assert all(r["model"] == "gpt-6.1-sol" and r["provider_id"] == "nttcodex" for r in results[::2])
    assert all(r["model"] == "gpt-6-luna" and "8317" in r["provider"]["base_url"]
               and r["effort"] == "high" for r in results[1::2])
    assert resolve(settings, "scene_director_v6", "B", {"planning_scope": {"kind": "intro"}})["model"] == "gpt-6.1-sol"
    assert resolve(settings, "scene_director_v6", "B", {"planning_scope": {"kind": "chapter"}})["provider_id"] == "proxypal"
    original = resolve(settings, "beat_writer", "A")
    altered = profile()
    altered["routes"]["bulk"]["effort"] = "medium"
    p.write_text(json.dumps(altered), encoding="utf-8")
    assert resolve(settings, "beat_writer", "A") == original  # unrelated routes do not poison request cache


def test_routing_rejects_embedded_secrets(tmp_path, monkeypatch):
    config = profile()
    config["providers"]["nttcodex"]["experimental_bearer_token"] = "forbidden"
    p = tmp_path / "routing.json"
    p.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setenv("STORYENGINE_ROUTING_FILE", str(p))
    with pytest.raises(EngineError):
        resolve({}, "beat_writer", "A")


def test_project_pin_survives_launcher_profile_change_and_resolves_closing_alias(tmp_path, monkeypatch):
    first = profile()
    first["plugins"]["A"]["closing_roles"] = {"beat_repair": "bulk"}
    path = tmp_path / "route.json"
    path.write_text(json.dumps(first), encoding="utf-8")
    monkeypatch.setenv("STORYENGINE_ROUTING_FILE", str(path))
    saved = pin_profile(tmp_path)
    first["plugins"]["A"]["default"] = "bulk"
    path.write_text(json.dumps(first), encoding="utf-8")
    assert pin_profile(tmp_path) == saved
    assert resolve({}, "beat_writer", "A", profile=saved["profile"])["provider_id"] == "nttcodex"
    assert resolve({}, "scene_repair_patch_v2", "A", {"is_final_chapter": True},
                   profile=saved["profile"])["provider_id"] == "proxypal"


def test_null_status_patch_preserves_exact_old_fields_and_empty_list_is_a_change():
    previous = {"location_id": "home", "condition": "injured", "alive": True,
                "rank": "four", "skills": ["memory", "breathing"]}
    state = {"active": {"characters": {"child": deepcopy(previous)}}}
    value = {"state_delta": {"character_changes": [{"character_id": "child", "evidence": "He sleeps.",
               "location_id": None, "condition": "asleep and injured", "alive": None,
               "rank": None, "skills": None}]}}
    result = expand(value, state)
    assert result["state_delta"]["character_changes"][0]["skills"] == previous["skills"]
    assert result["state_delta"]["character_changes"][0]["condition"] == "asleep and injured"
    assert value["state_delta"]["character_changes"][0]["skills"] is None
    assert state["active"]["characters"]["child"] == previous
    value["state_delta"]["character_changes"][0]["skills"] = []
    assert expand(value, state)["state_delta"]["character_changes"][0]["skills"] == []
    with pytest.raises(EngineError, match="new character"):
        expand(value, {"active": {"characters": {}}})
