from copy import deepcopy

import pytest
from test_v3_10_upgrades import MicroClient, micro_blueprint, project

from novel_engine.editorial import load_checked, save_checked
from novel_engine.micro_prompts import prompt
from novel_engine.micro_schemas import reference_decision_schema, roadmap_schema
from novel_engine.orchestrator import Engine
from novel_engine.plan_integrity import (
    REFERENCE_ROLE,
    apply_reference_changes,
    complete_indexes,
    inspect_world,
    repair_context,
    resolve_decisions,
)
from novel_engine.schemas import SCHEMAS, validate
from novel_engine.util import EngineError, digest, dumps


def patch_for(plan, chapter):
    return {"summary": "Fixture update", "updated_contract": {"apply": False, "contract": plan["story_contract"]},
            "upserted_characters": [], "upserted_locations": [], "upserted_facts": [], "upserted_threads": [],
            "upserted_chapters": [chapter], "initial_character_statuses": [], "initial_knowledge": [], "initial_items": []}


def test_dispatch_runtime_failure_preserves_usage_and_refreshes_interruption_report(tmp_path):
    store, client = project(tmp_path), MicroClient()
    store.export_interruption(EngineError("PLAN_DATA", "Previous plan failure"))
    client.last_attempt = {"provider": "fixture", "usage": {"input_tokens": 33, "output_tokens": 4}}

    def crash(*args, **kwargs):
        raise KeyError("unexpected local field")

    client.call = crash
    with pytest.raises(EngineError, match="Unexpected KeyError") as error:
        Engine(store, client, progress=lambda _: None).run(stop_after_plan=True)
    assert error.value.code == "INTERNAL"
    from novel_engine.operations import Ledger
    from novel_engine.util import load_json

    row, = Ledger(store.root).read()["attempts"]
    assert (row["status"], row["error_code"], row["usage"]) == ("failed", "INTERNAL", client.last_attempt["usage"])
    assert load_json(store.root / "output/interruption_report.json")["code"] == "INTERNAL"


def test_legacy_exhausted_checkpoint_only_reviews_normalized_source(tmp_path):
    store, client = project(tmp_path), MicroClient()
    plan = micro_blueprint()
    plan["locations"].append({**plan["locations"][0], "id": "annex"})
    plan["chapters"][0]["beats"][1]["location_id"] = "annex"
    stale_review_marker = {"fixture": "old invalid blueprint"}
    root = store.root / "temp/micro_design"
    old_path = root / "checkpoint.json"
    save_checked(old_path, {"blueprint": plan, "repairs_used": 2, "review_call": stale_review_marker})
    original = old_path.read_bytes()
    underlying = client.call

    def call(role, context, attempt=0):
        if role in {"world_and_cast", "chapter_roadmap"}:
            value, metadata = underlying(role, context, attempt)
            if role == "world_and_cast":
                value["locations"] = plan["locations"]
            return value, metadata
        assert role == "plan_review"
        assert context["blueprint"]["chapters"][0]["location_ids"] == ["lab", "annex"]
        return underlying(role, context, attempt)

    client.call = call
    engine = Engine(store, client, progress=lambda _: None)
    assert engine.run(stop_after_plan=True)["phase"] == "PLAN_READY"
    assert old_path.read_bytes() == original
    accepted = load_checked(root / "validated_checkpoint.json")
    assert accepted["repairs_used"] == 2 and accepted["pending"] is None
    assert accepted["accepted"]["chapters"][0]["beats"] == plan["chapters"][0]["beats"]
    proof = load_checked(next((root / "validation").glob("*.json")))
    assert proof["raw_blueprint"] == plan
    assert proof["validated_sha256"] == digest(dumps(accepted["accepted"]))


