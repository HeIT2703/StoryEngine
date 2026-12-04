import argparse
import asyncio
import os
import sys
from pathlib import Path

from . import __version__
from .backend import MODEL_ALIAS, MODEL_ID, MODEL_LABEL, MODEL_SPEC
from .directing import load_brief
from .engine import SINGLE_PASS_POLICY, Engine, Project, load, save, selected_index, source_units
from .images import connect
from .model_routing import DEFAULT_PROFILE, PROFILES, runtime_profile
from .novel_source import load_novel, load_portable
from .pipeline import DEFAULT_WORKERS
from .pipeline import POLICY as PIPELINE_POLICY
from .provider import capabilities, read_settings
from .semantic_shots import POLICY as SEMANTIC_POLICY
from .shot_policy import POLICY as SHOT_POLICY
from .timing import import_timing
from .util import EngineError, atomic_write, digest, dumps, load_json, project_lock, utc_now
from .visual_beats import POLICY as VISUAL_POLICY
from .visual_style import DEFAULT_STYLE, REFERENCE, default_profile


def parser():
    p = argparse.ArgumentParser(
        description="Character-first full-color anime story illustrations via Local Image MCP"
    )
    p.add_argument("--version", action="version", version=__version__)
    commands = p.add_subparsers(dest="command", required=True)
    for name in ("init", "run"):
        sub = commands.add_parser(name)
        sub.add_argument("--project", type=Path, required=True)
        if name == "run":
            sub.add_argument("--single-attempt", action="store_true", help="Diagnostic only: return on a service interruption instead of supervising")
        source = sub.add_mutually_exclusive_group(required=True)
        source.add_argument("--story-file", type=Path)
        source.add_argument("--novel-project", type=Path)
        sub.add_argument("--handoff-file", type=Path, help="Portable A visual_handoff.json paired with --story-file")
        # Keep old launch commands working; all newly created projects use unified anime.
        sub.add_argument(
            "--style",
            choices=(DEFAULT_STYLE, "manhua-color", "manga-color"),
            default=DEFAULT_STYLE,
            help=argparse.SUPPRESS,
        )
        sub.add_argument("--lang", default="vi")
        sub.add_argument("--preferences", default="")
        sub.add_argument("--intro-brief", type=Path, help="C source-linked intro_visual_requests.json")
        sub.add_argument(
            "--mcp-url",
            default="http://host.docker.internal:8777/mcp"
            if sys.platform == "linux"
            else "http://127.0.0.1:8777/mcp",
        )
        sub.add_argument("--narration-rate", type=int, default=160)
        sub.add_argument("--target-seconds-per-shot", type=float, default=8.0)
        sub.add_argument("--shot-policy", choices=(SEMANTIC_POLICY, SHOT_POLICY), default=SEMANTIC_POLICY,
                         help="Semantic grouping (default) or the pinned legacy per-sentence image layout")
        sub.add_argument("--intro-seconds-per-shot", type=float, default=2.5)
        sub.add_argument("--batch-units", type=int, default=24)
        sub.add_argument("--max-regenerations", type=int, choices=(0, 1, 2), default=0, help=argparse.SUPPRESS)
        sub.add_argument("--max-shots", type=int)
        sub.add_argument("--audio-timing", type=Path, help="Source-unit JSON, SRT or VTT from the narrated audio")
        sub.add_argument("--model-timeout-seconds", type=int, default=0, help=argparse.SUPPRESS)
        sub.add_argument("--prompt-batch-size", type=int, choices=range(1, 7), default=6)
        sub.add_argument("--pipeline-workers", type=int, default=DEFAULT_WORKERS, help="Concurrent independent text jobs; GPU dispatch stays serialized")
        sub.add_argument("--uniform-effort", action="store_true", help="Use the configured parent effort uniformly instead of role efforts")
        sub.add_argument("--text-model-profile", choices=tuple(PROFILES), default=DEFAULT_PROFILE,
                         help="Text routing: Sol/medium shot workers by default; explicit provider routing selects the endpoint")
        sub.add_argument("--reference-matte", choices=("neutral", "preserve"), default="neutral",
                         help="CPU conditioning only; preserve disables near-white edge replacement")
    for name in ("resume", "supervise", "plan", "status", "export", "pause"):
        sub = commands.add_parser(name)
        sub.add_argument("--project", type=Path, required=True)
        if name in {"resume", "supervise"}:
            if name == "resume":
                sub.add_argument("--single-attempt", action="store_true", help="Diagnostic only: disable service waiting for this invocation")
            if name == "supervise":
                sub.add_argument("--resume-paused", action="store_true", help="Explicitly resume a user-paused project once at startup")
            sub.add_argument("--text-model-profile", choices=tuple(PROFILES),
                             help="Persist a model-routing override for future text jobs; existing boards/images stay unchanged")
            sub.add_argument("--pipeline-workers", type=int, help="Persist a scheduling override without changing the original project config")
            sub.add_argument("--upgrade-workflow", action="store_true", help="Resume legacy boards with frozen scene contracts and pipelined execution")
            sub.add_argument("--max-shots", type=int)
            sub.add_argument("--network-retries", type=int, choices=range(0, 11),
                             help="Persist an explicit HTTP/stream retry override for this project")
    sub = commands.add_parser("attach-timing")
    sub.add_argument("--project", type=Path, required=True)
    sub.add_argument("--timings", type=Path, required=True)
    for name in ("verify-delivery", "align-audio"):
        sub = commands.add_parser(name)
        sub.add_argument("--project", type=Path, required=True)
        sub.add_argument("--manifest-sha256", required=True, help="Approved B video_manifest.json checksum")
        if name == "align-audio":
            sub.add_argument("--timings", type=Path, required=True, help="C subtitle_timing.json")
            sub.add_argument("--narration", type=Path, required=True, help="Original C narration WAV")
            sub.add_argument("--output", type=Path, required=True, help="Separate aligned timeline JSON")
    sub = commands.add_parser("doctor")
    sub.add_argument("--project", type=Path, help="Verify pinned project inputs and actual per-role routes")
    sub.add_argument(
        "--mcp-url",
        default="http://host.docker.internal:8777/mcp"
        if sys.platform == "linux"
        else "http://127.0.0.1:8777/mcp",
    )
    return p


