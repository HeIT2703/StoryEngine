"""Build the checksummed StoryEngine D marketplace archive."""

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "plugin.json").read_text(encoding="utf-8"))
    paths = [root / name for name in ("plugin.json", "pyproject.toml", "README.md", "Run-StoryEngineRender.ps1")]
    for directory in (".codex-plugin", "src", "skills"):
        paths.extend(path for path in (root / directory).rglob("*")
                     if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc")
    contents = {path.relative_to(root).as_posix(): path.read_bytes() for path in paths}
    checksums = {name: hashlib.sha256(body).hexdigest() for name, body in contents.items()}
    contents["RELEASE-FILES.json"] = (json.dumps(checksums, indent=2, sort_keys=True) + "\n").encode()
    args.output.mkdir(parents=True, exist_ok=True)
    target = args.output / f"{manifest['name']}-{manifest['version']}.zip"
    with ZipFile(target, "w") as archive:
        for name, body in sorted(contents.items()):
            entry = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            archive.writestr(entry, body, compresslevel=9)
    checksum = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".zip.sha256").write_text(f"{checksum}  {target.name}\n", encoding="utf-8")
    print(f"{target.resolve()}  {checksum}")


if __name__ == "__main__":
    main()
