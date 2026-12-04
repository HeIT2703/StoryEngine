import io
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from PIL import Image

from storyengine_video.engine import Engine
from storyengine_video.media import join
from storyengine_video.source import chunks, confined, initialize, read_project
from storyengine_video.timeline import create
from storyengine_video.util import EngineError, atomic_write, digest, dumps


def fixture(root):
    root = Path(root)
    a, b, c = root / "novel", root / "visual", root / "video"
    text = "Chương 1. Lá thư.\n\nCô bước qua phố. Trời bắt đầu mưa.\n"
    atomic_write(a / "full_novel_audio.txt", text)
    atomic_write(a / "audio/chapter.txt", text)
    atomic_write(
        a / "audio_manifest.json",
        dumps(
            {
                "complete": True,
                "audio_text_sha256": digest(text),
                "chapters": [
                    {
                        "chapter": 1,
                        "title": "Lá thư",
                        "audio_text_path": "audio/chapter.txt",
                        "audio_text_sha256": digest(text),
                    }
                ],
            }
        ),
    )
    atomic_write(b / "source.txt", text)
    frames = []
    for n in (1, 2):
        image = io.BytesIO()
        Image.new("RGB", (1280, 720), (35, n * 50, 100)).save(image, format="PNG")
        raw = image.getvalue()
        atomic_write(b / f"images/{n}.png", raw)
        frames.append(
            {
                "shot": n,
                "image": f"images/{n}.png",
                "sha256": digest(raw),
                "source_character_start": 0,
                "source_character_end": len(text) - 1,
            }
        )
    atomic_write(b / "output/video_manifest.json", dumps({"source_sha256": digest(text), "frames": frames}))
    initialize(c, a, b, width=1280, height=720, encoder="cpu")
    return a, b, c


def pcm(path, samples):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        output.writeframes(b"\0\0" * samples)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.a, self.b, self.root = fixture(self.temp.name)

    def test_exact_handoff_and_tamper(self):
        config, inputs, state = read_project(self.root)
        self.assertEqual(config["source_sha256"], digest((self.a / "full_novel_audio.txt").read_bytes()))
        self.assertTrue(inputs["frames"])
        (self.root / "source.txt").write_text("changed", encoding="utf-8")
        with self.assertRaises(EngineError):
            read_project(self.root)

    def test_reject_wrong_visual_source_and_path_escape(self):
        with self.assertRaises(EngineError):
            confined(self.root, "../outside.wav")
        atomic_write(self.b / "source.txt", "unrelated story")
        with self.assertRaises(EngineError):
            initialize(Path(self.temp.name) / "new", self.a, self.b)

    def test_chunking_retains_text_order_without_doubled_heading(self):
        text = "Chương 1. Lá thư.\n\n" + "Cô chậm rãi bước qua phố. " * 250
        parts = chunks(text, 15, 1, limit=200)
        self.assertEqual("".join(p["text"] for p in parts), text)
        self.assertEqual(parts[0]["start"], 15)
        self.assertEqual(parts[-1]["end"], 15 + len(text))
        self.assertEqual(sum("Chương 1" in p["text"] for p in parts), 1)

    def test_measured_timing_duplicate_source_shots_and_total_frames(self):
        engine = Engine(self.root)
        plan = engine.plan(technical=True)
        for index, chunk in enumerate(engine.inputs["chunks"]):
            engine.state["narration"][chunk["id"]] = {
                "samples": 48000 * (index + 1) + 1307,
                "wav": "fixture.wav",
            }
        timeline = create(engine.inputs, engine.state, plan, engine.config)
        self.assertEqual({c["shot"] for c in timeline["clips"]}, {1, 2})
        self.assertEqual(sum(c["frames"] for c in timeline["clips"]), round(timeline["duration"] * 24))
        self.assertAlmostEqual(sum(b["duration"] for b in timeline["music_blocks"]), timeline["duration"])
        self.assertTrue(timeline["complete_story"])

    def test_pcm_join_pauses_and_frame_alignment(self):
        pcm(self.root / "audio/a.wav", 48123)
        pcm(self.root / "audio/b.wav", 24000)
        result = join(
            self.root,
            [
                {"path": "audio/a.wav", "target_samples": 48000, "gap": 0.5},
                {"path": "audio/b.wav", "target_samples": 48000},
            ],
            "audio/joined.wav",
        )
        self.assertEqual(result["samples"], 120000)

    def test_resume_retains_intro_script_and_chapter_direction(self):
        engine = Engine(self.root)
        before = engine.plan(technical=True)
        after = engine.plan()
        self.assertEqual(before, after)
        self.assertTrue(after["technical_fixture"])
        self.assertFalse(engine.state.get("intro"))


if __name__ == "__main__":
    unittest.main()
