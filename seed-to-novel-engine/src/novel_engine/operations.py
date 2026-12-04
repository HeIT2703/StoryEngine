"""Pinned channel preferences, role effort and an honest durable attempt ledger."""

from copy import deepcopy
from os.path import abspath, normcase
from pathlib import Path
from threading import RLock
from uuid import uuid4

from .util import EngineError, atomic_write, dumps, load_json, utc_now

ROLE_EFFORTS = {
    "world_and_cast": "high", "chapter_roadmap": "high",
    "plan_review": "high", "plan_patch": "medium",
    "micro_arc": "medium", "beat_writer": "medium", "beat_pair": "medium",
    "beat_repair": "medium", "literary_qa": "medium",
    "state_extractor": "low", "state_extractor_patch_v1": "low", "state_repair_v2": "low",
    "intro_hook": "medium", "outro_cta": "medium",
    "manuscript_review": "high", "reader_review": "high",
    "audio_reader_review": "high", "manuscript_edit_plan": "high",
    "causality_audit": "high", "script_review": "high", "framing_repair": "medium",
    "final_chapter_repair": "medium", "edition_selection": "high",
    "final_scene_patch": "medium",
    "audio_audit_segment": "high", "audio_audit_synthesis": "high",
    "causal_audit_segment": "high", "causal_audit_synthesis": "high",
    "scene_boundary_patch": "medium",
    "scene_repair_patch_v2": "medium", "audit_finding_reconcile": "medium",
    "audio_audit_synthesis_v2": "high", "causal_audit_synthesis_v2": "high",
}

_LOCKS = {}
_LOCKS_GUARD = RLock()


def ledger_lock(path):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(normcase(abspath(path)), RLock())

DEFAULT_PROFILE = {
    "name": "default", "channel_name": "", "narration_rate": 195,
    "intro_voice": "Leda", "cta_style": "brief, warm, story-specific",
    "intro_tone": "clear, stirring, urgent where source and genre support it",
}


def profile_snapshot(value=None):
    result = deepcopy(DEFAULT_PROFILE)
    if value and value != "default":
        path = Path(value).expanduser().resolve()
        data = load_json(path)
        allowed = set(DEFAULT_PROFILE) | {"next_video_teaser", "pronunciation_notes", "pricing"}
        if not isinstance(data, dict) or set(data) - allowed:
            raise EngineError("INPUT", "Channel profile contains unsupported fields")
        result.update(data)
    for key in ("name", "channel_name", "intro_voice", "cta_style", "intro_tone"):
        if not isinstance(result[key], str):
            raise EngineError("INPUT", f"Invalid channel profile field: {key}")
    if type(result["narration_rate"]) is not int or not 40 <= result["narration_rate"] <= 1000:
        raise EngineError("INPUT", "Invalid profile narration rate")
    if "pricing" in result:
        pricing = result["pricing"]
        if not isinstance(pricing, dict) or set(pricing) != {"currency", "input_per_million", "cached_input_per_million", "output_per_million"}:
            raise EngineError("INPUT", "Pricing requires currency and all three per-million rates")
        if not isinstance(pricing["currency"], str) or any(type(pricing[k]) not in (int, float) or pricing[k] < 0 for k in pricing if k != "currency"):
            raise EngineError("INPUT", "Invalid pricing values")
    return result


def history_snapshot(path=None):
    if not path:
        return []
    data = load_json(Path(path))
    if not isinstance(data, list):
        raise EngineError("INPUT", "Channel history must be a JSON list")
    return data


