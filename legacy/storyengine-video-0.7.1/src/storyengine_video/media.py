"""Bounded FFmpeg jobs, fixed command construction and resumable clip cache."""

from __future__ import annotations

import json
import math
import os
import random
import shutil
import subprocess
import time
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .source import confined
from .util import EngineError, atomic_write, digest, dumps, file_digest, load_json, utc_now


def binary(name):
    value = os.environ.get(f"STORYENGINE_{name.upper()}") or shutil.which(name)
    if not value:
        raise EngineError("MEDIA_TOOL_MISSING", f"Install {name} or set STORYENGINE_{name.upper()}")
    return value


def run(root, args, tag):
    start = time.monotonic()
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    result = subprocess.run(
        [binary("ffmpeg"), "-hide_banner", "-nostdin", "-y", *map(str, args)],
        capture_output=True,
        creationflags=flags,
        timeout=24 * 3600,
    )
    atomic_write(Path(root) / f"logs/{tag}.log", result.stderr)
    if result.returncode:
        raise EngineError("FFMPEG_FAILED", f"FFmpeg failed; inspect logs/{tag}.log")
    return round(time.monotonic() - start, 3)


def probe(root, name):
    result = subprocess.run(
        [
            binary("ffprobe"),
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(confined(root, name)),
        ],
        capture_output=True,
        timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode:
        raise EngineError("INVALID_MEDIA", "Cannot inspect media file")
    return json.loads(result.stdout)


def duration(root, name):
    return float(probe(root, name)["format"]["duration"])


def decode(root, source, target):
    path = confined(root, target)
    path.parent.mkdir(parents=True, exist_ok=True)
    run(
        root,
        ["-i", confined(root, source), "-ar", 48000, "-ac", 1, "-c:a", "pcm_s16le", path],
        "decode-" + digest(target)[:16],
    )
    with wave.open(str(path), "rb") as stream:
        return {
            "samples": stream.getnframes(),
            "sample_rate": stream.getframerate(),
            "duration": stream.getnframes() / stream.getframerate(),
            "path": target,
        }


def join(root, parts, target):
    """Stream PCM, adding only external pauses; memory is independent of story length."""
    dest = confined(root, target)
    dest.parent.mkdir(parents=True, exist_ok=True)
    samples = 0
    with wave.open(str(dest), "wb") as output:
        output.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        for part in parts:
            part_samples = 0
            desired = part.get("target_samples")
            with wave.open(str(confined(root, part["path"])), "rb") as source:
                if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 48000):
                    raise EngineError("PCM_FORMAT", "Narration WAV must be mono, 16-bit, 48 kHz")
                while data := source.readframes(48000):
                    if desired is not None:
                        data = data[: max(0, desired - part_samples) * 2]
                    output.writeframesraw(data)
                    samples += len(data) // 2
                    part_samples += len(data) // 2
                    if desired is not None and part_samples >= desired:
                        break
            if desired is not None and desired > part_samples:
                padding = desired - part_samples
                while padding:
                    count = min(48000, padding)
                    output.writeframesraw(b"\0\0" * count)
                    samples += count
                    padding -= count
            gap = round(float(part.get("gap", 0)) * 48000)
            if not 0 <= gap <= 480000:
                raise EngineError("GAP_RANGE", "External pause must be between zero and ten seconds")
            output.writeframesraw(b"\0\0" * gap)
            samples += gap
    return {"path": target, "samples": samples, "duration": samples / 48000}


MOODS = {
    "calm": (174, 261, 348),
    "warm": (196, 294, 392),
    "mystery": (146, 207, 293),
    "tension": (138, 146, 220),
    "sorrow": (155, 233, 310),
    "wonder": (220, 330, 440),
    "resolve": (196, 293, 392),
}


def synth(root, kind):
    path = f"cache/sound/{kind}.wav"
    if confined(root, path).exists():
        return path
    confined(root, path).parent.mkdir(parents=True, exist_ok=True)
    if kind in MOODS:
        a, b, c = MOODS[kind]
        expression = (
            f"0.12*(sin(2*PI*{a}*t)+0.6*sin(2*PI*{b}*t)+0.3*sin(2*PI*{c}*t))*(0.8+0.2*sin(2*PI*0.15*t))"
        )
        source, length = f"aevalsrc={expression}:s=48000", 12
        filters = "lowpass=f=1500,afade=t=in:d=1,afade=t=out:st=11:d=1"
    else:
        length = 3 if kind in ("rain", "wind", "fire") else 1.8
        source = "anoisesrc=color=pink:sample_rate=48000:seed=76"
        filters = {
            "rain": "highpass=f=900,lowpass=f=6500",
            "wind": "lowpass=f=700",
            "fire": "highpass=f=300,lowpass=f=2200",
            "thunder": "lowpass=f=120",
            "whoosh": "highpass=f=250,lowpass=f=3500",
            "chime": "bandpass=f=2200:width_type=h:w=35",
        }[kind]
        filters += f",afade=t=in:d=0.08,afade=t=out:st={length / 2}:d={length / 2}"
    run(
        root,
        [
            "-f",
            "lavfi",
            "-i",
            source,
            "-t",
            length,
            "-af",
            filters,
            "-ac",
            1,
            "-c:a",
            "pcm_s16le",
            confined(root, path),
        ],
        "synth-" + kind,
    )
    return path


