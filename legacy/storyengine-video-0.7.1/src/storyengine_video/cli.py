from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from .engine import Engine
from .gemini_tts import doctor as gemini_doctor
from .gemini_tts import generate_intro, settings_for
from .intro import attach_visuals, prepare
from .prompts import INTRO_PROFILES
from .source import initialize
from .util import EngineError, atomic_write, digest, dumps, load_json, project_lock, utc_now
from .worker import MediaClient, serve


def parser():
    root = argparse.ArgumentParser(description="StoryEngine Video — narrated anime videos")
    commands = root.add_subparsers(dest="command", required=True)
    for name in ("narrate-intro", "gemini-doctor"):
        speech = commands.add_parser(name)
        speech.add_argument("--project", type=Path, required=True)
        speech.add_argument("--gemini-url")
        speech.add_argument("--gemini-voice")
        speech.add_argument("--gemini-cache-root")
        speech.add_argument("--gemini-windows-cache")
        speech.add_argument("--max-chars", type=int)
        speech.add_argument("--host-render", action="store_true")
        if name == "narrate-intro":
            speech.add_argument(
                "--preview", action="store_true", help="Export a dry loudness-matched audition"
            )
    intro = commands.add_parser("prepare-intro")
    intro.add_argument("--project", type=Path, required=True, help="New folder for C's intro package")
    intro.add_argument("--novel-project", type=Path, required=True)
    intro.add_argument("--model-timeout-seconds", type=int, default=600)
    intro.add_argument("--feedback-file", type=Path)
    intro.add_argument("--previous-intro", type=Path)
    intro.add_argument("--source-chunks", type=int, help="Optional opening-only scope, explicitly recorded")
    intro.add_argument("--visual-budget", type=int)
    intro.add_argument("--intro-profile", choices=tuple(INTRO_PROFILES))
    init = commands.add_parser("init")
    init.add_argument("--project", type=Path, required=True)
    init.add_argument("--novel-project", type=Path, required=True)
    init.add_argument("--visual-project", type=Path, required=True)
    init.add_argument("--allow-partial-visuals", action="store_true", help="Explicit preview import; never a complete production handoff")
    init.add_argument("--intro-package", type=Path)
    init.add_argument("--model-timeout-seconds", type=int, default=600)
    init.add_argument("--voice", default="Ngọc Huyền")
    init.add_argument("--resolution", choices=("1080p", "720p"), default="1080p")
    init.add_argument("--fps", type=int, choices=(24, 30), default=24)
    init.add_argument("--encoder", choices=("auto", "nvenc", "cpu"), default="auto")
    init.add_argument("--tts-url", default="http://host.docker.internal:8779/mcp")
    init.add_argument("--gemini-url")
    init.add_argument("--gemini-voice")
    for name in (
        "plan",
        "narrate",
        "assemble",
        "render",
        "run",
        "resume",
        "status",
        "attach-intro",
        "attach-intro-visuals",
        "feedback",
        "library-add",
    ):
        command = commands.add_parser(name)
        command.add_argument("--project", type=Path, required=True)
        command.add_argument("--host-render", action="store_true")
        if name in ("run", "resume", "render", "narrate", "assemble"):
            command.add_argument("--max-chunks", type=int)
        if name in ("plan", "run", "resume"):
            command.add_argument(
                "--technical-plan", action="store_true", help="Engineering fixture; skips AI direction"
            )
        if name == "attach-intro":
            command.add_argument("--audio", type=Path, required=True)
            command.add_argument("--provider", default="user_supplied_unknown")
        if name == "attach-intro-visuals":
            command.add_argument("--visual-project", type=Path, required=True)
        if name == "feedback":
            command.add_argument("--file", type=Path, required=True)
            command.add_argument("--author", default="user")
        if name == "library-add":
            command.add_argument("--audio", type=Path, required=True)
            command.add_argument(
                "--mood",
                choices=("calm", "warm", "mystery", "tension", "sorrow", "wonder", "resolve"),
                required=True,
            )
            command.add_argument("--source", required=True)
            command.add_argument("--license", required=True)
            command.add_argument("--attribution", default="")
    worker = commands.add_parser("worker")
    worker.add_argument("--project", type=Path, required=True)
    worker.add_argument("--port", type=int, default=8781)
    return root


def gemini_options(args):
    return {
        k: v
        for k, v in {
            "url": getattr(args, "gemini_url", None),
            "voice": getattr(args, "gemini_voice", None),
            "cache_root": getattr(args, "gemini_cache_root", None),
            "windows_cache": getattr(args, "gemini_windows_cache", None),
            "max_chars": getattr(args, "max_chars", None),
        }.items()
        if v is not None
    }


def automatic_intro(engine, technical=False, max_chunks=None):
    if technical or max_chunks is not None or engine.config.get("intro_provider") != "gemini_mcp_v1":
        return
    if engine.state.get("intro"):
        return
    try:
        asyncio.run(engine.narrate_intro())
    except Exception as exc:
        engine.state["intro_error"] = {
            "code": getattr(exc, "code", type(exc).__name__),
            "message": "Gemini introduction is pending; resume its saved job after the service recovers",
            "time": utc_now(),
        }
        engine.save()
        print("Gemini introduction pending; continuing the main story with saved checkpoints", flush=True)


