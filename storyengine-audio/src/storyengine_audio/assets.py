"""Sequential model generation with receipts and immutable, reusable raw assets."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import psutil
import soundfile as sf
from filelock import FileLock


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def audio_metrics(path: Path) -> dict:
    audio, rate = sf.read(path, dtype="float32", always_2d=True)
    if not audio.size or not np.isfinite(audio).all():
        raise ValueError("Generated audio is empty or non-finite: " + str(path))
    peak, rms = float(np.max(np.abs(audio))), float(np.sqrt(np.mean(audio**2)))
    if rms < 1e-7:
        raise ValueError("Generated audio is effectively silent: " + str(path))
    return {
        "sample_rate": rate,
        "channels": audio.shape[1],
        "samples": len(audio),
        "duration_seconds": len(audio) / rate,
        "peak": peak,
        "rms": rms,
        "near_full_scale_fraction": float(np.mean(np.abs(audio) >= 0.999)),
        "sha256": sha256(path),
    }


def write_derived_audio(path: Path, audio: np.ndarray, rate: int) -> bool:
    """Publish a float WAV or verify an already-written stem during resume."""
    if path.exists():
        saved, saved_rate = sf.read(path, dtype="float32", always_2d=True)
        if saved_rate != rate or saved.shape != audio.shape or not np.array_equal(saved, audio):
            raise RuntimeError(
                "Existing derived audio differs; preserve it and use a revision: " + str(path)
            )
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, suffix=".wav.tmp")
    os.close(fd)
    try:
        sf.write(temporary, audio, rate, subtype="FLOAT", format="WAV")
        os.link(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return False


def generate(
    project: Path, upstream: Path, runtime: dict, asset: dict, *, threads: int = 8
) -> dict:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", asset["id"]):
        raise ValueError("Asset ID must be a safe ASCII filename.")
    request = {
        **asset,
        "threads": threads,
        "precision": "w8a8",
        "steps": 8,
        "cfg": 1.0,
        "upstream_commit": runtime["upstream_commit"],
        "model_repository": runtime["model_repository"],
        "model_revision": runtime["model_revision"],
    }
    signature = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
    receipt_path = project / "receipts" / (asset["id"] + ".json")
    output = project / "assets" / (asset["id"] + ".wav")
    script = upstream / "optimized/tflite/scripts/sa3_tflite.py"
    output.parent.mkdir(parents=True, exist_ok=True)
    (project / "logs").mkdir(parents=True, exist_ok=True)
    # One generation at a time; this does not impose a content or execution deadline.
    with FileLock(str(upstream / ".storyengine-generation.lock")):
        if receipt_path.exists():
            old = json.loads(receipt_path.read_text("utf-8"))
            if old["signature"] != signature:
                raise RuntimeError("Asset request changed; use a new asset ID/revision.")
            if old["status"] == "completed":
                if not output.exists() or sha256(output) != old["audio"]["sha256"]:
                    raise RuntimeError(
                        "Completed asset missing or changed; preserve and investigate."
                    )
                return {**old, "reused": True}
            raise RuntimeError(
                "Unresolved prior attempt exists; reconcile its output/process before retry."
            )
        if output.exists():
            raise RuntimeError("Asset exists without a receipt; do not overwrite it.")
        record = {
            "signature": signature,
            "request": request,
            "status": "intent",
            "started_at": datetime.now(UTC).isoformat(),
            "output": str(output),
        }
        atomic_json(receipt_path, record)
        args = [
            sys.executable,
            "-X",
            "utf8",
            str(script),
            "--dit",
            asset["model"],
            "--decoder",
            "same-s",
            "--precision",
            "w8a8",
            "--seconds",
            str(asset["seconds"]),
            "--steps",
            "8",
            "--seed",
            str(asset["seed"]),
            "--cfg",
            "1.0",
            "--threads",
            str(threads),
            "--prompt",
            asset["prompt"],
            "--out",
            str(output),
        ]
        started, peak_rss, peak_private, cpu_seconds = time.perf_counter(), 0, 0, 0.0
        log_path = project / "logs" / (asset["id"] + ".log")
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                args,
                stdout=log,
                stderr=subprocess.STDOUT,
                cwd=script.parent.parent,
                stdin=subprocess.DEVNULL,
            )
            record.update(status="running", pid=process.pid, log=str(log_path))
            atomic_json(receipt_path, record)
            while process.poll() is None:
                try:
                    parent = psutil.Process(process.pid)
                    rss, private, cpu = 0, 0, 0.0
                    for child in [parent, *parent.children(recursive=True)]:
                        try:
                            mem = child.memory_info()
                            rss += mem.rss
                            private += getattr(mem, "private", mem.vms)
                            times = child.cpu_times()
                            cpu += times.user + times.system
                        except psutil.Error:
                            continue
                    peak_rss, peak_private, cpu_seconds = (
                        max(peak_rss, rss),
                        max(peak_private, private),
                        max(cpu_seconds, cpu),
                    )
                except psutil.Error:
                    pass
                time.sleep(0.25)
        record.update(
            returncode=process.returncode,
            wall_seconds=time.perf_counter() - started,
            peak_rss_bytes=peak_rss,
            peak_private_bytes=peak_private,
            process_cpu_seconds=cpu_seconds,
            finished_at=datetime.now(UTC).isoformat(),
        )
        if process.returncode:
            record.update(status="failed", error="Model process failed; see preserved log.")
            atomic_json(receipt_path, record)
            raise RuntimeError("Generation failed for " + asset["id"] + "; log: " + str(log_path))
        try:
            metrics = audio_metrics(output)
            if abs(metrics["duration_seconds"] - asset["seconds"]) > 1 / metrics["sample_rate"]:
                raise ValueError("Generated duration does not match requested asset scope.")
            record.update(status="completed", audio=metrics, reused=False)
        except Exception as exc:
            record.update(status="failed_validation", error=str(exc))
            atomic_json(receipt_path, record)
            raise
        atomic_json(receipt_path, record)
        return record
