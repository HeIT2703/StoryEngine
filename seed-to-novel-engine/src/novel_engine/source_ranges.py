"""Resolve exact chapter paragraph ranges against a single immutable manuscript."""

from copy import deepcopy

from .prose_patch import paragraphs
from .util import EngineError, digest

RANGE_SCHEMA = {
    "type": "object",
    "properties": {
        "chapter": {"type": "integer", "minimum": 1},
        "first_paragraph": {"type": "string", "pattern": "^p[0-9]{5,}$"},
        "last_paragraph": {"type": "string", "pattern": "^p[0-9]{5,}$"},
    },
    "required": ["chapter", "first_paragraph", "last_paragraph"],
    "additionalProperties": False,
}


def catalog(index):
    return {str(chapter): len(blocks) for chapter, blocks in sorted(index.items()) if blocks}


def validate_ranges(ranges, available):
    validated = {}
    for row in ranges:
        chapter = row["chapter"]
        first = int(row["first_paragraph"][1:])
        last = int(row["last_paragraph"][1:])
        if not 1 <= first <= last <= available.get(str(chapter), 0):
            raise EngineError(
                "MODEL_SCHEMA",
                f"Source range c{chapter:02d} {row['first_paragraph']}–{row['last_paragraph']} is outside the supplied catalog",
            )
        validated.setdefault(chapter, set()).update(range(first - 1, last))
    return validated


def index_chapters(chapters):
    result = {}
    for row in chapters:
        chapter = row["chapter"]
        sha = digest(row["text"])
        result[chapter] = [
            {**block, "id": f"c{chapter:02d}-{block['id']}", "chapter_sha256": sha}
            for block in paragraphs(row["text"])
        ]
    return result


def source_rows(index, ranges):
    selected = validate_ranges(ranges, catalog(index))
    return [
        {"chapter": chapter, "paragraphs": [deepcopy(index[chapter][n]) for n in sorted(indices)]}
        for chapter, indices in sorted(selected.items())
    ]
