# Delivery policy — 3.7

New projects use deliver_draft_v1 and default to two design/chapter repairs and two final
whole-story rounds. AI reviews remain authoritative about literary findings, but a
literary rejection is advisory for delivery after the repair budget. The engine records
the unmodified verdict, marks draft_with_findings, validates extracted state, commits the
real draft and continues. It does not turn a rejection into PASS.

The full first edition is exported before the final audit. Each final round edits a
separate complete branch with fresh QA/state extraction, audits it and promotes it
atomically. Old editions remain available. A rejected literary judgment can travel
with a complete candidate; invalid structural state cannot be promoted. Two final
rounds are counted durably, including unapplied attempts; resume does not reset them.

COMPLETED_WITH_FINDINGS means all chapters and the ending are present, while the current
editorial verdict or chapter findings still need attention. delivery_report.json keeps
design, chapter and whole-story findings. editorial_ready remains false.

resume --complete-draft upgrades an existing project's operational policy using
temp/completion-policy.json. It changes only completion behavior and repair budgets.
Raw project_config, seed, selected model/provider and revision checksums stay intact.
Old design checkpoints reuse their blueprint and the repair already spent.

Eligible model transport/schema/output errors have at most two automatic technical
recoveries. Repeated upstream outage or filesystem failure cannot create missing prose:
the engine exports available_draft.txt and interruption_report.json with complete=false.
Explicit user pause and structural corruption remain respected. No infinite paid loop,
fabricated text, manually transformed model output or false completion is used.