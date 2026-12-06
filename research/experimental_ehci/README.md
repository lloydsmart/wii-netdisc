# Stock DIPP with an EHCI read-only NBD provider

This is the PC implementation for independent review under [ADR 0014](../../docs/decisions/0014-stock-dipp-ehci-network-backend.md).
The implementation base is `0a5ba36b48dc74dfee4927ff3acdd69d6b22face`.
The target profile is original Wii, IOS57 v5918, d2x-v11-beta3, wired IPv4 and
one explicitly selected, immutable 4,699,979,776-byte raw DVD5 export.
A and B have separate approval and evidence records. R0 is open. The hardware
recovery gate is closed. The [ADR 0013 result](../dip-rebalance-sizing-results.md)
remains the fallback static-fit evidence.

## Integration and launch

The [patch](integration.patch) applies to the pinned EHCI Makefile, dispatcher,
USB arena and TinyEHCI memory/controller sources. The overlay copies
the pinned SDHC server and SDIO driver to `ehci-module/sdhc_local.c` and
`ehci-module/sdio_local.c` before applying EHCI-specific changes. The regular shared archive compiles its original
source bytes. Both DIPP sources and both linker scripts come from the stock
tree. Exact-root opens still perform first discovery. USB children retain
VID/PID matching, control and bulk transfers. Ordinary SD commands and controller
sleep and dispatcher timers remain reachable. WFS on a child or SD handle
refuses the request. Physical USB UMS, SCSI sector I/O, local partition lookup,
WBFS block mapping and random disk keepalive leave the EHCI path. USB FAT and
USB emuNAND fall outside this launch profile. The generic USB packet operations
shared with the former disk driver stay in TinyEHCI.
[Dependency inventory](../stock-dipp-ehci-replacement.md) ·
[Pinned EHCI dispatch](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c) ·
[Stock WFS client](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c)

The trusted pre-title caller opens the exact root. A single PREPARE ioctlv
takes one native-endian `struct nd_profile` input, with host and server IPv4
addresses, TCP port, sized export name, exact byte size, 32 header bytes,
a disjoint 32-byte sample and its 64-bit byte offset, and two time budgets in
microseconds. ARM takes zero vectors. STATUS takes one four-byte output on the
control acquisition. The private command numbers and state values are in
[nd_ios.h](nd_ios.h). These controls assume an exclusive launch interval.
Any actor able to open and use the root before the trusted launcher could
otherwise select a profile. NBD authenticates neither the server nor file
immutability. The owner must establish the immutable server-side backing.

The provider moves from idle through preparing, ready and armed. The *next*
exact-root acquisition belongs to the single stock setter. Its WFS OPEN must
match all six ID bytes to bind that acquisition. The dispatcher issues distinct
resource-manager cookies for roots and children. The kernel may recycle the
caller's fd number. A second selector cannot take an existing binding.
A bound READ takes word offset and byte length as two four-byte inputs, with
one output of that exact length. Range checking widens the word before
multiplying and compares the length to the remaining export size. A valid
empty read at the end succeeds. Oversize and expected range refusals submit
zero transport work and preserve the binding. Mode, launch stage and geometry
checks belong to the trusted launcher model in [launch.c](../../tests/native_ehci/launch.c).

## Transport and IPC ownership

