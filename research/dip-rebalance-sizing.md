# Private DIP rebalance sizing

[ADR 0013](../docs/decisions/0013-dip-rebalance-sizing.md) covers one matched local pair.
The tooling uses the historical selector revision, source and distribution pins,
serial recipes and compiler path. The stock extraction keeps its original script.
In the selector extraction three CRLF-terminated lines change. The executable
region gains one page, the writable VMA and physical origin both move to
`0x13803000`, and the writable region loses one page. The exclusive envelope end
is `0x13842000`. The verified 989-byte script has upstream Git blob
`495763a3805e86ae6cd9096012a87d02912ede81`. Its SHA-256 before and after are
`3f55779ff848e5330dc99a9720bd8bb9432ed4b6a8d6e31969aff4806d1d0055` and
`0d6a07e22e6d264027b7cacd33f75e51e5c9f3b37bb19e80ae5468ab139a884e`.
[Byte edits and construction witnesses](../scripts/rebalance_pair.py)

## Preparation proposal

The owner independently reviews the implementation, signs and verifies its
submission, and merges it to develop before considering preparation. Verify the
merged SHA on the remote and the local remote-tracking ref. The proposal uses
unprivileged Linux/amd64 Docker and the existing Ubuntu 24.04 derivative at
`sha256:e9e16c61ea044ea620807493e57f40d165265fb16845747ba71a06bfaabf0167`.
Review the cached base and derivative provenance and inventory independently.
Approve the exact host, revision, image, fresh path, commands, implementation
session and independent reviewer individually. The owner controls access on the
host. A session label records that decision. Sessions sharing a Unix account
depend on the owner and session environment to enforce it.

Run the following Bash commands from the checkout **after preparation approval**.
Substitute the actual reviewed SHA and authorised session identities. The
launcher comes directly from that commit. It reserves the mode-0700 root
exclusively. It records the image inspection, Docker version and preparation
logs and retrieves the two public inputs into its own input directory. The
preparation container has bridge networking for retrieval. It exports the
reviewed scripts, measured patch, fixture and historical inventory from Git.
The [launcher](../scripts/rebalance_local.sh) specifies every mount and option.

```bash
set -euo pipefail
read -rp 'Reviewed merged tooling SHA: ' rev
read -rp 'Authorised implementation session: ' implementation
read -rp 'Authorised independent review session: ' reviewer
root="$HOME/.local/state/wii-netdisc/adr0013-pair-002"
run_pair() {
  git --no-replace-objects cat-file -e "$rev:scripts/rebalance_local.sh" || return
  bash <(git --no-replace-objects show "$rev:scripts/rebalance_local.sh") "$@"
}
run_pair prepare "$rev" "$implementation" "$reviewer"
```

For supplemental trust, replace the final preparation invocation above with
`run_pair prepare "$rev" "$implementation" "$reviewer" "$bundle" "$bundle_sha256"`.
During separately authorised preparation, obtain the additional root through the
owner's trusted channel and independently confirm its DER SHA-256 fingerprint.
Append its PEM certificate to the exact bytes of the immutable derivative's
`/etc/ssl/certs/ca-certificates.crt`. Keep this file private, outside experiment
scratch. Use a path free of commas, double quotes and control characters.
Have the owner approve the tooling revision, root fingerprint and SHA-256 of the
complete bundle before the disposable release-redirect TLS preflight and
scratch reservation. Keep concrete values and host paths private.

The launcher checks the approved digest before reservation. Only retrieval
mounts the bundle read-only, verifies a private snapshot and uses that snapshot
for the HTTPS release download. Git uses the image trust configuration. Compare
the trust mode and, for supplemental trust, both fingerprints in the private
`retrieve.log` with the owner's approval before accepting the populated plan.
The plan seals that log by SHA-256. The CA snapshot disappears with the
retrieval container. Measurement and review use their existing offline mounts.

Inspect the exact populated `plan.json`, its SHA-256, the successful preparation
records, source and tool pins, local package/tool versions, host kernel,
directory identities, revision-bound project tar, access list and mounts. Record
differences from the historical runner, including kernel, packages, hostname,
private scratch and image. The temporary container target preserves the measured
tool prefix. The project, plan and prepared inputs are read-only. The evidence
mount is private and writable during the build. The notes mount becomes writable
during review with the evidence read-only. Both invocations disable networking,
drop capabilities and prohibit privilege elevation. Host home, credentials,
agents, Docker socket and ADR 0012 scratch are outside the mount list.

## One execution

The owner must name **one matched pair**, the exact merged tooling SHA and the
digest of the exact populated plan bytes. Enter the owner's token only after
that decision. The pair verifies the export and environment and persists the
exclusive consumption record before either recipe. Interruption, overflow or
a lost completion record spends the approval. Retain partial evidence for the
owner's disposition. A further pair requires fresh approval and fresh scratch.

```bash
read -rp 'Owner approval approve-one-local-rebalance/<tooling-sha>/<plan-sha256>: ' approval
run_pair build "$rev" "$implementation" "$approval"
```

Read the private manifest even if the command exits nonzero. A completed
collection hashes both extractions, all their source files and objects, actual
archives, original and converted ELFs, maps, listings, journals, build and
inspection logs. The consumed record binds those files to the revision and plan.
Before launching Docker the host checks the exact plan and request, named session,
scratch identities and prepared records. Review also checks the sealed evidence.
The private review verifier matches each observed libgcc and the extracted nm,
objdump, readelf and size executables against their build-time witnesses and the
pinned distribution. A missing witness for an attempted side prevents shell access.
Absent completion or manifest leaves the measurement inconclusive.

