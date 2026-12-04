"""Existing facts and source coordinates, not automatic interpretation of prose."""

import re
from collections import Counter


def entity_registry(world, boundaries):
    locations = world.get("locations", {})
    if isinstance(locations, list):
        locations = {row["id"]: row for row in locations}
    props = {}
    for boundary in boundaries:
        for identifier, row in boundary["items"].items():
            props.setdefault(identifier, {"id": identifier, "name": row["name"]})
    return {"locations": locations, "props": props}


def visual_cues(text, characters):
    cues = {}
    for identifier, row in characters.items():
        names = [row["name"], *row.get("aliases", [])]
        mentions = []
        pattern = r"(?<!\w)(?:" + "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True)) + r")(?!\w)"
        for match in re.finditer(pattern, text):
            start = max(text.rfind(".", 0, match.start()), text.rfind("\n", 0, match.start())) + 1
            ending = re.search(r"[.!?\n]", text[match.end():])
            end = match.end() + ending.end() if ending else len(text)
            start, end = max(start, match.start() - 180), min(end, match.end() + 240)
            mentions.append({"start": start, "end": end, "quote": text[start:end], "name_start": match.start()})
            if len(mentions) == 3:
                break
        cues[identifier] = {"first_mention_char_offset": mentions[0]["name_start"] if mentions else None,
                            "prose_mentions": mentions,
                            "established_visual_attributes": row.get("visual_attributes", {}),
                            "scope": "Verbatim source pointers, not inferred appearance. Read narrative time/age in context; absent attributes are unspecified."}
    return cues


def cast_candidates(text, characters, world):
    """Advisory name-like strings. Never automatically add/reject story entities."""
    known = {row["name"] for row in characters.values()}
    known.update(alias for row in characters.values() for alias in row.get("aliases", []))
    locations = world.get("locations", {})
    known.update(row["name"] for row in (locations.values() if isinstance(locations, dict) else locations))
    phrases, group, previous, group_start = [], [], 0, 0
    for match in re.finditer(r"[^\W\d_]+", text, re.UNICODE):
        word = match.group()
        capitalized = word[0].isupper() and word[1:].islower()
        if group and (not capitalized or not text[previous:match.start()].isspace() or len(group) == 4):
            if len(group) >= 2:
                phrases.append((" ".join(group), group_start))
            group = []
        if capitalized:
            if not group:
                group_start = match.start()
            group.append(word)
        previous = match.end()
    if len(group) >= 2:
        phrases.append((" ".join(group), group_start))
    counts = Counter(name for name, _ in phrases)
    offsets = {}
    for name, offset in phrases:
        offsets.setdefault(name, offset)
    candidates = [{"text": name, "count": count, "first_char_offset": offsets[name]}
                  for name, count in counts.items() if count >= 3 and name not in known
                  and not any(name in value or value in name for value in known)]
    return {"method": "capitalized_phrase_frequency_advisory_not_NER", "canon_modified": False,
            "candidates": sorted(candidates, key=lambda r: (-r["count"], r["first_char_offset"]))[:30],
            "note": "May include places, titles or ordinary words and miss lowercase/rare names. AI owns cast reconciliation in normal writing/state extraction; this list is never a gate."}
