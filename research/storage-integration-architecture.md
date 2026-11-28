# Where could network storage replace a d2x backing store?

**Research finding · 28 November 2026 · original Wii, IOS57 v5918 · R0 open.**

**DIP could plausibly remain byte-for-byte stock.** Its narrowest existing
disc-oriented interface is the WBFS service call (its selector prefix is
`WFS`). DIP selects a disc by six
bytes, then asks for a logical word offset and a byte length. A provider
behind the existing resource name could answer those requests from a raw ISO
on a standard read-only NBD export. The physical WBFS partition walk happens
on the service side. The fragment path is a second stock-DIP candidate. One
extent can map every sector of a contiguous virtual ISO, but the device seen
by DIP must already support storage initialisation and consistent geometry.
Neither path carries an export name or an IOS-instance binding. [DIP WBFS client][wbclient] ·
[Fragment client][fraginit] · [USB WBFS implementation][wbserver]

**Study selection and isolation at WBFS open first.** On this base both stock
resource names lead to one EHCI/SDHC dispatcher. Blocking it on TCP would
also block local storage and its watchdog, and could block the USB traffic
that makes the TCP read possible. Moving the wait off that thread only helps
if the dispatcher can accept other messages and the worker needs no resource
held by the waiting request. GX normally selects fragments on d2x. Both
proposals need a provider and a way to select the export at launch. The
first question is whether that provider can distinguish the intended open
from a local open for a disc with the same ID.
[Storage loop][loop] · [GX selection][gxsetup]

| PC link evidence (bytes) | Stock | ADR 0005 direct probe | ADR 0006 IPC adapter |
| --- | ---: | ---: | ---: |
| Executable occupancy or attempted span | 6,708 | 12,128 | 16,400 |
| Executable region capacity | 8,192 | 8,192 | 8,192 |
| Overflow | None | 3,936 | 8,208 |

The measured stock headroom is **1,484 bytes**. The two modified spans are
failed links of complete diagnostics. No runtime proposed here has been
sized. [Stock measurement](d2x-build-baseline.md) ·
[Direct probe result](experimental-dip-sizing-results.md) · [Adapter result](experimental-adapter-sizing-results.md)

## Sources and scope of the trace

The source observations below use d2x `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`
and GX `e25c4f3501ed957b7db73f79c51fdf00715ab2e2`. The inspected source
copies were checked against Git blob IDs in those revisions' trees. The Wii
57/5918 map selects EHCI, FAT, MLOAD, DIPP, ES and FFSP. The USBS backend
used on other bases is a different target. Kernel, socket and game sources
used as comparators are identified where they enter the argument. Original
IOS57 DI, ETH, SO and the kernel are outside these source trees. [Wii base map][map] ·
[Earlier raw-read investigation](r0-01-r0-02-source-investigation.md) · [IOS57 lifecycle investigation](r0-02-r0-03-ios57-v5918-network-lifecycle.md)

### From the loader to the raw read

1. GX opens `/dev/di` in mode 0. For an image, automatic IOS selection can
   first inspect its TMD through a local disc handle. `BootGame` calls
   `AppCleanUp`, may load the selected game cIOS and remount the game
   partition, then calls `SetupDisc`. A selection made only in the previous
   IOS would have expired. [WDVD_Init][gxdi] · [Auto IOS][gxauto] ·
   [Reload][gxreload] · [Partition mount][gxmount] · [Setup and ES reload policy][gxpolicy]
2. `SetupDisc` takes the physical-disc branch for a DVD. For an image it
   uses `Disc_SetUSB` only under the Waninkoko revision-below-18 condition.
   The ordinary d2x branch asks `WBFS_GetFragList` for the game's partition
   and delegates to its filesystem implementation. GX gathers and
   concatenates local extents, adds partition offsets where required, and
   remaps a WBFS file through its allocation table. For an ISO it uses the
   file extents directly. It unmounts SD before installing the list and
   remounts it on the successful path. A bare network ISO supplies neither
   the mounted game entry nor the extents this code requests. [GX branch][gxsetup] ·
   [Partition lookup][gxlookup] · [GX extent builder and verifier][gxfrag]
3. `set_frag_list` selects USB or SD, flushes the list via `WDVD_SetFragList`,
   frees it after the ioctl and checks the first six bytes of a 32-byte raw
   read at zero, case-insensitively. The setter checks outer IPC status and
   ignores the DIP result word. The ID comparison does not test the read's
   return code. `Disc_Open(false)` then issues READID without a drive reset.
   GX finds and opens the game partition, runs the apploader, closes loader
   storage and transfers control to the entry point. A matching ID alone
   cannot establish the exact image revision or a working partition read.
   [GX extent verifier][gxfrag] · [DI setters][gxset] · [Disc_Open][gxopen] ·
   [BootPartition][gxpart] · [Shutdown and handoff][gxjump]
4. GX raw (`0x8D`) and encrypted (`0x71`) reads carry a byte length and
   a 32-bit word address in the input block and a byte destination in the
   outer ioctl. GX expects outer DI success 1 and translates it to 0. At
   the hooked command handler, `0x8D` and `0xA8` use those
   units directly. `0xD0` converts 2,048-byte disc sectors to byte length
   and word offset. `__DI_ReadUnencrypted` checks the **starting** word
   against a known disc type, adds the two configured word offsets in u32
   and tries FRAG, WBFS, DVD-ROM, then WOD in order. Normal encrypted reads
   resume the original DI handler unless `MODE_CRYPT` is set. How IOS57's
   partition processing re-enters raw reads and translates final errors
   remains unknown. [GX read wrappers][gxread] · [DI hook][hook] ·
   [Command selectors][dicodes] · [Raw dispatch][raw] · [Read commands][cmd]

```text
PPC game / GX -> /dev/di -> base DI + d2x hooks
  raw disc request (including READID) -> __DI_ReadUnencrypted
    FRAG -> Frag_Read -> __Frag_Get -> device LBA, sector count
         -> UMS READ or SDHC READ -> EHCI_Loop
    WBFS -> WBFS_Read -> WFS READ (disc words, bytes) -> EHCI_Loop
         -> local wbfs_disc_read -> partition + mapped device LBAs
    USB -> mounted LUN -> SCSI READ(10) -> bulk transfers -> EHCI port
    SD  -> sdio_ReadSectors -> /dev/sdio/slot0 -> SD card
  ordinary encrypted read -> original IOS DI -> [internal raw re-entry unknown]
```

### Mode, error and reload contract

`DI_EmulateCmd` decodes the top command byte. The custom setters are gated
by `Stealth_CheckRunningTitle`. `0xF4` calls `WBFS_Close` and clears
the WBFS bit. Device zero disables it. The setter tests only for a nonzero
device before indexing the two-entry path table with device minus one.
For the defined devices 1/2 it passes the six
ID bytes at input word 2 to `WBFS_Open(device-1,...)` and records mode and
device only on zero status. `0xF9` clears the old FRAG state, takes device,
PPC list address and byte extent from words 1–3, converts the alias with
`VirtToPhys`, and returns `Frag_Init`'s status in the output word while the
handled command returns zero. The setters clear their own bits. A launch
must control previous mode state, since FRAG wins in the read branch and
WBFS wins in the restore branch if both are set. [Mode definitions][modes] ·
[Setters][setters] · [Address conversion][address] · [Restore order][restore]

