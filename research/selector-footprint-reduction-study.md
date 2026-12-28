# Can the reviewed DIP selector recover 740 executable bytes?

**R0-03, 29 November 2026. Obtain restricted per-function measurements of
the unchanged inputs first.** The best source-level opportunity
is where the two dispatchers construct and consume the same forwarded request.
Several checks there can share a validated value within one call. The checks
on opposite sides of the original IOS handler protect different events.
The available evidence does not support a contract-preserving implementation
candidate likely to recover the full 740 bytes, even before allowing a margin.
[First selector sizing result][result] · [Accepted selector contract][adr7]

## Budget and evidence

**Experimentally verified on PC.** The matched stock link succeeded. The
complete selector link reached GNU ld, which reported overflow. Occupancy
is measured in bytes from the region origin to the highest exclusive end,
including gaps. [Measured run and construction evidence][result]

| Region | Capacity | Stock occupancy | Selector attempted occupancy | Growth | Remaining at attempted end |
| --- | ---: | ---: | ---: | ---: | ---: |
| Executable | 8,192 | 6,708 | 8,932 | 2,224 | 740 over |
| Static RAM | 262,144 | 246,912 | 246,976 | 64 | 15,168 free |

Stock left **1,484 executable bytes**. Fitting the selector requires saving
**740 / 2,224 = 33.3%** of its whole-link growth. The attempted executable span
comprises 20 bytes of `.init`, a 12-byte gap and 8,900 bytes of `.text`.
The 352-byte overlap with `.data` lies inside the 740-byte excess. The RAM
tail belongs to a different region. A failed link supplies attempted placement
only. [Extent reconciliation][result] · [Stock linker script][linker]

**Source-verified comparison.** The study starts at develop
`a5734303ef89e6ac645e4ffc8632618ad155d737`. I took the patch from the
measured implementation `e4e47eba2468d4fc9657c1122475fa0e4e04b580` and
the retained source archive for d2x `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`.
The archive SHA-256 was `b6c8bd6cbe179a7155879fa3eace86af475fe80146b7bab9f2647f6f2303575c`
and the patch SHA-256 was `2cd77251d22fc661b09dfea1f3cd5fd5016413706476d9ffd16871ac18d9e010`.
I checked the preimages of `plugin.c`, `wbfs.c` and `wbfs.h` under
`source/dip-plugin/`, applied the patch with zero fuzz in scratch and reproduced all
three pinned postimages. These three files are the entire permitted change
to upstream source. Keep the public DI modes, three-word save record and
stock build inputs. Stock and patched `wbfs.c` matched byte for byte from
`WBFS_Read` to EOF. Source claims refer to those postimages, their stock counterparts and the actual
fixture at the measured revision. [Patch][patch] · [Pins][policy] ·
[Per-file provenance and notices][provenance] · [Native fixture][fixture]

**Retained measurement.** The 360-row `sizing.jsonl` matches the published
SHA-256 `8b6f7a73f8059f70444538feb724d6ba17f5bfe27520a7d6f21f50ec77fa266f`.
Only `plugin.o` and `wbfs.o` changed among the twelve DIP objects. All
recorded cios-lib member object identities matched, although the archive
digests differed. Whole object file lengths include material outside `.text`.
The following are *selector relocatable input* sizes. [Journal][journal] ·
[`partial_objects`][objects]

| Input | Sum of text sections | What the individual rows establish |
| --- | ---: | --- |
| `plugin.o` | 3,614 bytes | 18 nonempty rows. The four largest are 1,188, 796, 404 and 284 bytes, totalling 2,672. |
| `wbfs.o` | 272 bytes | Five nonempty rows. This total includes the existing WFS client. |

`partial_objects` retains section families and sizes and drops name suffixes.
The journal names some functions in the **linked stock control**, including
`DI_EmulateCmd` at 1,096 bytes. It supplies no corresponding selector symbol
sizes or instruction paths. Large input sections can contain necessary stock
cases, inlined checks and literal pools. Their order cannot identify a
function. Even the gross text of the entire WBFS object is smaller than the
deficit. The decision therefore turns primarily on how much placed code in
and around `plugin.o` can actually be shared. [Journal][journal] ·
[Stock command dispatcher][stock-plugin]

