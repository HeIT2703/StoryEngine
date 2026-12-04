"""Rehydrate complete committed memory without rewriting old checkpoint identities."""

from copy import deepcopy

from .source_memory import add_source_catalog, focus_scope

POLICY = "full_history_v1"


def request_view(store, context, *, focused=False, targeted=False):
    scopes = []
    for key in ("chapter_prefix", "context"):
        scope = context.get(key)
        if isinstance(scope, dict) and type(scope.get("chapter")) is int:
            scopes.append(key)
    root_scope = type(context.get("chapter")) is int and "prior_canon" in context
    if not scopes and not root_scope:
        return context
    records = store.chapter_records()
    packet = deepcopy(context)
    for scope in ([packet] if root_scope else []) + [packet[key] for key in scopes]:
        chapter = scope["chapter"]
        preceding = [{"chapter": row["chapter"], "text": row["text"], "summary": row["summary"]}
                     for row in records if row["chapter"] < chapter]
        scope["prior_chapters"] = preceding
        scope["recent_summaries"] = [{"chapter": row["chapter"], "text": row["summary"]} for row in preceding]
        previous = next((row for row in preceding if row["chapter"] == chapter - 1), None)
        scope["previous_passage"] = previous["text"] if previous else ""
        scope["memory_scope"] = {
            "policy": POLICY, "source_revision": store.pointer(),
            "source_chapters": [row["chapter"] for row in preceding],
            "authority": "Committed prior prose and summaries; only the current draft establishes new state changes.",
            "knowledge_rule": "Author-visible history is not universal character knowledge; obey each character's supported knowledge in prior canon.",
        }
        if focused:
            focus_scope(packet, scope, preceding)
            if targeted and "history_evidence" in scope:
                add_source_catalog(packet, preceding[:-1])
    return packet
