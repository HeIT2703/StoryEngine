"""StoryEngine D. Assemble existing B images and the approved C audio delivery."""

from __future__ import annotations

import argparse
import collections
import html
import math
import os
import shutil
import subprocess
import time
from pathlib import Path

from filelock import FileLock

from . import encode
from .frames import Compositor
from .plan import FPS, build, digest, json_digest, load, save, subtitles


def select_encoder(binary, preference):
    if preference == "x264":
        return "libx264"
    check = subprocess.run(
        [binary, "-hide_banner", "-v", "error", "-f", "lavfi", "-i", "color=s=320x240:r=24",
         "-frames:v", "1", "-c:v", "h264_nvenc", "-f", "null", "-"],
        check=False, capture_output=True,
    )
    if check.returncode == 0:
        return "h264_nvenc"
    if preference == "nvenc":
        raise RuntimeError(check.stderr.decode(errors="replace"))
    return "libx264"


def output_html(project, receipt, shots, start):
    brand = html.escape(receipt["branding"]["brand"] or "StoryEngine")
    rows = []
    for shot in shots:
        timecode = max(0, shot["start"] - start) / FPS
        name = f'{shot["motion"]} · {shot["transition"]}'
        effect = shot.get("effect", "none")
        if effect != "none":
            name += f" · {effect}"
        rows.append(f'<tr><td><button data-at="{timecode:.3f}">{timecode:.1f}s</button></td>'
                    f'<td>{shot["shot"]}</td><td>{html.escape(name)}</td>'
                    f'<td>{html.escape(shot.get("reason", ""))}</td></tr>')
    table = "".join(rows)
    (project / "preview.html").write_text(f"""<!doctype html>
<html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{brand}</title><style>
body{{background:#10151d;color:#edf4fc;font:16px/1.5 system-ui;margin:2rem auto;
max-width:min(1100px,94vw)}}video{{width:100%;border-radius:8px;background:black}}a{{color:#a9d8ff}}
summary{{cursor:pointer}}td,th{{padding:.45em;text-align:left}}button{{cursor:pointer}}
</style><h1>{brand}</h1><video controls preload="metadata" src="video.mp4"></video>
<p><a href="video.mp4">Video MP4</a> · <a href="captions.srt">Phụ đề SRT</a> ·
<a href="chapters.txt">Mốc chương</a> · <a href="receipt.json">Thông số lượt dựng</a></p>
<details><summary>Kiểm dựng theo shot</summary><table><thead><tr><th>Mốc</th><th>Shot</th>
<th>Dựng hình</th><th>Lý do</th></tr></thead><tbody>{table}</tbody></table></details>
<script>const video=document.querySelector("video");
for(const b of document.querySelectorAll("[data-at]")) b.onclick=()=>{{video.currentTime=Number(b.dataset.at);video.play();}};
</script>
</html>""", encoding="utf-8")


