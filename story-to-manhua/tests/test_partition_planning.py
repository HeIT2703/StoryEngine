from copy import deepcopy

import pytest
from test_cinematic_coverage import frame
from test_pipeline_v3 import run
from test_semantic_shots import SemanticModel
from test_source_contracts import source_project
from test_visual_v21 import VisualImages

from story_manhua import cinematic
from story_manhua.engine import save, source_units
from story_manhua.partition_plan import POLICY, partitions
from story_manhua.util import EngineError, digest, dumps, load_json


def project(tmp_path):
    p = source_project(tmp_path, screen_coverage_policy=cinematic.POLICY)
    config, text, state = p.read()
    units = source_units(text)
    assert len(units) >= 2
    config["source_segments"] = [{"id": f"chapter_{u['id']}", "kind": "chapter", "chapter": u["id"],
                                  "start": u["start"], "end": u["end"]} for u in units]
    save(p.root / "project.json", config)
    state["config_sha256"] = digest(dumps(config))
    save(p.root / "state.json", state)
    return p


class Model(SemanticModel):
    def __init__(self, images, fail_review=None):
        super().__init__()
        self.images, self.fail_review = images, fail_review
        self.directed, self.reviewed = [], []

    def call(self, role, context, attempt=0, images=()):
        if role == cinematic.DIRECTOR:
            first, last = context["source_units"][0]["id"], context["source_units"][-1]["id"]
            if first > 1:
                assert len(self.images.calls) >= 2, "First chapter must render before planning the next"
            self.directed.append(first)
            value, meta = super().call(role, context, attempt, images)
            value["scenes"][0].update(source_start=first, source_end=last)
            return value, meta
        if role == cinematic.REVIEW:
            first = context["source_units"][0]["id"]
            if first == self.fail_review:
                raise EngineError("UPSTREAM_TIMEOUT", "Simulated provider 524")
            self.reviewed.append(first)
        if role == cinematic.SHOTS:
            self.calls.append((role, deepcopy(context), list(images)))
            first, last = context["source_units"][0]["id"], context["source_units"][-1]["id"]
            return {"shots": [frame(first, last)], "plan_challenges": []}, {"role": role}
        return super().call(role, context, attempt, images)


def test_review_interruption_resumes_saved_director_without_redrawing_accepted_chapter(tmp_path):
    p, images = project(tmp_path), VisualImages()
    model = Model(images, fail_review=2)
    before = (p.root / "source.txt").read_bytes()
    with pytest.raises(EngineError, match="524"):
        run(p, model, images)
    state = p.read()[2]
    assert state["plan_partition_policy"] == POLICY
    assert state["planning_progress"]["planned_through"] == 1
    old = deepcopy(state["assets"])
    assert model.directed == [1, 2]
    receipt = load_json(p.root / "scene-plans/part_2.json")["data"]
    assert receipt["status"] == "planned"
    model.fail_review = None
    result = run(p, model, images)
    assert result["phase"] == "COMPLETED_UNREVIEWED"
    assert model.directed.count(2) == 1
    assert all(result["assets"][key] == value for key, value in old.items())
    assert (p.root / "source.txt").read_bytes() == before
    shots = [s for k in sorted(result["boards"], key=int) for s in result["boards"][k]]
    assert [s["source_start"] for s in shots] == list(range(1, len(source_units(p.read()[1])) + 1))
    count = len(model.calls), len(images.calls)
    run(p, model, images)
    assert (len(model.calls), len(images.calls)) == count


def test_partition_ownership_keeps_global_ids_and_all_source_without_content_ceiling():
    units = [{"id": n, "start": n * 10, "end": n * 10 + 9, "text": "x" * 10000} for n in range(1, 201)]
    config = {"source_segments": [{"id": "first", "kind": "chapter", "start": 10, "end": 1000},
                                   {"id": "second", "kind": "chapter", "start": 1000, "end": 2010}]}
    rows = partitions(units, config)
    assert [u for row in rows for u in row["units"]] == units
    assert rows[1]["units"][0]["id"] == 100
