"""Agent-reviewed scene contracts, explicit challenges and exact source metadata.

Pinned only for new projects. No content inference, image QA or image reroll occurs here.
"""

from collections import Counter
from copy import deepcopy

from .util import EngineError, digest, dumps

POLICY = "source_resolved_v1"
DIRECTOR = "scene_director_v5"
SHOTS = "scene_shots_v6"
LEGACY_PATCH = "scene_shot_patch_v1"
PATCH = "scene_shot_patch_v2"
REVIEW = "scene_plan_review_v1"
PROVIDER_INTERRUPTION = {"UPSTREAM_TIMEOUT", "UPSTREAM_NETWORK", "UPSTREAM_UNAVAILABLE", "RATE_LIMIT", "UPSTREAM_AUTH"}


def enabled(config):
    return config.get("scene_contract_policy") == POLICY


def schemas(plan_schema, shot_schema, obj, text, items, identifier):
    positive = {"type": "integer", "minimum": 1}
    plan = deepcopy(plan_schema)
    scene = plan["properties"]["scenes"]["items"]
    scene["properties"].update(
        referenced_entities=items(obj(
            entity_type={"type": "string", "enum": ["character", "prop", "location"]},
            entity_id=identifier, source_unit={**positive, "description": "Global disclosure ID already known by this scene's source_end; never cite a later scene."}, reason=text(None)), None),
        boundary_evidence=text(None),
        opening_cuts=items(obj(cut_id=identifier, source_unit=positive, camera=text(None),
                               emotional_focus=text(None), purpose=text(None)), None),
    )
    scene["required"] = list(scene["properties"])
    canonical_scene = deepcopy(scene)
    updates = deepcopy(scene["properties"].pop("events"))
    scene["properties"].pop("entry_state")
    scene["properties"]["state_updates"] = updates
    scene["required"] = list(scene["properties"])
    shot = deepcopy(shot_schema["properties"]["shots"]["items"])
    for field in ("scene_id", "idea_source_quote", "idea_index"):
        shot["properties"].pop(field)
    shot["properties"]["opening_cut_ids"] = items(identifier, None)
    shot["properties"]["conditioning_focus"] = items(identifier, None)
    shot["required"] = list(shot["properties"])
    challenge = obj(source_start=positive, source_end=positive, reason=text(None),
                    evidence_source_units=items(positive, None, 1), requested_change=text(None))
    result = {
        DIRECTOR: plan,
        REVIEW: obj(decision={"type": "string", "enum": ["KEEP", "REVISE"]},
                    reason=text(None), evidence_source_units=items(positive, None),
                    replacements=items(obj(source_start=positive, source_end=positive,
                                           scenes=items(canonical_scene, None, 1)), None)),
        SHOTS: obj(shots=items(shot, None), plan_challenges=items(challenge, None)),
        LEGACY_PATCH: obj(replacements=items(obj(shot_index={"type": "integer", "minimum": 0}, shot=shot), None),
                   plan_challenges=items(challenge, None)),
        PATCH: obj(replacements=items(obj(shot_index={"type": "integer", "minimum": 0},
                                          shots=items(shot, None, 1)), None),
                   plan_challenges=items(challenge, None)),
    }
    from .cinematic import schemas as cinematic_schemas

    result.update(cinematic_schemas(result, obj, text, items, identifier))
    return result


def order_scene_moments(scene):
    """Canonicalize array order only when all authored IDs and anchors are valid."""
    moments = scene.get("screen_moments", [])
    if (len({row["moment_id"] for row in moments}) == len(moments)
            and all(type(row["source_unit"]) is int and scene["source_start"] <= row["source_unit"] <= scene["source_end"]
                    for row in moments)):
        moments.sort(key=lambda row: row["source_unit"])


def compile_plan(value):
    """Partition agent-timestamped state mechanically; never move a fact in time."""
    plan = deepcopy(value)
    for scene in plan["scenes"]:
        order_scene_moments(scene)
        updates = scene.pop("state_updates")
        entry, events, seen, assertions = {}, [], {}, {}
        for update in sorted(updates, key=lambda row: row["source_unit"]):
            key = update["entity_type"], update["entity_id"], update["source_unit"]
            if key in seen:
                # Preserve all assertions verbatim for the semantic editor. Grouping
                # the same key is metadata work, not deciding whether facts agree.
                if update["state"] not in assertions[key]:
                    assertions[key].append(update["state"])
                    seen[key]["state"] = "\n".join(assertions[key])
                continue
            seen[key] = update
            assertions[key] = [update["state"]]
        for update in seen.values():
            key = update["entity_type"], update["entity_id"]
            if update["source_unit"] <= scene["source_start"]:
                entry[key] = update
            else:
                events.append(update)
        scene.update(entry_state=list(entry.values()), events=events)
    return plan


