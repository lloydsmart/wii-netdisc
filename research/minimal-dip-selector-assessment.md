# Can a third WBFS device select a network disc?

R0-01 / R0-03 / R0-06 · Original Wii, IOS57 v5918 · 28 November 2026

**Conclusion.** A dedicated storage endpoint makes a small DIP selector credible enough
to size. DIP already sends the two operations a logical disc provider needs. The extra
device makes the choice between local and virtual storage explicit even when two discs
have the same six-byte ID. It costs more than a path-table entry. DIP must validate both
ways into the table, keep an unbound selection from reading any media, and account for
a root descriptor even when disc selection fails. Neither executable fit nor runtime
feasibility has been demonstrated. The stock-DIP, configured-provider alternative
remains unresolved. [Previous selection study](wbfs-provider-selection-study.md)

**Proposed first experiment.** Size a selector for one deliberately configured launch
and refusal of automatic virtual restore. Keep the body of `WBFS_Read`, its synchronous
WFS interface and both local devices. Initialise disc geometry before exposing the
binding. A failed acquisition or refused restore blocks media for the rest of that
IOS instance. Leave export
identity, network I/O and retirement of provider-owned work at the provider. A restricted
launcher, control of which IOS may consume saved state, and an authority that can retire
the old binding are assumptions for owner review.

## What the pinned sources establish

**Source-verified.** Inspected the setter, restore and read call chains, searched the
device definitions and registration sites in d2x `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`,
and followed the selection call sites in USB Loader GX
`e25c4f3501ed957b7db73f79c51fdf00715ab2e2`. The Wii 57/5918 map selects DIPP and
EHCI, whose loop also registers the SDHC endpoint. The original DI dispatcher and IOS57 kernel are outside
these source trees. [Target map][map] · [Three DI hook sites][hooks]

| Device consumer | Stock meaning and consequence |
| --- | --- |
| DIP `DI_EmulateCmd`, WBFS setter (`0xF4`) | After the running-title gate, word 1 is a u32. Zero closes/disables WBFS. For nonzero it passes device minus one and six bytes starting at word 2 to `WBFS_Open`. It first closes the old fd and clears WBFS. Only inner result zero sets WBFS and updates saved mode, device and zero fragment size. A disable or failed replacement can leave an old saved tuple in memory. [Setters][setters] |
| DIP `WBFS_Open` | Its other caller is `__DI_InitDriveEmulation`, which also subtracts one. `devFs[0]` is `/dev/usb2` and `devFs[1]` is `/dev/sdio/sdhc`. Neither caller establishes the array bound. The client opens mode 1 and sends WFS OPEN on its process descriptor. Storage sees the endpoint and six-byte ID. The device word and any GX partition word stop at DIP. [Client][wbclient] · [Restore][restore] |
| DIP FRAG setter and restore | `0xF9` uses its own device, list address and size. `Frag_Init` accepts only USB 1 and SDHC 2. Both setters write the same saved tuple, and each changes only its own emulation bit. With both bits set, restore tries WBFS first, while `__DI_ReadUnencrypted` reads FRAG first. FRAG errors from initialisation go in the output word on the handled setter path. [Setters][setters] · [Fragment constants and implementation][frag] · [Read order][raw] |
| Persistence | `dipConfigState` contains three u32s (mode, device, fragment size). The ES-gated save serialises the cached tuple when a live emulation bit is set. `DI_Config_Save/Load` append/read a list only for **exact** FRAG mode. Load checks the header read length and attempts deletion after reading. The independent FAT/FFS device calculation serves NAND emulation. [Layout][modes] · [Save gate][savegate] · [Serialisation][config] · [FFS restore][restore] |
| GX | `Disc_SetUSB` calls `WDVD_SetUSBMode(id, -1)`. That wrapper sends USB 1 for an ID and zero for a null ID. Its optional partition goes in word 5. GX's local libwbfs enum uses SDHC **0** and USB 1. Its separate fragment-list launcher explicitly sends SD **2** or USB 1. Propagating the library enum to the DI setter would disable WBFS for SD. [Disc wrapper][gxdisc] · [WDVD setter][gxset] · [Local enum][gxenum] · [Fragment setter][gxfrag] |

**Namespace check.** The next contiguous table position would correspond to wire value
3. The pinned WBFS setter, table, FRAG definitions and GX sender show no assignment of
that position. On stock DIP it already lies outside the table. Values outside the
agreed set, including reserved holes, have no default route. The DI command space,
WFS command space and device word are distinct. GX even has a separate DVD patch
definition for `0xF4`. Neither the WBFS GET result nor MODE GET reports supported
devices. [DI commands][dicodes] · [Mode queries][setters] · [GX DVD definition][gxpatch]