def run(args):
    project = args.project
    for root in (args.b_project, args.c_delivery, args.alignment.parent):
        if project == root or root.is_relative_to(project) or project.is_relative_to(root):
            raise ValueError("Dùng thư mục D riêng, bên ngoài các đầu vào B/C")
    binaries = {name: shutil.which(name) for name in ("ffmpeg", "ffprobe")}
    if not all(binaries.values()):
        raise RuntimeError("Cần FFmpeg và FFprobe trong PATH")
    ffmpeg, ffprobe = binaries["ffmpeg"], binaries["ffprobe"]
    project.mkdir(parents=True, exist_ok=True)
    with FileLock(project / "render.lock", timeout=0):
        wall_started = time.monotonic()
        plan_file = project / "render-plan.json"
        existing = load(plan_file) if plan_file.is_file() else None
        previous_recipe = existing.get("render_recipe") if existing else None
        classic = bool(previous_recipe == "cubic_fractional_v2"
                       and args.edit_style is None and not args.edit_guide)
        continuous = not classic and previous_recipe != "editorial_cinematic_v1"
        subtitle_size = args.subtitle_size or (55 if continuous else 47)
        style = "classic" if classic else args.edit_style or "cinematic"
        plan, timing = build(
            args.b_project, args.c_delivery, args.alignment, style=style,
            edit_guide=load(args.edit_guide) if args.edit_guide else None, continuous=continuous,
        )
        start = round(args.start * FPS)
        limit = start + round(args.duration * FPS) if args.duration is not None else plan["frames"]
        stop = min(limit, plan["frames"])
        if not 0 <= start < stop or not 10 <= args.chunk_seconds <= 300:
            raise ValueError("Khoảng dựng hoặc kích thước đoạn không hợp lệ")
        font = args.font or Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/seguisb.ttf"
        if not font.is_file():
            font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
        brand = {"brand": args.brand, "watermark": args.watermark, "avatar": args.avatar,
                 "logo": str(args.logo) if args.logo else "", "font": str(font),
                 "logo_sha256": digest(args.logo) if args.logo else "",
                 "font_sha256": digest(font) if font.is_file() else ""}
        if not classic:
            brand.update(watermark_period=args.watermark_period, chapter_cards=not args.no_chapter_cards)
        if not brand["font_sha256"] and (args.watermark or args.brand and not args.logo
                                         or brand.get("chapter_cards")):
            raise ValueError("Cần chỉ định font TrueType cho logo chữ hoặc watermark")
        encoder = (existing["encoder"] if existing and args.encoder == "auto"
                   else select_encoder(ffmpeg, args.encoder))
        recipe = {**plan, "branding": brand, "encoder": encoder, "range": [start, stop],
                  "chunk_frames": args.chunk_seconds * FPS, "subtitle_burn": not args.soft_only,
                  "render_recipe": "cubic_fractional_v2" if classic else "editorial_cinematic_v1"}
        if not classic:
            recipe["edit_style"] = style
        if continuous:
            recipe.update(render_recipe="editorial_cinematic_v2", subtitle_size=subtitle_size)
        elif subtitle_size != 47:
            raise ValueError("Đổi cỡ phụ đề cần thư mục D mới")
        identity = json_digest(recipe)
        if existing is None:
            save(plan_file, recipe)
        elif existing != recipe:
            raise ValueError("Checkpoint đã ghim đầu vào và cách dựng. Hãy chọn thư mục D mới.")
        output = project / "video.mp4"
        report = project / "receipt.json"
        if report.exists():
            receipt = load(report)
            if receipt["recipe_sha256"] != identity or receipt["video_sha256"] != digest(output):
                raise ValueError("Video đã xuất khác biên nhận")
            print(f"[completed] {output}", flush=True)
            return

        cues = subtitles(Path(plan["subtitles"]))
        chunk_size = recipe["chunk_frames"]
        chunk_dir = project / "chunks"
        chunk_dir.mkdir(exist_ok=True)
        compositor = Compositor(plan, timing, brand)
        chunks, reused = [], 0
        count = math.ceil((stop - start) / chunk_size)
        for number, begin in enumerate(range(start, stop, chunk_size), 1):
            end = min(stop, begin + chunk_size)
            local_cues = [] if args.soft_only else encode.slice_cues(cues, begin, end)
            filename, cached = encode.render_chunk(
                ffmpeg, ffprobe, encoder, compositor, chunk_dir, number, begin, end, local_cues, identity,
                subtitle_size=subtitle_size,
            )
            chunks.append(filename)
            reused += int(cached)
            print(f"[render] {number}/{count} frames={end-start}/{stop-start} cached={cached}", flush=True)
        sidecar = encode.slice_cues(cues, start, stop)
        (project / "captions.srt").write_text("\n\n".join(
            f"{i}\n{encode.timestamp(left)} --> {encode.timestamp(right)}\n{text}"
            for i, (left, right, text) in enumerate(sidecar, 1)
        ) + "\n", encoding="utf-8")
        output, streams = encode.assemble(ffmpeg, ffprobe, project, chunks, plan, start, stop)
        visible = [shot for shot in plan["shots"] if shot["end"] > start and shot["start"] < stop]
        elapsed = time.monotonic() - wall_started
        receipt = {
            "status": "completed", "recipe_sha256": identity, "video_sha256": digest(output),
            "wall_seconds": elapsed, "source_sha256": plan["source_sha256"],
            "b_manifest_sha256": plan["b_manifest_sha256"], "c_timeline_sha256": plan["c_timeline_sha256"],
            "c_master_sha256": plan["audio_sha256"], "frames": stop-start, "fps": FPS,
            "shots": len(visible), "encoder": encoder, "audio": "C master, AAC stereo 48 kHz",
            "video_size": "1920x1080", "duration_seconds": (stop-start) / FPS,
            "subtitle_cues": len(sidecar), "subtitle_burn": not args.soft_only,
            "subtitle_size": subtitle_size, "continuous_camera": continuous,
            "motion": dict(collections.Counter(shot["motion"] for shot in visible)),
            "transitions": dict(collections.Counter(shot["transition"] for shot in visible[1:])),
            "visual_effects": dict(collections.Counter(shot.get("effect", "none") for shot in visible)),
            "edit_style": style,
            "avatar_timing": "approximate visemes from C word timing" if args.avatar != "off" else None,
            "branding": brand, "chunks": len(chunks), "reused_chunks": reused, "probe": streams,
        }
        output_html(project, receipt, visible, start)
        save(report, receipt)
        print(f"[completed] {output} ({elapsed:.1f}s, {encoder})", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("b-project", "c-delivery", "alignment", "project"):
        parser.add_argument(f"--{name}", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--logo", type=lambda value: Path(value).resolve())
    parser.add_argument("--font", type=lambda value: Path(value).resolve())
    parser.add_argument("--edit-guide", type=lambda value: Path(value).resolve())
    parser.add_argument("--edit-style", choices=("cinematic", "restrained"))
    parser.add_argument("--watermark-period", type=int, default=12)
    parser.add_argument("--subtitle-size", type=int)
    parser.add_argument("--no-chapter-cards", action="store_true")
    parser.add_argument("--brand", default="")
    parser.add_argument("--watermark", default="")
    parser.add_argument("--avatar", choices=("off", "intro", "always"), default="off")
    parser.add_argument("--encoder", choices=("auto", "nvenc", "x264"), default="auto")
    parser.add_argument("--start", type=float, default=0)
    parser.add_argument("--duration", type=float)
    parser.add_argument("--chunk-seconds", type=int, default=60)
    parser.add_argument("--soft-only", action="store_true")
    args = parser.parse_args()
    if any(len(text) > 48 or "\n" in text or "\r" in text for text in (args.brand, args.watermark)):
        parser.error("Logo chữ và watermark chỉ nhận tối đa 48 ký tự trên một dòng")
    if not 6 <= args.watermark_period <= 120:
        parser.error("Watermark đổi vị trí theo chu kỳ từ 6 đến 120 giây")
    if args.subtitle_size is not None and not 44 <= args.subtitle_size <= 64:
        parser.error("Cỡ chữ phụ đề 1080p phải từ 44 đến 64")
    try:
        run(args)
    except (KeyError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"StoryEngine D: {exc}\n")


if __name__ == "__main__":
    main()
