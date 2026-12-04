import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from story_manhua import source_contracts
from story_manhua.delivery import readiness, verified_manifest
from story_manhua.engine import source_units
from story_manhua.render_staging import ReadyRenderer
from story_manhua.timing import narration_timing
from story_manhua.util import EngineError, digest


def test_earlier_held_render_reaches_original_plan_reviewer(monkeypatch):
    async def scenario():
        engine = SimpleNamespace(state={}, progress=lambda _: None)
        shot = {"source_start": 1, "source_end": 2}
        cause = EngineError("PLAN_CHALLENGE", "Review batch 2", {"batch_id": "2"})
        renderer = ReadyRenderer(engine)
        renderer.hold_ranges([[1, 10]], cause)
        editor = AsyncMock(return_value=None)
        monkeypatch.setattr(source_contracts, "resolve", editor)
        attempts = 0

        async def once():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                await renderer.take("1", ([shot], {}))
            return "resumed"

        try:
            assert await source_contracts.run(engine, once, []) == "resumed"
            editor.assert_awaited_once_with(engine, [], {"batch_id": "2"})
        finally:
            await renderer.close()

    asyncio.run(scenario())


def test_delivery_rejects_empty_missing_modified_or_mislinked_frames(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    manifest = {"phase": "COMPLETED_UNREVIEWED", "storyboard_complete": True,
                "all_source_units_planned": True, "shots_planned": 1, "frames": []}
    assert not readiness(manifest)["ready_for_video"]
    image = tmp_path / "frame.png"
    manifest["frames"] = [{"shot": 1, "image": image.name, "sha256": digest(b"original")}]
    manifest["clips"] = [{"shot": 1, "image": image.name}]
    path = output / "video_manifest.json"

    def check():
        raw = json.dumps(manifest)
        path.write_text(raw, encoding="utf-8")
        return verified_manifest(tmp_path, digest(raw))[1]

    with pytest.raises(EngineError, match="unavailable"):
        check()
    image.write_bytes(b"incorrect")
    with pytest.raises(EngineError, match="checksum mismatch"):
        check()
    image.write_bytes(b"original")
    assert check()["verified_unique_pngs"] == 1
    manifest["clips"][0]["shot"] = 2
    with pytest.raises(EngineError, match="Clip does not reference"):
        check()


def test_c_spans_keep_pause_and_bom_offsets():
    source = "\ufeffMở cửa. Vào nhà."
    split = source.index("Vào")
    sha = digest(source)
    value = {
        "source_sha256": sha, "source_offset_unit": "unicode_codepoint",
        "sample_rate": 48000, "sample_count": 192000,
        "clips": [{"source_mapping": [
            {"source_start": 0, "source_end": split, "start_ms": 50, "end_ms": 1300},
            {"source_start": split, "source_end": len(source), "start_ms": 2000, "end_ms": 3500},
        ]}],
    }
    result = narration_timing(value, source_units(source.removeprefix("\ufeff")), source, sha)
    assert result["units"] == [
        {"source_unit": 1, "start_seconds": 0.05, "end_seconds": 1.3},
        {"source_unit": 2, "start_seconds": 2.0, "end_seconds": 3.5},
    ]
    assert result["duration_seconds"] == 4
    value["source_sha256"] = "different story"
    with pytest.raises(EngineError, match="match the approved story"):
        narration_timing(value, [], source, sha)
