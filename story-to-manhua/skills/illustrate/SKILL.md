---
name: illustrate
description: Adapt a completed Novel project or story into canonical character references and expressive MOSS anime images, grouping compatible narration into source-linked frames and an editing timeline. Use for illustrated adaptation, not novel writing or final video rendering.
---

Use the user's isolated Codex Docker, Python `/opt/novel-venv/bin/python`, workspace
`/workspace`. Find this plugin's `scripts/illustrate.py`. Preserve its model, provider,
auth, history and home volume. Manage plugins only with Docker's Codex commands.
An illustration request authorizes the run. Resolve routine choices from the source.
An explicit STORYENGINE_ROUTING_FILE authorizes the provider/effort choices in that
profile; read ../../docs/HYBRID_AND_PARTITIONS.md for Sol/ProxyPal routing, source-part
checkpoints, rendering waves and the read-only task-file fallback. Unplanned cinematic
resumes use these waves; existing accepted plans/images retain their original layout.

Prefer `--novel-project <A-project>`: import A's exact final spoken script, source hash,
revision, canonical characters, locations and props. The image launcher can mount A's
channel read-only as `/novel`; use that path only when it is actually mounted. A and B
in the same workspace use `/workspace/projects/...`. A portable export uses
`--story-file <full_novel_audio.txt> --handoff-file <visual_handoff.json>` and verifies
source binding, without claiming verification against an absent revision tree. Use
`--story-file` alone only for genuinely independent stories. Create B outside the plugin.

    /opt/novel-venv/bin/python <plugin>/scripts/illustrate.py run --project /workspace/illustrations/<name> --novel-project /workspace/projects/<name>

Full production has no `--max-shots`. Add it only for an explicitly requested cumulative
scene sample; portraits are outside that count. New samples retain the incremental sample
path and only create needed variants/base identities. Resume the same project to extend it.

## Visual 3.17 pipeline

For new NTT production, select `--text-model-profile ntt-sol-tiered-v1`.
This profile uses NTT `gpt-6-sol/medium` for visual evidence extraction and body
shot tasks with fewer than three named characters. It uses `gpt-6.1-sol/medium`
for final entity design, director, plan review, opening, crowded shot tasks and
repairs. Existing projects retain their pinned profiles. The compact packet
retains exact source text, full output schema, field guide and worked example.
Decode shared table fields per row. After a dropped stream, director and plan
review use the supervisor's durable restart. Other roles have one CLI stream reconnect.

Visual design uses a 200,000 token request budget with a conservative local
estimate. Read ../../docs/EFFICIENCY.md for recovery from provider context rejection.
The engine covers the entire source across checked ranges, then designs each
category together. Keep completed category and source range receipts on resume.

Read ../../docs/UPGRADE_3_15.md for new A-linked projects. They pin
parallel_visual_categories_v2, agent_anchor_crop_identity_v2, visible_crop_scene_v1,
durable_status_periodic_exports_v1 and reviewed_prefix_prefetch_v1. Older projects
keep their original policies, schemas and assets. Never edit config to migrate them.
For new cast design choose anchor_variant_id as the principal on-screen identity;
age order must not make an old reincarnation portrait the root for a black-haired boy.
Author independent face/bust/full packets in appearance_by_crop, with target
age_identity. Scene role v8 and row patch v4 require scene_subject and
anonymous_visible_count. Frame only visible parts; object/environment inserts have
no people, while source-required anonymous people must be declared. Cast-neutral
insert rendering must not add a beauty portrait. Write specific source-current
emotion/contact and era-appropriate props. Keep one continuity update per entity
and lowercase ASCII snake_case moment IDs. Code checks structure; agents own meaning.

progress.json updates without rebuilding all HTML at every repeated phase. Full
exports occur at partition completion, terminal/interruption phases and periodic
checkpoints. New projects start planning the next partition during the current
wave, sharing the configured text worker slots. They write isolated bound receipts and
cannot mutate an active plan. Owner verifies source/Bible/prefix before adoption.
All partition readbacks retain their actual scope; resolved errors stay historical.

Read ../../docs/OPERATIONS.md as the current operational authority. run/resume now
supervise recoverable provider/MCP interruptions automatically, retaining the same
project and receipt. Never use --single-attempt for ordinary production. User pause,
auth failure and corrupt source remain explicit conditions; do not reset their data.
Local source disputes drain independent work and hold dependencies before plan revision.
Repair opportunities are shared with child tasks; splitting or KEEP never resets them.

