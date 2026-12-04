"""Custody regressions exercise complete delivery and honest unresolved state."""

from copy import deepcopy

import pytest
from test_v3_10_upgrades import MicroClient, micro_blueprint, project, run

from novel_engine.canon import apply_delta, check_state, foundation
from novel_engine.state_integrity import (
    custody_ref,
    pending_items,
    reference_issues,
    restore_referenced_declarations,
)
from novel_engine.util import EngineError, load_json


class CustodyClient(MicroClient):
    def __init__(self, holder="lab", orphan=False):
        super().__init__()
        self.holder, self.orphan = holder, orphan

    def call(self, role, context, attempt=0):
        if role == "state_repair_v2":
            self.calls.append(role)
            self.contexts.append((role, deepcopy(context)))
            return deepcopy(context["state_delta"]), {"fixture": True}
        value, metadata = super().call(role, context, attempt)
        if role == "state_extractor" and context["chapter_prefix"]["chapter"] == 1:
            delta = value["state_delta"]
            if self.orphan:
                delta["item_changes"].append({"item_id": "not_declared", "owner_id": "tester",
                                               "quantity": 1, "evidence": "A source-backed unresolved item update."})
            else:
                delta["new_items"].append({"id": "sealed_evidence", "name": "Sealed evidence",
                                           "owner_id": self.holder, "quantity": 1,
                                           "evidence": "The sealed evidence is deposited at the station."})
        return value, metadata


def test_registered_station_holder_does_not_block_delivery(tmp_path):
    store, client = project(tmp_path), CustodyClient()
    result = run(store, client)
    assert result["phase"] == "COMPLETED"
    item = store.read()["active"]["items"]["sealed_evidence"]
    assert item["owner_id"] == "lab" and item["custody_ref"] == {"kind": "location", "id": "lab"}
    assert "state_repair_v2" not in client.calls
    assert load_json(store.root / "output/delivery_report.json")["state_integrity"]["ready"]


@pytest.mark.parametrize("orphan", [False, True])
def test_item_only_failure_keeps_real_ending_and_reports_uncertainty(tmp_path, orphan):
    store, client = project(tmp_path), CustodyClient(holder="unregistered_holder", orphan=orphan)
    result = run(store, client)
    assert result["phase"] == "COMPLETED_WITH_FINDINGS"
    assert client.calls.count("state_repair_v2") == 2
    state = store.read()
    assert state["active"]["chapter"] == 2
    assert pending_items(state)
    assert "unregistered_holder" not in state["characters"]
    assert "not_declared" not in state["active"]["items"]
    delivery = load_json(store.root / "output/delivery_report.json")
    assert delivery["body_complete"] and delivery["script_complete"] and not delivery["editorial_ready"]
    assert not delivery["state_integrity"]["ready"]
    assert load_json(store.root / "output/visual_handoff.json")["state_uncertainties"]
    assert (store.root / "output/full_novel_audio.txt").stat().st_size > 0


def test_reference_feedback_identifies_path_value_and_allowed_targets(tmp_path):
    store = project(tmp_path)
    state = foundation(micro_blueprint(), store.config())
    client = CustodyClient(holder="unregistered_holder")
    value, _ = client.call("state_extractor", {"chapter_prefix": {"chapter": 1}})
    issue = next(x for x in reference_issues(state, value["state_delta"]) if "owner_id" in x["path"])
    assert issue["value"] == "unregistered_holder"
    assert set(issue["allowed_ids"]) == {"lab", "tester", "unowned"}


def test_later_agent_resolution_clears_current_warning_without_changing_history(tmp_path):
    class ResolveLater(CustodyClient):
        def call(self, role, context, attempt=0):
            value, metadata = super().call(role, context, attempt)
            if role == "state_extractor" and context["chapter_prefix"]["chapter"] == 2:
                value["state_delta"]["item_changes"].append({
                    "item_id": "sealed_evidence", "owner_id": "tester", "quantity": 1,
                    "evidence": "The identified witness receives the sealed evidence."})
            return value, metadata

    store = project(tmp_path)
    run(store, ResolveLater(holder="unregistered_holder"))
    assert not pending_items(store.read())
    assert not store.delivery_findings()
    assert load_json(store.root / "output/delivery_report.json")["state_integrity"]["ready"]
    first = next(p for p, m in store.history() if m["kind"] == "chapter")
    assert load_json(first / "qa.json")["state_integrity"]["pending_items"]


def test_repair_retains_agent_declared_item_needed_by_its_own_update(tmp_path):
    store = project(tmp_path)
    state = foundation(micro_blueprint(), store.config())
    value, _ = CustodyClient().call("state_extractor", {"chapter_prefix": {"chapter": 1}})
    delta = value["state_delta"]
    revised = deepcopy(delta)
    revised["new_items"] = []
    revised["item_changes"].append({"item_id": "sealed_evidence", "owner_id": "tester",
                                      "quantity": 1, "evidence": "Source-backed item handover evidence."})
    repaired, restored = restore_referenced_declarations(state, delta, revised)
    assert restored == ["sealed_evidence"]
    value["state_delta"] = repaired
    candidate = apply_delta(state, {"summary": "Fixture", "memory_summary": "Fixture", **value}, "Fixture prose", 1, store.config())
    assert candidate["active"]["items"]["sealed_evidence"]["owner_id"] == "tester"
    assert delta["new_items"][0]["owner_id"] == "lab"


def test_non_item_missing_character_status_is_never_fabricated(tmp_path):
    store = project(tmp_path)
    state = foundation(micro_blueprint(), store.config())
    value, _ = CustodyClient().call("state_extractor", {"chapter_prefix": {"chapter": 1}})
    person = deepcopy(next(iter(state["characters"].values())))
    person.update(id="new_person", evidence="An explicitly introduced person in the source.")
    value["state_delta"]["new_characters"].append(person)
    with pytest.raises(EngineError, match="explicit current status"):
        apply_delta(state, value, "Fixture prose", 1, store.config(), defer_item_references=True)
    check_state(state)


def test_colliding_holder_namespaces_are_uncertain_instead_of_guessed():
    assert custody_ref("same_id", {"same_id": {}}, {"same_id": {}})["kind"] == "unresolved"
