from __future__ import annotations

import os
import re
from pathlib import Path

from . import __version__
from .util import EngineError, digest, utc_now

TIERS = {"30m": (30, 2), "1h": (60, 4), "3h": (180, 12), "4h": (240, 16), "10h": (600, 40)}
SPOKEN_SOUND_POLICY = "narrated_sounds_v1"
# Engineering defaults, NOT measured narrator speeds. Override after a TTS sample.
RATES = {"vi": 160, "en": 160, "de": 150, "ko": 130, "ja": 300}


def count_units(text, language):
    if language == "ja":
        # Japanese unit = a CJK/kana character OR a Latin/numeric token.
        return len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]|[A-Za-z0-9]+", text))
    # Vietnamese is explicitly counted in space-separated syllables, not lexical words.
    return len(re.findall(r"\S+", text))


def make_config(
    seed: bytes,
    language,
    genres,
    duration,
    custom="",
    rate=None,
    model=None,
    effort=None,
    max_repairs=2,
    final_revision_budget=2,
    profile=None,
    channel_history=None,
    next_video_teaser=None,
    force_uniform_effort=False,
):
    from .operations import history_snapshot, profile_snapshot

    channel = profile_snapshot(profile)
    if duration not in TIERS or language not in RATES:
        raise EngineError("INPUT", "Unsupported duration or language")
    try:
        seed_text = seed.decode("utf-8-sig")
    except UnicodeError as exc:
        raise EngineError("INPUT", "Seed must be UTF-8 text") from exc
    if not seed_text.strip():
        raise EngineError("INPUT", "Seed must contain nonempty UTF-8 text")
    if len(genres) != 2 or any(not str(g).strip() for g in genres):
        raise EngineError("INPUT", "Provide exactly two base genres")
    provided_rate = rate is not None
    rate = (channel["narration_rate"] if language == "vi" else RATES[language]) if rate is None else rate
    if not 40 <= rate <= 1000 or max_repairs not in (0, 1, 2):
        raise EngineError("INPUT", "Rate must be 40–1000; max repairs must be 0–2")
    if final_revision_budget not in (0, 1, 2):
        raise EngineError("INPUT", "Final revision budget must be 0, 1 or 2")
    minutes, chapters = TIERS[duration]
    return {
        "format_version": 3,
        "engine_version": __version__,
        "created_at": utc_now(),
        "seed_sha256": digest(seed),
        "language": language,
        "base_genres": [g.strip() for g in genres],
        "duration": duration,
        "custom_rules": custom,
        "minutes_target": minutes,
        "total_chapters": chapters,
        "narration_rate": rate,
        "rate_status": "user_estimate" if provided_rate else "uncalibrated_default",
        "unit": "CJK/kana characters and Latin tokens"
        if language == "ja"
        else "space-separated syllables"
        if language == "vi"
        else "space-separated tokens",
        "chapter_target": round(minutes * rate / chapters),
        "length_policy": "estimate_only",
        "completion_policy": "deliver_draft_v1",
        "editorial_policy": "agent_reviews_v1",
        "reader_quality_policy": "reader_experience_v1",
        "release_review_policy": "audio_release_v1",
        "audio_policy": "audio_script_3part_v1",
        "spoken_sound_policy": SPOKEN_SOUND_POLICY,
        "workflow_policy": "micro_scene_v1",
        "call_policy": "micro_scene_v1",
        "force_uniform_effort": bool(force_uniform_effort),
        "channel_profile": channel,
        "channel_history": history_snapshot(channel_history),
        "next_video_teaser": next_video_teaser or channel.get("next_video_teaser", ""),
        "final_revision_budget": final_revision_budget,
        "final_revision_scope": "all_findings_v1",
        "max_repairs": max_repairs,
        "model": model,
        "effort": effort,
        "memory_policy": "full_history_v1",
        "state_patch_policy": "character_field_patch_v1" if os.environ.get("STORYENGINE_ROUTING_FILE") else "legacy_full_status",
        "revision_policy": "paragraph_edits_v1",
        "editorial_execution": "parallel_snapshot_v1",
    }


def validate_project_path(path):
    path = Path(path).expanduser().resolve()
    package = Path(__file__).resolve().parents[2]
    if path == package or package in path.parents:
        raise EngineError("INPUT", "Story projects must live outside the installed plugin")
    if (path / "story.db").exists():
        raise EngineError("LEGACY_PROJECT", "V2 SQLite projects are preserved; create a separate V3 project")
    return path
