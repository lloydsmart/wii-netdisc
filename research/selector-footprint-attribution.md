# Matched selector footprint attribution

The [manual workflow](../.github/workflows/selector-footprint-attribution.yml)
measures final stock placement and attempted selector placement under
[ADR 0010](../docs/decisions/0010-selector-footprint-attribution.md).
The measured input revision is `e4e47eba2468d4fc9657c1122475fa0e4e04b580`.
The dispatch revision identifies the independently reviewed and merged
measurement infrastructure. The [historical sizing result](experimental-selector-sizing-results.md)
describes the original link.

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
this suite. Only a separately authorised hosted measurement can test
reproduction of the real matched inputs. R0 remains open and the hardware
recovery gate remains closed.

The separate [private diagnostic procedure](private-attribution-diagnostics.md)
covers the local build approval, proposed Docker commands and read-only replay
under ADR 0012.
