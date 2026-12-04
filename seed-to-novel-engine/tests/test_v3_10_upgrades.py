"""Protocol invariants for the 4.0 policies; synthetic text is not a quality score."""

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fixtures import blueprint, report
from fixtures import config as legacy_config
from test_reader_quality import reader_report

from novel_engine.audio import CHECKS
from novel_engine.audio_script import breath_chunks
from novel_engine.canon import apply_delta, foundation
from novel_engine.cli import parser
from novel_engine.config import make_config
from novel_engine.editorial import load_checked
from novel_engine.framing import current_framing, ensure_framing
from novel_engine.micro import apply_patch, chapter_prefix
from novel_engine.micro_prompts import prompt
from novel_engine.micro_revision import revise_once
from novel_engine.operations import Ledger, circuit
from novel_engine.orchestrator import Engine
from novel_engine.plan_integrity import REFERENCE_ROLE
from novel_engine.schemas import validate
from novel_engine.storage import Store
from novel_engine.tts_normalizer import normalize, spoken_units
from novel_engine.util import EngineError, atomic_write, digest, dumps, load_json


def micro_blueprint(total=2):
    value = blueprint(total)
    value["narrative_frame"] = "chronological"
    for chapter in value["chapters"]:
        for beat in chapter["beats"]:
            beat.update(turn="A fixture choice", subtext_tension="", ad_break_hook=False)
    return value


