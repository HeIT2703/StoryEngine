"""Actual reference bytes/layout reach the generator; no content grading."""

import asyncio
import io
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import test_workflow as fixtures
from PIL import Image

from story_manhua.backend import MODEL_ID
from story_manhua.conditioning import reference_pack
from story_manhua.engine import Engine, save
from story_manhua.images import LocalImages
from story_manhua.production import measurements
from story_manhua.util import EngineError, digest, dumps


class ConditioningTests(unittest.TestCase):
    setUp = fixtures.WorkflowTests.setUp
    run_engine = fixtures.WorkflowTests.run_engine
    output = fixtures.WorkflowTests.output

    def test_six_people_and_long_prompt_reach_single_generation_with_all_cell_mappings(self):
        actors = ("alice", "bruno", "carol", "david", "elena", "farid")
        long_prompt = "A complete source-specific visual moment. " * 180

        class SixPeople(fixtures.Model):
            def call(inner, role, context, attempt=0, images=()):
                result, metadata = super().call(role, context, attempt, images)
                if role == "bible":
                    template = result["characters"][0]
                    result["characters"] = [{**deepcopy(template), "id": name, "name": name} for name in actors]
                if role == "storyboard":
                    current = fixtures.shot(1, 2)
                    template = current["character_refs"][0]
                    current["character_refs"] = [{**template, "character_id": name} for name in actors]
                    result["shots"] = [current]
                if role == "prompt_compose":
                    result["prompt"] = long_prompt
                return result, metadata

        model = SixPeople()
        self.run_engine(model)
        context, attachments = [(data, images) for role, data, images in model.calls if role == "prompt_compose"][-1]
        self.assertEqual(context["visible_named_character_count"], 6)
        self.assertEqual(len(context["prompt_reference_layout"]), 6)
        self.assertEqual(len(attachments), 1)
        self.assertNotIn("max_prompt_characters", context)
        self.assertEqual(len(self.images.calls), 7)
        self.assertEqual(self.images.calls[-1][0], long_prompt)
        attempt = self.project.read()[2]["assets"]["shot_00001"]["attempts"][0]
        self.assertEqual(len(attempt["reference_hashes"]), 6)
        self.assertEqual(len(attempt["conditioning_layout"]), 6)
        self.assertEqual(len(attempt["prompt_reference_hashes"]), 1)
        groups = measurements(self.project.read()[2]["assets"])["groups"]
        self.assertTrue(any(key.startswith("scene_grid_6/") for key in groups))
        before = len(self.images.calls), len(model.calls)
        self.run_engine(model)
        self.assertEqual(before, (len(self.images.calls), len(model.calls)))

    def test_four_people_keep_all_references_in_one_adapter_input(self):
        class FourPeople(fixtures.Model):
            def call(inner, role, context, attempt=0, images=()):
                result, metadata = super().call(role, context, attempt, images)
                if role == "bible":
                    template = result["characters"][0]
                    result["characters"] = []
                    for identifier in ("alice", "bruno", "carol", "david"):
                        person = deepcopy(template)
                        person.update(id=identifier, name=identifier)
                        result["characters"].append(person)
                if role == "storyboard":
                    current = fixtures.shot(1, 2)
                    template = current["character_refs"][0]
                    current["character_refs"] = [{**template, "character_id": identifier}
                                                 for identifier in ("alice", "bruno", "carol", "david")]
                    result["shots"] = [current]
                return result, metadata
        model = FourPeople()
        self.run_engine(model)
        context = [c for r, c, _ in model.calls if r == "prompt_compose"][-1]
        self.assertEqual(context["visual_reference_count"], 4)
        self.assertEqual(context["reference_count"], 1)
        self.assertTrue(context["generator_reference_conditioning"])
        self.assertEqual([r["position"] for r in context["reference_layout"]], ["top-left", "top-right", "bottom-left", "bottom-right"])
        self.assertEqual(len(self.images.calls), 5)
        self.assertEqual(len(self.images.calls[-1][1]), 1)
        attempt = self.project.read()[2]["assets"]["shot_00001"]["attempts"][0]
        self.assertEqual(len(attempt["reference_hashes"]), 4)
        self.assertEqual(len(attempt["prompt_reference_hashes"]), 1)
        self.assertEqual(len(attempt["prompt_reference_layout"]), 4)
        self.assertEqual(len(attempt["conditioning_reference_hashes"]), 1)
        self.assertEqual(attempt["generation_model_id"], MODEL_ID)

    def test_two_reference_order_and_contact_sheet_cells_preserve_pixels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, references = Path(tmp), []
            for i, color in enumerate(("red", "green", "blue", "yellow")):
                path = root / f"{i}.png"
                Image.new("RGB", (64, 64), color).save(path)
                references.append({"path": path.name, "metadata": {"sha256": digest(path.read_bytes())}})
            two, layout = reference_pack(root, references[:2])
            self.assertEqual(two, [(root / "0.png").read_bytes(), (root / "1.png").read_bytes()])
            self.assertEqual([x["position"] for x in layout], ["left reference", "right reference"])
            packed, _ = reference_pack(root, references)
            with Image.open(io.BytesIO(packed[0])) as sheet:
                self.assertEqual(sheet.size, (1024, 1024))
                self.assertEqual([sheet.getpixel(p) for p in ((256, 256), (768, 256), (256, 768), (768, 768))],
                                 [(255, 0, 0), (0, 128, 0), (0, 0, 255), (255, 255, 0)])
            same, mapping = reference_pack(root, [references[0], references[0]])
            self.assertEqual(len(same), 1)
            self.assertEqual([m["conditioning_reference_number"] for m in mapping], [1, 1])

    def test_old_text_only_project_is_not_silently_migrated(self):
        config, _, state = self.project.read()
        config["image_backend"] = {"model": "anime", "reference_conditioning": False}
        save(self.project.root / "project.json", config)
        state["config_sha256"] = digest(dumps(config))
        self.project.write(state)
        before = (self.project.root / "project.json").read_bytes()
        model = fixtures.Model()
        with self.assertRaises(EngineError) as error:
            self.run_engine(model)
        self.assertEqual(error.exception.code, "LEGACY_BACKEND")
        self.assertEqual((self.project.root / "project.json").read_bytes(), before)
        self.assertFalse(model.calls or self.images.calls)

    def test_moss_alias_does_not_hide_wrong_actual_backend(self):
        class WrongBackend(fixtures.Images):
            async def capabilities(inner):
                caps = await super().capabilities()
                caps["model_details"]["moss"]["model_id"] = "01_moss_anime_lora"
                return caps
        model = fixtures.Model()
        with self.assertRaises(EngineError) as error:
            asyncio.run(Engine(self.project, WrongBackend(), model).run())
        self.assertEqual(error.exception.code, "MOSS_UNAVAILABLE")
        self.assertFalse(model.calls)

    def test_import_transmits_png_bytes_not_a_container_filesystem_path(self):
        class Client:
            async def call_tool(inner, name, arguments):
                import base64
                self.assertEqual(name, "import_reference_image")
                self.assertEqual(set(arguments), {"image_base64"})
                self.assertEqual(base64.b64decode(arguments["image_base64"]), b"fixture PNG bytes")
                sha = digest(b"fixture PNG bytes")
                return SimpleNamespace(is_error=False, structured_content={"image_id": sha[:32], "sha256": sha})
        value = asyncio.run(LocalImages(Client()).import_reference(b"fixture PNG bytes"))
        self.assertEqual(value["sha256"], digest(b"fixture PNG bytes"))

    def test_same_alias_or_reference_ids_cannot_fake_moss_reference_mode(self):
        import base64
        output = io.BytesIO()
        Image.new("RGB", (256, 256), "teal").save(output, format="PNG")
        png = output.getvalue()
        metadata = {"model": "moss", "model_id": MODEL_ID, "sha256": digest(png),
                    "reference_images": [{"image_id": "a" * 32, "sha256": "b" * 64}],
                    "generation_info": {"steps": 4, "cfg": 1, "image_strength": 1,
                                        "reference_mode": "semantic_whole_image",
                                        "sampler": "res_multistep", "scheduler": "simple", "reference_conditioning": True}}
        result = SimpleNamespace(is_error=False, structured_content=metadata,
                                 content=[SimpleNamespace(type="image", data=base64.b64encode(png).decode())])
        client = LocalImages(None)
        self.assertEqual(client.decode(result, 256, 256, ["a" * 32], None)[1], png)
        metadata["generation_info"]["reference_conditioning"] = False
        with self.assertRaises(EngineError) as error:
            client.decode(result, 256, 256, ["a" * 32], None)
        self.assertEqual(error.exception.code, "REFERENCE_UNUSED")
        metadata["generation_info"]["reference_conditioning"] = True
        metadata["model_id"] = "01_moss_anime_lora"
        with self.assertRaises(EngineError) as error:
            client.decode(result, 256, 256, ["a" * 32], None)
        self.assertEqual(error.exception.code, "MCP_OUTPUT")
        metadata["model_id"] = MODEL_ID
        metadata["generation_info"]["reference_mode"] = "character_adapter"
        with self.assertRaises(EngineError) as error:
            client.decode(result, 256, 256, ["a" * 32], None)
        self.assertEqual(error.exception.code, "REFERENCE_UNUSED")
