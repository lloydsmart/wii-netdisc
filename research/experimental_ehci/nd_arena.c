/* SPDX-License-Identifier: GPL-3.0-only */
#include "nd_arena.h"

#include <stdint.h>
#include <string.h>

/* Both the controller and the IOS transport use cache-line-aligned memory.
 * Keep the stock BSS size and alignment. DMA alignment losses come out of
 * the prefix. Each tail offset is independently a multiple of 32. */
static struct {
    unsigned char dma[ND_DMA_PREFIX];
    unsigned char window[ND_WINDOW_BYTES];
    unsigned char edge[ND_EDGE_BYTES];
    unsigned char stack[ND_STACK_BYTES];
    unsigned char rx[ND_RX_BYTES];
} arena __attribute__((aligned(32)));

typedef char arena_size_must_match_stock[(sizeof(arena) == ND_ARENA_BYTES) ? 1 : -1];
static unsigned int dma_used;

void *nd_ehci_dma_alloc(int size, int alignment, int crossing)
{
    /* Every pinned caller requests 32-byte alignment and a 4 KiB boundary.
     * The periodic schedule itself occupies a whole page. */
    if (size <= 0 || size > 4096 || alignment != 32 || crossing != 4096)
        return 0;

    uintptr_t current = (uintptr_t)(arena.dma + dma_used);
    unsigned int padding = (unsigned int)(-current & 31U);
    unsigned int page_offset = (unsigned int)((current + padding) & 4095U);
    if ((unsigned int)size > 4096U - page_offset)
        padding += 4096U - page_offset;

    unsigned int remaining = ND_DMA_PREFIX - dma_used;
    if (padding > remaining || (unsigned int)size > remaining - padding)
        return 0;

    unsigned char *p = arena.dma + dma_used + padding;
    dma_used += padding + (unsigned int)size;
    memset(p, 0, (unsigned int)size);
    return p;
}

unsigned char *nd_ehci_window(void) { return arena.window; }

unsigned char *nd_ehci_edge(void) { return arena.edge; }

unsigned char *nd_ehci_stack(void) { return arena.stack; }

unsigned char *nd_ehci_rx(void) { return arena.rx; }