class MicroClient:
    def __init__(self, total=2, repair_beat=None, interrupt=None, selection="candidate", edited_chapter=1, bad_state=False):
        self.total, self.repair_beat, self.interrupt = total, repair_beat, interrupt
        self.selection, self.edited_chapter, self.bad_state = selection, edited_chapter, bad_state
        self.calls, self.contexts = [], []
        self.audits = 0

    def call(self, role, context, attempt=0):
        self.calls.append(role)
        self.contexts.append((role, deepcopy(context)))
        if self.interrupt == role:
            self.interrupt = None
            raise EngineError("FIXTURE_INTERRUPTED", "Synthetic interruption")
        bp = micro_blueprint(self.total)
        chapter = context.get("chapter_prefix", context.get("context", {})).get("chapter", 1)
        if role == "world_and_cast":
            value = {k: v for k, v in bp.items() if k not in ("chapters", "threads")}
        elif role == "chapter_roadmap":
            value = {k: bp[k] for k in ("chapters", "threads")}
        elif role == "micro_arc":
            value = {"chapters": bp["chapters"][context["first"] - 1:context["last"]]}
        elif role == "plan_review":
            value = {"verdict": "PASS", "summary": "Fixture plan", "seed_anchors": [], "seed_promises": [{"id": "core", "promise": "Fixture promise", "importance": "core", "planned_delivery": "Final chapter"}], "issues": []}
        elif role in ("beat_writer", "beat_repair"):
            n, index = context["chapter"], context["beat_index"]
            value = {"chapter": n, "beat_index": index, "chapter_title": f"Test {n}", "beat_text": (f"{'REPAIRED' if role == 'beat_repair' else 'DRAFT'} chapter {n} beat {index}. " + "Đây là văn bản thử nghiệm giao thức. " * 8), "ends_with_hook": False}
        elif role == "literary_qa":
            value = {k: v for k, v in report(chapter, chapter == self.total).items() if k not in ("summary", "memory_summary", "state_delta")}
            value["scores"]["audio_clarity"] = 3
            value.update(failed_beat_indices=[], pause_after_beat_indices=[], audio_clear=True)
            text = dumps(context.get("chapter_beats", context.get("chapter_text", "")))
            if self.repair_beat and chapter == 1 and "REPAIRED" not in text:
                value.update(verdict="REPAIR_NEEDED", failed_beat_indices=[self.repair_beat])
                value["issues"] = [{"severity": "major", "category": "audio_clarity", "description": "Fixture speaker ambiguity", "evidence": "Faithful paraphrase", "recommendation": "Clarify speaker", "beat_index": self.repair_beat}]
        elif role == "state_extractor":
            value = {k: v for k, v in report(chapter, chapter == self.total).items() if k in ("summary", "memory_summary", "state_delta")}
            value["state_delta"]["archived_fact_ids"] = []
            if self.bad_state:
                value["state_delta"]["character_changes"] = [{"character_id": "testre", "location_id": "lab", "condition": "healthy", "alive": True, "rank": "test", "skills": [], "evidence": "Fixture source event"}]
        elif role == "state_repair_v2":
            value = deepcopy(context["state_delta"])
            value["character_changes"][0]["character_id"] = "tester"
        elif role == "audio_reader_review":
            self.audits += 1
            value = reader_report()
            value["issues"] = []
            value["audio_experience"] = {"checks": {k: {"assessment": "adequate", "observation": "Fixture observation", "evidence": "Paraphrased source"} for k in CHECKS}, "continuity_anchors": []}
        elif role == "intro_hook":
            hook = "Chỉ còn một đêm để giữ lại gia đình. " + "Đây là nội dung giả lập để kiểm tra giao thức, không phải truyện thật. " * 6
            value = {"hook_text": hook, "hook_technique": "emotional_stakes", "bridge_sentence": "Chỉ còn một đêm để giữ lại gia đình.", "titles": [f"Tiêu đề thử {n}" for n in range(5)], "thumbnail_texts": ["Giữ lại một mái nhà", "Một lần được trở về", "Trước khi trời sáng lên"], "suitability_notes": []}
        elif role == "outro_cta":
            value = {"outro_text": "Một mái nhà vẫn chờ người trở về. " * 5 + "Bạn nghĩ gì về lựa chọn ấy? Cảm ơn bạn đã nghe, hãy đăng ký kênh.", "emotional_aftermath": "Một mái nhà vẫn chờ người trở về.", "question": "Bạn nghĩ gì về lựa chọn ấy?", "cta_included": True, "pinned_comment": "Bạn nghĩ gì về lựa chọn cuối?"}
        elif role == "manuscript_edit_plan":
            value = {"summary": "A fixture local revision", "story_contract": bp["story_contract"], "seed_anchors": [], "chapters": [{"chapter": n, "revise": n == self.edited_chapter, "change_brief": "Local fixture change"} for n in range(1, self.total + 1)]}
        elif role == "final_chapter_repair":
            value = deepcopy(context["draft"])
            value["text"] += "\nĐây là câu được sửa có chủ đích.\n"
        elif role == "final_scene_patch":
            last = context["paragraphs"][-1]
            value = {"chapter": context["chapter"], "title": context["title"], "edits": [{
                "first_paragraph": last["id"], "last_paragraph": last["id"],
                "replacement": last["text"] + "\nĐây là câu được sửa có chủ đích.\n"}]}
        elif role == "edition_selection":
            value = {"selected": self.selection, "reason": "Agent fixture comparison", "resolved_findings": [], "regressions": ["Fixture regression"] if self.selection == "original" else [], "evidence": ["Chapter-bound source comparison"]}
        else:
            raise AssertionError(role)
        return value, {"role": role, "fixture": True, "usage": {"input_tokens": 10, "cached_input_tokens": 2, "output_tokens": 5}}


def project(tmp_path, total=2, **changes):
    settings = make_config(b"Technical fixture only.", "vi", ["Family", "Healing"], "30m", final_revision_budget=0)
    settings.pop("release_review_policy")  # Pinned 4.0 behavior; release-policy tests opt in separately.
    settings.update(total_chapters=total, chapter_target=48, **changes)
    settings["runtime"] = {**legacy_config()["runtime"], "call_policy": "micro_scene_v1"}
    store = Store(tmp_path / "project")
    store.initialize(settings, b"Technical fixture only.")
    return store


def run(store, client):
    return Engine(store, client, progress=lambda _: None).run()


def test_three_part_audio_export_and_hashes(tmp_path):
    store, client = project(tmp_path), MicroClient()
    assert run(store, client)["phase"] == "COMPLETED"
    before = deepcopy(store.read()["active"])
    manifest = load_json(store.root / "output/audio_manifest.json")
    raw = (store.root / "output/full_novel.txt").read_bytes()
    audio = (store.root / "output/full_novel_audio.txt").read_bytes()
    assert digest(raw) == manifest["source_manuscript_sha256"]
    assert digest(audio) == manifest["audio_text_sha256"]
    assert raw != audio and manifest["script_complete"]
    assert [x["kind"] for x in manifest["segments"]] == ["intro", "chapter", "chapter", "outro"]
    count = len(client.calls)
    run(store, client)
    assert client.calls.count("intro_hook") == 1 and len(client.calls) == count
    assert store.read()["active"] == before
    assert store.status()["exports_current"]