**Failed selection.** After the title gate, `WBFS_Close` issues a close for
any nonnegative previous descriptor, discards the result and sets `devFd`
to −1. If the replacement root open succeeds and WFS OPEN fails, `devFd`
holds the new root descriptor, the WBFS bit stays clear and the setter skips
the saved-state update. Trace that acquisition through any later close attempt.
GX's `WDVD_SetUSBMode` retries any outer result other than 1 with `0xFE`,
which d2x assigns to SAVE_CONFIG. DIP tests `!stealth_mode || es_request`.
If false, DIP forwards the command to the original handler. With stealth
disabled or the ES-request flag set, the retry can enter SAVE_CONFIG.
Subsequent checks and operations determine its effects and result. Record
the inner WFS status, both outer results when retried, and the predicate
outcome. Mark that outcome unknown when the relevant state is unavailable.
[Setter][setters] · [Acquisition/close][wbclient] · [GX selectors][gxdi] ·
[GX wrapper][gxset] · [D2x selectors][dicodes] · [ES-request predicate][espredicate] · [SAVE_CONFIG][savegate]

Both bits participate in `MODE_EMUL`. Reset clears the offsets, type, error,
cover state and transient modes, retains the emulation bits and uses the
emulated cover/motor path. Seek and cover/status handling also consult the
mask. READID reads offset zero, checks WOD magic and may request the hash.
For a Wii disc the layer check reads 2,048 bytes at word `0x47000000` and
classifies any nonzero result as single layer. A transient transport failure
there can change later range decisions. Commands other than REQUEST ERROR
clear `config.error`; emulated REQUEST ERROR reports that field. A backend
failure does not automatically set a corresponding sense code. For example,
the start-range check sets block-range error and returns `DIP_EIO`, whereas
`__DI_ReadDiscId` explicitly checks for a *negative* raw failure before
inspecting the header. Exercise positive and negative statuses through the
outer caller before claiming compatible failure semantics. [Disc detection and reset][raw] ·
[Read dispatch][cmd] · [Sense handling][sense] · [Outer cover handling][outer] · [Error values][dierrors]

ES reload redirection can request DI configuration save before launching
the configured cIOS. The ES-gated save writes `/sys/dip.cfg` with mode,
device and fragment byte count. It appends the list only for exact FRAG
mode. Load reads and deletes the file. Drive initialisation restores the
mode, calls `Frag_Init` on the saved list or `WBFS_Open` using the ID bytes
at address zero, and does not check either reopen result. GX's PPC disc-ID
location is low memory. There is no saved WBFS export identity in the DIP
record. Neither a prior handle, a restored mode bit nor those low-memory
bytes establish a live session. A virtual provider must be ready when that
first open arrives or fail closed, including on same-slot reload. [ES launch][es] ·
[ES gate][savegate] · [Persistence][config] · [Restore][restore] ·
[GX disc-ID address][gxlow] · [DI init][initdrive]

**Deliberate launch and automatic restore have different deadlines.** For
an initial WFS launch with no saved selection, a cooperating launcher could
configure the provider after GX's optional IOS switch and before deliberately
issuing the WFS setter in that instance. Stock GX normally takes the FRAG
branch. On the reload branch, however, `MountGamePartition(false)` already
calls `Disc_Init` → `WDVD_Init`, which opens DI if needed, before
`SetupDisc`. The upstream drive-init comment places the hook on the first
DI open, ioctl or ioctlv. The hook calls the restore routine, which can
therefore issue a WFS reopen before the proposed launch-time configuration.
These are source call paths and a timing comment. The identity and timing
of the actual first request on IOS57 remain unobserved.
[GX reload][gxreload] · [MountGamePartition][gxmount] · [Disc_Init][gxinit] ·
[WDVD_Init][gxdi] · [Drive-init comment and hook][initdrive] · [WBFS restore][restore]

A provider supporting automatic virtual restore would need trusted durable
selection evidence outside `/sys/dip.cfg` and fresh authority to rebind it
in the destination IOS **before the first relevant DI request**. An
alternative policy would deny ambiguous restore opens before local WBFS
lookup and withhold reads until a trusted launcher explicitly establishes
a fresh local or virtual selection. The provider must be able to enforce
that distinction even when DIP ignores the reopen error. If it cannot
distinguish restore from an ordinary local launch, the policy still has an
open compatibility problem. Missing network state must never cause a stale
restore to open the same-ID local disc. [Saved fields][modes] ·
[Config load][config] · [Restore][restore] · [Physical WBFS open][wbserver]

## Contracts at the storage boundary

All vector counts below are input/output counts. An IOS vector names a
pointer and a byte extent. Scalar words use the native big-endian Wii ABI.
The hooked base DI caller issues synchronous `os_open`, `os_ioctlv` and
`os_close`. A read destination can be a DI bounce buffer or storage supplied
by the outer caller. DIP's static control arrays are reused. Serialization,
addressability and ownership through final reply are part of the contract.
[ABI and messages][ipc] · [Syscall entries][traps] · [DIP clients][wbclient]

| Operation | Request and result seen by DIP | Stock resource-manager behaviour on 57/5918 |
| --- | --- | --- |
| USB fragment startup | `usbstorage_Init` opens `/dev/usb2`, mode 0. UMS base `0x554D5300` +1 INIT (0/0) must return 0. +2 CAPACITY (0/1) writes one u32 sector size, returns a nonzero u32 capacity value. An already open fd skips both calls. Failure closes it. | First root open invokes discovery. INIT calls physical storage init and assigns the global UMS fd even on init error. Capacity comes from the mounted LUN. The low-level READ CAPACITY path stores the first response word directly. Derive the last legal ISO byte from the bound export size as well as checking geometry. [USB client][ums] · [Root open][loop] · [Dispatch][dispatch] · [LUN geometry][usbread] |
| USB fragment read | UMS +3 READ (2/1) takes u32 LBA, u32 count, output of sector size × count bytes. Zero IPC status becomes Boolean true. +4 WRITE is 3/0 for local clients. The direct FRAG call bypasses cios-lib's 64-sector batching wrapper. | Handler negates `USBStorage_Read_Sectors`' Boolean. Local path uses device enumeration, mass-storage endpoints, mount/LUN state, SCSI READ(10), bulk command/data/status and the controller transfer schedule. The driver's inner count narrows to u16 and chunks transfers. Those implementation widths are distinct from the u32 IPC fields. [USB client][ums] · [Mapped reads][fragmap] · [Physical init][usbinit] · [Bulk cycle][bulk] · [Physical reads][physical] |
| SD fragment startup/read | `sdhc_Init` opens `/dev/sdio/sdhc`, mode 1, caches the fd and issues INIT 1 (0/0) **without checking its result**. Geometry is fixed at 512. READ 2 (2/1) has the same LBA/count/output shape. WRITE 3 and insertion query 4 also exist. | All SD opens receive the same service handle. The SD handler delegates to `sdio_Startup` and `sdio_ReadSectors` on slot0. Non-SDHC cards use byte addressing in the card command. The handler returns 1 on Boolean read failure, yet DIP's `sdhc_Read` treats every nonnegative IPC result as success. A virtual SD path would need a negative failure visible to DIP and separate evidence for outer DI errors. [SD client][sdclient] · [SD server][sdserver] · [Card path][slot] |
| WBFS open/close | `WBFS_Open` opens USB or SD in mode 1, copies six ID bytes into aligned storage, sends WFS base `0x57465300` +1 OPEN (1/0, exactly 6 bytes). Zero means selected. An ioctl failure can leave an acquired fd. `WBFS_Close` closes any nonnegative fd, discards the close result and resets it. | USB `WBFS_OpenDisc` initialises physical media, obtains geometry, closes previous disc/volume, opens the partition and finds the ID. Returns 1/2/3/4 at those failure stages. SD uses slot startup, 512-byte sectors and its own singleton volume/disc. Re-open replaces selection. There is no WFS close selector. USB root close handles USB/UMS state, SD close invokes SD shutdown. Neither is a per-open WBFS disc destructor. [DIP WBFS client][wbclient] · [USB backend][wbserver] · [SD backend][sdserver] · [Close dispatch][loop] |
| WBFS read | WFS +2 READ (2/1) takes u32 **word offset**, u32 **byte length**, and exactly that output extent. Zero is complete success. `WBFS_Read` returns any other status unchanged. No media LBA, sector size, partition, ID or request cookie travels on READ. | USB calls `wbfs_disc_read` on its selected disc. Local libwbfs finds the WBFS header through the partition table, matches six bytes, uses the disc block table and partition base to issue sector callbacks, and uses temporary storage for partial sectors. An absent mapped block can return 1. SD maps a nonzero WBFS read result to `0x8000`. A provider can interpret the logical request before either local translation. [WBFS client][wbclient] · [WBFS dispatch][dispatch] · [Volume lookup][volume] · [Block mapping][wbmap] · [SD dispatch][sdserver] |