def main(argv=None):
    args = parser().parse_args(argv)
    if getattr(args, "max_chunks", None) is not None and args.max_chunks < 1:
        parser().error("--max-chunks must be positive")
    try:
        if args.command == "gemini-doctor":
            print(dumps(asyncio.run(gemini_doctor(settings_for(args.project, gemini_options(args))))))
            return 0
        if args.command == "narrate-intro":
            with project_lock(args.project):
                if (args.project / "config.json").exists():
                    receipt = asyncio.run(
                        Engine(args.project, args.host_render).narrate_intro(gemini_options(args))
                    )
                else:
                    receipt = asyncio.run(generate_intro(args.project, gemini_options(args)))
                if args.preview:
                    preview = MediaClient(args.project, args.host_render).call(
                        {
                            "action": "voice_preview",
                            "audio": "output/intro_gemini.wav",
                            "target": "output/intro_preview.m4a",
                        }
                    )
                    atomic_write(args.project / "output/intro_preview_receipt.json", dumps(preview))
                    receipt = {**receipt, "preview": preview}
            print(dumps(receipt))
            return 0
        if args.command == "worker":
            serve(args.project, args.port)
            return 0
        if args.command == "prepare-intro":
            with project_lock(args.project):
                package = prepare(
                    args.project,
                    args.novel_project,
                    timeout=args.model_timeout_seconds,
                    feedback=args.feedback_file.read_text(encoding="utf-8") if args.feedback_file else None,
                    previous_intro=args.previous_intro,
                    source_chunk_limit=args.source_chunks,
                    visual_budget=args.visual_budget,
                    intro_profile=args.intro_profile,
                )
            print(
                dumps(
                    {
                        "intro_package": str(args.project / "intro_package.json"),
                        "source_scope": package["source_scope"],
                        "audio_generated": False,
                        "visual_requests": len(package["hook"]["visual_requests"]),
                    }
                )
            )
            return 0
        if args.command == "init":
            with project_lock(args.project):
                width, height = (1920, 1080) if args.resolution == "1080p" else (1280, 720)
                initialize(
                    args.project,
                    args.novel_project,
                    args.visual_project,
                    voice=args.voice,
                    width=width,
                    height=height,
                    fps=args.fps,
                    encoder=args.encoder,
                    tts_url=args.tts_url,
                    intro_package=args.intro_package,
                    model_timeout_seconds=args.model_timeout_seconds,
                    gemini_settings=gemini_options(args),
                    allow_partial_visuals=args.allow_partial_visuals,
                )
            print("Initialized StoryEngine Video")
            return 0
        with project_lock(args.project):
            engine = Engine(args.project, args.host_render)
            if args.command == "status":
                print(
                    dumps(
                        {
                            "status": engine.state["status"],
                            "narration_ready": sum(
                                "samples" in v for v in engine.state["narration"].values()
                            ),
                            "narration_total": len(engine.inputs["chunks"]),
                            "gemini_mcp": "local_adapter_available",
                            "intro_audio_ready": bool(engine.state.get("intro")),
                            "intro_error": engine.state.get("intro_error"),
                        }
                    )
                )
            elif args.command == "feedback":
                values = engine.feedback()
                values.append(
                    {
                        "author": args.author,
                        "text": args.file.read_text(encoding="utf-8"),
                        "created": utc_now(),
                        "source_sha256": engine.config["source_sha256"],
                    }
                )
                atomic_write(args.project / "feedback.json", dumps(values))
                print("Saved feedback as data; existing production was preserved")
            elif args.command == "library-add":
                raw = args.audio.read_bytes()
                name = "assets/library/" + digest(raw) + args.audio.suffix.lower()
                atomic_write(args.project / name, raw)
                engine.media.call({"action": "probe", "path": name})
                path = args.project / "sound_library.json"
                library = load_json(path) if path.exists() else {}
                library[args.mood] = {
                    "path": name,
                    "sha256": digest(raw),
                    "source": args.source,
                    "license": args.license,
                    "attribution": args.attribution,
                    "rights_asserted_by_user": True,
                }
                atomic_write(path, dumps(library))
                print("Registered soundtrack with provenance")
            elif args.command == "attach-intro":
                engine.attach_intro(args.audio, args.provider)
                print("Intro audio attached; resume to assemble")
            elif args.command == "attach-intro-visuals":
                package_path = args.project / "intro_package.json"
                hook = load_json(package_path if package_path.exists() else args.project / "plan.json")[
                    "hook"
                ]
                print(
                    dumps(
                        attach_visuals(
                            args.project, args.visual_project, engine.config["source_sha256"], hook
                        )
                    )
                )
            elif args.command == "plan":
                engine.plan(args.technical_plan)
                print("Direction and intro script saved")
            elif args.command == "narrate":
                asyncio.run(engine.narrate(args.max_chunks))
            elif args.command == "assemble":
                engine.assemble(args.max_chunks)
                print("Measured timeline and audio mix saved")
            elif args.command == "render":
                engine.render(args.max_chunks)
                print(engine.state["status"])
            else:
                engine.plan(args.technical_plan)
                automatic_intro(engine, args.technical_plan, args.max_chunks)
                asyncio.run(engine.narrate(args.max_chunks))
                engine.render(args.max_chunks)
                print(engine.state["status"])
        return 0
    except Exception as exc:
        message = (
            str(exc)
            if isinstance(exc, (EngineError, OSError, ValueError))
            else "Technical service error; inspect service logs and resume this project"
        )
        state_path = args.project / "state.json"
        if state_path.exists():
            saved = load_json(state_path)
            saved["last_error"] = {
                "code": getattr(exc, "code", type(exc).__name__),
                "message": message,
                "time": utc_now(),
            }
            atomic_write(state_path, dumps(saved))
        print(
            dumps(
                {
                    "error": getattr(exc, "code", type(exc).__name__),
                    "message": message,
                    "details": getattr(exc, "details", None),
                    "recovery": "Keep this project and resume after resolving the reported technical issue",
                }
            )
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
