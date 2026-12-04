"""Mixed-model dispatch, cache isolation, parallel safety and unchanged old assets."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from unittest.mock import patch

import pytest
from test_pipeline_v3 import PipelineModel, run, target
from test_source_recovery import fixture
from test_visual_v21 import VisualImages

from story_manhua.cli import initialize, parser
from story_manhua.engine import Engine, save
from story_manhua.model_routing import DEFAULT_PROFILE, role_settings
from story_manhua.provider import CodexClient
from story_manhua.reporting import usage_report
from story_manhua.util import EngineError, atomic_write, digest, dumps, load_json


def settings(profile="inherit"):
    return {"provider_id": "fixture", "provider": {"base_url": "http://localhost/v1"},
            "model": "strong-model", "effort": "xhigh", "summary": "none",
            "effort_policy": "roles_v1", "force_uniform_effort": False,
            "text_model_profile": profile}


CAPS = {"binary": "codex", "version": "codex-cli 0.166.0", "disabled_features": []}


def legacy_project(tmp_path):
    project = target(tmp_path)
    config, _, state = project.read()
    config.pop("text_model_profile", None)
    config["runtime"] = {k: v for k, v in settings().items() if k != "text_model_profile"}
    save(project.root / "project.json", config)
    state["config_sha256"] = digest(dumps(config))
    save(project.root / "state.json", state)
    return project


def test_only_shot_worker_changes_model_and_medium_effort():
    original = settings(DEFAULT_PROFILE)
    before = deepcopy(original)
    assert role_settings(original, "scene_shots_v3")["model"] == "gpt-6.1-sol"
    assert role_settings(original, "scene_shots_v3")["effort"] == "medium"
    for role in ("scene_director_v3", "bible", "bible_from_novel", "storyboard_visual"):
        assert role_settings(original, role) == role_settings(settings(), role)
    assert original == before
    # An explicit uniform-effort request keeps its existing meaning.
    uniform = role_settings({**original, "force_uniform_effort": True}, "scene_shots_v3")
    assert uniform["model"] == "gpt-6.1-sol" and uniform["effort"] == "xhigh"


def test_parallel_role_calls_do_not_leak_model_or_effort_between_workers(tmp_path):
    barrier = Barrier(4)

    def record(worker, role, context, attempt, images):
        barrier.wait(timeout=5)
        return deepcopy(worker.settings)

    with patch("story_manhua.provider.capabilities", return_value=CAPS), \
            patch.object(CodexClient, "_recorded_call", record):
        client = CodexClient(tmp_path, settings(DEFAULT_PROFILE))
        roles = ["scene_shots_v3", "scene_director_v3", "scene_shots_v3", "bible_from_novel"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda role: client.call(role, {}), roles))
    assert [r["model"] for r in results] == ["gpt-6.1-sol", "strong-model", "gpt-6.1-sol", "strong-model"]
    assert [r["effort"] for r in results] == ["medium", "high", "medium", "high"]
    assert client.settings == settings(DEFAULT_PROFILE)


def test_dispatch_and_cache_use_the_effective_model_and_keep_usage_separate(tmp_path):
    from pathlib import Path

    units, plan, _, response = fixture()
    context = {"source_units": units, "scene_contracts": plan["scenes"]}
    commands = []

    class Process:
        returncode = 0

        def __init__(self, args, **kwargs):
            self.args = args
            commands.append(args)

        def communicate(self, input=None):
            Path(self.args[self.args.index("--output-last-message") + 1]).write_text(dumps(response), encoding="utf-8")
            return json.dumps({"type": "turn.completed", "usage": {"input_tokens": 12, "output_tokens": 8}}), ""

    with patch("story_manhua.provider.capabilities", return_value=CAPS), \
            patch("story_manhua.provider.subprocess.Popen", Process):
        old = CodexClient(tmp_path / "calls", settings())
        _, old_meta = old.call("scene_shots_v3", context)
        mixed = CodexClient(tmp_path / "calls", settings(DEFAULT_PROFILE))
        _, new_meta = mixed.call("scene_shots_v3", context)
        _, cached = mixed.call("scene_shots_v3", context)
    assert len(commands) == 2 and cached["cache_hit"]
    assert new_meta["request_sha256"] != old_meta["request_sha256"]
    assert new_meta["model"] == "gpt-6.1-sol" and new_meta["effort"] == "medium"
    request = load_json(tmp_path / "calls" / new_meta["request_sha256"] / "request.json")
    assert request["settings"] == role_settings(settings(DEFAULT_PROFILE), "scene_shots_v3")
    assert "text_model_profile" not in request["settings"]
    usage = usage_report(tmp_path, {})
    assert usage["cached_response_reuses"] == 1
    assert usage["by_model"]["gpt-6.1-sol"]["dispatched_attempts"] == 1
    assert usage["by_model"]["strong-model"]["usage"]["total_tokens"] == 20
    assert usage["usage"]["total_tokens"] == 40


def test_historical_recovery_cannot_import_an_answer_from_another_model(tmp_path):
    units, plan, _, response = fixture()
    context = {"source_units": units, "scene_contracts": plan["scenes"]}
    old = {"role": "scene_shots_v3", "prompt": "Old prompt\n\nDATA_JSON:\n" + json.dumps(context),
           "settings": role_settings(settings(), "scene_shots_v3"), "codex": CAPS["version"], "attached_images": []}
    key = digest(dumps(old))
    atomic_write(tmp_path / key / "request.json", dumps(old))
    atomic_write(tmp_path / key / "response.json", dumps(response))
    atomic_write(tmp_path / key / "metadata.json", dumps({"request_sha256": key,
                 "response_sha256": digest(dumps(response)), "created_at": "2026-11-13T00:00:00+00:00"}))
    with patch("story_manhua.provider.capabilities", return_value=CAPS):
        assert CodexClient(tmp_path, settings()).recovery_candidates("scene_shots_v3", context)
        assert not CodexClient(tmp_path, settings(DEFAULT_PROFILE)).recovery_candidates("scene_shots_v3", context)


def test_new_project_pins_profile_and_old_project_defaults_to_inherit(tmp_path):
    source = tmp_path / "story.txt"
    source.write_text("A woman lifts a bowl.", encoding="utf-8")
    args = parser().parse_args(["init", "--project", str(tmp_path / "new"), "--story-file", str(source)])
    with patch("story_manhua.cli.read_settings", return_value=settings()):
        fresh = initialize(args)
    assert fresh.read()[0]["text_model_profile"] == DEFAULT_PROFILE
    old = legacy_project(tmp_path / "old")
    engine = Engine(old, None)
    engine.config, _, engine.state = old.read()
    assert role_settings(engine.effective_runtime(), "scene_shots_v3")["model"] == engine.config["runtime"]["model"]


def test_resume_changes_only_future_dispatch_policy_and_preserves_config_and_assets(tmp_path):
    project, model, images = legacy_project(tmp_path), PipelineModel(), VisualImages()
    run(project, model, images)
    original = (project.root / "project.json").read_bytes()
    assets = deepcopy(project.read()[2]["assets"])
    calls = len(model.calls), len(images.calls)
    args = parser().parse_args(["resume", "--project", str(project.root), "--text-model-profile", DEFAULT_PROFILE])
    state = run(project, model, images, text_model_profile=args.text_model_profile)
    assert (project.root / "project.json").read_bytes() == original
    assert state["assets"] == assets and calls == (len(model.calls), len(images.calls))
    engine = Engine(project, None)
    engine.config, _, engine.state = project.read()
    assert role_settings(engine.effective_runtime(), "scene_shots_v3")["model"] == "gpt-6.1-sol"
    state = run(project, model, images, text_model_profile="inherit")
    assert state["text_model_profile_override"] == "inherit"
    assert (project.root / "project.json").read_bytes() == original


def test_invalid_profile_is_not_silently_substituted():
    with pytest.raises(EngineError, match="Unknown text-model profile"):
        role_settings(settings("unknown-model-policy"), "scene_shots_v3")
