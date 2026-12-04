"""Opening source scope, repair routing and completed-edition preservation."""

from copy import deepcopy

from test_release_quality import ReleaseClient, release_project
from test_v3_10_upgrades import run

from novel_engine.editorial import load_checked, save_checked
from novel_engine.framing import current_framing, ensure_framing
from novel_engine.opening import POLICY
from novel_engine.orchestrator import Engine
from novel_engine.util import digest


def test_opening_uses_final_body_and_pins_policy_without_an_additional_model_lane(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient()
    assert run(store, client)["script_complete"]
    request = next(c for role, c in client.contexts if role == "intro_hook")
    assert request["chapters"] == store.chapter_records()
    assert request["source_manuscript_sha256"] == digest(store.manuscript())
    assert request["source_scope"] == "full_body"
    assert request["opening_policy"] == POLICY
    assert request["timing_policy"] == "estimate_only"
    assert request["counting_unit"] == store.config()["unit"]
    assert client.calls.count("intro_hook") == client.calls.count("script_review") == 1
    assert "framing_repair" not in client.calls


def test_hook_repair_can_verify_a_claim_in_a_middle_chapter_without_duplicating_sources(tmp_path):
    store = release_project(tmp_path, total=3)
    client = ReleaseClient(total=3, framing_problem=True)
    assert run(store, client)["script_complete"]
    repair = next(c for role, c in client.contexts if role == "framing_repair")
    reviewed = next(c for role, c in client.contexts if role == "script_review")
    assert repair["chapters"] == reviewed["chapters"]
    assert [c["chapter"] for c in repair["chapters"]] == [1, 2, 3]
    assert repair["chapters"][1]["text"] == (
        store.root / "output/audio/chapters/chapter_02.txt"
    ).read_text(encoding="utf-8").strip()
    assert "opening_chapter" not in repair and "ending_chapter" not in repair
    assert repair["opening_policy"] == reviewed["opening_policy"] == POLICY
    assert repair["timing_policy"] == "estimate_only"
    assert repair["base_genres"] == store.config()["base_genres"]
    assert repair["narration_rate"] == store.config()["narration_rate"]


def test_agent_opening_finding_routes_to_framing_repair_without_rewriting_body_or_outro(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient()
    delegate = client.call
    original_intro, original_outro = {}, {}
    before_repair = []
    reads = 0

    def opening_finding(role, context, attempt=0):
        nonlocal reads
        value, meta = delegate(role, context, attempt)
        if role == "intro_hook":
            original_intro.update(deepcopy(value))
        elif role == "outro_cta":
            original_outro.update(deepcopy(value))
        elif role == "script_review":
            reads += 1
            if reads == 1:
                value.update(verdict="REPAIR_NEEDED", framing_issues=[{
                    "severity": "major", "scope": "intro", "repair_kind": "text",
                    "description": "The hook claims a deadline unsupported by the source.",
                    "evidence": "Fixture reviewer compares hook timing with chapter prose.",
                    "recommendation": "Remove the unsupported countdown; keep the real predicament.",
                }])
        elif role == "framing_repair":
            before_repair.append(store.manuscript())
            assert context["intro"] == original_intro
            assert context["outro"] == original_outro
            value = {"intro": {**original_intro, "hook_text": "Bản hook do agent sửa theo nguồn."},
                     "outro": deepcopy(original_outro)}
        return value, meta

    client.call = opening_finding
    assert run(store, client)["editorial_ready"]
    assert client.calls.count("framing_repair") == 1 and reads == 2
    assert before_repair == [store.manuscript()]
    assert current_framing(store)["outro"] == original_outro
    assert store.final_revision_count() == 0


def test_prompt_upgrade_does_not_regenerate_a_completed_legacy_framing_or_source_handoff(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient()
    assert run(store, client)["editorial_ready"]
    path = store.root / "temp/framing/current.json"
    framing = load_checked(path)
    framing.pop("opening_policy")  # A completed edition created before this prompt policy.
    save_checked(path, framing)
    before = {p: p.read_bytes() for p in (path, store.root / "output/full_novel_audio.txt",
                                        store.root / "output/visual_handoff.json")}
    call_count = len(client.calls)
    assert ensure_framing(Engine(store, client)) == framing
    assert len(client.calls) == call_count
    assert all(p.read_bytes() == raw for p, raw in before.items())
