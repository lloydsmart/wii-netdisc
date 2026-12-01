# Can the original IOS57 layout reveal a conflicting high-page owner?

R0-03/06 · Original Wii, IOS57 v5918 · 1 December 2026

**No passive observer examined can attribute a high-page reservation across the required interval.**
A record from the allocator or service responsible for a reservation, combined
with an independent witness of its physical backing and lifetime, could establish
one conflict even if the owner never touches the page.
The reviewed sources identify no such producer on this target.
The next decision is whether the owner can identify an existing record or
record pair that meets the evidence requirements below. A hardware
measurement contract would be premature.

**Experimentally verified on PC.** The ADR 0013 selector occupies 8,932 executable
and 246,976 writable bytes. Its writable LOAD extends 1,216 bytes into physical
`[0x1383f000, 0x13840000)` under the measured layout. Those bytes belong to
the descending startup stack in BSS. The original-layout DIPP LOAD ends below
this page. The remaining 2,880 bytes lie beyond the LOAD. An exclusive
page reservation or a write into bytes another owner must preserve could
make placement incompatible there. Mapping granularity and loader zeroing
are separate questions. The actual IOS57 v5918 zeroing extent is unknown. No specific incompatible
physical requirement has been established.
[ADR 0013 measurement criteria](../docs/decisions/0013-dip-rebalance-sizing.md#measurement-and-independent-review) ·
[Static fit](dip-rebalance-sizing-results.md) ·
[Physical extents and stack split](ios57-v5918-dip-runtime-placement.md#a-physical-backing-and-ownership)

## Mechanisms and their limits

**Source-verified** below means that the named implementation contains the
described behaviour. Git links identify the inspected revision, path and lines.
The control is the 25-content recipe with MLOAD, FAT, EHCI, DIPP, ES and FFSP,
including **original-layout, unmodified d2x DIPP**. The boot-stage code, alternative
kernel, debugger and emulator are precedents in their own environments. Their
use on this control is a **hypothesis**. The bounded search for public target
ownership records is closed.
[Selected recipe][recipe] · [Search boundary](ios57-v5918-high-page-evidence.md#search-boundary-and-decision)

| Mechanism and earliest observation | What the evidence can identify | Interference, dependencies and decisive limit |
| --- | --- | --- |
| PPC sampler. From execution of the PPC client with effective access. A client already running before reload can observe handoff markers. MLOAD requests PPC access to MEM2 during its own initialisation. [Aliases][aliases] · [IOS launch][reload] · [MLOAD initialisation][mload-init] | Sampled bytes or a named readable structure. The libogc high-page aliases start at cached `0x9383f000` and uncached `0xd383f000`. Neither a byte change nor a version/IPC transition identifies the responsible ARM thread, PPC client, DMA engine or reservation. | PPC code, stack, sample buffer and output need independently owned backing. Polling uses bus time and can change cache state. No verified early access across the transition or exact allocator schema. A late snapshot misses allocate/free pairs and pre-existing claims that leave no identifiable record. |
| Existing IOS services. ES metadata once ES is available to the caller. MLOAD queries after registration and successful authorised open. [Stored TMD][es-read] · [Content fields][es-fields] · [MLOAD queries][mload-query] | ES can return a title metadata (TMD) record with content IDs, indices, sizes and hashes. MLOAD can report IOS information and its declared load-area address and size. These describe identities or an intended arena. They supply no per-owner physical grants, earlier transitions or cross-agent access history. | PPC/IOS IPC consumes buffers, queue service and cache operations. The caller needs the service's normal rights. In particular, MLOAD's raw `IOS_READ` falls through into the write-side copy. It is disqualified as a passive reader. [MLOAD dispatch][mload-dispatch] |
| Instrument one existing IOS producer. Earliest is that producer's first covered event. A module cannot report its own preceding loader allocations from its startup code. [EHCI heap][ehci] · [Heap calls][d2x-heap] · [Separate pool and DMA][dma] | A successful heap grant with owner, object, extent and release could identify an idle reservation. EHCI calls `Mem_Init` on static backing, while `ehci_maligned` dispenses storage from a different pool. Logging ordinary heap calls misses the latter. Controller submissions describe loans. | Instrumentation changes module identity even with the same six modules and linker scripts. It needs the producer's context, independent translations, space for code/stack/events, and bounded output. A privileged kernel/loader observer could start earlier only with a verified target interface. Visibility of other allocators, prior owners, PPC writes and autonomous DMA requires separate evidence. |
| Earlier boot stage. MINI on Starlet can run before the selected IOS. In `_main`, MINI ends IPC service on handoff and shuts down interrupts, caches and MMU. [MINI handoff][mini] · [Linker allocations][mini-link] | Possible starting-state sample or ordering marker. The earlier stage sees its own state. The observed transition between the IOS version word and PPC IPC readiness on two historical Wiis did not locate DIPP or first DI. [Author's timing measurements][timing] | Requires a boot path available on this console. Early code, stacks and page tables consume storage. A resident recorder surviving the handoff would add a new reservation and change boot conditions. Two snapshots bracketing the handoff lose intervening events. |
| USB Gecko output or a halting debugger. Begins when target code emits a record or a core enters its debug handler. [PPC debugger][debug-init] · [Handler loop][debug-loop] · [ARM output][gecko] | A host can retain a marker even if later target progress stops. A halted PPC frame describes that core. Neither mechanism independently observes ARM allocation, bus masters or a silent reservation. | Needs the device, host recorder and a target-side stub or emitter with code, stack, buffers and transport time. Polling or suspension changes scheduling. Other agents can progress while one core is stopped. A halted snapshot requires evidence of consistency across them. |
| External memory-bus or on-chip trace. Hypothetically from reset with an analyser armed beforehand. The hardware diagram places external MEM2 behind the memory controller and shows Gecko on a separate path. [Wii hardware diagram, v2][diagram] | A bus analyser could timestamp transfers on its monitored path. Validated source tags might distinguish masters. A CPU trace might associate an instruction with a context. Neither records an idle entitlement without its defining allocator event. | Off-target storage could avoid a guest allocation. No reviewed precedent establishes accessible retail trace signals, master/context decoding, sufficient bandwidth, electrical noninterference, or lossless correlation with first DI. A bus trace misses cache hits and can see a writeback long after its originating store. A one-core watchpoint misses other masters. |
| Offline target allocation metadata. Host-only analysis starts at the earliest state or event the original producer retained. [Comparator heap lifecycle][heap] · [Available-block list][free-list] · [Comparator loader][loader] | In StarStruck, a created heap has a process, pointer and size. Destruction clears the entry. Allocation removes a used block from the available list. Loader mappings carry separate virtual and physical fields. This illustrates why a free subblock may still be inside a reserved arena and why a table snapshot loses retired heaps. | Reading an existing authorised record offline adds no target stack, buffers or traffic. Its collection still needs a documented producer, rights, schema, consistency and capture history. StarStruck field layouts and loader policy have no demonstrated equivalence to IOS57. No suitable original-layout record is in hand. |
| Complementary records. Earliest is the interval for which records can be joined in the **same instance**. | A producer's grant plus independent translation and a load/DI boundary could attribute an idle physical claim. Controller descriptors and completion records could corroborate a loan. Neither source alone gives both ownership and backing. | Needs a common event identity or bounded clock correlation, known acquisition costs and independently placed logs. Combining two incomplete traces cannot fill a shared blind interval. A comparator run can test a decoder but cannot supply missing original-console events. |

The pinned ARM-side `os_virt_to_phys` wrapper requests syscall 0x4f. The
separate `VirtToPhys` helper clears bit 31 and returns without consulting a
page table. In StarStruck, `VirtualToPhysical` looks up section or coarse-table
entries. This comparator illustrates one translation implementation. Using
the syscall as a complementary witness would require establishing its behaviour,
caller permissions and applicability in the relevant IOS57 v5918 context.
A valid result could identify one address's backing at the sampled instant.
Ownership, reservation history, lifetime, exclusive use and any fixed-placement
rule each require independent evidence. Invoking the call, recording its result
and accounting for observer interference would require separate assessment.
[d2x syscall wrapper][translation-call] · [d2x address helper][address-helper] · [StarStruck translation][translation-model]

MLOAD's own debug header disables the log buffer. In that configuration
`MLOAD_GET_LOG_BUFFER` returns zero without copying records. Adding an emitter
or changing the logging configuration has to be accounted for as part of the
observation. [Debug configuration][debug-config] · [Log query][log-query]

In Dolphin's pinned `IPC.cpp`,
`SetupMemory` selects predefined IOS memory constants and `Reinit` creates an
emulated DI device. The IOS57 row describes v5919. Even a complete trace of that
model supplies no original-console allocation events.
[Constants and provenance][model] · [IOS57 row][model-row] · [Setup and DI creation][model-di]

## What would establish an owner's claim?

1. **Identify one instance.** Bind the original Wii and boot or reload path,
   slot, base revision, installed TMD and independently verified content
   identities to the *running* instance. Reconcile all 25 contents, their
   indices and the six custom modules with the selected recipe. Distinguish
   the original DIPP, any instrumented derivative and the rebalanced selector
   by identity. A release label, stock TMD hash or slot number alone cannot
   distinguish them. A second launch of the same slot starts another lifetime.
   [Recipe][recipe] · [Content fields][es-fields] · [Reload path][reload]
2. **Resolve the frame.** For each claim record its producer, owning principal
   and object, byte range, allocation granularity, granted use and governing
   rule. Identify each backing frame at the relevant time, including discontiguous
   backing. Resolve ARM virtual aliases in the owning process/domain and
   effective permissions/cache attributes, PPC aliases and controller address
   interpretation where relevant. A linker address, pointer, translation or
   matching data pattern alone supplies no allocation lifetime.
   [Loader comparison][loader] · [Aliases and permissions](ios57-v5918-dip-runtime-placement.md#b-effective-mappings-and-permissions)
3. **Order the lifetimes.** Start before relevant grants and DIPP loading,
   or provide an independently consistent opening inventory of all claims
   already live within the asserted scope. Identify DIPP loading, the first
   `DI_EmulateInitDrive` entry, and the matching return to its caller after
   original DI and configuration handling. Between those boundaries account
   for grants, transfers, remaps, releases and reuse, including transient
   claims. An interval starting late cannot reconstruct a released claim from
   its closing state. Record sequence gaps, dropped events and clock uncertainty.
   [First DI path][init]
4. **Separate access, reservation and necessity.** An access has an agent,
   physical extent and time. A reservation has a holder and enforceable lifetime
   even when idle. A conflict needs evidence that another owner must retain
   overlapping backing while DIPP would need it, and that sharing or safe
   relocation during that interval is incompatible with the owner's contract.
   An exclusive fixed-frame grant or an outstanding loan already bound when
   DIPP would acquire the page could qualify. If a flexible allocator chose the
   frame *after* DIPP loading on the control, pinning it for a transfer proves
   only that run's choice. Show why the choice must persist with the proposed
   layout. A grant released before DIPP needs the page presents no overlap. An
   overlap solely in the 2,880 trailing bytes could still conflict if either
   owner requires an incompatible page-granularity assignment. Even if sub-page
   sharing is permitted, demonstrated loader zeroing of bytes another owner
   must preserve at that time would also establish a conflict. The rounded
   mapping alone establishes neither the write nor a reservation.
5. **State what each agent could hide.** A CPU store, a dirty line's eventual
   writeback, and a controller transaction can occur at different times.
   Account for both CPUs' aliases, cache maintenance and ordering, DMA
   source/destination, outstanding descriptors, completion and retirement.
   Reading an uncached PPC alias cannot force a dirty ARM line to memory.
   Forced flushes or invalidations themselves change visibility. For every
   asserted interval identify unobserved masters, paths and states, including
   work outstanding at first DI return. [PPC cache operations][cache] ·
   [EHCI mapping and unmapping][dma] · [Runtime writers](ios57-v5918-dip-runtime-placement.md)

A complete history would need this coverage for stock IOS, all six modules,
both CPUs and every relevant controller from the opening state to first DI
return. The available interfaces cannot realistically reconstruct that history.
Missing unrelated activity need not invalidate an independently proved positive
claim. It prevents a page-wide conclusion from an otherwise quiet trace.

## Workload, controls and observer interference

The smallest candidate workload is one original-layout boot **or** one
specified reload, through a single ordinary first DI open. Use an independently
documented starting state with absent DIP/FFS configuration files and fixed
media and peripherals if available. An earlier DI client, including a diagnostic,
could consume the first initialisation. Require the real entry and return on
the identified instance. A PPC open reply alone cannot show which call
initialised DI. The workload calls for no game, selector, explicit disc-read
request or network exchange. Internal drive effects of the original initialiser
are unverified. The previous TCP baseline starts with the test cIOS already
running, too late for this interval. [First DI path][init] · [Earlier baseline](ios57-baseline-plan.md)

Even a single open can change persistent state. Stock DIPP grants the executing
thread FAT access, calls the original initialiser and attempts to load
`/sys/dip.cfg` and `/sys/ffs.cfg`. After successful open each loader closes the
file and requests deletion, including after a short read. Actual deletion
depends on the filesystem. Restored DIP state can reopen WBFS or initialise
FRAG. Enabled FFS state requests a FAT mount followed by a filesystem mode
change without requiring mount success. A later plan must document the
pre-state, allowed effects and result of each request. Unexpected state ends
the trial under its recovery plan.
[Configuration reads and deletion][config] · [Restoration and FFS setup][restore]

| Attribution control | Independently expected observation | What a pass would establish |
| --- | --- | --- |
| Original low writable DIPP page, `[0x13802000, 0x13803000)` | Match the exact original content and its writable LOAD to an independent live loader/mapping record for that page. Distinguish the loader writing data from DIPP holding the mapping. | Correct DIPP identification and physical resolution on this allocation path. Other owners can use different paths. [Original and proposed extents](ios57-v5918-dip-runtime-placement.md#a-physical-backing-and-ownership) |
| Existing non-DIP allocation | EHCI `main` supplies a 16 KiB backing array to `Mem_Init`. Identify its successful registration and separately establish its physical extent and lifetime on this instance. | Distinguishes an EHCI-owned pool from DIPP and from individual loans. The other EHCI pool and stock IOS heaps remain outside this control. [EHCI main][ehci] · [Heap registration][d2x-heap] · [Other EHCI pool][dma] |
| Idle reservation, if independently identifiable | MLOAD declares a module loading area. Use an interior extent only if a grant and translation independently establish continuing reservation after initialisation, over an interval with no recorded payload access. Its startup touches the area. | Tests whether the method reports the reservation from metadata during a quiet interval. Linker capacity and silence supply no ground truth. If an independent reservation cannot be established, record the idle control as unavailable. [Declared storage][mload-area] · [Startup touch][mload-touch] |

For any software capture, account for the physical backing and lifetime of
observer text, stack including exception frames, buffers, queue, transport and
log, outside **both** affected pages and other owners' reservations. Include
the host recorder and every target-side producer. Preallocating the log can
displace the very claim under study. Reusing a purportedly free area makes
the ownership argument circular.

A later interference comparison would need an exact original control and an
identified instrumented derivative matched for console, loading path, media,
configuration, trigger and initial state. Compare loader order, granted ranges,
permissions, event order and timing using evidence available independently on
both. If a read requires wider PPC access or a temporary ARM domain change,
record when rights change and when restoration is verified. A privileged
read cannot establish access under ordinary DI rights, and a persistent change
defines a different control. Budget observer stack, event volume, sampling
gaps, buffer overflow, transport stalls and cache traffic. A matched duration or successful first open
cannot show identical allocations. If the original lacks an independent
witness of the relevant grant, classify the finding as derivative-only.
No positive control demonstrates complete coverage.

## Smallest useful test and next decision

**First decide whether a qualifying record is available.** The historical DI
table gives a virtual address for the base DI open heap. Its physical backing
is unknown. An owner-supplied description of an already-held record or record
pair suffices for this availability decision. Identify the custodian and
producer, original-Wii target and installed-content provenance, named grant
or reservation, physical backing or independently correlatable translation,
relevant lifetime or governing placement rule, capture interval, and terms
for access and disclosure. For a pair, explain how the records identify the
same instance and allocation. Private inspection requires separate authorisation.
[Stock DI evidence](ios57-v5918-dip-runtime-placement.md#a-physical-backing-and-ownership)

A TMD, firmware identity, isolated heap pointer, uncorrelated memory snapshot
or nominal heap size alone cannot meet those requirements. Suspend the heap
investigation unless a qualifying input can be identified. The public search
is complete. If records become available for authorised inspection, the
smallest test is an offline comparison for one owner in one original-layout
instance. Verify backing, order the claim against loading and first DI,
apply the relevant controls and report capture limits. Controlled instrumentation
merits separate assessment only with a concrete producer, a credible independent
witness on the original control and a way to account for observer interference.

| Possible result | Interpretation |
| --- | --- |
| **Conflict established** | An attributable original-layout claim requires incompatible physical backing during a proved overlap with the proposed DIPP lifetime. Record the exact intersection and why the other owner could neither share nor safely move it. One decisive claim suffices even if unrelated owners are unobserved. |
| **Bounded baseline finding** | State which owner, frames, grants and intervals the evidence covers, including a quiet reservation or a grant elsewhere. List unobserved agents and intervals. An access trace can establish specified accesses only. |
| **Inconclusive** | Identity, physical resolution, timing, interference or a failed control defeats the proposed attribution. A trace gap crossing the decisive interval, an unexplained late writeback, or missing owner metadata prevents a high-page verdict. |

Continuing the static research with placement marked unresolved entails no new
target risk. If no credible acquisition route emerges, the owner may suspend
this placement candidate while other Wii NetDisc research continues. Reconsidering placement would require a separate decision and a new
ownership argument for the alternative pages. The lack of a passive observer
supplies no reason on its own to reopen the architecture. Even full ownership
coverage through first DI return would leave later gameplay, reload retirement,
effective permissions, coherency and live base-DI stack margin unresolved.
[ADR 0013 runtime gate](../docs/decisions/0013-dip-rebalance-sizing.md#runtime-gate)

## Prerequisites for any later hardware decision

**Technical feasibility** requires an identified target producer, versioned
schema and decoder, proven observation points, bounded loss and interference,
and independently validated controls. For new capture, pin any changed source,
tool versions, content identities, logger and host configuration. Define
network-independent progress evidence that survives a stalled DI caller,
per-phase deadlines, and an independent cutoff. Identity mismatch, lost
progress, overflow, an unexpected configuration change or an unbounded wait
must stop collection and qualify the result.

**Recoverability** requires a known-good original Wii and IOS configuration,
an independently usable boot and recovery path on that unit, a verified private
NAND backup, isolated test slot, and owner-reviewed reversible changes and
rollback for the slot **and** shared configuration/filesystem state. A slot
boundary cannot isolate configuration deletion. A timeout can trigger recovery
without establishing that outstanding DMA retired. Limit access to authorised
participants, keep identifiers, raw traces and backups private, and agree
retention, cleanup and owner-reviewed aggregate disclosure before collection.
[Existing recovery criteria](ios57-baseline-plan.md#owner-review-and-decision) ·
[Handback and recovery](ios-ipc-ownership-and-fixture.md)

Hardware execution would require separate recovery review and explicit owner
approval. Implementation and runtime adoption each require a separate decision.
**R0 remains open. The hardware recovery gate remains closed.**

**Research verdict.** A non-passive or complementary evidence-acquisition route merits separate assessment.

[recipe]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302
[aliases]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/gc/ogc/system.h#L139-L145
[reload]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/libogc/ios.c#L271-L325
[mload-init]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L202-L266
[es-read]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/libogc/es.c#L494-L523
[es-fields]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/gc/ogc/es.h#L122-L153
[mload-query]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L53-L93
[mload-dispatch]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L313-L365
[ehci]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/main.c#L34-L60
[d2x-heap]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/mem.c#L30-L76
[dma]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/usb_os.c#L33-L105
[mini]: https://github.com/fail0verflow/mini/blob/fc1234b22df95948d463203823d9ccda9833065a/main.c#L93-L116
[mini-link]: https://github.com/fail0verflow/mini/blob/fc1234b22df95948d463203823d9ccda9833065a/mini.ld#L17-L122
[timing]: https://hackmii.com/2009/08/timing-is-everything-the-case-of-the-unsoftmoddable-wii/
[debug-init]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/libdb/debug.c#L586-L620
[debug-loop]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/libdb/debug.c#L410-L435
[gecko]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/gecko.c#L115-L154
[heap]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/memory/heaps.c#L28-L96
[free-list]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/memory/heaps.c#L151-L190
[loader]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/scheduler/threads.c#L668-L760
[model]: https://github.com/dolphin-emu/dolphin/blob/d16ca2e5c877fb2129c38b81a938c5002cf592d8/Source/Core/Core/IOS/IPC.cpp#L142-L157
[model-row]: https://github.com/dolphin-emu/dolphin/blob/d16ca2e5c877fb2129c38b81a938c5002cf592d8/Source/Core/Core/IOS/IPC.cpp#L326-L332
[model-di]: https://github.com/dolphin-emu/dolphin/blob/d16ca2e5c877fb2129c38b81a938c5002cf592d8/Source/Core/Core/IOS/IPC.cpp#L414-L491
[init]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L765-L789
[cache]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/tuxedo/cache.c#L8-L30
[config]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L26-L193
[restore]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L167-L219
[mload-area]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/start.s#L84-L99
[mload-touch]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L274-L281
[diagram]: https://static.hackmii.com/wii_hw_diagram_v2.pdf
[debug-config]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/debug.h#L29-L39
[log-query]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L158-L178
[translation-call]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/syscalls.s#L85-L93
[address-helper]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/tools.s#L82-L90
[translation-model]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/memory/memory.c#L465-L483
