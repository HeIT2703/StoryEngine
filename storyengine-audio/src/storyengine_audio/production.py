"""Run StoryEngine Audio from a pinned A handoff to audio tracks for Plugin D."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import os
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import soundfile as sf
from filelock import FileLock

from . import music_palette, music_review, narration_score
from .assets import atomic_json, sha256
from .chill_bed import (
    BRIGHT_BED_PROMPT,
    ORIGINAL_BED_PROMPT,
    PIANO_DIRECTION,
    PIANO_POLICY,
    apply_opening,
    direction_request,
    schedule_bed,
)
from .directing import (
    ARC_PROMPT,
    ARC_SCHEMA,
    SCENE_DIRECTION,
    WINDOW_PROMPT,
    WINDOW_SCHEMA,
    combine,
    sections,
    validate_direction,
)
from .docker_agent import ROUTE, run_agent
from .narration import plan_chunks, synthesize
from .soundtrack import chapter_marks, render, schedule
from .subtitles import export


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def pin(path: Path, data: bytes) -> None:
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Pinned artifact differs: {path}")
        return
    fd, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def snapshot(a_output: Path, project: Path) -> tuple[Path, dict, dict]:
    folder = project / "source"
    folder.mkdir(exist_ok=True)
    source = (a_output / "full_novel_audio.txt").read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    manifest_bytes = (a_output / "audio_manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    if not manifest.get("script_complete") or manifest["audio_text_sha256"] != digest:
        raise ValueError("Plugin A audio manifest is incomplete or does not match its source text")
    text = source.decode("utf-8")
    previous = 0
    for item in manifest["segments"]:
        start, end = item["start"], item["end"]
        if not previous <= start < end <= len(text) or text[previous:start].strip():
            raise ValueError("Plugin A segment offsets do not cover the source revision")
        if "audio_text_sha256" in item and item["audio_text_sha256"] != hashlib.sha256(
            (text[start:end] + "\n").encode("utf-8")
        ).hexdigest():
            raise ValueError(f"Plugin A segment hash differs for {item['id']}")
        previous = end
    if previous == 0 or text[previous:].strip():
        raise ValueError("Plugin A segment offsets leave uncovered text")
    source_path = folder / "full_novel_audio.txt"
    pin(source_path, source)
    pin(folder / "audio_manifest.json", manifest_bytes)
    revision = {
        "audio_text_sha256": digest, "manifest_sha256": sha256(folder / "audio_manifest.json"),
    }
    handoff = a_output / "visual_handoff.json"
    if handoff.is_file():
        data = load(handoff)
        if data.get("source_sha256") != digest:
            raise ValueError("Plugin A visual handoff points to a different source")
        revision["source_revision"] = data.get("source_revision")
    pin(folder / "revision.json", json.dumps(revision, sort_keys=True).encode())
    outline = a_output / "story_overview.md"
    if outline.is_file():
        pin(folder / "outline.md", outline.read_bytes())
    return source_path, manifest, revision


def verify_visual_source(project: Path, revision: dict) -> None:
    state = load(project / "state.json")["data"]
    handoff = load(project / "novel_source.json")
    digest = revision["audio_text_sha256"]
    if state["phase"] not in ("COMPLETED", "COMPLETED_UNREVIEWED"):
        raise ValueError("Plugin B has not completed the specified project")
    if (
        handoff.get("source_sha256") != digest
        or handoff.get("source_revision") != revision.get("source_revision")
        or sha256(project / "source.txt") != digest
    ):
        raise ValueError("Plugin B and C do not refer to the same source revision")


def direct(args, source, manifest, project, scene_direction=False):
    code = hashlib.sha256(str(project).encode()).hexdigest()[:12]
    task_root = project / "codex"
    windows = sections(source, manifest["segments"])
    if not windows:
        raise ValueError("No spoken sections in the source")
    outline = project / "source/outline.md"
    excerpt = [
        {"segment": w["segment"], "kind": w["kind"],
         "opening": [s["text"] for s in w["sentences"][:2]],
         "ending": [s["text"] for s in w["sentences"][-2:]]}
        for w in windows
    ]
    env_file = args.launcher / "proxypal.env"
    arc = run_agent(
        task_root / "arc", args.workspace, env_file, ARC_PROMPT,
        {"outline": outline.read_text(encoding="utf-8") if outline.is_file() else "",
         "source_samples": excerpt},
        ARC_SCHEMA, f"storyengine-audio-{code}-arc",
    )
    directions = []
    carry = ""
    for index, section in enumerate(windows):
        number = f"{index + 1:04d}"
        print(f"[plan] window {index + 1}/{len(windows)} {section['segment']}", flush=True)
        following = windows[index + 1]["sentences"][:2] if index + 1 < len(windows) else []
        result = run_agent(
            task_root / f"window-{number}", args.workspace, env_file,
            WINDOW_PROMPT + SCENE_DIRECTION if scene_direction else WINDOW_PROMPT,
            {"arc": arc, "previous_context": carry, "following_excerpt": following,
             "first": index == 0, **section},
            WINDOW_SCHEMA, f"storyengine-audio-{code}-{number}",
            validate=lambda value, s=section, first=index == 0: (
                validate_direction(s, value, first=first)
            ),
        )
        directions.append(result)
        if result["music"]:
            last = result["music"][-1]
            carry = f"{result['summary']}\nHoldover: {last['action']} / {last['theme']}"
        else:
            carry = f"{result['summary']}\n{carry.rpartition('Holdover:')[2].strip()}"
    text, cues = combine(source, windows, directions)
    pin(project / "tts_render.txt", text.encode("utf-8"))
    pin(project / "direction.json", json.dumps({"arc": arc, "cues": cues},
        ensure_ascii=False, indent=2).encode("utf-8"))
    return text, arc, cues


def run_tts(args, source: Path, rendered: str, project: Path) -> Path:
    voice = project / "voice"
    voice.mkdir(exist_ok=True)
    delivery = voice / "audio"
    plan = {
        "source_sha256": sha256(source), "render_sha256": sha256(project / "tts_render.txt"),
        "chunks": plan_chunks(rendered, args.chunking), "chunking": args.chunking,
        "protected_terms": args.protect,
    }
    if delivery.exists():
        saved = load(voice / "tts_plan.json")
        timing = load(delivery / "subtitle_timing.json")
        if (
            any(saved.get(key) != val for key, val in plan.items())
            or timing["source_sha256"] != plan["source_sha256"]
            or timing["narration_sha256"] != sha256(delivery / "narration.wav")
            or timing["srt_sha256"] != sha256(delivery / "narration.srt")
        ):
            raise ValueError("Existing speech delivery failed validation")
        return delivery

    def tts(action):
        result = subprocess.run(
            [str(args.tts_launcher), action], capture_output=True,
            text=True, encoding="utf-8", check=True,
        )
        return json.loads(result.stdout)

    existing = tts("status")
    started = None
    try:
        if not existing.get("running"):
            started = tts("start")
        status = started or existing
        if not status.get("ready"):
            raise RuntimeError("Ngọc Huyền Best MCP is not ready")
        port = int(status["endpoint"].split(":")[-1].split("/")[0])
        print(f"[tts] {len(plan['chunks'])} ordered clips", flush=True)
        tracks = asyncio.run(synthesize(plan, voice, port))
        export(source, tracks, delivery, args.protect)
        return delivery
    finally:
        if started and started.get("instance_id"):
            status = tts("status")
            if (status.get("instance_id") == started["instance_id"]
                    and not status.get("busy") and not status.get("waiting_requests")):
                tts("end")


def reuse_speech(previous: Path, revision: dict):
    state = load(previous / "status.json")
    if state["phase"] != "completed" or state["revision"] != revision:
        raise ValueError("Remix requires a completed C project of the same source revision")
    speech = previous / "voice/audio"
    timing = load(speech / "subtitle_timing.json")
    if (
        timing["source_sha256"] != revision["audio_text_sha256"]
        or timing["narration_sha256"] != sha256(speech / "narration.wav")
        or timing["srt_sha256"] != sha256(speech / "narration.srt")
    ):
        raise ValueError("Remix narration or SRT does not match its saved timing")
    old_timeline = load(previous / "delivery/timeline.json")
    if any(old_timeline.get(key) != value for key, value in revision.items()):
        raise ValueError("Remix audio delivery does not match the approved source revision")
    if any(old_timeline[key] != timing[key] for key in ("sample_rate", "sample_count")):
        raise ValueError("Remix audio delivery does not match the narration timeline")
    return speech, timing


def score_context(a_output: Path, project: Path) -> dict:
    pinned = project / "source" / "score_context.json"
    if pinned.is_file():
        return load(pinned)
    config = a_output.parent / "project_config.json"
    hierarchy = config.is_file() and a_output.name.casefold() == "output"
    genres = load(config).get("base_genres", []) if hierarchy else []
    genres = [value for value in genres if isinstance(value, str)] if isinstance(genres, list) else []
    outline = a_output / "plan_preview.md"
    context = {
        "declared_genres": genres,
        "chapter_synopses": outline.read_text(encoding="utf-8")[:8500] if outline.is_file() else "",
    }
    atomic_json(pinned, context)
    return context


def preview(destination: Path, score: dict, rate: int, speech_paths: dict):
    rows = []
    for cue in score["sections"]:
        reason = html.escape(cue["reason"])
        asset = next((item for item in score["assets"] if item["id"] == cue.get("asset")), None)
        prompt = html.escape(asset["prompt"] if asset else "")
        rows.append(
            f'<details><summary><button data-time="{cue["start"] / rate:.3f}">'
            f'{cue["start"] / rate:.1f}s</button> {html.escape(cue["mood"])}</summary>'
            f'<p>{html.escape(cue["source_text"])}</p><p>{reason}</p><p>{prompt}</p></details>'
        )
    narration = html.escape(speech_paths["narration"], quote=True)
    subtitles = html.escape(speech_paths["subtitles"], quote=True)
    review_link = (' · <a href="music-review.html">Duyệt nhạc cùng giọng đọc</a>'
                   if (destination / "music-review.html").is_file() else "")
    (destination / "preview.html").write_text(f"""<!doctype html>
