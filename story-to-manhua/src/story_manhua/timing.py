"""Source-linked audio cues and chronological clips, without speech recognition."""

import hashlib
import json
import math
import re
from pathlib import Path

from .util import EngineError, atomic_write, digest, dumps, load_json
from .visual_beats import idea_weights


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate_timing(value, units, source_sha256):
    if not isinstance(value, dict) or value.get("source_sha256") != source_sha256:
        raise EngineError("AUDIO_TIMING", "Timing must identify the exact source_sha256")
    cues = value.get("units")
    if not isinstance(cues, list) or len(cues) != len(units):
        raise EngineError("AUDIO_TIMING", "Timing must map every numbered source unit exactly once")
    previous = 0.0
    for expected, cue in enumerate(cues, 1):
        if not isinstance(cue, dict):
            raise EngineError("AUDIO_TIMING", "Invalid timing cue")
        start, end = cue.get("start_seconds"), cue.get("end_seconds")
        if (
            type(cue.get("source_unit")) is not int or cue["source_unit"] != expected
            or not number(start) or not number(end) or start < previous or end <= start
        ):
            raise EngineError("AUDIO_TIMING", "Cues must be ordered, finite, nonoverlapping positive intervals")
        previous = end
    duration = value.get("duration_seconds", previous)
    if not number(duration) or duration < previous:
        raise EngineError("AUDIO_TIMING", "Audio duration cannot precede the last cue")
    return {**value, "duration_seconds": duration}


def words(text):
    return [m.group().casefold() for m in re.finditer(r"[^\W_]+", text, re.UNICODE)]


def stamp(text):
    parts = text.strip().replace(",", ".").split(":")
    if len(parts) == 2:
        parts.insert(0, "0")
    hour, minute, second = int(parts[0]), int(parts[1]), float(parts[2])
    if hour < 0 or not 0 <= minute < 60 or not 0 <= second < 60:
        raise ValueError("Invalid timestamp")
    return hour * 3600 + minute * 60 + second


def import_timing(path, units, source_sha256):
    path = Path(path)
    if path.suffix.lower() == ".json":
        return validate_timing(load_json(path), units, source_sha256)
    if path.suffix.lower() not in {".srt", ".vtt"}:
        raise EngineError("AUDIO_TIMING", "Use source-unit JSON, SRT or WebVTT")
    content = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    source_words = [word for unit in units for word in words(unit["text"])]
    timed_words, consumed, previous = [], 0, 0.0
    try:
        for block in re.split(r"\n[ \t]*\n", content.strip()):
            lines = block.splitlines()
            index = next((i for i, line in enumerate(lines) if "-->" in line), None)
            if index is None:
                continue
            start_text, end_text = lines[index].split("-->", 1)
            start, end = stamp(start_text), stamp(end_text.split()[0])
            cue_words = words(re.sub(r"<[^>]*>", "", " ".join(lines[index + 1:])))
            if start < previous or end <= start or not cue_words:
                raise ValueError("Overlapping, empty or invalid subtitle cue")
            if cue_words != source_words[consumed:consumed + len(cue_words)]:
                raise ValueError("Subtitle wording/order differs from the pinned story")
            for i in range(len(cue_words)):
                timed_words.append((start + (end - start) * i / len(cue_words),
                                    start + (end - start) * (i + 1) / len(cue_words)))
            consumed += len(cue_words)
            previous = end
        if consumed != len(source_words) or not consumed:
            raise ValueError("Subtitles must cover the entire pinned story")
        mapped, cursor = [], 0
        for unit in units:
            count = len(words(unit["text"]))
            if not count:
                raise ValueError("A punctuation-only unit needs explicit source-unit JSON timing")
            mapped.append({"source_unit": unit["id"], "start_seconds": timed_words[cursor][0],
                           "end_seconds": timed_words[cursor + count - 1][1]})
            cursor += count
    except (ValueError, IndexError) as error:
        raise EngineError("AUDIO_TIMING", str(error)) from error
    return validate_timing({"source_sha256": source_sha256, "units": mapped,
                            "duration_seconds": previous,
                            "origin": path.name,
                            "alignment_precision": "subtitle_cues_with_estimated_word_positions"}, units, source_sha256)


