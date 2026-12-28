# ADR 0009: Refuse ambiguous local storage restoration

- Status: Accepted
- Date: 2026-11-29
- Decision owner: Lloyd Smart
- Amends: [ADR 0007, restore and launcher contract][restore]

## Source basis

**Source-verified.** At d2x revision `33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7`,
the two local storage setters in `DI_EmulateCmd` each clear their own bit and,
on successful initialisation, set it and cache the resulting mode and device.
WBFS followed by FRAG therefore caches both bits and the supplied list size.
FRAG followed by WBFS also caches both bits, with a fragment size of zero.
Enabling CRYPT before setting FRAG yields another reachable mixed mode,
even with WBFS clear. [Local setters in plugin.c][setters]

`DI_Config_Save` appends the list and `DI_Config_Load` reads it only when the
saved mode equals `MODE_FRAG` exactly. A complete mixed-mode header can thus
load successfully without restoring any list. At first DI initialisation,
`__DI_InitDriveEmulation` tests WBFS first, whereas `__DI_ReadUnencrypted`
tests FRAG first. With both bits set, reopening WBFS cannot satisfy the FRAG
read path. With FRAG and CRYPT alone, drive initialisation can attempt FRAG
without a restored list. These headers are reachable through valid live local
operations but lack the state required to restore the read route.
[Save and load in config.c][config] · [Drive initialisation][drive] · [Raw read][raw]

## Decision

Preserve valid live local operations, ordinary valid local WBFS restoration
with a checked reopen, and exact-mode local FRAG restoration with its required
list. At first DI initialisation, classify freshly identifiable saved state
before adopting the mode. For a local device (1 or 2) with FRAG alongside any
other mode bit and no list restored by the stock loader, latch terminal media
refusal before opening disc storage, initialising FRAG or publishing a readable
route. Prevent physical fallback and continue independent FFS load and setup.

Reuse the terminal media guards where practical. Keep the saved local tuple
(mode, device, fragment size) identifiable throughout refusal. Any subsequently
permitted save must write that tuple in the existing format so a compatible
reload refuses again. Require a complete write before reporting persistence
success. The stock save command checks only for a negative result, while
`DI_Config_Save` can return a short byte count. [Save command][save] · [Writer][config]

Keep the current instance blocked across saves, failed writes, setters and
resets. Missing, short or unreadable state cannot establish trusted recovery.
Preserve ADR 0007's device-3 and invalid-device requirements. In particular,
never assign device 3 or its canonical virtual refusal tuple to an ambiguous
local record. This amendment adds no general recovery mechanism or record format.
[Existing restore and fresh-start requirements][restore]

## Native fixture acceptance

Drive the real local setters, the permitted save command and the actual
configuration writer against synthetic storage. Feed the resulting bytes to
the real loader through first-DI initialisation in a fresh fixture instance.
Require the following histories and check the saved mode, device and fragment
size for each.

| Live history before save | Required observation at compatible first DI |
| --- | --- |
| Local WBFS then local FRAG | Both bits and the FRAG size survive. Refuse before either route opens. |
| Local FRAG then local WBFS | Both bits survive with size zero. Refuse even though WBFS was selected last. |
| Enable CRYPT then set local FRAG | FRAG and CRYPT survive with WBFS clear. Refuse before fragment initialisation. |
| Ordinary valid local WBFS | Reopen the selected local device and read the expected backing bytes. |
| Exact-mode local FRAG | Restore the saved list, initialise FRAG and read the bytes mapped by that list. |

For each refusal, observe zero disc-storage opens and zero fragment
initialisations during restoration. Supply an enabled FFS configuration and
observe its independent mount and mode setup. Exercise blocked media reads at
the real dispatchers. Require a negative result, untouched destination bytes
and zero physical fallback. Save the blocked instance, inspect the persisted
local tuple and repeat the refusal checks on compatible reload. Separately
inject an incomplete write, require save failure and verify the instance stays
blocked. These PC fixtures establish native behaviour under scripted I/O.
Target IOS57 persistence, dispatch and recovery guarantees remain unverified.

## Scope and gates

All other [ADR 0007][selector] and [ADR 0008][caller] requirements apply.
Retain the three-file upstream patch boundary under `source/dip-plugin/`
(`wbfs.c`, `wbfs.h`, `plugin.c`), the existing `WBFS_Read` body and WFS
interface, historical measurements, matched control and provenance requirements.
The other independent implementation review findings remain open.

Implementation remediation requires independent review and merge of ADR 0009,
followed by separate authorisation. Compiling either matched ARM input
requires fresh owner approval and manual dispatch for the exact reviewed
merged implementation SHA. R0 remains open. The hardware recovery gate
remains closed.

[selector]: 0007-minimal-dip-selector-sizing-link.md
[restore]: 0007-minimal-dip-selector-sizing-link.md#restore-and-launcher-contract
[caller]: 0008-legacy-frag-caller-contract.md
[setters]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L448-L562
[config]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/config.c#L68-L154
[drive]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L167-L219
[raw]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L74-L100
[save]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L575-L629
