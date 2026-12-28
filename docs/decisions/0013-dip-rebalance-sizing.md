# ADR 0013: Measure the complete DIP selector with a one-page rebalance

- Status: Accepted
- Date: 2026-11-30
- Decision owner: Lloyd Smart
- Target: Original Wii, IOS57 v5918

## Decision

The measurement uses one isolated local Linux matched pair to determine whether the complete
reviewed selector fits when DIP gives one 4 KiB page of writable capacity to
executable code. The original-layout selector exceeded its executable limit by
740 bytes. Local attribution reproduced that result. No contract-preserving
size reduction has enough evidence to justify implementation. Upstream previously
moved this boundary. Keeping both ordinary LOADs and the same overall envelope
gives a smaller placement change to test than adding another executable segment.
The [placement review](../../research/selector-footprint-attribution.md#local-result-and-placement-follow-up)
identifies two affected pages whose runtime ownership remains open.

On 30 November 2026 Lloyd Smart explicitly accepted both decisions.

- **Measurement contract.** Test the one-page rebalance against the static-fit
  criteria below. Implementation and environment preparation each require
  separate authorisation. One matched build requires fresh single-use
  approval of the populated plan. Runtime adoption requires a separate
  placement decision addressing the unresolved ownership and safety prerequisites.
- **Evidence access and disclosure.** The owner approved public submission of
  the supplied research aggregates and accepted restricted private scratch
  access, separately authorised independent read-only review, owner-reviewed
  aggregate reporting and separately agreed cleanup as specified below.

## Matched inputs and projected budget

Use fresh extractions of d2x `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`
and the devkitARM r32 Debian Buster distribution. Verify the selected source
tar, distribution and measured selector patch against the
[ADR 0010 SHA-256 pins](0010-selector-footprint-attribution.md#reproduce-the-historical-pair-first).
Use the complete selector and unchanged native fixtures at
`e4e47eba2468d4fc9657c1122475fa0e4e04b580`. Verify all three measured
selector preimages and postimages. Preserve the Makefiles, timestamp and
environment policy, compiler and assembler arguments, archive member and
link object/library ordering, section order, startup metadata structure and
converter. Verify each side's loose object identities against the historical
inventory. Record the actual archive and ordered link inputs. Where archive
bytes differ from history, verify fresh link equivalence before attributing
a result to the placement change.
[Measured recipe and identities](../../research/experimental-selector-sizing-results.md)

The control uses unmodified upstream source and its original linker script.
Only on the selector side, apply one additional upstream file change to
`source/dip-plugin/link.ld`. Preserve executable VMA and physical load origin
at `0x13800000`. Enlarge its length to `0x3000`. Move the writable VMA and
`__ram_start_phys__` (the physical load origin used by `.data`) to
`0x13803000` and reduce writable length to `0x3f000`. Both layouts end at
`0x13842000` exclusive. Verify the exact reviewed linker-script preimage,
postimage and diff before linking. [Upstream script](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/link.ld#L5-L58)

| Selector region | Capacity (bytes) | Prior attempted span | Projected trailing bytes |
| --- | ---: | ---: | ---: |
| Executable | 12,288 | 8,932 | 3,356 |
| Writable | 258,048 | 246,976 | 11,072 |

The projections assume unchanged spans. Measure both actual margins, including
linker-generated contributions, and explain any difference.

## Measurement and independent review

1. Before selector compilation, reproduce the stock original ELF SHA-256 and
   historical toolchain-prefix-normalised map SHA-256 specified in
   [ADR 0007](0007-minimal-dip-selector-sizing-link.md#matched-measurement-and-interpretation).
   Reconcile its original and converted LOADs and require 6,708 executable and
   246,912 static RAM bytes. Keep the historical control checks intact.
2. Witness the complete selector link with the verified objects, archive,
   flags and script. For each side reconcile all allocated original ELF
   sections and map contributions with their LOADs. Compare the converted
   headers and file-backed payloads with the original, allowing the converter's
   offset, alignment, flag and metadata transformations. Check VMA and physical
   load address separately, file offsets and bounds, file and memory sizes,
   section and segment flags, alignment, internal gaps, literals, veneers,
   COMMON and NOBITS. Account for the zero-origin table separately from the two
   ordinary LOADs. Account for every occupied byte and trailing margin.
   [DIP converter](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/stripios_src/main.cpp#L153-L299)
3. Check byte ranges and provisionally round ordinary LOAD memory extents to
   4 KiB in both address spaces. Check for overlap, mixed page roles and escape
   from the envelope. Report the new writable high page and the former writable
   low page. Decode the converted NOTE. Check entry and instruction state,
   startup argument and priority, stack top and size against the original ELF
   and map. Locate the entire descending 4,096-byte reservation, its intersection
   with the high page and the BSS zero-fill extent implied by the LOAD.
   Locate relocated state, device table, both word-aligned interlocks, FRAG list,
   32-byte-aligned IPC vectors and scalar buffers. Resolve references from code,
   initialised pointers and metadata. A successful file conversion cannot
   establish that the target loader performs those mappings or writes.
4. Independently inspect the retained linked instructions from
   `DI_EmulateIoctl`, `DI_EmulateCmd` and `DI_EmulateInitDrive`.
   Trace the running-title and ES gates, synchronous same-thread admission,
   suspension and restoration of nested hash/raw-read continuations, interlocks
   and terminal guards. Follow checked offsets, D0 conversions, extents,
   READID and geometry reset/probe, signed OPEN/READ results, ownership
   transfer, one-close and failed acquisition. Trace local USB, SD, physical
   and FRAG forwarding including the indirect-list validation before access.
   Verify first-drive restore, the saved virtual and ambiguous local refusal
   tuples, exact FRAG restore, permitted save and continued independent FFS
   setup. Preserve all obligations of [ADR 0007](0007-minimal-dip-selector-sizing-link.md),
   [ADR 0008](0008-legacy-frag-caller-contract.md) and
   [ADR 0009](0009-ambiguous-local-restoration.md).
5. Check `WBFS_Read` source byte for byte against the pin and trace its WFS
   commands, vector layout, cache operations and real IPC path. Relocated
   addresses can change linked literals, instruction operands, branches and
   veneers. Resolve their destinations and check ARM/Thumb transitions,
   clobbers, register saves, stack alignment, visible frame adjustments and
   nested call depth. Record where original IOS calls obscure stack effects.
   The startup stack and the live base-DI caller's stack serve different paths.
   Symbols and native fixtures alone cannot establish retained semantics.
   [Selector contracts and fixtures](../../research/experimental_selector/README.md)

| Verdict | Required evidence |
| --- | --- |
| Successful static fit | Stock control reproduced, verified complete selector linked, both regions and converted metadata reconciled, and independent instruction review confirmed every required path. |
| Failed candidate | Verified inputs and complete link establish a corroborated overflow or conflicting placement, or independent review demonstrates a specific incompatible layout or loss of required behaviour. For a failed link reconcile the linker diagnostics with attempted map extents. |
| Inconclusive | Stop on a control or input mismatch, unrelated tool failure, missing or contradictory evidence, unexplained placement, or incomplete instruction review. A successful link pending review stays inconclusive. |

## Execution route and approval

After independent ADR review, explicit owner acceptance including disclosure,
signed submission and merge, obtain separate authorisation for the minimal
local tooling. Reuse the [input preparation](../../scripts/stock_dip_build.py),
[selector integration and paired builder](../../scripts/experimental_dip_build.py)
and [stock identity and layout inspection](../../scripts/experimental_dip_inspect.py).
Add only the layout-specific checks,
converted ELF inspection and local private evidence handling needed for this
pair. Keep historical workflow entry points and their policies intact.
Independently review the implementation, sign and verify the submission with
the owner's key, and merge before seeking preparation approval.

Obtain separate owner approval for the preparation plan before creating the
new scratch or retrieving, provisioning or preparing experiment inputs.
After preparation, submit the populated plan and its digest for fresh
approval of one matched pair.

Prefer the established isolated Linux Docker environment. Reuse independently
reverified public source/toolchain inputs and the existing derivative image
where its immutable identity and contents match the reviewed plan. Use a
fresh owner-only scratch directory outside the repository, distinct from
ADR 0012 evidence. Specify its exact path in the execution plan. Exclude the
old evidence tree from all mounts. Run the pair unprivileged with networking
disabled and approved inputs read-only. End at private conversion and
inspection. Packaging, installation and hardware access are outside scope.
[Local environment and verification precedent](../../research/private-attribution-diagnostics.md)

Bind the plan to the exact merged tooling SHA, measured selector revision,
source, patch, script, distribution and image digests, actual host kernel,
tools, environment, mounts and session access. Record local provenance,
step outcomes and any differences from historical conditions. After the owner
reviews the populated plan, require explicit owner approval naming the SHA
and plan digest for **one matched pair**.
Consume approval before the first build. Stop at the first failed prerequisite.
A retry or further pair needs new approval. ADR 0012's approval was consumed.

## Accepted access and disclosure

Limit the new scratch to the owner and the specific implementation and
independent-review sessions individually authorised by the owner in the plan.
Use a mode-0700 root and private outputs. After collection, retain the original
and converted ELFs (including LOADs), maps, objects, logs, journals and
instruction evidence in that root. Bind the evidence to the pair by digest.
Give the named independent reviewer read-only access to those exact files for
instruction and placement review, with private notes stored separately. A
different session requires new owner authorisation. Retain through independent
review and the owner's disposition. Agree cleanup separately.

Permit an owner-reviewed summary containing only local provenance
(reviewed revisions and input pins), aggregate occupied spans, margins or
corroborated overflow by region, stock reproduction, reconciliation and
instruction-review outcomes, the verdict and unresolved runtime gates. Withhold
unverified quantities. Keep raw executables, source extracts, maps, logs,
addresses derived from individual symbols, literals and disassembly private.
Automatic uploads and hosted artifacts are outside this scope. Neither the hosted
allowlist nor previous local diagnostic access grants disclosure rights for
this pair.
[Prior disclosure boundary](0012-private-attribution-diagnostics.md#accepted-limits-on-execution-and-disclosure)

## Runtime gate

The two-page review leaves physical ownership, compatible backing, effective
mapping, permissions, domains and cached/uncached aliases open on IOS57 v5918.
The low page requires base-DI instruction fetch after patch permissions are
restored and exclusion of stale writes into text. The high page needs writable
backing for BSS and startup stack use. Relocated globals and IPC/DMA loans must
remain accessible and coherent for their full lifetimes. Establish live DI
stack margin and retirement of callbacks, requests and controller writes before
reuse on reload. A known conflicting occupant, required write into text or
incompatible mapping blocks runtime adoption. These questions can remain open
during isolated static sizing. A static pass establishes no target ownership,
installation safety or runtime feasibility. **R0 remains open. The hardware
recovery gate remains closed.**

## Measurement outcome

On 1 December 2026, the matched measurement and independent review concluded
that the rebalanced selector achieved successful static fit. Runtime adoption
requires a separate decision under the runtime gate above.
[DIP rebalance sizing results](../../research/dip-rebalance-sizing-results.md)
