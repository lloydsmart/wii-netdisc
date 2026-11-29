# ADR 0010: Attribute the matched minimal DIP selector footprint

- Status: Accepted
- Date: 2026-11-29
- Decision owner: Lloyd Smart
- Basis: [Merged footprint reduction study][study] and [first selector sizing result][result]

## Question and decision

Which parts of the unchanged selector account for its 2,224 bytes of
executable growth, and can the evidence justify considering a change large
enough to recover 740 bytes? The decision covers one PC-only repeat of the measured pair.
Associate functions with executable input sections in the two changed objects,
then account for the rest of each executable span. Measure stock final placement
and selector attempted placement. A comparison can reproduce the overflow and
still leave the optimisation question unresolved.

**Experimentally verified on PC, run 46273859627, attempt 1.** Stock linked.
The selector reached its complete link and overflowed. Its four largest
`plugin.o` text sections totalled 2,672 bytes *before link*. The journal kept
section families and sizes but dropped their suffixes. Neither their order nor
the linked stock symbol sizes identify the corresponding selector functions.
That journal cannot answer the question retrospectively. The accepted selector
contract includes both amendments. [Sizing result][result] · [Study][study] ·
[ADR 0007][adr7] · [ADR 0008][adr8] · [ADR 0009][adr9]

## Reproduce the historical pair first

The **measured input revision** is `e4e47eba2468d4fc9657c1122475fa0e4e04b580`.
The later **dispatch revision** identifies the reviewed measurement extension.
Use the retained `sizing.jsonl` from run 46273859627, attempt 1, as the
historical reference (29,868 bytes, SHA-256
`8b6f7a73f8059f70444538feb724d6ba17f5bfe27520a7d6f21f50ec77fa266f`).
Check historical tuples against that witness or a reviewed manifest taken from
its digest-verified bytes. A missing reference leaves its check unresolved.
Require the following checks in scratch before interpreting a byte difference.
[Historical journal and verified identity][result]

1. Use fresh stock and selector extractions of d2x
   `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`, tree
   `b8e661b6535beb1d777ac21d25d25623bb5f0668`, epoch `1742677801`.
   Hash the selected source tar (SHA-256
   `b6c8bd6cbe179a7155879fa3eace86af475fe80146b7bab9f2647f6f2303575c`)
   and devkitARM r32 Buster archive
   (`7ca6fafef13876e2e565b4421e2d240c4532c7f0d15f4ffe1e2ed3c485748cd6`).
   Verify the resolved r32 tools, ARM GCC 4.5.1 and GNU ld 2.20.1.20100303.
   Use the measured environment policy, including the date/time definitions,
   C locale, UTC and serial Make recipes without parent overrides.
   [Stock preparation and recipes][prepare] · [Pinned selector compile arguments][policy]
2. Apply the measured `integration.patch` (SHA-256
   `2cd77251d22fc661b09dfea1f3cd5fd5016413706476d9ffd16871ac18d9e010`)
   with zero fuzz on the selector side only. Require all six historical preimage
   and postimage hashes for `source/dip-plugin/{plugin.c,wbfs.c,wbfs.h}` exactly
   as tabulated in the sizing result. Preserve the stock Makefiles, compiler
   and assembler flags, linker script and regions. [Input identities][result] ·
   [Measured patch][patch] · [Integration checks][paired]
3. Require the 84,587-byte stock `dip-plugin.elf.orig`, SHA-256
   `70623d5af228957d031691e32229b47e5bdc0b950e158d795daaba1125b7e63f`,
   and map SHA-256
   `2edd3b7e30bfef7d4e766222d8c67c681771d4db89101971c83029f9b5c5a1ff`
   after **only** the historical toolchain-prefix substitution. Reconcile
   stock allocated sections, map and LOAD file/memory ranges including gaps
   and BSS before preparing the selector. Exclude the separate 52-byte table
   LOAD at zero from both spans.
   [`control_identity` and `layout`][inspect]
4. Verify the following four relocatable files individually by build side,
   historical path under `source/dip-plugin/`, byte length and SHA-256.
   [Historical object identities][result]

| Side | Object | Bytes | Required SHA-256 |
| --- | --- | ---: | --- |
| Stock | `plugin.o` | 4,752 | `a05c423cfd9f6c3cb00a2973fc4f908dcce0dd8c60cd1f9d93fa2e0bc8068df4` |
| Stock | `wbfs.o` | 2,092 | `7285c9613513efaf594f937c8bce3a832cdf108afcda5d7d1800153ce3ec1f10` |
| Selector | `plugin.o` | 10,336 | `e66366e44b85949c5f9ae37bc436c5fa2991b2d4e5f6043301adc67c91e23f0b` |
| Selector | `wbfs.o` | 2,552 | `91db2d803466abc2054110b428e8ee08b7ef6d523f57aea6040c3e6605462de2` |