def test_beat_writer_and_selective_beat_repair(tmp_path):
    store, client = project(tmp_path), MicroClient(repair_beat=3)
    run(store, client)
    repairs = [c for role, c in client.contexts if role == "beat_repair"]
    assert len(repairs) == 1 and repairs[0]["beat_index"] == 3
    text = store.chapter_records()[0]["text"]
    for index in (1, 2):
        original = next(c for role, c in client.contexts if role == "beat_writer" and c["chapter"] == 1 and c["beat_index"] == index)
        assert original["beat_plan"]["location_id"] == "lab"
        assert f"DRAFT chapter 1 beat {index}." in text
    assert "REPAIRED chapter 1 beat 3." in text


def test_literary_qa_skips_state_extractor_on_repair(tmp_path):
    store, client = project(tmp_path), MicroClient(repair_beat=3)
    run(store, client)
    assert client.calls.count("literary_qa") == 3
    assert client.calls.count("state_extractor") == 2
    assert client.calls.index("beat_repair") < client.calls.index("state_extractor")


def test_final_revision_prefix_skip(tmp_path):
    store, client = project(tmp_path, total=6), MicroClient(total=6, edited_chapter=5)
    run(store, client)
    client.calls.clear()
    client.contexts.clear()
    revise_once(Engine(store, client, progress=lambda _: None), store.read(), store.editorial_review())
    assessed = [c["chapter_prefix"]["chapter"] for role, c in client.contexts if role == "literary_qa"]
    assert assessed == [5, 6]  # 6 has changed preceding prose even if canon IDs agree.
    chapters = [m for _, m in store.history() if m["kind"] == "chapter"]
    assert len(chapters) == 6
    qa = [load_json(p / "qa.json") for p, m in store.history() if m["kind"] == "chapter"]
    assert all("reused_from_revision" in x for x in qa[:4])


def test_candidate_regression_gate_blocks_worse_branch(tmp_path):
    store, client = project(tmp_path), MicroClient(selection="original")
    run(store, client)
    original = store.pointer()
    result = revise_once(Engine(store, client, progress=lambda _: None), store.read(), store.editorial_review())
    assert not result["applied"] and result["retained_original"]
    assert store.pointer() == original and result["selection_authority"] == "editor_agent"
    assert list((store.root / "temp/final_revision").rglob("edition_selection.json"))


def test_schema_large_quantities_and_fact_archiving(tmp_path):
    store = project(tmp_path)
    state = foundation(micro_blueprint(), store.config())
    state["active"]["knowledge"]["tester"] = ["private_fact"]
    value = report()
    value["state_delta"]["archived_fact_ids"] = ["private_fact"]
    value["state_delta"]["item_changes"] = [{"item_id": "sample", "owner_id": "tester", "quantity": 500_000_000, "evidence": "Fixture source quantity"}]
    validate("state_repair_v2", value["state_delta"])
    changed = apply_delta(state, value, "fixture", 1, store.config())
    assert changed["active"]["items"]["sample"]["quantity"] == 500_000_000
    assert "private_fact" not in changed["active"]["facts"]
    assert "private_fact" in changed["active"]["archived_facts"]
    assert changed["active"]["knowledge"]["tester"] == []
    assert changed["active"]["archived_knowledge"]["tester"] == ["private_fact"]


def test_fuzzy_id_hint_without_invented_character_state(tmp_path):
    store = project(tmp_path)
    state = foundation(micro_blueprint(), store.config())
    value = report()
    value["state_delta"]["archived_fact_ids"] = []
    status = deepcopy(state["active"]["characters"]["tester"])
    value["state_delta"]["character_changes"] = [{**status, "character_id": "testre", "evidence": "Fixture source"}]
    with pytest.raises(EngineError, match="similar registered IDs.*tester"):
        apply_delta(state, value, "fixture", 1, store.config())
    value["state_delta"]["character_changes"] = []
    value["state_delta"]["new_characters"] = [{**state["characters"]["tester"], "id": "newcomer", "evidence": "Fixture source"}]
    with pytest.raises(EngineError, match="missing=.*newcomer"):
        apply_delta(state, value, "fixture", 1, store.config())


