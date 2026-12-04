---
name: score-narration
description: Run or monitor StoryEngine Plugin C to produce Ngọc Huyền Best narration, timed Vietnamese subtitles and a scene-specific musical score from the approved Plugin A export.
---

# StoryEngine Audio

Use the Windows launcher at [Run-StoryEngineAudio.ps1](../../Run-StoryEngineAudio.ps1).
The [package README](../../README.md) documents the invocation and output paths.

For production, pin the approved A output and confirm that B finished from the
same source hash and revision. Use a dedicated C project folder. Resume by repeating
the same invocation on that folder after checking for a running worker or Docker job.

The launcher delegates text and music direction to GPT-6 Luna max through
ProxyPal in the isolated Codex Docker. The host executes the configured TTS
and local CUDA music backend. A monitoring task reads `status.json`,
`codex/**/NNN.receipt.json`, clip sidecars and the music receipts. It uses the
launcher for both initial execution and resume.

The final status is `completed` only after validating the WAV/SRT and delivery
hashes. Hand off `delivery/preview.html`, `delivery/timeline.json`, `delivery/master.wav`,
`delivery/music.wav`, and the clean narration and SRT under `voice/audio/`.

Use timestamps from the Ngọc Huyền Best MCP response. Music should follow scene
changes and sustained emotional turns. The narration mix keeps voice gain at unity.
