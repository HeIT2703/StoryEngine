"""A role-specific registry view; exact source and physical world remain intact."""

from copy import deepcopy

POLICY = "planning_registry_view_v1"


def registry(config, bible):
    if config.get("planning_context_policy") != POLICY:
        return bible
    return {"title": bible["title"], "art_direction": bible["art_direction"],
            "characters": [{key: deepcopy(value) for key, value in person.items()
                            if key in {"id", "name", "immutable_identity", "drawable", "not_drawn_reason", "variants"}}
                           for person in bible["characters"]],
            "locations": deepcopy(bible["locations"]), "props": deepcopy(bible["props"])}