def concat_file(root, paths, target, copy=False):
    # All generated paths are project-relative; quote FFmpeg concat syntax separately.
    listing = f"cache/concat-{digest(dumps(paths))[:16]}.txt"

    def quoted(value):
        return str(confined(root, value)).replace("\\", "/").replace("'", "'\\''")

    atomic_write(confined(root, listing), "".join(f"file '{quoted(p)}'\n" for p in paths))
    args = ["-f", "concat", "-safe", "0", "-i", confined(root, listing)]
    args += ["-c", "copy"] if copy else ["-c:a", "pcm_s16le", "-ar", 48000, "-ac", 1]
    run(root, [*args, confined(root, target)], "concat-" + digest(target)[:12])


def mix(root, spec):
    blocks, sounds = spec["blocks"], spec.get("sounds", [])
    total = duration(root, spec["audio"])
    library = (
        load_json(Path(root) / "sound_library.json") if (Path(root) / "sound_library.json").exists() else {}
    )
    identity = digest(
        dumps(
            {
                "spec": spec,
                "source": file_digest(confined(root, spec["audio"])),
                "library": library,
                "recipe": 2,
            }
        )
    )
    receipt = Path(root) / f"cache/mix-{identity}.json"
    if receipt.exists() and confined(root, spec["target"]).exists():
        saved = load_json(receipt)
        if file_digest(confined(root, spec["target"])) == saved["sha256"]:
            return {**saved["result"], "cache_hit": True}
    beds = []
    for index, block in enumerate(blocks):
        mood = block["mood"]
        item = library.get(mood)
        src = item["path"] if item else synth(root, mood)
        if item and file_digest(confined(root, src)) != item["sha256"]:
            raise EngineError("LIBRARY_CHANGED", "Registered soundtrack changed")
        seconds = float(block["duration"])
        if not 0 < seconds <= total + 0.1 or not -42 <= float(block["music_db"]) <= -20:
            raise EngineError("MIX_RANGE", "Invalid music block duration or level")
        output = f"cache/bed/{digest(dumps(block) + src)[:24]}.wav"
        confined(root, output).parent.mkdir(parents=True, exist_ok=True)
        run(
            root,
            [
                "-stream_loop",
                "-1",
                "-i",
                confined(root, src),
                "-t",
                seconds,
                "-af",
                f"volume={block['music_db']}dB,afade=t=in:d=0.7,afade=t=out:st={max(0, seconds - 0.7)}:d=0.7",
                "-ar",
                48000,
                "-ac",
                1,
                "-c:a",
                "pcm_s16le",
                confined(root, output),
            ],
            f"bed-{index}",
        )
        beds.append(output)
    if abs(sum(float(b["duration"]) for b in blocks) - total) > 0.08:
        raise EngineError("MIX_COVERAGE", "Music blocks must cover the measured narration duration")
    concat_file(root, beds, "cache/bed.wav")
    background = "cache/bed.wav"
    for batch in range(0, len(sounds), 16):
        args, filters, labels = ["-i", confined(root, background)], [], ["[0:a]"]
        for j, cue in enumerate(sounds[batch : batch + 16], 1):
            if cue["kind"] == "none":
                continue
            if not 0 <= cue["time"] < total or not -36 <= cue["gain_db"] <= -10:
                raise EngineError("MIX_RANGE", "Invalid sound cue")
            src = synth(root, cue["kind"])
            args += ["-i", confined(root, src)]
            stream = len(labels)
            filters.append(
                f"[{stream}:a]volume={cue['gain_db']}dB,adelay={round(cue['time'] * 1000)}:all=1[s{j}]"
            )
            labels.append(f"[s{j}]")
        filters.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0:duration=first[bed]")
        output = f"cache/bed-sfx-{batch}.wav"
        run(
            root,
            [
                *args,
                "-filter_complex",
                ";".join(filters),
                "-map",
                "[bed]",
                "-c:a",
                "pcm_s16le",
                confined(root, output),
            ],
            f"sfx-{batch}",
        )
        background = output
    target = spec["target"]
    confined(root, target).parent.mkdir(parents=True, exist_ok=True)
    base_graph = (
        "[0:a]asplit=2[voice][control];[1:a][control]sidechaincompress=threshold=0.018:ratio=6:"
        "attack=15:release=350[duck];[voice][duck]amix=inputs=2:normalize=0:duration=first,"
    )
    normalization = "loudnorm=I=-16:TP=-1.5:LRA=9"
    inputs = ["-i", confined(root, spec["audio"]), "-i", confined(root, background)]
    run(
        root,
        [
            *inputs,
            "-filter_complex",
            base_graph + normalization + ":print_format=json[a]",
            "-map",
            "[a]",
            "-f",
            "null",
            "-",
        ],
        "mix-analysis",
    )
    analysis_text = (Path(root) / "logs/mix-analysis.log").read_text(encoding="utf-8", errors="replace")
    measured, _ = json.JSONDecoder().raw_decode(analysis_text[analysis_text.rfind("{") :])
    fields = {
        "measured_I": "input_i",
        "measured_LRA": "input_lra",
        "measured_TP": "input_tp",
        "measured_thresh": "input_thresh",
        "offset": "target_offset",
    }
    # A silent input has non-finite LUFS. Keep it silent rather than amplifying noise.
    if all(math.isfinite(float(measured[key])) for key in fields.values()):
        normalization += (
            ":" + ":".join(f"{key}={measured[value]}" for key, value in fields.items()) + ":linear=true"
        )
    graph = base_graph + normalization + ":print_format=json,alimiter=limit=0.89:level=false[a]"
    run(
        root,
        [
            "-i",
            confined(root, spec["audio"]),
            "-i",
            confined(root, background),
            "-filter_complex",
            graph,
            "-map",
            "[a]",
            "-ar",
            48000,
            "-ac",
            2,
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            confined(root, target),
        ],
        "mix-final",
    )
    result = {
        "path": target,
        "duration": duration(root, target),
        "procedural_demo": any(b["mood"] not in library for b in blocks),
        "loudness_policy": "two-pass -16 LUFS / -1.5 dBTP target; limiter automatic gain disabled",
        "loudness_analysis": {key: measured[key] for key in ("input_i", "input_tp", "input_lra")},
    }
    atomic_write(receipt, dumps({"sha256": file_digest(confined(root, target)), "result": result}))
    return result


