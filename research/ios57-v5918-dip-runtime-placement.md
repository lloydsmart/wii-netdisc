# Can IOS57 v5918 use the rebalanced DIP pages at runtime?

**Public evidence is insufficient; additional target-specific evidence is required.**
The complete selector fits its two LOADs. The missing step is to connect those LOADs
to physical pages that the installed IOS can assign to DIP for the required lifetime.
In particular, base DI must be able to fetch the new text after patch permissions
are restored, and the loader and startup thread must be able to write the new high
page. The reviewed sources identify several writers and give a historical size for
the base-DI stack. They establish neither exclusive ownership nor a worst-case live
stack margin. No specific incompatibility was established for the selected recipe.
Keep R0 open, runtime adoption undecided and the hardware recovery gate closed.

**Experimentally verified, isolated Linux.** PR #49 records 8,932 executable
bytes occupied with 3,356 remaining and 246,976 writable bytes occupied with
11,072 remaining. Independent review reconciled the original and converted
placements, startup metadata and relocated references, and passed the required
retained-instruction paths. This investigation uses that published result.
[Merged result][fit] · [Measurement contract](../docs/decisions/0013-dip-rebalance-sizing.md)

## Source map

Read on 1 December 2026. For Git sources, the links in the ledger identify the
file and lines at the revision below. Selected upstream source files were checked
against their Git blob IDs. WiiBrew references identify fixed page revisions and
the build or table to which the observation applies.