For each side compare the full loose-object inventory with the corresponding
historical `artifact` rows (`control` for stock, `probe` for selector).
Match the exact path, size and SHA-256 of all 12 objects in
`source/dip-plugin/` and all 22 in `source/cios-lib/`. This includes the
ten DIP objects common to both sides. Reject a missing, extra, duplicate or
substituted object even when both fresh trees agree on it.

Verify the complete canonical serial compiler trace on **both** sides. Check
the cios-lib build and archive recipe against the pin. In each DIP trace,
consume all 12 compiler/assembler driver invocations exactly once, in recipe
order, then the single final link. Check the full argument vectors, trace
boundaries and side-appropriate completion or failure lines. A matching final
command cannot excuse a missing, extra, reordered or unrecognised invocation.
The DIP link object sequence is
`config.o dip.o dip_calls.o dma.o fat.o frag.o main.o patches.o plugin.o sdhc.o start.o wbfs.o`,
then `../cios-lib/cios-lib.a -lgcc -o dip-plugin.elf.orig`. Match the complete
pinned driver and argument vectors, including Thumb/interworking, big endian,
`-Os` and function sections at compilation, and `link.ld`, map generation,
static linking and section garbage collection at link. Recompute each selector
construction digest from its canonical argv, verified source postimage and
fresh object digest. Require the historical `plugin.o` value
`fe7cd20cf4a5fb4fb7d2b51772feb85beeee16df6b160116f9ddbf3eaa51c54c`
and the `wbfs.o` value
`1d4819e05dd810f9ef3acaadf743f73832b2cc5f807be083ba62c85726e49a14`.
[`compile_argv`, `record_construction` and `link_digest`][policy] ·
[`complete_link`][paired] · [Full historical link vector][result]

**Exact historical archive identity.** Hash the actual `source/cios-lib/cios-lib.a`
supplied to each link. Both historical files were 68,818 bytes. Stock requires
SHA-256 `c0bb423faee32d808b7c1453a2cad6d910fe9f32dfbdf0d0c7aa7ffa7b6eb1d6`
and selector requires `2117b0443e91367cf3982ede131aff0f1a478eace92f720e56628a27b7d7492f`.
Record a reconstruction that reaches a historical digest separately, using
only a scratch copy. The identity check for the actual input always uses the
bytes supplied to the link. The historical journal records no cause for the
archive difference. A comparison of fresh files cannot establish that cause.
[Archive identities and construction evidence][result]

**Fresh archive equivalence for linking.** Read both fresh containers.
Verify their archive format, the full ordered member identities (including
duplicate-name occurrences), payload sizes and hashes against the pinned
recipe and the verified loose objects. Resolve each archive symbol-index entry
to its actual member and check the index against the members' indexable
definitions. Compare the symbol-to-member mappings, their order for duplicate
definitions, and all other metadata used by the pinned linker.
Check relevant member extraction and contributions against each link's
references and map. Stock and selector can legitimately select different
members from equivalent archives. Bound any differences **between the fresh
containers** to link-irrelevant metadata. Loose objects alone cannot establish
equivalence. Missing or ambiguous evidence for resolution or relevant member
selection leaves this check unresolved.

Recompute the ordered link-input digest on each side from the actual fresh
paths, sizes and hashes of the 12 DIP inputs followed by the archive actually
used. The historical selector digest is
`20f0a5287dc0aeb20430a7adf230b42b6585f95d74f0128f3c6863300670af04`.
Require equality when its historical inputs match. If the archive digest
differs, retain the fresh digest in scratch and report the historical digest
comparison as a mismatch. A reconstructed archive never enters this digest.
The digest's 13 inputs exclude `-lgcc`. Separately verify the archive selected
by the pinned driver with the measured target flags on each side. Check its
resolved file and bytes against the verified r32 distribution and its path
and selected members against the available map evidence. The historical
journal has no independent binary digest for the resolved libgcc archive.
[`LINK_INPUTS` and `link_digest`][policy] · [Matched link][result]

| Region from origin to highest exclusive end | Capacity | Final stock | Attempted selector | Growth |
| --- | ---: | ---: | ---: | ---: |
| Executable from `0x13800000` | 8,192 | 6,708 | 8,932 | 2,224 |
| Static RAM from `0x13802000` | 262,144 | 246,912 | 246,976 | 64 |

Require the same failed selector link and all three corroborating observations.
The partial map must place 20 bytes of `.init`, a 12-byte gap and 8,900 bytes
of `.text`. The `.text` diagnostic names `exe`, the highest end
`0x138022e4` exceeds `0x13802000` by the reported 740, and the entire
352-byte `.data` overlap lies within that excess. Check the companion
diagnostics and the attempted RAM ranges and gap against the sizing result.
Stock headroom was 1,484 bytes. [Ranges and diagnostics][result] ·
[`attempted_ranges` and `overflow`][inspect]