def test_bad_last_patch_survives_interruption_and_falls_back(tmp_path):
    store, client = project(tmp_path, max_repairs=1), MicroClient(interrupt=REFERENCE_ROLE)
    original = client.call

    def call(role, context, attempt=0):
        if role == "plan_review":
            assert context["blueprint"]["chapters"][0]["beats"][1]["location_id"] == "lab"
            value, meta = original(role, context, attempt)
            return {**value, "verdict": "REPAIR_NEEDED"}, meta
        if role == "plan_patch":
            client.calls.append(role)
            plan = context["blueprint"]
            bad = deepcopy(plan["chapters"][0])
            bad["beats"][1]["location_id"] = "unknown_site"
            return patch_for(plan, bad), {"fixture": True}
        if role == REFERENCE_ROLE and client.interrupt is None:
            client.calls.append(role)
            key, = context["reference_issues"]
            issue = context["reference_issues"][key]
            assert issue["expected_id"] == "unknown_site"
            assert "shared_prefix" not in context
            return {"decisions": {key: {"choice": "unresolved", "evidence": None,
                                        "reason": "Insufficient evidence."}}}, {"fixture": True}
        return original(role, context, attempt)

    client.call = call
    with pytest.raises(EngineError, match="Synthetic interruption"):
        Engine(store, client, progress=lambda _: None).run(stop_after_plan=True)
    path = store.root / "temp/micro_design/validated_checkpoint.json"
    before = load_checked(path)
    assert before["pending"] and before["accepted"] and before["repairs_used"] == 1
    assert Engine(store, client, progress=lambda _: None).run(stop_after_plan=True)["phase"] == "PLAN_READY"
    after = load_checked(path)
    assert after["pending"] is None and after["accepted"] == before["accepted"]
    assert after["repairs_used"] == 1 and len(after["rejected_repairs"]) == 1
    assert store.read()["world"]["plan_rejected_repairs"] == after["rejected_repairs"]
    assert client.calls == ["world_and_cast", "chapter_roadmap", "plan_review", "plan_patch", *[REFERENCE_ROLE] * 3]


def test_chapter_index_changes_use_only_registered_ids_and_are_idempotent():
    chapters = micro_blueprint()["chapters"]
    chapters[0]["beats"][1]["location_id"] = "registered_annex"
    chapters[0]["beats"][0]["character_ids"].extend(["registered_visitor", "unknown_person"])
    args = ({"lab", "registered_annex"}, {"tester", "registered_visitor"})
    normalized, added, missing = complete_indexes(chapters, *args)
    assert [row["id"] for row in added] == ["registered_visitor", "registered_annex"]
    assert [row["id"] for row in missing] == ["unknown_person"]
    assert normalized[0]["beats"] == chapters[0]["beats"]
    assert "unknown_person" not in normalized[0]["character_ids"]
    assert complete_indexes(normalized, *args) == (normalized, [], missing)


def test_facts_and_items_have_separate_catalogs_and_only_reported_references_are_editable(tmp_path):
    store = project(tmp_path)
    world = {k: v for k, v in micro_blueprint().items() if k not in ("chapters", "threads")}
    world["initial_state"]["facts"] = [{"id": "letter_hidden", "description": "The letter is hidden."}]
    world["initial_state"]["items"] = [{"id": "letter", "name": "Sealed letter", "owner_id": "tester", "quantity": 1}]
    row = world["initial_state"]["knowledge"][0]
    row["fact_ids"] = ["letter", "letter_hidden", "letter"]
    context = repair_context(world)
    assert list(context["choices"]) == ["fact"]
    fact, = context["choices"]["fact"].values()
    assert fact["id"] == "letter_hidden"
    item_key = next(key for key, row in context["evidence"].items() if row["source"] == "item:letter")
    issues = context["reference_issues"]
    assert [issue["path"].split("/")[-1] for issue in issues.values()] == ["0", "2"]
    decision = {"choice": "remove", "evidence": fact["source"], "reason": "The proposition is already cited."}
    response = {"decisions": {key: decision for key in issues}}
    changes, errors = resolve_decisions(response, context)
    assert not errors
    assert all(change["evidence"]["record"]["description"] == "The letter is hidden." for change in changes.values())
    repaired = apply_reference_changes(world, changes.values())
    assert inspect_world(repaired, store.config())[3] == []
    assert repaired["initial_state"]["knowledge"][0]["fact_ids"] == ["letter_hidden"]
    assert row["fact_ids"] == ["letter", "letter_hidden", "letter"]
    for invalid in ({"choice": "letter"}, {"evidence": "catalog:letter_hidden"}, {"expected_id": "letter"}):
        with pytest.raises(EngineError, match="invalid"):
            resolve_decisions({"decisions": {"R01": {**decision, **invalid}, "R02": decision}}, context)
    changes, errors = resolve_decisions({"decisions": {
        "R01": {**decision, "choice": "unresolved", "evidence": None},
        "R02": decision,
    }}, context)
    assert set(changes) == {"R02"} and errors[0]["issue"] == "R01"
    assert item_key in issues["R01"]["related_sources"]