**Below the two service names.** The USB RM also accepts VID/PID subpath
opens before UMS mode. The generic control selector 0 consumes setup
fields and a data buffer. Bulk selector 1 takes an endpoint byte, a u16
length and a data buffer, then calls `ehci_bulk_message` on the resolved
device. Mass-storage SCSI commands use the module's own bulk helpers
directly on the same thread. The distinction matters
when looking for a reverse dependency from ETH into the dispatcher.
On the physical SD path, the server opens `/dev/sdio/slot0` mode 1,
selects the card and sends READMULTIBLOCK (card command 18). The DMA path
uses SDIO SENDCMD 7 (2/1) with request, data and response vectors. The
request includes block count, 512-byte block size and the DMA address.
These physical operations are below the proposed substitution points.
[USB selectors][selectors] · [USB dispatch][dispatch] · [Bulk cycle][bulk] ·
[SDIO request and cache handoff][sdiocmd] · [Card read][slot]

**Fragment geometry.** The list header is three u32s (logical size in
sectors, number used, maximum), followed by triples of logical start,
device start and count, all in device sectors. The pinned DIP declares
20,000 entries. `Frag_Init` accepts only USB 1 or SD 2, a nonempty byte
extent within the structure, successful client setup and a sector scratch
allocation aligned to 32. It copies and indexes the list. `Frag_Close`
frees scratch and resets FRAG state without shutting down the cached
device fd. A new configuration cannot assume a fresh USB geometry query.
Supply validated counts, sorted non-overlapping, in-range extents and a
supported power-of-two sector size. The stock initialiser does not validate
all those invariants. [List layout][fragtype] · [Initialisation and close][fraginit] · [USB client][ums]

`Frag_Read` converts word offsets to sectors by shifts. Leading/trailing
partial sectors go through scratch and a copy. Whole sectors go directly to
the output. `__Frag_Get` gives the next logical offset, backing LBA and
run length. Holes within the logical size produce zeros, a missing
out-of-range extent returns −2, device failure becomes −3, and a step with
no progress becomes −4. A residual byte count at the end of `Frag_Read`
returns −5. A truncated network reply must fail the request.
Only the fragment map can declare a hole. [Mapping and hole handling][fragmap] ·
[Partial sectors and Frag_Read][fraginit]

**Worked example (deduction).** Choose a 512-byte sector-aligned raw export
of `N` sectors within the Wii disc and map-index range. A 24-byte list
(header plus one triple) with size `N`, num 1, maxnum at least 1, and
extent `(0, 0, N)` maps logical sector `s` to virtual LBA `s`. A read of
8 bytes at word `0x3fffffff` starts at byte `0xfffffffc`. If in range,
FRAG reads LBAs `0x7fffff` and `0x800000` and takes four bytes from each.
WBFS can describe the same interval in one request. Widen the word address
*before* multiplying by four, or the LBA before multiplying by sector size.
Check length against the remaining export bytes and the actual output vector.
USB's sector product and DIP's configured word-offset addition already use
u32. To reuse them unchanged, constrain inputs, offsets and geometry so an
earlier wrap cannot silently become a different valid range. A sector
provider needs an explicit last-sector policy for nonintegral lengths.
The one-extent argument assumes a private virtual LBA space, including LBA
zero. Applying it to an ordinary disk would read its partition metadata.
[Raw arithmetic][raw] · [Sector conversion][fraginit] · [USB vector length][ums]

**Cache and identity.** The USB client aligns its vectors and separate
scalar buffers to 32 bytes, cleans vectors and payload ranges before READ,
then invalidates payloads on zero status. For CAPACITY the helper actually
calls sync-after-write on the returned scalar. SD uses an aligned vector
array and one aligned scalar array, with adjacent u32s for LBA/count. WBFS
READ cleans the vector and control arrays, places its scalars 32 bytes
apart and invalidates the destination after success. WBFS OPEN shows no
corresponding explicit clean in the client. EHCI and SD call
`InvalidateVector` on input and output ranges before dispatch and
`FlushVector` on output ranges afterwards. These are observed calls, not
a verified cache protocol for new worker aliases. Whole-sector middle reads
can point into a larger output. Prove ownership of the affected cache lines,
including neighbouring bytes, before using DMA, copying or publishing them. PPC list alias conversion clears the top address bit. That conversion alone cannot establish access rights in a new RM.
[WBFS client][wbclient] · [USB client][ums] · [SD client][sdclient] · [Vector helpers][cache] · [GX list flush][gxset]

A USB root open returns what d2x calls `open.resultfd`. SD returns a shared
constant. The ioctlv message describes the service fd, selector, counts and
vectors. No original PPC identity, DI thread ID or export credential appears
in these read fields. `DI_EmulateInitDrive` grants its current thread a
FAT-specific right. EHCI rejects opens when the stealth running-title check
is active. Existing reads on open descriptors follow a different switch
case. Neither fact proves who may configure a provider, reopen it during
play or open NCD/KD/SO. StarStruck, a public kernel comparator, passes
process UID/GID on open, translates handles and checks vector access for
both processes. Its layout and policy cannot authenticate d2x's
`resultfd` on IOS57. A provider would need evidence for the identity or
exclusive access it relies on, and protection against close/reopen and
numeric fd reuse. [IPC fields][ipc] · [EHCI open and close][loop] ·
[Title predicate][stealth] · [DI rights][initdrive] · [Comparator open][kopen] · [Comparator ioctlv][kvec]

## Which component would change?

A–E are alternatives. D is also one way to schedule the work behind A or B.
All assume a read-only export selected outside the game. A trusted launch
step would have to provision endpoint/export, expected disc identity and
byte size, the target IOS instance and a fresh session generation. A raw
ISO's six ID bytes can confirm a header match across the boundary, but two
distinct images can share them. Reconnect needs a trustworthy export
identity/version or an immutable export policy as well as a size match.
Binding and invalidation need some control channel or equivalent exclusive
preconfiguration. There is no need for a new wire protocol on the server.

