"""Measured chunk boundaries, approximate within-chunk timing, cumulative frame rounding."""

from __future__ import annotations

import csv
import io
import re

from .util import EngineError, atomic_write, dumps


def visual_start_times(frames, at):
    """Honor B's source anchors; retain the legacy equal-share contract otherwise."""
    groups = {}
    for frame in frames:
        groups.setdefault((frame["start"], frame["end"]), []).append(frame)
    result = {}
    for (a, b), group in groups.items():
        if not all("screen_anchor" in frame for frame in group):
            for index, frame in enumerate(group):
                result[frame["shot"]] = at(a) + (at(b) - at(a)) * index / len(group)
            continue
        anchors = []
        for frame in group:
            anchor = frame["screen_anchor"]
            if not a <= anchor < b or (anchors and anchor < anchors[-1][0]):
                raise EngineError("VISUAL_OFFSETS", "Screen moments must follow their source anchors")
            if anchors and anchors[-1][0] == anchor:
                anchors[-1][1].append(frame)
            else:
                anchors.append((anchor, [frame]))
        for n, (anchor, views) in enumerate(anchors):
            start = at(a if n == 0 else anchor)
            end = at(anchors[n + 1][0] if n + 1 < len(anchors) else b)
            total = sum(v.get("screen_weight", 1) for v in views)
            position = start
            for frame in views:
                result[frame["shot"]] = position
                position += (end - start) * frame.get("screen_weight", 1) / total
    return result


def timestamp(seconds, millis=False):
    value = max(0, round(seconds * 1000))
    h, rest = divmod(value, 3600000)
    m, rest = divmod(rest, 60000)
    s, ms = divmod(rest, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}" if millis else f"{h}:{m:02d}:{s:02d}"


def create(inputs, state, plan, config, max_chunks=None):
    selected = inputs["chunks"][:max_chunks] if max_chunks else inputs["chunks"]
    overrides = {p["chunk"]: p for chapter in plan["chapters"] for p in chapter.get("pause_cues", [])}
    measured, cursor = [], 0
    for chunk in selected:
        value = state["narration"].get(chunk["id"])
        if not value or "samples" not in value:
            raise EngineError("AUDIO_INCOMPLETE", "Narrate the selected chunks before building the timeline")
        duration = value["samples"] / 48000
        cue = overrides.get(chunk["id"])
        gap = round((cue["pause_after"] if cue else chunk["pause_after"]) * 48000) / 48000
        measured.append(
            {
                **chunk,
                "audio": value["wav"],
                "time": cursor,
                "speech_end": cursor + duration,
                "until": cursor + duration + gap,
                "gap": gap,
                "pause_reason": cue["reason"] if cue else "source_default",
                "samples": value["samples"],
            }
        )
        cursor += duration + gap
    if not measured:
        raise EngineError("EMPTY_TIMELINE", "No measured narration chunks")

    def at(offset):
        for chunk in measured:
            if offset < chunk["start"]:
                return chunk["time"]
            if offset <= chunk["end"]:
                ratio = (offset - chunk["start"]) / max(1, chunk["end"] - chunk["start"])
                return chunk["time"] + ratio * (chunk["speech_end"] - chunk["time"])
        return cursor

    end_char = measured[-1]["end"]
    frames = sorted(
        [f for f in inputs["frames"] if f["start"] < end_char], key=lambda f: (f["start"], f["shot"])
    )
    if not frames:
        raise EngineError("NO_IMAGES", "No illustrations cover the selected narration")
    start_times = visual_start_times(frames, at)
    chapter_lookup = {c["chapter"]: c for c in inputs["chapters"]}
    chapters = []
    for n in sorted({c["chapter"] for c in measured}):
        matching = [c for c in measured if c["chapter"] == n]
        chapters.append(
            {
                "chapter": n,
                "title": chapter_lookup[n]["title"],
                "time": matching[0]["time"],
                "until": matching[-1]["until"],
            }
        )
    cues = {v["shot"]: v for p in plan["chapters"] for v in p["visual_cues"]}
    # A new shot starts at its source span. A chapter always gets its own boundary/card.
    boundaries = {0.0, cursor, *start_times.values(), *(c["time"] for c in chapters)}
    # Bound long holds to keep individual encodes/restarts small, without fabricating images.
    long_holds = sorted(boundaries)
    for a, b in zip(long_holds, long_holds[1:], strict=False):
        t = a + 20
        while t < b:
            boundaries.add(t)
            t += 20
    clips, gaps = [], []
    ordered = sorted(boundaries)
    for a, b in zip(ordered, ordered[1:], strict=False):
        available = [f for f in frames if start_times[f["shot"]] <= a + 1e-6]
        frame = max(available, key=lambda f: start_times[f["shot"]]) if available else frames[0]
        cue = cues.get(frame["shot"], {})
        chapter = next(c for c in chapters if c["time"] <= a < c["until"])
        # Long holds are reported, never filled with silently invented illustrations.
        if b - a > 30 or at(frame["end"]) + 2.1 < b:
            gaps.append(
                {
                    "shot": frame["shot"],
                    "time": a,
                    "until": b,
                    "reason": "long_hold_or_missing_source_coverage",
                }
            )
        count = round(b * config["fps"]) - round(a * config["fps"])
        if count:
            clips.append(
                {
                    "shot": frame["shot"],
                    "image": frame["image"],
                    "time": a,
                    "until": b,
                    "frames": count,
                    "motion": cue.get("motion", "push_in"),
                    "effect": cue.get("effect", "none"),
                    "label": cue.get("section_label", ""),
                    "chapter_title": chapter["title"] if chapter_lookup[chapter["chapter"]].get("kind") == "outro" else f"Chương {chapter['chapter']} · {chapter['title']}",
                    "progress": b / cursor,
                }
            )
    blocks, sounds = [], []
    by_id = {c["id"]: c for c in measured}
    for director in plan["chapters"]:
        for block in director["music_blocks"]:
            if block["first_chunk"] not in by_id:
                continue
            first = by_id[block["first_chunk"]]
            last = by_id.get(block["last_chunk"], measured[-1])
            blocks.append(
                {
                    "time": first["time"],
                    "duration": last["until"] - first["time"],
                    "mood": block["mood"],
                    "music_db": block["music_db"],
                }
            )
        for cue in director["sound_cues"]:
            if cue["chunk"] in by_id and cue["kind"] != "none":
                sounds.append(
                    {"time": by_id[cue["chunk"]]["time"], "kind": cue["kind"], "gain_db": cue["gain_db"]}
                )
    return {
        "source_sha256": inputs["source_sha256"],
        "duration": cursor,
        "chunks": measured,
        "clips": clips,
        "chapters": chapters,
        "music_blocks": blocks,
        "sound_cues": sounds,
        "visual_coverage_warnings": gaps,
        "complete_story": len(selected) == len(inputs["chunks"]),
        "timing": "measured chunk boundaries; within-chunk source/shot/caption timing estimated",
    }


