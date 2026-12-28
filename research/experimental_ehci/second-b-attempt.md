# Second Experiment B attempt

**Historical result, 3 December 2026.** Both EHCI inputs linked and converted
inside the original reservations. The formal collector stopped with
`inconclusive` at `replacement source and link reconciliation`, reason
`startup stack bounds`. The container and launcher exited 1. The pair
consumed its single-use approval.

**The independent placement review failed B-002.** Review of the original
ELFs, maps, converted images and build inputs found one additional executable
page in both physical and virtual space. This violates the occupied-page rule
in [ADR 0014](../../docs/decisions/0014-stock-dipp-ehci-network-backend.md).
Simultaneous live-resource bounds remain unresolved.

## Measured spans and startup

The following intervals are half-open. Physical and virtual intervals were
computed independently and agreed in every row. The 52-byte zero-origin
information table is separate.

| Image and role | Occupied bytes | Reservation bytes | Reservation margin | Occupied page interval (both spaces) |
| --- | ---: | ---: | ---: | --- |
| Stock executable | 16,256 | 20,480 | 4,224 | `[0x13780000, 0x13784000)` |
| Replacement executable | 18,536 | 20,480 | 1,944 | `[0x13780000, 0x13785000)` |
| Stock writable | 95,484 | 147,456 | 51,972 | `[0x13785000, 0x1379d000)` |
| Replacement writable | 96,668 | 147,456 | 50,788 | `[0x13785000, 0x1379d000)` |

Stock executable data ends at `0x13783f80`, with 128 bytes left on its last
page. The replacement ends at `0x13784868`, 2,152 bytes into the extra page
`[0x13784000, 0x13785000)`. Its net growth over stock was 2,280 bytes.
Returning to four pages requires a reduction of at least 2,152 bytes from
B-002. A 16,128-byte span would require 2,408 bytes and leave 256 bytes of
margin. That is a target for a subsequent link.

The stock 12,288-byte stack occupied `[0x137994fc, 0x1379c4fc)`.
In the replacement, ordinary BSS ended at `0x137998a0`. The 252-byte
`_ehci` COMMON from `tinyehci.o` ended at `0x1379999c`. The kept
`.ios_bss` stack continued to `0x1379c99c`. Both replacement stack
endpoints were four modulo eight. The NOTE and ELF symbols agree. At the
entry, `_start` sets the arguments and branches to `main` with the incoming
SP. [Pinned startup](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/start.s)
· [Pinned placement](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/link.ld)

## Executable attribution

These are linked input contributions, including each object's retained
function sections. The totals also include the gap following `.init`, fills
and interworking stubs.

| Input | Stock bytes | Replacement bytes |
| --- | ---: | ---: |
| `loop.o` | 1,198 | 2,182 |
| `main.o` and `start.o` | 76 | 76 |
| `tinyehci.o` | 8,568 | 3,272 |
| `usb_os.o` | 192 | 112 |
| `wbfs.o` | 188 | 0 |
| `sdhc_local.o` | 0 | 776 |
| `nd_arena.o` | 0 | 184 |
| `nd_ios.o` | 0 | 4,692 |
| `nd_net.o` | 0 | 1,268 |
| `nbd.o` | 0 | 1,980 |
| Selected ordinary archive sections | 5,240 | 3,242 |
| Selected compiler runtime sections | 736 | 688 |
| Gaps and fills | 50 | 56 |
| Linker stubs | 8 | 8 |
| **Total** | **16,256** | **18,536** |

The replacement retained three 34-byte `nd_span` bodies and two 46-byte
argument helpers. The USB list walk occupied 258 bytes, the provider walk
308, and `nd_valid_sd` 508. The dispatcher and provider entry occupied
1,200 and 1,064 bytes. Their linked instructions repeatedly assembled
32-bit words from the packed envelope. The 384-byte `nd_ios_caller_span`
included object exclusions after the module reservation check.

The 162-byte `qtd_fill` called signed division on partial data transfers.
The selected signed division member supplied 336 bytes. Unsigned division
had a distinct caller and contributed 284 bytes. `qh_end_transfer` occupied
96 bytes. The ordinary archive supplied two 104-byte sector retry bodies.
On the transport side, `nd_net_connect` occupied 808 bytes, `open_service`
92, `send_part` 180, `recv_part` 188, `send_all` 118 and `receive` 148.
Each size is included in its parent's row above.

