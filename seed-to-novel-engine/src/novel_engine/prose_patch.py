"""Apply agent-authored paragraph edits without re-generating untouched prose."""

import re
from difflib import SequenceMatcher

from .util import EngineError

POLICY = "paragraph_edits_v1"


def paragraphs(text):
    return [
        {"id": f"p{n:05d}", "text": match.group(), "start": match.start(), "end": match.end()}
        for n, match in enumerate(re.finditer(r"\S[\s\S]*?(?=\n[ \t]*\n|\Z)", text), 1)
    ]


def apply_edits(text, edits):
    blocks = paragraphs(text)
    lookup = {block["id"]: (n, block) for n, block in enumerate(blocks)}
    spans, previous = [], -1
    for edit in edits:
        if edit["first_paragraph"] not in lookup or edit["last_paragraph"] not in lookup:
            raise EngineError("MODEL_SCHEMA", "Prose edit refers to an unknown paragraph ID")
        first, a = lookup[edit["first_paragraph"]]
        last, b = lookup[edit["last_paragraph"]]
        if first <= previous or last < first:
            raise EngineError("MODEL_SCHEMA", "Prose edits must be ordered, disjoint paragraph ranges")
        previous = last
        spans.append((a["start"], b["end"], edit["replacement"]))
    for start, end, replacement in reversed(spans):
        text = text[:start] + replacement + text[end:]
    if not text.strip():
        raise EngineError("MODEL_SCHEMA", "Prose edits cannot remove the entire chapter")
    return text


def remap_beat_spans(before, after, spans):
    """Carry pauses across exact surviving paragraphs; omit ambiguous boundaries."""
    if before == after:
        return spans
    old, new = paragraphs(before), paragraphs(after)
    old_text = [block["text"].rstrip() for block in old]
    new_text = [block["text"].rstrip() for block in new]
    repeats_old, repeats_new = {}, {}
    for body in old_text:
        repeats_old[body] = repeats_old.get(body, 0) + 1
    for body in new_text:
        repeats_new[body] = repeats_new.get(body, 0) + 1
    align = SequenceMatcher(a=old_text, b=new_text, autojunk=False)
    starts, ends = {}, {}
    for a, b, length in align.get_matching_blocks():
        for i in range(length):
            body = old_text[a + i]
            if repeats_old[body] != 1 or repeats_new[body] != 1:
                continue
            starts[old[a + i]["start"]] = new[b + i]["start"]
            ends[old[a + i]["start"] + len(body)] = new[b + i]["start"] + len(body)
    return [{**span, "source_start": starts[span["source_start"]], "source_end": ends[span["source_end"]]}
            for span in spans if span["source_start"] in starts and span["source_end"] in ends]