def test_vietnamese_tts_normalizer_and_syllable_estimator():
    text = "***\n\nChương IV. Ngày 12/10/2026, trả 15.500.000đ và 15%."
    spoken = normalize(text)
    assert "***" not in spoken and "Chương bốn" in spoken
    assert "mười hai tháng mười năm hai nghìn không trăm hai mươi sáu" in spoken
    assert "Ngày ngày" not in spoken
    assert "mười lăm triệu năm trăm nghìn đồng" in spoken
    assert "mười lăm phần trăm" in spoken
    assert spoken_units(text) == len(spoken.split())
    assert normalize("ID_12 v1.2 3/4 12/10 Nhóm I") == "ID_12 v1.2 3/4 12/10 Nhóm I"
    assert normalize("15,500,000đ 15,5 AB-12 31/02/2026") == "15,500,000đ 15,5 AB-12 31/02/2026"


def test_suitability_notes_never_rewrite_narrative(tmp_path):
    store, client = project(tmp_path), MicroClient()
    run(store, client)
    raw = store.manuscript()
    before = digest(raw)
    assert normalize("Một cái chết và sự phản bội.") == "Một cái chết và sự phản bội."
    assert digest(store.manuscript()) == before
    assert load_json(store.root / "output/youtube_packaging.json")["monetization_guaranteed"] is False


def test_prompt_prefix_cache_determinism(tmp_path):
    store = project(tmp_path)
    state = foundation(micro_blueprint(), store.config())
    store.commit(state, None, "foundation")
    prefix = chapter_prefix(store, state, 1, store.config())
    prompts = [prompt(role, {**prefix, "beat_index": n}) for role, n in (("beat_writer", 1), ("beat_writer", 2), ("literary_qa", 3))]
    assert len({x.split("\nTIER_2_JSON:\n")[0].encode() for x in prompts}) == 1
    assert prompts[0].split("\nROLE: ")[0] == prompts[1].split("\nROLE: ")[0]


def test_cost_ledger_records_failed_and_timeout_calls(tmp_path):
    store = project(tmp_path)
    client = MicroClient()
    delegate = client.call
    first = True

    def call(role, context, attempt=0):
        nonlocal first
        if first:
            first = False
            raise EngineError("MODEL_TIMEOUT", "Synthetic timeout")
        return delegate(role, context, attempt)

    client.call = call
    Engine(store, client, progress=lambda _: None).call("intro_hook", {})
    ledger = load_json(store.root / "output/cost_ledger.json")
    assert [x["status"] for x in ledger["attempts"]] == ["failed", "success"]
    assert ledger["attempts"][0]["usage"] is None
    assert ledger["summary"]["unknown_usage_attempts"] == 1
    assert ledger["summary"]["cost_estimate"] is None


def test_youtube_packaging_and_midroll_timestamps_generation(tmp_path):
    store, client = project(tmp_path, narration_rate=40), MicroClient()
    run(store, client)
    packaging = load_json(store.root / "output/youtube_packaging.json")
    manifest = load_json(store.root / "output/audio_manifest.json")
    assert len(packaging["titles"]) == 5 and len(packaging["thumbnail_texts"]) == 3
    assert packaging["timestamps_are_estimates"] and packaging["requires_actual_audio_alignment"]
    assert manifest["recommended_midroll_timestamps"]
    for entry in manifest["recommended_midroll_timestamps"]:
        assert len(entry["timestamp"].split(":")) == 3
        assert entry["requires_editor_review"]


def test_stop_after_plan_and_resume_does_not_redesign(tmp_path):
    store, client = project(tmp_path), MicroClient()
    engine = Engine(store, client, progress=lambda _: None)
    assert engine.run(stop_after_plan=True)["phase"] == "PLAN_READY"
    assert not store.chapter_records()
    assert (store.root / "output/plan_preview.md").exists()
    run(store, client)
    assert client.calls.count("world_and_cast") == 1
    assert client.calls.count("chapter_roadmap") == 1


