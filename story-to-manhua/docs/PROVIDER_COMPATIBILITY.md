# Responses provider compatibility

The text transport pins `explicit_json_contract_v3` for new dispatches. It sends the
same complete role schema through `--output-schema` and in the task prompt before
the task-data suffix. This supports gateways that accept Responses but omit native
Structured Outputs when forwarding. Native schema support remains enabled on
providers such as ProxyPal. No provider-specific branch, model substitution or
additional API-format retry is introduced.

The inline schema specifies literal field names, required fields, types and enum
values. It also sends a role-specific operational brief, a complete, locally schema-validated example and a filling
guide for every field, using the actual task's registry and global source IDs.
An example is a shape illustration, never a ready-made answer. Schema nodes are
independent JSON values: binding variant enums must never alter character or scene
IDs. Nested repair tasks and task-file transport use the same original-task registry.
Its full declarations are retained; the transport imposes no new context,
prose, output or time ceiling. Existing task data and source identifiers are preserved.

After completion, only a single complete outer JSON fence may be removed. The raw
final text is saved as `response.raw.txt`. Normal JSON Schema validation still runs:
the parser never guesses `frames` means `shots`, coerces types, fills fields, clips
text or extracts a fragment from an incomplete response. Parsed invalid data is
passed to the existing format-recovery task so the AI can repair the reported fields.
The existing two repair opportunities and semantic/source checks stay authoritative.

An exact pre-upgrade response can be reused only with the same schema, task,
provider, model, effort and other runtime identity, plus verified request/response
checksums. Valid committed outputs are not regenerated. Provider/model changes
cannot reuse another provider/model's transport cache. Exhausted task journals do
not acquire a fresh budget merely because this transport instruction changed.

Completed CLI `Reconnecting... n/m` notices are recorded and accepted when a later
`turn.completed` proves recovery. Authentication/terminal errors, incomplete turns
and unexpected child tool use are still errors. The compatibility layer cannot fix
an upstream 524/529, authenticate model weights, or guarantee literary quality.

Provider switching uses the existing Docker-owned provider and environment-key
configuration. Never put keys in the story, schema or prompt. Switching back to
ProxyPal needs no change to the response contract or role prompts.
