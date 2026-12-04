"""Release decisions follow agents; delivery, source bytes and repair limits survive."""

import json
from copy import deepcopy

import pytest
from test_v3_10_upgrades import MicroClient, project, run

from novel_engine.editorial import load_checked
from novel_engine.framing import current_framing
from novel_engine.release_quality import CAUSAL_DOMAINS, POLICY, release_ready
from novel_engine.script_editor import script_contexts
from novel_engine.util import EngineError, digest, load_json


def issue(severity="major"):
    return {"severity": severity, "category": "continuity", "chapters": [2],
            "description": "A consequential object changes holder without a transfer.",
            "evidence": "Chapter two fixture before/after states.",
            "recommendation": "Show the transfer or use a distinct copy."}


class ReleaseClient(MicroClient):
    def __init__(self, *, causal_problem=False, framing_problem=False, persistent=False,
                 body_problem=False, fail_script_once=False, **kwargs):
        super().__init__(**kwargs)
        self.causal_problem, self.framing_problem = causal_problem, framing_problem
        self.persistent, self.body_problem = persistent, body_problem
        self.fail_script_once = fail_script_once
        self.script_reads = 0

    def call(self, role, context, attempt=0):
        if role not in ("causality_audit", "script_review", "framing_repair"):
            return super().call(role, context, attempt)
        self.calls.append(role)
        self.contexts.append((role, deepcopy(context)))
        if role == "causality_audit":
            value = {"verdict": "REPAIR_NEEDED" if self.causal_problem else "PASS",
                     "summary": "Fixture independent causal judgment.",
                     "issues": [issue()] if self.causal_problem else [],
                     "traces": {key: {"subject": "Fixture source chain", "assessment": "supported",
                                      "evidence_points": [], "bridge_evidence": "Fixture explicitly establishes the bridge.",
                                      "conclusion": "Fixture judgment only."} for key in CAUSAL_DOMAINS}}
        elif role == "script_review":
            if self.fail_script_once:
                self.fail_script_once = False
                raise EngineError("FIXTURE_INTERRUPTED", "Synthetic release-review outage")
            self.script_reads += 1
            bad = self.framing_problem and (self.persistent or self.script_reads == 1)
            value = {"verdict": "REPAIR_NEEDED" if bad or self.body_problem else "PASS",
                     "summary": "Fixture one-listen judgment.",
                     "framing_issues": [{"severity": "major", "scope": "boundary",
                                         "repair_kind": "text",
                                         "description": "Opening transition is repeated.",
                                         "evidence": "Fixture intro and chapter start.",
                                         "recommendation": "Use a distinct bridge in the intro."}] if bad else [],
                     "body_issues": [issue()] if self.body_problem else [],
                     "pauses": [{"segment_id": "outro", "after_paragraph": 1, "seconds": 2.4}]}
        else:
            value = {"intro": deepcopy(context["intro"]), "outro": deepcopy(context["outro"])}
            value["intro"]["hook_text"] += " Đây là cầu nối riêng do agent sửa."
            value["outro"]["outro_text"] = (
                "Căn nhà còn sáng đèn, và cả gia đình đã trở về bên nhau. " * 2
                + "\n\nBạn nhớ điều gì nhất?\n\nCảm ơn bạn đã lắng nghe, hãy đăng ký kênh."
            )
        return value, {"role": role, "fixture": True,
                       "usage": {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5}}


def release_project(tmp_path, **changes):
    return project(tmp_path, release_review_policy=POLICY, **changes)


