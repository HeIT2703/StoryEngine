"""Mechanical prompt hygiene; it cannot guarantee what a generator draws."""

import re

LAYOUT = r"(?:reference[- ]sheets?|turnaround(?:[- ]sheets?|[- ]views?)?|inset[- ]portraits?|split[- ]screens?|manga[- ]panels?|comic[- ]strips?|speech[- ]bubbles?|dialogue[- ]boxes?)"
SCENE_TAIL = "Single continuous edge-to-edge horizontal 16:9 anime cinema frame. Purely visual storytelling; surfaces are blank or carry wordless geometric decoration. Typography, captions, dialogue overlays and watermarks are absent."
PORTRAIT_TAIL = "Exactly one full-body anime person in one neutral view, relaxed empty hands, isolated against a uniform pure white background. Clean wordless presentation without labels, lettering, scenery or additional views."
SEMANTIC_TAIL = "One continuous edge-to-edge horizontal 16:9 anime composition. Include only intentionally requested source-supported lettering or system/thought visual elements. Keep the actual cast, ages and current moment; no unintended reference-sheet grid, duplicate people, unrelated captions or watermarks."


def finalize(raw, portrait=False, allow_text=False):
    if allow_text and not portrait:
        return raw if raw.endswith(SEMANTIC_TAIL) else raw.strip() + " " + SEMANTIC_TAIL
    tail = PORTRAIT_TAIL if portrait else SCENE_TAIL
    if raw.endswith(tail):
        return raw
    # Strip layout-only negative clauses instead of turning 'no inset portrait'
    # into a contradictory 'no single figure'. Never delete source/identity text.
    value = re.sub(r"\b(?:no|without)\s+" + LAYOUT, "", raw, flags=re.I)
    value = re.sub(LAYOUT, "continuous composition", value, flags=re.I)
    value = re.sub(r"\s+", " ", value).strip(" ,;")
    value = value + " " + tail
    return value
