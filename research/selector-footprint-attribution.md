# Matched selector footprint attribution

The [manual workflow](../.github/workflows/selector-footprint-attribution.yml)
measures final stock placement and attempted selector placement under
[ADR 0010](../docs/decisions/0010-selector-footprint-attribution.md).
The measured input revision is `e4e47eba2468d4fc9657c1122475fa0e4e04b580`.
The dispatch revision identifies the independently reviewed and merged
measurement infrastructure. The [historical sizing result](experimental-selector-sizing-results.md)
describes the original link.

## Local result and placement follow-up

**Experimentally verified locally, owner-supplied aggregate handover (30 November 2026).**
The authorised ADR 0012 matched build reproduced historical stock placement
(6,708 executable and 246,912 static RAM bytes) and attempted selector placement
(8,932 and 246,976 bytes). Both executable ledgers reconciled with zero residual.
Growth was 2,224 bytes and the original executable region overflowed by 740.
Historical archive identity differed. The independent fresh archive equivalence
check passed. The selector link failed. Neither hosted attribution attempt
established reproduction. This account uses only the supplied aggregates.
[Historical link](experimental-selector-sizing-results.md) ·
[Local provenance and disclosure](../docs/decisions/0012-private-attribution-diagnostics.md)

**Optimisation assessment: uncertain.** The reconciled spans explain where
the measured bytes went. They do not establish enough removable bytes to
justify implementing a contract-preserving optimisation. The bounded review
therefore preferred testing one change to placement. [Reduction study](selector-footprint-reduction-study.md)

