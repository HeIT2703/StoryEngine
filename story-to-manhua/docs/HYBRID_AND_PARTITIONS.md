# Provider routing and resumable source partitions

An explicitly supplied `STORYENGINE_ROUTING_FILE` selects complete provider/model/effort
tuples per role. With the user's approved Sol profile, every scene director, plan
reviewer and plan-field repair uses NTT Sol/medium. Shot workers now also use NTT
Sol/medium under the selected sol-visual-medium-v3 routing.
NTT Luna is declared as an optional backup, not an automatic paid extra call. Without
this environment variable the existing pinned model profiles retain their behavior.
Both provider keys arrive through Docker environment variables; the routing JSON has
no secrets. Cache and ledger retain the actual provider, model and effort of each call.
An explicit routing profile takes precedence over the old uniform-effort switch.

Visual 3.12 adds three parallel design roles on the approved Sol/medium route:
complete cast, locations and props. The cast remains one shared task rather than
isolated per-person requests. Visual 3.16 splits long design inputs into source
ranges and finishes each category in one shared design. See [EFFICIENCY.md](EFFICIENCY.md)
for the request budget, range receipts and optional input-only NTT accounting.

## Planning and rendering waves

An unplanned cinematic project uses `chapter_partitions_v1`, including an interrupted
project with a completed bible and no scene plan. Its frozen source/audio segments
define intro, chapters and outro partitions. No source sentence is discarded or locally
renumbered. The director gets the current source, bible, preceding timeline states and
A's preceding chapter boundary. A plan editor reviews that exact part against its source.
`scene-plans/part_<global-first-unit>.json` stores hash-bound director and review results.
The accepted part joins the immutable prefix, then characters and its scene images run.
Only after that wave finishes does the next part start. Four independent text workers
still overlap with the one GPU queue inside each wave.

Board layout is deterministic across these segment boundaries. Scene IDs derive from
their source range; timeline IDs and character variants stay agent-authored. Context from
an earlier preview must never become present-time state. Resume first finishes an
interrupted wave. A saved director response survives a later review/network failure.
Worker plan challenges use the existing source-grounded editor and protected prefix.
Already planned legacy projects keep their layout, scene IDs, boards and PNGs.

The complete source remains on disk. A partition is work ownership, not an image quota,
text limit, summary-only replacement or request to fabricate missing material.

## Reading files when a CLI turn cannot hold the packet

Normal scoped JSON calls remain tool-free to avoid unnecessary tool round trips. If a
packet still exceeds the actual CLI turn-input protocol limit, `task_pages_v1` writes all
of it losslessly into immutable task pages. The short prompt includes the manifest,
checksums and decoding rules. A dedicated stdio MCP exposes only `read_page(page_id)`;
it cannot read arbitrary paths, edit the source, run shell commands or generate images.
The provider requires a matching read receipt for every page before accepting a final
response. `STORYENGINE_FORCE_TASK_FILES=1` exists for transport verification only.

Page sizes are tool transport framing; no story content is clipped. Reading those pages
still consumes API input/context, and tool reads can add requests. Files alone do not
guarantee a smaller bill or prevent upstream 524. Source partitioning remains essential.

## Network recovery

Visual3.14 run/resume supplies the service-waiting supervisor described in
[OPERATIONS.md](OPERATIONS.md). It honors pause, preserves uncertain image requests,
and never treats exhausted semantic repair as a reason for blind restart.

HTTP 524, temporary service errors and connection failures have separate upstream codes.
Do not treat a Cloudflare Ray ID as an HTTP status. Network failures do not consume text
format/semantic repair budgets. A supervisor may wait and resume the same saved task after
the configured CLI retries finish. A pause is honored; invalid source, corrupt hashes or
exhausted semantic repair require a concrete correction. Never reset image generation or
repair journals to make resume appear successful. No active-request deadline is added.
