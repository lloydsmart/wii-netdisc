# ADR 0012: Permit private diagnosis of selector attribution failures

- Status: Accepted
- Date: 2026-11-30
- Decision owner: Lloyd Smart
- Amends: [ADR 0010 execution and scratch boundary][adr10]

## Decision

On 30 November 2026 Lloyd Smart accepted a private diagnostic route for one
matched stock/selector ARM build in an isolated local Linux environment.
**Execution requires separate owner approval.** The owner and the authorised
Codex debugging session may inspect the actual scratch evidence and run the
collector against it repeatedly, read-only, without recompilation. Each
additional matched build requires a separate approval.

## Evidence and purpose

**Hosted observations.** Neither authorised attribution attempt published an artifact.

| Run | Observation |
| --- | --- |
| [46308888520, attempt 1][first] | Collection failed. The operation and cause are unknown. |
| [46424753923, attempt 1][second] | `evidence-withheld comparison` establishes that private journal replay completed and collection stopped during reproduction checks or accounting. The underlying cause is unknown. |

Neither run confirmed reproduction of the [historical 740-byte overflow][historical].
The owner reports 286 passing PC regression methods. Further synthetic cases
alone cannot identify which measured input or collector assumption caused
the stop. Private inspection lets the investigator locate the failure and test
a targeted correction on the same bytes. A successful local comparison
establishes only what the local evidence supports. Historical hosted
reproduction, selector fit and selection of an optimisation candidate each
require evidence beyond that result.

## Accepted limits on execution and disclosure

Preserve the measured input revision `e4e47eba2468d4fc9657c1122475fa0e4e04b580`.
Use d2x commit `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` and verify the
selected source archive and devkitARM r32 Buster distribution against the
SHA-256 pins in ADR 0010. Preserve the selector patch and native fixture,
original Makefiles, compiler and assembler arguments, link recipe, linker
script and region boundaries. Preserve the historical toolchain spelling
`/home/runner/work/_temp/dip-sizing/devkitARM` where practical. Record any
differences. Provision dependencies only inside the separately approved
disposable environment and run both measured builds unprivileged.
[Measured pair and archive pins][pair] · [Attribution driver at the reviewed baseline][driver]

Keep the hosted owner, exact-SHA, first-attempt and detached-checkout gates
in force at their existing entry points. A local entry point must enforce
explicit local approval and record local provenance. Never impersonate
Actions, fabricate hosted approval or runner metadata, or relax a hosted
check to admit a local run. [Hosted gates][workflow]

Store the actual build logs and diagnostics, relocatable objects, linked
stock ELF, archives, linker maps, private measurement journal and collector
exceptions and tracebacks in access-restricted scratch outside the repository.
Limit diagnostic access to the owner and the authorised Codex session.
Retain the evidence through investigation and testing of collector fixes.
Agree eventual cleanup separately with the owner. Local scratch permissions
do not guarantee offline AI processing or local-only processing and retention.

Keep raw material out of commits, artifact uploads and workflow logs.
General handovers may describe the failure and its implications without
raw extracts. ADR 0010 still governs the sole public artifact,
`attribution.jsonl`, its schema, audience, limits and 30-day hosted retention.
ADR 0011 still limits hosted collector failure output to its fixed status
line, including the bare fallback. Private inspection grants no additional
publication rights. [Artifact contract][publication] · [Hosted log allowlist][adr11]

## Recommended environment and tooling for review

**Local observation, 30 November 2026.** On the Ubuntu 24.04 x86-64 host,
Docker client and daemon 29.1.3 responded to a version query. The local
cache contains the `linux/amd64` Ubuntu 24.04 image at
`ubuntu@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b`.
Recommend a disposable container from that image. It matches the hosted OS
release and architecture and needs no new isolation software. It shares the
host kernel and starts with a different package inventory from the hosted
runner. Record the actual kernel, image digest, package and tool versions,
paths and any other known differences in private local provenance.
[Hosted environment][workflow] · [Docker container isolation][docker]

For review, mount only the required revision-verified project inputs
read-only and a dedicated owner-only scratch directory that survives
container removal. Exclude the host home, signing keys, credential stores,
agent and Docker sockets, unrelated files and GitHub write credentials.
Once dependencies and pinned public inputs are available, the measured
process can run with networking disabled.

The current driver binds its build and collection entry points to a verified
Actions checkout and binds the journal to hosted runner and step data.
Recommend a small local diagnostic entry point that reuses build preparation,
the paired builder and collector replay and comparison. Bind it to the
approved tooling revision, environment and actual local step outcomes.
Keep the original evidence read-only during replay and direct new tracebacks
and derived output to separate private scratch. Omit the hosted publication
handoff. The tooling design and exact execution plan still require review.
[Driver functions `checkout`, `private_rows`, `compare` and `main`][driver] ·
[Paired builder `measure_pair`][builder]

## Authorisation sequence

1. Record the accepted private diagnostic boundary in this ADR.
2. Submit the owner-GPG-signed ADR and merge it into `develop`.
3. Obtain separate authorisation for the necessary local diagnostic tooling.
4. Review that tooling and establish the exact environment and execution plan.
5. Obtain explicit owner approval for one matched ARM build under that plan.
6. Retain its private scratch evidence and investigate the actual collector failure.
7. Implement only corrections supported by that evidence.
8. Independently review and merge any collector repair.
9. If a subsequent hosted measurement is warranted, obtain fresh owner
   approval for a first manual dispatch at the exact reviewed merged SHA.

R0 remains open. The hardware recovery gate remains closed.

[adr10]: 0010-selector-footprint-attribution.md
[pair]: 0010-selector-footprint-attribution.md#reproduce-the-historical-pair-first
[publication]: 0010-selector-footprint-attribution.md#provenance-audience-and-retention
[adr11]: 0011-attribution-failure-diagnostics.md
[historical]: ../../research/experimental-selector-sizing-results.md
[first]: https://github.com/lloydsmart/wii-netdisc/actions/runs/46308888520/attempts/1
[second]: https://github.com/lloydsmart/wii-netdisc/actions/runs/46424753923/attempts/1
[workflow]: https://github.com/lloydsmart/wii-netdisc/blob/ecd7ab6481e79bb7398ab5d97c44929747bbff97/.github/workflows/selector-footprint-attribution.yml
[driver]: https://github.com/lloydsmart/wii-netdisc/blob/ecd7ab6481e79bb7398ab5d97c44929747bbff97/scripts/selector_footprint_attribution.py
[builder]: https://github.com/lloydsmart/wii-netdisc/blob/ecd7ab6481e79bb7398ab5d97c44929747bbff97/scripts/experimental_dip_build.py
[docker]: https://docs.docker.com/learn/content/what-is-a-container/
