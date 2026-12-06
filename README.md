# Wii NetDisc

[![CI (develop)](https://github.com/lloydsmart/wii-netdisc/actions/workflows/codeql.yml/badge.svg?branch=develop&event=push)](https://github.com/lloydsmart/wii-netdisc/actions/workflows/codeql.yml)
[![Licence: GPL-3.0-only](https://img.shields.io/badge/Licence-GPL--3.0--only-blue.svg)](LICENSE)
[![Status: research](https://img.shields.io/badge/status-research-yellow.svg)](research/feasibility-plan.md)

Wii NetDisc is a research-stage project exploring read-only streaming of Wii disc
images over a wired network, with a runtime that could serve multiple frontends.

The experimental EHCI provider keeps stock DIPP and serves disc reads over NBD.
The second PC run completed all 58 Experiment A trials. The corrected server
handled the missing export and all three modelled launches passed. Experiment A
failed because synchronous controller work delayed one acknowledgement by
100 fixture microseconds. The fourth Experiment B pair linked and converted,
but the replacement executable exceeded the stock four-page ceiling by 104
bytes. Independent ARM review also found that a USB status poll reused its
first sample on retry. The corrected ARM object resamples it. Replaying the
measured layout projects 24 bytes of executable margin. Placement still
requires a separately approved matched link. Wii compatibility is unverified.
[Experiment A results](research/experimental_ehci/second-attempt.md) ·
[B-004 placement and polling finding](research/experimental_ehci/fourth-b-attempt.md)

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

Current work tests the feasibility of the accepted architectures through
separately authorised PC experiments. Hardware testing requires a separate decision.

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
