from copy import deepcopy
from types import SimpleNamespace

import pytest
from test_v3_10_upgrades import MicroClient, micro_blueprint, project, run

from novel_engine.canon import foundation
from novel_engine.memory import request_view
from novel_engine.micro import chapter_prefix, final_extract
from novel_engine.operations import Ledger
from novel_engine.orchestrator import Engine
from novel_engine.request_context import prepare
from novel_engine.source_memory import POLICY
from novel_engine.util import EngineError, digest


def test_focused_view_keeps_exact_evidence_and_original_source():
    old_text = "Hai khía mở cửa.\n\n" + ("Chi tiết nền cũ. " * 200)
    records = [
        {"chapter": 1, "text": old_text, "summary": "Nguồn mở đầu."},
        {"chapter": 2, "text": "Đoạn liền trước.", "summary": "Nguồn gần nhất."},
    ]
    store = SimpleNamespace(chapter_records=lambda: records, pointer=lambda: {"revision": "source"})
    context = {
        "chapter_prefix": {"chapter": 3, "prior_canon": {"facts": {"gate": "The latch"}}},
        "literary_qa": {"issues": [{"evidence": "Chương 1 ghi “Hai khía mở cửa.”"}]},
    }
    focused = request_view(store, context, focused=True)
    packed, receipt = prepare("beat_repair", focused)
    scope = packed["chapter_prefix"]
    assert receipt["source_memory_policy"] == POLICY
    assert scope["prior_chapters"][0] == {"chapter": 1, "summary": "Nguồn mở đầu."}
    assert scope["prior_chapters"][1] == records[1]
    assert scope["prior_canon"] == context["chapter_prefix"]["prior_canon"]
    excerpt = scope["history_evidence"][0]
    assert old_text[excerpt["start"]:excerpt["end"]] == excerpt["text"] == "Hai khía mở cửa."
    assert excerpt["chapter_sha256"] == digest(old_text)
    assert request_view(store, context)["chapter_prefix"]["prior_chapters"] == records
    assert records[0]["text"] == old_text


def test_engine_expands_once_without_charging_a_technical_failure(tmp_path):
    store = project(tmp_path, request_memory_policy=POLICY)
    store.chapter_records = lambda: [
        {"chapter": 1, "text": "Older prose. " * 500, "summary": "Prior."},
        {"chapter": 2, "text": "Latest prose.", "summary": "Latest."},
    ]
    store.pointer = lambda: {"revision": "verified"}

    class Client(MicroClient):
        def call(self, role, context, attempt=0):
            if context.get("source_memory_contract"):
                assert "text" not in context["chapter_prefix"]["prior_chapters"][0]
                return {}, {"missing_source": "Previous custody", "request_sha256": "short",
                            "usage": {"input_tokens": 100, "output_tokens": 1}}
            assert "text" in context["chapter_prefix"]["prior_chapters"][0]
            return super().call(role, context, attempt)

    value, metadata = Engine(store, Client(), progress=lambda _: None).call("beat_writer", {
        "chapter": 3, "beat_index": 1, "chapter_prefix": {"chapter": 3, "prior_canon": {}},
    })
    assert value["chapter"] == 3 and metadata["expanded_from_request_sha256"] == "short"
    entries = Ledger(store.root).read()["attempts"]
    assert [entry["status"] for entry in entries] == ["expanded", "success"]
    assert entries[0]["missing_source"] == "Previous custody"


