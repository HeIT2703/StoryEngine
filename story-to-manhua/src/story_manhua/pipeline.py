"""Frozen scene contracts, independent text workers and ordered single-pass rendering."""

import asyncio
from copy import deepcopy

from . import cinematic
from . import source_contracts as resolved
from .continuity import memory_after
from .directing import batch_requests, check_requests
from .moss_prompt import enabled as moss_prompts
from .novel_source import boundary_context, pinned
from .planning_context import registry as planning_registry
from .semantic_shots import enabled as semantic
from .shot_policy import check_dense, unit_guidance
from .source_links import normalize_shots, source_error
from .util import EngineError, utc_now
from .visual_beats import anchor_shots, batches, face_reference

POLICY = "scene_pipeline_v3"
DEFAULT_WORKERS = 4
ROLE_EFFORTS = {
    "scene_director_v3": "high", "scene_director_v4": "high", "scene_shots_v3": "medium", "scene_shots_v4": "high",
    "scene_shots_v5": "high",
    resolved.DIRECTOR: "high", resolved.SHOTS: "high", resolved.PATCH: "high", resolved.REVIEW: "high",
    "bible": "high", "bible_from_novel": "high",
    **{role: "high" for role in cinematic.ROLE_MAP.values()},
    "prompt_compose_visual": "medium", "prompt_compose_visual_batch": "medium",
    "storyboard_visual": "medium", "storyboard_visual_directed": "medium",
    "visual_world_design_v1": "high", "visual_prop_design_v1": "high",
    "visual_cast_design_v1": "high",
}


def enabled(config, state=None):
    return config.get("workflow_policy") == POLICY or (state or {}).get("workflow_upgrade", {}).get("policy") == POLICY


def contracts(obj, text, items, identifier, boolean):
    positive = {"type": "integer", "minimum": 1,
                "description": "A source sentence ID from source_units.id, never a character offset."}
    update = obj(entity_type={"type": "string", "enum": ["character", "prop", "location"]},
                 entity_id=identifier, source_unit=positive, state=text(None))
    actor = obj(character_id=identifier, variant_id=identifier)
    frame = {"type": "string", "enum": ["full_body", "medium_full", "upper_body_bust",
              "face_extreme_closeup", "hands_only", "feet_only", "rear_view", "silhouette"]}
    result = {
        "scene_director_v3": obj(scenes=items(obj(
            scene_id=identifier, timeline_id=identifier, source_start=positive, source_end=positive,
            location_id=identifier, cast=items(actor, None), prop_ids=items(identifier, None),
            visual_setup=text(None), entry_state=items(update, None), events=items(update, None),
        ), None, 1)),
        "scene_shots_v3": obj(shots=items(obj(
            scene_id=identifier, source_start=positive, source_end=positive,
            idea_source_quote=text(None), idea_index={"type": "integer", "minimum": 1,
                "description": "Idea ordinal within this source sentence: restart at 1 for each source ID."},
            shot_role={"type": "string", "enum": ["establishing", "action", "reaction", "detail", "transition"]},
            action=text(None), camera=text(None), cut_reason=text(None),
            duration_weight={"type": "number", "exclusiveMinimum": 0},
            character_refs=items(obj(character_id=identifier, variant_id=identifier,
                                     framing_part=frame, face_visible_in_shot=boolean), None),
            prop_ids=items(identifier, None), continuity_updates=items(update, None),
            directing_request_ids=items(text(64), None), prompt=text(None),
        ), None, 1)),
    }
    from .semantic_shots import DIRECTOR_ROLE, ROLE, schema

    result[ROLE] = schema(result["scene_shots_v3"], obj, text, items)
    result[DIRECTOR_ROLE] = deepcopy(result["scene_director_v3"])
    scene = result[DIRECTOR_ROLE]["properties"]["scenes"]["items"]
    scene["properties"].update(emotional_direction=text(None), visual_focus_strategy=text(None))
    scene["required"] = list(scene["properties"])
    from .moss_prompt import ROLE as MOSS_ROLE
    from .moss_prompt import schema as moss_schema

    result[MOSS_ROLE] = moss_schema(result[ROLE], obj, text, items)
    result.update(resolved.schemas(result[DIRECTOR_ROLE], result[MOSS_ROLE], obj, text, items, identifier))
    return result


DIRECTOR = """Create the story's visual scene contracts from the entire supplied source and
canonical visual bible. This is a scene-level plan, not hundreds of image descriptions.
Cover every source unit exactly once, in ordered contiguous scene ranges. A scene boundary
is a meaningful location, time, timeline or dramatic situation change; preserve narration
order, including previews and flashbacks. Keep every registered A identity and distinguish
ages/costumes with the existing variant IDs. List the cast and props that may appear in each
scene. visual_setup establishes spatial landmarks, atmosphere and lighting once for that
scene. entry_state holds relevant already-established physical facts at scene entry; events
holds subsequent source-grounded changes keyed to their exact source_unit. Do not turn a
future outcome into an opening fact. Different timelines have separate state. Do not copy
entire character profiles or the novel into the plan. Existing committed continuity and
shots are immutable; retain their established staging in the remaining scenes. Resolve
the story's causal/location/prop relationships here so independent shot workers can follow
one consistent contract. Write draw-facing visual_setup and state descriptions in precise
English, keeping canonical names. All source_start/end/source_unit values are sentence IDs
from source_units.id, never character positions. For example, a scene covering units 308
through 319 uses source_start=308 and source_end=319. Every next scene starts at the previous
scene's source_end+1; do not reinsert an earlier source unit for a flashback. A flashback
keeps its actual narration-order unit ID and uses a distinct timeline_id. entry_state has
one value per entity; events have one final value per entity per source unit. Describe
present physical setup without revealing later injuries, outcomes or discoveries. AI owns
these decisions; code only validates IDs and coverage."""