def reference_issues(scene, bible, scene_index=None):
    """List every invalid reference, with repairable paths and actual allowed IDs."""
    registry = {"character": {c["id"] for c in bible["characters"]},
                "prop": {p["id"] for p in bible["props"]},
                "location": {p["id"] for p in bible["locations"]}}
    issues = []
    prefix = ["scenes", scene_index] if scene_index is not None else []
    for index, row in enumerate(scene.get("referenced_entities", [])):
        common = {"scene_id": scene["scene_id"], "scene_range": [scene["source_start"], scene["source_end"]]}
        if row["entity_id"] not in registry[row["entity_type"]]:
            issues.append({**common, "path": prefix + ["referenced_entities", index, "entity_id"],
                           "actual": row["entity_id"], "allowed_ids": sorted(registry[row["entity_type"]]),
                           "rule": "Use an exact registered ID; anonymous groups are staging text, not new canonical IDs."})
        if not 1 <= row["source_unit"] <= scene["source_end"]:
            issues.append({**common, "path": prefix + ["referenced_entities", index, "source_unit"],
                           "actual": row["source_unit"], "allowed_range": [1, scene["source_end"]],
                           "rule": "Reference evidence must already be disclosed by scene end. Read the source and remove/move the relationship; never clamp the number."})
    return issues


def check_scene(scene, bible, units):
    """Validate declared relationships, without deciding who should be on screen."""
    from .cinematic import check_scene as check_screen_scene

    check_screen_scene(scene)
    eligible = {"character": {a["character_id"] for a in scene["cast"]},
                "prop": set(scene["prop_ids"]), "location": {scene["location_id"]}}
    references = set()
    issues = reference_issues(scene, bible)
    if issues:
        raise EngineError("MODEL_SCHEMA", "Scene referenced entity is unregistered or outside source scope",
                          {"issues": issues})
    for row in scene["referenced_entities"]:
        references.add((row["entity_type"], row["entity_id"]))
    for kind in ("entry_state", "events"):
        for row in scene[kind]:
            if (row["entity_id"] not in eligible[row["entity_type"]]
                    and (row["entity_type"], row["entity_id"]) not in references):
                raise EngineError("MODEL_SCHEMA", "Scene state entity needs an eligible or explicitly offscreen relationship",
                                  {"scene_id": scene["scene_id"], "field": kind, "entity": row,
                                   "instruction": "Agent must decide eligibility versus offscreen reference from the source; do not silently add it to the visible cast."})
    cut_ids = set()
    for cut in scene["opening_cuts"]:
        if (cut["cut_id"] in cut_ids
                or not scene["source_start"] <= cut["source_unit"] <= scene["source_end"]):
            raise EngineError("MODEL_SCHEMA", "Opening cuts need unique IDs inside their source scene")
        cut_ids.add(cut["cut_id"])


def prefix(plan, through):
    """Exact protected declarations, clipped at the committed source frontier."""
    result = []
    for scene in plan["scenes"]:
        if scene["source_start"] > through:
            break
        row = deepcopy(scene)
        row["source_end"] = min(row["source_end"], through)
        for key in ("events", "referenced_entities", "opening_cuts", "screen_moments"):
            if key in row:
                row[key] = [entry for entry in row[key] if entry["source_unit"] <= through]
        result.append(row)
    return result