Read ../../docs/UPGRADE_3_13.md for corrected schemas, source-issue recovery and
receipt-preserving image reuse. Every text dispatch includes its complete native
schema, a schema-validated JSON example and field-by-field filling instructions.
Examples demonstrate shape, never story facts. Use the exact canonical character
ID and that person's owned variant ID, with GLOBAL source IDs. Never rename keys,
guess IDs, copy example placeholders, or manufacture a fact to satisfy a field.

Read ../../docs/EFFICIENCY.md for the new source-linked design workflow. New semantic
A-linked projects pin parallel_visual_categories_v2: one agent designs the complete
cast together, while independent location and prop jobs run concurrently within the
existing worker pool. Each uses its authoritative A registry and the complete source,
directly or through evidence extracted from checked source ranges.
Use the approved art direction; no preceding style/planning API stage. Preserve every
canonical ID/name, source age/sex, complete clothing and meaningful age/costume variants.
Temporary injuries, sleeves, tears or a clean copy of the same clothes do not by
themselves require another reference image. There is no variant-count ceiling.
Each accepted category has a source/config/settings-bound receipt. Resume reuses it;
never reset an exhausted identical task's two format-repair opportunities.

New A-linked semantic projects use agent_anchor_crop_identity_v2: the AI-authored visual bible is
already the physical specification. Compile each canonical portrait with the fixed
neutral full-body/white-background/empty-hands template and agent-chosen reference root, without a prompt_compose API
rewrite or image QA. Scene captions retain the coherent-cast contract below. Under
planning_registry_view_v1, director/editor retain complete identity, all variants,
locations and props; only appearance citations and design rationales are absent from
that planning view. Shot workers and rendering still get the complete visual bible.
Keep exact source and preceding state; do not shorten source to chase token savings.

The legacy `sol-workers-v1` profile uses the existing NTT Sol 6.1/medium routing.
Supplied optional
NTT rates are 200–500 VND per million INPUT tokens, cached input at the same rate,
output free. Cached tokens are a subset of input, not another charge. Free output still
takes time: write sufficient detail, not padding. Keep usage and cost estimates separate
from desktop quota and never infer zero cost for unknown usage. No cache-price strategy.

New semantic projects pin `reference_composition_policy=coherent_cast_caption_v2`.
Read ../../docs/COHERENT_CAST.md for single-scene captions, owned actor spans and
scene-ordered head references. Ordinary multi-person scenes prefer caption, not
mandatory Layout. Put @actor(exact_id) once at the start of each actor paragraph in
projected screen order; the compiler inserts the pinned face/body, age, hair, clothing
baseline and actual reference cue there once. Write current action/gaze/expression,
source-current costume changes and crop-specific visible garments. Layout remains
available for UI/critical positioning; each actor owns one marked object item.
No marker is lettering. All available visible face identities are packed in the
authored order; a three-person cast is not reduced to two face identities. Hidden
faces retain bodies/clothes without face pixels. Existing projects/boards/receipts
keep their pinned policy; this is not permission to regenerate their images.

Read ../../docs/RELIABLE_DELIVERY.md for registry-aware plan repair journals, the
Sol director/editor route, CPU head/hair conditioning, source-bound ready rendering
and the production handoff guard. Preserve complete context and original source IDs.

New semantic projects pin cinematic_readability_v1. Read ../../docs/CINEMATIC_COVERAGE.md
for screen moments, opening rhythm, English scene captions and C editing cues. Director
v6 marks consequential visible changes; the existing plan editor v2 reads actual timing
arithmetic. Worker v7 gives each declared moment its own frozen image while compatible
dialogue can share one. Self-check source readback, English, actor count and one-instant
staging in the same task. No image QA or additional prompt-author API lane is added.
Existing completed editions stay pinned.

New semantic projects also pin source_resolved_v1. Read ../../docs/SOURCE_CONTRACTS.md
for AI plan review before GPU work, source-grounded worker challenges, exact metadata,
row repairs, opening cut plans and focal references. These are text/editor decisions,
not image QA. Existing projects retain their pinned contracts and generated assets.
Pending source-resolved work uses scene_bounded_v2 inside stable board numbers. Tasks
stay within one scene and spoken segment; compatible sentences can share a frame.
Row repairs can split a bad frame without dropping source text. Exhausted tasks retain
valid rows and narrow only unresolved source ranges. Resume never resets the same
task's two repair opportunities. STORYBOARD_BLOCKED at a single unit needs its reported
plan/input/protocol correction; preserve its evidence instead of blindly relaunching.