@pytest.mark.parametrize("incomplete_chapter", [1, 2])
def test_partial_roadmap_is_detailed_before_writing_without_replanning_commits(tmp_path, incomplete_chapter):
    store, client = project(tmp_path), MicroClient()
    original = client.call

    def call(role, context, attempt=0):
        value, meta = original(role, context, attempt)
        if role == "chapter_roadmap":
            value["chapters"][incomplete_chapter - 1]["beats"] = value["chapters"][incomplete_chapter - 1]["beats"][:2]
        return value, meta

    client.call = call
    assert run(store, client)["script_complete"]
    arcs = [c for role, c in client.contexts if role == "micro_arc"]
    assert len(arcs) == 1 and arcs[0]["first"] == incomplete_chapter
    assert all(c["chapter"] >= incomplete_chapter for c in arcs[0]["locked_chapters"])
    assert client.calls.count("beat_writer") == 6
    assert all(3 <= len(c["beats"]) <= 5 for c in store.read()["roadmap"]["chapters"].values())
    assert client.calls.count("plan_review") == 1
    legacy = micro_blueprint()
    legacy["chapters"][0]["beats"] = legacy["chapters"][0]["beats"][:2]
    with pytest.raises(EngineError, match="3–5 beats"):
        foundation(legacy, legacy_config())


def test_incomplete_arc_uses_technical_format_recovery_before_any_prose(tmp_path):
    store, client = project(tmp_path), MicroClient()
    original = client.call

    def call(role, context, attempt=0):
        value, meta = original(role, context, attempt)
        if role == "chapter_roadmap" or role == "micro_arc" and "format_recovery" not in context:
            value["chapters"][0]["beats"] = value["chapters"][0]["beats"][:2]
        return value, meta

    client.call = call
    assert run(store, client)["script_complete"]
    assert client.calls.count("micro_arc") == 2
    assert client.calls.index("beat_writer") > max(i for i, role in enumerate(client.calls) if role == "micro_arc")
    recovery = [c for role, c in client.contexts if role == "micro_arc"][-1]["format_recovery"]
    assert "3–5 beats" in recovery["previous_error_detail"]


def test_resume_after_scene_interruption_preserves_successful_beats(tmp_path):
    store, client = project(tmp_path), MicroClient(interrupt="literary_qa")
    with pytest.raises(EngineError, match="Synthetic interruption"):
        run(store, client)
    assert client.calls.count("beat_writer") == 3
    assert (store.root / "output/available_draft.txt").read_text(encoding="utf-8").strip()
    run(store, client)
    assert client.calls.count("beat_writer") == 6


def test_two_local_repairs_exhaust_to_honest_complete_draft(tmp_path):
    store, client = project(tmp_path), MicroClient(repair_beat=3)
    original = client.call

    def call(role, context, attempt=0):
        value, meta = original(role, context, attempt)
        if role == "literary_qa":
            value["verdict"] = "REPAIR_NEEDED"
            value["failed_beat_indices"] = [3]
        return value, meta

    client.call = call
    status = run(store, client)
    assert status["chapters_committed"] == 2 and status["phase"] == "COMPLETED_WITH_FINDINGS"
    assert client.calls.count("beat_repair") == 4
    assert client.calls.count("state_extractor") == 2
    calls = len(client.calls)
    run(store, client)
    assert len(client.calls) == calls


def test_state_repair_uses_agent_and_does_not_rewrite_prose(tmp_path):
    store, client = project(tmp_path), MicroClient(bad_state=True)
    run(store, client)
    assert client.calls.count("state_repair_v2") == 2
    assert client.calls.count("beat_writer") == 6
    errors = [c["state_data_errors"] for role, c in client.contexts if role == "state_repair_v2"]
    assert all("tester" in dumps(e) for e in errors)


