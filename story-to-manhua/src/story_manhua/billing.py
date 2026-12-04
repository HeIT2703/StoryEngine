"""Optional user-supplied prices; never a cache discount or an output-token charge."""

import json
import math
import os
from pathlib import Path

POLICY = "input_only_user_rates_v1"


def configured():
    filename = os.environ.get("STORYENGINE_ROUTING_FILE")
    if not filename:
        return {}
    try:
        return json.loads(Path(filename).read_text(encoding="utf-8-sig")).get("billing", {})
    except (OSError, ValueError, AttributeError):
        return {}  # Optional accounting cannot break the production export.


def estimate(attempts, policy=None):
    policy = configured() if policy is None else policy
    if not isinstance(policy, dict) or policy.get("policy") != POLICY:
        return {"status": "not_configured"}
    providers = policy.get("providers", {})
    if not isinstance(providers, dict):
        return {"status": "invalid_optional_rate"}
    estimates = {}
    for provider, rate in providers.items():
        if not isinstance(rate, dict):
            estimates[provider] = {"status": "invalid_optional_rate"}
            continue
        low, high = rate.get("input_vnd_per_million_min"), rate.get("input_vnd_per_million_max")
        if (type(low) not in (int, float) or type(high) not in (int, float)
                or not math.isfinite(low) or not math.isfinite(high) or not 0 <= low <= high
                or rate.get("output_vnd_per_million") != 0
                or rate.get("cached_input") != "standard_input"):
            estimates[provider] = {"status": "invalid_optional_rate"}
            continue
        records = [row for row in attempts if row.get("provider") == provider]
        known = [row for row in records if isinstance(row.get("usage"), dict)
                 and type(row["usage"].get("input_tokens")) is int and row["usage"]["input_tokens"] >= 0]
        tokens = sum(row["usage"]["input_tokens"] for row in known)
        estimates[provider] = {
            "status": "estimated", "currency": "VND", "known_input_tokens": tokens,
            "input_vnd_per_million": {"min": low, "max": high},
            "estimated_vnd": {"min": round(tokens * low / 1_000_000, 4),
                              "max": round(tokens * high / 1_000_000, 4)},
            "output_charge_vnd": 0, "cached_input_discount": False,
            "measured_attempts": len(records), "attempts_with_known_input": len(known),
            "attempts_with_unknown_input": len(records) - len(known),
            "estimate_covers_all_measured_attempts": len(known) == len(records),
        }
    return {"status": "user_supplied_estimate", "policy": POLICY, "providers": estimates,
            "note": "Not an invoice. Cached tokens are already part of input and pay the standard rate; output/reasoning are not charged under this supplied policy. Unknown usage is not zero cost. Desktop usage is outside this ledger."}
