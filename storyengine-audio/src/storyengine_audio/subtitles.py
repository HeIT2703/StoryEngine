"""Build source-preserving video subtitles from MCP ONNX timestamp sidecars."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import soundfile as sf

RATE = 48000
LINE_TARGET = 38
PREFERRED_CUE_LIMIT = 72
PAUSE_MS = 650
EDGE_PUNCTUATION = '.,!?;:…“”‘’"\'()[]{}«»–—'
EN_TAG = re.compile(r"</?en>", re.IGNORECASE)
LINK_WORDS = set((
    "và hoặc nhưng mà rồi thì của để với vì bởi một những các đã đang sẽ "
    "từ sau trước bên trên dưới giữa trong ngoài đồng đôi miếng bát"
).split())
NEW_CLAUSE = re.compile(r"(?:[.,;:!?…]\s+)(?:nhưng|còn|nếu|khi|rồi)\s+(?:\S+\s*){0,2}$", re.I)
SHORT_QUOTE = re.compile(r'“[^“”\n]{1,32}”|"[^"\n]{1,32}"')
COMMON_PHRASES = (
    "loảng xoảng", "lộp bộp", "lộ cộp", "leng keng", "rì rào", "tí tách",
    "thình thịch", "lách tách", "bát cơm", "đôi đũa", "đồng bạc", "mái ngói",
    "hành lang", "mặt đất", "bàn tay", "lá thư",
)


@dataclass(frozen=True)
class Token:
    key: str
    start: int
    end: int


@dataclass(frozen=True)
class Span:
    source_start: int
    source_end: int
    first_word: int
    last_word: int
    start_ms: int
    end_ms: int


def tokens(text: str) -> list[Token]:
    # Blank the allowed TTS tags in place so offsets remain coordinates in the original source.
    plain = EN_TAG.sub(lambda match: " " * len(match[0]), text)
    if plain.startswith("\ufeff"):
        plain = " " + plain[1:]
    words = []
    for match in re.finditer(r"\S+", plain):
        key = unicodedata.normalize("NFC", match[0].strip(EDGE_PUNCTUATION)).casefold()
        if any(char.isalnum() or char in "&%+°$₫" for char in key):
            words.append((key, match.start()))
    starts = [offset for _, offset in words]
    if not starts:
        return []
    starts[0] = 0
    for index in range(1, len(starts)):
        gap = plain[starts[index - 1]:starts[index]]
        opener = re.search(r"(?:^|\n)[ \t]*([—–])[ \t]+$", gap)
        if opener:
            starts[index] = starts[index - 1] + opener.start(1)
    return [
        Token(key, start, end)
        for (key, _), start, end in zip(words, starts, starts[1:] + [len(text)], strict=True)
    ]


def display(text: str, start: int, end: int) -> str:
    return " ".join(EN_TAG.sub("", text[start:end]).removeprefix("\ufeff").split())


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_timing(audio: Path, sample_count: int) -> dict:
    sidecar = audio.with_name(audio.name + ".words.json")
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    if (
        data["method"], data["audio"], data["audio_sha256"],
        data["time_unit"], data["offset_unit"],
    ) != ("group_b_onnx", audio.name, sha256(audio), "seconds", "unicode_codepoint"):
        raise ValueError(f"{audio.name}: timestamp sidecar does not match the MP3")
    duration = sample_count / RATE
    if not math.isclose(data["duration_seconds"], duration, abs_tol=0.000001, rel_tol=0):
        raise ValueError(f"{audio.name}: decoded duration differs from the timestamp sidecar")
    spoken = data["spoken_text"]
    previous_offset, previous_end = 0, 0
    for word in data["word_timestamps"]:
        start, end = word["spoken_start"], word["spoken_end"]
        if (
            not previous_offset <= start < end <= len(spoken)
            or spoken[start:end] != word["word"]
            or not word["word"].isalpha()
            or any(char.isalnum() for char in spoken[previous_offset:start])
            or not previous_end <= word["start"] < word["end"] <= round(duration, 3)
        ):
            raise ValueError(f"{audio.name}: invalid or incomplete spoken word timing")
        previous_offset, previous_end = end, word["end"]
    if not data["word_timestamps"] or any(char.isalnum() for char in spoken[previous_offset:]):
        raise ValueError(f"{audio.name}: incomplete spoken word timing")
    return data


def align(source: list[Token], words: list[dict], sample_offset: int, clip: str) -> list[Span]:
    matcher = SequenceMatcher(
        None, [token.key for token in source], [word["word"].casefold() for word in words],
        autojunk=False,
    )
    output = []
    for tag, first_source, last_source, first_word, last_word in matcher.get_opcodes():
        if tag in {"insert", "delete"}:
            raise ValueError(
                f"{clip}: unpaired normalized text near source token {first_source + 1}; "
                "review this clip's alignment"
            )
        spans = [(first_source, last_source, first_word, last_word)]
        if tag == "equal":
            spans = [
                (s, s + 1, w, w + 1)
                for s, w in zip(
                    range(first_source, last_source), range(first_word, last_word), strict=True
                )
            ]
        # A normalization can expand one source token into several spoken words. Bind
        # the entire span to their real timing, without guessing an internal split.
        for s0, s1, w0, w1 in spans:
            output.append(Span(
                source[s0].start, source[s1 - 1].end, w0, w1,
                round(sample_offset * 1000 / RATE + words[w0]["start"] * 1000),
                round(sample_offset * 1000 / RATE + words[w1 - 1]["end"] * 1000),
            ))
    return output


def keep_names_together(text: str, spans: list[Span], protected: list[str]) -> list[Span]:
    blocked = set()
    normalized = [display(text, s.source_start, s.source_end).casefold() for s in spans]
    offset = spans[0].source_start
    short_quotes = SHORT_QUOTE.finditer(text, offset, spans[-1].source_end)
    quote = next(short_quotes, None)
    for index in range(len(spans) - 1):
        left, right = spans[index:index + 2]
        before = display(text, left.source_start, left.source_end).lstrip(EDGE_PUNCTUATION)
        after = display(text, right.source_start, right.source_end)
        boundary = right.source_start
        while quote and quote.end() <= boundary:
            quote = next(short_quotes, None)
        if (
            before.isalpha() and before[0].isupper()
            and after.lstrip(EDGE_PUNCTUATION)[:1].isupper()
            and right.start_ms - left.end_ms < PAUSE_MS
        ) or (quote and quote.start() < boundary < quote.end()):
            blocked.add(index + 1)
    for name in (*COMMON_PHRASES, *protected):
        parts = name.casefold().split()
        for index in range(len(spans) - len(parts) + 1):
            candidate = normalized[index:index + len(parts)]
            if [part.strip(EDGE_PUNCTUATION) for part in candidate] == parts:
                blocked.update(range(index + 1, index + len(parts)))
    output = []
    for index, span in enumerate(spans):
        if index in blocked:
            previous = output.pop()
            span = Span(
                previous.source_start, span.source_end, previous.first_word, span.last_word,
                previous.start_ms, span.end_ms,
            )
        output.append(span)
    return output


def break_cost(label: str) -> float:
    body = label.rstrip('”"’\'»)]}')
    if body.endswith((".", "!", "?", "…")):
        return -0.8
    if body.endswith((",", ";", ":")):
        return -0.4
    if body.split()[-1].casefold() in LINK_WORDS or NEW_CLAUSE.search(body):
        return 1.5
    return 0.0


def pause_preference(milliseconds: int) -> float:
    """Prefer audible gaps, with the strength rising above a short inter-word gap."""
    return min(1.2, max(0, milliseconds - 180) / 250)


def cue_ranges(text: str, spans: list[Span]) -> list[tuple[int, int]]:
    """Choose cue boundaries jointly so the final few words aren't routinely orphaned."""
    boundary = set()
    for index, (left, right) in enumerate(zip(spans, spans[1:]), 1):
        tail = text[left.source_start:right.source_start]
        head = text[right.source_start:right.source_end].lstrip()
        if re.search(r"\r?\n[ \t]*\r?\n", tail) or re.search(r"[!?….][”»\"]\s*$", tail):
            boundary.add(index)
        elif head.startswith(("“", "«", '"')) and re.search(r"[.:!?…]\s*$", tail):
            boundary.add(index)
    scores = [math.inf] * len(spans) + [0.0]
    ends = [0] * len(spans)
    for start in reversed(range(len(spans))):
        first = spans[start]
        crossed_sentence_cost = 0.0
        crossed_pause_cost = 0.0
        for last in range(start, len(spans)):
            final = spans[last]
            label = display(text, first.source_start, final.source_end)
            seconds = (final.end_ms - first.start_ms) / 1000
            if last > start and (
                last in boundary or len(label) > PREFERRED_CUE_LIMIT or seconds > 4.5
                or final.start_ms - spans[last - 1].end_ms >= PAUSE_MS
            ):
                break
            space_after = spans[last + 1].start_ms - final.end_ms if last + 1 < len(spans) else 0
            cost = 1.7 + max(0, 20 - len(label)) / 13 + max(0, 1.15 - seconds) * 2
            cost += crossed_sentence_cost + crossed_pause_cost
            cost += max(0, len(label) - 50) / 17 + max(0, seconds - 3.2)
            cost += max(0, len(label) / max(1.0, seconds + 0.15) - 20) / 8
            boundary_cost = break_cost(label)
            pause = pause_preference(space_after)
            if last + 1 < len(spans):
                cost += boundary_cost - pause
            if len(label) >= 18 and seconds >= 0.6:
                crossed_pause_cost += pause * 1.4
            if boundary_cost == -0.8 and len(label) >= 20 and seconds >= 0.9:
                crossed_sentence_cost = 1.05
            if cost + scores[last + 1] < scores[start]:
                scores[start], ends[start] = cost + scores[last + 1], last + 1
    groups = []
    start = 0
    while start < len(spans):
        end = ends[start]
        groups.append((start, end))
        start = end
    return groups


