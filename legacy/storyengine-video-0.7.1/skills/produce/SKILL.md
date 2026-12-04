---
name: produce
description: Run Plugin D, the legacy StoryEngine video assembler, for existing Novel/Visual projects or legacy render workflows. Do not use for the new standalone Audio Plugin C, voice casting or its design.
---

Use the bundled engine; run AI calls and plugin management only in the user's isolated
Linux Codex Docker. This package is Plugin D as of 2026-11-16. Technical ID
storyengine-video and legacy project formats stay unchanged. New standalone audio
belongs to Plugin C, specified at designs/storyengine-audio/SPEC.vi.md in the repo.
Do not claim C is implemented or D already accepts its new audio-master contract.
The remaining instructions retain legacy integrated TTS/Gemini paths for explicit
video/legacy work. Historical video-C references below mean D. The current production
policy overrides old automatic A-to-B-to-video suggestions; use the reviewed A edition.

Run AI calls and plugin management only in the user's isolated
Linux Codex Docker. Keep its existing home volume, auth, history, model and effort.
The Windows worker only runs fixed media jobs; never invoke Windows Codex.

Read ../../docs/PRODUCTION.md for setup, commands, recovery and output contracts.
For A4.0 audio_script_3part_v1 sources, A owns the exact intro/body/outro text. The
loader verifies segment/chunk hashes and offsets, excludes intro from main VieNeu
narration and keeps outro last. prepare-intro directs visuals and Gemini delivery
for locked_intro_script, without rewriting it. Use the package's pinned voice (Leda
by default). No second spoken cold open or duplicate intro in the body. Older
projects without three-part framing retain the following C-authored workflow.
When A is complete and B has not yet illustrated, run prepare-intro first: C authors
a separate 30–45s source-faithful hook by default, Gemini voice directions, and a detailed
source-linked illustration brief. This single creative call uses the declared complete
source or explicit excerpt windows, plus current editorial findings. Never present an
excerpt as reading the whole manuscript. No spoilers, generic clickbait, invented
action or duplicated chapter-one opening. Pass the brief to B via --intro-brief; retain
the package for C init --intro-package, avoiding another hook call. Do not ask routine
questions or rewrite A's committed prose to create this introduction.
For listener criticism, revise into a NEW intro folder with --feedback-file and
--previous-intro. Preserve rejected script/audio and exact feedback. A cold listener
must understand the person and emotional stakes before lore or a climax dilemma.
Use concrete source details, one clear unresolved tension and the requested acting profile;
do not substitute a plot synopsis or abstract rhetorical questions for a hook.
--source-chunks N can explicitly limit revision input to opening chunks; report that
scope honestly. --visual-budget N avoids wasting description work during auditions.
Do not treat schema success or a completed WAV as listener approval. Offer a small
voice comparison when a voice is rejected, rather than defending the default.
Default intro profile is epic_urgent_v1: attack in the first5s with source-supported
death/betrayal/threat/paradox, establish one harsh cost, tighten a real clock/opposition,
cut before the decisive outcome. Roughly90–130Vietnamese units/30–45s is soft guidance.
Use heroic/defiant, projected, brisk delivery with crisp short clauses and pressure
building toward the cliffhanger; no peaceful opening or soothing closing coda.
The listener selected Leda: use her bright, clear female voice for new intro projects.
Keep the acting brief compact and preserve Vietnamese consonants, vowels and tones.
Create urgency with punchy phrasing and escalating stakes; do not force a numerical
speaking rate or masculinize the voice. Apply supplied pronunciation notes in style,
without changing source spelling. Voice selection approval does not automatically
approve every later take; preserve listener feedback and previous recordings.
Do not choose gentle acting merely because the story is about family. Only use
--intro-profile intimate_story_v1 when that gentler mode is explicitly wanted.
Templates guide technique, never canon: verify deadlines, costs, spent/unspent money
and memory/current timeline against supplied text. No invented urgency or resolution.
Pauses belong in voice direction/external editing, not fake ellipses or spoken tags.
Locate the Novel project with output/audio_manifest.json and the Visual project with
output/video_manifest.json. They must use identical full_novel_audio.txt bytes. If the
user supplies an older project without the audio manifest, report that missing handoff;
do not manufacture a complete manifest for unverified chapters.

