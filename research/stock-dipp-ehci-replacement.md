# Replacing USB game storage behind stock DIPP

**R0-01/02/03/04/06 · 2 December 2026 · original Wii, IOS57 v5918, d2x-v11-beta3.**
The owner requires one unmodified game from an explicitly selected raw ISO
over wired Ethernet. A dedicated experimental cIOS may give up local game
storage. Under that requirement, **replace the USB WFS disc provider inside
EHCI**. Stock DIPP already supplies a disc-relative read suitable for NBD.
The earlier same-ID counterexample still applies to a provider that must
choose between local and network images. Dedicating WFS to one immutable
export removes that choice. It still requires a trusted initial selection.
[Earlier selection study](wbfs-provider-selection-study.md) ·
[Proposed ADR 0014](../docs/decisions/0014-stock-dipp-ehci-network-backend.md)

## Two existing interfaces

**Source-verified (R0-01).** This comparison traces public d2x
`33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7` against Wii NetDisc
`f4957688db00f7e7ace1b5a9674b8f27aa6a2d7e`. Both device names on this
base enter the EHCI module. Neither candidate needs a locally mounted game
image. [Base map][map] · [Earlier trace][trace]

| Candidate | What stock DIPP supplies | What the provider must supply |
| --- | --- | --- |
| **A. USB WFS, preferred** | Setter `0xF4`, device 1, opens `/dev/usb2` in mode 1. WFS OPEN has one six-byte ID input. WFS READ has two u32 inputs (logical word offset and byte length) and one destination of exactly that length. | Select on OPEN status zero. On READ, widen before multiplying by four and check the entire interval against the bound export. Return zero for complete coherent output and a negative result for failure. The client passes nonzero statuses through. READID inspects the header after a positive result. [WBFS_Open and WBFS_Read][client] · [DIPP read and READID][read] |
| **B. FRAG virtual sectors** | Setter `0xF9` takes an indirect, cache-cleaned list and returns its initialisation result in an output word. For an ISO of `N` complete 512-byte sectors, a 24-byte header and single extent `(N,1,1), (0,0,N)` map ISO sector zero to virtual LBA zero. DIPP copies/indexes the list, stages partial sectors and sends whole sectors directly. | Supply consistent virtual geometry and LBA/count reads. USB needs successful UMS INIT and a nonzero capacity with sector size. A cached fd can skip that query. SD fixes the size at 512, ignores INIT status and accepts nonnegative reads, so virtual SD failure must be negative. Keep ordinary disk clients away from the ISO address space. [Frag_Init and Frag_Read][frag] · [USB client][ums] · [SD client][sd] |

## What can make room in EHCI?

**Source-verified (R0-03).** USB WFS currently initialises a physical disk,
reads its capacity, opens a WBFS partition and looks up the ID. SD WFS
also references the same partition and block-map code. Replace USB WFS and
refuse SD WFS to remove both local disc paths. With an SD-based launcher and
native NAND, physical USB mass-storage enumeration of LUNs, SCSI commands,
sector I/O, retry/stress and disk keepalive are candidates for removal.
FAT-on-USB and USB emuNAND consume raw USB storage and would invalidate that
profile. Retain ordinary SD, generic USB device discovery and companion handoff,
VID/PID opens, control/bulk transfers, DMA, timers and the shared dispatcher.
Generic USB and disk-specific code compile together in TinyEHCI. Follow the
linked calls before crediting any saving. [USB WFS][usbwfs] · [SD WFS and raw SD][sdserver] ·
[TinyEHCI][tiny] · [FAT disk consumers][fat]

| Stock EHCI capacity or reservation | Bytes |
| --- | ---: |
| Executable, `[0x13780000, 0x13785000)` | 20,480 |
| Writable, `[0x13785000, 0x137a9000)`, including rodata and BSS | 147,456 |
| General heap backing / controller arena / dispatcher stack | 16,384 / 65,536 / 12,288 |

The three reservations leave at most 53,248 writable bytes **before** other
statics and padding. EHCI allocates its schedule, queue heads and transfer
descriptors from the aligned arena. The disk driver's 4,112-byte transfer
buffer is a live general-heap allocation. Removing it relieves peak demand
without shrinking the heap backing. Stock EHCI occupied spans and dispensable
bytes have no matched measurement in this baseline. [Linker script][layout] ·
[Heap][heap] · [Arena][arena] · [DMA clients][dma] · [Stack][stack] · [Disk allocation][disk]

