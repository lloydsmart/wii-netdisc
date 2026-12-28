# ADR 0007: Measure a minimal DIP device selector in the stock link

- Status: Accepted
- Date: 2026-11-28
- Decision owner: Lloyd Smart
- Basis: [Independently reviewed minimal selector assessment][assessment]

## Context and decision

**Experimentally verified on PC.** Stock DIP occupies 6,708 of 8,192 executable
bytes and 246,912 of 262,144 static RAM bytes, leaving 1,484 and 15,232 bytes
respectively. The complete ADR 0005 direct TCP probe overflowed the executable
region by 3,936 bytes. The complete ADR 0006 IPC adapter overflowed it by 8,208
bytes. Each result applies to that design and link. The cost of an explicit
selector using the existing storage client remains unmeasured.
[Stock baseline][stock] · [Direct result][direct] · [Adapter result][adapter]

**Source-verified interface and research inference.** DIP already selects a
disc with a six-byte WFS OPEN and reads it by logical word offset and byte
count. Two images can share that ID and generate identical requests through
the same root while requiring different bytes. Even after a launcher configures
an export, a competing open can consume the reservation, or a competing setter
can arrive through DI. Authority and exclusion for configured stock-DIP routing
remain unverified. A separate root would express the intended route at open.
Binding the correct immutable export at that root would still require authority.
[WBFS_Open and WBFS_Read][wbfs] · [Selection histories][histories]

**Owner decision.** For original Wii, IOS57 v5918, size one explicit
selector at d2x revision `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`.
Keep local USB device 1 (`/dev/usb2`) and SD device 2 (`/dev/sdio/sdhc`).
Allocate device **3** and **`/dev/wnd`** solely for this experiment. Upstream
reservation and universal availability are unestablished. Actual namespace
and prefix matching, exclusive registration, registrant identity and DI access
require target evidence. Require a restricted compatible launcher, one committed
virtual binding per controlled IOS instance, refusal of automatic virtual
restore, terminal failure and an independently trusted fresh start for the next
launch. After ADR merge, a separately authorised PC implementation task may deliver a
focused native fixture, followed by one separately authorised matched sizing
link. Final runtime architecture remains open. [Namespace assessment][assessment]

## Source boundary and admission

The integration patch may change only `source/dip-plugin/wbfs.h`,
`source/dip-plugin/wbfs.c` and `source/dip-plugin/plugin.c` in a disposable
copy of the pin. Retain the body of `WBFS_Read`, both WFS selectors and vector
layouts, valid local device choices, DI commands, public modes, the three-u32
saved DIP configuration, stock compiler flags and linker script. Project-owned
patch, fixture, measurement infrastructure and minimal documentation comprise
the implementation. A provider, TCP, NBD client, new disc-read protocol and
comprehensive diagnostic journal are outside the experiment.

1. For WBFS `0xF4` at `DI_EmulateIoctl`, use the length-bearing ioctl envelope
   (`inbuf/inlen`, `iobuf/iolen`). Before disturbing a local route, require
   readable, word-aligned command and device words (at least eight input bytes).
   The outer selector must agree with the high command byte of word 0. For a
   nonzero device require all six ID bytes starting at byte 8. Zero disables
   WBFS on an eligible local path, needs no ID and opens no root. Preserve
   unused trailing fields for legacy callers. Use one stable, coherent snapshot
   for validation and use. Reject inaccessible, truncated or mismatched input
   before copying the ID, closing, changing mode or forwarding a setter.
2. For FRAG `0xF9`, require a stable, readable, word-aligned 16-byte input
   covering command, device, fragment-list address and size. Check outer/embedded
   command agreement. Admit only local devices 1 and 2 or disable value 0.
   Preserve the stock disable path when device, address or size is zero. For
   initialisation validate the address and readable list extent for the supplied
   size and require an aligned writable result word in `iobuf/iolen`. Preserve
   the stock FRAG result in that word. Reject malformed input, missing required
   output or device 3 before forwarding, closing FRAG or changing a valid route.
   [WBFS and FRAG setter branches][setters]