Default `scene_pipeline_v3` with `semantic_beat_v2` creates a shared AI visual bible and source-indexed scene
contracts, then canonical character PNGs, then ordered scene images. Independent text
jobs use four isolated Codex workers by default. Each finished worker immediately takes
another batch, even while an earlier batch waits to commit or MOSS is drawing. Only the
coordinator commits boards in source order and dispatches the single GPU queue.
A source-bound scene/timeline/cast/continuity plan is frozen before jobs run; arbitrary
parallel legacy boards would be unsafe. See ../../docs/PIPELINE.md for contracts/resume.

New projects pin moss_caption_layout_v1 plus the cast-composition policy above.
Legacy actor_regions_v1 requests retain their owned Layout contract. Metadata/reasons
stay separate. Code compiles coordinates, preserves literal text and expands each
owned identity/reference packet in place; it does not append another full family or
portrait description. Read ../../docs/MOSS_PROMPTS.md
when authoring or debugging image prompts. No forced word budget, clipping or extra AI
rewrite. Legacy v3/v4 projects keep their original contract.
New projects pin sol-workers-v1: v7 and row repairs run gpt-6.1-sol/medium.
Without provider routing, director/bible/editor keep the pinned base model. The
explicit current Docker routing selects NTT gpt-6.1-sol/medium for ALL B roles,
including old projects that had pinned Luna. Read ../../docs/MODELS.md for routing.
Without routing, an explicit resume --text-model-profile sol-workers-v1 changes
pending workers only. Committed boards/images are never regenerated. The explicit
provider routing wins over text-model profiles; never claim a profile selects NTT.
--uniform-effort retains configured effort only when no explicit provider route
overrides it. Legacy luna-workers-v1 remains available by deliberate selection.
`--pipeline-workers` schedules API work, without limiting content. Existing projects keep
their pinned worker count; `resume --pipeline-workers 4` stores an explicit state override
without altering the original config/hash or regenerating assets. No local prose/prompt,
shot-count or actor-count ceiling applies. Complete relevant source remains available;
request-local $ref pointers share exact duplicate data without semantic summarization.

For a visual_beats_v2 interrupted project use `resume --project <path> --upgrade-workflow`
to preserve config/hash, boards and genuine images while enabling the new scheduler.
Ordinary resume retains the old execution contract. Never reset generation budgets by
recreating a project. Plan-only needs text AI but no Image MCP or GPU.

## Image and source invariants

Use only Image MCP MOSS Anime Turbo AIO, `moss_anime_turbo_aio`, 4 steps, CFG1,
res_multistep/simple, image_strength1. Never change MCP weights/presets or select another
backend. Scenes are full-color anime1536x864 (16:9). Canonical references isolate one
full-body person1024x1536, empty relaxed hands, pure white background, no scenery or props.
MOSS uses whole-image semantic conditioning, not an identity-only adapter. Preserve age,
facial geometry, hairstyle and outfit; let expression/gaze/pose follow each source moment.
Do not promise perfect identity locking. For the new policy read
../../docs/SEMANTIC_SHOTS.md; ../../docs/PROMPT_GUIDE.md also describes legacy layouts.

Every spoken sentence stays covered, but several adjacent compatible sentences may
hold ONE illustration. Default to one image for a sentence; split only when a meaningful
new composition is needed. Do not split a reflected young face from its exhausted eyes.
Intro is emotionally heightened, with purposeful dense cuts; its2.5s hint is never a
minimum image count. Main8s/image is a soft rhythm hint, not a quota or maximum hold.
Use source_start/end as inclusive sentence IDs, optionally spanning several sentences
within one frozen scene/timeline/segment. idea_index restarts for each exact range;
depicted_source_unit selects the actual instant. v6 derives the quote from that source;
legacy workers quote an exact excerpt from the first covered sentence. Export retains
the whole narration and exact offsets. Code checks
coverage/layout/IDs and metadata; AI judges what can be combined. Legacy sentence_idea_v1
projects retain their one-sentence contract. Never reinterpret/reindex their saved images.
Never clamp an invalid ID, infer a person from a similar name or silently relink an existing
generated frame. Conflicting committed mappings are corruption requiring investigation.
In v6 jobs, source-backed plan challenges are resolved before uncommitted work proceeds.
Honor source-bound `--intro-brief` requests from C. Do not rewrite the spoken source,
invent a presenter, add a plot event, expose a twist early or transfer future state back
into an earlier scene. Each timeline keeps separate age/costume/prop/injury state.
Python checks format, IDs, coverage, hashes and PNG integrity; AI judges content.

