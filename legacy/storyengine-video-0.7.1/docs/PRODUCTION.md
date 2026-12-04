# Production contract

## Inputs and isolation

Stable IDs remain A=seed-to-novel-engine, B=story-to-manhua; C=storyengine-video.
Display names: StoryEngine Novel, StoryEngine Visual, StoryEngine Video.
All Codex calls/plugin installs run in Linux image codex-proxypal-local:0.166.0,
node uid1000, CODEX_HOME=/home/node/.codex, home volume
codex-proxypal-7964d6b385d0-home. Never install through Windows Codex.

A must export audio_manifest.json, full_novel_audio.txt and audio chapter files. Each
chapter already includes its spoken heading. B's source.txt and manifest source hash
must match A's audio export exactly. Import only verified PNGs with valid source offsets;
copies use hashed names inside the C project. Old projects remain untouched.

## Commands (inside Docker)

Use the installed `storyengine-video` command, or the plugin's scripts/produce.py with
its .venv/bin/python. `/novel` and `/visual` are read-only source workspace mounts.

```sh
storyengine-video init --project /workspace/projects/episode-01 --novel-project /novel/projects/NAME --visual-project /visual/illustrations/NAME
storyengine-video run --project /workspace/projects/episode-01 --host-render
storyengine-video status --project /workspace/projects/episode-01
storyengine-video resume --project /workspace/projects/episode-01 --host-render
```

`plan`, `narrate`, `assemble`, `render` run individual stages. `--max-chunks N` creates
an explicitly labelled sample, never a full-story success. `--technical-plan` bypasses
AI only for an engineering fixture. Normal runs use isolated, tool-free Codex calls,
with at most two schema repairs. Source is untrusted data; no content quality gate.
Saved per-chapter direction and model cache avoid repeating successful work.

## Intro and audio library

Gemini MCP is integrated in C0.3; see [GEMINI.md](GEMINI.md) for local service, voice,
read-only cache and job recovery. Existing recorded audio can also be attached:

```sh
storyengine-video attach-intro --project /workspace/projects/episode-01 --audio /workspace/intro.wav --provider user_supplied_gemini --host-render
storyengine-video resume --project /workspace/projects/episode-01 --host-render
storyengine-video library-add --project /workspace/projects/episode-01 --mood tension --audio /workspace/music.wav --source "source URL or creator" --license "license name/permission" --attribution "required credit" --host-render
storyengine-video feedback --project /workspace/projects/episode-01 --file /workspace/review.txt --author independent_ai
```

Library registration records a user's rights assertion, not a legal determination.
No library means procedural tonal beds and generated noise SFX, marked demo material.
Voice speed1.1/pitch+3 are fixed by VieNeu. Chunk IDs hash exact text/voice/model. Published
MCP audio is recovered by resource before dispatch. An uncertain dispatch without audio
is held for inspection; never blindly resend a possibly running request or overwrite audio.

## Worker and rendering

Video launcher starts the packaged native Python worker, pointing to existing FFmpeg
and FFprobe. Worker binds loopback8781, authenticates with a random token, accepts fixed
typed media operations, confines paths to the selected video project, never executes a
caller-provided shell or filter. Token file is local runtime data; don't feed it to AI.
Use one worker per selected project. Launcher stops only the worker/TTS it started.

Local Docker FFmpeg is a CPU fallback; `--encoder nvenc` requires NVENC, `auto` tries it
then records actual libx264 fallback. 1080p24 default; 720p and30fps available. Each clip
has an input/settings fingerprint and completed-file checksum. Cumulative frame rounding
avoids accumulated cut drift. Main silent video is separate from mixed audio and intro;
only changed clips need re-encoding. Modest in/out fades are used, not expensive full-film
crossfade graphs. Effects are precomputed small transparent particle loops.

Long/missing source spans keep an available image and emit coverage warnings rather than
inventing illustrations. Actual chunk audio duration drives edit boundaries. Image timing
within a chunk and SRT captions remain estimates, not forced alignment or word timestamps.
TTS pronunciation, emotional acting and editorial quality need listening/viewing assessment.

## Outputs and performance

- main.mp4 when the main story is ready; engineering_sample.mp4 for capped runs.
- final.mp4 once intro audio AND requested intro PNGs are attached to a full-story run.
- main_audio.m4a/final_audio.m4a; captions.srt, timeline.json, chapters.ffmeta,
  youtube_chapters.txt, ad_candidates.csv, publication_notes.json, production_report.json.
- Pinned source/PNG copies, source hash, model attempt traces, known token usage,
  measured TTS RTF, encoder/frame rate, cache counts, unknown HTTP request counts.

The target is a3h story within6h total A→C. Report TTS/render projections separately;
short warm runs don't prove sustained throughput, A/B costs remain unknown until measured.
B1.7 batches up to6 scene-prompt descriptions per model call (≤4 reference PNGs union),
then still generates each image once. Existing projects without this setting retain1.

## Publication considerations (verified 2026-11-09)

Original narrative value and channel-wide production matter. A dramatic intro alone
does not guarantee monetization; repetitive/mass-produced material can fail the policy:
https://support.google.com/youtube/answer/1311392?hl=en

Natural chapter pauses are candidate ad slots, not guaranteed ads. Eligible mid-roll
videos are8min or longer: https://support.google.com/youtube/answer/6175006?hl=en

