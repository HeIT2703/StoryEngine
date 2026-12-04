"""C-owned hook prepared before B; source-linked illustration requests, no media calls."""

from copy import deepcopy
from pathlib import Path

from .direction import Director
from .prompts import INTRO_PROFILES
from .schemas import validate
from .source import confined, load_novel
from .util import EngineError, atomic_write, digest, dumps, load_json


def source_windows(source, chapters, budget=120000):
    if len(source) <= budget:
        return {"scope": "complete", "windows": [{"start": 0, "end": len(source), "text": source}]}
    # Each window retains its global offsets; never silently call excerpts a full read.
    size = max(1, budget // max(1, len(chapters)))
    windows = []
    for chapter in chapters:
        a, b = chapter["start"], min(chapter["end"], chapter["start"] + size)
        windows.append({"start": a, "end": b, "text": source[a:b]})
    return {"scope": "chapter_opening_excerpts_only", "windows": windows}


def chunked_source(source, chapters, chunks):
    view = source_windows(source, chapters)
    selected = [
        c for c in chunks if any(w["start"] <= c["start"] and c["end"] <= w["end"] for w in view["windows"])
    ]
    return {
        "scope": view["scope"],
        "chunks": [{k: c[k] for k in ("id", "chapter", "start", "end", "text")} for c in selected],
    }


def hook_source(source, chapters, chunks, framing_chunks=None):
    framing_chunks = framing_chunks or []
    if framing_chunks:
        chapters = [{"chapter": 0, "title": "Mở đầu", "start": framing_chunks[0]["start"], "end": framing_chunks[-1]["end"]}] + chapters
    return chunked_source(source, chapters, sorted(chunks + framing_chunks, key=lambda c: c["start"]))


def retain_spoken_intro(hook, embedded):
    if embedded:
        hook["intro_script"] = embedded["text"]
    return hook


def compile_hook(value, chunks, source_length, shots=()):
    """Translate model-selected source IDs, never estimate offsets from prose."""
    validate("video_hook_chunked", value)
    by_id = {c["id"]: c for c in chunks}
    hook, references = deepcopy(value), {}
    for request in hook["visual_requests"]:
        first, last = request.pop("first_chunk"), request.pop("last_chunk")
        if first not in by_id or last not in by_id or by_id[first]["start"] > by_id[last]["start"]:
            raise EngineError("MODEL_SCHEMA", "Intro request must select ordered supplied chunk IDs")
        request["source_character_start"] = by_id[first]["start"]
        request["source_character_end"] = by_id[last]["end"]
        references[request["id"]] = {"first_chunk": first, "last_chunk": last}
    check_hook(hook, source_length, shots)
    return hook, references


def check_hook(hook, source_length, shots=(), windows=None):
    """Only IDs and source ranges; suitability/spoilers are the director's judgment."""
    validate("video_hook_v2", hook)
    requests = hook["visual_requests"]
    ids = [r["id"] for r in requests]
    if len(set(ids)) != len(ids):
        raise EngineError("MODEL_SCHEMA", "Duplicate visual request ID")
    for r in requests:
        a, b = r["source_character_start"], r["source_character_end"]
        if not 0 <= a < b <= source_length or (
            windows is not None and not any(w["start"] <= a < b <= w["end"] for w in windows)
        ):
            raise EngineError("MODEL_SCHEMA", "Visual request must refer to a supplied source window")
    if not hook["intro_beats"]:
        raise EngineError("MODEL_SCHEMA", "An intro needs at least one visual beat")
    used = set()
    for beat in hook["intro_beats"]:
        request = beat["visual_request_id"]
        if request:
            if beat["shot"] != 0 or request not in ids:
                raise EngineError("MODEL_SCHEMA", "Use shot 0 with a valid visual_request_id")
            used.add(request)
        elif beat["shot"] not in shots:
            raise EngineError("MODEL_SCHEMA", "Beat must use an available shot or a visual request")
    if used != set(ids):
        raise EngineError("MODEL_SCHEMA", "Every requested illustration must be used in the intro")


def load_package(path, source_sha, source_length):
    path = Path(path)
    package = load_json(path / "intro_package.json" if path.is_dir() else path)
    if package.get("source_sha256") != source_sha or package.get("version") != 2:
        raise EngineError("SOURCE_MISMATCH", "Intro package belongs to a different manuscript")
    check_hook(package["hook"], source_length)
    return package


def prepare(
    root,
    novel,
    model=None,
    timeout=600,
    feedback=None,
    previous_intro=None,
    source_chunk_limit=None,
    visual_budget=None,
    intro_profile=None,
):
    root = Path(root)
    profile_name = intro_profile or "epic_urgent_v1"
    if profile_name not in INTRO_PROFILES:
        raise EngineError("INPUT", "Unknown intro delivery profile")
    profile = INTRO_PROFILES[profile_name]
    if not 30 <= timeout <= 1800:
        raise EngineError("INPUT", "Model timeout must be between 30 and 1800 seconds")
    if source_chunk_limit is not None and source_chunk_limit < 1:
        raise EngineError("INPUT", "Source chunk limit must be positive")
    if visual_budget is not None and not 1 <= visual_budget <= 30:
        raise EngineError("INPUT", "Visual budget must be between 1 and 30")
    source = load_novel(novel)
    prior = None
    if previous_intro:
        previous = Path(previous_intro)
        old = load_package(previous, source["sha256"], len(source["source"]))
        prior = {k: old["hook"][k] for k in ("intro_script", "voice_direction", "hook_focus")}
    revision = {
        "listener_feedback_sha256": digest(feedback) if feedback else None,
        "previous_intro_sha256": digest(dumps(prior)) if prior else None,
        "source_chunk_limit": source_chunk_limit,
        "visual_budget": visual_budget,
    }
    if intro_profile is not None:
        revision["intro_profile"] = intro_profile
    if (root / "intro_package.json").exists():
        existing = load_package(root, source["sha256"], len(source["source"]))
        if any(value is not None and existing.get(key) != value for key, value in revision.items()):
            raise EngineError(
                "PROJECT_EXISTS",
                "Use a new intro folder to apply new listener feedback; previous audio remains preserved",
            )
        return existing
    supplied = hook_source(source["source"], source["chapters"], source["chunks"], source.get("framing_chunks"))
    if source_chunk_limit is not None and source_chunk_limit < len(supplied["chunks"]):
        supplied = {"scope": "opening_excerpt", "chunks": supplied["chunks"][:source_chunk_limit]}
    findings = {}
    path = source["output"] / "editorial_review.json"
    if path.exists():
        audit = load_json(path)
        current = audit.get("manuscript_sha256") == source["manifest"].get("source_manuscript_sha256")
        report = audit.get("report", {})
        findings = {
            "scope": "current_final_audit" if current else "unverified_audit_reference",
            "effective_verdict": audit.get("effective_verdict"),
            "summary": report.get("summary"),
            "issues": report.get("issues", []),
        }
    context = {
        "source_sha256": source["sha256"],
        "source_length": len(source["source"]),
        "chapters": source["chapters"],
        "source_read": supplied,
        "available_shots": [],
        "known_editorial_findings": findings,
        "stage": "prepare_before_B",
        "target_seconds_estimate": profile["target_seconds"],
        "target_units_soft": profile["soft_units"],
        "intro_profile": profile_name,
        "intro_editorial_policy": "directed_hook_v2",
    }
    if source.get("embedded_intro"):
        context["locked_intro_script"] = source["embedded_intro"]["text"]
        context["spoken_script_owner"] = "A; direct visuals and delivery for this exact script, do not rewrite it"
    if feedback:
        context["listener_feedback"] = feedback
    if prior:
        context["previous_intro"] = prior
    if visual_budget is not None:
        context["visual_budget"] = visual_budget
    atomic_write(root / "source_context.json", dumps(context))
    raw_hook, meta = Director(root, model, timeout).chat(
        "video_hook_chunked",
        context,
        lambda v: compile_hook(v, supplied["chunks"], len(source["source"])),
    )
    hook, references = compile_hook(raw_hook, supplied["chunks"], len(source["source"]))
    retain_spoken_intro(hook, source.get("embedded_intro"))
    package = {
        "version": 2,
        "source_sha256": source["sha256"],
        "source_scope": supplied["scope"],
        "hook": hook,
        "source_request_map": references,
        "generation_policy": "source_chunk_refs_v1",
        "model_receipt": meta,
        "audio_generated": False,
        "images_generated": False,
        "duration_policy": "estimate_until_spoken",
        "target_seconds_estimate": profile["target_seconds"],
        "script_whitespace_units": len(hook["intro_script"].split()),
        "gemini_mcp": "local_adapter_available",
        "intro_editorial_policy": "directed_hook_v2",
        "intro_profile": profile_name,
        "narration_profile": {"voice": source.get("embedded_intro", {}).get("preferred_voice", profile["voice"])},
        **revision,
    }
    atomic_write(root / "intro_package.json", dumps(package))
    write_hook(root, hook, source["sha256"])
    return package


def write_hook(root, hook, sha):
    atomic_write(root / "output/intro_script.txt", hook["intro_script"] + "\n")
    atomic_write(root / "output/intro_voice_direction.txt", hook["voice_direction"] + "\n")
    atomic_write(
        root / "output/intro_visual_requests.json",
        dumps({"version": 2, "source_sha256": sha, "visual_requests": hook.get("visual_requests", [])}),
    )


def attach_visuals(root, visual, source_sha, hook):
    visual, root = Path(visual), Path(root)
    board_path = visual / "output/video_manifest.json"
    if not board_path.exists():
        board_path = visual / "video_manifest.json"
    board = load_json(board_path)
    if board.get("source_sha256") != source_sha or digest((visual / "source.txt").read_bytes()) != source_sha:
        raise EngineError("SOURCE_MISMATCH", "Intro images must illustrate this exact narration source")
    expected = {r["id"] for r in hook.get("visual_requests", [])}
    assets = {}
    for frame in board.get("frames", []):
        matched = expected.intersection(frame.get("directing_request_ids", []))
        if not matched or not frame.get("image"):
            continue
        a, b = frame.get("source_character_start"), frame.get("source_character_end")
        requests = {r["id"]: r for r in hook.get("visual_requests", [])}
        source_length = len((root / "source.txt").read_text(encoding="utf-8"))
        if type(a) is not int or type(b) is not int or not 0 <= a < b <= source_length:
            raise EngineError("VISUAL_OFFSETS", "Intro frame needs valid source offsets")
        if any(
            not (a < requests[i]["source_character_end"] and requests[i]["source_character_start"] < b)
            for i in matched
        ):
            raise EngineError("VISUAL_OFFSETS", "Intro request and image source ranges do not overlap")
        raw = confined(visual, frame["image"]).read_bytes()
        sha = digest(raw)
        if sha != frame["sha256"]:
            raise EngineError("IMAGE_CHANGED", "Intro PNG differs from B manifest")
        name = f"assets/intro/{sha}.png"
        atomic_write(root / name, raw)
        for ident in matched:
            assets.setdefault(ident, {"image": name, "sha256": sha, "B_shot": frame["shot"]})
    value = {"source_sha256": source_sha, "assets": assets, "missing": sorted(expected - assets.keys())}
    atomic_write(root / "intro_assets.json", dumps(value))
    return value


def resolve_visuals(root, hook, frames, source_sha):
    by_shot = {f["shot"]: f for f in frames}
    path = Path(root) / "intro_assets.json"
    imported = load_json(path) if path.exists() else {"source_sha256": source_sha, "assets": {}}
    if imported["source_sha256"] != source_sha:
        raise EngineError("SOURCE_MISMATCH", "Imported intro assets belong to a different source")
    result, missing = [], []
    for beat in hook["intro_beats"]:
        ident = beat.get("visual_request_id", "")
        asset = imported["assets"].get(ident) if ident else by_shot.get(beat["shot"])
        if asset is None:
            missing.append(ident or str(beat["shot"]))
            continue
        if digest(confined(root, asset["image"]).read_bytes()) != asset["sha256"]:
            raise EngineError("IMAGE_CHANGED", "Pinned intro illustration changed")
        result.append(asset)
    return result, sorted(set(missing))


def visual_summary(root, hook, frames, source_sha):
    assets, missing = resolve_visuals(root, hook, frames, source_sha)
    return {
        "beats": len(hook["intro_beats"]),
        "resolved_beats": len(assets),
        "unique_pngs": len({a["sha256"] for a in assets}),
        "missing_request_ids": missing,
        "note": "Beat count is not the number of distinct illustrations; no image QA was run.",
    }