SHOTS = """Direct and write finished image staging for this batch using its frozen scene
contracts, canonical cast and exact source. Each source sentence/unit receives at least one
image; distinct drawable ideas may receive more. Intro units meet suggested_shots with
meaningful views of source-supported moments. Preserve the ordered source coverage and
quote a verbatim contiguous passage for every idea. Code resolves character offsets.
SOURCE LINK CONTRACT: source_start and source_end BOTH equal the depicted sentence's
source_units.id. Never put character offsets, local batch numbering or scene IDs there.
Example: two views of sentence id=308 use (308,308,idea_index=1), then (308,308,idea_index=2).
The first view of id=309 uses (309,309,idea_index=1). Never count ideas across the batch.
Keep the quote inside that exact sentence, in narration order; choose a longer exact quote
if a short phrase occurs more than once. Image detail may be extensive; source IDs remain exact.
Use only the scene_id covering the source unit, and its established timeline/location/cast.
Each scene contract applies only to its own source range, including when this batch crosses
a scene boundary. A spoken report about an absent person is not permission to move this
scene to that person's location or add them to its cast. Illustrate the present speaker's
reaction or a source-grounded detail unless the supplied contract explicitly includes a cutaway.
Events after the depicted instant are not current state.
Legacy variant descriptions may contain conditional future costume/injury notes: apply
them only when this source instant establishes them. Author the CURRENT visible costume
and physical condition explicitly; a canonical PNG's wounds/blood/tears do not establish
that they have already happened in this scene.
Shared scene setup and immutable character appearance will be assembled by code from the contract and bible; don't reprint
those pages. The prompt field is the final detailed English staging for THIS image, not an
outline for another prompt editor. Describe one frozen instant; camera distance/angle,
subject placement, depth, action/contact, each actor's distinct expression and gaze, visible
hand/object relationships, crop-specific anatomy, and source-appropriate material/light.
Include as much specific detail as the moment needs, without duplicating shared facts or
padding with quality tags. Reference portraits identify people, not poses or backgrounds.
Include source-current visible wardrobe/materials and any applicable enduring marks in
prompt. Use the active baseline identity and apply legacy conditional costume notes only
at their established source moment. Hidden-face crops still need their
visible sleeves/clothing and contact details, without facial descriptions.
Each character_ref lists only the actors visible in this crop and their correct age variant.
Hidden-face crops set face_visible_in_shot=false. No extra face is required for a hand insert.
Surfaces are blank or wordless decoration; spoken narration carries written information.
Maintain a single continuous 16:9 anime frame. No readable text, panels or reference-sheet
layout. Camera/action metadata is brief; the drawing detail belongs in prompt. Continuity
updates contain actual changes, not repeated unchanged facts.
Each continuity update uses this same sentence ID and an entity registered in this scene.
For multiple ideas inside a sentence, explicitly update any changed physical state relevant
to the depicted instant; do not import the final outcome into an earlier view of that sentence.
Honor any directing request
IDs at their source moment and return [] otherwise. Self-check against source and the
frozen contract before returning. There is no image-review or alternate-generation stage."""


def check_plan(value, units, bible):
    if not units:
        raise EngineError("SOURCE_MISMATCH", "Planning needs a nonempty source scope")
    cursor, identifiers = units[0]["id"], set()
    last = units[-1]["id"]
    if [u["id"] for u in units] != list(range(cursor, last + 1)):
        raise EngineError("SOURCE_MISMATCH", "Planning source IDs must be contiguous global IDs")
    issues = [issue for index, scene in enumerate(value["scenes"])
              for issue in resolved.reference_issues(scene, bible, index)]
    if issues:
        raise EngineError("MODEL_SCHEMA", "Scene referenced entity is unregistered or outside source scope",
                          {"issues": issues})
    chars = {c["id"]: {v["id"] for v in c["variants"]} for c in bible["characters"]}
    locations = {x["id"] for x in bible["locations"]}
    props = {x["id"] for x in bible["props"]}
    entities = {"character": set(chars), "location": locations, "prop": props}
    for index, scene in enumerate(value["scenes"]):
        if (scene["scene_id"] in identifiers or scene["source_start"] != cursor
                or not cursor <= scene["source_end"] <= last):
            source_error("Scene plan needs unique IDs and contiguous complete source ranges",
                         scene_index=index, scene_id=scene["scene_id"], actual=[scene["source_start"], scene["source_end"]],
                         expected_start=cursor, source_units_total=len(units), duplicate_id=scene["scene_id"] in identifiers)
        identifiers.add(scene["scene_id"])
        cursor = scene["source_end"] + 1
        if scene["location_id"] not in locations or not set(scene["prop_ids"]) <= props:
            raise EngineError("MODEL_SCHEMA", "Scene plan location/props are not registered")
        seen = set()
        for actor in scene["cast"]:
            pair = actor["character_id"], actor["variant_id"]
            if pair in seen or pair[1] not in chars.get(pair[0], set()):
                raise EngineError("MODEL_SCHEMA", "Scene plan cast contains a duplicate or unknown variant")
            seen.add(pair)
        for kind in ("entry_state", "events"):
            state_keys = set()
            for update_index, update in enumerate(scene[kind]):
                if update["entity_id"] not in entities[update["entity_type"]]:
                    raise EngineError("MODEL_SCHEMA", "Scene plan state refers to an unknown entity")
                lo = 1 if kind == "entry_state" else scene["source_start"]
                hi = scene["source_start"] if kind == "entry_state" else scene["source_end"]
                if not lo <= update["source_unit"] <= hi:
                    source_error("Scene plan state uses a source unit outside its scope",
                                 scene_id=scene["scene_id"], field=f"{kind}/{update_index}/source_unit",
                                 actual=update["source_unit"], allowed_range=[lo, hi],
                                 expected="entry_state belongs at/before scene entry; later disclosures belong in events")
                key = (update["entity_type"], update["entity_id"], update["source_unit"] if kind == "events" else None)
                if key in state_keys:
                    source_error("Scene state needs one value per entity at each source instant",
                                 scene_id=scene["scene_id"], field=kind, entity=key[:2], source_unit=update["source_unit"])
                state_keys.add(key)
        if "referenced_entities" in scene:
            resolved.check_scene(scene, bible, units)
    if cursor != last + 1:
        raise EngineError("MODEL_SCHEMA", "Scene plan must cover the complete source")


