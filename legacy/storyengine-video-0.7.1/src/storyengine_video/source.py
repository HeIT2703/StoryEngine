"""Verified A/B handoff; offsets refer to the unchanged UTF-8 narration text."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .util import EngineError, atomic_write, digest, dumps, load_json


def confined(root, name):
    root = Path(root).resolve()
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise EngineError("UNSAFE_PATH", "Asset path escapes its project")
    return path


def chunks(text, start, chapter, limit=750):
    """Whitespace stays in the source range; every nonblank character is retained."""
    pieces = [
        m for m in re.finditer(r".*?(?:[.!?…][\"”’]?\s+|\n\s*\n|\Z)", text, re.S) if m.end() > m.start()
    ]
    ranges, first, end = [], 0, 0
    for piece in pieces:
        if end > first and piece.end() - first > limit:
            ranges.append((first, end))
            first = end
        end = piece.end()
        if end - first >= limit or "\n\n" in piece.group():
            ranges.append((first, end))
            first = end
    if end > first:
        ranges.append((first, end))
    result = []
    for a, b in ranges:
        if text[a:b].strip():
            result.append(
                {
                    "id": f"c{chapter:03d}_{len(result) + 1:04d}",
                    "chapter": chapter,
                    "start": start + a,
                    "end": start + b,
                    "text": text[a:b],
                    "pause_after": 0.55 if "\n\n" in text[a:b] else 0.22,
                }
            )
    if result:
        result[-1]["pause_after"] = 1.6
    return result


def load_novel(novel):
    """Verify the complete A handoff without requiring any B illustrations."""
    novel = Path(novel)
    output = novel / "output" if (novel / "output/audio_manifest.json").exists() else novel
    manifest = load_json(output / "audio_manifest.json")
    raw = (output / "full_novel_audio.txt").read_bytes()
    sha, source = digest(raw), raw.decode("utf-8")
    if not manifest.get("complete") or manifest.get("audio_text_sha256") != sha:
        raise EngineError("SOURCE_MISMATCH", "Novel audio manifest is incomplete or changed")
    if manifest.get("policy") == "audio_script_3part_v1":
        return load_three_part(output, manifest, raw, source, sha)
    chapter_list, chunk_list, cursor = [], [], 0
    for entry in manifest["chapters"]:
        chapter = confined(output, entry["audio_text_path"]).read_bytes()
        if digest(chapter) != entry["audio_text_sha256"]:
            raise EngineError("SOURCE_MISMATCH", "Chapter audio text changed")
        body = chapter.decode("utf-8").strip()
        begin = source.find(body, cursor)
        if begin < 0 or source[cursor:begin].strip():
            raise EngineError("SOURCE_MISMATCH", "Chapter order differs from audio export")
        finish, number = begin + len(body), int(entry["chapter"])
        chapter_list.append({"chapter": number, "title": entry["title"], "start": begin, "end": finish})
        chunk_list.extend(chunks(body, begin, number))
        cursor = finish
    if source[cursor:].strip() or not chunk_list:
        raise EngineError("SOURCE_MISMATCH", "Narration chapters do not cover the manuscript")
    return {
        "source": source,
        "raw": raw,
        "sha256": sha,
        "chapters": chapter_list,
        "chunks": chunk_list,
        "manifest": manifest,
        "output": output,
    }


def load_three_part(output, manifest, raw, source, sha):
    """A owns spoken framing. C voices it separately and never narrates it twice."""
    if not manifest.get("script_complete"):
        raise EngineError("SOURCE_MISMATCH", "Three-part audio script still awaits framing")
    if digest((output / "full_novel.txt").read_bytes()) != manifest.get("source_manuscript_sha256"):
        raise EngineError("SOURCE_MISMATCH", "Raw body differs from three-part source hash")
    chapter_list, chunk_list, framing_chunks, intro = [], [], [], None
    cursor, chapter_number = 0, 0
    segments = manifest.get("segments", [])
    expected_kinds = ["intro"] + ["chapter"] * len(manifest["chapters"]) + ["outro"]
    if [s.get("kind") for s in segments] != expected_kinds:
        raise EngineError("SOURCE_MISMATCH", "Three-part segment order is invalid")
    for entry in segments:
        data = confined(output, entry["audio_text_path"]).read_bytes()
        if digest(data) != entry["audio_text_sha256"]:
            raise EngineError("SOURCE_MISMATCH", "Spoken segment hash differs from manifest")
        a, b = entry["start"], entry["end"]
        if type(a) is not int or type(b) is not int or not cursor <= a < b <= len(source) or source[cursor:a].strip() or source[a:b] != data.decode("utf-8").strip():
            raise EngineError("SOURCE_MISMATCH", "Spoken segment offsets or content changed")
        if entry["kind"] == "intro":
            intro = {"text": source[a:b], "start": a, "end": b, "text_sha256": digest(source[a:b]), "owner": "A", "preferred_voice": entry.get("preferred_voice", "Leda")}
            framing_chunks = chunks(source[a:b], a, 0)
        else:
            chapter_number += 1
            if entry["kind"] == "chapter" and entry.get("chapter") != chapter_number:
                raise EngineError("SOURCE_MISMATCH", "Chapter numbers differ from segment order")
            if entry["kind"] == "chapter":
                chapter_entry = manifest["chapters"][chapter_number - 1]
                if any(entry.get(k) != chapter_entry.get(k) for k in ("chapter", "audio_text_path", "audio_text_sha256", "start", "end")):
                    raise EngineError("SOURCE_MISMATCH", "Root chapter entries disagree with ordered segments")
            chapter_list.append({"chapter": chapter_number, "title": entry.get("title", "Lời kết"), "start": a, "end": b, "kind": entry["kind"]})
            chunk_list.extend(chunks(source[a:b], a, chapter_number))
        cursor = b
    if source[cursor:].strip() or not intro or not chunk_list:
        raise EngineError("SOURCE_MISMATCH", "Spoken segments do not cover the full script")
    if manifest.get("audio_chunks_path"):
        packed = confined(output, manifest["audio_chunks_path"]).read_bytes()
        if digest(packed) != manifest.get("audio_chunks_sha256"):
            raise EngineError("SOURCE_MISMATCH", "Audio chunk metadata hash changed")
        try:
            supplied = [json.loads(line) for line in packed.decode("utf-8").splitlines() if line.strip()]
            by_segment = {s["id"]: s for s in segments}
            chunk_list, framing_chunks, seen, cursor = [], [], set(), 0
            for chunk in supplied:
                segment = by_segment[chunk["segment_id"]]
                a, b = chunk["start"], chunk["end"]
                if chunk["id"] in seen or not segment["start"] <= a < b <= segment["end"] or a < cursor or source[cursor:a].strip() or source[a:b] != chunk["text"] or digest(chunk["text"]) != chunk["text_sha256"]:
                    raise EngineError("SOURCE_MISMATCH", "Audio chunk ranges do not cover the script exactly")
                seen.add(chunk["id"])
                cursor = b
                number = 0 if segment["kind"] == "intro" else len(manifest["chapters"]) + 1 if segment["kind"] == "outro" else segment["chapter"]
                value = {**chunk, "chapter": number, "pause_after": chunk["pause_after_seconds"]}
                (framing_chunks if number == 0 else chunk_list).append(value)
            if source[cursor:].strip():
                raise EngineError("SOURCE_MISMATCH", "Audio chunks omit a spoken tail")
        except (KeyError, TypeError, ValueError) as exc:
            raise EngineError("SOURCE_MISMATCH", "Malformed audio chunk metadata") from exc
    return {"source": source, "raw": raw, "sha256": sha, "chapters": chapter_list, "chunks": chunk_list, "framing_chunks": framing_chunks, "embedded_intro": intro, "manifest": manifest, "output": output}


def initialize(
    root,
    novel,
    visual,
    *,
    voice="Ngọc Huyền",
    width=1920,
    height=1080,
    fps=24,
    encoder="auto",
    tts_url="http://host.docker.internal:8779/mcp",
    intro_package=None,
    model_timeout_seconds=600,
    gemini_settings=None,
    allow_partial_visuals=False,
):
    root, novel, visual = Path(root), Path(novel), Path(visual)
    if not 30 <= model_timeout_seconds <= 1800:
        raise EngineError("INPUT", "Model timeout must be between 30 and 1800 seconds")
    if (root / "config.json").exists():
        raise EngineError("PROJECT_EXISTS", "Use resume for this video project")
    loaded = load_novel(novel)
    source_bytes, sha = loaded["raw"], loaded["sha256"]
    manifest = loaded["manifest"]
    board_path = (
        visual / "output/video_manifest.json"
        if (visual / "output/video_manifest.json").exists()
        else visual / "video_manifest.json"
    )
    board = load_json(board_path)
    if board.get("source_sha256") != sha or digest((visual / "source.txt").read_bytes()) != sha:
        raise EngineError("SOURCE_MISMATCH", "Visual project must illustrate this exact audio manuscript")
    source = loaded["source"]
    from .visual_delivery import validate as validate_visual_delivery

    visual_delivery = validate_visual_delivery(board, source, allow_partial=allow_partial_visuals)
    chapter_list, chunk_list = loaded["chapters"], loaded["chunks"]
    assets = []
    for frame in board.get("frames", []):
        if not frame.get("image"):
            continue
        path = confined(visual, frame["image"])
        raw = path.read_bytes()
        if digest(raw) != frame["sha256"]:
            raise EngineError("IMAGE_CHANGED", "Visual PNG checksum differs from its manifest")
        a, b = frame.get("source_character_start"), frame.get("source_character_end")
        if not isinstance(a, int) or not isinstance(b, int) or not 0 <= a < b <= len(source):
            raise EngineError("VISUAL_OFFSETS", "Visual frames need valid narration character offsets")
        name = f"assets/{frame['sha256']}.png"
        atomic_write(root / name, raw)
        assets.append(
            {
                "shot": frame["shot"],
                "image": name,
                "sha256": frame["sha256"],
                "start": a,
                "end": b,
                "scene_id": frame.get("scene_id", ""),
                "narration": frame.get("narration", source[a:b]),
                "visual_description": frame.get("visual_focus", frame.get("shot_role", "")),
            }
        )
        if "screen_anchor_character_start" in frame:
            anchor = frame["screen_anchor_character_start"]
            weight = frame.get("screen_duration_weight", 1)
            if (type(anchor) is not int or not a <= anchor < b
                    or type(weight) not in (int, float) or not 0 < weight < float("inf")):
                raise EngineError("VISUAL_OFFSETS", "Visual screen anchor/weight must be finite and inside its source group")
            assets[-1].update(screen_anchor=anchor, screen_weight=weight)
        if "editing_cue" in frame:
            assets[-1]["editing_suggestion"] = frame["editing_cue"]
    if not assets:
        raise EngineError("NO_IMAGES", "No usable scene illustrations in the Visual project")
    from .gemini_tts import defaults

    config = {
        "visual_delivery": visual_delivery,
        "version": 1,
        "directing_policy": "audio_scene_cold_open_v2",
        "model_timeout_seconds": model_timeout_seconds,
        "voice": voice,
        "width": width,
        "height": height,
        "fps": fps,
        "encoder": encoder,
        "tts_url": tts_url,
        "source_sha256": sha,
        "novel_project": str(novel),
        "visual_project": str(visual),
        "target_pipeline_hours": 6,
        "target_story_hours": 3,
        "music_mode": "procedural_demo",
        "intro_provider": "gemini_mcp_v1",
        "gemini": {**defaults(), **(gemini_settings or {})},
        "source_test_fixture": bool(manifest.get("test_fixture") or board.get("test_fixture")),
    }
    if loaded.get("embedded_intro"):
        config["embedded_intro"] = loaded["embedded_intro"]
        config["spoken_script_owner"] = "A"
        if not (gemini_settings or {}).get("voice"):
            config["gemini"]["voice"] = loaded["embedded_intro"]["preferred_voice"]
    atomic_write(root / "source.txt", source_bytes)
    input_text = dumps(
        {"chapters": chapter_list, "chunks": chunk_list, "frames": assets, "source_sha256": sha, "framing_chunks": loaded.get("framing_chunks", [])}
    )
    config["inputs_sha256"] = digest(input_text)
    if intro_package:
        from .intro import load_package

        package = load_package(intro_package, sha, len(source))
        if loaded.get("embedded_intro") and package["hook"]["intro_script"] != loaded["embedded_intro"]["text"]:
            raise EngineError("SOURCE_MISMATCH", "Prepared intro must retain the exact A-owned script")
        if not (gemini_settings or {}).get("voice") and package.get("narration_profile", {}).get("voice"):
            config["gemini"]["voice"] = package["narration_profile"]["voice"]
        config["gemini"]["target_seconds"] = package.get("target_seconds_estimate", [30, 60])
        package_text = dumps(package)
        atomic_write(root / "intro_package.json", package_text)
        config["intro_package_sha256"] = digest(package_text)
        from .gemini_tts import import_prepared_audio

        import_prepared_audio(root, intro_package, package, config, gemini_settings)
    atomic_write(root / "inputs.json", input_text)
    atomic_write(root / "config.json", dumps(config))
    atomic_write(root / "state.json", dumps({"status": "INITIALIZED", "narration": {}, "events": []}))
    return config


def read_project(root):
    root = Path(root)
    config, inputs = load_json(root / "config.json"), load_json(root / "inputs.json")
    if config.get("inputs_sha256") and digest((root / "inputs.json").read_bytes()) != config["inputs_sha256"]:
        raise EngineError("INPUTS_CHANGED", "Pinned source mapping changed; create a new production")
    if digest((root / "source.txt").read_bytes()) != config["source_sha256"]:
        raise EngineError("SOURCE_CHANGED", "Pinned narration text changed; start a new production")
    if (
        config.get("intro_package_sha256")
        and digest((root / "intro_package.json").read_bytes()) != config["intro_package_sha256"]
    ):
        raise EngineError("INTRO_CHANGED", "Pinned intro package changed")
    for frame in inputs["frames"]:
        if digest(confined(root, frame["image"]).read_bytes()) != frame["sha256"]:
            raise EngineError("IMAGE_CHANGED", "Pinned illustration changed")
    return config, inputs, load_json(root / "state.json")