def apply_resolution(plan, resolution, units, bible, protected_end=0):
    from .pipeline import check_plan

    replacements = resolution["replacements"]
    if resolution["decision"] == "KEEP":
        if replacements:
            raise EngineError("MODEL_SCHEMA", "KEEP must not replace scene contracts")
        return deepcopy(plan)
    if not replacements:
        raise EngineError("MODEL_SCHEMA", "REVISE requires explicit scene replacements")
    if not set(resolution["evidence_source_units"]) <= {u["id"] for u in units}:
        raise EngineError("MODEL_SCHEMA", "Plan review evidence is outside the source")
    result, cursor = [], 0
    source_scenes = plan["scenes"]
    for replacement in replacements:
        start, end = replacement["source_start"], replacement["source_end"]
        while cursor < len(source_scenes) and source_scenes[cursor]["source_end"] < start:
            result.append(deepcopy(source_scenes[cursor]))
            cursor += 1
        if (cursor >= len(source_scenes) or source_scenes[cursor]["source_start"] != start or end < start):
            raise EngineError("MODEL_SCHEMA", "Plan replacements must be ordered, disjoint whole-scene ranges")
        while cursor < len(source_scenes) and source_scenes[cursor]["source_end"] < end:
            cursor += 1
        if cursor >= len(source_scenes) or source_scenes[cursor]["source_end"] != end:
            raise EngineError("MODEL_SCHEMA", "Plan replacement must end at an existing scene boundary")
        new = replacement["scenes"]
        if new[0]["source_start"] != start or new[-1]["source_end"] != end:
            raise EngineError("MODEL_SCHEMA", "Replacement scenes must preserve the exact source range")
        new = deepcopy(new)
        for scene in new:
            order_scene_moments(scene)
        result.extend(new)
        cursor += 1
    result.extend(deepcopy(source_scenes[cursor:]))
    candidate = {"scenes": result}
    check_plan(candidate, units, bible)
    for scene in candidate["scenes"]:
        check_scene(scene, bible, units)
    if prefix(candidate, protected_end) != prefix(plan, protected_end):
        raise EngineError("MODEL_SCHEMA", "Plan review cannot change committed source contracts",
                          {"protected_end": protected_end, "protected_prefix": prefix(plan, protected_end),
                           "instruction": "Copy the protected prefix exactly; split its last scene at the frontier and revise only the uncommitted suffix."})
    if candidate == plan:
        raise EngineError("MODEL_SCHEMA", "REVISE did not change the plan")
    return candidate


async def review_plan(engine, units):
    """One agent semantic read before portraits or scene jobs are dispatched."""
    plan = engine.state["scene_plan"]
    stamp = digest(dumps(plan))
    reviewed = engine.state.get("scene_plan_review", {})
    if reviewed.get("plan_sha256") == stamp:
        return
    if reviewed:
        raise EngineError("CORRUPT", "Reviewed plan changed without a recorded resolution")
    await resolve(engine, units, {"mode": "preflight", "protected_end": 0}, preflight=True)


def review_context(plan, units, challenge, protected, preflight):
    """Keep the complete disputed scenes and explicit neighboring source context."""
    if preflight:
        return units, plan, prefix(plan, protected), None
    ranges = [(c["source_start"], c["source_end"]) for c in challenge.get("challenges", [])]
    ranges.extend(tuple(r) for r in challenge.get("dependency_review_ranges", []))
    scenes = [s for s in plan["scenes"] if any(s["source_start"] <= end and s["source_end"] >= start
                                               for start, end in ranges)]
    if not scenes:
        raise EngineError("CORRUPT", "Worker challenge has no matching scene range")
    owned = {u["id"] for u in units if any(s["source_start"] <= u["id"] <= s["source_end"] for s in scenes)}
    context = owned | {i for unit in owned for i in (unit - 1, unit + 1) if 1 <= i <= len(units)}
    source = [u for u in units if u["id"] in context]
    protected_rows = [s for s in prefix(plan, protected)
                      if any(s["scene_id"] == relevant["scene_id"] for relevant in scenes)]
    scope = {"mode": "disputed_scenes", "source_units_total": len(units),
             "editable_ranges": [[s["source_start"], s["source_end"]] for s in scenes],
             "context_only_source_units": sorted(context - owned)}
    return source, {"scenes": deepcopy(scenes)}, protected_rows, scope


def issue_identity(challenge):
    """A storage batch may contain several independently disputed source ranges."""
    ranges = sorted({(row["source_start"], row["source_end"])
                     for row in challenge.get("challenges", [])})
    return digest(dumps({"batch_id": str(challenge.get("batch_id", "preflight")), "source_ranges": ranges}))