class Ledger:
    def __init__(self, root, pricing=None):
        self.path = Path(root) / "output/cost_ledger.json"
        self.pricing = pricing

    def read(self):
        with ledger_lock(self.path):
            return load_json(self.path) if self.path.exists() else {"version": 1, "attempts": []}

    def start(self, role, epoch, scope=None):
        with ledger_lock(self.path):
            data, ident = self.read(), uuid4().hex
            data["attempts"].append({"id": ident, "role": role, "epoch": epoch, "started_at": utc_now(),
                                     "status": "in_progress", "usage": None, **(scope or {})})
            self.save(data)
        return ident

    def bind(self, ident, journal, request_sha256):
        with ledger_lock(self.path):
            data = self.read()
            entry = next(x for x in data["attempts"] if x["id"] == ident)
            entry.update(journal=str(journal.relative_to(self.path.parents[1])), request_sha256=request_sha256)
            self.save(data)

    def reconcile(self):
        """Close orphaned rows under the project lock and recover any durable usage."""
        with ledger_lock(self.path):
            data = self.read()
            pending = [row for row in data["attempts"] if row["status"] == "in_progress"]
            for row in pending:
                journal = self.path.parents[1] / row["journal"] if row.get("journal") else None
                receipt = load_json(journal).get("receipt", {}) if journal and journal.is_file() else {}
                if receipt and receipt.get("request_sha256") != row["request_sha256"]:
                    raise EngineError("CALL_CACHE", "Interrupted dispatch receipt does not match its request")
                for field in ("usage", "provider", "model", "effort", "trace_path", "elapsed_seconds",
                              "codex_reported_stream_reconnects", "response_error"):
                    if field in receipt:
                        row[field] = receipt[field]
                row.update(status="interrupted", ended_at=receipt.get("created_at") or utc_now(),
                           error_code="PROCESS_INTERRUPTED")
            if pending:
                self.save(data)
            return len(pending)

    def finish(self, ident, status, metadata=None, error=None, elapsed=None):
        with ledger_lock(self.path):
            self._finish(ident, status, metadata, error, elapsed)

    def _finish(self, ident, status, metadata=None, error=None, elapsed=None):
        data = self.read()
        entry = next(x for x in data["attempts"] if x["id"] == ident)
        meta = metadata or {}
        entry.update(status=status, ended_at=utc_now(), usage=meta.get("usage"),
                     elapsed_seconds=elapsed if elapsed is not None else meta.get("elapsed_seconds"),
                     cache_hit=bool(meta.get("cache_hit")), request_sha256=meta.get("request_sha256"),
                     model=meta.get("model"), provider=meta.get("provider"), effort=meta.get("effort"),
                     error_code=error)
        for key in ("source_memory_policy", "missing_source", "missing_source_ranges", "codex_reported_stream_reconnects",
                    "trace_path", "response_parse_mode", "response_error"):
            if key in meta:
                entry[key] = meta[key]
        self.save(data)

    def save(self, data):
        charged = [x for x in data["attempts"] if not x.get("cache_hit")]
        totals = {k: sum(x.get("usage", {}).get(k, 0) or 0 for x in charged if isinstance(x.get("usage"), dict)) for k in ("input_tokens", "cached_input_tokens", "output_tokens")}
        unknown = sum(not isinstance(x.get("usage"), dict) or any(type(x["usage"].get(k)) is not int for k in ("input_tokens", "output_tokens")) for x in charged)
        summary = {**totals, "attempt_count": len(data["attempts"]), "cache_hits": sum(x.get("cache_hit", False) for x in data["attempts"]), "unknown_usage_attempts": unknown, "cost_estimate": None, "pricing_source": "not_configured"}
        summary["codex_reported_stream_reconnects"] = sum(
            x.get("codex_reported_stream_reconnects", 0) for x in charged
        )
        summary["reconnect_coverage_attempts"] = sum("codex_reported_stream_reconnects" in x for x in charged)
        routes = {}
        for entry in charged:
            key = "/".join(str(entry.get(k) or "unknown") for k in ("provider", "model", "effort"))
            row = routes.setdefault(key, {"attempts": 0, "input_tokens": 0, "output_tokens": 0, "unknown_usage_attempts": 0})
            row["attempts"] += 1
            row["unknown_usage_attempts"] += not isinstance(entry.get("usage"), dict)
            for token in ("input_tokens", "output_tokens"):
                row[token] += (entry.get("usage") or {}).get(token, 0) or 0
        summary["by_provider_model_effort"] = routes
        mixed = len({entry.get("provider") for entry in charged if entry.get("provider")}) > 1
        if self.pricing and mixed:
            summary["pricing_source"] = "mixed_providers_require_route_prices"
        if self.pricing and not mixed:
            price = self.pricing
            amount = (max(0, totals["input_tokens"] - totals["cached_input_tokens"]) * price["input_per_million"] + totals["cached_input_tokens"] * price["cached_input_per_million"] + totals["output_tokens"] * price["output_per_million"]) / 1_000_000
            summary.update(cost_estimate=amount, currency=price["currency"], pricing_source="pinned_channel_profile", cost_is_partial=bool(unknown))
        data["summary"] = summary
        atomic_write(self.path, dumps(data))


def circuit(root, success=None, reset=False, *, scope=None):
    path = Path(root) / "temp/circuit.json"
    with ledger_lock(path):
        return _circuit(path, success, reset, scope)


def _circuit(path, success, reset, scope):
    data = load_json(path) if path.exists() else {"consecutive_failures": 0}
    if reset:
        data = {"consecutive_failures": 0}
    bucket = data if scope is None else data.setdefault("scopes", {}).setdefault(scope, {})
    if reset or success is True:
        bucket["consecutive_failures"] = 0
    elif success is False:
        bucket["consecutive_failures"] = bucket.get("consecutive_failures", 0) + 1
    if success is not None or reset:
        atomic_write(path, dumps(data))
    return bucket.get("consecutive_failures", 0)
