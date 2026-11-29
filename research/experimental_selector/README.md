# Minimal DIP selector sizing experiment

**Experimentally verified on PC, 29 November 2026.** The first approved link of
the complete selector attempted to occupy 8,932 of 8,192 executable bytes.
GNU ld reported a 740-byte overflow. The partial map placed 246,976 bytes in
static RAM. The failed link leaves final RAM occupancy and instruction
retention unverified. [First selector sizing result](../experimental-selector-sizing-results.md)

The target is original Wii, IOS57 v5918,
at d2x `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`. The integration patch
changes two existing translation units and their WBFS header. The device table
maps 1 to USB, 2 to SD and 3 to the experimental `/dev/wnd`. The native tests
compare the entire trailing `WBFS_Read` function byte for byte with the pin.
Both WFS selectors, their vector layouts, public DI modes, three-word save
record, object list, flags and linker regions retain their stock definitions.
[Selector decision](../../docs/decisions/0007-minimal-dip-selector-sizing-link.md) ·
[Local FRAG amendment](../../docs/decisions/0008-legacy-frag-caller-contract.md) ·
[Ambiguous local restoration](../../docs/decisions/0009-ambiguous-local-restoration.md)

## Admission, exclusion and handback

The outer hook checks the WBFS command and device in eight bytes, then requires
the six-byte ID for selection. FRAG requires four words. Device validation
precedes the zero-field disable checks. Initialising a local FRAG list requires
a word-aligned, non-wrapping converted extent within one of the stock physical
windows, at most `sizeof(FragList)`, and a word-aligned result covered by the
output length. The legacy caller supplies readable, coherent external storage
through the copy. The top-level IPC buffer loan and its access permissions are
also target prerequisites. [Stock setter][setter] · [Numeric windows][windows]

A local setter forwards the original envelope, including trailing fields.
Only its synchronous, same-thread inner continuation can consume the
single-use snapshot of the validated fields. The inner hook checks the command
and input/output identities. Drive initialisation completes before media
admission. The virtual setter checks the running title and binds directly from
the outer hook. Its success value is exactly 1.

The dispatch interlock covers both hooks, first-drive initialisation and
the synchronous IPC calls. ARM code claims the word with the project's
single-core ARMv5 swap. The host uses an atomic i386 exchange. The forwarding frame admits one inner
call with the original opcode, input and output addresses, and the exact output extent
from the outer envelope. DIP suspends the frame before entering that call.
The bound hooks reject physical custom commands before forwarding, including a
custom opcode embedded in a different ioctl.

**Source-verified.** Stock `plugin.c` calls `DI_ReadHash` after a WOD header
and calls `DI_HandleCmd` for LOW_READ with software crypt disabled.
`__Patch_DipModule` installs the hooks and resolves the hash entry by address.
The assembly handlers resume original IOS code. Stock `dip.c` forms A8 and
D0 commands for physical reads and sends them directly to `DI_HandleCmd`.
These sources expose the call sites and raw commands. The original IOS57
implementations and their callback envelopes remain external dependencies.
[Stock reads][reads] · [Hook installation][hooks] · [Original-handler trampolines][trampolines] · [Physical helpers][physical]

**Native fixture contract.** The hash call may borrow the dispatch lock for
A8 with its own declared destination. The encrypted-read handler may borrow
it for UNENCREAD with its original output address and at most its original
extent. Each frame belongs to the calling thread for that synchronous call.
DIP suspends raw-read admission for the entire nested command, including the
WFS loan, and clears it on return or error. Other original commands have no
nested admission. IOS57 callback opcodes, buffer provenance, thread identity
and synchronous nesting require target evidence. During selection or terminal
refusal only a title-gated mode query and ES-gated save can run. A separate
interlock serialises saves.

