"""New policy schemas, kept separate from immutable legacy role contracts."""

from copy import deepcopy

from .source_ranges import RANGE_SCHEMA


def roadmap_schema(base, registry):
    schema = deepcopy(base)
    chapter = schema["properties"]["chapters"]["items"]["properties"]
    beat = chapter["beats"]["items"]["properties"]
    for catalog, field in (("characters", "character_ids"), ("locations", "location_ids")):
        chapter[field]["items"]["enum"] = registry[catalog]
    beat["character_ids"]["items"]["enum"] = registry["characters"]
    beat["location_id"]["enum"] = registry["locations"]
    return schema


def decision_fields():
    from .schemas import obj, string

    return obj(choice=string(None), evidence={"anyOf": [{"type": "string"}, {"type": "null"}]},
               reason=string(None))


def reference_decision_schema(packet):
    from .schemas import obj

    cases = {}
    for key, issue in packet["reference_issues"].items():
        choices = packet["choices"][issue["catalog"]]
        codes = [*choices, "unresolved"]
        if issue["may_remove"]:
            codes.append("remove")
        evidence = sorted(set(issue["related_sources"]) | {row["source"] for row in choices.values()})
        decision = decision_fields()
        decision["properties"]["choice"]["enum"] = codes
        decision["properties"]["evidence"]["anyOf"][0]["enum"] = evidence
        cases[key] = decision
    return obj(decisions=obj(**cases))