**Mapping to standard NBD.** A compact NBD READ carries a 64-bit byte offset
and a 32-bit byte length. A successful simple reply carries the request
cookie and exactly the requested data. A worker can translate either WFS
words or virtual LBAs into this same range. It must honour the selected
export's block-size constraints and maximum payload. For example, if a
word-aligned WFS request falls inside a larger minimum block, read the
containing aligned range into private scratch and return just the requested
slice, or reject incompatible geometry at selection. Split oversized reads
within one original request's bounds and deadline. This speaks standard
NBD to a server such as nbdkit in the proposed design. Negotiation, disconnect handling and
interoperability still need R0-04 evidence. [NBD requests and simple replies][nbdread] ·
[Export constraints][nbdlimits] · [Read command][nbdcmd]

| Candidate | DIP and acceptance of initialisation | Routing, local coexistence and cost |
| --- | --- | --- |
| **A. Virtual sector device under FRAG** | Stock DIP is plausible if the existing USB or SD owner serves the virtual device. Reuse `0xF9`, the list copy, index, partial reads, reset and cover logic. For USB, admit a virtual open/init/capacity before physical LUN checks, report stable geometry and service sector reads. For SD, provide its fixed geometry and compatible failure results. A new resource name alone is unreachable. | Arrange a synthetic list in the frontend/bootstrap and validate it against the export. The list goes to DIP. The storage RM sees only ordinary device calls, so the list itself cannot identify a network requester. Isolate a specific acquisition or a proven disjoint virtual sector namespace and geometry. Account for cached client fds and other clients using the same LBAs, including FAT and GX. Preserve local writes and reject all writes to the export. A global replacement of disk sector zero would also affect mounts. [Fragment mapping][fragmap] · [USB client][ums] · [FAT disk I/O][fatdisk] · [GX storage client][gxums] |
| **B. Serve the existing WFS disc contract** | Stock DIP is plausible. Reuse `0xF4`, `WBFS_Open/Read/Close`, emulation and reload calls. In the USB service recognise an authorised virtual OPEN **before** `WBFS_OpenDisc` demands physical USB/WBFS. For its bound reads use the logical byte range on the raw export. Root discovery/open must also succeed with no HDD. | This changes fewer storage operations than A. Leave UMS and SD routing local. Unselected local WFS operations keep their original backend. Once selected, a network failure must fail that virtual disc without falling through to local media. Replace the singleton routing assumption with an instance/acquisition-bound choice and explicit release/revocation. The six-byte ID and open mode alone cannot arbitrate same-ID local media. GX needs a deliberate WFS launch choice on this base. [WBFS client][wbclient] · [Root and close][loop] · [WBFS backend][wbserver] · [GX branch][gxsetup] |
| **C. DIP selects a separate provider** | One bounded variant would retain WFS mode and its read layout. Add device-range validation before path-table access on set and restore, and extend `WBFS_Open` to route an explicit virtual choice. Preserve the two local device indices. In `__DI_InitDriveEmulation`, check virtual reopen/rebind before serving reads and keep a failed virtual selection unavailable. A `WBFS_Read` readiness check is needed if the provider cannot enforce this through the bound fd. Retain `WBFS_Close` only if the RM can retire that acquisition safely despite an unobserved close error. The existing device word could describe the choice, subject to validation on both set and restore. No selector value is assigned here. | A dedicated RM receives the disc contract directly. Physical storage init and the EHCI storage queue leave the DI-to-worker path. Keep `WBFS_Read` and common raw/reset/cover paths if its sync, status and cache contract suffices. The service still needs a provisioned export, opener authority, ready endpoint, private buffers and failure handling. GX/bootstrap must select this route. If independent caller deadlines require changing the synchronous client, size that fuller change. [Setter][setters] · [Path table and read][wbclient] · [Restore][restore] |
| **D. Existing RM delegates selected reads** | Stock DIP can call A or B unchanged. Extend the storage dispatcher to capture the selected pending request, hand work to an independently scheduled worker and resume servicing the queue. In the WFS version handle open, readiness, close and stale sessions as well as reads. Preserve the local dispatch functions. | New work/completion channel with bounded admission, associated original message, owned transfer space, one final reply and explicit retirement. Retain the original output loan at the RM. A worker receives a bounded range and service-owned storage. A same-thread synchronous forwarding ioctl would hold the dispatcher. Queue exhaustion, wedged worker, close while pending and ambiguous completion need local failure isolation. [EHCI dispatch and acknowledgement][loop] · [Storage dispatch][dispatch] · [IPC ownership study](ios-ipc-ownership-and-fixture.md) |
| **E. Another executable location for a DIP client** | No source-supported allocation qualifies. A trampoline would still change DIP and would need an already initialised, executable target in the DI caller's domain for every read and reload. Relocating code alone leaves all of C's selection, read and failure requirements. | Keep E closed at source level unless an owner, exclusive physical range, aliases, execution rights, instruction visibility, reachable call/return and lifetime across competing loads are demonstrated. DIP data space, gaps between linker regions and MLOAD's published loading area do not meet those conditions. [DIP layout][diplink] · [MLOAD layout][mllink] · [Elf_Load and Elf_RunThread][elf] |

For A, B and D the existing resource owner must route the calls. Neither
stock DIP client probes a second name. Registering a competing RM with the
same path supplies no supported overlay or fallback. StarStruck explicitly
checks for duplicate registrations. Its handling of namespaces illustrates
the question without proving IOS57's registration order. A distinct name
requires an explicit client (C) or forwarding owner (D). [DIP paths][wbclient] ·
[USB root][ums] · [Registered endpoints][loop] · [Kernel comparator][kreg]

## Who waits for whom?

**Source-verified scheduling.** On 57/5918, EHCI initialises heap, timer and
controller before entering `EHCI_Loop`. One 32-entry queue serves the USB
root, directly addressed USB devices, SDHC and the watchdog. The loop
sets `ack = 1` each iteration, receives a message and stops the timer.
WFS reads execute inline. The dispatcher flushes the output vectors before
the loop restarts the timer and acknowledges the original message. The
insertion/removal hook cases suppress the ordinary ack without retaining the
message or arranging a later reply. A null timer message invokes a physical random-sector
read when UMS is active and capacity is available. The 10-second watchdog
is a disk keepalive on the occupied queue. It cannot enforce a network
read deadline. The watchdog selector assigns a flag, but the shown timer
path tests UMS state. A virtual route must account for this physical
activity. UMS mode also gates opens of device-specific VID/PID paths.
[EHCI main][emain] · [Selectors][selectors] · [Handlers][dispatch] · [Watchdog and queue][loop]

**Source-verified deferred reply in Fakemote.** Its OH1 bulk/interrupt
helpers handle either arrival order. With data already queued, the request
can complete immediately. Otherwise the helper queues the original
`ipcmessage *` without blocking and can send a separate request down to
OH1. When data arrives, the ready handler takes a pending request or queues
the data for the next request. For an injected message the helper copies
the payload and frees the injection. For a downstream reply it copies only
a positive byte count. The copy goes to vector 2 of the original request,
followed by cache clean and acknowledgement of that original message with
the size or result. This establishes a deferred IPC reply mechanism in
Fakemote's context. [Pending/ready paths and publication][fakereply]

