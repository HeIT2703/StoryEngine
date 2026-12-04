"""The unified anime rendering profile, pinned separately from character identity."""

from pathlib import Path

from .util import EngineError, digest

DEFAULT_STYLE = "anime-color"
POLICY = "moss_turbo_semantic_v2"
REFERENCE = Path(__file__).parent / "assets/style-reference.png"
RENDERING = (
    "High-quality full-color anime illustration using MOSS Anime Turbo AIO: refined clean lines, "
    "expressive age-appropriate faces and eyes, beautifully resolved hair and costume, harmonious color and controlled "
    "dimensional shading. Scene-appropriate cinematic light, coherent materials, layered atmospheric depth and detailed "
    "yet readable backgrounds. Allow the model's natural mix of cel and soft color transitions rather than forcing "
    "one flat shading formula. Preserve story-specific age, anatomy, costume and setting. One coherent finished anime "
    "illustration, without photorealism, 3D plastic faces, rough sketching, unwanted text or duplicate figures."
)
SCOPE = (
    "The supplied image is a RENDERING-STYLE example retained from the project's approved visual direction. Transfer refined anime "
    "finish, harmonious color, readable detail and cinematic lighting. Do not transfer its people, ages, "
    "genders, hair/eye colors, costumes, flying swords, magic circle or mountain palace into unrelated scenes. "
    "Character identity references control WHO is shown; this profile controls HOW it is illustrated. "
    "Respect every person's age, species, face, body and wardrobe. Do not beautify an elderly person into a young woman. "
    "Adapt palette, illumination and atmosphere to the actual scene: night, horror, battle and ordinary rooms still "
    "use this anime rendering, without forcing pastel daylight, blush, jewelry or ornate clothing. "
    "Identity references preserve underlying facial geometry, not a frozen smile, gaze or pose. Expression, eyelids, "
    "mouth, head angle and body language must change with the current story moment. Do not make every person alluring. "
    "Narrative scenes retain 16:9 action framing; close-ups and male characters receive the same rendering quality."
)


def default_profile():
    return {
        "policy": POLICY,
        "reference_sha256": digest(REFERENCE.read_bytes()),
        "rendering": RENDERING,
        "scope": SCOPE,
    }


def style_prompt(config):
    profile = config.get("visual_profile")
    return profile["rendering"] + "\n" if profile else ""


def attach_guidance(config, project_root, role, data, images):
    """Add one style-only image to planning/canonical QA, retaining identity-image order."""
    profile = config.get("visual_profile")
    if not profile:
        return data, list(images), role
    path = Path(project_root) / "style-reference.png"
    if not path.is_file() or digest(path.read_bytes()) != profile["reference_sha256"]:
        raise EngineError("CORRUPT", "Pinned rendering-style reference is missing or changed")
    data = {**data, "visual_profile": profile}
    paths = list(images)
    # Approved character references already carry the chosen style into ordinary scene QA.
    if role in {"bible", "bible_from_novel", "character_review"} or (role == "scene_review" and len(paths) == 1):
        if len(paths) < 5:
            paths.append(path)
            data["style_reference_image"] = {
                "position": len(paths),
                "purpose": "rendering_style_only_not_character_identity",
                "sha256": profile["reference_sha256"],
            }
    if role in {"character_review", "scene_review"}:
        role = role.replace("_review", "_style_review")
    return data, paths, role
