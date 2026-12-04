"""Shot-aware edits and revision-bound per-shot direction for D."""

from __future__ import annotations

from .plan import FPS

# Each pose is zoom, normalized focal x/y and roll in degrees.
CAMERAS = {
    "still": ((1.022, 0, 0, 0), (1.022, 0, 0, 0)),
    "float_left": ((1.042, .24, .07, 0), (1.069, -.24, -.07, 0)),
    "float_right": ((1.042, -.24, .07, 0), (1.069, .24, -.07, 0)),
    "push_in": ((1.012, 0, .05, 0), (1.145, .08, -.1, 0)),
    "tighten": ((1.018, .03, -.02, 0), (1.18, .08, -.18, 0)),
    "pull_out": ((1.14, .08, -.15, 0), (1.017, 0, .03, 0)),
    "slide_left": ((1.106, .68, -.04, 0), (1.106, -.68, .02, 0)),
    "slide_right": ((1.106, -.68, -.04, 0), (1.106, .68, .02, 0)),
    "rise": ((1.114, .02, .64, 0), (1.14, .09, -.62, 0)),
    "tilt_down": ((1.10, .02, -.63, 0), (1.13, .03, .64, 0)),
    "reveal_left": ((1.145, .65, .24, -.3), (1.055, -.28, -.12, .05)),
    "reveal_right": ((1.145, -.65, .24, .3), (1.055, .28, -.12, -.05)),
    "diagonal_up": ((1.077, -.58, .43, 0), (1.16, .48, -.42, .6)),
    "diagonal_down": ((1.077, .52, -.48, 0), (1.155, -.43, .43, -.6)),
    "detail_creep": ((1.016, -.04, .04, 0), (1.085, .18, .19, 0)),
}
TRANSITIONS = {
    "cut": 0, "dissolve": 11, "soft_wipe": 16, "lens_dissolve": 14,
    "dip": 10, "light_bridge": 13, "slide_blend": 14,
    "film_dissolve": 13, "diagonal_wipe": 17, "soft_iris": 15,
    "luma_reveal": 15, "cross_zoom": 14, "whip_pan": 9,
}
LOOKS = {"none", "practical_glow", "cloud_veil", "edge_focus", "shadow_falloff", "rain_glass"}
FIELDS = {"motion", "transition", "effect", "strength", "reason", "direction"}


def overrides(data, source_sha256, b_manifest_sha256):
    if data is None:
        return {}
    if (not isinstance(data, dict) or data.get("source_sha256") != source_sha256
            or data.get("b_manifest_sha256") != b_manifest_sha256
            or not isinstance(data.get("shots"), dict)):
        raise ValueError("Edit guide cần khớp hash bản truyện, bộ ảnh B và bảng shots")
    result = {}
    for key, row in data["shots"].items():
        if not key.isdecimal() or not isinstance(row, dict) or row.keys() - FIELDS:
            raise ValueError(f"Edit guide sai định dạng tại shot {key}")
        if "motion" in row and row["motion"] not in CAMERAS:
            raise ValueError(f"Camera không hợp lệ tại shot {key}")
        if "transition" in row and row["transition"] not in TRANSITIONS:
            raise ValueError(f"Chuyển cảnh không hợp lệ tại shot {key}")
        if "effect" in row and row["effect"] not in LOOKS:
            raise ValueError(f"Hiệu ứng không hợp lệ tại shot {key}")
        if ("strength" in row and (not isinstance(row["strength"], (int, float))
                                   or not 0.3 <= row["strength"] <= 1.25)):
            raise ValueError(f"Cường độ không hợp lệ tại shot {key}")
        if ("direction" in row and row["direction"] not in (-1, 1)) or (
                "reason" in row and not isinstance(row["reason"], str)):
            raise ValueError(f"Hướng cắt hoặc ghi chú không hợp lệ tại shot {key}")
        result[int(key)] = row
    return result