For storage candidate D, the RM would need to retain the original message
and stable validated vector information, with exclusive destination access
through final publication or retirement. Admit work without blocking the
dispatcher, with bounded slots for pending, ready and quarantined work and
a defined error when full. Deliver a distinguishable completion for the
specific job and acquisition. One owner arbitrates completion, cancellation
and close, checks the entire requested byte count, synchronises the output
and acknowledges exactly once with WFS status (zero on complete success).
Keep late writes in worker-owned storage and hold outstanding loans until
retired. Verify continued USB, SDHC and watchdog progress under saturation.
Fakemote's byte-count result and queue calls establish none of those
EHCI-specific guarantees. [Fakemote helpers][fakereply] · [WFS return contract][wbclient] ·
[EHCI handlers][dispatch] · [Queue and watchdog][loop]

**Controller ownership.** TinyEHCI configures one controller and an async
schedule. At startup `ehci_release_ports` writes the companion ownership
bit for indices 1 and 2, disconnected ports and ports classified USB 1.1.
The port-release comment describes a timing limitation in handing discovered
devices to OHCI. Those indices do not identify a tested case port or LAN adapter.
The first USB root open also runs `ehci_discover`, which calls the port
reset routine for each index. A stock-DIP virtual open can therefore touch
the controller before its WFS selector reaches the dispatcher.
On retained ports `ehci_do_urb` uses a shared queue head, transfer-descriptor
state, registers and DMA mappings while waiting for a hardware handshake.
The mass-storage handle's mutex declaration is commented out. The source
relies on serial access here and supplies no cross-thread exclusion scheme
for a second controller user. The polling/sleep code uses a shared timer
and queue independent of the dispatch watchdog. Physical read recovery
can continue retrying after resetting its retry counter. Neither controller
timeouts nor a second runnable thread constitute a bounded network path.
[Controller startup][tiny] · [Discovery and port handoff][ports] · [Transfer schedule][urb] ·
[Handle definition][lock] · [Timer_Sleep][timer] · [Physical retries][physical]

**Missing wired edge.** Published IOS-family observations associate SO with
ETH at `/dev/net/usbeth/top` and identify OHCI on IOS57. Public clients
show a link-status query to `/dev/net/ncd/manage`, startup on
`/dev/net/kd/request` and socket operations on `/dev/net/ip/top`.
HAI-Riivolution demonstrates ARM-side requests from a file service with
its own startup context. The d2x base map does not show which device name,
port, endpoint, queue, IRQ/completion path or controller lock the 57/5918
ETH driver uses for a particular wired adapter. Both of the following
paths must therefore be considered. Arrows mean “waits for” and the dashed
choice depends on target binding. [Wii map][map] ·
[Historical IOS57 inventory][ios57] · [SO and ETH module observations][soeth] · [ETH interface][eth] ·
[ARM socket startup][armnet] · [PPC socket startup][ppcnet]

```text
Inline wait (A or B implemented in the storage dispatch thread)
  DI -> EHCI_Loop [owns sole USB/SD queue consumer and original output loan]
     -> SO -> ETH -> LAN transfer/completion
                         |-- if it needs EHCI dispatch -> EHCI_Loop  (cycle)
                         '-- if independent OHCI -> controller -> peer
  local USB, SDHC, watchdog -> EHCI_Loop (stalled under either assumption)

Deferred reply (D)
  DI -> original message held by RM -> matching worker completion
  worker -> SO -> ETH -> [EHCI queue with runnable consumer, or independent OHCI]
  EHCI_Loop -> dispatches USB/SD/watchdog and later retires original message
  cycle returns if loop waits for worker, work admission blocks a full queue,
  or a controller/queue/lock needed by ETH stays held across the network wait.

Direct provider (C)
  DI -> dedicated RM/worker -> SO -> ETH -> owning USB stack -> peer
  ordinary storage -> original EHCI_Loop
  Any dependency from the network path back into the held DI caller is still open.
```

| Execution context | What changes the wait graph | What still needs proof |
| --- | --- | --- |
| Network call in the existing storage thread | Holds the only consumer for the duration of the network call. Even independent OHCI leaves SD/USB/watchdog stalled. | Conditional cycle if any send, receive or completion needs that loop. Exclude this design while that edge is unresolved. |
| Second thread in EHCI | A short, capacity-checked handoff can return the loop to receive. Give the worker its own stack, timer and completion queue. | Shared process, heap, globals, UMS routing and controller schedule survive. Do not lend the physical driver's mutable state to a concurrent worker. A synchronous join recreates the original edge. |
| Separately registered RM | A dedicated queue with its own consumer can receive C directly or serve D. Namespace and scheduling are independent choices. | Registration on the old loop buys no progress. Verify name/slot, process rights to register, client access, buffer mappings and whether final acknowledgement must run in the accepting context. |
| Separately linked MLOAD worker | Explicitly start a thread with its own stack and RM after loading it for the current IOS. MLOAD's normal dispatch can continue. | `Elf_RunThread` creates/continues a thread. Its ID is no readiness or distinct-process credential. Verify exclusive memory, bootstrap permissions, network rights, and startup after reload before DI restore. |
| Additional installed module | A startup entry could initialise private queues and register anew with each selected cIOS. | Requires content/map and installer changes, proven mappings, principal, startup order and ready handshake. A new image has no demonstrated exclusive USB path, privileges or scheduling guarantee. |

The MLOAD code, installed-module comparator and the existing FAT LED worker
establish precedents for startup or separate execution. None shows NCD/KD/SO
accepting a call from the proposed host on 57/5918. Required target evidence
includes actual PID/TID and open outcomes, accepted network controls and
fresh data in both directions while the DI request is held, with concurrent
USB/SD progress. A successful socket open alone cannot identify the ETH
route. [MLOAD dispatch][mlcmd] · [Thread start][elf] ·
[Placement and installed-module evidence](separate-ios-service-placement.md) · [ARM precedent][armnet]

GX calls its cleanup helper before any optional game-IOS reload. In libogc
the KD cleanup request (ioctl 7) depends on a successful KD open and the
helper does not check its result. An unpatched game's own startup/cleanup
can reach the same services. Same-IOS handoff, concurrent game startup,
game-requested cleanup and an actual reload each need separate evidence
of continued data exchange or safe reconnection to the same export. Treat
actual reload as loss of the old owner, network handles and binding. Losing
the worker or its bootstrap in the destination IOS must make the selected
virtual media unavailable. This holds for A through D. [GX cleanup][gxnet] ·
[libogc helper][cleanup] · [Game cleanup example][gamecleanup] · [ES reload][es]

## Buffer ownership and diagnostic cost

```text
PPC owner       internal IPC request, wait identity, input and destination
    | loan until matching final IOS reply is handled
base DI / DIP   raw destination or its own partial-sector buffer, control vectors
    | synchronous loan until storage reply
storage RM      original RM message + validated output extent, sole final ack
    | bounded work record/identity and private, cache-line-isolated staging
network worker  socket, SO handle, transfer vectors, scratch, completion queue
    | only worker-owned memory is reachable by late network operations
SO / USB        producer access until matched retirement or confirmed end of I/O
```

In this proposed ownership chain the service checks caller, instance,
mode, vector counts, pointers, byte extents and full export range **before**
acceptance. It admits only what it can bound and retain. The worker validates
reply association, status and exact byte count, including multiple TCP
receives. It stages data in owned storage. The RM checks the matching
generation and ownership, copies only completed bytes within the destination
while its loan is live, cleans the correct lines, and gives one final status.
DIP's existing partial-sector copy and caller cache handoff still apply.
A success status promises the **whole** original request. Any streaming
in chunks needs defined failure semantics for already touched bytes. A stale
reply, EOF, short/error reply or disconnect cannot turn partial data into a
successful read. If an early positive error would be interpreted as success
by a stock layer, that route needs a different verified status or fails the
stock-DIP criterion. [Storage handoffs][wbclient] · [SD return mismatch][sdclient] ·
[Vector cache operations][cache] · [Outer caller evidence](ios-ipc-ownership-and-fixture.md)