## Ranked source opportunities

The ranking reflects which changes merit attribution first. Each is a
hypothesis about ARM output under the stock recipe. The preservation
conditions and fixture cases below apply to each proposed change. The fixture
executes the patched dispatchers with real stock `config.c` and `frag.c` on
i386. Its IOS callbacks, thread identities and storage provider are scripted.
[Native fixture][fixture] · [Scenario driver and build][tests]

### 1. Share the forwarded envelope and dispatch tails

`DI_EmulateIoctl` takes a stable ioctl snapshot. `forwardIoctl` copies the
opcode, input pointer, output pointer and output extent from that snapshot
into a second stack object. A forwarded continuation could reference the
first snapshot for its lifetime and carry the private setter fields separately.
In `dispatchIoctl`, five stock cover/status cases and the default select the
same forwarding call. One fallback after the emulated cases could reduce the
number of call sites. Preserve wait-without-write, the cover value, clearing
the interrupt bit and the two status constants. In `DI_EmulateCmd`, one
`command` call could take the admitted setter fields or an empty argument
after the relevant guards pass. [Forwarding, admission and dispatch patch][dispatch]
· [Stock ioctl handling][stock-outer]

**Contract and risk.** ADR 0007 requires two real entry points. Forward the
original legacy envelope, including trailing fields. Only its synchronous,
same-thread continuation can use the private snapshot, once, with the same
opcode, input and output addresses and **exactly** the outer output extent.
Bound custom commands must fail at either entry and an embedded alias must
fail before outer forwarding. A hash callback in `__DI_ReadDiscId` can issue
A8 with its own checked destination. The encrypted `originalCmd` callback can issue
UNENCREAD only to its original destination within its extent. Keep those
callbacks available on applicable local and bound paths. `publish`, `admits` and
`suspend` must expose the owner only after the frame is ready, withdraw
authority throughout a nested command and its WFS loan, and rearm only the
enclosing raw callback for its remaining synchronous lifetime. Clear authority
on all returns, including errors. [Measured frame definitions][frames] ·
[Callback and re-entry fixtures][callbacks]

**Feasibility.** Moderate confidence in avoiding repeated frame setup and
argument preparation, low confidence in the net byte saving. No new static
allocation is needed. The host asserts a 24-byte frame and 20-byte ioctl.
Referencing the latter may shorten the former while adding pointer loads or
spills. Recheck the representation assertion and the nested ARM stack usage
if the frame changes. `local`, `custom`, `forwarded-extent`, `nested-reads`,
`bound` and `stall` cover changed fields, wrong thread, wrong address or size,
replay, embedded custom opcodes, errors and a pending OPEN. The
`nested-reads` scenario exercises raw callbacks on a bound virtual route.
Local nested-read coverage remains open. Add successful
cover/status controls in both physical and emulated mode for a shared
fallback. Replacing the forwarded extent equality with an upper bound would
reopen the READBCA defect. [Native scenarios][fixture] · [ADR 0007][adr7]

### 2. Decode each read once within an admitted invocation

`readEnvelope` reads the length and offset and calls `convertD0` on copies.
`command` rereads both operands and converts D0 again on a bound read.
On the bound route, pass the inner invocation's checked values into the D0,
A8, UNENCREAD and software-crypt LOW_READ branches. This could eliminate
reloads, comparisons and shifts. Preserve validation before `command` clears the error register.
Keep the outer check before opaque forwarding and validate the actual inner
invocation afresh. A pointer match across the callback establishes identity
only. Bound encrypted LOW_READ must still validate its loan before calling the
original handler. [Read checks][read-patch] · [Stock read and dispatch paths][stock-plugin]

**Contract and risk.** ADR 0007 and the reviewed output-loan fix require
the declared destination to cover the complete byte length, with a non-null,
non-wrapping range for nonempty reads. READID needs a word-aligned start
and a non-wrapping declared extent of at least 32 bytes before either magic word is inspected,
including on a local route. READBCA uses the declared extent. The layer probe
from `__DI_CheckDisc` owns a separate 2,048-byte destination. Keep the final
bound `__DI_ReadUnencrypted` checks on the actual loan and both unsigned
additions (base + drive, then + requested word offset). D0 must separately
bound sector count before shifting by 11 and sector address before shifting
by 9. Keep the stock local conversions and FRAG/WBFS/physical read precedence.
[Stock reads][stock-plugin] · [Arithmetic and loan fixtures][read-fixture]