def initialize(args):
    root = args.project.resolve()
    package = Path(__file__).resolve().parents[2]
    if root == package or package in root.parents:
        raise EngineError("INPUT", "Illustration projects must live outside the plugin")
    if (
        not 40 <= args.narration_rate <= 1000
        or not 2 <= args.target_seconds_per_shot <= 30
        or not 1 <= args.intro_seconds_per_shot <= 10
        or not 1 <= args.batch_units <= 48
        or (args.max_shots is not None and args.max_shots < 1)
        or args.pipeline_workers < 1
    ):
        raise EngineError("INPUT", "Invalid narration rate, target shot duration or batch size")
    if args.handoff_file and not args.story_file:
        raise EngineError("INPUT", "Use --handoff-file with --story-file")
    source_path = args.story_file
    if args.novel_project:
        source_path = args.novel_project / "output/full_novel_audio.txt"
    raw = source_path.read_bytes()
    novel = load_novel(args.novel_project, raw) if args.novel_project else load_portable(args.handoff_file, raw) if args.handoff_file else None
    source_manifest = None
    if args.novel_project:
        manifest_path = args.novel_project / "output/audio_manifest.json"
        if manifest_path.exists():
            source_manifest = load_json(manifest_path)
            if source_manifest.get("policy") == "audio_script_3part_v1" and (not source_manifest.get("script_complete") or not source_manifest.get("complete") or digest(raw) != source_manifest.get("audio_text_sha256")):
                raise EngineError("SOURCE_MISMATCH", "A three-part script must be complete and hash-matched before illustration")
    text = raw.decode("utf-8-sig")
    if not text.strip():
        raise EngineError("INPUT", "Provide a nonempty UTF-8 story")
    config = {
        "format_version": 1,
        "engine_version": __version__,
        "created_at": utc_now(),
        "source_sha256": digest(raw),
        "style": DEFAULT_STYLE,
        "image_backend": dict(MODEL_SPEC),
        "visual_profile": default_profile(),
        "language": args.lang,
        "preferences": args.preferences,
        "mcp_url": args.mcp_url,
        "width": 1536,
        "height": 864,
        "narration_rate": args.narration_rate,
        "target_seconds_per_shot": args.target_seconds_per_shot,
        "intro_seconds_per_shot": args.intro_seconds_per_shot,
        "shot_policy": args.shot_policy,
        "visual_beat_policy": VISUAL_POLICY,
        "conditioning_policy": {"mode": "cpu_bust_matte_v1", "matte": args.reference_matte == "neutral"},
        "character_reference": {"background": "white", "framing": "full_body", "width": 1024, "height": 1536},
        "batch_units": args.batch_units,
        "max_regenerations": 0,
        "model_timeout_seconds": 0,
        "prompt_batch_size": args.prompt_batch_size,
        "image_policy": dict(SINGLE_PASS_POLICY),
        "runtime": read_settings(),
        "workflow_policy": PIPELINE_POLICY,
        "pipeline_workers": args.pipeline_workers,
        "force_uniform_effort": args.uniform_effort,
        "text_model_profile": args.text_model_profile,
    }
    from .moss_prompt import POLICY as MOSS_PROMPT_POLICY
    from .semantic_shots import POLICY as SEMANTIC_POLICY

    if args.shot_policy == SEMANTIC_POLICY:
        config["drawing_prompt_policy"] = MOSS_PROMPT_POLICY
        from .source_contracts import POLICY as SOURCE_CONTRACT_POLICY

        config["scene_contract_policy"] = SOURCE_CONTRACT_POLICY
        from .cinematic import POLICY as SCREEN_COVERAGE_POLICY

        config["screen_coverage_policy"] = SCREEN_COVERAGE_POLICY
        from .coherent_cast import POLICY as CAST_COMPOSITION_POLICY

        config["reference_composition_policy"] = CAST_COMPOSITION_POLICY
        from .staged_design import PORTRAIT_POLICY

        config["canonical_prompt_policy"] = PORTRAIT_POLICY
        from .planning_context import POLICY as PLANNING_CONTEXT_POLICY

        config["planning_context_policy"] = PLANNING_CONTEXT_POLICY
        config["conditioning_policy"]["mode"] = "cpu_focus_reference_v2"
    if source_manifest and source_manifest.get("policy") == "audio_script_3part_v1":
        config["source_audio_policy"] = source_manifest["policy"]
        config["source_segments"] = source_manifest["segments"]
        config["narration_rate"] = source_manifest["narration_rate"]
    if novel:
        config["novel_source"] = {"policy": novel["policy"], "source_revision": novel["source_revision"],
                                  "snapshot_sha256": digest(dumps(novel)),
                                  "verification": "portable_source_bound" if args.handoff_file else "committed_revision_verified"}
        config.setdefault("source_segments", novel["source_segments"])
        if novel.get("narration_rate"):
            config["narration_rate"] = novel["narration_rate"]
        if args.shot_policy == SEMANTIC_POLICY:
            from . import anchor_identity, planning_prefetch, visible_scene

            config["visual_design_policy"] = anchor_identity.DESIGN_POLICY
            config["canonical_prompt_policy"] = anchor_identity.POLICY
            config["scene_prompt_policy"] = visible_scene.POLICY
            config["export_policy"] = "durable_status_periodic_exports_v1"
            config["planning_prefetch_policy"] = planning_prefetch.EARLY_POLICY
    if getattr(args, "intro_brief", None):
        config["intro_brief"] = load_brief(args.intro_brief, raw, text)
        config["intro_brief_sha256"] = digest(dumps(config["intro_brief"]))
    audio_timing = import_timing(args.audio_timing, source_units(text), config["source_sha256"]) if args.audio_timing else None
    try:
        root.mkdir(parents=True, exist_ok=False)
    except FileExistsError as error:
        raise EngineError(
            "PROJECT_EXISTS", "Project already exists; resume it or choose a new path"
        ) from error
    atomic_write(root / "source.txt", raw)
    if novel:
        atomic_write(root / "novel_source.json", dumps(novel))
    atomic_write(root / "style-reference.png", REFERENCE.read_bytes())
    if audio_timing:
        save(root / "audio_timing.json", audio_timing)
    save(root / "project.json", config)
    save(
        root / "state.json",
        {"config_sha256": digest(dumps(config)), "phase": "INITIALIZED", "assets": {}, "boards": {}},
    )
    return Project(root)


