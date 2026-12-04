"""Focused jobs, complete evidence, zero portrait rewrite and honest input pricing."""

import threading
from copy import deepcopy
from unittest.mock import patch

import pytest
from design_fixtures import DesignMixin
from test_novel_handoff import novel
from test_pipeline_v3 import run
from test_semantic_shots import SemanticModel
from test_visual_v21 import VisualImages
from test_workflow import bible

from story_manhua import anchor_identity, cinematic, design_context, staged_design
from story_manhua.billing import POLICY as BILLING
from story_manhua.billing import estimate
from story_manhua.cli import initialize, parser
from story_manhua.engine import load
from story_manhua.planning_context import POLICY as PLANNING
from story_manhua.planning_context import registry
from story_manhua.schemas import SCHEMAS, validate
from story_manhua.util import EngineError


class FocusedModel(DesignMixin, SemanticModel):
    def call(self, role, context, attempt=0, images=()):
        value, meta = super().call(role, context, attempt, images)
        if role == cinematic.SHOTS:
            for row in value["shots"]:
                key = row["character_refs"][0]["character_id"]
                row["scene_caption_en"] = f"@actor({key}) " + row["scene_caption_en"]
        return value, meta


def target(tmp_path):
    source, _ = novel(tmp_path)
    args = parser().parse_args(["init", "--project", str(tmp_path / "visual"), "--novel-project", str(source)])
    with patch("story_manhua.cli.read_settings", return_value={}):
        return initialize(args), source


def test_category_design_runs_concurrently_preserves_full_source_and_resume(tmp_path):
    barrier = threading.Barrier(2)

    class Concurrent(FocusedModel):
        def call(self, role, context, attempt=0, images=()):
            if role in {anchor_identity.CAST, staged_design.WORLD}:
                barrier.wait(timeout=5)
            return super().call(role, context, attempt, images)

    p, source = target(tmp_path)
    config, text, _ = p.read()
    assert config["visual_design_policy"] == anchor_identity.DESIGN_POLICY
    before = {path: path.read_bytes() for path in source.rglob('*') if path.is_file()}
    model, images = Concurrent(), VisualImages()
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    design_calls = [(r, c) for r, c, _ in model.calls if r in {anchor_identity.CAST, staged_design.WORLD, staged_design.PROPS}]
    assert {r for r, _ in design_calls} == {anchor_identity.CAST, staged_design.WORLD, staged_design.PROPS}
    assert len(design_calls) == 3 and result["visual_design_progress"]["peak_active"] >= 2
    for _, context in design_calls:
        assert [u["text"] for u in context["source_units"]] == ["He lifts the bowl.", "Mother speaks."]
        assert "prop_groups" not in context
    assert not any(r.startswith("prompt_compose") for r, _, _ in model.calls)
    assert {p['id'] for p in result["bible"]["characters"]} == {"herbalist", "mother"}
    assert all(len(asset["attempts"]) == 1 for asset in result["assets"].values())
    assert all(path.read_bytes() == raw for path, raw in before.items())
    count = len(model.calls), len(images.calls), (p.root / "project.json").read_bytes()
    run(p, model, images)
    assert count == (len(model.calls), len(images.calls), (p.root / "project.json").read_bytes())


def test_completed_entity_receipts_survive_another_job_network_interruption(tmp_path):
    class Interrupted(FocusedModel):
        fail = True

        def call(self, role, context, attempt=0, images=()):
            if role == staged_design.WORLD and self.fail:
                raise EngineError("UPSTREAM_NETWORK", "Interrupted environment job")
            return super().call(role, context, attempt, images)

    p, _ = target(tmp_path)
    model, images = Interrupted(), VisualImages()
    with pytest.raises(EngineError, match="Interrupted environment"):
        run(p, model, images)
    assert not images.calls
    complete = [load(p.root / "visual-design/cast.json")]
    assert complete and all(row["status"] == "complete" for row in complete)
    char_calls = sum(r == anchor_identity.CAST for r, _, _ in model.calls)
    model.fail = False
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert sum(r == anchor_identity.CAST for r, _, _ in model.calls) == char_calls


def test_context_rejection_splits_and_resumes_without_repeating_accepted_scope(tmp_path):
    class LargeCast(FocusedModel):
        rejected_spans = []
        read_spans = []
        interrupted = False

        def call(self, role, context, attempt=0, images=()):
            if role == anchor_identity.CAST and "visual_evidence" not in context:
                self.rejected_spans.append("full")
                raise EngineError("UPSTREAM_CONTEXT", "Provider rejected full cast task")
            if role == design_context.EVIDENCE:
                units = context["source_units"]
                span = tuple(unit["id"] for unit in units)
                self.read_spans.append(span)
                if span == (1, 2):
                    raise EngineError("UPSTREAM_CONTEXT", "Provider rejected combined evidence task")
                if span == (2,) and not self.interrupted:
                    self.interrupted = True
                    raise EngineError("UPSTREAM_NETWORK", "Connection interrupted after first range")
                return {"evidence": [{"source_unit": units[0]["id"], "quote": units[0]["text"],
                                     "detail": "Evidence from the source.", "entity_id": "", "entity_name": ""}]}, {}
            if role == anchor_identity.CAST:
                assert [row["source_unit"] for row in context["visual_evidence"]] == [1, 2]
                assert "source_units" not in context
            return super().call(role, context, attempt, images)

    p, _ = target(tmp_path)
    model, images = LargeCast(), VisualImages()
    config_before = (p.root / "project.json").read_bytes()
    with pytest.raises(EngineError, match="Connection interrupted"):
        run(p, model, images)
    props = p.root / "visual-design/props.json"
    props_before = props.read_bytes()
    assert load(props)["status"] == "complete"
    assert not images.calls
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert model.rejected_spans == ["full"]
    assert model.read_spans == [(1, 2), (1,), (2,), (2,)]
    assert props.read_bytes() == props_before
    assert (p.root / "project.json").read_bytes() == config_before


