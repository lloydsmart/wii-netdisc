# Wii NetDisc

[![CI (develop)](https://github.com/lloydsmart/wii-netdisc/actions/workflows/codeql.yml/badge.svg?branch=develop&event=push)](https://github.com/lloydsmart/wii-netdisc/actions/workflows/codeql.yml)
[![Licence: GPL-3.0-only](https://img.shields.io/badge/Licence-GPL--3.0--only-blue.svg)](LICENSE)
[![Status: dormant](https://img.shields.io/badge/status-dormant-lightgrey.svg)](docs/decisions/0017-strategic-pause.md)

Wii NetDisc is a research-stage project exploring read-only streaming of Wii disc
images over a wired network, with a runtime that could serve multiple frontends.

**Development and hardware qualification are paused.** RiftWii already
implements network-backed Wii gameplay. Its suitability on the intended
original Wii remains unverified. [ADR 0017](docs/decisions/0017-strategic-pause.md)
records the decision to retain this research and when to reconsider it.

The experimental EHCI provider keeps stock DIPP and serves disc reads over NBD.
The second PC run completed all 58 Experiment A trials. The corrected server
handled the missing export and all three modelled launches passed. Experiment A
failed because synchronous controller work delayed one acknowledgement by
100 fixture microseconds. B-005 passed placement, linked instruction and
module-owned resource review with 24 executable bytes to spare. External IOS
capacity and ownership remain open. Overall B is inconclusive.
[Experiment A](research/experimental_ehci/second-attempt.md) ·
[B-005 measurement](research/experimental_ehci/fifth-b-attempt.md)

[ADR 0016](docs/decisions/0016-b005-target-qualification.md) sets the first Wii milestone:
one attributable post-bind read through stock DIPP, then verified recovery.
Each stage requires separate approval. The hardware recovery gate is closed.

The [PC-only TCP experiment](research/tcp_peer/README.md) exercises the test
peer and a simulated client using synthetic data on loopback.

## Start here

- [Research plan and first milestone](research/feasibility-plan.md)
- [Stock DIP build and footprint measurement](research/d2x-build-baseline.md#run-the-stock-measurement)
- [Experimental direct-DIP sizing procedure](research/experimental_dip/README.md)
- [Experimental DIP adapter and sizing procedure](research/experimental_adapter/README.md)
- [Minimal DIP selector, native fixture and sizing procedure](research/experimental_selector/README.md)
- [Matched selector footprint attribution and evidence](research/selector-footprint-attribution.md)
- [Stock-DIPP EHCI implementation, experiment contracts and review guide](research/experimental_ehci/README.md)
- [Architecture boundaries](docs/architecture/README.md)
- [Decision records](docs/decisions/README.md)
- [Contributing and local checks](CONTRIBUTING.md)
- [Code of conduct](CODE_OF_CONDUCT.md)
- [Security policy and private reporting](SECURITY.md)
- [Instructions for coding agents](AGENTS.md)
- [Repository conventions review and setup decisions](docs/repository-review.md)
- [Historical archive provenance](research/historical/README.md)

## Scope

Investigate ISO-backed reads first, using an existing network protocol and suitable
existing Wii frontends where practical. Direct WBFS support, discovery, caching and
RetroMount integration are later possibilities, subject to evidence.

RetroMount remains a network-independent format converter. Export publication and
game selection belong outside it.

R0 remains open. The pause leaves all experiment criteria and approval gates
in place. Hardware testing and any RiftWii evaluation each require separate
owner approval.

## Repository layout

| Path | Purpose |
| --- | --- |
| `docs/architecture/` | Proposed boundaries and open design questions |
| `docs/decisions/` | Decisions with explicit status and rationale |
| `research/` | Research method, plan and future evidence-backed findings |
| `research/historical/` | Provenance note; original conversation retained locally |
| `research/tcp_peer/` | PC-only diagnostic peer and simulated client |
| `tests/` | PC loopback experiments and stock measurement checks |
| `scripts/` | Repository validation and stock DIP measurement |
| `.github/` | Repository checks, stock DIP research workflow and pull-request guidance |

The default Make target covers the stock DIP research build authorised by
[ADR 0003](docs/decisions/0003-stock-dip-build-strategy.md).

## Development workflow

Use `develop` for integration and `main` for stable promotion, with short-lived topic
branches. Bootstrap uses an approved, GPG-signed initial commit on main, with
develop created from that commit. Locally created commits must use the owner's
GPG key; GitHub-generated merge commits and Dependabot commits may use their own
verified signatures. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Copyright (C) 2026 Lloyd Smart and contributors.

Original Wii NetDisc contributions are licensed under the GNU General Public
License, version 3 only: **SPDX-License-Identifier: GPL-3.0-only**.
See [LICENSE](LICENSE) for the complete terms, including the warranty disclaimer.

The historical conversation and any third-party material retain their own rights
and notices. Their presence does not relicense them as Wii NetDisc code.