**Reproduction of historical recorded placement.** Require the stock original
ELF and historically normalised stock map, all historical loose-object tuples,
both selector construction digests, verified fresh archive equivalence and
libgcc resolution, both ordered traces and links, and the corroborated overflow
and region spans above. Also require the raw selector
`source/dip-plugin/dip-plugin.map` from that failed link, **27,705 bytes**,
SHA-256 `41a29ae86908cb3b0950763c739cf983f274af3b4610a75485bcc8ea33884428`.
Run with the historical path spelling as seen by the linker, including the
toolchain under `$RUNNER_TEMP/dip-sizing/devkitARM` in the measured workflow.
Hash the map as emitted. Only the stock control uses prefix substitution.
If the path spelling or the raw identity cannot be reproduced, leave
historical placement unresolved, even with matching totals and diagnostics.
A path rewrite or a hypothetical reconstructed map supplies no witness.
[Selector map identity][result] · [Measured working directory][workflow] ·
[Toolchain extraction][prepare]

When these prerequisites pass, the maps establish historical recorded
placement even if the fresh archive hashes differ from history for an unknown
reason. Report exact historical link-archive reproduction separately. Run ID,
runner image revision, uid, incidental scratch paths and log hashes can vary.
Validate the new run against its own workflow and environment.

## Accepted publication allowlist

Produce one structured Actions artifact containing **only `attribution.jsonl`**.
The table specifies every permitted row and field, in order. Row tags and
enumerations are project-defined. `side` is `stock` or `selector` and
`object` is `plugin` or `wbfs`. Input identifiers are scoped by that pair
and its verified digest. A section index refers to the ELF section header
table. A symbol index refers to the object's single verified static symbol
table. Neither index is comparable across objects or builds.

| Row and fields in order | Source and reason for disclosure |
| --- | --- |
| `run(version, measured_sha, dispatch_sha, run_id, attempt)` | Version 1, the fixed input revision above, the verified detached checkout, hosted run ID and attempt 1. Binds evidence to the inputs and the owner's dispatch. |
| `check(test, state)` | Recomputed private evidence at each checkpoint below. Reports which reproduction obligations passed or stopped without exposing inputs, command lines or diagnostics. |
| `control(slot, sha256)` | The two independently matched historical digest slots `original-elf` and `normalised-map`. Identifies the successful stock reference. |
| `object-id(side, object, bytes, sha256)` | The four verified files in the table above. Identifies precisely which relocatable supplied a section or symbol. |
| `span(side, region, bytes)` | Stock ELF/map/LOAD or corroborated selector partial-map high end minus origin, for `exe` or `ram`. Supplies the denominator and RAM reproduction check. |
| `output(side, output, origin_offset, bytes)` | Start relative to executable origin and size of `init` or `text`, from the corresponding final or attempted layout. Anchors output-relative coordinates and intervening gaps. |
| `section(side, object, index, family, bytes, disposition)` | Object section header supplies index, restricted family and input size. Map evidence supplies disposition. Allows comparison of named and unnamed executable inputs, including discarded ones. |
| `symbol(side, object, index, symbol_index, function_id, form, input_offset, bytes)` | Object symbol table and enclosing section supply identity, section-relative value and reported extent. The finite dictionary below is the only source of public function names. Shows potential ownership and overlap. |
| `call-reloc(side, object, index, role, coverage, count)` | The verified input relocation table, its linked symbol table and the containing executable section identify direct-call references to two reviewed gates in `plugin.o`. The aggregate lets reviewers compare their distribution by section without publishing individual sites. |
| `place(side, object, index, input_offset, output, output_offset, bytes)` | A uniquely matched map contribution from this input range to a final stock or attempted selector output range. Offsets are relative to the named input and output sections. Supports the input-to-output join. |
| `slice(side, origin_offset, bytes, owner, content)` | Disjoint executable ranges reconstructed from output boundaries, input contributions and supported classifications below. Allows whole-span subtraction and exposes residuals. |
| `result(state, reason, historical_archives, fresh_equivalence, historical_placement)` | Terminal summary of the checks below. Distinguishes the identities of the actual archive inputs, equivalence of the fresh containers and reproduction of recorded placement even when attribution stops. |

For `check`, require exactly one row per reached test. Its state is `pass`,
`mismatch` or `unresolved`. Omit unreached tests. The following list is exhaustive.