3. Share a checked WBFS lookup between deliberate selection and restore. Validate
   the original one-based u32 against the populated choices before subtraction
   or indexing. Reject holes and out-of-range values. Treat saved WBFS device
   zero as invalid. Handle admitted virtual `0xF4` directly at the outer hook.
   Apply the running-title gate there and return a negative failure on denial,
   without calling original DI. Reject an inner-only virtual setter. Preserve
   legitimate local forwarding and stock local statuses.
4. The inner `DI_EmulateCmd` size describes output. Admit a local setter only
   through a path with verified input extent and stable fields. Reject aliases
   or mismatched outer commands that could deliver an unchecked setter. The
   visible checks cover the patched source. Original IOS57 validation, safe
   readability, cache coherence and forwarded status translation need target
   evidence. [Outer ioctl][outer] · [Inner dispatch][inner] · [Admission assessment][admission]

Serialise use of the fd, ID copy, vectors, scalar controls and loaned output
through synchronous completion, including against a competing setter, save,
reset or restore. A cooperative launcher lock covers only its participants.
If exclusion needs extra DIP machinery, include its full cost in the measured
path within the three-file boundary. If that guarantee cannot be justified or
requires a wider interface, stop and return the blocker to the owner.

## Selection, reads and ownership

| State | Required behaviour |
| --- | --- |
| Idle or local | Valid USB, SD, FRAG, disable, reset and physical reads keep stock behaviour. Malformed or denied selection preserves a valid route. A transition from local presupposes completed synchronous work and resolved earlier ownership. |
| Virtual selection in progress | Before acquisition, block media, set canonical saved intent (WBFS, 3, zero fragment size), release any FRAG list and clear FRAG precedence. Detach any previous WBFS acquisition and account for it once. A failed or ambiguous old close stops before a new root open. Keep the new root private while WFS OPEN is pending. |
| Committed virtual binding | Only the same in-progress selection may commit, after a usable root fd (including zero) and WFS OPEN result exactly zero. While reads remain blocked, share the geometry portion of `__DI_ResetConfig` to set type to `DISC_UNKNOWN` and clear both configured offsets. Set WBFS with FRAG clear, publish the readable fd, then return raw outer **1**. This avoids the reset command's motor/cover effects and preserves unrelated state. Normal bound-disc reset retains emulation. Reject every further WBFS or FRAG selection, including local replacement, virtual reselection and disable. |
| Terminal refusal | Failed admitted acquisition, unresolved ownership or refused virtual restore latches this state for the IOS instance. Detach the fd from reads and retain canonical virtual refusal intent. No setter, disable, reset, later cleanup result, late reply or reused descriptor number can release the block. |

At both visible dispatchers guard temporary and terminal blocks **before**
storage, custom DVD commands, media-capable forwarding, unknown operations or
writes to read output. Reject reset and competing setters. Permit only the
gated non-media query needed to report intent and the ES-gated save needed to
persist canonical refusal. Neither control releases the block. A malformed
request during selection leaves media blocked and requires launcher abort.
Denial must also bypass original handlers. Keep
game admission closed across ioctlv, partition and encrypted-read paths until
bound. Original IOS57 coverage and subsequent encrypted-read re-entry remain
target dependencies. [Dispatch and mode transitions][admission]

A negative root open gives DIP no usable process fd. The provider may already
have acquired resources. Preserve the negative return and issue neither WFS
OPEN nor a guessed close. A failed WFS OPEN on a known fd preserves a negative
status and maps any positive status, including +1, to `IPC_EINVAL` (−101).
After its synchronous loan safely ends, close a known abandoned acquisition
once using the signed result. Pin outstanding controls while disposition is
ambiguous. Never retry against a potentially reassigned numeric fd. Even an
exact-zero close cannot establish producer retirement. A stalled synchronous
call can leave the caller pending. [Descriptor and loan analysis][ownership]

