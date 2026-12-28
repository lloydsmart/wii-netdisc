# Can IOS57 v5918 kernel diagnostics resolve DIP placement?

**R0-03/05/06 · Original Wii · 1 December 2026.** The smallest credible next
step is for the owner to describe an existing, authorised copy of the stock
IOS57 v5918 title metadata and its boot content. Those two inputs could settle
what the kernel diagnostic can report and how the loader treats the end of a
module. No reviewed public source connects the diagnostic to a captured
physical reservation on this revision. If the inputs or rights cannot be
identified, suspend this placement candidate. The separate search for an
existing base-DI heap record is already suspended.
[High-page evidence](ios57-v5918-high-page-evidence.md) ·
[Observer criteria](ios57-v5918-observer-feasibility.md#smallest-useful-test-and-next-decision)

**Experimentally verified on PC.** The rebalance fits. Its text extends 740
bytes into the low page formerly used for writable data. Its writable LOAD
extends 1,216 bytes into the high page, leaving 2,880 bytes between its end
and the page boundary. Whether the loader maps, reserves or writes those
last 2,880 bytes matters even before first DI. The reference installation is
the 25-content d2x-v11-beta3 recipe with original-layout DIPP. A result about
the stock kernel applies to that control only if the relevant installed
contents, patches and calling context agree.
[Static fit](dip-rebalance-sizing-results.md) · [Page extents](ios57-v5918-dip-runtime-placement.md#a-physical-backing-and-ownership) · [57/5918 recipe][recipe]

## What the public diagnostic sources establish

Public documentation and upstream source were inspected on 1 December 2026.
The following findings are **source-verified** for the named table, field
notes or implementation. Target behaviour remains a **hypothesis** wherever
the source lacks a v5918 witness.

| Question | Evidence and limit |
| --- | --- |
| D1. Who can call it? | WiiBrew lists `void kernel_debug_print(u32 flags)` at `0x4B` in the Starlet undefined-instruction syscall table. Its naming convention marks this name as inferred. Numbers can vary by IOS. The entry specifies neither a PID/UID check nor a return payload. The caller would be executing IOS code. No PPC IPC endpoint or permission for a normal DI caller is identified. The community signature file repeats the label. Neither source identifies the v5918 dispatch target. [Syscall table][sys] · [Wii signatures, entry 0x4B][signatures] |
| D2. What triggers the idle path? | In the emudocs account, the initialisation thread has started services and dropped to priority zero. When scheduled, it polls a request word, passes a nonzero value to `print_debug_state` and clears the word. The author ties the word and printer to IOS80 v6944, IOS70 v6687 and IOS35 v3608. IOS57 appears in a grouped **loop** comparison. Who sets the word on v5918, and whether the syscall prints directly, queues a request or shares only a formatter, remain open. [Thread waits and build tables][idle] |
| D3. What do the flags select? | The syscall table says the flags select diagnostic information. It supplies no bit definitions, field list or address units. WiiBrew describes heap cells, heap descriptors, thread state, a syscall stack and translated regions. Its default region example is IOS9 v778. A structure used by the kernel, or named in a debugging function, does not establish that any flag emits it. Heap owner and extent, physical versus virtual addresses, mappings, stack reservation versus current SP, and allocation history all remain unknown for v5918. [Syscall table][sys] · [Kernel structures][kernel] |
| D4. Where could the text go? | WiiBrew separately describes a production IOS semihosting string write and an SVC handler that simply returns. Arm describes the host debugger or emulator agent that services such a write. A path ending there could be silent on a standalone console. No reviewed source traces v5918's diagnostic to that write, a retained log or a working retail receiver. In the open StarStruck kernel, slot `0x4B` is empty, although `HandleSyscall` explicitly routes the semihosting text operation to Gecko. This illustrates the independence of producer and sink. [IOS SVC description][sys] · [Arm semihosting][semihost] · [StarStruck table][star-table] · [StarStruck text handler][star-text] |

**The selected d2x source contains a conditional capture path.** The 57/5918
recipe leaves its proposed direct Gecko redirection in XML comments. Separately,
MLOAD initialisation selects `DEBUG_NONE`. Its header defines `NO_DEBUG_BUFFER`,
excluding the buffer implementation. Its optional Gecko handler accepts the
semihosting text operation and sends that string through the device. These
are MLOAD output modes, distinct from the kernel's diagnostic flags. This path
would require MLOAD to have initialised, a selected handler, an actual text
write reaching it and a device and host receiving it. The libogc USB debugger
is a PPC stub. Dolphin's high-level IOS emulation can log its model's events
but cannot capture the original kernel. None supplies a stock pre-load capture.
MLOAD's raw read still falls through into a write and remains disqualified
as a passive reader.
[Recipe, commented redirect][redirect] · [MLOAD default][mload-mode] · [Initialisation][mload-init] ·
[Buffer build guard][buffer] · [Text handler and mode selection][logger] · [Prior capture assessment](ios57-v5918-observer-feasibility.md#mechanisms-and-their-limits)

**Earliest evidence and interference.** A direct call could observe state only
after the handler, an eligible caller and a sink are available. The earliest
documented idle observation is the first scheduled poll with a pending request
after service startup. Neither is ordered against DIPP loading or first DI
return on v5918. Clearing the request changes state. Table traversal, formatting,
transport or debugger stops could consume stack, delay service threads or allow
DMA to progress during sampling. Atomicity, lost requests, output truncation
and observer storage would need accounting. A snapshot could establish one
incompatible owner if it names the reservation, resolves its physical extent
and establishes its lifetime across DIP use. An empty listing cannot clear
either page or reconstruct an allocation freed before the poll.
[Idle consumer][idle] · [Criteria for an owner's claim](ios57-v5918-observer-feasibility.md#what-would-establish-an-owners-claim)

## Can current tools read the relevant code?

**Processor and file format.** The Starlet is an ARM926EJ-S. Ghidra 12.2,
the upstream release checked, includes an ELF loader and the big-endian
32-bit ARM/Thumb v5T language. Its Linux release requires a 64-bit JDK 25.
IOS modules are described as stripped big-endian ELFs. The kernel boot
content has an ELFLOADER wrapper with a stub and a bounded inner ELF. Preserve
the file offsets of both. The IOS NOTE describes process entry, priority
and startup stack. LOAD virtual and physical addresses, file and memory sizes,
and flags describe the requested image. Effective mappings depend on the
loader that consumes them.
[Starlet][starlet] · [IOS ARM binaries][format] · [12.2 release][release] · [Requirements][jdk] · [ElfLoader][elfloader] · [ARM language][arm]

**Syscall identification.** Ghidra's ordinary ARM decoding can leave an IOS
syscall undefined. The Java script by rw and GaryOderNichts labels recognised
instructions at existing symbols from a signature file. Its five-argument
`ApplyFunctionSignatureCmd` call ends in two booleans. The 12.2 five-argument
constructor requires a rename option as its last argument. The published
script is source-incompatible as written. Pokechu22's SLEIGH definition adds
an IOS syscall operation and includes Ghidra's ARM definitions. Its 12.2
compatibility is untested here. Core ELF import, manual ARM/Thumb context
checks and comparison with the kernel's dispatch table provide a route
independent of both add-ons.
[Wii tool notes][wii-ghidra] · [Script][script] · [12.2 constructors][api] · [Starlet definition][sleigh]

**Types, function names and licences.** DacoTaco's upload histories identify
an IOS type archive updated in May 2026 and a kernel Function ID database
updated in March 2021. They suggest field layouts or candidate functions.
Their descriptions do not establish 12.2 import compatibility or v5918
coverage. A match would need checking against target field accesses and
callers. Ghidra core uses Apache-2.0. The cited script, processor gist and
archive descriptions supply no clear licence grant for reuse of those
materials. The proposed first task uses core Ghidra alone.
[Type archive description][types] · [Function IDs description][fid] · [Ghidra licence][licence] · [Script source][script] · [Processor source][sleigh]

## Proposed first private task

**Availability decision first.** Ask only for the custodian's description of
the source, revision, available files, right to supply and analyse them, and
who may see the result. No upload is needed. An existing lawfully held export
from the owner's own original Wii, or an already authorised readable backup of
that console, could supply the two items below. BootMii documents how an owner
can back up NAND. If a new console export or processing an encrypted backup
would be necessary, that is a separate acquisition decision for the owner.
Ownership alone does not settle rights to copy, decompile, delegate access or
disclose findings. Confirm the applicable jurisdiction and basis for the
specific acts. For example, UK law treats necessary backup, decompilation for
interoperability and observation during entitled use under different conditions.
[BootMii's backup description][backup] · [UK CDPA ss. 50A][law-a], [50B][law-b] and [50BA][law-ba]

1. **Obtain explicit owner authorisation before any private access or preparation.**
   Use the custodian's description to identify the exact signed stock TMD and
   matching readable boot content. Name each analyst and reviewer. Specify the
   permitted preparation and inspection operations, including derivation of the
   bounded inner ELF, and the approved versions of all preparation tools.
   Record the Ghidra release digest, JDK build and analysis settings. Agree the
   local offline workspace, access restrictions, retention period, cleanup
   arrangements and permitted owner-reviewed aggregate disclosure. A new
   firmware export, processing an encrypted backup, tool provisioning or access
   for an additional reviewer each requires explicit scope. ADR 0013 access
   covers its own measurement scratch.
   [Ghidra release and checksum][release] · [ADR 0013 disclosure boundary](../docs/decisions/0013-dip-rebalance-sizing.md#accepted-access-and-disclosure)
2. **Verify the authorised inputs in the offline workspace.** Use a private
   Linux directory (0700) outside all checkouts, with private outputs, temporary
   files and logs. Disable network, cloud analysis, sync and automatic uploads.
   Check ELF extents and ARM/Thumb interpretation on a public or synthetic
   input first. Stop if instruction mode or file-backed and memory-only
   extents cannot be distinguished.

   Preserve each complete received artifact read-only and record its byte length,
   SHA-256, custodian and provenance before deriving any views. For original
   Wii title `00000001-00000039`, version 5918, expect a standalone signed
   RSA-2048 Wii TMD. From its signature-type field at offset zero, the TMD
   occupies `[0, 0x1E4 + 0x24 × N)`, where `N` is its declared content count.
   This covers the signature, header and all `N` content records. Check the
   platform, title, version and bounds. If the authorised artifact includes
   container framing or trailing material such as certificates, record the
   TMD's offset and length within it and separately account for the extent
   and identity of those other bytes. [TMD fields][tmd] · [Record parsing][tmd-load]

   The published stock SHA-1 is `3c5bcf9164a03b36b00841ea32538131bb47ede6`.
   The publisher hashed the return value of libWiiPy 0.5.2's `download_tmd`.
   It parses the response and returns `TMD.dump()`. Compare the published
   SHA-1 with the same **offline reserialisation** of the bounded signed TMD.
   The serializer writes its own zero padding and ends immediately after the
   declared content records. Keep the received artifact's SHA-256 as its
   separate identity. Stop on a digest mismatch, truncation or unexplained
   byte differences pending identity resolution. Record retail signature-chain
   verification separately, including its trust basis or an unverified status.
   A digest match alone cannot authenticate the chain.
   [Published hash and method][tmd-hash] · [Return value][nus-tmd] · [Serialised fields and padding][tmd-dump]

   Resolve the TMD boot **index** to its content record. Check the content ID
   and verify the full readable boot content's size and SHA-1, including the
   wrapper and stub, before deriving the inner ELF. Stop on mismatch, missing
   wrapper or ambiguous bounds. Record the derived view's offset, extent,
   SHA-256 and derivation history. If the kernel refers out to original DI or
   another loader component, further analysis requires a named TMD record and
   an explicit extension of scope. [TMD fields][tmd] · [Wrapper][format]
3. **Answer two questions from the original kernel.** For D1–D4, identify
   the dispatch target, caller restrictions, request producers and consumer,
   flag cases, fields and units emitted, output sink, default enablement,
   first reachable phase, state changes and synchronisation. Record a stub or
   discarded output as a result when the reachable path establishes it. For
   module loading, identify which code consumes the module LOAD and NOTE.
   Distinguish initial boot copying from later module loading. Follow the
   physical backing choice, mapping granularity, file copy, zero-fill bounds
   and final access/domain selection on the relevant success path. Apply the
   rule to the published 1,216-byte high-page tail. Report separately the
   bytes mapped, reserved and actually cleared, and any dependence on prior
   mappings or runtime inputs. A rule found only in the boot stub cannot
   settle what happens to DIPP.
4. **Accept a bounded result.** Keep a private claim ledger with input and
   tool identities, file-relative references, checked branches, assumptions
   and alternative interpretations. Each question receives a supported rule
   with its conditions, a demonstrated absence on that path, or an explicit
   unknown naming the missing dependency. Check each decisive claim against
   the actual instructions and ELF extents independently of decompiler output
   or database names. Stop at the first out-of-scope dependency for that claim.
   The task ends with those two answers or their limits.
5. **Review and dispose.** At the agreed retention deadline, carry out the
   approved cleanup of working copies, caches and backups unless the owner
   authorises a dated extension. Preserve the owner's original.
   Only the owner and individually authorised reviewers or
   analysts may inspect the scratch. Keep firmware, keys, NAND/WADs, manifests
   from the owner's console, disassembly, pseudocode, strings, addresses,
   Ghidra databases, screenshots and logs outside Git, CI artifacts and public
   reports. The analyst needs neither keys nor a whole NAND backup. The owner
   may approve a short aggregate giving the public target/tool versions,
   field classes, output availability, mapping and zero-fill rule, implications
   for the two published page extents, and remaining uncertainty.

## What could change the placement decision?

| Property | Potential static result | Evidence still needed |
| --- | --- | --- |
| Fixed reservations and DI heap | An unconditional, physically resolved reservation with an incompatible lifetime could rule out a page. Allocator code could show how backing is chosen or that DI supplies a virtual arena. DI-specific conclusions may need the matched DI content in a later task. | A conditional or movable grant requires the chosen backing, owner and lifetime in the same instance. An arena pointer or a free cell alone cannot establish these. The existing heap-record investigation stays suspended. |
| Mapping and domains | Kernel code and known inputs could determine rounding, zero-fill, initial and final permissions and how domains change with the running process. A deterministic incompatible rule could reject the layout. | Establish effective low-page fetch in normal base DI, high-page writes during loading and startup, and coherent aliases under the installed control. State-dependent choices require an independent witness. |
| Original DI calls and stacks | With matched DI code, direct call paths, frame costs and a closed, bounded call graph might give a conditional stack bound. The startup NOTE describes a different stack from the base-DI caller's. | Resolve indirect calls, prior occupancy, nesting, callbacks and exception context before claiming worst-case margin. A measured high-water mark covers its exercised workload. |
| Callbacks, IPC and DMA | A later, separately scoped review of all relevant producers could establish ordering guarantees, including what a reply or close promises on errors. | Determine whether the last callback, IPC reference, cache writeback and controller access have retired before reuse. A kernel reply or a quiet diagnostic snapshot cannot certify device completion. |

[Runtime placement claim ledger](ios57-v5918-dip-runtime-placement.md#claim-ledger)

Prefer **private offline analysis** if the owner identifies the two inputs and
approves the contract. It can yield a target-specific rule without disturbing
allocation or scheduling. **Existing diagnostics** merit a capture proposal only
if the audit identifies a reachable producer, sufficient fields, a working
sink and a relevant interval. **Controlled instrumentation** needs a concrete
producer, independent evidence on the original-layout control and a way to
account for its own placement and timing. No such experiment is ready.
**Suspend the candidate** if provenance fails or the decisive rule depends on
unobtainable runtime state. A partial static result can narrow a later question
without authorising execution. ADR 0013's static fit stands. Runtime adoption
remains unauthorised, R0 is open and the hardware recovery gate is closed.
[Observer controls](ios57-v5918-observer-feasibility.md#workload-controls-and-observer-interference) · [ADR 0013 runtime gate](../docs/decisions/0013-dip-rebalance-sizing.md#runtime-gate)

[recipe]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302
[sys]: https://wiibrew.org/w/index.php?title=IOS/Syscalls&oldid=123780
[signatures]: https://github.com/GaryOderNichts/ghidra_scripts/blob/3bde95a79ec9b55a0d0bdde850c6adf845667f54/syscalls_wii_signatures.txt#L76
[idle]: https://github.com/ioncodes/emudocs/blob/23bf534ea305f0509f93496e49bfe6541e8a44f3/docs/GameCube%20%26%20Wii/Starlet/ios/index.md#L77-L105
[kernel]: https://wiibrew.org/w/index.php?title=IOS/Kernel&oldid=118245
[semihost]: https://github.com/ARM-software/abi-aa/blob/c51addc3dc03e73a016a1e4edf25440bcac76431/semihosting/semihosting.rst#L269-L294
[star-table]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/interrupt/syscall.cpp#L137-L145
[star-text]: https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/interrupt/syscall.cpp#L222-L227
[redirect]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L281-L289
[mload-mode]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L42-L44
[mload-init]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L282-L295
[buffer]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/debug.h#L29-L40
[logger]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/debug.c#L77-L129
[starlet]: https://wiibrew.org/w/index.php?title=Hardware/Starlet&oldid=123824
[format]: https://wiibrew.org/w/index.php?title=ARM_binaries&oldid=118268
[release]: https://github.com/NationalSecurityAgency/ghidra/releases/tag/Ghidra_12.2_build
[jdk]: https://github.com/NationalSecurityAgency/ghidra/blob/8ca9077040cc43cd790babcfccf19475622a3e9a/GhidraDocs/GettingStarted.md#L38-L62
[elfloader]: https://github.com/NationalSecurityAgency/ghidra/blob/8ca9077040cc43cd790babcfccf19475622a3e9a/Ghidra/Features/Base/src/main/java/ghidra/app/util/opinion/ElfLoader.java#L116-L145
[arm]: https://github.com/NationalSecurityAgency/ghidra/blob/8ca9077040cc43cd790babcfccf19475622a3e9a/Ghidra/Processors/ARM/data/languages/ARM.ldefs#L321-L336
[wii-ghidra]: https://wiibrew.org/w/index.php?title=Using_Ghidra_with_the_Wii&oldid=119863
[script]: https://github.com/GaryOderNichts/ghidra_scripts/blob/3bde95a79ec9b55a0d0bdde850c6adf845667f54/GhidraWiiSyscallUDF.java#L28-L105
[api]: https://github.com/NationalSecurityAgency/ghidra/blob/8ca9077040cc43cd790babcfccf19475622a3e9a/Ghidra/Features/Base/src/main/java/ghidra/app/cmd/function/ApplyFunctionSignatureCmd.java#L66-L117
[sleigh]: https://gist.github.com/Pokechu22/caa73242a5969ff5dc413177fcb7f516/9a41735693912a1276713940fa3fe1618edbc848
[types]: https://wiibrew.org/w/index.php?title=File:WiiIosTypes.zip&oldid=122101
[fid]: https://wiibrew.org/w/index.php?title=File:WiiIosKernelFunctionIds.zip&oldid=110038
[licence]: https://github.com/NationalSecurityAgency/ghidra/blob/8ca9077040cc43cd790babcfccf19475622a3e9a/LICENSE
[backup]: https://bootmii.org/about/
[law-a]: https://www.legislation.gov.uk/ukpga/1988/48/section/50A
[law-b]: https://www.legislation.gov.uk/ukpga/1988/48/section/50B
[law-ba]: https://www.legislation.gov.uk/ukpga/1988/48/section/50BA
[tmd]: https://wiibrew.org/w/index.php?title=Title_metadata&oldid=118433
[tmd-hash]: https://github.com/systemwii/libsystitver/wiki/Official-TMD-Hashes/16d6c47079b5073fbe3127283c0e49fd49b4579f
[nus-tmd]: https://github.com/NinjaCheetah/libWiiPy/blob/1b6e0db26d46b7ccb449944468fe7ffba6876bd5/src/libWiiPy/title/nus.py#L83-L89
[tmd-load]: https://github.com/NinjaCheetah/libWiiPy/blob/1b6e0db26d46b7ccb449944468fe7ffba6876bd5/src/libWiiPy/title/tmd.py#L141-L158
[tmd-dump]: https://github.com/NinjaCheetah/libWiiPy/blob/1b6e0db26d46b7ccb449944468fe7ffba6876bd5/src/libWiiPy/title/tmd.py#L160-L227