async def resolve(engine, units, challenge, preflight=False):
    from . import cinematic
    from .engine import save
    from .planning_context import registry as planning_registry
    from .shot_policy import unit_guidance

    plan = deepcopy(engine.state["scene_plan"])
    if engine.state.get("plan_partition_policy"):
        units = [u for u in units if u["id"] <= plan["scenes"][-1]["source_end"]]
    protected = max((s["source_end"] for s in engine.shots()), default=0)
    key = "preflight" if preflight else str(challenge["batch_id"])
    issue = "preflight" if preflight else issue_identity(challenge)
    history = engine.state.setdefault("plan_resolutions", [])

    def same_issue(row):
        # Derive identities for legacy receipts without editing their history.
        return row["batch_id"] == key and (preflight or
            row.get("issue_id", issue_identity(row.get("challenge", {}))) == issue)

    pending = next((row for row in history if same_issue(row) and row["status"] == "running"), None)
    if pending is None:
        # Older versions marked transport failures as consumed semantic rounds.
        pending = next((row for row in reversed(history) if same_issue(row)
                        and row["status"] == "failed" and (row.get("error") or {}).get("code") in PROVIDER_INTERRUPTION
                        and row["input_plan_sha256"] == digest(dumps(plan))), None)
        if pending:
            pending.update(status="running", resumed_after_provider_failure=True)
    if pending is None:
        used = sum(same_issue(row) and not (row["status"] == "failed"
                   and (row.get("error") or {}).get("code") in PROVIDER_INTERRUPTION) for row in history)
        if not preflight and used >= 2:
            raise EngineError("PLAN_UNRESOLVED", "The same source issue still fails after two plan resolutions; checkpoint preserved",
                              {"batch_id": key, "issue_id": issue, "challenge": challenge,
                               "automatic_resume": False,
                               "required_action": "Correct this evidenced source/protocol issue; unrelated scenes do not consume its repair opportunities."})
        pending = {"batch_id": key, "issue_id": issue, "issue_policy": "source_issue_v2", "round": used + 1, "status": "running",
                   "input_plan_sha256": digest(dumps(plan)), "challenge": deepcopy(challenge),
                   "protected_end": protected}
        history.append(pending)
        engine.persist("REVIEWING_SCENE_PLAN")
    if pending["input_plan_sha256"] != digest(dumps(plan)):
        raise EngineError("CORRUPT", "Pending plan resolution no longer matches its source plan")
    protected = pending["protected_end"]
    source, visible_plan, protected_rows, scope = review_context(plan, units, pending["challenge"], protected, preflight)
    packet = {"mode": "preflight" if preflight else "resolve_worker_challenge",
              "source_units": source, "scene_plan": visible_plan, "bible": planning_registry(engine.config, engine.state["bible"]),
              "source_segments": engine.config.get("source_segments", []),
              "intro_brief": engine.config.get("intro_brief"),
              "unit_visual_guidance": unit_guidance(source, engine.config),
              "challenge": pending["challenge"], "protected_prefix": protected_rows,
              "protected_end": protected, "review_scope": scope,
              "prior_resolutions": [{"round": row["round"], "resolution": row.get("resolution"),
                                     "same_source_issue": same_issue(row)}
                                    for row in history if row is not pending and row["batch_id"] == key]}
    if cinematic.enabled(engine.config):
        packet["rhythm_diagnostics"] = cinematic.plan_rhythm(visible_plan, packet["unit_visual_guidance"])

    def checked(value):
        if scope:
            allowed = {i for start, end in scope["editable_ranges"] for i in range(start, end + 1)}
            for replacement in value["replacements"]:
                start, end = replacement["source_start"], replacement["source_end"]
                if (start < min(allowed) or end > max(allowed) or end < start
                        or not all(i in allowed for i in range(start, end + 1))):
                    raise EngineError("MODEL_SCHEMA", "Plan review replacement is outside its visible review scope", scope)
            if not set(value["evidence_source_units"]) <= {u["id"] for u in source}:
                raise EngineError("MODEL_SCHEMA", "Plan review evidence must cite supplied source units", scope)
        return apply_resolution(plan, value, units, engine.state["bible"], protected)

    try:
        value, call = await engine.chat(cinematic.role(engine.config, REVIEW), packet, checker=checked)
    except EngineError as error:
        if error.code in PROVIDER_INTERRUPTION:
            pending.setdefault("provider_interruptions", []).append({"code": error.code, "message": str(error)})
            # Keep this same round pending; no semantic decision was returned.
            engine.persist()
        elif error.code != "PAUSED":
            pending.update(status="failed", error={"code": error.code, "message": str(error)})
            engine.persist()
        raise
    candidate = checked(value)
    before = digest(dumps(plan))
    after = digest(dumps(candidate))
    save(engine.project.root / "scene-plans" / (before + ".json"), plan)
    save(engine.project.root / "scene-plans" / (after + ".json"), candidate)
    pending.update(status="completed", resolution=value, call=call, output_plan_sha256=after)
    from .recovery import record_editor

    record_editor(engine, pending["challenge"], pending)
    engine.state["scene_plan"] = candidate
    engine.state["scene_plan_review"] = {"plan_sha256": after, "decision": value["decision"], "call": call}
    if "screen_readback" in value:
        engine.state["scene_plan_review"]["screen_readback"] = deepcopy(value["screen_readback"])
    engine.state.pop("pipeline_error", None)
    if key in engine.state.get("task_recovery", {}):
        engine.state["task_recovery"][key]["resolution_status"] = "resolved"
    engine.persist("SCENE_PLAN_READY")