## Execution and the limits of provider refusal

**Source-verified dependency, conditional deadlock (R0-02/06).** DIPP waits
synchronously. One 32-entry queue serves USB, SD and a ten-second physical-disk
watchdog. A TCP wait in that loop stalls all three. If SO → ETH → wired
adapter needs that consumer for a transfer or completion, it also stalls TCP.
The actual ETH/controller route and EHCI worker's NCD/KD/SO authority on this
target remain unknown. A worker in the same image could own the connection
while the dispatcher retains the original IPC, serves USB and arbitrates
completion against a deadline. Two waits precede usable network dispatch.
`ehci_release_ports` polls port 2 before the loop starts. On first-root
discovery, `ehci_init_port` can repeat a failed descriptor read with an
unchanged retry counter. A queue expiry cannot end either stall. The proposed
fixture observes startup and discovery from a separate process. Hardware
abort and bounded handback remain open. [Port release and discovery][release] ·
[Descriptor retry][retry] · [EHCI_Loop and watchdog][loop] ·
[ARM networking precedent][net] · [IOS57 lifecycle](r0-02-r0-03-ios57-v5918-network-lifecycle.md)

**Source-verified launch limits (R0-01/06).** DIPP restores the saved mode
before checking any media and ignores the reopen result. The setter clears
WBFS before attempting a new open, leaves geometry intact and can leave a
root fd on failure. FRAG takes precedence on reads. The DVD5 layer check
treats every nonzero probe result alike. A locked WFS provider cannot stop a
caller that continues down another DI route. The trusted launcher must control
first DI access and establish native NAND independently of disc state.
DIPP reads `/sys/ffs.cfg` separately. With a loaded active mode it attempts
the FAT mount and then sets ISFS mode even if the mount failed. Admit only
absent or verified disabled FFS state. The launcher must also check the
binding, probe, partition, apploader and each section read before handoff.
GX's apploader loop discards that read result. [FFS restore][restore] · [Apploader_Run][apploader]
Encrypted partition re-entry and game-visible error translation remain open.
[DIPP restore, setters and dispatch][plugin] · [Selection assessment][assessment]

**Previously measured on PC.** Stock DIPP occupied 6,708 executable and 246,912
writable bytes. The ADR 0013 selector passed static review at 8,932 and
246,976 bytes with its rebalance. That fallback retains its verdict and
runtime gate. The new hypothesis is that a complete EHCI replacement fits
the pages already occupied by stock EHCI. It needs its own matched link and
protocol test. R0 remains open. [Reviewed DIPP results](dip-rebalance-sizing-results.md)

[map]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/data/ciosmaps.xml#L250-L302
[trace]: https://github.com/lloydsmart/wii-netdisc/blob/f4957688db00f7e7ace1b5a9674b8f27aa6a2d7e/research/storage-integration-architecture.md
[client]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/wbfs.c#L26-L98
[read]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L42-L165
[frag]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/frag.c#L135-L341
[ums]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/usbstorage.c#L57-L225
[sd]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/sdhc.c#L25-L97
[usbwfs]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/wbfs.c#L34-L96
[sdserver]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/sdhc_server.c#L59-L199
[tiny]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L1100-L1101
[fat]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/fat-module/diskio.c#L41-L150
[layout]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/link.ld#L5-L59
[heap]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/main.c#L34-L60
[arena]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/usb_os.c#L33-L64
[dma]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci-mem.c#L42-L69
[stack]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/start.s#L28-L55
[disk]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/usbstorage.c#L878-L915
[loop]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/loop.c#L283-L466
[net]: https://github.com/ymweiss/HAI-Riivolution/blob/e67de6991ec24252acadd2c4b0918f21e83c2528/libios/source/network_wii.c#L301-L411
[plugin]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c
[assessment]: https://github.com/lloydsmart/wii-netdisc/blob/f4957688db00f7e7ace1b5a9674b8f27aa6a2d7e/research/minimal-dip-selector-assessment.md
[release]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L1014-L1041
[retry]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/ehci-module/tinyehci/ehci.c#L944-L992
[restore]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L196-L217
[apploader]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/apploader.c#L43-L78