| Responsibility | Runtime owner and failure rule | Experimental evidence and where to collect it |
| --- | --- | --- |
| Bounds, selection and complete reads | Launcher validates configuration and allowed offsets. Storage owner checks widened range against immutable export/geometry and output length, binds authorised opener and export to this IOS generation, rejects stale requests, and translates errors. Worker validates wire completion and accounts for all bytes. | A PC range oracle and peer/server transcript can independently compare offsets, status and bytes. The caller still decides whether its own read succeeded. |
| Destination, aliases and lifetime | The layer that owns the destination controls the last copy, cache lines and reuse. The RM pins the original message through final ack. An async worker gets private buffers. Never use a PPC pointer or DI stack as late network scratch. | Observe request acceptance and final reply locally at the respective IPC boundaries. Network success or a worker's claim cannot establish PPC visibility. |
| Deadlines, cancellation and late completion | Use a bounded admission/transfer budget with an independently progressing timeout owner. Cancellation is an attempt until producer retirement is confirmed. Isolate outstanding scratch, descriptors and completions on timeout. Reject new work when quarantine is full. Release each original acquisition once. | Inject a stall, late completion, lost reply and close/reuse. A timer firing or an fd number reappearing supplies no release evidence. |
| Handback | RM may fail a held read after proving all late writes confined to owned storage and revoking the right to commit. If any producer can still reach the caller's memory, retain the loan and caller pending until retirement. A wedged RM can leave stock synchronous DIP blocked indefinitely. Bounded handback requires either proof of RM progress or a separately decided change at the waiting boundary. | Distinguish safe failure, quarantined inner operation and unresolved outer handback. Independent observer can record the stall and stop the experiment. It cannot free live memory by observing a deadline. |
| Challenge, transcript and journal | Game reads require correct data, export identity and safe completion. One-shot arming, synthetic challenges, per-operation transcripts and journals serve specific diagnostic claims. | The test driver can supply a fresh challenge. The peer records the corresponding exchange. Worker records network operations and first failure. Independent observer joins them to the RM request, expected bytes and identity. A claim about actual DI entry still needs a witness there or independent equivalent instrumentation. |
| Actual PPC return | Only the PPC owner can establish the final reply handling and matching return. Correlate the internal request, functioning wait and buffers through release. | In a separately approved fixture, witness the libogc reply handler, synchronous return and GX marker immediately before KD cleanup. A storage ack, a wrapper return by itself, or a peer packet cannot supply that ordering. [PPC reply handler][ppcreply] · [PPC lifetime investigation](ios-ipc-ownership-and-fixture.md) |

ADR 0005 combined one-use admission and caller identity with a live socket
client, deadline/loan bookkeeping, challenge validation and journal
publication. Its gate, caller and network objects contained 16, 1,774 and
3,268 executable bytes before link. ADR 0006 moved the network operations
outside DIP but charged DIP for a full admission gate, async open/control/
close ownership, evidence validation, late handback and journal. Its adapter,
mailbox, transaction and gate objects totalled 9,348 bytes before link.
Those totals support the attribution of responsibilities, not an estimate
of a minimal client's linked size. External peer, worker and PPC evidence
can answer their respective questions without having DIP reconstruct a
worker transcript. Changing the witness also changes what can be claimed,
especially when the caller blocks before issuing IPC. ADRs 0004–0006 keep
their existing verdicts. A replacement diagnostic contract needs a separate
decision. [ADR 0004](../docs/decisions/0004-pc-only-fixture-simulation.md) ·
[ADR 0005](../docs/decisions/0005-experimental-dip-sizing-link.md) ·
[ADR 0006](../docs/decisions/0006-dip-adapter-sizing-link.md) ·
[Direct object sizes](experimental-dip-sizing-results.md) · [Adapter object sizes](experimental-adapter-sizing-results.md)

## Placement and resource accounting

| Placement and candidates | Known allocations and executable impact | Evidence required before a fit or startup claim |
| --- | --- | --- |
| DIP, A/B/D through a stock path | Proposed DIP delta is zero by construction. Reuse the stock binary, including FRAG/WBFS clients, mode logic, syscall entries and cache helpers. Measured static RAM is 246,912 of 262,144 bytes, with 15,232 trailing. FRAG already reserves its large list and index and requests dynamic sector scratch from the base DI allocator. | Verify byte identity with the matched stock artifact if assembling a future system. A second identical DIP link would add no sizing evidence. Budget the changed provider. The plugin startup stack allocation does not measure headroom on the hooked base DI caller. [Stock control](d2x-build-baseline.md) · [List storage][fragtype] · [Scratch allocation][fraginit] |
| DIP, C/E | C adds validated route selection, path data and any necessary failure/restore changes, retains local code and existing synchronous vectors. E adds an entry/return path and a second execution region. No stock feature removal is assumed. Measured executable interval is 6,708 bytes starting at `0x13800000`; the limit is `0x13802000`. | C requires a fresh matched stock/modified whole link with unchanged limits, reachable paths, data, alignment, veneers and stack review. E first requires evidence of a destination. The failed ADR 0006 partial RAM placement proves no final RAM fit for either client. [DIP layout][diplink] · [Failed adapter measurements](experimental-adapter-sizing-results.md) |
| EHCI/SDHC extension, A/B/D | Declared executable `0x13780000 + 0x5000`, writable `0x13785000 + 0x24000`. Stock source declares a 16 KiB general heap, a separate 64 KiB aligned-allocation arena for EHCI and a 12 KiB startup stack. Existing timers, local WBFS state, queue and controller DMA objects have live users. A needs per-device geometry and routing. B needs per-acquisition disc binding. D also needs pending messages, queue backing and owned transfer/completion slots. | Keep the existing root and SD registration operational on init failure where possible. Charge even a small dispatch change to a matched stock/modified EHCI link. Allow for live heap high-water use, each worker stack and bounded quarantined operations. A separate stack cannot borrow the dispatch stack. Free executable, heap, stack, queue and descriptor capacity are unmeasured. [Link regions][ehlink] · [Heap][emain] · [Controller arena][arena] · [Startup stack][ehstart] |
| Worker for C/D | Same-image worker adds executable and private statics to its host. FAT declares `0x137b5000 + 0x5000` executable and `0x137ba000 + 0x23000` writable, including an already declared 112 KiB heap, 12 KiB startup stack and 1 KiB LED stack. Its sector users depend on local storage. A separate RM needs a name, registration slot and scheduled consumer regardless of host. | Measure any modified host as a matched pair plus the worker image if separate. Size a bounded number of aligned data windows, per-operation controls, session state, queues, timers, stack and retained loans. For each region identify producer, last reader, accessible aliases and retirement. No free regions or safe queue capacities follow from the declarations. [FAT and worker inventory](separate-ios-service-placement.md) · [Local storage caller][fatdisk] |
| MLOAD-started or installed service, C/D | MLOAD declares executable `0x136d0000 + 0x2000`, writable `0x136d2000 + 0x9000`, and a separate `0x80000` (512 KiB) loading area at `0x13700000`. It advertises the whole area. The ELF loader copies to specified addresses and starts an ordinary thread. An installed module would need a distinct image, startup metadata and justified LOAD addresses. | No exclusive suballocation, executable mapping into DI, cross-process alias permissions or protection from subsequent loads has been established. Prove allocator/reservation and startup/readiness for each IOS instance, budget private executable/data, stacks and resources, and audit overlapping mappings against base contents. For an installed service also audit title layout, startup order and installer provenance. No new mapping is selected. [MLOAD layout][mllink] · [Load commands][mlcmd] · [ELF loader][elf] · [Installer and startup analysis](separate-ios-service-placement.md) |