| Check tests | What a pass establishes |
| --- | --- |
| `inputs`, `stock-layout`, `four-objects`, `inventory` | Pinned inputs, patch and environment, historical stock control and spans, the four side-specific object tuples, and the complete per-side historical loose-object inventories, respectively. |
| `stock-archive`, `selector-archive` | The actual link input on that side matches the corresponding historical archive size and SHA-256. |
| `stock-archive-reconstruction`, `selector-archive-reconstruction` | Optional separate copy matches that side's historical archive identity. This check cannot satisfy either actual-input check. |
| `archive-members`, `libgcc` | The fresh cios-lib containers are link-equivalent with relevant selections verified. Both resolved libgcc inputs agree with the pinned toolchain and map evidence. |
| `ordered-recipes`, `selector-construction`, `ordered-link` | Both complete canonical serial traces pass, both selector construction digests match history, and both full ordered links and their actual input digests verify, respectively. |
| `selector-link-digest-history` | The digest computed from the actual selector link inputs matches the historical ordered digest. |
| `selector-overflow`, `selector-partial-map` | The failed step, complete link, companion diagnostics and attempted ranges corroborate overflow. The raw selector map separately matches its historical path spelling, size and SHA-256. |
| `historical-placement`, `stock-account`, `selector-account` | All placement-reproduction prerequisites above pass. Each respective executable ledger reconciles against its own placement evidence. |

Derive the last three `result` fields independently. `historical_archives`
is `exact` if both actual-input checks pass, `different` if either mismatches,
otherwise `unresolved`. `fresh_equivalence` repeats the `archive-members`
state, defaulting to `unresolved` if unreached. `historical_placement` is
`reproduced` only on a passing `historical-placement` check, otherwise
`unresolved`. Thus `different/pass/reproduced` reports map-level reproduction
with different archive input bytes. Even `exact/pass/unresolved` is possible
if the selector map misses its historical digest.

`state` describes attribution. Use `reconciled` for reproduced placement
and both checked accounts with no material coverage limitation, `limited`
for a completed comparison with reproduced placement but missing attribution,
and `unresolved` for an interrupted comparison or unestablished placement.
`reason` is one of
`none`, `interrupted`, `identity`, `construction`, `layout`, `coverage`,
`ambiguous` or `withheld`. Reserve `none` for `reconciled`. A failed
placement prerequisite takes precedence over attribution. Archive identity
and reconstruction are independent findings. A historical ordered digest
mismatch explained by the actual archive digest alone is compatible with
reproduced placement.

For `section`, family is `init`, `text`, `other` or `unnamed` and
disposition is `placed`, `discarded` or `unresolved`. Include all allocated
executable input sections of the four verified objects and any other input
sections from them positively mapped into executable output. In scratch, use
object, section identity, size, map context and extent to match a contribution.
A repeated name, missing name or repeated size cannot break a tie. Cross-check
stock placements against the linked ELF wherever a corresponding symbol or
section boundary survives. Record
`discarded` only on a positive, uniquely matched discarded-input entry.
Absence from a partial map leaves disposition unresolved. Emit placement rows
only for proven ranges. Partial coverage leaves the section unresolved and
the remaining placement unknown. A discarded section has no placement rows.

For `symbol`, publish only defined function symbols and relevant function
labels in those sections. `form` is `reviewed`, `unnamed`, `generated` or
`other`. Match a reviewed definition by exact spelling and object. The complete
dictionary for `plugin` is `DI_EmulateIoctl`, `DI_EmulateCmd`,
`DI_EmulateInitDrive`, `__DI_InitDriveEmulation`, `__DI_ReadUnencrypted`,
`dispatchIoctl`, `forwardIoctl`, `command`, `admits`, `readEnvelope`,
`convertD0`, `outputExtent`, `selectDevice`, `listExtent`, `virtualState`,
`blocked`, `blockedControl`, `saveConfig`, `saveOnce`, `selectVirtual` and
`bindRoot`. For `wbfs` it is `WBFS_Root`, `WBFS_Open`, `WBFS_Close`,
`WBFS_Publish` and `WBFS_Read`. These labels identify the study areas and
existing controls. Emit JSON null for every other function ID. Mark a compiler
helper `generated` only with positive tool evidence. Keep unmatched names,
compiler suffixes, section suffixes and library member names private.
[Measured definitions][patch] · [Selector witnesses][policy] · [Stock WBFS client][wbfs]

Read `st_size` from the actual ELF symbol-table entry. Preserve observed zero
as 0 and use null for an unavailable size. A zero-size label witnesses a
position only. Read the defining section and `st_value` from the same entry.
For a Thumb function decode and clear the state bit (bit 0) **before**
calculating its section-relative byte offset. Check the offset and extent
against the section and use null for an unresolvable offset. Deriving a size
from the next label would lose aliases and invent extents.

Check the complete relevant inventory against the object's ELF symbol table.
Keep each alias and overlapping symbol at its own symbol-table index. A
reviewed function may span several proven fragments. Preserve each placement.
Where symbols share bytes, assign only shared ownership. An omitted or
withheld alias, or an unknown extent that could overlap, blocks exclusive
ownership over the affected range and limits coverage. Inlined work stays
charged to its containing section. A missing standalone symbol cannot
establish an inline relationship. [Arm ELF symbol values and mapping symbols][armelf]