def scene_for(plan, unit):
    result = next((s for s in plan["scenes"] if s["source_start"] <= unit <= s["source_end"]), None)
    if result is None:
        source_error("Shot source unit is outside the scene plan", actual=unit,
                     expected="source_units.id, not source_units.start/end")
    return result


def batch_context(plan, batch):
    result = []
    for scene in plan["scenes"]:
        if scene["source_end"] < batch[0]["id"] or scene["source_start"] > batch[-1]["id"]:
            continue
        before = {}
        for update in scene["entry_state"] + sorted(scene["events"], key=lambda x: x["source_unit"]):
            if update["source_unit"] < batch[0]["id"] or update in scene["entry_state"]:
                before[update["entity_type"] + ":" + update["entity_id"]] = deepcopy(update)
        row = {k: deepcopy(v) for k, v in scene.items() if k not in {"entry_state", "events"}}
        row["state_before_batch"] = list(before.values())
        row["events_in_batch"] = [deepcopy(x) for x in scene["events"] if batch[0]["id"] <= x["source_unit"] <= batch[-1]["id"]]
        result.append(row)
    return result


def expand_shots(value, plan, batch, config, bible):
    from .engine import validate_board

    value, _ = normalize_shots(value, batch, ranges=semantic(config))
    allowed = {u["id"] for u in batch}
    shots = []
    for index, row in enumerate(value["shots"]):
        if moss_prompts(config):
            from .moss_prompt import check_draft

            check_draft(row, config["width"], config["height"])
        start, end = row.get("source_start"), row.get("source_end")
        valid = type(start) is int and type(end) is int and start in allowed and end in allowed and end >= start
        span = {unit for unit in allowed if start <= unit <= end} if valid else set()
        if (not valid or len(span) != end - start + 1
                or (not semantic(config) and end != start)):
            source_error("Shot source IDs are outside the supplied batch or use an invalid source range",
                         shot_index=index, field="source_start/end", actual=[start, end],
                         allowed_ids=sorted(allowed), expected="inclusive adjacent source_units.id range" if semantic(config)
                         else "source_start = source_end = source_units.id")
        scene = scene_for(plan, row["source_start"])
        if semantic(config) and any(scene_for(plan, unit)["scene_id"] != scene["scene_id"] for unit in span):
            source_error("A semantic frame cannot cross frozen scenes/timelines", source_range=sorted(span))
        if semantic(config):
            kinds = {(g["segment_kind"], g["segment_id"]) for g in unit_guidance([u for u in batch if u["id"] in span], config)}
            if len(kinds) != 1:
                source_error("A semantic frame cannot cross spoken segment boundaries", source_range=sorted(span))
        if row["scene_id"] != scene["scene_id"]:
            source_error("Shot must use its frozen source scene", shot_index=index, field="scene_id",
                         actual=row["scene_id"], expected=scene["scene_id"], source_unit=row["source_start"])
        cast = {(x["character_id"], x["variant_id"]) for x in scene["cast"]}
        if any((x["character_id"], x["variant_id"]) not in cast for x in row["character_refs"]):
            source_error("Shot cast is outside the frozen scene contract", shot_index=index, field="character_refs",
                         actual=row["character_refs"], allowed_cast=scene["cast"], source_unit=row["source_start"])
        if not set(row["prop_ids"]) <= set(scene["prop_ids"]):
            source_error("Shot props are outside the frozen scene contract", shot_index=index, field="prop_ids",
                         actual=row["prop_ids"], allowed_props=scene["prop_ids"], source_unit=row["source_start"])
        entities = {"character": {c for c, _ in cast}, "prop": set(scene["prop_ids"]), "location": {scene["location_id"]}}
        for update in row["continuity_updates"]:
            if update["entity_id"] not in entities[update["entity_type"]]:
                source_error("Shot continuity entity is outside its frozen scene contract",
                             shot_index=index, update=update, scene_id=scene["scene_id"])
        shot = {k: deepcopy(v) for k, v in row.items() if k != "prompt"}
        shot.update(
            timeline_id=scene["timeline_id"], location_id=scene["location_id"],
            scene_context=scene["visual_setup"], environment_details="", lighting="",
            continuity_notes="", visual_focus=row["action"], idea_summary=row["action"],
            idea_char_start=-1, idea_char_end=-1,
            textless_surface_strategy="Source-supported text only" if semantic(config) else "Blank or wordless surfaces",
            draw_prompt=row["prompt"], scene_setup=scene["visual_setup"],
            scene_state=state_before_shot(scene, row.get("depicted_source_unit", row["source_start"])),
        )
        if semantic(config):
            shot["prompt_contract"] = "semantic_beat_v2"
        if moss_prompts(config):
            from .moss_prompt import POLICY as MOSS_POLICY

            shot["drawing_prompt_policy"] = MOSS_POLICY
        from . import coherent_cast

        if coherent_cast.enabled(config):
            shot["reference_composition_policy"] = coherent_cast.POLICY
            try:
                coherent_cast.check(shot)
                from . import visible_scene

                if visible_scene.enabled(config):
                    shot["scene_prompt_policy"] = visible_scene.POLICY
                    visible_scene.check(shot)
            except EngineError as error:
                error.details = {**(error.details or {}), "shot_index": index}
                raise
        for ref in shot["character_refs"]:
            ref.update(pose="See authored image staging", expression="See authored image staging",
                       gaze_direction="See authored image staging", hand_interaction="See authored image staging")
        shots.append(shot)
    validate_board(shots, batch, bible)
    check_dense(shots, config)
    anchor_shots(shots, batch, config)
    return shots