Provider obligations remain external. Bind each authorised acquisition to its
immutable export/version, length and expected ID. Revoke publication rights
and drain or isolate stale work, including unknown acquisitions and delayed
closes. Late writes may touch only provider-owned storage. Hold any live loan
until safe handback. DIP has no retirement oracle for admission from local or
for recovery after failure. [Ownership at the endpoint][ownership]

WFS OPEN (`0x57465301`) takes one six-byte input and no output. WFS READ
(`0x57465302`) takes two four-byte inputs (word offset, byte count) and one
output of exactly that count. Zero requires complete coherent data. Short
reads, premature EOF, out-of-range or failed reads require negative status.
In the bound virtual raw-read path, preserve negative WFS READ results and
map unexpected positives to `IPC_EINVAL` before READID examines WOD magic.
Virtual pre-dispatch range rejection also returns a negative failure.
Return directly without another storage route. A genuine failed second-layer
probe after a good header can still classify the disc as DVD5.
[WBFS client][wbfs] · [Read helpers and layer check][raw]

**Charge checked arithmetic to the selector.** On the virtual path, check
`0xD0`'s sector count and address before converting them to u32 byte length
and word offset (left shifts by 11 and 9). Check that the requested word offset
plus both configured offsets fits u32 before performing the additions. Reject
loss of high bits with a negative result before WFS READ. The provider must
still widen the word offset before multiplying by four and validate the entire
byte range against the export. A valid read can cross 4 GiB. Once DIP has
wrapped a value, the provider cannot reconstruct the request. [D0 conversion][inner] · [Offset addition][raw]

## Restore and launcher contract

At `__DI_InitDriveEmulation`, classify freshly identifiable intent before adopting its mode,
opening any storage root, copying the low-memory ID, initialising FRAG or
publishing a readable binding. The device field identifies only a route.
Refuse device 3 even in contradictory mode/size records. Block invalid WBFS
device records too. Keep ordinary valid local restoration, check reopen results,
and continue independent FFS setup. For virtual intent keep the live WBFS bit
set, FRAG clear and the cached tuple (WBFS, 3, 0) from admission through failure
or commitment. A subsequent save and compatible reload must reproduce refusal,
including after failed local replacement. [Restore and saved configuration][restore]

A negative `DI_Config_Load` can follow a complete exact-FRAG header when the
appended list is oversized or short. Independently of the overall result,
refuse any freshly identifiable device 3, including contradictory records.
Use a freshly initialised load destination separate from cached intent. The
return value alone gives no per-field read extent. Never infer a complete
header from residual bytes. Identifiable virtual intent latches terminal
(WBFS, 3, 0) before any media-root open or fragment initialisation. Continue
FFS setup and reject media reads with untouched output and no physical fallback.
Missing or unidentifiable state still requires independently trusted fresh-start
evidence. If freshness cannot be established with the existing API inside the
three-file boundary, report the limitation to the owner. [DI_Config_Load][load]

The three words carry no immutable export identity, current authority or
acquisition lifetime. Save depends on the live emulation bits, and only exact
FRAG mode serialises a list. Load checks the header length and attempts
deletion. Load ignores that deletion result, and ES ignores the DI save result
before redirecting. Missing, short, stale or unreadable state cannot certify
a fresh start. Independently
exclude incompatible IOS from consuming extended state and prevent game access
across uncontrolled reloads. If compatible consumption cannot be assured,
confine launch to one controlled lifetime and abort on reload. [Persistence analysis][restore]

The restricted launcher must identify the actual compatible running DIP after
the IOS transition and recheck after any transition. Never send device 3 to
stock DIP. Trusted running-build identification is an external prerequisite.
This sizing experiment adds no capability query. Establish exclusive admission
at DI and storage against competing callers and queued work. Configure the
authorised immutable export in that instance and establish readiness before
issuing one deliberate `0xF4`. Bypass legacy local launch paths and suppress
GX's `0xFE` retry (SAVE_CONFIG on d2x). Require exactly raw outer 1 before
disc open, partition setup or handoff. Abort and revoke on ambiguous or failed
selection. Raw PPC status remains a target check. [GX setter and retry][gx] · [Launch sequence][restore]