<html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>StoryEngine Audio</title><style>
body{{background:#171b22;color:#eaf0f4;font:16px/1.55 system-ui;
margin:2rem auto;max-width:min(860px,92vw)}}
audio{{width:100%}} details{{padding:.5rem;border-bottom:1px solid #48515b}} a{{color:#a7dbff}}
</style><h1>Nghe bản phối StoryEngine</h1>
<audio controls preload="metadata" src="master.wav"></audio>
<p><a href="{narration}">Lời đọc gốc</a> · <a href="music.wav">Nhạc nền</a> ·
<a href="{subtitles}">Phụ đề</a> · <a href="timeline.json">Timeline</a>{review_link}</p>
""" + "".join(rows) + """
<script>for(const b of document.querySelectorAll("[data-time]"))b.onclick=e=>{
e.preventDefault();const a=document.querySelector("audio");
a.currentTime=Number(b.dataset.time);a.play();
}</script></html>""", encoding="utf-8")


def run(args):
    project = args.project.resolve()
    project.mkdir(parents=True, exist_ok=True)
    with FileLock(project / "production.lock", timeout=0):
        state = {}
        started = time.monotonic()
        stage_started = started
        stage_durations = {}

        def step(phase, **values):
            nonlocal stage_started
            now = time.monotonic()
            if state.get("phase"):
                stage_durations[state["phase"]] = round(now - stage_started, 3)
            stage_started = now
            state.update(phase=phase, **values,
                         updated_utc=datetime.now(UTC).isoformat(),
                         stage_seconds=stage_durations)
            atomic_json(project / "status.json", state)
            with (project / "progress.jsonl").open("a", encoding="utf-8") as events:
                events.write(json.dumps(state, ensure_ascii=False) + "\n")
            print(f"[{phase}]", flush=True)

        try:
            step("source")
            source_path, manifest, revision = snapshot(args.a_output, project)
            if args.b_project is not None:
                verify_visual_source(args.b_project, revision)
            source = source_path.read_bytes().decode("utf-8")
            previous = getattr(args, "remix_from", None)
            segments = manifest["segments"]
            legacy = any((project / name).exists()
                         for name in ("scene-direction-v2", "codex/arc/request.json"))
            policy = music_palette.POLICY
            for version in (1, 2, 3):
                if (project / f"bed-direction-v{version}").is_file():
                    policy = f"chill_bed_v{version}"
                    break
            if (project / "bed-direction-v4").is_file():
                policy = narration_score.POLICY
            piano_book = policy == music_palette.POLICY
            if previous and legacy:
                raise ValueError("Choose a new output folder for the remix")
            if not legacy:
                if previous and (previous == project or previous.is_relative_to(project)):
                    raise ValueError("Remix source must be outside the new output folder")
                marker = "bed-direction-" + policy.rsplit("_", 1)[-1]
                pin(project / marker, json.dumps(
                    {"remix_from": str(previous) if previous else None}
                ).encode("utf-8"))
            if previous:
                step("reuse_speech", revision=revision)
                speech, timing = reuse_speech(previous, revision)
            step("direction", revision=revision, route=ROUTE)
            if legacy:
                scene_direction = (project / "scene-direction-v2").is_file()
                text, arc, cues = direct(args, source, manifest, project, scene_direction)
            else:
                outline = project / "source/outline.md"
                outline_text = outline.read_text(encoding="utf-8") if outline.exists() else ""
                if piano_book or policy == narration_score.POLICY:
                    payload, schema, anchors = narration_score.request(
                        source, segments, outline_text, score_context(args.a_output, project),
                        remix=previous is not None, piano_book=piano_book,
                    )
                    prompt = music_palette.DIRECTOR if piano_book else narration_score.DIRECTOR_PROMPT
                else:
                    payload, schema = direction_request(
                        source, segments, outline_text, remix=previous is not None,
                        bright=policy != "chill_bed_v1",
                    )
                    prompt = ORIGINAL_BED_PROMPT if policy == "chill_bed_v1" else BRIGHT_BED_PROMPT
                    if policy == PIANO_POLICY:
                        prompt += PIANO_DIRECTION
                code = hashlib.sha256(str(project).encode()).hexdigest()[:12]
                direction = run_agent(
                    project / "codex/bed", args.workspace, args.launcher / "proxypal.env",
                    prompt, payload, schema, f"storyengine-audio-{code}-bed",
                )
                text, rejected = apply_opening(source, payload["opening"], direction["opening_edits"])
                atomic_json(project / "direction.json", {**direction, "rejected_opening_edits": rejected})
                if not previous:
                    pin(project / "tts_render.txt", text.encode("utf-8"))
            if not previous:
                step("speech")
                speech = run_tts(args, source_path, text, project)
                timing = load(speech / "subtitle_timing.json")
            if legacy:
                score = schedule(cues, timing, arc["palette"], scene_direction=scene_direction)
            elif piano_book or policy == narration_score.POLICY:
                score = narration_score.schedule(
                    source, segments, timing, direction, anchors, piano_book=piano_book,
                )
            else:
                score = schedule_bed(source, segments, timing, direction, policy=policy)
            score_path = project / "score_plan.json"
            pin(score_path, json.dumps(score, ensure_ascii=False, indent=2).encode("utf-8"))
            assets = project / "music_assets"
            step("music", assets=len(score["assets"]))
            if score["assets"]:
                subprocess.run([
                    str(args.medium_python), "-X", "utf8", "-m", "storyengine_audio.medium",
                    "--runtime", str(args.medium_runtime), "--plan", str(score_path),
                    "--output", str(assets),
                ], check=True)
            step("mix")
            delivery = project / "delivery"
            speech_paths = {
                key: Path(os.path.relpath(speech / name, delivery)).as_posix()
                for key, name in (("narration", "narration.wav"), ("subtitles", "narration.srt"),
                                  ("source_timing", "subtitle_timing.json"))
            }
            if delivery.exists():
                previous = load(delivery / "timeline.json")
                if previous["score_plan_sha256"] != sha256(score_path) or any(
                    checksum != sha256(delivery / name)
                    for name, checksum in previous["delivery_sha256"].items()
                ):
                    raise ValueError("Existing music/master hashes do not match this score")
            else:
                with tempfile.TemporaryDirectory(prefix=".mix-", dir=project) as scratch:
                    stage = Path(scratch) / "result"
                    stage.mkdir()
                    metrics = render(speech / "narration.wav", assets, score, stage)
                    if any(sf.info(stage / f"{track}.wav").frames != timing["sample_count"]
                           for track in ("music", "master")):
                        raise ValueError("Master and narration do not share a sample timeline")
                    if piano_book:
                        music_review.export(speech / "narration.wav", timing, score, assets, stage)
                    atomic_json(stage / "timeline.json", {
                        **revision, "score_plan_sha256": sha256(score_path),
                        **({"score_policy": score["policy"], "score_palette": score["palette"]}
                           if "palette" in score else {}),
                        "sample_rate": timing["sample_rate"],
                        "sample_count": timing["sample_count"], "mix": metrics,
                        "music": score["sections"],
                        "chapters": chapter_marks(segments, timing),
                        **speech_paths,
                        "delivery_sha256": {name: sha256(stage / name)
                                            for name in ("music.wav", "master.wav")},
                        **({"music_review": "music-review.html",
                            "music_listening_status": "pending"} if piano_book else {}),
                    })
                    preview(stage, score, timing["sample_rate"], speech_paths)
                    stage.rename(delivery)
            step("completed", elapsed_seconds=round(time.monotonic() - started, 3),
                 duration_seconds=timing["sample_count"] / timing["sample_rate"],
                 subtitle_cues=len(timing["cues"]), delivery=str(delivery))
        except BaseException as exc:
            step("failed", failed_stage=state.get("phase"), error=str(exc))
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("workspace", "a-output", "project", "launcher", "tts-launcher",
                "medium-python", "medium-runtime"):
        parser.add_argument(f"--{key}", required=True, type=lambda path: Path(path).resolve())
    parser.add_argument("--b-project", type=Path)
    parser.add_argument("--remix-from", type=lambda path: Path(path).resolve())
    parser.add_argument("--chunking", choices=("short", "sentence"), default="short")
    parser.add_argument("--protect", action="append", default=[])
    args = parser.parse_args()
    try:
        if not args.workspace.is_dir():
            raise ValueError("The specified workspace does not exist")
        if (args.project.is_relative_to(args.a_output)
                or args.a_output.is_relative_to(args.project)
                or args.project == args.workspace):
            raise ValueError("Choose a C output folder outside Plugin A's export")
        run(args)
    except (ExceptionGroup, KeyError, OSError, RuntimeError, ValueError,
            subprocess.CalledProcessError) as exc:
        parser.exit(1, f"StoryEngine Audio failed: {exc}\n")


if __name__ == "__main__":
    main()