def voice_preview(root, source, target):
    """Loudness-match a dry audition; source take and its provider receipt stay immutable."""
    source_path, target_path = confined(root, source), confined(root, target)
    identity = digest(dumps({"source": file_digest(source_path), "target": target, "recipe": 1}))
    receipt = Path(root) / f"cache/voice-preview-{identity}.json"
    if receipt.exists() and target_path.exists():
        saved = load_json(receipt)
        if file_digest(target_path) == saved["sha256"]:
            return {**saved["result"], "cache_hit": True}
    settings = "loudnorm=I=-16:TP=-1.5:LRA=9"
    tag = "voice-preview-" + identity[:12]
    run(root, ["-i", source_path, "-af", settings + ":print_format=json", "-f", "null", "-"], tag)
    log = (Path(root) / f"logs/{tag}.log").read_text(encoding="utf-8", errors="replace")
    measured, _ = json.JSONDecoder().raw_decode(log[log.rfind("{") :])
    fields = {
        "measured_I": "input_i",
        "measured_LRA": "input_lra",
        "measured_TP": "input_tp",
        "measured_thresh": "input_thresh",
        "offset": "target_offset",
    }
    if all(math.isfinite(float(measured[key])) for key in fields.values()):
        settings += (
            ":" + ":".join(f"{key}={measured[value]}" for key, value in fields.items()) + ":linear=true"
        )
    target_path.parent.mkdir(parents=True, exist_ok=True)
    run(
        root,
        [
            "-i",
            source_path,
            "-af",
            settings + ",alimiter=limit=0.89:level=false",
            "-ar",
            48000,
            "-ac",
            1,
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            target_path,
        ],
        tag + "-final",
    )
    result = {
        "path": target,
        "source_sha256": file_digest(source_path),
        "duration": duration(root, target),
        "target_lufs": -16,
        "target_true_peak_db": -1.5,
        "music": False,
        "source_loudness": {k: measured[k] for k in ("input_i", "input_tp", "input_lra")},
    }
    atomic_write(receipt, dumps({"sha256": file_digest(target_path), "result": result}))
    return result