def state_before_shot(scene, unit):
    """Copy established state; the AI staging owns within-sentence event timing.

    A changing entity's old state must not contradict its newly authored action.
    Do not automatically inject its end-of-sentence outcome into an early idea.
    """
    state = {}
    def key(update):
        return update["entity_type"], update["entity_id"]
    for update in scene["entry_state"] + sorted(scene["events"], key=lambda x: x["source_unit"]):
        if update in scene["entry_state"] or update["source_unit"] < unit:
            state[key(update)] = deepcopy(update)
    changing = {key(update) for update in scene["events"] if update["source_unit"] == unit}
    return [value for identifier, value in state.items() if identifier not in changing]


def drawing_prompt(shot, cast, location, props, bible, config):
    from .visual_style import style_prompt

    if moss_prompts(config):
        from .moss_prompt import compile_prompt

        return compile_prompt(shot, config)
    parts = ["One source-grounded cinematic anime composition. " + shot["draw_prompt"]]
    if not semantic(config):
        parts += ["Established scene: " + shot["scene_setup"],
                  "Location appearance: " + location["visual_description"]]
    names = {"character:" + c["id"]: c["name"] for c in bible["characters"]}
    names.update({"prop:" + p["id"]: p["name"] for p in bible["props"]})
    names.update({"location:" + p["id"]: p["name"] for p in bible["locations"]})
    visible = {"character:" + p["character"]["id"] for p in cast}
    visible.update("prop:" + p["id"] for p in props)
    visible.add("location:" + location["id"])
    current = {}
    for update in shot.get("scene_state", []) + shot.get("continuity_updates", []):
        if semantic(config) and update["source_unit"] > shot["depicted_source_unit"]:
            continue
        key = update["entity_type"] + ":" + update["entity_id"]
        if key in visible:
            current[key] = update["state"]
    if current:
        parts.append("Current physical continuity: " + " ".join(names[k] + ": " + v + "." for k, v in current.items()))
    for actor in cast:
        char, variant = actor["character"], actor["active_variant"]
        if semantic(config):
            parts.append(f"{char['name']} is the same canonical person as the mapped identity reference, "
                         f"at the source-current age ({variant['age_appearance']}). "
                         "Expression, mouth/eyelid positions, gaze, posture and visible wardrobe follow the authored frame above; "
                         "do not copy a neutral or habitual expression from the identity portrait.")
            continue
        face = face_reference(actor)
        identity = f"Identity: {char['immutable_identity']}. Hair: {variant['hair']}. " if face else (
            f"Rear-view hair: {variant['hair']}. " if actor.get("framing_part") == "rear_view" else ""
        )
        markers = f"Persistent appearance: {variant.get('persistent_visual_markers', '')}. " if face else ""
        parts.append(
            f"{char['name']} appears once, showing only the parts in the {actor.get('framing_part', 'specified')} crop. "
            + identity + f"Apparent age: {variant['age_appearance']}. Baseline wardrobe reference: {variant['costume']}. "
            + markers +
            "Preserve only features visible in this crop; acting and placement follow the authored moment. "
            "Time-qualified injury, blood, bandage or clothing-damage notes apply only when the current authored moment establishes them."
        )
    if props and not semantic(config):
        parts.append("Physical objects: " + " ".join(p["visual_description"] for p in props))
    parts.append("Rendering: " + style_prompt(config) + ("" if semantic(config) else bible["art_direction"]))
    if semantic(config) and shot.get("text_elements"):
        import json

        for item in shot["text_elements"]:
            parts.append("Lettering for the already-described composition: " + json.dumps(item["text"], ensure_ascii=False)
                         + ". Placement: " + item["placement"] + ". Narrative purpose: " + item["purpose"] + ".")
    return "\n".join(parts)