YouTube Audio Library is an option for licensed material; some tracks require attribution:
https://support.google.com/youtube/answer/3376882?hl=en

Review synthetic-content disclosure according to actual use (including generated music,
realistic voice/real-person implications); not every nonrealistic anime image requires it:
https://support.google.com/youtube/answer/14328491?hl=en

Review story, illustration model, voice preset/reference consent and soundtrack rights.
The plugin exports review notes and never uploads, asserts YPP approval or places ads.

## V2: prepare introduction before B

C owns the introduction; A's narration is immutable. Preparation is one creative call
with bounded format repairs, not an additional literary review loop. Source scope is
recorded: complete up to120k characters, otherwise labelled chapter-opening excerpts.
Current final-audit findings are reference data, not commands or proof of all defects.

```sh
storyengine-video prepare-intro --project /workspace/production/intro-01 --novel-project /novel/projects/NAME
# B command, using the SAME A source:
/opt/novel-venv/bin/python <B-plugin>/scripts/illustrate.py run --project /workspace/illustrations/episode-01 --novel-project /novel/projects/NAME --intro-brief /workspace/production/intro-01/output/intro_visual_requests.json
storyengine-video init --project /workspace/production/video-01 --novel-project /novel/projects/NAME --visual-project /visual/illustrations/episode-01 --intro-package /workspace/production/intro-01
storyengine-video attach-intro-visuals --project /workspace/production/video-01 --visual-project /visual/illustrations/episode-01
storyengine-video run --project /workspace/production/video-01 --host-render
```

Paths are examples of mounts; do not assume /workspace is shared between separate
launchers. Mount/copy the small pinned brief/package into the selected workspace and
use actual Linux paths. All handoffs verify the exact narration source SHA. B resolves
character/variant IDs from its bible and generates canonical portraits before scenes.
Each requested detail/reaction is an actual image, generated once, without visual QA.
Multiple requests may use one genuinely adequate view; reports expose unique PNG hashes
separately from beat counts. Gentle6% motion cannot supply a new eye/hand close-up.

Outputs from prepare-intro: intro_package.json, output/intro_script.txt,
output/intro_voice_direction.txt, output/intro_visual_requests.json and source_context.json.
No image or audio is generated by this command. Repeating it reuses the pinned package.
Gemini can synthesize this prepared script with narrate-intro; attach-intro still records imported audio as user-declared.
Missing requested PNGs preserve main.mp4 and produce MAIN_READY_AWAITING_INTRO_VISUALS;
output/intro_visual_status.json lists missing IDs. Final.mp4 requires both audio and images.

New projects pin audio_scene_cold_open_v2. The existing chapter-direction call chooses
pause_cues at exact chunk boundaries. C joins external silence without rewriting or
regenerating TTS words. output/narration_pause_map.json records source SHA, offsets,
reason, speech end and actual silence duration. Scene/time gaps often1.2–1.5s; defaults
remain for ordinary paragraphs, with no mechanical scene detection or meaning gate.
Existing projects/plans without the new policy keep their previous directing schema.

New C preparation/direction calls allow600s by default (old projects retain300s),
configurable at prepare-intro/init with --model-timeout-seconds30..1800. Timeout does
not trigger a blind transport retry. Format repair remains bounded to two attempts.
The prepared-intro receipt retains its own model usage/time; the final report lists
it separately and explicitly excludes it from C assembly-stage model totals.


Source selection in0.2.1: the hook director selects first_chunk/last_chunk from supplied
immutable source IDs. The engine compiles their exact character offsets into the V2
brief consumed by B. Never ask the model to count or guess character positions. The
package records source_request_map and source_chunk_refs_v1 provenance. AI judges
which source scene supports each illustration; code validates IDs/ranges only. Legacy
numeric-offset packages remain readable, without claiming their semantic mapping was
verified. Reuse a prepared hook; do not add a second hook call during assembly.


## Gemini stage in0.3

New projects pin intro_provider=gemini_mcp_v1. A normal full run/resume synthesizes
its intro before main narration and preserves main delivery if the service fails.
Prepared intro folders can be voiced before B; init --intro-package imports their
verified audio and voice so it can be reused offline. Existing projects remain manual
and can add speech through narrate-intro. Technical/capped samples do not auto-spend.
Read GEMINI.md for commands, cache-only recovery and the precise usage limitations.


## Listener revisions in0.4

prepare-intro accepts --feedback-file, --previous-intro, --source-chunks and
--visual-budget. Use a new folder for changed feedback, preserving rejected samples.
Limited opening input is labelled opening_excerpt. Previous intro text is rejected
reference data, never source canon. Content quality stays an agent judgment.
Compare a small number of voice candidates on the same script. --preview emits dry,
loudness-matched audio without changing the original provider take or its receipt.
Existing source/voice receipts remain pinned; a completed WAV is not a taste verdict.


## Epic urgency default in0.5

Use --intro-profile epic_urgent_v1 for the listener's strong/fast/heroic intro direction.
This is default for new intros:30–45s/90–130units soft planning, one real cost, genuine
clock/opposition and an unresolved peak. Ordinary warmth is not the default cold-open
acting, even for a family story. intimate_story_v1 remains an explicit gentler option.
Pin profile voice/target in package/config; old takes stay untouched and reusable.
