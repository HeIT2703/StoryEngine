"""Craft reaches real request paths without changing sources or completed editions."""

import json
from copy import deepcopy

from test_release_quality import ReleaseClient, release_project
from test_v3_10_upgrades import MicroClient, run

from novel_engine import micro_prompts
from novel_engine.drama import POLICY, guidance
from novel_engine.llm_client import CodexClient
from novel_engine.micro_revision import select_edition
from novel_engine.orchestrator import Engine
from novel_engine.util import digest, dumps


def transport(tmp_path, monkeypatch, executions):
    client = object.__new__(CodexClient)
    client.root = tmp_path / "calls"
    client.root.mkdir()
    client.settings = {"model": "fixture", "effort": "high", "call_policy": "micro_scene_v1"}
    client.caps = {"version": "fixture-only"}
    client.progress = lambda _: None

    def execute(self, role, prompt, request_hash, call_dir, response, metadata_path, **kwargs):
        executions.append(json.loads((call_dir / "request.json").read_text(encoding="utf-8")))
        value, _ = MicroClient().call("outro_cta", {})
        response.write_text(dumps(value), encoding="utf-8")
        metadata = {"request_sha256": request_hash, "response_sha256": digest(response.read_bytes()), "role": role}
        metadata_path.write_text(dumps(metadata), encoding="utf-8")
        return value, metadata

    monkeypatch.setattr(CodexClient, "_execute", execute)
    return client


def test_transport_sends_role_specific_craft_once_and_keeps_source_context_identical(tmp_path, monkeypatch):
    executions = []
    client = transport(tmp_path, monkeypatch, executions)
    source = {"shared_prefix": {"seed": "The child wants to keep the family together."},
              "chapters": [{"chapter": 1, "text": "A source passage, not a craft instruction."}]}
    before = deepcopy(source)
    for micro, roles in ((True, ("chapter_roadmap", "beat_writer", "literary_qa", "causality_audit",
                                "final_scene_patch", "outro_cta", "script_review", "state_extractor")),
                         (False, ("blueprint", "writer", "review", "audio_reader_review",
                                  "manuscript_edit_plan", "state_repair"))):
        client.settings["call_policy"] = "micro_scene_v1" if micro else "legacy_fixture"
        for role in roles:
            client.call(role, source)
            request = executions[-1]
            head, data = request["prompt"].split("\nDATA_JSON:\n", 1)
            expected = guidance(role)
            assert head.count("DRAMATIC CRAFT " + POLICY) == bool(expected), role
            assert not expected or expected in head, role
            assert json.loads(data)["chapters"] == source["chapters"]
            assert source == before
            assert request["schema"]  # The existing role output contract is retained.


def test_new_prompt_bypasses_old_transport_cache_but_source_and_cache_reuse_stay_stable(tmp_path, monkeypatch):
    executions = []
    client = transport(tmp_path, monkeypatch, executions)
    source = {"language": "vi", "chapters": [{"chapter": 1, "text": "The final source."}]}
    before = dumps(source)
    with monkeypatch.context() as patch:
        patch.setattr(micro_prompts, "drama_guidance", lambda role: "")
        client.call("outro_cta", source)
        assert client.call("outro_cta", source)[1]["cache_hit"]
    client.call("outro_cta", source)
    assert client.call("outro_cta", source)[1]["cache_hit"]
    assert len(executions) == 2
    assert executions[0]["prompt"] != executions[1]["prompt"]
    assert executions[0]["schema"] == executions[1]["schema"]
    assert dumps(source) == before


def test_completed_edition_is_preserved_when_craft_instructions_change(tmp_path, monkeypatch):
    store, client = release_project(tmp_path), ReleaseClient()
    assert run(store, client)["editorial_ready"]
    paths = [store.config_path, store.root / "output/full_novel.txt",
             store.root / "output/full_novel_audio.txt", store.root / "output/visual_handoff.json"]
    before = {p: p.read_bytes() for p in paths}
    pointer, calls = store.pointer(), len(client.calls)
    monkeypatch.setattr(micro_prompts, "drama_guidance", lambda role: "A different future craft policy.")
    assert run(store, client)["editorial_ready"]
    assert store.pointer() == pointer and len(client.calls) == calls
    assert all(p.read_bytes() == raw for p, raw in before.items())


def test_edition_comparison_covers_every_change_and_reuses_decisions(tmp_path):
    store, client = release_project(tmp_path), MicroClient()
    engine = Engine(store, client, progress=lambda _: None)
    original = [{"chapter": n, "text": f"Mở {n}.\n\n*Kết {n}*."} for n in range(1, 5)]
    candidate = deepcopy(original)
    candidate[0]["text"] += " Đã sửa."
    candidate[1]["text"] = "Mở khác.\n\nKết khác."
    linked = {"chapters": [2, 4], "description": "A cross-chapter consequence"}
    unrelated = {"chapters": [4], "description": "A finding outside the chapter and its transitions"}
    audit = {"report": {"verdict": "REPAIR_NEEDED", "summary": "Whole-story conclusion",
                        "issues": [linked, linked, unrelated]}}
    root = tmp_path / "comparison"

    assert select_edition(engine, root, original, candidate, audit, audit)[0]
    contexts = [c for role, c in client.contexts if role == "edition_selection"]
    assert [c["paired_passages"][0]["chapter"] for c in contexts] == [1, 2]
    assert all(len(c["paired_passages"]) == 1 and c["changed_chapters"] == [1, 2] for c in contexts)
    assert contexts[0]["neighbor_boundaries"] == [
        {"chapter": 2, "boundary": "opening", "original": "Mở 2.", "candidate": "Mở khác."},
    ]
    assert contexts[1]["neighbor_boundaries"][-1]["shared_text"] == "Mở 3."
    assert all(c["original_audit"]["issues"] == [linked] for c in contexts)
    assert all(c["original_audit"]["summary"] == "Whole-story conclusion" for c in contexts)
    assert select_edition(engine, root, original, candidate, audit, audit)[0]
    assert client.calls.count("edition_selection") == 2
    assert select_edition(engine, tmp_path / "unchanged", original, original, audit, audit) == (False, [])
