"""Source-linked background composition; narration samples always have unity gain.

This in-memory renderer is a prototype for short listening studies, not a claim
that the complete multi-hour production pipeline has been implemented.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly


def anchor(timing: dict, phrase: str, *, edge: str = "start") -> dict:
    """Resolve one unambiguous source phrase; never infer time from word counts."""
    if edge not in {"start", "end"} or timing["text"].count(phrase) != 1:
        raise ValueError("Anchor must occur once in the pinned source: " + phrase)
    left = timing["text"].index(phrase)
    right = left + len(phrase)
    words = [
        word
        for word in timing["word_timestamps"]
        if word["source_start"] < right and word["source_end"] > left
    ]
    if not words or any(word.get("start") is None or word.get("end") is None for word in words):
        raise ValueError("Source anchor lacks acoustic timing: " + phrase)
    return {
        "phrase": phrase,
        "source_start": left,
        "source_end": right,
        "word_start": words[0]["word_index"],
        "word_end": words[-1]["word_index"] + 1,
        "time": words[0]["start"] if edge == "start" else words[-1]["end"],
    }


def read_background(path: Path, rate: int) -> np.ndarray:
    audio, original_rate = sf.read(path, dtype="float32", always_2d=True)
    if not audio.size or not np.isfinite(audio).all():
        raise ValueError("Invalid background audio: " + str(path))
    if audio.shape[1] == 1:
        audio = np.repeat(audio, 2, axis=1)
    elif audio.shape[1] != 2:
        raise ValueError("Background assets must be mono/stereo.")
    if rate != original_rate:
        divisor = math.gcd(rate, original_rate)
        audio = resample_poly(audio, rate // divisor, original_rate // divisor, axis=0)
    return audio.astype(np.float32)


def loop_background(audio: np.ndarray, frames: int, overlap: int) -> np.ndarray:
    """Overlap-add backgrounds with a smooth linear crossfade and exact length."""
    if frames < 0 or len(audio) < 2 or overlap < 1 or overlap >= len(audio):
        raise ValueError("Invalid background loop scope.")
    output = np.zeros((frames, audio.shape[1]), dtype=np.float32)
    count = min(frames, len(audio))
    output[:count] = audio[:count]
    cursor = count
    while cursor < frames:
        start = cursor - overlap
        count = min(len(audio), frames - start)
        fade_count = min(overlap, count)
        fade = np.linspace(0, 1, fade_count, dtype=np.float32)[:, None]
        output[start : start + fade_count] = (
            output[start : start + fade_count] * (1 - fade) + audio[:fade_count] * fade
        )
        output[start + fade_count : start + count] = audio[fade_count:count]
        cursor = start + count
    return output


def duck_envelope(voice: np.ndarray, rate: int, *, duck_db: float = -6.0) -> np.ndarray:
    """Measure narration to lower backgrounds only; no filtering/gain on voice."""
    mono = np.mean(voice, axis=1)
    hop = max(1, round(rate * 0.01))
    extra = (-len(mono)) % hop
    blocks = np.pad(mono, (0, extra)).reshape(-1, hop)
    rms = np.sqrt(np.mean(blocks**2, axis=1))
    target = np.where(rms >= 0.018, 10 ** (duck_db / 20), 1.0)
    attack, release = math.exp(-0.01 / 0.02), math.exp(-0.01 / 0.35)
    state, values = 1.0, np.empty(len(target), dtype=np.float32)
    for index, level in enumerate(target):
        alpha = attack if level < state else release
        state = alpha * state + (1 - alpha) * level
        values[index] = state
    return np.interp(np.arange(len(mono)), np.arange(len(values)) * hop, values).astype(np.float32)


def activity_onset(audio: np.ndarray, rate: int) -> float:
    """A coarse foley activity marker for placement, explicitly not manual sync."""
    mono = np.max(np.abs(audio), axis=1)
    hop = max(1, round(rate * 0.01))
    extra = (-len(mono)) % hop
    energy = np.sqrt(np.mean(np.pad(mono, (0, extra)).reshape(-1, hop) ** 2, axis=1))
    threshold = max(float(energy.max()) * 0.18, 0.0001)
    active = np.flatnonzero(energy >= threshold)
    return max(0.0, (int(active[0]) * hop / rate) - 0.02) if len(active) else 0.0


def fade_edges(audio: np.ndarray, frames: int) -> None:
    size = min(frames, len(audio) // 2)
    if size:
        ramp = np.linspace(0, 1, size, dtype=np.float32)[:, None]
        audio[:size] *= ramp
        audio[-size:] *= ramp[::-1]


def render_music(
    project: Path, timing: dict, cue_plan: list[dict], frames: int, rate: int
) -> tuple[np.ndarray, list[dict]]:
    bed = np.zeros((frames, 2), dtype=np.float32)
    cues = []
    for item in cue_plan:
        resolved = anchor(timing, item["phrase"]) if item.get("phrase") else {"time": 0.0}
        cues.append({**item, "anchor": resolved})
    if (
        not cues
        or cues[0]["anchor"]["time"] != 0
        or any(
            cues[i]["anchor"]["time"] <= cues[i - 1]["anchor"]["time"] for i in range(1, len(cues))
        )
    ):
        raise ValueError("Music cues must cover the start in chronological order.")
    notes = []
    for index, item in enumerate(cues):
        transition_seconds = float(item.get("transition_seconds", 1.5))
        if transition_seconds <= 0:
            raise ValueError("Music transition must have positive duration.")
        transition = round(rate * transition_seconds)
        curve = item.get("transition_curve", "linear")
        if curve not in {"linear", "equal_power"}:
            raise ValueError("Unknown music transition curve.")
        start = round(item["anchor"]["time"] * rate)
        end = round(cues[index + 1]["anchor"]["time"] * rate) if index + 1 < len(cues) else frames
        # Extend preceding texture through the crossfade, with no narration edit.
        stop = min(frames, end + transition) if index + 1 < len(cues) else end
        audio = read_background(project / "assets" / (item["asset"] + ".wav"), rate)
        offset = round(item.get("asset_offset", 0) * rate)
        if offset < 0:
            raise ValueError("Music asset offset cannot be negative.")
        original_rms = float(np.sqrt(np.mean(audio**2)))
        target_rms = 10 ** (item.get("target_rms_dbfs", -30) / 20)
        gain = target_rms / max(original_rms, 1e-8)
        playback = item.get("playback", "loop")
        needed = stop - start
        if playback == "once":
            if offset + needed > len(audio):
                raise ValueError("Single-use music is too short; generate a longer section.")
            segment = audio[offset : offset + needed].copy()
            repeated = False
        elif playback == "loop":
            offset %= len(audio)
            repeated = needed + offset > len(audio)
            # Offset a crossfaded loop; never directly join raw tail to raw head.
            segment = loop_background(
                audio, needed + offset, min(round(rate * 2.5), len(audio) // 3)
            )[offset:]
        else:
            raise ValueError("Music playback must be once or loop.")
        segment *= gain
        entry_fade = min(transition, len(segment))
        incoming = np.linspace(0, 1, entry_fade, dtype=np.float32)
        if curve == "equal_power":
            incoming = np.sin(incoming * (math.pi / 2))
        segment[:entry_fade] *= incoming[:, None]
        exit_start = end - start
        if index + 1 < len(cues):
            exit_count = stop - end
            outgoing = np.linspace(1, 0, exit_count, dtype=np.float32)
            if curve == "equal_power":
                outgoing = np.sin(outgoing * (math.pi / 2))
            segment[exit_start:] *= outgoing[:, None]
        else:
            size = min(round(rate * 2), len(segment))
            segment[-size:] *= np.linspace(1, 0, size, dtype=np.float32)[:, None]
        bed[start:stop] += segment
        notes.append(
            {
                **item,
                "anchor": item["anchor"],
                "start": start / rate,
                "end": end / rate,
                "tail_end": stop / rate,
                "gain": gain,
                "asset_rms": original_rms,
                "playback": playback,
                "repeated": repeated,
                "asset_source_start": offset / rate,
                "asset_consumed_frames": needed,
                "loop_crossfade_seconds": 2.5 if playback == "loop" else 0,
                "transition_seconds": transition_seconds,
                "transition_curve": curve,
            }
        )
    return bed, notes


def render_sfx(
    project: Path, timing: dict, cue_plan: list[dict], frames: int, rate: int
) -> tuple[np.ndarray, list[dict]]:
    stem = np.zeros((frames, 2), dtype=np.float32)
    notes = []
    for item in cue_plan:
        point = anchor(timing, item["phrase"], edge=item.get("edge", "start"))
        audio = read_background(project / "assets" / (item["asset"] + ".wav"), rate)
        onset = activity_onset(audio, rate)
        gain = item["target_peak"] / max(float(np.abs(audio).max()), 1e-8)
        audio *= gain
        fade_edges(audio, round(rate * 0.008))
        start = round((point["time"] + item.get("offset", 0) - onset) * rate)
        source_start = max(0, -start)
        dest_start, stop = max(0, start), min(frames, start + len(audio))
        if stop <= dest_start:
            raise ValueError("SFX lies outside narration: " + item["asset"])
        stem[dest_start:stop] += audio[source_start : source_start + stop - dest_start]
        notes.append(
            {
                **item,
                "anchor": point,
                "onset_estimate_seconds": onset,
                "onset_method": "10ms energy threshold, needs listening review",
                "start": dest_start / rate,
                "end": stop / rate,
                "activity_target": point["time"] + item.get("offset", 0),
                "gain": gain,
            }
        )
    return stem, notes


def fit_background(voice: np.ndarray, background: np.ndarray, ceiling: float = 0.98) -> float:
    """Find a single background gain that avoids sample overload, keeping voice unity."""
    if np.max(np.abs(voice)) > ceiling:
        raise ValueError("Narration already exceeds the mix ceiling; do not silently alter it.")
    gain = 1.0
    for channel in range(background.shape[1]):
        narration = voice[:, min(channel, voice.shape[1] - 1)]
        bg = background[:, channel]
        positive, negative = bg > 0, bg < 0
        if np.any(positive):
            gain = min(gain, float(np.min((ceiling - narration[positive]) / bg[positive])))
        if np.any(negative):
            gain = min(gain, float(np.min((-ceiling - narration[negative]) / bg[negative])))
    return max(0.0, min(1.0, gain))
