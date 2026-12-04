import json

import numpy as np
import pytest
import soundfile as sf

from storyengine_audio.subtitles import RATE, Span, export, make_cues, sha256, tokens


def timed_clip(folder, name, render, spoken, entries):
    path = folder / f"{name}.mp3"
    sf.write(path, np.zeros(2 * RATE, dtype="float32"), RATE, format="MP3")
    words = []
    cursor = 0
    for word, start, end in entries:
        cursor = spoken.index(word, cursor)
        words.append({
            "word": word, "start": start, "end": end,
            "spoken_start": cursor, "spoken_end": cursor + len(word),
        })
        cursor += len(word)
    path.with_name(path.name + ".words.json").write_text(json.dumps({
        "method": "group_b_onnx", "audio": path.name, "audio_sha256": sha256(path),
        "time_unit": "seconds", "offset_unit": "unicode_codepoint",
        "duration_seconds": round(sf.info(path).frames / RATE, 6),
        "text": render, "spoken_text": spoken, "word_timestamps": words,
    }), encoding="utf-8")
    return path


def test_subtitles_preserve_source_spans_and_clip_offsets(tmp_path):
    first = timed_clip(tmp_path, "one", "Ting… Còn 20.", "tinh… còn hai mươi.", [
        ("tinh", .09, .30), ("còn", .32, .40), ("hai", .41, .55), ("mươi", .55, .73),
    ])
    second = timed_clip(tmp_path, "two", "“Đi đi con!”", "“đi đi con!”", [
        ("đi", .09, .30), ("đi", .31, .46), ("con", .47, .67),
    ])
    text = '\ufeffTing! Còn 20.\r\n\r\n“Đi đi con!”'
    source = tmp_path / "script.txt"
    source.write_bytes(text.encode("utf-8"))
    output = tmp_path / "out"
    report = export(source, [first, second], output, [])
    assert report["source_sha256"] == sha256(source)
    assert [cue["text"] for cue in report["cues"]] == ["Ting! Còn 20.", "“Đi đi con!”"]
    assert [cue["start_ms"] for cue in report["cues"]] == [90, 2090]
    assert report["cues"][0]["end_ms"] == 1040
    assert report["clips"][1]["offset_samples"] == RATE * 2
    assert report["clips"][0]["source_mapping"][2]["spoken_word_end"] == 4
    assert sf.info(output / "narration.wav").frames == report["sample_count"] == RATE * 4
    assert "00:00:02,090 --> 00:00:03,020" in (
        output / "narration.srt"
    ).read_text(encoding="utf-8")


@pytest.mark.parametrize("failure", ["missing_source", "hash", "missing_word"])
def test_incomplete_evidence_does_not_publish_subtitles(tmp_path, failure):
    audio = timed_clip(tmp_path, "one", "Có mưa.", "có mưa.", [
        ("có", .1, .3), ("mưa", .4, .7),
    ])
    source = tmp_path / "script.txt"
    source.write_text("Có mưa. Trời tối." if failure == "missing_source" else "Có mưa.",
                      encoding="utf-8")
    if failure != "missing_source":
        sidecar = audio.with_name(audio.name + ".words.json")
        changed = json.loads(sidecar.read_text(encoding="utf-8"))
        if failure == "hash":
            changed["audio_sha256"] = "different"
        else:
            changed["word_timestamps"].pop()
        sidecar.write_text(json.dumps(changed), encoding="utf-8")
    out = tmp_path / "out"
    with pytest.raises(ValueError):
        export(source, [audio], out, [])
    assert not out.exists()


def test_short_sound_can_share_subtitle_with_next_tts_clip(tmp_path):
    first = timed_clip(tmp_path, "one", "Ting!", "ting!", [("ting", 1.63, 1.85)])
    second = timed_clip(tmp_path, "two", "Hệ thống gọi.", "hệ thống gọi.", [
        ("hệ", .08, .31), ("thống", .32, .57), ("gọi", .63, .87),
    ])
    source = tmp_path / "script.txt"
    source.write_text("Ting! Hệ thống gọi.", encoding="utf-8")
    result = export(source, [first, second], tmp_path / "out", [])
    assert [cue["text"] for cue in result["cues"]] == ["Ting! Hệ thống gọi."]
    assert result["cues"][0]["speech_end_ms"] == 2870


def test_cues_split_at_measured_pause_without_requiring_punctuation():
    source = "Cậu ngồi xuống bên bàn gỗ mẹ bưng nồi cơm ra"
    spans = []
    for index, token in enumerate(tokens(source)):
        start = index * 180 + (470 if index >= 6 else 0)
        spans.append(Span(token.start, token.end, index, index + 1, start, start + 160))
    cues = make_cues(source, spans, 4000)
    assert [cue["text"] for cue in cues] == ["Cậu ngồi xuống bên bàn gỗ", "mẹ bưng nồi cơm ra"]
    assert cues[0]["end_ms"] < cues[1]["start_ms"]
