"""Audio-first agent guidance and deterministic packaging; no literary scoring."""

from copy import deepcopy

from .config import SPOKEN_SOUND_POLICY, count_units
from .util import digest, dumps

LEGACY_POLICY = "audio_first_v1"
POLICY = "audio_first_v2"
CHECKS = {
    "economic_scale": "Compare ordinary earnings, savings time, prices, fees and purchases across chapters. A legitimate source or a rich client does not by itself explain a huge jump in purchasing power. Ground exceptional rewards in access, rarity, risk and opportunity; keep scarcity meaningful. Not every story needs money.",
    "ability_contract": "Trace each decisive skill/tool/system reward to its prior rule, acquisition, usable limit and cost. Distinguish automatic rewards from choices; do not give the protagonist exactly the needed solution against the established contract. Explain points/conversion when consequential, without a game manual.",
    "calendar_and_counts": "Reconstruct elapsed time, deadlines, current versus remembered timelines, balances and consequential counts from scenes. Distinguish an actual contradiction from an unconfirmed prediction or a subset (for example, registered patients versus testifying patients).",
    "setup_and_payoff": "Trace important emotional gifts, promises, clues, rescuers and finale devices backwards to on-page setup. Show acquisition and custody of decisive evidence. Seed optional larger-world threats proportionately; the local ending must stand on its own.",
    "scene_and_opposition": "Track arrivals, departures, custody, travel and how opponents learn and react. Establish consequential opposition before its decisive appearance through actions or effects; retain understandable motives and constraints. Stories without a villain need no invented villain.",
    "climax_and_release": "Give difficult acquisition, confrontation, reversal and consequences enough scene space. Avoid spending the setup slowly and compressing all hard steps into a recap. Preserve earned quiet aftermath; do not force action or a fixed act ratio.",
    "listening_clarity": "Simulate one uninterrupted listen with one ordinary narrator: can listeners identify the speaker, time, place, names, institutions and system messages without seeing typography or rewinding? Check dense evidence/number passages and spoken rhythm; suggest selective orientation, never repetitive recaps.",
}
GUIDANCE_V1 = {
    "policy": LEGACY_POLICY,
    "medium": "Every new manuscript is intended for audio, with a single ordinary narrator as the baseline. Text delivery only; no TTS is generated or auditioned by this engine.",
    "planning": (
        "Use existing world_rules, initial_state facts, character voice, threads and chapter beats "
        "to establish relevant economic scale, ability choices/limits, dated cause-and-effect, "
        "opposition presence and earned emotional setups. Facts belong in initial_state only if "
        "already true; future setups belong in planned beats/threads. Budget scene space for "
        "the difficult middle and climax as well as the opening. Do not add an exposition ledger to prose."
    ),
    "writing": (
        "Make significant time/place/POV changes audible in natural narration, especially after "
        "long jumps; a blank line or chapter heading cannot explain elapsed time. Use clear "
        "speaker cues at ambiguous exchanges and distinguish similar names by natural full names "
        "or roles. Preserve user-specified names. Introduce institutions distinctly. Integrate "
        "system messages with an audible source and readable language; no SFX, SSML, voice "
        "labels, brackets, tables or separate voice is required to understand them. Phrase "
        "consequential numbers and units for easy listening, avoid dense serial codes, and "
        "explain only the comparisons the scene needs. Do not spell out or repeat every number. "
        "Sound effects and character voices may enrich production but must remain optional."
    ),
    "continuity_memory": (
        "In existing canon facts and running memory retain only consequential economic "
        "benchmarks, dated commitments, ability choices/limits and pending setups supported "
        "by actual scenes. Later writers must not treat the memory or plan as on-page setup."
    ),
    "checks": CHECKS,
    "revision": (
        "Verify all grounded findings together. For every fix, coordinate the earliest setup, "
        "all dependent quantities/dates/rules, its decisive use and emotional consequence. "
        "State those shared invariants in the global edit summary and concrete per-chapter "
        "change briefs. A source-of-funds explanation alone does not repair a broken economic "
        "scale. Re-read transitions after edits. Preserve voice and sound passages. These are "
        "agent judgments, never code gates; retain the configured two-round delivery policy."
    ),
}

