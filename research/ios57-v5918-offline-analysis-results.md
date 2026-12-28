# IOS57 v5918 offline analysis results

Original Wii · R0-03/05/06 · 2 December 2026

The owner traced how stock IOS57 v5918 loads a module. On the inspected
success path, the kernel requests a page-rounded mapping and explicitly
clears only the tail between the ELF file and memory extents. Applied to the
measured rebalanced DIPP, that rule puts 1,216 bytes of the high page inside
the clear and 2,880 bytes outside it. Applicability to the selected d2x loader
and physical ownership of all 4,096 bytes remain open.
[ADR 0013 measurement](dip-rebalance-sizing-results.md) · [Placement ledger](ios57-v5918-dip-runtime-placement.md#a-physical-backing-and-ownership)

## Evidence and disclosure

The stock findings below are **owner-reported private static analysis**.
Instruction corroboration describes checks within that analysis. This report
uses the authorised aggregates without independent inspection of the private
evidence. The d2x claims cite public source checked at an immutable revision.
The experimentally verified result is the earlier isolated-PC link and its
independent static-fit review. No diagnostic or loading experiment ran on
hardware for this study. The earlier notes record the evidence available on
1 December. [Kernel diagnostics and proposed contract](ios57-v5918-kernel-diagnostics.md) ·
[High-page evidence](ios57-v5918-high-page-evidence.md) · [Observer feasibility](ios57-v5918-observer-feasibility.md)

The owner obtained stock IOS57 v5918 from Nintendo's update service with
NUSGet 1.5.3. The signed title metadata (TMD) matched the expected title,
revision, content count and published stock TMD SHA-1. The owner resolved
the boot index to its content record, checked the length and SHA-1 of the
complete readable boot content, verified SHA-256 after transfer, then checked
the bounds of the ELFLOADER extraction and the inner ELF program headers.
Independent authentication of the Nintendo signature chain remains outstanding.
[Published TMD comparison method](ios57-v5918-kernel-diagnostics.md#proposed-first-private-task)

The owner used release-checksum-verified Ghidra 12.2, OpenJDK 25.0.5.1, GNU
ARM binutils 2.42 and local Python standard-library scripts in a private WSL
Linux workspace with network namespace isolation for local analysis processes.
Synthetic ARM/Thumb ELFs verified instruction widths, byte order and the
representation of initialised data and uninitialised memory. All 13 target
LOAD segments passed virtual coverage, file-backed byte and memory-tail
checks. Ghidra represented four segments declared read/write as read-only.
Effective target permissions require evidence from the target mapping path.

The owner approved the bounded local analysis contract and amended it on
2 December 2026 to permit remote AI assistants to examine selected pseudocode
and instruction excerpts. Whole-firmware uploads, unrestricted access to
private directories and publication of proprietary code remain prohibited.
Local retention runs through 31 December 2026 unless extended. Remote-service
retention falls outside that agreement. The owner authorised only the
aggregate findings for documentation.

## Kernel diagnostics

**Owner-reported static finding.** The syscall table, exception-handler
dispatch, index decoding and range check identify syscall `0x4B`. Its entry
tests seven low-order bits independently and calls each selected routine
directly. The owner identified six reporting paths and a seventh traversal
whose purpose remains open.

| Flag | Behaviour on the inspected stock path |
| --- | --- |
| `0x01` | Reports thread state, priority, process identity, saved registers, processor status and syscall-stack usage. |
| `0x02` | Reports message queue identity, owner, capacity, occupancy and queue pointers. |
| `0x04` | Reports timer value, interval, associated queue, message and owner. |
| `0x08` | Reports registered resource identity, name, owner and queue information. |
| `0x10` | Reports the heap descriptor, base, size, owner and linked free-list entries. |
| `0x20` | Traverses seven records and calls a lookup helper. The owner identified no diagnostic output on this path. Other effects and its full semantics remain unresolved. |
| `0x40` | Reports page-table regions and entries from the main and lockdown translation lookaside buffers (TLBs), including translations and associated attributes. |

The shared formatter buffers text into short string writes. Its final
operation is the ARM semihosting `SYS_WRITE0` request through SVC `0xAB`.
The inspected stock SVC vector leads to an immediate exception return. The
owner established no active stock text receiver. An external debugger could
intercept the request, and a modified handler could route it elsewhere.
Caller restrictions, the relationship to the idle-loop request and a working
retail capture path remain unresolved.

Invoking the diagnostic changes machine state. The entry masks IRQ and FIQ,
changes the Domain Access Control Register (DACR), runs the selected routines,
reinstates the process-associated domain configuration and restores the saved
interrupt masks. Other hardware agents can still progress. A heap descriptor
could identify an idle reservation, but its base needs independent physical
translation and its free list gives no complete allocation history. TLB
entries describe cached translations and leave gaps in both page-table and
ownership coverage. The live base-DI caller uses a different stack, so its
remaining margin cannot be inferred from the reported syscall-stack usage.

## Stock module loading

**Owner-reported static finding.** From the stock ES NOTE entry, an
ARM-to-Thumb startup branch leads to the loader for subsequent modules.
ES queries kernel flavour and current IOS version. After successful pointer
checks the kernel flavour call writes 3, which satisfies the ES modular-loading
condition (greater than 2). In the authorised ES process context, the version
syscall reads the IOS version word. ES extracts its slot field to construct
the IOS title path.

ES reads the active title's TMD and iterates its declared content records.
It skips the boot content, resolves the shared or ordinary content path and
calls `LaunchRM` (syscall `0x5A`) for each non-boot content reached. ES stops
enumerating on a reported module-loading error. The owner corroborated the
syscall wrappers and ARM/Thumb interworking by independent instruction
decoding. At the verified kernel entry for `LaunchRM`, the owner temporarily
corrected an erroneous Ghidra function boundary without saving the change to
the original project.

### Mapping and explicit zero-fill

For an ordinary LOAD with nonzero virtual address, the inspected path takes
the physical and virtual mapping inputs from the ELF program header. Let
`V = p_vaddr`. For valid, non-overflowing extents with `p_filesz <= p_memsz`,
the owner reports the following bounds. Instruction checks corroborated both
the rounding calculation and the explicit fill.

| Loader operation | Extent on the successful path |
| --- | --- |
| Initial mapping | Requests `p_memsz` rounded up to a multiple of 4 KiB, with attributes selected for loading. |
| File read | Reads the file-backed bytes into `[V, V + p_filesz)`. |
| Explicit zero-fill | After an exact-length read, clears `[V + p_filesz, V + p_memsz)`. The exclusive end comes from the declared memory size. |

The fill uses bounded byte and aligned bulk operations. Its byte-oriented
path can use aligned word read-modify-write operations that preserve
neighbouring values. The measured DIPP writable LOAD ends on both a word
and a 16-byte boundary. The loader applies final mapping attributes and
requests a secondary mapping at a virtual address with bit 31 set. NOTE
processing creates module threads. Some mapping errors can be reported while
loading continues, so later processing alone cannot establish mapping success.

The mapping helpers support 1 MiB sections and 4 KiB small pages. The primary
small-page path can replace existing entries and change the first-level domain
descriptor. The secondary small-page path requires a vacant target page entry
in the relevant table. That finding is specific to small pages. The separate
page-table allocator uses a bump pointer and upper bound, supports 16 KiB,
4 KiB and 1 KiB allocations, and clears new table storage. The physical owner
of its arena and any overlap with either disputed page remain unknown.

Mapping maintenance masks interrupts and calls range-based or broader
maintenance operations. The small-page path requests maintenance over 4 KiB
of **table storage**, including when the newly allocated coarse table occupies
1 KiB. The downstream system-helper effects, cache writebacks and resulting
coherency remain only partly understood.

## Consequences for the measured DIPP layout

**Conditional inference from the stock rule and the published PC measurement.**
For the rebalanced high page `[0x1383f000, 0x13840000)`, the mapping request
covers the entire page. The first 1,216 bytes belong to the declared writable
LOAD and the startup stack in BSS, so the explicit clear includes them. The
remaining 2,880 bytes lie beyond the LOAD's declared end and outside that clear. Table
initialisation, cache writebacks, other agents, aliases and reservations can
affect the placement independently. The fill bound supplies no physical owner
or lifetime for either part of the page.
[Measured layout](dip-rebalance-sizing-results.md#independent-review) · [Published stack and page extents](ios57-v5918-dip-runtime-placement.md#a-physical-backing-and-ownership)

Physical backing and ownership remain unresolved across the whole high page.
Other open requirements include effective writable backing during startup,
ordinary low-page instruction fetch after base-DI permissions are restored,
coherent aliases, live base-DI caller-stack margin and retirement of callbacks,
IPC loans, DMA and stale writes before reuse. ADR 0013's verdict remains
**successful static fit**. [Runtime gate](../docs/decisions/0013-dip-rebalance-sizing.md#runtime-gate)

## Applicability to d2x and next decision

**Source-verified, 2 December 2026.** The pinned original-Wii 57/5918 recipe
declares 25 contents, including MLOAD, FAT, EHCI, DIPP, ES and FFSP, and
specifies edits to base contents. The d2x version detectors identify the
applicable ES and IOP source cases as `0x4B8E90EE` and `0x4B8E3D46`,
respectively. [57/5918 recipe][recipe] · [Detect_EsModule][es-version] · [Detect_IopModule][iop-version]

MLOAD initialisation calls patchers for the running kernel and ES. Its ES
patch inventory names checks and content operations. The ES plugin hooks
OPEN and IOCTLV. [MLOAD initialisation][init] · [MLOAD ES patch sites][mload-es] ·
[ES plugin hooks][es-hooks] · [Version-specific ES hooks][es-sites]

MLOAD's IOP patch replaces the SVC handler. MLOAD defaults to disabled
text output, supports an optional Gecko handler and excludes the memory
buffer in this configuration. Whether a diagnostic has a receiver under
d2x therefore depends on the active handler and mode. [Patch_IopModule][iop-patch] ·
[Default mode][default-mode] · [Mode at startup][startup-mode] · [Debug_SetMode][logger] · [Buffer guard][buffer]

**Hypothesis.** The TMD-driven stock loader is a strong candidate for how the
selected recipe reaches DIPP. The owner's comparison places the boot content
among the recipe's modified entries and identifies no direct patch to the
discovered ES enumeration routine in the inventory examined. Independently
matching public patch sites to that private routine requires
separately authorised review. Indirect effects after MLOAD starts, installed
content identities and ordering, mapping success and runtime state still limit
the inference.

**Proposed decision.** Decide whether to authorise a bounded, read-only review
of equivalence for DIPP loading on this one recipe. Ask whether the relevant
ES enumeration, `LaunchRM` path and fill bounds still apply when DIPP is
reached, accounting for boot edits and which MLOAD and ES patches could
already be active. Record the assumptions about installed contents and order,
any specific divergence, or the first dependency that prevents a conclusion.
Independent verification of input and import checks, diagnostic dispatch and
sink, loader control flow, mapping helpers and fill bounds would require a
reviewer separately authorised to inspect the corresponding private evidence.
Even a supported equivalence finding would leave physical ownership and
retirement open. Runtime adoption remains unauthorised. R0 remains open.
The hardware recovery gate remains closed.

[recipe]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302
[es-version]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/detect.c#L95-L119
[iop-version]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/detect.c#L232-L248
[mload-es]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/patches.c#L183-L204
[es-hooks]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/es-plugin/patches.c#L47-L68
[es-sites]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/es-plugin/patches.c#L101-L113
[init]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L210-L262
[iop-patch]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/patches.c#L347-L368
[default-mode]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L42-L44
[startup-mode]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L282-L295
[logger]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/debug.c#L77-L129
[buffer]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/debug.h#L29-L40
