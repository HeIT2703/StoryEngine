import numpy as np
import pytest

from storyengine_audio.assets import sha256, write_derived_audio


def test_partial_export_can_resume_without_overwriting_a_valid_stem(tmp_path):
    path = tmp_path / "stem.wav"
    audio = np.zeros((100, 2), dtype=np.float32)
    audio[10] = 0.15
    assert write_derived_audio(path, audio, 48000) is False
    original_hash = sha256(path)
    assert write_derived_audio(path, audio, 48000) is True
    assert sha256(path) == original_hash


def test_changed_existing_stem_is_preserved_instead_of_silently_reused(tmp_path):
    path = tmp_path / "stem.wav"
    original = np.zeros((100, 2), dtype=np.float32)
    write_derived_audio(path, original, 48000)
    digest = sha256(path)
    with pytest.raises(RuntimeError, match="differs"):
        write_derived_audio(path, original + 0.01, 48000)
    assert sha256(path) == digest
