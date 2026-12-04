"""Observed latency groups; never infer warm/cold GPU timing from wall time."""

from statistics import mean, median


def measurements(assets):
    groups = {}
    for key, entry in assets.items():
        for attempt in entry.get("attempts", []):
            metadata = attempt.get("metadata")
            if not metadata:
                continue
            actor_count = len(attempt.get("reference_hashes", attempt.get("prompt_reference_hashes", [])))
            group = "portrait" if key.startswith("character_") else f"scene_grid_{actor_count}" if actor_count > 2 else f"scene_ref_{actor_count}"
            shape = f"{metadata.get('width', '?')}x{metadata.get('height', '?')}"
            values = groups.setdefault(group + "/" + shape, {"samples": 0, "metrics": {}})
            values["samples"] += 1
            for metric in ("generation_seconds", "server_seconds", "total_seconds"):
                value = metadata.get(metric)
                if type(value) in (int, float) and value >= 0:
                    values["metrics"].setdefault(metric, []).append(value)
    return {
        "groups": {key: {"samples": row["samples"], "metrics": {
            metric: {"samples": len(values), "mean": mean(values), "median": median(values)}
            for metric, values in row["metrics"].items()}} for key, row in groups.items()},
        "cold_start_overhead_seconds": None,
        "cold_start_note": "MCP does not label warm/cold/model-loading or queue intervals separately. They cannot be inferred reliably from the first image or total_seconds.",
        "estimate_note": "Groups distinguish portraits, scene reference counts and dimensions. Measured generation/server/total intervals remain distinct; no six-hour throughput promise.",
    }