def wrap(text: str, spans: list[Span]) -> str:
    start, end = spans[0].source_start, spans[-1].source_end
    label = display(text, start, end)
    if len(label) <= LINE_TARGET or len(spans) == 1:
        return label
    options = []
    for previous, span in zip(spans[:-1], spans[1:], strict=True):
        first = display(text, start, span.source_start)
        second = display(text, span.source_start, end)
        width = max(len(first), len(second))
        cost = width + max(0, width - 42) * 3
        cost += 4 * break_cost(first)
        cost -= 5 * pause_preference(span.start_ms - previous.end_ms)
        options.append((cost, f"{first}\n{second}"))
    return min(options)[1]


def make_cues(source: str, spans: list[Span], clip_end_ms: int) -> list[dict]:
    groups = cue_ranges(source, spans)
    cues = []
    for start, end in groups:
        first, last = spans[start], spans[end - 1]
        next_start = spans[end].start_ms if end < len(spans) else clip_end_ms
        preferred_end = max(last.end_ms + 120, first.start_ms + 950)
        display_end = min(next_start, last.end_ms + 350, preferred_end)
        cues.append({
            "start_ms": first.start_ms, "end_ms": display_end, "speech_end_ms": last.end_ms,
            "source_start": first.source_start, "source_end": last.source_end,
            "text": wrap(source, spans[start:end]),
        })
    return cues


