"""Complete narrative fields and committed history, including legacy checkpoint views."""

from copy import deepcopy
from types import SimpleNamespace

from test_request_context import resolve
from test_v3_10_upgrades import MicroClient, project, run

from novel_engine.memory import request_view
from novel_engine.request_context import prepare
from novel_engine.schemas import validate
from novel_engine.util import digest, dumps


def test_narrative_fields_accept_short_or_long_complete_prose_without_character_quotas():
    for text in ("A.", "Đủ nguyên văn. " * 12000):
        assert validate("writer", {"title": "Title", "text": text})["text"] == text
        value = {"chapter": 1, "beat_index": 1, "chapter_title": "Title", "beat_text": text, "ends_with_hook": False}
        assert validate("beat_writer", value)["beat_text"] == text
        assert validate("beat_repair", value)["beat_text"] == text


def test_chapter_summary_and_running_memory_are_not_shortened_by_schema():
    value, _ = MicroClient().call("state_extractor", {})
    value.update(summary="Source summary " * 1000, memory_summary="Remember this source. " * 2000)
    assert validate("state_extractor", value) == value


def test_spoken_intro_outro_and_bridge_have_no_character_ceilings():
    intro = {"hook_text": "Source hook " * 1000, "hook_technique": "emotional_stakes",
             "bridge_sentence": "Source bridge " * 100, "titles": ["Title"] * 5,
             "thumbnail_texts": ["Thumb"] * 3, "suitability_notes": []}
    outro = {"outro_text": "Source ending " * 1000, "emotional_aftermath": "Source coda " * 100,
             "question": "A source-specific question? " * 100, "cta_included": True,
             "pinned_comment": "Source discussion " * 100}
    assert validate("intro_hook", intro) == intro
    assert validate("outro_cta", outro) == outro


def test_all_prior_chapters_and_summaries_rehydrate_from_commits_without_mutating_identity():
    records = [{"chapter": n, "text": f"Chapter {n}\r\n" + "Nguyên văn. " * 1000,
                "summary": f"Summary {n} " + "Đủ chi tiết. " * 100} for n in range(1, 8)]
    store = SimpleNamespace(chapter_records=lambda: deepcopy(records), pointer=lambda: {"revision": "source"})
    logical = {"chapter_prefix": {"chapter": 8, "previous_passage": "Old short tail",
                                 "recent_summaries": [{"chapter": 7, "text": "Old compressed summary"}],
                                 "prior_canon": {"facts": {"fact": "Actual fact"}}}}
    before = digest(dumps(logical))
    view = request_view(store, logical)
    assert view["chapter_prefix"]["prior_chapters"] == records
    assert view["chapter_prefix"]["previous_passage"] == records[-1]["text"]
    assert len(view["chapter_prefix"]["recent_summaries"]) == 7
    packet, _ = prepare("beat_writer", view)
    assert resolve(packet, packet) == view
    assert digest(dumps(logical)) == before


def test_legacy_summary_count_does_not_drop_memories_and_new_calls_get_full_history(tmp_path):
    store = project(tmp_path, total=6, memory_policy="legacy_checkpoint_identity", recent_summary_count=3)
    client = MicroClient(total=6)
    assert run(store, client)["script_complete"]
    assert len(store.read()["active"]["recent_summaries"]) == 6
    last = next(data for role, data in client.contexts if role == "beat_writer" and data["chapter"] == 6)
    assert [row["chapter"] for row in last["chapter_prefix"]["prior_chapters"]] == [1, 2, 3, 4, 5]
    assert len(last["chapter_prefix"]["recent_summaries"]) == 5
    assert "recent_summary_count" in store.config()  # Config bytes remain pinned, field ignored.