def reference_clause(layout, visual):
    actors = {p["reference_number"]: p["character"]["name"] for p in visual["locked_cast_and_reference_order"]
              if p.get("reference_number") is not None}
    clauses = []
    for row in layout:
        name = actors.get(row["prompt_reference_number"])
        if name:
            if row["position"] in {"whole reference", "left reference", "right reference"}:
                clauses.append(f"Reference image {row['conditioning_reference_number']} supplies the identity of {name}.")
            else:
                clauses.append(f"The identity at {row['position']} of reference image {row['conditioning_reference_number']} is {name}.")
    if clauses:
        clauses.append("Reference positions identify people only; screen placement, expression, pose and environment follow this scene. Reference backgrounds do not appear in the frame. Injury, blood, tears, dirt and clothing damage follow the current authored moment; do not inherit those transient conditions from the identity reference.")
    return "\n" + " ".join(clauses) if clauses else ""


class TextWorkers:
    """Replenish independent text jobs without waiting for ordered commit or GPU.

    Workers touch only their own response/cache files and these in-memory results.
    The engine owner alone commits boards and dispatches images.
    """

    def __init__(self, jobs, prepare, count, progress, on_ready=None, on_failure=None):
        self.jobs, self.prepare, self.count, self.progress = jobs, prepare, count, progress
        self.cursor, self.stopping, self.peak_active = 0, False, 0
        self.halted_by_error = False
        self.active, self.ready, self.completed = {}, set(), set()
        self.failures, self.failure_event = {}, asyncio.Event()
        loop = asyncio.get_running_loop()
        self.results = {key: loop.create_future() for key, _ in jobs}
        self.tasks = []
        self.on_ready = on_ready
        self.on_failure = on_failure

    def start(self, *, planner_task=None):
        slots = min(self.count, len(self.jobs))
        self.tasks = [asyncio.create_task(self.work(n)) for n in range(1, slots + 1 - bool(planner_task))]
        if planner_task:
            self.tasks.append(asyncio.create_task(self.work_after_plan(slots, planner_task)))

    async def work_after_plan(self, worker, planner_task):
        # The planner owns the fourth slot until its receipt completes or fails.
        # Planner.finish records the result. This worker only observes slot release.
        await asyncio.gather(asyncio.shield(planner_task), return_exceptions=True)
        await self.work(worker)

    async def work(self, worker):
        while not self.stopping and self.cursor < len(self.jobs):
            key, batch = self.jobs[self.cursor]
            self.cursor += 1
            self.active[key] = worker
            self.peak_active = max(self.peak_active, len(self.active))
            self.progress(f"[scene_pipeline] worker {worker} preparing batch {key}")
            try:
                result = await self.prepare(batch)
            except BaseException as error:
                from .recovery import task_local

                local = task_local(error)
                if not local:
                    self.stopping = True
                    self.halted_by_error = True
                if self.on_failure:
                    self.on_failure(key, error)
                self.failures[key] = {"batch": key, "worker": worker, "detected_at": utc_now(),
                                      "scope": "task" if local else "run",
                                      "code": getattr(error, "code", type(error).__name__),
                                      "message": str(error), "details": getattr(error, "details", None)}
                self.failure_event.set()
                if not self.results[key].done():
                    self.results[key].set_exception(error)
                self.progress(f"[scene_pipeline] worker {worker} interrupted at batch {key}: "
                              f"{self.failures[key]['code']}: {error}")
                if not local:
                    return
                # Let the owner publish the case before another result is ready.
                await asyncio.sleep(0)
            else:
                self.ready.add(key)
                self.completed.add(key)
                self.results[key].set_result(result)
                if self.on_ready:
                    self.on_ready(key, result)
                self.progress(f"[scene_pipeline] worker {worker} completed batch {key}")
            finally:
                self.active.pop(key, None)

    async def take(self, key):
        result = await asyncio.shield(self.results[key])
        self.ready.discard(key)
        return result

    def snapshot(self):
        return {
            "workers": self.count, "text_jobs_in_flight": sorted(self.active, key=int),
            "worker_assignments": dict(self.active), "text_jobs_ready": sorted(self.ready, key=int),
            "text_jobs_queued": len(self.jobs) - self.cursor,
            "text_jobs_completed": len(self.completed), "peak_active_text_jobs": self.peak_active,
            "text_dispatch_stopped": self.halted_by_error,
            "failed_text_jobs": deepcopy(self.failures),
        }

    async def close(self, *, drain=False):
        if not drain:
            self.stopping = True
        # Existing Codex calls finish into durable provider caches; no new jobs.
        await asyncio.gather(*self.tasks, return_exceptions=True)
        for result in self.results.values():
            if result.done() and not result.cancelled():
                result.exception()  # retrieve failures in jobs beyond the failed commit


