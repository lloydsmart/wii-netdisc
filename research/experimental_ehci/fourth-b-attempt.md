# Fourth Experiment B attempt

**Historical result, 6 December 2026. B-004 failed static placement.** Both
EHCI links and conversions succeeded. The collector reached the matched
page comparison and correctly rejected a fifth executable page in both
address spaces. The launcher and container exited 1. This pair consumed
its approval. Independent instruction review also confirmed a controller
status-polling defect in the measured replacement.
[ADR 0014](../../docs/decisions/0014-stock-dipp-ehci-network-backend.md) ·
[Measured overlay](https://github.com/lloydsmart/wii-netdisc/blob/9f5ccb20466e3114405868103e9da8bddc1354d8/research/experimental_ehci/integration.patch)

## Measured placement and attribution

| Image and role | Occupied bytes | Occupied pages, physical and virtual | Margin to original reservation |
| --- | ---: | --- | ---: |
| Stock executable | 16,256 | `[0x13780000, 0x13784000)` | 4,224 |
| Replacement executable | 16,488 | `[0x13780000, 0x13785000)` | 3,992 |
| Stock writable | 95,484 | `[0x13785000, 0x1379d000)` | 51,972 |
| Replacement writable | 96,640 | `[0x13785000, 0x1379d000)` | 50,816 |

The original executable reservation accommodates the link. ADR 0014 also
limits the replacement to the stock control's four occupied pages. B-004
exceeded their 16,384-byte ceiling by 104 bytes. The 52-byte information
table, LOAD roles, entry `0x13780000` and NOTE priority `0x48` agree with
B-003. The writable span still leaves 1,664 bytes on the last occupied
page. The 12,288-byte startup stack at `[0x13799980, 0x1379c980)` has
eight-byte-aligned endpoints.
[B-003 placement and resource ledger](third-b-attempt.md) ·
[Pinned EHCI layout](https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/link.ld)

| Linked contribution | B-003 bytes | B-004 bytes | Change |
| --- | ---: | ---: | ---: |
| `ehci_do_urb` | 664 | 1,012 | +348 |
| `async_status` | 0 | 60 | +60 |
| `qh_urb_transaction` | 360 | 396 | +36 |
| `qh_end_transfer` | 92 | 124 | +32 |
| `nd_ios_usb_fault` | 0 | 32 | +32 |
| `usb_quarantine` | 0 | 16 | +16 |
| `ehci_init` | 156 | 168 | +12 |
| `ehci_control_message` | 200 | 212 | +12 |
| `EHCI_Init` | 80 | 64 | −16 |
| `handshake` | 220 | 184 | −36 |
| **Net executable growth** | | | **+496** |

The maps attribute 464 added bytes to `tinyehci.o` and 32 to `nd_ios.o`.
Unchanged archive contributions include the byte-swap and unsigned division
helpers. The private SD objects supply the replacement SD paths. The common
startup objects and the complete ordinary archive, including its 22 ordered
members and index, match between the two builds.

## Independent instruction review

| Measured path | Observed in the B-004 replacement |
| --- | --- |
| Startup | `EHCI_Init` reads the capability header and HCSPARAMS as words. `ehci_init` cleans the populated 96-byte permanent QH at `0x1378078c` before publishing ASYNCLISTADDR and enabling the schedule. |
| Transfer completion | Intermediate bulk IN qTDs carry a self-alternate, the final alternate terminates, and full transfers use ordinary successors. Short control IN alternates reach the mandatory status qTD. The status-stage wait reacquires the tail and rereads PORTSC and USBSTS at `0x13780ce2` and `0x13780cec`. The legacy handshake also resamples its inputs. |
| Retirement | Stopped unlink clears ASE and checks ASS before updating the head. It restores the list address before re-enabling the schedule. Normal unlink cleans the head, clears stale IAA, checks clear, rings IAAD, checks for fresh IAA and acknowledges it. Both paths call the defective status helper. |
| Return and quarantine | QH/qTD acquisition precedes toggle and byte accounting. HALT is checked before the short-bulk exit. The bounce wrapper copies the returned IN length only on success. Terminal failure detaches the current provider record and stops the submitter, retaining its frames, immediate loan and DMA backing even on resume. A separate pending WFS loan is cleared only on successful negative acknowledgement. |

At `0x13780a94` the linked polling helper reads USBSTS once. Its branch at
`0x13780aac` returns to `0x13780aa2`, past both the status load and fatal
test. Only HW_TIMER is sampled on that cycle. A delayed initial schedule
transition can time out before publication. Delayed ASS deassertion or IAA
clear/set after publication can send a retired or retiring controller into
terminal quarantine. Later fatal reads are also missed. The elapsed-time
check continues to bound the wait.
[Measured controller integration](https://github.com/lloydsmart/wii-netdisc/blob/9f5ccb20466e3114405868103e9da8bddc1354d8/research/experimental_ehci/integration.patch)

The reviewed dispatcher peak is **416 of 12,288 bytes**, including discovery,
clear-halt, control submission, descriptor allocation and nested memset.
The worker uses **368 of 8,192 bytes**. These module-frame bounds leave
11,872 and 7,824 bytes before external IOS costs. The terminal stop loop can
retain 280 bytes of submitting frames on the deepest discovery path.
The arena, general heap, caller loans, thread, queue, timer and handle counts
carry forward from B-003. Terminal quarantine can hold them indefinitely.
IOS heap overhead and fragmentation, kernel object and stack charges, cache
visibility, caller backing lifetime, blocked-call cancellation and scheduling
remain external assumptions. The last measured A result was 57/58. Synchronous
controller work can still delay a required acknowledgement.
[B-003 simultaneous resource ledger](third-b-attempt.md#simultaneous-resource-ledger) ·
[Experiment A deadline observation](second-attempt.md)

## Measurement identities

| Item | Git revision or SHA-256 |
| --- | --- |
| Merge / signed implementation | `9f5ccb20466e3114405868103e9da8bddc1354d8` / `44af35554505951812d1af235eaa24de2c9c4190` |
| Owner signing fingerprint | `02EBB31CC0032A86C2C0401A1534542E61DC82D3` |
| Preparation / executed plan | `bbbcddc3a3d6446326d99075b61f42dc9fb53e63a199decf824d72f7fe10d366` / `45b3204b681788289962123670a24ae2d20f4092d017a0ee1988ba97b23892e6` |
| Attempt manifest, 1,607 files | `b7be527b531cc1420746b2a3105f168e53c3bee90ed9313fe0e7858b9f4dc226` |
| d2x revision / selected public sources | `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` / `282e33e7354c2d0d9e424bf59e8b28af5e143db740108f3d70314902b8bce164` |
| Stock / replacement source inventories | `d565e31553c1ff3bb709d732b782d506947dafbf04a610678a1182b3d86ccea1` / `728841055bce88c14417cece28a1a1ac0fbc09d1e39d677ab4886eed86be1637` |
| Qualified Linux image / r32 archive | `e9e16c61ea044ea620807493e57f40d165265fb16845747ba71a06bfaabf0167` / `7ca6fafef13876e2e565b4421e2d240c4532c7f0d15f4ffe1e2ed3c485748cd6` |
| Original Wii release ZIP / 7,800-byte DIPP member, reference and both input copies before and after | `c2c7c9c5dad247c48f561a2b08f74359227e09271104dec814dbab4ad97e68d3` / `2ea1593075912a31a2461c1fef4a1405fd7ae27ad46a052738753dcf1b3e8ca7` |
| Converter / linker script | `33646da67e8d5efd558544f759367c3421762d3cb9ab0ab552dbaaf21cb8c97e` / `7335a703d4f4f27813a3bc9b1c35218e6dd9c84504d40d5dc2a6180bcba6d47d` |
| Common main.o / start.o | `2c1ae6632d67288fb88945710004e3e182705c06ff6d6bd0d6febb3a61741fa8` / `dcbbc2691f067a491819232a30337c984a0c93d51ad5b641eb20bd4a4ca564b8` |
| Both ordinary archives | `e92c16ec36c9e62085d0447991defb8ab48b10d46dd9c7e7ad857337cc07ca26` |
| Stock map / original ELF / converted ELF | `987404066d0705141e3563499669d928ed7c22571cb767a1066093d76eea22e6` / `a4c77510583d713703867e4a9f81bca7520fe40defa697b6c0c5b24f2e106439` / `09bdca8023562aa6a1888b68e204a1204c720d9896a428756a443d939f22c031` |
| Replacement map / original ELF / converted ELF | `48071a1829e09e5a97eee4e848afb1c8b16d4052bed49adfe36e02a72da877b7` / `adc1424aea11e25b4756ccab9f11316c23cadbb1e6b1fe508fc66b5aae51d804` / `c659fb1331bd44187cf346c032e81ea877a9ad545ff301d6075100b7e7067afe` |

The stock map and both stock ELF hashes repeat B-003. DIPP is the
`apps/d2x-cios-installer/d2x-v11-beta3/DIPP.app` member of the original
Wii release. ADR 0013 retains its fallback static fit. R0 remains open
and the hardware recovery gate remains closed.
[Official d2x release](https://github.com/wiidev/d2x-cios/releases/tag/d2x-v11-beta3) ·
[ADR 0013 result](../dip-rebalance-sizing-results.md)