LISTENING_STYLE = (
    "Compose for a single voice heard without typography. When an inserted 'X said' "
    "splits one utterance confusingly, put the speaker cue before the intact utterance "
    "(or after it where unambiguous). In rapid short exchanges, selectively re-anchor "
    "the speaker with a name, role or natural action; do not label every line or flatten "
    "lively dialogue. At real time/place/POV changes give a brief audible orientation, "
    "not merely a blank line. Vary breathable sentence lengths; 10-25 Vietnamese "
    "syllable units is an illustration, never a quota. Prefer a full stop or a suitable "
    "conjunction over an awkward semicolon when it clarifies the spoken thought. Do "
    "not mechanically replace punctuation or use ellipses to manufacture silence. "
    "Keep SSML, pause tags, production directions and voice labels outside spoken prose. "
    "C adds source-linked silence externally; A does not promise exact pause durations."
)
GUIDANCE = deepcopy(GUIDANCE_V1)
GUIDANCE["policy"] = POLICY
GUIDANCE["writing"] += " " + LISTENING_STYLE
GUIDANCE["writing"] += (
    " C prepares a separate 30-60 second cold open after final export; do not insert "
    "a production introduction or duplicate summary into the main manuscript."
)
GUIDANCE["revision"] += " Apply listening fixes selectively in the existing revision rounds."
GUIDANCE["checks"]["listening_clarity"] += " " + LISTENING_STYLE


def is_audio_first(config):
    return config.get("audio_policy") in (LEGACY_POLICY, POLICY, "audio_script_3part_v1")


def with_audio_guidance(context, config):
    if is_audio_first(config):
        context["audio_production"] = deepcopy(
            GUIDANCE_V1 if config["audio_policy"] == LEGACY_POLICY else GUIDANCE
        )
        if config["audio_policy"] == "audio_script_3part_v1":
            context["audio_production"]["policy"] = config["audio_policy"]
            context["audio_production"]["writing"] = context["audio_production"]["writing"].replace(
                " C prepares a separate 30-60 second cold open after final export; do not insert a production introduction or duplicate summary into the main manuscript.",
                " A writes a separate source-grounded intro/outro after the body is final. Keep chapter prose free of introductions, CTAs and duplicate summaries.",
            )
    return context


def review_role(config):
    if is_audio_first(config):
        return "audio_reader_review"
    if config.get("reader_quality_policy") == "reader_experience_v1":
        return "reader_review"
    return "manuscript_review"


SPOKEN_SOUND_WRITE_ROLES = {
    "writer", "repair", "beat_writer", "beat_pair", "beat_repair", "final_chapter_repair",
    "final_scene_patch", "scene_repair_patch_v2", "intro_hook", "outro_cta", "framing_repair",
}
SPOKEN_SOUND_REVIEW_ROLES = {
    "review", "literary_qa", "manuscript_review", "reader_review", "audio_reader_review",
    "manuscript_edit_plan", "script_review", "edition_selection",
}


def with_spoken_sound_guidance(context, config, role):
    """Give the requested treatment only to projects that pinned it at creation."""
    if config.get("spoken_sound_policy") != SPOKEN_SOUND_POLICY:
        return context
    if role in SPOKEN_SOUND_WRITE_ROLES:
        guidance = (
            "Write sound into the prose for one narrator. Decide what the viewpoint character hears "
            "and what it does for this scene: interrupt an action, reveal a clue, deepen a mood, or "
            "prompt a response. Choose a short pronounceable sound word, fold the sound into the "
            "action or dialogue, or leave the moment quiet. Let the material, distance and pace of "
            "the event shape the wording when they matter. Make the source and any reaction clear; "
            "when the sound is a mystery, ground it in what the character can actually hear. "
            "Vietnamese examples of possible forms, not a list to reproduce: "
            "“Ting! Hệ Thống báo đã nhận nhiệm vụ.” "
            "“Bốp! Bốp! Hai nhát gậy nện vào tấm ván.” "
            "“Cốc, cốc. Lan ngẩng khỏi trang sách. ‘Ai gọi đó?’” "
            "Write fresh wording in the requested language. A sudden sound may cut a sentence short; "
            "steady rain may stay inside a quiet sentence. Choose punctuation and placement for the "
            "emotional rhythm. In revision, vary or trim repeated sounds and retain what carries "
            "a clue, reaction or action. Avoid forced noises, invented events, "
            "ambiguous speakers, sound labels, filename cues, bracketed directions and SSML. "
            "Write sound words as ordinary text included in the manuscript and the spoken export."
        )
    elif role in SPOKEN_SOUND_REVIEW_ROLES:
        guidance = (
            "Read how the sound lands in the scene for one narrator. Check that its placement, "
            "wording and strength fit the POV, tone and action. Check what a listener can understand "
            "about the source and response, allowing deliberate uncertainty. Protect effective "
            "details; fold awkward sound words back into prose or leave silence where it works better. "
            "Flag concrete problems such as confusion, an ungrounded sound or disruptive repetition. "
            "Absence of a sound word is never a defect by itself. Use the existing review/edit budget."
        )
    else:
        return context
    return {**context, "spoken_sound_guidance": guidance}


