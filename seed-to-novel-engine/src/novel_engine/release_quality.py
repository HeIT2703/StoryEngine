"""Agent craft guidance and release readiness; no semantic scoring in Python."""

from .opening import REPAIR as OPENING_REPAIR
from .opening import REVIEW as OPENING_REVIEW

POLICY = "audio_release_v1"

CRAFT = """
The finished spoken script is the product: assume one ordinary narrator, heard once,
without images, music, actor changes or a later editor filling gaps. Preserve specific
relationships, occupational detail, natural dialogue and earned quiet moments.
Plan the hard middle and ending before expanding the opening. Give decisive acquisition,
disclosure, confrontation and reversal actual choices and resistance on the page; an
unrelated benefactor introduced in a recap is a weak way to fund the solution. Compress
routine time, not the actions that earn a victory. Repeated paperwork must change the
stakes or a decision, not merely certify the same suspicion again.
For each decisive tool, skill or mechanism, establish what the actor learned, from whom
or what experience, what it can do, and the relevant limit before the payoff. Older age
or a broad profession does not imply mastery of every technical discipline. An amount
of wealth is not automatically available power: explain a consequential conversion or
body-capacity limit simply when it matters, without inserting a statistics manual.
Track information separately for each person. Before someone reacts to a secret ability,
show an adequate disclosure, witnessed demonstration or justified inference. A family
trust agreement is not itself a disclosure of how a hidden power works. Secrets may be
kept or revealed according to the story; do not enforce universal secrecy.
Follow important objects physically: original, copy, forgery, sealed exhibit, current
holder, transfer and later use. A new document is possible, but identify it as new; a
copy does not silently gain the original's seal or evidentiary power. Describe a copying,
medical, mechanical or magical action consistently with the world's established rules.
Fantasy may have different technology; do not impose a blanket historical word ban.
For decisive places, connect entrances, exits, routes and travel time. Reusing a mechanism
through a different access point requires a visible connection, not a silently moved node.
Track custody: detention, release, escort and who can physically reach the next scene.
When opponents rely on force, establish why witnesses, trade pressure or legal authority
constrain that force, and when that constraint changes. After a raid, lost asset, exposed
secret or blocked supply line, let the informed opponent react. A long delay needs an
ongoing barrier, changed plan or credible lack of information, not a convenient anniversary.
Use clear names on first reference. In fast action, retain stable audible identifiers for
unnamed people. Prefer a clear speaker cue before a complete utterance when an inserted
tag would split its meaning. System speech needs an audible source. Significant changes
of time/place need natural narration. Avoid unnecessary forward/backward time jumps and
dense lists of similar documents; explain what the clue changes for someone in the scene.
Before returning prose, reread the neighbors for repeated setup, confused subjects and
lost movement. Do not copy an incoming bridge or a preceding sentence into the new scene.
These are craft questions adapted to the genre, not mandatory combat, clocks, twists,
ratios or word counts. Put planned setups in beats; extract canon only from actual prose.
"""