Selection records `(WBFS, 3, 0)`, releases FRAG and detaches the old fd before
one signed close. A failed old close stops acquisition. Root fd zero is usable.
A negative root-open result supplies no fd to close. On a known root, WFS OPEN
must return exactly zero. After a synchronous failure, DIP closes that root once,
retains the signed close disposition and returns the original negative OPEN error
or −101 for a positive OPEN status. Only the original selector can reset the
disc type and both offsets, publish the fd and commit. An ambiguous acquisition
or close makes refusal terminal. A later save, reset, reply or reused numeric
fd cannot reopen admission. The provider owns retirement and isolation of late
work. A synchronous call can remain pending.

Virtual reads check both word-offset additions, D0 unit conversions and the
declared destination before submitting WFS READ. READID requires all 32 bytes
before inspecting the WOD or GC magic word. A positive WFS READ status becomes
−101. The layer probe supplies its own 2,048-byte buffer and still classifies
a failed second-layer read after a good header as DVD5.

Restore loads into a fresh record with every device byte initially `0xff`.
Identifiable virtual intent remains terminal even after a failed list read.
A complete local WBFS record requires a successful reopen. Exact local FRAG
requires the saved list. With local device 1 or 2 and FRAG alongside any other
bit, stock loads only the header. DIP latches local refusal before opening
either route and continues FFS setup. Mode query and subsequent saves use the
original local tuple. Canonical virtual and terminal local saves require a
12-byte writer result. A negative result propagates and other counts fail.
Missing or unidentifiable state still requires an independently trusted fresh
start. [Stock reads and reset][reads] · [Stock persistence][load]

## Native validation

Run from the repository root with Python 3.12, Git, tar, host GCC and Linux
i386 execution support. The first command fetches the public pin into temporary
scratch when `SELECTOR_SOURCE_TAR` is absent. To run offline, set that variable
to the stock `git archive --format=tar` of `source/cios-lib`,
`source/dip-plugin` and `stripios_src`, in that order. Its SHA-256 must be
`b6c8bd6cbe179a7155879fa3eace86af475fe80146b7bab9f2647f6f2303575c`.
Retrieval, identity or compilation failure fails the suite. Ordinary CI fetches
the source before its timed PC test step.

```sh
python3 -B -m unittest discover -s tests -p 'test_selector_dip.py' -v
python3 -B -m unittest discover -s tests
```

**Experimentally verified on Linux i386.** The tests apply the actual patch,
check the three preimages and postimages, compile the translation units and
exercise the real dispatch, geometry, read, FRAG and configuration code.
Each scenario starts a fresh process. Tests pass actual saved bytes between
processes for repeated compatible refusal. They preserve the earlier load
observation across every header prefix, a full FRAG header followed by a
short list, and an oversized list. The protected indirect page is used only
in states that must reject FRAG. A stalled OPEN returns after the scripted
dependency replies. The D0 upper-length test checks the conversion directly.
The address limit and crossing-4-GiB controls use actual small destinations.
The fixture passes actual saved bytes between processes for WBFS then FRAG,
FRAG then WBFS and CRYPT then FRAG. Valid USB/SD WBFS and exact FRAG restores
deliver their respective backing bytes. Save tests inject negative, zero,
short, exact and oversized writer results.

The fixture's original ioctl handler translates inner zero to outer 1 and
passes other statuses through. The provider supplies an independently
configured immutable backing, completes its buffer loan on synchronous return
and confines late work to private storage. Those are fixture assumptions.
First-DI ordering, original IOS continuation identity and nesting, PPC status,
permissions, cache coherence, scheduling, namespace authority, byte delivery
and retirement still need target evidence. The fresh process control supplies
no in-instance recovery permission.

## Static declarations and measurement

| Declared storage on the 32-bit ABI | Items charged to the candidate |
| --- | --- |
| Media and control state | Two four-byte interlocks, four-byte drive-ready flag, signed four-byte continuation thread and close disposition, one admission pointer and a route enum whose linked width needs inspection |
| Constants and device table | Three-word canonical intent, one additional endpoint pointer and nine bytes for the terminated endpoint name. The table is now const. |
| Existing storage | One fd, four aligned vectors and nine aligned scalar words, DIP configuration and save records, and the existing FRAG list and index |
| Per-call storage | 24-byte continuation frame on host i386, 16-byte local setter snapshot, 20-byte ioctl snapshot, 12-byte fresh load or refusal-save record, acquisition fd and other locals. The linker and compiler determine placement, reuse, alignment and frame sizes. |

