from __future__ import annotations

import argparse
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

from . import __version__
from .config import RATES, TIERS, make_config
from .llm_client import MODEL_WAIT_POLICY, CodexClient, capabilities, read_settings
from .orchestrator import Engine
from .storage import Store
from .util import EngineError, atomic_write, dumps, project_lock


def parser():
    result = argparse.ArgumentParser(description="Seed-to-Novel V3: verified, resumable audio fiction")
    result.add_argument("--version", action="version", version=__version__)
    commands = result.add_subparsers(dest="command", required=True)
    for name in ("init", "run"):
        sub = commands.add_parser(
            name, help="Initialize without calls" if name == "init" else "Initialize and write"
        )
        source = sub.add_mutually_exclusive_group(required=True)
        source.add_argument("--seed")
        source.add_argument("--seed-file", type=Path)
        sub.add_argument("--project", type=Path)
        sub.add_argument("--lang", choices=RATES, default="vi")
        sub.add_argument("--genres", required=True, help="Exactly two comma-separated base genres")
        sub.add_argument("--duration", choices=TIERS, required=True)
        sub.add_argument("--custom", default="")
        sub.add_argument("--narration-rate", type=int)
        sub.add_argument("--model", help="Explicit project override; otherwise pin the Docker config model")
        sub.add_argument(
            "--effort", choices=("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")
        )
        sub.add_argument("--max-repairs", type=int, choices=(0, 1, 2), default=2)
        sub.add_argument("--final-revision-budget", type=int, choices=(0, 1, 2), default=2)
        sub.add_argument("--stop-after-plan", action="store_true")
        sub.add_argument("--profile", help="Pinned JSON channel profile or default")
        sub.add_argument("--channel-history", type=Path)
        sub.add_argument("--next-video-teaser")
        sub.add_argument("--force-uniform-effort", action="store_true")
        sub.add_argument(
            "--request-memory", choices=("full", "focused"), default="full",
            help="Use linked evidence for scene work, with paragraph-range expansion and full-history fallback",
        )
        sub.add_argument("--pilot-pair-beats", action="store_true",
                         help="Pilot: write eligible adjacent scenes in one call")
    sub = commands.add_parser("resume", help="Continue the same V3 project")
    sub.add_argument("--project", type=Path, required=True)
    sub.add_argument(
        "--retry-failed", action="store_true", help="Authorize fresh calls after an exhausted/invalid attempt"
    )
    sub.add_argument(
        "--complete-draft",
        action="store_true",
        help="Upgrade this project's execution policy: two repairs and delivery with honest QA findings",
    )
    for name in ("status", "validate", "export", "pause", "editorial-review"):
        sub = commands.add_parser(name)
        sub.add_argument("--project", type=Path, required=True)
        if name == "editorial-review":
            sub.add_argument(
                "--revise-once", action="store_true", help="Authorize one final revision of a legacy draft"
            )
        if name == "export":
            sub.add_argument("--upgrade-3part-audio", action="store_true", help="Explicitly generate intro/outro for a complete legacy body; no chapter rewriting")
    external = commands.add_parser("apply-external-review", help="Revise a complete micro-scene novel using a source-bound external review")
    external.add_argument("--project", type=Path, required=True)
    external.add_argument("--review-file", type=Path, required=True)
    external.add_argument("--audio-sha256", required=True)
    sub = commands.add_parser(
        "doctor", help="Inspect local runtime; --live makes one small technical model call"
    )
    sub.add_argument("--live", action="store_true")
    sub.add_argument("--report", type=Path, help="Save JSON diagnostics outside any story project")
    return result


def doctor(live=False, report=None):
    import tempfile

    caps, settings = capabilities(), read_settings()
    key = settings["provider"].get("env_key", "")
    result = {
        "engine_version": __version__,
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "codex_home": os.environ.get("CODEX_HOME"),
        "uid": os.getuid() if hasattr(os, "getuid") else None,
        "codex": caps,
        "provider": settings["provider_id"],
        "model": settings["model"],
        "effort": settings["effort"],
        "auth_mode": "env_key" if key else "none",
        "credential_present": bool(os.environ.get(key, "").strip()) if key else True,
        "live_test": "UNVERIFIED",
        "model_wait_policy": MODEL_WAIT_POLICY,
    }
    if live:
        with tempfile.TemporaryDirectory(prefix="novel-doctor-") as temp:
            client = CodexClient(
                Path(temp) / "calls", settings, progress=lambda m: print(m, file=sys.stderr)
            )
            value, metadata = client.call("smoke", {})
            if value != {"ok": True, "marker": "NOVEL_V3"}:
                raise EngineError("SMOKE", "Unexpected technical smoke response")
            result.update(live_test="PASS", live_call=metadata)
    if report:
        atomic_write(report, dumps(result))
    return result


