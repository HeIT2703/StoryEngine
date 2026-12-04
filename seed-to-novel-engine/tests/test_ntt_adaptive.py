"""Regression coverage for scoped requests and reference reconciliation."""

from copy import deepcopy
from pathlib import Path

import pytest
from test_release_quality import ReleaseClient, issue, release_project
from test_v3_10_upgrades import MicroClient, project, run

from novel_engine.editorial import reconcile_findings
from novel_engine.prose_patch import remap_beat_spans
from novel_engine.operations import Ledger
from novel_engine.orchestrator import Engine
from novel_engine.provider_routing import resolve
from novel_engine.source_memory import TARGETED_POLICY
from novel_engine.util import EngineError


def test_bad_audit_link_corrects_only_the_missing_id_without_rereading_book():
    original = {**issue(), "source_ids": ["c02-p00001"]}
    other = {**issue(), "description": "A different major error.", "source_ids": ["c02-p00002"]}
    value = {"report": {"verdict": "REPAIR_NEEDED", "issues": [
        {**issue(), "source_issue_ids": ["g1-i2"]},
        {**issue("minor"), "description": "Minor phrasing.", "source_issue_ids": ["g1-i1"]},
    ]}, "reread": [], "dismissed": []}
    material = {"g1-i1": original, "g1-i2": other}
    before = deepcopy(value)

    def review(packet, role, record, check):
        assert role == "audit_finding_reconcile"
        assert packet["unresolved"] == {"g1-i1": original}
        assert not {"seed", "chapters", "segment_reports"} & packet.keys()
        assert "c02-p00001" in packet["source_paragraphs"]
        assert len(packet["available_targets"]) == 1
        response = {"decisions": [{
            "id": "g1-i1", "action": "retain", "target_id": "", "reason": "No frozen finding resolves this transfer.",
        }]}
        check(response)
        return response, {"role": role}

    report, receipt, calls = reconcile_findings(value, material, {"c02-p00001": "Exact source."}, review)
    assert value == before
    assert report["issues"][-1] == issue()
    assert receipt["unresolved_after_synthesis"] == ["g1-i1"]
    assert [r["action"] for r in receipt["material_dispositions"]] == ["retain", "link"]
    assert calls == [{"role": "audit_finding_reconcile"}]


def test_failed_reconcile_preserves_major_finding_under_pass_report():
    value = {"report": {"verdict": "PASS", "issues": []}, "reread": [], "dismissed": []}

    def fails(*args, **kwargs):
        raise EngineError("MODEL_SCHEMA", "Repeated broken JSON")

    report, receipt, _ = reconcile_findings(value, {"g1-i1": {**issue(), "source_ids": ["c02-p00001"]}},
                                           {"c02-p00001": "Exact source."}, fails)
    assert report == {"verdict": "REPAIR_NEEDED", "issues": [issue()]}
    assert receipt["reconcile_error"] == "MODEL_SCHEMA"


@pytest.mark.parametrize("bad_range", [False, True])
def test_focused_range_supplies_only_named_paragraph_and_records_retry(tmp_path, bad_range):
    store = project(tmp_path, request_memory_policy=TARGETED_POLICY)
    store.chapter_records = lambda: [
        {"chapter": 1, "summary": "Before.", "text": "Old filler. " * 400 + "\n\nActual key handoff.\n\nUnrelated ending."},
        {"chapter": 2, "summary": "Latest.", "text": "Complete previous chapter."},
    ]
    store.pointer = lambda: {"revision": "fixed"}

    class RangeClient(MicroClient):
        def call(self, role, context, attempt=0):
            assert context["source_memory_contract"] == TARGETED_POLICY
            if context["source_request_stage"] == "initial":
                wrong = bad_range and "format_recovery" not in context
                return {}, {"missing_source": "Verify the original handoff", "missing_source_ranges": [{
                    "chapter": 1, "first_paragraph": "p00099" if wrong else "p00002",
                    "last_paragraph": "p00099" if wrong else "p00002",
                }]}
            assert [block["text"] for row in context["requested_sources"] for block in row["paragraphs"]] == [
                "Actual key handoff.",
            ]
            assert "text" not in context["chapter_prefix"]["prior_chapters"][0]
            assert context["chapter_prefix"]["prior_chapters"][1]["text"] == "Complete previous chapter."
            return super().call(role, context, attempt)

    engine = Engine(store, RangeClient(), progress=lambda _: None)
    value, metadata = engine.call("beat_writer", {
        "chapter": 3, "beat_index": 1, "chapter_prefix": {"chapter": 3, "prior_canon": {}},
    })
    assert value["chapter"] == 3
    assert len(metadata["supplied_source_ranges"]) == 1
    marks = [x["status"] for x in Ledger(store.root).read()["attempts"]]
    assert marks == (["failed", "expanded", "success"] if bad_range else ["expanded", "success"])