def test_source_mapping_and_chunks_bind_to_exact_spoken_text(tmp_path):
    sound = "Ting! Hệ Thống lên tiếng.\n\nCốc, cốc. “Ai gọi đó?” Lan hỏi."

    class SoundClient(MicroClient):
        def call(self, role, context, attempt=0):
            value, receipt = super().call(role, context, attempt)
            if role == "beat_writer" and (context["chapter"], context["beat_index"]) == (1, 1):
                assert "Ting!" in context["spoken_sound_guidance"]
                assert "Spoken sound in the manuscript" in prompt(role, context)
                value["beat_text"] = f"{sound}\n\n{value['beat_text']}"
            if role == "literary_qa":
                assert "spoken_sound_guidance" in context
            return value, receipt

    store, client = project(tmp_path), SoundClient()
    run(store, client)
    output = store.root / "output"
    spoken = (output / "full_novel_audio.txt").read_text(encoding="utf-8")
    raw = (output / "full_novel.txt").read_text(encoding="utf-8")
    assert sound in raw and sound in spoken
    manifest = load_json(output / "audio_manifest.json")
    assert manifest["narration_mode"] == "single_narrator"
    assert manifest["effects_required"] is False
    mapping = load_json(output / "audio/source_map.json")
    for entry in mapping["mappings"]:
        assert digest(raw[entry["source_start"]:entry["source_end"]]) == entry["source_sha256"]
        assert digest(spoken[entry["audio_start"]:entry["audio_end"]]) == entry["spoken_sha256"]
    for line in (output / "audio/audio_chunks.jsonl").read_text(encoding="utf-8").splitlines():
        chunk = json.loads(line)
        assert spoken[chunk["start"]:chunk["end"]] == chunk["text"]
        assert digest(chunk["text"]) == chunk["text_sha256"]


def test_framing_failure_is_not_reported_as_complete_script(tmp_path):
    store, client = project(tmp_path), MicroClient(interrupt="intro_hook")
    status = run(store, client)
    assert status["phase"] == "AUDIO_SCRIPT_PENDING"
    manifest = load_json(store.root / "output/audio_manifest.json")
    assert manifest["body_complete"] and not manifest["complete"]
    assert not current_framing(store)
    assert (store.root / "output/full_novel.txt").read_text(encoding="utf-8").strip()
    assert run(store, client)["script_complete"]


def test_framing_bound_to_whole_body_and_profile(tmp_path):
    store, client = project(tmp_path), MicroClient()
    run(store, client)
    saved = load_checked(store.root / "temp/framing/current.json")
    saved["body_sha256"] = "tampered"
    # A tamper with no updated wrapper checksum must be rejected.
    path = store.root / "temp/framing/current.json"
    wrapper = load_json(path)
    wrapper["data"] = saved
    atomic_write(path, dumps(wrapper))
    with pytest.raises(EngineError, match="checksum"):
        current_framing(store)


def test_legacy_audio_upgrade_keeps_config_and_canon(tmp_path):
    from test_audio import AudioClient

    settings = legacy_config(editorial=True)
    settings.update(audio_policy="audio_first_v2", completion_policy="deliver_draft_v1")
    store = Store(tmp_path / "legacy")
    store.initialize(settings, b"Technical fixture only.")
    run(store, AudioClient())
    before, canon, body = store.config_path.read_bytes(), deepcopy(store.read()), store.manuscript()
    atomic_write(store.root / "temp/audio-policy.json", dumps({"audio_policy": "audio_script_3part_v1"}))
    ensure_framing(Engine(store, MicroClient(), progress=lambda _: None))
    store.export()
    assert store.config_path.read_bytes() == before and store.read() == canon and store.manuscript() == body
    assert load_json(store.root / "output/audio_manifest.json")["script_complete"]


def test_plan_patch_requires_explicit_initial_status(tmp_path):
    bp = micro_blueprint()
    patch = {"summary": "Fixture patch", "updated_contract": {"apply": False, "contract": bp["story_contract"]}, "upserted_characters": [{**bp["characters"][0], "id": "newcomer"}], "upserted_locations": [], "upserted_facts": [], "upserted_threads": [], "upserted_chapters": [], "initial_character_statuses": [], "initial_knowledge": [], "initial_items": []}
    validate("plan_patch", patch)
    with pytest.raises(EngineError, match="newcomer"):
        foundation(apply_patch(bp, patch), project(tmp_path).config())


def test_large_context_is_dispatched_for_every_new_role_without_a_local_ceiling(tmp_path):
    store, client = project(tmp_path), MicroClient()
    for role in ("literary_qa", "state_extractor", "intro_hook", "beat_repair"):
        Engine(store, client).call(role, {"oversize": "x" * 240001, "chapter": 1, "beat_index": 1})
    assert client.calls == ["literary_qa", "state_extractor", "intro_hook", "beat_repair"]