A subsequent launch requires independent evidence that the old instance
cannot submit work, stale producers cannot affect new buffers or bindings,
saved state cannot rearm, and the intended build and export are ready. A slot,
reset, reboot or descriptor number alone establishes none of these conditions.
Launcher and recovery implementation require separate decisions.

## Native fixture acceptance

Maintain focused PC tests driving the actual patched `DI_EmulateIoctl`,
`DI_EmulateCmd`, restore and read helpers, including the unchanged `WBFS_Read`.
Script external dependencies only. Count root opens, WFS OPEN/READ by route
and fd, closes, FRAG and physical reads, hash and custom calls, and each
original handler separately. Capture the raw WFS status, real inner result
when invoked and direct outer setter result independently. Label any original
handler's scripted inner-to-outer translation as a fixture assumption. The
reviewed [native fixture cases][acceptance] govern these observations.

| Case | Evidence required |
| --- | --- |
| Local and admission controls | Exercise USB, SD, disable, FRAG, reset, physical reads and valid local restore. Give local and virtual discs identical IDs and distinct bytes. Check both FRAG/WBFS orders, invalid/reserved and maximum u32 values, alignment, truncation, mismatched commands, title denial and inner-only virtual selection. Count calls and check old route preservation. Verify OPEN/READ vector shapes, a read crossing 4 GiB and rejection of truncated FRAG input, missing required result storage and FRAG device 3 before any close or forwarding. |
| Geometry and READID | Establish DVD5 and two nonzero offsets through stock paths. Without a frontend reset, commit virtual, verify unknown type and both offsets zero. Drive real inner READID with a successful non-GC header at word zero and a 2,048-byte probe at word `0x47000000`. Assert both virtual reads, inner zero and DVD9. Separately fail the second-layer probe and observe DVD5. |
| Signed status | Include root fd zero and WFS OPEN results zero, negative, +1 and another positive. Assert actual direct outer 1 only on commit, the original negative or −101 on failure and zero original-handler calls. Inject negative and positive WFS READ failures with stale WOD magic and the hash path enabled. Assert the negative or −101 at inner READID, no hash, probe, header acceptance or fallback. Require a successful header control to invoke `DI_ReadHash`. |
| Ownership and terminal guards | Fail old-root close before replacement and count zero new opens. Fail WFS OPEN on a known root and count one safe close, with failed close and exact-zero close tested separately while late provider work remains. A negative root open entails zero WFS OPEN and close calls for that acquisition. Complete late work in provider scratch and offer the old fd number again. Its open must go unconsumed. Exercise all setters, disable, reset, READID, raw/encrypted reads, custom and unknown operations at both dispatchers. Require no reacquisition, repeated close, read, custom or original-handler call and untouched blocked-read output. |
| Persistence and fresh start | Drive first-DI virtual restore, contradictory and invalid tuples, save-after-failure and repeated compatible save/reload refusal. Check canonical intent, independent FFS and no media access. Leave the failed instance terminal. In a separate fresh process with normal initial state, no stale record and an independently configured synthetic provider, select and read successfully even with the same fd number. The fixture supplies no in-instance retirement flag. |

During a scripted successful WFS OPEN, re-enter the actual dispatchers with a
competing setter and a media read. Require negative results, untouched read
output and zero additional opens, storage accesses or forwarding. Only the
original admitted setter may commit. Once bound, try local replacement, FRAG,
virtual reselection and disable. Require each to fail without a new acquisition
or binding change, then verify the original virtual bytes through the original
fd. These controlled re-entry cases exercise DIP guards. Target scheduling and
serialisation remain unverified. Use no fixture-only authority or recovery switch.

At first DI initialisation exercise the real configuration loader. Script its
file reads to return a full exact-FRAG/device-3 header followed by a short
fragment list. Observe the failed load, canonical terminal refusal, continued
FFS setup, zero media opens or fragment initialisations, and an untouched
blocked-read destination with no physical read.

Exercise four independent failures on the bound virtual path. In each case
require a negative result, zero WFS READ submissions and zero fallback reads.