Allow meaningful source-supported system windows, short text and clearly imagined
thought imagery. Preserve intended text in text_elements; never promise MOSS writes
every glyph correctly. A thought about wealth is not physical possession. Heighten
opening acting, gaze, posture, contrast and lighting to fit the actual emotion/genre.
Allure applies only to clearly adult characters in a fitting context; children remain
age-appropriate. Strong expression does not authorize new deaths, injuries or powers.
Prompt the exact instant, camera/blocking, individual expression and gaze, visible
hands/contacts, concrete materials and appropriate light. Detail follows the actual crop;
avoid contradictory instructions and repetitive quality tags. No forced word count.
Hidden-face crops omit face PNGs but retain canonical age/gender and visible wardrobe
in the actual MOSS caption. Focal conditioning separates the agent's full cast
gallery from MOSS's one/two focal face inputs, retaining all source-required actors in
captions. Legacy projects keep contact sheets. Preserve canonical PNGs and explicit
actor/image mappings; reference positions identify people, not scene placement.
References must not become white borders, insets or extra figures.

Each asset receives one GPU generation, no AI image QA or automatic regeneration.
Persist request ID before dispatch. A lost response or missing local PNG is recovered
only from that exact request; never send a replacement job. Missing references use the
locked text profile with an honest gap; missing scene images remain MISSING. Preserve
other real work and report failures. Source/config/checkpoint corruption is not a reason
to fabricate PASS or overwrite canon. See ../../docs/PRODUCTION.md for output contracts.
Canonical costume fields describe baseline appearance; future injuries, blood, bandages,
tears or damage belong to source-indexed scene state. Legacy references may contain such
conditions: current source staging controls when they apply. Existing PNGs stay unreviewed.

## Running and reporting

Start one engine process and consume its flushed native progress. Keep polling/waiting
inside one code-execution loop when the tool supports it; return control to the model
only for a meaningful stage change, failure or final result. Do not produce a new model
message for an unchanged heartbeat, call status repeatedly, or print whole boards.
Do not infer a stuck image request from silent stdout. Report measured stage changes,
errors and final measurements. Do not launch another runner while one is live.
Desktop observer quota and Docker quota are separate.
On a resumed Docker chat, parent CLI turn.completed usage may be cumulative for the
session. Subtract the saved pre-run token-count baseline to measure this run; keep the
parent coordinator and the engine's child-call ledger distinct and label both scopes.

Asset request/result receipts under `.asset-checkpoints/` are durable recovery truth
after the latest state snapshot. Read projects through Project.read/status/export, which
merge that tail; raw state.json alone can lag. Full snapshots and rebuildable exports
refresh at batch/stage boundaries and periodically during rendering. Existing PNGs are
hash-verified once per process and reused without re-saving their entries. Preserve these
receipts when moving a project; never reset them to bypass the one-generation policy.
Report current-process wall/checkpoint/export timings separately from cumulative model
and GPU timings. Backend timing excludes client transport and local storage work.

Text deadlines default to0 (disabled); old projects keep their pinned setting. Do not
add an external timeout. HTTP/stream retries default to5; `resume --network-retries 5`
persists a text-only override for old projects. Exhausted transport failures preserve
checkpoints. Image uncertainty follows exact request lookup, never a second generation.
Text has one original call and at most two AI format repairs. Recover exact metadata
before requesting AI repair; supply the prior response and precise failing field/expected
IDs for a genuine repair. Raw cache is always source-validated again. An upgraded resume
can reuse exact-task historical responses after full validation, retaining raw receipts.
Worker errors appear in `pipeline_error` and `pipeline_progress.failed_text_jobs` while
the owner finishes valid rendering. Report that state promptly. Separate transport success,
source acceptance, normalization, format repair and cache reuse in usage reports.

New semantic editions need a new project, not a config/hash edit or regeneration of
existing assets. Samples also use the semantic workers, not the legacy storyboard path.
Deliver gallery/PNGs and manual_review.html with full narration, grouping rationale,
representation/text metadata and actual MOSS prompts; keep planned/unreviewed status honest.
Also deliver source character profiles, bible/manifests, continuity ledger,
video_manifest, timeline.csv, production_estimate and usage_report. Report counts,
unknown usage and missing assets honestly; GENERATED_UNREVIEWED is not visual approval.
BATCH_COMPLETE denotes a requested sample. `--audio-timing`/`attach-timing` imports existing
JSON/SRT/VTT without AI/GPU and makes no ASR claim. B does not create TTS, animation,
SFX or MP4; C consumes the exported images and timings.

The engine sends the complete response schema in both the API request and prompt.
Read ../../docs/PROVIDER_COMPATIBILITY.md when diagnosing provider-format failures.
Preserve the raw response and existing repair budget; domain field names require an
AI correction, never a manual alias guess or a fresh project to reset retries.