**Feasibility.** Medium confidence in duplicated computation within one
inner call, low confidence in a smaller section. A pair of local scalars or
output parameters can add stack traffic and another argument. No static RAM
is needed. `arithmetic` isolates both carries, both D0 limits, a one-sector
read at word 1,032 and a read crossing 4 GiB. The largest representable length
is checked at conversion. `geometry`, `signed-read`, `read-extents`,
`forwarded-extent` and `nested-reads` cover stale magic, short or null
outputs, READBCA and the internal layer loan. For a refactor, add wrapped
output ranges, a misaligned READID destination and changed read operands at
the same input address across forwarding. This opportunity overlaps rank 1.
[Read fixtures][read-fixture] · [ADR 0007][adr7]

### 3. Carry checked setter fields through local execution

`selectDevice` snapshots four FRAG words. `listExtent` converts the supplied
address with `VirtToPhys`. The local FRAG case in `command` converts the same
saved word again. After testing the original device/address/size disable
conditions, retain the validated physical address in the private snapshot for
`Frag_Init`. Keep the original envelope intact for IOS. The outer function
already checks an aligned result word for initialisation. The inner FRAG
branch in `DI_EmulateCmd` could rely on that result **only** after matching
the one-shot frame, both pointers and exact output extent. An inner-only
setter still has no authority. [Setter patch][dispatch] · [Stock FRAG setter][setters]

**Contract and risk.** Under ADRs 0007/0008, check outer/embedded agreement
and the one-based device before interpreting a zero field. WBFS disable needs
eight bytes, selection needs fourteen including the six-byte ID, and device
3 needs its running-title gate and direct outer return. FRAG needs sixteen
bytes even for disable. For initialisation require a nonzero aligned
converted start, positive size bounded by `sizeof(FragList)` and a full range
in one stock physical window (exclusive ends `0x01800000` and `0x13618000`,
with the second starting at `0x10000000`). Once the start lies in the window,
`size <= exclusive_end - start` also proves nonwrap. A nonzero raw address
that converts to zero fails. Stock `DMA_CheckRange` imposes 32-byte start
alignment and can truncate and round a length. It cannot substitute for this
four-byte-aligned full-range predicate. External list accessibility, coherence
and lifetime through the copy remain caller prerequisites. Keep the signed
`Frag_Init` result in the output word and inner return zero. Every virtual
state refuses FRAG before list access, forwarding or close.
[ADR 0008][adr8] · [Stock DMA helper][dma] · [Stock FRAG copy][frag]

**Feasibility.** High confidence in the repeated conversion and conditional
proof, low confidence in their executable cost. Reusing one existing word
needs no larger snapshot or static allocation. `local` covers legacy trailing
fields, mutation, device-before-disable, truncated inputs, invalid ranges,
both FRAG/WBFS orders and both local devices. It verifies a physical read
before local selection and physical-mode RESET forwarding after disabling
both local routes.
`blocked_setters` uses a protected indirect page. For this change add a valid
four-byte-aligned list off a 32-byte boundary, a range ending exactly at the
window limit, and shrunk/enlarged FRAG result extents at the callback.
Any savings from the forwarded frame are already in rank 1. [Local fixture][local-fixture]

### 4. Publish refusal intent once and share the blocked-state test

`virtualState(SELECTING)` sets the WBFS bit, clears FRAG and publishes
`(MODE_WBFS, 3, 0)` before the first close or open. After this transition a
failed old close or failed new acquisition repeats the canonical stores via
`virtualState(REFUSED)`. Investigate changing just the route on that edge.
Direct entries into canonical refusal from local selection failure or restore
still need the full publication. `blockedControl` separately selects the
mode for a query and copies the three-word intent for a save. Both could
use the already published `dipCfgState` if its immutability through the
entire synchronous save is established, including a racing completion of
selection. The saved mode can differ from the unrelated live mode bits.
[State publication][frames] · [Restore and save patch][save-patch]