def srt_stamp(milliseconds: int) -> str:
    seconds, fraction = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{fraction:03d}"


def export(source_path: Path, audio_paths: list[Path], output: Path, protected: list[str]) -> dict:
    if output.exists():
        raise FileExistsError(f"Choose a new output directory: {output}")
    source_bytes = source_path.read_bytes()
    source = source_bytes.decode("utf-8")
    source_words = tokens(source)
    cursor, samples = 0, 0
    all_spans, clips = [], []
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".subtitles-", dir=output.parent) as scratch:
        stage = Path(scratch) / "result"
        stage.mkdir()
        narration = stage / "narration.wav"
        with sf.SoundFile(narration, "w", RATE, 1, format="WAV", subtype="PCM_24") as track:
            for audio in audio_paths:
                with sf.SoundFile(audio) as clip:
                    if (clip.format, clip.samplerate, clip.channels) != ("MP3", RATE, 1):
                        raise ValueError(f"{audio.name}: expected an MCP MP3 (48 kHz mono)")
                    data = read_timing(audio, clip.frames)
                    render = tokens(data["text"])
                    expected = source_words[cursor:cursor + len(render)]
                    if not render or [t.key for t in expected] != [t.key for t in render]:
                        raise ValueError(
                            f"{audio.name}: render words differ from source at token {cursor + 1}"
                        )
                    words = data["word_timestamps"]
                    spans = align(expected, words, samples, audio.name)
                    all_spans.extend(spans)
                    clips.append({
                        "audio": str(audio.resolve()), "audio_sha256": data["audio_sha256"],
                        "offset_samples": samples, "sample_count": clip.frames,
                        "spoken_text": data["spoken_text"], "word_timestamps": words,
                        "source_mapping": [
                            {
                                "source_start": s.source_start, "source_end": s.source_end,
                                "spoken_word_start": s.first_word, "spoken_word_end": s.last_word,
                                "start_ms": s.start_ms, "end_ms": s.end_ms,
                            }
                            for s in spans
                        ],
                    })
                    for block in clip.blocks(blocksize=65536, dtype="float32"):
                        if not np.isfinite(block).all() or np.max(np.abs(block)) >= 1:
                            raise ValueError(f"{audio.name}: invalid level in decoded narration")
                        track.write(block)
                    samples += clip.frames
                    if clip.tell() != clip.frames or track.tell() != samples:
                        raise ValueError(f"{audio.name}: incomplete PCM decode")
                    cursor += len(render)
        if not all_spans or cursor != len(source_words):
            raise ValueError(f"Only {cursor} of {len(source_words)} source tokens have audio")
        layout = keep_names_together(source, all_spans, protected)
        cues = make_cues(source, layout, round(samples * 1000 / RATE))
        rendered_text = " ".join(" ".join(cue["text"].split()) for cue in cues)
        if rendered_text != display(source, 0, len(source)):
            raise ValueError("Rendered subtitles differ from the pinned source")
        previous = 0
        for index, cue in enumerate(cues, 1):
            if not previous <= cue["start_ms"] < cue["end_ms"] <= round(samples * 1000 / RATE):
                raise ValueError(f"Cue {index}: invalid display time")
            previous = cue["end_ms"]
        srt = stage / "narration.srt"
        srt.write_text("\n".join(
            f"{index}\n{srt_stamp(cue['start_ms'])} --> {srt_stamp(cue['end_ms'])}\n{cue['text']}\n"
            for index, cue in enumerate(cues, 1)
        ), encoding="utf-8", newline="\n")
        report = {
            "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
            "narration_sha256": sha256(narration),
            "srt_sha256": sha256(srt), "sample_rate": RATE, "sample_count": samples,
            "source_offset_unit": "unicode_codepoint", "clips": clips, "cues": cues,
        }
        (stage / "subtitle_timing.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n",
        )
        stage.rename(output)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Pinned UTF-8 narration from A")
    parser.add_argument("--output", required=True, type=Path, help="New output directory")
    parser.add_argument(
        "--protect", action="append", default=[], help="Keep this name or phrase intact"
    )
    parser.add_argument("--clips-file", type=Path, help="UTF-8 list with one MP3 path per line")
    parser.add_argument("clips", nargs="*", type=Path, help="TTS MP3 files in playback order")
    args = parser.parse_args()
    if bool(args.clips) == bool(args.clips_file):
        parser.error("Provide ordered clips or --clips-file")
    try:
        clips = args.clips
        if args.clips_file:
            clips = [
                args.clips_file.parent / line.strip()
                for line in args.clips_file.read_text(encoding="utf-8-sig").splitlines()
                if line.strip()
            ]
        report = export(args.source, clips, args.output, args.protect)
    except (KeyError, OSError, RuntimeError, TypeError, ValueError) as exc:
        parser.exit(1, f"Subtitle export failed: {exc}\n")
    print(f"{len(report['cues'])} cues in {args.output / 'narration.srt'}")


if __name__ == "__main__":
    main()
