# ADR 0017: Pause Wii NetDisc pending evidence from RiftWii

- Status: Accepted
- Date: 2026-12-28
- Decision owner: Lloyd Smart

## Decision

Retain Wii NetDisc as a dormant research project (Option E). Suspend
independent development and hardware qualification. Keep the repository,
experimental implementations, evidence, decision records and open questions
intact. Leave the repository unarchived and outstanding issues open.

The owner chose to defer further investment. Technical feasibility remains
undecided. A future RiftWii evaluation requires separate approval.

## Context

The [original objective](../../research/historical/README.md) is reliable
gameplay on an original Wii from read-only central storage over wired Ethernet,
without first copying the whole image. An established protocol and a practical
frontend matter. NBD, the particular d2x integration and reuse across frontends
are preferences unless a demonstrated need makes one essential.

RiftWii already serves disc reads over the network during gameplay. Before
investing in a second runtime and qualifying a modified IOS module, we need
evidence of a gap that matters to players. Evidence of reliable operation on
the intended Wii is still too limited to retire Wii NetDisc.

## Evidence considered on 28 December 2026

**Source-verified (RW-01).** Inspection of RiftWii [v2612-1587][release]
at [`73af040c2988960ef9c4ae5b138756c81ecfd2f1`][revision] traced selection
through [`SelectNetShareGame`][select] and [`share_stream_for_runtime`][handoff]
to [`rt_rvz_net_fetch`][fetch]. The loader prepares an SD stub and group
table, then hands a separate connection to its game-side resident runtime.
This supports [SMB 3.0 and NFSv4.0 reads for Wii ISO, unsplit WBFS and
supported RVZ images][shares]. Wii NetDisc instead retains stock DIPP and
places its NBD provider in [EHCI](0014-stock-dipp-ehci-network-backend.md).

**Source-verified limits (RW-02).** The [headless parser][parser] accepts USB, SD and
disc sources. It cannot select a network share. The [network design][limits]
warns that game networking can close the connection. The [runtime][failure]
marks a broken connection unusable and does not reconnect during play.

**Upstream reports (RW-03).** The [performance change][performance] describes
a tester seeing menu lag in Mario Kart Wii with a NAS and USB network adapter.
The reported improvement in interleaved reads was measured in Dolphin.
The [release notes][release] still describe network game testing on Linux
shares in Dolphin. These reports leave performance after the change, connection
survival and sustained play on the intended hardware unverified. This review
involved no builds or hardware tests.

## Findings and approvals retained

- [Experiment A](../../research/experimental_ehci/second-attempt.md) remains
  **failed (57 of 58 trials passed)**. Synchronous controller work delayed one negative
  acknowledgement by 100 fixture microseconds. Its deadline still applies.
- [B-005](../../research/experimental_ehci/fifth-b-attempt.md) passed static
  placement, linked instruction reachability and module-owned resource review
  with 24 executable bytes to spare. **Experiment B remains inconclusive.**
  External IOS capacity, ownership, scheduling, cache visibility and safe
  retirement still require evidence.
- [R0](../../research/feasibility-plan.md) remains open. All acceptance
  criteria, outstanding questions and prior approvals retain their scope.
  Consumed approvals stay consumed. **The hardware recovery gate is closed.**
- [ADR 0016](0016-b005-target-qualification.md) remains accepted. If the owner
  resumes this work, its first milestone is still one independently attributed
  post-bind known-byte read through stock DIPP and NBD followed by verified
  recovery. Every stage retains its separate approval requirements.

This decision authorises no implementation, experimental runs, recovery
inventory, private input access, packaging, installation, configuration
changes, console access or hardware tests for either project.

## When to reconsider

Review the decision if relevant upstream evidence or user requirements change,
or after a separately approved, bounded evaluation. Start any such evaluation
with directly stored ISO, unsplit WBFS and supported RVZ images on a read-only
share over wired Ethernet. Compare
discovery, repeated launches, loading times and sustained play against local
USB. Check video playback, game networking, Wii U Pro Controller translation,
save integrity and normal exit. Deliberate faults require separate approval.

Keep RetroMount independent of the evaluation. Its role remains format
conversion and virtual filesystem presentation. Other components own network
exports, game catalogues and Wii launch orchestration.

The pause continues until the owner explicitly chooses another course.

| Option | Evidence that would justify reconsideration |
| --- | --- |
| A. Retire Wii NetDisc | RiftWii reliably meets the essential needs on the intended hardware. |
| B. Contribute upstream | A reproducible gap has a bounded fix in RiftWii. |
| C. Investigate NBD in RiftWii | A measured transport limitation gives NBD a specific advantage. |
| D. Resume independent development | An essential requirement cannot reasonably be met upstream and the Wii NetDisc design offers a credible remedy. |

A failed RiftWii trial alone cannot establish that the IOS-side approach
would solve the problem. No outcome restarts work automatically.

[release]: https://github.com/KakarottoCake/Riftwii/releases/tag/v2612-1587
[revision]: https://github.com/KakarottoCake/Riftwii/commit/73af040c2988960ef9c4ae5b138756c81ecfd2f1
[select]: https://github.com/KakarottoCake/Riftwii/blob/73af040c2988960ef9c4ae5b138756c81ecfd2f1/wii/launch/netlaunch.cpp#L11-L53
[handoff]: https://github.com/KakarottoCake/Riftwii/blob/73af040c2988960ef9c4ae5b138756c81ecfd2f1/wii/storage/usbcatalog.cpp#L2677-L2722
[fetch]: https://github.com/KakarottoCake/Riftwii/blob/73af040c2988960ef9c4ae5b138756c81ecfd2f1/runtime/resident/rt_hook.c#L4077-L4102
[shares]: https://github.com/KakarottoCake/Riftwii/blob/73af040c2988960ef9c4ae5b138756c81ecfd2f1/docs/NETSHARES.md#L102-L179
[parser]: https://github.com/KakarottoCake/Riftwii/blob/73af040c2988960ef9c4ae5b138756c81ecfd2f1/src/patching/launchargs.cpp#L179-L191
[limits]: https://github.com/KakarottoCake/Riftwii/blob/73af040c2988960ef9c4ae5b138756c81ecfd2f1/docs/NETSHARES.md#L256-L270
[failure]: https://github.com/KakarottoCake/Riftwii/blob/73af040c2988960ef9c4ae5b138756c81ecfd2f1/runtime/resident/rt_hook.c#L3976-L4081
[performance]: https://github.com/KakarottoCake/Riftwii/commit/426f418314ca42502a33761cfdc461ad398a163f