For `call-reloc`, `object` is fixed to `plugin`. For each side and each
inventoried allocated executable input section of that object, use its
section-header `index` and one row per role. The two roles are
`running-title-check` for references to `Stealth_CheckRunningTitle` and
`es-save-gate` for references to `Stealth_CheckEsRequest` in the measured
DIP input. These roles follow the gates in the pinned dispatcher and patch.
They describe direct-call relocations in an input section, including one
later discarded. They establish neither executed calls, final retained paths
nor removable bytes. [Stock dispatcher and save gate][dispatcher] ·
[Measured patch][patch] · [Gate definitions][gates]

In scratch, follow the relocation section's target section and linked symbol
table. Require an in-bounds site and an ARM/Thumb relocation kind and instruction
form that establish a direct call under the pinned ABI (for example,
`R_ARM_THM_CALL` on a Thumb BL). Resolve the symbol reference to the exact
gate entry, accounting for its addend. Data/address references, plain jumps
and indirect calls contribute zero. An ambiguous type or target that could
change the count makes coverage incomplete. Recompute each count from
distinct witnessed relocation sites, rejecting duplicate or conflicting
entries and any wrong section, side or role. Cross-check the section parent
and the object identity. [Arm call and jump relocations][armelf]

`coverage` is `complete`, `incomplete` or `unavailable`. Only a complete
inspection of the section's relocation and symbol evidence permits a numeric
count, including an observed 0. Use `incomplete` for partial or ambiguous
evidence and `unavailable` when the required evidence cannot be inspected.
Both require a null count and a coverage limitation. A missing row never
means zero. The public fields exclude call-site offsets, raw relocation types
and operands, addends, target-symbol indices and arbitrary target names.

Accept only fixed-arity arrays. Indices and call-relocation counts are unsigned
16-bit integers, offsets and byte counts unsigned 32-bit integers, and the
hosted run ID a positive unsigned 64-bit integer. Use checked, half-open
range arithmetic and reject out-of-bounds values, floats, booleans and
duplicate identities.
Only `symbol.input_offset`, `symbol.bytes`, `symbol.function_id` and
`call-reloc.count` admit null under their respective rules.
SHA fields use exactly 40 (commit) or 64 (SHA-256) lowercase hexadecimal
digits and must match their specified sources. Cap the single file at 1 MiB
and 8,192 rows. If a bound prevents faithful reporting, mark coverage limited
or withhold the file. Never truncate into an affirmative result.

## Reconcile each span before subtracting

1. Construct two independent ledgers of half-open ranges from executable
   origin to highest exclusive end. For each side reconcile the output ranges
   to the observed span, including gaps. The `side` determines the placement
   basis throughout. Only stock has a linked ELF with final section and LOAD
   bounds. A relocatable supplies input sizes and symbol positions. The failed
   selector map supplies only the attempted placements it actually identifies.
2. Project positively matched inputs into output coordinates. Check each
   source and destination range, the section size and the correspondence
   of offsets. If a linker transformation obscures that correspondence, keep
   only the proven facts. For the remaining objects resolve object or archive
   membership in scratch. Charge a library helper only where the map identifies
   a selected member's contribution. The presence of a member in an archive
   establishes no placed bytes.
3. Partition each span at evidenced contribution, output and content
   boundaries. `owner` is exactly `plugin`, `wbfs`, `other-dip`, `cios-lib`,
   `libgcc`, `linker` or `unknown`. `content` is exactly `input`,
   `embedded-data`, `literal-pool`, `veneer`, `fill`, `alignment-gap` or
   `residual`. Use `input` for placed payload of undifferentiated content.
   Classify data or a literal pool only over an evidenced subrange, for example
   a mapped data interval with a corroborating literal reference for a pool.
   Charge an identifiable linker-created interworking stub as `linker/veneer`.
   Charge explicit map fill once, and an alignment gap only when the neighbouring
   boundaries and alignment account for it. Give uncovered or ambiguously owned
   bytes a residual slice. Where only function ownership is ambiguous, retain
   the proven object owner. Coalesce adjacent slices with the same owner/content
   inside each output or gap. Reject duplicate or contradictory contributions.
4. **Only slice lengths add to the span.** The section, symbol and placement
   tables describe those same bytes. For a function estimate intersect its
   proven input ranges with placements, then take the union in output
   coordinates. Show shared and unidentified ranges separately. A pool inside
   a function is already charged to its object. A veneer, fill row or alias
   earns no second charge. Ordinary RAM `.rodata`, BSS, the separate table
   and the overlapping RAM output add zero to the executable account.
5. Require contiguous disjoint coverage of `[0,6708)` and `[0,8932)`
   separately. Then subtract stock from selector for **every** owner/content
   cell, including decreases and residual. Signed cell deltas must total
   **2,224**. Show residual bytes on each side even if their delta is zero.
   If only a residual closes a known span, report that limit explicitly.
   A missing high end precludes reconciliation. A balanced sum cannot validate
   an unsupported function name or placement.

## How the evidence would guide a later decision

**Hypotheses from the merged study.** Inspect the following placed ranges on
both sides. Compare the cost of the enclosing paths with the stock work and
selector checks that must survive. The granularity may stop at a dispatcher.
[Ranked opportunities, fixture obligations and stop criteria][study]