**Source-verified layout history.** An earlier IOS57 v5918 recipe moved the DIP
boundary and writable physical origin together by 4 KiB while keeping its end
fixed. Upstream subsequently enlarged DIP RAM for FRAG and moved FFSP and ES.
A different five-module recipe for the same base included the proposed low page
in FFSP's declared executable range. Today's 25-content recipe selects six custom
modules, including DIPP at content ID `0x20`. None of the other five declares
either page below. The base-DI hooks take their DIPP destinations from linked
symbols. Startup restores the prior permissions before ordinary DI dispatch.
[Boundary change](https://github.com/wiidev/d2x-cios/commit/f77a78de56479b664a8ba8503c6b02938e5fbb07) ·
[FRAG layout change](https://github.com/wiidev/d2x-cios/commit/c469b0f5fd7168005b034ac759925b6bad90c405) ·
[Historical FFSP layout](https://github.com/wiidev/d2x-cios/blob/765e3650fbdcde8a63e67446c883b2f785d86429/source/ffs-plugin/link.ld#L5-L14) ·
[Associated five-module recipe](https://github.com/wiidev/d2x-cios/blob/765e3650fbdcde8a63e67446c883b2f785d86429/data/ciosmaps.xml#L291-L347) ·
[Selected content map](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302) ·
[Module layouts](separate-ios-service-placement.md#memory-and-execution-contexts) ·
[Hook installation](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/patches.c#L47-L147) ·
[Permission restoration](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/ios.c#L46-L67)

**Projected page use.** StarStruck's module loader rounds memory extents to
4 KiB, zeroes the BSS tail, applies access and domain flags and maps an
uncached alias. This reimplementation supplies a provisional model. The
bounded review found no equivalent page-level witness for original IOS57 v5918.
[Comparator loader](https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/scheduler/threads.c#L678-L732)

| Physical range, exclusive end | Change under the model | Required target evidence |
| --- | --- | --- |
| `[0x13802000, 0x13803000)` | Stock places all initialised data and rodata and the beginning of BSS here. The projected text ends 740 bytes into the page. | Compatible backing and instruction fetch by the live DI caller after hook installation. Account for readers of displaced data and outstanding writers through every alias. |
| `[0x1383f000, 0x13840000)` | Stock RAM ends at `0x1383e480`. Projected RAM ends at `0x1383f4c0`. If the descending startup stack remains the final BSS contribution, its upper 1,216 bytes occupy this new page. | Loader zero-fill and startup stack writes must reach the intended backing. Establish page ownership including the 2,880 bytes of rounding. |

The stock ELF provides the section bounds. The linker puts the startup stack
reservation after conventional BSS and COMMON. Its top and size reach the
loader through the startup record. Only a complete new link could locate the
selector's actual stack. [Stock ELF](d2x-build-baseline.md#original-dip-elf-footprint) ·
[BSS ordering](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/link.ld#L48-L58) ·
[Stack and NOTE](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/start.s#L37-L71)

**Pointer consumers.** USB and SD read the offset and length through the
supplied WFS vectors. The payload has its own destination and can pass on
to controller DMA. FRAG copies the caller's list into linked BSS and uses
a separate DI heap sector buffer. Exact FRAG save/restore lends the filesystem
that BSS address and persists the list bytes. FFSP accesses mode and path
through request vectors. The selector also temporarily publishes a pointer
to a continuation on the calling DI thread's stack. None of these traced
paths requires the old writable origin. [WFS client](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c#L36-L97) ·
[USB handler](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L223-L250) ·
[SD handler](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdhc_server.c#L119-L197) ·
[SDIO DMA](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdio.c#L146-L193) ·
[FRAG initialisation](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/frag.c#L229-L279) ·
[Configuration I/O](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L89-L148) ·
[FFSP handler](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ffs-plugin/plugin.c#L932-L980) ·
[Selector callbacks](experimental_selector/README.md#admission-exclusion-and-handback)

**Unresolved on target.** Neither the reviewed layouts nor the pointer traces
establish physical ownership, effective permissions and domains across ARM and
PPC cached and uncached aliases, coherent external access or the live DI stack
margin. MLOAD requests PPC access to MEM2. A GX pre-reload scan can write by
pattern. The exact writers, duration of IPC/DMA loans and retirement of callbacks
and requests before reuse on reload remain open. A conflicting occupant, required
write into text or incompatible mapping blocks runtime adoption. The evidence
supports a conditional PC-only static experiment under [accepted ADR 0013](../docs/decisions/0013-dip-rebalance-sizing.md).
[MLOAD startup](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/mload-module/main.c#L198-L261) ·
[GX range scan](https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/libs/libruntimeiospatch/runtimeiospatch.c#L112-L150)

## Historical witnesses

Run 46273859627, attempt 1, produced artifact 15314654932. Its sole
`sizing.jsonl` has 360 rows, 29,868 bytes and SHA-256
`8b6f7a73f8059f70444538feb724d6ba17f5bfe27520a7d6f21f50ec77fa266f`.
The hosted artifact expires on 29 December 2026. The reference below came
from a retained copy that passed the measured revision's selector collector
and compared byte for byte with its reserialised output. [Historical artifact](https://github.com/lloydsmart/wii-netdisc/actions/runs/46273859627/artifacts/15314654932)

To reproduce the reference, place the digest-verified file in a private
`dip-sizing-evidence` directory beneath fresh scratch. Use the measured
revision's `scripts` tree and run `python3 -B -m scripts.experimental_selector
collect "$scratch"` with `GITHUB_SHA` set to the measured revision and
`GITHUB_OUTPUT` pointing into scratch. Compare the resulting private
`dip-sizing-public/sizing.jsonl` with the input.

The [inventory manifest](selector-footprint-inventory.json) projects only
`artifact` rows whose paths end in `.o`. Index the rows by side and exact
path, checking that both sides contain the same 34 unique paths. In sorted
path order, encode one array containing path, control length and control
digest. Append the probe length and digest only when its tuple differs.
Serialise each row using Python's default `json.dumps`. The file is an
outer JSON array with one two-space-indented row per line, comma-separated,
and a final LF. Its SHA-256 is
`5c8fc74f099a0a6191eaa86ad08ffce5aa666fd5d483e16d1b18b7889bed1d88`.
The other historical constants come from the accepted ADR and the stock
control verifier. Collection repeats the stock symbol listing using the
distribution-verified reader and checks the bytes against the private journal.

## Execution and collection

After independent implementation review, signed submission and merge,
the owner must separately approve one first dispatch on the exact merged
`develop` SHA. Use **Matched selector footprint attribution** in Actions.
Select `develop` and enter that full lowercase SHA as `approved_sha`.
A later attempt requires fresh approval and a new dispatch.

The first step checks the event, repository, owner, both actors, attempt,
branch, workflow path and both SHAs. Checkout uses the event SHA. The
workflow verifies detached HEAD before provisioning the ephemeral Ubuntu
24.04 runner. The build entry repeats the dispatch and checkout checks,
uses the measured toolchain directory spelling and runs the pinned recipes
unprivileged. The historical paired builder stops before inspecting a
successfully linked selector in attribution mode.

The expected overflow leaves the paired-build step failed. On a
non-cancelled approved checkout the collector reads the actual step
outcomes and revalidates the ordered private journal and scratch witnesses.
Each link has its own canonical serial traces, loose inventory, actual
archive identity, member extraction, resolved libgcc and ordered-input
digest. If an optional separately reconstructed archive is already available
in scratch as `stock-archive-reconstruction.a` or
`selector-archive-reconstruction.a` under `dip-sizing`, the collector checks
its identity independently. The digest of the ordered inputs uses the actual
link archive. Only the stock map receives the historical prefix substitution.

Both serial traces must keep the compile, archive and link recipes in their
verified extraction directories. The collector resolves each map archive
reference against the files loaded from that link directory. Stock and
selector may select different members when their callers explain the
difference. A missing extraction witness leaves fresh equivalence unresolved.
Replay follows the producer's write order through the last witnessed record.
An artifact requires the preceding build-log digest. The DIP construction
records bind the DIP invocations in their extraction directory. The separate
`ordered-recipes` check also requires a complete canonical cios-lib trace.
Unclassified compiler output can leave that check unresolved.

If independent stock `nm` verification is unavailable, the collector checks
the retained listing against its digest and replays its journal writes. It
can publish the already verified stock control and spans. A conflicting
successful reread withholds the file. A failed libgcc path query leaves
runtime-dependent checks unresolved while preserving independently verified
identities. Relocatable inventory replay uses the pinned `size -A` listing.
Identical discard entries can leave individual sections unresolved.

For a tentative COMMON definition, the reader checks whether the indexed
member supplies a qualifying global data definition. Ambiguous resolution
leaves fresh archive equivalence unresolved.
[GNU BFD 2.20.1 archive scan](https://github.com/RTEMS/sourceware-mirror-binutils-gdb/blob/7f56ba6d9c7a2c4b27f54b3cabcb2524611937d3/bfd/elflink.c#L4997-L5018) ·
[Member definition predicate](https://github.com/RTEMS/sourceware-mirror-binutils-gdb/blob/7f56ba6d9c7a2c4b27f54b3cabcb2524611937d3/bfd/elflink.c#L2925-L2964)

## Reading the artifact

The public artifact contains one freshly serialised regular file,
`attribution.jsonl`, capped at 8,192 arrays and 1 MiB, with 30-day hosted
retention. Signed-in users can download and retain it. The ADR specifies
the exact twelve row layouts and dictionary. Source, commands, arbitrary
names, map text, ELF and archive bytes, relocation sites and instruction
data stay in disposable scratch. A validated interruption can produce a short
journal ending in an unresolved result. Each passing executable account
requires contiguous slices through its own independently established high
end. A one-sided account preserves that side's ledger. Signed subtraction
requires both accounts to pass.

When collection fails, the workflow emits one fixed log line. Following
approved dispatch and detached-checkout verification, the possible lines are
`evidence-withheld journal`, `evidence-withheld stock-replay`,
`evidence-withheld selector-replay`, `evidence-withheld comparison` and
`evidence-withheld publication`. Publication covers final validation, file
creation and the readiness handoff. Pre-authorisation and unclassified
failures use `evidence-withheld`. These lines identify an operation only.
Run 46308888520 produced no artifact and its cause remains unknown.
[ADR 0011](../docs/decisions/0011-attribution-failure-diagnostics.md)

Read the final three result fields separately. For example,
`different/pass/reproduced` means an actual archive differs from history,
the fresh containers passed link-equivalence checks, and both recorded
placements reproduced. A different raw selector map leaves the placement
field unresolved even with a matching overflow.

Section and symbol indices are local to one verified object on one side.
The reader uses the ELF section headers, static symbols, mapping symbols and
relocations directly. A zero-sized label witnesses a position. A null
offset or extent carries uncertainty. Each call count covers one role in one
executable input section, including discarded sections. Incomplete coverage
has a null count. Each placement needs a uniquely supported range. A missing
partial-map row leaves the section unresolved.

A call count requires the instruction, relocation, addend and selected
executable entry to agree. A relocated literal load identifies a pool word
only when its target is established. When ld reports a size before relaxation,
the original size identifies candidate input sections and the placed size
accounts for output bytes. The map alone gives no function range through that
transformation. Generated veneer charges require the map's linker owner as
well as a recognised stub section.

Only the disjoint `slice` rows add to the executable spans. With a reproduced
and accounted pair, reviewers can use the following functions on validated
rows in a private Python session:

```python
from scripts.attribution_map import difference, function_ranges, opportunity_bound

cells, residuals = difference(rows, {"stock": 6708, "selector": 8932})
candidates = {("plugin", "command"), ("plugin", "dispatchIoctl")}
exclusive, shared, unidentified = function_ranges(rows, "selector", candidates)
witnessed, upper_bound, assessment = opportunity_bound(rows, candidates)
```

`cells` includes decreases and every zero cell. `residuals` gives both
side totals. An independently justified exclusion from the gross bound
identifies its ledger cell, half-open interval and rationale, including
indirect layout effects. Without those judgments the bound stays open.
A union of 700 witnessed bytes plus 64 potentially relevant bytes leaves
a 740-byte saving uncertain. A complete gross bound below 740 rules it out
for those opportunities. Choosing an optimisation requires independent
interpretation and a separate decision.

## PC validation

Run `python3 -B -m unittest discover -s tests -p 'test_attribution_dip.py' -v`.
The fixtures construct synthetic ELF tables, archives, traces, maps and a
private journal in temporary directories. They simulate the tool queries
at the subprocess boundary. The normal 120-second sizing discovery includes
this suite. Reproduction of the real matched inputs requires a separately
authorised measurement. R0 remains open and the hardware
recovery gate remains closed.

The separate [private diagnostic procedure](private-attribution-diagnostics.md)
covers the local build approval, proposed Docker commands and read-only replay
under ADR 0012.