`blocked` reads a volatile route up to three times. Grouping the private
blocked enum values would allow one load per decision. Preserve the checks
before and after lock acquisition and the entry-specific refusal and return
conventions. Keep `driveReady` false until independent FFS setup completes,
even if restore has already published refusal. The nonblocking word exchange in `selector_take`
serialises `DI_EmulateIoctl`, `DI_EmulateCmd` and `DI_EmulateInitDrive`
through synchronous calls. `saveOnce` needs its independent lock so a
permitted ES save while selection is pending can complete without admitting
a second writer. Keep aligned lock words and the publication and release
barriers. [Dispatch and save locks][frames] · [Measured dispatchers][dispatch]

**Contract and risk.** ADR 0009's local FRAG-with-another-bit refusal
publishes the original local mode, device and fragment size. It admits no
media. Retain the fresh all-ones device sentinel in `__DI_InitDriveEmulation`
so a complete device-3 word remains identifiable even if the later list load fails.
Classify the tuple before adopting its mode or opening storage. Preserve valid
checked USB/SD WBFS reopen, exact-mode FRAG list restoration and independent
`FFS_Config_Load`, `FAT_Mount` and `ISFS_SetMode` on the refusal path.
Keep title-gated query, ES-gated save and terminal refusal across later
setters, reset and saves. For canonical or refused-local saves,
`saveConfig` must propagate a negative write and accept only 12 bytes.
It already shares the stock FFS-save sequence between normal and blocked
control paths. Ordinary local saves retain stock handling, including the additional list
bytes for exact FRAG. [ADR 0009][adr9] · [Stock configuration reader and writer][config]

**Feasibility.** Moderate confidence that stores and selection branches
overlap, low confidence in net saving or removal of the save copy. The
tuple already exists. A blocked save currently has a 12-byte local intent.
Keep that copy if writer exclusion or lifetime cannot be proved. `exact_saves`
injects −13, 0, 1, 11, 13 and 12 at both hooks. `history` and `reload` pass
actual bytes between processes for WBFS→FRAG, FRAG→WBFS and CRYPT→FRAG and
repeat each refusal. Valid USB, SD and exact-FRAG controls read distinct
backing bytes. `prefix`, `short-list`, `bound`, `stall` and `terminal`
cover freshness, re-entry and FFS setup. A re-entrant writer during
`os_write` and selection completion during a blocked save need specific
coverage before removing the copy. [Persistence fixtures][tests] · [Native I/O stubs][callbacks]

### 5. Share old-descriptor closure and checked root selection

`selectVirtual` and the local WBFS setter in `command` both detach with
`WBFS_Close`, record the signed `closeDisposition` and refuse on a nonzero
result. Share that sequence at its current point in each path. A virtual
selection must establish canonical intent and release FRAG before detaching.
An unsuccessful old close stops before any root acquisition. Deliberate
`selectDevice` and saved WBFS reopen check `WBFS_Root` before
`WBFS_Open` looks up the same root again. Passing a checked root along the private call
chain could avoid repeated lookup. A local continuation would have to carry
the value with its validated fields. Check the populated one-based entry
before subtraction or any destructive step. [WBFS patch][wbfs-patch] ·
[Stock WBFS client][wbfs] · [Selection and restore][save-patch]

**Contract and risk.** Keep the cleanup of a failed **new** acquisition in
`bindRoot` distinct. Negative root open gives no fd. Zero is a usable fd.
On nonzero WFS OPEN with a known private fd, close it once, record the close
disposition and return the OPEN error. Virtual positive OPEN and READ map to
−101, original negatives propagate and local status conventions survive.
`signedStatus` also handles the positive stock range error on a bound read.
Only the selecting owner, after exact-zero OPEN, can clear both offsets and
set type unknown via `resetGeometry`, publish the fd, mark BOUND and return
outer 1. Reusing `__DI_ResetConfig` in full would clear unrelated state,
and issuing a reset command could affect the motor and cover. Keep the
`WBFS_Read` body byte-identical. WFS OPEN (`0x57465301`) takes one
six-byte ID. WFS READ (`0x57465302`) takes two four-byte inputs (word
offset and byte count) and an output of exactly that count. Preserve cache
publication and handback. Zero denotes a complete coherent read.
Later close success, fd reuse or a reset cannot retire provider work.
The provider must isolate late writes and the launcher must establish a
trusted fresh lifetime. [ADR 0007][adr7] · [Ownership and geometry fixtures][fixture]

