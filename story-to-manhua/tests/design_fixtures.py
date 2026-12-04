"""Offline responses for the staged-design protocol, not artistic judgements."""

from copy import deepcopy

from test_workflow import bible

from story_manhua import anchor_identity
from story_manhua import staged_design as design


class DesignMixin:
    def call(self, role, context, attempt=0, images=()):
        if role not in design.ROLES and role != anchor_identity.CAST:
            return super().call(role, context, attempt, images)
        self.calls.append((role, deepcopy(context), list(images)))
        if role in {design.CAST, anchor_identity.CAST}:
            people = []
            for canonical in context["canonical_characters"].values():
                person = deepcopy(next((c for c in bible()["characters"] if c["id"] == canonical["id"]), bible()["characters"][0]))
                person.update(id=canonical["id"], name=canonical["name"], source_character_id=canonical["id"],
                              drawable=True, not_drawn_reason="", appearance_sources=[], design_choices=["Unspecified robe color is a visual choice."])
                if role == anchor_identity.CAST:
                    person["anchor_variant_id"] = person["variants"][0]["id"]
                    for variant in person["variants"]:
                        variant.update(age_identity="An adult person", appearance_by_crop={
                            "face": "An adult person with this variant's face and hair.",
                            "bust": "An adult person with this variant's face, hair and upper robe.",
                            "full": "An adult person wearing the full variant outfit."})
                people.append(person)
            value = {"characters": people}
        elif role == design.WORLD:
            registry = context["registered_locations"]
            locations = [{"id": key, "name": entity["name"], "visual_description": entity.get("description", "Wooden room.")}
                         for key, entity in registry.items()] if registry else deepcopy(bible()["locations"])
            value = {"locations": locations}
        else:
            value = {"props": [{"id": key, "name": entity["name"], "visual_description": "Source-specific solid material and shape."}
                               for key, entity in context["registered_props"].items()] or deepcopy(bible()["props"])}
        return value, {"role": role, "fixture": True, "usage": {"input_tokens": 100, "output_tokens": 1000}}