The target's EHCI loop registers USB and SD on one queue, recognises the exact SD
root, and also dispatches children of the USB root. Other d2x modules register
`/dev/mload`, `fat` and `$`. Keep the third endpoint outside existing device subtrees.
The proposed experimental pair is device 3 and `/dev/wnd`. That literal did not
occur in the inspected d2x and GX C/C++ sources and headers. Allocation needs
owner approval. Before use, verify the actual target namespace and prefix matching, exclusive
registration, reachability/permissions from DI, and the identity of the registrant.
A successful open by name alone cannot authenticate a service. [EHCI loop][loop] ·
[SD registration][sdserver] · [MLOAD registration][mload] · [FAT registrations][fat]

## Modification boundary to size

**Hypothesis.** The following is one complete DIP-side candidate. Paths are relative
to `source/dip-plugin/`. It has no new public mode bit, DI command or WFS opcode.

| File and symbol | Required change |
| --- | --- |
| `wbfs.h`, `wbfs.c` · `devFs`, `WBFS_Open` | Name the agreed virtual choice once in the DIP WBFS header. Use one checked lookup taking the original one-based u32, shared by setter and restore. Admit only the two local values and the agreed virtual choice, require a populated in-bounds entry, then form the index. Zero is handled by the setter alone. Extend the table by one endpoint. Pass the original device to `WBFS_Open` from both sites that open a root. Never issue an open to classify an invalid device or a refused restore. [Header][wbh] · [Client][wbclient] |
| `wbfs.c`, `wbfs.h` · `devFd`, open/close | Distinguish a known root awaiting WFS OPEN from a readable binding. Publish the virtual fd for reads only on exact OPEN success. On failure dispose of a known root once when safe. For the sizing candidate, return the signed close disposition from `WBFS_Close` to the transition code, detach the fd from further use, and let ordinary local callers keep their existing behaviour. No extra close opcode. [Open, close and read][wbclient] |
| `plugin.c` · `DI_EmulateIoctl`, `DI_EmulateCmd` | Validate the selection envelope at the length-bearing entry. Preserve the existing title gate. Use the checked route for `0xF4`, coordinate `0xF9`, and keep a private indication that virtual selection is blocked or bound. Refuse media commands while blocked before calling a stock handler or touching output. Keep mode bits and `dipCfgState` consistent at every virtual transition, including the snapshot used by SAVE_CONFIG. [Outer dispatch][outer] · [Inner dispatch][cmd] · [Setters][setters] · [Save gate][savegate] |
| `plugin.c` · virtual bind, `__DI_ResetConfig`, `__DI_ReadUnencrypted` | Share the stock geometry reset (type and both offsets) with the successful virtual bind. In the bound virtual raw-read path convert an unexpected positive status to a negative failure before any READID consumer sees it. [Reset and read helpers][raw] |
| `plugin.c` · `__DI_InitDriveEmulation` | Classify the saved device and mode before making either live. Check reopen results. Recognise virtual intent even in a contradictory record, refuse untrusted virtual restore, establish the blocked state and continue independent FFS setup. Retain ordinary valid local restore. [Restore][restore] |

