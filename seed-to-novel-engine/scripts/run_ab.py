#!/usr/bin/env python3
"""Docker job entrypoint; every creative call still goes through isolated Codex CLI."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from novel_engine.pipeline_job import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