def schemas(base):
    from .release_quality import CAUSAL_DOMAINS
    from .schemas import (
        BEAT,
        BLUEPRINT,
        BOOL,
        CHAPTER,
        CHARACTER,
        CONTRACT,
        DELTA,
        EDITORIAL_ISSUE,
        FACT,
        ID,
        ITEM,
        KNOWLEDGE,
        LOCATION,
        REVIEW,
        STATUS,
        THREAD,
        array,
        integer,
        obj,
        string,
    )

    item = deepcopy(ITEM)
    item["properties"]["quantity"] = integer(0, 1_000_000_000)
    knowledge = deepcopy(KNOWLEDGE)
    knowledge["properties"]["fact_ids"] = array(ID, 200)
    delta = deepcopy(DELTA)
    delta["properties"]["new_items"]["items"]["properties"]["quantity"] = integer(0, 1_000_000_000)
    delta["properties"]["item_changes"]["items"]["properties"]["quantity"] = integer(0, 1_000_000_000)
    delta["properties"]["knowledge_additions"]["items"]["properties"]["fact_ids"] = array(ID, 200)
    delta["properties"]["archived_fact_ids"] = array(ID, 25)
    delta["required"].append("archived_fact_ids")
    beat = obj(**deepcopy(BEAT["properties"]), turn=string(400), subtext_tension=string(400, 0), ad_break_hook=BOOL)
    chapter = deepcopy(CHAPTER)
    chapter["properties"]["beats"] = array(beat, 5)
    world = deepcopy(BLUEPRINT)
    for key in ("threads", "chapters"):
        world["properties"].pop(key)
        world["required"].remove(key)
    world["properties"]["initial_state"]["properties"].update(items=array(item, 80), knowledge=array(knowledge, 40))
    world["properties"]["narrative_frame"] = {"type": "string", "enum": ["chronological", "confession", "investigation", "countdown"]}
    world["required"].append("narrative_frame")
    roadmap = obj(threads=array(THREAD, 40, 1), chapters=array(chapter, 40, 2))
    qa = {key: deepcopy(REVIEW["properties"][key]) for key in ("verdict", "issues", "scores", "opening_grounded", "central_conflict_resolved", "ending_earned")}
    qa["issues"]["items"]["properties"]["beat_index"] = integer(0, 5)
    qa["issues"]["items"]["required"].append("beat_index")
    qa["issues"]["items"]["properties"]["category"]["enum"] += ["audio_clarity", "economic_scale", "ability_contract"]
    qa["scores"]["properties"]["audio_clarity"] = integer(1, 5)
    qa["scores"]["required"].append("audio_clarity")
    qa.update(failed_beat_indices=array(integer(1, 5), 5), pause_after_beat_indices=array(integer(1, 5), 5), audio_clear=BOOL)
    result = {
        "world_and_cast": world,
        "chapter_roadmap": roadmap,
        "micro_arc": obj(chapters=array(chapter, 10, 1)),
        "plan_patch": obj(
            summary=string(1500), updated_contract=obj(apply=BOOL, contract=CONTRACT),
            upserted_characters=array(CHARACTER, 40), upserted_locations=array(LOCATION, 40),
            upserted_facts=array(FACT, 120), upserted_threads=array(THREAD, 40),
            upserted_chapters=array(chapter, 40), initial_character_statuses=array(STATUS, 40),
            initial_knowledge=array(knowledge, 40), initial_items=array(item, 80),
        ),
        "beat_writer": obj(chapter=integer(1, 40), beat_index=integer(1, 5), chapter_title=string(None), beat_text=string(None), ends_with_hook=BOOL),
        "literary_qa": obj(**qa),
        "state_extractor": obj(summary=string(None), memory_summary=string(None), state_delta=delta),
        "state_repair_v2": delta,
        "intro_hook": obj(
            hook_text=string(None),
            hook_technique={"type": "string", "enum": ["countdown", "cost", "in_medias_res", "judgment", "paradox", "emotional_stakes"]},
            bridge_sentence=string(None), titles=array(string(160), 5, 5),
            thumbnail_texts=array(string(80), 3, 3), suitability_notes=array(string(500), 8),
        ),
        "outro_cta": obj(outro_text=string(None), emotional_aftermath=string(None), question=string(None), cta_included=BOOL, pinned_comment=string(None)),
        "edition_selection": obj(
            selected={"type": "string", "enum": ["original", "candidate"]},
            reason=string(1800), resolved_findings=array(string(600), 24),
            regressions=array(string(600), 24), evidence=array(string(900), 24),
        ),
    }
    result["plan_data_patch"] = deepcopy(result["plan_patch"])
    result["plan_reference_patch_v2"] = obj(decisions={
        **obj(), "minProperties": 1, "patternProperties": {r"^R[0-9]{2,}$": decision_fields()},
    })
    result["beat_repair"] = deepcopy(result["beat_writer"])
    result["beat_pair"] = obj(beats=array(deepcopy(result["beat_writer"]), 2, 2))
    result["state_extractor_patch_v1"] = deepcopy(result["state_extractor"])
    fields = result["state_extractor_patch_v1"]["properties"]["state_delta"]["properties"]["character_changes"]["items"]["properties"]
    for key in ("location_id", "condition", "alive", "rank", "skills"):
        fields[key] = {"anyOf": [fields[key], {"type": "null"}]}
    result["final_scene_patch"] = obj(
        chapter=integer(1, 40), title=string(None),
        edits=array(obj(first_paragraph=string(80), last_paragraph=string(80), replacement=string(None, 0)), None),
    )
    result["causality_audit"] = obj(
        verdict={"type": "string", "enum": ["PASS", "REPAIR_NEEDED"]},
        summary=string(1800), issues=array(EDITORIAL_ISSUE, 20),
        traces=obj(**{kind: obj(
            subject=string(180),
            evidence_points=array(obj(chapter=integer(1, 40), event=string(350), evidence=string(600, 8)), 6),
            bridge_evidence=string(900),
            assessment={"type": "string", "enum": ["supported", "missing_bridge", "contradiction", "uncertain", "insufficient_scope", "not_applicable"]},
            conclusion=string(700),
        ) for kind in CAUSAL_DOMAINS}),
    )
    source_ids = array(string(24), 10, 1)
    segment_issue = obj(**deepcopy(EDITORIAL_ISSUE["properties"]), source_ids=source_ids)
    result["audio_audit_segment"] = result["causal_audit_segment"] = obj(
        summary=string(850), issues=array(segment_issue, 8),
        anchors=array(obj(source_id=string(24), observation=string(220)), 18),
    )
    for role, report in (("audio_audit_synthesis", base["audio_reader_review"]),
                         ("causal_audit_synthesis", result["causality_audit"])):
        result[role] = obj(
            report={"anyOf": [deepcopy(report), {"type": "null"}]},
            reread_chapters=array(integer(1, 40), 40),
            material_dispositions=array(obj(
                id=string(24), issue_number=integer(0, 20), reason=string(240),
            ), None),
        )
        linked = deepcopy(report)
        issue_array = linked["properties"]["issues"]
        issue_array["items"] = obj(**deepcopy(EDITORIAL_ISSUE["properties"]), source_issue_ids=array(string(24), None))
        result[role + "_v2"] = obj(
            report={"anyOf": [linked, {"type": "null"}]},
            reread=array(RANGE_SCHEMA, None),
            dismissed=array(obj(id=string(24), reason=string(500)), None),
        )
    result["audit_finding_reconcile"] = obj(decisions=array(obj(
        id=string(24),
        action={"type": "string", "enum": ["retain", "link", "dismiss"]},
        target_id=string(30, 0),
        reason=string(500),
    ), None))
    result["scene_boundary_patch"] = obj(
        edits=array(obj(
            beat_index=integer(1, 5),
            first_paragraph=string(24), last_paragraph=string(24),
            replacement=string(None, 0),
        ), None),
    )
    result["scene_repair_patch_v2"] = obj(
        edits=deepcopy(result["scene_boundary_patch"]["properties"]["edits"]),
        needs_full_rewrite=array(integer(1, 5), 5),
        decision_notes=string(750),
    )
    framing_issue = obj(
        severity={"type": "string", "enum": ["critical", "major", "minor"]},
        scope={"type": "string", "enum": ["intro", "outro", "boundary"]},
        repair_kind={"type": "string", "enum": ["text", "pause"]},
        description=string(800), evidence=string(1000, 0), recommendation=string(800),
    )
    result["script_review"] = obj(
        verdict={"type": "string", "enum": ["PASS", "REPAIR_NEEDED"]},
        summary=string(1800), framing_issues=array(framing_issue, 12), body_issues=array(EDITORIAL_ISSUE, 20),
        pauses=array(obj(
            segment_id={"type": "string", "enum": ["intro", "outro"]},
            after_paragraph=integer(1, 80), seconds={"type": "number", "minimum": 0.4, "maximum": 4.0},
        ), 12),
    )
    result["framing_repair"] = obj(intro=result["intro_hook"], outro=result["outro_cta"])
    # Composite editorial storage contains both independent lanes and possible
    # final-listen chapter findings; it is not another model call contract.
    result["release_body_review"] = deepcopy(base["audio_reader_review"])
    result["release_body_review"]["properties"]["issues"].pop("maxItems", None)
    result["causality_audit_stored"] = deepcopy(result["causality_audit"])
    result["causality_audit_stored"]["properties"]["issues"].pop("maxItems", None)
    return result