def narration_timing(value, units, source, source_sha256):
    """Map C's verified Unicode spans to B sentence windows without ASR."""
    if value.get("source_sha256") != source_sha256 or value.get("source_offset_unit") != "unicode_codepoint":
        raise EngineError("AUDIO_TIMING", "C timings must match the approved story and use Unicode offsets")
    rate, count = value.get("sample_rate"), value.get("sample_count")
    if type(rate) is not int or type(count) is not int or rate <= 0 or count <= 0:
        raise EngineError("AUDIO_TIMING", "C timings lack the original sample rate or sample count")
    duration = count / rate
    spans, cursor, previous_end = [], 0, 0
    for clip in value.get("clips", []):
        if not clip.get("source_mapping"):
            raise EngineError("AUDIO_TIMING", "C has a clip without source mapping")
        for span in clip["source_mapping"]:
            start, end, t0, t1 = (span.get(k) for k in ("source_start", "source_end", "start_ms", "end_ms"))
            if (any(type(n) is not int for n in (start, end, t0, t1))
                    or not 0 <= start == cursor < end <= len(source)
                    or not previous_end <= t0 < t1 <= round(duration * 1000)):
                raise EngineError("AUDIO_TIMING", "C source spans or timestamps are incomplete or out of order",
                                  {"expected_source_start": cursor, "found_source_start": start})
            spans.append((start, end, t0 / 1000, min(t1 / 1000, duration)))
            cursor, previous_end = end, t1
    if not spans or cursor != len(source):
        raise EngineError("AUDIO_TIMING", "C source spans do not cover the approved text")
    mapped, index = [], 0
    bom_offset = int(source.startswith("\ufeff"))
    for unit in units:
        low, high = unit["start"] + bom_offset, unit["end"] + bom_offset
        selected = []
        while index < len(spans) and spans[index][0] < high:
            start, end, t0, t1 = spans[index]
            if (start < low and any(char.isalnum() for char in source[start:low])
                    or end > high and any(char.isalnum() for char in source[high:end])):
                raise EngineError("AUDIO_TIMING", "A normalized spoken span crosses a B sentence boundary",
                                  {"source_unit": unit["id"], "source_start": start, "source_end": end})
            if end > low:
                selected.append((t0, t1))
            index += 1
        if not selected:
            raise EngineError("AUDIO_TIMING", "A B sentence has no measured spoken span", {"source_unit": unit["id"]})
        mapped.append({"source_unit": unit["id"], "start_seconds": selected[0][0], "end_seconds": selected[-1][1]})
    return validate_timing({"source_sha256": source_sha256, "units": mapped, "duration_seconds": duration,
                            "alignment_precision": "onnx_spoken_spans_by_source_unit"}, units, source_sha256)


