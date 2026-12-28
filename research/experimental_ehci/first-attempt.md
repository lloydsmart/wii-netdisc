# First stock-DIPP Experiment A result

**Experimentally verified on PC, 3 December 2026. Experiment A failed.**
Of 58 formal trials, 22 passed, one failed (`absent-export`, trial 23)
and 35 never started. The container and host launcher exited 1. The attempt
consumed its execution approval. Read-only review matched all 313 files in
the retained SHA-256 manifest and checked all 22 completed trial records
against the merged observation oracle.
[Experiment contract](../../docs/decisions/0014-stock-dipp-ehci-network-backend.md)

## Observations

| Area | First-attempt evidence |
| --- | --- |
| Real NBD server on loopback | The unmodified nbdkit 1.33.11 file plugin served `trial.iso` in read-only directory mode. Four connections completed named fixed-newstyle GO. The guest accepted 4,699,979,776 bytes and export flags `0x507`. The server omitted optional block sizes and the client used its 512-byte alignment default. |
| Stock DIPP identification | The 32-byte header at the wire, staging buffer and caller was `574e444530310001000000000000000000000000000000005d1c9ea300000000`. The big-endian stock READID returned 1 and took the WOD branch. The instrumented DI_ReadHash continuation ran once in `success` and `disabled-ffs`, and zero times in `disabled-hash`. |
| Geometry and reads | The DVD5 layer probe at word `0x47000000` refused 2,048 bytes with zero wire reads. A subsequent in-range read on the same binding succeeded. Eight bytes at word `0x3fffffff` crossed 4 GiB in two wire reads. The final four bytes passed the byte oracle. An empty WFS read exactly at the end succeeded with zero traffic. The 32,768-byte read at byte offset 4 completed in three wire reads. Requests of 32,769 and 34,816 bytes and an overrun of one byte at the tail all failed before transport. |
| Modelled launch | `success`, `disabled-ffs` and `disabled-hash` each consumed five load stages, handed off once and recorded 16 wire reads including the gameplay read. The codec, two startup stalls, 14 pre-DI refusal cases, saved restore refusal and skipped layer-probe control also passed. These launches used modelled IOS, partition and title boundaries. Wii runtime behaviour remains unverified. |
| First failure | During `absent-export` the server logged an unsuccessful open followed by the allocator's double-free diagnostic and terminated. The guest recorded `PREPARE -1 5 0` (negative return, failed provider state, zero transmission reads). It did not observe the required `NBD_REP_ERR_UNKNOWN` reply. Its assertion aborted and the supervisor stopped the suite. |
| Timing | All four PREPARE and 14 READ scheduling cases were unexecuted. No operation acknowledgement latency or deadline miss was measured. The synchronous controller-span miss remains a prediction. Any late acknowledgement, including a negative reply, still fails A. |

The server and guest logs establish the failure sequence. The ownership
diagnosis comes from comparing pinned source with the upstream correction.
[Source comparison and proposed replacement](../../docs/decisions/0015-experiment-a-nbdkit-pin.md)

## Historical identities

| Input or evidence | Identity |
| --- | --- |
| Reviewed merge / signed implementation | `6bb7b67210e7ed6b4a85529f16c6fb18bb4422b5` / `9abdbf99ced62bfebd6c705ec5c29a5c8c57a093` |
| Executed plan / preparation record (SHA-256) | `19b99e6adfef138f8ffb57a119a001c917d29fe033ff3eaf76593be125e3cf53` / `866cbde87364e9f1cf5fb071e6c4c6ebb2fc15041b0b66ad69f86becb840a056` |
| d2x / NBD specification commits | `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` / `9c69969ca31187b65add9d769f98d3af94f34cd0` |
| Selected source archive / stock manifest (SHA-256) | `282e33e7354c2d0d9e424bf59e8b28af5e143db740108f3d70314902b8bce164` / `d565e31553c1ff3bb709d732b782d506947dafbf04a610678a1182b3d86ccea1` |
| nbdkit commit / tree | `45b72f5bd8fc1b475fa130d06c86cd877bf595d5` / `e9b2c1f687bb9f34732d7eb2bc784a75705a371e` |
| Server / file plugin (SHA-256) | `9a5a21e2d40929600f80c50353ddf2e54304486cb5c780784ef4270873810779` / `638d4565c13ff451a9fbae2ca53be95bd581834a4f95cc7171c8d13d6217cdbb` |
| Linux/amd64 image | `sha256:8074db3b3298d0941582b2b09c18f4aa979440ce6b8a14d1d8c2ffc110c249c7` |
| PPC32 MSB guest / sparse ISO (SHA-256) | `bba4349fd8b7f0256a10b49a9347e48ac5a823fc6a76f3d1fd5a583f0e504a60` / `a1359c6781193b62d92d1abe308fc791adaf072b9c6ea5d99456f0c3b7531fc3` |
| Execution settings | 10,000 ms startup, 2,000,000 µs operation, loopback port 10809, 1,800 s wall limit, 3,072 MiB memory |
| Private evidence manifest | `adr0014-a-6bb7b672-001/attempt-files.sha256`, SHA-256 `c9bd0cc2693f1e9b837761ebcb063fb0d4b477a3ff5f877e68094c679ee4396b` |

Within the retained attempt, `results/nbdkit.log` and
`results/absent-export.log` record the failure. The three positive trial
JSON records contain the stock observations. Use the recorded merge to
interpret the consumed plan. R0 remains open and the hardware recovery gate
remains closed.
