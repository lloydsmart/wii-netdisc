# Can stock DIP select the right WBFS export?

R0-01 / R0-03 · Original Wii, IOS57 v5918 · Annotated PC study, 28 November 2026

**Conclusion.** Existing WFS requests cannot distinguish two images with the
same six-byte ID. Explicit provider configuration tells storage *which export*
the launcher selected. It still leaves storage to decide *which root open*
may use it. Giving the export to the next matching open can serve the wrong
disc on the very first read. Even an authenticated DI opener would leave two
launchers issuing the same setter through DI indistinguishable at storage.

A controlled launch of one game could preserve byte-for-byte stock DIP if an
independent mechanism admits only the intended selection, including across
abandonment and early restore. The pinned sources supply call order and
separate storage commands. They supply no such admission guarantee.
**Configured-provider selection remains unresolved.** A validated DIP device
choice merits investigation because it makes the local/virtual route observable
at open. Its executable cost, selection authority and export lifetime remain open.

## Evidence and observable boundary

**Source-verified.** The target is the Wii 57/5918 map with DIPP and the shared
EHCI/SDHC dispatcher. The d2x and USB Loader GX source files inspected for this
trace matched the blobs in the pinned trees on 28 November 2026. The comparison
below uses the two WFS-capable device paths. USB is the shared root in the
same-ID examples. SD retains its local role. [Base map][map] ·
[Storage investigation and decision rules](storage-integration-architecture.md#smallest-decisive-next-investigation)

| Participant | Information available on the pinned path |
| --- | --- |
| Frontend | GX knows its chosen game and holds a PPC descriptor for `/dev/di` opened in mode 0. `WDVD_SetUSBMode` supplies device and ID to DI and can include a partition word. An ordinary d2x image launch in `GameBooter::SetupDisc` selects local fragments. Deliberate WFS launch of a virtual image, including any export choice, would require launcher changes. The frontend sees the outer ioctl return. [GX open][gxdi] · [Setter][gxset] · [SetupDisc][gxsetup] |
| DIP | After the running-title check permits custom handling, `DI_EmulateCmd` handles `0xF4` by calling `WBFS_Close`, clearing the WBFS bit and, for a nonzero device, calling `WBFS_Open(device-1, id)`. Success enables WBFS and updates saved mode/device/fragment size. Zero device disables WBFS. The setter leaves FRAG state independent, and FRAG takes precedence on raw read. `devFd` is the result of DI's own storage open. DIP has no stock export field. [DI setters][setters] · [Raw dispatch][raw] · [WBFS client][wbclient] |
| Storage root | `EHCI_Loop` sees the open path, mode (1 from DIP) and d2x's `open.resultfd`. After the title gate, the USB root runs discovery once and returns that number as the RM handle. The SD path returns the shared `SDHC_FD`. Later ioctlv and close messages carry the service-side `message->fd`. The PPC DI descriptor, DI's storage descriptor and the handle returned by the RM have different owners. Numeric equality provides no evidence of caller or lifetime. [Message layout][ipc] · [Root, dispatch and close][loop] |
| WFS OPEN | On that handle, selector `0x57465301` has one six-byte input vector and no output vectors. Zero inner status selects the disc. The frontend partition word, original PPC caller, export and launch generation are absent. The USB dispatcher passes only the ID to `WBFS_OpenDisc`, which initialises storage, obtains capacity and opens a physical WBFS volume and disc. Its selected `hdd` and `disc` are module globals. SD has its own pair. [DIP client][wbclient] · [USB dispatch][dispatch] · [USB selection][wbserver] · [SD selection][sdserver] |
| WFS READ | Selector `0x57465302` has two four-byte inputs (u32 disc **word offset**, u32 **byte length**) and one output vector (destination, byte length). The request carries no ID. USB reads the selected global disc. DIP propagates a nonzero WFS status and synchronises the destination on zero. The inner success convention is complete data and status zero. [DIP client][wbclient] · [USB read][wbserver] |
| Close | There is no WFS disc-close command. `WBFS_Close` attempts `os_close` for any nonnegative descriptor, ignores the return and resets `devFd` to −1. USB root close clears matching UMS state or follows USB device close. SD close calls SD shutdown. Neither root-close branch establishes per-acquisition WBFS retirement. [DIP close][wbclient] · [RM close][loop] · [SD close][sdserver] |

A modified provider could keep a private record from the root open it handles
through WFS OPEN, READ and close. Such a record can remember a decision once
made, provided that later messages can be associated with a distinct live
acquisition. That property needs evidence for the target's handle translation
and reuse rules. SD's shared return value illustrates the danger of assuming
one unique RM handle per open. Allocating a record cannot tell the RM who
caused the open. Nor do a repeated
vector address or the title gate establish the original setter's identity.
StarStruck translates descriptors and supplies process credentials at open.
HAI names UID/GID in its layout. Neither establishes the meaning, provenance or
uniqueness of a credential on IOS57 v5918. DI's thread right in the drive-init
hook concerns FAT. [Kernel comparator][kopen] · [HAI layout][haiipc] ·
[Drive-init hook][initdrive] · [IPC ownership study](ios-ipc-ownership-and-fixture.md)

## Paper inputs and the request-only control (A)

The oracle has one local USB WBFS disc **L** and one immutable raw export
**V**, each of logical size `0x100002000` bytes. Both begin with the ASCII
disc ID `NET001`. The only other nonzero bytes in the synthetic logical images
are the following ASCII strings. No image files are needed.

| Read | WFS word offset | Byte interval, end excluded | L | V |
| --- | ---: | --- | --- | --- |
| Cross 4 GiB | `0x3fffffff` | `[0xfffffffc, 0x100000004)` | `LOCAL123` | `VIRT-123` |
| Wholly above | `0x40000004` | `[0x100000010, 0x100000018)` | `LOCAL456` | `VIRT-456` |

For the paired histories start with the same service state, both backings
available, WBFS the only selected read mode after a successful setter, and
DIP's two additive offsets zero. In the notation below, `root(h)` is a
successful mode-1 USB root open returning RM handle `h`, `open(h)` is the
six-byte WFS OPEN above, and `read(h)` is the eight-byte crossing read.
Hold every visible field equal between paired runs, including `resultfd`,
vector addresses, counts and extents. The letters L and V on the expected
side are known to the trace author. Neither the intended route, expected
bytes nor labels for successive IOS instances appear in these messages.

| History | Frontend intent and DIP state | Identical storage input through the read decision | Required answer |
| --- | --- | --- | --- |
| A-local | Select L via USB WFS. DIP retains its root fd. | `root(7), open(7) → 0, read(7)` | USB local, `LOCAL123` |
| A-virtual | Select V via the same setter and ID. DIP retains the same numeric fd in this run. | `root(7), open(7) → 0, read(7)` | Export V, `VIRT-123` |

**Deduction · A rejected.** The decision already differs at WFS OPEN, before
the output bytes exist. Either fixed choice gives one wrong read. Rejecting
both prevents a supported local launch. A header check also succeeds on both
images. The following histories add one piece of information at a time.

## Configured provider with stock DIP (B)

**Hypothesis.** An authorised launcher or bootstrap provisions an immutable
export identity/version, expected disc ID and byte size with the provider in
the IOS that will make the acquisition. The provider checks the export before
accepting the selection. A mutable name, size and six matching bytes would
allow a different revision to be served after reconnect. For an initial
launch without saved state, a changed frontend could do this after GX's
optional game-IOS switch and before its deliberate setter. Automatic restore
has an earlier deadline. [GX reload][gxreload] · [GX selection][gxsetup]

| Provider state before | Input or proposed control event | Required transition and evidence |
| --- | --- | --- |
| Idle | Authorised configure(V, size, ID) | Pending. Only the chosen coordinator may configure, replace or revoke. No such authority is identified on this path. |
| Pending | Root open | Reserve a private acquisition only if it belongs to the intended setter. Keep other permitted local acquisitions separate. The first unsupported decision is which root qualifies. |
| Reserved | Matching WFS OPEN on that live acquisition | Commit to V only on complete selection success. A failed/mismatched acquisition invalidates its reservation. Other handles cannot spend it. |
| Active | READ on bound acquisition | Serve only that immutable export, within its size. Local WFS state, UMS commands and SD use their own routes. |
| Pending, reserved or active | Abandonment, expiry, loss of coordinator, revoke, failed acquisition or close of owner | Cancel pending authority or block new reads on the affected binding. Retire outstanding work before reusing its identity. While old work could still arrive, reject ambiguous requests or prevent their submission. |
| IOS replaced | New service startup | Start with no volatile reservation or binding. Resolve ambiguous restore before ordinary local lookup. A fresh authorised selection also requires protection against delayed old requests. |

**Two attempts to enforce the reservation.**

1. **Take the next matching open.** Configure V. A local storage client opens
   the root, gets handle 7, sends `open(7)` and reads. The intended DI root
   arrives second on handle 8. The rule grants handle 7 `VIRT-123` where L
   required `LOCAL123`. The entitlement is spent before DI can use it.
   Reserving the first mode-1 root and checking its ID later has the same
   counterexample. Distinct handles allow bookkeeping after selection.
2. **Admit only a DI root.** Grant perfect immediate-opener recognition just
   for this test. After configure(V), a competing frontend issues the same
   permitted `0xF4(USB, NET001)` through DI first. In the comparison run the
   intended frontend issues it first. DI issues identical root and WFS OPEN
   requests in both. Even the immediate caller and DIP's static control
   addresses agree. Granting V serves the competitor. Rejecting that first
   open also rejects the intended launch in the paired run. Ordinary serial
   handling of DI commands permits both orders.

**Could an exclusive one-game interval suffice?** Yes, conditionally. A single
cooperating GX launch path can order its *own* configuration and setter. A
frontend change could suppress its other selection paths, including
`Disc_Mount` disabling WBFS and the normal fragment setter. This narrows
the application. To infer intent from order, an independent admission point
must also exclude other callers and already queued setters at DI, and either
exclude competing same-ID storage acquisitions or distinguish them at the
RM. It must cover the gap before consumption and prevent old work from
running when the next launch starts. Ordinary sector operations
can continue if their acquisitions and commands remain isolated. This
requires no concurrent multi-game support. [GX disc mount][gxdisc] ·
[GX setup][gxsetup] · [DI setters][setters] · [Storage dispatch][dispatch]

The title predicate tests global running-title/stealth state. When it blocks
custom handling, the setter goes to the original handler. When it admits
custom handling, the source check does not distinguish launchers. The EHCI
queue orders messages separately at storage. Neither mechanism grants one
coordinator exclusive admission across both calls. A launcher lock would
cover only its participants. **The restricted interval is a conditional
contract, with no identified target enforcer.** [Title predicate][stealth] ·
[DI setters][setters] · [EHCI loop][loop]

### Launch, interference and retirement histories

Each row starts with the stated participant state. Configuration, cancellation
and authorisation events below are proposed control-plane inputs. The storage
message notation always denotes the stock fields defined above. A conditional
result states what would follow *if* the missing prerequisite held.

| History and control | DIP and storage observations | Required route or bytes, and first gap |
| --- | --- | --- |
| L then V | Local `root(7), open(7), read(7)`. The next setter attempts close of the old fd and opens another root. Configure V before that setter. RM sees `root(8), open(8), read(8)`. | L gives `LOCAL123`. V must give `VIRT-123`. Conditional on intended-root recognition or enforced exclusion. The close of 7 must leave the new pending selection intact. |
| V then L | Begin with V bound to 8. Read, then revoke/retire V. For a fresh local setter DIP attempts close and makes `root(7), open(7), read(7)`. | `VIRT-123` then `LOCAL123`. Requires retirement of the old acquisition and safe admission of the new local one. Merely clearing a global export on any close also breaks the preceding history. |
| UMS and SD during selection | Between configure and commit, another USB handle issues UMS INIT/CAPACITY/sector READ. SD opens its own path, gets the shared SD handle and issues SD sector I/O or local WFS OPEN. Repeat during V's binding. | Stock local sector data or local SD selection. No consumption or mutation of V. Source distinguishes commands and SD dispatch. B must avoid spending a reservation at an unrelated USB root, before its first selector is known. [USB dispatch][dispatch] · [SD handler][sdserver] |
| Unrelated close | V is active on 8. RM receives CLOSE(7) for an unrelated local USB acquisition or a close on the SD handle, then `read(8)`. | Apply the appropriate local close. Return `VIRT-123` on 8. Conditional on acquisition-scoped retirement. A global close rule gives a counterexample. |
| Abandon before WFS OPEN | Configure V, acquire root 8, abandon before `open(8)`. Also consider abandonment before any root. No WFS success occurred. | Authenticated cancellation must invalidate pending/reserved state, with zero export reads. Expiry or coordinator loss needs an enforceable signal. An open on 8 after observed cancellation must fail even if the ID is present locally. |
| Delayed setter after abandonment | In the no-root case RM sees cancellation, then a fresh-looking `root(7), open(7)`. This can be the old virtual setter finally executing, or a new legitimate local setter. DIP supplies identical fields. | Old attempt must fail or have been prevented. New local attempt should yield L. Returning to default-local after cancel gives the stale attempt `LOCAL123`. Denying both is safe but leaves local service blocked until trusted readmission and exclusion of stale work. |
| Numeric reuse | Retire V on handle 7. A new local root also gets 7. Try READ before its WFS OPEN, then local OPEN, READ and close on the new acquisition. | First read has no new selection and must fail. After OPEN return `LOCAL123`. Close retires only the new record. A map keyed indefinitely by 7 leaks V. Fresh records suffice only with assured ordering/retirement of old reads, closes and replies before reuse. |
| No HDD | A changed launcher deliberately selects V without a local game mount. DI asks for the USB root in mode 1 and issues WFS OPEN. Stock first-root discovery runs and stock `WBFS_OpenDisc` requires USB init and nonzero capacity. | V must open and return `VIRT-123` without requiring a disk, its geometry or a local WBFS volume. B needs a root usable without an HDD and must dispatch V before physical WBFS startup. If discovery can block root acquisition, defer it until a local operation needs it. The stock root ignores the discovery return. Timely completion without a disk and a suitable frontend path remain unverified. [Root open][loop] · [Physical open][wbserver] · [GX setup][gxsetup] |
| Crossing and high reads | On the same bound acquisition issue both WFS reads in the oracle table, length and output extent 8. | For V return `VIRT-123`, then `VIRT-456`. Widen the word to 64 bits before multiplying by four. Check start against size, length against remaining bytes and output capacity before reading. A 32-bit shift maps the second start to 0x10 and gives eight zeros. This is a paper range check. |
| Short or failed read | V is active. Backing returns only the first four bytes of the crossing read, or returns an error. DIP still requested eight. | WFS must return failure for either injected outcome. No successful prefix, zero-fill or retry against L. Stock DIP returns the nonzero inner read result. Outer DI status and safe release of output storage remain unknown. [DIP read][wbclient] · [Raw dispatch][raw] |

### Failed replacement and GX's legacy retry

Start with an active WBFS selection and a valid old DI storage descriptor.
Exercise a replacement for which the title check permits the custom setter.
The trace fixes **only** the inner selection failure. Source establishes the
branches below. It does not provide measured outer returns. [GX wrapper][gxset] ·
[DIP setter][setters] · [DIP open/close][wbclient]

| Step | Participant observation and state | Selection consequence |
| --- | --- | --- |
| Old close | `0xF4` calls `WBFS_Close`. DIP issues close on its old descriptor, drops the result, resets it to −1 and clears WBFS mode. | Previous descriptor release and final retirement are unknown from the setter. A replacement cannot resurrect the previous binding. |
| Replacement root open returns an error to DIP | DIP stores the negative `os_open` result in `devFd`. It has no usable process descriptor and issues no WFS OPEN. In StarStruck, a successful RM reply can be followed by `IPC_EMAX` when no process descriptor slot is free. That path shows no compensating close. IOS57 behaviour remains unknown. [StarStruck open][kopen] · [IPC ownership study](ios-ipc-ownership-and-fixture.md) | Only independently established rejection before provider admission rules out an acquisition. Otherwise, keep any potentially affected provider reservation or acquisition unavailable for reuse until its disposition and retirement are established. |
| Replacement root succeeds, WFS OPEN fails | On the main branch the RM returns a handle, DIP retains its new nonnegative descriptor, and `open(h)` returns nonzero. WBFS stays clear. The setter skips the saved-state update. | Invalidate any reservation for the failed open. The acquired root still needs accounting. A prior saved tuple may remain. No virtual reads or fallback are authorised. |
| GX sees outer result | First outer result **unknown**. On 1 there is no retry. On any other value `WDVD_SetUSBMode` issues the legacy Hermes `0xFE`. | On d2x this opcode is SAVE_CONFIG. The d2x SAVE_CONFIG branch issues no second WFS OPEN. Issuing the retry supplies no evidence that the replacement succeeded. |
| Retry dispatch if issued | `Stealth_CheckEsRequest` tests `!stealth_mode \|\| es_request`. Predicate **unknown** here. False forwards to original DI. True enters the SAVE_CONFIG branch, where FFS, emulation-mode checks and save operations govern effects. Second outer result **unknown** if issued. | Neither a successful save nor a particular return follows. GX propagates negatives, maps outer 1 to wrapper 0, otherwise negates the return (outer 0 also yields 0). The wrapper cannot certify the binding. [GX opcodes][gxdi] · [D2x opcodes][dicodes] · [Predicate][espredicate] · [Save branch][savegate] |
| Later cleanup | On a subsequent admitted `0xF4`, including a disable, `WBFS_Close` attempts close on the retained *new* descriptor and resets it. | Keep the failed acquisition distinct until retirement. Its close outcome remains unknown to DIP. Do not reuse either old binding by number. |

### IOS replacement, restore and the next local launch

| History | What the participants can see | Required action and first gap |
| --- | --- | --- |
| IOS replacement | The oracle advances from one IOS instance to another with the same slot, ID and numerical handle. Start the provider with empty volatile state. DIP can load `/sys/dip.cfg` (mode, device, fragment size, plus a list for exact FRAG mode). The load path attempts deletion. | No inherited binding. The saved USB device and low-memory ID fit both L and V. An instance label is unavailable as a WFS discriminator. [Saved fields][modes] · [Config load/save][config] |
| Automatic restore before SetupDisc | On the reload branch GX calls `MountGamePartition(false) → Disc_Init → WDVD_Init`; a needed DI open can reach drive init before `SetupDisc`. The hook comment places init at the first DI open/ioctl/ioctlv. For saved WBFS, DIP restores mode and calls `WBFS_Open(device-1, (u8 *)0)`, ignoring its result. RM sees `root(7), open(7)`. | Either trusted durable evidence identifies the immutable V and a bootstrap reauthorises it **before the first relevant DI request**, or deny ambiguous OPEN before local lookup and fail subsequent reads on that acquisition. Missing V must never yield L. Neither early authority nor actual first-request timing is established. [GX reload][gxreload] · [Remount][gxmount] · [Disc_Init][gxinit] · [WDVD_Init][gxdi] · [Drive init][initdrive] · [Restore][restore] |
| Legitimate local after rejected restore | RM has denied the restore. Later it sees another USB root and the same six bytes. A deliberate local selection and a delayed virtual attempt can present this same suffix. DIP's retained mode after a failed reopen cannot decide it. | Only a fresh **authorised local launch decision** in the destination IOS, with the stale acquisition retired and the new setter exclusively admitted, would allow local WFS and `LOCAL123`. GX could request this event. Authentication, admission and quiescence have no evidenced enforcer. Withhold ambiguous reads until resolved. |

## Explicit DIP provider selection (C)

**Hypothesis · route comparison.** A changed frontend supplies a device choice
which modified DIP validates before indexing its path table, on both deliberate
set and restore. Local USB and local SD keep their existing device choices.
The virtual choice addresses a separate resource manager. The current setter
checks for a nonzero device before indexing the two-entry table. Sending an
extra value to stock DIP is outside this contract. [DIP setter][setters] ·
[Device table][wbclient] · [Restore path][restore]

| Replay | Observable difference under C | Result and residual requirement |
| --- | --- | --- |
| L then V, or V then L | Same ID and READ shape. Local opens name the USB RM. Virtual opens name the dedicated RM. The SD choice still names the SD RM. | Local USB reads `LOCAL123`; an authorised and bound V reads `VIRT-123`. A competing local same-ID open reaches a different endpoint and cannot consume V's reservation. Ordinary UMS/SD and local close stay at the local handlers. Virtual open bypasses physical WBFS init. |
| Competing setter or stale virtual OPEN | A competing **virtual** setter can also reach the dedicated RM. A competing local setter through DI can still replace DIP's selected mode. A delayed virtual choice still names the virtual endpoint. | Route ambiguity is removed for a correctly selected device. Admission of setters, authentication of export provisioning, per-acquisition binding and safe retirement still matter. An unbound virtual OPEN or READ must fail at the virtual endpoint. |
| Restore then fresh local | A valid saved virtual device can direct restore to the dedicated endpoint before GX setup. A later deliberate local device choice reaches local USB. | Check the virtual reopen result and withhold reads on failure. The device distinguishes the route but cannot identify the immutable export, attest freshness or reconstruct authority. Trusted rebinding or rejection remains necessary. |

## Decision and next evidence

**Research recommendation.** Examine one concrete enforcement boundary before
extending B. For the original Wii 57/5918, seek primary evidence for
(1) who can submit or retain a DI selection request across configuration and
cancellation, and (2) what trustworthy identity or exclusive access the USB RM
can establish at the resulting root open. Identify who can authorise or revoke
the export in that instance and how the provider verifies that authority.
Include direct storage clients and
the first DI open during remount. A positive result must name the enforcing
component, show how it admits the intended acquisition while excluding a
competing setter, and identify the event that safely readmits local selection
after a rejected restore. A source inventory can narrow GX's own callers.
The public d2x/GX paths and kernel comparators leave target kernel admission,
delivery/retirement and the actual first-request order unresolved. Without
target-specific evidence, stop B at that prerequisite. Another paper protocol
cannot establish it.

**Owner review.** Review whether a controlled single-game launcher and refusal
of ambiguous automatic restore are acceptable, and whether to prioritise that
target-evidence search or a source-only assessment of the explicit selector.
C is justified for investigation. Neither architecture selection nor a new
sizing run follows from these histories. The historical PC links still leave
1,484 executable bytes free in stock DIP and show overflows of 3,936 bytes
for the complete direct probe and 8,208 for the complete adapter. C has no
measured executable cost. [Stock footprint](d2x-build-baseline.md) ·
[Direct result](experimental-dip-sizing-results.md) · [Adapter result](experimental-adapter-sizing-results.md)

The traces establish conditional selection properties only. Safe deferred WFS
acknowledgement, worker placement and memory, EHCI/SDHC/watchdog progress,
Ethernet controller independence, network permissions, cache visibility and
producer retirement each need separate evidence. Network session survival
through game cleanup, actual IOS reload behaviour, NBD interoperability and
performance, and game compatibility also remain open. R0 remains open and
the hardware recovery gate remains closed.

[map]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302
[gxdi]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L8-L60
[gxset]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L345-L425
[gxsetup]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L217-L255
[setters]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L479-L562
[raw]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L42-L165
[wbclient]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c#L26-L98
[ipc]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/ipc.h#L47-L106
[loop]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L283-L466
[dispatch]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L81-L252
[wbserver]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/wbfs.c#L34-L96
[sdserver]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdhc_server.c#L29-L200
[kopen]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/filedesc/calls_inner.c#L109-L173
[haiipc]: https://github.com/ymweiss/HAI-Riivolution/blob/e67de6991ec24252acadd2c4b0918f21e83c2528/libios/include/ipc.h#L49-L103
[initdrive]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L765-L790
[gxreload]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L558-L579
[gxdisc]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/disc.c#L317-L362
[stealth]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/swi.c#L153-L161
[dicodes]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/ioctl.h#L23-L59
[espredicate]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/swi.c#L162-L169
[savegate]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L575-L629
[modes]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.h#L35-L94
[config]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L27-L155
[gxmount]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/MountGamePartition.cpp#L145-L199
[gxinit]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/disc.c#L281-L285
[restore]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L167-L219