def align_delivery(args, manifest, verification):
    from .engine import source_units

    raw = (args.project / "source.txt").read_bytes()
    source_sha = digest(raw)
    if source_sha != manifest.get("source_sha256"):
        raise EngineError("SOURCE_MISMATCH", "B source differs from the approved manifest")
    source = raw.decode("utf-8")
    units = source_units(source.removeprefix("\ufeff"))
    timing_raw = args.timings.read_bytes()
    value = json.loads(timing_raw)
    with args.narration.open("rb") as stream:
        narration_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    if narration_sha != value.get("narration_sha256"):
        raise EngineError("AUDIO_TIMING", "C narration WAV does not match its timing report")
    audio = narration_timing(value, units, source, source_sha)
    frames = manifest["frames"]
    shots = [{**frame, "duration_weight": frame.get("duration_weight", frame.get("screen_duration_weight",
              frame.get("duration_seconds") or 1))} for frame in frames]
    from .semantic_shots import POLICY as SEMANTIC_POLICY

    semantic = manifest.get("shot_policy") == SEMANTIC_POLICY
    clips = timeline(units, shots, 160, audio, semantic=semantic)
    end = 0.0
    for clip in clips:
        if not math.isclose(end, clip["start_seconds"], abs_tol=1e-6) or clip["end_seconds"] <= end:
            raise EngineError("AUDIO_TIMING", "Aligned shot timeline has a gap or overlap", {"shot": clip["shot"]})
        end = clip["end_seconds"]
        clip.update(image=frames[clip["shot"] - 1]["image"], sha256=frames[clip["shot"] - 1]["sha256"])
    if not math.isclose(end, audio["duration_seconds"], abs_tol=1e-6):
        raise EngineError("AUDIO_TIMING", "Aligned shot timeline does not cover the complete narration")
    output = args.output.resolve()
    if args.project.resolve() in output.parents:
        raise EngineError("INPUT", "Write the aligned timeline to a new file outside the approved B project")
    result = {"policy": "b_c_aligned_timeline_v1", "source_sha256": source_sha,
              "b_manifest_sha256": verification["manifest_sha256"], "c_timing_sha256": digest(timing_raw),
              "narration_sha256": narration_sha, "duration_seconds": audio["duration_seconds"],
              "alignment_precision": audio["alignment_precision"],
              "subsentence_cuts": "estimated_within_measured_source_windows",
              "clips": clips,
              "text_overlay_cues": [{"shot": frame["shot"], **item}
                                    for frame in frames for item in (frame.get("text_elements") or [])]}
    rendered = dumps(result)
    if output.exists():
        if output.read_text(encoding="utf-8") != rendered:
            raise EngineError("INPUT", "An aligned timeline already exists for different inputs")
    else:
        atomic_write(output, rendered)
    return {"aligned_timeline": str(output), "clip_count": len(clips), "duration_seconds": end,
            "timing_precision": audio["alignment_precision"], "text_overlay_cue_count": len(result["text_overlay_cues"])}


def timeline(units, shots, rate, audio=None, semantic=False):
    """Allocate each source unit once; overlapping image spans never repeat audio."""
    windows, cursor = [], 0.0
    if audio:
        windows = audio["units"]
    else:
        for unit in units:
            end = cursor + len(unit["text"].split()) / rate * 60
            windows.append({"source_unit": unit["id"], "start_seconds": cursor, "end_seconds": end})
            cursor = end
    if semantic:
        from .semantic_shots import timeline as semantic_timeline

        return semantic_timeline(units, shots, windows, audio["duration_seconds"] if audio else None)
    clips = []

    def append(shot, start, end, unit, kind="narration"):
        if end <= start:
            return
        if clips and clips[-1]["shot"] == shot and clips[-1]["kind"] == kind and abs(clips[-1]["end_seconds"] - start) < 1e-8:
            clips[-1]["end_seconds"] = end
            if unit is not None:
                clips[-1]["source_units"].append(unit)
        else:
            clips.append({"shot": shot, "start_seconds": start, "end_seconds": end,
                          "source_units": [unit] if unit is not None else [], "kind": kind})

    cursor = 0.0
    for cue in windows:
        identifier = cue["source_unit"]
        matching = [(n, shot) for n, shot in enumerate(shots, 1)
                    if shot["source_start"] <= identifier <= shot["source_end"]]
        weights = idea_weights(units[identifier - 1], [s for _, s in matching])
        covering = [(n, weight) for (n, _), weight in zip(matching, weights, strict=True)]
        if not covering:
            continue
        if cue["start_seconds"] > cursor:
            append(clips[-1]["shot"] if clips else covering[0][0], cursor, cue["start_seconds"], None, "hold")
        position, total = cue["start_seconds"], sum(weight for _, weight in covering)
        for index, (n, weight) in enumerate(covering):
            end = cue["end_seconds"] if index == len(covering) - 1 else position + (cue["end_seconds"] - cue["start_seconds"]) * weight / total
            append(n, position, end, identifier)
            position = end
        cursor = cue["end_seconds"]
    if audio and clips and shots and max(s["source_end"] for s in shots) == len(units) and audio["duration_seconds"] > cursor:
        append(clips[-1]["shot"], cursor, audio["duration_seconds"], None, "hold")
    for index, clip in enumerate(clips, 1):
        clip.update(clip=index, duration_seconds=clip["end_seconds"] - clip["start_seconds"])
    return clips
