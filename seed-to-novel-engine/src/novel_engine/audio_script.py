"""Three-part text handoff with hashes, source maps and external breath pauses."""

import re

from .config import SPOKEN_SOUND_POLICY, count_units
from .tts_normalizer import normalize
from .util import atomic_write, digest, dumps

POLICY = "audio_script_3part_v1"


def timestamp(seconds):
    seconds = max(0, round(seconds))
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def breath_chunks(text, start, segment_id, voice_role, language, boundaries=None):
    """Source-preserving ranges; prefer sentence endings near 120-250 spoken units."""
    if boundaries:
        result, cursor = [], 0
        for boundary in sorted(boundaries, key=lambda x: x["local_end"]):
            end = boundary["local_end"]
            if not cursor < end <= len(text):
                continue
            group = breath_chunks(text[cursor:end], start + cursor, segment_id, voice_role, language)
            if group:
                group[-1].update(pause_after_seconds=boundary["pause_after_seconds"] or 0.4, planned_ad_break_hook=boundary["ad_break_hook"], pause_authority=boundary.get("authority", "literary_qa_agent"))
            result.extend(group)
            cursor = end
        if cursor < len(text):
            result.extend(breath_chunks(text[cursor:], start + cursor, segment_id, voice_role, language))
        for index, chunk in enumerate(result, 1):
            chunk["id"] = f"{segment_id}_{index:04d}"
        if result:
            result[-1]["pause_after_seconds"] = max(1.2 if segment_id in ("intro", "outro") else 1.6, result[-1]["pause_after_seconds"])
        return result
    tokens = list(re.finditer(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]|[A-Za-z0-9]+|[^\s]" if language == "ja" else r"\S+", text))
    result, index = [], 0
    while index < len(tokens):
        end = min(index + 220, len(tokens))
        if end < len(tokens):
            boundaries = [k for k in range(index + 119, min(index + 250, len(tokens))) if re.search(r"[.!?…。！？][\"”’']*$", tokens[k].group())]
            if boundaries:
                end = min(boundaries, key=lambda k: abs(k - (index + 199))) + 1
        a, b = tokens[index].start(), tokens[end - 1].end()
        piece = text[a:b]
        result.append({"id": f"{segment_id}_{len(result) + 1:04d}", "segment_id": segment_id, "voice_role": voice_role, "start": start + a, "end": start + b, "text": piece, "text_sha256": digest(piece), "units": count_units(piece, language), "pause_after_seconds": 0.4})
        index = end
    if result:
        result[-1]["pause_after_seconds"] = 1.2 if segment_id in ("intro", "outro") else 1.6
    return result


def framing_boundaries(text, segment_id, framing):
    paragraphs = list(re.finditer(r"\S[\s\S]*?(?=\n\s*\n|\Z)", text.rstrip()))
    return [{"local_end": paragraphs[p["after_paragraph"] - 1].end(),
             "pause_after_seconds": p["seconds"], "ad_break_hook": False,
             "authority": "script_review_agent"}
            for p in (framing or {}).get("pauses", [])
            if p["segment_id"] == segment_id and 0 < p["after_paragraph"] <= len(paragraphs)]


def build_script(config, entries, source_text, framing):
    """Render the exact delivery bytes and layout without writing or judging prose."""
    ready = bool(framing and len(entries) == config["total_chapters"])
    segments, chapters, mappings = [], [], []
    raw_cursor = 0
    language = config["language"]
    rate = config["narration_rate"]
    if ready:
        segments.append({"id": "intro", "kind": "intro", "voice_role": "intro", "preferred_voice": config.get("channel_profile", {}).get("intro_voice", "Leda"), "audio_text_path": "audio/00_intro.txt", "text": normalize(framing["intro"]["hook_text"].strip(), language)})
    for entry in entries:
        n, title, raw = entry["chapter"], " ".join(entry["title"].split()).rstrip(".!?。！？"), entry["text"]
        label = {"vi": "Chương", "en": "Chapter", "de": "Kapitel", "ko": "장", "ja": "章"}[language]
        heading = f"제{n}장. {title}." if language == "ko" else f"第{n}章。{title}。" if language == "ja" else f"{label} {n}. {title}."
        heading = normalize(heading, language)
        paragraphs, local = [], len(heading) + 2
        for match in re.finditer(r"\S[\s\S]*?(?=\n\s*\n|\Z)", raw.rstrip()):
            spoken = normalize(match.group(), language).strip()
            if not spoken:
                continue
            paragraphs.append(spoken)
            mappings.append({"segment_id": f"chapter_{n:02d}", "source_start": raw_cursor + match.start(), "source_end": raw_cursor + match.end(), "local_audio_start": local, "local_audio_end": local + len(spoken), "source_sha256": digest(match.group()), "spoken_sha256": digest(spoken), "transform": "verbatim" if spoken == match.group() else "tts_normalization_v1"})
            local += len(spoken) + 2
        text = heading + "\n\n" + "\n\n".join(paragraphs)
        segment = {"id": f"chapter_{n:02d}", "kind": "chapter", "chapter": n, "title": entry["title"], "voice_role": "main", "audio_text_path": f"audio/chapters/chapter_{n:02d}.txt", "text": text}
        boundaries = []
        for span in entry.get("beat_spans", []):
            if not span.get("pause_after_seconds") and not span.get("ad_break_hook"):
                continue
            matches = [m for m in mappings if m["segment_id"] == segment["id"] and m["source_end"] == raw_cursor + span["source_end"]]
            if matches:
                boundaries.append({"local_end": matches[-1]["local_audio_end"], "pause_after_seconds": span["pause_after_seconds"], "ad_break_hook": span["ad_break_hook"], "beat_index": span["beat_index"]})
        segment["boundaries"] = boundaries
        segments.append(segment)
        chapters.append({"chapter": n, "title": entry["title"], "spoken_heading": heading, "source_path": f"chapters/chapter_{n:02d}.txt", "source_sha256": digest(raw), "audio_text_path": segment["audio_text_path"], "audio_text_sha256": digest(text + "\n"), "units": count_units(text, language), "estimated_minutes": count_units(text, language) / rate})
        raw_cursor += len(raw.rstrip()) + 2
    if ready:
        segments.append({"id": "outro", "kind": "outro", "voice_role": "outro", "audio_text_path": "audio/99_outro.txt", "text": normalize(framing["outro"]["outro_text"].strip(), language)})
    full, chunks, ordered, segment_files = "", [], [], {}
    seconds, midrolls, last_midroll = 0.0, [], 0.0
    for segment in segments:
        text = segment.pop("text")
        boundaries = segment.pop("boundaries", [])
        if segment["kind"] != "chapter":
            boundaries = framing_boundaries(text, segment["id"], framing)
        if full:
            full += "\n\n"
        start = len(full)
        full += text
        segment_files[segment["audio_text_path"]] = text + "\n"
        units = count_units(text, language)
        segment.update(start=start, end=len(full), audio_text_sha256=digest(text + "\n"), units=units, estimated_seconds=units * 60 / rate, estimated_start_seconds=seconds, pause_after_seconds=1.2 if segment["kind"] != "chapter" else 1.6)
        for mapping in mappings:
            if mapping["segment_id"] == segment["id"]:
                mapping["audio_start"] = start + mapping.pop("local_audio_start")
                mapping["audio_end"] = start + mapping.pop("local_audio_end")
        grouped = breath_chunks(text, start, segment["id"], segment["voice_role"], language, boundaries)
        if grouped:
            segment["pause_after_seconds"] = grouped[-1]["pause_after_seconds"]
        for chunk in grouped:
            chunk["estimated_start_seconds"] = seconds
            chunk["estimated_seconds"] = chunk["units"] * 60 / rate
            seconds += chunk["estimated_seconds"] + chunk["pause_after_seconds"]
            natural_hook = chunk.get("planned_ad_break_hook") or chunk is grouped[-1]
            if segment["kind"] == "chapter" and ((natural_hook and seconds - last_midroll >= 480) or seconds - last_midroll >= 720):
                midrolls.append({"timestamp": timestamp(seconds), "estimated_seconds": seconds, "source_offset": chunk["end"], "boundary": "planned_beat_hook" if chunk.get("planned_ad_break_hook") else "chapter" if chunk is grouped[-1] else "breath_chunk_needs_story_review", "requires_editor_review": True})
                last_midroll = seconds
        chunks.extend(grouped)
        ordered.append(segment)
    full += "\n" if full else ""
    chunks_text = "".join(dumps(x).strip().replace("\n", "") + "\n" for x in chunks)
    if midrolls and seconds - midrolls[-1]["estimated_seconds"] < 60:
        midrolls.pop()
    for chapter in chapters:
        part = next(x for x in ordered if x.get("chapter") == chapter["chapter"])
        chapter.update(start=part["start"], end=part["end"], estimated_start_seconds=part["estimated_start_seconds"])
    spoken_sounds = config.get("spoken_sound_policy") == SPOKEN_SOUND_POLICY
    manifest = {
        "version": "3.1", "policy": POLICY, "language": language, "complete": ready,
        "body_complete": len(entries) == config["total_chapters"], "script_complete": ready,
        "framing_status": "ready" if ready else "pending",
        "narration_mode": "single_narrator" if spoken_sounds else "single_narrator_with_intro_voice",
        "effects_required": False, "tts_generated": False, "timing_policy": "estimate_only",
        "narration_rate": rate, "rate_status": config["rate_status"], "estimated_seconds": seconds,
        "source_manuscript_sha256": digest(source_text), "audio_text_sha256": digest(full),
        "chapters": chapters, "framing_segments": [x for x in ordered if x["kind"] != "chapter"], "segments": ordered,
        "audio_chunks_path": "audio/audio_chunks.jsonl", "audio_chunks_sha256": digest(chunks_text),
        "recommended_midroll_timestamps": midrolls,
        "framing_generation": {"identity": framing["identity"], "source_scope": framing["source_scope"]} if ready else None,
    }
    packaging = {
        "status": "ready" if ready else "pending", "source_manuscript_sha256": digest(source_text),
        "titles": framing["intro"]["titles"] if ready else [],
        "thumbnail_texts": framing["intro"]["thumbnail_texts"] if ready else [],
        "pinned_comment": framing["outro"]["pinned_comment"] if ready else "",
        "suitability_notes": framing["intro"]["suitability_notes"] if ready else [],
        "chapters": [{"title": x.get("title", x["kind"]), "timestamp": timestamp(x["estimated_start_seconds"])} for x in ordered],
        "description": "\n".join(timestamp(x["estimated_start_seconds"]) + " " + x.get("title", x["kind"]) for x in ordered),
        "timestamps_are_estimates": True, "requires_actual_audio_alignment": True,
        "monetization_guaranteed": False,
    }
    voice_guide = (
        "Read every segment and any sound words in the text with the configured single narration voice. "
        "C uses Ngọc Huyền for Vietnamese narration. Sound words are ordinary spoken text. "
        if spoken_sounds
        else "Intro defaults to Leda. "
    )
    files = {
        **segment_files,
        "audio_manifest.json": dumps(manifest), "youtube_packaging.json": dumps(packaging),
        "audio/audio_chunks.jsonl": chunks_text,
        "audio/source_map.json": dumps({"source_sha256": digest(source_text), "audio_sha256": digest(full), "mappings": mappings}),
        "full_novel.txt": source_text,
        "narration_guide.md": "# Audio script\n\nRead segments in manifest order once: intro, chapters, outro. A owns all spoken text; C must not add a second introduction. " + voice_guide + "Pause durations are external metadata, not SSML or spoken text. All timings and midroll boundaries are estimates awaiting actual audio and editorial alignment. No monetization guarantee. Raw chapter prose and canon remain unchanged.\n",
    }
    metadata = {"audio_policy": POLICY, "source_manuscript_sha256": digest(source_text), "source_units": count_units(source_text, language), "audio_manifest_sha256": digest(files["audio_manifest.json"]), "narration_guide_sha256": digest(files["narration_guide.md"]), "script_complete": ready, "framing_status": manifest["framing_status"], "auxiliary_sha256": {name: digest(files[name]) for name in ("youtube_packaging.json", "audio/audio_chunks.jsonl", "audio/source_map.json")}}
    return full, metadata, files


def export_script(root, config, entries, source_text, framing):
    root.mkdir(parents=True, exist_ok=True)
    full, metadata, files = build_script(config, entries, source_text, framing)
    for name, value in files.items():
        atomic_write(root / name, value)
    return full, metadata


def extra_current(root, manifest, metadata):
    for segment in manifest.get("framing_segments", []):
        if digest((root / segment["audio_text_path"]).read_bytes()) != segment["audio_text_sha256"]:
            return False
    return all(digest((root / name).read_bytes()) == sha for name, sha in metadata.get("auxiliary_sha256", {}).items()) and manifest.get("script_complete") == metadata.get("script_complete")


def load_framing_for_export(root):
    # Store owns source binding and checksum validation, rather than trusting loose
    # audio/00_intro.txt files left by an earlier edition.
    from .framing import current_framing
    from .storage import Store

    return current_framing(Store(root.parent))
