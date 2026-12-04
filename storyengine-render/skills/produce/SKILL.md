---
name: produce
description: Render a 1080p 24 fps illustrated story video from StoryEngine Plugin B and C, or resume a matching render checkpoint on Windows.
---

# StoryEngine D

Use the Windows launcher from the StoryEngine checkout at
`D:\Develop\skill-plugin\codex-novel\StoryEngine\storyengine-render\Run-StoryEngineRender.ps1`.
The Linux Codex plugin is the handoff entry, so coordinate the host render from
Codex Desktop. Read the [launcher guide](../../README.md) for the required B/C
inputs and flags.

Use the selected C delivery, its compatible B/C visual timeline and the
corresponding B project. Create a separate D project. For an excerpt set
`-Duration`; omit it for the full render. Keep the same flags and output path
when resuming. Use supplied branding for release and identify placeholders in
previews. Enable the illustrated narrator only when requested.

Report the actual output range, selected encoder, frame count, timing and
paths. Hand off the MP4, SRT, chapter list and render receipt for editorial
review. Publication is a separate action.
