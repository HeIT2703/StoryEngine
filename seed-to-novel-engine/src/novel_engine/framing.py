"""Source-bound intro/outro generation; no canon mutations or synthesized audio."""

from .editorial import load_checked, save_checked
from .final_revision import saved_call
from .micro import shared_context
from .opening import POLICY as OPENING_POLICY
from .release_quality import enabled as release_enabled
from .release_quality import release_review
from .util import EngineError, digest, dumps

POLICY = "audio_script_3part_v1"


def identity(store):
    config = store.config()
    value = {"body_sha256": digest(store.manuscript()), "profile": config.get("channel_profile", {}), "teaser": config.get("next_video_teaser", ""), "policy": POLICY}
    if release_enabled(config):
        value["release_review_policy"] = config["release_review_policy"]
    return digest(dumps(value))


def current_framing(store):
    path = store.root / "temp/framing/current.json"
    value = load_checked(path)
    return value if value and value.get("identity") == identity(store) else None


def ensure_framing(engine):
    store, config = engine.store, engine.store.config()
    existing = current_framing(store)
    if existing and (not release_enabled(config) or release_review(store)):
        return existing
    state, records = store.read(), store.chapter_records()
    if not state or state["active"]["chapter"] != config["total_chapters"]:
        raise EngineError("FRAMING_INPUT", "Complete the real chapter body before generating intro/outro")
    context = {
        "shared_prefix": shared_context(store, state), "chapters": records,
        "source_scope": "full_body", "source_manuscript_sha256": digest(store.manuscript()),
        "opening_policy": OPENING_POLICY, "timing_policy": "estimate_only",
        "counting_unit": config["unit"], "next_video_teaser": config.get("next_video_teaser", ""),
        "narration_rate": config["narration_rate"],
    }
    ident = identity(store)
    root = store.root / "temp/framing" / ident
    store.set_status("RUNNING", "Writing source-grounded cold open and ending coda", stage="framing")
    if existing:
        result = existing
    else:
        intro, intro_call = saved_call(engine, "intro_hook", {**context, "framing_identity": ident}, root)
        outro, outro_call = saved_call(engine, "outro_cta", {**context, "framing_identity": ident}, root)
        result = {"identity": ident, "body_sha256": digest(store.manuscript()), "intro": intro, "outro": outro, "calls": [intro_call, outro_call], "source_scope": context["source_scope"], "opening_policy": OPENING_POLICY}
    result.pop("release_review", None)
    # Preserve a real complete script even if the extra editorial call fails.
    save_checked(store.root / "temp/framing/current.json", result)
    if release_enabled(config):
        from .script_editor import review_framing

        result = review_framing(engine, result, root)
    (store.root / "output/framing_interruption.json").unlink(missing_ok=True)
    return result
