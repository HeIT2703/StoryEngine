"""AI-directed semantic coverage; code validates ranges, not story interpretation."""

from collections import Counter
from copy import deepcopy

from .util import EngineError

POLICY = "semantic_beat_v2"
ROLE = "scene_shots_v4"
DIRECTOR_ROLE = "scene_director_v4"

DIRECTOR = """
This project uses semantic_beat_v2. Plan useful scene contracts for expressive semantic
images, not a separate scene or image for each sentence. Compatible descriptions and
thoughts may share one composition; actual time/place/timeline changes still need a
boundary. Keep segment/chapter/excerpt boundaries explicit. Source text stays unchanged.
Opening voiceover is still a visual story: resolve the named hero and kinship terms
against the canonical profiles and include the people who may meaningfully appear.
Do not make opening cast empty merely because the narration is reflective rather than
dialogue. When opening stakes concern a person or family, keep those canonical people
available in the scene contract even when an individual insert shows only an object.
Prefer a human emotional anchor for the opening, rather than planning only still-life
illustrations of its props. Preserve exact ages/lifetimes and let the shot author heighten appropriate
emotion through acting and composition. Never age a child up or sexualize them.
A system activation may have a designed system window; a thought can have clearly
mental/symbolic imagery. Such production devices are not people, acquired inventory,
new powers or events. Register physical characters and props normally. Do not forbid
all text or visualized thought simply because a source voice is internal. Current
locations/physical state must stay credible, and previews need their true timeline.
visual_setup contains stable spatial setting/light, not later events or offscreen
actors that every image would be obliged to draw. The shot worker will select exactly
what is visible in each frame. No image count or one-image-per-sentence quota applies.
Author emotional_direction and visual_focus_strategy for each scene. These are actual
direction for the shot worker, not generic mood labels: whose emotional stake anchors
the image, what the viewer must feel, and how acting/framing/light make it legible.
For an opening, choose a heightened, thumbnail-legible emotional treatment. Explain
how a stoic protagonist's intense resolve, concealed grief or overwhelming relief can
read powerfully without changing personality or inventing a plot event. Do not reduce
an emotionally charged opening to mildly serious faces in ordinary daylight. Quiet
main-story passages may remain restrained when that serves their actual scene.
"""


def enabled(config):
    return config.get("shot_policy") == POLICY


def schema(base, obj, text, items):
    result = deepcopy(base)
    shot = result["properties"]["shots"]["items"]
    shot["properties"].update(
        idea_index={"type": "integer", "minimum": 1, "description": "View ordinal within this exact inclusive source range; restart at 1 for a new range."},
        depicted_source_unit={"type": "integer", "minimum": 1},
        grouping_reason=text(None),
        representation={"type": "string", "enum": ["literal", "system_interface", "thought_visualization", "memory", "symbolic"]},
        performance_direction=text(None),
        text_elements=items(obj(text=text(None), placement=text(None), purpose=text(None)), None),
    )
    shot["required"] = list(shot["properties"])
    return result


def timeline(units, shots, windows, duration=None):
    """Schedule a grouped illustration once, without alternating it per sentence."""
    grouped = []
    for index, shot in enumerate(shots, 1):
        pair = shot["source_start"], shot["source_end"]
        if grouped and grouped[-1][0] == pair:
            grouped[-1][1].append((index, shot))
        else:
            grouped.append((pair, [(index, shot)]))
    lookup, clips, cursor = {c["source_unit"]: c for c in windows}, [], 0.0
    for (first, last), views in grouped:
        cues = [lookup[n] for n in range(first, last + 1)]
        start, end = cues[0]["start_seconds"], cues[-1]["end_seconds"]
        if start > cursor:
            clips.append({"shot": clips[-1]["shot"] if clips else views[0][0],
                          "start_seconds": cursor, "end_seconds": start, "source_units": [], "kind": "hold"})
        timed = [(start, end, views)]
        if all("screen_moment_ids" in shot for _, shot in views):
            anchored = []
            for view in views:
                anchor = view[1]["depicted_source_unit"]
                if anchored and anchored[-1][0] == anchor:
                    anchored[-1][1].append(view)
                else:
                    anchored.append((anchor, [view]))
            timed = [(start if n == 0 else lookup[anchor]["start_seconds"],
                      lookup[anchored[n + 1][0]]["start_seconds"] if n + 1 < len(anchored) else end,
                      group) for n, (anchor, group) in enumerate(anchored)]
        for window_start, window_end, window_views in timed:
            total = sum(float(s.get("duration_weight", 1)) for _, s in window_views)
            position = window_start
            for n, (index, shot) in enumerate(window_views):
                stop = window_end if n == len(window_views) - 1 else position + (window_end - window_start) * float(shot.get("duration_weight", 1)) / total
                clips.append({"shot": index, "start_seconds": position, "end_seconds": stop,
                              "source_units": [c["source_unit"] for c in cues if c["start_seconds"] < stop and c["end_seconds"] > position],
                              "kind": "narration"})
                position = stop
        cursor = end
    if duration and clips and shots and max(s["source_end"] for s in shots) == len(units) and duration > cursor:
        clips.append({"shot": clips[-1]["shot"], "start_seconds": cursor, "end_seconds": duration,
                      "source_units": [], "kind": "hold"})
    for n, clip in enumerate(clips, 1):
        clip.update(clip=n, duration_seconds=clip["end_seconds"] - clip["start_seconds"])
    return clips