CAUSALITY_AUDIT = """
Act as a continuity and causality editor, independently of prose beauty and emotional
appeal. Read EVERY supplied raw chapter. A plan, summary or intention is not on-page
evidence. Trace the decisive outcome backwards, then reconstruct the actual sequence
for time, geography/custody, important objects, character knowledge, technical skills,
resource limits and opposition/authority. Focus on consequential chains, not trivia.
Return a separate trace for EVERY required domain, including not_applicable with a
reason when appropriate. For each, select consequential before/after states, cite the
actual passages and identify the bridge_evidence connecting them. If no bridge is on
the page, say so rather than substituting an outline intention or a plausible invention.
calendar: check each consequential sub-chain of send/arrival/reply/action times; a
matching final anniversary does not prove that intermediate dates agree. Check delays
against what each side already knows and can do.
geography_custody: prioritize the exact decisive node and a detained person's route to
later action. Compare the location of preparation with the location of final access;
do not replace that test with a less consequential household-location observation.
Distinguish line of sight from a walkable connection. Trace each affected group's
route, direction, physical ability and access at that time, including the plausible
shorter route or the people still depending on a route after it closes.
object_chain: trace each decisive original separately from its copies/other forgeries.
A general statement that copies exist does not prove a specific original returned.
knowledge: contrast earlier private information with later dialogue and decisions by
each relevant person. Cite the actual disclosure, demonstration or justified inference;
mere agreement to cooperate does not disclose a private mechanism.
skill_mechanism: trace the actual origin of decisive technical mastery and powers.
Earlier professional experience is not a source for unrelated expertise.
material_operations: separately inspect how decisive mundane or magical procedures
actually work, including copying/authenticating documents, seals, medicine and tools.
Identify the input, physical action, output and established special rule if needed.
Do not skip an evidence-making procedure because a larger magical battle is more
dramatic. A technical name and an asserted success do not establish function. Respect
the invented world's rules, but do not supply an unestablished magical explanation
for an otherwise ordinary operation yourself.
resource: compare acquisition, depletion, usable limit and later spending without
demanding a statistics manual or assuming all differently sized rewards must differ.
Trace actual permission separately for each use: who gave it, when, for which people
or interval, and whether it still applied when the action started. Separate agreement
at the origin, along the route and at arrival when those are real conditions in the
story. A later confirmation cannot supply an earlier missing decision.
opposition_authority: explain leverage over force, who knows about disruption, what
prevents a response during the elapsed interval, and the physical transfer of control.
For a missing bridge cite the before/after passages that require it. Test actual physical
or magical operations, not merely the presence of their names. Distinguish a contradiction
from an unshown but plausible connection and an intentional unresolved mystery. Explain
why a missing connection materially impairs this outcome. Do not certify an action just
because its result is asserted. Do not ban technology or administrative vocabulary by
genre label; check the established world and the operation actually described.
Check who knows what before each decision, original versus copied evidence, routes to
the same device, forced custody changes, elapsed time and the opponent's available
responses after each disruption. A preparatory mention alone does not prove that the
finale's geography, leverage and execution work. Include major problems together on the
first reading. Do not downgrade a missing victory mechanism because its repair is short.
For a pursuit, follow both parties past the first obstruction and consider alternate
routes or attacks. Match the reach of the victory to what the seed promises. For a
wide change, trace the actual transfer or loss of authority, what prevents its
restoration, and evidence away from the site of the finale. Distinguish ongoing
coercion from harm, cleanup and reparation left after it ends.
Use issue severity for impact, not certainty. uncertain conclusions stay explicit; a
plausible unstated copy or connecting tunnel is not proof of an impossible event.
mode=segment covers only listed raw chapters. Emit evidence anchors for a later editor;
do not pretend unseen scenes were read. mode=synthesis reconciles every segment's traces
and findings, using their actual evidence; a segment's positive verdict cannot erase a
cross-segment discrepancy. Preserve uncertainty when evidence is insufficient.
PASS means no material causal correction is requested. Never reject a length estimate,
quote spelling, optional polish, lack of a villain or a quiet ending. Report in the
requested language. Do not rewrite the story or extract new canon.
"""

CAUSAL_DOMAINS = ("calendar", "geography_custody", "object_chain", "knowledge",
                  "skill_mechanism", "material_operations", "resource", "opposition_authority")

