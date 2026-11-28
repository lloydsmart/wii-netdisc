# ADR 0008: Preserve the legacy local FRAG caller contract

- Status: Accepted
- Date: 2026-11-28
- Decision owner: Lloyd Smart
- Amends: [ADR 0007, source boundary and admission, item 2][admission]

## Evidence and blocker

**Source-verified.** In USB Loader GX, `WDVD_SetFragList` puts the list address
and byte count in command words 2 and 3. It flushes the list separately with
`DCFlushRange`. The buffers passed to `IOS_Ioctl` are the command and result
buffers. The list has no separate IPC vector. Requiring its bytes to lie
inside the ioctl input would reject this existing caller. [GX sender][gx]

In stock d2x, the FRAG branch of `DI_EmulateCmd` calls `Frag_Close` and clears
FRAG mode before converting the address and calling `Frag_Init`. For an external
list, `Frag_Init` synchronises and copies the supplied bytes into DIP storage.
`VirtToPhys` masks an address bit. `DMA_CheckRange` calculates a length from
numeric address windows, size and alignment. Neither helper establishes that
the bytes are accessible or will remain available until the copy completes.
The implementation stopped because the public IOS57 evidence could not justify
proving readability before closing the old route or forwarding the setter.
[Setter][setter] · [Copy][copy] · [Address conversion][convert] · [DMA range check][dma]

**Reported PC observation.** The implementation agent reported that
`DMA_CheckRange` accepted the same range before and after host-page protection
was changed to deny access. This observation concerns the native host process.
IOS57 memory accessibility and enforcement remain unverified.

## Decision

In the idle/local state, apply the following admission rules to FRAG (`0xF9`).

1. At the length-bearing ioctl boundary, require a stable, readable, word-aligned
   16-byte command envelope. Check agreement between the outer selector and the
   embedded command byte. Validate the device before interpreting a zero field.
   Accept device 0 for disable or local devices 1 (USB) and 2 (SD). For those
   admitted devices, preserve stock disable when device, address or size is zero.
2. For initialisation, validate the numeric extent of the supplied list,
   including alignment, the size bound of `sizeof(FragList)`, address bounds
   and non-wrapping address arithmetic across the full range. Require an aligned,
   writable result word covered by `iobuf/iolen`. Reject structural errors before
   forwarding the setter, closing the current route or changing its mode.
3. For a structurally valid local initialisation, rely on the caller to supply
   a readable, coherent list and keep it available through the synchronous copy.
   These are target prerequisites beyond what the numeric checks establish.
   Preserve the stock result convention: DIP writes the signed `Frag_Init`
   result into the output word and returns zero from the handled inner branch.
   The experiment adds no transfer protocol, fault recovery, extra full-size
   list buffer or frontend requirement. [Stock FRAG branch][setter]
4. During virtual selection in progress, a committed virtual binding or terminal
   refusal, reject every FRAG setter, including disable, at both dispatchers
   before accessing the indirect list, closing a route or forwarding to the
   original handler. Device 3 remains exclusive to WBFS selection.

## Fixture and consequences

The native fixture must drive valid local initialisation with explicitly
readable synthetic list storage outside the command buffer. Verify the stock
result and local route behaviour, including disable. Exercise malformed and
mismatched envelopes, invalid devices (including 3), invalid numeric extents,
alignment and wraparound, and missing required result storage. Assert that
structural rejection preserves the prior route with zero closes or forwarding.

In each of the three virtual states, exercise the real dispatchers with a FRAG
setter whose indirect list cannot be read by the fixture. Require refusal,
zero list accesses, zero closes and zero forwarding. An inaccessible list in
an otherwise structurally valid idle/local request is outside the legacy caller
contract. The fixture cannot establish safe handling of arbitrary inaccessible
pointers. All other [ADR 0007 fixture requirements][fixture] apply.

This amendment allows the bounded PC experiment to resume **only after
independent review and merge of ADR 0008, followed by separate implementation
authorisation**. All other ADR 0007 requirements apply, including virtual
admission, geometry, checked arithmetic, signed status, ownership of buffers,
provider retirement, persistence and terminal refusal. The upstream patch
boundary remains `wbfs.c`, `wbfs.h` and `plugin.c` under `source/dip-plugin/`.
Retain the existing `WBFS_Read` body, WFS interface, historical matched stock
control and all measurement, review and provenance requirements. Compiling
either ARM input requires fresh owner approval and manual dispatch for the
exact reviewed merged implementation SHA. [Measurement and gates][measurement]

Before hardware use, evidence is still required for actual IOS57 accessibility,
cache coherence, caller authority, serialisation and buffer lifetime. The wider
runtime architecture remains undecided. R0 remains open and the hardware
recovery gate remains closed.

[admission]: 0007-minimal-dip-selector-sizing-link.md#source-boundary-and-admission
[fixture]: 0007-minimal-dip-selector-sizing-link.md#native-fixture-acceptance
[measurement]: 0007-minimal-dip-selector-sizing-link.md#matched-measurement-and-interpretation
[gx]: https://github.com/wiidev/usbloadergx/blob/e25c4f3501ed957b7db73f79c51fdf00715ab2e2/source/usbloader/wdvd.c#L402-L425
[setter]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/plugin.c#L525-L561
[copy]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/frag.c#L229-L283
[convert]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/cios-lib/tools.s#L82-L85
[dma]: https://github.com/wiidev/d2x-cios/blob/33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7/source/dip-plugin/dma.c#L22-L56