| Source and immutable revision | What it can establish |
| --- | --- |
| d2x `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` | Source-verified custom code and declarations selected by the original-Wii 57/5918 recipe. The content list prescribes the inputs. Identifying the contents of a running installation requires independent evidence. [Recipe][map] · [Module layout inventory](separate-ios-service-placement.md#memory-and-execution-contexts) |
| NetDisc selector `e4e47eba2468d4fc9657c1122475fa0e4e04b580` and results merge `2d8287091e7061655691d0012b8322dbd742ce56` | Selector-side admission and handback, scripted native behaviour, and the later PC link. The provider and original DI calls in the fixture are test assumptions. [Measured patch][selector] · [Fixture contract](experimental_selector/README.md#admission-exclusion-and-handback) · [Merged result][fit] |
| WiiBrew, *Memory map* r121456, *IOS/Kernel* r118245, */dev/di* r116261 and *ARM binaries* r118268 | Historical hardware and reverse-engineering observations. The DI build table distinguishes original Wii and vWii. The kernel default-region table explicitly covers IOS9 v778. [MEM2][mem2] · [Kernel][kernel] · [DI build][di-table] · [Module format][ios-elf] |
| d2x history, five-module recipe `765e3650fbdcde8a63e67446c883b2f785d86429` | Source-verified counterexample to treating an address as permanently reserved for DIP across cIOS versions. [Historical recipe][old-map] · [FFSP layout][old-ffs] |
| USB Loader GX `e25c4f3501ed957b7db73f79c51fdf00715ab2e2` and libogc `ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e` | Source-verified PPC address conventions, indirect list loan, pre-reload writes and IOS launch calls. [GX setter][gx-frag] · [PPC aliases][ppc] · [Reload][reload] |
| StarStruck `ec0508f1db187f97764e6c1ac4b0076c09ec77f4` and Arm AAPCS32 `c51addc3dc03e73a016a1e4edf25440bcac76431` | StarStruck models a different kernel. Arm specifies the ABI obligations at conforming interfaces. Neither supplies target observations. [Module loader][launch] · [Stack constraints][abi] |

## Claim ledger

### A. Physical backing and ownership

| Property | Evidence and supported conclusion | What remains to establish |
| --- | --- | --- |
| A1. Low page `[0x13802000, 0x13803000)` | **PC result and arithmetic.** The stock writable LOAD starts here with initialised data, rodata and the start of BSS. The rebalanced executable LOAD reaches 740 bytes into the page. Under 4 KiB rounding the whole page takes the executable role, including 3,356 bytes beyond the text. [Stock section bounds](d2x-build-baseline.md#original-dip-elf-footprint) · [Published page analysis][pages] · [Fit][fit] | The original IOS loader must supply the intended backing. Any live obligation to write old data there conflicts with the new role, even if the write falls beyond the linked instructions. Target ownership and old-reference lifetime are open. |
| A2. High page `[0x1383f000, 0x13840000)` | **PC result and source-derived arithmetic.** The stock occupied extent ends before this page. The new writable extent ends 1,216 bytes into it. The linker keeps the 4,096-byte descending startup stack last in BSS. Its upper 1,216 bytes lie here and the other 2,880 in the preceding page. A further 2,880 bytes of the high page lie beyond the LOAD memory extent. Both layouts retain the exclusive envelope end `0x13842000`. [Linker ordering][link] · [Startup record][start] · [Page analysis][pages] · [Fit][fit] | The target must supply the high page through zero-fill and startup stack use. Rounding a mapping and zeroing the rounded padding are separate properties. A conflicting allocation anywhere on the page matters. |
| A3. Possible occupants | **Historical and source-verified.** Both pages fall in the Wii's physical MEM2 range. The 25-content recipe selects MLOAD, FAT, EHCI, DIPP, ES and FFSP. Only DIPP declares either page. The MLOAD loading area ends at EHCI's origin, and the current FFSP starts beyond DIP. An earlier 57/5918 recipe included the low page in FFSP’s declared executable range. The script establishes its intended use. Actual text occupancy would require evidence from that historical link. [MEM2][mem2] · [Selected layouts](separate-ios-service-placement.md#memory-and-execution-contexts) · [Historical FFSP][old-ffs] · [Recipe][old-map] | A linker reservation says nothing about stock kernel heaps, other contents, dynamic allocations or another virtual mapping of the same frame. A complete, revision-specific allocation record or target observation is needed. |
| A4. Stock IOS evidence | **Historical.** WiiBrew associates the 3 June 2009 DI build with IOS57 from v5661. Its listed physical code, data and BSS are elsewhere. It gives a virtual address for the open heap and leaves its physical address unknown. The IOS28 open-heap example and the IOS9 default region starting at `0x13810000` belong to different builds. [DI build tables][di-table] · [Kernel default regions][kernel] | These observations narrow the stock DI candidates. They leave the complete v5918 physical allocation and alias inventory open. Neither historical overlap applies as a blocker for this recipe. |

### B. Effective mappings and permissions

**B1. Loading the installed module.** The converter emits the startup NOTE,
preserves the ordinary LOAD virtual and physical addresses and memory sizes,
and adds IOS flag bits. WiiBrew describes fixed-address module loading after
IOS28. In StarStruck, `LaunchModule` skips the zero-VMA LOAD, rounds
`p_memsz` to 4 KiB for the initial writable mapping, reads `p_filesz`, and
clears precisely the tail up to `p_memsz`. It remaps with permissions derived
from the flags (executable maps user-read-only, writable maps user-writable),
maps an uncached alias, performs data/instruction cache and bus maintenance,
then creates the NOTE thread. The d2x converter's flags select domain 15
under this decoder. These are **source-verified producer and comparator
behaviours**. The page size used for these LOADs, actual translations, effective
rights and publication order still require a v5918 witness. WiiBrew's historical
domain table associates DI with domain 12 and lists 15 as shared. The effective
permissions depend on the page and the active caller. [Historical domains][domains] · [Converter][strip] ·
[Historical module format][ios-elf] · [Comparator loader][launch] · [Domain decoder][flag]

**B2. Which context needs access.** DIPP startup calls `IOS_InitSystem` and returns.
`IOS_PatchModules` invalidates the instruction cache before patching, saves and
restores domain permissions around the patchers. The v5918 case installs
linked handler destinations in base DI, cleans the patch stores and records the
original continuations in DIPP state. Those branches preserve the base-DI
caller's execution context. The NOTE describes the startup thread. The FAT right granted at first drive init
is specific to opening FAT. **Source-verified d2x.** A loader write, a
supervisor readback or a successful branch elsewhere in DIP leaves open
instruction fetch from the low page under normal DI rights. High-page writes
must work during loading and on the DIPP startup stack. For IPC, the receiving
service also needs the direction-appropriate access to each lent buffer.
StarStruck changes domain access on scheduling and can validate vector extents
for both processes. Its behaviour does not identify live DI's v5918 domain
mask or access bits. [Startup][main] · [Patch permissions][perms] ·
[Hook installation][hooks] · [Patch writes][dcwrite] · [DI thread][init] ·
[Comparator context switch][switch] · [Comparator vector checks][iov]

**B3. Aliases and external writers.** For the low and high pages respectively,
libogc's PPC cached aliases start at `0x93802000` and `0x9383f000`, and its
uncached aliases at `0xd3802000` and `0xd383f000`. StarStruck uses the
identity VMA here for the cached ARM mapping and the high-bit-set VMA for
its uncached alias. Thus the same numeric address can have different cache
semantics on the two processors. MLOAD startup requests PPC access to all
MEM2. In the pinned MLOAD dispatcher, `IOS_READ` falls through into
`IOS_WRITE` and invokes the write-side copy routine. This observer-induced
write disqualifies the interface as a read-only observer. Separately,
`Elf_Load` clears and copies a dynamic image at its supplied VMA. GX's pre-reload scan writes and flushes on a pattern
match within its search window. **Source-verified paths, conditional
exposure.** No hit on either page is established. An ARM descriptor alone
cannot settle PPC access, dirty cache lines or DMA visibility. Target evidence
must cover aliases and clients active in the relevant interval.
[PPC alias arithmetic][ppc] · [Comparator alias][alias] · [MLOAD startup][mload] ·
[MLOAD access][mwrite] · [Dynamic loader][elf-load] · [GX reload call][gx-reload] ·
[GX scan][scan]

### C. Cache coherency and outstanding memory consumers

**Source-verified handoffs.** A cache operation covers lines, which can extend beyond the named
bytes. A pointer to control words, a payload destination and a controller
descriptor can have three different owners. [PPC cache operations][cache] ·
[Comparator ARM cache operations][armcache]

| Consumer | Direction, alignment and visible handback | Remaining obligation |
| --- | --- | --- |
| C1. USB and SD WFS | DIP owns a 32-byte-aligned array of four vector descriptors and a separately aligned nine-word buffer. OPEN copies six ID bytes and lends one input. READ lends two four-byte inputs (word offset and byte count, 32 bytes apart) and a caller or DI-owned payload for output. The selector cleans OPEN controls. Unchanged `WBFS_Read` cleans vectors/scalars, calls synchronous ioctlv, and invalidates the payload only on zero status. USB and SD invalidate the pointed-to buffers, read the inputs and write the supplied destination. Their common helper cleans only the output buffers before the dispatch loop acknowledges the request. [DIP client][wfs] · [Selector OPEN][selector] · [USB dispatch][usb] · [SD dispatch][sd] · [Vector cache helpers][vector-cache] · [Reply loop][loop] | Keep the controls and the complete destination, including any shared boundary lines, valid through matching handback. A lock covers DIP dispatch. The provider still owes complete coherent output and an end to writes before reuse. |
| C2. Sector I/O and DMA | `wbfs_disc_read` can use backend temporary storage for partial sectors and a supplied destination for whole sectors. EHCI's own 32-byte-aligned queue heads and transfer descriptors refer to the mapped transfer buffer. Its map/unmap helpers clean/invalidate by range. SDIO constructs aligned request, response and vector storage and puts the data address in the card request. On a card read the controller can write the data even though the nested ioctlv lists it on the input side. [WBFS block reads][blocks] · [USB transfer][urb] · [EHCI allocations][qh] · [DMA helpers][dma-map] · [SDIO command][sdio] | Identify the actual DMA destination on each path. It need not point into DIP. EHCI's post-unlink wait is conditional on the first handshake result. The public SD path ends at the slot service. Neither supplies a cross-reload completion guarantee for every error path. |
| C3. FRAG | GX flushes the indirect list separately and can free it after the ioctl. DIP checks a word-aligned extent, synchronises and copies an external list to linked BSS, then builds a private index. The after-write sync in `Frag_Init` names the supplied list. Partial sectors use a separate 32-byte-aligned DI heap allocation. Closing frees that scratch. USB/SD sector clients reuse their own aligned controls. USB capacity also lends a writable scalar to EHCI. Its client uses after-write sync on that word after return. [GX sender][gx-frag] · [GX release][gx-release] · [FRAG copy and close][frag] · [Sector reads][sector] · [USB controls][ums] · [SD controls][sd-client] | The caller owes readable, coherent list storage through the copy. The numeric window excludes both DIP pages as external-list starts. It cannot validate physical ownership or retire a prior payload or scalar loan. Every virtual state refuses FRAG before list access. [ADR 0008](../docs/decisions/0008-legacy-frag-caller-contract.md) |
| C4. Configuration and FFSP | Exact-FRAG save lends the filesystem list bytes to **read**. On restore the selector passes its stack-local three-word `fresh` header to `DI_Config_Load`. The filesystem writes the header via `os_read`. For a complete exact-FRAG header, DIP clears the separate `fraglist_data` in BSS and lends it for a second read if the list size fits. The save record contains bytes, never the old list pointer. For FFS mode/path, DIP's 32-byte-aligned `isfsBuf` contains the vectors and padded fields. FFSP consumes SET inputs and copies enabled paths into its own state. GET writes and cleans the supplied mode/path, then DIP invalidates the buffer on nonnegative return and copies the values out. FAT mount/query use separate aligned DI heap scratch, freed after the ioctlv. Their explicit cache calls are commented out. [Selector restore][fresh] · [Save/load][config] · [ISFS client][isfs] · [FFSP handler][ffs] · [Path copy][ffs-path] · [FAT loans][fat] | The header write must finish before the selector consumes it or reuses the stack frame. The list write must finish before list use or reuse. The target physical backing of either loan and any overlap with the affected pages remain unknown. The visible calls establish direction and expected lifetime. Target IPC, alias coherence and handback on failure remain open. |
| C5. Continuations and old writers | `forwardIoctl`, the hash path and `originalCmd` publish a pointer to a frame on the live DI stack. The selector checks thread and command, suspends admission during nested work and clears the publication on return from the original call. Hook pointers persist in base DI beyond DIPP startup. [Hash frame][frames] · [Encrypted-read frame][enc-frame] · [Nested dispatch][dispatch] · [Hook sites][hooks] | **Hypothesis.** A surviving old hook/frame, pending reply to an old output, controller destination, dirty alias line or later loader write could touch repurposed memory **if its physical extent overlaps**. WFS scalar inputs alone do not imply a device write into text. No traced current client requires a store at the old origin. No source proves every old reference or dirty line retired before first fetch. |
| C6. Physical disc reads | `DI_ReadWod` passes the supplied output through the A8 helper to the original DI handler. For each DVD chunk, `DI_ReadDvd` checks the DMA range and sector position. An eligible direct read passes the destination to the D0 helper. Otherwise DIP borrows a 32-byte-aligned sector buffer from the DI allocator, reads into it, copies the requested bytes on success and frees it. Both command helpers synchronise the destination before forwarding. [Route selection][physical] · [Original calls and sector copy][physical-helpers] | The caller must retain its output until handback. Device writes to sector scratch must end before copying or freeing it, including release after an error. The physical destinations and any overlap with either DIP page remain unknown. |

### D. The live DI stack

**D1. Two reservations.** DIPP's startup NOTE names a descending 4,096-byte
stack. The hooked entries and original-handler trampolines use the incoming
caller's stack. WiiBrew's historical Group E entry identifies DI build
`4e04e88ec7250de84a1e788ae69fdad9351330a8` and lists a 32,768-byte
stack with unknown physical address. Its date matches d2x's v5918 hook case.
This is evidence for a nominal base-module allocation. The listed stack address
is word-aligned, four bytes off an eight-byte boundary. The table does not give
the SP passed to a conforming function, the live thread identity, the guard or
the available headroom at the hook. Alignment at entry therefore remains an
open question alongside depth.
[Startup stack][start] · [DI build table][di-table] · [Hook selection][hooks] ·
[Trampolines][trampoline]

**D2. Worst-case margin remains unknown.** Arm's full-descending AAPCS32 stack
is word-aligned throughout and eight-byte aligned at conforming public
interfaces. The source shows register saves and ARM/Thumb interworking. The
reviewed selector allows a same-thread outer-to-inner call, READID → original
hash → A8, and encrypted read → original handler → bounded raw read. Frames,
setter snapshots and synchronous IPC loans can coexist on the live path. The
2,048-byte layer probe is heap allocated. The PC review covered the visible
calling conventions. The remaining original DI prologues and callers, hash,
encrypted-read, initialisation and allocator paths have no published inclusive
stack cost here. A bound needs the actual lower stack limit, already-used
space at entry, alignment and maximum additional depth including all legal
callbacks and any exception frames sharing this stack. One observed
high-water mark would bound only the exercised path. [ABI rules][abi] ·
[Hash and layer probe][hash] · [Hash frame][frames] · [Encrypted-read frame][enc-frame] · [PC review][fit]

### E. Retirement across transitions

| Transition | Supported selector or caller behaviour | Evidence needed before physical memory reuse |
| --- | --- | --- |
| E1. Initialisation and acquisition | First-drive initialisation precedes media admission. A virtual setter records `(WBFS, 3, 0)`, releases FRAG, detaches the prior fd and attempts one close. Failed old close stops selection. A negative root open supplies no fd to close. Failed WFS OPEN on a known fd gets one signed close after synchronous handback. A pending call can hold its controls and frame. [Selection and binding][selector] · [ADR 0007](../docs/decisions/0007-minimal-dip-selector-sizing-link.md#selection-reads-and-ownership) | A fresh instance needs evidence of earlier owners' retirement. A provider might have started work even when no fd was returned. The provider must drain it or isolate it in private storage without publication rights. |
| E2. Close, reset or later setter | Stock USB close can clear UMS state and SD close calls SD shutdown. Neither is a per-request completion receipt. A committed binding survives ordinary bound reset and rejects reselection. Failed admitted acquisition, ambiguous ownership or refused restore latches terminal refusal. Only the permitted title-gated query and ES-gated save remain available during refusal. [Storage close][loop] · [SD close][sd] · [Selector contract](experimental_selector/README.md#admission-exclusion-and-handback) | A successful close, reset, setter, late reply or recycled fd cannot release refusal. Account separately for the IPC reply, final callback return, provider work, device writes and last external reference. |
| E3. Compatible reload and first DI | ES can launch after calling DI save without checking its result. Libogc can launch a new IOS even in the same slot. Freshly identifiable device 3 restores terminal virtual intent. Invalid WBFS device records also trigger refusal. Valid local WBFS requires a successful reopen. Exact local FRAG needs the saved list. Mixed local FRAG with another bit latches local refusal before disc access, preserves the original three words on a permitted complete save, continues FFS setup and refuses again on compatible reload. Missing/short state cannot certify a trusted fresh start. [ES launch][es] · [Reload][reload] · [Config I/O][config] · [ADR 0009](../docs/decisions/0009-ambiguous-local-restoration.md#decision) | Reuse requires the last old CPU callback, IPC writer, provider job and controller transaction to have finished or lost access before the first new write/fetch. Saved intent establishes routing policy only. The public paths expose no all-producer drain. The launcher still owes independent compatible-instance identification and exclusion. |

**Where the source trail ends.** In StarStruck, a synchronous submit waits for a
reply, and the reply path accounts for the IPC message. No corresponding
all-device retirement event appears in the reviewed reload path. Public client
code can identify more borrowers, but establishing last access requires evidence
from the target kernel, each participating service and the controller. The
same distinction applies to a compatible reload after launcher cleanup.
[Comparator submit and reply][reply] · [IOS57 lifecycle study](r0-02-r0-03-ios57-v5918-network-lifecycle.md)

## Next decision on existing target evidence

First investigate existing public physical allocation records, boot traces and
other target observations. Record each source’s origin, original Wii model,
IOS57 v5918 base, installed content identities, layout and boot or reload
interval. Establish which parts of the selected recipe and lifetime each
record actually covers. The XML alone supplies only the prescribed inputs.
This investigation is proposed for a separate task. [Selected recipe][map]

| Evidence in a record | Conclusion it can support |
| --- | --- |
| Installed content identity | Which inputs were present in that instance. Physical placement remains a separate question. |
| Virtual-to-physical translation | Which frame an alias mapped under a given context and permissions at the recorded time. Several aliases can name one frame. |
| Observed access | Which agent fetched, read or wrote particular bytes during capture. Silence leaves unobserved agents and intervals open. |
| Allocation or reservation | Which owner held a claim on which physical extent, during what interval, and whether it could move. A reservation can be idle. |
| Incompatible physical requirements | A verified requirement by another owner for the same physical backing during the proposed DIP lifetime, with incompatible uses, blocks the placement. |

An idle page, a movable allocation, a clean snapshot or an incomplete trace
cannot establish safe placement. A record that accounts for one interval and
layout still leaves other lifetimes and the separate execution, coherence and
stack requirements open.

### Conditional original-layout observation

If those records leave ownership unresolved, a separate review could assess
a passive observer on the original-layout control. The narrow question is
whether another owner requires any part of the high physical page through
DIPP loading and first DI initialisation. MLOAD’s read fall-through rules out
that interface for passive observation. Other mechanisms would need their own
feasibility evidence. [MLOAD dispatch][mwrite]

- **Timing and coverage.** Begin before the relevant allocations or establish
  independently which reservations were already live at capture start. Verify
  first DI initialisation and its return in the identified instance. Account
  for transient ownership, relevant ARM and PPC aliases, cached writes and
  later writeback, and DMA. Identify any trace gaps and the intervals or
  agents they leave unresolved.
- **Observer effects and controls.** Establish whether capture changes
  allocation, scheduling or permissions. The observer and log need
  independently owned storage outside both pages. Recognising the original
  low writable DIP page and a known non-DIP owner tests attribution for those
  controls. Positive controls cannot establish complete coverage.
- **Workload effects.** Even under passive capture, first DI on the control
  calls the original drive initialiser and then attempts to load DIP and FFS
  configuration. After a successful file open, each loader closes the file
  and calls the deletion helper, including after a short read. Actual deletion
  depends on the filesystem operation. A successfully loaded, enabled FFS
  configuration leads to a FAT mount request and a mode-change request. Any
  proposed workload must account for its starting configuration and these
  possible changes. [First DI][init] · [DIP and FFS setup][ffs-setup] · [Configuration I/O][config]
- **Recovery and interpretation.** Execution would require separate review and
  owner authorisation, a fixed timeout and stop conditions, a verified private
  backup and a tested recovery path independent of the test IOS. A verified
  incompatible claim can block the candidate. An observation without such a
  conflict settles at most the owners and interval it actually covers.
  The observer remains unapproved and unrun. R0 stays open and the hardware
  recovery gate stays closed.

[fit]: https://github.com/lloydsmart/wii-netdisc/blob/2d8287091e7061655691d0012b8322dbd742ce56/research/dip-rebalance-sizing-results.md
[map]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302
[selector]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch#L25-L220
[mem2]: https://wiibrew.org/w/index.php?title=Memory_map&oldid=121456
[domains]: https://wiibrew.org/w/index.php?title=IOS/Kernel&oldid=118245#Domains
[kernel]: https://wiibrew.org/w/index.php?title=IOS/Kernel&oldid=118245#Memory_map
[di-table]: https://wiibrew.org/w/index.php?title=/dev/di&oldid=116261#Jun_3_2009_07:49:09
[ios-elf]: https://wiibrew.org/w/index.php?title=ARM_binaries&oldid=118268#Dynamic_Linker
[old-map]: https://github.com/wiidev/d2x-cios/blob/765e3650fbdcde8a63e67446c883b2f785d86429/data/ciosmaps.xml#L291-L347
[old-ffs]: https://github.com/wiidev/d2x-cios/blob/765e3650fbdcde8a63e67446c883b2f785d86429/source/ffs-plugin/link.ld#L5-L14
[gx-frag]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L402-L425
[gx-release]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/frag.c#L270-L293
[ppc]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/gc/ogc/system.h#L140-L145
[reload]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/libogc/ios.c#L361-L403
[launch]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/scheduler/threads.c#L668-L760
[reply]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/messaging/ipc.c#L395-L446
[abi]: https://github.com/ARM-software/abi-aa/blob/c51addc3dc03e73a016a1e4edf25440bcac76431/aapcs32/aapcs32.rst#L1041-L1085
[pages]: selector-footprint-attribution.md#local-result-and-placement-follow-up
[link]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/link.ld#L5-L58
[start]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/start.s#L23-L71
[strip]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/stripios_src/main.cpp#L216-L299
[flag]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/core/iosElf.h#L12-L20
[main]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/main.c#L29-L41
[perms]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/ios.c#L46-L68
[hooks]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/patches.c#L51-L147
[dcwrite]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/tools.h#L42-L45
[init]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L766-L789
[switch]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/scheduler/threads.c#L135-L145
[iov]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/filedesc/calls_inner.c#L377-L438
[alias]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/memory/memory.h#L12-L19
[mload]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L202-L261
[mwrite]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L313-L383
[elf-load]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/elf.c#L81-L150
[gx-reload]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/system/IosLoader.cpp#L227-L236
[scan]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/libs/libruntimeiospatch/runtimeiospatch.c#L112-L150
[cache]: https://github.com/devkitPro/libogc/blob/ef718e2d7df5e5b1750a9e1a67c17350bdd30d3e/tuxedo/cache.c#L8-L30
[armcache]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/memory/memory.c#L123-L178
[wfs]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c#L32-L97
[vector-cache]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/ipc.c#L30-L54
[usb]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L81-L251
[sd]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdhc_server.c#L93-L198
[loop]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L343-L463
[blocks]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/libwbfs/libwbfs.c#L232-L295
[urb]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L516-L655
[qh]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci-mem.c#L40-L67
[dma-map]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/usb_os.c#L69-L109
[sdio]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdio.c#L139-L199
[frag]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/frag.c#L229-L299
[sector]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/frag.c#L142-L228
[ums]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/usbstorage.c#L52-L170
[sd-client]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/sdhc.c#L18-L84
[config]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L50-L193
[isfs]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/isfs.c#L113-L178
[ffs]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ffs-plugin/plugin.c#L932-L980
[ffs-path]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ffs-plugin/plugin.c#L146-L196
[fat]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/fat.c#L59-L145
[frames]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch#L274-L313
[enc-frame]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch#L422-L431
[dispatch]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch#L531-L597
[trampoline]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dip_calls.s#L40-L73
[hash]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L101-L151
[es]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/es-plugin/plugin.c#L457-L480
[ffs-setup]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L167-L219
[fresh]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch#L311-L329
[physical]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dip.c#L140-L189
[physical-helpers]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dip.c#L34-L107
