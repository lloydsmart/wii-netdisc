# Third Experiment B attempt

**Historical result, 5 December 2026. B-003 passed static placement. Overall
Experiment B remains inconclusive.** The matched stock and replacement links
completed collection. Independent review traced the required production
instructions and bounded the module-owned stack frames. It also identified
a USB transfer retirement defect. B-003 observed no target DMA corruption.
The launcher and container exited zero, consuming the approval for this pair.
[Accepted ADR 0014](../../docs/decisions/0014-stock-dipp-ehci-network-backend.md)

## Measured placement

The half-open occupied page intervals agreed when computed independently
from physical and virtual LOAD addresses. Both images used four executable
and 24 writable pages. The replacement added zero pages in either space.

| Image and role | Occupied bytes | Reservation bytes | Page interval in both spaces | Page margin | Reservation margin |
| --- | ---: | ---: | --- | ---: | ---: |
| Stock executable | 16,256 | 20,480 | `[0x13780000, 0x13784000)` | 128 | 4,224 |
| Replacement executable | 15,992 | 20,480 | `[0x13780000, 0x13784000)` | 392 | 4,488 |
| Stock writable | 95,484 | 147,456 | `[0x13785000, 0x1379d000)` | 2,820 | 51,972 |
| Replacement writable | 96,640 | 147,456 | `[0x13785000, 0x1379d000)` | 1,664 | 50,816 |

The maps reconcile sections, padding, veneers, COMMON, BSS and the kept
stack. Both conversions preserved the NOTE, payloads, addresses and RX/RW
roles. The zero-origin information table occupies 52 separate bytes. The
NOTE specifies entry `0x13780000` and priority `0x48`. The 256-byte
replacement controller state ends at the base of the 12,288-byte startup
stack, `[0x13799980, 0x1379c980)`. Both endpoints are eight-byte aligned.
[Pinned linker script](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/link.ld)

The replacement used 2,544 fewer executable bytes and 28 fewer writable
bytes than B-002. Its executable span was 264 bytes below stock. The
336-byte signed division contribution disappeared. Deadline arithmetic
retained the 284-byte unsigned division member. The pass belongs to the
measured merge. The subsequent retirement correction has no ARM measurement.
[B-002 attribution and verdict](second-b-attempt.md)

## Independent retained-instruction findings

| Path | What the reviewer followed in the measured ELF |
| --- | --- |
| Startup and USB | ARM entry through the Thumb target at `0x13780511`, heap, timers, EHCI initialisation and dispatch. Exact-root open performs discovery and allocates a cookie. Companion handoff, child VID/PID acquisition, list, close, control and bulk are reachable. The final discovery retry can repeat indefinitely. |
| IPC and DMA | The packed 16-byte ioctlv snapshot at `0x1378034e` leads to shared USB, SD and provider admission. Canonical 32-byte extents exclude the reservation and retained loans. Direct USB uses the submitted physical interval through `0x13880000`. A control start above the limit takes the bounce path. |
| Provider and transport | `nd_ios_dispatch` at `0x137827b0` reaches PREPARE, STATUS, ARM, six-byte WFS OPEN and bounded WFS READ. The worker entry resolves to `0x13782011` in Thumb state. NCD, KD and SO use production IOS veneers. The reviewer resolved the clock and send/receive callbacks, fixed-newstyle GO negotiation, header and sample verification, short I/O, cookie checking and expiry. |
| Completion and isolation | Worker cache publication, private completion and public wake lead to `nd_ios_tick` at `0x1378261c`. It checks sequence, owner, result and deadline. Rollback restores the caller's old bytes in 512-byte pieces. Close, cancellation, late completions and uncertain replies reach refusal and loan retention. |
| Controller, SD and timers | The qTD builder checks packet rounding. Completion accounts non-setup bytes and halts on the current URB. Private SD reads and writes share the checked ten-attempt retry loop at `0x137815b4`. Timer, watchdog and per-dequeue paths remain reachable. Synchronous controller work can delay an acknowledgement. |

