"""Source-bound planning receipts; each chapter is recoverable before rendering."""

from copy import deepcopy

from . import cinematic, source_contracts
from .novel_source import boundary_context, pinned
from .planning_context import registry as planning_registry
from .shot_policy import unit_guidance
from .util import EngineError, digest, dumps

POLICY = "chapter_partitions_v1"


def review_history(engine):
    """Expose each reviewed partition with its actual source scope, including old runs."""
    from .engine import load

    rows = []
    for path in (engine.project.root / "scene-plans").glob("part_*.json"):
        receipt = load(path)
        if receipt.get("status") != "reviewed":
            continue
        scope = receipt["identity"]["scope"]
        rows.append({"partition_id": scope["partition_id"], "source_start": scope["source_start"],
                     "source_end": scope["source_end"], "kind": scope["kind"],
                     "screen_readback": receipt["review"].get("screen_readback"),
                     "call": receipt.get("review_call")})
    return sorted(rows, key=lambda r: r["source_start"])


def partitions(units, config):
    segments = config.get("source_segments", [])
    rows = []
    for unit in units:
        matches = [s for s in segments if unit["start"] < s["end"] and unit["end"] > s["start"]]
        if len(matches) > 1:
            raise EngineError("SOURCE_MISMATCH", "A source unit crosses two immutable audio segments")
        segment = matches[0] if matches else {"id": "unsegmented", "kind": "source"}
        key = segment.get("id", str(segment.get("chapter", "source")))
        if not rows or rows[-1]["segment_id"] != key:
            rows.append({"id": f"part_{unit['id']}", "segment_id": key,
                         "kind": segment.get("kind", "source"), "units": []})
        rows[-1]["units"].append(unit)
    return rows


def layout(units, config):
    from .visual_beats import batches

    return [batch for part in partitions(units, config) for batch in batches(part["units"], config)]


def continuation(plan):
    states = {}
    for scene in (plan or {}).get("scenes", []):
        timeline = states.setdefault(scene["timeline_id"], {})
        for entry in scene["entry_state"] + sorted(scene["events"], key=lambda r: r["source_unit"]):
            timeline[entry["entity_type"] + ":" + entry["entity_id"]] = deepcopy(entry)
    return states


def identify(plan):
    result = deepcopy(plan)
    for scene in result["scenes"]:
        scene["scene_id"] = f"s_{scene['source_start']}_{scene['source_end']}"
    return result