def choose(item, previous, start, stop, chapter_cut, intro_end, style, override, *, continuous=False):
    cue = item.get("editing_cue") or {}
    motion = str(cue.get("motion", "")).casefold()
    transition = str(cue.get("transition", "")).casefold()
    source = " ".join(str(item.get(name, "")) for name in ("narration", "frozen_instant_en", "visual_focus"))
    environment = f"{source} {cue.get('visual_effect', '')}".casefold()
    role = item.get("shot_role", "")
    intro = start < intro_end
    place_change = previous is not None and item.get("location_id") != previous.get("location_id")
    scene_change = previous is not None and item.get("scene_id") != previous.get("scene_id")
    right = "right" in motion or ("left" not in motion and item["shot"] % 2 == 1)
    side = "right" if right else "left"

    if item.get("text_elements"):
        camera = "detail_creep"
    elif any(word in motion for word in ("hold", "static", "locked-off", "no motion")) and "push" not in motion:
        camera = "still"
    elif any(word in motion for word in ("pull back", "pull out", "zoom out", "widen")):
        camera = "pull_out"
    elif "downward" in motion or "tilt down" in motion:
        camera = "tilt_down"
    elif "upward" in motion or "tilt up" in motion:
        camera = "rise"
    elif any(word in motion for word in ("lateral", "tracking", "slide", "drift", "pan ")):
        camera = f"slide_{side}"
    elif role == "establishing" and (place_change or chapter_cut):
        camera = f"reveal_{side}"
    elif role == "establishing":
        camera = "rise" if "low" in motion else "diagonal_up"
    elif role == "detail":
        camera = "detail_creep"
    elif role == "action" and intro:
        camera = "diagonal_up" if right else "diagonal_down"
    else:
        camera = "tighten" if intro and role == "reaction" else "push_in"

    look = "none"
    if any(word in environment for word in ("drops on the glass", "rain streak", "mưa trên kính")):
        look = "rain_glass"
    elif item.get("scene_subject") == "environment_insert" and (
            "fog" in environment or "mist" in environment or "mây" in environment):
        look = "cloud_veil"
    elif (role == "establishing" or "none" not in str(cue.get("visual_effect", "none")).casefold()) and any(
            word in environment for word in ("amber", "lamp", "hổ phách", "đèn", "glow")):
        look = "practical_glow"
    elif role == "detail" and not item.get("text_elements") and (intro or "macro" in motion):
        look = "edge_focus"

    effect = "cut"
    if previous is None:
        reason = "Vào thẳng hình mở đầu."
    elif chapter_cut or "dip to black" in transition:
        effect = "dip"
        reason = "Đổi nhịp ở ranh giới chương."
    elif "match cut" in transition:
        reason = "Giữ liên hệ hình và hướng chuyển động của hai shot."
    elif place_change and role == "establishing":
        effect = "light_bridge" if look == "practical_glow" else "soft_wipe"
        reason = "Mở không gian mới bằng ánh sáng hoặc đường quét có mép mềm."
    elif place_change and role == "action":
        effect = "slide_blend"
        reason = "Theo hướng hành động khi đổi địa điểm."
    elif place_change:
        effect = "lens_dissolve"
        reason = "Đổi không gian bằng hòa nét ngắn."
    elif scene_change or "dissolve" in transition or "crossfade" in transition:
        effect = "dissolve"
        reason = "Hòa hình ở điểm đổi mạch kể."
    else:
        reason = "Cắt thẳng để giữ nhịp của cùng cảnh."
    strength = 1.0 if style == "cinematic" else 0.57
    plan = {"motion": camera, "transition": effect, "effect": look,
            "strength": strength, "reason": reason, "direction": 1 if right else -1}
    if override:
        plan.update(override)
    if continuous:
        if plan["motion"] == "still":
            plan["motion"] = f"float_{side}"
        if previous and not (override and "transition" in override):
            contrast = str((previous.get("editing_cue") or {}).get("visual_effect", "")).casefold()
            if place_change and role == "establishing" and look == "practical_glow":
                plan.update(transition="luma_reveal", reason="Dùng vùng sáng để hé không gian mới.")
            elif place_change and role == "establishing":
                plan.update(transition="diagonal_wipe", reason="Quét mềm theo hướng mở không gian.")
            elif place_change and role == "action" and any(
                    keyword in motion for keyword in ("tracking", "stride", "lateral")):
                plan.update(transition="whip_pan", reason="Lia nối theo hướng hành động giữa hai nơi.")
            elif scene_change and not chapter_cut and plan["transition"] == "dissolve":
                plan.update(transition="film_dissolve", reason="Hòa sáng hai cảnh theo ánh sáng tuyến tính.")
            elif (role == "establishing" and plan["transition"] == "cut"
                  and "match cut" not in transition and "reverse" not in transition
                  and not (item.get("text_elements") or previous.get("text_elements"))):
                plan.update(transition="cross_zoom" if "pull" in motion else "film_dissolve",
                            reason="Mềm hóa thay đổi cỡ cảnh khi mở khung rộng.")
            elif (plan["transition"] == "cut" and role == "detail"
                  and look == "practical_glow" and "lamp" in contrast
                  and "match cut" not in transition):
                plan.update(transition="luma_reveal", reason="Dùng ánh đèn để dẫn mắt sang chi tiết.")
    span = TRANSITIONS[plan["transition"]]
    if intro and span:
        span = min(span, 15 if continuous else 12)
    if style == "restrained":
        span = round(span * .75)
    if stop - start < FPS // 2:
        span = 0
    return plan, span