| Study target | What the comparison could narrow |
| --- | --- |
| 1. Forwarded envelope and dispatch tails | Locate the two dispatchers, forwarding setup and common tails where separately visible. Preserve the one-shot same-thread continuation, exact output extent, callbacks and local case effects. |
| 2. Decode each read once within the admitted invocation | Locate read validation and conversion around the inner command. Outer and actual inner loans, both additions and both D0 bounds still require checks. |
| 3. Carry checked setter fields into local execution | Locate device and FRAG-list validation alongside forwarding. Preserve legacy indirect-list admission, exact result extent and original envelope. |
| 4. Publish refusal once and share the blocked-state test | Locate state publication, first-drive restore, guards and exact saves. Preserve the mixed local tuple, terminal refusal, writer exclusion and independent FFS setup. |
| 5. Share old-fd closure and checked root selection | Locate close, lookup, binding and their callers across both objects. Distinguish old-close failure from cleanup of a failed new acquisition. Preserve signed results and commit ordering. |
| Additional running-title check in ten command cases | Compare the two role counts by containing input section and check its placement on each side. The ten source cases predict no particular relocation count. Preserve the exact opcode set, diagnostic names, denial through `handle_cmd` and the separate ES gate on SAVE_CONFIG. |

Consider ranks 1–3 as one dispatch/admission candidate. Count the union once
where the same dispatcher, setter or read range appears in multiple rows.
Apply the same rule to the failed-open transition shared by ranks 4 and 5
and to title checks inside `command`. Exclude positively discarded input.
Report the witnessed union of candidate ranges in selector output coordinates,
with shared ranges counted once. To bound all potentially affected existing
executable bytes, also include every unresolved range that could contribute,
including indirect layout effects. Justify exclusions from that upper bound
using the ledgers. If those ranges cannot be bounded, leave the bound open.

For example, 700 witnessed candidate bytes plus 64 disjoint unresolved bytes
that might be relevant give a gross upper bound of 764 bytes if all other
ranges can be excluded. The 740-byte question remains **uncertain**. Only a
defensible upper bound below 740 rules out that saving for the scoped
opportunities. Even a complete union measures existing cost. Achievable net
savings depend on mandatory surviving checks and stock work, shared code and
interactions between opportunities, including calls, spills, literal pools,
veneers and alignment changes.

Recommend a separate candidate decision only if a coherent contract-preserving
net saving of at least 740 bytes remains plausible after those costs, preferably
with margin. If a recommendation relies on double counting, or unresolved
bytes or surviving work could decide the threshold, record the uncertainty
and stop the recommendation. Placement remains a separate owner decision.

## Provenance, audience and retention

The earlier review covers the three-file patch, including upstream
GPL-3.0-or-later notices and project GPL-3.0-only additions. The linked inputs
have a different provenance. The DIP Makefile and linker script lack individual
notices. The cios-lib inventory includes GPL-2.0-or-later interfaces, GPLv2
notices, a file without a file-level notice and a conditional grant. Toolchain
runtime inputs also require consideration. The patch review grants no blanket
permission to disclose additional linked output. [Per-file review][rights] ·
[Project licence](../../LICENSE) · [GPLv3, sections 5–6][gpl]

The accepted disposition covers the complete dictionary, fields, enums and
joins in the allowlist. Object identities paired with symbol indices can
identify otherwise unnamed symbols. Relative placements and the known region
origins can reconstruct addresses. The two role counts reveal which input
sections reference each gate, including where those sections can be joined
to functions and attempted placements. Their justification is the narrow
comparison of the running-title check with the separate ES-save gate in the
reviewed public inputs. The accepted disclosure is the per-section aggregate
and its coverage. Other contributors retain only their accounting classes.

The owner accepted these combined disclosures. Where information must be
withheld, suppress the identifying join, including dependent rows, and report
the coverage loss as `limited/withheld` when placement is reproduced. A null
function ID alone still leaves an object-hash/symbol-index join. Check the
remaining fields together for the same disclosure and for misleading claims,
including inferred exclusive ownership. Withhold the whole artifact if a
faithful permitted subset cannot be produced. Report the limitation using
the fixed status below. Expanding the dictionary, fields, audience or
retention needs a new owner decision.

The intended readers are the owner and independent research reviewers.
This repository is public. **Any signed-in GitHub user may download the
artifact** during its **30-day** hosted retention period. Downloaders can
retain their copies after GitHub's hosted copy expires. Use the same single
allowlisted filename for honest partial results. Upload only a freshly
reserialised, validated regular file from an isolated output directory. Keep
source extracts, raw stdout/stderr and logs, maps, objects, archives, binaries,
disassembly, instruction bytes and literal contents in disposable runner
scratch, including the raw relocation and symbol evidence. No arbitrary
extracted text in artifacts, console output, summaries or error messages.
No secondary sizing journal upload, cache, release,
repository copy or automatic publication of an interpretation. If the whole
file is withheld, the workflow may report the fixed status `evidence-withheld`.
[Historical publication and retention][workflow] · [GitHub artifact access][access]

