import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from story_manhua.directing import batch_requests, check_requests, load_brief
from story_manhua.engine import source_units
from story_manhua.util import EngineError, atomic_write, digest, dumps


def test_imported_C_brief_pins_source_and_batches_each_request_once(tmp_path):
    text = "Cô bước đi.\n\nĐêm đó, mưa rơi."
    units = source_units(text)
    requests = [
        {
            "id": "night",
            "source_character_start": units[-1]["start"],
            "source_character_end": units[-1]["end"],
            "visual_brief": "Mưa đêm",
            "framing": "Wide",
            "purpose": "Đổi cảnh",
        }
    ]
    brief = {"version": 2, "source_sha256": digest(text), "visual_requests": requests}
    path = tmp_path / "intro.json"
    atomic_write(path, dumps(brief))
    assert load_brief(path, text.encode(), text) == brief
    assert batch_requests(brief, units, units[:1]) == []
    assert batch_requests(brief, units, units[1:]) == requests
    with pytest.raises(EngineError):
        load_brief(path, b"different", "different")
    check_requests([{"directing_request_ids": ["night"]}], requests)
    with pytest.raises(EngineError):
        check_requests([{"directing_request_ids": []}], requests)
    with pytest.raises(EngineError):
        check_requests([{"directing_request_ids": ["unknown"]}], requests)