**Feasibility.** High confidence in shared source, low leverage on the whole
link. `bindRoot`, `resetGeometry` and `signedStatus` already serve multiple
paths. Sharing the old-close path requires no new static RAM. Passing a root
through more call levels can add a stack word, loads or register spills.
`failure`, `bound`, `stall`, `fresh`, `geometry`, `signed-read` and
`restore-error` cover close-before-open, fd zero, exact commit, refusal,
stale magic and both layer outcomes. Check direct local replacement close
failure and positive local OPEN explicitly if those branches are refactored.
The state-transition saving on failed virtual open belongs to rank 4.
[Failure and reload scenarios][fixture] · [Stock read helpers][stock-plugin]

## Seven independent review findings

These are the seven findings recorded for the measured merge. The first five
have native regressions. The last two concern what the sizing experiment can
claim and have separate synthetic producer/collector tests. [Implementation PR][pr]
· [Native fixture][fixture] · [Measurement regressions][tests]

| Finding | Required regression evidence in any subsequent candidate |
| --- | --- |
| Read extents | `read-extents`, `arithmetic` and `geometry` exercise refusal of short headers and short output loans before effects, sentinel bytes and internal layer reads. |
| Physical custom commands | `custom` exercises direct custom at both hooks and mismatched outer/embedded commands in both directions at the outer hook, with title permission granted and denied. Local custom succeeds. |
| Forwarded continuations | In `forwarded-extent`, callbacks declaring 32 or 65 against 64 fail. Exactly 64 succeeds. `nested-reads` exercises thread, pointer and opcode restrictions on bound virtual callbacks. `local` checks one-shot setter authority. |
| Save status | `exact_saves`, `bound-saves`, `terminal` and the local controls check the writer count, signed error, inner/outer result and state after failure. |
| Mixed-local restoration | `test_reachable_mixed_local_refusal_histories` checks the local tuple across two refusals, FFS setup and zero disc opens, FRAG initialisations or physical fallbacks. `test_valid_local_set_save_restore_reads` checks the valid routes. |
| Object construction | `record_construction` and `complete_link` require one canonical compilation per DIP input, verified modified source and object identities, ordered link inputs and the complete link. Retain duplicate-output, driver-inventory, compile-recipe and substitution regressions. |
| Partial journals | `validate_prefix` and the collector require the evidence and environment digest before the verdict. Accept genuine interrupted prefixes and reject reordered or contradictory facts, missing identities and incompatible workflow outcomes. Retain the finalisation-boundary and partial-stage tests. |

## Measurement decision and stop criteria

Independent review identified an additional attribution target in `command`.
Ten command cases call `Stealth_CheckRunningTitle`. Measure whether sharing
the check could save space while preserving the exact opcode set, each
command's diagnostic name and denial routing through `handle_cmd`. SAVE_CONFIG
keeps its separate ES gate. The net executable saving is unmeasured.
[Stock command dispatcher][stock-plugin] · [Measured patch][patch]

**Obtain attribution on the measured source pair.** The stock recipe already
uses devkitARM r32, GCC 4.5.1, `-Os`, `-ffunction-sections`, Thumb with ARM
interworking, and link-time section garbage collection. A helper extracted
from two C branches may already have one shared machine-code tail. Inlining
may embed a small helper in a large stock switch. Outlining can add register
saves, calls, alignment or an interworking veneer, particularly around the
ARM word exchange. Thumb code can load addresses from literal pools within
text. Ordinary `.rodata` lives in RAM here. Stock
`DI_Printf` expands to an empty statement with the measured flags. Neither
shorter source nor a smaller i386 fixture would settle these costs.
[Stock Makefile][makefile] · [Linker placement][linker] · [Stock debug macro][debug]

1. Seek separate review of the restricted evidence format, provenance and
   owner retention decision, followed by fresh owner approval and a first
   manual dispatch for the exact reviewed merged measurement SHA. Keep the
   measured selector source and both input recipes fixed. Require the historical
   stock ELF, normalised map and spans, both measured selector object digests,
   the same complete link and corroborated 8,932-byte attempted extent.
   A mismatch makes comparison inconclusive. [Approval and publication terms][adr7]
