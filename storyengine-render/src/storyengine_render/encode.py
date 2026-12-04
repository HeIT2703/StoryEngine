"""Stream video chunks to FFmpeg and assemble the pinned audio and subtitle delivery."""

from __future__ import annotations

import json
import math
import subprocess
import time

from .plan import FPS, HEIGHT, WIDTH, digest, load, save

HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Narration,Segoe UI,47,&H00FFFFFF,&H00FFFFFF,&H00202020,&H600A111A,-1,0,0,0,100,100,0,0,1,3,1,2,118,118,66,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def probe(binary, path):
    return json.loads(subprocess.check_output(
        [binary, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]
    ))


def video_frames(data, expected):
    stream = next(row for row in data["streams"] if row["codec_type"] == "video")
    if (stream["width"], stream["height"], stream["avg_frame_rate"], int(stream["nb_frames"])) != (
            WIDTH, HEIGHT, "24/1", expected):
        raise ValueError("Sai kích thước, FPS hoặc số khung hình")
    return stream


def timestamp(value, *, ass=False):
    base = 100 if ass else 1000
    units = max(0, round(value * base / 1000))
    seconds, fraction = divmod(units, base)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return (f"{hours}:{minutes:02}:{seconds:02}.{fraction:02}" if ass
            else f"{hours:02}:{minutes:02}:{seconds:02},{fraction:03}")


def slice_cues(cues, begin, end):
    left, right = begin * 1000 / FPS, end * 1000 / FPS
    return [(max(start, left) - left, min(stop, right) - left, text)
            for start, stop, text in cues if stop > left and start < right]


def ass_text(text):
    return (text.replace("\\", "＼").replace("{", "｛").replace("}", "｝")
            .replace("\n", r"\N"))


def encode_options(encoder):
    if encoder == "h264_nvenc":
        specific = ["-preset", "p4", "-rc", "vbr", "-cq", "19", "-b:v", "8M",
                    "-maxrate", "15M", "-bufsize", "20M", "-forced-idr", "1"]
    else:
        specific = ["-preset", "veryfast", "-crf", "18", "-x264-params", "open-gop=0"]
    return ["-c:v", encoder, *specific, "-profile:v", "high", "-g", "48", "-bf", "2",
            "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-colorspace", "bt709", "-color_range", "tv"]


def render_chunk(ffmpeg, ffprobe, encoder, compositor, folder, number, begin, end, cues, recipe,
                 *, subtitle_size=47):
    name = f"{number:05}"
    output, receipt = folder / f"{name}.mp4", folder / f"{name}.json"
    identity = {"recipe": recipe, "begin": begin, "end": end}
    if receipt.is_file():
        previous = load(receipt)
        if previous["identity"] != identity or previous["sha256"] != digest(output):
            raise ValueError(f"Checkpoint video khác cấu hình hoặc bị hỏng: {output}")
        return output, True
    graph = "scale=in_range=full:out_range=tv:out_color_matrix=bt709,format=yuv420p,setsar=1"
    if cues:
        rows = [
            f"Dialogue: 0,{timestamp(a, ass=True)},{timestamp(b, ass=True)},Narration,,0,0,0,,{ass_text(text)}"
            for a, b, text in cues if timestamp(a, ass=True) != timestamp(b, ass=True)
        ]
        header = HEADER.replace("Style: Narration,Segoe UI,47,", f"Style: Narration,Segoe UI,{subtitle_size},")
        (folder / f"{name}.ass").write_text(header + "\n".join(rows) + "\n", encoding="utf-8")
        graph += f",ass={name}.ass"
    temporary = folder / f"{name}.partial.mp4"
    started = time.monotonic()
    with (folder / f"{name}.ffmpeg.log").open("wb") as log:
        cmd = [ffmpeg, "-hide_banner", "-v", "warning", "-y", "-f", "rawvideo",
               "-pixel_format", "bgr24", "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate",
               str(FPS), "-i", "pipe:0", "-filter_threads", "2", "-vf", graph,
               "-an", *encode_options(encoder), temporary.name]
        with subprocess.Popen(cmd, cwd=folder, stdin=subprocess.PIPE, stderr=log,
                              stdout=subprocess.DEVNULL) as process:
            try:
                for frame in range(begin, end):
                    process.stdin.write(memoryview(compositor.image(frame)).cast("B"))
                process.stdin.close()
            except (BrokenPipeError, OSError):
                process.kill()
                raise RuntimeError(f"FFmpeg ngắt khi dựng đoạn {name}: {log.name}") from None
            except BaseException:
                process.kill()
                raise
            if process.wait():
                raise RuntimeError(f"FFmpeg không xuất được đoạn {name}: {log.name}")
    video_frames(probe(ffprobe, temporary), end - begin)
    temporary.replace(output)
    save(receipt, {"identity": identity, "sha256": digest(output), "wall_seconds": time.monotonic()-started})
    return output, False


def assemble(ffmpeg, ffprobe, folder, chunks, plan, begin, end):
    concat = folder / "segments.ffconcat"
    concat.write_text("ffconcat version 1.0\n" + "".join(
        f"file 'chunks/{path.name}'\n" for path in chunks
    ), encoding="utf-8")
    step = plan["sample_rate"] // FPS
    first_sample, last_sample = begin * step, min(end * step, plan["sample_count"])
    frames = end - begin
    chapter_list = []
    if begin == 0:
        chapter_list = [(ch["start_sample"], ch["title"]) for ch in plan["chapters"]
                        if first_sample <= ch["start_sample"] < last_sample]
        if chapter_list:
            chapter_list[0] = (0, chapter_list[0][1])
    labels = []
    for sample, title in chapter_list:
        title = " ".join(title.split())
        clock = timestamp(math.floor(sample / 48_000) * 1000).split(",")[0]
        labels.append(f"{clock} {title}")
    (folder / "chapters.txt").write_text("\n".join(labels) + "\n", encoding="utf-8")
    temporary = folder / "video.partial.mp4"
    output = folder / "video.mp4"
    # Input seeking avoids decoding hours of PCM for a later excerpt. Values round to exact frames.
    offset = first_sample / plan["sample_rate"]
    count = last_sample - first_sample
    audio_filter = f"atrim=end_sample={count},asetpts=PTS-STARTPTS,apad,atrim=end_sample={frames*step}"
    command = [
        ffmpeg, "-hide_banner", "-v", "error", "-y", "-f", "concat", "-safe", "1",
        "-i", concat.name, "-ss", f"{offset:.9f}", "-i", plan["audio"],
        "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1",
        "-map_chapters", "-1", "-c:v", "copy", "-af", audio_filter, "-c:a", "aac", "-b:a", "384k",
        "-ar", "48000", "-ac", "2", "-movflags", "+faststart", temporary.name,
    ]
    with (folder / "mux.ffmpeg.log").open("wb") as log:
        subprocess.run(command, cwd=folder, stderr=log, check=True)
    data = probe(ffprobe, temporary)
    video_frames(data, frames)
    audio = next(stream for stream in data["streams"] if stream["codec_type"] == "audio")
    if (audio["codec_name"], audio["sample_rate"], audio["channels"]) != ("aac", "48000", 2):
        raise ValueError("Định dạng audio giao nộp không đúng")
    if abs(float(audio["duration"]) - frames / FPS) > 1 / FPS:
        raise ValueError("Thời lượng audio đầu ra lệch khỏi timeline")
    temporary.replace(output)
    return output, data