def test_scoped_scene_patch_keeps_neighboring_prose_and_avoids_full_rewrite(tmp_path):
    store = release_project(tmp_path, request_memory_policy=TARGETED_POLICY)
    client = ReleaseClient(repair_beat=2)
    delegate = client.call
    marked = ("The guard slowly reads the seal on the box and gives the box to Mai.\n\n"
              "Mai turns the box over and calls out the name printed on the yellow paper.")
    candidate = "After the guard hands her the box, Mai leaves through the rear door."
    untouched = "Her brother walks along the canal humming the song she taught him."

    def call(role, context, attempt=0):
        if role == "scene_repair_patch_v2":
            client.calls.append(role)
            assert context["beat_indices"] == [1, 2]
            assert context["pending_beat_indices"] == [2]
            return {"edits": [{"beat_index": 2, "first_paragraph": "p00001",
                               "last_paragraph": "p00002", "replacement": candidate}],
                    "needs_full_rewrite": [], "decision_notes": "Advance after the handoff."}, {"role": role}
        value, meta = delegate(role, context, attempt)
        if role == "beat_writer" and context["chapter"] == 1 and context["beat_index"] in (1, 2):
            value["beat_text"] = marked if context["beat_index"] == 1 else marked + "\n\n" + untouched
        if role == "literary_qa" and client.calls.count("scene_repair_patch_v2"):
            value.update(verdict="PASS", issues=[], failed_beat_indices=[])
        return value, meta

    client.call = call
    assert run(store, client)["script_complete"]
    text = store.chapter_records()[0]["text"]
    assert all(t in text for t in (marked, candidate, untouched))
    assert text.count(marked) == 1
    assert client.calls.count("scene_repair_patch_v2") == 1
    assert "beat_repair" not in client.calls


def test_ntt_profile_raises_effort_by_role_and_only_final_chapter_for_writer(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "docs/novel-nttcodex-adaptive-routing.json"
    monkeypatch.setenv("STORYENGINE_ROUTING_FILE", str(path))
    assert resolve({}, "beat_writer", "A")["effort"] == "medium"
    assert resolve({}, "beat_writer", "A", {"is_final_chapter": True})["effort"] == "high"
    assert resolve({}, "intro_hook", "A")["effort"] == "high"
    assert resolve({}, "causal_audit_synthesis_v2", "A")["effort"] == "high"
    assert resolve({}, "audit_finding_reconcile", "A")["effort"] == "medium"
    assert resolve({}, "state_extractor_patch_v1", "A")["provider_id"] == "proxypal"


def test_noop_scene_patch_retains_findings_without_rerunning_identical_qa(tmp_path):
    store = release_project(tmp_path, request_memory_policy=TARGETED_POLICY)
    client = ReleaseClient(repair_beat=2)
    original = client.call

    def call(role, context, attempt=0):
        if role == "scene_repair_patch_v2":
            client.calls.append(role)
            return {"edits": [], "needs_full_rewrite": [], "decision_notes": "No safe local change."}, {}
        return original(role, context, attempt)

    client.call = call
    result = run(store, client)
    assert result["script_complete"]
    assert result["phase"] == "COMPLETED_WITH_FINDINGS"
    assert client.calls.count("scene_repair_patch_v2") == 1


def test_revision_preserves_pause_at_a_surviving_boundary():
    before = "Mai chờ.\n\nKhóa đã mở.\n"
    after = "Mai giữ chìa.\n\nKhóa đã mở.\n"
    start = before.index("Khóa")
    pause = {"beat_index": 2, "source_start": start, "source_end": len(before.rstrip()),
             "ad_break_hook": False, "pause_after_seconds": 1.3}
    assert remap_beat_spans(before, after, [pause]) == [
        {**pause, "source_start": after.index("Khóa"), "source_end": len(after.rstrip())},
    ]
    assert not remap_beat_spans(before, "Mai giữ chìa.\n\nCửa vẫn khóa.\n", [pause])