2. On that runner, associate allowlisted function or containing-section
   names with input text sizes in **both** builds and with selected, discarded
   or unresolved placement from the stock and partial selector maps. Count
   aliases once and charge inlined code to its containing section. Reconcile
   the whole span, including other objects, library helpers, veneers and fill.
   A literal pool inside a counted section earns no second charge. Keep raw
   source, maps, objects, binaries, instructions and literal contents in scratch.
   Retain only reviewed, schema-validated counts, classifications and identities.
   The existing failure journal cannot supply the missing names retroactively.
   [Partial-object recording][objects] · [Construction and journal policy][policy]
3. Revisit ranks 1–3 as **one dispatch/admission candidate** only if a
   nonoverlapping account of the placed code and the operations that must
   survive makes a net 740-byte saving plausible, preferably with room for
   call and layout changes. The 2,672 gross input bytes alone do not meet
   that criterion. An unfavourable accounting, or ambiguity large enough to
   decide the result, stops the optimisation proposal. Reconsider placement
   with the owner. No candidate currently clears this threshold.
4. A later, separately authorised candidate needs native regressions and
   a fresh complete matched link. A fit claim needs ELF/map/LOAD agreement
   for **both** regions and independent review of instructions reachable
   from both dispatchers and first-drive initialisation. Trace predicates,
   ordering, calls, traps, literals, interworking and visible stack use.
   The current inspector checks named witnesses and static allocations.
   For a folded helper, identify equivalent instruction evidence during review.
   An absent symbol, ambiguous indirect call or branch-site witness alone
   cannot establish a preserved path. A corroborated overflow rules out that
   candidate. Incomplete placement evidence or an unresolved path after a
   successful link leaves static fit unverified. [Linked inspection][inspect] ·
   [Path and frame evidence][flow] · [Selector witnesses][policy]

Changing compiler, flags, object list or linker policy would change the
matched experiment. Removing stock USB, SD, FRAG or physical operations,
or weakening a loan, ownership or persistence rule, would change the
accepted behaviour. Relocating executable code or moving a region boundary
would require a new placement decision covering address ownership, lifetime
and safe entry. Each alternative needs a separate architectural decision.
IOS57 callback and memory behaviour, provider retirement and launcher
authority remain open. **R0 remains open and the hardware recovery gate
remains closed.** [ADR 0007 alternatives][adr7] · [Placement study][placement]

[result]: experimental-selector-sizing-results.md
[adr7]: ../docs/decisions/0007-minimal-dip-selector-sizing-link.md
[adr8]: ../docs/decisions/0008-legacy-frag-caller-contract.md
[adr9]: ../docs/decisions/0009-ambiguous-local-restoration.md
[placement]: separate-ios-service-placement.md
[journal]: https://github.com/lloydsmart/wii-netdisc/actions/runs/46273859627/artifacts/15314654932
[pr]: https://github.com/lloydsmart/wii-netdisc/pull/34
[provenance]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/README.md#provenance-for-this-patch
[patch]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch
[frames]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch#L77-L219
[wbfs-patch]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch#L1-L74
[dispatch]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch#L531-L704
[read-patch]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch#L220-L300
[save-patch]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch#L312-L421
[fixture]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/tests/native_selector/fixture.c
[callbacks]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/tests/native_selector/fixture.c#L183-L413
[local-fixture]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/tests/native_selector/fixture.c#L430-L523
[read-fixture]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/tests/native_selector/fixture.c#L525-L629
[tests]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/tests/test_selector_dip.py
[policy]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_selector.py
[objects]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_dip_build.py#L174-L185
[inspect]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_dip_inspect.py
[flow]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_dip_flow.py
[stock-plugin]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c
[stock-outer]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L675-L763
[setters]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L477-L561
[wbfs]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c
[config]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L68-L154
[dma]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dma.c#L22-L56
[frag]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/frag.c#L229-L283
[debug]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dip_calls.h#L24-L33
[makefile]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/Makefile
[linker]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/link.ld
