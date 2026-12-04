"""Read actual spoken delivery text and bound framing-only agent corrections."""

import json
import re

from .audio_script import build_script
from .editorial import audit_contexts, review_groups, save_checked
from .final_revision import saved_call
from .opening import POLICY as OPENING_POLICY
from .release_quality import POLICY
from .util import digest, dumps


def framing_hash(framing):
    return digest(dumps({k: framing[k] for k in ("intro", "outro")}))


def material(report):
    return report["verdict"] != "PASS" or any(
        issue["severity"] in ("major", "critical")
        for issue in report["framing_issues"] + report["body_issues"]
    )


def script_contexts(store, framing):
    config, state = store.config(), store.read()
    entries = [{**r, "title": state["roadmap"]["chapters"][str(r["chapter"])]["title"]} for r in store.chapter_records()]
    # Use the very same paragraph transformation and agent-selected beat pauses
    # as export, not a second approximate concatenation of raw chapter text.
    for path, manifest in store.history():
        if manifest["kind"] == "chapter":
            from .util import load_json

            entries[manifest["chapter"] - 1]["beat_spans"] = load_json(path / "qa.json").get("beat_spans", [])
    full, _, files = build_script(config, entries, store.manuscript(), framing)
    manifest = json.loads(files["audio_manifest.json"])
    shared = {
        "language": config["language"], "base_genres": config["base_genres"],
        "channel_profile": config.get("channel_profile", {}), "source_scope": "assembled_spoken_script",
        "narration_rate": config["narration_rate"], "counting_unit": config["unit"],
        "timing_policy": "estimate_only", "tts_generated": False,
        "opening_policy": OPENING_POLICY,
        "playback_order": [s["id"] for s in manifest["segments"]],
        "intro": files["audio/00_intro.txt"].strip(), "outro": files["audio/99_outro.txt"].strip(),
        "framing_paragraphs": {key: [p.strip() for p in re.split(r"\n\s*\n", files[path].strip()) if p.strip()]
                               for key, path in (("intro", "audio/00_intro.txt"), ("outro", "audio/99_outro.txt"))},
        "existing_pauses": [{k: c[k] for k in ("segment_id", "end", "pause_after_seconds")}
                            for c in map(json.loads, files["audio/audio_chunks.jsonl"].splitlines())
                            if c["pause_after_seconds"] > 0.4],
    }
    chapters = [{"chapter": r["chapter"], "text": files[f"audio/chapters/chapter_{r['chapter']:02d}.txt"].strip()}
                for r in entries]
    if len(chapters) <= 4 or config.get("editorial_execution") != "parallel_snapshot_v1":
        return full, audit_contexts(shared, chapters), shared
    groups = review_groups(chapters)
    segment_starts = {segment["id"]: segment["start"] for segment in manifest["segments"]}
    contexts = []
    for index, group in enumerate(groups):
        segment_ids = {f"chapter_{row['chapter']:02d}" for row in group}
        local = {**shared, "mode": "segment", "chapters": group}
        neighboring = []
        if index == 0:
            segment_ids.add("intro")
        else:
            local["intro"] = ""
            previous = groups[index - 1][-1]
            neighboring.append({"chapter": previous["chapter"], "end": previous["text"].split("\n\n")[-1]})
        if index == len(groups) - 1:
            segment_ids.add("outro")
        else:
            local["outro"] = ""
            following = groups[index + 1][0]
            neighboring.append({"chapter": following["chapter"], "start": "\n\n".join(
                following["text"].split("\n\n")[:2])})
        local["neighbor_boundaries"] = neighboring
        local["framing_paragraphs"] = {k: v for k, v in shared["framing_paragraphs"].items()
                                       if k in segment_ids}
        # An intro edit shifts absolute offsets in the book without changing other
        # segments. Keep the actual pause positions relative to their own text.
        local["existing_pauses"] = [
            {"segment_id": p["segment_id"], "segment_local_end": p["end"] - segment_starts[p["segment_id"]],
             "pause_after_seconds": p["pause_after_seconds"]}
            for p in shared["existing_pauses"] if p["segment_id"] in segment_ids
        ]
        local["playback_order"] = [key for key in shared["playback_order"] if key in segment_ids]
        contexts.append(local)
    return full, contexts, shared


def review_framing(engine, framing, root):
    store, config = engine.store, engine.store.config()
    path = store.root / "temp/framing/current.json"
    while True:
        engine.check_cancel()
        if framing.get("repair_pending"):
            _, sources, _ = script_contexts(store, framing)
            repaired, _ = saved_call(engine, "framing_repair", {
                "language": config["language"], "channel_profile": config.get("channel_profile", {}),
                "base_genres": config["base_genres"], "opening_policy": OPENING_POLICY,
                "narration_rate": config["narration_rate"], "counting_unit": config["unit"],
                "timing_policy": "estimate_only",
                "intro": framing["intro"], "outro": framing["outro"],
                "review": framing["pending_review"], "repair_round": framing["repairs_used"],
                # A claim may originate in a middle chapter. Send each source chapter
                # once, without duplicating first/last passages or dropping the middle.
                "source_scope": "assembled_spoken_chapters_for_framing_only",
                "chapters": [chapter for source in sources for chapter in source["chapters"]],
            }, root)
            framing.update(repaired)
            framing.pop("pauses", None)
            framing.pop("pending_review", None)
            framing["repair_pending"] = False
            save_checked(path, framing)
        full, contexts, shared = script_contexts(store, framing)
        reports, calls, coverage = [], [], []
        for context in contexts:
            store.set_status("RUNNING", "Listening through the assembled script text", stage="script_review")
            value, meta = saved_call(engine, "script_review", context, root)
            covered = [c["chapter"] for c in context["chapters"]]
            reports.append({"chapters": covered, "report": value})
            calls.append(meta)
            coverage.append(covered)
        if len(reports) == 1:
            report = reports[0]["report"]
        else:
            report, meta = saved_call(engine, "script_review", {
                **shared, "mode": "synthesis", "segment_reports": reports, "chapters": [],
            }, root)
            calls.append(meta)
        if report["framing_issues"] and framing.get("repairs_used", 0) < min(2, config.get("max_repairs", 2)):
            text_change = any(i["repair_kind"] == "text" for i in report["framing_issues"])
            framing["repairs_used"] = framing.get("repairs_used", 0) + 1
            if text_change:
                framing.update(repair_pending=True, pending_review=report)
            else:
                # The agent selected metadata, not a prose rewrite. Read the
                # resulting layout before deciding its release verdict.
                framing["pauses"] = report["pauses"]
            save_checked(path, framing)
            continue
        framing["pauses"] = report["pauses"]
        framing["unmapped_pauses"] = [p for p in report["pauses"]
                                     if p["after_paragraph"] > len(shared["framing_paragraphs"][p["segment_id"]])]
        # Text is unchanged by pauses; source and framing hashes bind the result
        # to this edition. Unfixed chapter defects remain honest release findings.
        framing["release_review"] = {
            "policy": POLICY, "script_sha256": digest(full), "framing_sha256": framing_hash(framing),
            "pause_plan_sha256": digest(dumps(framing["pauses"])),
            "coverage": coverage, "report": report, "calls": calls,
            "framing_repairs_used": framing.get("repairs_used", 0),
            "effective_verdict": "REPAIR_NEEDED" if material(report) else "PASS",
        }
        save_checked(path, framing)
        return framing
