# Feasibility plan

Status: **in progress**.

See the [disc-read and IOS networking note](r0-01-r0-02-source-investigation.md)
for the R0-01 read path. The [IOS57 v5918 wired TCP lifecycle note](r0-02-r0-03-ios57-v5918-network-lifecycle.md)
traces the GX cleanup helper and game-side cleanup and compares both R0-02/R0-03 connection owners.
Neither owner's access after handoff is verified. The original IOS encrypted-read
internals, the transport placement decision and the R0 exit criteria remain open.

## Objective

Determine whether a reusable Wii runtime could provide read-only disc access over
wired Ethernet using NBD and d2x. Preserve the historical preference for standard
protocols, existing frontends and ISO-first scope, while allowing an evidence-based
no-go result or a different architecture.

## Milestone R0: Source-level feasibility

| ID | Question | Required evidence |
| --- | --- | --- |
| R0-01 | Where can disc reads use an alternative backing store? | Pinned d2x revision; traced call path, offsets, alignment and errors |
| R0-02 | Is networking available in the relevant IOS context? | Source dependencies, lifecycle, privilege and concurrent-use constraints |
| R0-03 | Where could the transport live? | Compare DIP integration and a separate module against memory, IPC and scheduling evidence |
| R0-04 | Can a bounded read-only NBD client interoperate? | Current primary protocol specification and server source; negotiation, read semantics and failure handling |
| R0-05 | What are the legal/provenance and toolchain prerequisites? | Upstream licence inventory, source provenance and build requirements, without installing tools |
| R0-06 | What would a safe experiment measure? | Proposed synthetic-data read test, failure cases, resources and success criteria |

Read the historical archive first for intent, then independently inspect primary
sources. Pin exact revisions and record links; old chat citations are leads only.
The two PC-only stock DIP builds under [ADR 0003](../docs/decisions/0003-stock-dip-build-strategy.md)
measured 1,484 bytes of contiguous executable headroom for R0-03 and R0-05.
[Stock footprint and repeatability results](d2x-build-baseline.md)

The merged [ADR 0004 fixture simulation](fixture_sim/README.md) tested ownership,
deadlines, arming and observation under injected events for R0-06. Its evidence
covers only the modelled transitions.

**Experimentally verified (R0-03, 27 November 2026).** The first owner-approved
PC sizing run under [ADR 0005](../docs/decisions/0005-experimental-dip-sizing-link.md)
matched the historical stock control. The complete outer-hook TCP probe
attempted to occupy 12,128 bytes of the 8,192-byte executable region.
The corroborated 3,936-byte overflow stops this design at link time.
Modified static RAM fit and runtime feasibility remain open.
[Experimental DIP sizing results](experimental-dip-sizing-results.md)

The [separate IOS service placement study](separate-ios-service-placement.md)
identifies an MLOAD-started worker as a candidate for R0-02/03/05/06.
Exclusive memory, caller permissions and bounded handback remain open.

**Experimentally verified (R0-03, 28 November 2026).** The first owner-approved
ADR 0006 link reproduced the stock control. The complete DIP adapter shared
by the placement candidates attempted to occupy 16,400 executable bytes and
overflowed by 8,208. Its attempted span exceeded the direct probe's by 4,272
bytes. Both complete diagnostics therefore stop at the stock executable limit.
The failed adapter link leaves static RAM fit and retained paths unverified.
[ADR 0006](../docs/decisions/0006-dip-adapter-sizing-link.md) · [Experimental adapter sizing results](experimental-adapter-sizing-results.md)

**Source-verified (R0-01/02/03, 28 November 2026).** The stock DIP WBFS
client sends the storage service a six-byte disc selection, then reads by
logical word offset and byte length. The fragment client instead requires
USB or SD initialisation and reads device sectors. GX normally builds the
fragment list from local storage on d2x. On IOS57 v5918 both device names
share one EHCI/SDHC dispatch thread and its watchdog.
[Storage interface contracts and dependency diagrams](storage-integration-architecture.md)

**Selection finding (R0-01/03, annotated PC histories, 28 November 2026).**
Two images with the same six-byte ID can present identical USB root, WFS OPEN
and READ requests yet require different bytes. This rejects request-only
routing. Configuring an immutable export before the setter still allows a
competing same-ID open to take a next-open reservation. Recognising DI alone
also admits a competing setter through DI. A one-game launch interval could
preserve stock DIP only with enforced admission at DI and storage, trusted
configuration and retirement of stale requests. After an ambiguous restore is
refused, a fresh authorised local decision needs that same exclusion before
local reads can resume. Provider-side selection remains unresolved.
[Annotated histories and counterexamples](wbfs-provider-selection-study.md)

**Next research task.** Seek target-specific evidence for who can submit or
retain a DI setter and what provenance the USB RM receives on root open,
including the first DI request during remount. Require an identified enforcer
before crediting the restricted interval. A validated DIP device choice now
merits source investigation because local and virtual opens would address
distinct endpoints. Export authority, lifetime and executable cost remain open.
Owner review covers the restricted launch environment, refusal of ambiguous
restore and which evidence to pursue next.
[Selection decision and next evidence](wbfs-provider-selection-study.md#decision-and-next-evidence)

Fakemote demonstrates retaining an original IPC message and acknowledging
it after data publication. Safe deferred WFS replies, continued EHCI/SDHC
and watchdog progress, Ethernet dependencies and game-network lifecycle on
IOS57 remain open. [Fakemote pending/ready helpers](https://github.com/xerpi/fakemote/blob/ad985238dc0716c1f28826eef9b9366689914011/source/main.c#L213-L303)

Architecture selection and further implementation require a separate decision.
R0 remains open and the hardware recovery gate remains closed. Upstream
build scripts remain outside R0 except for the measurements scoped by
ADRs 0003, 0005 and 0006.

### Exit criteria

- A written source map and claim ledger covering R0-01 through R0-06.
- Explicit supported findings, unknowns and contradictions.
- A proposed ADR comparing viable approaches, or explaining a no-go conclusion.
- An implementation estimate expressed as uncertainty and dependencies, not a promise.
- An owner review before any implementation or toolchain/hardware task begins.

## Candidate later proof of concept

This is a proposal, **not current authorisation or a demonstrated capability**:

1. Validate bounded, read-only byte-range requests against synthetic server data,
   including truncation, disconnects, invalid offsets and timeouts.
2. After a separate hardware plan and explicit approval, assess one authorised raw
   ISO over wired Ethernet from a standard, unmodified NBD server.
3. Record the exact environment, observed behaviour and limitations.

Direct WBFS support, game/export discovery, GUI work, RetroMount integration and
advanced caching are outside that first proposed experiment. Do not set performance
or compatibility promises before measurements.
