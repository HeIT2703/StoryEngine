"""Style references are separate from identity, pinned and reviewed by agents."""

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from test_workflow import Images, Model

from story_manhua.cli import initialize, parser
from story_manhua.engine import Engine, save
from story_manhua.util import EngineError, digest, dumps
from story_manhua.visual_style import DEFAULT_STYLE, POLICY, REFERENCE


class StyleModel(Model):
    def __init__(self, reject_style=False):
        super().__init__()
        self.reject_style = reject_style

    def call(self, role, context, attempt=0, images=()):
        base = role.replace("_style_review", "_review")
        value, metadata = super().call(base, context, attempt, images)
        if role != base:
            value.update(
                style_match=not (self.reject_style and base == "scene_review"),
                style_observations="Fixture style observation",
            )
        return value, metadata


class StyleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="manhua-style-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "story.txt"
        self.source.write_text("He lifts the bowl. Mother speaks.", encoding="utf-8")

    def project(self, style=DEFAULT_STYLE):
        args = parser().parse_args(
            [
                "init",
                "--project",
                str(self.root / "project"),
                "--story-file",
                str(self.source),
                "--style",
                style,
                "--shot-policy",
                "sentence_idea_v1",
            ]
        )
        with patch("story_manhua.cli.read_settings", return_value={}):
            project = initialize(args)
        # Pin the existing contract for legacy style/resume coverage.
        config, _, state = project.read()
        config.pop("visual_beat_policy")
        config.pop("conditioning_policy")
        config.pop("workflow_policy")
        save(project.root / "project.json", config)
        state["config_sha256"] = digest(dumps(config))
        save(project.root / "state.json", state)
        return project

    def test_default_and_legacy_commands_create_unified_anime_projects_with_pinned_reference(self):
        for style in (None, DEFAULT_STYLE, "manhua-color", "manga-color"):
            command = [
                "init",
                "--project",
                str(self.root / (style or "default")),
                "--story-file",
                str(self.source),
            ]
            if style:
                command.extend(["--style", style])
            args = parser().parse_args(command)
            with patch("story_manhua.cli.read_settings", return_value={}):
                project = initialize(args)
            config, _, _ = project.read()
            self.assertEqual(config["style"], DEFAULT_STYLE)
            self.assertEqual(config["visual_profile"]["policy"], POLICY)
            self.assertEqual(config["visual_profile"]["reference_sha256"], digest(REFERENCE.read_bytes()))
            self.assertEqual((project.root / "style-reference.png").read_bytes(), REFERENCE.read_bytes())

    def test_resume_preserves_a_legacy_projects_pinned_style_and_configuration(self):
        project = self.project()
        config, _, state = project.read()
        config["engine_version"] = "1.1.0"
        config["style"] = "manhua-color"
        config["visual_profile"]["policy"] = "luminous_anime_illustration_v1"
        config["visual_profile"]["rendering"] = "Pinned legacy rendering."
        save(project.root / "project.json", config)
        state["config_sha256"] = digest(dumps(config))
        save(project.root / "state.json", state)
        before = (project.root / "project.json").read_bytes()
        asyncio.run(Engine(project, Images(), StyleModel(), progress=lambda _: None).run(max_shots=1))
        self.assertEqual((project.root / "project.json").read_bytes(), before)
        manifest = json.loads((project.root / "output/video_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["visual_profile"], config["visual_profile"])

    def test_style_image_reaches_planner_without_any_post_generation_review(self):
        project, images, model = self.project(), Images(), StyleModel()
        result = asyncio.run(Engine(project, images, model, progress=lambda _: None).run())
        self.assertEqual(result["phase"], "COMPLETED_UNREVIEWED")
        for role, data, attached in model.calls:
            self.assertEqual(data["visual_profile"]["policy"], POLICY)
            self.assertNotIn("review", role)
            if role == "bible":
                spec = data["style_reference_image"]
                self.assertEqual(
                    digest(Path(attached[spec["position"] - 1]).read_bytes()), digest(REFERENCE.read_bytes())
                )
                self.assertIn("not_character_identity", spec["purpose"])
        self.assertTrue(all(not refs for _, refs in images.calls[:2]))
        self.assertTrue(all(refs for _, refs in images.calls[2:]))
        manifest = json.loads((project.root / "output/video_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["visual_profile"]["policy"], POLICY)

    def test_no_style_review_or_regeneration_even_if_a_reviewer_would_reject(self):
        project, images, model = self.project(), Images(), StyleModel(reject_style=True)
        result = asyncio.run(Engine(project, images, model, progress=lambda _: None).run())
        self.assertEqual(result["phase"], "COMPLETED_UNREVIEWED")
        manifest = json.loads((project.root / "output/video_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["shots_approved"], 0)
        self.assertEqual(manifest["shots_generated"], 3)
        self.assertTrue(all(len(f["candidates"]) == 1 for f in manifest["frames"]))
        self.assertFalse(manifest["image_policy"]["ai_image_review"])
        before = len(images.calls), len(model.calls)
        asyncio.run(Engine(project, images, model, progress=lambda _: None).run())
        self.assertEqual((len(images.calls), len(model.calls)), before)

    def test_tampered_style_reference_fails_before_new_model_work(self):
        project = self.project()
        (project.root / "style-reference.png").write_bytes(b"changed")
        with self.assertRaises(EngineError) as error:
            project.read()
        self.assertEqual(error.exception.code, "CORRUPT")

    def test_old_regeneration_flag_cannot_reenable_multiple_generations(self):
        args = parser().parse_args([
            "init", "--project", str(self.root / "old-command"), "--story-file", str(self.source),
            "--max-regenerations", "2",
        ])
        with patch("story_manhua.cli.read_settings", return_value={}):
            project = initialize(args)
        config, _, _ = project.read()
        self.assertEqual(config["max_regenerations"], 0)
        self.assertEqual(config["image_policy"]["max_generations_per_image"], 1)
        self.assertFalse(config["image_policy"]["ai_image_review"])


if __name__ == "__main__":
    unittest.main()
