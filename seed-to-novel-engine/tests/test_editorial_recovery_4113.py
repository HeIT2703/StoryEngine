from collections import Counter
from copy import deepcopy

from test_release_quality import ReleaseClient, release_project
from test_v3_10_upgrades import run

from novel_engine.operations import circuit
from novel_engine.scene_boundary import editorial_hints
from novel_engine.util import EngineError, digest


class GroupClient(ReleaseClient):
    def __init__(self):
        super().__init__(total=6)
        self.group_calls = Counter()
        self.fail_group = True
        self.reread = []

    def call(self, role, context, attempt=0):
        if role in ("audio_audit_segment", "causal_audit_segment"):
            group = tuple(context["chapter_scope"])
            self.group_calls[role, group] += 1
            if self.fail_group and role == "audio_audit_segment" and group == (5, 6):
                raise EngineError("MODEL_OUTPUT", "Fixture malformed segment JSON")
            assert [chapter["chapter"] for chapter in context["chapters"]] == list(group)
            paragraph = context["chapters"][0]["paragraphs"][0]
            return {"summary": "Read this group", "issues": [], "anchors": [
                {"source_id": paragraph["id"], "observation": "A consequential source passage."},
            ]}, {"role": role}
        if role in ("audio_audit_synthesis_v2", "causal_audit_synthesis_v2"):
            assert context["coverage"] == [[1, 2, 3, 4], [5, 6]]
            if role == "causal_audit_synthesis_v2":
                if context["reread_available"]:
                    return {"report": None, "reread": [{"chapter": 4, "first_paragraph": "p00001",
                            "last_paragraph": "p00001"}], "dismissed": []}, {"role": role}
                self.reread = [row["chapter"] for row in context["reread_sources"]]
                assert [p["id"] for p in context["reread_sources"][0]["paragraphs"]] == ["c04-p00001"]
            ordinary = "audio_reader_review" if role == "audio_audit_synthesis_v2" else "causality_audit"
            report, _ = super().call(ordinary, context, attempt)
            return {"report": report, "reread": [], "dismissed": []}, {"role": role}
        return super().call(role, context, attempt)


def test_group_resume_keeps_successful_sections_and_framing(tmp_path):
    store, client = release_project(tmp_path, total=6), GroupClient()
    first = run(store, client)
    assert first["body_complete"] and first["script_complete"] and not first["editorial_ready"]
    assert first["editorial_interruption"]["code"] == "MODEL_OUTPUT"
    assert client.group_calls["audio_audit_segment", (1, 2, 3, 4)] == 1
    assert client.group_calls["audio_audit_segment", (5, 6)] == 3
    assert client.group_calls["causal_audit_segment", (5, 6)] == 1
    assert client.reread == [4]
    body = digest(store.manuscript())
    config = store.config_path.read_bytes()
    # A prior-version circuit for the old combined finish step is still on disk.
    for _ in range(5):
        circuit(store.root, success=False)
    client.fail_group = False
    second = run(store, client)
    assert second["editorial_ready"]
    assert client.group_calls["audio_audit_segment", (1, 2, 3, 4)] == 1
    assert client.group_calls["audio_audit_segment", (5, 6)] == 4
    assert client.group_calls["causal_audit_segment", (5, 6)] == 1
    assert client.calls.count("intro_hook") == client.calls.count("outro_cta") == 1
    assert store.editorial_review()["coverage"] == [[1, 2, 3, 4], [5, 6]]
    assert digest(store.manuscript()) == body
    assert store.config_path.read_bytes() == config


def test_open_audit_circuit_cannot_block_intro_or_outro(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient()
    for _ in range(5):
        circuit(store.root, success=False, scope="audio_reader_review")
    status = run(store, client)
    assert status["editorial_interruption"]["code"] == "CIRCUIT_OPEN"
    assert status["script_complete"] and not status["editorial_ready"]
    assert "audio_reader_review" not in client.calls
    assert client.calls.count("intro_hook") == client.calls.count("outro_cta") == 1


def test_boundary_replay_uses_one_patch_and_preserves_unique_prose(tmp_path):
    store, client = release_project(tmp_path), ReleaseClient(repair_beat=2)
    delegate = client.call
    repeated = ("The guard slowly reads the seal on the box and gives the box to Mai.\n\n"
                "Mai turns the box over and calls out the name printed on the yellow paper.")
    ending = "REPAIRED. The messenger returns with news from a different gate."

    def call(role, context, attempt=0):
        if role == "scene_boundary_patch":
            client.calls.append(role)
            assert context["beat_indices"] == [1, 2]
            assert len(context["literal_matches"]) == 2
            return {"edits": [{"beat_index": 2, "first_paragraph": "p00001",
                               "last_paragraph": "p00002", "replacement": ""}]}, {"role": role}
        value, receipt = delegate(role, context, attempt)
        if role == "beat_writer" and context["chapter"] == 1 and context["beat_index"] <= 2:
            value = deepcopy(value)
            value["beat_text"] = repeated if context["beat_index"] == 1 else f"{repeated}\n\n{ending}"
            if context["beat_index"] == 2:
                value["beat_text"] = value["beat_text"].replace("REPAIRED. ", "")
        if role == "literary_qa" and client.calls.count("scene_boundary_patch"):
            value.update(verdict="PASS", issues=[], failed_beat_indices=[])
        return value, receipt

    client.call = call
    run(store, client)
    source = store.chapter_records()[0]["text"]
    assert source.count(repeated) == 1
    assert ending.removeprefix("REPAIRED. ") in source
    assert client.calls.count("scene_boundary_patch") == 1
    assert "beat_repair" not in client.calls


def test_edited_sentence_replay_hints_across_and_within_scenes():
    first = "Ba lão tổ không thu tay. Kẻ trước cổng siết chưởng, ép lớp kiếm chắn võng xuống."
    second = "Ba lão tổ vẫn chống trả. Kẻ trước cổng lại siết chưởng, ép lớp kiếm chắn võng xuống."
    closing = "Lục Trầm hạ hai ngón tay và ba đường kiếm đồng loạt khép lại."
    hints = editorial_hints(
        {"1": {"beat_text": first}, "2": {"beat_text": f"{second}\n\n{closing}\n\n{first}"}},
        closing,
    )
    assert {row["scope"] for row in hints} == {"adjacent_beats", "same_beat"}
    assert any(row["scope"] == "previous_chapter_to_opening"
               for row in editorial_hints({"1": {"beat_text": second}}, first))
    assert not editorial_hints({"1": {"beat_text": "Ông đáp: Không."}}, "Ông đáp: Không.")


def test_intro_repair_reuses_review_of_unchanged_spoken_chapters(tmp_path):
    store, client = release_project(tmp_path, total=6), GroupClient()
    client.fail_group = False
    counts = Counter()
    delegate = client.call

    def call(role, context, attempt=0):
        value, meta = delegate(role, context, attempt)
        if role == "script_review":
            key = tuple(c["chapter"] for c in context["chapters"])
            counts[key] += 1
            if not key and counts[key] == 1:
                value.update(verdict="REPAIR_NEEDED", framing_issues=[{
                    "severity": "major", "scope": "intro", "repair_kind": "text",
                    "description": "The fixture introduction needs a new bridge.",
                    "evidence": "Opening boundary.", "recommendation": "Revise only the intro.",
                }])
        if role == "framing_repair":
            value["outro"] = deepcopy(context["outro"])
        return value, meta

    client.call = call
    assert run(store, client)["editorial_ready"]
    assert counts == {(1, 2, 3, 4): 2, (5, 6): 1, (): 2}
