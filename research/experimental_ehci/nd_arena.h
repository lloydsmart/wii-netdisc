/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef ND_ARENA_H
#define ND_ARENA_H

enum {
    ND_ARENA_BYTES = 65536,
    ND_WINDOW_BYTES = 32768,
    ND_EDGE_BYTES = 512,
    ND_STACK_BYTES = 8192,
    ND_RX_BYTES = 512,
    ND_DMA_PREFIX = ND_ARENA_BYTES - ND_WINDOW_BYTES - ND_EDGE_BYTES - ND_STACK_BYTES - ND_RX_BYTES
};

void *nd_ehci_dma_alloc(int size, int alignment, int crossing);
unsigned char *nd_ehci_window(void);
unsigned char *nd_ehci_edge(void);
unsigned char *nd_ehci_stack(void);
unsigned char *nd_ehci_rx(void);

#endif