**Provenance.** A/B/D concentrate new work in a service that already includes
TinyEHCI, cios-lib and libwbfs. B can implement the logical contract with
original code, though preserving local WBFS in a modified image retains
those dependencies. The DIP WBFS file carries GPL-3.0-or-later wording,
the EHCI loop and cios-lib USB client carry GPL-2.0-or-later wording, and
the bundled cios-lib `libwbfs.c` names GPL version 2. TinyEHCI storage has
its own notice. C also touches the DIP integration and a dedicated service.
E adds ownership and provenance questions for any proposed code location.
Before copying a patch, linking, packaging or redistribution, review the
actual files, notices and proposed linkage against the project's
GPL-3.0-only contributions. This investigation publishes descriptions and
references. It establishes no licensing conclusion. [DIP notice][wdnotice] ·
[EHCI notice][ehnotice] · [cios-lib notice][umnotice] · [libwbfs notice][lbnotice] · [Storage driver notice][tinynotice]

## Claim ledger

| ID | Evidence level | Finding and limit |
| --- | --- | --- |
| SI-01 | Historical objective | Unmodified Wii games, read-only raw ISO, wired Ethernet and standard NBD over TCP to a standard server such as nbdkit. The frontend selects a game/export. RetroMount is optional format conversion. GameCube, Wi-Fi, discovery, caching and format transformation are outside this first target. [Feasibility plan](feasibility-plan.md) |
| SI-02 | Experimentally verified on PC | The matched stock executable occupied 6,708 bytes. The complete direct probe and adapter exceeded the 8,192-byte region by 3,936 and 8,208 respectively. Only stock has reconciled final RAM occupancy. [Direct measurement](experimental-dip-sizing-results.md) · [Adapter measurement](experimental-adapter-sizing-results.md) |
| SI-03 | Source-verified | DIP can submit logical disc word offsets/byte counts via WFS and virtualisable sector requests via FRAG. Both target existing device names and require their startup contracts. [WBFS client][wbclient] · [Fragment initialisation][fraginit] |
| SI-04 | Source-verified | GX normally obtains a local fragment list for d2x images. Its WBFS setter exists on a different launch branch. Its initial header comparison is weaker than verified successful I/O. [SetupDisc][gxsetup] · [Extent verifier][gxfrag] |
| SI-05 | Source-verified | USB/SD share one dispatch queue. SD read errors, WBFS errors and USB sector failure cross different status conventions. The watchdog and physical controller state are shared resources. [Loop][loop] · [SD client][sdclient] · [SD handler][sdserver] |
| SI-06 | Hypothesis | A private virtual device and single extent could reuse FRAG. An authorised WFS OPEN bound to one export could reuse WBFS without disk emulation. Neither has demonstrated selection in the presence of competing local clients. [Mapping][fragmap] · [Stock backend][wbserver] |
| SI-07 | Conditional inference | A network wait on the sole dispatch thread stalls other USB/SD traffic. It creates a circular wait if network progress needs that consumer. An independently serviced OHCI route would remove that specific edge. [EHCI loop][loop] · [Port ownership][ports] |
| SI-08 | Unknown on target | Caller credentials, worker permissions, ETH controller and locks, deadlines and cache-line ownership, cleanup effects, safe reopen after reload, original encrypted-read re-entry and game-visible error translation. Positive source-level routing or a future link cannot resolve these. [Network lifecycle](r0-02-r0-03-ios57-v5918-network-lifecycle.md) · [Ownership study](ios-ipc-ownership-and-fixture.md) |
| SI-09 | Unknown on target and unmeasured on PC | Stock-DIP routing may fail on identity, error propagation or bounded handback. The alternative client, EHCI changes and each worker lack matched sizing or placement evidence. NBD interoperability, throughput and game compatibility remain open. [Placement study](separate-ios-service-placement.md) · [R0 criteria](feasibility-plan.md) |

## Smallest decisive next investigation

Compare three **WFS selection contracts** for one selected Wii game at a
time. These variants concern selection. The earlier A–E placement table
also covers FRAG and worker scheduling. Keep the expected route, synthetic
IOS labels and expected content in the test oracle. Record separately the
actual messages, any authorised control events and the state visible to
each participant. Stock WFS OPEN supplies six ID bytes. READ supplies a
word offset, byte length and output vector on the acquisition. Neither
message carries the oracle's export identity, caller credential or generation.
[DIP WBFS client][wbclient] · [Storage message fields][ipc]

| Selection variant | Information available at the routing decision | Discriminating observation |
| --- | --- | --- |
| A. Existing requests alone | Stock root open, WFS OPEN and READ, with their observed handles and fields. | Construct identical service-visible histories for two intended routes with the same disc ID. The service must give the same answer in both. This negative control rejects request-only routing for that case. |
| B. Configured provider, stock DIP | A proposed trusted launcher/bootstrap explicitly provisions or revokes a selection at the provider. Subsequent DIP requests use the existing ABI. | Insert a competing same-ID WFS OPEN after provisioning and before the intended WFS OPEN. Only the intended acquisition may consume the selection. |
| C. Explicit selection in DIP | A cooperating frontend supplies a validated device choice. Modified DIP routes the virtual acquisition to a dedicated endpoint. Local USB and SD retain their existing routes. | Replay the pair through the proposed selector. The local and virtual opens must reach distinct routes, even with identical IDs. The virtual endpoint still needs an authorised export binding and safe restore. |

**Proposed control contract for B.** Only a launcher/bootstrap with proven
authority in the current IOS may configure or explicitly revoke the pending
export. Provision the immutable export identity and size before the
deliberate setter. One possible exclusion rule requires a trusted launch
coordinator to control admission of DI selection commands for this launch
interval, and the RM to distinguish its resulting DI root acquisition from
other storage opens. Reserve that acquisition at root open. Consume the
reservation only on successful matching WFS OPEN on that acquisition.
Other clients' same-ID opens must remain local and cannot spend it. Merely
knowing an opener is DI would still leave two competing setters through DI
ambiguous. The coordinator's exclusion and the RM's ability to recognise
the acquisition are proposed prerequisites. The pinned source demonstrates
the setter's call order. Two synchronous frontend calls leave room for an
intervening client. [GX setter][gxset] · [DIP setter][setters] · [Root open][loop]

Expiry, explicit abandonment, loss of the coordinator or failed open must
invalidate the pending reservation before another acquisition can use it.
A delayed virtual attempt after invalidation must fail or be prevented from
issuing. It cannot silently become a local attempt. Once committed, keep
reads bound to that acquisition and export until retirement. Close/revoke
blocks new virtual reads and drains existing loans. A reused numeric handle
starts without the old binding. IOS replacement destroys volatile pending
and active state. Reconstruct authority before automatic restore or apply
the fail-closed restore policy above. Ordinary UMS and SD operations and
unrelated local closes must leave the selection alone. Neither the stock
message layout nor the PC oracle supplies the missing exclusion mechanism.
[Close dispatch][loop] · [DIP restore][restore] · [Saved configuration][config]

