# ADR 0011: Report the operation that stopped attribution collection

- Status: Accepted
- Date: 2026-11-29
- Decision owner: Lloyd Smart
- Amends: [ADR 0010 publication boundary](0010-selector-footprint-attribution.md#provenance-audience-and-retention)

## Evidence and decision

The first authorised attribution run produced no artifact. The paired-build
and collection steps both failed. The investigation reproduced several collector
defects on synthetic PC fixtures. The actual cause remains unknown, and the
selector overflow remains unconfirmed for this run. The bare failure status
cannot identify the operation that stopped collection. [Failed run 46308888520, attempt 1](https://github.com/lloydsmart/wii-netdisc/actions/runs/46308888520/attempts/1)

On 29 November 2026 the owner approved exactly one collector failure-status
line in the hosted workflow log when the whole file is withheld. Only after
verifying both the approved dispatch and its detached checkout may the
collector report `evidence-withheld TOKEN`. The dictionary is exhaustive.

| Token | Operation that stopped |
| --- | --- |
| `journal` | Collection stopped during private journal, record or workflow-footer binding, before side-specific replay. |
| `stock-replay` | Collection stopped during stock producer-record verification or inspection replay. |
| `selector-replay` | Collection stopped during selector producer-record verification or inspection replay. |
| `comparison` | Private replay completed, but collection stopped during reproduction checks or accounting. |
| `publication` | Comparison returned, but final validation, isolated file creation or readiness handoff failed. |

A token identifies only the operation. It establishes neither the underlying
cause nor a measurement verdict. Emit the bare `evidence-withheld` for
pre-authorisation or unclassified failures. Select the complete line from
fixed project strings. An unrecognised value falls back to the bare line
and must never reach public output.

## Disclosure boundary

The owner accepts disclosure of these five operations to the hosted
workflow-log audience. The status line falls outside the artifact's 30-day
retention contract. Log access, retention and retained copies may differ.

All other ADR 0010 restrictions apply. Keep arbitrary exception messages,
extracted strings, raw source, commands, paths, logs, maps, objects, archives,
binaries, disassembly, instructions, literals and raw relocation evidence
out of public diagnostics. The sole artifact file remains `attribution.jsonl`
with its twelve record types, existing fields, 8,192-row and 1 MiB limits,
accepted audience and 30-day retention. The amendment adds no artifact
fields, record types, files or further diagnostic categories.

## Implementation and acceptance

Signed submission and merge of this amendment precede separate authorisation
for implementation. The separately scoped PC-only collector repair fits
within ADR 0010. It must preserve evidence validation and distinguish a
contradicted affirmative claim, a verified historical mismatch and unresolved
evidence.

Require PC-only tests through the actual collector entry point and the
workflow-facing failure handler. Exercise each token, the bare fallback,
pre-authorisation rejection, an unexpected exception, readiness-handoff
failure and attempted arbitrary-string injection. For each failure assert
the failure exit status, exactly the permitted public line, no other
collector output reaching the public log and no eligible artifact upload.

Measurement inputs and approval gates remain as decided in ADR 0010. The
first execution consumed its approval. Either ARM build requires independent
implementation review, signed submission and merge, and fresh owner approval
for a new first manual dispatch at that exact merged SHA. R0 remains open
and the hardware recovery gate remains closed.