The measured whole-link executable growth was 2,224 bytes against a stock
margin of 1,484. The journal leaves the individual costs of validation, locks,
interworking, failure paths, helpers, literals, padding and stack adjustments
unattributed. The attempted static RAM span grew by 64 bytes against the stock
margin of 15,232.

The dedicated manual workflow runs `make experimental-selector-sizing` only
after independent review, signed commit, merge and fresh owner approval of
that exact merged SHA. It checks both actors, repository/owner, develop ref,
workflow identity, attempt 1, event/workflow SHAs and detached checkout before
provisioning the hosted Ubuntu 24.04 runner. The unprivileged paired build
uses the pinned r32 Buster archive and fresh stock extraction. The stock
original ELF, prefix-normalised map and occupied spans of 6,708 and 246,912
bytes must match history before the probe is prepared. [Workflow](../../.github/workflows/experimental-selector.yml) ·
[Input and postimage identities](../../scripts/experimental_selector.py) · [Stock control](../d2x-build-baseline.md)

The control and selector have identical object inventories. The collector checks
`plugin.o` and `wbfs.o` individually against the matched stock objects.
For a complete-link claim, the producer reads the serial DIP make trace in
order. It requires the pinned driver's full argument vector once for each of
ten C and two assembly recipes, followed by the exact ordered link. It
recognises the pinned build's banners, make messages, diagnostics and
converter output. An extra invocation, an unknown trace line or a missing
recipe leaves construction unconfirmed. An interrupted build can still
report the evidence available when it stopped.

This check relies on the verified fresh extraction, pinned toolchain and
faithful capture of the serial build's output. It establishes what that
trace records. A forged log, a substituted executable or an unobserved
writer to the build directory falls outside that guarantee. The checker
reads the log as data. For each modified object it hashes the verified
postimage, normalized argv and resulting object identity together. A further digest binds the ordered DIP objects and
cios-lib archive to their sizes and hashes. The collector recomputes all
three from the structured records and reviewed recipe. Partial journals must
follow the same stage order and satisfy the prerequisites of each positive
claim. The producer writes all corroborated overflow rows and the preparation
environment digest before recording the outcome. The workflow collector then
appends its step results. A failed provisioning step permits only a stopped workflow. A no-fit requires the complete
ordered final link, its inputs, consistent range diagnostics and corroborating
map extents. A linked result requires ELF/map/LOAD reconciliation and independent
instruction review from both dispatchers and drive initialisation. Trace local
forwarding, FRAG bounds, the third root, the locks, arithmetic, geometry, OPEN,
READ, traps, one-close handling and persistence. Symbol and branch-site records
alone cannot establish those semantics. The sole public artifact path is the
schema-validated `dip-sizing-public/sizing.jsonl`. Source, logs, maps, objects,
ELFs, instruction text and literal contents stay in runner scratch. A later
instruction-retention run needs separate provenance review and owner approval.

## Provenance for this patch

**Source-verified at the d2x pin above.** The unified diff has zero surrounding
context. It reproduces removed lines and reuses portions of changed functions,
including the save sequence and its debug messages. Upstream notices remain in
each source file. Each has a dated Wii NetDisc modification notice.

| Upstream file | Reproduced material and original notice |
| --- | --- |
| [wbfs.h][header] | Two old prototypes. Waninkoko and WiiGator, 2008–2010, GPL-3.0-or-later. |
| [wbfs.c][client] | Device table and the open/close declarations, fd assignments, root open, WFS OPEN call and close handling. Waninkoko and WiiGator, 2008–2010, and davebaol, 2011, GPL-3.0-or-later. |
| [plugin.c][plugin] | Parts of raw-read and hash handling, reset, DIP restore, dispatcher declarations and forwarding, local setters, ES save and drive initialisation. Waninkoko and WiiGator, 2008–2010, and davebaol, WiiPower and oggzee, 2011, GPL-3.0-or-later. |

