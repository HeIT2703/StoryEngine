"""Resolve score cues to narration samples and write a bounded-memory master."""

from __future__ import annotations

import hashlib
import json
import math
from bisect import bisect_left, bisect_right
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, lfilter, sosfilt

from .background import protect_narration
from .score import fit_background, read_background


def chapter_marks(segments: list[dict], timing: dict) -> list[dict]:
    rate = timing["sample_rate"]
    words = [span for clip in timing["clips"] for span in clip["source_mapping"]]
    starts = [span["source_start"] for span in words]
    ends = [span["source_end"] for span in words]
    result = []
    for segment in segments:
        first = bisect_right(ends, segment["start"])
        last = bisect_left(starts, segment["end"]) - 1
        if last < first:
            raise ValueError(f"{segment['id']}: no matching narration samples")
        result.append({
            "id": segment["id"], "kind": segment.get("kind"),
            "source_start": segment["start"], "source_end": segment["end"],
            "start_sample": round(words[first]["start_ms"] * rate / 1000),
            "end_sample": min(timing["sample_count"], round(words[last]["end_ms"] * rate / 1000)),
        })
    return result


def schedule(cues: list[dict], timing: dict, palette: str, *, scene_direction=False) -> dict:
    rate, frames = timing["sample_rate"], timing["sample_count"]
    words = [span for clip in timing["clips"] for span in clip["source_mapping"]]
    ends = [span["source_end"] for span in words]
    changes = []
    for index, cue in enumerate(cues):
        word = bisect_right(ends, cue["source_start"])
        if word == len(words) or words[word]["source_start"] >= cue["source_end"]:
            raise ValueError(f"{cue['at']}: music cue has no matching spoken source span")
        sample = round(words[word]["start_ms"] * rate / 1000) if index else 0
        if changes and sample <= changes[-1]["start"]:
            raise ValueError(f"{cue['at']}: overlapping music anchors")
        changes.append({**cue, "start": sample})
    sections = []
    for index, cue in enumerate(changes):
        end = changes[index + 1]["start"] if index + 1 < len(changes) else frames
        span = end - cue["start"]
        parts = 1 if cue["action"] == "silence" else math.ceil(span / (rate * 74))
        for number in range(parts):
            start = cue["start"] + span * number // parts
            stop = cue["start"] + span * (number + 1) // parts
            sections.append({
                **cue, "start": start, "end": stop, "part": number + 1, "parts": parts,
            })
    assets, earlier = {}, {}
    for index, item in enumerate(sections):
        span = item["end"] - item["start"]
        incoming = sections[index - 1].get("fade_out", 0) if index else min(rate, span // 2)
        remaining = frames - item["end"]
        next_span = sections[index + 1]["end"] - item["end"] if remaining else span
        outgoing = min(4 * rate, span // 2, next_span // 2) if remaining else min(rate, span // 2)
        item.update(fade_in=incoming, fade_out=outgoing,
                    stop=item["end"] + outgoing if remaining else frames)
        if item["action"] == "silence":
            continue
        seconds = max(1.0, math.ceil((item["stop"] - item["start"]) / rate * 4) / 4 + 0.25)
        prior = earlier.get(item["theme"])
        if item["action"] == "reuse" and prior and prior["seconds"] >= seconds:
            item["asset"] = prior["id"]
            continue
        if scene_direction:
            prompt = item["prompt"].strip().rstrip(".") + "."
        else:
            prompt = f"{palette}. {item['prompt']}. Instrumental score with space for spoken narration."
        if item["parts"] > 1:
            prompt += (
                f" Variation {item['part']} of {item['parts']}; retain the theme and instruments. "
                "Develop a different phrase and leave a smooth ending for the next transition."
            )
        digest = hashlib.sha256(
            f"{item['at']}|{item['part']}|{seconds}|{prompt}".encode()
        ).hexdigest()
        asset = {"id": f"music_{digest[:16]}", "seed": int(digest[16:24], 16),
                 "seconds": seconds, "prompt": prompt}
        item["asset"] = asset["id"]
        assets[asset["id"]] = asset
        earlier[item["theme"]] = asset
    plan = {"sample_rate": rate, "sample_count": frames, "sections": sections,
            "assets": list(assets.values())}
    if scene_direction:
        plan["music_rms_ceiling_dbfs"] = -24
    return plan


def prepare_music(path: Path, rate: int, plan: dict) -> np.ndarray:
    value = read_background(path, rate)
    rms = float(np.sqrt(np.mean(value.astype(np.float64) ** 2)))
    if rms == 0:
        raise ValueError(f"{path.name}: silent music")
    value *= 10 ** (-18 / 20) / rms
    highpass = plan.get("music_highpass_hz")
    if highpass:
        value = sosfilt(butter(2, highpass, btype="highpass", fs=rate, output="sos"),
                        value, axis=0).astype(np.float32)
    mid_eq = plan.get("music_mid_eq")
    if mid_eq:
        frequency = 2 * math.pi * mid_eq["center_hz"] / rate
        amplitude = 10 ** (mid_eq["gain_db"] / 40)
        alpha = math.sin(frequency) / (2 * mid_eq["q"])
        mid = -2 * math.cos(frequency)
        value = lfilter([1 + alpha * amplitude, mid, 1 - alpha * amplitude],
                        [1 + alpha / amplitude, mid, 1 - alpha / amplitude],
                        value, axis=0).astype(np.float32)
    return value


def render(dry: Path, assets: Path, plan: dict, output: Path) -> dict:
    rate, frames = plan["sample_rate"], plan["sample_count"]
    sections = [row for row in plan["sections"] if "asset" in row]
    stops = [row["stop"] for row in sections]
    chunk, guard = rate * 30, rate * 2
    loop_seconds = plan.get("loop_crossfade_seconds", 0)
    rms_margin = plan.get("music_rms_margin_db", 12)
    mid_eq = plan.get("music_mid_eq")
    beat_loop = plan.get("prefer_beat_loop", False)
    loops = {}
    extra_duck = any(row.get("extra_duck_db") for row in sections)

    @lru_cache(maxsize=4)
    def music(asset):
        path = assets / asset / "music.wav"
        value = prepare_music(path, rate, plan)
        if not loop_seconds:
            return value, None
        if beat_loop:
            receipt = json.loads((path.parent / "receipt.json").read_text(encoding="utf-8"))
            loop = receipt.get("metrics", {}).get("loop")
            if receipt["asset"].get("role") in {"hook", "outro"}:
                loop = None
            if loop:
                a, b = [round(loop[key] * rate) for key in ("start_seconds", "end_seconds")]
                stop = b + round(rate * loop_seconds)
                if 0 <= a < b < stop <= len(value):
                    value = value[a:stop]
                else:
                    loop = None
            loops[asset] = loop or {"method": "equal_power_unaligned"}
        overlap = min(round(rate * loop_seconds), len(value) // 3)
        if overlap < 2:
            raise ValueError(f"{asset}: music is too short to crossfade")
        head = value[:-overlap]
        cycle = head.copy()
        weight = np.linspace(0, math.pi, overlap, dtype=np.float32)
        if beat_loop:
            cycle[:overlap] = (value[-overlap:] * np.cos(weight / 2)[:, None]
                               + head[:overlap] * np.sin(weight / 2)[:, None])
        else:
            weight = (0.5 - 0.5 * np.cos(weight))[:, None]
            cycle[:overlap] = value[-overlap:] * (1 - weight) + head[:overlap] * weight
        return head, cycle

    def bed(start, end):
        output = np.zeros((end - start, 2), dtype=np.float32)
        reduction = np.zeros(end - start, dtype=np.float32) if extra_duck else None
        for index in range(bisect_right(stops, start), len(sections)):
            row = sections[index]
            if row["start"] >= end:
                break
            begin, stop = max(start, row["start"]), min(end, row["stop"])
            a, b = begin - row["start"], stop - row["start"]
            positions = np.arange(a, b)
            track, cycle = music(row["asset"])
            if cycle is None or b <= len(track):
                part = track[a:b].copy()
            else:
                part = cycle[positions % len(cycle)]
                initial = max(0, len(track) - a)
                part[:initial] = track[a:a + initial]
            if len(part) != b - a:
                raise RuntimeError(f"{row['asset']}: not enough music for its assigned samples")
            envelope = np.ones(b - a, dtype=np.float32)
            if row["fade_in"]:
                envelope *= np.sin(np.minimum(1, positions / row["fade_in"]) * math.pi / 2)
            if row["fade_out"]:
                envelope *= np.sin(np.minimum(1, (row["stop"] - row["start"] - positions - 1)
                                               / row["fade_out"]) * math.pi / 2)
            region = slice(begin - start, stop - start)
            output[region] += part * envelope[:, None]
            if row.get("extra_duck_db"):
                reduction[region] = np.maximum(reduction[region], row["extra_duck_db"] * envelope)
        return output, reduction

    wave_format = "RF64" if frames * 6 >= 2**32 - 4096 else "WAV"
    peak = 0.0
    with (
        sf.SoundFile(dry) as voice,
        sf.SoundFile(output / "music.wav", "w", rate, 2, format=wave_format,
                     subtype="PCM_24") as stem,
        sf.SoundFile(output / "master.wav", "w", rate, 2, format=wave_format,
                     subtype="PCM_24") as master,
    ):
        if voice.frames != frames or voice.samplerate != rate or voice.channels != 1:
            raise ValueError("Dry narration does not match the score timeline")
        for start in range(0, frames, chunk):
            end = min(frames, start + chunk)
            a, b = max(0, start - guard), min(frames, end + guard)
            voice.seek(a)
            speech = voice.read(b - a, dtype="float32", always_2d=True)
            music_bed, reduction = bed(a, b)
            background, _ = protect_narration(
                speech, music_bed, rate, rms_margin_db=rms_margin,
                peak_margin_db=plan.get("music_peak_margin_db", 9),
                max_rms_dbfs=plan.get("music_rms_ceiling_dbfs", -26),
                max_peak_dbfs=plan.get("music_peak_ceiling_dbfs", -17),
            )
            if reduction is not None:
                background *= np.power(10, -reduction[:, None] / 20)
            background *= fit_background(speech, background)
            middle = slice(start - a, end - a)
            mixed = speech[middle] + background[middle]
            peak = max(peak, float(np.max(np.abs(mixed))))
            stem.write(background[middle])
            master.write(mixed)
    return {"voice_gain": 1.0, "music_rms_margin_db": rms_margin, "frames": frames,
            "peak": peak, "render_block_seconds": 30,
            **({"music_mid_eq": mid_eq} if mid_eq else {}),
            **({"loop_points": loops, "music_highpass_hz": plan["music_highpass_hz"]}
               if beat_loop else {})}
