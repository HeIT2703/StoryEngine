# Revision recovery and a single A+B Docker job (4.8.1)

A rejected candidate consumes its round, not the remaining whole-story budget. The
next round receives its audit and comparison regressions. The committed edition stays
intact until another complete edition is selected. Explicit resume repairs old
finished=true state caused solely by retaining the original; it never resets consumed
rounds or no-actionable decisions. Rejected text is evidence, not canonical story state.

For a request explicitly covering A+B, use one Docker job:

```sh
/opt/novel-venv/bin/python <Novel-plugin>/scripts/run_ab.py \
  --job-root /workspace/runs/<name> \
  --novel-project /workspace/projects/<name> \
  --visual-project /workspace/illustrations/<name> \
  --seed-file /workspace/seed.txt --duration 1h --genres 'Tiên hiệp,Trọng sinh'
```

The verified image's Visual plugin is /opt/novel-marketplace/plugins/story-to-manhua;
--visual-plugin can name another explicitly selected installed package. The job runs
only in Linux as node/uid1000, CODEX_HOME=/home/node/.codex. Creative calls still use
each engine's isolated Codex subprocess with its pinned provider/model. The job itself
makes no model call: it consumes native progress in code, verifies A's complete script
hash and passes its actual path to B, without assuming a /novel mount.

--resume skips completed A, verifies its unchanged script and resumes unfinished stages.
A new job refuses existing targets. Source/duration/genre/sample arguments are bound
in job.json. Failed stages retain exit code and logs; no outer editing loop or timeout
is added. Execution seconds are distinct from time spanning pauses between processes.
--visual-plan-only runs B text planning without GPU work. --max-shots is only for an
explicit image sample. A completed job may have findings/unreviewed images: inspect
delivery reports, stage result phases and manifests. This job does not create TTS/MP4.
