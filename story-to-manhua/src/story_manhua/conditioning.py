"""Arrange existing PNGs for two MOSS reference inputs; no generation or visual QA."""

import io
from copy import deepcopy
from functools import lru_cache
from math import ceil, isqrt

from PIL import Image, ImageDraw, ImageOps

from .util import EngineError, atomic_write, digest

MATTE = (207, 212, 216)
IDENTITY_POLICY = "cpu_identity_reference_v3"


def store_png(path, data):
    # Conditioning is content-addressed. Reusing the exact PNG must not fsync
    # another identical copy on a Windows bind mount for every frame.
    if not path.is_file() or digest(path.read_bytes()) != digest(data):
        atomic_write(path, data)


@lru_cache(maxsize=8)
def derivative(data, bust=False, matte=True):
    """Fixed top crop, not face detection or semantic background removal."""
    with Image.open(io.BytesIO(data)) as original:
        image = original.convert("RGBA")
        base = Image.new("RGBA", image.size, (*MATTE, 255) if matte else (255, 255, 255, 255))
        base.alpha_composite(image)
        image = base.convert("RGB")
    replaced = 0
    if matte:
        r, g, b = image.split()
        from PIL import ImageChops

        white = ImageChops.darker(ImageChops.darker(r, g), b).point(lambda p: 255 if p >= 246 else 0)
        # Only edge-connected near-white pixels. White clothing touching an edge
        # can still be affected: this is an optional conditioning heuristic.
        w, h = image.size
        for point in ([(x, 0) for x in range(w)] + [(x, h - 1) for x in range(w)]
                      + [(0, y) for y in range(h)] + [(w - 1, y) for y in range(h)]):
            if white.getpixel(point) == 255:
                ImageDraw.floodfill(white, point, 128)
        mask = white.point(lambda p: 255 if p == 128 else 0)
        replaced = mask.histogram()[255]
        image.paste(MATTE, mask=mask)
    box = None
    if bust:
        size = min(image.width, image.height // 2)
        left = (image.width - size) // 2
        box = (left, 0, left + size, size)
        image = image.crop(box).resize((768, 768), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue(), {"crop_box": box, "matte_pixels": replaced,
                               "method": "fixed_top_bust" if bust else "full_body"}


def reference_pack(root, references, policy=None):
    raw = []
    provenance = []
    for reference in references:
        data = (root / reference["path"]).read_bytes()
        if digest(data) != reference["metadata"]["sha256"]:
            raise EngineError("CORRUPT", "Character reference PNG changed")
        if policy:
            part = reference.get("conditioning_framing", "full_body")
            bust = (policy.get("mode") == "cpu_focus_reference_v2" or len(references) > 2
                    or part in {"upper_body_bust", "face_extreme_closeup"})
            original_sha = digest(data)
            data, details = (identity_derivative(data) if policy.get("mode") == IDENTITY_POLICY else
                             derivative(data, bust, policy.get("matte", True)))
            store_png(root / "conditioning" / (digest(data) + ".png"), data)
            provenance.append({"original_sha256": original_sha, "derived_sha256": digest(data), **details})
        else:
            provenance.append({})
        raw.append(data)
    if raw and policy and policy.get("arrangement") == "authored_cast_order":
        # Preserve ALL selected identities in one input. Small casts use the
        # scene-ordered strip studied with MOSS; larger casts use an adaptive grid.
        # Scale pixels to the MCP import contract, never drop source characters.
        columns = len(raw) if len(raw) <= 4 else isqrt(len(raw) - 1) + 1
        rows = ceil(len(raw) / columns)
        side = min(768, max(1, isqrt(16_000_000 // (columns * rows))))
        canvas = Image.new("RGB", (columns * side, rows * side), MATTE)
        layout = []
        for i, data in enumerate(raw):
            with Image.open(io.BytesIO(data)) as image:
                tile = ImageOps.contain(image.convert("RGB"), (side, side), Image.Resampling.LANCZOS)
                x, y = i % columns * side, i // columns * side
                canvas.paste(tile, (x + (side - tile.width) // 2, y + (side - tile.height) // 2))
            if len(raw) == 1:
                position = "whole reference"
            elif len(raw) == 2:
                position = ("left face", "right face")[i]
            elif len(raw) == 3:
                position = ("left face", "middle face", "right face")[i]
            else:
                position = f"row {i // columns + 1}, column {i % columns + 1} of {rows}x{columns}"
            layout.append({"prompt_reference_number": i + 1, "conditioning_reference_number": 1,
                           "position": position, **provenance[i], "packaging": "authored_cast_order",
                           "atlas_cell_xyxy": [x, y, x + side, y + side]})
        output = io.BytesIO()
        canvas.save(output, format="PNG")
        data = output.getvalue()
        store_png(root / "conditioning" / (digest(data) + ".png"), data)
        return [data], layout
    if len(raw) <= 2:
        unique, indices = [], []
        for data in raw:
            if data not in unique:
                unique.append(data)
            indices.append(unique.index(data))
        layout = [{"prompt_reference_number": i + 1, "conditioning_reference_number": slot + 1,
                   "position": ("left reference" if slot == 0 else "right reference") if len(unique) == 2 else "whole reference",
                   **provenance[i]}
                  for i, slot in enumerate(indices)]
        return unique, layout
    columns = isqrt(len(raw) - 1) + 1
    rows = ceil(len(raw) / columns)
    canvas = Image.new("RGB", (columns * 512, rows * 512), MATTE if policy else "white")
    layout = []
    for i, data in enumerate(raw):
        with Image.open(io.BytesIO(data)) as image:
            tile = ImageOps.contain(image.convert("RGB"), (512, 512), Image.Resampling.LANCZOS)
            x, y = i % columns * 512, i // columns * 512
            canvas.paste(tile, (x + (512 - tile.width) // 2, y + (512 - tile.height) // 2))
        layout.append({"prompt_reference_number": i + 1, "conditioning_reference_number": 1,
                   "position": ("top-left", "top-right", "bottom-left", "bottom-right")[i] if columns == rows == 2 else f"row {i // columns + 1}, column {i % columns + 1} of {rows}x{columns}",
                   **provenance[i], "packaging": f"grid_{rows}x{columns}_{'bust' if policy else 'full'}"})
    output = io.BytesIO()
    canvas.save(output, format="PNG")
    data = output.getvalue()
    store_png(root / "conditioning" / (digest(data) + ".png"), data)
    return [data], layout


@lru_cache(maxsize=8)
def identity_derivative(data):
    """Head/hair crop from a white canonical full-body sheet, not face recognition.

    The crop reduces body/background information; its collar and expression can
    still influence MOSS's whole-image semantic encoder. This is not an identity
    adapter or pose/expression isolation. Canonical PNGs stay unchanged.
    """
    from PIL import ImageChops

    flattened, info = derivative(data, False, True)
    with Image.open(io.BytesIO(flattened)) as source:
        image = source.convert("RGB")
    difference = ImageChops.difference(image, Image.new("RGB", image.size, MATTE))
    channels = difference.split()
    mask = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2]).point(
        lambda p: 255 if p > 12 else 0)
    box = mask.getbbox()
    fallback = box is None
    box = box or (0, 0, image.width, image.height)
    x0, y0, x1, y1 = box
    head = max(1, round((y1 - y0) * 0.29))
    upper = mask.crop((x0, y0, x1, min(image.height, y0 + head))).getbbox()
    center = x0 + (upper[0] + upper[2]) / 2 if upper else (x0 + x1) / 2
    side = min(max(1, round(head * 1.12)), image.width, image.height)
    left = max(0, min(image.width - side, round(center - side / 2)))
    top = max(0, min(image.height - side, round(y0 - head * 0.05)))
    crop = (left, top, left + side, top + side)
    output = io.BytesIO()
    image.crop(crop).resize((768, 768), Image.Resampling.LANCZOS).save(output, format="PNG")
    return output.getvalue(), {**info, "crop_box": crop, "foreground_box": box,
                               "method": "fixed_head_fallback" if fallback else "foreground_head_v1",
                               "scope": "face_hair_only", "pose_conditioning": False,
                               "backend_identity_isolation": False, "semantic_carryover_possible": True}


def generator_references(references, visual):
    """Keep the full text-author cast separate from the backend's focal face inputs."""
    from . import coherent_cast

    if coherent_cast.enabled(visual["shot"]):
        coherent_cast.check(visual["shot"])
        result = deepcopy(visual)
        people = {p["character"]["id"]: p for p in result["locked_cast_and_reference_order"]}
        ordered = [people[identifier] for identifier in coherent_cast.actor_order(result["shot"])]
        selected, selected_ids = [], []
        for person in ordered:
            number = person.get("reference_number")
            if number is not None and person.get("face_visible_in_shot", True):
                selected.append(references[number - 1])
                selected_ids.append(person["character"]["id"])
                person["reference_number"] = len(selected)
            else:
                person["reference_number"] = None
        result["locked_cast_and_reference_order"] = ordered
        result["reference_selection"] = {
            "policy": coherent_cast.POLICY,
            "visible_character_ids": [p["character"]["id"] for p in ordered],
            "requested_focus_ids": list(result["shot"].get("conditioning_focus", [])),
            "conditioned_character_ids": selected_ids,
            "text_only_character_ids": [p["character"]["id"] for p in ordered if p["reference_number"] is None],
            "crop_policy": IDENTITY_POLICY, "arrangement": "authored_cast_order",
            "identity_guarantee": False, "reference_semantics": "whole_image_face_hair_guidance",
        }
        return selected, result
    result = deepcopy(visual)
    people = result["locked_cast_and_reference_order"]
    available = [p for p in people if p.get("reference_number") is not None]
    focus = result["shot"].get("conditioning_focus", [])
    if not focus and len(available) <= 2:
        focus = [p["character"]["id"] for p in available]
    if len(focus) > 2 or (len(available) > 2 and not focus):
        raise EngineError("MODEL_SCHEMA", "Select focal face references before dispatching a multi-character image")
    selected, selected_ids = [], []
    for person in people:
        number = person.get("reference_number")
        identifier = person["character"]["id"]
        if identifier in focus and number is not None:
            selected.append(references[number - 1])
            selected_ids.append(identifier)
            person["reference_number"] = len(selected)
        else:
            person["reference_number"] = None
    result["reference_selection"] = {"policy": "focal_faces_not_contact_sheet",
        "visible_character_ids": [p["character"]["id"] for p in people],
        "requested_focus_ids": list(focus), "conditioned_character_ids": selected_ids,
        "text_only_character_ids": [p["character"]["id"] for p in people if p["character"]["id"] not in selected_ids]}
    result["reference_selection"].update(crop_policy=IDENTITY_POLICY,
        identity_guarantee=False, reference_semantics="whole_image_face_hair_guidance")
    return selected, result


def prompt_references(root, packed, layout):
    """The text editor sees the same packed PNGs/cells as the generator."""
    paths = []
    for png in packed:
        path = root / "conditioning" / (digest(png) + ".png")
        if not path.is_file() or digest(path.read_bytes()) != digest(png):
            atomic_write(path, png)
        paths.append(path)
    mapping = [{"source_reference_number": row["prompt_reference_number"],
                "prompt_image_number": row["conditioning_reference_number"],
                "position": row["position"]} for row in layout]
    return paths, mapping
