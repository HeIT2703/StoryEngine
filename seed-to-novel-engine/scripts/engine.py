#!/usr/bin/env python3
"""Run THIS installed plugin's source, even if another engine is on sys.path."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from novel_engine.cli import main

raise SystemExit(main())
