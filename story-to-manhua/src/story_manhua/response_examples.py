"""Schema-validated shape examples and field instructions, never story decisions."""

from copy import deepcopy

from jsonschema import Draft202012Validator

FIELD_RULES = {
    "id": "Use a stable schema-valid lowercase ID. For A-linked design preserve the authoritative input ID; do not replace it with a translated name.",
    "name": "Keep the authoritative canonical display name. A variant label or relationship is not a new person.",
    "scene_id": "Use the reviewed scene ID for shots. When planning, assign a stable scene ID distinct from location_id and timeline_id.",
    "timeline_id": "Use the actual time layer (present/remembered/former life). It is not a location ID or character variant ID.",
    "location_id": "Exact registered location of the depicted instant; match the reviewed scene and available source evidence.",
    "prop_ids": "Exact registered objects that are actually drawable in this instant. A thought, price or offscreen mention is not automatically a physical prop.",
    "immutable_identity": "Only persistent physical identity: sex, facial geometry, proportions, defining features. No biography, kinship names, pose, emotion or instruction to draw a second person.",
    "costume": "Specify all visible garment layers, trousers/skirt, belt, sleeves, footwear, colors, materials and distinguishing details for this variant.",
    "pose": "One current body pose/action; specify which person holds or touches which object. No sequential poses or duplicated person.",
    "expression": "Current source-supported emotion made visible through eyes, brows and mouth. Keep neutral portrait expressions out of dramatic scene acting.",
    "framing_part": "Choose the literal allowed crop for this person. hands_only/feet_only/rear_view/silhouette cannot require a visible face.",
    "face_visible_in_shot": "Boolean true only when this person's face is actually visible in the chosen crop; never a quoted string.",
    "gaze_direction": "Describe the visible person's gaze target and screen direction in this exposure.",
    "hand_interaction": "Describe visible hands and their object/contact clearly. Do not require hidden hands, an impossible grip or multiple successive actions.",
    "prompt_format": "caption for one continuous English scene; layout only when its owned object/text regions are useful and the schema permits it.",
    "layout_items": "Use [] for caption. For layout give each person one owned object region, exact lettering only in text regions, and schema-sized bounding boxes.",
    "bbox": "Four top-left pixel coordinates [left, top, right, bottom] inside image_spec.width/height. left < right and top < bottom; no normalized percentages or zero-area box.",
    "character_id": "Copy the canonical person ID, e.g. lam_huyen; never put an age/costume variant ID here.",
    "variant_id": "Copy a variant belonging to that exact character, e.g. lam_huyen_age_9; use the current source age/costume.",
    "entity_id": "Copy a registered ID of the declared entity_type. A mentioned/offscreen entity is not automatically physically present.",
    "source_start": "First inclusive GLOBAL source_units.id covered by this group. Not a character offset or local row index.",
    "source_end": "Last inclusive GLOBAL source_units.id. Cover every owned source ID; groups may not partially overlap.",
    "source_unit": "Exact GLOBAL source ID at which this fact/moment becomes true, within the applicable source scope.",
    "depicted_source_unit": "The single instant drawn; inside source_start/end and equal to the declared moment anchor when used.",
    "screen_moment_ids": "One exact declared moment ID for its frame, or [] for a source-supported additional view/compatible hold.",
    "opening_cut_ids": "One exact opening cut owned by this task, or []; never implement a neighboring task's cut.",
    "plan_challenges": "Use [] normally. Report a factual contradiction in age/time/cast/props/state with exact source evidence. A useful omitted view alone is not a contradiction: add that view with screen_moment_ids=[].",
    "scene_caption_en": "One drawable instant in English, current action first. Put @actor(exact_id) once per declared person in screen order. Specify acting, gaze, visible clothing, hands, setting and light; no second portrait or time sequence.",
    "character_refs": "Declare each actually visible canonical person once, with the correct owned variant and actual crop. Do not turn an offscreen mention into another person.",
    "conditioning_focus": "Visible face IDs in the authored order. Hidden-face hands/rear/silhouette retain clothing but have no face pixels.",
    "continuity_updates": "Only source-supported changes at their exact source time, using valid entity IDs; not future outcomes.",
    "shot_index": "Zero-based index from the supplied repair request. Replace exactly those indices and preserve all other rows.",
    "replacements": "For a row patch: exact requested zero-based rows. For plan review: ordered disjoint whole-scene source ranges, preserving protected_prefix.",
    "text_elements": "Exact intentionally requested lettering plus its placement/purpose. Do not turn metadata or @actor markers into visible text.",
    "value_json": "One JSON-encoded replacement value as a string, e.g. \"\\\"lam_huyen\\\"\". Never put an unencoded object here.",
    "path": "An RFC6901 JSON pointer into the supplied candidate; zero-based arrays; ~0 escapes ~ and ~1 escapes /.",
    "reason": "Explain the decision from supplied source evidence; do not certify images that have not been generated.",
    "frozen_instant_en": "What is visibly true in exactly this exposure, in English; no before/then/after sequence of different poses.",
    "anchor_variant_id": "Choose one exact variant ID owned by this person as the reference root. Prefer the principal on-screen identity, not list order; empty only without variants.",
    "age_identity": "Literal target age/species/sex only. No posture, expression, other age or person.",
    "appearance_by_crop": "Author three agreeing physical identity packets: face only (face), face plus visible upper clothes (bust), and full current body/outfit (full). No pose/expression or hidden body parts in face/bust.",
    "scene_subject": "people_scene, partial_body_insert (heads outside crop), object_insert (inanimate only), or environment_insert (unoccupied setting). Choose from this source instant.",
    "anonymous_visible_count": "Count physically visible unnamed people only. Named people belong in character_refs. Object/environment inserts use 0, not an invented presenter.",
    "moment_id": "Unique lowercase ASCII snake_case, e.g. hand_releases_pin; no spaces or accents. Preserve an already declared ID exactly.",
}
FIELD_RULES["continuity_updates"] += (
    " Exactly one final snapshot per (entity_type,entity_id) in a frame. Combine compatible facts in that one state, "
    "with the correct source_unit; do not emit a second entry for a second fact about the same entity.")


