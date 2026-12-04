"""Shared isolated-Docker model direction, with bounded format repair only."""

import os
from pathlib import Path

from .provider import CodexClient, read_settings
from .schemas import validate
from .util import EngineError


class Director:
    def __init__(self, root, model=None, timeout=300):
        self.root, self.model = Path(root), model
        self.timeout = timeout

    def chat(self, role, context, checker=lambda value: None):
        if self.model is None:
            if (
                os.name == "nt"
                or not Path("/.dockerenv").exists()
                or os.environ.get("CODEX_HOME") != "/home/node/.codex"
            ):
                raise EngineError(
                    "DOCKER_REQUIRED", "AI direction must run inside the user's isolated Codex Docker"
                )
            self.model = CodexClient(self.root / "model", read_settings(), timeout=self.timeout)
        failure = None
        for attempt in range(3):
            try:
                value, meta = self.model.call(role, context, attempt)
                validate(role, value)
                checker(value)
                return value, meta
            except EngineError as exc:
                if exc.code != "MODEL_SCHEMA":
                    raise
                failure = exc
                context = {**context, "format_repair": str(exc)}
        raise failure