The three notices allow choosing GPLv3 for the reproduced material. New
project contributions use GPL-3.0-only. The repository includes that licence
and the patch identifies the modifications. [Project licence](../../LICENSE) · [GPLv3 sections 5 and 14](https://www.gnu.org/licenses/gpl-3.0.html)

All project source paths in the table refer to Wii NetDisc revision
`e852bc4d748d9b5c9fe4c38d9dfaed9763f59042` under GPL-3.0-only.
The local refusal changes implement the amendment in
`docs/decisions/0009-ambiguous-local-restoration.md` at merged revision
`b1713e0ba9daaf2b3c83b01bea79067920371357`. [Project reuse revision][project]

| Source path at the project reuse revision | Material used |
| --- | --- |
| `research/experimental_adapter/netdisc_gate.s` | ARM word exchange adapted in the selector's patched translation unit. The gate also appears in `research/experimental_dip/netdisc_gate.s`. |
| `tests/native_adapter/fixture.c`, `tests/native_dip/fixture.c`, `tests/native_dip/fixture.h` | Freestanding Linux i386 process, memory operations, failure reporting, protected page and synthetic IPC fixture patterns. The selector uses the pinned d2x declarations. |
| `tests/test_native_dip.py`, `tests/test_adapter_dip.py` | Host GCC invocation, fresh process per scenario, pending-call observation, paired-build fixture, workflow and collector assertions. |
| `tests/test_stock_dip.py`, `tests/test_experimental_dip.py` | Existing synthetic ELF and inspection/failed-link regression inputs used by the shared sizing tests. |
| `scripts/stock_dip_build.py`, `scripts/dip_footprint.py` | Pinned archive and environment, build recipes, inventory, ELF/map parser and region reconciliation. |
| `scripts/experimental_dip_build.py`, `scripts/experimental_dip_evidence.py` | Paired fresh extractions, integration, complete-link checks, typed journal and single-file publication. |
| `scripts/experimental_dip_inspect.py`, `scripts/experimental_dip_flow.py` | Historical control identities, linked and attempted extents, disassembly paths and manual review records. |
| `scripts/experimental_adapter.py` | Policy-specific schema, journal validation and exact-dispatch checks. |
| `Makefile`, `.github/workflows/experimental-adapter.yml`, `.github/workflows/ci.yml` | Named build entry, manual approval and detached-checkout gates, runner steps, explicit upload and native PC test discovery. |

The fixture compiles the stock GPL-3.0-or-later `config.c` and `frag.c` in
scratch and uses the upstream headers there. The stock Makefile and linker
script have no standalone notices. The DIP directory includes GPLv3.
The unchanged cios-lib IPC, trap, cache and thread interfaces carry
GPL-2.0-or-later notices. The stock archive also builds `libc.c` with no
file-level notice, `libwbfs.c` and `wiidisc.c` with GPLv2 notices, and
`rijndael.c` with a conditional grant. The host `stripios_src/main.cpp` is
GPL-2.0-or-later. The final retained members and toolchain runtime inputs
remain unmeasured. Binary redistribution and disclosure of raw linked
instructions are outside this patch assessment. R0 remains open and the
hardware recovery gate remains closed. [DIP tree][dip] · [Library tree][lib] · [Host tool][strip]

[project]: https://github.com/lloydsmart/wii-netdisc/tree/e852bc4d748d9b5c9fe4c38d9dfaed9763f59042
[hooks]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/patches.c#L47-L78
[trampolines]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dip_calls.s#L40-L62
[physical]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dip.c#L34-L84
[dip]: https://github.com/wiidev/d2x-cios/tree/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin
[header]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.h
[client]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c
[plugin]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c
[setter]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L477-L561
[reads]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L43-L165
[windows]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dma.c#L22-L56
[load]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L70-L121
[lib]: https://github.com/wiidev/d2x-cios/tree/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib
[strip]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/stripios_src/main.cpp
