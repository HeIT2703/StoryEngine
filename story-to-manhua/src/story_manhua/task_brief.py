"""Self-contained role handoff and operational examples, without rewriting source."""

from .response_examples import base_task


def build(role, context):
    task = base_task(context)
    units = task.get("source_units", [])
    worker = role.startswith(("scene_shots", "scene_shot_patch"))
    review = role.startswith(("scene_plan_review", "scene_plan_repair"))
    design = role.startswith(("visual_", "bible"))
    purpose = ("Author source-grounded frozen frames and their final English MOSS captions." if worker else
               "Resolve the proposed plan against source evidence, preserving the committed prefix." if review else
               "Design authoritative visual profiles from the complete A source and canonical registries." if design else
               "Plan source-indexed visual scenes, actual time layers and meaningful visible moments.")
    examples = ([
        {"case": "Two views share narration", "rule": "[1499,1502] then [1499,1502] is legal for two distinct views. [1499,1502] then [1502,1502] is illegal partial overlap. These numbers illustrate the rule; use actual DATA_JSON IDs."},
        {"case": "Planned moment and extra view", "rule": "Implement each owned declared moment once at its exact anchor. An additional source-supported view can use screen_moment_ids=[]. An omitted useful view alone does not require plan review."},
        {"case": "Hands-only detail", "rule": "Retain the visible person's correct owned variant/clothes, mark hands_only and face_visible_in_shot=false. Do not add a head or portrait merely to use a face reference."},
        {"case": "False plan fact", "rule": "If the source returns to the nine-year-old but the plan says elderly, report the exact source evidence as a plan_challenge; do not draw the wrong age to satisfy the plan."},
    ] if worker else [
        {"case": "KEEP", "rule": "Explain each cited issue from source, keep replacements=[], and preserve facts and IDs. A previous KEEP is evidence to consider, not authority over the source."},
        {"case": "REVISE", "rule": "Replace ordered disjoint whole-scene ranges inside review_scope. Copy protected_prefix exactly; split at protected_end when necessary. Include every required field of each replacement scene."},
    ] if review else [
        {"case": "Source and production choices", "rule": "Preserve A identity/name/sex/age facts. Mark unspecified design choices explicitly. A planned scene or reference portrait cannot overrule an established source fact."},
    ])
    return {
        "policy": "role_handoff_v1", "role": role, "mission": purpose,
        "pipeline": "A freezes spoken story/canon → B profiles and plan → frame workers → MOSS → source-ordered manifest → C audio/video.",
        "owned_source_range": [units[0]["id"], units[-1]["id"]] if units else None,
        "scope": task.get("source_task") or task.get("planning_scope") or task.get("review_scope"),
        "input_authority": [
            "A's exact spoken source and established canon define story facts. Report real conflicts with evidence.",
            "B's approved visual profiles define unspecified production appearance, with the active owned age/costume variant.",
            "Source-local scene state controls current action/injury/clothing changes; future facts and other timelines are not current state.",
            "The reviewed scene plan is a proposal that can be challenged on factual evidence. Committed source mappings are protected.",
            "Reference PNGs guide appearance; the current scene supplies action, gaze, expression, composition and background.",
        ],
        "downstream": "MOSS sees the compiled drawing prompt and actual reference pixels, not the novel, this workflow, or @actor ownership tags. Make the requested visible instant explicit.",
        "engine_derived": "For source-resolved v6/v7 workers the engine derives scene links, exact narration, document offsets and view ordinals; do not output fields absent from your schema.",
        "repair_scope": context.get("shot_indices", []),
        "repair_strategy": ("Final repair opportunity: perform a fresh source-first editorial read of the reported failure. Simplify composition only where it remains faithful; preserve required actors, moments, source coverage and already-valid rows. Do not repeat a failed grouping without addressing its exact error."
                            if context.get("format_recovery", {}).get("attempt", 0) >= 2 else
                            "Resolve the exact reported cause using the supplied source and authoritative profiles."),
        "repair_rule": "Read original_task, exact errors, previous response/patch and unchanged coverage. Repair requested fields/rows while preserving good staging. Source partitioning or a new explanation does not reset the case's repair opportunities.",
        "operational_examples": examples,
        "final_check": "Check canonical IDs and variant ownership, owned global source coverage, moment/cut anchors, one person per actor, current clothing/acting, and literal schema fields/types. Examples illustrate rules, not answers to copy. Return only the required JSON.",
    }