async def run(engine, once, units):
    for pending in engine.state.get("plan_resolutions", []):
        if pending["status"] == "running":
            await resolve(engine, units, pending["challenge"], preflight=pending["batch_id"] == "preflight")
    while True:
        try:
            return await once()
        except EngineError as error:
            if error.code != "PLAN_CHALLENGE":
                raise
            engine.progress("[scene_plan] worker challenged source meaning; resolving before further dispatch")
            await resolve(engine, units, error.details)


def compile_shots(value, plan, batch, config, bible):
    """Only derive metadata. Agents own the plan, the chosen ranges and all staging."""
    from . import cinematic
    from .coherent_cast import enabled as coherent_cast
    from .pipeline import expand_shots, scene_for

    if cinematic.enabled(config):
        value = deepcopy(value)
        for shot in value["shots"]:
            shot["prompt"] = shot["scene_caption_en"]
    lookup = {u["id"]: u for u in batch}
    challenges = value["plan_challenges"]
    if challenges:
        for challenge in challenges:
            if (challenge["source_start"] not in lookup or challenge["source_end"] not in lookup
                    or challenge["source_end"] < challenge["source_start"]
                    or any(unit not in lookup for unit in challenge["evidence_source_units"])):
                raise EngineError("MODEL_SCHEMA", "Plan challenge must cite the supplied source batch")
        raise EngineError("PLAN_CHALLENGE", "Agent reports a source/scene-plan contradiction",
                          {"challenges": challenges})
    rows, errors, counts = [], [], Counter()
    for index, raw in enumerate(value["shots"]):
        row = deepcopy(raw)
        start, end = row["source_start"], row["source_end"]
        if start not in lookup or end not in lookup or end < start:
            errors.append({"shot_index": index, "field": "source_start/end", "allowed_ids": sorted(lookup)})
            continue
        scene = scene_for(plan, start)
        counts[(start, end)] += 1
        row.update(scene_id=scene["scene_id"], idea_source_quote=lookup[start]["text"],
                   idea_index=counts[(start, end)])
        for ref in row["character_refs"]:
            if ref["framing_part"] in {"hands_only", "feet_only", "rear_view", "silhouette"}:
                ref["face_visible_in_shot"] = False
        visible_faces = {ref["character_id"] for ref in row["character_refs"] if ref["face_visible_in_shot"]}
        focus = row["conditioning_focus"]
        invalid_focus = len(focus) != len(set(focus)) or not set(focus) <= visible_faces
        if not coherent_cast(config):
            invalid_focus = invalid_focus or len(focus) > 2 or (len(visible_faces) > 2 and not focus)
        if invalid_focus:
            errors.append({"shot_index": index, "field": "conditioning_focus",
                           "allowed_faces": sorted(visible_faces),
                           "instruction": ("Use distinct source-visible face IDs; all visible face references are packed in authored scene order."
                                           if coherent_cast(config) else
                                           "Choose up to two focal face identities for the MCP's two actual reference inputs. Keep ALL source-required visible characters and their full appearance descriptions.")})
        # Collect independent row errors, without treating a partial board as full coverage.
        local = [u for u in batch if start <= u["id"] <= end]
        probe = deepcopy(row)
        probe["idea_index"] = 1
        try:
            expand_shots({"shots": [probe]}, plan, local, config, bible)
        except EngineError as error:
            if error.code != "MODEL_SCHEMA":
                raise
            errors.append({"shot_index": index, "message": str(error), "details": error.details})
        rows.append(row)
    if errors:
        raise EngineError("MODEL_SCHEMA", "Source-linked shot rows need correction", {"row_errors": errors})
    result = expand_shots({"shots": rows}, plan, batch, config, bible)
    cuts = {cut["cut_id"]: cut for scene in plan["scenes"] for cut in scene["opening_cuts"]
            if cut["source_unit"] in lookup}
    seen = set()
    for index, row in enumerate(result):
        ids = row["opening_cut_ids"]
        if len(ids) > 1 or len(ids) != len(set(ids)) or any(identifier in seen for identifier in ids):
            raise EngineError("MODEL_SCHEMA", "Each planned opening cut needs its own frame", {"shot_index": index})
        for identifier in ids:
            if identifier not in cuts or not row["source_start"] <= cuts[identifier]["source_unit"] <= row["source_end"]:
                raise EngineError("MODEL_SCHEMA", "Opening cut is outside its source frame", {"shot_index": index})
            seen.add(identifier)
    if seen != set(cuts):
        raise EngineError("MODEL_SCHEMA", "Storyboard must implement the source-grounded opening cut plan",
                          {"missing_cut_ids": sorted(set(cuts) - seen)})
    if cinematic.enabled(config):
        cinematic.check_shots(result, plan, batch)
    return result


