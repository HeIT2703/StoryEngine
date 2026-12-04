"""A rejected complete edition must not discard the user's remaining edit round."""

from test_v3_10_upgrades import MicroClient, project, run

from novel_engine.util import atomic_write, dumps, load_json


class BadReview(MicroClient):
    def call(self, role, context, attempt=0):
        value, metadata = super().call(role, context, attempt)
        if role == "audio_reader_review":
            value["verdict"] = "REPAIR_NEEDED"
            value["issues"] = [{"severity": "major", "category": "continuity", "chapters": [1],
                                "description": "Fixture count regression", "evidence": "Three objects become five",
                                "recommendation": "Preserve the three-object chain"}]
        return value, metadata


def test_second_round_receives_candidate_regressions_and_resume_spends_nothing_more(tmp_path):
    class RejectFirst(BadReview):
        def __init__(self):
            super().__init__(selection="original")
            self.selections = 0

        def call(self, role, context, attempt=0):
            if role == "edition_selection":
                self.selections += 1
                self.selection = "original" if self.selections == 1 else "candidate"
            return super().call(role, context, attempt)

    store, client = project(tmp_path, final_revision_budget=2), RejectFirst()
    run(store, client)
    progress = load_json(store.root / "temp/final_revision_progress.json")
    assert [row["round"] for row in progress["results"]] == [1, 2]
    assert progress["results"][0]["retained_original"]
    assert progress["results"][1]["applied"]
    plans = [context for role, context in client.contexts if role == "manuscript_edit_plan"]
    assert len(plans) == 2
    feedback = plans[1]["previous_revision_results"][0]["rejection_feedback"]
    assert feedback["selection_decisions"][0]["regressions"] == ["Fixture regression"]
    assert feedback["candidate_audit"]["verdict"] == "REPAIR_NEEDED"
    before = len(client.calls), store.pointer()
    run(store, client)
    assert before == (len(client.calls), store.pointer())


def test_legacy_finished_after_rejection_can_use_only_the_remaining_round(tmp_path):
    class StopSecond(BadReview):
        def call(self, role, context, attempt=0):
            result = super().call(role, context, attempt)
            if role == "edition_selection":
                self.interrupt = "manuscript_edit_plan"
            return result

    store = project(tmp_path, final_revision_budget=2)
    client = StopSecond(selection="original")
    run(store, client)
    path = store.root / "temp/final_revision_progress.json"
    progress = load_json(path)
    progress["finished"] = True  # pre-4.8.1 state
    progress["results"][0].pop("rejection_feedback", None)
    atomic_write(path, dumps(progress))
    before = client.calls.count("manuscript_edit_plan")
    run(store, client)
    assert client.calls.count("manuscript_edit_plan") == before + 1
    assert store.final_revision_count() == 2
    feedback = [context for role, context in client.contexts if role == "manuscript_edit_plan"][-1]
    assert feedback["previous_revision_results"][0]["rejection_feedback"]["selection_decisions"]
