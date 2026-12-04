"""Conservative background-only gain control for short listening studies.

Numerical separation from narration is measurable; perceptual masking still
needs listening review. The input narration is never modified by this module.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.ndimage import minimum_filter1d


def block_levels(audio: np.ndarray, rate: int, block_seconds: float = 0.02) -> tuple:
    """RMS/peak over all channels, including the exact shorter last block."""
    if audio.ndim != 2 or not audio.size or not np.isfinite(audio).all():
        raise ValueError("Audio must be a nonempty finite frames/channels array.")
    if rate <= 0 or not math.isfinite(block_seconds) or block_seconds <= 0:
        raise ValueError("Invalid measurement rate or block duration.")
    hop = max(1, round(rate * block_seconds))
    starts = np.arange(0, len(audio), hop)
    lengths = np.minimum(hop, len(audio) - starts)
    energy = np.mean(audio.astype(np.float64) ** 2, axis=1)
    rms = np.sqrt(np.add.reduceat(energy, starts) / lengths)
    peak = np.maximum.reduceat(np.max(np.abs(audio), axis=1), starts)
    return rms, peak, starts, hop


def protect_narration(
    voice: np.ndarray,
    background: np.ndarray,
    rate: int,
    *,
    rms_margin_db: float = 24,
    peak_margin_db: float = 18,
    max_rms_dbfs: float = -38,
    max_peak_dbfs: float = -28,
    activity_dbfs: float = -55,
    block_seconds: float = 0.4,
) -> tuple[np.ndarray, dict]:
    """Lower backgrounds only against phrase-scale voice energy.

    In each active measurement block, background RMS/peak are bounded below
    voice by the requested margins. Silent blocks retain absolute low ceilings.
    Continuous linear ramps stay under every block bound; gain never exceeds 1.
    """
    settings = (rms_margin_db, peak_margin_db, max_rms_dbfs, max_peak_dbfs, activity_dbfs)
    if not all(math.isfinite(value) for value in settings):
        raise ValueError("Background settings must be finite.")
    if rms_margin_db < 0 or peak_margin_db < 0 or max_rms_dbfs > 0 or max_peak_dbfs > 0:
        raise ValueError("Background margins/ceilings must reduce level.")
    if len(voice) != len(background):
        raise ValueError("Narration and background must share the exact sample timeline.")
    vrms, vpeak, starts, hop = block_levels(voice, rate, block_seconds)
    brms, bpeak, _, _ = block_levels(background, rate, block_seconds)
    active = vrms >= 10 ** (activity_dbfs / 20)
    rms_cap = np.full(len(starts), 10 ** (max_rms_dbfs / 20))
    peak_cap = np.full(len(starts), 10 ** (max_peak_dbfs / 20))
    rms_cap[active] = np.minimum(rms_cap[active], vrms[active] * 10 ** (-rms_margin_db / 20))
    peak_cap[active] = np.minimum(peak_cap[active], vpeak[active] * 10 ** (-peak_margin_db / 20))
    target = np.minimum.reduce(
        [
            np.ones(len(starts)),
            rms_cap / np.maximum(brms, 1e-15),
            peak_cap / np.maximum(bpeak, 1e-15),
        ]
    )
    # Round requested hold/lookahead to complete analysis blocks.
    held_blocks = math.ceil(1.0 / block_seconds)
    ahead_blocks = math.ceil(0.2 / block_seconds)
    window = held_blocks + ahead_blocks + 1
    held = minimum_filter1d(target, size=window, origin=held_blocks - window // 2, mode="nearest")
    nodes = np.r_[held[0], np.minimum(held[:-1], held[1:]), held[-1]]
    gain = np.interp(np.arange(len(background)), np.arange(len(nodes)) * hop, nodes)
    output = (background * gain[:, None]).astype(np.float32)
    final_rms, final_peak, _, _ = block_levels(output, rate, block_seconds)
    tolerance = 1.00001
    if np.any(final_rms > rms_cap * tolerance) or np.any(final_peak > peak_cap * tolerance):
        raise RuntimeError("Background level invariant violated; do not publish this mix.")
    rms_margin = 20 * np.log10(
        np.maximum(vrms[active], 1e-15) / np.maximum(final_rms[active], 1e-15)
    )
    peak_margin = 20 * np.log10(
        np.maximum(vpeak[active], 1e-15) / np.maximum(final_peak[active], 1e-15)
    )
    return output, {
        "method": "Phrase-scale RMS/peak bounds on background only; continuous gain ramps",
        "measurement_seconds": block_seconds,
        "lookahead_seconds": ahead_blocks * block_seconds,
        "hold_seconds": held_blocks * block_seconds,
        "voice_gain": 1.0,
        "rms_margin_db": rms_margin_db,
        "peak_margin_db": peak_margin_db,
        "max_background_rms_dbfs": max_rms_dbfs,
        "max_background_peak_dbfs": max_peak_dbfs,
        "speech_activity_threshold_dbfs": activity_dbfs,
        "speech_active_blocks": int(active.sum()),
        "minimum_measured_rms_margin_db": float(rms_margin.min()) if active.any() else None,
        "minimum_measured_peak_margin_db": float(peak_margin.min()) if active.any() else None,
        "measured_max_block_rms_dbfs": float(20 * np.log10(max(final_rms.max(), 1e-15))),
        "measured_max_peak_dbfs": float(20 * np.log10(max(final_peak.max(), 1e-15))),
        "maximum_gain": float(gain.max()),
        "minimum_gain": float(gain.min()),
        "perceptual_masking_review": "not performed; numerical checks are not an artistic review",
    }
