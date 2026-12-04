"""Regression cases for source-backed canon and editorial resume."""

from copy import deepcopy

import pytest
from fixtures import report
from test_release_quality import ReleaseClient, issue, release_project, run
from test_v3_10_upgrades import MicroClient, micro_blueprint, project

from novel_engine.canon import apply_delta, foundation
from novel_engine.context import chapter_context
from novel_engine.editorial import load_checked
from novel_engine.micro import chapter_prefix, final_extract
from novel_engine.micro_revision import source_chapters
from novel_engine.orchestrator import Engine
from novel_engine.revision_references import recover_candidate, source_requirements
from novel_engine.storage import Store
from novel_engine.util import EngineError, digest, load_json


def source_delta():
    design = micro_blueprint()
    evidence = "In chapter one the keeper receives the pouch in the north store."
    return {
        "new_characters": [{**design["characters"][0], "id": "keeper", "evidence": evidence}],
        "new_locations": [{**design["locations"][0], "id": "north_store", "evidence": evidence}],
        "new_items": [{"id": "pouch", "name": "Pouch", "owner_id": "keeper", "quantity": 1, "evidence": evidence}],
        "character_changes": [
            {**design["initial_state"]["characters"][0], "character_id": "keeper",
             "location_id": "north_store", "evidence": evidence},
        ],
    }


def commit_chapter(store, state, number, delta, text=None):
    value = report(number, final=number == 2)
    value["state_delta"].update(delta)
    text = text or f"Fixture chapter {number}."
    updated = apply_delta(state, value, text, number, store.config())
    store.commit(updated, store.pointer(), "chapter", text=text,
                 qa={"draft_sha256": digest(text), "report": value, "gate_errors": []})
    return updated


@pytest.mark.parametrize("candidate_text", [None, "The keeper took the pouch inside the north store."])
def test_old_candidate_can_restart_at_first_lost_dependency_without_dropping_draft(tmp_path, candidate_text):
    original = project(tmp_path)
    state = foundation(micro_blueprint(), original.config())
    original.commit(state, None, "foundation")
    after_one = commit_chapter(original, state, 1, source_delta())
    commit_chapter(original, after_one, 2, {
        "item_changes": [{"item_id": "pouch", "owner_id": "tester", "quantity": 1, "evidence": "Transfer"}],
    })
    candidate = Store(tmp_path / "candidate")
    candidate.initialize(original.config(), b"Technical fixture only.")
    parent = candidate.commit(state, None, "foundation")
    commit_chapter(candidate, state, 1, {}, candidate_text)
    old_head = candidate.pointer()
    chapters = source_chapters(original)
    required = source_requirements(chapters, original.read()["roadmap"])
    assert {row["declaration"]["id"] for row in required[1]} == {"pouch", "keeper", "north_store"}

    journal = recover_candidate(candidate, source_chapters(candidate), required, tmp_path,
                                original.pointer())
    assert journal["first_chapter"] == 1 and journal["applied"]
    assert candidate.pointer() == parent
    assert source_chapters(candidate, old_head)[1]["text"] == (candidate_text or chapters[1]["text"])

    commit_chapter(candidate, state, 1, source_delta())
    new_head = candidate.pointer()
    assert recover_candidate(candidate, source_chapters(candidate), required,
                             tmp_path, original.pointer()) == journal
    assert candidate.pointer() == new_head


@pytest.mark.parametrize("repairs_work", [True, False])
def test_schema_valid_omission_routes_to_bounded_state_repair(tmp_path, repairs_work):
    store = project(tmp_path)
    config = store.config()
    state = foundation(micro_blueprint(), config)
    store.commit(state, None, "foundation")
    declarations = source_delta()
    requirements = [{"field": field, "declaration": declarations[field][0]}
                    for field in ("new_characters", "new_locations", "new_items")]

    class Client(MicroClient):
        def call(self, role, context, attempt=0):
            if role != "state_repair_v2":
                return super().call(role, context, attempt)
            self.calls.append(role)
            assert {row["value"] for row in context["state_data_errors"]} == {"keeper", "north_store", "pouch"}
            assert context["required_source_declarations"] == requirements
            delta = deepcopy(context["state_delta"])
            if repairs_work:
                delta.update(deepcopy(declarations))
            return delta, {"role": role}

    client = Client()
    prefix = chapter_prefix(store, state, 1, config)
    literary, _ = MicroClient().call("literary_qa", prefix)
    args = (Engine(store, client), state, 1, "Fixture chapter.", literary, prefix, tmp_path / "r")
    if repairs_work:
        result, _ = final_extract(*args, source_references=requirements)
        assert result["active"]["characters"]["keeper"]["location_id"] == "north_store"
        assert result["active"]["items"]["pouch"]["owner_id"] == "keeper"
        assert client.calls == ["state_extractor", "state_repair_v2"]
    else:
        with pytest.raises(EngineError, match="Chapter 1 lost required source IDs") as exc:
            final_extract(*args, source_references=requirements)
        assert exc.value.code == "STATE_DATA"
        assert client.calls == ["state_extractor", "state_repair_v2", "state_repair_v2"]


def test_missing_roadmap_ids_produce_a_typed_error(tmp_path):
    store = project(tmp_path)
    config = store.config()
    state = foundation(micro_blueprint(), config)
    state["roadmap"]["chapters"]["1"]["character_ids"].append("keeper")
    with pytest.raises(EngineError, match="Chapter 1.*keeper") as exc:
        chapter_context(store, state, 1, config)
    assert exc.value.code == "CANON_REFERENCE"


def test_complete_script_with_interrupted_edit_is_not_editorial_ready(tmp_path):
    store = release_project(tmp_path, final_revision_budget=1)

    class Client(ReleaseClient):
        def call(self, role, context, attempt=0):
            if role == "manuscript_edit_plan":
                raise EngineError("CANON_REFERENCE", "Chapter 2 needs keeper")
            value, metadata = super().call(role, context, attempt)
            if role == "audio_reader_review":
                value["issues"] = [issue("minor")]
            return value, metadata

    status = run(store, Client())
    assert status["phase"] == "COMPLETED_WITH_FINDINGS" and status["script_complete"]
    assert status["editorial_interruption"]["code"] == "CANON_REFERENCE"
    for record in (status, load_json(store.root / "output/export.json"),
                   load_json(store.root / "output/delivery_report.json")):
        assert record["editorial_ready"] is False


def test_resume_records_internal_promotion_after_pointer_switch(tmp_path):
    store = release_project(tmp_path, final_revision_budget=1)
    client = ReleaseClient(causal_problem=True)

    def interrupt(stage):
        if stage == "edition_promoted":
            raise OSError("Simulated stop after CURRENT switched")

    store.fault = interrupt
    with pytest.raises(EngineError, match="Filesystem operation failed"):
        run(store, client)
    promoted = store.pointer()
    before = len(client.calls)
    store.fault = lambda _: None
    assert run(store, client)["script_complete"]
    assert store.pointer() == promoted and store.final_revision_count() == 1
    assert client.calls[before:] == ["intro_hook", "outro_cta", "script_review"]
    receipt = load_json(store.root / "output/final_revision_report.json")
    assert receipt["resulting_revision"] == promoted
    assert load_json(store.root / "temp/final_revision_progress.json")["results"] == [receipt]
    checkpoint = next(store.root.glob("temp/final_revision/*/round_1/checkpoint.json"))
    assert load_checked(checkpoint)["result"] == receipt
    assert not (store.root / "temp/final_revision_promotion.json").exists()
