# First experimental DIP adapter sizing result

**Experimentally verified on PC, 28 November 2026 (R0-03).** The complete
ADR 0006 adapter attempted to occupy **16,400 bytes** in the stock 8,192-byte
executable region. GNU ld rejected the link with an **8,208-byte overflow**.
The matched stock control reproduced the historical 6,708-byte executable
span. The adapter contains only the DIP side of the proposed service
boundary. Its whole-link executable span still exceeded the direct probe's
by 4,272 bytes. [Adapter journal][artifact] · [ADR 0005 direct probe result][direct]

## Execution and retained evidence

Owner `lloydsmart` was both actor and triggering actor for the
`workflow_dispatch` in `lloydsmart/wii-netdisc` on `refs/heads/develop`.
The workflow was `Experimental DIP adapter sizing` (ID `433698832`),
run number 1, run ID `46146202790`, attempt 1. Job `measure`
(`140982713679`) ran from 12:45:10 to 12:45:34 UTC. The approval gate
checked the repository, owner, actors, first attempt and workflow path and
ref. Its log confirms that both event and workflow SHAs matched the
owner's `approved_sha`, `3ba9ea084fc398a13027a918be9d1c5766672c43`
(PR #23 merge). The checkout check passed, and the journal records the
same SHA, run ID and attempt. [Run][run] · [Job][job] · [Workflow at the measured revision][workflow]

Provisioning and input retrieval succeeded. The modified link failed in the
paired measurement step. Evidence selection and upload then succeeded.
GitHub finalised `adapter-sizing-evidence-46146202790-1`, ID `15263229513`,
at 12:45:33 UTC with expiry on 28 December 2026 at 12:45:32 UTC. The
artifact metadata associates it with the same run and revision. [Job][job] · [Artifact][artifact]

| Download verified outside the repository | Bytes | SHA-256 |
| --- | ---: | --- |
| Artifact ZIP | 8,040 | `5184174513fc9fa7881a64e7596f827b851376765e250e472d96c43846e4900b` |
| Sole member, `sizing.jsonl` | 31,614 | `a8b492287e16f1c4ef099cb65fb5a4f148b75a9ce8c8e94803909a3be5a8d135` |

The ZIP digest matched both the upload log and GitHub metadata. Its CRC
check passed. Running the measured revision's collector and adapter
validator against all 391 journal records reproduced the member byte for
byte. The measurements below use those records. The runner retained only
structured text, so the underlying build log, maps and ELF bytes were
unavailable for independent inspection. [Collector][collector] · [`validate_journal` and `validate_overflow`][policy]

## Inputs and matched stock control

The Ubuntu 24.04.5 LTS runner used image `ubuntu24` version `20261122.23.1`.
The build ran as uid 1001 with devkitARM r32, ARM GCC 4.5.1, GNU ld
2.20.1.20100303, Make 4.3 and Python 3.12.3. The pair used fresh source
extractions, the same toolchain, stock flags and linker regions. Preparation
checked d2x commit `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`, tree
`b8e661b6535beb1d777ac21d25d25623bb5f0668` and committer epoch
`1742677801`. The selected source tar covers `source/cios-lib`,
`source/dip-plugin` and `stripios_src`. [Pinned d2x tree][d2x] · [`prepare`][prepare] · [Job][job]

| Verified input | SHA-256 |
| --- | --- |
| Selected d2x tar | `b6c8bd6cbe179a7155879fa3eace86af475fe80146b7bab9f2647f6f2303575c` |
| devkitARM r32 Debian Buster archive | `7ca6fafef13876e2e565b4421e2d240c4532c7f0d15f4ffe1e2ed3c485748cd6` |
| Patched DIP `Makefile` | `b51478ad6a3a2b3992f5293356b4341e3b181a93f72c5496a5a7d5fcc1a9c77b` |
| Patched DIP `plugin.c` | `7e32b68541ae74df35b6b829673d8ff8a2d09c1b50f4b25b10928166368a5876` |

The six source and patch digests in both the input and patch stages match
the approved Git blobs for `adapter.c`, `adapter.h`, `mailbox.c`,
`transaction.c`, `netdisc_gate.s` and `integration.patch`. In scratch,
applying that patch to the two original files from an independently hashed
copy of the selected tar reproduced both postimage digests above. The
toolchain archive identity comes from the runner's digest check against
the reviewed pin. The implementation README records authorship, upstream
paths and licence notices per file. [Input pins][policy] · [Per-file provenance at the measured revision][provenance]

The control completed the stock recipes. Its 84,587-byte original ELF had
SHA-256 `70623d5af228957d031691e32229b47e5bdc0b950e158d795daaba1125b7e63f`,
identical to both historical stock ELFs. The raw 26,399-byte control map
had SHA-256 `8027064018ade04604e2a8095c8045c627880f2cdf63d8bd10986f25c9b0f8c4`.
Normalising only the toolchain path prefix reproduced the historical map
SHA-256 `2edd3b7e30bfef7d4e766222d8c67c681771d4db89101971c83029f9b5c5a1ff`.
Both occupied spans agree with the historical baseline. The control also
had a separate 52-byte table LOAD at zero. [Stock measurement][stock] · [`control_identity` and `layout`][inspect]

| Control region | Origin | Occupied exclusive end | LOAD file bytes | Occupied bytes | Trailing bytes |
| --- | --- | --- | ---: | ---: | ---: |
| Executable | `0x13800000` | `0x13801A34` | 6,708 | 6,708 | 1,484 |
| Static RAM | `0x13802000` | `0x1383E480` | 828 | 246,912 | 15,232 |

## Complete link and executable boundary

All four adapter objects compiled or assembled. The modified inventory
contains 41 nonempty artifacts, including the required stock objects,
adapter objects, `cios-lib.a`, host `stripios` and the 35,111-byte partial
map (SHA-256 `1d06821432bd3f3e20e07dd2dc7c7fd4d9deab4a9e9697ed7754da22af8e15cc`).
The journal records `complete-link-invoked`. To emit that row the driver
checked the fresh inventory and exactly one final link command with the
pinned driver, flags, script, ordered objects, libraries and original ELF
output. It checked the position of the diagnostics and final make target
failure. All three diagnostic rows are linker `region-range` errors. There
are no compiler, assembler or object-target failure rows. The outcome was
`region-overflow`. [`integrate`, `complete_link` and `measure_pair`][build] · [Journal][artifact]

| Attempted executable placement | Start | Exclusive end | Bytes |
| --- | --- | --- | ---: |
| `.init` | `0x13800000` | `0x13800014` | 20 |
| Gap before `.text` | `0x13800014` | `0x13800020` | 12 |
| Named `.text` | `0x13800020` | `0x13804010` | 16,368 |
| Whole span | `0x13800000` | `0x13804010` | 16,400 |

GNU ld named `.text` as the section that would not fit and reported an
8,208-byte `exe` overflow. The partial map puts the end of `.text` at
the end of the attempted span. Subtracting the permitted exclusive end
`0x13802000` from `0x13804010` gives `0x2010`, or **8,208 bytes**.
The overlap record places all 352 bytes of `.data` in
`[0x13802000, 0x13802160)`, inside that same excess. The section report,
region count and overlap all corroborate one boundary crossing. Relative to
stock, the added span was 16,400 − 6,708 = **9,692 bytes**, against only
8,192 − 6,708 = **1,484 bytes** of headroom. [`attempted_ranges` and `overflow`][inspect]

| Relocatable object | Executable bytes before link |
| --- | ---: |
| `adapter.o` | 2,518 |
| `mailbox.o` | 2,532 |
| `transaction.o` | 4,282 |
| `netdisc_gate.o` | 16 |
| **Total** | **9,348** |

The totals sum the retained `.text` size rows for each relocatable object,
including function subsections. The 9,692-byte growth measures the change
in placement of the whole DIP link. The journal leaves the 344-byte
difference unattributed. [`partial_objects`][build] · [Journal][artifact]

## Attempted RAM placement

| Partial-map range | Start | Exclusive end | Bytes |
| --- | --- | --- | ---: |
| `.data` | `0x13802000` | `0x13802160` | 352 |
| `.rodata` | `0x13802160` | `0x13802378` | 536 |
| Gap before `.bss` | `0x13802378` | `0x13802380` | 8 |
| `.bss` | `0x13802380` | `0x1383F140` | 249,280 |
| Whole attempted span | `0x13802000` | `0x1383F140` | 250,176 |

These extents sum to **250,176 bytes**, an attempted increase of **3,264**
over the stock 246,912. The interval from the attempted end to the RAM
limit of `0x13842000` contains **11,968 bytes**. The failed link produced
no modified original ELF. Only the stock control has reconciled final ELF,
map and LOAD measurements. Adapter static RAM fit, retained instruction
paths, stack margin and runtime feasibility remain unverified. [Journal][artifact] · [ADR 0006][adr]

## Comparison and next research question

| Measurement (bytes) | ADR 0005 direct probe | ADR 0006 adapter |
| --- | ---: | ---: |
| Attempted executable occupancy | 12,128 | 16,400 |
| Additional attempted span over matched stock | 5,420 | 9,692 |
| Corroborated executable overflow | 3,936 | 8,208 |
| Identified writable declarations (source counts) | 14,236 | 3,136 |

The two retained journals give the same control and place the adapter
4,272 executable bytes above the direct probe. The declarations row counts
source storage before final placement. With stock occupancy fixed, the
adapter would have to shed 8,208 of its 9,692 additional executable bytes
(84.7%, approximately 85%) to fit. That arithmetic gives a target. Neither
experiment demonstrates an optimisation that achieves it. [Direct journal][direct-journal] ·
[Direct declarations][direct-storage] · [Adapter declarations][adapter-storage]

**Recommended research (R0-03).** Both complete diagnostics exceed the
unchanged stock DIP executable region. Other direct-DIP and separate-service
designs remain open. Reconsider the DIP integration boundary before
implementing a worker. Compare a minimal storage IPC shim at the existing
DIP backing-store interfaces with integration into an existing storage
service. For alternative executable placement, identify source evidence for
the address range, its owner and its lifetime. MLOAD remains an unvalidated
candidate. [Backing-store source study][backing] · [Service placement study][placement]

For each candidate, identify which side must check request bounds, own the
buffers until producer retirement, handle ambiguous completion, and guarantee
safe handback or quarantine. Separately locate the diagnostic challenge,
independent transcript checks and detailed trace publication. Research can
ask which evidence can be collected elsewhere while preserving those
guarantees. Any change to the accepted diagnostic contracts or selection of a
new architecture requires a separate decision. This recommendation grants no
implementation authority. R0 remains open and the hardware recovery gate
remains closed. [ADR 0006][adr] · [Feasibility plan](feasibility-plan.md)

[run]: https://github.com/lloydsmart/wii-netdisc/actions/runs/46146202790
[job]: https://github.com/lloydsmart/wii-netdisc/actions/runs/46146202790/job/140982713679
[artifact]: https://github.com/lloydsmart/wii-netdisc/actions/runs/46146202790/artifacts/15263229513
[workflow]: https://github.com/lloydsmart/wii-netdisc/blob/3ba9ea084fc398a13027a918be9d1c5766672c43/.github/workflows/experimental-adapter.yml
[prepare]: https://github.com/lloydsmart/wii-netdisc/blob/3ba9ea084fc398a13027a918be9d1c5766672c43/scripts/stock_dip_build.py#L43-L118
[collector]: https://github.com/lloydsmart/wii-netdisc/blob/3ba9ea084fc398a13027a918be9d1c5766672c43/scripts/experimental_dip_evidence.py
[policy]: https://github.com/lloydsmart/wii-netdisc/blob/3ba9ea084fc398a13027a918be9d1c5766672c43/scripts/experimental_adapter.py
[build]: https://github.com/lloydsmart/wii-netdisc/blob/3ba9ea084fc398a13027a918be9d1c5766672c43/scripts/experimental_dip_build.py
[inspect]: https://github.com/lloydsmart/wii-netdisc/blob/3ba9ea084fc398a13027a918be9d1c5766672c43/scripts/experimental_dip_inspect.py
[d2x]: https://github.com/wiidev/d2x-cios/tree/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7
[provenance]: https://github.com/lloydsmart/wii-netdisc/blob/3ba9ea084fc398a13027a918be9d1c5766672c43/research/experimental_adapter/README.md#per-file-provenance-and-publication
[stock]: d2x-build-baseline.md#hosted-measurement-25-november-2026
[direct]: experimental-dip-sizing-results.md
[direct-journal]: https://github.com/lloydsmart/wii-netdisc/actions/runs/46073829896/artifacts/15234067228
[direct-storage]: https://github.com/lloydsmart/wii-netdisc/blob/cd9c9357116f9ac927f159060c93546a4d8d8194/research/experimental_dip/README.md
[adapter-storage]: experimental_adapter/README.md#source-layout-and-executable-economy
[adr]: ../docs/decisions/0006-dip-adapter-sizing-link.md
[backing]: r0-01-r0-02-source-investigation.md
[placement]: separate-ios-service-placement.md