### Annotated histories for the proposed PC study

1. Use one local disc and one virtual export with identical six-byte IDs and
   distinct known bytes above 4 GiB. Compare sequential local-then-remote
   and remote-then-local launches. Under A keep the observable requests
   identical. Under B include the explicit configuration, competing same-ID
   open in the reservation interval, ordinary UMS traffic and unrelated
   local close. Under C record the explicit choice and destination. Include
   normal SD activity as a local control.
2. Abandon the launch between configuration and WFS OPEN. Try a delayed
   open and a fresh local selection. Also start with an active WBFS disc,
   replace it with a failing `0xF4`, and follow the old close, new root fd,
   failed WFS OPEN and eventual cleanup of that fd. Record GX's `0xFE`
   fallback on outer result other than 1 and the d2x ES gate. Retain unknown
   outer results as unknown. Reuse the numeric handle for a different
   acquisition and check its first read and close.
3. Run a virtual-only launch with no HDD. Compare an in-range read crossing
   the 4 GiB boundary, a read wholly above it, and a short or failed backing
   read. Require exact bytes and complete success or an attributable error.
   Check that failure cannot reach the local same-ID backend.
4. Simulate IOS replacement with fresh provider state but repeat slot, ID
   and handle number. Place the possible restore open at the first DI
   request during remount, before `SetupDisc`. Compare stale virtual
   restoration with a legitimate new local launch. Identify the precise
   trusted event that permits rebinding or permits local launch after an
   ambiguous restore has been refused. Record the first indistinguishable
   event that requires different actions if the contract cannot do this.

**Decision rule.** Indistinguishable request-only histories reject A.
A competing acquisition that steals a reservation, a stale local fallback
or a wrong read rejects the **specific B contract tested**. Unsupported
authority, ordering or exclusion leaves B unresolved. A passing trace
establishes correct routing and failure behaviour conditional on the
model's stated assumptions. Investigate C if no adequately supported
provider-side binding contract resolves the ambiguity. A C trace still
cannot establish the modified client's fit. Real IOS57 identity, scheduling,
ownership, cache visibility, controller progress and reload behaviour all
require separate evidence. The proposed study selects no runtime architecture.

**Owner review.** Review the trace task and any proposed selection authority.
Choosing a runtime architecture or replacing an accepted diagnostic needs a
separate decision. So do implementation, evidence retention/publication and
any future matched builds or hardware testing under their applicable gates.
R0 remains open. The hardware recovery gate remains closed.

[map]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302
[hook]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/patches.c#L51-L146
[dicodes]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/ioctl.h#L23-L59
[modes]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.h#L35-L94
[raw]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L42-L165
[restore]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L167-L219
[cmd]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L221-L336
[sense]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L352-L419
[setters]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L479-L562
[savegate]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L575-L629
[outer]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L675-L763
[initdrive]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L765-L790
[dierrors]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/errno.h#L23-L30
[config]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L27-L155
[address]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/tools.s#L82-L90
[es]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/es-plugin/plugin.c#L457-L480
[fragtype]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/frag.h#L23-L47
[fragmap]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/frag.c#L28-L189
[fraginit]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/frag.c#L191-L341
[wbclient]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c#L26-L98
[sdclient]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/sdhc.c#L9-L97
[sdserver]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdhc_server.c#L29-L200
[sdiocmd]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdio.c#L54-L200
[slot]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdio.c#L581-L651
[ums]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/usbstorage.c#L31-L250
[wbserver]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/wbfs.c#L34-L96
[volume]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/libwbfs/libwbfs.c#L37-L138
[wbmap]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/libwbfs/libwbfs.c#L189-L295
[ipc]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/ipc.h#L47-L106
[cache]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/ipc.c#L30-L54
[traps]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/syscalls.s#L41-L86
[emain]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/main.c#L35-L63
[dispatch]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L81-L252
[loop]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L283-L466
[selectors]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/module.h#L4-L32
[tiny]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci.c#L53-L83
[ports]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L1014-L1041
[urb]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L516-L653
[lock]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/usbstorage.h#L24-L45
[timer]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/timer.c#L30-L104
[usbinit]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/usbstorage.c#L1150-L1338
[usbread]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/usbstorage.c#L983-L1088
[bulk]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/usbstorage.c#L276-L463
[physical]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/usbstorage.c#L1328-L1411
[fatdisk]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/fat-module/diskio.c#L41-L150
[stealth]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/swi.c#L153-L161
[diplink]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/link.ld#L6-L16
[ehlink]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/link.ld#L6-L15
[ehstart]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/start.s#L28-L55
[arena]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/usb_os.c#L33-L104
[mllink]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/link.ld#L6-L21
[mlcmd]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L81-L121
[elf]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/elf.c#L81-L169
[wdnotice]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c#L1-L19
[ehnotice]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L1-L22
[umnotice]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/usbstorage.c#L1-L21
[lbnotice]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/libwbfs/libwbfs.c#L1-L8
[tinynotice]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/usbstorage.c#L1-L29
[gxauto]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L442-L473
[gxreload]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L558-L579
[gxmount]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/MountGamePartition.cpp#L145-L199
[gxsetup]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L217-L255
[gxpolicy]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L617-L665
[gxpart]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L131-L160
[gxjump]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L676-L771
[gxlookup]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wbfs.cpp#L274-L281
[gxfrag]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/frag.c#L163-L293
[gxdi]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L8-L60
[gxset]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L345-L425
[gxread]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L258-L298
[gxopen]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/disc.c#L287-L321
[gxlow]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/memory/memory.h#L7-L14
[gxums]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/usbstorage2.c#L42-L208
[gxnet]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/network/networkops.cpp#L79-L87
[kreg]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/messaging/resourceManager.c#L37-L88
[kopen]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/filedesc/calls_inner.c#L109-L173
[kvec]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/filedesc/calls_inner.c#L374-L438
[armnet]: https://github.com/ymweiss/HAI-Riivolution/blob/e67de6991ec24252acadd2c4b0918f21e83c2528/libios/source/network_wii.c#L301-L411
[ppcnet]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/libogc/network_wii.c#L273-L465
[cleanup]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/libogc/network_wii.c#L588-L611
[gamecleanup]: https://github.com/doldecomp/mkw/blob/8b9b5ee653da28663e498039e52f5d19f929a011/lib/rvl/so/soCommon.c#L262-L316
[ppcreply]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/libogc/ipc.c#L330-L389
[ios57]: https://wiibrew.org/w/index.php?title=IOS57&oldid=118201
[eth]: https://wiibrew.org/w/index.php?title=/dev/net/usbeth/top&oldid=122454
[soeth]: https://wiibrew.org/w/index.php?title=IOS&oldid=123778#SO
[nbdread]: https://github.com/NetworkBlockDevice/nbd/blob/9c69969ca31187b65add9d769f98d3af94f34cd0/doc/proto.md#L348-L373
[nbdlimits]: https://github.com/NetworkBlockDevice/nbd/blob/9c69969ca31187b65add9d769f98d3af94f34cd0/doc/proto.md#L764-L853
[nbdcmd]: https://github.com/NetworkBlockDevice/nbd/blob/9c69969ca31187b65add9d769f98d3af94f34cd0/doc/proto.md#L1948-L1968
[gxinit]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/disc.c#L281-L285
[fakereply]: https://github.com/xerpi/fakemote/blob/ad985238dc0716c1f28826eef9b9366689914011/source/main.c#L213-L303
[espredicate]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/swi.c#L162-L169