def test_independent_causal_finding_survives_positive_literary_review(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient(causal_problem=True)
    status = run(store, client)
    audit = store.editorial_review()
    assert audit["effective_verdict"] == "REPAIR_NEEDED"
    assert issue() in audit["report"]["issues"]
    assert audit["causality_audit"]["issues"] == [issue()]
    assert status["body_complete"] and status["script_complete"]
    assert status["phase"] == "COMPLETED_WITH_FINDINGS" and not status["editorial_ready"]


def test_combined_findings_are_not_lost_at_one_lane_schema_limit(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient(causal_problem=True)
    delegate = client.call

    def many_findings(role, context, attempt=0):
        value, meta = delegate(role, context, attempt)
        if role == "causality_audit":
            value["issues"] = [{**issue(), "description": f"Independent causal defect {n}"} for n in range(13)]
        return value, meta

    client.call = many_findings
    status = run(store, client)
    assert len(store.editorial_review()["report"]["issues"]) == 13
    assert status["script_complete"] and not status["editorial_ready"]


def test_later_beat_receives_earlier_disclosure_beyond_old_tail(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient()
    delegate = client.call

    def long_scene(role, context, attempt=0):
        value, meta = delegate(role, context, attempt)
        if role == "beat_writer" and context["beat_index"] == 1:
            value["beat_text"] = "A witnessed secret disclosure. " + "Một chi tiết của cảnh. " * 200
        return value, meta

    client.call = long_scene
    run(store, client)
    later = next(c for role, c in client.contexts if role == "beat_writer" and c["beat_index"] == 3)
    assert "A witnessed secret disclosure." in later["previous_beats_text"]
    assert len(later["previous_beats_text"].split()) > 500
    assert "previous_beats_tail" not in later


def test_assembled_review_reads_exact_normalized_delivery_and_pauses(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient(framing_problem=True)
    status = run(store, client)
    assert status["editorial_ready"]
    full, contexts, _ = script_contexts(store, current_framing(store))
    assert full == (store.root / "output/full_novel_audio.txt").read_text(encoding="utf-8")
    assert contexts[0]["chapters"][0]["text"].startswith("Chương một.")
    chunks = [json.loads(x) for x in (store.root / "output/audio/audio_chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(c.get("pause_authority") == "script_review_agent" and c["pause_after_seconds"] == 2.4 for c in chunks)
    for chunk in chunks:
        assert full[chunk["start"]:chunk["end"]] == chunk["text"]
    assert "<break" not in full


def test_framing_correction_preserves_body_and_reuses_review_on_resume(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient(framing_problem=True)
    run(store, client)
    before = store.manuscript().encode()
    calls = len(client.calls)
    assert client.calls.count("framing_repair") == 1
    assert "do agent sửa" in (store.root / "output/audio/00_intro.txt").read_text(encoding="utf-8")
    run(store, client)
    assert len(client.calls) == calls and store.manuscript().encode() == before
    assert load_json(store.root / "output/script_review.json")["framing_repairs_used"] == 1


def test_pause_only_finding_never_spends_a_model_call_rewriting_prose(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient()
    delegate = client.call
    reads = 0

    def pause_only(role, context, attempt=0):
        nonlocal reads
        value, meta = delegate(role, context, attempt)
        if role == "script_review":
            reads += 1
            if reads == 1:
                value.update(verdict="REPAIR_NEEDED", framing_issues=[{
                    "severity": "minor", "scope": "outro", "repair_kind": "pause",
                    "description": "A little afterglow is needed.", "evidence": "Fixture coda boundary.",
                    "recommendation": "Apply the selected pause metadata only."}])
            else:
                assert any(p["segment_id"] == "outro" and p["pause_after_seconds"] == 2.4
                           for p in context["existing_pauses"])
        return value, meta

    client.call = pause_only
    status = run(store, client)
    assert status["editorial_ready"] and reads == 2
    assert "framing_repair" not in client.calls


def test_framing_findings_do_not_create_unbounded_repairs_or_withhold_script(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient(framing_problem=True, persistent=True)
    status = run(store, client)
    assert client.calls.count("framing_repair") == 2
    assert client.script_reads == 3
    assert status["script_complete"] and not status["editorial_ready"]
    assert status["script_review_verdict"] == "REPAIR_NEEDED"
    assert status["phase"] == "COMPLETED_WITH_FINDINGS"
    count = len(client.calls)
    run(store, client)
    assert len(client.calls) == count


def test_body_defect_is_not_hidden_by_rewriting_framing(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient(body_problem=True)
    status = run(store, client)
    assert status["script_complete"] and not status["editorial_ready"]
    assert "framing_repair" not in client.calls
    assert load_json(store.root / "output/script_review.json")["report"]["body_issues"] == [issue()]


def test_late_chapter_finding_uses_only_remaining_whole_story_rounds(tmp_path):
    store = release_project(tmp_path, final_revision_budget=2)
    client = ReleaseClient(body_problem=True)
    status = run(store, client)
    assert store.final_revision_count() == 2
    assert client.calls.count("final_scene_patch") == 2
    assert status["script_complete"] and not status["editorial_ready"]
    assert "framing_repair" not in client.calls


def test_failed_selection_delivers_without_reentering_a_stale_checkpoint(tmp_path):
    store = release_project(tmp_path, final_revision_budget=2)
    client = ReleaseClient(causal_problem=True, body_problem=True)
    delegate = client.call
    selections = 0

    def fail_selection(role, context, attempt=0):
        nonlocal selections
        if role == "edition_selection":
            selections += 1
            if selections == 1:
                raise EngineError("UPSTREAM_CONTEXT", "Provider rejected the paired edition")
        return delegate(role, context, attempt)

    client.call = fail_selection
    status = run(store, client)
    assert status["phase"] == "COMPLETED_WITH_FINDINGS"
    assert status["script_complete"] and status["exports_current"]
    assert selections == 1 and store.final_revision_count() == 0
    checkpoint = next((store.root / "temp/final_revision").glob("*/round_1/checkpoint.json"))
    assert load_checked(checkpoint)["source_revision"] == store.pointer()
    interruption = load_json(store.root / "output/editorial_interruption.json")
    assert interruption["code"] == "UPSTREAM_CONTEXT" and interruption["source_revision"] == store.pointer()
    assert load_json(store.root / "output/script_review.json")["report"]["body_issues"] == [issue()]

    run(store, client)
    assert store.final_revision_count() == 2
    assert not (store.root / "output/editorial_interruption.json").exists()
    assert client.calls.count("manuscript_edit_plan") == 2  # cached first edition plan plus round two
    assert store.editorial_review()["report"]["issues"].count(issue()) == 1

def test_full_script_context_ignores_obsolete_limit_and_preserves_spoken_text(tmp_path, monkeypatch):
    store, client = release_project(tmp_path), ReleaseClient()
    run(store, client)
    framing = current_framing(store)
    full, contexts, shared = script_contexts(store, framing)
    chapters = contexts[0]["chapters"]
    settings = store.config()
    monkeypatch.setattr(store, "config", lambda: {**settings, "editorial_context_char_limit": 1})
    same_full, parts, _ = script_contexts(store, framing)
    assert len(parts) == 1 and parts[0]["mode"] == "full"
    assert [c for p in parts for c in p["chapters"]] == chapters
    assert full == same_full


def test_release_outage_preserves_complete_script_and_resume_only_finishes_review(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient(fail_script_once=True)
    first = run(store, client)
    assert first["script_complete"] and not first["editorial_ready"]
    before = digest((store.root / "output/full_novel_audio.txt").read_bytes())
    assert first["script_review_verdict"] == "PENDING"
    second = run(store, client)
    assert second["editorial_ready"]
    assert before == digest((store.root / "output/full_novel_audio.txt").read_bytes())
    assert client.calls.count("intro_hook") == client.calls.count("outro_cta") == 1


@pytest.mark.parametrize("changed_part", ["text", "pauses"])
def test_changed_framing_cannot_reuse_a_positive_release_receipt(tmp_path, changed_part):
    from novel_engine.editorial import save_checked

    store, client = release_project(tmp_path), ReleaseClient()
    run(store, client)
    path = store.root / "temp/framing/current.json"
    data = load_checked(path)
    if changed_part == "text":
        data["intro"]["hook_text"] += " A changed framing sentence."
    else:
        data["pauses"][0]["seconds"] = 3.5
    save_checked(path, data)
    assert not release_ready(store)


@pytest.mark.parametrize("new_policy", [False, True])
def test_quality_policy_does_not_reset_or_expand_whole_story_budget(tmp_path, new_policy):
    store = (release_project if new_policy else project)(tmp_path, final_revision_budget=2)
    client = ReleaseClient(causal_problem=True)
    run(store, client)
    assert store.final_revision_count() == (2 if new_policy else 0)
    assert store.status()["script_complete"]
    assert client.calls.count("causality_audit") == (3 if new_policy else 0)
