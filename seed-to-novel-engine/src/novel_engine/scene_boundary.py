"""Locate possible replays and apply agent-authored edits on a scene junction."""

import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher

from .prose_patch import apply_edits, paragraphs
from .util import EngineError, clean_prose


def repeated_blocks(left, right):
    left_ids = defaultdict(list)
    for block in paragraphs(left):
        left_ids[" ".join(block["text"].split())].append(block["id"])
    evidence = []
    for block in paragraphs(right):
        key = " ".join(block["text"].split())
        # Ignore common short replies and cues when locating replay candidates.
        if len(key) >= 35 and key in left_ids:
            evidence.append({"left_ids": left_ids[key], "right_id": block["id"]})
    if len(evidence) < 2:
        return []
    return evidence


def _units(blocks):
    for block in blocks:
        text = unicodedata.normalize("NFC", block["text"]).casefold()
        seen = set()
        for part in (text, *re.split(r"[.!?…]+", text)):
            tokens = tuple(re.findall(r"\w+", part))
            if len(tokens) >= 9 and tokens not in seen:
                seen.add(tokens)
                yield block["id"], tokens


def _anchors(tokens):
    return set(zip(tokens, tokens[1:], tokens[2:]))


def _possible_replays(left, right=None):
    """Suggest source locations; only the editor decides if a replay is a defect."""
    index = defaultdict(list)
    left = list(_units(left))
    for i, (_, words) in enumerate(left):
        for anchor in _anchors(words):
            index[anchor].append(i)
    internal = right is None
    matches = {}
    for right_index, (right_id, words) in enumerate(left if internal else _units(right)):
        shared = defaultdict(int)
        for anchor in _anchors(words):
            for i in index[anchor]:
                if not internal or i < right_index:
                    shared[i] += 1
        for i, count in shared.items():
            left_id, before = left[i]
            if (internal and left_id == right_id) or count < 3:
                continue
            if 2 * min(len(before), len(words)) / (len(before) + len(words)) < 0.8:
                continue
            ratio = SequenceMatcher(None, before, words, autojunk=False).ratio()
            # A distinctive sentence can retain its wording while gaining a
            # clause. Keep that case even when the symmetric score drops.
            substantial_overlap = count >= 8 and count >= 0.6 * min(len(before), len(words))
            if ratio >= 0.8 or (ratio >= 0.65 and substantial_overlap):
                pair = left_id, right_id
                matches[pair] = max(matches.get(pair, 0), round(ratio, 3))
    # Send compact locators, not a copy of paragraphs already in the request.
    ordered = sorted(matches.items(), key=lambda match: (-match[1], match[0]))
    return [{"earlier_paragraph": a, "later_paragraph": b, "similarity": score}
            for (a, b), score in ordered[:8]]


def candidates(beats):
    result = []
    for left in range(1, len(beats)):
        if str(left) not in beats or str(left + 1) not in beats:
            continue
        a, b = (beats[str(k)]["beat_text"] for k in (left, left + 1))
        exact = repeated_blocks(a, b)
        nearby = _possible_replays(paragraphs(a), paragraphs(b))
        if exact or nearby:
            result.append({
                "beat_indices": [left, left + 1],
                **({"literal_matches": exact} if exact else {}),
                **({"replay_matches": nearby} if nearby else {}),
            })
    return result


def editorial_hints(beats, preceding_chapter):
    hints = [{"scope": "adjacent_beats", **row} for row in candidates(beats)]
    for index, beat in beats.items():
        matches = _possible_replays(paragraphs(beat["beat_text"]))
        if matches:
            hints.append({"scope": "same_beat", "beat_indices": [int(index)], "replay_matches": matches})
    if preceding_chapter and "1" in beats:
        previous = paragraphs(preceding_chapter)[-8:]
        opening = paragraphs(beats["1"]["beat_text"])[:8]
        matches = _possible_replays(previous, opening)
        if matches:
            hints.append({"scope": "previous_chapter_to_opening", "beat_indices": [1], "replay_matches": matches})
    return hints


def revised_beats(beats, indices, edits):
    grouped = defaultdict(list)
    previous_beat = indices[0]
    for edit in edits:
        index = edit["beat_index"]
        if index not in indices or index < previous_beat:
            raise EngineError("MODEL_SCHEMA", "Boundary patch must address its two beats in order")
        grouped[index].append(edit)
        previous_beat = index
    return {
        str(index): {**beats[str(index)], "beat_text": clean_prose(
            apply_edits(beats[str(index)]["beat_text"], grouped[index]))}
        for index in indices
    }
