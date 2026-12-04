"""Reader-experience guidance for agents; no content scoring or acceptance heuristics."""

from copy import deepcopy

from .audio import with_audio_guidance
from .release_quality import with_release_guidance

POLICY = "reader_experience_v1"
CRITERIA = {
    "hook_and_pacing": "Early curiosity/pressure, a legible protagonist want, purposeful scenes and changing momentum; quiet characterization may be purposeful.",
    "internal_logic": "Competent choices given knowledge and constraints, credible alternatives, planted reversals, earned emotional changes and consistent world rules.",
    "tension_and_release": "Readable prose and audible time/speaker transitions; pressure, agency, rest and earned release suited to the promised emotional experience.",
    "stakes_and_escalation": "Understandable consequences of failure and developing obstacles or deeper dilemmas; use deadlines only when natural and consequential.",
    "resonance_and_discussion": "Memorable choices, layered relationships/opposition, relevant themes or meaningful implications; offer natural discussion without manufactured controversy.",
}
DIAGNOSTICS = {
    "stop_reading": "At a natural early/middle stopping point, what unresolved desire or question invites continuation? Reflective anticipation also counts.",
    "why_not_simpler": "Test the strongest plausible easier alternative (ask for help, communicate, leave, use an established ability); is the obstacle credible on the page?",
    "emotional_fatigue": "Does prolonged helplessness/repetition exhaust the intended audience, or does agency, progress, variation or genre-appropriate release sustain them?",
    "opposition_credibility": "Does the opposing person, system, environment or inner conflict resist credibly? A quiet story need not invent a villain.",
    "first_comment": "Describe one plausible reader reaction or discussion question grounded in the story; this is an editorial hypothesis, not measured audience response.",
    "one_sentence_pitch": "Can the actual distinctive appeal be expressed faithfully in one or two intriguing sentences without inventing a twist or payoff?",
}
DURATION_GUIDES = {
    "30m": "Concentrate on a central choice/conflict, a manageable cast and an earned turn/ending. Leave room for orientation and emotional consequence.",
    "1h": "Favor a focused central spine and a legible cast. Renew interest through consequential turns; roughly 10–15-minute movement is an optional planning aid. Earn the final release without crowding out its setup.",
    "3h": "Develop the main line and only useful supporting lines. A setup/deepening/crisis-resolution shape and a consequential midpoint can help; vary pressure, relationships and recoveries without fixed hourly beats.",
    "4h": "Plan linked local payoffs and a complete main arc. Budget separate scene space for the decisive preparation, credible resistance, reversal, consequences and emotional aftermath. Duration is an estimate. Let consequential scenes run longer when they need it, with no compression or padding for the clock.",
    "10h": "Sustain progression, relationships and world consequences across linked arcs. Roughly 3–4 arcs or 2–2.5-hour local payoffs are examples, not quotas. Make middle sections change the situation; close local goals while advancing the whole-story promise.",
}
GENRE_LENSES = {
    "progression_fantasy_system": "Earn opportunity -> resource/cost -> capability -> consequence; track limits and actual gains, not only punishment or bookkeeping.",
    "mystery_thriller": "Fair clues and justified inference; capable opposition and credible investigation constraints; suspense needs more than an unexplained obvious shortcut.",
    "romance_relationship": "Specific attraction, reciprocal agency, earned trust/conflict and relationship change; misunderstandings need credible barriers to easy communication.",
    "revenge_power_fantasy": "Competent resistance, earned reversals, visible accountability and satisfying release proportionate to the promise; escalation has costs and setup.",
    "horror_tragedy": "Sustained dread or loss can be intended; judge modulation, meaningful choices and earned consequences. Relief may be brief safety or insight rather than victory.",
    "literary_social_healing": "Psychological/social causality, textured relationships and consequential inner change; stillness, ambiguity and quiet satisfaction can carry the hook and ending.",
    "comedy_adventure_speculative_history": "Judge comic setup/payoff, discovery or action according to the actual blend; keep agency and established rules/period constraints coherent.",
}


def with_reader_quality(context, config):
    """Add guidance only to opted-in projects; old checkpoint contexts stay identical."""
    with_audio_guidance(context, config)
    with_release_guidance(context, config)
    if config.get("reader_quality_policy") != POLICY:
        return context
    context["reader_quality"] = {
        "policy": POLICY,
        "application": (
            "Adapt these lenses to the original seed, genres and explicit user preferences. "
            "Choose applicable lenses by meaning, explain omissions, and extend for other genres. "
            "Minutes, cast sizes, 20% fatigue, 3:5–10 release ratios and two discussion devices "
            "are soft editorial questions, never quotas or code gates. No mandatory twist, "
            "revenge, deadline, happy/open ending, three-act form or moral ambiguity. "
            "Assess actual text; diagnostic concerns alone do not imply a material defect."
        ),
        "criteria": deepcopy(CRITERIA),
        "diagnostics": deepcopy(DIAGNOSTICS),
        "duration": {
            "target": config["duration"],
            "narration_rate": config["narration_rate"],
            "counting_unit": config["unit"],
            "guidance": DURATION_GUIDES[config["duration"]],
            "timing_policy": "Estimates only; use the project's narration rate/counting unit, not a universal words-per-minute conversion.",
        },
        "genre_lenses": deepcopy(GENRE_LENSES),
    }
    return context


def render_reader_experience(report, language="en"):
    """Render agent observations without converting assessments into pass/fail rules."""
    reader = report.get("reader_experience")
    if not reader:
        return ""
    labels = (
        {
            "hook_and_pacing": "Lôi cuốn và nhịp kể",
            "internal_logic": "Logic nội tại",
            "tension_and_release": "Áp lực và giải tỏa",
            "stakes_and_escalation": "Cái giá và phát triển thử thách",
            "resonance_and_discussion": "Dư âm và bàn luận",
            "stop_reading": "Muốn đọc tiếp khi bị ngắt",
            "why_not_simpler": "Tại sao không chọn cách đơn giản hơn?",
            "emotional_fatigue": "Mệt mỏi cảm xúc",
            "opposition_credibility": "Sức nặng của lực cản",
            "first_comment": "Phản ứng có thể có của độc giả",
            "one_sentence_pitch": "Sức hút trong 1–2 câu",
            "criteria": "Năm tiêu chí chính",
            "diagnostics": "Sáu câu hỏi chẩn đoán",
        }
        if language == "vi"
        else {}
    )
    assessments = (
        {
            "strong": "tốt",
            "adequate": "đáp ứng",
            "concern": "cần chú ý",
            "not_applicable": "không áp dụng",
            "insufficient_scope": "chưa đủ phạm vi để kết luận",
        }
        if language == "vi"
        else {}
    )
    lines = [
        "",
        "## " + ("Trải nghiệm độc giả" if language == "vi" else "Reader experience"),
        "",
        reader["genre_lens"],
        "",
    ]
    for section in ("criteria", "diagnostics"):
        lines += [f"### {labels.get(section, section)}", ""]
        for key, check in reader[section].items():
            lines += [
                f"- {labels.get(key, key)}: {assessments.get(check['assessment'], check['assessment'])} — {check['observation']}",
                f"  {'Dẫn chứng' if language == 'vi' else 'Evidence'}: {check['evidence']}",
            ]
    lines += [
        "",
        ("Giới thiệu: " if language == "vi" else "Pitch: ") + reader["pitch"],
        (
            "Gợi ý bàn luận (nhận định biên tập): "
            if language == "vi"
            else "Discussion prompt (editorial hypothesis): "
        )
        + reader["discussion_prompt"],
        "",
    ]
    return "\n".join(lines)
