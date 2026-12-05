/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef ND_VECTORS_H
#define ND_VECTORS_H

#include "nd_ios.h"

enum nd_dma_path { ND_SD_DMA, ND_USB_BULK_DMA, ND_USB_CONTROL_DMA };

int nd_valid_sd(const nd_ioctlv *call);
int nd_list(const nd_ioctlv *call, u32 inputs, u32 outputs);
int nd_transfer_list(const nd_ioctlv *call, u32 count, int allow_all_input);

/* Operand helpers require a successfully admitted list. */
int nd_args(const ioctlv *v, unsigned count, u32 width);
int nd_dma_payload(ioctlv slot, u32 bytes, enum nd_dma_path path);
void nd_cache_vectors(ioctlv *v, unsigned first, unsigned end, int release);

static inline int nd_payload(ioctlv slot, u32 bytes, u32 alignment)
{
    return slot.len >= bytes && (!slot.len || !((uintptr_t)slot.data & (alignment - 1)));
}

#endif
