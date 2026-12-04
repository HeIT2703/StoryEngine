# Source-resolved visual contracts (3.7.1; maintained in 3.8)

New 3.8 semantic projects additionally use [CINEMATIC_COVERAGE.md](CINEMATIC_COVERAGE.md):
director v6, shots v7, patch v3 and plan editor v2. Their scene moments and English
captions extend the same source/resume invariants below. Existing projects keep the
v5/v6/v2/v1 contracts and caches; installing the update does not regenerate old images.

New semantic projects pin `scene_contract_policy=source_resolved_v1`. Existing projects
retain their original schema, source indices, conditioning and images. Never edit a
saved config to opt in or silently relink a generated frame.

The director proposes source-indexed scenes. A text editor independently reads the
actual source before any portrait/GPU work and can replace mistaken scene groups.
Eligible cast/props include things revealed later in the scene; referenced_entities
marks offscreen mentions and effects, not an instruction to draw those people/objects.
Code validates the declared relationships, never decides narrative meaning.
The director returns one state_updates list with exact source times. Code partitions
entry versus events without changing those times; later facts are never shifted to
scene entry merely to repair a schema field. The editor sees the compiled time scopes.

The selected v6/v7 workers choose source ranges and the depicted instant, write complete
MOSS captions/Layouts, and can return plan_challenges with source-unit evidence. A
challenge is NOT a format error. The owner drains current workers, asks the pinned
base-model editor to resolve it and restarts uncommitted jobs under the new plan hash.
The committed prefix remains exact; a straddling scene must split at that frontier.
Resolutions are durable, with two opportunities per source issue across resumes.
A storage batch can contain unrelated issues. Stable issue identity uses its exact
global disputed ranges; changed wording does not reset it. Legacy issue identities
are derived from their saved challenges without rewriting old receipts.
Plan versions live in scene-plans/; the manifest exposes review/resolution history.

The v6 model does not copy scene_id, idea_index, quotes or document offsets. Engine
derives them from valid agent-selected ranges and the reviewed plan. Hidden-face
framing excludes face references. Invalid rows receive scene_shot_patch_v2 repairs;
valid row text stays byte-identical. Grouping/root errors may need a complete board
repair. A call plus two repairs is journaled in calls/row-repairs/; resume reuses the
merged result or reports exhaustion without resetting the budget. Transport failures,
plan challenges and source/schema rejection remain distinct.

Source-resolved execution uses scene_bounded_v2 for pending work, including resumes of
3.6 projects. Outer board numbers and all committed frames remain exact. Each pending
board is authored as tasks bounded by BOTH the reviewed scene and spoken segment.
Compatible sentences still share frames; titles and transition narration stay covered
without requiring a dedicated image per sentence. Each task carries its exact inclusive
range. Local scene fingerprints allow unchanged jobs to survive edits elsewhere.
Legacy accepted jobs can also survive a changed global plan stamp: their full local
packet must match, the journal filename must verify config/runtime/reference hashes,
and today's source checker must accept the old raw response. No source or prompt is
rewritten to manufacture a cache hit. Usage reports distinguish this reuse.

Row patches splice a nonempty list of frames per bad row, preserving every good row
verbatim. Original call plus two repairs is durable for an identical source case. On
exhaustion the owner revalidates and preserves good rows, then authors only missing
source ranges. Repeated exact ranges are validated as a complete frame group so
valid separate moments are not discarded by checking each view in isolation.
Root syntax/shape failures no longer partition the source. Source/coverage failures
may partition the range into smaller tasks if no row can be retained. Every descendant
owns strictly fewer source units and inherits the case's two repair opportunities;
budgets are never reset on resume or merely by adding KEEP feedback. See OPERATIONS.md.
Recovery journals live in calls/task-recoveries and are counted in usage_report.json.
Exhaustion at one source unit returns STORYBOARD_BLOCKED with its precise cause and
automatic_resume=false; it does not fabricate an illustration or advise a blind retry.
An upgrade changes the task/repair protocol explicitly; original exhausted journals
remain evidence. Accepted exact-task legacy boards can be revalidated and reused.

Preflight still reads the full story. A worker dispute sends the editor the complete
affected scenes plus explicit neighboring context, not another full-novel packet.
The editor can replace only those scenes and must preserve the committed prefix.
Engine errors leave the MCP context cleanly and retain their domain code/details;
they are not reported as an image-transport ExceptionGroup.

Intro scenes have opening_cuts (source, camera, emotion and purpose), guided by estimated
timing. Each planned view gets a frame. There is no fixed image quota, prose ceiling
or exact-duration rejection. Compatible main-story narration can still share an image.

For new Visual3.11 projects, [COHERENT_CAST.md](COHERENT_CAST.md) packs all available
visible face identities in authored order. The focal-two rules below describe older
pinned projects, not a two-person ceiling on the new policy.

cpu_focus_reference_v2 separates the text author's full cast gallery from MOSS's two
actual focal-face inputs. conditioning_focus selects important visible faces while
retaining ALL source-required actors and their exact appearance in the prompt. The
generator never receives a multi-row contact sheet. Canonical PNGs remain intact;
CPU portrait derivatives have provenance. Receipts disclose conditioned/text-only
actors. Side-by-side references are still whole-image semantic guidance, not identity
locking. One generation per asset, no image QA and no rerolls remain unchanged.

manual_review.html shows narration, directing metadata and the actual MOSS input.
Manifests/receipts retain cut IDs, reference selection and merged repair trace hashes.
Completion does not certify image content, exact faces, counts, text or anatomy.