def check_layout(shots):
    counts, previous, previous_end = Counter(), None, 0
    for shot in shots:
        pair = shot["source_start"], shot["source_end"]
        start, end = pair
        if end < start or (pair != previous and start <= previous_end):
            raise EngineError("MODEL_SCHEMA", "Semantic groups must be ordered and nonoverlapping; extra views repeat the exact same range")
        if not start <= shot["depicted_source_unit"] <= end:
            raise EngineError("MODEL_SCHEMA", "The depicted source moment must be inside its covered source range")
        counts[pair] += 1
        if shot["idea_index"] != counts[pair]:
            raise EngineError("MODEL_SCHEMA", "View indices restart at 1 for each semantic source range")
        previous, previous_end = pair, end


CORE = """
Adapt the supplied source into COMPLETE, expressive, source-faithful images. In the
main story use the fewest compositions that tell the beat well. The opening has a
different priority: a dense, emotionally forceful cinematic hook, not image-count
minimization. This is semantic_beat_v2, not one-image-per-sentence policy.
AI decides grouping and meaning. Code checks only data/ranges/coverage/canon references.

COVERAGE AND ECONOMY
Default to one image for a sentence. When adjacent sentences describe the same moment,
subject, thought or compatible action, cover them with ONE image and hold it through
their narration. Do not create a new image just because punctuation or a sentence ID
changed. A young face reflected in water AND exhausted eyes are one composition, not
an obligatory face shot followed by an eye shot. A basin-dominant close view can show
the reflected face and weary eyes with the real face kept outside the crop; do not
pack several full views of the same person into one reflection image. Description plus reaction can often
share a frame. Abstract reflection and channel thanks may hold a suitable story image.
Split only when a meaningful change of action, subject, place, timeline, information or
emotional beat actually needs another composition. Do not split every clause, contrast,
listed noun or emotional adjective into a separate image. Preserve all narration.
grouping_reason explains why these sentences fit one moment or why an additional view
is needed. Timing hints are soft; no number forces redundant images or invented events.
This economy rule is primarily for the MAIN STORY. For intro units use purposeful
action/reaction/detail cuts when they reveal different human stakes or source-supported
information. Follow the roughly2-3s rhythm hint flexibly; do not hold most of the hook
on one quiet tableau merely to save an image. A strong face, the threatened relationship
and a decisive object can form distinct useful views of the same source moment. Still
avoid nearly identical duplicates or cuts that only isolate a redundant adjective.

SOURCE RANGE CONTRACT
source_start/end are inclusive source_units.id, never character offsets. They may span
several adjacent supplied sentences. Each next group begins after the previous group;
cover every supplied unit in order, without gaps or partially overlapping groups.
Two justified views of one group repeat its EXACT range with idea_index=1 then2; a new
range restarts at1. Never merge across frozen scene/timeline/location/cast-state changes
or segment IDs (including separate chapters/excerpts of the same kind). A cut can be
needed even within a sentence. depicted_source_unit is
the exact moment within the covered range whose physical state the image depicts.
idea_source_quote is a verbatim unambiguous excerpt INSIDE the FIRST source sentence
of this group; the full covered narration remains linked separately. Return no offsets.

MAKE THE IMAGE SAY THE LINE
Show the defining object/action/concept that the narration names, rather than a generic
face or an empty table. Keep the experiencer visible for thoughts when that clarifies
who is thinking. A thought about exchanging real money, gold and spirit stones can
show the hero visibly weighing that idea, with clearly imagined coins/gold/stones;
it must not imply the poor hero physically owns those valuables. A system activation
should have a recognizable system interface/window, with the named hero's reaction
when useful, instead of only a face listening to an invisible voice.
representation distinguishes physical action, memory, internal thought, system UI and
symbolic visualization. Such visual devices are production interpretation, not new
world events, powers, inventory items or people. Do not register an interface as a
human. Do not turn future knowledge into a character's present knowledge. References
and registry IDs describe the actual people visible, not imaginary extra copies.

"""

