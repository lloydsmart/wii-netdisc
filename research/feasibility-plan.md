# Feasibility plan

Status: **Paused under [ADR 0017](../docs/decisions/0017-strategic-pause.md)**.
R0 remains open and the hardware recovery gate remains closed. The objectives,
results and exit criteria below are retained for any separately approved
resumption. RiftWii evaluation requires its own approval.

See the [disc-read and IOS networking note](r0-01-r0-02-source-investigation.md)
for the R0-01 read path. The [IOS57 v5918 wired TCP lifecycle note](r0-02-r0-03-ios57-v5918-network-lifecycle.md)
traces the GX cleanup helper and game-side cleanup and compares both R0-02/R0-03 connection owners.
Neither owner's access after handoff is verified. The original IOS encrypted-read
internals, the transport placement decision and the R0 exit criteria remain open.

## Objective

The first test of a reusable Wii runtime is whether one unmodified game can
read an explicitly selected raw ISO over wired Ethernet through standard
read-only NBD and d2x. The owner
permits replacing local game loading in the experimental cIOS. A
small trusted launcher is acceptable. Preserve USB/controller and SD services
needed for Ethernet and launch. Existing frontend integration can follow.

**Recommended PC experiment (2 December 2026).** Repurpose the USB WFS disc
provider inside EHCI and keep DIPP byte-for-byte stock. Test the real DIPP
client and replacement dispatcher with a pinned nbdkit server, then size one
matched stock/replacement EHCI pair against the stock control's occupied LOAD
pages. Report the supported read size and peak live resources alongside the
static spans. The owner accepted ADR 0014 on 2 December 2026 after independent re-review.
FRAG remains an alternative. The ADR 0013 selector retains its successful
static-fit verdict as a fallback. R0 remains open and the hardware recovery
gate remains closed. [Replacement investigation](stock-dipp-ehci-replacement.md) ·
[Accepted experiment and approval gates](../docs/decisions/0014-stock-dipp-ehci-network-backend.md)

## Milestone R0: Source-level feasibility

**Experimentally verified on PC (3 December 2026, R0-04).** Stock DIPP read
the named read-only export through the EHCI provider, including across 4 GiB.
In the second attempt nbdkit correctly refused the missing export and kept
serving. All 40 non-scheduling trials and 17 of 18 scheduling trials passed.
A failed its strict deadline under synchronous controller load.
[Second A attempt and evidence identities](experimental_ehci/second-attempt.md)

**Experimentally verified on PC (3 December 2026, R0-03).** The second
Experiment B pair linked and converted. The collector stopped at replacement
stack alignment. Independent review failed placement because the 18,536-byte
executable occupied a fifth page in both address spaces. The stock executable
occupied 16,256 bytes in four pages. Both writable LOADs occupied the same
pages. Revised footprint and peak simultaneous demand await evidence.
[First B attempt](experimental_ehci/first-b-attempt.md) ·
[Second B attempt and attributed sizes](experimental_ehci/second-b-attempt.md)

