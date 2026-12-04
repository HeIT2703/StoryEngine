# Visual 3.10: source-bound recovery, identity references and ready rendering

Visual 3.11 preserves the recovery/delivery behavior here. New projects use
[COHERENT_CAST.md](COHERENT_CAST.md) instead of the mandatory actor Layout/focal-two
reference rules below. Existing pinned projects retain their original contracts.

Under the approved Sol hybrid profile, all scene directors, plan reviewers and
`scene_plan_repair_v1` use NTT gpt-6.1-sol/medium. The current Visual 3.13 routing
also sends shot caption/row work to NTT gpt-6.1-sol/medium. Provider changes are
never an automatic transport fallback.
The complete task context remains available; no new context truncation/budget applies.

Plan JSON uses registry-aware schemas. Domain diagnostics list source/entity issues
with paths into the raw candidate, actual values and allowed ranges/IDs. References
cannot cite information disclosed after scene end. Agents must decide whether to move
or remove the relationship from the source; code never clamps a citation or invents
an identity. The dedicated editorial repair role edits JSON pointers and revalidates
the complete candidate. Its journal persists candidate, patches and two repair
opportunities. Transport interruptions preserve the pending opportunity. Exhausted
unchanged tasks cannot reset budgets on resume. This repair editor is available even
when the director candidate has not passed domain validation yet.

Accepted row caches can be reconsidered after editorial feedback changes, only if
source, local scene contract, identity/reference inputs, runtime and protocol still
match. Revalidation against the current complete task is mandatory. Unrelated feedback
is provenance rather than a reason to discard a valid local result.

For pending cinematic scenes, MOSS receives head/hair crops derived from existing
canonical white-background full-body PNGs. Originals stay unchanged. This is a CPU
geometry/background heuristic, not face recognition or visual QA. It removes torso,
hands and much of the reference pose from conditioning. The two MCP inputs are still
merged left/right into one VLM picture, so reference positions never imply story
positions. MOSS still uses whole-image semantic conditioning, without guaranteed
identity isolation. Do not change its fixed preset or add image review/rerolls.

Keep age/gender and current wardrobe explicit for partial-body/hidden-face actors.
A planned crop may not be perfectly obeyed by the image model; dropping their face
reference must not also drop their canonical identity. The compiler states cast/face
counts and crop intent, then maps only focal references to the actual MCP inputs.
The authored caption remains responsible for action, expression, gaze and blocking.

Fresh cinematic shot tasks request `actor_regions_v1`: MOSS Layout with one object
region for every declared actor, including partial-body actors. The author prefixes
that object's caption with `@actor(exact_id)` and chooses its bounding box from the
current source staging. Duplicate/missing/unknown ownership is a structural error
with row-local repair information. The compiler removes these markers and attaches
the matching reference face/hair cue only inside its actor region. Reference collage
left/right positions never determine scene positions. Object/text inserts remain
untagged; literal text is still preserved exactly. No extra AI call follows the author.

Full production renders validated batches as they become ready in one GPU queue.
Assets use keys bound to exact source/local contract/shot/config. Ordered commit
adopts those saved assets into final shot slots together with the board checkpoint.
PNG paths and request IDs stay unchanged. Any identity mismatch or occupied slot is
corruption, never permission to relink or regenerate. A failure stops new dispatch;
already-dispatched image requests finish into recoverable receipts. Explicit cumulative
samples and plan-only work keep their existing sample behavior.

Manifest/HTML share interruption details, covered/total source and video-readiness.
GENERATED_UNREVIEWED remains unreviewed. C refuses an interrupted or incompletely
illustrated production import, including a missing tail in an otherwise optimistic
legacy manifest. `--allow-partial-visuals` explicitly imports a preview and labels its
finished render PREVIEW_COMPLETE. It does not assert a complete production handoff.