DIRECTOR_INSTRUCTIONS = """
SOURCE-RESOLVED SCENE CONTRACT
Read the complete source and canonical bible, then return scene-level contracts, not
hundreds of image descriptions. Cover every supplied source sentence ID exactly once
in ordered contiguous source_start/end ranges. A new scene starts at the prior end+1.
Keep narration order through previews, flashbacks and returns. Every scene has a unique
ASCII scene_id, its actual timeline_id and registered location/cast/age-variant/prop IDs.
visual_setup describes stable spatial landmarks, light and atmosphere; do not include
future outcomes or offscreen people that every shot would then be obliged to depict.
State source units are sentence IDs, never character offsets or local batch numbering.
cast/prop_ids are eligible people/objects anywhere in the scene, not only at entry and
not a command to draw all of them. Include a newly revealed physical prop when the
source shows it. referenced_entities explicitly registers offscreen mentions/effects;
it never authorizes their presence in the image. Each entry/event entity must have one
of these relationships. Preserve the source's sequence of discovery and knowledge.
For EVERY referenced_entities row, source_unit is a global source ID whose disclosure
is already available by this scene's end: 1 <= source_unit <= scene.source_end.
A citation inside this chapter but later than this scene is still invalid. If a person
is first mentioned later, put that relationship in the later scene. Use ONLY bible IDs;
do not register generic workers/victims/crowds as new named character IDs. Such anonymous
groups can be described in staging or reasons without a canonical entity reference.
boundary_evidence explains the actual place/time/age transition in the source, including
returning FROM a death memory TO the living child. Contrast or negation about a memorial
does not move a present-tense reunion back into the death scene. Read adjacent sentences.
Return state_updates, NOT entry_state/events. Each update's source_unit is the exact
point at which that state is true in the narration, not a random evidence quote. Code
partitions updates at/before scene entry from subsequent events without changing their
source times. For example, in a scene starting at6, a fact that becomes true at8 stays
an event at8; do not move it to6. Later injury/knowledge must not leak into earlier shots.
Use one complete relevant physical snapshot per entity per source instant, not separate
competing descriptions of that same entity at the same instant.
For intro scenes author opening_cuts: one planned view per meaningful emotional or
information beat, citing its source_unit, camera, emotional_focus and purpose. Use the
provided estimated rhythm to plan energetic, varied cuts. Ordinary scenes use [].
This is a deliberate cut plan, not a mandatory image quota or permission to invent events.
"""

