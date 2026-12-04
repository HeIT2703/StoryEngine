"""Durable character-first, single-pass illustration without image QA or regeneration."""

import asyncio
import csv
import html
import io
import re
import time
import uuid
from copy import deepcopy
from pathlib import Path

from . import cinematic
from .backend import MODEL_ALIAS, MODEL_ID
from .conditioning import prompt_references, reference_pack
from .continuity import apply_shot, identity_anchor, memory_after, state_for_shot, timeline_of
from .delivery import interruption, readiness
from .directing import batch_requests, check_requests
from .model_routing import runtime_profile, validate_profile
from .moss_prompt import enabled as moss_prompts
from .novel_source import bible_context, boundary_context, check_cast, pinned
from .pipeline import enabled as pipelined
from .production import measurements
from .prompt_guard import finalize
from .provider import CodexClient
from .reporting import reconcile_attempts, usage_report
from .schemas import validate
from .semantic_shots import enabled as semantic
from .shot_policy import check_dense, dense, unit_guidance
from .timing import timeline, validate_timing
from .util import EngineError, atomic_write, digest, dumps, load_json, project_lock, utc_now
from .visual_beats import anchor_shots, batches, face_reference
from .visual_beats import enabled as visual_beats
from .visual_style import attach_guidance, style_prompt

SINGLE_PASS_POLICY = {"mode": "single_pass_v1", "max_generations_per_image": 1, "ai_image_review": False}
PROMPT_POLICY = "moss_visual_detail_v4"


def selected_index(entry):
    """Keep historical AI approvals separate from new, unreviewed selections."""
    if entry.get("local_image_missing"):
        return None
    return entry.get("approved") if entry.get("approved") is not None else entry.get("selected")


def save(path, value):
    atomic_write(path, dumps({"data": value, "sha256": digest(dumps(value))}))


def load(path):
    wrapper = load_json(path)
    if digest(dumps(wrapper.get("data"))) != wrapper.get("sha256"):
        raise EngineError("CORRUPT", "Artifact checksum mismatch")
    return wrapper["data"]


def source_units(text):
    pattern = r'\S[\s\S]*?(?:[.!?…。！？]+[”"’\']*(?=\s|$)|(?=\n[ \t]*\n)|$)'
    result = []
    for match in re.finditer(pattern, text):
        value = match.group().rstrip()
        if value:
            result.append(
                {
                    "id": len(result) + 1,
                    "start": match.start(),
                    "end": match.start() + len(value),
                    "text": value,
                }
            )
    if "".join(text.split()) != "".join("".join(r["text"].split()) for r in result):
        raise EngineError("SOURCE_FORMAT", "Source segmentation did not preserve all non-whitespace text")
    return result


def validate_bible(bible):
    for collection in (bible["characters"], bible["locations"], bible["props"]):
        ids = [item["id"] for item in collection]
        if len(ids) != len(set(ids)):
            raise EngineError("MODEL_SCHEMA", "Duplicate bible entity IDs")
    for character in bible["characters"]:
        ids = [v["id"] for v in character["variants"]]
        if len(ids) != len(set(ids)):
            raise EngineError("MODEL_SCHEMA", "Duplicate character variant IDs")


def validate_board(shots, units, bible):
    allowed = {u["id"] for u in units}
    characters = {c["id"]: {v["id"] for v in c["variants"]} for c in bible["characters"]}
    locations = {p["id"] for p in bible["locations"]}
    props = {p["id"] for p in bible["props"]}
    covered, previous = set(), min(allowed)
    for index, shot in enumerate(shots):
        start, end = shot["source_start"], shot["source_end"]
        valid = type(start) is int and type(end) is int and start >= previous and end >= start
        span = {unit for unit in allowed if start <= unit <= end} if valid else set()
        if not valid or len(span) != end - start + 1:
            raise EngineError("MODEL_SCHEMA", "Storyboard source IDs are outside the batch or out of order",
                              {"shot_index": index, "actual": [start, end], "allowed_ids": sorted(allowed),
                               "minimum_source_start": previous})
        previous = start
        covered.update(span)
        ids = [c["character_id"] for c in shot["character_refs"]]
        if len(ids) != len(set(ids)):
            raise EngineError("MODEL_SCHEMA", "Duplicate visible character in one shot")
        if shot["location_id"] not in locations or not set(shot["prop_ids"]) <= props:
            raise EngineError("MODEL_SCHEMA", "Storyboard has unregistered location/props")
        for ref in shot["character_refs"]:
            if ref["variant_id"] not in characters.get(ref["character_id"], set()):
                raise EngineError("MODEL_SCHEMA", "Storyboard has an unregistered character variant")
        seen = set()
        for update in shot.get("continuity_updates", []):
            registered = {"character": characters, "prop": props, "location": locations}
            key = (update["entity_type"], update["entity_id"])
            if (
                key in seen
                or update["entity_id"] not in registered[update["entity_type"]]
                or update["source_unit"] not in span
            ):
                raise EngineError(
                    "MODEL_SCHEMA",
                    "Continuity update has duplicate/unregistered IDs or a source unit outside this shot",
                    {"shot_index": index, "update": update, "duplicate": key in seen,
                     "allowed_source_ids": sorted(span), "registered_entity_ids": sorted(registered[update["entity_type"]])},
                )
            seen.add(key)
    if covered != allowed:
        raise EngineError("MODEL_SCHEMA", "Storyboard must cover every supplied source unit",
                          {"missing_source_ids": sorted(allowed - covered),
                           "unexpected_source_ids": sorted(covered - allowed), "required_source_ids": sorted(allowed),
                           "instruction": "Keep valid rows. Restore every missing source ID in an adjacent compatible frame within its scene/segment; do not omit headings or transition narration."})


class Project:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.io_metrics = {"snapshot_writes": 0, "snapshot_seconds": 0.0,
                           "asset_receipt_writes": 0, "asset_receipt_seconds": 0.0}

    def read(self):
        config = load(self.root / "project.json")
        source = (self.root / "source.txt").read_bytes()
        if digest(source) != config["source_sha256"]:
            raise EngineError("CORRUPT", "Original story changed")
        if config.get("visual_profile"):
            reference = self.root / "style-reference.png"
            if (
                not reference.is_file()
                or digest(reference.read_bytes()) != config["visual_profile"]["reference_sha256"]
            ):
                raise EngineError("CORRUPT", "Pinned style image changed")
        state = load(self.root / "state.json")
        if state["config_sha256"] != digest(dumps(config)):
            raise EngineError("CORRUPT", "Project configuration changed")
        # Asset receipts are the durable tail after the last full snapshot.
        # Older receipts must never overwrite a newer snapshot or relink a frame.
        snapshot_sequence = state.get("checkpoint_sequence", 0)
        receipts = []
        for path in (self.root / ".asset-checkpoints").glob("*.json"):
            receipt = load(path)
            if (not isinstance(receipt, dict) or type(receipt.get("sequence")) is not int
                    or receipt["sequence"] < 1 or not isinstance(receipt.get("entry"), dict)
                    or not isinstance(receipt["entry"].get("attempts"), list)
                    or not isinstance(receipt.get("updated_at"), str)):
                raise EngineError("CORRUPT", "Invalid asset checkpoint receipt")
            if receipt.get("config_sha256") != state["config_sha256"] or receipt.get("key") != path.stem:
                raise EngineError("CORRUPT", "Asset checkpoint belongs to another project/key")
            if receipt["sequence"] > snapshot_sequence:
                receipts.append(receipt)
        for receipt in sorted(receipts, key=lambda r: r["sequence"]):
            state["assets"][receipt["key"]] = receipt["entry"]
            state["checkpoint_sequence"] = receipt["sequence"]
            state["updated_at"] = receipt["updated_at"]
        pinned(self, config)
        return config, source.decode("utf-8-sig"), state

    def write(self, state):
        started = time.monotonic()
        state["updated_at"] = utc_now()
        state["checkpoint_sequence"] = state.get("checkpoint_sequence", 0) + 1
        save(self.root / "state.json", state)
        self.io_metrics["snapshot_writes"] += 1
        self.io_metrics["snapshot_seconds"] += time.monotonic() - started

    def write_asset(self, state, key):
        """Durable request/result before dispatch/return, without rewriting all boards."""
        started = time.monotonic()
        state["updated_at"] = utc_now()
        state["checkpoint_sequence"] = state.get("checkpoint_sequence", 0) + 1
        save(self.root / ".asset-checkpoints" / (key + ".json"), {
            "key": key, "entry": state["assets"][key], "sequence": state["checkpoint_sequence"],
            "updated_at": state["updated_at"], "config_sha256": state["config_sha256"],
        })
        self.io_metrics["asset_receipt_writes"] += 1
        self.io_metrics["asset_receipt_seconds"] += time.monotonic() - started


