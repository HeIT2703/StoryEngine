import pytest

from storyengine_audio.source import bind_excerpt, to_full_A


def test_windows_reference_offsets_map_to_linux_A_without_changing_words():
    full = "Intro.\nCha về.\nMẹ đợi.\n"
    reference = "Cha về.\r\nMẹ đợi.\r\n"
    start = full.index("Cha")
    mapping = bind_excerpt(full, reference, start, len(full))
    assert mapping["method"] == "verified_CRLF_to_LF"
    left = to_full_A(mapping, reference.index("Mẹ"))
    right = to_full_A(mapping, reference.index("Mẹ") + len("Mẹ đợi."))
    assert full[left:right] == "Mẹ đợi."
    assert to_full_A(mapping, len(reference)) == len(full)


def test_content_difference_cannot_be_hidden_as_a_line_ending_change():
    with pytest.raises(ValueError, match="does not match"):
        bind_excerpt("Cha về.\nMẹ đợi.", "Cha đi.\r\nMẹ đợi.", 0, 15)


def test_identity_mapping_preserves_boundaries():
    mapping = bind_excerpt("123 Lâm Huyền.", "Lâm Huyền.", 4, 14)
    assert mapping["method"] == "identity"
    assert to_full_A(mapping, 0) == 4
    assert to_full_A(mapping, 10) == 14