Stock must reproduce the original ELF, prefix-normalised map and occupied
spans of 6,708 and 246,912 bytes before selector compilation. Each side must
reproduce all 34 loose objects and the recorded compiler and linker vectors.
The archive witness records actual and historical identities, the result of comparing
ordered member payloads and symbol indices, actual map loads and
selected archive members, including the resolved distribution libgcc. The
selector's own ordered inputs and map identify its relocated link.

## Independent retained-instruction and placement review

The owner records the SHA-256 of the sealed manifest and separately authorises
the named reviewer for those bytes. In the authorised session restore the shell
variables and function above, then enter the read-only review environment.
The verifier rechecks the manifest against the pair before opening the private
shell. The evidence lives under `/home/runner/work/_temp`. Store notes only in
`/diagnostics`. Include the plan and manifest digests, reviewer identity, private
file names, instruction ranges, observations, outstanding edges and conclusions.

```bash
read -rp 'Owner-identified private manifest SHA-256: ' manifest
run_pair review "$rev" "$reviewer" "$manifest"
```

1. Inspect both input reports, maps, original and converted headers, symbol
   listings, startup records and region ledgers. Reconcile every contribution,
   alignment gap, fill, literal, veneer, COMMON allocation and NOBITS extent.
   Check virtual and physical byte and 4 KiB ranges independently, including
   the separate zero-origin metadata LOAD. Compare the actual selector spans
   and margins to projections of 8,932 and 246,976 bytes. Use both ledgers and
   the historical attempted section spans to explain differences in terms of
   output sizes, alignment gaps and changed linker contributions. Withhold
   unexplained quantities. [Historical attempted spans](experimental-selector-sizing-results.md)
2. Resolve the NOTE entry, instruction state, argument, priority, stack size
   and top against the original table, startup instructions and map. Trace the
   whole descending stack and its high-page intersection, the file-backed end,
   BSS zero-fill, former writable low page and new writable pages in both
   spaces. From object relocations, linked literals, section contents and the
   instruction listings, resolve all references to the relocated state,
   device table and strings, interlocks, saved tuples, FRAG list/index, IPC
   vectors, scalar words and each borrowed buffer. Follow section-base-plus-
   offset references as well as direct literals. Account for initialised
   pointers and metadata. Mark every unclassified reference open.
3. Start a path ledger at each of `DI_EmulateIoctl`, `DI_EmulateCmd` and
   `DI_EmulateInitDrive`. For every case in the accepted selector and both
   amendments, record the instruction range, input constraints, taken and
   refused edges, side effects, signed result, and return/continuation. Trace
   branches, veneers, literal loads and indirect targets in ARM and Thumb.
   Check register saves, clobbers, state transitions, stack alignment and
   visible frame sizes across nested callbacks. Identify opaque base-IOS
   calls and any unknown depth or continuation. Distinguish the startup
   reservation from the live base-DI caller's stack.
   [ADR 0007](../docs/decisions/0007-minimal-dip-selector-sizing-link.md) ·
   [ADR 0008](../docs/decisions/0008-legacy-frag-caller-contract.md) ·
   [ADR 0009](../docs/decisions/0009-ambiguous-local-restoration.md)
4. Trace outer and embedded command agreement, envelope and stable snapshot,
   one-based lookup, title/ES gates, inner-only setter refusal, both interlocks
   and same-thread scoped admission. Follow suspension and restoration across
   nested hash and raw-read callbacks, competing setters and re-entry. Check
   each temporary, committed and terminal guard before storage, custom or
   unknown forwarding and output writes. Verify gated query/save and terminal
   persistence after reset, disable, reselection or a late close.
5. Follow old-route detachment, negative root return, fd zero, private pending
   fd, exact-zero WFS OPEN, signed failure conversion, single close and raw
   outer success. Check both offset additions and D0 shifts, full output loan,
   geometry reset before publication, READID stale-magic refusal, hash and
   second-layer probe. Compare the entire pinned `WBFS_Read` body, disassemble
   its linked implementation and trace the actual WFS OPEN/READ commands,
   vector entries, cache calls, signed statuses, synchronous IPC and output
   ownership through return. Record the remaining provider/IOS boundaries.
6. Trace local USB, SD, physical, disable, reset and FRAG paths, including
   both orders of WBFS/FRAG. Check FRAG numeric bounds and writable result
   before close or forwarding, synchronous caller-owned indirect list access
   and signed result word. In every virtual state require refusal before
   touching the list. At first-drive init check identifiable partial records,
   canonical virtual refusal, exact FRAG list restore, valid WBFS reopen and
   mixed local refusal with the original three-word tuple. Follow permitted
   saves, short or failed writes, compatible reload and continued independent
   FFS setup. Cross-reference the native fixture cases with each linked path.
   [Measured fixture and contracts](experimental_selector/README.md)

A linked pair awaiting this review is **inconclusive**. A successful static fit
requires a reproduced stock control, complete verified link, reconciled
placement and startup data and an independent affirmative finding on every
required path. A corroborated overflow or demonstrated incompatible placement
or lost behaviour is a **failed candidate**. Record the exact corroboration in
private notes. Control mismatch, unrelated failure, conflicting evidence,
unexplained differences or unresolved instruction paths are **inconclusive**.

Only the owner may authorise the reviewed aggregate summary defined in ADR 0013,
covering local revisions and input pins, verified occupied spans and margins or
corroborated overflow, control, reconciliation and review outcomes, verdict and
unresolved runtime gates. Keep raw outputs, extracted sources, symbol-derived
addresses, literals and disassembly private. Agree cleanup separately.
Loader mapping, physical ownership, aliases, permissions, coherency, live stack
margin and retirement on IOS57 v5918 remain open. R0 remains open and the
hardware recovery gate remains closed.