def check_committed(engine, plan, layout):
    """Never silently relink an image that has already been committed."""
    from .engine import validate_board

    for key, existing in engine.state["boards"].items():
        try:
            if not key.isdigit() or not 1 <= int(key) <= len(layout):
                source_error("Committed board has no matching source batch", batch=key)
            shots = deepcopy(existing)
            batch = layout[int(key) - 1]
            validate_board(shots, batch, engine.state["bible"])
            check_dense(shots, engine.config)
            anchor_shots(shots, batch, engine.config)
            for index, shot in enumerate(shots):
                if not shot.get("draw_prompt"):
                    continue  # legacy prefix keeps its own frozen staging
                scene = scene_for(plan, shot["source_start"])
                if semantic(engine.config):
                    if any(scene_for(plan, unit)["scene_id"] != scene["scene_id"]
                           for unit in range(shot["source_start"], shot["source_end"] + 1)):
                        source_error("Committed semantic shot crosses frozen scene boundaries", batch=key, shot_index=index)
                if any(shot[k] != scene[k] for k in ("scene_id", "timeline_id", "location_id")):
                    source_error("Committed shot differs from its frozen scene", batch=key, shot_index=index)
                cast = {(a["character_id"], a["variant_id"]) for a in scene["cast"]}
                if (any((a["character_id"], a["variant_id"]) not in cast for a in shot["character_refs"])
                        or not set(shot["prop_ids"]) <= set(scene["prop_ids"])):
                    source_error("Committed shot cast/props differ from its frozen scene", batch=key, shot_index=index)
        except EngineError as error:
            raise EngineError("CORRUPT", "Committed source mapping failed validation: " + str(error), error.details) from error


async def run_pipeline(engine, max_shots=None, plan_only=False):
    async def waves():
        while True:
            result = await _run_pipeline(engine, max_shots, plan_only)
            if result != "CONTINUE_PARTITION":
                return result

    if resolved.enabled(engine.config):
        from .engine import source_units

        return await resolved.run(engine, waves, source_units(engine.source))
    return await waves()


