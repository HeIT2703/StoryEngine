# Responses provider compatibility

The text transport pins `explicit_json_contract_v1` for new dispatches. It sends the
same complete role schema through `--output-schema` and in the task prompt before
the task-data suffix. This supports gateways that accept Responses but omit native
Structured Outputs when forwarding. Native schema support remains enabled on
providers such as ProxyPal. No provider-specific branch, model substitution or
additional API-format retry is introduced.

The inline schema specifies literal field names, required fields, types and enum
values. Its full declarations are retained; the transport imposes no new context,
prose, output or time ceiling. Existing task data and source identifiers are preserved.

After completion, only a single complete outer JSON fence may be removed. The raw
final text is saved as `response.raw.txt`, with invalid UTF-8 bytes escaped in the
diagnostic copy. The final message must decode as UTF-8. Decoded response strings
must also exclude U+FFFD, lone surrogates and control characters except ordinary
line breaks and tabs. A rejected response records its field and position. Format
recovery can restore the affected text from context. Normal JSON Schema validation runs:
the parser never guesses `frames` means `shots`, coerces types, fills fields, clips
text or extracts a fragment from an incomplete response. Parsed invalid data is
passed to the existing format-recovery task so the AI can repair the reported fields.
The existing two repair opportunities and semantic/source checks stay authoritative.

An exact pre-upgrade response can be reused only with the same schema, task,
provider, model, effort and other runtime identity, plus verified request/response
checksums. Valid committed outputs are not regenerated. Provider/model changes
cannot reuse another provider/model's transport cache. Exhausted task journals do
not acquire a fresh budget merely because this transport instruction changed.
An older cached response with damaged Unicode is bypassed after verifying its
checksum. An unfinished chapter replaces only previously saved scenes with
damaged text on resume. A completed revision is kept for separate editing.

Completed CLI `Reconnecting... n/m` notices are recorded and accepted when a later
`turn.completed` proves recovery. Authentication/terminal errors, incomplete turns
and unexpected child tool use are still errors. The compatibility layer cannot fix
an upstream 524/529, authenticate model weights, or guarantee literary quality.

Provider switching uses the existing Docker-owned provider and environment-key
configuration. Never put keys in the story, schema or prompt. Switching back to
ProxyPal needs no change to the response contract or role prompts.
