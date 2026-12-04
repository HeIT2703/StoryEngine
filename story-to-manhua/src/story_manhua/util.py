from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path


class EngineError(Exception):
    def __init__(self, code: str, message: str, details=None):
        super().__init__(message)
        self.code = code
        self.details = details


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def digest(value):
    if isinstance(value, str):
        value = value.encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise EngineError("INVALID_FILE", f"Cannot read JSON: {path}") from exc


def sync_directory(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def atomic_write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = value.encode("utf-8") if isinstance(value, str) else value
    fd, name = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        # Docker Desktop/Windows readers can briefly deny rename. Retry only
        # sharing/permission contention; keep the previous complete file intact.
        for attempt in range(8):
            try:
                os.replace(name, path)
                break
            except OSError as error:
                if error.errno not in {errno.EACCES, errno.EPERM, errno.EBUSY} or attempt == 7:
                    raise
                time.sleep(min(0.02 * 2 ** attempt, 0.5))
        sync_directory(path.parent)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextlib.contextmanager
def project_lock(root):
    """Kernel-owned lock: process death releases it, without stale-PID deletion."""
    path = Path(root) / ".engine.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt

            try:
                # Windows byte-range locks also deny reads by other file handles.
                # Inspect length with fstat, never read the locked byte before locking.
                if os.fstat(stream.fileno()).st_size == 0:
                    stream.write(b"0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise EngineError("PROJECT_BUSY", "Another runner holds this project") from exc
        else:
            import fcntl

            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise EngineError("PROJECT_BUSY", "Another runner holds this project") from exc
        yield
    finally:
        stream.close()


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def clean_prose(text):
    """Do not alter committed text after verification; clean the draft first."""
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(?m)^\s*#{1,6}\s+", "", text)
    text = text.replace("**", "").replace("__", "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"
