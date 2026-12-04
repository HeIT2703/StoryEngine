"""Publish level-matched audition clips using the pinned narrator."""

from __future__ import annotations

import html
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from .background import protect_narration
from .music_palette import PROFILES
from .soundtrack import prepare_music


def export(dry: Path, timing: dict, score: dict, assets: Path, destination: Path) -> None:
    review = destination / "music-review"
    review.mkdir()
    rate = score["sample_rate"]
    cues = timing["cues"]
    start_ms = next((cue["start_ms"] for cue in cues if cue["start_ms"] >= 60_000
                     and cue["start_ms"] + 20_000 < cues[-1]["end_ms"]), cues[0]["start_ms"])
    end_ms = max(cue["end_ms"] for cue in cues if cue["end_ms"] <= start_ms + 20_000)
    start, end = round(start_ms * rate / 1000), round(end_ms * rate / 1000)
    with sf.SoundFile(dry) as narration:
        narration.seek(start)
        voice = narration.read(end - start, dtype="float32", always_2d=True)
    if len(voice) == 0:
        raise ValueError("No narration frames for music review")
    padding = round(rate / 2)
    sf.write(review / "voice.wav", np.pad(voice, ((0, padding), (0, 0))), rate, subtype="PCM_24")
    rows = []
    for asset in score["assets"]:
        target = assets / asset["id"]
        receipt = json.loads((target / "receipt.json").read_text(encoding="utf-8"))
        track = prepare_music(target / "music.wav", rate, score)[:len(voice)].copy()
        fade = min(rate, len(track) // 2)
        if fade:
            ramp = np.linspace(0, 1, fade, dtype=np.float32)[:, None]
            track[:fade] *= ramp
            track[-fade:] *= ramp[::-1]
        bed, _ = protect_narration(
            voice, track, rate, rms_margin_db=24, peak_margin_db=15,
            max_rms_dbfs=score["music_rms_ceiling_dbfs"], max_peak_dbfs=score["music_peak_ceiling_dbfs"],
        )
        output = voice + bed
        name = f"{asset['role']}.wav"
        sf.write(review / name, np.pad(output, ((0, padding), (0, 0))), rate, subtype="PCM_24")
        rows.append(
            f'<h2>{html.escape(PROFILES[asset["role"]][0])}</h2>'
            f'<audio controls preload="none" src="music-review/{name}"></audio>'
            f'<p>Seed {receipt["selected_seed"]} / {len(receipt["candidates"])} lượt thử.</p>'
            f'<details><summary>Prompt sinh nhạc</summary><p>{html.escape(asset["prompt"])}</p></details>'
        )
    (destination / "music-review.html").write_text(
        """<!doctype html><html lang="vi"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Duyệt nhạc nền StoryEngine</title>
<style>body{max-width:50rem;margin:2rem auto;padding:0 1rem;font:16px system-ui}
audio{width:100%}h2{font-size:1.125rem}</style>
<h1>Duyệt nhạc nền cùng lời kể</h1>
<p>Nghe trên loa điện thoại và tai nghe. Kiểm độ rõ từng chữ, độ trong của nền và tiếng hát,
guitar hay âm sắc chói ngoài ý muốn. Mẫu ghép dùng cùng đoạn lời, với mốc nền thấp hơn giọng
24 dB RMS. Các bản vẫn chờ nghe duyệt trước khi đưa vào kho dùng chung.</p>
<h2>Giọng đối chiếu</h2><audio controls preload="none" src="music-review/voice.wav"></audio>
""" + "".join(rows) + "</html>", encoding="utf-8",
    )