def test_resume_does_not_reset_exhausted_category_format_repairs(tmp_path):
    class InvalidCast(FocusedModel):
        def call(self, role, context, attempt=0, images=()):
            value, meta = super().call(role, context, attempt, images)
            if role == anchor_identity.CAST:
                value['characters'] = []
            return value, meta

    p, _ = target(tmp_path)
    model, images = InvalidCast(), VisualImages()
    with pytest.raises(EngineError):
        run(p, model, images)
    assert load(p.root / 'visual-design/cast.json')['status'] == 'repair_exhausted'
    assert sum(role == anchor_identity.CAST for role, _, _ in model.calls) == 3
    count = len(model.calls)
    with pytest.raises(EngineError):
        run(p, model, images)
    assert len(model.calls) == count and not images.calls


def test_format_repair_continues_at_same_attempt_after_network_interruption(tmp_path):
    class InterruptedRepair(FocusedModel):
        disconnected = False

        def call(self, role, context, attempt=0, images=()):
            if role == anchor_identity.CAST and context.get('format_recovery', {}).get('attempt') == 1:
                if not self.disconnected:
                    self.disconnected = True
                    self.calls.append((role, deepcopy(context), list(images)))
                    raise EngineError('UPSTREAM_NETWORK', 'Network failed during first repair')
            value, meta = super().call(role, context, attempt, images)
            if role == anchor_identity.CAST and 'format_recovery' not in context:
                value['characters'] = []
            return value, meta

    p, _ = target(tmp_path)
    model, images = InterruptedRepair(), VisualImages()
    with pytest.raises(EngineError, match='Network failed'):
        run(p, model, images)
    receipt = load(p.root / 'visual-design/cast.json')
    assert receipt['format_recovery']['next_attempt'] == 1
    assert receipt['format_recovery']['previous_response'] == {'characters': []}
    count = len(model.calls)
    assert run(p, model, images)['phase'] == 'COMPLETED_UNREVIEWED'
    resumed = [(r, c) for r, c, _ in model.calls[count:] if r == anchor_identity.CAST]
    assert len(resumed) == 1 and resumed[0][1]['format_recovery']['attempt'] == 1


def test_entity_design_preserves_exact_assignment_without_count_ceiling():
    registry = {f"item_{i}": {"id": f"item_{i}", "name": f"Item {i}"} for i in range(200)}
    rows = [{**row, "visual_description": "A source-specific object."} for row in registry.values()]
    staged_design.check_entities(rows, registry, additions=False)
    rows.append(deepcopy(rows[0]))
    with pytest.raises(EngineError, match="registry IDs"):
        staged_design.check_entities(rows, registry, additions=False)


def test_staged_design_output_has_no_prose_array_ceiling_but_preserves_id_format():
    schema = SCHEMAS[staged_design.CAST]["properties"]["characters"]["items"]
    assert "maxLength" not in schema["properties"]["immutable_identity"]
    assert "maxItems" not in schema["properties"]["appearance_sources"]
    assert "pattern" in schema["properties"]["id"]
    value = {**deepcopy(bible()["characters"][0]), "source_character_id": "herbalist", "drawable": True,
             "not_drawn_reason": "", "appearance_sources": [], "design_choices": []}
    value["immutable_identity"] = "Full source-specific identity. " * 1000
    validate(staged_design.CAST, {"characters": [value]})


def test_planning_view_retains_all_ids_variants_world_details_and_does_not_mutate_worker_bible():
    original = bible()
    original['characters'][0].update(appearance_sources=[{'source_start': 1, 'source_end': 2}],
                                     design_choices=['Unspecified appearance decision.'])
    prior = deepcopy(original)
    packet = registry({"planning_context_policy": PLANNING}, original)
    assert packet["locations"] == original["locations"] and packet["props"] == original["props"]
    assert packet["characters"][0]["variants"] == original["characters"][0]["variants"]
    assert packet['characters'][0]['immutable_identity'] == original['characters'][0]['immutable_identity']
    assert 'appearance_sources' not in packet['characters'][0] and 'design_choices' not in packet['characters'][0]
    assert original == prior and registry({}, original) is original


def rates():
    return {"policy": BILLING, "providers": {"nttcodex": {
        "input_vnd_per_million_min": 200, "input_vnd_per_million_max": 500,
        "output_vnd_per_million": 0, "cached_input": "standard_input"}}}


def test_pricing_charges_all_input_once_including_cached_subset_and_never_output():
    result = estimate([{"provider": "nttcodex", "usage": {"input_tokens": 1_000_000,
                      "cached_input_tokens": 900_000, "output_tokens": 10_000_000,
                      "reasoning_output_tokens": 5_000_000}}], rates())['providers']['nttcodex']
    assert result['known_input_tokens'] == 1_000_000
    assert result['estimated_vnd'] == {"min": 200, "max": 500}
    assert result['output_charge_vnd'] == 0 and not result['cached_input_discount']


def test_optional_pricing_marks_missing_usage_and_ignores_invalid_configuration():
    policy = rates()
    records = [{"provider": "nttcodex", "usage": None}, {"provider": "proxypal", "usage": {"input_tokens": 50}}]
    row = estimate(records, policy)['providers']['nttcodex']
    assert row['attempts_with_unknown_input'] == 1 and not row['estimate_covers_all_measured_attempts']
    assert estimate([], "bad")['status'] == 'not_configured'
    policy['providers']['nttcodex'] = None
    assert estimate([], policy)['providers']['nttcodex']['status'] == 'invalid_optional_rate'
