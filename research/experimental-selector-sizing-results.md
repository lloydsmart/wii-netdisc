# First minimal DIP selector sizing result

**Experimentally verified on PC, 29 November 2026 (R0-03).** The complete
ADR 0007 selector, including the ADR 0008 local FRAG contract and ADR 0009
ambiguous-restore refusal, attempted to occupy **8,932 executable bytes**.
GNU ld rejected the link with a **740-byte overflow** of the stock 8,192-byte
region. The matched stock control reproduced the historical executable and
static RAM spans. The no-fit applies to this implementation and link. The
feasibility of the explicit-selector architecture remains open.
[Selector journal][artifact] · [ADR 0007][adr7] · [ADR 0008][adr8] · [ADR 0009][adr9]

## Execution and retained evidence

Owner `lloydsmart` was both actor and triggering actor for the first
`workflow_dispatch` of `Experimental DIP selector sizing` (workflow ID
`434687534`) in `lloydsmart/wii-netdisc` on `refs/heads/develop`. Run number 1,
ID `46273859627`, attempt 1, started at 14:37:34 UTC on 29 November 2026.
Job `measure` (`141380558901`) ran from 14:37:37 to 14:38:23 UTC.
The owner gate passed for the dedicated workflow path and ref, both actors,
repository, attempt, and equality of the event SHA, workflow SHA and owner's
`approved_sha`. The detached checkout check passed. The approved and measured
revision was `e4e47eba2468d4fc9657c1122475fa0e4e04b580` (PR #34 merge).
The journal confirms the checkout SHA, run ID and attempt. [Run][run] ·
[Job][job] · [Measured workflow][workflow]

Provisioning and retrieval succeeded. The paired measurement step failed at
the selector link and the journal recorded `region-overflow`. Evidence selection
and upload succeeded. GitHub records artifact `selector-sizing-evidence-46273859627-1`,
ID `15314654932`, created at 14:38:20 UTC on 29 November 2026, expiring at
14:38:18 UTC on 29 December 2026, for the same run and revision. [Job][job] ·
[Artifact][artifact]

| Independently verified in scratch | Bytes | SHA-256 |
| --- | ---: | --- |
| Artifact ZIP | 7,932 | `59e72d4401a414093472c150944887552724202a55ecc6d6f3a574d74b88222b` |
| Sole ZIP member, `sizing.jsonl` | 29,868 | `8b6f7a73f8059f70444538feb724d6ba17f5bfe27520a7d6f21f50ec77fa266f` |

The retained ZIP matched GitHub's size and digest. Its member passed the ZIP
CRC check (`2706ddf8`). With the measured checkout SHA set, the measured
revision's selector collector validated all 360 records, reported `ready=true`
and reproduced the member byte for byte. The construction and placement
evidence below comes from this structured journal. [Collector][collector] ·
[Selector validation][policy]

## Inputs and matched stock control

The paired build ran as uid 1001 on the hosted Ubuntu 24.04 image `ubuntu24`,
version `20261122.23.1`, with devkitARM r32, ARM GCC 4.5.1, GNU ld
2.20.1.20100303, Make 4.3 and Python 3.12.3. Both builds used fresh
extractions, the same toolchain, stock flags and stock linker regions.
Preparation checked d2x commit `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`,
tree `b8e661b6535beb1d777ac21d25d25623bb5f0668` and committer epoch
`1742677801`. The source tar selects `source/cios-lib`, `source/dip-plugin`
and `stripios_src`. [Pinned d2x tree][d2x] · [`prepare`][prepare]

| Input | SHA-256 |
| --- | --- |
| Selected d2x source tar | `b6c8bd6cbe179a7155879fa3eace86af475fe80146b7bab9f2647f6f2303575c` |
| devkitARM r32 Debian Buster archive | `7ca6fafef13876e2e565b4421e2d240c4532c7f0d15f4ffe1e2ed3c485748cd6` |
| Selector `integration.patch` | `2cd77251d22fc661b09dfea1f3cd5fd5016413706476d9ffd16871ac18d9e010` |

| Patched file under `source/dip-plugin/` | Stock preimage SHA-256 | Selector postimage SHA-256 |
| --- | --- | --- |
| `plugin.c` | `b3ac5b7f9b83069aaf4b6aec353d2b6d023ee95d473df54c6154aed7118221ab` | `75f8b75abacbda82336cbc83e1f37568dacb0b61753cf7ea518151a0ed7053f1` |
| `wbfs.c` | `bff355bfada250fe5b0b512ef7a4306c606dc66aa780346905d4afd92b9b0aba` | `d09e9750396eeaae1c804cbfd6e645debe21920c840eac239ccbe095ccc000ec` |
| `wbfs.h` | `89cb6b5af1a6b564a899d5b253d228109ff659e76fa4c001b378032ce8eeb5e9` | `d164335af19ee7a7f90f123690fe5f311a813accce461a1a97b942016d2d4d86` |

An independent hash of the retained source tar and the approved Git patch
matched the journal. Applying that patch to the three verified preimages in
scratch reproduced every recorded postimage. The toolchain archive identity
comes from the runner's check against the reviewed pin. [`integrate`][build] ·
[Patch and per-file provenance][provenance]

The stock original ELF (84,587 bytes) matched both historical builds at SHA-256
`70623d5af228957d031691e32229b47e5bdc0b950e158d795daaba1125b7e63f`.
The raw 26,399-byte map had SHA-256
`8027064018ade04604e2a8095c8045c627880f2cdf63d8bd10986f25c9b0f8c4`.
Normalising only the toolchain path prefix reproduced the historical map SHA-256
`2edd3b7e30bfef7d4e766222d8c67c681771d4db89101971c83029f9b5c5a1ff`.
The control ELF, map and LOAD extents agreed in both regions. A separate
52-byte table LOAD starts at zero. [Historical stock results][stock] ·
[`control_identity` and `layout`][inspect]

| Control region | Origin | Occupied exclusive end | LOAD file bytes | Occupied bytes | Trailing bytes |
| --- | --- | --- | ---: | ---: | ---: |
| Executable | `0x13800000` | `0x13801a34` | 6,708 | 6,708 | 1,484 |
| Static RAM | `0x13802000` | `0x1383e480` | 828 | 246,912 | 15,232 |

## Complete selector link and construction evidence

The producer recorded `complete-link-invoked` after checking all 12 canonical
DIP compile or assembly argument vectors once each, in serial recipe order.
Their inputs were `config.c`, `dip.c`, `dip_calls.s`, `dma.c`, `fat.c`, `frag.c`,
`main.c`, `patches.c`, `plugin.c`, `sdhc.c`, `start.s` and `wbfs.c`. Each
produced the corresponding `.o`. The producer then matched exactly one final
link with the pinned driver. Its normalised argument vector follows, wrapped
for readability. [`compile_argv` and `record_construction`][policy] ·
[`complete_link`][build]

```text
arm-eabi-gcc -mcpu=arm926ej-s -mthumb -mthumb-interwork -mbig-endian
  -nostartfiles -nostdlib -Wl,-T,link.ld,-Map,dip-plugin.map
  -Wl,--gc-sections -Wl,-static
  config.o dip.o dip_calls.o dma.o fat.o frag.o main.o patches.o
  plugin.o sdhc.o start.o wbfs.o ../cios-lib/cios-lib.a -lgcc -o dip-plugin.elf.orig
```

| Object | Stock bytes | Stock object SHA-256 | Selector bytes | Selector object SHA-256 |
| --- | ---: | --- | ---: | --- |
| `plugin.o` | 4,752 | `a05c423cfd9f6c3cb00a2973fc4f908dcce0dd8c60cd1f9d93fa2e0bc8068df4` | 10,336 | `e66366e44b85949c5f9ae37bc436c5fa2991b2d4e5f6043301adc67c91e23f0b` |
| `wbfs.o` | 2,092 | `7285c9613513efaf594f937c8bce3a832cdf108afcda5d7d1800153ce3ec1f10` | 2,552 | `91db2d803466abc2054110b428e8ee08b7ef6d523f57aea6040c3e6605462de2` |

| Construction evidence | SHA-256 reproduced by the collector |
| --- | --- |
| `plugin.o` compile arguments, source postimage digest and object digest | `fe7cd20cf4a5fb4fb7d2b51772feb85beeee16df6b160116f9ddbf3eaa51c54c` |
| `wbfs.o` compile arguments, source postimage digest and object digest | `1d4819e05dd810f9ef3acaadf743f73832b2cc5f807be083ba62c85726e49a14` |
| Ordered paths, sizes and hashes of the 12 DIP objects followed by `cios-lib.a` | `20f0a5287dc0aeb20430a7adf230b42b6585f95d74f0128f3c6863300670af04` |

The other ten DIP objects with matching size and SHA-256 were `config.o`,
`dip.o`, `dip_calls.o`, `dma.o`, `fat.o`, `frag.o`, `main.o`, `patches.o`,
`sdhc.o` and `start.o`. All 22 recorded `source/cios-lib/` object identities
also matched. Both `cios-lib.a` archives were 68,818 bytes. Their SHA-256
digests were `c0bb423faee32d808b7c1453a2cad6d910fe9f32dfbdf0d0c7aa7ffa7b6eb1d6`
for stock and `2117b0443e91367cf3982ede131aff0f1a478eace92f720e56628a27b7d7492f`
for the selector. The journal establishes the difference only at archive level.
[Journal][artifact] · [`construction_digest` and `link_digest`][policy]

| Relocatable selector object | `.text` bytes | `.data` bytes | `.rodata` bytes | `.bss` bytes | `.comment` bytes | `.ARM.attributes` bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `plugin.o` | 3,614 | 4 | 226 | 136 | 35 | 50 |
| `wbfs.o` | 272 | 4 | 46 | 96 | 35 | 50 |

These are sums of the journal's per-object section rows before link. The
37-entry selector inventory includes the partial 27,705-byte map, SHA-256
`41a29ae86908cb3b0950763c739cf983f274af3b4610a75485bcc8ea33884428`.
That map supplies the attempted placement below. The journal provides no
instruction-level attribution of the whole-link growth. [`partial_objects`][build] ·
[Journal][artifact]

## Attempted executable placement

| Partial-map range | Start | Exclusive end | Bytes |
| --- | --- | --- | ---: |
| `.init` | `0x13800000` | `0x13800014` | 20 |
| Gap before `.text` | `0x13800014` | `0x13800020` | 12 |
| `.text` | `0x13800020` | `0x138022e4` | 8,900 |
| Whole attempted span | `0x13800000` | `0x138022e4` | **8,932** |

The journal classified all three diagnostics as linker `region-range` errors.
Each agrees with the half-open section ranges. [`attempted_ranges` and `overflow`][inspect] ·
[Journal][artifact]

1. GNU ld identified `.text` as the section that would not fit in `exe`.
   Its attempted end, `0x138022e4`, is also the highest executable end.
2. GNU ld reported a **740-byte** region overflow. Subtracting the region's
   exclusive limit, `0x13802000`, from that end gives `0x2e4` (740).
3. GNU ld reported that `.data` overlaps `.text`. All 352 bytes of `.data`,
   `[0x13802000, 0x13802160)`, lie within the same 740-byte executable overrun.
   The overlap therefore adds zero to the overflow count.

## Attempted RAM placement

| Partial-map range | Start | Exclusive end | Bytes |
| --- | --- | --- | ---: |
| `.data` | `0x13802000` | `0x13802160` | 352 |
| `.rodata` | `0x13802160` | `0x13802354` | 500 |
| Gap before `.bss` | `0x13802354` | `0x13802360` | 12 |
| `.bss` | `0x13802360` | `0x1383e4c0` | 246,112 |
| Whole attempted span | `0x13802000` | `0x1383e4c0` | **246,976** |

The RAM extents and gap sum to **246,976 bytes**, 64 above the matched stock
span of 246,912. Against the 262,144-byte region ending at `0x13842000`,
that leaves **15,168 bytes of attempted trailing capacity**. No successful
modified ELF exists. Final RAM occupancy, retained instructions and complete
static fit remain unverified. [Journal][artifact] · [ADR 0007 fit criteria][adr7]

## Comparison and next research question

| Experiment | Occupied or attempted executable bytes | Executable overflow |
| --- | ---: | ---: |
| [Stock DIP][stock] | 6,708 | — |
| [Direct TCP probe][direct] | 12,128 | 3,936 |
| [IPC adapter][adapter] | 16,400 | 8,208 |
| Minimal selector | 8,932 | 740 |

The selector's attempted span was 3,196 bytes smaller than the direct probe's
and 7,468 bytes smaller than the adapter's. Its growth over stock was
8,932 − 6,708 = **2,224 bytes**, against **1,484 bytes** of available executable
capacity. Fitting the complete candidate in the existing region requires
recovering at least **740 bytes**, or **33.3%** of the measured incremental cost.

**Open hypothesis and recommendation (R0-03).** Whether that saving is
achievable while preserving the complete accepted selector contract remains
unknown. The smaller measured deficit warrants considering a bounded
size-reduction investigation. Optimisation or a revised architecture requires
a separate decision. R0 remains open and the hardware recovery gate remains
closed. [ADR 0007][adr7] · [Feasibility plan](feasibility-plan.md)

[run]: https://github.com/lloydsmart/wii-netdisc/actions/runs/46273859627
[job]: https://github.com/lloydsmart/wii-netdisc/actions/runs/46273859627/job/141380558901
[artifact]: https://github.com/lloydsmart/wii-netdisc/actions/runs/46273859627/artifacts/15314654932
[workflow]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/.github/workflows/experimental-selector.yml
[policy]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_selector.py
[collector]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_dip_evidence.py
[prepare]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/stock_dip_build.py#L43-L69
[build]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_dip_build.py
[inspect]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_dip_inspect.py
[provenance]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/README.md#provenance-for-this-patch
[d2x]: https://github.com/wiidev/d2x-cios/tree/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7
[stock]: d2x-build-baseline.md#hosted-measurement-25-november-2026
[direct]: experimental-dip-sizing-results.md
[adapter]: experimental-adapter-sizing-results.md
[adr7]: ../docs/decisions/0007-minimal-dip-selector-sizing-link.md
[adr8]: ../docs/decisions/0008-legacy-frag-caller-contract.md
[adr9]: ../docs/decisions/0009-ambiguous-local-restoration.md
