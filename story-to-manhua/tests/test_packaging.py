import json
import sys
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from story_manhua import __version__
from story_manhua.visual_style import REFERENCE


class PackagingTests(unittest.TestCase):
    def test_release_version_is_distinct_from_the_cli_manifest_protocol_version(self):
        root = Path(__file__).resolve().parents[1]
        manifest = json.loads((root / "plugin.json").read_text(encoding="utf-8"))
        cli_manifest = json.loads((root / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
        package = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(manifest["$schema"], "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json")
        self.assertEqual(
            {manifest["version"], cli_manifest["version"], package["project"]["version"]}, {__version__}
        )
        self.assertIn("assets/*.png", package["tool"]["setuptools"]["package-data"]["story_manhua"])
        self.assertTrue(REFERENCE.is_file())
