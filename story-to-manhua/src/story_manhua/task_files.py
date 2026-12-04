"""Lossless read-only MCP pages for requests beyond the CLI turn-input limit."""

import json
from pathlib import Path

from .util import atomic_write, digest

POLICY = "task_pages_v1"
PAGE_BYTES = 4096  # Tool transport pages, never a limit on retained story content.


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def encode(value):
    pages = {}

    def size(v):
        return len(compact(v).encode("utf-8"))

    def put(v):
        identifier = f"page_{len(pages) + 1:05d}"
        pages[identifier] = v
        return {"$task_page": identifier}

    def groups(values, dictionary=False):
        parts, group = [], {} if dictionary else []
        for key, child in values:
            candidate = {**group, key: child} if dictionary else group + [child]
            if group and size(candidate) > PAGE_BYTES:
                parts.append(put(group))
                group = {} if dictionary else []
            if dictionary:
                group[key] = child
            else:
                group.append(child)
        if group:
            parts.append(put(group))
        return parts

    def walk(v):
        if size(v) <= PAGE_BYTES:
            return v
        if isinstance(v, dict):
            entries = [(k, walk(child)) for k, child in v.items()]
            return {"$merge_objects": groups(entries, True)}
        if isinstance(v, list):
            return {"$concat_array": groups(enumerate(walk(child) for child in v))}
        if isinstance(v, str):
            chunks, chunk = [], ""
            for char in v:
                if chunk and size(chunk + char) > PAGE_BYTES:
                    chunks.append(put(chunk))
                    chunk = ""
                chunk += char
            if chunk:
                chunks.append(put(chunk))
            return {"$concat_text": chunks}
        raise ValueError("A scalar exceeded the task-page transport size")

    root = put(walk(value))
    return root, pages


def decode(root, pages):
    if isinstance(root, list):
        return [decode(v, pages) for v in root]
    if not isinstance(root, dict):
        return root
    if set(root) == {"$task_page"}:
        return decode(pages[root["$task_page"]], pages)
    if set(root) == {"$concat_array"}:
        return [item for ref in root["$concat_array"] for item in decode(ref, pages)]
    if set(root) == {"$concat_text"}:
        return "".join(decode(ref, pages) for ref in root["$concat_text"])
    if set(root) == {"$merge_objects"}:
        return {k: v for ref in root["$merge_objects"] for k, v in decode(ref, pages).items()}
    return {k: decode(v, pages) for k, v in root.items()}


def write(directory, value):
    root, pages = encode(value)
    if decode(root, pages) != value:
        raise ValueError("Lossless task page round-trip failed")
    directory.mkdir(parents=True, exist_ok=True)
    for key, page in pages.items():
        atomic_write(directory / (key + ".json"), compact(page))
    manifest = {"policy": POLICY, "root": root, "logical_sha256": digest(compact(value)),
                "pages": {key: digest(compact(page)) for key, page in pages.items()}}
    atomic_write(directory / "manifest.json", compact(manifest))
    return manifest


def verify_reads(directory):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    log = directory / "reads.jsonl"
    actual = set()
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if manifest["pages"].get(row["page_id"]) == row["sha256"]:
                actual.add(row["page_id"])
    return set(manifest["pages"]) - actual


def serve(directory):
    from mcp.server.mcpserver import MCPServer

    directory = Path(directory)
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    server = MCPServer("story_task")

    @server.tool()
    def read_page(page_id: str) -> str:
        """Read one immutable task page named in the supplied manifest."""
        if page_id not in manifest["pages"]:
            raise ValueError("Unknown task page")
        raw = (directory / (page_id + ".json")).read_bytes()
        stamp = digest(raw)
        if stamp != manifest["pages"][page_id]:
            raise ValueError("Task page checksum mismatch")
        with (directory / "reads.jsonl").open("a", encoding="utf-8") as log:
            log.write(compact({"page_id": page_id, "sha256": stamp}) + "\n")
        return raw.decode("utf-8")

    server.run(transport="stdio")


if __name__ == "__main__":
    import sys

    serve(sys.argv[1])
