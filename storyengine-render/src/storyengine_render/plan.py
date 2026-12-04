"""Validate the B/C handoff and resolve edit decisions on a 24 fps frame grid."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

FPS = 24
WIDTH, HEIGHT = 1920, 1080


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def json_digest(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def save(path: Path, data) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def checked(path: Path, expected: str) -> Path:
    if not expected or digest(path) != expected.lower():
        raise ValueError(f"SHA-256 không khớp: {path}")
    return path


def _image(root: Path, relative: str) -> Path:
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or Path(relative).is_absolute() or path.suffix.lower() != ".png":
        raise ValueError(f"Đường dẫn ảnh B không hợp lệ: {relative}")
    return path


def _camera(item, seconds):
    direction = (item.get("editing_cue") or {}).get("motion", "").casefold()
    if any(word in direction for word in ("no motion", "static", "locked-off")):
        return "hold"
    if item.get("text_elements") or item.get("scene_subject") == "object_detail":
        return "detail"
    if "pull back" in direction or "pull out" in direction or "zoom out" in direction:
        return "pull"
    if ("pan" in direction or "drift" in direction or "slide" in direction) and seconds >= 2:
        if "left" in direction:
            return "pan_left"
        if "right" in direction:
            return "pan_right"
        if "upward" in direction or "tilt up" in direction:
            return "pan_up"
        return "pan_right" if item["shot"] % 2 else "pan_left"
    if item.get("shot_role") in {"establishing", "establish"} and seconds >= 4:
        return "pan_right" if item["shot"] % 2 else "pan_left"
    return "push"


def _transition(item, previous, chapter_cut, seconds):
    text = (item.get("editing_cue") or {}).get("transition", "").casefold()
    if chapter_cut:
        return "dissolve", 12
    if any(word in text for word in ("match cut", "hard cut", "direct cut", "cut to")):
        return "cut", 0
    if "dip to black" in text:
        return "dip", 10
    if any(word in text for word in ("dissolve", "fade", "crossfade")):
        return "dissolve", 10
    if previous.get("scene_id") != item.get("scene_id") and seconds >= 2:
        return "dissolve", 8
    return "dissolve", 4 if seconds < 2 else 6


def build(
    b_root: Path, c_delivery: Path, alignment: Path, *, style="classic",
    edit_guide=None, continuous=False,
) -> tuple[dict, dict]:
    from . import editorial

    b_root, c_delivery = b_root.resolve(), c_delivery.resolve()
    sync = load(alignment)
    if sync["policy"] != "b_c_aligned_timeline_v1":
        raise ValueError("D cần timeline ảnh đã căn theo lời C")
    b_file = checked(b_root / "output/video_manifest.json", sync["b_manifest_sha256"])
    b = load(b_file)
    c_file = c_delivery / "timeline.json"
    c = load(c_file)
    if len({b["source_sha256"], c["audio_text_sha256"], sync["source_sha256"]}) != 1:
        raise ValueError("B và C đang dùng bản truyện khác nhau")
    timing_file = checked(c_delivery / c["source_timing"], sync["c_timing_sha256"])
    timing = load(timing_file)
    if timing["narration_sha256"] != sync["narration_sha256"] or timing["source_sha256"] != sync["source_sha256"]:
        raise ValueError("Timeline ảnh khác bản lời đọc")
    if c["sample_rate"] != 48_000 or any(c[key] != timing[key] for key in ("sample_count", "sample_rate")):
        raise ValueError("Cần master và mốc lời khớp sample rate 48 kHz")
    audio = checked(c_delivery / "master.wav", c["delivery_sha256"]["master.wav"])
    srt = checked(c_delivery / c["subtitles"], timing["srt_sha256"])
    seconds = c["sample_count"] / c["sample_rate"]
    if not math.isclose(sync["duration_seconds"], seconds, abs_tol=0.002):
        raise ValueError("Timeline ảnh khác thời lượng audio")
    count = math.ceil(c["sample_count"] * FPS / c["sample_rate"])
    b_shots = {row["shot"]: row for row in b["frames"] if row.get("image")}
    edits = editorial.overrides(edit_guide, sync["source_sha256"], sync["b_manifest_sha256"])
    if set(edits) - b_shots.keys():
        raise ValueError(f"Edit guide có số shot không tồn tại: {sorted(set(edits) - b_shots.keys())}")
    merged = []
    previous_end = 0.0
    for row in sync["clips"]:
        begin, end = row["start_seconds"], row["end_seconds"]
        if not math.isfinite(end) or not math.isclose(begin, previous_end, abs_tol=0.001) or end < begin:
            raise ValueError(f"Timeline B có khoảng trống hoặc chồng mốc tại clip {row['clip']}")
        previous_end = end
        shot = b_shots[row["shot"]]
        if (row["image"], row["sha256"]) != (shot["image"], shot["sha256"]):
            raise ValueError(f"Ảnh shot {row['shot']} khác manifest B")
        if merged and merged[-1]["shot"] == row["shot"]:
            merged[-1]["end_seconds"] = end
        else:
            merged.append({**row, "path": str(_image(b_root, row["image"]))})
    if not merged or not math.isclose(previous_end, seconds, abs_tol=0.002):
        raise ValueError("Timeline ảnh chưa phủ hết audio")

    chapter_frames = [round(ch["start_sample"] * FPS / c["sample_rate"])
                      for ch in c["chapters"] if ch["kind"] != "intro"]
    intro_end = next((round(ch["end_sample"] * FPS / c["sample_rate"])
                      for ch in c["chapters"] if ch["kind"] == "intro"), 0)
    shots = []
    start = 0
    for index, row in enumerate(merged):
        end = count if index == len(merged) - 1 else round(row["end_seconds"] * FPS)
        if end <= start:
            continue
        item = b_shots[row["shot"]]
        camera = {"motion": _camera(item, (end - start) / FPS)}
        effect, overlap = "cut", 0
        prev = shots[-1] if shots else None
        chapter_cut = any(abs(mark - start) <= 6 for mark in chapter_frames)
        if style != "classic":
            camera, overlap = editorial.choose(
                item, b_shots[prev["shot"]] if prev else None, start, end,
                chapter_cut, intro_end, style, edits.get(row["shot"]), continuous=continuous,
            )
            effect = camera["transition"]
        elif prev:
            effect, overlap = _transition(item, b_shots[prev["shot"]], chapter_cut, (end - start) / FPS)
        if prev:
            overlap = min(overlap, (prev["end"] - prev["start"]) // 3, (end - start) // 3)
        else:
            overlap = 0
        if style != "classic" and overlap < 2:
            overlap = 0
        shots.append({"shot": row["shot"], "image": row["path"], "sha256": row["sha256"],
                      "start": start, "end": end, **camera,
                      "transition": effect if overlap else "cut", "overlap": overlap})
        start = end
    if continuous:
        for index, shot in enumerate(shots):
            following = shots[index + 1]["overlap"] if index + 1 < len(shots) else 0
            shot["camera_start"] = shot["start"] - shot["overlap"] // 2
            shot["camera_end"] = shot["end"] + following - following // 2
    chapters = []
    source = (b_root / "source.txt").read_bytes().decode("utf-8")
    checked(b_root / "source.txt", sync["source_sha256"])
    for ch in c["chapters"]:
        title = source[ch["source_start"]:ch["source_end"]].strip().splitlines()[0]
        if ch["kind"] != "chapter":
            title = {"intro": "Mở đầu", "outro": "Kết truyện"}.get(ch["kind"], title)
        chapters.append({"title": title, "start_sample": ch["start_sample"], "kind": ch["kind"]})
    return {
        "format": "storyengine_render_v1", "width": WIDTH, "height": HEIGHT, "fps": FPS,
        "sample_rate": c["sample_rate"], "sample_count": c["sample_count"], "frames": count,
        "intro_end": intro_end, "shots": shots, "chapters": chapters,
        "audio": str(audio.resolve()), "audio_sha256": c["delivery_sha256"]["master.wav"],
        "subtitles": str(srt.resolve()), "subtitles_sha256": timing["srt_sha256"],
        "source_sha256": sync["source_sha256"], "b_manifest_sha256": sync["b_manifest_sha256"],
        "c_timing_sha256": sync["c_timing_sha256"], "c_timeline_sha256": digest(c_file),
        "alignment_sha256": digest(alignment), "alignment_precision": sync["alignment_precision"],
        "subsentence_cuts": sync.get("subsentence_cuts"),
    }, timing


_STAMP = r"(\d+):(\d{2}):(\d{2})[,.](\d{3})"
_RANGE = re.compile(rf"^{_STAMP}\s*-->\s*{_STAMP}(?:\s|$)")


def subtitles(path: Path):
    def ms(fields):
        h, m, s, milli = map(int, fields)
        return ((h * 60 + m) * 60 + s) * 1000 + milli

    result = []
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip()):
        lines = block.splitlines()
        match = _RANGE.match(lines[1]) if len(lines) >= 3 else None
        if not match:
            raise ValueError(f"Khối SRT không hợp lệ: {lines[:2]}")
        start, end = ms(match.groups()[:4]), ms(match.groups()[4:])
        if start >= end or (result and start < result[-1][1]):
            raise ValueError("Mốc phụ đề đảo hoặc chồng nhau")
        result.append((start, end, "\n".join(lines[2:])))
    return result