## Measurement boundary and synthetic PC acceptance

The separately authorised implementation would use a dedicated manual workflow at
`.github/workflows/selector-footprint-attribution.yml` and a project-owned
reader/collector limited to this pair, its ELF32 big-endian ARM inputs and
its pinned GNU ld map format. Reuse preparation, paired build, selector
construction checks, overflow validation and ordered journal validation in
scratch. The historical `partial_objects` drops section suffixes and the
output-section parser skips input rows. Read section and symbol tables and
the necessary map entries directly. Read the scratch outputs of the same
pair even when its expected selector link fails. For corroborated overflow
require successful provisioning and retrieval, a **failed** paired build
step and the private `region-overflow` verdict. After that failure allow the
collector to validate and publish evidence on the approved, non-cancelled
run. Successful collection leaves the build step failed. A failure exit
alone cannot establish overflow. If the selector link unexpectedly succeeds,
stop the attribution build as unresolved **before** invoking the legacy
linked-selector inspector or requesting its whole-ELF disassembly. Preserve
only a valid journal prefix and the actual step outcomes for that stop.
Do not relink to manufacture a selector ELF, add debug
or map flags, change placement, or alter the historical workflow, selector
patch, journal schema, fixture or verdicts. [Paired build][paired] ·
[Output parser][footprint] · [Collector][collector] · [Implementation scope][implementation]

Validate the closed schema, references and cross-row claims before upload.
Check the private journal against the actual stage/step outcomes. Recompute
the affirmative identities, complete section and symbol inventories, ranges,
dispositions, relocation counts, placements and ledgers against read-only
scratch evidence. A syntactically valid or internally balanced assertion
alone cannot pass. Bind the first `run` row to the approved checkout and require
exactly one terminal `result` row. Validate check prerequisites, unique
parent rows, a measured witness for every positive child row and completeness
for each observed zero or exclusive ownership claim. Derive every terminal
field from the validated checks, including material coverage omissions.
An interrupted private journal may yield only independently established facts
through its last supported stage. Contradictory or fabricated affirmative
evidence fails collection. These checks depend on a faithful runner and trace.

| Synthetic PC fixture | Required result |
| --- | --- |
| Historical inventory and construction | Accept both correct sides. Fail on swapped side or path, wrong size or any one of the four object hashes, stock ELF, normalised stock map, source pre/postimage or either construction digest. Give both fresh sides the same historically wrong common DIP object, then a wrong cios-lib object. Each fails inventory and leaves historical placement unresolved. |
| Canonical recipes and resolved inputs | Drop, duplicate, substitute or reorder a compiler invocation on either side while keeping the final link text intact. Mutate a link argument, substitute the resolved libgcc, or compute the ordered digest using a reconstructed archive. Each fails construction. |
| Archive equivalence | Identical member payloads with an altered index mapping a symbol to a different member fail fresh equivalence. Exercise changed format, member content and order, and an unexplained relevant selection. Accept a proved link-irrelevant difference between fresh containers and explained side-specific member selection. |
| Historical archives and placement | When all placement prerequisites pass, exact actual archives give `exact/pass/reproduced`. With a historically different actual selector archive and the correct recomputed fresh digest, require `different/pass/reproduced` and a historical ordered-digest mismatch. Matching a historical digest on a separate reconstructed copy leaves that outcome intact. |
| Input and symbol identity | Exercise one-to-many and many-to-one joins, same-named and unnamed sections, overlapping symbols, aliases and an unlisted helper. Decode an odd Thumb function value before ranging. Distinguish actual zero `st_size` from an unavailable size. Omit an alias while claiming the common bytes are exclusive and reject the claim even if totals balance. Preserve uncertainty about inlining. |
| Direct-call relocations | On both sides mix direct calls to the two gates, a data reference and a plain jump to a gate. Check independent per-section role counts, a complete zero, and null for incomplete or unavailable evidence. Reject role/side/section swaps, missing or duplicate rows presented as complete, repeated sites, fabricated counts, false zeros and raw operands or target names. |
| Partial map and workflow | Accept a uniquely matched discarded entry. Omit, truncate or ambiguously match an input contribution and retain uncertainty. Change path spelling in an otherwise equivalent selector map while preserving extents and overflow. Historical placement stays unresolved. On unexpected link success assert zero requests for whole-ELF disassembly. Accept validated collection after the expected failed build. Reject a successful build step paired with `region-overflow` and any overflow claim lacking corroboration. |
| Whole-span accounting | Include a selected library member, an unselected member, veneer, pool inside a function, explicit fill, alignment gap and residual. Reconcile each side and signed growth once. Reject duplicate placements, crossing ends, overlaps in the additive ledger and gaps disguised as padding. |
| Saving bound | With 700 witnessed candidate bytes and 64 additional potentially relevant bytes, require uncertainty. With an independently complete gross bound of 700, rule out a 740-byte reduction for those opportunities. A union of 764 existing bytes alone cannot establish 740 bytes of achievable savings. |
| Honest interruption and false claims | Accept an observed prefix after a real stop. Reject a finalised result before prerequisites, a placed/discarded claim without its witness, a stock/selector basis swap, a fabricated function at a real offset, or two false classifications that preserve the totals. |
| Publication | Reject unknown keys/tags, arbitrary names, free text, wrong types, unbounded indices, extra files, symlinks, and injected source, log lines, maps, instruction or literal data. Withhold an identifier still recoverable by joining rows, then verify that the identifying join disappears and coverage is limited, or the entire file is withheld. Check public output and uploads on failure as well as success. |