SCRIPT_REVIEW = """
Read the supplied normalized spoken script in playback order: intro, numbered chapters
with their spoken headings, then outro. This is the actual text to be read, not a plan.
In segment mode judge only the listed chapter range and its indicated boundaries;
in synthesis reconcile all reports without claiming unseen text was read directly.
Simulate one listen by a distracted listener. Check the intro-to-first-chapter join for
verbatim or redundant repetition, subject identity, a promised curiosity gap and whether
the actual opening sustains it. Evaluate urgency against the source and chosen genre;
never add a false deadline, death, quote or power price to improve a hook.
Check speaker attribution, system speech, stable labels in action, audible chronology,
similar evidence names, dense numbers, meaningful scene transitions and the final payoff.
Read changes of voice as a single narrator: return from an interruption, changes of
speaker or communication channel, and places or people with similar spoken names.
Check what listeners hear before they must identify a speaker or follow a movement.
Distinguish the artistic ending, a brief reflective coda, discussion and channel CTA.
The coda should leave room for the ending, avoid explaining its moral again, and put
audience address in a separate natural paragraph. Keep the thanks/CTA brief. Pauses are
external metadata, never SSML, ellipses or stage directions in spoken text. Use the
supplied existing boundary pauses; do not claim there is none when the manifest has one.
In grouped reads, segment_local_end is the character offset from that segment's
own start. Pauses in the full or synthesis view use the assembled script's offsets.
Listen for short names that sound like ordinary verbs, unclear pronouns and anonymous
speakers in crowded scenes. Ask for a short cue only where it resolves real ambiguity.
Compare the last spoken scene with the first coda paragraph. Flag a repeated image or
action when hearing it twice would blunt the ending. Judge possible punctuation
trouble as a listening hypothesis unless evidence from the configured TTS is supplied.
Put confirmed framing problems in framing_issues, with scope intro/outro/boundary.
Use repair_kind=text only when spoken wording or paragraph layout must change;
repair_kind=pause means the supplied prose is already adequate and only external
silence needs adjustment. Do not request rewriting to implement a pause you can select
in this response. Needed pauses are production output, not by themselves text defects.
Put confirmed chapter prose problems in body_issues with affected chapter numbers; a
framing editor cannot repair those by adding an explanation in the intro or coda.
Also select needed intro/outro paragraph boundaries for external pauses: one-based
paragraph indices from the supplied paragraph lists, seconds 0.4 to 4.0. [] is valid.
No unnecessary pause after every paragraph. Propose an afterglow before audience address
when the coda needs it. Do not repeat an existing end-of-segment pause as a new boundary.
Report concrete evidence and the smallest coordinated remedy. Minor punctuation and
taste alone do not make the script unpublishable. PASS means no material remaining
issue; generation completeness is separate from release quality. No numeric score gate.
Use the project's counting unit/rate for estimates, never claim real TTS quality,
observed retention, copyright clearance or YouTube approval from a TXT alone.
""" + OPENING_REVIEW

FRAMING_REPAIR = """
Repair only the supplied intro and outro against the assembled-script review. Return
both complete structured framing objects, preserving sound portions and packaging.
Make the smallest change that fixes each finding. A duplicated bridge normally needs
only that bridge changed or removed; do not replace a sound opening threat with a calm
premise summary. Preserve the source-grounded first-five-seconds impact, selected tone,
unresolved question and spoken rhythm unless the review identifies a defect there.
Do not alter chapter prose or conceal a body defect with a new introductory explanation.
The body is authoritative: no invented stakes, quotations, time limits or events.
Name the central person before an ambiguous pronoun. Make the hook a compelling source-
grounded question or unresolved choice, not a synopsis of the full plot. The bridge
belongs exactly once in hook_text and must not copy chapter one's first sentence.
Keep emotional aftermath, audience question and brief CTA in distinct natural paragraphs
when their change of address needs it; do not retell the ending or add a sequel.
No production directions or pause tags. The next review supplies external pause metadata.
This is one of at most two framing corrections, not an extra whole-story writing round.
""" + OPENING_REPAIR


def enabled(config):
    return config.get("release_review_policy") == POLICY


def with_release_guidance(context, config):
    if enabled(config):
        context["release_standard"] = {"policy": POLICY, "craft": CRAFT}
    return context


def release_review(store):
    """Read agent results, with no calls or inferred literary decisions."""
    if not enabled(store.config()):
        return None
    from .framing import current_framing

    framing = current_framing(store)
    report = framing.get("release_review") if framing else None
    if report:
        from .util import digest, dumps

        actual = digest(dumps({k: framing[k] for k in ("intro", "outro")}))
        if report.get("framing_sha256") != actual:
            return None
        if report.get("pause_plan_sha256") != digest(dumps(framing.get("pauses", []))):
            return None
    return report


def release_ready(store):
    if not enabled(store.config()):
        return True
    report = release_review(store)
    return bool(report and report["effective_verdict"] == "PASS")