def test_circuit_breaker_persists_and_requires_explicit_retry(tmp_path):
    store, client = project(tmp_path), MicroClient()
    for _ in range(5):
        circuit(store.root, success=False)
    with pytest.raises(EngineError, match="Five consecutive"):
        Engine(store, client).call("intro_hook", {})
    assert not client.calls
    circuit(store.root, reset=True)
    Engine(store, client).call("intro_hook", {})
    assert circuit(store.root) == 0


def test_ledger_cache_hits_are_not_double_charged(tmp_path):
    ledger = Ledger(tmp_path)
    meta = {"usage": {"input_tokens": 100, "cached_input_tokens": 50, "output_tokens": 20}}
    for hit in (False, True):
        ident = ledger.start("fixture", 0)
        ledger.finish(ident, "success", {**meta, "cache_hit": hit})
    assert ledger.read()["summary"]["input_tokens"] == 100
    assert ledger.read()["summary"]["cache_hits"] == 1


def test_breath_chunks_preserve_ranges_without_pause_tags():
    text = "Một câu ngắn. " * 500
    values = breath_chunks(text, 7, "chapter_01", "main", "vi")
    for chunk in values:
        assert text[chunk["start"] - 7:chunk["end"] - 7] == chunk["text"]
        assert "<break" not in chunk["text"]
    assert all(120 <= x["units"] <= 250 for x in values[:-1])


def test_cli_exposes_pinned_new_project_controls():
    args = parser().parse_args(["init", "--seed", "x", "--genres", "a,b", "--duration", "30m", "--stop-after-plan", "--force-uniform-effort", "--next-video-teaser", "Next"])
    assert args.stop_after_plan and args.force_uniform_effort and args.next_video_teaser == "Next"
    assert parser().parse_args(["export", "--project", "x", "--upgrade-3part-audio"]).upgrade_3part_audio


def test_new_cache_identity_keeps_provider_fingerprint_and_legacy_version():
    from novel_engine.llm_client import request_identity

    settings = {**legacy_config()["runtime"], "call_policy": "micro_scene_v1"}
    settings["provider"]["base_url"] = "https://provider-a.invalid/v1"
    original = request_identity("beat_writer", "prompt", settings, 0, "0.166.0")
    assert original == request_identity("beat_writer", "prompt", settings, 0, "0.167.0")
    other = deepcopy(settings)
    other["provider"]["base_url"] = "https://provider-b.invalid/v1"
    assert original != request_identity("beat_writer", "prompt", other, 0, "0.166.0")
    other = deepcopy(settings)
    other["effort"] = "low"
    assert original != request_identity("beat_writer", "prompt", other, 0, "0.166.0")
    settings.pop("call_policy")
    assert request_identity("writer", "prompt", settings, 0, "0.166.0") != request_identity("writer", "prompt", settings, 0, "0.167.0")


def test_role_routing_does_not_mutate_parent_settings(monkeypatch):
    from novel_engine.llm_client import CodexClient

    client = object.__new__(CodexClient)
    client.settings = {**legacy_config()["runtime"], "call_policy": "micro_scene_v1"}
    parent = deepcopy(client.settings)
    observed = []

    def call(worker, role, context, attempt, **kwargs):
        observed.append(worker.settings["effort"])
        return {}, {}

    monkeypatch.setattr(CodexClient, "_call", call)
    client.call("beat_writer", {})
    client.call("state_extractor", {})
    assert observed == ["medium", "low"]
    assert client.settings == parent
    client.settings["force_uniform_effort"] = True
    client.call("beat_writer", {})
    assert observed[-1] == "high"


def test_rejected_final_edition_is_not_replanned_on_resume(tmp_path):
    store, client = project(tmp_path, final_revision_budget=2), MicroClient(selection="original")
    original = client.call

    def call(role, context, attempt=0):
        value, metadata = original(role, context, attempt)
        if role == "audio_reader_review":
            value["verdict"] = "REPAIR_NEEDED"
            value["issues"] = [{"severity": "major", "category": "causality", "chapters": [1], "description": "A fixture issue", "evidence": "A source-bound fixture", "recommendation": "A local repair"}]
        return value, metadata

    client.call = call
    run(store, client)
    before = store.pointer()
    assert client.calls.count("manuscript_edit_plan") == 2
    assert store.final_revision_count() == 2
    count = len(client.calls)
    run(store, client)
    assert store.pointer() == before and len(client.calls) == count