TEXT = """SOURCE-SUPPORTED TEXT IS ALLOWED
Use text_elements for concise system notices, important signs, letters or dialogue
when they directly help this source moment. Preserve source meaning and names; put
the exact intended text, placement and purpose in metadata and in the English drawing
prompt as a quoted string. For system activation prefer a clear fantasy UI with the
source system name and a short activation notice. Do not fill the frame with an entire
narration transcript, invent balances/quests/rewards or add arbitrary decorative
lettering, watermarks or labels. Use [] when no useful text belongs here. Correct
typography is not guaranteed by the generator; no extra generation or image QA follows.

"""

OPENING = """OPENING PERFORMANCE
Opening images should be immediately legible and emotionally heightened: emphasize
source-appropriate fear, grief, rage, longing, desperation, resolve or adult romantic
tension through face, gaze, posture, contact, composition, contrast and lighting.
Aim for the full dramatic impact of the moment, not a neutral portrait or a compulsory
smile. Describe specific brows/eyelids/mouth and body tension, not just '100% emotional'.
When the opening's hook is human loss, reunion or desire, foreground a recognizable
human reaction or relationship; a still-life of stones/money alone usually loses its
emotional core. An object insert can complement that anchor. Do not default to 'slightly
tense', 'subtly concerned' or 'restrained' performance for an intense opening. The return
to loved ones after loss may show overwhelming relief, shaken breath or wet eyes rather
than a casual breakfast pose. Such acting interprets the source emotion, not a new event.
Fear can show a caught breath and a trembling grip without inventing an attack; grief
can show wet eyes without inventing a death. Vary intensity with the actual arc.
Allure belongs only to clearly adult characters and a fitting romantic context. Keep
children age-appropriate and never sexualize them or change their age/outfit for appeal.
Do not add blood, injury, fire, lightning or battle as an event merely to make a quiet
scene spectacular. Lighting or clearly nonliteral visual treatment can heighten mood.
Dense opening cuts are useful only when each reveals a distinct meaningful image.

"""

DRAWING = """DRAWING PROMPT
Write the final detailed English rendering instructions ONCE, self-contained for THIS
frame. Include only visible actors and the current instant: composition, shot size,
specific acting/gaze, hand-object contact, setting/materials/light, relevant current
wardrobe and the specified text/mental visualization. Put each visible person's relevant
canonical facial geometry, active hair/age and clothing in this final prompt alongside
the current acting. Identity prose about a habitual restrained mouth or a neutral pose
is not a command to keep that expression. Implement the scene contract's
emotional_direction and visual_focus_strategy as actual directing choices; follow those
specific choices instead of weakening an opening into a generic mildly worried pose.
If a person is stoic, use intense eyes, contrast, camera distance and body tension to
make the emotional stakes visible rather than turning them into a different personality.
The shared scene contract is
author context, not a list of everything that must appear. Offscreen people and later
events must not leak into the drawing. Reference sheets identify people, not screen
layout or expression. One continuous 16:9 color-anime composition, no reference-sheet
grid, unintended duplicate people or portrait inset. A system window or clearly
imagined thought element is part of the designed composition, not another comic panel.
Keep identities, ages, source ranges and the frozen scene contract exact. Use only its
registered physical props/cast; mental illustrations are not literal inventory. Apply
time-qualified costume/injury notes only where the source establishes them. The final
renderer will not append the full scene setup behind your back. Self-check the batch
for redundant cuts, missing meaning, chronology and acting before returning final JSON.
"""

SHOTS = CORE + TEXT + OPENING + DRAWING