REVIEW_INSTRUCTIONS = """
You are the source editor resolving scene contracts, not an image reviewer. Read the
supplied exact source and profiles. In preflight independently verify timeline/age,
flashback returns, offscreen mentions, prop eligibility versus discovery time, and
opening cut clarity/density. In resolve_worker_challenge weigh the worker's source
evidence; the existing plan is a proposal and may be wrong. Do not force a correct
interpretation to obey a mistaken frozen plan. KEEP only with a source-backed reason;
REVISE supplies explicit corrected scene groups. replacements cover ordered, disjoint
WHOLE ranges of existing scenes, with contiguous replacement scenes over the same units.
Copy protected_prefix exactly. If a scene straddles protected_end, preserve that prefix
and split off a new suffix scene to correct only uncommitted narration. Never relink
committed boards or images. Preserve unchanged fields verbatim, all IDs and source order.
Every new scene includes referenced_entities, boundary_evidence and opening_cuts, with
the same relationship semantics as the director. State facts at their source time.
No tools or prose outside JSON. Judge meaning as an agent; code validates structure.
Honor any source-bound intro_brief without changing the spoken text or inventing events.
For a worker challenge review_scope lists the complete scenes available for editing.
Neighboring context_only_source_units explain transitions but cannot be edited. The
scene_plan is then a scoped excerpt, not an incomplete plan to extend to unit 1 or the
end of the novel. KEEP must answer each cited source contradiction explicitly. Read
prior_resolutions when a worker disputes the same region again; correct the source
location, actual present cast and chronology, including transitions and chapter titles.
Do not preserve an earlier conclusion merely because another review already kept it.
The compiler groups assertions with the same entity/source point verbatim. Evaluate
their consistency against the source; grouping never certifies that the assertions agree.
"""

SHOTS_INSTRUCTIONS = """
SOURCE-RESOLVED OUTPUT
source_task declares the exact scene, spoken segment and inclusive source range owned
by this task. Cover all its supplied source_units, and only those IDs. Group compatible
sentences within that range into one frame when they depict the same moment/idea.
Chapter titles, dialogue attribution and transition sentences can share a suitable
frame with adjacent narration in this task; they do not each require a new image.
The outer batch number is a storage key, never permission to cross the source_task.
The complete scene_contracts can contain moments outside this task: implement ONLY
cuts/moments anchored inside the supplied source_task range. Their presence elsewhere
in the scene is not a source contradiction.
Do NOT output scene_id, idea_source_quote or idea_index. Choose source_start/end and
depicted_source_unit from supplied sentence IDs; engine derives exact source text,
coordinates, view ordinals and the reviewed scene link. No document offsets are needed.
plan_challenges=[] when the plan matches the source. If its timeline, age, cast, props
or state contradict the source, return source-grounded plan_challenges instead of
inventing a scene to obey it. Cite exact supplied evidence_source_units and explain
the required change. An opening/current voice returning from memory is not an elderly
death scene merely because the plan says so. Do not silently change a canonical identity.
Declared moments are required views, not a ban on other source-supported views. If a
useful action/reaction was omitted but the source and plan agree on time/age/cast/props,
add its frame in this response with screen_moment_ids=[]; do not stop for plan review.
For two moments inside one sentence, repeat the EXACT SAME source range on both views.
Example: [1499,1502] then [1499,1502] is legal; [1499,1502] then [1502,1502] is a partial
overlap and is illegal. Each view keeps its own moment ID and exact depicted anchor.
For each opening_cut in this batch produce one purposeful frame with its cut_id in
opening_cut_ids. Other frames use []. Follow each cut's acting/camera/purpose; keep the
source action, all required people and the exact instant. A frame implements one cut.
Unless reference_composition_policy=coherent_cast_caption_v2 (whose explicit rules
below retain all visible face references), conditioning_focus lists the visible character IDs whose face references matter most
in this crop. The image backend has two actual input slots: select one/two focal faces
for a larger cast, while keeping EVERY source-required visible person and their exact
active appearance in character_refs and the prompt. Do not delete actors to fit slots.
Use [] when no face is visible or when the one/two available faces can all be referenced.
The text author can inspect the full cast gallery; the generator never gets that grid.
"""

PATCH_INSTRUCTIONS = """
Repair ONLY the requested shot_indices. Return replacements keyed by those zero-based
indices, with a nonempty shots array for each. A row can become several frames when its
range crosses a boundary or contains incompatible moments. Those frames must together
retain every source ID previously covered by that row, including transition sentences
and chapter headings. Keep compatible sentences grouped; splitting is not a requirement
to make an image per sentence. Read original_task.source_task, the exact source,
invalid_rows and unchanged_coverage. Do not reprint, renumber or rewrite good rows.
The engine splices each replacement array in place and checks the combined coverage.
Metadata fields scene_id/quote/idea_index are
derived by code, not part of a shot. If the true issue is a mistaken plan, return a
source-grounded plan_challenge rather than removing a real prop or changing the age.
Return the complete corrected English prompt for each replacement, with its source
range, visible cast, frozen action, expression, camera, contacts, setting and lighting.
Preserve all valid details in the row. No prompt-length quota applies.
"""
