#!/usr/bin/env python3
"""Deterministic plugin ZIP plus per-file and archive SHA-256 checksums."""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "plugin.json").read_text(encoding="utf-8"))
    paths = [root / p for p in ("plugin.json", "pyproject.toml", "README.md")]
    for folder in (".codex-plugin", ".agents", "src/storyengine_video", "skills", "docs", "scripts", "tests"):
        paths.extend(
            p
            for p in (root / folder).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
        )
    paths = sorted(set(paths))
    contents = {p.relative_to(root).as_posix(): p.read_bytes() for p in paths}
    hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in contents.items()}
    contents["RELEASE-FILES.json"] = (json.dumps(hashes, indent=2, sort_keys=True) + "\n").encode()
    args.output.mkdir(parents=True, exist_ok=True)
    archive = args.output / f"{manifest['name']}-{manifest['version']}.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as stream:
        for name, raw in sorted(contents.items()):
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            stream.writestr(info, raw)
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{sha}  {archive.name}\n", encoding="utf-8")
    print(json.dumps({"archive": str(archive.resolve()), "sha256": sha, "files": len(contents)}, indent=2))


if __name__ == "__main__":
    main()
