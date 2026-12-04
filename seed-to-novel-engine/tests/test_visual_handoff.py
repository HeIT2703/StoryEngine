"""A publishes the selected canon and exact spoken edition, without another AI call."""

import pytest
from test_v3_10_upgrades import MicroClient, project, run

from novel_engine.util import EngineError, digest, load_json
from novel_engine.visual_handoff import POLICY, read_project, snapshot
from novel_engine.visual_metadata import cast_candidates, visual_cues


def test_complete_export_binds_profiles_timeline_and_exact_final_script(tmp_path):
    store, client = project(tmp_path), MicroClient()
    run(store, client)
    calls = list(client.calls)
    value = load_json(store.root / "output/visual_handoff.json")
    assert value["policy"] == POLICY
    assert value["characters"] == store.read()["characters"]
    assert value["source_revision"] == store.pointer()
    assert value["source_sha256"] == digest((store.root / "output/full_novel_audio.txt").read_bytes())
    assert [b["chapter"] for b in value["chapter_boundaries"]] == [0, 1, 2]
    assert value["source_segments"] == load_json(store.root / "output/audio_manifest.json")["segments"]
    assert set(value["visual_cues"]) == set(value["characters"])
    assert value["entity_registry"]["locations"] == value["world"]["locations"]
    spoken = (store.root / "output/full_novel_audio.txt").read_text(encoding="utf-8")
    for cues in value["visual_cues"].values():
        for mention in cues["prose_mentions"]:
            assert spoken[mention["start"]:mention["end"]] == mention["quote"]
    assert load_json(store.root / "output/export.json")["visual_handoff_sha256"] == digest((store.root / "output/visual_handoff.json").read_bytes())
    store.export()
    assert client.calls == calls


def test_old_complete_project_can_supply_verified_snapshot_without_export_writes(tmp_path):
    store = project(tmp_path)
    run(store, MicroClient())
    (store.root / "output/visual_handoff.json").unlink()
    before = {p.relative_to(store.root): digest(p.read_bytes()) for p in store.root.rglob("*") if p.is_file()}
    value = read_project(store.root)
    after = {p.relative_to(store.root): digest(p.read_bytes()) for p in store.root.rglob("*") if p.is_file()}
    assert before == after
    assert value["characters"] == store.read()["characters"]


def test_incomplete_or_different_spoken_edition_cannot_supply_a_visual_cast(tmp_path):
    store = project(tmp_path)
    assert snapshot(store) is None
    run(store, MicroClient())
    with pytest.raises(EngineError) as error:
        snapshot(store, audio_text="Changed spoken words")
    assert error.value.code == "SOURCE_MISMATCH"


def test_name_candidates_are_advisory_and_never_modify_canon():
    characters = {"lam_huyen": {"id": "lam_huyen", "name": "Lâm Huyền"}}
    text = "Lâm Huyền gặp Tề Minh ở Thanh Khê. Tề Minh chờ. Tề Minh đi."
    world = {"locations": {"town": {"id": "town", "name": "Thanh Khê"}}}
    value = cast_candidates(text, characters, world)
    assert value["canon_modified"] is False
    assert [r["text"] for r in value["candidates"]] == ["Tề Minh"]
    assert set(characters) == {"lam_huyen"}
    broken_lines = text.replace("Tề Minh", "Tề\nMinh")
    assert cast_candidates(broken_lines, characters, world)["candidates"][0]["count"] == 3


def test_source_mentions_do_not_invent_appearance_or_age():
    text = "🕯 Lâm Huyền nhìn mẹ. Người cha quay lại."
    cues = visual_cues(text, {"lam_huyen": {"name": "Lâm Huyền"}})["lam_huyen"]
    assert cues["first_mention_char_offset"] == 2
    assert cues["established_visual_attributes"] == {}
    mention = cues["prose_mentions"][0]
    assert text[mention["start"]:mention["end"]] == mention["quote"]
