"""Use A's real exporter to test C ownership and exact source coverage offline."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "seed-to-novel-engine/src"))

from novel_engine.audio_script import export_script
from novel_engine.config import make_config
from test_audio_intro import Model

from storyengine_video.intro import prepare
from storyengine_video.source import load_novel
from storyengine_video.util import EngineError, atomic_write, digest, dumps, load_json


def source(tmp_path):
    root = tmp_path / "novel"
    config = make_config(b"Fixture.", "vi", ["Family", "Healing"], "30m")
    entries = [{"chapter": n, "title": f"Phần {n}", "text": "Cô gửi 15.500.000đ về nhà.\n\nNgày 12/10/2026, mẹ đợi cô.\n"} for n in (1, 2)]
    raw = "\n\n".join(x["text"].rstrip() for x in entries) + "\n"
    intro = "Chỉ còn một đêm, cô phải đưa ra lựa chọn. Liệu gia đình có đợi cô trở về?"
    framing = {"identity": "fixture", "source_scope": "full_body", "intro": {"hook_text": intro, "titles": ["Fixture"] * 5, "thumbnail_texts": ["Fixture"] * 3, "suitability_notes": []}, "outro": {"outro_text": "Cô đã về nhà. Cảm ơn bạn đã lắng nghe, hãy đăng ký kênh.", "pinned_comment": "Bạn nghĩ gì?"}}
    full, _ = export_script(root, config, entries, raw, framing)
    atomic_write(root / "full_novel_audio.txt", full)
    return root, intro


def test_exact_three_part_mapping_does_not_narrate_intro_twice(tmp_path):
    root, intro = source(tmp_path)
    loaded = load_novel(root)
    assert loaded["embedded_intro"]["text"] == intro
    assert len(loaded["chapters"]) == 3 and loaded["chapters"][-1]["kind"] == "outro"
    assert all(c["start"] >= loaded["embedded_intro"]["end"] for c in loaded["chunks"])
    assert loaded["framing_chunks"][0]["chapter"] == 0
    for chunk in loaded["chunks"] + loaded["framing_chunks"]:
        assert loaded["source"][chunk["start"]:chunk["end"]] == chunk["text"]


def test_prepare_directs_visuals_for_exact_a_intro_without_rewriting(tmp_path):
    root, intro = source(tmp_path)
    model = Model()
    package = prepare(tmp_path / "intro", root, model)
    assert package["hook"]["intro_script"] == intro
    assert model.calls[0][1]["locked_intro_script"] == intro
    assert model.calls[0][1]["source_read"]["chunks"][0]["chapter"] == 0


def test_reject_changed_segment_and_incomplete_framing(tmp_path):
    root, _ = source(tmp_path)
    path = root / "audio/00_intro.txt"
    path.write_text("Changed intro", encoding="utf-8")
    with pytest.raises(EngineError, match="hash"):
        load_novel(root)
    manifest = load_json(root / "audio_manifest.json")
    manifest["complete"] = False
    atomic_write(root / "audio_manifest.json", dumps(manifest))
    with pytest.raises(EngineError, match="incomplete"):
        load_novel(root)


def test_reject_root_chapter_disagreement_with_segments(tmp_path):
    root, _ = source(tmp_path)
    manifest = load_json(root / "audio_manifest.json")
    manifest["chapters"][0]["start"] += 1
    atomic_write(root / "audio_manifest.json", dumps(manifest))
    assert manifest["audio_text_sha256"] == digest((root / "full_novel_audio.txt").read_bytes())
    with pytest.raises(EngineError, match="disagree"):
        load_novel(root)


def test_reject_audio_chunk_pause_metadata_tampering(tmp_path):
    root, _ = source(tmp_path)
    path = root / "audio/audio_chunks.jsonl"
    content = path.read_text(encoding="utf-8")
    path.write_text(content.replace('"pause_after_seconds": 1.6', '"pause_after_seconds": 9.0'), encoding="utf-8")
    with pytest.raises(EngineError, match="chunk metadata hash"):
        load_novel(root)