async def _run_pipeline(engine, max_shots=None, plan_only=False):
    """Only this coroutine mutates project state; text workers operate on snapshots."""
    from .conditioning import prompt_references, reference_pack
    from .engine import save, selected_index, source_units

    units = source_units(engine.source)
    from .planning_prefetch import Planner

    planner = Planner(engine, units)
    from . import partition_plan

    partitioned = cinematic.enabled(engine.config) and (
        not engine.state.get("scene_plan") or engine.state.get("plan_partition_policy") == partition_plan.POLICY)
    if partitioned:
        prior = engine.state.get("scene_plan", {}).get("scenes", [])
        prior_end = prior[-1]["source_end"] if prior else 0
        if engine.state.get("planning_wave_complete_through", 0) >= prior_end:
            await partition_plan.extend(engine, units)
    elif not engine.state.get("scene_plan"):
        engine.persist("PLANNING_SCENE_CONTRACTS")
        from .semantic_shots import DIRECTOR_ROLE

        novel = pinned(engine.project, engine.config) if semantic(engine.config) else None
        director = resolved.DIRECTOR if resolved.enabled(engine.config) else DIRECTOR_ROLE if semantic(engine.config) else "scene_director_v3"
        director = cinematic.role(engine.config, director)
        value, call = await engine.chat(director, {
            **({"shot_policy": engine.config["shot_policy"],
                "source_character_profiles": novel["characters"] if novel else engine.config.get("adaptation_character_profiles", []),
                "visual_adaptation": {"group_compatible_sentences": True,
                                      "source_supported_system_windows_and_thought_images": True}}
               if semantic(engine.config) else {}),
            "source_units": units, "bible": planning_registry(engine.config, engine.state["bible"]),
            "source_segments": engine.config.get("source_segments", []),
            "committed_continuity": memory_after(engine.shots()),
            "committed_boundary_shots": engine.shots()[-2:],
            "intro_brief": engine.config.get("intro_brief"),
            **({"unit_visual_guidance": unit_guidance(units, engine.config)} if resolved.enabled(engine.config) else {}),
        }, checker=lambda v: check_plan(resolved.compile_plan(v) if resolved.enabled(engine.config) else v,
                                       units, engine.state["bible"]))
        engine.state["scene_plan"] = resolved.compile_plan(value) if resolved.enabled(engine.config) else value
        engine.state["scene_plan_call"] = call
        engine.persist()
    if resolved.enabled(engine.config):
        await resolved.review_plan(engine, units)
    plan = engine.state["scene_plan"]
    frontier = plan["scenes"][-1]["source_end"]
    check_plan(plan, [u for u in units if u["id"] <= frontier], engine.state["bible"])
    layout = partition_plan.layout(units, engine.config) if partitioned else batches(units, engine.config)
    check_committed(engine, plan, layout)
    required = {(a["character_id"], a["variant_id"]) for s in plan["scenes"] for a in s["cast"]}
    required.update((r["character_id"], r["variant_id"]) for shot in engine.shots() for r in shot["character_refs"])
    for char in engine.state["bible"]["characters"]:
        if char["variants"] and any(c == char["id"] for c, _ in required):
            from .anchor_identity import enabled as anchored

            root = char["anchor_variant_id"] if anchored(engine.config) else char["variants"][0]["id"]
            required.add((char["id"], root))
    if not plan_only:
        await engine.characters(required)
    jobs = [(str(n), b) for n, b in enumerate(layout, 1)
            if str(n) not in engine.state["boards"] and b[-1]["id"] <= frontier]
    batch_keys = {b[0]["id"]: key for key, b in jobs}
    count = engine.state.get("pipeline_workers_override", engine.state.get("workflow_upgrade", {}).get(
        "workers", engine.config.get("pipeline_workers", DEFAULT_WORKERS)))
    if type(count) is not int or count < 1:
        raise EngineError("INPUT", "Pipeline worker count must be a positive integer")

    async def author(batch, batch_key, *, source_task=None, cache_only=False):
        scenes = batch_context(plan, batch)
        if cinematic.enabled(engine.config):
            for scene in scenes:
                scene["screen_moments"] = [m for m in scene["screen_moments"]
                                           if batch[0]["id"] <= m["source_unit"] <= batch[-1]["id"]]
        actors = {(a["character_id"], a["variant_id"]) for s in scenes for a in s["cast"]}
        refs, ref_actors = [], []
        for char, variant in sorted(actors):
            entry = engine.state["assets"].get(f"character_{char}_{variant}", {})
            index = selected_index(entry)
            if index is not None:
                refs.append({**entry["attempts"][index], "conditioning_framing": "full_body"})
                ref_actors.append([char, variant])
        packed, mapping = reference_pack(engine.project.root, refs, engine.config.get("conditioning_policy"))
        pictures, picture_mapping = prompt_references(engine.project.root, packed, mapping)
        registry = engine.state["bible"]
        chars = {a[0] for a in actors}
        prop_ids = {identifier for s in scenes for identifier in s["prop_ids"]}
        location_ids = {s["location_id"] for s in scenes}
        bible = {"art_direction": registry["art_direction"],
                 "characters": [deepcopy(c) for c in registry["characters"] if c["id"] in chars],
                 "locations": [deepcopy(x) for x in registry["locations"] if x["id"] in location_ids],
                 "props": [deepcopy(x) for x in registry["props"] if x["id"] in prop_ids]}
        for char in bible["characters"]:
            if not resolved.enabled(engine.config):
                char["variants"] = [v for v in char["variants"] if (char["id"], v["id"]) in actors]
        brief = engine.config.get("intro_brief")
        requests = batch_requests(brief, units, batch) if brief else []
        packet = {"language": engine.config["language"], "source_units": batch,
                  "scene_contracts": scenes, "bible": bible,
                  "unit_visual_guidance": unit_guidance(batch, engine.config),
                  "intro_visual_requests": requests, "portrait_actor_order": ref_actors,
                  "portrait_layout": mapping, "portrait_prompt_layout": picture_mapping}
        if cinematic.enabled(engine.config):
            packet["rhythm_diagnostics"] = cinematic.plan_rhythm({"scenes": scenes}, packet["unit_visual_guidance"])
        if moss_prompts(engine.config):
            packet.update(image_spec={"width": engine.config["width"], "height": engine.config["height"]},
                          moss_rendering=engine.config.get("visual_profile", {}).get("rendering", "Full-color cinematic anime"))
            if cinematic.enabled(engine.config):
                from .actor_regions import POLICY as REGIONS

                packet["reference_composition_policy"] = engine.config.get("reference_composition_policy", REGIONS)
        from . import visible_scene

        if visible_scene.enabled(engine.config):
            packet["scene_prompt_policy"] = visible_scene.POLICY
        novel = pinned(engine.project, engine.config)
        if novel:
            packet["novel_boundary_context"] = boundary_context(novel, batch)
        if resolved.enabled(engine.config):
            from .util import digest, dumps

            key = batch_key
            # A change elsewhere in the novel must not invalidate this exact scene
            # task. Legacy full-batch cache lookup retains its old global stamp.
            packet.update(batch_id=key, plan_sha256=digest(dumps(scenes if source_task is not None else plan)),
                          plan_resolution_feedback=[row["resolution"] for row in engine.state.get("plan_resolutions", [])
                                                    if row["batch_id"] == key and row["status"] == "completed"])
            if source_task is not None:
                packet["source_task"] = source_task

        def check(value):
            try:
                shots = (resolved.compile_shots(value, plan, batch, engine.config, registry)
                         if resolved.enabled(engine.config) else expand_shots(value, plan, batch, engine.config, registry))
            except EngineError as error:
                if error.code == "PLAN_CHALLENGE":
                    error.details.update(batch_id=packet["batch_id"], plan_sha256=packet["plan_sha256"])
                raise
            if brief:
                check_requests(shots, requests, batch)

        from .semantic_shots import ROLE

        role = ROLE if semantic(engine.config) else "scene_shots_v3"
        if moss_prompts(engine.config):
            from .moss_prompt import ROLE as MOSS_ROLE

            role = MOSS_ROLE
        if resolved.enabled(engine.config):
            role = resolved.SHOTS
        role = cinematic.role(engine.config, role)
        try:
            result = await engine.chat(role, packet, images=pictures, checker=check, cache_only=cache_only)
        except EngineError as error:
            if error.code == "PLAN_CHALLENGE":
                error.details.update(batch_id=batch_key, plan_sha256=digest(dumps(plan)), source_task=deepcopy(source_task))
            raise
        if result is None:
            return None
        value, call = result
        if source_task is not None:
            call = {**call, "source_task": deepcopy(source_task)}
        shots = (resolved.compile_shots(value, plan, batch, engine.config, registry)
                 if resolved.enabled(engine.config) else expand_shots(value, plan, batch, engine.config, registry))
        for shot in shots:
            shot["prompt_author_call"] = call
        return shots, call

    async def prepare(batch):
        key = batch_keys[batch[0]["id"]]
        if not resolved.enabled(engine.config):
            return await author(batch, key)
        # Previously accepted, exact-task boards are validated before reuse. Failed
        # old journals remain evidence; only uncommitted work gets the new partition.
        cached = await author(batch, key, cache_only=True)
        if cached is not None:
            return cached
        from .scene_tasks import prepare as prepare_scenes

        return await prepare_scenes(engine, key, batch, plan, author)

    from .render_staging import ReadyRenderer

    renderer = ReadyRenderer(engine) if not plan_only and max_shots is None and resolved.enabled(engine.config) else None
    def isolate(key, error):
        from .recovery import dependent_ranges, task_local

        if task_local(error):
            ranges = dependent_ranges(plan, error)
            error.details = {**(error.details or {}), "dependency_review_ranges": ranges}
            if renderer:
                renderer.hold_ranges(ranges, error)

    workers = TextWorkers(jobs, prepare, count, engine.progress,
                          renderer.submit if renderer else None, isolate)

    def snapshot():
        return {
            "policy": POLICY, "batches_total": len(layout),
            "batches_committed": len(engine.state["boards"]), **workers.snapshot(),
            "direct_prompt_shots": sum(bool(s.get("draw_prompt")) for s in engine.shots()),
            **({"render_staging": renderer.snapshot()} if renderer else {}),
        }

    engine.pipeline_snapshot = snapshot
    async def observe_failures():
        while True:
            await workers.failure_event.wait()
            workers.failure_event.clear()
            # This owner task publishes failures while the GPU owner awaits I/O;
            # workers still only write their own results, never project files.
            fatal = {k: v for k, v in workers.failures.items() if v.get("scope") == "run"}
            failures = fatal or workers.failures
            engine.state["pipeline_error"] = deepcopy(failures[min(failures, key=int)])
            engine.state["task_recovery"] = deepcopy(workers.failures)
            if renderer and engine.state["pipeline_error"].get("scope") != "task":
                failure = engine.state["pipeline_error"]
                renderer.stop_dispatch(EngineError(failure["code"], failure["message"], failure["details"]))
            engine.persist()

    failure_observer = asyncio.create_task(observe_failures())
    failure = None
    try:
        engine.persist("PIPELINING")
        # A resumed legacy prefix can already be drawn while new text jobs run.
        planner_task = planner.consider(workers, reserve_slot=True) if max_shots is None and not plan_only else None
        workers.start(planner_task=planner_task)
        if engine.shots() and not plan_only:
            if renderer:
                await renderer.render_existing(max_shots)
            else:
                await engine.render(max_shots, final=False)
        for key, _ in jobs:
            if max_shots is not None and len(engine.shots()) >= max_shots:
                break
            before = len(engine.shots())
            shots, call = await workers.take(key)
            if max_shots is None and not plan_only:
                planner.consider(workers)
            if renderer:
                record = await renderer.take(key, (shots, call))
                renderer.adopt(key, shots, before + 1, record)
            engine.state["boards"][key] = shots
            save(engine.project.root / f"storyboards/batch_{int(key):04d}.json", {"board": {"shots": shots}, "call": call})
            engine.persist("PIPELINING")
            if not plan_only and not renderer:
                await engine.render(max_shots, start_shot=before + 1, final=False)
    except BaseException as error:
        failure = error
        raise
    finally:
        from .recovery import task_local

        drain = task_local(failure) and not engine.cancelled() and not (renderer and renderer.error)
        if renderer and not drain:
            renderer.stop_dispatch()
        if drain:
            engine.progress("[scene_pipeline] case isolated; finishing independent jobs before plan revision")
        await workers.close(drain=drain)
        if renderer:
            await renderer.close(drain=drain)
        await planner.finish()
        failure_observer.cancel()
        observation = (await asyncio.gather(failure_observer, return_exceptions=True))[0]
        if isinstance(observation, BaseException) and not isinstance(observation, asyncio.CancelledError):
            raise observation
        engine.state["pipeline_progress"] = snapshot()
        engine.pipeline_snapshot = None
        engine.project.write(engine.state)
        if task_local(failure) and not engine.cancelled():
            fatal = [row for row in workers.failures.values() if row.get("scope") == "run"]
            if fatal:
                row = fatal[0]
                raise EngineError(row["code"], row["message"], row["details"])
            if renderer and renderer.error:
                raise renderer.error
    engine.state["storyboard_complete"] = len(engine.state["boards"]) == len(layout)
    if engine.state["storyboard_complete"]:
        engine.state.pop("pipeline_error", None)
        engine.state.pop("task_recovery", None)
    engine.state["pipeline_progress"].update(batches_committed=len(engine.state["boards"]), text_jobs_in_flight=[])
    if frontier < units[-1]["id"]:
        if max_shots is not None and len(engine.shots()) >= max_shots:
            engine.persist("STORYBOARD_PARTIAL")
            return
        engine.state["planning_wave_complete_through"] = frontier
        from .live_status import POLICY as EXPORT_POLICY

        engine.persist(force_export=engine.config.get("export_policy") == EXPORT_POLICY)
        return "CONTINUE_PARTITION"
    if plan_only:
        engine.persist("PLANNED" if engine.state["storyboard_complete"] else "STORYBOARD_PARTIAL")
    else:
        await engine.render(max_shots, start_shot=len(engine.shots()) + 1)
