# ADR 0016: Qualify the measured B-005 implementation on one original Wii

- Status: Accepted by Lloyd Smart on 6 December 2026 after independent review
- Decision owner: Lloyd Smart
- Target: One original Wii, IOS57 v5918, d2x-v11-beta3 and one identified wired adapter

## Decision

Retain the [measured B-005 EHCI and stock DIPP](../../research/experimental_ehci/fifth-b-attempt.md).
The first target milestone is one independently verified post-bind known-byte
read through stock DIPP and NBD, followed by verified recovery. This decision
establishes the qualification sequence. Console access, private input access,
development, packaging, installation and execution each remain subject to the
approvals below. R0 remains open and the hardware recovery gate remains closed.

Keep one absolute publication deadline from admission through all subreads and
retries. Expiry wins. Only the dispatcher may publish a complete, matching
result under an exclusive caller loan. Preserve close ordering, restore and
flush provisional writes before failure handback, and attempt one final reply.
An ambiguous acknowledgement pins its loan and ends the session. Release
controller backing only after confirmed DMA retirement. Uncertain retirement
requires terminal quarantine. A disjoint WFS refusal can precede worker retirement.

The independent observer records the deadline, late negative receipt and any
reply missing at the approved finite observation limit. A missing reply at
cutoff fails the diagnostic trial. Preserve the loan and stop. Controller poll
thresholds leave IOS sleep, dispatch and IPC delivery latency unresolved.
Select the diagnostic limit before execution from the operator's tolerated
blocked time and recovery plan. No production grace period is selected.
[Experiment A](../../research/experimental_ehci/second-attempt.md) remains failed
at 57/58 under [ADR 0015](0015-experiment-a-nbdkit-pin.md). B remains inconclusive.
Changing either experiment's acceptance rules requires a separate decision.

## First positive session

1. Start independent supervision before experimental IOS startup. The reviewed
   SD client plan must identify how the client establishes the final IOS instance,
   native NAND, exclusive first DI access, absence of competing openers and
   queued setters, and retirement or isolation of prior producers. Before first
   DI access require verified absence of saved disc state and either absence of
   `/sys/ffs.cfg` or a complete mode-zero record. Unreadable or uncertain state
   stops the session. Initialise DI with WFS locked, both additive offsets zero,
   unknown disc type and FRAG clear. Exclude optical media and local disc backing.
2. Witness controller startup, dispatch and successful first-root discovery of
   the expected wired adapter. Confirm fresh traffic at the fixed wired peer.
   PREPARE verifies the immutable named read-only synthetic DVD5 export, size,
   header and sample. Require READY, ARM once and issue exactly one stock
   `0xF4` device-1 setter with the expected six-byte ID. Require WFS OPEN zero,
   raw outer DI success 1, WBFS-only selection and BOUND on the original control
   acquisition. A failed or ambiguous setter ends media access.
3. Require successful disc identification and the expected DVD5 layer probe
   (2,048 bytes at word 0x47000000, negative range result and zero NBD reads for
   that probe). Then issue a normal in-range raw read through `/dev/di` on the
   healthy binding. Predetermine a nonzero synthetic pattern and a range
   disjoint from all PREPARE and identification wire ranges, including aligned
   fetches. Require DI success, exact bytes in a prefilled caller buffer and
   intact guards. Independently match the caller record to the fixture oracle
   and post-bind NBD READ offset and extent on the bound connection.
4. Stop after the read or on the first unexpected status, mismatch, ambiguity,
   loss of trace or hang. The operator must be able to retain the last milestone
   off-console and stop and recover with the client, EHCI, network or SD logging
   blocked. Record independent known-good boot and verify the expected recovery
   environment. Missing read attribution or recovery evidence leaves the milestone
   unverified. The session ends before title handoff or deliberate fault injection.

[ADR 0014 launch contract](0014-stock-dipp-ehci-network-backend.md#launch-contract-to-model) ·
[Pinned stock WFS client](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c)

## Separate owner approvals

| Stage | Decision required |
| --- | --- |
| Recovery readiness | Authorise a desk inventory for the identified console. Obtain specific approval for necessary console checks. Verify a console-matched private backup, independent boot route, isolated slot outside boot and recovery dependencies, external observation, stop and rollback procedure before installation. |
| Private inputs | Approve exact inputs, provenance, digests, authorised access and handling before acquisition or inspection. |
| Package and SD client | Approve test-slot package and minimal trusted SD client development against the reviewed launch and recovery contract. |
| Completed artifacts | Approve independent verification of package identity, slot and content manifest, client digest and extracted EHCI and DIPP byte identities. Instrumentation can change footprint and timing. Any instrumented EHCI needs its own identity, placement assessment and separately attributed results. |
| Installation | Approve the verified package for the named console and isolated slot. |
| First positive read | Separately approve one session bound to console, package, client, export, diagnostic observation limit, evidence plan and recovery procedure. |
| Later experiments | Review the positive-read and recovery record first. Separately qualify a guarded maximum 32,768-byte read at a non-sector-aligned word offset. Each deliberate bulk overlap, timeout or late-completion experiment needs its own hypothesis, limit, stop conditions and execution approval. |

Later observations should correlate actual controller occupancy and retirement,
dispatch resumption, IPC acknowledgement and caller receipt. Verify cache guards
and worker and caller lifetimes alongside adapter progress, heap, stack and IOS
object use. Target results apply to the exercised configuration.