The link selected the private SDHC and SDIO implementations and excluded the
local WBFS, partition mapper, physical USB disk and disk keepalive paths.
[Measured overlay](https://github.com/lloydsmart/wii-netdisc/blob/681eb2b5798d82b9872526779d6813a63fd54a49/research/experimental_ehci/integration.patch) ·
[Measured provider](https://github.com/lloydsmart/wii-netdisc/blob/681eb2b5798d82b9872526779d6813a63fd54a49/research/experimental_ehci/nd_ios.c)

**Source- and instruction-supported defect.** At `0x13780c82`, failure of
the first transfer handshake bypasses the second. Failure of the second
handshake also reaches the call to `qh_end_transfer` at `0x13780caa`. The
second handshake reads the traversal cursor. Neither that value nor the
cache operations establish that EHCI released a prefetched reference.
Cleanup resets the pool cursor at `0x137808ec`. The control wrapper can
copy back and free its bounce at `0x13780d96`, and the dispatcher can reply
on a direct buffer. This finding also applies when the cursor check succeeds.
[Measured transfer overlay](https://github.com/lloydsmart/wii-netdisc/blob/681eb2b5798d82b9872526779d6813a63fd54a49/research/experimental_ehci/integration.patch) ·
[EHCI revision 1.0, §4.8.2](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/ehci-specification-for-usb.pdf#page=82)

## Simultaneous resource ledger

| Resource | Measured reservation and reviewed demand |
| --- | --- |
| Controller arena | 65,536 bytes starting at `0x137893c0`. The 23,552-byte DMA prefix uses 8,192 bytes on first initialisation, comprising 3,136 alignment, 4,096 periodic, eight 96-byte qTDs and two 96-byte QHs. A four-byte cursor lives outside it. The repeat-init guard also covers partial allocation. |
| Arena tail | The window starts at `0x1378efc0` (32,768 bytes), edge at `0x13796fc0` (512), worker stack at `0x137971c0` (8,192) and receive buffer at `0x137991c0` (512). All five slices are disjoint. Initialised prefix plus reserved tail consumes 50,176 bytes including alignment. |
| General heap | 16,384 bytes at `0x137852a0`. The sleep queue retains 64 and setup retains eight. One 65,535-byte control bounce would bring requested payload to 65,607 bytes. At most 16,312 bounce bytes fit before metadata, alignment and fragmentation. The review calculated 16,192 for the public comparison allocator in this allocation order. IOS57 capacity remains open. Null allocation returns before copying or submitting DMA. Bulk uses the caller's buffer and SD uses static storage. |
| Module stack frames | Dispatcher ≤408 of 12,288 bytes, including nested discovery, clear-halt, control, qTD construction and memset. Worker ≤368 of 8,192, including the receive and deadline callbacks. The remaining 11,880 and 7,824 bytes precede external IOS costs. The 16-byte snapshot is already charged. These bounds describe the measured instructions. |
| Provider and IPC | The 428-byte provider includes 32 root slots and three 80-byte loan records, each with nine canonical extents. One WFS caller can lend 32,768 bytes while two immediate records remain occupied. The profile reserves 256 bytes, work and completion 32 each, client 72. Network control, vectors, transmit and reply statics use 64, 24, 32 and 32 bytes respectively. |
| IOS objects and handles | Two threads, one heap handle, six queues and six timers across the module. The public queue uses 128 static bytes. One completion wake occupies an existing slot. Up to two network service handles overlap, or SO and one socket. SD may also retain its slot handle. Kernel storage, blocked-call retirement, cache handoff, actual scheduling and IOS stack charges remain unresolved. |

[Measured allocator](https://github.com/lloydsmart/wii-netdisc/blob/681eb2b5798d82b9872526779d6813a63fd54a49/research/experimental_ehci/nd_arena.c) ·
[Pinned heap caller](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/mem.c) ·
[Comparison allocator](https://github.com/DacoTaco/StarStruck/blob/ec0508f1db187f97764e6c1ac4b0076c09ec77f4/kernel/source/memory/heaps.c)

## Measurement identities

| Item | Recorded identity (SHA-256 unless labelled Git) |
| --- | --- |
| Merge / signed implementation (Git) | `681eb2b5798d82b9872526779d6813a63fd54a49` / `ac08b9d13fb0d80238b7a188a740d03dd7498832` |
| Owner signing fingerprint | `02EBB31CC0032A86C2C0401A1534542E61DC82D3` |
| Preparation / executed plan | `d22e48c0647f553bd82c0fbfe032adf1e7f529ba6788e6fe01625150477675bc` / `ae84eca7aff1d68a6f79134809c77d90db12c65e86499218c33100fef1f19dba` |
| Attempt manifest (1,606 files) | `0472f92c80c559ad787eabd17eef9ddd3444f007644ba59aa14ded0f9dec2d82` |
| d2x (Git) / selected source tar | `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` / `282e33e7354c2d0d9e424bf59e8b28af5e143db740108f3d70314902b8bce164` |
| Stock / replacement source inventories | `d565e31553c1ff3bb709d732b782d506947dafbf04a610678a1182b3d86ccea1` / `9df90edc1962f411549c746ab042cac4efe76fbcd22cfba24315583a2d32d742` |
| Linux image / r32 archive | `e9e16c61ea044ea620807493e57f40d165265fb16845747ba71a06bfaabf0167` / `7ca6fafef13876e2e565b4421e2d240c4532c7f0d15f4ffe1e2ed3c485748cd6` |
| Converter / original linker script | `33646da67e8d5efd558544f759367c3421762d3cb9ab0ab552dbaaf21cb8c97e` / `7335a703d4f4f27813a3bc9b1c35218e6dd9c84504d40d5dc2a6180bcba6d47d` |
| Release ZIP / release DIPP member and both inputs before and after (7,800 bytes each) | `c2c7c9c5dad247c48f561a2b08f74359227e09271104dec814dbab4ad97e68d3` / `2ea1593075912a31a2461c1fef4a1405fd7ae27ad46a052738753dcf1b3e8ca7` |
| Stock map / original ELF / converted ELF | `987404066d0705141e3563499669d928ed7c22571cb767a1066093d76eea22e6` / `a4c77510583d713703867e4a9f81bca7520fe40defa697b6c0c5b24f2e106439` / `09bdca8023562aa6a1888b68e204a1204c720d9896a428756a443d939f22c031` |
| Replacement map / original ELF / converted ELF | `5faf06e0acbb9f1eda8366260141a3da57c81efaf8559c5afe7d5a0cd089f015` / `0f86bc76f27c2ade09d680003f6948db4c8cc7972c03904e73632cd2903b15d6` / `421a65b15160a8d22c21bd34e9b9d1efd44694538f2ecde4be61d451db259754` |
| Both deterministic ordinary archives | `e92c16ec36c9e62085d0447991defb8ab48b10d46dd9c7e7ad857337cc07ca26` |
| Common main.o / start.o | `2c1ae6632d67288fb88945710004e3e182705c06ff6d6bd0d6febb3a61741fa8` / `dcbbc2691f067a491819232a30337c984a0c93d51ad5b641eb20bd4a4ca564b8` |

All three B attempts reproduced the stock map and both stock ELF identities.
The B-003 ordinary archives matched byte-for-byte, including all 22 members
and their symbol index. The independent reviewer matched the archived project,
pinned upstream source and reconstructed replacement inventory to the build.
[First B pair](first-b-attempt.md) · [Second B pair](second-b-attempt.md)

The previous Experiment A failed at 57/58 on its measured implementation.
The strict synchronous-controller acknowledgement deadline remains open.
ADR 0013 retains its fallback static fit. R0 remains open and the hardware
recovery gate remains closed.
[Historical A verdict](second-attempt.md) · [ADR 0013 result](../dip-rebalance-sizing-results.md)
