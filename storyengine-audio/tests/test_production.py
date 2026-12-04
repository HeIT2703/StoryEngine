import hashlib
import json

import numpy as np
import pytest
import soundfile as sf

from storyengine_audio.directing import combine, sections, validate_direction
from storyengine_audio.production import snapshot
from storyengine_audio.soundtrack import render, schedule


def test_pin_a_segment_and_allow_only_punctuation(tmp_path):
    source = "Cốc cốc. Bà mở cửa.\n"
    a_output, project = tmp_path / "A", tmp_path / "C"
    a_output.mkdir()
    project.mkdir()
    digest = hashlib.sha256(source.encode()).hexdigest()
    manifest = {
        "script_complete": True, "audio_text_sha256": digest,
        "segments": [{"id": "chapter_01", "start": 0, "end": len(source) - 1,
                      "audio_text_sha256": digest}],
    }
    (a_output / "full_novel_audio.txt").write_bytes(source.encode())
    (a_output / "audio_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    artifact, _, revision = snapshot(a_output, project)
    assert artifact.read_bytes() == source.encode()
    assert revision["audio_text_sha256"] == digest
    section, = sections(source, manifest["segments"])
    identifier = section["sentences"][0]["id"]
    result = {"summary": "", "edits": [{"at": identifier, "text": "Cốc, cốc."}],
              "music": [{"at": identifier, "action": "silence"}]}
    validate_direction(section, result, first=True)
    edited, cues = combine(source, [section], [result])
    assert edited == "Cốc, cốc. Bà mở cửa.\n"
    assert cues[0]["source_text"] == "Cốc cốc."
    result["edits"][0]["text"] = "Gõ cửa."
    with pytest.raises(ValueError, match="punctuation"):
        validate_direction(section, result, first=True)


def test_streaming_soundtrack_keeps_voice_and_aligns_music_to_source(tmp_path):
    rate = 1000
    frames = rate * 165
    timing = {"sample_rate": rate, "sample_count": frames, "clips": [{
        "source_mapping": [
            {"source_start": 0, "source_end": 10, "start_ms": 100},
            {"source_start": 10, "source_end": 20, "start_ms": 150000},
        ],
    }]}
    first = {
        "at": "a_00000000", "action": "music", "source_start": 0, "source_end": 10,
        "prompt": "Slow piano", "theme": "home",
    }
    second = {
        "at": "a_00000010", "action": "silence", "source_start": 10, "source_end": 20,
        "prompt": "", "theme": "",
    }
    score = schedule([first, second], timing, "Historical family drama")
    assert score["sections"][-1]["start"] == rate * 150
    assert len(score["assets"]) == 3
    assets = tmp_path / "assets"
    for asset in score["assets"]:
        directory = assets / asset["id"]
        directory.mkdir(parents=True)
        t = np.arange(round(rate * asset["seconds"])) / rate
        lead = 0.18 * np.sin(2 * np.pi * 17 * t)
        sf.write(directory / "music.wav", np.column_stack((lead, lead)), rate, subtype="FLOAT")
    dry = (0.24 * np.sin(2 * np.pi * 11 * np.arange(frames) / rate)).astype(np.float32)
    sf.write(tmp_path / "dry.wav", dry, rate, subtype="PCM_24")
    metrics = render(tmp_path / "dry.wav", assets, score, tmp_path)
    voice, _ = sf.read(tmp_path / "dry.wav", dtype="float32", always_2d=True)
    music, _ = sf.read(tmp_path / "music.wav", dtype="float32", always_2d=True)
    master, _ = sf.read(tmp_path / "master.wav", dtype="float32", always_2d=True)
    np.testing.assert_allclose(master - music, np.broadcast_to(voice, master.shape), atol=3e-7)
    assert np.any(music[:rate * 149])
    assert not np.any(music[rate * 155:])
    assert metrics["peak"] < 1 and metrics["frames"] == frames
