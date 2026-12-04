---
name: novel-setup
description: Check the installed Seed-to-Novel V3 runtime and its isolated Codex provider without starting a story.
---

Find the plugin root by walking up from this file to `plugin.json`. Run the executable
in `NOVEL_ENGINE_PYTHON` (one path), otherwise `python3` on Linux or `python` on Windows,
with `<plugin-root>/scripts/engine.py doctor`. In Docker the interpreter is
`/opt/novel-venv/bin/python`; do not call or reconfigure Windows Codex.

Report engine/CLI version, Linux UID, CODEX_HOME, provider/model/effort and whether the
declared environment key is present. Do not print credentials, config contents or env values.
`doctor` is local-only. If the user requests connection validation, `doctor --live`
makes one small structured technical request and reports usage; it does not create fiction.
Local diagnostics alone do not establish upstream access or story quality.

Do not change auth, provider, model, history, existing projects or permissions. Do not
install dependencies globally, initialize a story or run production as part of setup.
If a runtime/package is missing, use the documented Docker packaging in README.md or
report the concrete missing dependency instead of modifying site-packages.