def export(root, timeline, intro_duration=0):
    from pathlib import Path

    root = Path(root)
    atomic_write(root / "output/timeline.json", dumps(timeline))
    atomic_write(
        root / "output/narration_pause_map.json",
        dumps(
            {
                "policy": "external_silence_no_spoken_text_changes",
                "source_sha256": timeline["source_sha256"],
                "chunks": [
                    {
                        "chunk": c["id"],
                        "source_character_start": c["start"],
                        "source_character_end": c["end"],
                        "after_seconds": c["gap"],
                        "speech_end": c["speech_end"],
                        "reason": c["pause_reason"],
                    }
                    for c in timeline["chunks"]
                ],
            }
        ),
    )
    captions = []
    for chunk in timeline["chunks"]:
        words = list(re.finditer(r"\S+", chunk["text"]))
        for first in range(0, len(words), 16):
            group = words[first : first + 16]
            a, b = group[0].start(), group[-1].end()
            span = chunk["speech_end"] - chunk["time"]
            start = chunk["time"] + span * a / len(chunk["text"]) + intro_duration
            end = chunk["time"] + span * b / len(chunk["text"]) + intro_duration
            captions.append(
                f"{len(captions) + 1}\n{timestamp(start, True)} --> {timestamp(end, True)}\n{chunk['text'][a:b]}\n"
            )
    atomic_write(root / "output/captions.srt", "\n".join(captions))
    chapters = [{"title": "Mở đầu", "time": 0, "until": intro_duration}] if intro_duration else []
    chapters += [
        {**c, "time": c["time"] + intro_duration, "until": c["until"] + intro_duration}
        for c in timeline["chapters"]
    ]
    atomic_write(
        root / "output/youtube_chapters.txt",
        "\n".join(f"{timestamp(c['time'])} {c['title']}" for c in chapters) + "\n",
    )
    metadata = [";FFMETADATA1"]
    for c in chapters:
        title = (
            c["title"]
            .replace("\\", "\\\\")
            .replace("=", "\\=")
            .replace(";", "\\;")
            .replace("#", "\\#")
            .replace("\n", " ")
        )
        metadata += [
            "[CHAPTER]",
            "TIMEBASE=1/1000",
            f"START={round(c['time'] * 1000)}",
            f"END={round(c['until'] * 1000)}",
            "title=" + title,
        ]
    atomic_write(root / "output/chapters.ffmeta", "\n".join(metadata) + "\n")
    table = io.StringIO(newline="")
    writer = csv.writer(table)
    writer.writerow(["time", "seconds", "reason", "ad_serving_guaranteed"])
    for c in timeline["chapters"][1:]:
        if c["time"] + intro_duration >= 480:
            writer.writerow(
                [
                    timestamp(c["time"] + intro_duration),
                    round(c["time"] + intro_duration, 3),
                    "natural_chapter_pause",
                    False,
                ]
            )
    atomic_write(root / "output/ad_candidates.csv", table.getvalue())
    atomic_write(
        root / "output/publication_notes.json",
        dumps(
            {
                "youtube_chapters_structurally_eligible": len(chapters) >= 3
                and all(c["until"] - c["time"] >= 10 for c in chapters),
                "captions": "chunk-level draft; sentence/word alignment is not available",
                "monetization": "Original value and rights throughout the channel matter; intro/effects do not guarantee YPP",
                "audio_library": "Inspect sound_library.json attribution and underlying model/voice/illustration rights",
                "disclosure": "Review YouTube synthetic-content disclosure for actual music/voice use and real-person likeness",
                "upload_performed": False,
            }
        ),
    )
