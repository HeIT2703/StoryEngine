import numpy as np
import pytest

from storyengine_audio.background import block_levels, protect_narration


def test_background_caps_cover_soft_speech_transients_and_short_last_block():
    rate = 1000
    rng = np.random.default_rng(5)
    voice = np.r_[np.full(800, 0.2), np.full(400, 0.005), np.zeros(400), np.full(407, 0.08)].astype(
        np.float32
    )[:, None]
    before = voice.copy()
    music = rng.uniform(-0.8, 0.8, (len(voice), 2)).astype(np.float32)
    music[401] = 4.0
    controlled, note = protect_narration(voice, music, rate)
    vr, vp, _, _ = block_levels(voice, rate, 0.4)
    mr, mp, _, _ = block_levels(controlled, rate, 0.4)
    active = vr >= 10 ** (-55 / 20)
    assert np.all(mr[active] <= vr[active] * 10 ** (-24 / 20) * 1.00001)
    assert np.all(mp[active] <= vp[active] * 10 ** (-18 / 20) * 1.00001)
    assert np.max(mp) <= 10 ** (-28 / 20) * 1.00001
    assert np.max(mr) <= 10 ** (-38 / 20) * 1.00001
    assert np.array_equal(voice, before)
    assert note["maximum_gain"] <= 1
    assert controlled.shape == music.shape


def test_silence_short_clip_and_no_music_are_valid():
    for size in (1, 7, 21):
        voice = np.zeros((size, 1), dtype=np.float32)
        music = np.full((size, 2), 0.8, dtype=np.float32)
        result, note = protect_narration(voice, music, 1000)
        assert np.max(np.abs(result)) <= 10 ** (-38 / 20) * 1.00001
        assert note["minimum_measured_rms_margin_db"] is None
        silent, _ = protect_narration(voice, np.zeros_like(music), 1000)
        assert np.count_nonzero(silent) == 0


def test_stereo_voice_does_not_cancel_and_inputs_are_checked():
    voice = np.tile([0.2, -0.2], (100, 1)).astype(np.float32)
    music = np.ones_like(voice)
    _, note = protect_narration(voice, music, 1000)
    assert note["speech_active_blocks"] == 1
    with pytest.raises(ValueError):
        protect_narration(voice[:-1], music, 1000)
    with pytest.raises(ValueError):
        protect_narration(voice, music * np.nan, 1000)
    with pytest.raises(ValueError):
        protect_narration(voice, music, 1000, rms_margin_db=-1)