def render_audio_review(report, language):
    audit = report.get("audio_experience")
    if not audit:
        return ""
    labels = {
        "economic_scale": "Thang kinh tế và sức nặng tài nguyên",
        "ability_contract": "Quy tắc và lựa chọn năng lực",
        "calendar_and_counts": "Thời gian, số lượng và số dư",
        "setup_and_payoff": "Gieo trước và trả kết quả",
        "scene_and_opposition": "Chuyển cảnh và lực cản",
        "climax_and_release": "Không gian cho cao trào và giải tỏa",
        "listening_clarity": "Khả năng theo dõi bằng tai",
    }
    heading = (
        "Kiểm tra truyện nghe và liên tục toàn truyện" if language == "vi" else "Audio and continuity audit"
    )
    assessments = {
        "strong": "tốt",
        "adequate": "đáp ứng",
        "concern": "cần chú ý",
        "not_applicable": "không áp dụng",
        "insufficient_scope": "chưa đủ phạm vi",
    }
    lines = ["", "## " + heading, ""]
    for key, check in audit["checks"].items():
        label = labels[key] if language == "vi" else key
        assessment = assessments[check["assessment"]] if language == "vi" else check["assessment"]
        lines += [
            f"- {label}: {assessment} — {check['observation']}",
            f"  {'Dẫn chứng' if language == 'vi' else 'Evidence'}: {check['evidence']}",
        ]
    return "\n".join(lines) + "\n"


