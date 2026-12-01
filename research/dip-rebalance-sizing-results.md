# DIP rebalance sizing results

**Date:** 2026-12-01

**Decision:** [ADR 0013](../docs/decisions/0013-dip-rebalance-sizing.md)

**Target:** Original Wii, IOS57 v5918

**Verdict:** Successful static fit

## Provenance

The isolated local Linux matched measurement used:

- Tooling revision: `17215b3893e78ea63d74ff1df73bc49f0ee4c015`
- Measured selector revision: `e4e47eba2468d4fc9657c1122475fa0e4e04b580`
- Upstream d2x revision: `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`
- Selected source archive SHA-256: `b6c8bd6cbe179a7155879fa3eace86af475fe80146b7bab9f2647f6f2303575c`
- devkitARM r32 distribution SHA-256: `7ca6fafef13876e2e565b4421e2d240c4532c7f0d15f4ffe1e2ed3c485748cd6`
- Selector patch SHA-256: `2cd77251d22fc661b09dfea1f3cd5fd5016413706476d9ffd16871ac18d9e010`
- Native fixture SHA-256: `b1e3020aea5ee098e1d540ff04738a04d76935e130b2130148fb1884aa8c91cd`
- Historical inventory SHA-256: `5c8fc74f099a0a6191eaa86ad08ffce5aa666fd5d483e16d1b18b7889bed1d88`
- Original linker-script SHA-256: `3f55779ff848e5330dc99a9720bd8bb9432ed4b6a8d6e31969aff4806d1d0055`
- Rebalanced linker-script SHA-256: `0d6a07e22e6d264027b7cacd33f75e51e5c9f3b37bb19e80ae5468ab139a884e`

## Measured results

| Input | Executable occupied | Executable margin | Writable occupied | Writable margin |
| --- | ---: | ---: | ---: | ---: |
| Stock control | 6,708 | 1,484 | 246,912 | 15,232 |
| Rebalanced selector | 8,932 | 3,356 | 246,976 | 11,072 |

All quantities are bytes.

The historical stock ELF and normalised map reproduced. Both extractions matched their historical loose-object inventories and ordered recipes. Fresh archive byte identities differed from history, but fresh link equivalence was established.

The complete selector linked within the rebalanced regions. Both occupied spans matched their projections exactly.

## Independent review

Independent inspection reconciled the original ELF, map, converted LOADs, startup metadata, allocated contributions and relocated references.

The ordinary LOAD extents remained disjoint and within the existing envelope under provisional 4 KiB rounding.

The independent retained-instruction review established every required static path under ADRs 0007, 0008 and 0009, including the unchanged `WBFS_Read` implementation, calling conventions and nested continuations.

No incompatible static placement, lost required behaviour or unresolved required static path was identified.

## Conclusion

The complete reviewed selector achieves successful static fit under the one-page rebalance. No selector source optimisation was required.

This establishes static feasibility only. It does not establish runtime feasibility, installation safety or target memory ownership.

Runtime adoption remains conditional on establishing IOS57 v5918 mapping, physical backing, permissions, alias and cache coherence, live base-DI stack margin, and safe retirement of outstanding work.

R0 remains open. The hardware recovery gate remains closed.
