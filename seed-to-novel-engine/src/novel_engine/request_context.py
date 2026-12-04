"""Task-specific request views; stored canon/checkpoint serialization stays unchanged."""

import json
from copy import deepcopy

from .source_memory import POLICIES as FOCUSED_MEMORY_POLICIES
from .util import digest, dumps

POLICY = "source_context_v1"
GUIDANCE = """
REQUEST CONTEXT: source_context_v1. JSON objects containing only $ref point to
information included ONCE elsewhere in this same request; resolve the JSON pointer
before reasoning. #/shared_prefix is TIER_1_JSON, #/chapter_prefix is TIER_2_JSON;
other root keys are DATA_JSON. References are not absent/unknown facts or external
files. Preserve the source scope of plans, prior canon, actual prose and findings.
Task-specific instruction views do not change the stored story or its provenance.
When scene_focus is present, start with those references in order. Use the rest of
the supplied material to verify implications and earlier setups as needed.
"""


def compact(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def prepare(role, context):
    packet = deepcopy(context)
    changes = []

    def reference(parent, key, target):
        parent[key] = {"$ref": target}
        changes.append({"action": "reference_duplicate", "field": key, "target": target})

    shared = packet.get("shared_prefix", {})
    scopes = [(packet, "#")]
    for key in ("chapter_prefix", "context"):
        if isinstance(packet.get(key), dict):
            scopes.append((packet[key], f"#/{key}"))
    worlds = []
    if isinstance(shared, dict) and isinstance(shared.get("static_world"), dict) and shared["static_world"]:
        worlds.append((shared, "static_world", "#/shared_prefix/static_world"))
    for scope, path in scopes:
        if isinstance(scope.get("world"), dict) and scope["world"]:
            worlds.append((scope, "world", path + "/world"))
    if worlds:
        parent, key, world_path = worlds[0]
        original = deepcopy(parent[key])
        for other, field, _ in worlds[1:]:
            if other[field] == original:
                reference(other, field, world_path)
        world = parent[key]
        review = world.get("design_review")
        if isinstance(review, dict):
            for reviewed, stored in (("issues", "design_findings"), ("seed_anchors", "seed_anchors"), ("seed_promises", "seed_promises")):
                if stored in original and reviewed in review and review[reviewed] == original[stored]:
                    reference(review, reviewed, world_path + "/" + stored)
        for scope, _ in scopes:
            if "design_findings" in scope and scope["design_findings"] == original.get("design_findings"):
                reference(scope, "design_findings", world_path + "/design_findings")
    if isinstance(shared, dict) and "seed" in shared and packet.get("seed") == shared["seed"]:
        reference(packet, "seed", "#/shared_prefix/seed")
    following = packet.get("following_beats")
    if isinstance(following, list) and following and packet.get("following_beat") == following[0]:
        del packet["following_beat"]
        changes.append({"action": "omit_duplicate", "path": "#/following_beat", "source": "#/following_beats/0"})

    if role in {"beat_writer", "beat_repair", "literary_qa", "final_scene_patch", "scene_boundary_patch", "scene_repair_patch_v2"}:
        chapter = packet.get("chapter_prefix")
        if isinstance(chapter, dict):
            index = packet.get("beat_index")
            outline = chapter.get("current_chapter", {})
            beats = outline.get("beats", []) if isinstance(outline, dict) else []
            if (type(index) is int and 0 < index <= len(beats)
                    and "beat_plan" in packet and packet["beat_plan"] == beats[index - 1]):
                reference(packet, "beat_plan", f"#/chapter_prefix/current_chapter/beats/{index - 1}")
            current = {
                "beat_writer": ("beat_plan", "previous_beats_text"),
                "beat_repair": ("original_beat", "literary_qa", "beat_plan", "previous_beats_text",
                                "following_beats", "following_beat"),
                "literary_qa": ("chapter_beats", "chapter_text", "passage_replay_hints"),
                "final_scene_patch": ("paragraphs", "following_original_passage"),
                "scene_boundary_patch": ("boundary_beats", "literal_matches", "replay_matches", "literary_qa",
                                         "following_beat", "previous_beats_text"),
                "scene_repair_patch_v2": ("boundary_beats", "literal_matches", "replay_matches", "literary_qa",
                                          "following_beat", "previous_beats_text"),
            }[role]
            focus = [f"#/{key}" for key in current if key in packet]
            if focus:
                focus.extend(
                    f"#/chapter_prefix/{key}"
                    for key in ("editorial_revision", "previous_passage", "prior_canon", "current_chapter", "next_chapters")
                    if key in chapter
                )
                packet["scene_focus"] = focus
                changes.append({"action": "prioritize_existing_source_references", "paths": focus})

    state_roles = {"state_extractor", "state_extractor_patch_v1", "state_repair_v2"}
    for scope, path in scopes:
        chapters = scope.get("prior_chapters", [])
        if isinstance(chapters, list):
            for index, chapter in enumerate(chapters):
                if not isinstance(chapter, dict):
                    continue
                target = path + "/prior_chapters/" + str(index)
                if chapter.get("text") and scope.get("previous_passage") == chapter["text"]:
                    reference(scope, "previous_passage", target + "/text")
                for summary in scope.get("recent_summaries", []):
                    if summary.get("chapter") == chapter.get("chapter") and summary.get("text") == chapter.get("summary"):
                        reference(summary, "text", target + "/summary")
        if role in state_roles:
            for key in ("audio_production", "reader_quality", "release_standard", "current_chapter", "next_chapters"):
                if key in scope:
                    del scope[key]
                    changes.append({"action": "omit_task_irrelevant_guidance_or_plan", "path": path + "/" + key})
            if role == "state_extractor_patch_v1":
                for key in ("prior_chapters", "previous_passage", "recent_summaries"):
                    if key in scope:
                        del scope[key]
                        changes.append({"action": "extract_current_text_against_complete_prior_canon", "path": path + "/" + key})
        elif isinstance(scope.get("audio_production"), dict):
            drop = {"planning"} if role in {"beat_repair", "repair", "final_chapter_repair"} else (
                {"planning", "revision"} if role in {"beat_writer", "writer"} else set()
            )
            for key in drop:
                if key in scope["audio_production"]:
                    del scope["audio_production"][key]
                    changes.append({"action": "omit_task_irrelevant_guidance", "path": path + "/audio_production/" + key})
    return packet, {
        "policy": POLICY, "role": role, "logical_context_sha256": digest(dumps(context)),
        "packed_context_sha256": digest(dumps(packet)), "logical_json_chars": len(dumps(context)),
        "packed_json_chars": len(compact(packet)), "changes": changes,
        **({"source_memory_policy": packet["source_memory_contract"]}
           if packet.get("source_memory_contract") in FOCUSED_MEMORY_POLICIES else {}),
    }
