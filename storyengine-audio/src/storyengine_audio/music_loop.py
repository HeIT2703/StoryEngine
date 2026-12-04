"""Measure instrumental candidates and find a repeatable rhythmic boundary."""

import math

import numpy as np


def analyze(wave: np.ndarray, rate: int, bpm: float) -> dict:
    hop = max(1, round(rate / 50))
    audio = wave[:len(wave) // hop * hop]
    power = np.mean(audio.reshape(-1, hop, wave.shape[1]) ** 2, axis=(1, 2))
    level = 10 * np.log10(np.maximum(power, 1e-10))
    novelty = np.maximum(0, np.diff(level, prepend=level[0]))
    novelty = np.minimum(novelty, np.percentile(novelty, 98))
    centered = novelty - novelty.mean()
    target = 60 * rate / (hop * bpm)
    energy = float(centered @ centered)
    lags = range(max(2, round(target * 0.88)), round(target * 1.12) + 1)
    matches = [(float(centered[lag:] @ centered[:-lag]) / max(energy, 1e-12), lag)
               for lag in lags]
    confidence, beat = max(matches)
    phase = max(range(beat), key=lambda step: float(novelty[step::beat].sum()))
    # Choose a bar-length repeat, with room left for a crossfade at its tail.
    first = phase + beat * math.ceil((2 * rate / hop - phase) / beat)
    bar = beat * 4
    end = first + bar * ((len(level) - round(3.5 * rate / hop) - first) // bar)
    spread = float(np.percentile(level, 90) - np.percentile(level, 20))
    over = float(np.mean(np.abs(wave) >= 1))
    quiet = float(np.mean(level < -50))
    loop = None
    if confidence >= 0.28 and (end - first) * hop >= 30 * rate:
        loop = {"start_seconds": first * hop / rate, "end_seconds": end * hop / rate}
    join_mismatch = (abs(float(np.median(level[first:first + beat]) -
                               np.median(level[end:end + beat]))) if loop else 0)
    score = confidence - 0.018 * spread - 8 * over - 1.3 * quiet - 0.014 * join_mismatch
    return {
        "score": score, "pulse_confidence": confidence, "estimated_bpm": 60 * rate / (hop * beat),
        "level_spread_db": spread, "over_full_scale_fraction": over, "quiet_fraction": quiet,
        "loop": loop,
    }