[nbd.c](nbd.c) implements fixed-newstyle GO against the named export.
Network-order fields are independent of host order. The parser reads EXPORT
and BLOCK_SIZE in either order, discards bounded unknown INFO payloads, and
requires a complete ACK after the expected read-only export. An option error
ends negotiation. The worker issues one simple READ at a time and checks its
magic, error, handle and full payload. Missing block constraints select
512-byte wire alignment and a 32 MiB payload ceiling. An advertised minimum
through 512 is supported. Unaligned ends use the edge sector. Whole reads
split at the negotiated maximum. Each receive asks for at most 512 bytes at
the same aligned base, validates the positive count, then copies exactly
that count. A short send advances by the actual count as well. EOF, interruption
and malformed or late data terminate the operation.
[Pinned NBD protocol](https://github.com/NetworkBlockDevice/nbd/blob/9c69969ca31187b65add9d769f98d3af94f34cd0/doc/proto.md)

[nd_net.c](nd_net.c) uses the pinned d2x syscall veneers and static aligned
IOS control/vector storage. The worker checks NCD's service status and
wired link value, opens IP/top and KD, checks both the KD ioctl return and
its output status, starts SO, checks the configured host IP and connects
the TCP socket. The production send/receive path submits SO ioctlv directly.
The receive reservation must meet the reference wrapper's address and
alignment conditions. The same worker verifies the header and sample before
publishing a PREPARE completion. The IOS caller identity, ETH route and
continued service across game-side KD cleanup need target observations.
[ABI and source provenance](../experimental_dip/README.md) ·
[IOS57 network lifecycle](../r0-02-r0-03-ios57-v5918-network-lifecycle.md) ·
[ARM service-level networking](https://github.com/ymweiss/HAI-Riivolution/blob/e67de6991ec24252acadd2c4b0918f21e83c2528/libios/source/network_wii.c)

[nd_ios.c](nd_ios.c) records the admission tick before validation and submits
copied parameters on a one-entry queue without waiting for space. Each job
carries a non-recycled acquisition cookie and sequence. The worker waits one
priority below the dispatcher. A separate one-entry reply queue transfers
ownership of the complete staged data back to dispatch. After that transfer the
worker makes one nonblocking send of the existing wake word to the public queue.
This wakes an idle dispatcher. A full public queue already has work to dequeue,
and dispatch checks expiry and the private reply queue on every dequeue.
If the notification fails for another reason, the record remains available
at the next dispatch, including a periodic or one-shot timer wake. If the
private enqueue itself fails, the worker exits and expiry settles the loan.
Two private one-shot mailboxes retain expiry even if a public wake is lost or
the raw counter wraps. Retrying a network call or dividing a READ never renews
its budget.

Only dispatch touches the original IPC and destination. One record belongs
to the pending worker request. Two more records hold independently acknowledged
IPC. An ambiguous STATUS reply pins its message, vector table and output.
The dispatcher still attempts the pending READ's first negative reply. An
ambiguous reply pins its own record until IOS retirement. A disjoint transfer
can use a remaining record. Exhaustion closes further IPC admission.

The address contract admits the physical and bit-31 forms of normal Wii
MEM1 and MEM2. It compares canonical backing for complete 32-byte lines
after checking address, extent, rounding and bank limits. The PPC Linux
fixture supplies an explicit mapping for its own relocated storage. The
producer must make every lent line current in RAM, including dirty neighbours,
and yield all aliases until completion. Dispatch acquires the full lines before
reading a split table or updating an unaligned output. A writer keeping part
of a lent line dirty would violate that contract. Both ordinary USB/SD and WFS
check this ownership. The kernel supplies the IPC envelope and copied open
path directly to the ARM dispatcher. Dispatch reserves their full lines and
reads the kernel's current CPU view. Stock `WBFS_Read` flushes its vector and
scalar buffer before submission and invalidates the destination after success.
It leaves the initial destination-line handoff to its caller or IOS. Effective
IOS57 translations and the state of dirty neighbours at that handoff still
require target evidence.
[d2x address helpers](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/tools.s#L82-L90) ·
[Stock READ cache calls](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c#L71-L99) ·
[ARM IPC queue precedent](https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/messaging/ipc.c#L395-L446) ·
[Cache evidence](../experimental_dip/README.md)

For caller USB and SD payloads, dispatch also checks the address that the
controller will receive. Cache maintenance uses the submitted CPU pointer.
The submitted DMA payload must use the physical MEM1 or MEM2 address.
TinyEHCI's bulk mapping returns that address unchanged, and the complete
direct transfer must end at or below `0x13880000`. Control uses the same
direct limit and retains its stock bounce buffer for physical starts above
it. A zero-byte USB transfer uses a zero data-buffer word in the qTD.
SD forwards the physical pointer in both the SDIO request and its data
vector. A disjoint bit-31 payload is refused on all three paths before the
controller call. CPU-only IPC envelopes, descriptor tables and scalars still
use the complete cache-line ownership rules above.
[TinyEHCI DMA mapping](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/usb_os.c#L67-L98) ·
[qTD construction](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L275-L311) ·
[Control and bulk transfers](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L662-L707) ·
[SDIO DMA request](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdio.c#L146-L185)

Publication takes place under the exclusive caller loan. During the copy the dispatcher saves
the old bytes in the retired worker window in edge-sized slices. If cache
publication crosses expiry, it restores the old bytes and flushes before
replying with failure. A close, invalid completion or network failure ends
the session. Stuck handles, job storage and any ambiguous loan stay isolated
for the IOS lifetime. The final acknowledgement uses the return value of the
existing IOS reply veneer. An ambiguous reply suppresses another reply to that
loan. IOS scheduling, syscall retirement and cache-line ownership still need
independent review. The absolute deadline governs the publication decision.
The last clock check and the IOS acknowledgement are separate operations.
Scheduling in that gap, kernel service and synchronous controller work already
running can all delay the acknowledgement.
[Pinned IPC reply precedent](https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/messaging/ipc.c#L395-L446) ·
[Queue capacity and wakeups](https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/messaging/messageQueue.c#L27-L295) ·
[Timer delivery and rearming](https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/scheduler/timer.c#L37-L377)

## Memory contract

| Reservation | Bytes | Lifetime or bound |
| --- | ---: | --- |
| Complete transfer window | 32,768 | One admitted READ, also rollback backing after worker completion |
| Edge sector | 512 | Partial block and dispatcher publication, with exclusive ownership |
| Worker stack | 8,192 | Lifetime of the worker, including terminal quarantine |
| Aligned SO receive buffer | 512 | Every receive starts at its 32-byte-aligned base |
| Total reserved in the arena tail | 41,984 | Single charge shared across successful and failed sessions |
| Independently bounded DMA prefix | 23,552 | Remaining portion of the original 65,536-byte arena |
| General heap backing | 16,384 | Separate from the arena |
| Dispatch stack | 12,288 | Separate from the worker stack |
| IPC loan records | 240 | Inside the provider static on ILP32. Three 80-byte records each hold an identity, count and nine canonical extents. |
| Complete provider static | 428 | Includes the 240 bytes above. Replaces 244 bytes in the reviewed ILP32 layout, a net increase of 184 bytes. |
| Saved PREPARE profile | 256 | 236 bytes of parameters and 20 bytes of explicit padding to own the final cache line. |

The ILP32 schedule requests 4,096 bytes, eight 96-byte qTDs and two 96-byte
queue heads. At most 4,064 bytes are lost aligning the stock 32-byte-aligned
base to a page. This gives an upper bound of 9,120 bytes for that single
initialisation. Each individual allocation enforces its size, 32-byte alignment,
4 KiB crossing rule and prefix limit. A second initialisation cannot overwrite
a live schedule. The arena has no per-allocation header. The bump cursor is a
separate static word. The slices are contiguous and naturally aligned.
[Allocator](nd_arena.c) ·
[Stock DMA consumers](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci-mem.c)

The general heap carries the persistent USB setup packet, timer queue storage,
allocator overhead and any simultaneous generic transfer temporary. A failed
USB control bounce allocation returns an error. Ordinary SD and USB traffic
can coexist with a held worker loan. Separate statics carry the protocol
state, private control and vector lines, pending message identity, root table,
queue words and timer tokens. One borrowed caller destination can be 32,768
bytes. IOS supplies the kernel objects for the socket, up to two concurrent
network-service fds, the worker thread, queues and timers. The provider adds
four private one-word queues and four timers to the original controller
infrastructure. The worker keeps one ILP32 queue ID live through its existing
thread argument. A completion wake can occupy one entry in that existing
queue. It reuses the periodic timer's token and adds zero bytes of static
storage, heap or arena reservation. The DMA range checks operate on the
submitted address and length without retaining a second loan. B records the
actual linked address and size of the data and stack reservations.
The [B-003 resource ledger](third-b-attempt.md#simultaneous-resource-ledger)
records the heap bounds and simultaneous demand. The [B-004 review](fourth-b-attempt.md)
updates the module-frame bounds to 416 dispatcher and 368 worker bytes.
IOS stack charges, allocator overhead and cache handoff remain open. Quarantine retains
the existing reservations without allocating a second set.

In the PowerPC test fixture, the controller address witness occupies one
pointer. The 82-byte USB frame and 576-byte guarded SD buffer use aligned
static guest storage so their payloads have a supported physical spelling.
The mock also tracks the sender for each of its 32 public queue slots and
records clock and transfer observations. These costs belong to the guest
test process. The Wii link contains the production provider and controller.

## Acceptance and evidence

**Source-verified.** The patch targets and both private SD source preimages
come from the pinned d2x revision. The ordinary shared library, the stock DIPP
sources and both linker scripts retain their upstream bytes.
**Experimentally verified on the development host.** The ordinary tests
exercise the shared C codec, arena allocator, worker notification, caller
cache handoff, controller DMA address handling, plan and evidence validators,
and supervisor using synthetic inputs. The table identifies the observations
required from separately approved experiments. The [first A attempt](first-attempt.md)
failed on trial 23 after 22 passes. The [second A attempt](second-attempt.md)
passed 57 of 58 trials. Its late controller-span acknowledgement failed the
strict deadline. The [first Experiment B attempt](first-b-attempt.md) stopped
during stock reconciliation. In the [second B attempt](second-b-attempt.md)
both sides linked and converted. The collector stopped at replacement stack
alignment, and independent placement review found a fifth executable page.
The [third B pair](third-b-attempt.md) passed independent placement review.
Its USB finding led to the retirement correction below. The [fourth B pair](fourth-b-attempt.md)
linked and converted both images. The collector correctly rejected the
replacement's fifth executable page. Its 16,488-byte executable exceeded
the four-page ceiling by 104 bytes. The writable pages and eight-byte
startup stack alignment met their checks. B-004 failed static placement
and consumed its approval.

| Requirement | Mechanism and observation |
| --- | --- |
| Unmodified stock C and big-endian READID | The guest includes the pinned DIPP client and complete plugin by path. The runner verifies source identities and ELF32/MSB/PowerPC. The guest checks pointer/u32 width and native byte order. Independent fixture bytes are compared at wire, staged and caller boundaries, with the WOD marker, hash call count, disabled-hash control, layer-probe parameters and subsequent in-range read. |
| Real named export | A launches the pinned nbdkit file plugin in read-only directory mode on contained loopback. Each guest has a new connection. It must verify the named file or observe ERR_UNKNOWN for the absent name with zero transmission reads. The reader oracle is independent of the Python sparse-file writer. |
| Wire and length boundaries | A successful GO control supplies EXPORT and BLOCK_SIZE. An early ACK or a nonempty ACK has a valid continuation. Input consumption must stop at the offending record, with zero transmission requests. The guest also calls the stock WFS client for an empty READ at the exact DVD5 end, checks the wire count and guards, and reads known bytes on the same binding. Data and refusal cases cover byte zero, 4 GiB carry, the tail, the unaligned maximum, 32,769 bytes and stock D0 conversion of 17 sectors. |
| Independent startup supervisor | The host arms a monotonic clock before spawning each guest and grants admission through its pipe only after controller start, dispatcher entry and the first successful exact-root discovery with the expected VID/PID. The two stall cases must reach the actual repeated poll or retry before host expiry. |
| Deadline and publication | The host derives the deadline from admission time and the plan duration. It checks separate observations for final verification, completed work, delivery, cache publication and reply. Cases cover idle wakeups from worker completion and timer expiry, delayed verification and delivery, completion one microsecond before, at and after expiry, sampled counter wrap, 32 queued STATUS requests, a queued old alarm at rearm and rollback during publication. |
| Held operation and retirement | A held PREPARE or READ must allow child USB control and bulk, SD I/O and the watchdog to finish. The ambiguous STATUS case requires a separate negative READ reply, unchanged destination and continued disjoint traffic. Close, disconnect, fd reuse, duplicate completion, ambiguous READ reply and overlapping USB/SD have separate controls. |
| Controller payload addresses | The ordinary pinned-source check follows bulk IN and OUT through DMA mapping to the qTD and compares its first buffer word with the physical address. In A, retained control, bulk and SD calls must see the supported payload address, and a disjoint bit-31 alias must be refused before controller entry. |
| Synchronous controller latency | The host checks that bulk entered before the deadline and returned 100 model microseconds after it. It checks the negative READ result, intact destination, IOS acknowledgement syscall result and acknowledgement time independently of bulk return. A reply after the deadline prevents an A pass. |
| Launch admission | Check saved disc and FFS lookup status separately from byte count. Present-empty, short, unreadable and uncertain files must abort before the first DI open. A complete 72-byte disabled FFS record admits launch. Exercise a locked stock restore, a single device-1 setter, outer DI result 1, WBFS-only mode, identification and geometry, partition discovery/open, apploader and each section, the final entry and a gameplay read. |
| Complete measured link | B validates each ordinary archive against its loose objects, then compares ordered member names, complete contents and resolved symbol indices across the pair. It compares the common EHCI objects `main.o` and `start.o` byte-for-byte, records the private SD object separately, and writes `matched-inputs.json` before classifying a replacement overflow or comparing LOAD pages. A corroborated stock overflow stops collection before the replacement build. Recipes, r32 helper identities, disassembly and relocations support independent tracing. |
| Placement and resources | B checks the independent stock DIPP release member and both module inputs before and after the pair. It reconciles the original map/ELF with the converted payload and NOTE, revisits section contributions, fills, veneers, COMMON, entry and kept stack, and compares physical and virtual page sets independently by role. The zero-origin table is accounted for separately. |

PowerPC guest C, mocked IOS services, source-derived bounds and ARM link
evidence have different evidential limits. In particular, passing the native
fixture would establish neither target ARM execution nor the behaviour of
original DI partition reads. Hardware, recovery and runtime adoption need
separate decisions.

### Experiment A trial inventory

The runner declares 58 trials. The codec trial contains multiple scripted
transcripts. Each remaining name starts a separate guest. The first attempt
left 35 cases unexecuted. The second completed all 58.

| Cases | Trial names |
| --- | --- |
| Codec and startup (3) | `codec`, `startup-stall`, `discovery-stall` |
| Pre-DI provenance and exclusivity (14) | `active-ffs`, `uncertain-ffs`, `empty-ffs`, `short-ffs`, `unreadable-ffs`, `empty-disc`, `short-disc`, `unreadable-disc`, `uncertain-disc`, `mixed-disc`, `foreign-disc`, `unknown-disc-producer`, `competing-opener`, `unretired` |
| Complete launches (3) | `success`, `disabled-ffs`, `disabled-hash` |
| Restore, selection and launch stages (16) | `restore`, `skipped-probe`, `wrong-id`, `missing-selection`, `reload`, `geometry`, `identification`, `partition-discovery`, `partition-open`, `apploader-header`, `apploader-body`, `section-one`, `section-two`, `binding`, `entry`, `absent-export` |
| Network service and export verification (4) | `kd-service-error`, `kd-ipc-error`, `prepare-header-mismatch`, `prepare-sample-mismatch` |
| PREPARE scheduling (4) | `prepare-stuck`, `prepare-late`, `prepare-delayed`, `prepare-wrap` |
| READ scheduling, publication and retirement (14) | `read-idle`, `read-before`, `read-at`, `read-after`, `read-saturated`, `read-rearm`, `read-status-ack`, `read-controller-span`, `read-publish-expiry`, `read-held`, `read-timeout`, `read-close`, `read-duplicate`, `read-ack` |

For `prepare-stuck`, the dispatcher goes idle before expiry. Only an actual
production timer can wake it. For `prepare-late`, the fixture holds the final
sample comparison itself. For `prepare-delayed`, it holds the delivery of
an already successful completion. For `read-idle`, dispatch is asleep on
an empty queue when a READ completes 100 µs before expiry. Its successful
reply must follow the worker's public notification without intervening public
traffic. The rearm trial models a delayed old
public alarm after the previous request stopped its timer. It records the
old due time, enqueue, restart and dequeue. The wrap trial starts the raw
counter near wrap. The host checks the raw values returned to dispatch at
admission and expiry against the independent plan duration.

The raw timer advances 243 ticks per 128 microseconds. The source uses a
conservative whole-tick cutoff. For a permitted 1,005 µs budget, 1,907 elapsed
ticks can mean either 1,005 µs at one admission phase or 1,004 µs at another.
The latter can refuse a completed READ one microsecond early. The before-deadline
trial requires success at its observed phase. The ordinary phase regression
records this limit independently of dispatcher latency.
An arm at the admission tick requests the original duration directly. A later
arm deducts a conservative upper bound on elapsed time. With whole-microsecond
timers, that deduction can bring expiry forward by less than 2.054 µs relative
to a continuous clock. Target syscall and scheduling latency remain open.

Each timing report records the elapsed acknowledgement delay beyond the
independently computed deadline. The runner retains these reports and
rejects any recorded miss. A synchronous controller call can occupy the
dispatcher across expiry even when the worker and private alarm have
progressed. A dispatcher that never returns instead exhausts the independent
supervisor limit.

## Changes measured by B-003

The dispatcher copies the packed IOCTLV fields into one naturally aligned
16-byte ILP32 local and routes only the five provider commands through
`nd_ios_dispatch`. It retains the original message for acknowledgement.
USB, SD and provider admission share one descriptor walk. It claims the
table before reading its entries, records canonical whole-line extents once
in the existing loan and checks outputs against preceding operands. Inputs
may share lines. The DMA check still uses the actual submitted address.
Scalar acquisition and the later payload cache operations cover the admitted
lines at their submitted CPU alias. Only the fixture needs the extra object
exclusions for its relocated storage. All six corresponding production
backings were inside the B-002 module reservation. Its ELF placed the arena
at `0x13789300` (65,536 bytes), provider at `0x13799300` (428), saved profile
at `0x137994c0` (256), work at `0x137995c0` (32), client at `0x137995e8`
(72) and completion at `0x13799640` (32), all in `.bss`. B-003 reconciled those
objects in its own writable LOAD.

The only controller-state layout edit is eight-byte alignment on
`struct ehci_hcd`. In the pinned upstream source the instance and pointer
are private to TinyEHCI. The ordinary ILP32 fixture checks all 17 member
offsets and compares the entire header with stock after removing that
attribute and its comment. The four new tail bytes round the object from
252 to 256 bytes. At B-002's preceding address that would place the stack
at `[0x137999a0, 0x1379c9a0)`. The [B-003 ELF](third-b-attempt.md#measured-placement) placed the stack
at `[0x13799980, 0x1379c980)`.
[Controller state and DMA descriptors](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.h)
· [TinyEHCI instance](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci.c)

The following opportunities use the [measured B-002 contributions](second-b-attempt.md#executable-attribution).
These were pre-measurement estimates. B-003 measured a net reduction of 2,544 executable bytes.

| Change | Baseline evidence and estimate |
| --- | --- |
| Shared IPC admission | Two extra 34-byte span bodies and one extra 46-byte argument body represent 114 bytes of duplication. A further 64-byte `object_owns` body and its six call sites served checks now needed only in the fixture. The old 258-byte USB walk and 308-byte provider walk overlapped in purpose. The replacement still pays for a shared walk, ownership checks and call sites. |
| Decode once and route | The 1,200-byte dispatcher, 1,064-byte provider entry and 348-byte submission routine contained repeated field loads. Copy and call costs depend on r32 code generation. Neither whole function size nor a fixed number of bytes per field predicts the saving. |
| USB packet boundaries | The 162-byte `qtd_fill` now checks the partial transfer's packet size before masking. Setup uses 8, control data 64 and bulk 512. Zero-length status bypasses the round-down. Removal of the signed call makes the 336-byte division member a possible gross saving. The separate 284-byte unsigned member has a live caller. |
| USB error completion | The 96-byte completion routine now receives the active URB from `ehci_do_urb`. It accounts the qTDs, assigns a negative result on halt and releases the pool. Passing the owner and guarding the split are correctness costs of unknown executable size. |
| Private SD driver | Both sector operations call one checked loop. It validates the sector range, transfer byte count and non-SDHC byte conversion before selecting the card. Every retry uses the same command address. Each former entry occupied 104 bytes. One loop can replace duplicated work, with new bounds and two public wrappers to charge. |
| Shared transfer and deadline checks | The two old codec loops occupied 266 bytes together. B-002 repeated the clock comparison at 24 sites across the codec and transport. A single out-of-line comparison and one partial-transfer loop present an opportunity on the order of hundreds of bytes. Actual branches, call sequences, checks and compiler cloning determine the result. |

The 16-byte request snapshot and changed call frames contribute to dispatcher
or worker stack demand. The pass adds no persistent loan records, heap
allocation, arena slices or kernel objects. Linker padding can affect the
net writable cost of the four extra controller bytes. Table-driven
command/GO decoding and a scheduling redesign were deferred.

B-003 completed the matched comparison for these changes. The following
USB correction postdates that pair.

## USB transfer retirement

The replacement uses one active queue head (QH), a permanent ring head and
eight reusable queue element transfer descriptors (qTDs). Initialisation
cleans the populated permanent head before publishing its address and enabling
the schedule. Before each submission, the driver clears old completion/error
flags and waits for the asynchronous schedule to be enabled. It publishes the
descriptors before linking the QH. The ordinary transfer wait retains its
port checks and existing timeout. A
USBINT can also report a short packet, so the driver acquires the final qTD
token before choosing how to retire the QH.

- **Completed chain.** Once the final qTD is inactive, the driver publishes
  the unlink. It checks for an outstanding doorbell, clears IAA, observes
  it clear, rings the asynchronous-advance doorbell and waits for fresh IAA.
  Only then does it release the transfer. The normal path leaves the
  asynchronous schedule running.
- **Failed transfer wait or active tail.** The driver clears ASE while the
  QH is still linked and waits for ASS to clear. This controller-wide poll
  is independent of the port. With the schedule idle, it unlinks, restores
  ASYNCLISTADDR to the permanent ring head and re-enables the schedule. The
  next submission waits for ASS. A transfer timeout still returns an error
  after safe retirement. Each retirement status poll uses a wrap-safe
  40,000-tick bound (about 21 ms at the project timer rate). A fatal or
  all-ones status fails the poll.
- **Short bulk IN.** Each non-final data qTD points Alternate Next at itself.
  The final or sole qTD terminates both successor links. After an intermediate
  short packet, EHCI retires that qTD, then refetches its now inactive token
  and stops advancing the QH. A full qTD follows ordinary Next. EHCI
  raises USBINT on a short packet even when only the final qTD has IOC. An
  intermediate short leaves the final qTD active and takes the schedule-stop
  retirement path. A final short can use confirmed IAA. Both return only the
  transferred prefix, with no later data qTD consuming endpoint bytes.
- **Control completion.** Control IN data qTDs alternate to the mandatory
  status qTD. A short-data USBINT is followed by a bounded status wait; a
  status USBERRINT, disconnect or expiry makes that wait fail. An active or
  halted status qTD cannot establish success, including the zero-length
  status qTD of a control request without data. Only a successful transfer
  returns the actual data length. A bounced IN copies back exactly that
  length after retirement; on failure it copies none. Direct DMA may already
  have changed the caller's buffer before failure.

The controller contract is EHCI revision 1.0 §§2.3.1–2.3.2, 4.8, 4.8.2,
4.10.2–4.10.4 and 4.15.1.3. A visible ring link, disconnect or completion
interrupt alone cannot release a DMA loan. The model assumes one schedule owner, ordered MMIO,
working DMA cache handoff, an advancing timer and the specified status-bit
semantics. Wii-specific controller behaviour remains unverified.
[EHCI schedule and unlink rules](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/ehci-specification-for-usb.pdf#page=82) ·
[EHCI queue advance](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/ehci-specification-for-usb.pdf#page=91)

B-003's retained ARM disassembly used four byte loads for USBSTS, USBCMD and
HCSPARAMS. The pinned header marked both register structures packed despite
their naturally aligned 32-bit fields. The PC correction removes those two
attributes, preserving all register offsets and the hardware addresses.
B-004 instruction review confirmed word-width register access. In
`async_status`, however, the retry branch bypassed both the USBSTS read
and its fatal-bit test. Only the timer reloaded. A status change after the
first sample could therefore go unseen through timeout. The control
status-stage wait and legacy handshake resampled their registers. The PC
fixture models delayed IAA and ASS. Wii cache behaviour still needs
validation. [B-004 instruction findings](fourth-b-attempt.md)

**If retirement stays uncertain**, the sole USB/SD dispatcher enters
`usb_quarantine` inside the submitting call. It revokes provider admission
and publication, retains the current immediate IPC record with every
validated extent and attempts one negative reply to an independent pending
WFS loan. Its worker only had private backing. A failed WFS reply pins that
loan too. The dispatcher then stops its own thread in a non-returning loop.
A return from the IOS stop syscall re-enters the stop. This freezes the
nested URB, setup, QH/qTD pool, direct payload and any allocated bounce.
First discovery cannot retry, read its device descriptor or overwrite the
shared setup packet. Clear-halt cannot unwind into the next control call.
The controller may still perform DMA into the retained backing. The bounce
wrapper copies just the successful IN byte count after retirement.

Terminal isolation costs service availability for this IOS instance. The
active USB or discovery caller stays blocked. Later USB, SD, timer and WFS
requests receive no dispatcher service. A worker blocked in a socket or IOS
service, including a service waiting on USB, can retain its private backing
and handles. This design relies on the accepted caller loan lasting through
reply and keeping all its cache lines exclusive. It provides no evidence of
safe teardown, forced caller cancellation, reloading or resuming the controller.
The independent WFS failure can itself be late under synchronous controller
load. The strict acknowledgement deadline and all 58 A trials still apply.

The correction adds no static bytes, heap buffers, descriptor slots, stack
reservations or IOS objects, and keeps the supported transfer extent. A
zero-data control request bypasses bounce allocation. Existing allocations
and dispatcher frames can stay live indefinitely on terminal failure. The new elapsed-time sample,
command snapshot, stop decision, poll temporaries and nested failure calls
change register pressure and stack use. B-004 measured 496 additional
executable bytes over B-003. Its dispatcher module-frame bound grew from 408
to 416 bytes. The worker bound stayed at 368 bytes.

## Compile-only polling correction

The first development variant uses a local `volatile struct ehci_regs *` in
`async_status`. This makes the USBSTS member itself volatile and keeps the
existing MMIO accessor and fixture boundary. GCC PR 45704 documents a matching
historical fold of a volatile dereference to its unqualified underlying object.
The exact internal pass taken by the r32 binary was not observed.
[GCC correction and regression](https://github.com/gcc-mirror/gcc/commit/06baaba377b39dbc49f3dcd8289df5d0657a01c4) ·
[Pinned MMIO accessor](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci.c#L50)

Supply the relocatable object and its qualified `arm-eabi-objdump -dr` listing
to the [instruction check](../../scripts/ehci_poll_check.py). It binds the
listing bytes and controller-pointer relocation to the object and checks the
reviewed Thumb instruction sequence. A compiler change producing a different
instruction sequence needs fresh inspection.

```sh
python3 -B -m scripts.ehci_poll_check OBJECT_DISASSEMBLY TINYEHCI_OBJECT
```

| Object-relative offsets | B-004 | Corrected object |
| --- | --- | --- |
| USBSTS and fatal bit | `+0x0c ldr r2,[r2,#4]` once. `lsls r6,r2,#27` exposes bit 4 for `bmi`. | `+0x10 ldr r2,[r7,#4]` on every retry, then `tst r5,r2` with `r5 = 16`. Fatal branches to failure before a match, including all-ones. |
| Mask and match | Masked sample saved in `r5` and compared at `+0x1a`. | `+0x16 ands r2,r0`, then `cmp r2,r1`. A match returns one. |
| Timer and retry | HW_TIMER word read at `+0x1e`. `+0x24 bls +0x1a` skips USBSTS and fatal. | HW_TIMER word read at `+0x1c`. Subtract the initial tick modulo 2³², compare to 39,999, then `+0x22 bls +0x10`. |

The candidate drops the transfer-QH self-link overwritten before its first
clean. Four hardware-visible stores call one out-of-line encoder using the
existing `QH_NEXT` mask, tag and byte order. Publication and cache acquisition
retain their order. The object check rejects B-004 and accepts this variant.

| Retained function section, including literal pools | B-004 bytes | Candidate bytes |
| --- | ---: | ---: |
| `ehci_init` | 168 | 136 |
| `ehci_do_urb` | 1,012 | 884 |
| `async_status` | 60 | 56 |
| `qh_link` | 0 | 38 |

The four sections save 126 bytes net. The only new call relocations are four
Thumb calls to the leaf encoder. The prior discarded functions (18 sections,
1,716 bytes) remain unreferenced by retained code. Undefined symbols and
compiler-runtime dependencies match B-004. The relocatable file itself grew
from 15,728 to 15,748 bytes. Replaying the retained input order, sizes and
alignments reproduces the B-004 span. Substitution adds two bytes before
`ehci_init` and removes four before `worker`, for a projected saving of 128
bytes and occupancy of **16,360**. This leaves **24 bytes** on the fourth
page, conditional on the same archive selection, linker relaxation and
eight-byte interworking stub. One of the three authorised ARM compiles
sufficed. The descriptor builder and completion decisions retain their
previous implementation.

The poll's saved registers cost 20 bytes, up from 16. The QH encoder is a
zero-frame, call-free leaf. `ehci_init` and `ehci_do_urb` retain their 16-
and 48-byte frames. The poll is off the deepest descriptor-construction
path. The projected module peaks remain 416 dispatcher and 368 worker
bytes, before external IOS charges. Writable sections and the 256-byte,
eight-byte-aligned controller COMMON allocation match B-004. The change adds
zero persistent bytes, DMA slots, heap allocations or IOS objects.

The [B-005 matched pair](fifth-b-attempt.md) subsequently confirmed this
placement and both module-frame bounds. Overall B remains inconclusive.

## Target qualification

Follow [accepted ADR 0016](../../docs/decisions/0016-b005-target-qualification.md) for
the separate owner approvals, clean initial state, independent read attribution
and verified recovery. The first positive session ends after a known-byte DI
read on the stock binding and recovery. Later overlap and fault trials need
their own plans. A diagnostic cutoff records missing replies. The strict
A oracle and B criteria still apply. The recovery gate remains closed.

## Ordinary development checks

Run these from the repository root with the normal project tools. The EHCI
suites use local GCC, synthetic buffers, a child-process supervisor and
evidence-parser inputs. To include the byte-exact emitter check, set
`EHCI_PUBLIC_SOURCE_TAR` to the retained public d2x GitHub source tarball
with SHA-256 `1e935d276ce1bdcb3fd72c04592df37dee71e1a76204a60c84d794d2c5c9686d`.
The check verifies the archive and controller blob, applies the production
overlay in disposable test directories, checks the pinned controller excerpts
as bytes and checks the 32-bit controller layout and dispatch headers.
Native tests run the production qTD builder and completion path against a
scripted controller, and the private SD loop against injected command failures.
The PPC guest uses the same private SD retry bodies above its mock card.
These checks use synthetic buffers. The ordinary tests use the host compiler.
The historical selector suite accepts its own verified `SELECTOR_SOURCE_TAR`.
CI never dispatches formal A or B.

```sh
python3 -B -m unittest discover -s tests -p 'test_ehci*_dip.py' -v
make hygiene test-ci
```

## Preparing a reviewed execution plan

Independent review, signed submission and merge precede preparation. Obtain
owner approval of a preparation plan naming the experiment, exact merged SHA,
sources, tools, environment, access and new scratch destination. Prepare A and
B separately. Only perform the following steps within that approved preparation.

Use owner-only canonical `scratch` and `scratch/inputs` directories outside the
repository. Prepare a bare public `inputs/d2x.git` at
`33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` and a fresh `selected.tar` from
`git archive --format=tar REV source/cios-lib source/dip-plugin source/ehci-module stripios_src`
in that repository. The runner checks commit, tree, epoch, every selected Git
blob and the complete source manifest. The old DIP-only tar lacks EHCI.
The following preparation helper derives the digests for the populated plan
from the source archive and local overlay.

```sh
python3 -B -m scripts.ehci_experiment prepared-manifests INPUTS FRESH_PREPARATION_DIRECTORY
```

Write the independently reviewed plan to `inputs/plan.json`. Hash its exact
file bytes with SHA-256. JSON keys are unique. The [plan parser](../../scripts/ehci_experiment.py)
defines the exact key sets and validates them without starting a container.

| Plan fields | Required content |
| --- | --- |
| `experiment`, `merge`, `implementation`, `signer`, `d2x` | A or B, exact merged develop commit, signed implementation parent, uppercase primary signing fingerprint and pinned d2x commit |
| `image`, `kernel`, `environment`, `scratch` | Local immutable linux/amd64 Docker image ID including the sha256 prefix, host kernel release, environment description and absolute canonical experiment scratch |
| `source_manifest`, `inputs`, `tools` | Stock manifest digest from the helper, filename-to-SHA-256 map, and tool-name-to-pair map containing absolute in-image executable or plugin path and SHA-256 |
| `reviewer`, `preparation_record` | Review identity and digest of retained `inputs/preparation.json`, recording approvals, source/build provenance, permissions, environment and versions |
| `limit_seconds`, `memory_mib`, `commands` | Reviewed wall-clock and memory ceilings and the fixed array `["python3","-B","-m","scripts.ehci_experiment","inside","PLAN_SHA256"]` |
| A-specific | `protocol`, `nbdkit_revision`, `server_provenance`, `guest` set to `ELF32-MSB-PowerPC`, `sysroot`, `sysroot_sha256`, `export` set to `trial.iso`, `iso_bytes`, `iso_sha256`, `startup_ms`, `operation_us`, `port` |
| B-specific | `build_inputs` with stock and replacement manifest digests, `converter_sha256`, `reference_origin`, `reference_member`, `reference_bytes` |

For A, prepare and review the cross-compiler, sysroot with static guest libc
and pthreads, QEMU user-mode emulator and unmodified nbdkit/file plugin in the
pinned image. Tool keys are `cc`, `qemu`, `nbdkit` and `plugin`. The A input
hash map contains `selected.tar`. Record the server revision, pristine checkout
and actual digests in `nbdkit-provenance.json` using keys `revision`, `pristine`,
`server_sha256`, `file_plugin_sha256` and `build_log_sha256`. Retain the matching
`nbdkit-build.log`. Pin the SHA-256 of the provenance JSON as `server_provenance`.
Use the runner's `sysroot_digest` to fingerprint the prepared sysroot.
Review the independent ISO generation and byte oracle, and populate the
whole-file digest during preparation. Each formal run creates its own sparse
export. The host and guest network namespace contains only loopback.
[Native runner](../../scripts/ehci_native.py) ·
[Accepted server pin and preparation requirements](../../docs/decisions/0015-experiment-a-nbdkit-pin.md) ·
[1.48.1 file plugin](https://gitlab.com/nbdkit/nbdkit/-/blob/fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56/plugins/file/file.c)

For B, include `selected.tar`, the verified Buster `r32.tar.gz`, the
original Wii `d2x-v11-beta3.zip`, `reference.app`, `stock.app` and
`replacement.app` in the input digest map. Set `reference_origin` to the
original Wii ZIP release-asset URL, record the unique `DIPP.app` member path,
and independently pin its exact size and SHA-256 before dispatch. The
collector checks the ZIP digest and compares all three full DIPP images
to that member. Pin the host `git`, `make`, `g++` programs and the converter
digest from the reviewed host compiler and pinned converter source. Record
licences, isolation, tool versions, limits and evidence paths during
preparation. [Official release assets](https://github.com/wiidev/d2x-cios/releases/expanded_assets/d2x-v11-beta3) ·
[Footprint collector](../../scripts/ehci_footprint.py)

The revised B recipe uses r32 `ar rcsD` on both sides. The deterministic
headers allow a complete byte comparison of the ordinary archive alongside
its ordered members, loose objects and symbol index. The replacement links
both private SD objects before that archive. The collector checks which
object supplied the linked SD retry paths. The ordinary library, stock
DIPP, common `main.o` and `start.o`, linker script, stack checks and
occupied-page rule remain part of the matched comparison.

## Execution and interpretation

Execution needs a fresh explicit owner approval after review of the populated
plan. Bind the approval to one named experiment, exact merged SHA and the digest
of that plan. From a clean checkout of that SHA, the runner checks develop
first-parent ancestry and verifies both the merge and implementation signatures.
It checks the implementation signature against the reviewed primary fingerprint.
GitHub may sign the merge with its own key. The invocation
word records the owner's approval. Authorization comes from the owner.

```sh
python3 -B -m scripts.ehci_experiment validate PLAN_FILE PLAN_SHA256
python3 -B -m scripts.ehci_experiment execute PLAN_FILE PLAN_SHA256 execute-A-MERGE_SHA-PLAN_SHA256
```

Use `execute-B-MERGE_SHA-PLAN_SHA256` for an approved B pair. The runner
consumes the attempt by exclusively creating `scratch/attempt` before
starting the isolated container. Each further pair needs a newly approved
plan and scratch. Keep the invocation, hashes, sources, binaries, listings,
maps, timing and per-case evidence together for independent review.

Check A's real-server observations and scripted fault reports individually.
For B, start with `collection-status.json` to identify the last completed stage,
any corroborated overflow, extra pages or missing evidence. Examine the
complete reachable paths from dispatch, worker and expiry,
the removed dependencies, and the retained USB/SD controller instructions.
B disallows new LOAD pages in either address space. Review the two linked
occupancies separately from peak live resources. A missing bound, unexplained
placement or incomplete build evidence leaves static fit inconclusive. An
overflow needs agreement between the actual linker diagnostic, the attempted
map and its input extents. Keep the experiments' verdicts separate.

## Source and licence notes

The new provider, codec, fixture and runners are original GPL-3.0-only
contributions. The zero-context patch marks modifications and retains
upstream notices. The EHCI-private SDIO copy retains the upstream three-clause
BSD notice. [Pinned SD driver](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdio.c)

EHCI and cios-lib files with GPL-2.0-or-later notices
permit the GPLv3 option. Stock DIPP `plugin.c` and `wbfs.c` carry
GPL-3.0-or-later. TinyEHCI includes code derived from the Linux EHCI driver.
Pinned source, third-party tools and binaries remain external. The stock
control can extract differently licensed storage members from cios-lib.
Any binary redistribution would need a complete review of the actual link.
[Previous per-source review](../experimental_dip/README.md) ·
[Project licence](../../LICENSE)