| Operation | Boundary case |
| --- | --- |
| Combine configured word offsets | Use the pinned DIP setters to set (base, drive) to (0xffff8000, 0x8000) with requested offset zero. The sum is exactly 0x100000000. Require a negative result before WFS submission and zero fallback reads. |
| Add requested word offset | Use configured offsets whose sum fits u32, then a request that takes the total one past 0xffffffff. |
| D0 byte length | Hold sector address zero. Check conversion of 0x001fffff sectors to 0xfffff800 bytes and rejection of 0x00200000 before the shift by 11. |
| D0 word address | Hold length at one sector and configured offsets at zero. Check conversion of 0x007fffff to word 0xfffffe00 and rejection of 0x00800000 before the shift by 9. |

Observe the representable limits at the conversion or WFS boundary without
claiming a successful multi-gigabyte transfer. For a successful D0 control,
use the pinned DIP setters to set (base, drive) to (8, 0). Read one sector at
sector address 2 and verify WFS word offset 1,032, byte count 2,048 and the
exact expected backing bytes. Retain
the crossing-4-GiB case and the DVD9 probe wholly above 4 GiB. Include both
additions and both conversion checks in sizing and retained-instruction review.

## Matched measurement and interpretation

Reuse the Make-based [ADR 0003 stock procedure][adr3] and the
[ADR 0006 measurement and publication contract][measurement] with a dedicated
experimental configuration and manual workflow. Reuse existing helpers only
where they describe this selector. Preserve all three prior workflows,
historical evidence and CodeQL hardening.

1. On an ephemeral hosted Ubuntu 24.04 runner build unprivileged from fresh
   stock and patched extractions of the pin, with the verified devkitARM r32
   Buster archive, stock flags, recipes, regions and matched environment.
   Record input and patch digests, runner, tools and raw map identity. Before
   modified compilation require stock original ELF SHA-256
   `70623d5af228957d031691e32229b47e5bdc0b950e158d795daaba1125b7e63f`,
   map SHA-256 `2edd3b7e30bfef7d4e766222d8c67c681771d4db89101971c83029f9b5c5a1ff`
   after only historical toolchain-prefix normalisation, and occupied spans of
   6,708 executable and 246,912 static RAM bytes. Any mismatch stops the pair.
2. Measure the complete selector described above. To corroborate overflow,
   establish a fresh, complete object/library inventory and invocation of the
   expected final link with its full ordered inputs, flags, script and output.
   Reconcile the linker region diagnostic, attempted allocated map extents and
   all companion diagnostics. A corroborated overflow is a no-fit. Compiler
   or assembler failure, missing objects, contradictory diagnostics or an
   unverified extent leave the result unresolved. [Complete-link precedent][adapter]
3. On success reconcile original ELF, map and LOAD file/memory ranges from
   origin to highest exclusive end in both regions, including gaps, alignment
   and BSS. Report trailing space and deltas. Static fit requires both regions
   to fit **and** independent review of the instructions reached from both
   dispatchers and drive initialisation. Trace the local routes, third endpoint,
   validation and arithmetic, geometry and signed
   OPEN/READ, intact read body and real IPC traps, ownership-sensitive close,
   terminal guards and persistence/refusal. Account for helpers, literals,
   veneers and visible stack adjustments. Missing paths, unexplained placement
   or inadequate evidence leave static fit open even after a successful link.
4. The first execution is sizing-only. Keep raw source, maps, unrestricted
   logs, objects, ELFs, disassembled instructions and literal contents in
   disposable scratch. Publish only reviewed, allowlisted, schema-validated
   structured measurements, including failure evidence. If independent path
   review needs more evidence, obtain a separate provenance review and owner
   retention decision **before** any later run or disclosure. [Publication boundary][publication]

## Approval and execution gates

1. Lloyd Smart explicitly accepted this bounded experiment on 28 November 2026,
   including the corrected native arithmetic fixture operands.
2. Independent ADR review is complete. Merge is required before implementation.
3. Separately authorised PC-only selector, native fixture and sizing-infrastructure task.
   Before publishing its patch, inventory the exact upstream files, reproduced
   context, per-file notices and project reuse. Review rights and compatibility
   with GPL-3.0-only contributions for this patch and its linked output.
   Withhold affected publication if unresolved. Earlier reviews cover their
   own inputs.
