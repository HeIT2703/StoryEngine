"""Generate short ONNX narration clips and assemble their WAV and subtitles."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
from pathlib import Path

import soundfile as sf
from filelock import FileLock

from .assets import atomic_json
from .subtitles import export, read_timing, sha256

VOICE = "Ngọc Huyền Best"
PARAGRAPH_BREAK = re.compile(r"\r?\n[^\S\r\n]*\r?\n")
SENTENCE_END = re.compile(r"""<en>.*?</en>|[.!?…]+[”’"'»)]*(?=\s|$)""", re.DOTALL | re.I)
ABBREVIATION = re.compile(r"(?:\b(?:TS|PGS|ThS|TP|BS|Dr|Mr|Mrs)|\b[A-ZĐ])\.$")
PROFILE_FIELDS = (
    "model", "device", "default_voice", "speed", "pitch_semitones", "gain_db",
    "eq_profile", "sample_rate", "mp3_bitrate", "peak_ceiling_dbfs", "dsp",
)


def sentence_ends(paragraph: str) -> list[int]:
    ends = []
    for match in SENTENCE_END.finditer(paragraph):
        if match[0].startswith("<"):
            continue
        if match[0] == "." and ABBREVIATION.search(paragraph[:match.end()]):
            continue
        ends.append(match.end())
    if not ends or paragraph[ends[-1]:].strip():
        ends.append(len(paragraph))
    return ends


def plan_chunks(source: str, chunking: str) -> list[dict]:
    cuts = [0, *(m.end() for m in PARAGRAPH_BREAK.finditer(source)), len(source)]
    chunks = []

    def append(start: int, end: int) -> None:
        piece = source[start:end]
        leading = len(piece) - len(piece.lstrip("\ufeff \t\r\n"))
        trailing = len(piece.rstrip())
        if leading >= trailing:
            return
        start, end = start + leading, start + trailing
        chunks.append({
            "id": f"clip_{len(chunks) + 1:05d}",
            "source_start": start, "source_end": end, "text": source[start:end],
        })

    for offset, end in zip(cuts[:-1], cuts[1:], strict=True):
        paragraph = source[offset:end]
        start = previous = count = 0
        for boundary in sentence_ends(paragraph):
            if chunking == "sentence":
                append(offset + previous, offset + boundary)
            else:
                # These targets choose a natural boundary; they never truncate a long sentence.
                if count >= 3 or (count and boundary - start > 240 and previous - start >= 100):
                    append(offset + start, offset + previous)
                    start, count = previous, 0
                count += 1
            previous = boundary
        if chunking != "sentence":
            append(offset + start, end)
    return chunks


def clip_exists(path: Path, text: str) -> bool:
    sidecar = path.with_name(path.name + ".words.json")
    if not path.exists() and not sidecar.exists():
        return False
    if not path.is_file() or not sidecar.is_file():
        raise ValueError(f"{path.name}: incomplete published MP3/JSON pair")
    if read_timing(path, sf.info(path).frames)["text"] != text:
        raise ValueError(f"{path.name}: published clip belongs to different text")
    return True


async def synthesize(plan: dict, project: Path, port: int) -> list[Path]:
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    url = f"http://127.0.0.1:{port}/mcp"
    clips_dir = project / "clips"
    clips_dir.mkdir(exist_ok=True)
    paths = [clips_dir / f"{chunk['id']}.mp3" for chunk in plan["chunks"]]
    plan_path = project / "tts_plan.json"
    async with (
        httpx.AsyncClient(trust_env=False, timeout=None) as client,
        streamable_http_client(url, http_client=client) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        check = await session.call_tool("get_status", {})
        status = check.structuredContent or {}
        if check.isError or status.get("default_voice") != VOICE or status.get("model") != VOICE:
            raise RuntimeError(f"MCP must be running with default voice {VOICE}")
        if status.get("busy") or status.get("waiting_requests"):
            raise RuntimeError("MCP is already processing speech; wait for its current request")
        plan["tts_profile"] = {key: status.get(key) for key in PROFILE_FIELDS}
        if plan_path.exists():
            if json.loads(plan_path.read_text(encoding="utf-8")) != plan:
                raise ValueError("The source, chunking or MCP profile differs from the saved plan")
        else:
            atomic_json(plan_path, plan)
        for chunk, path in zip(plan["chunks"], paths, strict=True):
            if clip_exists(path, chunk["text"]):
                continue
            response = await session.call_tool("generate_speech", {
                "id": chunk["id"], "text": chunk["text"], "output_dir": str(clips_dir),
                "timestamps": True, "include_audio": False, "overwrite": False,
            })
            receipt = response.structuredContent or {}
            if (
                response.isError or not receipt.get("success") or receipt.get("voice") != VOICE
                or not clip_exists(path, chunk["text"])
            ):
                evidence = receipt.get("error") or receipt.get("items") or response.content
                raise RuntimeError(f"{chunk['id']}: MCP failed to publish this clip: {evidence}")
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Pinned UTF-8 narration from A")
    parser.add_argument("--output", required=True, type=Path, help="Windows host project directory")
    parser.add_argument("--chunking", choices=("short", "sentence"), default="short")
    parser.add_argument("--port", type=int, default=8779, help="Local TTS MCP port")
    parser.add_argument("--protect", action="append", default=[], help="Keep this phrase together")
    args = parser.parse_args()
    try:
        source_bytes = args.source.read_bytes()
        digest = hashlib.sha256(source_bytes).hexdigest()
        chunks = plan_chunks(source_bytes.decode("utf-8"), args.chunking)
        if not chunks:
            raise ValueError("The source has no narration")
        output = args.output.resolve()
        output.mkdir(parents=True, exist_ok=True)
        delivery = output / "audio"
        plan = {
            "source_sha256": digest, "chunking": args.chunking,
            "protected_terms": args.protect, "chunks": chunks,
        }
        with FileLock(output / "narration.lock", timeout=0):
            if delivery.exists():
                saved = json.loads((output / "tts_plan.json").read_text(encoding="utf-8"))
                timing = json.loads((delivery / "subtitle_timing.json").read_text(encoding="utf-8"))
                if (
                    any(saved.get(key) != value for key, value in plan.items())
                    or timing.get("source_sha256") != digest
                    or timing.get("narration_sha256") != sha256(delivery / "narration.wav")
                    or timing.get("srt_sha256") != sha256(delivery / "narration.srt")
                ):
                    raise ValueError("The existing delivery differs from the saved plan or hashes")
                print(f"Verified existing narration in {delivery}")
                return
            paths = asyncio.run(synthesize(plan, output, args.port))
            if sha256(args.source) != digest:
                raise ValueError("The source changed while TTS was running")
            result = export(args.source, paths, delivery, args.protect)
    except (ExceptionGroup, ImportError, KeyError, OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"Narration failed: {exc}\n")
    print(f"{len(chunks)} TTS clips and {len(result['cues'])} subtitle cues in {delivery}")


if __name__ == "__main__":
    main()
