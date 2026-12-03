# ADR 0014: Test a read-only NBD provider behind stock DIPP

- Status: Accepted by Lloyd Smart on 2 December 2026 after independent re-review
- Date: 2026-12-02
- Decision owner: Lloyd Smart
- Target: Original Wii, IOS57 v5918, d2x-v11-beta3

## Decision

Test whether the existing USB WFS disc interface can serve one immutable
network ISO while the complete DIPP image and its layout stay byte-identical
to stock. Use Wii NetDisc baseline `f4957688db00f7e7ace1b5a9674b8f27aa6a2d7e`
and d2x `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`. The owner permits
sacrificing local game storage. First test native behaviour and NBD
interoperability. Then compare stock and replacement EHCI footprints in one
matched pair. FRAG would add sector geometry and a virtual LBA namespace.
Keep it as an alternative. The [ADR 0013 selector](0013-dip-rebalance-sizing.md)
retains its successful static-fit verdict and separate runtime gate.
[Evidence and resource inventory](../../research/stock-dipp-ehci-replacement.md)

## Implementation boundary

Use device 1, the exact `/dev/usb2` root, and its existing WFS OPEN and READ
commands. Limit upstream integration to EHCI and the EHCI-specific use of the
SDHC server. Replace USB WBFS lookup and block translation, explicitly refuse
SD WFS, and remove physical USB disk operations only after tracing all
consumers in the restricted launch. Preserve ordinary SD and the generic
USB/controller paths in the [inventory](../../research/stock-dipp-ehci-replacement.md#what-can-make-room-in-ehci).
Keep shared-library changes private to this EHCI build where they would affect
other modules. Include the minimal trusted prepare/arm/status control on the
existing module. Launcher implementation, a new resource manager, a custom
NBD server, packaging and runtime adoption are outside the experiment.

Controller startup and first-root discovery must complete before PREPARE.
`EHCI_Init` calls `ehci_release_ports` before dispatch starts. Its port 2
poll has no deadline. During the first USB-root open, `ehci_discover` calls
`ehci_init_port` through port reset. Its final descriptor-read retry tests
`cnt < 20`, but `cnt` stays at 2. At either stall, a timer message sent to
the EHCI queue cannot be serviced. [Initialisation before dispatch][main] ·
[Port release call][init] · [Startup poll][release] · [Descriptor retry][retry] ·
[First-root open][loop]

Use an independent supervisor in the PC fixture. Arm its monotonic deadline
from the reviewed plan before controller startup. Run startup and the root
opener in a separate fixture process. Require successful controller startup,
entry into dispatch and completion of first-root discovery/open with the
expected scripted device discovered. Discovery discards individual port
reset results. Withhold PREPARE until all three milestones occur. In separate
trials, hold port 2 at `0x1000` and keep the final descriptor read failing.
At expiry the supervisor records the last milestone, closes launch admission
and ends the isolated trial, even if the opener never returns. A late readiness
event cannot start PREPARE. A target launcher would need a clock and refusal
path that still run with EHCI stalled. The host observation establishes only
the modelled launch abort. Hardware observation and safe recovery remain open.

Once dispatch is available, retain the PREPARE IPC and keep WFS locked. The
dispatcher starts **one absolute deadline at admission** covering NCD wired
link, KD and SO startup/IP readiness, TCP connect, NBD GO negotiation and all
reads to verify export identity, size, header and sample. Every retry shares
that deadline. The worker owns the socket and SO buffers. Only the dispatcher
may publish verified preparation for arming, after checking generation and
time. Expiry wins at the deadline, including when success is dequeued late.
Revoke publication, reply once with a negative status and keep the export
locked for the instance. Isolate worker resources until retirement.

Keep generic USB transfers, VID/PID access and watchdog events serviceable
during PREPARE and READ. Reserve delivery capacity for expiry and completion,
or check deadlines on dispatch with a guaranteed wakeup when idle. Each WFS
read has one absolute deadline across its subreads. Only physical disks use
the random-sector keepalive. The controller sleep timer and disk idle timer
cannot enforce the network deadlines. [EHCI dispatch][loop] · [Controller timer][timer]

The dispatcher admits one READ for the bound root acquisition. Check vector
counts, scalar extents, output length and binding before use. Retain the
original IPC message and exclusive destination loan. Give the worker copied
scalars, an acquisition generation and a request identifier. Submit without
waiting for queue space. Keep all late network writes in private storage.
Only the dispatcher may commit a matching complete read before its deadline,
publish coherent bytes to the caller and acknowledge the original message.
On timeout, disconnect, close or invalid completion, revoke commit permission.
Return a negative result once the caller's destination is isolated. Quarantine
the slot, socket resources and buffers until every possible producer has
retired. Refuse further work on a failed session. A close result, expired
timer or reused fd number cannot prove retirement. If final acknowledgement is
ambiguous, stop the session without sending another reply or recycling the loan.
[DIPP loan and cache calls][client] ·
[Deferred reply precedent][deferred]

## Launch contract to model

1. One trusted SD-based launcher enters the final IOS instance before any
   competing DI opener or queued setter. Use native NAND and one full-size
   single-layer raw ISO. Establish that saved disc state is absent or comes
   from a known compatible stock producer **before first DI access**. Independently
   establish that `/sys/ffs.cfg` is absent or verified complete with mode zero.
   Active or uncertain FFS state ends the attempt before opening DI, even with
   clean disc state. Drive initialisation separately loads FFS state and, for
   active mode, calls `FAT_Mount` then `ISFS_SetMode` without checking the
   mount result. [FFS config load][ffs] · [Drive initialisation][restore]
   The refusal test admits one saved disc case, a well-formed WBFS-only tuple
   for USB device 1 with zero FRAG size. Exclude FRAG, mixed modes and
   foreign device values, including a selector device outside the stock path
   table. Establish retirement or isolation of old producers before reusing
   storage. Begin with WFS locked. Let first DI initialisation finish under
   launcher control. Refuse stale WFS OPEN and READ. Abort on a restore
   attempt, unexpected mode, prior geometry or uncertain state. A failed
   restore can leave WBFS set, and FRAG wins on reads if both bits are set.
2. Complete first USB-root discovery before qualifying the wired connection.
   A trusted prepare operation identifies the fixed IPv4 endpoint, export,
   expected byte size, six-byte ID and known content sample. Bind one server-side
   immutable file for this IOS lifetime. Verify negotiation, size, header and
   sample, then arm once. The ID alone cannot identify the image. Admit selection
   only during the exclusive pre-title interval. During gameplay, serve reads
   on that same bound root acquisition. A USB child handle, unrelated close
   or reused handle cannot take or revoke the binding.
3. On the clean launch, with fresh zero additive offsets, unknown disc type
   and FRAG clear, issue a single stock `0xF4` setter for device 1.
   Require WFS OPEN zero, provider
   confirmation of the binding, raw outer DI success 1 and WBFS-only mode.
   Bypass GX's legacy retry with `0xFE`, which means SAVE_CONFIG in d2x.
   Require successful disc identification, the expected layer probe and a
   subsequent known-byte read through DI. Check partition discovery/open,
   apploader header and body loads, and every requested section read before
   consuming its destination. GX's `Apploader_Run` discards the section
   `WDVD_Read` result. The launcher must check it. At final handoff, require a
   valid entry point, a healthy binding and success at every preceding stage.
   Any failed required operation prevents transfer of control. Model a further
   WFS read after a successful handoff with selection closed. [GX partition boot][boot] ·
   [GX apploader loop][apploader]
4. Missing network selection, unexpected transport failure, ambiguous acquisition
   or IOS replacement ends this launch. Withhold further media commands on a
   failed setter. DIPP can leave a root fd open with WBFS clear, discard a
   close result or forward a read to another route. Storage refusal cannot
   protect a launcher that proceeds anyway. An in-range I/O failure on the
   layer probe can look like DVD5 and allocation failure can skip the probe.
   If the launcher cannot establish these preconditions, or if the title can
   trigger an uncontrolled IOS reload or wrapping offset conversion before
   WFS, the restricted stock-DIPP contract fails. There is no local fallback
   or automatic rebind. [DIPP read, restore and setters][plugin] · [GX setter][gx]

## Experiment A — native behaviour and NBD interoperability

[Accepted ADR 0015](0015-experiment-a-nbdkit-pin.md) supersedes the server
revision below for future A runs. The [first attempt](../../research/experimental_ehci/first-attempt.md)
used this record's original revision.

Compile the pinned DIPP `wbfs.c` (`WBFS_Open`, `WBFS_Read` and `WBFS_Close`)
and route its actual vectors to the replacement dispatcher, worker and
completion logic. Share the production NBD implementation with the ARM link.
For the READID acceptance case, compile the unchanged C setter and READID
branches in `plugin.c` and the same client/provider for **32-bit big-endian
PowerPC Linux**. Run this fixture under QEMU user-mode `qemu-ppc` on the PC
against the real loopback server. Record the ELF's class, data encoding and
machine, and check the guest's native u32 interpretation of a known byte
sequence. Pointers and u32s must both be four bytes. Stub IOS calls, cache,
clocks, queues and original DI continuations at their boundaries. This
executes stock C comparisons with big-endian loads. Its guest instructions,
IOS mocks and scripted outer status provide no Wii ARM execution evidence.
[WFS client][client] · [Stock READID][readid] · [QEMU guest target][qemu]

Use unmodified nbdkit `45b72f5bd8fc1b475fa130d06c86cd877bf595d5`, its
file plugin in directory mode (`-r file dir=<fixture-directory>`) and loopback
TCP. Put exactly one immutable regular file, `trial.iso`, in that directory.
On fresh connections require GO for `trial.iso` to succeed and GO for an
absent name to receive the server's refusal (`NBD_REP_ERR_UNKNOWN`) with no
transmission READ or binding. In directory mode `file_open` looks up the
requested export name. In single-filename mode it opens the configured path
regardless of that name. Record the server and plugin digests, invocation and
fixture identity. Generate a sparse synthetic file
of `0x46090000 * 4 = 4,699,979,776` bytes with a synthetic Wii header and
distinct deterministic markers across 4 GiB and at the tail. Compare output to
an independently computed byte pattern. Use a scripted transport or faulting
proxy for controlled reply variations and failures. Successful named-export
interoperability and data reads must traverse
the real server. [nbdkit file_open and file_pread][nbdkit] ·
[nbdkit option handling][handshake] · [Stock DVD lengths][lengths]

| Test | Acceptance observation |
| --- | --- |
| Negotiate one export | Encode fixed-newstyle fields in network byte order and send the exact name in `NBD_OPT_GO` with `NBD_INFO_BLOCK_SIZE`. Match option-reply magic and echoed option. Require `NBD_INFO_EXPORT` with expected size/read-only flags before the zero-length final ACK. Apply advertised constraints or documented defaults when omitted. Check legal minimum, preferred and maximum relationships. Use simple replies and one READ in flight. Check golden wire bytes independently of the encoder. [Protocol][protocol] |
| GO parser fixture | Send EXPORT then BLOCK_SIZE and repeat in reverse order. Insert a well-formed unknown INFO type between them and split its payload across deliveries. Require identical negotiated geometry and consume exactly the unknown payload in bounded chunks before parsing the next header. INFO lengths include the two-byte type. Reject length below two, EXPORT length other than 12, BLOCK_SIZE length other than 14, and a nonempty ACK or ACK without EXPORT. A malformed frame, terminal error or incomplete negotiation leaves WFS locked and sends no transmission command. [GO ordering and unknown replies][go] · [Reply layouts][info] |
| Exact data and units | OPEN requires the verified six bytes. READ takes a u32 word offset and a u32 byte length. Calculate `start = uint64_t(word) * 4`, require `start <= size` and `length <= size - start` before I/O. Exercise byte zero, 8 bytes at word `0x3fffffff`, the final valid byte via a word-aligned interval, and one byte past the end. Split NBD reads at the negotiated payload limit under the original WFS deadline. Check reply magic, handle, error and exact payload before publication. |
| Canonical READID | Independently record the expected 32 header bytes, including `5d 1c 9e a3` at byte `0x18` and a non-GC word at `0x1c`. Compare the NBD payload, staged bytes and published caller header byte-for-byte with that oracle. Start `dip_readctrl[0]` at zero, require it to become one on the WOD branch, and with `dip_readctrl[1] == 0` require one call to the instrumented `DI_ReadHash` continuation returning success. A disabled-hash control must skip that call. Do not swap the header for the host. [Magic constants][magic] · [Header read and layer check][readid] |
| Geometry and admission | Observe DIPP issue the 2,048-byte layer probe at word `0x47000000`, the provider return a negative range result, and zero NBD READs for that probe. Then require a successful known-byte in-range read on the same binding. Wrong ID, unarmed/stale open, wrong root and second selection produce no game bytes. Inject an in-range wire failure separately and require terminal refusal. Successful outer READID alone cannot pass this case. [Stock READID dispatch][diid] |
| Launch refusal model | Supply clean disc state with active saved FFS state. Require refusal before first DI, with zero FAT mounts, ISFS mode changes or handoffs. In otherwise valid launches fail identification, partition open, each apploader load and each section read in turn, including a non-first section. Fail the final entry/binding check separately. Require zero transfers of control in every failure case and one in the complete positive control. |
| PREPARE timeout | After successful startup and discovery, retain PREPARE while the worker never returns. In a separate trial it completes verification successfully after expiry. Deliver generic USB work and a required timer event while pending and observe both serviced. In each trial require one negative reply by the deadline under the modelled schedule, revoked publication authority and a locked export. Late success cannot publish READY, arm, or acknowledge again. Quarantine all live worker buffers and reject an attempted WFS OPEN. |
| Transport errors | Force short sends/receives, including split headers and payload. Valid partial deliveries assemble exactly once. Exercise wrong handle/magic, server error, EOF or disconnect mid-payload, and a stalled handshake/read. Use a prefilled destination with guard bytes. A successful WFS read returns zero. Failed reads return negative with destination and guards intact. |
| Scheduling and retirement | Hold a read while dispatching a generic USB request and required timer event. Observe both serviced before releasing the read. Race completion against expiration and close, fill the admission slot and deliver late or duplicate completions after fd reuse. Require one final acknowledgement per retained IPC, bounded refusal when busy, no write after retirement and no reuse of quarantined worker storage. A test in which a stalled dispatcher never replies must be distinguishable from timely negative completion. |

Report the deadline, maximum admitted WFS length and observed outcomes.
Simulated cache calls, scheduling and outer DI status cannot establish Wii
cache visibility, target scheduling latency, caller permissions, adapter
ownership, persistence across KD cleanup or IOS57 partition-read semantics.

## Read-size and memory budget

Propose **32,768 bytes per WFS READ**, one complete response staged before
publication. The pinned WBFS library's `0x8000` Wii-sector unit motivates
this budget. Stock WFS carries a u32 byte length. The largest request from
DIPP or original DI for the selected title remains unknown. Require 32,768
in-range bytes to succeed. Test 32,769 bytes and a valid in-range `0xD0`
request for 17 × 2,048 = 34,816 bytes through stock sector conversion. For
each oversized read require a negative result, zero NBD I/O and the entire
prefilled caller destination and guards intact. Reject before submitting work.
[wbfs_open_partition][unit] · [DIPP sector conversion][d0]

If a later target observation exceeds this limit, record the request size
and launch stage. Classify that title as unsupported under the measured
profile. Experiment A retains its own verdict for the 32,768-byte contract.
Any enlargement requires separate resource and footprint review.

Support legal minimum block sizes up to 512 bytes in this profile. Where the
server omits block-size information, use 512-byte-aligned wire reads within the
protocol's default payload limit. Use one additional
aligned sector of at most 512 bytes for unaligned ends, copy only the requested
slice, and split whole aligned reads into the private window. Require a compatible
export extent and payload limit. Exercise the largest WFS read at a non-sector
boundary without exceeding either allocation. Exercise a constrained maximum
payload that requires subreads, and reject an unsupported minimum at bind.
Keep a timed-out slot in place.

The stock 64 KiB arena, 16 KiB heap and 12 KiB dispatch stack already consume
94,208 writable bytes. Test a disjoint tail of the existing arena for the
32,768-byte window, 512-byte edge sector and a separate 8,192-byte worker
stack. Together these require 41,472 bytes. A short TCP delivery can leave
the next destination unaligned. The reference `net_recvfrom` can allocate
another buffer for the requested length and round its copy up to a word.
Reserve a **separate 512-byte, 32-byte-aligned receive buffer** in IOS-accessible
memory that meets the wrapper's direct-receive address check. Receive each
wire fragment at its aligned base, request at most 512 bytes and validate
the returned count against that request. Copy exactly the received bytes to
the parser, edge sector or staging cursor. Charge the buffer concurrently
and retain it on timeout. Test a one-byte delivery followed by the remaining data at an
unaligned cursor. Check guard bytes, exact copies and absence of a
request-sized heap allocation in the measured wrapper. [Receive path][recv]

If all four reservations use the arena, they take 41,984 bytes. The remaining
23,552 bytes are an upper bound before alignment, guards and live controller
DMA. The stock bump allocator has no such partition. Enforce its boundary and
verify every DMA allocation, crossing rule, lifetime and initialisation count
against the actual prefix. The worker stack size comes from an ARM
network-service precedent. Verify depth and
margin independently for both stacks. Charge protocol/control buffers, the
pending message and timers/queues separately. Count each reservation only
once, including in quarantine.
Keep the required controller resources, worker stack and failure paths in
the measured input. An unbounded allocator, overlapping DMA range or
unresolved simultaneous demand precludes a pass. [Arena allocator][arena] · [Schedule allocations][dma] ·
[ARM service stack precedent][workerstack]

## Experiment B — one matched EHCI footprint

1. Use fresh stock and replacement extractions of the pinned d2x tree.
   Reuse validated devkitARM r32 Buster archive verification, target/ABI
   checks, timestamp policy and isolated Linux execution. Produce a new
   manifest and digest for EHCI, cios-lib and stripios inputs. The historical
   DIP-only source tar omits EHCI. Pin the replacement diff, flags, object and
   archive member order, libraries and converter. Preserve the original EHCI
   linker script on both sides. Compare the full stock DIPP module bytes used
   as read-only inputs for both configurations against the same independently
   pinned original-Wii reference, before and after the experiment. Record
   origin, size, SHA-256 and byte comparison. A public stock d2x release
   module can supply this input. DIPP source equality alone cannot pass this
   check. Only EHCI is linked in the pair. [Input preparation](../../scripts/stock_dip_build.py) ·
   [EHCI recipe][make] · [Stock module provenance](../../research/d2x-build-baseline.md)
2. Link the complete production paths, including actual IOS NCD/KD/SO wrappers,
   fixed-newstyle negotiation, bounded I/O, worker startup, deferred replies,
   independent expiry and terminal quarantine. Independently follow retained
   instructions and references from dispatch, worker and timeout entries. Trace
   generic USB discovery, companion handoff, control/bulk, SD and watchdog
   progress. Reconcile removed local WFS, partition and physical disk paths
   against the dependency inventory. Host mocks, stubbed failures or discarded
   production paths cannot supply a fit verdict.
3. For each original ELF and map, reconcile input and output sections,
   contributions, padding, alignment, interworking veneers, COMMON/BSS and
   kept startup stack with each LOAD's file and memory extent. Verify the
   converted headers and payload, entry, priority and stack metadata. Treat
   the zero-origin information table separately. For every nonempty ordinary
   LOAD compute the half-open page interval from its start and `p_memsz`,
   rounding down/up to 4 KiB. Compute it independently for `p_vaddr` and
   `p_paddr`. Compare page sets, declared load addresses and roles with the **actual stock
   control** in both spaces. Require the original reservations, no new page,
   and an explanation for every role/permission change. Reject overlapping
   or incompatible roles. [Original EHCI layout][layout]
4. Report occupied bytes and trailing margin separately for executable and
   static writable memory. Give peak simultaneous live requirements their own
   budget. Account for heap allocator overhead and generic
   USB/SD temporaries during a held read, controller DMA and alignment,
   dispatch and worker call depth, transfer, edge and receive buffers, IPC loans, sockets,
   queues, timers and retained state on timeout. Record capacity, worst-case
   bound and evidence per resource. Identify external IOS resource assumptions.
   Native high-water observations support only the exercised cases.

Record A and B verdicts separately. A passes on the real-server and fault
observations above. B passes only with a valid control, byte-identical DIPP,
complete reachable paths, reconciled placement and accounted resource bounds.
A witnessed overflow, new page or incorrect behaviour fails the corresponding
experiment. Corroborate failed links with attempted map spans. Missing inputs,
unexplained page roles, unknown resource bounds or incomplete evidence leave
the verdict inconclusive. Even two passes establish only native behaviour
and static fit within the measured stock pages.

## Review and execution authority

This decision grants no execution authority. Independent ADR review and explicit
owner acceptance precede signed submission and merge. Obtain separate owner
authorisation for PC implementation. Independently review the implementation,
verify its signed submission and merge before seeking preparation approval.

| Owner approval | Scope and binding |
| --- | --- |
| Environment preparation | Obtain explicit approval of the preparation plan for the named experiment **before** retrieving its inputs, provisioning or preparing nbdkit, preparing native or ARM environments or experiment-specific toolchain inputs, or creating measurement scratch. Name the merged SHA, intended sources, tools, environment, access and scratch destination. For A include the big-endian cross-compiler, sysroot, QEMU user-mode emulator and pinned file plugin. For B include r32, converter and stock DIPP reference. Review provenance and licences. Keep scratch separate from previous private measurements. |
| Execute A | After preparation, obtain separate owner approval for the reviewed, populated native execution plan and its digest. Bind it to the exact merged SHA, verified input identities, host/guest environments and tool digests, server/plugin, named fixture and oracle, commands, timing/resource limits, loopback and evidence. |
| Execute B | Obtain fresh single-use approval for the reviewed, populated ARM plan digest and exact merged SHA, stock and replacement input digests, actual toolchain/isolated environment, DIPP reference, limits, commands, offline read-only inputs and retained evidence. One stock/replacement pair consumes approval even if partial or failed. Each additional pair needs fresh approval. |

Preparation and execution have distinct approvals, each limited to its named
experiment. Review both measurements independently before reporting verdicts.
Packaging, cIOS installation and hardware execution remain outside A and B.
Runtime adoption and hardware testing require separate decisions.
R0 remains open and the hardware recovery gate remains closed.

[client]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c#L26-L98
[plugin]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c
[loop]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c
[timer]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/timer.c#L30-L104
[deferred]: https://github.com/xerpi/fakemote/blob/ad985238dc0716c1f28826eef9b9366689914011/source/main.c#L213-L303
[gx]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L345-L425
[nbdkit]: https://github.com/libguestfs/nbdkit/blob/45b72f5bd8fc1b475fa130d06c86cd877bf595d5/plugins/file/file.c
[handshake]: https://github.com/libguestfs/nbdkit/blob/45b72f5bd8fc1b475fa130d06c86cd877bf595d5/server/protocol-handshake-newstyle.c#L558-L729
[protocol]: https://github.com/NetworkBlockDevice/nbd/blob/9c69969ca31187b65add9d769f98d3af94f34cd0/doc/proto.md
[lengths]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dip.h#L24-L30
[unit]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/libwbfs/libwbfs.c#L69-L85
[arena]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/usb_os.c#L33-L64
[dma]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci-mem.c#L42-L69
[workerstack]: https://github.com/ymweiss/HAI-Riivolution/blob/e67de6991ec24252acadd2c4b0918f21e83c2528/filemodule/source/crt0.s#L1-L21
[layout]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/link.ld#L5-L59
[make]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/Makefile#L22-L45
[main]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/main.c#L53-L60
[init]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci.c#L60-L83
[release]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L1014-L1041
[retry]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L944-L992
[ffs]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L156-L192
[restore]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L167-L219
[boot]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/GameBooter.cpp#L131-L161
[apploader]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/apploader.c#L30-L82
[readid]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L102-L151
[diid]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L258-L289
[magic]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.h#L28-L33
[qemu]: https://github.com/qemu/qemu/blob/ae35f033b874c627d81d51070187fbf55f0bf1a7/configs/targets/ppc-linux-user.mak
[go]: https://github.com/NetworkBlockDevice/nbd/blob/9c69969ca31187b65add9d769f98d3af94f34cd0/doc/proto.md#L1266-L1304
[info]: https://github.com/NetworkBlockDevice/nbd/blob/9c69969ca31187b65add9d769f98d3af94f34cd0/doc/proto.md#L1529-L1635
[d0]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L307-L323
[recv]: https://github.com/ymweiss/HAI-Riivolution/blob/e67de6991ec24252acadd2c4b0918f21e83c2528/libios/source/network_wii.c#L901-L972
