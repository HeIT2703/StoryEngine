# Focused source and paired scene pilots

Use `run --request-memory focused` or `init --request-memory focused` for a new
project. Config pins `focused_sources_v2`; resume reads that pin. Omit the flag
or set `--request-memory full` for a control. Existing v1 checkpoints use their
saved contract. V2 adds exact paragraph requests and scoped prose repair.
See [NTT_ADAPTIVE.md](NTT_ADAPTIVE.md) for the current v2 behavior.

Writing and local review keep prior canon, all chapter summaries, the complete
preceding chapter and the current prose required by the role. When the registry
or an editorial quote refers to an earlier source, the request includes exact
paragraphs with chapter SHA-256, paragraph IDs and character offsets. Registry
matches select leads, not facts. If the model needs omitted evidence, it can
request source paragraphs first, then full history if the excerpts are insufficient.
The ledger records the dispatches. The local-memory policy maintains whole-manuscript audit coverage.

Since 4.11.1, a provider context rejection during a final paragraph edit can
retry once with the linked source excerpts, including for a project that uses
full history by default. The complete chapter, neighboring prose and prior
canon are still present. If the editor needs an omitted passage and the full
request has already been rejected, retain that finding and the saved edition.
No other task adopts focused history through this recovery.

Focused canon extraction relies on the current chapter and complete canon.
Reports of a possible item location are stored as attributed knowledge.
Verified custody uses an existing person or place ID. During final editing the
evidence-backed extraction can be replayed if the original chapter is identical,
its extraction input hash matches, its state needed no repair and its delta
still validates in the current state. Literary QA and the final manuscript audit
keep their separate roles and do not inherit a pass from a reused delta.

Run the separate `--pilot-pair-beats` option for a second comparison. A pair
must be adjacent, share its location and cast, and occur before the final chapter.
The two scene outputs must occupy their exact indices. Schema, output or upstream
context errors can return the rest of that chapter to individual scene calls.
The ordinary literary QA and individual repair paths still inspect both scenes.

Compare planned and actual input by role, number of expanded requests, repaired
scenes, source-supported continuity, unresolved IDs and the selected edition.
Small test fixtures validate behavior and some evidence coverage. Judge release
quality on complete chapters and a full manuscript before enabling either pilot
as the default. The host repo also has an isolated `docs/novel-sol-pilot-routing.json`
for a separate A-only comparison of Sol Medium with Sol High for canon repair.
