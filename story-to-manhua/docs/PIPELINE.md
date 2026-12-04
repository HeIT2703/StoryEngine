# Visual3.15.0: character-first semantic scene pipeline

Đọc [UPGRADE_3_15.md](UPGRADE_3_15.md) cho policy mới: anchor do agent chọn, ngoại
hình theo crop, frame v8, trạng thái nhẹ và prefetch director/editor input-bound.
Mô tả luồng nền và tương thích các dự án cũ bên dưới vẫn áp dụng.

Read [OPERATIONS.md](OPERATIONS.md) for the current supervisor, local failure scope,
immutable render snapshots and shared repair cases. Version-specific lower sections
retain legacy storage contracts; they do not override current model routing.

New projects default to `scene_pipeline_v3` with `semantic_beat_v2`. The source remains
the exact final A spoken script, with its source-bound canon and timeline. Compatible
sentences can hold one frame; meaningful cuts are chosen by AI. No local prompt/shot/actor cap
or image QA/regeneration is introduced.

Current Docker routing explicitly selects NTT gpt-6.1-sol/medium for every B role,
including design, director, editor and shot workers. Without a routing file, new
projects use the Sol/medium worker profile while director/bible retain the base
model; existing projects retain their pinned profile until explicitly overridden.
See [MODELS.md](MODELS.md) for precedence, cache/usage and coordinator isolation.
Read [SEMANTIC_SHOTS.md](SEMANTIC_SHOTS.md) for grouping, stronger opening acting,
source-supported text/thoughts, frame-scoped prompts and the manual review page.
The detailed per-sentence rules below describe pinned sentence_idea_v1 projects;
they are not a demand to create separate images for every new semantic sentence.

## Execution and quality responsibility

1. Import A canon and derive the canonical visual bible once, retaining A IDs/names and
   separating story facts from explicitly unspecified production design choices.
2. The AI director reads the whole script and authors contiguous scene ranges, timeline,
   location, age/costume cast, spatial/lighting setup and source-indexed continuity facts.
   Prior committed staging is immutable. Code checks IDs, ranges and coverage only.
3. Generate the required canonical white-background character PNGs, including an identity
   base before later age variants. The saved originals remain the identity references.
4. Independent text workers read frozen scene contracts, relevant canonical profiles,
   their full source batch, A boundary state and the actual packed portrait PNGs. They
   author final detailed image staging, camera/acting/contact and source-linked shots.
   Source quotes map mechanically to exact offsets. Missing portraits are an honest text
   fallback, never a claim that identity was image-conditioned.
5. Four isolated Codex text workers pull from a shared work queue. A worker immediately
   takes the next batch when its response is ready, independently of GPU work and of an
   earlier batch still waiting for a response. Completed responses stay in provider caches.
   Only the owner commits boards in source order and dispatches GPU requests. MOSS renders
   the committed prefix while later text workers continue; the GPU queue stays serialized.
6. New semantic prompts are self-contained AI staging, plus visible identity mapping,
   source-current state and rendering. Full shared setup and habitual/neutral identity
   prose are not appended to override the current acting. Legacy v3 retains its old
   assembly. Code makes no artistic assessment; there is no second prompt rewrite.

Faces can change expression and gaze while preserving geometry. Hands-only/rear/silhouette
shots do not receive a face PNG or force a face into frame. Reference positions identify
people, not their positions on screen. The MOSS input is one scene, never a reference grid
to reproduce. Detail follows the actual source moment and crop, without padding or a word
quota. All creative/content judgments remain the AI's responsibility.

## Effort and scheduling

The explicit Docker provider route takes precedence: all B roles currently use
NTT Sol/medium. Without routing, legacy role effort can remain high for bible/director
and medium for shot/prompt implementation; `--uniform-effort` then selects the parent
effort. Engine active-request deadlines stay disabled, including legacy configs.
`--pipeline-workers 4` is the default API scheduling width; it does not cap project content.
The GPU queue stays serialized. Independent jobs never read a partially changed scene
plan. A local source issue holds its dependencies while independent jobs drain into
durable caches/staging before editor revision. Fatal integrity or service failures stop
new dispatch; supervised run/resume waits for recoverable services. Native progress reports worker assignments, ready/queued/completed jobs
and peak active text jobs. Checkpoints refresh this snapshot during normal engine/GPU
progress without letting text workers write project state.

## Existing projects and samples

