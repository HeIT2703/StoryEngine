"""Parallel business-scoped design, complete evidence and resumable job receipts."""

import asyncio
from copy import deepcopy

from . import design_context
from .util import EngineError, digest, dumps

POLICY = "parallel_visual_categories_v1"
PORTRAIT_POLICY = "pinned_identity_direct_v1"
CAST = "visual_cast_design_v1"
WORLD = "visual_world_design_v1"
PROPS = "visual_prop_design_v1"
ASSEMBLED = "visual_bible_assembled_v1"
ROLES = {CAST, WORLD, PROPS}


def enabled(config):
    from .anchor_identity import DESIGN_POLICY

    return config.get("visual_design_policy") in {POLICY, DESIGN_POLICY}


def unbounded(value):
    result = deepcopy(value)
    def walk(node):
        if isinstance(node, dict):
            node.pop("maxLength", None)
            node.pop("maxItems", None)
            for child in node.values():
                walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)
    walk(result)
    return result


def schemas(obj, text, items, identifier, character, bible):
    from .anchor_identity import schemas as anchor_schemas

    entity = obj(id=identifier, name=text(None), visual_description=text(None))
    evidence = obj(source_unit={"type": "integer", "minimum": 1}, quote=text(None), detail=text(None),
                   entity_id=text(None, 0), entity_name=text(None, 0))
    return {**anchor_schemas(unbounded(character), unbounded(bible), obj, text, items, identifier),
            CAST: obj(characters=items(unbounded(character), None)),
            WORLD: obj(locations=items(entity, None, 1)), design_context.EVIDENCE: obj(evidence=items(evidence, None)),
            PROPS: obj(props=items(entity, None)), ASSEMBLED: unbounded(bible)}


def instructions(role):
    from . import anchor_identity

    if role == anchor_identity.CAST:
        return instructions(CAST).replace("genuinely necessary variants, earliest first", "genuinely necessary variants") + anchor_identity.AUTHORING
    shared = """
FOCUSED VISUAL DESIGN
Preserve A's exact IDs/names. Source narration determines age, gender, physical facts
and changes; unspecified appearance is an explicit design choice. Read ALL supplied
source_units, including late recoveries and flashbacks. Descriptions for MOSS are
concrete English; names keep their original spelling. shared_art_direction is already
approved rendering, not permission to change the setting or copy another person's face.
Deliver complete relevant detail, without a word/token budget or padding. Do not add
extra content merely because output tokens are free. Other specialists handle the
other categories; output only your assigned category.
"""
    if role == CAST:
        return shared + """
Design ALL and ONLY canonical_characters together, retaining relationships and making
their facial frameworks/silhouettes distinguishable. Return characters, one complete
NOVEL_CHARACTER per canonical ID. Keep immutable_identity age-neutral but explicit
about source-established sex/species, face geometry, eyes, skin and underlying build.
immutable_identity is a renderable PHYSICAL specification only. Keep kinship, biography,
past/future lives, design explanations and instructions about changing age in the
source/profile/evidence fields, not in the text inserted into MOSS for one person.
Distinguish family resemblance by the actual shared geometry without naming another
person inside this person's renderable identity. The scene draws one current variant.
Current age/proportions/wrinkles/hair and a complete baseline outfit belong in variants.
An old man and his reborn male child are age variants of one person, not young women.

Create a neutral reference variant for a materially distinct source-required age,
disguise or sustained costume design. Rolling sleeves, a bruise, sling, tears, sweat,
restraints, being arrested, untying hair briefly or putting on a clean copy of the same
clothes are scene states, not automatically new reference variants. Do not turn each
chapter/event into a new character sheet. No numeric variant ceiling applies; include
genuinely necessary variants, earliest first. Momentary wounds/blood/pose/props are
never default clothing. Specify garment cut/layers/colors/materials/sash/lower garments/
shoes and source-current hair clearly. Portraits have empty hands and neutral acting.

appearance_sources cites exact GLOBAL source-unit ranges for distinct appearance facts
or changes, not every plot mention. design_choices identifies unspecified choices.
identity_anchor is reusable baseline appearance, not action or a future injury. A
nonvisual/offscreen identity has drawable=false, variants=[] and a reason. Do not
output locations, props or another named identity. No tools or follow-up reviewer.
"""
    if role == WORLD:
        return shared + """
Design physical LOCATIONS only. Preserve every registered location ID/name. Add a
source-required distinct place when needed, e.g. a death-memory lodging is not the
living child's family house. Keep recognizable materials, entrances and connected
landmarks/routes. Do not migrate a mechanism or impose screen-fixed left/right on a
place. Read source and supplied canonical world_rules/registered descriptions. Do not
copy narrative design goals as visible objects. Incidental furniture can remain in a
location description; do not create props or character designs in this response.
"""
    return shared + """
Design physical PROPS only. Preserve all registered IDs/names; add an ID only for a
genuinely consequential source-supported object absent from that registry. Do not
register every background surface or duplicate a known object under a synonym.
Describe stable geometry, size cues and material. Distinguish real silver/gold/coins
with appropriate metallic shape/surface/light from stone, ore and spirit stones,
rather than generic gray lumps. Keep original documents/copies/seals distinct when
the source does. Do not bake a later owner, consumed quantity or temporary breakage
into an eternal baseline. Timeline/custody changes belong to scene contracts.
No invented modern technology or magical shortcut. Return props only.
"""