async def execute(args):
    if args.command in {"verify-delivery", "align-audio"}:
        from .delivery import verified_manifest

        manifest, verification = verified_manifest(args.project, args.manifest_sha256)
        if args.command == "verify-delivery":
            return verification
        from .timing import align_delivery

        return align_delivery(args, manifest, verification)
    supervised = args.command == "supervise" or (
        args.command in {"run", "resume"} and not getattr(args, "single_attempt", False)
        and not getattr(args, "_supervisor_child", False))
    if supervised:
        from copy import copy

        from .supervision import run

        child = copy(args)
        child.command = "resume"
        child._supervisor_child = True
        project = initialize(args) if args.command == "run" else Project(args.project)
        child.project = project.root
        if args.command == "resume" or getattr(args, "resume_paused", False):
            with project_lock(project.root):
                (project.root / "STOP").unlink(missing_ok=True)
        return await run(project, lambda: execute(child))
    if args.command == "doctor":
        from .doctor import inspect

        settings = read_settings()
        async with connect(args.mcp_url) as images:
            mcp = await images.capabilities()
        provenance = inspect(settings, Project(args.project) if getattr(args, "project", None) else None)
        selected = provenance["effective_routes"][provenance["primary_scene_role"]]
        return {
            **provenance,
            "engine_version": __version__,
            "codex": capabilities()["version"],
            "uid": os.getuid() if hasattr(os, "getuid") else None,
            "codex_home": os.environ.get("CODEX_HOME"),
            "provider": selected["provider"],
            "model": selected["model"],
            "effort": selected["effort"],
            "base_runtime": {k: settings.get(k) for k in ("provider_id", "model", "effort")},
            "image_mcp": mcp,
            "default_style": DEFAULT_STYLE,
            "generation_model": MODEL_ALIAS,
            "generation_model_id": MODEL_ID,
            "generation_model_label": MODEL_LABEL,
            "image_policy": SINGLE_PASS_POLICY,
            "reference_conditioning": True,
            "consistency_policy": MODEL_SPEC["consistency_policy"],
            "full_color": True,
            "visual_profile": default_profile()["policy"],
            "live_model_call": False,
        }
    project = initialize(args) if args.command in {"init", "run"} else Project(args.project)
    if args.command == "init":
        return {"project": str(project.root), "phase": "INITIALIZED"}
    config, source, state = project.read()
    if getattr(args, "max_shots", None) is not None and args.max_shots < 1:
        raise EngineError("INPUT", "max-shots must be positive")
    if args.command == "pause":
        atomic_write(project.root / "STOP", "pause\n")
        return {"pause_requested": True}
    if args.command == "status":
        from .live_status import counts as live_counts
        from .live_status import image_errors

        manifest = project.root / "output/video_manifest.json"
        output = load_json_plain(manifest) if manifest.exists() else {}
        output.update(live_counts(state, config))
        active_errors, resolved_errors = image_errors(state)
        return {
            "project": str(project.root),
            "phase": state["phase"],
            "shots_planned": output.get("shots_planned", 0),
            "shots_approved": output.get("shots_approved", 0),
            "shots_generated": output.get("shots_generated", 0),
            "shots_unreviewed": output.get("shots_unreviewed", 0),
            "shots_missing": output.get("shots_missing", 0),
            "shots_pending": output.get("shots_pending", 0),
            "shots_remaining": output.get("shots_remaining", 0),
            "character_variants_missing": output.get("character_variants_missing", 0),
            "image_errors": active_errors,
            "image_error_history": resolved_errors,
            "planning_prefetch": state.get("planning_prefetch"),
            "image_policy": SINGLE_PASS_POLICY,
            "character_variants_generated": sum(
                selected_index(v) is not None for k, v in state["assets"].items() if k.startswith("character_")
            ),
            "character_variants_approved": sum(
                v.get("approved") is not None
                for k, v in state["assets"].items()
                if k.startswith("character_")
            ),
            "last_error": state.get("last_error"),
            "text_network_retry_override": state.get("text_network_retry_override"),
            "text_model_profile": runtime_profile(config, state),
            "pipeline_progress": state.get("pipeline_progress"),
            "visual_design_progress": state.get("visual_design_progress"),
            "supervision": load(project.root / "supervision/status.json")
                if (project.root / "supervision/status.json").exists() else None,
        }
    if args.command in {"export", "attach-timing"}:
        with project_lock(project.root):
            config, source, state = project.read()
            if args.command == "attach-timing":
                save(project.root / "audio_timing.json", import_timing(args.timings, source_units(source), config["source_sha256"]))
            engine = Engine(project, None)
            engine.config, engine.source, engine.state = config, source, state
            engine.export()
        return {"project": str(project.root), "exported": True}
    if args.command == "plan":
        state = await Engine(project, None).run(plan_only=True)
    else:
        async with connect(config["mcp_url"]) as images:
            engine = Engine(project, images)
            engine.honor_pause = getattr(args, "_supervisor_child", False)
            state = await engine.run(max_shots=getattr(args, "max_shots", None),
                                     network_retries=getattr(args, "network_retries", None),
                                     upgrade_workflow=getattr(args, "upgrade_workflow", False),
                                     pipeline_workers=getattr(args, "pipeline_workers", None) if args.command == "resume" else None,
                                     text_model_profile=getattr(args, "text_model_profile", None) if args.command == "resume" else None)
    manifest = load_json_plain(project.root / "output/video_manifest.json")
    return {
        "project": str(project.root),
        "phase": state["phase"],
        "shots_planned": manifest["shots_planned"],
        "shots_approved": manifest["shots_approved"],
        "shots_generated": manifest["shots_generated"],
        "shots_unreviewed": manifest["shots_unreviewed"],
        "shots_missing": manifest["shots_missing"],
        "character_variants_missing": manifest["character_variants_missing"],
        "image_policy": SINGLE_PASS_POLICY,
        "output": str(project.root / "output"),
    }


def load_json_plain(path):
    from .util import load_json

    return load_json(path)


def main():
    try:
        result = asyncio.run(execute(parser().parse_args()))
        print(dumps(result), end="")
    except (EngineError, OSError, UnicodeError) as error:
        print(
            dumps({"error": getattr(error, "code", type(error).__name__), "message": str(error),
                   "details": getattr(error, "details", None)}),
            file=sys.stderr,
        )
        return 1
    return 0