An old project resumes its legacy contract by default. Existing v3 configs retain their
pinned scheduling width. `resume --pipeline-workers 4` stores a state-only worker override
without changing the original project configuration/hash, text content or generated assets.
Legacy projects need `--upgrade-workflow` together with that flag. `resume --upgrade-workflow` opts a
visual_beats_v2 project into the new scheduler through a state override, preserving the
original config/hash, boards and image receipts. Old board IDs/batch boundaries remain;
only missing boards use the new direct-staging contract. Existing generated assets are
never dispatched again. A response lost after GPU dispatch is looked up by the original
request ID. No request lookup success is fabricated.

Explicit `--max-shots` samples use the retained incremental sample path and create only
needed variants. A full production request has no sample flag. `plan` requires text AI
but no MCP/GPU. A previously planned project can later render from the saved staging.

No live speed or image-quality improvement is claimed from offline fixtures. Compare
full coverage, prompt specificity, character/timeline/prop consistency and actual stage
timings on the same source before publishing speed/quality claims.

## Source IDs, recovery and time scopes

Worker source units contain `id` and `text`. Their document character offsets remain
local for quote/timing resolution. Every shot has `source_start = source_end = unit.id`;
idea ordinals restart within each unit. A legacy exact `(unit.start, unit.end)` pair can
be mapped to that unit only when the pair is unique and its quote belongs to that unit.
Valid ID ranges take precedence over accidental numeric collisions with offsets. Neither
nearest-ID guessing nor quote-based reassignment to another sentence is permitted.

The engine normalizes a copy and retains the raw response. Scene/cast/age/props, update
scope, complete coverage, ordering and exact quotes still pass their full validators.
Committed frames are checked before rendering and are never silently remapped on resume.

An event in the current sentence may occur after an earlier idea in that sentence. The
engine excludes that entity's stale preceding state without blindly inserting its final
outcome; AI-authored staging/updates specify the actual instant. Later events and other
timelines are not current state. Canonical wardrobes describe baseline appearance; later
injury/blood/bandage/damage belongs to the relevant source event rather than a default PNG.

One initial text call plus two targeted format repairs remains the AI repair policy.
Repairs receive the prior response and failing field/actual/expected details. A rejected
response is retained for accounting but bypassed as an accepted hot cache. On upgrade,
historical shot responses can be reused only with identical complete task context,
model/provider/effort, Codex version and ordered image hashes, then current validation.

`calls/validations` records source acceptance/rejection and metadata normalization;
`calls/raw_responses` retains new dispatch outputs independently of the hot cache.
Usage distinguishes transport returns, source checks, AI format repairs and cache reuse.
Historical calls lacking those records remain unmeasured at that layer.

The owner publishes a worker failure immediately in `pipeline_error` and
`pipeline_progress.failed_text_jobs`, even while valid rendering is still in progress.
Successful shutdown does not set the error-only `text_dispatch_stopped` flag.

## Durable storage and monitoring (3.2)

Asset mutations use checksummed per-key receipts in `.asset-checkpoints/`, bound to the
immutable config hash and a monotonic checkpoint sequence. Project.read overlays only
receipts newer than the full state snapshot, in sequence order. Persist the request ID
and generation_started before any GPU call; persist metadata after the original PNG
is atomically saved. Old snapshots therefore recover uncertain requests without another
generation. Later snapshots supersede earlier receipts; moving a project includes this
directory. All writes remain atomic; transient sharing/permission rename failures receive
bounded local I/O retries without deleting the previous good file.

Existing PNGs retain hash verification and do not rewrite unchanged state. Snapshot/export
refresh is periodic (30 seconds during asset updates) and at stage/batch boundaries; each
asset receipt is durable immediately. This cadence is not a content, model or run limit.
Conditioning PNGs are content-addressed and reused byte-for-byte. Native progress flushes
immediately, including image saves, so silent buffered stdout cannot mislead the observer.
Wait in tools/code rather than generating model heartbeat messages. Final usage includes
backend image durations and current-process checkpoint/export timings, separately from
cumulative model dispatch duration.

V3 exports leave a missing frame at its exact source cue; they do not suggest an earlier scene image as a substitute for another sentence or action.
# MOSS prompt policy 3.5

New semantic projects use scene_shots_v5 and moss_caption_layout_v1 inside the existing
parallel scene pipeline. The worker writes a caption or positioned Layout in the same
call. Code checks coordinates/source coverage, compiles Layout and maps real reference
slots, without another AI pass or appended full state/identity/style blocks. See
[MOSS_PROMPTS.md](MOSS_PROMPTS.md). Existing v3/v4 projects retain their pinned policies.

