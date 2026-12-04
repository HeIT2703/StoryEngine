"""Bind local reference offsets to an immutable A span, including line endings."""

from __future__ import annotations

from bisect import bisect_left


def bind_excerpt(full_text: str, reference: str, start: int, end: int) -> dict:
    if not 0 <= start <= end <= len(full_text):
        raise ValueError("Invalid A excerpt boundaries.")
    expected = full_text[start:end]
    if expected == reference:
        removed = []
        method = "identity"
    elif expected == reference.replace("\r\n", "\n"):
        removed = [
            i for i, char in enumerate(reference[:-1]) if char == "\r" and reference[i + 1] == "\n"
        ]
        method = "verified_CRLF_to_LF"
    else:
        raise ValueError("Reference content does not match the pinned A excerpt.")
    return {
        "method": method,
        "A_start": start,
        "A_end": end,
        "reference_characters": len(reference),
        "removed_CR_positions": removed,
        "offset_unit": "unicode_codepoint",
    }


def to_full_A(mapping: dict, reference_boundary: int) -> int:
    if not 0 <= reference_boundary <= mapping["reference_characters"]:
        raise ValueError("Reference boundary is out of range.")
    return (
        mapping["A_start"]
        + reference_boundary
        - bisect_left(mapping["removed_CR_positions"], reference_boundary)
    )
