from __future__ import annotations

import time
from pathlib import Path

from .direction import Director
from .gemini_tts import generate_intro
from .intro import compile_hook, hook_source, resolve_visuals, retain_spoken_intro, visual_summary, write_hook
from .source import confined, read_project
from .timeline import create, export
from .tts import VieNeu
from .util import EngineError, atomic_write, digest, dumps, load_json, utc_now
from .worker import MediaClient


class Engine(Director):
    def __init__(self, root, remote=False, model=None):
        self.root = Path(root)
        self.config, self.inputs, self.state = read_project(root)
        self.media = MediaClient(root, remote)
        self.model = model
        self.timeout = self.config.get("model_timeout_seconds", 300)

    def save(self, status=None):
        if status:
            self.state["status"] = status
            self.state.setdefault("events", []).append({"status": status, "time": utc_now()})
        self.state["updated"] = utc_now()
        atomic_write(self.root / "state.json", dumps(self.state))

    def plan(self, technical=False):
        path = self.root / "plan.json"
        if path.exists():
            return load_json(path)
        chapters = []
        frames = self.inputs["frames"]
        v2 = self.config.get("directing_policy") == "audio_scene_cold_open_v2"
        for chapter in self.inputs["chapters"]:
            selected = [c for c in self.inputs["chunks"] if c["chapter"] == chapter["chapter"]]
            shots = [f for f in frames if f["start"] < chapter["end"] and f["end"] > chapter["start"]]
            cache = self.root / f"plans/chapter_{chapter['chapter']:03d}.json"
            if cache.exists():
                value = load_json(cache)
            elif technical:
                value = {
                    "chapter": chapter["chapter"],
                    "music_blocks": [
                        {
                            "first_chunk": selected[0]["id"],
                            "last_chunk": selected[-1]["id"],
                            "mood": "mystery",
                            "music_db": -30,
                        }
                    ],
                    "visual_cues": [
                        {"shot": f["shot"], "motion": "push_in", "effect": "none", "section_label": ""}
                        for f in shots
                    ],
                    "sound_cues": [],
                    "editorial_notes": "Engineering fixture, not AI dramatic direction",
                }
                if v2:
                    value["pause_cues"] = []
            else:

                def check(value, selected=selected, chapter=chapter, shots=shots):
                    ids = [c["id"] for c in selected]
                    covered = []
                    try:
                        for block in value["music_blocks"]:
                            a, b = ids.index(block["first_chunk"]), ids.index(block["last_chunk"])
                            covered.extend(ids[a : b + 1])
                    except ValueError as exc:
                        raise EngineError("MODEL_SCHEMA", "Music block references unknown chunk") from exc
                    if covered != ids or value["chapter"] != chapter["chapter"]:
                        raise EngineError(
                            "MODEL_SCHEMA", "Music blocks must cover chapter chunks once in order"
                        )
                    allowed = {f["shot"] for f in shots}
                    if any(v["shot"] not in allowed for v in value["visual_cues"]) or any(
                        c["chunk"] not in ids for c in value["sound_cues"]
                    ):
                        raise EngineError("MODEL_SCHEMA", "Cue references a different chapter/shot")
                    pauses = [c["chunk"] for c in value.get("pause_cues", [])]
                    if len(set(pauses)) != len(pauses) or any(c not in ids for c in pauses):
                        raise EngineError("MODEL_SCHEMA", "Pause cues need unique chunk IDs in this chapter")

                value, _ = self.chat(
                    "video_chapter_v2" if v2 else "video_chapter",
                    {
                        "chapter": chapter,
                        "chunks": selected,
                        "available_shots": shots,
                        "feedback": self.feedback(),
                    },
                    check,
                )
            atomic_write(cache, dumps(value))
            chapters.append(value)
        if self.config.get("intro_package_sha256"):
            hook = load_json(self.root / "intro_package.json")["hook"]
        elif technical:
            hook = {
                "intro_script": "Bản kiểm thử kỹ thuật. Chưa tạo lời dẫn Gemini.",
                "voice_direction": "Engineering fixture, not dramatic voice direction",
                "hook_focus": "Technical preview",
                "intro_beats": [
                    {
                        "shot": f["shot"],
                        "weight": 1,
                        "motion": "push_in",
                        "effect": "none",
                        "sfx": "none",
                        "rationale": "Engineering fixture",
                    }
                    for f in frames[:20]
                ],
                "content_notes": "Technical plan only; not editorial approval",
            }
        elif v2:
            source = (self.root / "source.txt").read_text(encoding="utf-8")
            supplied = hook_source(source, self.inputs["chapters"], self.inputs["chunks"], self.inputs.get("framing_chunks"))
            raw_hook, _ = self.chat(
                "video_hook_chunked",
                {
                    "chapters": self.inputs["chapters"],
                    "source_read": supplied,
                    "available_shots": frames,
                    "chapter_direction": chapters,
                    "feedback": self.feedback(),
                    "source_length": len(source),
                    "locked_intro_script": self.config.get("embedded_intro", {}).get("text"),
                },
                lambda value: compile_hook(
                    value, supplied["chunks"], len(source), {f["shot"] for f in frames}
                ),
            )
            hook, _ = compile_hook(raw_hook, supplied["chunks"], len(source), {f["shot"] for f in frames})
        else:

            def check_legacy_hook(value):
                allowed = {f["shot"] for f in frames}
                if not value["intro_beats"] or any(v["shot"] not in allowed for v in value["intro_beats"]):
                    raise EngineError("MODEL_SCHEMA", "Intro must use available scene shot IDs")

            hook, _ = self.chat(
                "video_hook",
                {
                    "chapters": self.inputs["chapters"],
                    "chapter_direction": chapters,
                    "opening": (self.root / "source.txt").read_text(encoding="utf-8")[:8000],
                    "available_shots": frames,
                    "feedback": self.feedback(),
                },
                check_legacy_hook,
            )
        retain_spoken_intro(hook, self.config.get("embedded_intro"))
        value = {
            "chapters": chapters,
            "hook": hook,
            "technical_fixture": technical,
            "source_sha256": self.config["source_sha256"],
        }
        atomic_write(path, dumps(value))
        write_hook(self.root, hook, self.config["source_sha256"])
        atomic_write(
            self.root / "output/intro_visual_status.json",
            dumps(visual_summary(self.root, hook, frames, self.config["source_sha256"])),
        )
        self.save("PLANNED_AWAITING_NARRATION")
        return value

    def feedback(self):
        path = self.root / "feedback.json"
        return load_json(path) if path.exists() else []

    async def narrate(self, max_chunks=None):
        selected = self.inputs["chunks"][:max_chunks] if max_chunks else self.inputs["chunks"]
        self.save("NARRATING")
        async with VieNeu(self.config["tts_url"]) as tts:
            for index, chunk in enumerate(selected, 1):
                saved = self.state["narration"].get(chunk["id"], {})
                identity = digest(
                    dumps(
                        {
                            "text": chunk["text"],
                            "voice": self.config["voice"],
                            "model": "VieNeu-TTS-v3-Turbo",
                            "speed": 1.1,
                            "pitch": 3,
                        }
                    )
                )
                ident = "sev_" + identity[:48]
                mp3, wav = f"audio/chunks/{ident}.mp3", f"audio/chunks/{ident}.wav"
                if saved.get("identity") and saved["identity"] != identity:
                    raise EngineError("AUDIO_CONFIG_CHANGED", "Voice/source changed; create a new production")
                if (
                    saved.get("mp3_sha256")
                    and confined(self.root, mp3).exists()
                    and digest(confined(self.root, mp3).read_bytes()) == saved["mp3_sha256"]
                ):
                    if (
                        saved.get("wav_sha256")
                        and confined(self.root, wav).exists()
                        and digest(confined(self.root, wav).read_bytes()) == saved["wav_sha256"]
                    ):
                        continue
                else:
                    was_dispatched = saved.get("dispatched", False)
                    saved.update(identity=identity, request_id=ident, dispatched=True, started=utc_now())
                    self.state["narration"][chunk["id"]] = saved
                    self.save()
                    start = time.monotonic()
                    receipt = await tts.generate(
                        chunk["text"], self.config["voice"], ident, self.root / mp3, was_dispatched
                    )
                    # Keep path/private server internals out of report/LLM context.
                    saved.update(
                        mp3=mp3,
                        mp3_sha256=digest((self.root / mp3).read_bytes()),
                        wall_seconds=round(time.monotonic() - start, 3),
                        generated=receipt["generated"],
                        recovered=receipt["recovered"],
                        server_seconds=(receipt.get("server") or {}).get("elapsed_seconds"),
                    )
                    self.save()
                decoded = self.media.call({"action": "decode", "source": mp3, "target": wav})
                saved.update(
                    wav=wav, samples=decoded["samples"], wav_sha256=digest((self.root / wav).read_bytes())
                )
                self.save()
                print(f"Narration {index}/{len(selected)} · {decoded['duration']:.1f}s", flush=True)
        self.save(
            "NARRATION_READY" if len(selected) == len(self.inputs["chunks"]) else "NARRATION_SAMPLE_READY"
        )

    def assemble(self, max_chunks=None):
        plan = load_json(self.root / "plan.json")
        timeline = create(self.inputs, self.state, plan, self.config, max_chunks)
        self.media.call(
            {
                "action": "join",
                "parts": [{"path": c["audio"], "gap": c["gap"]} for c in timeline["chunks"]],
                "target": "audio/main.wav",
            }
        )
        mix = self.media.call(
            {
                "action": "mix",
                "audio": "audio/main.wav",
                "blocks": timeline["music_blocks"],
                "sounds": timeline["sound_cues"],
                "target": "output/main_audio.m4a",
            }
        )
        self.state["mix"] = mix
        export(self.root, timeline)
        library_path = self.root / "sound_library.json"
        library = load_json(library_path) if library_path.exists() else {}
        atomic_write(
            self.root / "output/attributions.txt",
            "\n".join(
                f"{mood}: {item['source']} | {item['license']} | {item['attribution']}"
                for mood, item in library.items()
            )
            + (
                "\nProcedural pads/noise SFX: StoryEngine engineering demo material.\n"
                if mix["procedural_demo"]
                else "\n"
            ),
        )
        atomic_write(
            self.root / "output/provenance.json",
            dumps(
                {
                    "source_sha256": self.config["source_sha256"],
                    "source_test_fixture": self.config.get("source_test_fixture", False),
                    "illustrations": self.inputs["frames"],
                    "voice": "VieNeu-TTS-v3-Turbo / " + self.config["voice"],
                    "voice_speed": 1.1,
                    "voice_pitch_semitones": 3,
                    "library": library,
                    "image_generation_calls_by_C": 0,
                }
            ),
        )
        self.save("AUDIO_MIX_READY")
        return timeline

    def render(self, max_chunks=None):
        timeline = self.assemble(max_chunks)
        self.save("RENDERING_MAIN")
        spec = {
            "action": "render",
            "clips": timeline["clips"],
            **{k: self.config[k] for k in ("width", "height", "fps", "encoder")},
            "target": "cache/main_video.mp4",
        }
        self.state["render"] = self.media.call(spec)
        if self.state["render"].get("new_frames", 0) > 0:
            self.state["render_measurement"] = self.state["render"].copy()
        preview = "output/main.mp4" if timeline["complete_story"] else "output/engineering_sample.mp4"
        self.media.call(
            {
                "action": "mux",
                "video": "cache/main_video.mp4",
                "audio": "output/main_audio.m4a",
                "metadata": "output/chapters.ffmeta",
                "target": preview,
            }
        )
        intro = self.state.get("intro")
        hook = load_json(self.root / "plan.json")["hook"]
        visuals = visual_summary(self.root, hook, self.inputs["frames"], self.config["source_sha256"])
        atomic_write(self.root / "output/intro_visual_status.json", dumps(visuals))
        finished = bool(intro and timeline["complete_story"] and not visuals["missing_request_ids"])
        if finished:
            self.finish_intro(timeline, intro)
            self.save(
                "PREVIEW_COMPLETE" if self.config.get("visual_delivery", {}).get("mode") == "partial_preview" else
                "COMPLETE_WITH_COVERAGE_WARNINGS" if timeline["visual_coverage_warnings"] else "COMPLETE"
            )
        else:
            self.save(
                (
                    "MAIN_READY_AWAITING_INTRO_VISUALS"
                    if visuals["missing_request_ids"]
                    else "MAIN_READY_AWAITING_GEMINI_INTRO"
                )
                if timeline["complete_story"]
                else "ENGINEERING_SAMPLE_READY"
            )
        self.report(timeline, "output/final.mp4" if finished else preview)
        return self.state

    async def narrate_intro(self, overrides=None):
        receipt = await generate_intro(self.root, overrides)
        self.attach_intro(self.root / "output/intro_gemini.wav", "gemini_mcp", receipt)
        self.state.pop("intro_error", None)
        if self.state.get("last_error", {}).get("code", "").startswith("GEMINI_"):
            self.state.pop("last_error", None)
        self.save()
        return receipt

    def attach_intro(self, path, provider, receipt=None):
        raw = Path(path).read_bytes()
        suffix = Path(path).suffix.lower()
        if suffix not in (".wav", ".mp3", ".m4a", ".ogg", ".flac"):
            raise EngineError("INTRO_FORMAT", "Provide a supported recorded intro audio file")
        target = "audio/intro_source" + suffix
        atomic_write(self.root / target, raw)
        result = self.media.call({"action": "decode", "source": target, "target": "audio/intro.wav"})
        self.state["intro"] = {
            "path": "audio/intro.wav",
            "duration": result["duration"],
            "provider_declared_by_user": provider,
            "sha256": digest(raw),
            "estimated_target_seconds": receipt.get("target_seconds", [30, 60]) if receipt else [30, 60],
            "wav_sha256": digest((self.root / "audio/intro.wav").read_bytes()),
        }
        if receipt:
            self.state["intro"].update(provider_verified_by_adapter=True, generation=receipt)
        self.save("INTRO_ATTACHED")

    def finish_intro(self, timeline, intro):
        if (
            intro.get("wav_sha256")
            and digest((self.root / intro["path"]).read_bytes()) != intro["wav_sha256"]
        ):
            raise EngineError(
                "INTRO_AUDIO_CHANGED", "Pinned introduction audio changed; reattach the original"
            )
        plan = load_json(self.root / "plan.json")
        beats = plan["hook"]["intro_beats"]
        assets, missing = resolve_visuals(
            self.root, plan["hook"], self.inputs["frames"], self.config["source_sha256"]
        )
        if missing:
            raise EngineError("INTRO_VISUALS_PENDING", "Generate B intro illustrations before final assembly")
        weight = sum(b["weight"] for b in beats)
        cursor, clips, sounds = 0, [], []
        for beat, asset in zip(beats, assets, strict=True):
            end = cursor + intro["duration"] * beat["weight"] / weight
            count = round(end * self.config["fps"]) - round(cursor * self.config["fps"])
            if count:
                clips.append(
                    {
                        "image": asset["image"],
                        "frames": count,
                        "motion": beat["motion"],
                        "effect": beat["effect"],
                        "label": "Mở đầu",
                        "chapter_title": "",
                        "progress": end / intro["duration"],
                    }
                )
            if beat["sfx"] != "none":
                sounds.append({"time": cursor, "kind": beat["sfx"], "gain_db": -24})
            cursor = end
        self.media.call(
            {
                "action": "render",
                "clips": clips,
                **{k: self.config[k] for k in ("width", "height", "fps", "encoder")},
                "encoder": "nvenc" if self.state["render"]["encoder"] == "h264_nvenc" else "cpu",
                "target": "cache/intro_video.mp4",
            }
        )
        self.media.call(
            {
                "action": "mix",
                "audio": intro["path"],
                "target": "audio/intro_mix.m4a",
                "blocks": [{"mood": "tension", "music_db": -28, "duration": intro["duration"]}],
                "sounds": sounds,
            }
        )
        self.media.call(
            {"action": "decode", "source": "audio/intro_mix.m4a", "target": "audio/intro_mix.wav"}
        )
        self.media.call(
            {"action": "decode", "source": "output/main_audio.m4a", "target": "audio/main_mix.wav"}
        )
        # Quantize once; AAC padding must not move the main narration against its pictures.
        intro_duration = round(intro["duration"] * self.config["fps"]) / self.config["fps"]
        self.media.call(
            {
                "action": "join",
                "parts": [
                    {
                        "path": "audio/intro_mix.wav",
                        "gap": 0,
                        "target_samples": round(intro_duration * 48000),
                    },
                    {
                        "path": "audio/main_mix.wav",
                        "gap": 0,
                        "target_samples": round(timeline["duration"] * 48000),
                    },
                ],
                "target": "audio/final.wav",
            }
        )
        self.media.call(
            {
                "action": "concat_video",
                "paths": ["cache/intro_video.mp4", "cache/main_video.mp4"],
                "target": "cache/final_video.mp4",
            }
        )
        # Reuse mixer with a silent bed would re-normalize; encode final PCM directly.
        self.media.call(
            {"action": "encode_audio", "source": "audio/final.wav", "target": "output/final_audio.m4a"}
        )
        export(self.root, timeline, intro_duration)
        self.media.call(
            {
                "action": "mux",
                "video": "cache/final_video.mp4",
                "audio": "output/final_audio.m4a",
                "metadata": "output/chapters.ffmeta",
                "target": "output/final.mp4",
            }
        )

    def report(self, timeline, preview):
        attempts = [load_json(p) for p in (self.root / "model/attempts").glob("*.json")]
        usage = {}
        for attempt in attempts:
            if attempt.get("usage") and attempt.get("dispatched") and not attempt.get("cache_hit"):
                for key, value in attempt["usage"].items():
                    if isinstance(value, (int, float)):
                        usage[key] = usage.get(key, 0) + value
        tts_seconds = sum(v.get("wall_seconds", 0) for v in self.state["narration"].values())
        generated = sorted(
            [v for v in self.state["narration"].values() if v.get("generated") and "samples" in v],
            key=lambda v: v.get("started", ""),
        )

        def measured_rtf(values):
            return (
                sum(v.get("wall_seconds", 0) for v in values) / sum(v["samples"] / 48000 for v in values)
                if values
                else None
            )

        rtf = measured_rtf(generated)
        warm_rtf = measured_rtf(generated[1:])
        tts_projection = 10800 * (warm_rtf or rtf) if rtf is not None else None
        if warm_rtf is not None:
            tts_projection += max(
                0, generated[0]["wall_seconds"] - generated[0]["samples"] / 48000 * warm_rtf
            )
        render_fps = self.state.get("render_measurement", self.state.get("render", {})).get("new_render_fps")
        report = {
            "status": self.state["status"],
            "source_sha256": self.config["source_sha256"],
            "source_test_fixture": self.config.get("source_test_fixture", False),
            "main_duration_seconds": timeline["duration"],
            "complete_story": timeline["complete_story"],
            "preview": preview,
            "intro": self.state.get("intro", {"status": "AWAITING_GEMINI_AUDIO"}),
            "intro_error": self.state.get("intro_error"),
            "intro_visuals": visual_summary(
                self.root,
                load_json(self.root / "plan.json")["hook"],
                self.inputs["frames"],
                self.config["source_sha256"],
            ),
            "ai_direction_fixture": load_json(self.root / "plan.json")["technical_fixture"],
            "model_attempts": len(attempts),
            "model_dispatched": sum(a.get("dispatched", False) for a in attempts),
            "model_calls_over_120s": sum(a.get("elapsed_seconds", 0) > 120 for a in attempts),
            "model_usage_known": usage or None,
            "prepared_intro_model_receipt": (
                load_json(self.root / "intro_package.json").get("model_receipt")
                if self.config.get("intro_package_sha256")
                else None
            ),
            "prepared_intro_usage_included_in_model_totals": False,
            "wire_http_count": None,
            "tts_seconds": tts_seconds,
            "tts_rtf_measured": rtf,
            "tts_rtf_warm_sample": warm_rtf,
            "tts_generated_chunks": len(generated),
            "tts_recovered_chunks": sum(v.get("recovered", False) for v in self.state["narration"].values()),
            "render": self.state.get("render"),
            "render_measurement": self.state.get("render_measurement"),
            "mix": self.state.get("mix"),
            "visual_coverage_warnings": timeline["visual_coverage_warnings"],
            "projected_3h_tts_minutes": round(tts_projection / 60, 1) if tts_projection is not None else None,
            "projected_3h_render_minutes": round(10800 * self.config["fps"] / render_fps / 60, 1)
            if render_fps
            else None,
            "pipeline_6h_proven": False,
            "A_B_timings": None,
            "limitations": [
                "Gemini timing and provider are recorded in its audio receipt; target duration is approximate",
                "Procedural audio is an engineering sound bed unless replaced with licensed library",
                "Within-chunk shot/caption alignment estimated; listen to pronunciation and mix",
                "Short-run projection is not a full three-hour throughput test",
            ],
        }
        atomic_write(self.root / "output/production_report.json", dumps(report))
        return report