def font(size):
    for candidate in ("C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default(size=size)


def overlays(root, clip, width, height):
    tag = digest(
        dumps({"label": clip.get("label"), "chapter": clip.get("chapter_title"), "w": width, "h": height})
    )[:20]
    name = f"cache/graphics/{tag}.png"
    path = confined(root, name)
    if not path.exists():
        canvas = Image.new("RGBA", (width, height))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle((0, height - 88, width, height), fill=(8, 12, 25, 170))
        label = clip.get("chapter_title", "")[:90]
        draw.text((40, height - 72), label, font=font(30), fill=(244, 235, 214))
        section = clip.get("label", "")[:70]
        if section:
            draw.text(
                (40, 28),
                section,
                font=font(26),
                fill=(255, 255, 255),
                stroke_width=2,
                stroke_fill=(10, 12, 20),
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(path)
    return name


def particles(root, kind):
    target = f"cache/effects/{kind}/%03d.png"
    directory = confined(root, f"cache/effects/{kind}")
    if not directory.exists():
        directory.mkdir(parents=True)
        rng = random.Random(81)
        seeds = [(rng.randrange(640), rng.randrange(360), rng.randrange(7, 20)) for _ in range(60)]
        for t in range(12):
            im = Image.new("RGBA", (640, 360))
            draw = ImageDraw.Draw(im)
            if kind == "rain":
                for x, y, size in seeds:
                    y = (y + t * 18) % 360
                    draw.line((x, y, x - 5, y + size), fill=(195, 218, 245, 70), width=1)
            elif kind == "embers":
                for x, y, size in seeds[:30]:
                    y = (y - t * 3) % 360
                    draw.ellipse((x, y, x + 2, y + size / 5), fill=(255, 157, 62, 95))
            elif kind == "lightning" and t == 10:
                draw.rectangle((0, 0, 640, 360), fill=(220, 230, 255, 70))
                draw.line((470, 0, 460, 80, 480, 90, 455, 170), fill=(235, 242, 255, 170), width=2)
            im.save(directory / f"{t:03d}.png")
    return target


def encoder_options(root, selected):
    if selected not in ("auto", "nvenc", "cpu"):
        raise EngineError("ENCODER", "Encoder must be auto, nvenc or cpu")
    if selected != "cpu":
        try:
            run(
                root,
                ["-f", "lavfi", "-i", "color=s=640x360:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"],
                "nvenc-check",
            )
            return "h264_nvenc", ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", 22, "-b:v", 0]
        except EngineError:
            if selected == "nvenc":
                raise
    return "libx264", ["-c:v", "libx264", "-preset", "veryfast", "-crf", 22]


def render(root, spec):
    width, height, fps = spec["width"], spec["height"], spec["fps"]
    if (width, height) not in ((1920, 1080), (1280, 720)) or fps not in (24, 30):
        raise EngineError("VIDEO_FORMAT", "Supported outputs: 1080p/720p, 24/30 fps")
    chosen, options = encoder_options(root, spec.get("encoder", "auto"))
    paths, new_frames, cached, started = [], 0, 0, time.monotonic()
    for clip in spec["clips"]:
        count = clip["frames"]
        if not isinstance(count, int) or not 1 <= count <= 3600 * fps:
            raise EngineError("CLIP_LENGTH", "Clip duration is outside the supported range")
        image = confined(root, clip["image"])
        fingerprint = digest(
            dumps(
                {
                    "clip": clip,
                    "sha256": digest(image.read_bytes()),
                    "w": width,
                    "h": height,
                    "fps": fps,
                    "encoder": chosen,
                    "recipe": 2,
                }
            )
        )
        path = f"cache/clips/{fingerprint}.mp4"
        receipt = Path(root) / f"cache/clips/{fingerprint}.json"
        if (
            confined(root, path).exists()
            and receipt.exists()
            and load_json(receipt).get("sha256") == digest(confined(root, path).read_bytes())
        ):
            cached += 1
            paths.append(path)
            continue
        confined(root, path).parent.mkdir(parents=True, exist_ok=True)
        motion = clip.get("motion", "push_in")
        progress = f"on/{max(1, count - 1)}"
        z = f"1.06-0.06*{progress}" if motion == "pull_out" else f"1+0.06*{progress}"
        if motion in ("pan_left", "pan_right", "still"):
            z = "1.06" if motion != "still" else "1"
        x = (
            f"(iw-iw/zoom)*{progress}"
            if motion == "pan_right"
            else f"(iw-iw/zoom)*(1-{progress})"
            if motion == "pan_left"
            else "iw/2-iw/zoom/2"
        )
        y = "ih/2-ih/zoom/2"
        args = ["-i", image, "-loop", "1", "-i", confined(root, overlays(root, clip, width, height))]
        graph = (
            f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
            f"zoompan=z='{z}':x='{x}':y='{y}':d={count}:s={width}x{height}:fps={fps},setsar=1[base];"
        )
        effect = clip.get("effect", "none")
        base = "[base]"
        if effect != "none":
            if effect not in ("rain", "embers", "lightning"):
                raise EngineError("EFFECT", "Unsupported visual effect")
            args += ["-stream_loop", "-1", "-framerate", 12, "-i", confined(root, particles(root, effect))]
            enable = ":enable='lt(t,1.1)'" if effect == "lightning" else ""
            graph += f"[2:v]scale={width}:{height}[fx];[base][fx]overlay=shortest=1{enable}[weather];"
            base = "[weather]"
        seconds = count / fps
        graph += f"{base}[1:v]overlay=shortest=1,drawbox=x=0:y=ih-5:w='iw':h=5:color=0x555566:t=fill,"
        # Per-clip rail communicates editing progress without claiming word timing.
        graph += f"drawbox=x=0:y=ih-5:w={round(width * clip.get('progress', 0))}:h=5:color=0xD7B878:t=fill,"
        graph += f"fade=t=in:d={min(0.12, seconds / 4)},fade=t=out:st={max(0, seconds - 0.12)}:d={min(0.12, seconds / 4)},format=yuv420p[v]"
        temp = confined(root, f"cache/clips/{fingerprint}.part.mp4")
        elapsed = run(
            root,
            [
                *args,
                "-filter_complex_threads",
                1,
                "-filter_complex",
                graph,
                "-map",
                "[v]",
                "-frames:v",
                count,
                "-an",
                *options,
                "-g",
                fps * 2,
                "-video_track_timescale",
                12288,
                "-movflags",
                "+faststart",
                temp,
            ],
            "clip-" + fingerprint[:16],
        )
        os.replace(temp, confined(root, path))
        atomic_write(
            receipt,
            dumps(
                {
                    "sha256": digest(confined(root, path).read_bytes()),
                    "frames": count,
                    "seconds": elapsed,
                    "encoder": chosen,
                }
            ),
        )
        paths.append(path)
        new_frames += count
        atomic_write(
            Path(root) / "render_progress.json",
            dumps({"done": len(paths), "total": len(spec["clips"]), "encoder": chosen, "updated": utc_now()}),
        )
    target = spec["target"]
    confined(root, target).parent.mkdir(parents=True, exist_ok=True)
    concat_file(root, paths, target, copy=True)
    elapsed = time.monotonic() - started
    return {
        "path": target,
        "encoder": chosen,
        "clips": len(paths),
        "cached_clips": cached,
        "new_frames": new_frames,
        "wall_seconds": round(elapsed, 3),
        "new_render_fps": round(new_frames / elapsed, 2) if new_frames else None,
    }


def mux(root, spec):
    args = ["-i", confined(root, spec["video"]), "-i", confined(root, spec["audio"])]
    if spec.get("metadata"):
        args += ["-i", confined(root, spec["metadata"]), "-map_metadata", 2, "-map_chapters", 2]
    target = confined(root, spec["target"])
    target.parent.mkdir(parents=True, exist_ok=True)
    run(
        root,
        [
            *args,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            "-shortest",
            target,
        ],
        "mux-" + digest(spec["target"])[:12],
    )
    return {"path": spec["target"], "probe": probe(root, spec["target"])}


def dispatch(root, spec):
    action = spec["action"]
    if action == "probe":
        return probe(root, spec["path"])
    if action == "decode":
        return decode(root, spec["source"], spec["target"])
    if action == "join":
        return join(root, spec["parts"], spec["target"])
    if action == "mix":
        return mix(root, spec)
    if action == "voice_preview":
        return voice_preview(root, spec["audio"], spec["target"])
    if action == "render":
        return render(root, spec)
    if action == "mux":
        return mux(root, spec)
    if action == "concat_video":
        concat_file(root, spec["paths"], spec["target"], copy=True)
        return {"path": spec["target"]}
    if action == "encode_audio":
        run(
            root,
            [
                "-i",
                confined(root, spec["source"]),
                "-ar",
                48000,
                "-ac",
                2,
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                confined(root, spec["target"]),
            ],
            "encode-final-audio",
        )
        return {"path": spec["target"]}
    raise EngineError("MEDIA_ACTION", "Unknown media action")
