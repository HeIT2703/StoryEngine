"""B's shared narration groups retain actual scene anchors at C's audio handoff."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from storyengine_video.timeline import visual_start_times
from storyengine_video.util import EngineError


def frame(shot, anchor=None, weight=1):
    result = {"shot": shot, "start": 0, "end": 100}
    if anchor is not None:
        result.update(screen_anchor=anchor, screen_weight=weight)
    return result


def test_different_b_source_anchors_do_not_become_equal_halves_in_c():
    frames = [frame(1, 0), frame(2, 10)]
    assert visual_start_times(frames, lambda offset: offset) == {1: 0, 2: 10}


def test_same_sentence_views_share_only_that_anchor_window_by_weight():
    frames = [frame(1, 0, 2), frame(2, 0, 1), frame(3, 30)]
    assert visual_start_times(frames, lambda offset: offset) == {1: 0, 2: 20, 3: 30}


def test_old_visuals_keep_equal_share_without_migration():
    assert visual_start_times([frame(1), frame(2)], lambda offset: offset) == {1: 0, 2: 50}


def test_reversed_declared_anchors_are_reported_instead_of_silently_reordered():
    with pytest.raises(EngineError, match="anchors"):
        visual_start_times([frame(1, 50), frame(2, 10)], lambda offset: offset)


def test_c_import_preserves_b_anchors_weights_and_editing_suggestion(tmp_path):
    from test_pipeline import fixture

    from storyengine_video.source import initialize, read_project
    from storyengine_video.util import atomic_write, dumps, load_json

    novel, visual, _ = fixture(tmp_path)
    path = visual / "output/video_manifest.json"
    board = load_json(path)
    for n, entry in enumerate(board["frames"]):
        entry.update(screen_anchor_character_start=n * 10, screen_duration_weight=n + 1,
                     editing_cue={"motion": "push_in", "transition": "cut", "visual_effect": "none", "sound_effect": "none"})
    atomic_write(path, dumps(board))
    initialize(tmp_path / "anchored-video", novel, visual)
    _, inputs, _ = read_project(tmp_path / "anchored-video")
    assert [(f["screen_anchor"], f["screen_weight"]) for f in inputs["frames"]] == [(0, 1), (10, 2)]
    assert inputs["frames"][0]["editing_suggestion"]["motion"] == "push_in"