def check_entities(rows, registry, *, additions):
    actual = {row["id"]: row for row in rows}
    if len(actual) != len(rows) or not set(registry) <= set(actual) or (not additions and set(actual) != set(registry)):
        raise EngineError("MODEL_SCHEMA", "Visual entity design must preserve its assigned registry IDs",
                          {"expected_ids": list(registry), "actual_ids": [r["id"] for r in rows]})
    if any(actual[key]["name"] != row["name"] for key, row in registry.items()):
        raise EngineError("MODEL_SCHEMA", "Visual entity design renamed a registered entity")


def check_characters(value, novel, units):
    from .engine import validate_bible
    from .novel_source import check_cast

    validate_bible({"characters": value["characters"], "locations": [], "props": []})
    # The cast checker also checks world registries. Supply the unchanged canonical
    # IDs/names for that unrelated structural portion, not fabricated descriptions.
    registry = novel.get("entity_registry", {})
    check_cast({"characters": value["characters"],
                "locations": list(registry.get("locations", {}).values()),
                "props": list(registry.get("props", {}).values())}, novel, units)


async def design(engine, novel, units):
    from . import anchor_identity
    from .engine import load, save, validate_bible
    from .model_routing import request_settings
    from .novel_source import check_cast
    from .schemas import validate
    from .visual_style import RENDERING

    folder = engine.project.root / "visual-design"
    folder.mkdir(exist_ok=True)
    art = engine.config.get("visual_profile", {}).get("rendering", RENDERING)
    common = {"language": engine.config["language"], "preferences": engine.config["preferences"],
              "source_units": units, "source_sha256": engine.config["source_sha256"],
              "source_revision": novel["source_revision"], "shared_art_direction": art}
    registry = novel.get("entity_registry", {})
    anchored = anchor_identity.enabled(engine.config)
    cast_role = anchor_identity.CAST if anchored else CAST
    assembled_role = anchor_identity.ASSEMBLED if anchored else ASSEMBLED

    def check_people(value):
        check_characters(value, novel, units)
        if anchored:
            anchor_identity.check(value["characters"])

    jobs = [("cast", cast_role, {**common, "canonical_characters": novel["characters"],
             "appearance_scope": novel["appearance_scope"], "state_scope": novel["state_scope"]},
             check_people),
            ("locations", WORLD, {**common, "registered_locations": registry.get("locations", {}),
             "world_rules": novel["world"].get("world_rules", {})},
             lambda value: check_entities(value["locations"], registry.get("locations", {}), additions=True)),
            ("props", PROPS, {**common, "registered_props": registry.get("props", {}),
             "item_custody_scope": novel.get("item_custody_scope", "Source-current custody only")},
             lambda value: check_entities(value["props"], registry.get("props", {}), additions=True))]
    count = engine.state.get("pipeline_workers_override", engine.config.get("pipeline_workers", 4))
    if type(count) is not int or count < 1:
        raise EngineError("INPUT", "Design worker count must be a positive integer")
    policy = engine.config["visual_design_policy"]
    progress = engine.state.setdefault("visual_design_progress", {"policy": policy, "completed_jobs": []})

    async def job(identifier, role, packet, checker):
        settings = request_settings(engine.effective_runtime(), role, packet)
        identity = {"policy": policy, "config_sha256": engine.state["config_sha256"],
                    "context_sha256": digest(dumps(packet)), "effective_settings": settings, "role": role}
        path = folder / (identifier + ".json")
        record = load(path) if path.exists() else {"identity": identity, "status": "pending"}
        if record["identity"] != identity:
            raise EngineError("STALE_STATE", "Design receipt no longer matches its inputs", {"job_id": identifier})
        if record["status"] == "complete":
            validate(role, record["value"])
            checker(record["value"])
            return record["value"], {**record["call"], "design_receipt_reuse": True}
        if record["status"] == "repair_exhausted":
            error = record["error"]
            raise EngineError(error["code"], error["message"], error.get("details"))
        repair = record.setdefault('format_recovery', {'next_attempt': 0, 'last_error': None, 'previous_response': None})
        save(path, record)
        try:
            if "partitioned_context" not in record:
                try:
                    value, call = await engine.chat(role, packet, checker=checker, repair_state=repair,
                                                   save_repair_state=lambda: save(path, record))
                except EngineError as error:
                    if error.code not in design_context.SPLIT_ERRORS:
                        raise
                    record["partitioned_context"] = {"code": error.code, "details": error.details}
                    save(path, record)
            if "partitioned_context" in record:
                engine.progress(f"[visual_design] {identifier}: using source partitions after "
                                f"{record['partitioned_context']['code']}")
                value, call = await design_context.recover(engine, role, packet, checker, repair,
                                                          lambda: save(path, record), folder / identifier, identity)
        except EngineError as error:
            if error.code in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                record.update(status="repair_exhausted", error={"code": error.code, "message": str(error), "details": error.details})
                save(path, record)
            raise
        record.update(status="complete", value=value, call=call)
        save(path, record)
        return value, call

    semaphore, stopping, active, peak = asyncio.Semaphore(count), False, set(), 0

    async def perform(item):
        nonlocal stopping, peak
        async with semaphore:
            if stopping:
                return item[0], None, None
            active.add(item[0])
            peak = max(peak, len(active))
            engine.progress(f"[visual_design] preparing {item[0]}")
            try:
                return item[0], await job(*item), None
            except BaseException as error:
                stopping = True
                return item[0], None, error
            finally:
                active.discard(item[0])

    progress.update(status="entity_design", active_jobs=[], total_jobs=len(jobs), workers=count, failures=[])
    engine.persist("DESIGNING_VISUAL_ENTITIES")
    tasks = [asyncio.create_task(perform(item)) for item in jobs]
    results, errors = {}, []
    try:
        for completed in asyncio.as_completed(tasks):
            identifier, result, error = await completed
            if error:
                errors.append((identifier, error))
            elif result is not None:
                results[identifier] = result
                if identifier not in progress["completed_jobs"]:
                    progress["completed_jobs"].append(identifier)
            progress.update(active_jobs=sorted(active), peak_active=peak, failed_jobs=len(errors))
            engine.persist("DESIGNING_VISUAL_ENTITIES")
    finally:
        stopping = True
        await asyncio.gather(*tasks, return_exceptions=True)
    if errors:
        progress.update(active_jobs=[], status="interrupted", failed_jobs=len(errors),
                        failures=[{"job": job, "code": getattr(error, "code", type(error).__name__),
                                   "details": getattr(error, "details", None)} for job, error in errors])
        engine.persist("VISUAL_DESIGN_INTERRUPTED")
        raise errors[0][1]
    if len(results) != len(jobs):
        raise EngineError("CORRUPT", "Design finished without all category results")
    bible = {"title": novel["world"].get("title", "Story illustration"), "art_direction": art,
             "characters": results["cast"][0]["characters"], "locations": results["locations"][0]["locations"],
             "props": results["props"][0]["props"]}
    validate(assembled_role, bible)
    validate_bible(bible)
    check_cast(bible, novel, units)
    engine.state["bible"] = bible
    progress.update(active_jobs=[], status="complete", peak_active=peak, failures=[])
    call = {"role": policy, "jobs": {key: result[1] for key, result in results.items()}, "peak_active": peak}
    save(engine.project.root / "bible.json", {"bible": bible, "call": call})
    engine.persist("VISUAL_DESIGN_READY")
    return bible
