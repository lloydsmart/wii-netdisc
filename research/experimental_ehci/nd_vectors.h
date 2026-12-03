/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef ND_VECTORS_H
#define ND_VECTORS_H

#include "ipc.h"
#include "nd_ios.h"
#include "syscalls.h"
#include <stdint.h>

/* IOS checks its mappings. Check the arithmetic and ABI extents before the
 * stock cache helpers traverse any descriptors. Their byte count is s32. */
static inline int nd_span(const void *p, u32 len, u32 alignment)
{
    uintptr_t address = (uintptr_t)p;
    return !len || (len <= INT32_MAX && !(address & (alignment - 1)) && nd_ios_caller_span(p, len));
}

int nd_valid_sd(ipcmessage *message);

static inline int nd_list(ipcmessage *message, unsigned count)
{
    /* Only fixed counts 3, 4 and 7 reach this helper. */
    ioctlv *v = message->ioctlv.vector;
    unsigned i, j;
    u32 bytes = count * sizeof(*v);
    if (!nd_span(v, bytes, 4) || nd_ios_overlap(v, bytes, message, sizeof(*message)) ||
        !nd_ios_claim(v, bytes))
        return 0;
    nd_ios_cache(v, bytes, 0);
    /* Stock FlushVector rereads the descriptors after the transfer. Keep
     * their storage and the reply intact. Outputs must also be independent
     * of every other operand, including the GETDEVLIST count output. */
    for (i = 0; i < count; ++i) {
        if (!nd_span(v[i].data, v[i].len, 1) ||
            nd_ios_overlap(v[i].data, v[i].len, message, sizeof(*message)) ||
            nd_ios_overlap(v[i].data, v[i].len, v, bytes) || !nd_ios_claim(v[i].data, v[i].len))
            return 0;
        if (i >= message->ioctlv.num_in)
            for (j = 0; j < count; ++j)
                if (j != i && nd_ios_overlap(v[i].data, v[i].len, v[j].data, v[j].len))
                    return 0;
    }
    return 1;
}

static inline int nd_arg(ioctlv slot, u32 width)
{
    if (slot.len != width || !nd_span(slot.data, width, width))
        return 0;
    nd_ios_cache(slot.data, width, 0);
    return 1;
}

static inline int nd_payload(ioctlv slot, u32 bytes, u32 alignment)
{
    return slot.len >= bytes && nd_span(slot.data, slot.len, alignment);
}

static inline int nd_physical_ram(uintptr_t address, u32 bytes)
{
    return (address >= 32 && address < 0x01800000 && bytes <= 0x01800000 - address) ||
           (address >= 0x10000000 && address < 0x14000000 && bytes <= 0x14000000 - address);
}

enum nd_dma_path { ND_SD_DMA, ND_USB_BULK_DMA, ND_USB_CONTROL_DMA };

static inline int nd_dma_payload(ioctlv slot, u32 bytes, enum nd_dma_path path)
{
    uintptr_t address = (uintptr_t)slot.data;
    if (!nd_payload(slot, bytes, 1))
        return 0;
    if (!address)
        return !bytes;
    /* usb_os.c and sdio.c pass the address through. A bit-31 alias can
     * identify an owned cache line without being a controller address. */
    if (!nd_physical_ram(address, bytes))
        return 0;
    if (path == ND_SD_DMA)
        return 1;
    /* ehci_control_message bounces starts above its last direct address.
     * Bulk never bounces. Check the last transferred byte on direct paths. */
    const uintptr_t last = 0x13880000;
    if (address > last)
        return path == ND_USB_CONTROL_DMA;
    return !bytes || bytes - 1 <= last - address;
}

/* The original shared archive keeps its own helpers. In the EHCI-private
 * USB/SD parser acquire and release precisely the prevalidated complete lines. */
static inline void nd_invalidate_vectors(ioctlv *v, u32 inputs, u32 outputs)
{
    u32 i;
    for (i = 0; i < inputs + outputs; ++i)
        nd_ios_cache(v[i].data, v[i].len, 0);
}

static inline void nd_flush_vectors(ioctlv *v, u32 inputs, u32 outputs)
{
    u32 i;
    for (i = inputs; i < inputs + outputs; ++i)
        nd_ios_cache(v[i].data, v[i].len, 1);
}

#endif