def test_rejected_cold_plan_only_retries_its_patch_with_fresh_context(tmp_path):
    store, client = project(tmp_path), MicroClient()
    original = client.call
    requests = []

    def call(role, context, attempt=0):
        if role == "chapter_roadmap":
            value, meta = original(role, context, attempt)
            value["chapters"][0]["thread_ids"][0] = "wrong_thread"
            return value, meta
        if role == REFERENCE_ROLE:
            client.calls.append(role)
            requests.append(context)
            key, = context["reference_issues"]
            choice, = context["choices"]["thread"]
            decision = {"choice": "unresolved", "evidence": None, "reason": "Insufficient evidence."}
            if context["repair_epoch"] > 0:
                decision.update(choice=choice, evidence=context["choices"]["thread"][choice]["source"])
            return {"decisions": {key: decision}}, {"fixture": True}
        return original(role, context, attempt)

    client.call = call
    for _ in range(2):
        with pytest.raises(EngineError, match="insufficient evidence"):
            Engine(store, client).run(stop_after_plan=True)
    assert [(c["repair_epoch"], c["attempt"]) for c in requests] == [(0, 1), (0, 2)]
    assert requests[1]["previous_rejection"]
    assert Engine(store, client).run(retry_failed=True, stop_after_plan=True)["phase"] == "PLAN_READY"
    assert [(c["repair_epoch"], c["attempt"]) for c in requests][-1] == (1, 1)
    assert client.calls.count("world_and_cast") == client.calls.count("chapter_roadmap") == 1


def test_new_contract_resumes_exhausted_v1_project_and_keeps_valid_decisions(tmp_path):
    store, client = project(tmp_path), MicroClient()
    plan = micro_blueprint()
    plan["chapters"][0]["thread_ids"] = ["wrong_thread"]
    plan["chapters"][1]["thread_ids"] = ["different_typo"]
    root = store.root / "temp/micro_design"
    save_checked(root / "validated_checkpoint.json", {"accepted": None, "pending": plan, "repairs_used": 0})
    legacy = {"epoch": 0, "attempts": [{"number": i, "accepted": None, "errors": [{"message": "old"}]}
                                      for i in (1, 2)]}
    journal_path = root / "reference_repairs" / f"{digest(dumps(plan))}.json"
    save_checked(journal_path, {"cycles": [legacy]})
    original = client.call
    checks = []

    def call(role, context, attempt=0):
        if role != REFERENCE_ROLE:
            return original(role, context, attempt)
        cases = context["reference_issues"]
        checks.append(list(cases))
        code, = context["choices"]["thread"]
        evidence = context["choices"]["thread"][code]["source"]
        assert "catalog:replacement_id" not in prompt(role, context)
        if len(checks) == 2:
            raise EngineError("PAUSED", "Synthetic interruption")
        decisions = {key: {"choice": code, "evidence": evidence, "reason": "Same thread."} for key in cases}
        if len(checks) == 1:
            decisions["R02"] = {"choice": "unresolved", "evidence": None, "reason": "Read the other evidence."}
        validate(role, {"decisions": decisions}, schema=reference_decision_schema(context))
        return {"decisions": decisions}, {"fixture": True}

    client.call = call
    with pytest.raises(EngineError, match="Synthetic interruption"):
        Engine(store, client).run(stop_after_plan=True)
    assert set(load_checked(journal_path)["cycles"][-1]["confirmed"]) == {"R01"}
    assert Engine(store, client).run(stop_after_plan=True)["phase"] == "PLAN_READY"
    assert checks == [["R01", "R02"], ["R02"], ["R02"]]
    previous, current = load_checked(journal_path)["cycles"]
    assert previous == legacy
    assert current["role"] == REFERENCE_ROLE and current["epoch"] == 0
    assert current["attempts"][1]["accepted"] is not None


def test_roadmap_output_schema_accepts_only_declared_people_and_places():
    base = SCHEMAS["chapter_roadmap"]
    schema = roadmap_schema(base, {"characters": ["tester"], "locations": ["lab"]})
    plan = micro_blueprint()
    result = {key: plan[key] for key in ("chapters", "threads")}
    validate("chapter_roadmap", result, schema=schema)
    result["chapters"][0]["beats"][0]["location_id"] = "wrong_lab"
    with pytest.raises(EngineError, match=r"beats\.0\.location_id \(enum\)"):
        validate("chapter_roadmap", result, schema=schema)
    assert "enum" not in base["properties"]["chapters"]["items"]["properties"]["location_ids"]["items"]
