# Novel4.7 execution

New projects pin `editorial_execution=parallel_snapshot_v1` and
`revision_policy=paragraph_edits_v1`. Old project configurations are not rewritten.

The audio reader and causality reviewer receive the same complete immutable manuscript
and run independently. Each response is cached by its complete role/context hash;
results are merged in a deterministic order on the coordinator. A failed lane does not
discard the other lane's completed cache. Ledger transactions and provider error metadata
are safe across the two threads. A project still has one owning engine process.

For a final chapter repair, the AI receives every current paragraph with a stable ID,
the complete prior-history context and the following original passage. It returns
ordered disjoint paragraph ranges and replacement prose. No character ceiling applies.
It may replace a wide range or the whole chapter when structural repairs require it.
Code rejects unknown/overlapping IDs, applies replacements exactly and evaluates no
literary content. Full literary QA and actual-prose canon extraction run on the result.
The two whole-story repair rounds, full manuscript audits and original/candidate agent
selection are retained. Less unchanged output is transported without discarding source.

Operationally, start one engine command in the authorized Docker workspace. Consume
native progress/status outputs; do not launch another runner or ask a model to interpret
every heartbeat. Report meaningful stage completion, errors and final usage. Desktop
observer quota and Docker model quota are separate. No timeout is added by this workflow.