def export_audio(root, config, entries, source_text):
    """Package actual chapter text without rewriting a word of its prose."""
    from .util import atomic_write

    if config.get("audio_policy") == "audio_script_3part_v1":
        from .audio_script import export_script, load_framing_for_export

        return export_script(root, config, entries, source_text, load_framing_for_export(root))

    prefix = {"vi": "Chương", "en": "Chapter", "de": "Kapitel", "ko": "장", "ja": "章"}[config["language"]]
    segments, chapters = [], []
    for entry in entries:
        n, title, text = entry["chapter"], entry["title"], entry["text"]
        # Titles are metadata from the outline, not a new model transformation.
        title = " ".join(title.split()).rstrip(".!?。！？")
        heading = (
            f"제{n}장. {title}."
            if config["language"] == "ko"
            else f"第{n}章。{title}。"
            if config["language"] == "ja"
            else f"{prefix} {n}. {title}."
        )
        spoken = heading + "\n\n" + text.rstrip() + "\n"
        path = f"audio/chapters/chapter_{n:02d}.txt"
        atomic_write(root / path, spoken)
        units = count_units(spoken, config["language"])
        chapters.append(
            {
                "chapter": n,
                "title": entry["title"],
                "spoken_heading": heading,
                "source_path": f"chapters/chapter_{n:02d}.txt",
                "audio_text_path": path,
                "source_sha256": digest(text),
                "audio_text_sha256": digest(spoken),
                "units": units,
                "estimated_minutes": units / config["narration_rate"],
            }
        )
        segments.append(spoken.rstrip())
    full = "\n\n".join(segments) + ("\n" if segments else "")
    atomic_write(root / "full_novel.txt", source_text)
    manifest = {
        "policy": config["audio_policy"],
        "language": config["language"],
        "complete": len(entries) == config["total_chapters"],
        "narration_mode": "single_narrator",
        "effects_required": False,
        "tts_generated": False,
        "timing_policy": "estimate_only",
        "narration_rate": config["narration_rate"],
        "source_manuscript_sha256": digest(source_text),
        "audio_text_sha256": digest(full),
        "chapters": chapters,
    }
    manifest_text = dumps(manifest)
    atomic_write(root / "audio_manifest.json", manifest_text)
    guide = (
        "# Hướng dẫn dựng audio\n\n"
        "Đọc full_novel_audio.txt hoặc các tệp audio/chapters/ theo audio_manifest.json. "
        "Mỗi chương đã có câu xướng; dùng một trong hai cách để tránh đọc trùng.\n\n"
        "Một người kể là cấu hình cơ bản. Ngắt nghỉ theo câu, đoạn và ranh giới chương; "
        "giọng hệ thống hoặc hiệu ứng chỉ là tùy chọn. Không đọc báo cáo QA hay manifest. "
        "Kiểm tra cách phát âm tên, thuật ngữ và mã số bằng một mẫu TTS trước khi dựng hết. "
        "Thời lượng hiện chỉ ước tính, chưa có audio được tổng hợp hay nghe thử.\n"
        if config["language"] == "vi"
        else "# Narration guide\n\nRead full_novel_audio.txt OR audio/chapters/ in audio_manifest.json order. "
        "Chapter announcements are included; do not read both versions. One ordinary narrator "
        "is the baseline; effects/extra voices are optional. Pause at sentences, paragraphs "
        "and chapter boundaries. Do not narrate QA reports or manifests. Check names, terms "
        "and codes in a TTS sample before rendering the entire story. Duration is estimated; "
        "no audio has been synthesized or auditioned.\n"
    )
    if config["audio_policy"] == POLICY:
        guide += (
            "\nChuyển cảnh/thời gian cần được AI đạo diễn chọn nhịp nghỉ ở ranh giới "
            "đoạn nguồn; thường khoảng 1,2–1,5 giây khi hợp cảnh. Plugin C chèn im lặng "
            "bên ngoài audio, không chèn thẻ hoặc dấu ba chấm vào lời đọc. Cold open "
            "30–60 giây là phần dẫn riêng của C, không viết lặp vào chương một.\n"
            if config["language"] == "vi"
            else "\nLet the director choose source-boundary scene/time pauses, often 1.2–1.5 "
            "seconds where appropriate. C inserts external silence, never spoken tags or "
            "manufactured ellipses. Its separate 30–60 second cold open is not chapter one.\n"
        )
    atomic_write(root / "narration_guide.md", guide)
    return full, {
        "audio_policy": config["audio_policy"],
        "source_manuscript_sha256": digest(source_text),
        "source_units": count_units(source_text, config["language"]),
        "audio_manifest_sha256": digest(manifest_text),
        "narration_guide_sha256": digest(guide),
    }


def audio_exports_current(root, metadata):
    """Check exported file integrity only; never infer story meaning from its text."""
    from .util import load_json

    try:
        if digest((root / "full_novel.txt").read_bytes()) != metadata["source_manuscript_sha256"]:
            return False
        if digest((root / "audio_manifest.json").read_bytes()) != metadata["audio_manifest_sha256"]:
            return False
        if digest((root / "narration_guide.md").read_bytes()) != metadata["narration_guide_sha256"]:
            return False
        manifest = load_json(root / "audio_manifest.json")
        for entry in manifest["chapters"]:
            for path_key, hash_key in (
                ("source_path", "source_sha256"),
                ("audio_text_path", "audio_text_sha256"),
            ):
                if digest((root / entry[path_key]).read_bytes()) != entry[hash_key]:
                    return False
        if manifest.get("policy") == "audio_script_3part_v1":
            from .audio_script import extra_current

            if not extra_current(root, manifest, metadata):
                return False
    except (OSError, KeyError, TypeError):
        return False
    return True