The placement review accounted for the 65,536-byte arena, including its
23,552-byte DMA prefix, 32,768-byte window, 512-byte edge buffer, 8,192-byte
worker stack and 512-byte receive buffer. First controller initialisation
used 8,384 bytes including alignment. The 16,384-byte general heap and
dispatcher stack are separate. Worst simultaneous heap demand with allocator
overhead, both live stack depths including call frames, and external IOS
queue, timer and socket costs remain open.

## Execution identities

| Item | Recorded identity (SHA-256 unless labelled Git) |
| --- | --- |
| Merged develop / signed implementation (Git) | `0c8835a4e4f9071bc775372bd0169935dddeb710` / `c3810b6379b594f6d5292fd7f240c4c5e9c5a5c5` |
| Pinned d2x (Git) / selected source tar | `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` / `282e33e7354c2d0d9e424bf59e8b28af5e143db740108f3d70314902b8bce164` |
| Stock source manifest | `d565e31553c1ff3bb709d732b782d506947dafbf04a610678a1182b3d86ccea1` |
| Replacement source manifest | `d88a40dd759cf30d2333c76fcaa462255b0ab69e4e687d43a3263cd24ac0ff52` |
| Preparation record / executed plan | `0b2a6dd0ac97ed2eb2651ef6475dd8ad10c5b2729f063bcd9992ad32160a791c` / `5c7336c4211cf8f8e7a2b1ad9f07cad33ca3cbfa12a1f0732821851f8b01df83` |
| Linux image / r32 archive | `e9e16c61ea044ea620807493e57f40d165265fb16845747ba71a06bfaabf0167` / `7ca6fafef13876e2e565b4421e2d240c4532c7f0d15f4ffe1e2ed3c485748cd6` |
| Converter / original linker script | `33646da67e8d5efd558544f759367c3421762d3cb9ab0ab552dbaaf21cb8c97e` / `7335a703d4f4f27813a3bc9b1c35218e6dd9c84504d40d5dc2a6180bcba6d47d` |
| Release ZIP / 7,800-byte DIPP member and both inputs, before and after | `c2c7c9c5dad247c48f561a2b08f74359227e09271104dec814dbab4ad97e68d3` / `2ea1593075912a31a2461c1fef4a1405fd7ae27ad46a052738753dcf1b3e8ca7` |
| Stock map / original ELF / converted ELF | `987404066d0705141e3563499669d928ed7c22571cb767a1066093d76eea22e6` / `a4c77510583d713703867e4a9f81bca7520fe40defa697b6c0c5b24f2e106439` / `09bdca8023562aa6a1888b68e204a1204c720d9896a428756a443d939f22c031` |
| Replacement map / original ELF / converted ELF | `a8c7ce87d3a3b5f3d64fe89820cc301fab8d542f37e325a22f2349cece42a0aa` / `4760e2800189624c62c7752d48cccdc282f711054a3378cd6f65bef4dcd14bdb` / `41b2ed9cfc114ba8c5c3d54587bda0d01ea724c202c1146d09da3ee842b30813` |
| Stock / replacement ordinary archive including headers | `9107d9b5ddef4d615a46883344126ca45384949406aba13148a37f94b08cb93b` / `4b87338176af43975bfb20940601dc05d85a6714836859b4a4e3811a8b207831` |
| Matched `main.o` / `start.o` | `2c1ae6632d67288fb88945710004e3e182705c06ff6d6bd0d6febb3a61741fa8` / `dcbbc2691f067a491819232a30337c984a0c93d51ad5b641eb20bd4a4ca564b8` |
| Private B-002 attempt manifest (1,598 files) | `26d96bd617fa3ff829508f9833d5c544dbfcd9b917dc0dc5b0b022c577ad65be` |

Both ordinary archives had the same 22 ordered member payloads and symbol
index. Their raw digests differed in B-002 because the archiver recorded
timestamps. The [first B attempt](first-b-attempt.md) records the
independently reproducible stock baseline. The [second A attempt](second-attempt.md)
records the historical scheduling failure. Both results apply to the code
measured at the time.