class Engine:
    def __init__(self, project, images, client=None, progress=print):
        self.project, self.images, self.client = project, images, client
        self.progress = (lambda message: print(message, flush=True)) if progress is print else progress
        self.reference_imports = {}
        self.prepared_prompts = {}
        self._image_input_index = None
        self.pipeline_snapshot = None
        self._last_snapshot = self._last_export = 0.0
        self._verified_assets = {}
        self._process_started = time.monotonic()
        self._export_seconds = 0.0
        self._export_count = 0

    def cancelled(self):
        return (self.project.root / "STOP").exists()

    def effective_runtime(self):
        settings = deepcopy(self.config["runtime"])
        profile = runtime_profile(self.config, self.state)
        if profile != "inherit":
            settings["text_model_profile"] = profile
        if pipelined(self.config, self.state):
            settings.update(effort_policy="roles_v1", force_uniform_effort=self.config.get("force_uniform_effort", False))
        override = self.state.get("text_network_retry_override")
        if override is not None:
            settings["network_retry_override"] = override
        return settings

    def persist(self, phase=None, *, asset=None, force_export=False):
        from .live_status import FINAL_PHASES
        from .live_status import POLICY as EXPORT_POLICY
        from .live_status import view as progress_view

        if self.pipeline_snapshot is not None:
            self.state["pipeline_progress"] = self.pipeline_snapshot()
        if phase:
            self.state["phase"] = phase
            self.progress(phase)
        now = time.monotonic()
        if asset is not None:
            self.project.write_asset(self.state, asset)
        # Full state is a compacted snapshot; every asset mutation above is
        # already durable. Exports are rebuildable views, never recovery truth.
        if asset is None or phase is not None or now - self._last_snapshot >= 30:
            self.project.write(self.state)
            self._last_snapshot = now
        efficient = self.config.get("export_policy") == EXPORT_POLICY
        if efficient:
            atomic_write(self.project.root / "output/progress.json", dumps(progress_view(self.state, self.config)))
        export_due = (force_export or phase in FINAL_PHASES or now - self._last_export >= 300) if efficient else (
            phase is not None or now - self._last_export >= 30)
        if export_due:
            started = time.monotonic()
            self.export()
            self._export_seconds += time.monotonic() - started
            self._export_count += 1
            self._last_export = time.monotonic()
        if self.cancelled():
            raise EngineError("PAUSED", "Pause requested; genuine images and checkpoints are preserved")

    def reusable_asset(self, key):
        entry = self.state["assets"].get(key, {})
        index = selected_index(entry)
        if index is None:
            return False
        image = entry["attempts"][index]
        path = self.project.root / image["path"]
        if not path.is_file():
            return False
        stat = path.stat()
        stamp = (stat.st_size, stat.st_mtime_ns, image["metadata"]["sha256"])
        if self._verified_assets.get(key) != stamp:
            if digest(path.read_bytes()) != image["metadata"]["sha256"]:
                raise EngineError("CORRUPT", "Saved image changed")
            self._verified_assets[key] = stamp
        return True

    async def chat(self, role, data, images=(), checker=None, *, cache_only=False,
                   repair_state=None, save_repair_state=None):
        from .source_links import POLICY as SOURCE_CONTRACT
        from .source_links import normalize_shots
        from .validation_log import record as record_validation

        data, images, role = attach_guidance(self.config, self.project.root, role, data, images)
        if self.client is None and not cache_only:
            self.client = CodexClient(
                self.project.root / "calls",
                self.effective_runtime(),
                cancel=self.cancelled,
                timeout=0,
                progress=self.progress,
            )
        def checked(raw, metadata, attempt=0, origin="dispatch"):
            value, changes = normalize_shots(raw, data["source_units"], ranges=role in {"scene_shots_v4", "scene_shots_v5"}) if role in {"scene_shots_v3", "scene_shots_v4", "scene_shots_v5"} else (raw, [])
            try:
                validate(role, value)
                if role in {"scene_shots_v6", "scene_shots_v7", "scene_shots_v8"} and not value["shots"] and not value["plan_challenges"]:
                    raise EngineError("MODEL_SCHEMA", "An authoring response needs frames or an evidenced plan challenge",
                                      {"path": ["shots"], "validator": "minItems", "expected": 1})
                if checker:
                    checker(value)
            except EngineError as error:
                from .plan_diagnostics import enrich

                enrich(role, value, error, data)
                record_validation(self.project.root / "calls", role, metadata, raw, attempt=attempt,
                                  changes=changes, error=error, origin=origin)
                raise
            record_validation(self.project.root / "calls", role, metadata, value, attempt=attempt,
                              changes=changes, origin=origin)
            return value, {**metadata, "logical_validation": "accepted", "source_contract": "source_resolved_v1" if role in {"scene_shots_v6", "scene_shots_v7", "scene_shots_v8"} else "semantic_beat_v2" if role in {"scene_shots_v4", "scene_shots_v5"} else SOURCE_CONTRACT,
                           "normalizations": changes}

        if role in {"scene_shots_v6", "scene_shots_v7", "scene_shots_v8"}:
            from .row_repair import chat

            return await chat(self, role, data, images, checked, cache_only=cache_only)
        from .plan_repair import PLAN_ROLES

        if role in PLAN_ROLES and not cache_only:
            from .plan_repair import chat as repair_plan

            return await repair_plan(self, role, data, images, checked)
        if cache_only:
            raise EngineError("INPUT", "Cache-only lookup is supported for source-resolved scene rows")

        # An upgrade can recover exact-task raw responses under older prompt
        # hashes. Every candidate must pass today's complete source checker.
        recovery = getattr(self.client, "recovery_candidates", None)
        if recovery and role == "scene_shots_v3":
            candidates = await asyncio.to_thread(recovery, role, data, images)
            for raw, metadata in candidates:
                try:
                    value, accepted = checked(raw, metadata, origin="historical_candidate")
                except EngineError as error:
                    if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                        raise
                    continue
                reuse = self.client.record_recovery_reuse(accepted)
                return value, reuse

        last, previous, start = None, None, 0
        if repair_state is not None:
            if (not isinstance(repair_state, dict) or not callable(save_repair_state)
                    or type(repair_state.get('next_attempt')) is not int
                    or not 0 <= repair_state['next_attempt'] <= 3):
                raise EngineError('CORRUPT', 'Invalid durable format-repair state')
            start = repair_state['next_attempt']
            last, previous = repair_state.get('last_error'), repair_state.get('previous_response')
            if start and (not isinstance(last, dict) or last.get('code') not in {'MODEL_SCHEMA', 'MODEL_OUTPUT'}
                          or not isinstance(last.get('message'), str)):
                raise EngineError('CORRUPT', 'Format-repair state lost its preceding error')
            if start == 3:
                raise EngineError(last['code'], last['message'], last.get('details'))
        for attempt in range(start, 3):
            if self.cancelled():
                raise EngineError("PAUSED", "Pause requested")
            payload = (
                data
                if attempt == 0
                else {**data, "format_recovery": {
                    "attempt": attempt, "previous_error": last, "previous_response": previous,
                    "instruction": "Repair the reported fields in previous_response against the supplied source/scene contracts. Preserve valid image staging and source order. Return the complete corrected JSON."}}
            )
            raw, metadata = None, {}
            try:
                raw, metadata = await asyncio.to_thread(self.client.call, role, payload, images=images)
                return checked(raw, metadata, attempt)
            except EngineError as error:
                if error.code not in {
                    "MODEL_SCHEMA",
                    "MODEL_OUTPUT",
                }:
                    raise
                last = {"code": error.code, "message": str(error), "details": error.details}
                previous = getattr(error, "previous_response", raw)
                if repair_state is not None:
                    repair_state.update(next_attempt=attempt + 1, last_error=last, previous_response=previous)
                    save_repair_state()
                if attempt == 2:
                    raise

    async def bible(self):
        if self.state.get("bible"):
            return self.state["bible"]
        self.persist("DESIGNING_CHARACTERS")
        data = {
            "language": self.config["language"],
            "style": self.config["style"],
            "scene_aspect_ratio": "16:9",
            "character_sheet_aspect_ratio": "2:3" if dense(self.config) else "1:1",
            "preferences": self.config["preferences"],
        }
        novel = pinned(self.project, self.config)
        units = source_units(self.source)
        from . import staged_design

        if novel and staged_design.enabled(self.config):
            return await staged_design.design(self, novel, units)
        if novel:
            data["novel_canon"] = bible_context(novel)
            data["character_reference"] = self.config["character_reference"]
        if self.config.get("source_audio_policy") == "audio_script_3part_v1":
            data["audio_script_segments"] = self.config["source_segments"]
            data["framing_guidance"] = "Intro illustrates source-grounded stakes. Outro/CTA is narration framing, not new canonical actions or an extra on-screen narrator. Preserve the supplied full-source offsets."
        # Cast design needs the complete source, once, with its original unit IDs.
        data["source_units" if novel else "story"] = units if novel else self.source
        def check(value):
            validate_bible(value)
            if novel:
                check_cast(value, novel, units)

        bible, call = await self.chat("bible_from_novel" if novel else "bible", data, checker=check)
        self.state["bible"] = bible
        save(self.project.root / "bible.json", {"bible": bible, "call": call})
        self.persist()
        return bible

    def entity(self, character_id, variant_id):
        char = next(c for c in self.state["bible"]["characters"] if c["id"] == character_id)
        variant = next(v for v in char["variants"] if v["id"] == variant_id)
        return char, variant

    async def asset(self, key, prompt, references, visual_data, purpose, width, height):
        from . import coherent_cast
        from .recovery import TRANSIENT

        coherent = purpose == "scene" and coherent_cast.enabled(visual_data["shot"])
        if purpose == "scene" and (coherent or self.config.get("conditioning_policy", {}).get("mode") == "cpu_focus_reference_v2"):
            from .conditioning import generator_references

            references, visual_data = generator_references(references, visual_data)
        entry = self.state["assets"].setdefault(key, {"attempts": [], "approved": None, "selected": None})
        index = selected_index(entry)
        if index is None:
            # Reuse an existing image on resume, even if older QA rejected it. Preserve that
            # historical verdict; the current user policy simply does not require approval.
            index = next((n for n, attempt in enumerate(entry["attempts"]) if "metadata" in attempt), None)
        if index is not None:
            image = entry["attempts"][index]
            path = self.project.root / image["path"]
            if not path.is_file():
                entry["local_image_missing"] = True
                self.persist(asset=key)
                if image.get("request_id") and getattr(self, "image_capabilities", {}).get("request_recovery"):
                    try:
                        recovered = await self.images.recover(image["request_id"], width, height,
                                                              reference_ids=image.get("conditioning_reference_ids", []))
                        if recovered:
                            metadata, png = recovered
                            if digest(png) != image["metadata"]["sha256"]:
                                raise EngineError("REFERENCE_MISMATCH", "Recovery must restore the exact saved PNG")
                            atomic_write(path, png)
                            image["recovered_at"] = utc_now()
                            entry.pop("local_image_missing", None)
                    except EngineError as error:
                        image["recovery_error"] = {"code": error.code, "message": str(error)[:500]}
                        if error.code in TRANSIENT or error.code in {"MCP_REQUEST_NOT_FOUND", "MCP_REQUEST_FAILED", "MCP_INPUT", "MCP_REQUEST_CONFLICT", "MCP_GENERATION"}:
                            self.persist(asset=key)
                            raise
                self.persist(asset=key)
                if entry.get("local_image_missing"):
                    return None
            if digest(path.read_bytes()) != image["metadata"]["sha256"]:
                raise EngineError("CORRUPT", "Saved image changed")
            if entry.get("selected") != index or entry.get("selection_policy") != "single_pass_no_review":
                entry["selected"] = index
                entry["selection_policy"] = "single_pass_no_review"
                self.persist(asset=key)
            return image

        if entry["attempts"]:
            pending = entry["attempts"][0]
            if pending.get("generation_started"):
                # An uncertain/interrupted GPU call has spent the one allowed generation.
                # Never create a replacement request on resume.
                if pending.get("request_id") and getattr(self, "image_capabilities", {}).get(
                    "request_recovery"
                ):
                    try:
                        from .image_dispatch import recover

                        recovered = await recover(self, pending, width, height, key)
                        if recovered:
                            metadata, png = recovered
                            expected_hashes = pending.get("conditioning_reference_hashes", [])
                            if [r["sha256"] for r in metadata.get("reference_images", [])] != expected_hashes:
                                raise EngineError(
                                    "REFERENCE_MISMATCH", "Recovered image used different reference PNGs"
                                )
                            atomic_write(self.project.root / pending["path"], png)
                            pending.update(metadata=metadata, recovered_at=utc_now())
                            pending.pop("generation_error", None)
                            entry.update(selected=0, selection_policy="single_pass_no_review")
                            self.persist(asset=key)
                            return pending
                    except EngineError as error:
                        pending["recovery_error"] = {"code": error.code, "message": str(error)[:500]}
                        if error.code in TRANSIENT or error.code in {"MCP_REQUEST_NOT_FOUND", "MCP_REQUEST_FAILED", "MCP_INPUT", "MCP_REQUEST_CONFLICT", "MCP_GENERATION"}:
                            self.persist(asset=key)
                            raise
                pending.setdefault(
                    "generation_error",
                    "Generation response was interrupted; request lookup found no saved image. No automatic retry.",
                )
                self.persist(asset=key)
                return None
        else:
            pending = {"path": f"images/{key}/attempt_1.png", "started_at": utc_now()}
            entry["attempts"].append(pending)
            self.persist(asset=key)

        from .conditioning import IDENTITY_POLICY

        conditioning_policy = self.config.get("conditioning_policy")
        if purpose == "scene" and moss_prompts(self.config) and conditioning_policy:
            conditioning_policy = {**conditioning_policy, "mode": IDENTITY_POLICY}
        if coherent:
            conditioning_policy = {**(conditioning_policy or {}), "mode": IDENTITY_POLICY,
                                   "arrangement": "authored_cast_order"}
        packed, layout = reference_pack(self.project.root, references, conditioning_policy)
        prompt_images, prompt_layout = prompt_references(self.project.root, packed, layout)
        conditioning = []
        try:
            for png in packed:
                sha = digest(png)
                if sha not in self.reference_imports:
                    self.reference_imports[sha] = await self.images.import_reference(png)
                conditioning.append(self.reference_imports[sha])
        except EngineError as error:
            pending["preparation_error"] = {"code": error.code, "message": str(error)[:500]}
            self.persist(asset=key)
            if error.code in TRANSIENT:
                raise
            return None
        pending.pop("preparation_error", None)
        cached_prompt = self.prepared_prompts.pop(key, None)
        from .anchor_identity import POLICY as ANCHOR_POLICY
        from .staged_design import PORTRAIT_POLICY

        if purpose == "character_reference" and self.config.get("canonical_prompt_policy") in {PORTRAIT_POLICY, ANCHOR_POLICY}:
            # The design agents already authored all physical choices. This
            # template adds only the fixed neutral portrait format, once.
            cached_prompt = ({"prompt": prompt}, {"role": "canonical_prompt_template",
                             "policy": self.config["canonical_prompt_policy"], "api_dispatch": False})

        def check_prompt(value):
            if visual_beats(self.config) and not (purpose == "scene" and moss_prompts(self.config)):
                finalize(value["prompt"], purpose == "character_reference", allow_text=semantic(self.config))

        try:
            if cached_prompt:
                compiled, composition_call = cached_prompt
                check_prompt(compiled)
            else:
                compiled, composition_call = await self.chat(
                    "prompt_compose_visual" if visual_beats(self.config) else "prompt_compose_dense" if dense(self.config) else "prompt_compose",
                    {
                        "full_prompt": prompt,
                        "purpose": purpose,
                        "target_visual": visual_data,
                        "prompt_contract": "moss_sentence_ref_v2" if dense(self.config) else "moss_ref_shot_v2",
                        "image_spec": {"width": width, "height": height},
                        "visible_named_character_count": (
                            1 if purpose == "character_reference" else len(visual_data["shot"]["character_refs"])
                        ),
                        "reference_count": len(conditioning),
                        "visual_reference_count": len(references),
                        "reference_layout": layout,
                        "prompt_reference_layout": prompt_layout,
                        "generator_reference_conditioning": bool(conditioning),
                        "prompt_detail_policy": PROMPT_POLICY,
                    },
                    images=prompt_images,
                    checker=check_prompt,
                )
            if purpose == "scene" and moss_prompts(self.config):
                from .moss_prompt import compile_prompt

                final_prompt = compile_prompt(visual_data["shot"], self.config, layout, visual_data)
            else:
                if purpose == "scene" and visual_data["shot"].get("draw_prompt"):
                    from .pipeline import reference_clause

                    compiled = {**compiled, "prompt": compiled["prompt"] + reference_clause(layout, visual_data)}
                final_prompt = finalize(compiled["prompt"], purpose == "character_reference", allow_text=semantic(self.config)) if visual_beats(self.config) else compiled["prompt"]
        except EngineError as error:
            if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                raise
            pending["preparation_error"] = {"code": error.code, "message": str(error)[:700]}
            self.persist(asset=key)
            return None
        pending.update(
            prompt=final_prompt,
            prompt_compose_call=composition_call,
            prompt_contract="semantic_beat_v2" if semantic(self.config) else "moss_sentence_ref_v2" if dense(self.config) else "moss_ref_shot_v2",
            request_id=pending.get("request_id") or uuid.uuid4().hex,
            reference_hashes=[reference["metadata"]["sha256"] for reference in references],
            prompt_reference_hashes=[digest(path.read_bytes()) for path in prompt_images],
            prompt_reference_layout=prompt_layout,
            conditioning_reference_ids=[r["image_id"] for r in conditioning],
            conditioning_reference_hashes=[r["sha256"] for r in conditioning],
            conditioning_layout=layout,
            generation_model=MODEL_ALIAS,
            generation_model_id=MODEL_ID,
            prompt_detail_policy=PROMPT_POLICY,
            **({"reference_selection": visual_data["reference_selection"]} if "reference_selection" in visual_data else {}),
        )
        if purpose == "scene" and moss_prompts(self.config):
            pending.update(drawing_prompt_policy=self.config["drawing_prompt_policy"],
                           prompt_format=visual_data["shot"]["prompt_format"])
            from .image_reuse import find

            reusable = find(self, final_prompt, pending["conditioning_reference_hashes"], width, height)
            if reusable:
                original = reusable["attempt"]
                pending.update(metadata=deepcopy(original["metadata"]), path=original["path"],
                               request_id=original.get("request_id"), generation_started=False,
                               conditioning_reference_ids=[r["image_id"] for r in original["metadata"].get("reference_images", [])],
                               image_content_reuse={"policy": "moss_effective_input_v1", "source_asset": reusable["asset"],
                                                    "image_id": original["metadata"]["image_id"], "at": utc_now()})
                entry.update(selected=0, selection_policy="single_pass_no_review")
                self.persist(asset=key)
                return pending
        self.persist(asset=key)
        if visual_beats(self.config):
            try:
                pending["preflight"] = await self.images.preflight()
            except EngineError as error:
                pending["preparation_error"] = {"code": error.code, "message": str(error)[:500]}
                self.persist(asset=key)
                # Stop at a safe checkpoint; no generation marker or spent slot.
                raise
            pending.pop("preparation_error", None)
        # Save exact parameters before dispatch. Uncertain admission uses receipt
        # lookup; only a server durable claim can admit this same ID once.
        pending.pop("dispatch_not_sent", None)
        pending["generation_seed"] = int(digest(key + "0")[:8], 16)
        pending["generation_started"] = True
        if self.cancelled():
            pending.pop("generation_started", None)
            self.project.write_asset(self.state, key)
            raise EngineError("PAUSED", "Pause requested before image dispatch")
        try:
            self.project.write_asset(self.state, key)
        except BaseException as error:
            # The generator has not been entered. The outer error checkpoint
            # must not turn a failed intent write into a spent GPU attempt.
            pending.pop("generation_started", None)
            pending["dispatch_not_sent"] = {"reason": "checkpoint_write_failed",
                                            "code": type(error).__name__, "at": utc_now()}
            raise
        try:
            options = (
                {"request_id": pending["request_id"]}
                if getattr(self, "image_capabilities", {}).get("request_id_parameter")
                else {}
            )
            metadata, png = await self.images.generate(
                final_prompt,
                width,
                height,
                pending["generation_seed"],
                pending["conditioning_reference_ids"],
                **options,
            )
            if [r["image_id"] for r in metadata.get("reference_images", [])] != pending[
                "conditioning_reference_ids"
            ] or [r["sha256"] for r in metadata.get("reference_images", [])] != pending[
                "conditioning_reference_hashes"
            ]:
                raise EngineError("REFERENCE_MISMATCH", "Image used different reference IDs/order/PNG hashes")
        except EngineError as error:
            if not error.code.startswith("MCP_") and error.code not in {"REFERENCE_UNUSED", "REFERENCE_MISMATCH"}:
                raise
            pending.update(
                generation_error={"code": error.code, "message": str(error)[:500]}, failed_at=utc_now()
            )
            self.persist(asset=key)
            recovered = None
            if error.code in {"MCP_TRANSPORT", "MCP_OUTPUT"} and getattr(self, "image_capabilities", {}).get("request_recovery"):
                try:
                    recovered = await self.images.recover(pending["request_id"], width, height,
                                                          reference_ids=pending["conditioning_reference_ids"])
                except EngineError as lookup_error:
                    pending["recovery_error"] = {"code": lookup_error.code, "message": str(lookup_error)[:500]}
                    self.persist(asset=key)
                    if lookup_error.code in TRANSIENT:
                        raise
            if not recovered:
                if error.code in TRANSIENT or error.code in {"MCP_INPUT", "MCP_REQUEST_CONFLICT"}:
                    raise
                return None
            metadata, png = recovered
            if ([r["image_id"] for r in metadata.get("reference_images", [])] != pending["conditioning_reference_ids"]
                    or [r["sha256"] for r in metadata.get("reference_images", [])] != pending["conditioning_reference_hashes"]):
                pending["recovery_error"] = {"code": "REFERENCE_MISMATCH", "message": "Original request returned different references"}
                self.persist(asset=key)
                return None
            pending["recovered_at"] = utc_now()
            pending.pop("generation_error", None)
        atomic_write(self.project.root / pending["path"], png)
        pending["metadata"] = metadata
        if purpose == "scene" and self._image_input_index is not None:
            from .image_reuse import remember

            remember(self, key, pending)
        entry["selected"] = 0
        entry["selection_policy"] = "single_pass_no_review"
        self.persist(asset=key)
        self.progress(f"[image] saved {key}")
        return pending

    async def characters(self, required=None):
        self.persist("CREATING_CHARACTER_REFERENCES")
        bible = self.state["bible"]
        from . import anchor_identity
        from .staged_design import PORTRAIT_POLICY

        anchored = anchor_identity.enabled(self.config)
        rendering = style_prompt(self.config) + bible["art_direction"]
        if self.config.get("canonical_prompt_policy") == PORTRAIT_POLICY or anchored:
            parts = [style_prompt(self.config).strip(), bible["art_direction"].strip()]
            rendering = "\n".join(dict.fromkeys(part for part in parts if part))
        for char in bible["characters"]:
            previous = []
            variants = anchor_identity.ordered_variants(char, required) if anchored else char["variants"]
            for variant in variants:
                key = f"character_{char['id']}_{variant['id']}"
                if not anchored and required is not None and (char["id"], variant["id"]) not in required:
                    continue
                framing = (
                    "from head to upper thighs, with the face large enough to show finely rendered eyes and hair"
                    if self.config.get("visual_profile")
                    else "from head to mid-shin"
                )
                if dense(self.config):
                    framing = "full body from head to feet, with all limbs and the complete outfit visible"
                prompt = (
                    f"Create the specified age/costume variant: {variant['age_appearance']}. "
                    + (
                        "Transform the person in reference image 1 into this specified age. Preserve underlying facial structure, "
                        "but CHANGE apparent age, body proportions, hair and clothing to the target variant; do not copy the reference's age or pose. "
                        if previous
                        else ""
                    )
                    + f"This person's identity: {char['immutable_identity']} "
                    f"Hair: {variant['hair']} Clothing: {variant['costume']} "
                    f"Persistent appearance: {variant.get('persistent_visual_markers', '')} "
                    + ("A clean full-color canonical character reference on a pure solid WHITE background, with no room, scenery, furniture, floor horizon or held props. "
                       if dense(self.config) else "A clean full-color canonical character reference portrait on a plain neutral background. ")
                    + f"Show exactly ONE person, in ONE neutral three-quarter view {framing}, in a natural pose appropriate to their body and mobility. "
                    "Relaxed empty hands; no eating, held food, temporary story action or scene reenactment. "
                    "The face, hairstyle and outfit are clearly visible at useful scale. Single image, no turnaround, no duplicate views, "
                    "no panels, no text, no labels, no captions, no watermark. "
                    + "\nRendering: "
                    + rendering
                )
                result = await self.asset(
                    key,
                    prompt,
                    previous[:1],
                    {
                        "character": char,
                        "variant": variant,
                        "identity_anchor": identity_anchor(char, variant),
                    },
                    "character_reference",
                    self.config.get("character_reference", {}).get("width", 1024),
                    self.config.get("character_reference", {}).get("height", 1024),
                )
                if result is None:
                    continue
                previous.append(result)
        return True

    async def storyboard(self, max_shots=None):
        units = source_units(self.source)
        self.persist("STORYBOARDING")
        for index, batch in enumerate(batches(units, self.config), 1):
            if max_shots is not None and len(self.shots()) >= max_shots:
                break
            batch_id = str(index)
            if batch_id in self.state["boards"]:
                continue
            prior = self.shots()[-2:]
            data = {
                "language": self.config["language"],
                "bible": self.state["bible"],
                "source_units": batch,
                "previous_shots": prior,
                "continuity_state": memory_after(self.shots()),
                "target_seconds_per_shot": self.config["target_seconds_per_shot"],
                "narration_rate": self.config["narration_rate"],
            }
            if dense(self.config):
                data["unit_visual_guidance"] = unit_guidance(batch, self.config)
            novel = pinned(self.project, self.config)
            if novel:
                data["novel_boundary_context"] = boundary_context(novel, batch)
            if self.config.get("source_audio_policy") == "audio_script_3part_v1":
                data["audio_script_segments"] = self.config["source_segments"]
                data["framing_guidance"] = "Illustrate source-grounded stakes in the intro. For outro/CTA reuse an appropriate story aftermath image; do not invent new canonical events, extra characters or a presenter. All units retain full-script offsets."
            brief = self.config.get("intro_brief")
            requests = batch_requests(brief, units, batch) if brief else []
            if brief:
                data["intro_visual_requests"] = requests

            def check(value, batch=batch, requests=requests, brief=brief):
                validate_board(value["shots"], batch, self.state["bible"])
                if dense(self.config):
                    check_dense(value["shots"])
                if visual_beats(self.config):
                    anchor_shots(value["shots"], batch, self.config)
                if brief:
                    check_requests(value["shots"], requests, batch)

            role = "storyboard_dense_directed" if brief else "storyboard_dense"
            if visual_beats(self.config):
                role = "storyboard_visual_directed" if brief else "storyboard_visual"
            value, call = await self.chat(
                role if dense(self.config) else ("storyboard_directed" if brief else "storyboard"),
                data,
                checker=check,
            )
            self.state["boards"][batch_id] = value["shots"]
            save(
                self.project.root / f"storyboards/batch_{int(batch_id):04d}.json",
                {"board": value, "call": call},
            )
            self.persist()
        self.state["storyboard_complete"] = bool(self.shots()) and self.shots()[-1]["source_end"] == len(units)
        self.persist("STORYBOARD_PARTIAL" if not self.state["storyboard_complete"] else None)

    def required_variants(self, max_shots=None):
        required = {(r["character_id"], r["variant_id"]) for s in self.shots()[:max_shots]
                    for r in s["character_refs"]}
        # Explicit anchors supply identity in new projects. Legacy projects keep
        # their list-order root; required-root expansion must match characters().
        from .anchor_identity import enabled as anchored

        for char in self.state["bible"]["characters"]:
            if char["variants"] and any(key[0] == char["id"] for key in required):
                root = char["anchor_variant_id"] if anchored(self.config) else char["variants"][0]["id"]
                required.add((char["id"], root))
        return required

    def shots(self):
        return [shot for key in sorted(self.state["boards"], key=int) for shot in self.state["boards"][key]]

    async def render_group(self, specs):
        if not specs:
            return
        if any(spec[3].get("shot", {}).get("draw_prompt") for spec in specs):
            for spec in specs:
                key, prompt, _, visual, *_ = spec
                if visual.get("shot", {}).get("draw_prompt"):
                    self.prepared_prompts[key] = ({"prompt": prompt}, visual["shot"]["prompt_author_call"])
                    await self.asset(*spec)
                else:
                    await self.render_group([spec])
            return
        cache = self.state.setdefault("prompt_cache", {})
        todo, unique = [], []
        for spec in specs:
            key, prompt, references, visual, purpose, width, height = spec
            entry = self.state["assets"].get(key, {})
            if selected_index(entry) is not None or any(
                "metadata" in a or a.get("generation_started") for a in entry.get("attempts", [])
            ):
                continue
            packed, layout = reference_pack(self.project.root, references, self.config.get("conditioning_policy"))
            prompt_images, prompt_layout = prompt_references(self.project.root, packed, layout)
            indices = []
            for path in prompt_images:
                if path not in unique:
                    unique.append(path)
                indices.append(unique.index(path) + 1)
            data = {
                "asset_id": key,
                "full_prompt": prompt,
                "target_visual": visual,
                "purpose": purpose,
                "reference_image_indices": indices,
                "reference_layout": layout,
                "prompt_reference_layout": prompt_layout,
                "reference_count": len(packed),
                "visual_reference_count": len(references),
                "visible_named_character_count": len(visual["shot"]["character_refs"]),
                "generator_reference_conditioning": bool(packed),
                "image_spec": {"width": width, "height": height},
            }
            stable_data = {k: v for k, v in data.items() if k != "reference_image_indices"}
            fingerprint = digest(
                dumps(
                    {
                        "data": stable_data,
                        "config": self.state["config_sha256"],
                        "images": [r["metadata"]["sha256"] for r in references],
                        "prompt_detail_policy": PROMPT_POLICY,
                    }
                )
            )
            saved = cache.get(key)
            if saved and saved["fingerprint"] == fingerprint:
                self.prepared_prompts[key] = ({"prompt": saved["prompt"]}, saved["call"])
            else:
                todo.append((data, fingerprint))
        if len(todo) > 1:
            if len(unique) > 5:
                # Split transport work; never reject a scene or omit an actor.
                self.state.setdefault("prompt_batch_splits", []).append({
                    "asset_ids": [data["asset_id"] for data, _ in todo],
                    "reason": "text_reference_transport", "packed_images": len(unique)})
                self.persist()
                for spec in specs:
                    await self.asset(*spec)
                return
            expected = {data["asset_id"] for data, _ in todo}

            def check(value):
                ids = [p["asset_id"] for p in value["prompts"]]
                if len(ids) != len(expected) or set(ids) != expected:
                    raise EngineError(
                        "MODEL_SCHEMA", "Batch prompt IDs must match every requested asset exactly once"
                    )
                if visual_beats(self.config):
                    for row in value["prompts"]:
                        finalize(row["prompt"], allow_text=semantic(self.config))

            try:
                value, call = await self.chat(
                    "prompt_compose_visual_batch" if visual_beats(self.config) else "prompt_compose_dense_batch" if dense(self.config) else "prompt_compose_batch",
                    {
                        "shots": [data for data, _ in todo],
                        "prompt_detail_policy": PROMPT_POLICY,
                        "prompt_contract": "moss_sentence_ref_v2" if dense(self.config) else "moss_ref_shot_v2",
                    },
                    images=unique,
                    checker=check,
                )
            except EngineError as error:
                if error.code not in {"MODEL_SCHEMA", "MODEL_OUTPUT"}:
                    raise
                # Isolate a bad batch transport response into bounded per-asset
                # text tasks. Nothing has been sent to the image generator yet.
                self.state.setdefault("prompt_batch_errors", []).append({
                    "asset_ids": sorted(expected), "code": error.code, "message": str(error)[:700]})
                self.persist()
                for spec in specs:
                    await self.asset(*spec)
                return
            by_id = {p["asset_id"]: p["prompt"] for p in value["prompts"]}
            for data, fingerprint in todo:
                key = data["asset_id"]
                cache[key] = {"fingerprint": fingerprint, "prompt": by_id[key], "call": call}
                self.prepared_prompts[key] = ({"prompt": by_id[key]}, call)
            self.persist()
        for spec in specs:
            await self.asset(*spec)

    async def render(self, max_shots=None, start_shot=1, final=True, *, prepared_shots=None, prepared_keys=None, prepared_plan=None):
        self.persist("RENDERING_SCENES")
        units = source_units(self.source)
        bible = self.state["bible"]
        shots = self.shots() if prepared_shots is None else prepared_shots
        render_plan = self.state.get("scene_plan") if prepared_plan is None else prepared_plan
        if prepared_keys is not None and len(prepared_keys) != len(shots):
            raise EngineError("CORRUPT", "Prepared image keys differ from the validated shot count")
        memory = {}
        group, group_refs = [], set()
        batch_size = self.config.get("prompt_batch_size", 1)
        window = []

        async def flush_window():
            clusters = {}
            for spec in window:
                signature = tuple(sorted((r["metadata"]["sha256"], r.get("conditioning_framing", "")) for r in spec[2]))
                clusters.setdefault(signature, []).append(spec)
            for specs in clusters.values():
                for offset in range(0, len(specs), batch_size):
                    await self.render_group(specs[offset:offset + batch_size])
            window.clear()

        for n, shot in enumerate(shots, 1):
            if shot.get("draw_prompt") and render_plan:
                from .pipeline import scene_for, state_before_shot

                scene = scene_for(render_plan, shot["source_start"])
                shot = {**shot, "scene_state": state_before_shot(scene, shot.get("depicted_source_unit", shot["source_start"]))}
            if max_shots is not None and n > max_shots:
                await flush_window()
                await self.render_group(group)
                self.persist("BATCH_COMPLETE")
                return
            key = prepared_keys[n - 1] if prepared_keys is not None else f"shot_{n:05d}"
            apply_shot(memory, shot, n)
            if self.reusable_asset(key):
                continue
            if n < start_shot:
                continue
            references, cast = [], []
            for ref in shot["character_refs"]:
                char, variant = self.entity(ref["character_id"], ref["variant_id"])
                char_entry = self.state["assets"].get(f"character_{char['id']}_{variant['id']}", {})
                index = selected_index(char_entry)
                use_reference = index is not None and (not visual_beats(self.config) or face_reference(ref))
                if use_reference:
                    references.append({**char_entry["attempts"][index], "conditioning_framing": ref.get("framing_part", "full_body")})
                cast.append(
                    {
                        "reference_number": len(references) if use_reference else None,
                        "identity_anchor": identity_anchor(char, variant),
                        "character": {k: char[k] for k in ("id", "name", "immutable_identity")},
                        "active_variant": variant,
                        "pose": ref["pose"],
                        "expression": ref["expression"],
                        **{k: ref[k] for k in ("framing_part", "face_visible_in_shot", "gaze_direction", "hand_interaction") if k in ref},
                    }
                )
            location = next(p for p in bible["locations"] if p["id"] == shot["location_id"])
            props = [p for p in bible["props"] if p["id"] in shot["prop_ids"]]
            source = self.source[
                units[shot["source_start"] - 1]["start"] : units[shot["source_end"] - 1]["end"]
            ]
            details = {
                "art_direction": bible["art_direction"],
                "locked_cast_and_reference_order": cast,
                "location": location,
                "props": props,
                "shot": shot,
                "previous_shot": shots[n - 2] if n > 1 else None,
                "continuity_state": state_for_shot(memory, shot),
            }
            # Image models receive prose, not JSON/bible pages to reproduce as printed text or sheets.
            active = details["continuity_state"].get("entities", {})
            state_text = " ".join(f"{key}: {value['state']}." for key, value in active.items())
            prompt = (
                f"The environment fills the entire frame edge to edge: {location['visual_description']} {shot['environment_details']} "
                f"Lighting: {shot['lighting']}. The frozen story moment: {shot['action']} Current visible state: {state_text} "
                f"Camera and composition: {shot['camera']}. "
                "A single full-color horizontal cinematic story illustration, one uninterrupted scene. "
            )
            prompt += (
                f"There are {len(cast)} identifiable main characters, each appearing only once. "
                if cast
                else "An environment or object detail shot. "
            )
            prompt += "Character appearances follow the mapped identities; the scene's environment, poses and expressions are newly staged. "
            for person in cast:
                variant = person["active_variant"]
                prompt += (
                    f"{person['character']['name']} appears ONCE. "
                    f"Visible parts only ({person.get('framing_part', 'camera-dependent')}): preserve the relevant features of {person['character']['immutable_identity']}. "
                    f"Apparent age: {variant['age_appearance']}. Hair: {variant['hair']} "
                    f"Their outfit: {variant['costume']} Persistent appearance: {variant.get('persistent_visual_markers', '')} "
                    f"Their pose in THIS scene: {person['pose']}. Their expression: {person['expression']}. "
                    f"Gaze: {person.get('gaze_direction', 'follow the scene')}. Hand contact: {person.get('hand_interaction', 'only visible actions')}. "
                )
            if props:
                prompt += (
                    "Relevant physical objects: " + " ".join(p["visual_description"] for p in props) + " "
                )
            prompt += (
                f"Continuity of this scene: {shot['continuity_notes']} "
                f"Surface treatment: {shot.get('textless_surface_strategy', 'blank or wordless decoration')}. "
                "Fill the entire canvas with this ONE continuous scene; each actor appears once."
            )
            prompt += "\nRendering: " + style_prompt(self.config) + bible["art_direction"]
            if shot.get("draw_prompt"):
                from .pipeline import drawing_prompt

                prompt = drawing_prompt(shot, cast, location, props, bible, self.config)
            # Keep true narration separate from model-facing staging and separate video subtitle layers.
            spec = (
                key,
                prompt,
                references,
                {"source_passage": source, **details},
                "scene",
                self.config["width"],
                self.config["height"],
            )
            paths = {r["path"] for r in references}
            if visual_beats(self.config):
                window.append(spec)
                if len(window) >= 24:
                    await flush_window()
                continue
            if group and (len(group) >= batch_size or len(group_refs | paths) > 4):
                await self.render_group(group)
                group, group_refs = [], set()
            group.append(spec)
            group_refs.update(paths)
        await flush_window()
        await self.render_group(group)
        if not final:
            self.persist("PIPELINING")
            return
        generated = sum(
            selected_index(self.state["assets"].get(f"shot_{n:05d}", {})) is not None
            for n in range(1, len(shots) + 1)
        )
        required = self.required_variants() if visual_beats(self.config) else {
            (c["id"], v["id"]) for c in bible["characters"] for v in c["variants"]}
        characters_complete = all(
            selected_index(self.state["assets"].get(f"character_{c}_{v}", {})) is not None for c, v in required
        )
        self.persist(
            "COMPLETED_UNREVIEWED"
            if generated == len(shots) and characters_complete and self.state.get("storyboard_complete", True)
            else "BATCH_COMPLETE" if not self.state.get("storyboard_complete", True)
            else "COMPLETED_WITH_MISSING_IMAGES"
        )

    async def run(self, max_shots=None, plan_only=False, network_retries=None, upgrade_workflow=False,
                  pipeline_workers=None, text_model_profile=None):
        with project_lock(self.project.root):
            self.config, self.source, self.state = self.project.read()
            reconcile_attempts(self.project.root)
            self.state.pop("last_error", None)
            self.state.pop("pipeline_error", None)
            if text_model_profile is not None:
                self.state["text_model_profile_override"] = validate_profile(text_model_profile)
                self.project.write(self.state)
            if upgrade_workflow:
                from .pipeline import DEFAULT_WORKERS, POLICY

                self.state.setdefault("workflow_upgrade", {"policy": POLICY, "workers": DEFAULT_WORKERS})
                self.project.write(self.state)
            if pipeline_workers is not None:
                if type(pipeline_workers) is not int or pipeline_workers < 1:
                    raise EngineError("INPUT", "Pipeline worker count must be a positive integer")
                if not pipelined(self.config, self.state):
                    raise EngineError("INPUT", "Legacy projects need --upgrade-workflow to use independent text workers")
                self.state["pipeline_workers_override"] = pipeline_workers
                self.project.write(self.state)
            if network_retries is not None:
                if type(network_retries) is not int or not 0 <= network_retries <= 10:
                    raise EngineError("INPUT", "Network retry count must be from 0 to 10")
                self.state["text_network_retry_override"] = network_retries
                self.project.write(self.state)
            if visual_beats(self.config):
                self.state["active_scene_limit"] = max_shots
            if getattr(self, "honor_pause", False) and self.cancelled():
                raise EngineError("PAUSED", "Pause requested before starting supervised work")
            (self.project.root / "STOP").unlink(missing_ok=True)
            try:
                backend = self.config.get("image_backend", {})
                if (
                    backend.get("model") != MODEL_ALIAS
                    or backend.get("model_id") != MODEL_ID
                    or backend.get("reference_conditioning") is not True
                ):
                    raise EngineError(
                        "LEGACY_BACKEND",
                        "This project pins another backend. Start a separate MOSS project; old images/config remain available for status/export.",
                    )
                capabilities = await self.images.capabilities() if not plan_only else {}
                self.image_capabilities = capabilities
                detail = capabilities.get("model_details", {}).get(MODEL_ALIAS, {})
                if not plan_only and (
                    MODEL_ALIAS not in capabilities.get("available_models", [])
                    or detail.get("model_id") != MODEL_ID
                    or not detail.get("reference_support")
                    or detail.get("max_reference_images") != 2
                    or detail.get("steps") != 4
                    or detail.get("image_strength") != 1
                    or not capabilities.get("reference_import")
                    or (dense(self.config) and (
                        detail.get("reference_mode") != "semantic_whole_image"
                        or detail.get("cfg") != 1 or detail.get("sampler") != "res_multistep"
                        or detail.get("scheduler") != "simple"
                    ))
                ):
                    raise EngineError(
                        "MOSS_UNAVAILABLE",
                        "The Image MCP must provide MOSS Anime Turbo AIO (4 steps, image strength 1) with reference import; no fallback is allowed.",
                    )
                await self.bible()
                if pipelined(self.config, self.state) and (max_shots is None or semantic(self.config)):
                    from .pipeline import run_pipeline

                    await run_pipeline(self, max_shots=max_shots, plan_only=plan_only)
                    return self.state
                if visual_beats(self.config):
                    await self.storyboard(max_shots)
                    if not plan_only:
                        await self.characters(self.required_variants(max_shots))
                else:
                    if not plan_only and not await self.characters():
                        return self.state
                    await self.storyboard()
                if plan_only:
                    self.persist("PLANNED")
                else:
                    await self.render(max_shots)
            except BaseException as error:
                self.state["last_error"] = {
                    "code": getattr(error, "code", type(error).__name__),
                    "message": str(error)[:1500],
                    "details": getattr(error, "details", None),
                }
                self.state.setdefault("error_history", []).append(self.state["last_error"])
                phase = "PAUSED" if getattr(error, "code", "") == "PAUSED" else "INTERRUPTED"
                self.persist(phase, force_export=True)
                raise
            return self.state

    def export(self):
        root = self.project.root
        bible = self.state.get("bible")
        units = source_units(self.source)
        shots = self.shots()
        counts = {u["id"]: 0 for u in units}
        for shot in shots:
            for identifier in range(shot["source_start"], shot["source_end"] + 1):
                counts[identifier] += 1
        audio = None
        if (root / "audio_timing.json").is_file():
            audio = validate_timing(load(root / "audio_timing.json"), units, self.config["source_sha256"])
        clips = timeline(units, shots, self.config["narration_rate"], audio, semantic=semantic(self.config))
        ranges = {n: [] for n in range(1, len(shots) + 1)}
        for clip in clips:
            ranges[clip["shot"]].append(
                {"start_seconds": clip["start_seconds"], "end_seconds": clip["end_seconds"]}
            )
        frames = []
        for n, shot in enumerate(shots, 1):
            entry = self.state["assets"].get(f"shot_{n:05d}", {})
            index = selected_index(entry)
            approved = entry.get("approved") if index is not None else None
            asset = entry.get("attempts", [])[index] if index is not None else None
            span = units[shot["source_start"] - 1 : shot["source_end"]]
            duration = sum(r["end_seconds"] - r["start_seconds"] for r in ranges[n])
            start = ranges[n][0]["start_seconds"] if ranges[n] else None
            frames.append(
                {
                    "shot": n,
                    "status": "APPROVED"
                    if approved is not None
                    else "GENERATED_UNREVIEWED"
                    if asset
                    else "MISSING"
                    if entry.get("local_image_missing") or any(a.get("generation_started") or a.get("preparation_error") for a in entry.get("attempts", []))
                    else "PENDING",
                    "status_reason": "local_file_missing" if entry.get("local_image_missing") else
                    "generation_sent_result_unavailable" if not asset and any(a.get("generation_started") for a in entry.get("attempts", [])) else
                    "preparation_failed_before_generation" if not asset and any(a.get("preparation_error") for a in entry.get("attempts", [])) else
                    "not_requested_in_sample" if not asset and self.state.get("active_scene_limit") is not None and n > self.state["active_scene_limit"] else
                    "not_started" if not asset else "generated_without_image_review",
                    "ai_review_requested": False,
                    "image": asset["path"] if asset else None,
                    "sha256": asset["metadata"]["sha256"] if asset else None,
                    "source_start": shot["source_start"],
                    "source_end": shot["source_end"],
                    "source_character_start": span[0]["start"],
                    "source_character_end": span[-1]["end"],
                    "narration": self.source[span[0]["start"] : span[-1]["end"]],
                    "start_seconds_estimate": round(start, 3) if start is not None and not audio else None,
                    "duration_seconds_estimate": round(duration, 3) if not audio else None,
                    "start_seconds": start,
                    "duration_seconds": duration,
                    "duration_weight": shot.get("duration_weight", 1),
                    "time_ranges": ranges[n],
                    "shot_role": shot.get("shot_role"),
                    "visual_focus": shot.get("visual_focus"),
                    "idea_index": shot.get("idea_index"),
                    "idea_summary": shot.get("idea_summary"),
                    "idea_char_start": shot.get("idea_char_start"),
                    "idea_char_end": shot.get("idea_char_end"),
                    "idea_source_quote": shot.get("idea_source_quote"),
                    "idea_source_character_start": span[0]["start"] + shot["idea_char_start"] if "idea_char_start" in shot else None,
                    "idea_source_character_end": span[0]["start"] + shot["idea_char_end"] if "idea_char_end" in shot else None,
                    "textless_surface_strategy": shot.get("textless_surface_strategy"),
                    **({k: shot[k] for k in ("representation", "grouping_reason", "performance_direction", "text_elements", "depicted_source_unit", "draw_prompt")}
                       if semantic(self.config) else {}),
                    **({k: shot[k] for k in ("drawing_prompt_policy", "prompt_format", "layout_items")}
                       if moss_prompts(self.config) else {}),
                    **({k: shot[k] for k in ("scene_prompt_policy", "scene_subject", "anonymous_visible_count")}
                       if "scene_prompt_policy" in shot else {}),
                    **({"reference_composition_policy": shot["reference_composition_policy"]}
                       if "reference_composition_policy" in shot else {}),
                    "directing_request_ids": shot.get("directing_request_ids", []),
                    **({"opening_cut_ids": shot["opening_cut_ids"], "conditioning_focus": shot["conditioning_focus"]}
                       if "opening_cut_ids" in shot else {}),
                    **({k: shot[k] for k in ("screen_moment_ids", "frozen_instant_en", "viewer_takeaway_en",
                                            "hold_rationale", "editing_cue")}
                       if "screen_moment_ids" in shot else {}),
                    **({"screen_anchor_character_start": units[shot["depicted_source_unit"] - 1]["start"],
                        "screen_duration_weight": shot.get("duration_weight", 1)}
                       if "screen_moment_ids" in shot else {}),
                    "cut_reason": shot.get("cut_reason"),
                    "timeline_id": timeline_of(shot),
                    "scene_id": shot.get("scene_id"),
                    "location_id": shot["location_id"],
                    "character_refs": shot["character_refs"],
                    "candidates": entry.get("attempts", []),
                }
            )
        available = {}
        if not visual_beats(self.config):
            # Historical exports allowed a same-scene future frame as fallback.
            # Keep their contract; v2 never pulls a future image before its cue.
            for frame in frames:
                if frame["image"]:
                    available.setdefault((frame["timeline_id"], frame["scene_id"], frame["location_id"]), frame["image"])
        for clip in clips:
            frame = frames[clip["shot"] - 1]
            scene_key = (frame["timeline_id"], frame["scene_id"], frame["location_id"])
            if frame["image"]:
                available[scene_key] = frame["image"]
            clip.update(
                image=frame["image"],
                # A previous frame in the same location can still depict another
                # speaker, discovery or injury. V3 must expose the gap rather
                # than suggest that unrelated illustration for this source cue.
                fallback_image=available.get(scene_key) if not frame["image"] and not pipelined(self.config, self.state) else None,
                status=frame["status"],
                narration_repeated=False,
                image_path=frame["image"],
                shot_role=frame["shot_role"],
                framing_parts=[r.get("framing_part") for r in frame["character_refs"]],
                idea_index=frame["idea_index"],
                idea_char_start=frame["idea_char_start"],
                idea_char_end=frame["idea_char_end"],
                directing_request_ids=frame["directing_request_ids"],
            )
        result = {
            "phase": self.state["phase"],
            "scene_contract_policy": self.config.get("scene_contract_policy", "legacy"),
            "scene_plan_review": self.state.get("scene_plan_review"),
            "plan_resolutions": [{k: row[k] for k in ("batch_id", "round", "status", "input_plan_sha256", "output_plan_sha256") if k in row}
                                 for row in self.state.get("plan_resolutions", [])],
            "pipeline_progress": self.state.get("pipeline_progress"),
            "pipeline_error": interruption(self.state),
            "source_task_policy": "scene_bounded_v2" if self.config.get("scene_contract_policy") == "source_resolved_v1" else None,
            "image_policy": SINGLE_PASS_POLICY,
            "shot_policy": self.config.get("shot_policy", "legacy"),
            "drawing_prompt_policy": self.config.get("drawing_prompt_policy", "legacy"),
            "reference_composition_policy": self.config.get("reference_composition_policy", "legacy"),
            "visual_design_policy": self.config.get("visual_design_policy", "legacy"),
            "visual_design_progress": self.state.get("visual_design_progress"),
            "canonical_prompt_policy": self.config.get("canonical_prompt_policy", "legacy"),
            "scene_prompt_policy": self.config.get("scene_prompt_policy", "legacy"),
            "planning_context_policy": self.config.get("planning_context_policy", "legacy"),
            "visual_beat_policy": self.config.get("visual_beat_policy"),
            "storyboard_complete": self.state.get("storyboard_complete", bool(shots) and all(counts.values())),
            "source_units_planned": sum(bool(v) for v in counts.values()),
            "source_units_total": len(units),
            "novel_source": self.config.get("novel_source"),
            "character_reference": self.config.get("character_reference"),
            "style": self.config["style"],
            "image_backend": self.config.get("image_backend"),
            "generation_model": self.config.get("image_backend", {}).get("model"),
            "generation_model_id": self.config.get("image_backend", {}).get("model_id"),
            "reference_conditioning": self.config.get("image_backend", {}).get("reference_conditioning"),
            "visual_profile": self.config.get("visual_profile"),
            "color": True,
            "width": self.config["width"],
            "height": self.config["height"],
            "source_sha256": self.config["source_sha256"],
            "bible_sha256": digest(dumps(bible)) if bible else None,
            "format_version": 2,
            "timing_policy": "audio_cues_source_aligned" if audio else "estimate_only_not_audio_aligned",
            "timing_precision": audio.get("alignment_precision", "provided_source_unit_intervals")
            if audio
            else "word_rate_estimate",
            "video_rendered": False,
            "narration_mapping": "Source excerpts locate shots; overlapping excerpts do not repeat the spoken narration.",
            "idea_timing_precision": "source_anchors_then_within_sentence_weights" if cinematic.enabled(self.config) else "semantic_group_duration_weights" if semantic(self.config) else "70_percent_phrase_word_ratio_30_percent_directing_weight" if visual_beats(self.config) else "directing_weights",
            "idea_timing_note": "Different source moments start at their sentence windows; same-sentence views share their window by weight. No speech recognition or forced alignment." if cinematic.enabled(self.config) else "One image may hold across compatible sentences; multiple views divide the whole group window once. No speech recognition or forced alignment." if semantic(self.config) else "Sub-sentence cuts are interpolated, not speech recognition or forced alignment. Short intervals stay within their source cue; no artificial 1.2-second extension.",
            "shots_planned": len(frames),
            "shots_approved": sum(f["status"] == "APPROVED" for f in frames),
            "shots_generated": sum(f["image"] is not None for f in frames),
            "shots_unreviewed": sum(f["status"] == "GENERATED_UNREVIEWED" for f in frames),
            "shots_missing": sum(f["status"] == "MISSING" for f in frames),
            "shots_pending": sum(f["status"] == "PENDING" for f in frames),
            "all_source_units_planned": bool(shots) and all(counts.values()),
            "characters_first": True,
            "frames": frames,
            "clips": clips,
            "audio_duration_seconds": audio["duration_seconds"] if audio else None,
            "active_scene_limit": self.state.get("active_scene_limit"),
            "character_variants_missing": 0,
        }
        all_variants = {(c["id"], v["id"]) for c in (bible or {}).get("characters", []) for v in c["variants"]}
        required = self.required_variants(self.state.get("active_scene_limit")) if bible and visual_beats(self.config) else all_variants
        result["character_variants_missing"] = sum(
            selected_index(self.state["assets"].get(f"character_{c}_{v}", {})) is None for c, v in required)
        result["character_variants_not_requested"] = len(all_variants - required)
        result["required_character_variants"] = [dict(character_id=c, variant_id=v) for c, v in sorted(required)]
        result["delivery"] = readiness(result)
        from .cinematic import delivery as screen_delivery

        result["screen_coverage"] = screen_delivery(frames, self.config, audio_aligned=bool(audio))
        result["screen_coverage"]["plan_readback"] = self.state.get("scene_plan_review", {}).get("screen_readback")
        from .partition_plan import review_history

        result["scene_plan_reviews"] = review_history(self)
        result["screen_coverage"]["plan_readbacks"] = [
            {k: row[k] for k in ("partition_id", "source_start", "source_end", "screen_readback")}
            for row in result["scene_plan_reviews"]]
        result["screen_coverage"]["plan_readback_scope"] = "last_partition_only" if result["scene_plan_reviews"] else "whole_plan"
        atomic_write(root / "output/screen_coverage_report.json", dumps(result["screen_coverage"]))
        atomic_write(root / "output/video_manifest.json", dumps(result))
        if bible:
            atomic_write(root / "output/character_bible.json", dumps(bible))
            novel = pinned(self.project, self.config)
            if novel:
                atomic_write(root / "output/source_character_profile.json", dumps(novel))
            atomic_write(
                root / "output/character_manifest.json",
                dumps(
                    {
                        "bible_sha256": result["bible_sha256"],
                        "image_policy": SINGLE_PASS_POLICY,
                        "characters": {
                            key: value
                            for key, value in self.state["assets"].items()
                            if key.startswith("character_")
                        },
                    }
                ),
            )
        from .model_routing import TIERED_PROFILE, TIERED_RETRY_POLICY, request_settings

        runtime = self.effective_runtime()
        if runtime_profile(self.config, self.state) == TIERED_PROFILE and "network_retry_override" not in runtime:
            retry_policy = dict(TIERED_RETRY_POLICY)
        else:
            provider = request_settings(runtime, "bible").get("provider", {})
            retry_policy = {key: provider.get(key) for key in ("request_max_retries", "stream_max_retries")}
        usage = {**usage_report(root, self.state["assets"]), "image_policy": SINGLE_PASS_POLICY,
                 "current_process": {"wall_seconds": round(time.monotonic() - self._process_started, 3),
                                     "checkpoint_io": self.project.io_metrics,
                                     "prior_exports": self._export_count,
                                     "prior_export_seconds": round(self._export_seconds, 3)},
                 "text_network_retry_policy": retry_policy,
                 "http_retry_count_note": "Codex may retry inside a logical dispatch; exact wire attempts require separate instrumentation."}
        atomic_write(root / "output/usage_report.json", dumps(usage))
        atomic_write(
            root / "output/continuity_ledger.json",
            dumps(
                {
                    "source_sha256": self.config["source_sha256"],
                    "authored_by": "storyboard_ai",
                    "visual_inspection": False,
                    "timelines": memory_after(shots),
                }
            ),
        )
        canonical_keys = [f"character_{c}_{v}" for c, v in sorted(required)]
        all_keys = canonical_keys + [f"shot_{n:05d}" for n in range(1, len(shots) + 1)]
        outstanding = sum(
            not any(
                a.get("generation_started") or "metadata" in a
                for a in self.state["assets"].get(k, {}).get("attempts", [])
            )
            for k in all_keys
        )
        samples = [
            a["metadata"]["total_seconds"]
            for e in self.state["assets"].values()
            for a in e["attempts"]
            if "metadata" in a and isinstance(a["metadata"].get("total_seconds"), (int, float))
        ]
        atomic_write(
            root / "output/production_estimate.json",
            dumps(
                {
                    "planned_character_images": len(canonical_keys),
                    "planned_scene_images": len(shots),
                    "planned_total_images": len(all_keys),
                    "remaining_new_generations": outstanding,
                    "remaining_prompt_calls_nominal": outstanding,
                    "format_recovery_limit_per_text_task": 2,
                    "network_or_timeout_retries": None if any(retry_policy.values()) else 0,
                    "text_network_retry_policy": retry_policy,
                    "remaining_wall_seconds_from_mixed_samples_legacy": sum(samples) / len(samples) * outstanding
                    if samples
                    else None,
                    "estimate_note": "Not a quota or quality gate. GPU estimate needs measured samples; LLM latency/token cost is not inferred.",
                    "storyboard_complete": result["all_source_units_planned"],
                    "unplanned_remainder_estimate": None if not result["all_source_units_planned"] else 0,
                    "observed_latency": measurements(self.state["assets"]),
                }
            ),
        )
        stream = io.StringIO()
        writer = csv.writer(stream)
        columns = (
            "clip",
            "shot",
            "status",
            "image",
            "fallback_image",
            "start_seconds",
            "end_seconds",
            "duration_seconds",
            "kind",
        )
        writer.writerow([*columns, "shot_role", "framing_parts", "idea_index", "idea_char_start", "idea_char_end", "directing_request_ids", "source_units", "source_excerpt_reference_only"])
        for clip in clips:
            writer.writerow(
                [
                    *[clip[k] for k in columns],
                    clip["shot_role"], ",".join(p or "" for p in clip["framing_parts"]), clip["idea_index"],
                    clip["idea_char_start"], clip["idea_char_end"], ",".join(clip["directing_request_ids"]),
                    ",".join(map(str, clip["source_units"])),
                    " ".join(units[i - 1]["text"] for i in clip["source_units"]),
                ]
            )
        atomic_write(root / "output/timeline.csv", stream.getvalue())
        cards = []
        for frame in frames:
            image = (
                f'<img loading="lazy" src="../{html.escape(frame["image"], quote=True)}">'
                if frame["image"]
                else ""
            )
            cards.append(
                f"<article><h2>#{frame['shot']} · {frame['status']}</h2>{image}<p>{html.escape(frame['status_reason'])}</p><p>{html.escape(frame['narration'])}</p></article>"
            )
        character_cards = []
        if bible:
            for char in bible["characters"]:
                for variant in char["variants"]:
                    entry = self.state["assets"].get(f"character_{char['id']}_{variant['id']}", {})
                    index = selected_index(entry)
                    approved = entry.get("approved") if index is not None else None
                    attempts = entry.get("attempts", [])
                    candidate = attempts[index] if index is not None else attempts[-1] if attempts else None
                    picture = (
                        f'<img loading="lazy" src="../{html.escape(candidate["path"], quote=True)}">'
                        if candidate and candidate.get("metadata") and not entry.get("local_image_missing")
                        else ""
                    )
                    status = (
                        "APPROVED (historical review)"
                        if approved is not None
                        else "GENERATED_UNREVIEWED"
                        if index is not None
                        else "NOT_REQUESTED_IN_SAMPLE · Chưa cần dùng trong lượt mẫu"
                        if (char["id"], variant["id"]) not in required
                        else "LOCAL_FILE_MISSING · Thiếu tệp PNG đã tạo"
                        if entry.get("local_image_missing")
                        else "MISSING · Đã gửi tạo ảnh, chưa có kết quả dùng được"
                        if any(a.get("generation_started") for a in attempts)
                        else "PREPARATION_FAILED · Lỗi chuẩn bị prompt hoặc tham chiếu"
                        if any(a.get("preparation_error") for a in attempts)
                        else "PENDING · Chưa bắt đầu tạo ảnh"
                    )
                    character_cards.append(
                        f"<article><h2>{html.escape(char['name'])} · {html.escape(variant['label'])}</h2><p>{status}</p>{picture}</article>"
                    )
        atomic_write(
            root / "output/gallery.html",
            '<!doctype html><meta charset="utf-8"><title>Story illustrations</title><style>body{background:#15171b;color:#eee;font:16px system-ui;margin:24px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(360px,1fr));gap:20px}article{background:#252832;padding:16px}img{width:100%}p{white-space:pre-wrap}</style><h1>'
            + html.escape(self.state["phase"])
            + "</h1><h2>Nhân vật / Characters</h2><main>"
            + "".join(character_cards)
            + "</main><h2>Cảnh / Scenes</h2><main>"
            + "".join(cards)
            + "</main>",
        )
        if semantic(self.config):
            from .review_page import write_review

            write_review(root, frames, units, self.config, delivery=result)