## Approval and consequences

1. Independent re-review of the measurement contract and the combined
   publication disclosures is complete.
2. On 29 November 2026 Lloyd Smart explicitly accepted both decisions.
   - **Measurement.** The unchanged matched pair, all 34 historical loose
     objects per build, the separate actual and reconstructed archive checks,
     fresh equivalence and historical placement requirements, whole-span
     accounting and conservative savings assessment are accepted as reviewed.
   - **Provenance and publication.** The exact twelve record types, 21 plugin
     and five WBFS identifiers, restricted direct-call counts, fields, enums,
     combined disclosures and withholding rules are accepted. This covers
     one validated `attribution.jsonl` including honest partial evidence,
     up to 1 MiB and 8,192 records, accessible to any signed-in GitHub user
     for 30 days. Downloaded copies may persist. Raw evidence stays in scratch.
3. Submit the owner-GPG-signed ADR through the usual PR to `develop` and
   merge the reviewed decision. Verify the signature and signing fingerprint.
4. Obtain separate authorisation for the PC-only measurement extension and
   its synthetic acceptance tests.
5. Independently review the implementation, fixtures and collector against
   this contract. Submit the reviewed implementation with the owner's GPG
   signature and verify its fingerprint.
6. Merge the reviewed extension into `develop` and identify its exact merged SHA.
7. Before compiling either ARM input, require fresh owner approval for **one
   first manual dispatch at that SHA**. Require `workflow_dispatch` in
   `lloydsmart/wii-netdisc`, repository owner, actor and triggering actor
   all `lloydsmart`, `refs/heads/develop`, the exact dedicated workflow
   path on that ref and attempt 1. Match the full lowercase 40-hex
   `approved_sha` to the event and workflow SHAs. Use immutable action pins,
   read-only contents permission and checkout of the event SHA without
   persisted credentials. Verify detached HEAD equals the approved SHA
   before provisioning, and recheck the dispatch and checkout at build entry.
   Run builds unprivileged. A retry requires a new approval and dispatch.
   Push, PR and merge cannot trigger this measurement. [Owner gate precedent][workflow]
8. Independently interpret the resulting artifact, including residuals and
   overlaps, before recommending or declining a later candidate.

Continuing from source estimates alone leaves the 740-byte decision unsupported.
Changing linker regions would ask a different question about address ownership,
lifetime and safe entry. Either an optimisation or a placement change requires
a separate decision. A later fit claim would need a successful complete matched
link, ELF/map/LOAD agreement in **both** regions and independent review of
retained instructions from both dispatchers and first-drive initialisation.
Attribution alone establishes neither static fit, retained-instruction
correctness nor runtime feasibility. **R0 remains open. The hardware recovery
gate remains closed.**

[study]: ../../research/selector-footprint-reduction-study.md
[result]: ../../research/experimental-selector-sizing-results.md
[adr7]: 0007-minimal-dip-selector-sizing-link.md
[adr8]: 0008-legacy-frag-caller-contract.md
[adr9]: 0009-ambiguous-local-restoration.md
[implementation]: ../../research/experimental_selector/README.md
[rights]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/README.md#provenance-for-this-patch
[prepare]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/stock_dip_build.py#L43-L119
[policy]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_selector.py
[patch]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/research/experimental_selector/integration.patch
[dispatcher]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L221-L673
[gates]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/stealth.c#L28-L53
[wbfs]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c
[inspect]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_dip_inspect.py
[paired]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_dip_build.py
[collector]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/experimental_dip_evidence.py#L133-L200
[footprint]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/scripts/dip_footprint.py#L29-L66
[workflow]: https://github.com/lloydsmart/wii-netdisc/blob/e4e47eba2468d4fc9657c1122475fa0e4e04b580/.github/workflows/experimental-selector.yml
[armelf]: https://github.com/ARM-software/abi-aa/blob/c51addc3dc03e73a016a1e4edf25440bcac76431/aaelf32/aaelf32.rst
[gpl]: https://www.gnu.org/licenses/gpl-3.0.en.html
[access]: https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts
