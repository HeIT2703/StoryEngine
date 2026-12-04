"""Catch stale setuptools build/lib files when replacing a development release."""

import hashlib
import importlib.util
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = root / "src/storyengine_video"
installed = Path(importlib.util.find_spec("storyengine_video").origin).parent
for path in source.rglob("*.py"):
    target = installed / path.relative_to(source)
    if (
        not target.is_file()
        or hashlib.sha256(path.read_bytes()).digest() != hashlib.sha256(target.read_bytes()).digest()
    ):
        raise SystemExit("Installed runtime does not match release: " + str(path.relative_to(source)))
print("Native Video runtime matches release source")