def base_task(context):
    while isinstance(context, dict) and isinstance(context.get("original_task"), dict):
        context = context["original_task"]
    return context


def example(schema, context):
    """Full structural illustration using allowed IDs, explicitly not an answer."""
    task = base_task(context)
    units = [u["id"] for u in task.get("source_units", [])]
    first, last = (min(units), max(units)) if units else (1, 1)
    bible = task.get("bible", {})
    people = {p["id"]: p for p in bible.get("characters", [])}

    def value(node, name=""):
        if "const" in node:
            return deepcopy(node["const"])
        if node.get("enum"):
            return deepcopy(node["enum"][0])
        kind = node.get("type")
        if isinstance(kind, list):
            kind = next((k for k in kind if k != "null"), "null")
        if kind == "object":
            result = {k: value(v, k) for k, v in node.get("properties", {}).items()}
            if "anchor_variant_id" in result:
                # Demonstrate ownership, not an invalid placeholder outside the
                # example's variants. The actual main-story root is agent chosen.
                result["anchor_variant_id"] = result["variants"][0]["id"] if result.get("variants") else ""
            if "character_id" in result:
                allowed = node["properties"]["character_id"].get("enum", [])
                person = next((p for key, p in people.items() if not allowed or key in allowed), None)
                if person:
                    result["character_id"] = person["id"]
                    if "variant_id" in result and person.get("variants"):
                        result["variant_id"] = person["variants"][0]["id"]
            if "scene_caption_en" in result and "character_refs" in result:
                formats = node["properties"]["prompt_format"].get("enum", ["caption"])
                if "caption" in formats:
                    result["prompt_format"] = "caption"
                    result["layout_items"] = []
                else:
                    # Legacy owned Layout needs drawable boxes and actor markers,
                    # not four generic zeroes or an unowned object caption.
                    result["prompt_format"] = "layout"
                    width = task.get("image_spec", {}).get("width", 1536)
                    height = task.get("image_spec", {}).get("height", 864)
                    result["layout_items"] = [
                        {"label": "object", "caption": "@actor(" + ref["character_id"] + ") EXAMPLE ONLY: this person's current action and clothing.",
                         "text": "", "bbox": [index * width / len(result["character_refs"]), height * .1,
                                                (index + 1) * width / len(result["character_refs"]), height * .9]}
                        for index, ref in enumerate(result["character_refs"])]
                result["conditioning_focus"] = []
                if "scene_subject" in result:
                    result["scene_subject"] = "people_scene"
                    result["anonymous_visible_count"] = 0 if result["character_refs"] else 1
                result["scene_caption_en"] = "EXAMPLE ONLY: one source-supported setting and instant. "
                if result["prompt_format"] == "caption":
                    result["scene_caption_en"] += " ".join(
                    "@actor(" + ref["character_id"] + ") EXAMPLE ONLY: describe this person's current action, expression, visible clothes and gaze."
                    for ref in result["character_refs"])
            return result
        if kind == "array":
            count = node.get("minItems", 0)
            if node.get("items", {}).get("type") == "object":
                count = max(count, 1)
            count = min(count, node.get("maxItems", count))
            return [value(node.get("items", {})) for _ in range(count)]
        if kind in {"integer", "number"}:
            if name in {"source_start", "source_unit", "depicted_source_unit"}:
                return first
            if name == "source_end":
                return last
            number = node.get("minimum", 0)
            if "exclusiveMinimum" in node:
                number = max(number, node["exclusiveMinimum"] + 1)
            return min(number, node.get("maximum", number))
        if kind == "boolean":
            return False
        if kind == "null":
            return None
        if name == "value_json":
            return '"EXAMPLE_ONLY_REPLACE_FROM_SOURCE"'
        if node.get("pattern"):
            return "example_id"
        text = "EXAMPLE ONLY: replace with the source-supported value for this field."
        text = text[:node.get("maxLength", len(text))]
        return text.ljust(node.get("minLength", 0), "x")

    result = value(schema)
    if "decision" in result:
        result["decision"] = "KEEP"
        result["replacements"] = []
    if "plan_challenges" in result:
        result["plan_challenges"] = []
    Draft202012Validator(schema).validate(result)
    return result


def field_guide(schema):
    rows = []

    def walk(node, path="$"):
        props = node.get("properties", {})
        required = set(node.get("required", []))
        for name, child in props.items():
            kind = child.get("type", "schema-defined")
            rule = FIELD_RULES.get(name, child.get("description", "Fill from the actual task/source using this schema's literal type, fields and allowed values."))
            rows.append({"field": path + "." + name, "type": kind,
                         "required": name in required, "how_to_fill": rule})
            walk(child, path + "." + name)
        if isinstance(node.get("items"), dict):
            walk(node["items"], path + "[]")

    walk(schema)
    return rows