@pytest.mark.parametrize("needs_more_source", [False, True])
def test_revision_context_rejection_uses_source_excerpts_once(tmp_path, needs_more_source):
    store = project(tmp_path)
    records = [
        {"chapter": 1, "text": "Cầu gỗ bắc qua khe.\n\n" + "Older prose. " * 500, "summary": "Prior."},
        {"chapter": 2, "text": "Latest prose.", "summary": "Latest."},
    ]
    store.chapter_records = lambda: records
    store.pointer = lambda: {"revision": "verified"}
    response = {
        "chapter": 3, "title": "Chạy qua cầu",
        "edits": [{"first_paragraph": "p00001", "last_paragraph": "p00001", "replacement": "New prose."}],
    }

    class Client:
        def call(self, role, context, attempt=0):
            scope = context["chapter_prefix"]
            if not context.get("source_memory_contract"):
                assert scope["prior_chapters"] == records
                raise EngineError("UPSTREAM_CONTEXT", "Provider rejected the full source")
            assert scope["prior_chapters"][-1] == records[-1]
            assert scope["history_evidence"][0]["text"] == "Cầu gỗ bắc qua khe."
            assert context["paragraphs"] == [{"id": "p00001", "text": "Current prose."}]
            if needs_more_source:
                return {}, {"missing_source": "Nguồn về lính gác"}
            return response, {}

    engine = Engine(store, Client(), progress=lambda _: None)
    context = {
        "chapter_prefix": {
            "chapter": 3, "prior_canon": {"facts": {}},
            "editorial_revision": {"current_change": {"reason": "Đối chiếu “Cầu gỗ bắc qua khe.”"}},
        },
        "paragraphs": [{"id": "p00001", "text": "Current prose."}],
    }
    if needs_more_source:
        with pytest.raises(EngineError, match="Nguồn về lính gác") as exc:
            engine.call("final_scene_patch", context)
        assert exc.value.code == "UPSTREAM_CONTEXT"
        expected = ["failed", "expanded"]
    else:
        value, metadata = engine.call("final_scene_patch", context)
        assert value == response
        assert metadata["source_context_recovery"] == "UPSTREAM_CONTEXT"
        expected = ["failed", "success"]
    assert [entry["status"] for entry in Ledger(store.root).read()["attempts"]] == expected


class PilotClient(MicroClient):
    def __init__(self, *, pair_error=False, **kwargs):
        super().__init__(**kwargs)
        self.pair_error = pair_error

    def call(self, role, context, attempt=0):
        if role == "state_extractor_patch_v1":
            assert "custody_evidence_rule" in context
            assert "memory_summary" not in context["chapter_prefix"]
            result, metadata = super().call("state_extractor", context, attempt)
            self.calls[-1] = role
            return result, metadata
        if role == "beat_pair":
            self.calls.append(role)
            if self.pair_error:
                raise EngineError("UPSTREAM_CONTEXT", "Fixture provider rejected the pair")
            chapter = context["chapter"]
            return {"beats": [
                {"chapter": chapter, "beat_index": index, "chapter_title": f"Chapter {chapter}",
                 "beat_text": f"Paired prose chapter {chapter}, beat {index}.", "ends_with_hook": False}
                for index in context["beat_indices"]
            ]}, {"role": role, "usage": {"input_tokens": 10, "output_tokens": 5}}
        return super().call(role, context, attempt)


@pytest.mark.parametrize("pair_error", [False, True])
def test_paired_beats_complete_or_fall_back_and_resume(tmp_path, pair_error):
    store = project(tmp_path, beat_writing_policy="adjacent_pair_v1")
    client = PilotClient(pair_error=pair_error)
    status = run(store, client)
    assert status["script_complete"]
    assert client.calls.count("beat_pair") == 1
    assert ("Paired prose chapter 1, beat 1." in store.manuscript()) is not pair_error
    call_count = len(client.calls)
    assert run(store, client)["script_complete"]
    assert len(client.calls) == call_count


def test_reuse_canon_only_with_matching_extraction_inputs(tmp_path):
    store = project(tmp_path, request_memory_policy=POLICY, state_patch_policy="character_field_patch_v1")
    config = store.config()
    state = foundation(micro_blueprint(), config)
    store.commit(state, None, "foundation")
    client = PilotClient()
    engine = Engine(store, client, progress=lambda _: None)
    prefix = chapter_prefix(store, state, 1, config)
    literary, _ = MicroClient().call("literary_qa", prefix)
    text = "Cảnh đã được kiểm thử."
    first, qa = final_extract(engine, state, 1, text, literary, prefix, tmp_path / "first")
    reusable = {"qa": qa, "revision": "source"}
    changed = deepcopy(prefix)
    changed["chapter_prefix"]["memory_summary"] = "Only the reporting summary changed."
    second, second_qa = final_extract(
        engine, state, 1, text, literary, changed, tmp_path / "second", reusable_source=reusable
    )
    assert second == first
    assert second_qa["reused_extraction_from_revision"] == "source"
    assert client.calls.count("state_extractor_patch_v1") == 1
    changed["chapter_prefix"]["prior_canon"]["time_mark"] = "Meaningful changed input."
    _, third_qa = final_extract(
        engine, state, 1, text, literary, changed, tmp_path / "third", reusable_source=reusable
    )
    assert "reused_extraction_from_revision" not in third_qa
    assert client.calls.count("state_extractor_patch_v1") == 2
