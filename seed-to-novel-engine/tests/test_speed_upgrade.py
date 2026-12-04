"""Immutable paragraph edits and concurrent ledger integrity."""

import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from novel_engine.operations import Ledger
from novel_engine.prose_patch import apply_edits, paragraphs
from novel_engine.schemas import validate
from novel_engine.util import EngineError


def test_paragraph_edits_preserve_every_untouched_byte_and_allow_wide_structural_changes():
    source = "First paragraph.\n\nSecond line\ncontinues here.\n\nLast paragraph."
    assert [p["id"] for p in paragraphs(source)] == ["p00001", "p00002", "p00003"]
    result = apply_edits(source, [{"first_paragraph": "p00002", "last_paragraph": "p00002", "replacement": "Revised middle."}])
    assert result == "First paragraph.\n\nRevised middle.\n\nLast paragraph."
    assert apply_edits(source, []) == source
    assert apply_edits(source, [{"first_paragraph": "p00001", "last_paragraph": "p00003", "replacement": "A fully revised chapter."}]) == "A fully revised chapter."
    validate("final_scene_patch", {"chapter": 1, "title": "Title", "edits": [
        {"first_paragraph": "p00001", "last_paragraph": "p00001", "replacement": "x" * 150000}]})


def test_bad_patch_cannot_overwrite_unrelated_ranges():
    with pytest.raises(EngineError, match="unknown"):
        apply_edits("One.\n\nTwo.", [{"first_paragraph": "p00003", "last_paragraph": "p00003", "replacement": "X"}])
    with pytest.raises(EngineError, match="disjoint"):
        apply_edits("One.\n\nTwo.", [{"first_paragraph": "p00001", "last_paragraph": "p00002", "replacement": "X"},
                                     {"first_paragraph": "p00002", "last_paragraph": "p00002", "replacement": "Y"}])


def test_parallel_review_attempts_cannot_lose_ledger_entries(tmp_path):
    def job(n):
        ledger = Ledger(tmp_path)
        ident = ledger.start("review" + str(n), 0)
        ledger.finish(ident, "success", {"usage": {"input_tokens": 10, "output_tokens": 2}}, elapsed=1)
        return ident

    with ThreadPoolExecutor(max_workers=8) as pool:
        identifiers = list(pool.map(job, range(40)))
    data = Ledger(tmp_path).read()
    assert {x["id"] for x in data["attempts"]} == set(identifiers)
    assert all(x["status"] == "success" for x in data["attempts"])
    assert data["summary"]["input_tokens"] == 400


def test_audio_and_causality_agents_actually_overlap_on_the_same_snapshot(tmp_path):
    from test_release_quality import ReleaseClient, release_project
    from test_v3_10_upgrades import run

    barrier = threading.Barrier(2)

    class ConcurrentReview(ReleaseClient):
        def call(self, role, context, attempt=0):
            if role in {"audio_reader_review", "causality_audit"}:
                assert len(context["chapters"]) == 2
                barrier.wait(timeout=10)
            return super().call(role, context, attempt)

    store, client = release_project(tmp_path), ConcurrentReview()
    assert run(store, client)["phase"] == "COMPLETED"
    calls = len(client.calls)
    run(store, client)
    assert len(client.calls) == calls
