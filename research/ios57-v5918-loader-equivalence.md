# Stock-to-d2x loader equivalence at DIPP loading

Original Wii · R0-03/05/06 · 2 December 2026

**Retain the stock loader rules as a strengthened conditional model.** The
owner-reported stock record order supports the reference installer prediction.
The bounded private comparison found no recognised overlap or reference between
the translated patch ranges and the loader slice it covered. MLOAD can still
change the execution environment before or during DIPP loading. Package identity,
patch activation, indirect dependencies and effective mappings remain open.
[Stock offline analysis](ios57-v5918-offline-analysis-results.md) ·
[ADR 0013 runtime gate](../docs/decisions/0013-dip-rebalance-sizing.md#runtime-gate)

## Scope and evidence

The investigation starts at Wii NetDisc `develop`
`8e99008e17762b972ed33e34fed674c1b196ba4c`. It uses the original-Wii
IOS57 v5918 d2x-v11-beta3 recipe at `wiidev/d2x-cios` revision
`33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`. The control is unmodified DIPP
with the upstream layout. The candidate substitutes the complete measured
selector at `e4e47eba2468d4fc9657c1122475fa0e4e04b580` with the ADR 0013
rebalance. Both DIPP layouts were verified in the isolated PC measurement.
The package comparison assumes the same recipe and other payloads for both.
[Starting revision][baseline] · [Recipe][recipe] ·
[Measured pair](dip-rebalance-sizing-results.md)

The owner nominated `larsenv/d2x-cios-installer` at
`67b77efdfa1d859ad968b09281642361181ad569` as the reference packaging
implementation for this research. Upstream also documents a ModMii route.
The nomination authorises research comparison only. No generated or installed
manifest was supplied for either layout. The public source review and the
owner-operated private comparison are complete. The latter ran under the
existing amended disclosure and retention agreement. This note uses its
authorised aggregates. [Reference installer][installer] ·
[Upstream packaging options][options] ·
[Stock evidence and disclosure](ios57-v5918-offline-analysis-results.md#evidence-and-disclosure)

## Stock metadata and predicted TMD

**Owner-reported verification.** The stock TMD matched the previously validated
input. Its 19 CIDs matched the XML declaration in array order. Each index equalled
its ordinal. In hex, the CIDs were `18, 16, 02, 03, 19, 05, 06, 1a, 08, 09,
14, 0b, 0c, 0d, 0e, 0f, 10, 1b, 1c`. [Recipe][recipe] ·
[Stock record processing][base-records]

**Source-derived output prediction.** The installer walks stock records by
ordinal and checks the CID at patched positions. It retains all 19 base
contents and preserves their sizes, indices and the TMD boot index. It updates
the hashes of `0x18`, `0x16` and `0x1c` and changes a patched record from
shared (`0x8001`) to ordinary (`0x0001`) if it was shared. For the boot
prediction, assume the input boot index is 18 and selects CID `0x1c`.
The installer assigns the selected cIOS revision if it differs from the
validated base revision and changes the title ID if the destination slot
differs from the base slot. [Base edits][base-records] ·
[Revision assignment][title-revision] · [Module and title updates][add-loop]

The installer parses `tmdmoduleid` from each module entry as the requested
record position. It assigns custom CIDs above the base maximum and derives
each new content index from the current record count. New records are
ordinary and carry the size and hash of the padded payload.
[Position parsing][xml-position] · [Record construction][add-module]

| Module in XML order | CID | XML position request | Predicted index | Predicted ordinal |
| --- | --- | ---: | ---: | ---: |
| MLOAD | `0x1d` | `-1` | 19 | 19 |
| FAT | `0x1e` | `-1` | 20 | 20 |
| EHCI | `0x1f` | `2` | 21 | 2 |
| DIPP | `0x20` | `-1` | 22 | 22 |
| ES plugin | `0x21` | `-1` | 23 | 23 |
| FFSP | `0x22` | `-1` | 24 | 24 |

EHCI replaces the record at ordinal 2 and moves CID `0x02`, with its index 2
and input type, to ordinal 21. The other five additions append. The predicted
submitted array is base ordinals 0–1, EHCI, base ordinals 3–18, MLOAD, FAT,
the displaced record, DIPP, ES plugin, FFSP. This leaves the assumed boot
record in its original position. The generated and installed
TMD, actual payload identities and destination slot remain unverified.
[Recipe][recipe] · [Record insertion][add-module] · [ES submission][submit]

## Startup and patch activation

1. **Before IOS startup.** The recipe directs three active edits to the
   assumed boot CID `0x1c`. In the complete decrypted content the edits are
   `0x28544` (4 bytes, IRQ9 redirect to MLOAD), `0x21424` (1 byte, Korean-key
   check) and `0x29078` (16 bytes, associated key data). These are recipe
   file offsets. The optional Gecko edits are XML comments. CID `0x18` carries
   identification edits and CID `0x16` carries the DI DVD-video command edits.
   [Recipe edits][boot-edits] · [Offset application][patch-bytes] · [IRQ9 entry][irq9]
2. **ES selects and enumerates.** On the reported stock path, the ES NOTE entry
   leads to the flavour check and kernel version read. ES uses the version
   word's slot to select the title TMD, skips the boot content, resolves shared
   and ordinary files and invokes `LaunchRM` (`0x5A`). A reported module-loading
   error stops enumeration. Under the predicted array and ordinal traversal,
   EHCI precedes MLOAD and FAT, followed by the displaced base record and DIPP.
   Under index traversal the displaced record and EHCI would exchange places.
   The verified stock input cannot distinguish those traversal rules because
   its indices and ordinals match. A prior IOS instance's ES hook can redirect
   an incoming reload under its own configured conditions.
   [Stock ES path](ios57-v5918-offline-analysis-results.md#stock-module-loading) ·
   [Reload redirection][reload]
3. **Earlier modules may run before DIPP.** The declared NOTE priorities are
   `0x79` for MLOAD, `0x62` for FAT and `0x48` for the other four. Invocation
   order constrains when each NOTE thread can be created. Scheduling and
   blocking determine when it can execute and activate patches. No barrier to
   completion of earlier module initialisation is established. FAT creates a
   worker, heap, timer and queue before service registration. EHCI sets up
   its heap, timer and controller, including DMA
   descriptors, and can wait for ports before registering USB and SDHC.
   Earlier LOADs and startup can change mapping and resource state. The traced
   paths establish no FAT or EHCI readiness requirement for the DIPP file load.
   [NOTE priorities](separate-ios-service-placement.md#memory-and-execution-contexts) ·
   [FAT startup][fat] · [EHCI startup][ehci] · [Port waits][ports] ·
   [EHCI service registration][ehci-loop]
4. **MLOAD has two patch phases.** If MLOAD runs and reaches the redirected
   software IRQ9, it runs DI, ES, FFS and IOP detection. The recognised IOP
   case installs the ARM SVC handler. Ordinary IOS syscall wrappers use a
   separate encoding. After successful heap, timer and queue setup, MLOAD
   calls `IOS_InitSystem`, which uses `Swi_CallFunc` to invoke the patch runner
   through MLOAD's SVC interface. This pass attempts version-dependent edits
   to base DI's disc-read limit, ES checks including content access, and a base
   FFS permission check. It also attempts to change PPC MEM2 protection.
   The runner invalidates the instruction cache, temporarily broadens ARM
   domain access and restores the saved DACR. The write helpers clean the
   patch writes. Each patcher has its own result, so reaching the runner
   leaves individual success open. Activation can differ between phases and
   patch sites. MLOAD's separate dynamic ELF loader and raw memory operations
   require client requests outside the ordinary `LaunchRM` startup path.
   [Detection][detect] · [Startup][mload] · [IOP SVC write][iop] ·
   [Syscall wrappers][syscalls] · [IOS_InitSystem][ios-init] ·
   [ES edits][es-perms] · [DI limit][di-limit] ·
   [FFS permission][ffs-perm] · [Patch runner][patcher] · [Cache and protection][tools] ·
   [Client requests][mload-client]
5. **DIPP processing and later invocation.** The converter preserves the
   relative order of ordinary LOAD headers and emits PHDR, NOTE and a
   zero-address LOAD where the input has its metadata entry. That describes
   the file layout. StarStruck illustrates a loader that handles the LOADs
   before creating and starting NOTE threads within the call. IOS57 ordering
   is a condition of this model. It assumes `LaunchRM` finishes DIPP's
   ordinary LOAD processing before NOTE processing creates its thread and
   before returning, and that ES waits for that return before invoking the
   next module load. The timing of DIPP's thread execution relative to the
   return remains open. With those ordering conditions and the predicted
   content order, the later ES plugin and FFSP hooks become reachable only
   after DIPP's LOAD processing. Their hooks require their own startup
   threads to run. Once DIPP's thread runs, it calls `IOS_InitSystem` to
   attempt the base-DI hooks through
   MLOAD's SVC interface. [Converter][converter] · [StarStruck loader][star-loader] ·
   [DIPP startup][dip-main] · [IOS_InitSystem][ios-init] ·
   [ES hooks][es-hooks] · [FFSP startup][ffs-main] · [FFSP hooks][ffs-hooks]

## Bounded private patch comparison

**Owner-reported static finding.** Each of the three active boot edit
ranges translated to a single file-backed LOAD location. Of 20 logical runtime
patch ranges, 19 resolved to one candidate location each in the retained ELF.
The DI read-limit range did not resolve there. A separately loaded DI module
is a plausible explanation that the batch did not verify.

The owner compared recognised Ghidra function bodies, selected instruction
slices and references using a bounded two-hop call graph. The review covered
91 nearby recognised functions within a 128-function limit. Across the
translated boot and runtime ranges it recognised no direct overlap,
nearby-function overlap, root cross-reference or nearby-function
cross-reference. The kernel-flavour root was unrecovered in this session.
Its implementation was inspected in the preceding stock analysis.
[Prior stock findings](ios57-v5918-offline-analysis-results.md#stock-module-loading)

Coverage remains incomplete for indirect calls, exception handlers, IPC
dependencies, dynamic aliases, incorrectly recognised function boundaries
and actual execution order. The logical write ranges leave cache-line
accesses and writeback effects open. The source demonstrates a changed IRQ9
target and a conditional SVC-handler replacement. Their activation timing and
indirect effects remain open. [IRQ9 entry][irq9] · [SVC dispatcher][svc] ·
[Cache operations][tools]

## Behavioural equivalence at DIPP

The model assumes the intended title and DIPP payload are reached by ordinary
IOS `LaunchRM`, with the relevant stock operations and dependencies preserved.
The mapping and clear rules apply to a valid nonzero-VMA LOAD on the reported
success path. [Stock mapping and clear](ios57-v5918-offline-analysis-results.md#mapping-and-explicit-zero-fill)

| Behaviour | Conclusion | Evidence and remaining condition |
| --- | --- | --- |
| Active-slot selection | Unresolved | ES derives the slot from the version word. The actual launch target, installed title and version word are unverified. [Stock ES path](ios57-v5918-offline-analysis-results.md#stock-module-loading) · [Reload redirection][reload] |
| Content enumeration | Conditional | The stock order and reference installer predict an ordinary DIPP record. Boot exclusion depends on the assumed boot index and ES behaviour. The emitted array, traversal on differing ordinals and indices, path resolution and earlier load success still matter. [Record insertion][add-module] · [Stock ES path](ios57-v5918-offline-analysis-results.md#stock-module-loading) |
| Kernel dispatch | Unresolved | The IRQ9 redirect and conditional ARM SVC replacement alter the execution environment. Complete `0x5A` exception and indirect dependency coverage is open. [IOP SVC write][iop] · [Syscall wrappers][syscalls] |
| Physical and virtual mapping inputs | Conditional | Conversion preserves ordinary `p_paddr` and `p_vaddr`. The installed payload and reached consumer must agree with the measured headers. [Converter][converter] · [Measured pair](dip-rebalance-sizing-results.md#independent-review) |
| Mapping length | Conditional | The converter preserves `p_memsz`. The reported stock calculation rounds the request to 4 KiB. Prior mappings and allocator state can affect the result. [Converter][converter] · [Stock calculation](ios57-v5918-offline-analysis-results.md#mapping-and-explicit-zero-fill) |
| File-backed read | Unresolved | The stock success path reads exactly `p_filesz` at `p_vaddr`. Reachability of patched ES/FFS access checks and any effect on file service or errors remain open. [ES edits][es-perms] · [FFS permission][ffs-perm] |
| Explicit zero-fill | Conditional | After the same exact read, the stock fill ends at `p_vaddr + p_memsz`. The bounded comparison supplies no recognised overlap with the examined slice. [Stock clear](ios57-v5918-offline-analysis-results.md#mapping-and-explicit-zero-fill) |
| Final mapping attributes | Unresolved | The converter supplies IOS flag bits. Target permission and domain decoding, remap success and effective rights remain open. [Converter][converter] · [Stock mapping](ios57-v5918-offline-analysis-results.md#mapping-and-explicit-zero-fill) |
| Secondary mapping | Conditional | The bit-31-set alias request follows if the stock helper is retained. Its small-page path requires a vacant alias entry. Earlier LOADs or aliases can change that state. [Stock alias rule](ios57-v5918-offline-analysis-results.md#mapping-and-explicit-zero-fill) |
| Mapping errors | Unresolved | Some stock mapping failures can be reported without immediate abort. ES stops on a returned load error. MLOAD changes SVC and text handling when active. Control flow, status propagation and diagnostic delivery remain separate questions. [Stock mapping errors](ios57-v5918-offline-analysis-results.md#mapping-and-explicit-zero-fill) · [MLOAD text handling][debug] |
| Module startup | Conditional | Both layouts preserve the NOTE structure, with a relocated 4,096-byte startup stack in the candidate. LOAD-to-NOTE and return ordering are model conditions. Scheduling, writable backing and MLOAD readiness for DIPP's own patching remain open. [DIPP NOTE][dip-note] · [DIPP startup][dip-main] |

## Placement implications and next decision

**Conditional page calculation.** The original control's writable LOAD ends at
`0x1383e480` and its rounded request ends at `0x1383f000` exclusive. Its own
LOADs neither request nor explicitly clear the disputed high page. On the
low page `[0x13802000, 0x13803000)`, the control starts its writable LOAD.
The candidate changes that page to executable, with 740 bytes in the
declared text extent and 3,356 more bytes in the rounded request.
[Control ELF](d2x-build-baseline.md#original-dip-elf-footprint) ·
[Placement and page extents](ios57-v5918-dip-runtime-placement.md#a-physical-backing-and-ownership)

For the candidate high page `[0x1383f000, 0x13840000)`, the request covers
all 4,096 bytes. The first 1,216 bytes lie in the writable LOAD and startup
stack BSS and are covered by the explicit clear on the exact-read path.
The trailing 2,880 bytes lie beyond the declared LOAD and that clear. Table
initialisation, cache writebacks, aliases and other agents can cause accesses
outside the explicit clear. Effective mapping remains unverified. Physical
backing and ownership remain unresolved across all 4,096 bytes of the high
page. Alias compatibility, normal low-page fetch, coherency, live base-DI
stack margin and retirement of outstanding accesses remain open.
[Measured fit](dip-rebalance-sizing-results.md#independent-review) ·
[Stock high-page inference](ios57-v5918-offline-analysis-results.md#consequences-for-the-measured-dipp-layout) ·
[ADR 0013 runtime gate](../docs/decisions/0013-dip-rebalance-sizing.md#runtime-gate)

**Recommended next decision.** Defer generated-package and installed-manifest
verification to a separately authorised packaging milestone. Propose that
the owner suspend the placement candidate until a credible route can
establish physical ownership and validate effective mappings and the other
runtime requirements on the identified target. The suspension decision is
pending. Continue independent R0 investigations. Further
general firmware reverse engineering is outside the completed comparison's
authorisation. ADR 0013 retains **successful static fit**. Runtime adoption
remains unauthorised, R0 remains open and the hardware recovery gate remains
closed. [Observer evidence requirements](ios57-v5918-observer-feasibility.md#what-would-establish-an-owners-claim) ·
[Feasibility plan](feasibility-plan.md#milestone-r0-source-level-feasibility)

[baseline]: https://github.com/lloydsmart/wii-netdisc/commit/8e99008e17762b972ed33e34fed674c1b196ba4c
[recipe]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302
[installer]: https://github.com/larsenv/d2x-cios-installer/tree/67b77efdfa1d859ad968b09281642361181ad569
[options]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ReadMe.txt#L28-L56
[base-records]: https://github.com/larsenv/d2x-cios-installer/blob/67b77efdfa1d859ad968b09281642361181ad569/sources/patchmii.c#L118-L203
[title-revision]: https://github.com/larsenv/d2x-cios-installer/blob/67b77efdfa1d859ad968b09281642361181ad569/sources/patchmii.c#L102-L109
[add-loop]: https://github.com/larsenv/d2x-cios-installer/blob/67b77efdfa1d859ad968b09281642361181ad569/sources/patchmii.c#L246-L303
[xml-position]: https://github.com/larsenv/d2x-cios-installer/blob/67b77efdfa1d859ad968b09281642361181ad569/sources/libios.c#L292-L300
[add-module]: https://github.com/larsenv/d2x-cios-installer/blob/67b77efdfa1d859ad968b09281642361181ad569/sources/libios.c#L358-L381
[submit]: https://github.com/larsenv/d2x-cios-installer/blob/67b77efdfa1d859ad968b09281642361181ad569/sources/title.c#L164-L190
[boot-edits]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L295
[patch-bytes]: https://github.com/larsenv/d2x-cios-installer/blob/67b77efdfa1d859ad968b09281642361181ad569/sources/libutils.c#L35-L41
[irq9]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/start.s#L35-L78
[reload]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/es-plugin/plugin.c#L455-L479
[fat]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/fat-module/main.c#L354-L414
[ehci]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/main.c#L34-L62
[ports]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L1025-L1040
[ehci-loop]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L312-L400
[detect]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/detect.c#L50-L248
[mload]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L202-L307
[iop]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/patches.c#L347-L375
[syscalls]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/syscalls.s#L26-L105
[es-perms]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/patches.c#L46-L84
[di-limit]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/patches.c#L110-L117
[ffs-perm]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/patches.c#L306-L344
[patcher]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/ios.c#L46-L68
[ios-init]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/ios.c#L108-L125
[tools]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/tools.s#L31-L78
[mload-client]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L95-L155
[converter]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/stripios_src/main.cpp#L208-L299
[star-loader]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/scheduler/threads.c#L668-L775
[dip-main]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/main.c#L29-L41
[dip-note]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/start.s#L20-L71
[es-hooks]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/es-plugin/patches.c#L47-L68
[ffs-main]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ffs-plugin/main.c#L30-L47
[ffs-hooks]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ffs-plugin/patches.c#L86-L221
[svc]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/swi.c#L68-L145
[debug]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/debug.c#L77-L129