def execute(args):
    if args.command == "doctor":
        return doctor(args.live, args.report)
    if args.command in ("init", "run"):
        seed = args.seed_file.read_bytes() if args.seed_file else args.seed.encode("utf-8")
        config = make_config(
            seed,
            args.lang,
            args.genres.split(","),
            args.duration,
            args.custom,
            args.narration_rate,
            args.model,
            args.effort,
            args.max_repairs,
            args.final_revision_budget,
            args.profile,
            args.channel_history,
            args.next_video_teaser,
            args.force_uniform_effort,
        )
        config["runtime"] = read_settings(args.model, args.effort)
        if getattr(args, "request_memory", "full") == "focused":
            from .source_memory import TARGETED_POLICY

            config["request_memory_policy"] = TARGETED_POLICY
        if getattr(args, "pilot_pair_beats", False):
            config["beat_writing_policy"] = "adjacent_pair_v1"
        config["runtime"].update(call_policy="micro_scene_v1", force_uniform_effort=args.force_uniform_effort)
        root = args.project or Path.cwd() / "projects" / (
            "novel-" + datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        )
        store = Store(root)
        store.initialize(config, seed)
        if args.command == "init":
            return store.status()
        return Engine(store, progress=lambda m: print(m, file=sys.stderr, flush=True)).run(stop_after_plan=args.stop_after_plan)
    store = Store(args.project)
    store.config()
    if args.command == "resume":
        if args.complete_draft:
            with project_lock(store.root):
                atomic_write(
                    store.root / "temp/completion-policy.json",
                    dumps(
                        {
                            "completion_policy": "deliver_draft_v1",
                            "max_repairs": 2,
                            "final_revision_budget": 2,
                        }
                    ),
                )
        return Engine(store, progress=lambda m: print(m, file=sys.stderr, flush=True)).run(args.retry_failed)
    if args.command == "editorial-review":
        return Engine(store, progress=lambda m: print(m, file=sys.stderr, flush=True)).editorial_review(
            args.revise_once
        )
    if args.command == "apply-external-review":
        from .review_import import apply_review

        engine = Engine(store, progress=lambda m: print(m, file=sys.stderr, flush=True))
        return apply_review(engine, args.review_file, args.audio_sha256)
    if args.command == "status":
        return store.status()
    if args.command == "pause":
        atomic_write(store.root / "temp/STOP", "pause requested\n")
        return {"pause_requested": True, "project": str(store.root)}
    if args.command == "validate":
        history = store.history()
        store.read()
        return {"valid": True, "revisions": len(history), "status": store.status()}
    if args.command == "export":
        with project_lock(store.root):
            if args.upgrade_3part_audio:
                state = store.read()
                if not state or state["active"]["chapter"] != store.config()["total_chapters"]:
                    raise EngineError("FRAMING_INPUT", "Complete the body before explicit audio upgrade")
                atomic_write(store.root / "temp/audio-policy.json", dumps({"audio_policy": "audio_script_3part_v1"}))
                store.export()  # Publish a truthful pending manifest before any new API call.
                from .framing import ensure_framing

                ensure_framing(Engine(store, progress=lambda m: print(m, file=sys.stderr, flush=True)))
            return {"export": store.export(), "status": store.status()}
    raise EngineError("COMMAND", "Unknown command")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = execute(args)
        print(dumps(result), end="")
        return 0
    except EngineError as exc:
        print(dumps({"ok": False, "code": exc.code, "error": str(exc)}), file=sys.stderr, end="")
        return 130 if exc.code == "PAUSED" else 2
    except (OSError, UnicodeError, ValueError) as exc:
        print(
            dumps({"ok": False, "code": "INPUT_OR_IO", "error": type(exc).__name__}), file=sys.stderr, end=""
        )
        return 2