4. Independent implementation review, including the native fixture results.
5. Owner-GPG-signed implementation commit, verified fingerprint and ordinary
   PR to `develop`.
6. Merge the reviewed implementation.
7. Obtain fresh owner approval and first manual dispatch for the exact reviewed
   merged implementation SHA before compiling either ARM input. Require
   `workflow_dispatch` in `lloydsmart/wii-netdisc`, owner, actor and triggering
   actor `lloydsmart`, ref `refs/heads/develop`, the exact dedicated workflow
   path on that ref and attempt 1. Match the full approved lowercase 40-hex SHA
   to event and workflow SHAs. Check out the immutable event SHA and verify
   detached HEAD independently against the approval before provisioning.
   Any retry requires a fresh approved dispatch. [Hosted initiation][dispatch]

Acceptance alone authorises neither local toolchain installation nor upstream
build execution. Pushes, PRs and merges cannot start an ARM build.

## Alternatives and consequences

- **Configured provider with stock DIP.** Further research could avoid a DIP
  patch if it identifies who enforces exclusive admission and retires stale
  acquisitions. The same-ID counterexample already rules out request-only
  routing. [Provider-selection study][histories]
- **Direct TCP or IPC adapter.** The direct probe paid for networking in DIP.
  The separate-service adapter still paid for its transaction, ownership and
  diagnostic paths. Both complete links exceeded capacity. Reusing synchronous
  WFS removes the need for either interface in this candidate and leaves the
  whole cost of safe selection to be measured. [Direct result][direct] · [Adapter result][adapter]
- **FRAG-backed storage.** A virtual extent would require device initialisation,
  sector geometry and mapping, plus cooperation with GX's fragment-list
  selection. WFS already addresses the logical disc. [Storage study][storage]
- **Alternative executable placement.** Moving code needs evidence of an
  address range, its owner, lifetime and safe entry. This experiment measures
  the existing regions. [Placement study](../../research/separate-ios-service-placement.md)

Read-only NBD, raw ISO and wired Ethernet remain project preferences. Provider
placement, worker memory, deferred acknowledgement, Ethernet dependencies,
dispatcher/watchdog progress, network lifecycle through game handoff, actual
target authority, cache and IPC lifetime, safe runtime handback and game
compatibility remain unresolved. Neither a worker nor a final runtime design
follows from a static measurement. If safe runtime handback requires a deadline
enforced by DIP, return that larger interface to the owner. R0 remains open.
The hardware recovery gate remains closed.

[assessment]: ../../research/minimal-dip-selector-assessment.md
[admission]: ../../research/minimal-dip-selector-assessment.md#admission-and-mode-transitions
[ownership]: ../../research/minimal-dip-selector-assessment.md#ownership-at-the-dedicated-endpoint
[restore]: ../../research/minimal-dip-selector-assessment.md#initial-launch-and-ios-reload
[acceptance]: ../../research/minimal-dip-selector-assessment.md#footprint-and-proposed-acceptance-criteria
[histories]: ../../research/wbfs-provider-selection-study.md
[storage]: ../../research/storage-integration-architecture.md
[stock]: ../../research/d2x-build-baseline.md#original-dip-elf-footprint
[direct]: ../../research/experimental-dip-sizing-results.md
[adapter]: ../../research/experimental-adapter-sizing-results.md
[adr3]: 0003-stock-dip-build-strategy.md
[measurement]: 0006-dip-adapter-sizing-link.md#implementation-execution-and-interpretation
[publication]: ../../research/experimental_dip/README.md#publication-and-scratch-evidence
[dispatch]: ../../research/d2x-build-baseline.md#hosted-initiation-and-evidence
[wbfs]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c#L26-L98
[outer]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L675-L763
[inner]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L221-L673
[raw]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L42-L165
[gx]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L345-L425
[setters]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L477-L561
[load]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L86-L121