**Experimentally verified on PC (5 December 2026, R0-03/06).** B-003
collected a matched pair. Independent review passed placement at 15,992
executable and 96,640 writable bytes with zero added physical or virtual
LOAD pages. The 12,288-byte startup stack is eight-byte aligned. The
module-frame bounds are 408 bytes on the dispatcher and 368 on the worker.
Overall B-003 was inconclusive. Review identified a USB retirement defect
and unresolved IOS resource costs.
[B-003 review and measurement identities](experimental_ehci/third-b-attempt.md) ·
[Retirement mechanism and fixture](experimental_ehci/README.md#usb-transfer-retirement)

**Experimentally verified on PC (B-004, R0-03/06).** Both EHCI links and
conversions succeeded. The collector correctly rejected the replacement's
fifth executable page. Its 16,488-byte executable exceeded B-003 by 496 bytes
and the stock four-page ceiling by 104. Writable occupancy stayed at 96,640
bytes. Independent review bounded the module frames at 416 dispatcher and
368 worker bytes and found that `async_status` sampled USBSTS only once.
The B-004 approval is consumed. One compile-only revision restored fresh
polling. Replaying the map with its object sections projects 16,360 executable
bytes. Placement needs a new matched pair. External IOS resource costs and A's synchronous acknowledgement deadline
remain open. [B-004 review and measurement identities](experimental_ehci/fourth-b-attempt.md)

**Experimentally verified on PC (6 December 2026).** [B-005](experimental_ehci/fifth-b-attempt.md)
passed static placement, production reachability and module-owned resource review.
External IOS capacity and lifetimes leave B inconclusive. [ADR 0016](../docs/decisions/0016-b005-target-qualification.md)
sets a separately gated qualification sequence for one original Wii. Its
first stage, a recovery-readiness inventory, still requires owner approval.
R0 remains open.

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

**Source-verified (R0-01/03, 28 November 2026).** A deliberate WBFS selection
and a saved WBFS reopen are the two DIP callers of the device table. A third
endpoint could distinguish virtual from local opens while retaining the WFS
OPEN/READ interface, the body of `WBFS_Read` and the existing u32 saved device.
FRAG wins on read even when WBFS is set. The stock setter also retains the old
disc type and offsets. A DVD5 bound can reject the next disc's layer probe
before it reaches storage. A failed WFS OPEN can leave a root fd, and the
stock close discards its result. Stock READID inspects its output after a
positive read status, so an unexpected positive failure can expose stale magic.
[Minimal DIP selector assessment](minimal-dip-selector-assessment.md)

**Accepted ADR 0007 (R0-03/06).** Keep the
selector within `wbfs.c`, `wbfs.h` and `plugin.c`. At successful virtual bind,
clear both offsets and set the disc type to unknown before admitting reads.
WFS OPEN requires zero. Only a committed virtual selection returns 1 directly
from the outer hook. WFS READ requires zero for a complete coherent read and
a negative result for failure. Convert unexpected positive virtual statuses
to a negative error. The mapping of forwarded inner results through original
IOS57 remains unverified.

Make failed virtual acquisition, ambiguous ownership and refused virtual
restore terminal for the current IOS instance. A close result, later setter or
reset cannot establish retirement. The provider must isolate old work, and the
launcher must independently establish a trusted fresh start. The decision covers
this one-game restriction, compatible reloads, experimental allocation and
execution approval. Exercise both real dispatchers in a small PC fixture, then
measure the complete selection, checked offset arithmetic, geometry, signed
status, close and refusal paths against the 1,484-byte executable budget.
Compiling either matched ARM input needs a fresh owner-approved dispatch
for the exact reviewed merged implementation SHA. Stock-DIP configuration
remains an unresolved alternative.
[Accepted selector sizing decision](../docs/decisions/0007-minimal-dip-selector-sizing-link.md) ·
[Experiment and acceptance criteria](minimal-dip-selector-assessment.md#footprint-and-proposed-acceptance-criteria) ·
[Stock-DIP alternative](wbfs-provider-selection-study.md#decision-and-next-evidence)

**Accepted ADR 0008 (R0-03/06).** GX supplies its local FRAG list by indirect
address. The selector must reject structural errors before forwarding or closing
a route. For valid local initialisation the caller supplies coherent, readable
list storage through the synchronous copy. Every virtual state refuses FRAG
before list access, close or forwarding. Resuming PC implementation requires
independent review and merge of the amendment followed by separate
implementation authorisation. [Legacy FRAG caller contract](../docs/decisions/0008-legacy-frag-caller-contract.md)

**Accepted ADR 0009 (R0-03/06).** A saved local mode combining FRAG with
another bit lacks the list needed for restoration. Refuse before disc storage
access, continue independent FFS setup and preserve the local refusal tuple
across a permitted save and compatible reload. Require native fixtures driven
by real setters and saves, with valid WBFS and exact-mode FRAG controls.
Implementation remediation requires independent review and merge of ADR 0009
followed by separate authorisation.
[Ambiguous local restoration decision](../docs/decisions/0009-ambiguous-local-restoration.md)

**Experimentally verified (R0-03, 29 November 2026).** The first approved
link of the complete ADR 0007 selector with both amendments reproduced the
stock control and attempted to occupy 8,932 executable bytes. Its growth of
2,224 bytes exceeded the available 1,484 by 740. The partial map placed
246,976 bytes in static RAM, 64 above stock. The failed link leaves final RAM
occupancy, retained instructions and complete static fit unverified.
[First selector sizing result and comparison](experimental-selector-sizing-results.md)

**Source study (R0-03, 29 November 2026).** The two dispatchers repeat some
forwarding and read-validation work. The retained measurements do not identify
enough removable code to justify a 740-byte reduction candidate. Obtain
separately authorised per-function accounting of the measured inputs before
choosing an optimisation or revisiting placement. The architecture remains open.
[Selector footprint reduction study](selector-footprint-reduction-study.md)

**Accepted ADR 0010 (R0-03/05).** Check historical archive identity, fresh
archive equivalence and historical recorded placement separately. Placement
requires every historical loose object and the exact raw selector partial
map. Reconcile all 6,708 stock and 8,932 attempted selector executable bytes,
including any unidentified remainder. Compare direct-call relocation counts
for the running-title and ES-save gates by input section. A witnessed range
total below 740 leaves the saving open if unresolved bytes could decide it.
On 29 November 2026 the owner accepted both the independently reviewed
measurement contract and the provenance and public disclosure terms. Signed submission
and merge precede separate PC-only implementation authorisation. Dispatch
and independent interpretation have their own gates.
[Matched selector footprint attribution](../docs/decisions/0010-selector-footprint-attribution.md)

**Accepted ADR 0011 (R0-03/05).** The first attribution run produced no
artifact and its failure cause remains unknown. The owner approved five fixed
workflow-log tokens identifying where collection stopped. Signed submission
and merge precede separate PC-only implementation authorisation. The consumed
measurement approval does not carry forward.
[Attribution failure diagnostics](../docs/decisions/0011-attribution-failure-diagnostics.md)

**Accepted ADR 0012 (R0-03/05, 30 November 2026).** The second hosted
attribution run reported `evidence-withheld comparison` after journal replay.
Neither attempt published an artifact or confirmed reproduction of the
historical overflow. The owner accepted one separately approved matched build
in isolated local Linux so the owner and authorised Codex session can diagnose
the failure against retained private evidence. Read-only replay can use the
same outputs repeatedly. Signed ADR submission and merge, separate tooling
authorisation, review of the tooling and execution plan, and explicit build
approval precede execution. Local results carry local provenance. Hosted
publication and dispatch still follow ADRs 0010 and 0011.
[Private attribution diagnostics](../docs/decisions/0012-private-attribution-diagnostics.md)

**Local attribution and placement review (R0-03/05, 30 November 2026).**
The owner-reported local pair reproduced both historical placements with zero
executable residual. The optimisation assessment remains uncertain. The two-page
ownership review supports a static rebalance experiment. The owner accepted
the measurement and disclosure terms of [ADR 0013](../docs/decisions/0013-dip-rebalance-sizing.md).
Implementation, preparation and execution each require separate approval.
Original IOS57 mapping and lifetime remain open. [Placement findings](selector-footprint-attribution.md#local-result-and-placement-follow-up)

**ADR 0013 static fit and runtime evidence (R0-03/06, 1 December 2026).**
The complete ADR 0013 selector occupied 8,932 executable and 246,976 writable
bytes, leaving 3,356 and 11,072 bytes respectively. Independent placement and
retained-instruction review passed. The layout identifies two affected
MEM2 pages. The source traces include a stack-local configuration header,
a separate BSS fragment list, physical-read outputs and DI sector scratch.
Their physical destinations and overlap with either page remain unverified.
Ownership, normal base-DI instruction fetch, startup writes, alias coherence,
live caller stack margin and retirement before reuse remain open on IOS57 v5918.
[Merged ADR 0013 result](dip-rebalance-sizing-results.md) ·
[Runtime placement claim ledger](ios57-v5918-dip-runtime-placement.md)

**Public target records (R0-03/06, 1 December 2026).** A Wii SysCheck report
lists IOS57 v5918 and a base-57 d2x-v11-beta3 slot. It supplies no allocation
record for physical `[0x1383f000, 0x13840000)`. The public memory maps,
reload timings and d2x reports examined identify no incompatible requirement
on that page during DIP loading or execution. Ownership remains open.
Reopen the search if a specific allocation record or trace surfaces.
[High-page evidence and search limits](ios57-v5918-high-page-evidence.md)

**Observer feasibility (R0-03/06, 1 December 2026).** No passive route examined
can attribute idle and transient physical reservations on the original-layout
control through first DI return. A record from one owner, paired with an
independent physical translation and lifetime evidence, could establish a
conflict. The base-DI heap-record investigation is suspended. Reopen it only
for an obtainable record or pair with a custodian, producer, installed target
and content identities, named allocation or reservation, physical backing or
correlatable translation, relevant lifetime or placement rule, capture interval,
and access and disclosure terms. Private inspection needs separate approval. Instrumentation
merits separate assessment only with a concrete producer, an independent
original-control witness and a way to account for interference. If no credible
route emerges, the owner may suspend this placement candidate while other
Wii NetDisc work continues.
[Observer comparison and decision criteria](ios57-v5918-observer-feasibility.md)

**Kernel diagnostics and offline analysis (R0-03/05/06, 1 December 2026).**
The public syscall table lists a flag-selected kernel printer. The idle-loop
study includes IOS57 but ties its request word and printer to other revisions.
The public evidence left the v5918 flag meanings and production capture open.
The selected MLOAD logger defaults to off and excludes the memory buffer.
The study proposed a private offline review of the diagnostic path and the
loader's mapping and zero-fill bounds using the stock TMD and boot content.
[Evidence, tooling and original private review proposal](ios57-v5918-kernel-diagnostics.md)

**Owner-reported offline analysis (R0-03/05/06, 2 December 2026).** On stock
IOS57 v5918, syscall `0x4B` directly selects diagnostic routines. The inspected
text path ends at a semihosting request whose stock SVC handler immediately
returns. A retail receiver remains unverified. ES enumerates non-boot TMD
contents and calls `LaunchRM`. On the successful ordinary LOAD path the
mapping length rounds up to a multiple of 4 KiB and the explicit clear ends
at the declared memory extent. Under the reported stock rule, the mapping
request for the measured DIPP layout covers the whole high page. Effective
mapping on the selected d2x installation remains unverified.
Its first 1,216 bytes belong to the
startup stack in BSS and fall inside the clear. The trailing 2,880 bytes lie
beyond it. Ownership of all 4,096 bytes remains open, as do normal low-page
fetch, coherency, live DI stack margin and safe retirement.
That analysis proposed a bounded review of stock-to-d2x loader equivalence
at DIPP loading, accounting for boot edits, active patches and installed
content order. ADR 0013 retains
its successful static-fit verdict. Runtime adoption remains unauthorised.
[Offline results and limits of the private evidence](ios57-v5918-offline-analysis-results.md) ·
[ADR 0013 runtime gate](../docs/decisions/0013-dip-rebalance-sizing.md#runtime-gate)

**Stock-to-d2x loader equivalence (R0-03/05/06, 2 December 2026).** The owner
nominated a pinned reference installer and verified the stock CID order
and indices used in the prediction. The owner-operated bounded comparison
found no recognised overlap or cross-reference between translated patch
ranges and the inspected loader slice. The result strengthens the
conditional stock rule. It leaves
the generated and installed manifest, runtime patch activation, indirect
dependencies and effective mappings unresolved. The high-page calculation
remains a request for 4,096 bytes with the first 1,216 bytes in the explicit
clear and the trailing 2,880 outside it on the reported success path.
Table initialisation, cache writebacks, aliases and other agents can cause
accesses outside that clear. Physical backing and ownership remain unresolved
across all 4,096 bytes.
Defer manifest verification to a separately authorised packaging milestone.
Propose that the owner suspend the placement candidate pending a credible
physical ownership and runtime validation route while independent R0
investigations continue. The suspension decision is pending.
[Loader equivalence and evidence limits](ios57-v5918-loader-equivalence.md)

Fakemote demonstrates retaining an original IPC message and acknowledging
it after data publication. Safe deferred WFS replies, continued EHCI/SDHC
and watchdog progress, Ethernet dependencies and game-network lifecycle on
IOS57 remain open. [Fakemote pending/ready helpers](https://github.com/xerpi/fakemote/blob/ad985238dc0716c1f28826eef9b9366689914011/source/main.c#L213-L303)

Architecture selection and further implementation require a separate decision.
R0 remains open and the hardware recovery gate remains closed. Upstream
build scripts remain outside R0 except for the measurements scoped by
ADRs 0003, 0005, 0006 and 0007, the selector amendments in 0008 and 0009,
the attribution work scoped by ADRs 0010 through 0012, and the completed
static measurement under ADR 0013.

### Exit criteria

- A written source map and claim ledger covering R0-01 through R0-06.
- Explicit supported findings, unknowns and contradictions.
- A proposed ADR comparing viable approaches, or explaining a no-go conclusion.
- An implementation estimate expressed as uncertainty and dependencies, not a promise.
- An owner review before any implementation or toolchain/hardware task begins.

## Candidate later proof of concept

This is a proposal, **not current authorisation or a demonstrated capability**:

1. Subject to ADR 0014’s separate approvals, validate
   bounded WFS reads on synthetic data and measure the complete EHCI provider.
   Include dispatch during a pending read, peer failure and safe buffer retirement.
2. After a separate hardware plan and explicit approval, assess one authorised
   single-layer ISO over wired Ethernet from a standard, unmodified NBD server.
   Measure the title's maximum WFS request and observe partition reads and
   failure propagation across handoff.
3. Record the exact environment, observed behaviour and limitations.

Direct WBFS support, game/export discovery, GUI work, RetroMount integration and
advanced caching are outside that first proposed experiment. Do not set performance
or compatibility promises before measurements.
