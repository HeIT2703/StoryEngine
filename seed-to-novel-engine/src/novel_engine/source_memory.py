"""A source-bound view for scene work. Full history stays available on request."""

import re
from copy import deepcopy

from .prose_patch import paragraphs
from .source_ranges import index_chapters, source_rows, validate_ranges
from .util import EngineError, digest, dumps

POLICY = "focused_sources_v1"
TARGETED_POLICY = "focused_sources_v2"
POLICIES = {POLICY, TARGETED_POLICY}
ROLES = frozenset({"beat_writer", "beat_pair", "beat_repair", "literary_qa", "final_scene_patch",
                   "scene_boundary_patch", "scene_repair_patch_v2"})

GUIDANCE = """
The chapter scope contains complete prior canon, all prior summaries, the previous
chapter's prose and source excerpts from older chapters. A summary and a plan do
not replace prose evidence for a disputed event. Judge the current text and use
the excerpts to verify earlier setups, rules, custody, time and who learned what.
When an omitted passage could change your decision, return result=null and a short,
specific missing_source reason naming the event, rule or chapter to inspect.
Otherwise return the normal task object in result and missing_source="".
"""

TARGETED_GUIDANCE = """
Use the current prose, prior canon, chapter summaries and verbatim source excerpts.
Only actual prose or verified canon establishes past events. If an omitted
passage could change the result, request only the necessary ranges from
omitted_chapter_paragraph_counts. Within each chapter the paragraph IDs are
p00001, p00002, and so on. Example:
{"result":null,"missing_source":"Verify the original key transfer.",
"source_ranges":[{"chapter":2,"first_paragraph":"p00010","last_paragraph":"p00013"}]}
An empty source_ranges with a specific missing_source reason requests full
history only if the missing source cannot be localized or the exact excerpts
already supplied are insufficient. When source_request_stage="expanded", another
targeted request is unavailable. For a finished result, return the normal task
object in result, missing_source="" and source_ranges=[].
"""


def focus_terms(packet, scope):
    current = scope.get("current_chapter", {})
    beat = packet.get("beat_plan", {})
    focus = dumps({
        "plan": beat or packet.get("beat_plans") or current,
        "chapter_text": packet.get("chapter_text", packet.get("chapter_beats",
                                packet.get("paragraphs", packet.get("boundary_beats", "")))),
        "review": packet.get("literary_qa", {}),
        "edit": scope.get("editorial_revision", {}).get("current_change", {}),
    }).casefold()
    issue_text = dumps({
        "review": packet.get("literary_qa", {}),
        "edit": scope.get("editorial_revision", {}).get("current_change", {}),
    })
    quotes = {phrase.casefold() for phrase in re.findall(r'[“«]([^”»\n]+)[”»]', issue_text)}
    quotes.update(phrase.casefold() for phrase in re.findall(r'\\"([^"\\\n]+)\\"', issue_text))
    labels = set()
    registries = (
        scope.get("character_profiles", {}),
        scope.get("prior_canon", {}).get("items", {}),
        scope.get("prior_canon", {}).get("threads", {}),
    )
    for registry in registries:
        for identifier, entry in registry.items():
            label = (entry.get("name") or entry.get("title") or entry.get("promise") or "").strip().casefold()
            if label and (label in focus or f'"{identifier.casefold()}"' in focus):
                labels.add(label)
    return labels, quotes


def source_excerpt_index(records, labels, quotes):
    """Keep verbatim quote matches and first/latest mentions for each active label."""
    selections = {}
    mentions = {}
    for row in records:
        for block in paragraphs(row["text"]):
            text = block["text"].casefold()
            key = (row["chapter"], block["id"])
            source = {"chapter": row["chapter"], **block}
            for label in labels:
                if label in text:
                    mentions.setdefault(label, [source, source])[1] = source
            if any(quote in text for quote in quotes):
                selections[key] = source
    for pair in mentions.values():
        for source in pair:
            selections[(source["chapter"], source["id"])] = source
    selected_chapters = {number for number, _ in selections}
    hashes = {row["chapter"]: digest(row["text"]) for row in records if row["chapter"] in selected_chapters}
    return [{**selections[key], "chapter_sha256": hashes[key[0]]} for key in sorted(selections)]


def focus_scope(packet, scope, preceding):
    """Select against the exact source edition, before stripping old chapter bodies."""
    older = preceding[:-1]
    if not older:
        return
    labels, quotes = focus_terms(packet, scope)
    excerpts = source_excerpt_index(older, labels, quotes)
    summaries = [{"chapter": row["chapter"], "summary": row["summary"]} for row in older]
    prior = [*summaries, preceding[-1]]
    if len(dumps({"prior": prior, "excerpts": excerpts})) >= len(dumps(preceding)):
        return
    scope["prior_chapters"] = prior
    scope["history_evidence"] = excerpts
    scope["memory_scope"].update(
        policy=POLICY,
        full_prose_chapters=[preceding[-1]["chapter"]],
        authority="The original chapter offsets identify the supplied verbatim excerpts.",
    )
    packet["source_memory_contract"] = POLICY


def add_source_catalog(packet, omitted):
    if not omitted:
        return
    counts = {str(row["chapter"]): len(paragraphs(row["text"])) for row in omitted}
    counts = {chapter: length for chapter, length in counts.items() if length}
    if counts:
        packet.setdefault("omitted_chapter_paragraph_counts", {}).update(counts)
        packet["source_memory_contract"] = TARGETED_POLICY
        packet["source_request_stage"] = "initial"


def validate_request(packet, ranges):
    if ranges and packet.get("source_request_stage") == "expanded":
        raise EngineError("MODEL_SCHEMA", "Additional ranges were supplied; return a result or a full-source reason")
    validate_ranges(ranges, packet.get("omitted_chapter_paragraph_counts", {}))


def expand_ranges(store, packet, ranges, reason):
    expanded = deepcopy(packet)
    requested_chapters = {row["chapter"] for row in ranges}
    index = index_chapters([row for row in store.chapter_records() if row["chapter"] in requested_chapters])
    rows = source_rows(index, ranges)
    ids = {block["id"] for row in rows for block in row["paragraphs"]}
    for scope in (expanded, expanded.get("chapter_prefix", {}), expanded.get("context", {})):
        if "history_evidence" in scope:
            scope["history_evidence"] = [
                row for row in scope["history_evidence"] if f"c{row['chapter']:02d}-{row['id']}" not in ids
            ]
    expanded["requested_sources"] = rows
    expanded["source_request_stage"] = "expanded"
    expanded["source_request_reason"] = reason
    return expanded


def response(value):
    """Unwrap a scoped result, or return the agent's request for full history."""
    reason = value["missing_source"].strip()
    if value["result"] is None and reason:
        return {}, reason
    if value["result"] is not None and not reason and not value.get("source_ranges"):
        return value["result"], ""
    raise EngineError("MODEL_SCHEMA", "Supply either the task result or a specific missing source reason")


def extraction_view(context):
    packet = deepcopy(context)
    for scope in (packet, packet.get("chapter_prefix", {}), packet.get("context", {})):
        for key in ("memory_summary", "editorial_revision", "memory_scope"):
            scope.pop(key, None)
    packet["custody_evidence_rule"] = (
        "Record an unverified report, suspicion or predicted location as attributed knowledge. "
        "Declare or update custody only when the narrator establishes it or an on-page action "
        "verifies it. Verified custody uses a registered character or location ID."
    )
    return packet
