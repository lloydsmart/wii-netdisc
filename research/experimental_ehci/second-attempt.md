# Second stock-DIPP Experiment A result

**Experimentally verified on PC, 3 December 2026. Experiment A failed.**
Of 58 trials, 57 passed, one failed and zero were unexecuted. All 40 non-scheduling trials and 17 of 18 scheduling trials
passed. The sole failure was `read-controller-span`. The container and launcher
exited 1 and the run consumed its execution approval. Independent review verified
all 405 retained files and replayed all 58 trial records against the merged
observation oracle. It found no unexpected server, fixture or environment failure.

## Interoperability and behaviour

Unmodified nbdkit 1.48.1 served the named read-only export on loopback. In
trial 23 it replied to the missing export with `NBD_REP_ERR_UNKNOWN`. PREPARE
failed with zero transmission reads and the server continued serving subsequent
trials. This resolves the server failure recorded in the [first attempt](first-attempt.md).

The compiled big-endian PPC32 guest was byte-identical to the first guest.
All 22 previously passing trial observations were reproduced. Stock DIPP saw
the canonical header at the wire, staging buffer and caller, took the WOD
branch and followed the expected DI_ReadHash control. Reads across 4 GiB,
the unaligned maximum read, the exact-end read and the DVD5 layer-probe
refusal met their byte and traffic checks. Three modelled launches each
consumed five load stages and handed off once. Injected selection, load and
handoff faults stopped at their designated stages.

All 18 scheduling trials observed control, bulk, SD and watchdog progress
during held network operations. The fixture demonstrated expiry, cancellation,
rejection of late completions and rollback of caller publication at expiry.

## Strict timing failure

| Event | Fixture-clock time (µs) |
| --- | ---: |
| Admission and worker readiness | 10,013,487 |
| Synchronous controller entry | 10,013,488 |
| Completion delivery and deadline | 12,013,487 |
| Controller return and negative acknowledgement | 12,013,587 |

The dispatcher was inside synchronous bulk handling when the completion
arrived. It acknowledged the refusal exactly 100 fixture microseconds late.
No caller data was published. The deadline applies to negative replies too.

These times measure one constructed schedule. Actual Wii latency and a
worst-case acknowledgement bound remain unknown. Counter resolution can cause
conservative early refusal near expiry. Scheduling between final validation
and acknowledgement can also delay the reply. Launch evidence covers the PC
model. Real-game execution on Wii remains unverified.

## Execution identities

| Item | Recorded identity (digests are SHA-256 unless labelled Git) |
| --- | --- |
| Merged develop / signed correction (Git) | `e4000b2bfd4c966b87a51bd01d44eb641bfa0775` / `cddfe456a096c39af14ad15363c5ad813d3ecbe4` |
| Executed plan | `9a075810d13ea31b74c53982ed2f3d42e030e6207c663b7874ff3e81fad07242` |
| Preparation record | `d93fae05206c73716229d38adf3900a007119bdc16bac9377bbb38213d935e13` |
| Docker image | `sha256:bbab3004b14e5d0c07647bf44c3d71cdc0ab056f34ae290220768af1c4e4ac53` |
| d2x / NBD specification (Git) | `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` / `9c69969ca31187b65add9d769f98d3af94f34cd0` |
| nbdkit v1.48.1 (Git) | `fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56` |
| Server / file plugin | `d9ebcd0c9164e649533ac54385af2f63e4245e6864464c5ce797fa3033f0ccbe` / `b61acb0109c9e0989913414551ee312fff95042925ab1598661671f736f30947` |
| PPC32 guest | `bba4349fd8b7f0256a10b49a9347e48ac5a823fc6a76f3d1fd5a583f0e504a60` |
| Synthetic ISO (4,699,979,776 bytes) | `a1359c6781193b62d92d1abe308fc791adaf072b9c6ea5d99456f0c3b7531fc3` |
| Private manifest, `adr0015-a-e4000b2b-002/attempt-files.sha256` | `02a33f7224ba357a23147f913060f46c517ee2e1a98fbceba95add01908353b1` |

Approved settings were 10,000 ms for startup, 2,000,000 µs per operation,
loopback port 10809, a 1,800-second container limit and 3,072 MiB memory.
Within the private attempt, `results/deadline-misses.json` records the miss
and `results/nbdkit.log` records both negotiation outcomes.

Experiment B remains unexecuted and is the next engineering priority.
ADR 0013 retains its successful fallback static fit. R0 remains open and
the hardware recovery gate remains closed.
