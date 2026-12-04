# Gemini intro audio — C0.5.2

The local service is **D:/Develop/MCP/gemini**; its README and current source are the
API contract. It owns keys, quota rotation and the audio cache. No key enters C, the
Docker home, an AI prompt, an archive or a render-worker request.

## Request and voice

MCP `list_voices` currently names five examples, not all supported voices. C accepts
the 30 documented Google prebuilt names and any additional voice advertised by MCP;
it still rejects unknown names before synthesis. `gemini-doctor` distinguishes the
partial MCP list from `documented_prebuilt_voices`. Female casting candidates include
Erinome (Clear), Zephyr (Bright), Leda (Youthful), Kore (Firm), and Aoede (Breezy), per
[Google's voice catalog](https://firebase.google.com/docs/ai-logic/generate-speech).
Descriptors guide casting; they do not certify Vietnamese pronunciation or listener
approval. Use the same short text/style for auditions and retain original receipts.

C uses HTTP `http://host.docker.internal:8780/mcp` from Docker, with the loopback Host
header expected by the service. Listener-selected default narrator for new projects: **Leda**, `vi-VN`, unshifted pitch
and tempo1.0. Model chain: `gemini-3.8-flash-tts`, then `gemini-3.8-flash-lite-tts`.
Record the model actually returned; do not call Lite output Flash output.

One whole intro is one line, `batch=false`, `tail_cut=false`, `use_cache=true`, no fresh
take. This preserves expressive continuity and avoids ASR batch cutting overhead.
`intro_script` is exactly the spoken text; `voice_direction` is passed separately as
the line's style. The MCP handles its own bounded key retries/model fallback. C does
not add another creative rewrite or audio-review model call. If tail_cut_at is returned,
C validates and applies that endpoint without cutting inside words by invented timing.

## Docker handoff

The MCP returns a Windows cache path, not audio bytes. Start-Video mounts only
`D:/Develop/MCP/gemini/cache` at `/gemini-cache`, **read-only**. Never mount the MCP
root or keys.json. C accepts only a Gemini WAV filename directly inside the configured
host cache, checks confinement and PCM data, and copies it into its own project.
Native media jobs decode the take to48kHz for editing. Pitch/speed settings of VieNeu
are unchanged. An intro outside its selected target remains usable; measured duration is not a gate.

Start-Video reuses a running Gemini service. If it starts one, it records the service
instance from /health and only asks that same instance to end. MCP end refuses to stop
when any project's jobs are still queued/running. No force stop. Gemini startup failure
does not prevent main-story work.

Standalone Docker commands need the same read-only cache mount. Environment overrides:
STORYENGINE_GEMINI_URL, STORYENGINE_GEMINI_WINDOWS_CACHE, STORYENGINE_GEMINI_CACHE.
Start-Codex accepts -GeminiCacheRoot and -GeminiPort for that mount/endpoint.

## Commands

```sh
storyengine-video gemini-doctor --project /workspace/production/intro
storyengine-video narrate-intro --project /workspace/production/intro
storyengine-video narrate-intro --project /workspace/projects/video --host-render
```

The first command reports service/voices/key counts and mount readiness; it spends no
speech request. narrate-intro works on prepare-intro output before images exist.
For a C project, plan first. New full run/resume calls this stage automatically;
--technical-plan and --max-chunks samples do not. An explicit --gemini-voice selection
is available; changing voice/style/source makes a separate preserved local take.
Use init --gemini-url/--gemini-voice to pin project defaults. Legacy projects remain
manual until narrate-intro is explicitly invoked.

## Resume and outputs

- Persist an identity and dispatch intent BEFORE speak; save job_id immediately after
  acknowledgement. Resume polls the same job. A timeout leaves it running, not resent.
- A lost acknowledgement or evicted/restarted job is recovered with a new CACHE-ONLY
  job (`max_chars=0`). Jobs serialize on MCP, so this can wait behind the original job.
  It retrieves published audio without another paid generation. Missing/expired audio
  is reported; it is not silently generated again.
- Completed project WAVs are reused offline after checksum validation. Init with
  --intro-package imports matching prepared audio/receipt, preserving its voice and
  model chain unless the user explicitly selects a different voice.
- `output/intro_gemini.wav` is the playable take; intro_gemini_receipt.json records
  actual model/voice, exact source/script/style hashes, measured duration, cached flag,
  MCP counts/chars and time. Versioned WAV/job records live in audio/gemini/.
- MCP does not return cloud token usage, currency cost, total provider HTTP attempts
  or remaining quota. Do not infer those from the character or logical-request count.

If Gemini is unavailable, keep the main video and report MAIN_READY_AWAITING_GEMINI_INTRO
(or the missing-visuals state when applicable). Once audio/illustrations are ready,
resume to assemble final.mp4. External recorded intro audio remains supported; record
its user-declared origin separately from an adapter-generated Gemini receipt.


C0.3.1 cache recovery explicitly probes later model caches with zero budget when the
primary cache is missing. The MCP treats a budget refusal as final for its automatic
fallback, so C must set start_engine for each remaining cache-only probe. At most the
pinned model chain is checked; no paid regeneration is introduced. Reused local audio
retains its original generation receipt; original counts/chars/time are provenance,
not another charge. The reuse flag and unchanged audio checksum distinguish reuse.


## Listener feedback and auditioning (0.4)

The listener rejected the first Charon sample and its lore-heavy climax opening.
New writing guidance establishes a person, a concrete promise/loss and one clear
unresolved tension before specialized names. It adapts to genre and treats feedback
as creative data; no quality score or word-count gate is added.

```sh
storyengine-video prepare-intro --project /workspace/production/intro-revision --novel-project /novel/projects/NAME --feedback-file /workspace/review.txt --previous-intro /workspace/production/previous-intro --source-chunks 60 --visual-budget 12
storyengine-video narrate-intro --project /workspace/production/intro-revision --gemini-voice Kore --preview
```

Use separate audition subfolders with the same intro_package.json for voice comparisons.
--preview exports output/intro_preview.m4a: dry speech at a two-pass -16LUFS/-1.5dBTP
TARGET, no music/SFX, limiter auto-gain disabled. Original WAV/receipt are preserved.
Comparing two requested voice candidates is not an automatic regeneration loop.
Schema success and completed WAVs do not establish listener approval.

At version0.4, Kore was the starting default for new projects. Existing C configs and prepared
receipts keep their chosen voice across upgrades, preventing silent recasting/new
charges. --gemini-voice overrides that pin explicitly. The first comparison uses Kore
and Puck. Google describes Kore as Firm, Puck as Upbeat, Charon as Informative; these
are casting hints, not proof of Vietnamese listening quality.
[Google voice descriptions](https://ai.google.dev/gemini-api/docs/generate-content/speech-generation?hl=en).


## Explicit energy profiles (0.5)

The listener now explicitly requires a heroic, fast, forceful opening. This supersedes
0.4's gentle default. epic_urgent_v1 is the new default, target30–45s and roughly90–130
Vietnamese whitespace units. The actor attacks immediately, drives through brief
clauses, builds pressure on a real cost/deadline and cuts at an unresolved peak.
No kitchen/landscape warm-up or reflective 'everything began...' ending. Strong acting
is separate from playback loudness; --preview still matches levels for fair comparison.

The four planning beats are first5s threat/death/paradox, then person+cost, then genuine
countdown/opposition, then open loop before solution. Timings/word targets guide the AI
only, not code gates. Templates adapt across genres; do not fabricate a death clock,
physical cost, money balance or villain quotation. In this story verify the accelerated
one-year-to-two-day deadline and distinguish already-spent coins from money still held.

Use --intro-profile epic_urgent_v1 explicitly on a new revision folder. The optional
intimate_story_v1 retains the gentler30–60s acting profile when explicitly requested;
family genre does not silently select it. Package profile pins casting/target metadata.
Both profiles now start with Leda, selected by the listener after female casting.
Retain her youthful clear female timbre; use a compact native-Vietnamese acting brief
with accurate tones and brisk phrasing rather than a forced syllables/minute target.
The full selected-voice intro is a separate take from the short casting excerpt.
Existing config and audio receipts still retain their selected voice, without new
generation on upgrade. Explicitly select Leda on a new revision to recast old audio.
No SSML, production labels or artificial ellipses are inserted in spoken narration.