def test_legacy_strict_project_resumes_pending_explicit_audio_upgrade(tmp_path):
    from test_audio import AudioClient

    settings = legacy_config(editorial=True)
    settings.update(audio_policy="audio_first_v2")
    store = Store(tmp_path / "legacy")
    store.initialize(settings, b"Technical fixture only.")
    run(store, AudioClient())
    before = store.config_path.read_bytes()
    atomic_write(store.root / "temp/audio-policy.json", dumps({"audio_policy": "audio_script_3part_v1"}))
    store.export()
    assert store.status()["phase"] == "AUDIO_SCRIPT_PENDING"
    for _ in range(5):
        circuit(store.root, success=False)
    assert Engine(store, MicroClient(), progress=lambda _: None).run(retry_failed=True)["script_complete"]
    assert store.config_path.read_bytes() == before


def test_agent_scene_pause_is_external_and_source_mapped(tmp_path):
    store, client = project(tmp_path), MicroClient()
    original = client.call

    def call(role, context, attempt=0):
        value, metadata = original(role, context, attempt)
        if role == "literary_qa":
            value["pause_after_beat_indices"] = [1]
        return value, metadata

    client.call = call
    run(store, client)
    records = [json.loads(line) for line in (store.root / "output/audio/audio_chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    pauses = [x for x in records if x.get("pause_authority") == "literary_qa_agent"]
    assert len(pauses) == 2 and all(x["pause_after_seconds"] == 1.3 for x in pauses)
    assert "<break" not in (store.root / "output/full_novel_audio.txt").read_text(encoding="utf-8")


def test_japanese_chunks_do_not_need_whitespace():
    text = "少女は家族を待っていた。" * 100
    values = breath_chunks(text, 0, "chapter_01", "main", "ja")
    assert len(values) > 1
    assert all(x["end"] - x["start"] <= 251 for x in values)
    assert "".join(x["text"] for x in values) == text


def test_mistyped_beat_indices_use_format_recovery_not_prose_budget(tmp_path):
    store, client = project(tmp_path), MicroClient()
    original, first = client.call, True

    def call(role, context, attempt=0):
        nonlocal first
        value, meta = original(role, context, attempt)
        if role == "beat_writer" and first:
            first = False
            value["beat_index"] = 5
        return value, meta

    client.call = call
    run(store, client)
    assert client.calls.count("beat_writer") == 7 and "beat_repair" not in client.calls
    ledger = load_json(store.root / "output/cost_ledger.json")
    failed = [x for x in ledger["attempts"] if x["status"] == "failed"]
    assert len(failed) == 1 and failed[0]["usage"]["output_tokens"] == 5


def test_plan_reference_error_is_patched_by_agent(tmp_path):
    store, client = project(tmp_path), MicroClient()
    original = client.call

    def call(role, context, attempt=0):
        if role == REFERENCE_ROLE:
            client.calls.append(role)
            (key, issue), = context["reference_issues"].items()
            assert issue["path"] == "/initial_state/characters/0/location_id"
            (code, choice), = context["choices"]["location"].items()
            assert choice["id"] == "lab"
            return {"decisions": {key: {"choice": code, "evidence": choice["source"],
                                       "reason": "Restore the fixture's established location."}}}, {"fixture": True}
        value, meta = original(role, context, attempt)
        if role == "world_and_cast":
            value["initial_state"]["characters"][0]["location_id"] = "unknown"
        if role == "chapter_roadmap":
            assert context["world_and_cast"]["initial_state"]["characters"][0]["location_id"] == "lab"
            assert context["roadmap_registry"]["locations"] == ["lab"]
        return value, meta

    client.call = call
    assert run(store, client)["script_complete"]
    assert client.calls[:3] == ["world_and_cast", REFERENCE_ROLE, "chapter_roadmap"]
    assert client.calls.count(REFERENCE_ROLE) == 1
    assert "plan_patch" not in client.calls


def test_legacy_role_bodies_do_not_duplicate_shared_system_prefix():
    from novel_engine.prompts import COMMON, STYLE

    for role in ("plan_review", "audio_reader_review", "manuscript_edit_plan", "final_chapter_repair", "smoke"):
        text = prompt(role, {})
        assert text.count(COMMON) == 1 and text.count(STYLE) == 1
