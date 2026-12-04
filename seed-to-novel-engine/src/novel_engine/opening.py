"""Editorial cold-open guidance, never a code-based content acceptance gate."""

POLICY = "first_listen_cold_open_v2"

WRITE = """
Write the story's cold open for a listener who knows nothing about this world. Its job
is to make the next scene irresistible, not to summarize the book or hide its premise.
Choose the strongest source-supported angle before writing: a concrete impending loss,
an unequal confrontation, a costly choice, a disturbing contradiction or an emotional
promise. Deliver one selected opening, not candidates or your planning process.

Choose the entry moment from the WHOLE completed story, rather than automatically
reusing chapter one's first waking, weather or breakfast scene. Factual caution does
not require a quiet sensory preface. A listener hearing 'the bitter medicine woke him'
has not yet been given the threatened loss. Put the supported conflict or emotional
contradiction in the first line, then orient the person and time without a lore dump.
The hook and chapter one serve different jobs: the hook creates pressure; the chapter
can then establish everyday life with an audible transition. If a later crisis gives
the clearest hook, name its time and return explicitly before chapter one.

FIRST-LISTEN CLARITY: In the first few sentences, establish whose story this is, what
they stand to lose or want badly, and the central obstacle. Name the person before
switching age, lifetime or pronoun. If rebirth/time travel is the premise, say plainly
that the person has returned to the past; 'this time' alone does not explain it. If an
object matters as planted evidence, explain that connection rather than suggesting the
object itself killed someone. Keep mystery around the solution, hidden motive or hard
choice; do not make basic identity, chronology or cause deliberately incomprehensible.

ONE DRAMATIC LINE: Build around one conflict and the relationship or desire that makes
it matter. Use only the names, world terms and mechanics needed to understand that
conflict now. Connect each escalation to the preceding cause; omit competing lore,
subplots and a town/world-saving mission unless central to this particular hook.
Make listeners picture a specific predicament rather than hear generic danger claims.
If the first dilemma resolves early, use it as the entry to a larger dramatic
question the actual story pursues. One grounded detail can carry both. Leave room
for chapter prose to make the handoff instead of adding a second teaser or a synopsis.

TRUTHFUL PRESSURE: The completed chapter prose is authoritative. The seed, outline,
summaries and end-state profiles are orientation, not proof an event occurred on page.
Trace every decisive hook claim to the supplied prose: who caused the loss, which
period a deadline belongs to, what ability actually costs and what the person can know.
A countdown is optional. Use one only when that exact urgency is established at the
hook's chosen moment; never shorten a year into a morning to make the prose exciting.
When a later crisis is the best angle, clearly signal the later moment and the return
to chapter one's earlier time. Do not import a later discovery as the hero's initial
knowledge. If the source cannot support a precise threat, simplify to supported stakes.

RETENTION AND RHYTHM: Make the first spoken line carry a concrete emotional blow,
threat, paradox or consequential desire within roughly five seconds. Then tighten the
same predicament through resistance and an established cost or vulnerability. For an
action/rebirth story favor stirring, urgent, decisive verbs and varied short breathable
clauses; clarity and articulation matter more than shouting, speed or heavy adjectives.
For romance, family, mystery or quiet fiction, derive tension from that genre's actual
stakes. Do not force death, combat, cruelty or a deadline onto every story. Stop at an
earned unresolved choice or approaching consequence before revealing the method or
payoff. A concrete suspended action can work better than a generic 'what will happen?'
question. Do not use an audience question as a substitute for a dramatic situation.

Make the pressure drawable and audible: a person in a predicament, a visible clue or
obstacle, a cost and an unresolved response. Give the image director distinct useful
anchors without inserting camera/FX instructions into spoken prose. Prefer a concrete
deed or decision to 'the danger had already begun'. Visual specificity must retain
the source's real time and causality. Powerful acting, music and extra cuts cannot
rescue an opening whose central conflict remains unspecified.

Aim around 30-45 seconds when the configured narration pace permits; 30-60 seconds is
a flexible production estimate, not a word quota. In Vietnamese, roughly 90-130 spoken
syllable-like units is a useful starting point, not a bound. Write natural Vietnamese
and relationship-appropriate pronouns. Do not rely on pictures, music or TTS acting to
explain the premise. Avoid a scenic preface, greetings, a cast list, ornate lore dumps,
stock hype, forced ellipses, SSML, camera directions and invented canonical gestures.

END-TO-START HANDOFF: hook_text already includes bridge_sentence exactly once. End with
a source-supported unresolved pressure and a natural entry to chapter one. Do not copy
the chapter's first sentence or retell the same premise on both sides of the heading.
The bridge must not pretend a later climax happens during chapter one's breakfast.
Keep the actual chapter prose unchanged. Before returning, read the hook then chapter
one's beginning in order: the transition must retain tension and orient time and person.

Provide five accurate title options and three short thumbnail texts, usually 4-7 words.
Metadata fields are not extra spoken text. No ending spoilers or misleading packaging.
Flag real suitability concerns for human review; never promise monetization or falsify
events to evade an advertising policy.
"""

REVIEW = """
Audit the opening as a first-time listener, not as an editor who already knows the
plot. Can you follow who the central person is, the relevant before/after in time,
the threatened loss or desire and why the obstacle matters, without a screen or lore
glossary? Are you curious about how the person can respond, rather than confused about
what is happening? Trace the hook's decisive claims against the supplied chapter prose,
including any deadline, object used as evidence, power price and knowledge at that
moment. A vivid but unsupported 'one morning left' is a content defect, even if the
wording and duration sound good. A later-moment teaser needs an audible time bridge.
Check whether the hook builds one coherent line of pressure, supplies a concrete reason
to keep listening and withholds the solution. A source-faithful but flat plot summary,
unexplained premise or generic cliffhanger can still need an opening repair. Judge
impact in the chosen genre; never require combat, death or a countdown by default.
Describe each material problem with source evidence and a focused remedy in
framing_issues. For a teaser from a later scene, check who has already left, acted,
arrived or heard a line at the exact moment quoted. A fact true earlier in that
chapter can be wrong immediately before the teased action.
Do not pass solely because the opening is fluent, short or factually
consistent. Duration estimates and stylistic preference alone never reject a hook.

Read the first spoken sentence in isolation: what concrete reason would a new listener
have to stay? A scenic waking, medicine aroma or ordinary breakfast can be accurate and
well written yet still be a weak cold open. If that is the hook's only entry, record a
focused intro framing_issue and use the existing framing repair lane to strengthen it
from the completed source. Check the bridge after that repair, not only the hook itself.
Keep an opening that already earns strong curiosity in its actual genre; no fixed
sentence length, emotion score or extra review loop is required.
When the hook's immediate question closes early, trace how its actual consequence,
mystery or relationship supplies the next reason to listen. If the link is missing
in chapter prose, report it there. Do not enlarge a good hook to list the other arcs.
"""

REPAIR = """
Apply the same first-listen standard when fixing the hook: a clear person and premise,
one concrete source-supported conflict, increasing pressure, an unresolved consequence
and a coherent entry into chapter one. Preserve a strong supported line whenever it
works. If the review identifies confusion throughout the hook, reshape the affected
hook instead of merely polishing its last sentence. Remove unsupported urgency rather
than replacing it with another invented countdown. Use all supplied chapters to check
facts; do not treat the final world state or an old plan as the opening-time reality.
When the finding concerns only the intro, preserve the sound outro and its metadata.
Do not repair chapter-one prose through added exposition in the hook. Return the final
framing objects only; no alternative hooks or reasoning transcript.
"""
