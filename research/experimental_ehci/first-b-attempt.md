# First Experiment B attempt and retained stock replay

**Historical result, 3 December 2026.** The first ADR 0014 attempt is
inconclusive. Stock EHCI linked and converted successfully. Stock archive
reconciliation stopped the collector before the replacement build began.
The container and launcher both exited 1, consuming the single-use approval.
Replacement occupancy, any overflow and matched static fit remain unknown.

| Local execution identity | Value |
| --- | --- |
| Merged develop | `74fc7c725fe5d96c77def96b3963b76b829a6282` |
| Executed plan SHA-256 | `3abea4dd86a00dcca52dc1cff0dd1bfad6e32eedfde645ab112fffc8d5fe8433` |
| Attempt inventory | 1,448 files, manifest SHA-256 `0be8b61af4676516bbab2f55229f23a465fc69edadc4ac45db9258b39bf7ae69` |

**Experimentally verified on PC by read-only replay.** The GNU ld 2.20.1
allocation table lists seven tentative definitions from the selected
`rijndael.o` archive member. Their input sizes and alignments account for
1,020 bytes in a single discarded COMMON row at zero. None appears as a
definition in the linked ELF. The collector had required that row to belong
to `.bss` during archive selection. The same map places three tentative
definitions from loose `tinyehci.o` in 440 bytes of `.bss`, including two
padding bytes. Their linked sizes and addresses agree with the object and map.

The complete stock inspection also verified the four mergeable byte-string
inputs and one fill byte in the 192-byte `.rodata` section. The stock NOTE
and startup symbols place the 12,288-byte stack at
`[0x137994fc, 0x1379c4fc)`. Its top has four-byte alignment. The pinned
`start.o` requests byte alignment for `.ios_bss`, and the stock script rounds
the end of `.bss` to four bytes. Stack behaviour on IOS remains open.

| Stock ordinary LOAD | Occupied bytes | Reservation bytes | Reservation margin | Physical page interval | Virtual page interval | Bytes to occupied page end |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| Executable | 16,256 | 20,480 | 4,224 | `[0x13780000, 0x13784000)` | `[0x13780000, 0x13784000)` | 128 |
| Writable | 95,484 | 147,456 | 51,972 | `[0x13785000, 0x1379d000)` | `[0x13785000, 0x1379d000)` | 2,820 |

These page-end margins assume unchanged LOAD starts. ADR 0014 limits each
role to its occupied stock pages in both address spaces. The 52-byte
zero-origin information table is accounted for separately.

Replay reconciled source identities, build recipes and ordering, archive
selection, original and converted headers and payloads, section contributions
and padding, NOTE, entry, startup stack and stock symbol anchors. The before
and after DIPP records match the independent 7,800-byte release member.
A fresh approved pair is required for replacement evidence, matched archive
and common-object comparisons and page deltas. Independent instruction-path
and simultaneous live-resource review still precedes a fit verdict.
[Collector](../../scripts/ehci_footprint.py) ·
[Measurement contract](../../docs/decisions/0014-stock-dipp-ehci-network-backend.md)
