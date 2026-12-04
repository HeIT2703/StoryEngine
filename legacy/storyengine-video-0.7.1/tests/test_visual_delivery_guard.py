import pytest

from storyengine_video.util import EngineError
from storyengine_video.visual_delivery import validate


def board():
    return {"phase": "COMPLETED_UNREVIEWED", "storyboard_complete": True,
            "all_source_units_planned": True, "frames": [{"image": "real.png",
                "source_character_start": 0, "source_character_end": 12}]}


def test_interrupted_visuals_are_rejected_before_production_import():
    value = board()
    value.update(phase="INTERRUPTED", pipeline_error={"code": "MODEL_SCHEMA"})
    with pytest.raises(EngineError) as error:
        validate(value, "Hello world.")
    assert error.value.code == "VISUAL_INCOMPLETE"


def test_missing_tail_is_detected_even_if_legacy_manifest_claims_complete():
    with pytest.raises(EngineError):
        validate(board(), "Hello world. More story.")
    preview = validate(board(), "Hello world. More story.", allow_partial=True)
    assert preview["mode"] == "partial_preview" and not preview["ready_for_production"]
    assert validate(board(), "Hello world.")["ready_for_production"]