async def extend(engine, units, *, receipt_directory=None):
    """Commit exactly the next source partition; never restart an accepted prefix."""
    from .engine import load, save
    from .pipeline import check_plan

    prefix = deepcopy(engine.state.get("scene_plan", {"scenes": []}))
    frontier = prefix["scenes"][-1]["source_end"] if prefix["scenes"] else 0
    parts = partitions(units, engine.config)
    part = next((p for p in parts if p["units"][-1]["id"] > frontier), None)
    if part is None:
        return
    owned = part["units"]
    if owned[0]["id"] != frontier + 1:
        raise EngineError("CORRUPT", "Partial plan does not end at its source partition boundary")
    scope = {"policy": POLICY, "partition_id": part["id"], "kind": part["kind"],
             "source_start": owned[0]["id"], "source_end": owned[-1]["id"],
             "source_units_total": len(units), "source_sha256": engine.config["source_sha256"],
             "instruction": "Plan ONLY this exact global ID range. Never restart numbering. Prior timelines remain separate."}
    identity = {"scope": scope, "bible_sha256": digest(dumps(engine.state["bible"])),
                "prefix_sha256": digest(dumps(prefix))}
    path = (receipt_directory or engine.project.root / "scene-plans") / (part["id"] + ".json")
    if receipt_directory is None and not path.exists():
        from .planning_prefetch import enabled as prefetch_enabled
        from .planning_prefetch import folder as prefetch_folder

        candidate = prefetch_folder(engine.project.root, prefix) / path.name
        if prefetch_enabled(engine.config) and candidate.exists():
            prepared = load(candidate)
            if prepared["identity"] != identity:
                # An optimization from a different bible/source revision must not
                # change the plan or turn an otherwise valid task into a failure.
                # Keep that receipt as evidence and prepare the actual task.
                engine.progress(f"[plan_prefetch] skipped stale receipt for {part['id']}; current inputs retained")
                engine.state.setdefault("planning_prefetch", {}).update(status="STALE_NOT_APPLIED", partition_id=part["id"])
            else:
                save(path, prepared)
                engine.progress(f"[plan_prefetch] adopted receipt for {part['id']}; accepted prefix unchanged")
                engine.state.setdefault("planning_prefetch", {}).update(status="ADOPTED", partition_id=part["id"])
    receipt = load(path) if path.exists() else {"identity": identity, "status": "pending"}
    if receipt["identity"] != identity:
        raise EngineError("STALE_STATE", "Partition receipt differs from its source, bible or accepted prefix")
    engine.state["plan_partition_policy"] = POLICY
    engine.state["planning_progress"] = {"policy": POLICY, "partitions_total": len(parts),
                                          "partitions_completed": sum(p["units"][-1]["id"] <= frontier for p in parts),
                                          "active_partition": part["id"], "planned_through": frontier,
                                          "source_units_total": len(units)}
    engine.persist("PLANNING_SCENE_CONTRACTS")
    if not path.exists():
        save(path, receipt)
    novel = pinned(engine.project, engine.config)
    if "plan" not in receipt:
        packet = {"planning_scope": scope, "source_units": owned, "bible": planning_registry(engine.config, engine.state["bible"]),
                  "source_segments": [s for s in engine.config.get("source_segments", [])
                                      if owned[0]["start"] < s["end"] and owned[-1]["end"] > s["start"]],
                  "shot_policy": engine.config["shot_policy"],
                  "unit_visual_guidance": unit_guidance(owned, engine.config),
                  "preceding_timeline_states": continuation(prefix),
                  "preceding_scene_boundary": prefix["scenes"][-1:]}
        if novel:
            packet["novel_boundary_context"] = boundary_context(novel, owned)
            packet["source_character_profiles"] = novel["characters"]
        packet["visual_adaptation"] = {"group_compatible_sentences": True,
                                       "source_supported_system_windows_and_thought_images": True}
        if part["kind"] == "intro":
            packet["intro_brief"] = engine.config.get("intro_brief")
        value, call = await engine.chat(cinematic.DIRECTOR, packet,
                                       checker=lambda v: check_plan(source_contracts.compile_plan(v), owned,
                                                                    engine.state["bible"]))
        receipt.update(plan=identify(source_contracts.compile_plan(value)), call=call, status="planned")
        save(path, receipt)
    plan = receipt["plan"]
    check_plan(plan, owned, engine.state["bible"])
    if "review" not in receipt:
        packet = {"mode": "preflight", "planning_scope": scope, "source_units": owned,
                  "scene_plan": plan, "bible": planning_registry(engine.config, engine.state["bible"]),
                  "preceding_timeline_states": continuation(prefix),
                  "unit_visual_guidance": unit_guidance(owned, engine.config),
                  "protected_prefix": [], "protected_end": 0,
                  "rhythm_diagnostics": cinematic.plan_rhythm(plan, unit_guidance(owned, engine.config)),
                  "challenge": {"mode": "partition_preflight"}, "prior_resolutions": []}

        def check(value):
            return source_contracts.apply_resolution(plan, value, owned, engine.state["bible"])

        review, call = await engine.chat(cinematic.REVIEW, packet, checker=check)
        receipt.update(review=review, review_call=call, plan=identify(check(review)), status="reviewed")
        save(path, receipt)
    combined = {"scenes": prefix["scenes"] + receipt["plan"]["scenes"]}
    planned = [u for u in units if u["id"] <= owned[-1]["id"]]
    check_plan(combined, planned, engine.state["bible"])
    engine.state["scene_plan"] = combined
    engine.state["scene_plan_review"] = {"plan_sha256": digest(dumps(combined)), "policy": POLICY,
                                         "screen_readback": receipt["review"].get("screen_readback"),
                                         "call": receipt.get("review_call")}
    engine.state["planning_progress"].update(planned_through=owned[-1]["id"],
                                             partitions_completed=sum(p["units"][-1]["id"] <= owned[-1]["id"] for p in parts))
    engine.persist("SCENE_PLAN_READY")