The body of `WBFS_Read`, its aligned vectors and scalar buffer, the WFS constants and
its existing traps can remain unchanged under the provider contract below. `plugin.h`,
`config.c/.h`, `ioctl.h`, `frag.c/.h`, the local USB/SD servers, `dip.c`, hook addresses,
syscall library, linker script and stock build recipe can remain unchanged. Neither
`MODE_EMUL` nor the on-disk layout needs an extension. No provider, GX changes,
mailbox, TCP code, journal or new library belongs in the DIP sizing input.
[Definitions][modes] · [Storage contracts](storage-integration-architecture.md#contracts-at-the-storage-boundary)

### Admission and mode transitions

Validate while the actual input extent is known. The outer ioctl structure carries
`inbuf/inlen` and `iobuf/iolen`. The inner command decodes the high byte of word 0
and uses its `size` for output. It cannot use that argument to prove six ID bytes
exist. Require a readable aligned command and device (8 bytes), agreement between
the outer selector and inner command byte, and, for selection, six further readable
bytes at byte offset 8. GX supplies 32 input bytes. Zero needs no ID. Check before
closing, subtracting, indexing or copying. Preserve local callers' unused trailing
fields. An inaccessible buffer, truncated ID, wrong envelope or unknown device
rejects without spending the old selection or opening a root. Rejecting a malformed command leaves a previously valid local launch intact. If
an authorised virtual launch is already in progress, keep its block in force on
malformed input and make the launcher abort. The old route must never satisfy
that launch.
[Ioctl layout][envelope] · [PPC envelope][gxset] · [Command hook][hooks]

A minimal way to establish this boundary for the new choice is to handle a validated
virtual setter at the outer hook using a stable copy of the fields and to reject a
virtual setter that reaches the inner switch alone. If the running-title gate
denies the new choice, return failure without forwarding it to the original
handler. Apply the same device allowlist
to the inner local path. Preserve valid legacy forwarding and its status convention.
For malformed envelopes that might reach the inner setter by a different outer
command, require a verified length-checked dispatch path or reject before dispatch.
The original IOS handler's validation, buffer coherence and serialisation are target
dependencies. The single fd and shared
vector/control buffers also require serial access through synchronous completion,
including against replacement and reset. If the restricted caller and target
cannot supply that guarantee, the link must include the required exclusion or
the candidate stops at that dependency.

| Event | Required observable result for the candidate |
| --- | --- |
| Valid local USB, SD, FRAG or disable, outside a virtual launch | Preserve the existing local roots, parameters, geometry, results and independent FRAG behaviour. Zero disables WBFS and issues no OPEN. A saved zero with WBFS selected is invalid. |
| Deliberate virtual selection from an eligible local or idle state | Block media while the setter is in progress. Record virtual intent with zero fragment size. Release any FRAG list and clear FRAG. Detach and close a known previous WBFS root once. A nonzero or ambiguous close stops the transition before the virtual root open. Admission from an active local route presupposes that its synchronous I/O has finished. If prior ownership remains unresolved, even a zero close leaves the instance terminal. Only a usable new root and WFS OPEN status zero permit the commit. Initialise geometry, publish the binding with WBFS set and FRAG clear, then report success. |
| Bound virtual, then another setter | The restricted one-game launcher gets one virtual binding. Reject subsequent virtual, USB, SD, FRAG and disable setters without acquiring another root or switching media. Normal reset of a bound disc retains the emulation bits. |
| Failed or ambiguous acquisition/close, or refused virtual restore | Latch a terminal block for this IOS instance, including when replacement of a local selection fails after admission. Keep WBFS intent, clear FRAG and remove the fd from the read path. Both dispatchers reject selection, disable, reset and media commands before storage access or forwarding. A mode query can report intent only. |

Clearing only WBFS exposes FRAG, DVDROM or WOD according to the remaining bits.
Retaining WBFS with FRAG set still reads FRAG. Clearing both emulation bits can
also make READID and reset call original DI. Place the blocked check ahead of
media-capable forwarding, including a custom DVD command or unknown forwarded
operation. The small conservative policy is to reject all such commands while
blocked. Allow only non-media controls needed to report intent or persist the
canonical refusal record. Neither control releases the block.
At the inner hook apply the same rule to internal commands. Forwarded encrypted
reads in a bound game and original-DI ioctlv/partition paths have incomplete
source coverage. Keep media admission closed at the launcher across these paths
until a binding exists.
Target coverage is a condition of a runtime claim. [Raw dispatch][raw] ·
[Inner command and default][innerend] · [Outer default][outer] ·
[Encrypted-read trace](r0-01-r0-02-source-investigation.md)

### Fresh geometry at virtual bind

**Source-verified.** The stock WBFS setter leaves `config.type` and both word offsets
in place. With a prior DVD5 type, `__DI_CheckOffset` rejects the layer probe at
`0x47000000` against the exclusive DVD5 limit `0x46090000`, before WFS sees a read.
`__DI_CheckDisc` then records DVD5 on that nonzero result. Even a permitted read
would have both old offsets added before dispatch. GX's `SetupDisc` calls
`Disc_Open(false)`, which goes directly to `WDVD_ReadDiskId`. [WBFS setter][setters] ·
[Range check and probe][raw] · [Disc lengths][lengths] · [GX setup][gxsetup] · [Disc_Open][gxopen]

**Sizing decision.** Use the three geometry assignments from `__DI_ResetConfig`
in a small shared function in `plugin.c`. The normal reset still performs all
its existing actions. The successful virtual setter calls only the geometry part
after WFS OPEN returns zero, with reads still blocked. It sets type to
`DISC_UNKNOWN` and both offsets to zero before making the fd readable or returning
outer success. Calling the whole reset helper would also clear CRYPT, DVDROM,
error, cover and `noreset`. Issuing the RESET command would additionally consult
`noreset` and could stop the motor and set the cover bit or forward to DI. None
of those side effects is needed for the new geometry. Local setters retain their
stock behaviour. [Type and modes][modes] · [Reset helper][raw] · [RESET command][cmd]

READID can now read the virtual header at word zero. On a successful non-GC header,
the existing layer check reaches the provider for one 2,048-byte sector at word
`0x47000000`. Success sets `DISC_DVD9`. A genuine transport failure on that probe
still looks like an out-of-range DVD5 read to `__DI_CheckDisc`, which returns void.
Signed error handling fixes header consumption, but does not distinguish those
probe outcomes. Diagnosing them on target remains open. [READID branch][cmd] · [Layer check][raw]

## Ownership at the dedicated endpoint

**Source-verified.** Stock `WBFS_Open` writes the root-open result into `devFd`
before issuing WFS OPEN. Nonnegative includes fd zero. A failed WFS OPEN can
therefore leave a known open root. A negative root-open return gives DIP no usable
process fd. The public StarStruck comparator has a path where the service accepts
an open before process descriptor allocation fails. This establishes why provider
ownership can be ambiguous, without establishing the IOS57 kernel implementation.
Stock `WBFS_Close` attempts one close, ignores its result and resets the variable.
[Client][wbclient] · [Descriptor allocation and close][kfd] · [IPC ownership findings](ios-ipc-ownership-and-fixture.md#ipc-01--what-an-arm-caller-can-infer-from-a-return)

| Event | DIP obligation | Separate provider obligation or assumption |
| --- | --- | --- |
| Acquire and bind | Keep reads blocked until both opens succeed. Treat any nonzero WFS OPEN status as failure. Associate the fd with this selection only. | Require trusted configuration of one immutable export/version, length and expected ID. Authorise the acquisition, validate the ID, then bind that acquisition to that export. The new endpoint distinguishes local from virtual. Two virtual exports with the same ID still require authority. |
| Negative root open or ambiguous reply | Use no fd, never guess a close target, return failure on a completed call and latch the terminal block. No replacement occurs in this instance. | Bound unclaimed acquisitions and revoke/retire or isolate them even if DIP never receives a handle or close. Expiry blocks new service but cannot release a live loan. |
| WFS OPEN fails on a known root | Keep the newly acquired fd out of the read path. After the call's loans are safe, issue one close for that acquisition. An ambiguous outstanding call pins its controls until safe disposition. | Invalidate partial binding. Prevent late success or an abandoned root from acquiring a later export. |
| Replace, close, revoke or lose service | Stop new reads first. A close result is evidence about the attempt. Latch terminal failure on a failed or ambiguous close during virtual selection or cleanup. A later exact-zero close result cannot reopen admission. Never retry a saved numeric fd after reuse. A stalled synchronous call may leave DIP waiting. | Revoke the right to publish, drain or isolate late work and distinguish acquisition lifetimes even if the process fd or RM handle number repeats. Keep old writes and delayed CLOSE/READ from affecting the next owner. A second root must never inherit a previous binding. |

**Recovery contract proposed for sizing.** DIP can observe the setter, call results
and its own state. The setter carries no proof that a producer has retired or that a
new caller may release a failed binding. Consequently a failed admitted acquisition,
ambiguous ownership or rejected virtual restore is terminal for this instance.
Only the *same in-progress setter* may change its temporary block to bound on a
successful commit. Once terminal, no command, successful cleanup or late reply
clears it. DIP may attempt one close of a known root when its synchronous loan has
safely ended. Use the signed outcome for the close decision and retain unresolved obligations. A
failed close prevents any further DIP acquisition or use of that fd number in this
instance, even if the kernel later reassigns it. A zero close still leaves the
block latched if a producer can finish late. A stalled call can keep DIP pending.

The provider must deny new work on an abandoned binding, revoke its right to
publish, and drain or isolate old requests, descriptors and buffers, including
unknown acquisitions for which DIP could never close a root. The external launcher
or recovery procedure must independently establish that the previous instance can
no longer submit work, old producers cannot access the new instance's buffers or
bindings, stale saved intent cannot rearm, and the intended compatible build and
authorised export are ready. Only then may a *fresh* instance take an ordinary
deliberate selection. A reset, slot, boot marker or new numeric fd supplies none
of that evidence. Safe recovery by IOS replacement or reboot has yet to be
demonstrated. The fixture can exercise fresh initialisation separately. It cannot
grant the running DIP an authorised/retired flag or prove external retirement.

**Synchronous read contract.** WFS OPEN (`0x57465301`) has one six-byte input and
no output. WFS READ (`0x57465302`) has two four-byte inputs, a disc **word offset**
and a **byte count**, and one output vector of exactly that count. The provider
must validate counts, extents and binding, widen before multiplying by four and
check the entire range against the immutable export, including reads crossing
4 GiB. DIP adds its two configured offsets in u32 before IPC, and D0 converts
units by shifts. Overflow already lost at DIP cannot be recovered downstream.
Restrict the first experiment to proven non-wrapping offset additions/conversions
(e.g. both additive offsets zero), or charge necessary checked arithmetic to DIP.
[Client][wbclient] · [Offset arithmetic][raw] · [D0 conversion][cmd]

### Signed results at the WFS and DI boundaries

**Source-verified.** Stock `WBFS_Open` returns the signed WFS OPEN result after
a successful root open. The inner `DI_EmulateCmd` WBFS setter commits only on zero
and returns its command result. Outer `DI_EmulateIoctl` starts with result 1 but
has no stock `0xF4` case. Its default returns `DI_HandleIoctl`'s result. The
assembly jumps to the original IOS ioctl continuation. How that continuation
invokes the inner command and translates its result is outside the pinned source.
GX requires raw outer 1 on the first ioctl to avoid its retry. [Client][wbclient] ·
[Inner setter][setters] · [Inner return][innerend] · [Outer default and return][outer] ·
[Continuation addresses][hooks] · [Assembly forwarding][trampoline] · [GX wrapper][gxset]

| Boundary | Signed contract for the measured virtual path |
| --- | --- |
| WFS OPEN and selection | A nonnegative root fd, including zero, permits WFS OPEN. Exactly zero from WFS OPEN permits binding. Preserve a negative failure and map an unexpected positive result (including +1) to the existing `IPC_EINVAL` (−101) for an invalid provider status. Keep any known root subject to the one-close rule. |
| Deliberate outer `0xF4` | Handle the validated virtual request directly in `DI_EmulateIoctl`. Return 1 only after binding and geometry commit. Return a negative error on failure. This path bypasses the original handler and has no inner DI command result. A virtual setter arriving only at `DI_EmulateCmd` returns a negative failure. Local forwarded setters keep their stock path. Verify what the PPC caller actually receives separately on target. |
| WFS READ and inner READID | Provider zero promises the complete coherent range. Short data, premature EOF, revocation, range and transport failures require a negative result. `WBFS_Read` passes every nonzero result through. In `__DI_ReadUnencrypted` on the bound virtual route, preserve zero and negative results and translate any positive WFS return to `IPC_EINVAL`. Return immediately with no other media attempt. Apply the same negative failure convention to a virtual pre-dispatch range rejection. Local USB/SD retain their statuses. |

`__DI_ReadDiscId` tests only for a negative result before inspecting WOD magic
and possibly calling `DI_ReadHash`. The virtual conversion must therefore occur
before that inspection. Inner READID returns the negative header-read failure
and skips both hash and layer detection. Matching the signed inner result does
not establish the raw PPC result for a read forwarded by original IOS.
[Header read and hash][raw] · [READID dispatch][cmd] · [IPC error definitions][ipcerrors]

`WBFS_Read` cleans its control storage before READ and synchronises the destination
on zero. OPEN uses its static six-byte copy and vector without the explicit READ
flushes. Target cache coherence remains a prerequisite on both operations.
[Client][wbclient] · [Cache analysis](storage-integration-architecture.md#buffer-ownership-and-diagnostic-cost)

The provider owns read-only NBD negotiation, reply matching, deadlines, partial
transfer assembly, cancellation and its scratch buffers. Retain the IPC request
and its destination until exactly one final reply. Require exclusive, coherent
access and bounded writes to the requested extent. After revoke, late producers
may access only provider-owned storage. If they can still write the caller's
buffer, keep the loan pending. If the RM can stall, synchronous IPC supplies no
independent DIP deadline. A caller-side bounded handback requirement would reopen
the modification boundary. Worker memory, placement, IOS networking authority,
dispatcher/watchdog progress, scheduling, shared Ethernet dependencies and GX or
game-requested network cleanup all remain open. [Storage dependency study](storage-integration-architecture.md#who-waits-for-whom) ·
[IOS57 network lifecycle](r0-02-r0-03-ios57-v5918-network-lifecycle.md)

## Initial launch and IOS reload

| Case | Earliest decision and required behaviour |
| --- | --- |
| A. Initial deliberate launch | In the final compatible IOS instance, a trusted launcher establishes an exclusive launch interval, configures a particular immutable export and checks readiness before sending the virtual setter. Require successful selection before the first read or game handoff. Start from a trusted instance with an eligible local or idle route. Keep direct clients, competing setters and previously queued work from taking the virtual acquisition. Ordinary local opens now address different roots. |
| B. Automatic restoration | The saved u32 can identify the virtual **route**. The three-word record has no immutable export, authority or acquisition identity. Stock restore copies the saved mode, uses the ID at low-memory address zero and ignores the WBFS reopen result. Safe rebind requires independently verified identity/version, new authority in this IOS and a ready provider **before the first restoring DI request**, followed by a checked new acquisition. A matching ID, path, fd or same IOS slot supplies none of this. Defer B. |
| C. Refuse virtual restore | In `__DI_InitDriveEmulation`, recognise the virtual device before using the saved mode, opening any root, copying the low-memory ID or initialising FRAG. Perform no storage open. Install blocked virtual intent, WBFS set, FRAG clear, zero saved fragment size, and no readable descriptor. Reject inconsistent virtual tuples and out-of-range WBFS records into a blocked state too. First read fails, even on a same-ID local disc. Refusal itself acquires no fd. Old-instance acquisitions still require independent retirement. The restoring instance stays terminal even if a launcher later offers a valid setter. |

**Why C needs a persistence rule.** For virtual intent, the canonical tuple contains WBFS mode, the virtual device and zero fragment size. Keep the in-memory save tuple canonical on
entry to blocked state, after an admitted replacement fails, and on commit. Otherwise a later ES save can resurrect the previous local or
fragment selection. If a *compatible* reload is permitted, a blocked or bound
virtual save must reproduce only virtual intent, so the next restore again refuses.
The loaded file is consumed with an attempted delete whose result is ignored. An
unreadable, short, stale or missing record cannot reliably identify a prior launch.
ES also ignores the result of its DI save before its redirect. Enforce compatible
destination IOS and stop game access across uncontrolled reloads independently of
this file. In particular, never leave an extended device value for an unmodified
DIP to restore. If that exclusion, safe save/consumption or trusted restart cannot
be established, restrict the proof of concept to one controlled IOS lifetime and
abort on reload. Ordinary local save semantics apply in a trusted fresh start
without a refused restore. [Serialisation][config] · [ES save and redirect][es] ·
[Drive-init hook][initdrive] · [Prior restore analysis](wbfs-provider-selection-study.md)

**Minimum frontend cooperation.** A dedicated launcher or authorised bootstrap could
supply A and C without changing GX. For a GX integration, the decisions occur at
specific points in the existing flow.

1. After `BootGame`'s optional game-cIOS switch, positively identify the **running**
   reviewed selector build and protocol mapping, for example through a trusted bootstrap
   that loaded and verified that exact build. Recheck after every IOS transition.
   Stock GX recognises the d2x family, slot and base. A provider announcement, mode
   query, version guess or trial `0xF4` with the extra value cannot establish DIP
   support. Abort before transmitting it if support is unknown. On reload
   `MountGamePartition(false)` can call `Disc_Init` → `WDVD_Init` and open DI before
   `SetupDisc`. Launch-time configuration can satisfy A and still be too late for B.
   [GX IOS family checks][gxios] · [Reload and setup][gxboot] · [Remount][gxmount] ·
   [DI open][gxdi] · [Drive-init hook][initdrive]
2. Configure the provider and deliberately send the WBFS setter in that instance.
   `GameBooter::SetupDisc` normally constructs fragments for d2x. Its WFS branch
   targets Waninkoko revisions below 18. A virtual launch must bypass local list
   construction, avoid the physical-disc branch and exclude the zero setters used
   by disc mounting and installation. A launcher lock covers only cooperating
   callers. Which target component enforces admission of virtual selection and
   direct provider opens remains an owner-visible dependency. [SetupDisc][gxsetup] ·
   [Mount and disable][gxdisc] · [Install path][gxinstall]
3. For the virtual path issue **one** `0xF4`. Require exactly raw outer result 1
   before proceeding to `Disc_Open(false)`, partition setup or handoff. Stock
   `WDVD_SetUSBMode` retries every other result with Hermes `0xFE`, then its
   conversion can turn raw zero into apparent success. On d2x `0xFE` is SAVE_CONFIG.
   The ES predicate can admit it when stealth is off or ES is requesting, otherwise
   control passes to original DI. Suppress this retry for virtual attempts. Abort
   on ambiguous or failed selection and revoke the intended export. Preserve legacy
   handling for existing local launch paths. [GX status and retry][gxset] ·
   [ES predicate][stealth] · [Save handler][savegate] · [GX launch error path][gxboot]

## Footprint and proposed acceptance criteria

**Experimentally verified on PC, historical controls.** Stock DIP occupies 6,708
of 8,192 executable bytes, leaving **1,484 bytes**. Its static RAM span is 246,912
of 262,144 bytes, leaving **15,232 bytes**. ADR 0005's complete direct probe
attempted 12,128 executable bytes (3,936 over). ADR 0006's complete adapter
attempted 16,400 (8,208 over). Both remain confirmed no-fit results.
[Stock measurement](d2x-build-baseline.md#original-dip-elf-footprint) ·
[Direct link](experimental-dip-sizing-results.md) · [Adapter link](experimental-adapter-sizing-results.md)

**Source-level estimate.** One additional table pointer is four bytes on this
ABI, plus the endpoint string including NUL before placement. The proposal adds
private route state, transient fd/status and validated selector fields. Count the
geometry reset, signed OPEN and READ handling, checked close, guards in both
dispatchers and terminal restore refusal in the modified span. Reuse the existing
static WFS controls and vectors, read function, FRAG cleanup, config format and IPC
calls. No new heap buffer or network dependency is inherent in DIP. The linker
places ordinary data, rodata and BSS in RAM. Instruction literals, alignment,
helpers, veneers, stack and altered placement can change either span. The modified
occupancy and runtime stack margin are unknown. [Stock linker regions][layout]

**Recommendation for owner review.** A matched link is justified because it can
measure this entire decision path without a network service. A table-only link
would omit the code most likely to change the result.

**Native fixture acceptance.** In a separately approved task, drive the real changed
`DI_EmulateIoctl` and `DI_EmulateCmd`, their selection/restore logic and the intact
`WBFS_Read` body. Script only their external dependencies. Count root opens, WFS
OPEN/READ calls by route, closes and their fd, FRAG and physical reads, `DI_ReadHash`,
`DI_CustomCmd`, and the two original handlers separately. Capture raw WFS status,
inner command result where invoked, and outer hook result where invoked.

| Scenario | Required observation |
| --- | --- |
| Ordinary controls and admission | USB and SD select their original roots with stock statuses. Disable, FRAG, reset and a physical disc read follow their normal paths with the expected calls and bytes. Give local and virtual discs the same ID but distinguish each backing by its bytes. Check zero, reserved/out-of-range and maximum u32, truncated or mismatched requests, both mode orders and a direct inner-only virtual setter. Check OPEN/READ vectors including a read crossing 4 GiB. |
| DVD5 to virtual DVD9 | Establish DVD5 and two nonzero prior offsets using stock paths. Drive the real outer setter, then the inner READID case without a frontend reset. At commit require unknown type and both offsets zero. Supply a successful non-GC Wii header at word zero and a successful 2,048-byte WFS READ at word `0x47000000`. Assert both reads reached the virtual fd at those exact offsets, the inner result is zero and the resulting type is DVD9. No FRAG or physical read may satisfy the probe. |
| Signed OPEN | With a valid root (include fd zero), inject zero, a negative error, +1 and another positive WFS OPEN result in separate runs. Require direct outer result 1 only on commit, the original negative on negative failure and `IPC_EINVAL` on a positive result. Count zero original-handler calls. Every failed OPEN on a known, safely closable root attempts one close and leaves the instance terminal. A negative root open makes zero WFS OPEN and close calls for that unknown acquisition. |
| Signed READ | In a bound instance, prefill READID output with stale WOD magic and enable the hash path in read control. Inject negative and unexpected positive WFS READ results without publishing new bytes. Expect the original negative and `IPC_EINVAL`, respectively, at inner READID. Count zero hash calls, layer probes, fallback reads and header acceptance. A successful header control must exercise the hash branch when enabled. Also script a genuine failed second-layer read after a successful header to record the stock DVD5 classification limitation. |
| Terminal ownership and restore | Fail the old-root close during replacement and assert no new root open. Separately fail WFS OPEN, then return a failed close or zero close with provider work still pending. Complete late work in provider-owned scratch and offer the old fd number on the next scripted open. Leave the real DIP state untouched. Verify the open goes unconsumed, the late bytes never reach caller output, and no second close uses that number. Attempt USB, SD, disable, virtual reselection, FRAG, reset, READID, raw/encrypted reads, custom and unknown commands at both dispatch boundaries. The terminal instance admits no next acquisition, repeated close, storage read, custom call or original-handler call for these commands. Caller output remains untouched on blocked reads. Exercise save-after-failure, invalid/mixed records, first-DI virtual restore and repeated save/reload refusal with the same assertions. |
| Trusted fresh start | Leave the failed instance terminal. In a separate fresh fixture process with normal initial state, no stale restore record and an independently configured synthetic provider, issue the ordinary compatible setter and read. A repeated fd number is harmless only under that isolation. This proves the fresh entry path. It does not prove a target teardown or provide an in-instance reset switch. |

A forwarded outer READID may use a scripted original handler to call the real inner
case. Label any resulting inner-to-outer translation as a fixture assumption. Assert
the real inner result separately. For the directly handled virtual setter, assert
the actual outer hook result without a translator. Whether the raw PPC return on
IOS57 meets the launcher contract remains a target check.

**Matched sizing acceptance.**

1. After independent review and fresh owner execution approval for the exact merged
   implementation SHA, compare a fresh stock and complete modified link under the
   historical toolchain, flags and regions. Require the control ELF, normalised map
   and both control spans to match the baseline. Reconcile original ELF/load and map
   extents, padding, dependencies and deltas. Verify reachability of both local
   routes, the third endpoint, unchanged READ and real IPC traps. Trace endpoint and range validation,
   fresh geometry before binding publication, signed OPEN/READ conversion,
   terminal guards, ownership-sensitive close and automatic restore refusal.
   Keep raw ELF, maps and disassembly in disposable scratch. Publish only
   reviewed, allowlisted structured evidence and review per-file provenance
   before publishing a patch. [Sizing evidence rules](experimental_dip/README.md#publication-and-scratch-evidence)
2. Accept **static fit** only if all required paths are retained and both regions fit.
   A corroborated overflow is a no-fit. A mismatched control, missing path, or
   unverified extent is inconclusive. Stop if safety requires a larger DIP interface
   and return that scope to the owner. Keep target namespace/authority, encrypted
   read re-entry, reload coverage, IPC/cache lifetime, provider progress and
   network/game compatibility open even if the link fits.

**Decisions reserved to the owner.** Review the restricted one-game launcher,
terminal-instance policy and independently trusted fresh start, refusal of
automatic restoration and handling of uncontrolled reloads, the
experimental selector/name and build-identification method, and whether to authorise
the native fixture and subsequent matched measurement. No provider placement or
runtime architecture has been selected. R0 remains open. The hardware recovery
gate remains closed.

[map]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302
[hooks]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/patches.c#L51-L75
[setters]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L477-L572
[wbclient]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c#L26-L98
[restore]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L167-L219
[frag]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/frag.c#L26-L332
[raw]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L42-L165
[modes]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.h#L35-L89
[savegate]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L575-L629
[config]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L27-L155
[gxdisc]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/disc.c#L317-L362
[gxset]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L345-L425
[gxenum]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/libs/libwbfs/libwbfs.h#L13-L18
[gxfrag]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/frag.c#L270-L293
[dicodes]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/ioctl.h#L23-L59
[gxpatch]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/patches/dvd_broadway.c#L48-L65
[loop]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L283-L466
[sdserver]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdhc_server.c#L29-L200
[mload]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L253-L266
[fat]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/fat-module/main.c#L378-L386
[wbh]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.h#L20-L28
[outer]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L675-L763
[cmd]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L221-L420
[envelope]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.h#L103-L116
[innerend]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L630-L673
[kfd]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/filedesc/calls_inner.c#L33-L207
[es]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/es-plugin/plugin.c#L457-L480
[initdrive]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L765-L790
[gxios]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/system/IosLoader.cpp#L59-L117
[gxboot]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L558-L632
[gxmount]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/MountGamePartition.cpp#L145-L199
[gxdi]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L8-L60
[gxsetup]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L217-L255
[gxinstall]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/menu/menu_install.cpp#L207-L218
[stealth]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/swi.c#L153-L169
[layout]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/link.ld
[lengths]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dip.h#L24-L30
[gxopen]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/disc.c#L287-L299
[trampoline]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dip_calls.s#L25-L61
[ipcerrors]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/ipc.h#L29-L36
