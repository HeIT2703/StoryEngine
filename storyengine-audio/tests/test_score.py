import numpy as np
import pytest
import soundfile as sf

from storyengine_audio.score import (
    anchor,
    duck_envelope,
    fit_background,
    loop_background,
    render_music,
)


def test_ambiguous_or_unplaced_source_anchor_cannot_get_an_invented_time():
    timing = {"text": "Cha gọi. Cha về.", "word_timestamps": []}
    with pytest.raises(ValueError, match="once"):
        anchor(timing, "Cha")
    with pytest.raises(ValueError, match="acoustic"):
        anchor(timing, "gọi.")


def test_anchor_uses_exact_reference_spans_and_measured_word_time():
    timing = {
        "text": "Cha về.",
        "word_timestamps": [
            {
                "word_index": 0,
                "word": "Cha",
                "source_start": 0,
                "source_end": 3,
                "start": 2.1,
                "end": 2.5,
            },
            {
                "word_index": 1,
                "word": "về.",
                "source_start": 4,
                "source_end": 7,
                "start": 2.6,
                "end": 3.0,
            },
        ],
    }
    assert anchor(timing, "Cha về.", edge="end")["time"] == 3.0
    assert anchor(timing, "Cha về.")["source_end"] == 7


def test_crossfade_loop_has_exact_length_and_does_not_mutate_raw_asset():
    asset = np.full((100, 2), 0.2, dtype=np.float32)
    original = asset.copy()
    result = loop_background(asset, 347, 20)
    assert result.shape == (347, 2)
    assert np.allclose(result, 0.2)
    assert np.array_equal(asset, original)


def test_ducking_lowers_background_during_speech_and_releases_in_silence():
    voice = np.zeros((4000, 1), dtype=np.float32)
    voice[:2000] = 0.1
    original = voice.copy()
    envelope = duck_envelope(voice, 1000)
    assert envelope[1000] < 0.51
    assert envelope[-1] > 0.98
    assert np.array_equal(voice, original)


def test_overload_repair_changes_background_only_and_preserves_narration_gain():
    voice = np.array([[0.7], [-0.8]], dtype=np.float32)
    background = np.array([[0.7, 0.8], [-0.8, -0.5]], dtype=np.float32)
    gain = fit_background(voice, background, 0.98)
    mix = voice + background * gain
    assert 0 < gain < 1
    assert np.max(np.abs(mix)) <= 0.980001
    assert np.allclose(mix - background * gain, voice)


def test_reused_music_offset_is_crossfaded_at_the_internal_wrap(tmp_path):
    (tmp_path / "assets").mkdir()
    ramp = np.repeat(np.linspace(0, 0.8, 3000, dtype=np.float32)[:, None], 2, axis=1)
    sf.write(tmp_path / "assets/theme.wav", ramp, 1000, subtype="FLOAT")
    bed, _ = render_music(tmp_path, {}, [{"asset": "theme", "asset_offset": 0.4}], 3500, 1000)
    assert np.max(np.abs(np.diff(bed[:, 0]))) < 0.01


def test_single_use_music_does_not_silently_loop_a_short_asset(tmp_path):
    (tmp_path / "assets").mkdir()
    sf.write(
        tmp_path / "assets/theme.wav",
        np.ones((1000, 2), dtype=np.float32) * 0.1,
        1000,
        subtype="FLOAT",
    )
    with pytest.raises(ValueError, match="too short"):
        render_music(tmp_path, {}, [{"asset": "theme", "playback": "once"}], 2000, 1000)


def test_single_use_music_consumes_a_contiguous_measured_scope(tmp_path):
    (tmp_path / "assets").mkdir()
    raw = np.repeat(np.linspace(0.1, 0.8, 9000, dtype=np.float32)[:, None], 2, axis=1)
    sf.write(tmp_path / "assets/theme.wav", raw, 1000, subtype="FLOAT")
    bed, notes = render_music(
        tmp_path,
        {},
        [{"asset": "theme", "playback": "once", "asset_offset": 2, "transition_seconds": 0.1}],
        5000,
        1000,
    )
    assert notes[0]["repeated"] is False
    assert notes[0]["asset_source_start"] == 2
    assert notes[0]["asset_consumed_frames"] == 5000
    assert bed[1800, 0] < bed[2000, 0] < bed[2200, 0]
    assert bed.shape == (5000, 2)
