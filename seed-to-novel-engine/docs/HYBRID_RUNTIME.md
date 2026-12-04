# Sol writing with separate bulk providers

The approved `sol-medium-proxypal-luna-v1` profile is an external, secret-free JSON file
selected by `STORYENGINE_ROUTING_FILE` in Docker. A uses NTT `gpt-6.1-sol/medium` for
planning, prose, chapter literary QA, opening and whole-story selection/audits. State
extraction/repair and outro use ProxyPal `gpt-6-luna/high`. Chapter QA stays on Sol until
a matched evaluation supports moving it. NTT Luna is an optional unactivated backup.

Every route resolves provider ID, endpoint, env-key name, model and effort in a request
local copy. Workers never rewrite shared auth/config or silently charge NTT for ProxyPal
work. Actual route metadata stays in cache/usage receipts. Mixed-provider token totals
are split by provider/model/effort; a single provider price is not applied to a mixed bill.
The explicit profile overrides legacy uniform effort; without it old routing is retained.

New projects initialized with this profile pin `character_field_patch_v1`. The separate
`state_extractor_patch_v1` contract uses null for a character status field that is unchanged
from exact committed canon. Code copies that known field mechanically. New characters
must have complete explicit status; empty skill arrays are real replacements. The raw
agent patch is preserved. Current chapter text plus complete prior canon is used instead
of resending every earlier chapter for extraction; no source history is deleted from disk.
Existing projects retain their old state contract and accepted checkpoints.

Writer/editor instructions emphasize purposeful setup, changing pressure, distinct voices,
protagonist initiative and local payoff. They must retain costs and consequences without
turning every speaker into a safety manual. Quiet affection remains appropriate to genre.

Do not rewrite a completed A to resume B. The A+B runner verifies the exact spoken-script
hash and source-bound handoff, then skips completed A. HTTP upstream failures preserve the
same task and do not open the content-failure circuit. Format/content corrections retain
their two opportunities. Network waiting does not consume them or create invented output.