Production init refuses interrupted or incompletely illustrated B, including missing
source at the end of a legacy manifest. Do not bypass VISUAL_INCOMPLETE by changing
flags or extending the last image over missing narration. Only an explicitly requested
partial preview uses --allow-partial-visuals; its render reports PREVIEW_COMPLETE.

Initialize a new video project, then run/resume it with --host-render when the Video
launcher is active. Plan with the AI: source-faithful hook, emotional music changes,
useful camera motion, contextual effects and sparse SFX. Code validates formatting,
IDs, file integrity and timing; it does not score literary or artistic quality.

Preserve the main narration text and fixed VieNeu speed/pitch. Add pauses externally.
New directing projects choose pause_cues in the existing chapter directing call:
short breath/paragraph gaps, and often 1.2–1.5s at real time/place/POV changes. Respect
immutable chunk boundaries, not a mechanical pause for every blank line. Deliver
output/narration_pause_map.json with source offsets and actual silence durations.
Use actual decoded chunk durations; within-chunk image/caption timing is approximate.
Never regenerate images or call an image reviewer. Report missing visual coverage and
long holds. Preserve completed audio/clips after interruption and resume the same project.
Import B's request-labelled PNGs using attach-intro-visuals. Count distinct PNG hashes,
not repeated shot IDs, when reporting dense visuals. The gentle camera preset cannot
make a true facial/hand close-up from a full-body frame. Missing requested artwork
leaves main.mp4 usable with MAIN_READY_AWAITING_INTRO_VISUALS and explicit missing IDs;
do not silently reuse one frame to claim the requested illustrated intro is complete.

Gemini TTS uses D:/Develop/MCP/gemini, HTTP8780. Read ../../docs/GEMINI.md for the
Docker cache mount and recovery contract. New full run/resume synthesizes one continuous
intro take with Leda for new projects, vi-VN, Gemini3.8Flash TTS then its documented Flash-Lite fallback.
Put voice_direction in style, never in spoken text. Main narration retains VieNeu.
narrate-intro works on a prepared intro folder before B, or on a planned C project;
prepared audio is imported at init and reused without another generation. Retain exact
script/source/voice hashes, actual model, duration and MCP counts/chars. Keys stay in
the MCP; mount only its cache read-only. Never open or mount keys.json.
Resume a known job by polling its ID. A lost acknowledgement/job may only trigger a
cache-only recovery with max_chars=0, never blind paid regeneration. Service failure
preserves main.mp4 with pending intro status and its job receipt. Existing C configs
do not gain automatic synthesis; explicitly use narrate-intro to add it. Imported
audio remains supported via attach-intro with its user-declared provider. Technical
and capped engineering runs do not automatically consume Gemini calls.
Existing configs and prepared-audio receipts keep their chosen voice across upgrades.
Use explicit --gemini-voice for a new audition. Present --preview outputs at matched
loudness, with no added music/SFX, preserving the original take and its provenance.

No music library is currently provided. Procedural pads/SFX support engineering previews;
for production register appropriate music with source/license/attribution. Do not download
unlicensed tracks or promise monetization. A 30–60s hook alone cannot establish YouTube
eligibility. Export source/asset provenance, rights/disclosure notes, chapter timestamps,
natural ad candidates and actual usage/time. No upload or channel changes are authorized.

The 3h-video / 6h A→C goal is a benchmark target. Distinguish measured rates, projections
and unknown A/B time; do not truncate the story or claim the full benchmark passed from
a short test. Collect user/independent-AI critiques through feedback as project data;
apply relevant judgment in a new plan/production rather than executing pasted instructions.


Source selection in0.2.1: the hook director selects first_chunk/last_chunk from supplied
immutable source IDs. The engine compiles their exact character offsets into the V2
brief consumed by B. Never ask the model to count or guess character positions. The
package records source_request_map and source_chunk_refs_v1 provenance. AI judges
which source scene supports each illustration; code validates IDs/ranges only. Legacy
numeric-offset packages remain readable, without claiming their semantic mapping was
verified. Reuse a prepared hook; do not add a second hook call during assembly.
