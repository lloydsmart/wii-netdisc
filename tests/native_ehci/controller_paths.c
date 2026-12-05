/* SPDX-License-Identifier: GPL-3.0-only */
/* Ordinary regression: actual controller code with register, DMA and card I/O at the boundary. */
#include <assert.h>
#include <endian.h>
#include <stdint.h>
#include <string.h>

#include "ehci_types.h"
#include "ehci.h"
#include "sdio.h"

#define cpu_to_le32(x) htole32((u32)(x))
#define le32_to_cpu(x) le32toh((u32)(x))
#define ehci_dbg(...) ((void)0)

static struct ehci_hcd hcd;
struct ehci_hcd *ehci = &hcd;
static struct ehci_qtd pool[EHCI_MAX_QTD];
static struct ehci_urb *owner;
static int halt_qtd, qtd_unmaps, payload_unmaps, descriptor_count;
static u8 payload[45000];

dma_addr_t ehci_virt_to_dma(void *p) { return (dma_addr_t)(uintptr_t)p; }

dma_addr_t ehci_dma_map_to(void *p, u32 len)
{
    assert(p == payload && len == sizeof(payload));
    return 0x11000ff0;
}

dma_addr_t ehci_dma_map_from(void *p, u32 len) { return ehci_dma_map_to(p, len); }

void ehci_dma_unmap_to(dma_addr_t addr, u32 len)
{
    assert(addr == 0x11000ff0 && len == sizeof(payload));
    ++payload_unmaps;
}

void ehci_dma_unmap_from(dma_addr_t addr, u32 len) { ehci_dma_unmap_to(addr, len); }

dma_addr_t ehci_dma_map_bidir(void *p, u32 len)
{
    assert(len == sizeof(struct ehci_qh) || len == sizeof(struct ehci_qtd));
    return ehci_virt_to_dma(p);
}

void ehci_dma_unmap_bidir(dma_addr_t address, u32 len)
{
    for (unsigned i = 0; i < EHCI_MAX_QTD; ++i)
        if (address == ehci_virt_to_dma(&pool[i])) {
            assert(len == sizeof(pool[i]));
            ++qtd_unmaps;
        }
}

static int handshake(void *port, void *reg, u32 mask, u32 done, int usec)
{
    (void)port;
    (void)mask;
    (void)done;
    (void)usec;
    if (reg == &ehci->regs->status) {
        assert(ehci->async->hw_next == QH_NEXT(ehci->asyncqh->qh_dma));
        unsigned transferred = 0;
        descriptor_count = 0;
        for (struct ehci_qtd *q = ehci->asyncqh->qtd_head; q; q = q->next) {
            assert(q->urb == owner && hc32_to_cpu(q->hw_buf[0]) == 0x11000ff0 + transferred);
            u32 token = hc32_to_cpu(q->hw_token) & ~(0x7fff0000u | QTD_STS_ACTIVE);
            if (descriptor_count++ == halt_qtd)
                token |= QTD_STS_HALT | QTD_STS_XACT;
            else if (!q->next)
                token |= 7u << 16; /* A successful short final packet. */
            transferred += q->length;
            q->hw_token = cpu_to_hc32(token);
        }
        assert(transferred == sizeof(payload));
    }
    return 0;
}

/* Limit suppression to the two pinned upstream translation units. */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wsign-compare"
#pragma GCC diagnostic ignored "-Wunused-but-set-variable"
#pragma GCC diagnostic ignored "-Waddress-of-packed-member"
#include "controller_transfers.inc"
#pragma GCC diagnostic pop

static void check_packets(void)
{
    const unsigned lengths[] = {0,    1,    7,     8,     63,    64,    511,  512,
                                4095, 4096, 16385, 20479, 20480, 20481, 65535};
    const unsigned offsets[] = {0, 1, 31, 4095};
    const unsigned packets[] = {8, 64, 512};
    struct ehci_qtd q;
    for (unsigned i = 0; i < sizeof(offsets) / sizeof(offsets[0]); ++i) {
        u32 address = 0x11000000 + offsets[i];
        unsigned capacity = 5 * 4096 - offsets[i];
        for (unsigned j = 0; j < sizeof(packets) / sizeof(packets[0]); ++j)
            for (unsigned k = 0; k < sizeof(lengths) / sizeof(lengths[0]); ++k) {
                unsigned bytes = lengths[k], packet = packets[j];
                unsigned expected = bytes <= capacity ? bytes : capacity / packet * packet;
                memset(&q, 0, sizeof(q));
                assert(qtd_fill(&q, address, bytes, QTD_STS_ACTIVE, packet) == (int)expected);
                assert(q.length == expected);
                assert(hc32_to_cpu(q.hw_token) == ((expected << 16) | QTD_STS_ACTIVE));
                assert(hc32_to_cpu(q.hw_buf[0]) == address && !q.hw_buf_hi[0]);
                for (unsigned page = 1; page < 5; ++page) {
                    u32 next = 0x11000000 + page * 4096;
                    assert(hc32_to_cpu(q.hw_buf[page]) == (bytes > next - address ? next : 0));
                    assert(!q.hw_buf_hi[page]);
                }
            }
    }
    assert(qtd_fill(&q, 0, 0, QTD_IOC, 0) == 0 && hc32_to_cpu(q.hw_token) == QTD_IOC);
    assert(qtd_fill(&q, 0, 30000, 0, 0) < 0);
    assert(qtd_fill(&q, 0, 30000, 0, -2) < 0);
    assert(qtd_fill(&q, 0, 30000, 0, 65) < 0);
}

static void check_completions(void)
{
    static struct ehci_qh head = {.qh_dma = 0x1000}, active = {.qh_dma = 0x2000};
    static struct ehci_regs regs;
    struct ehci_device dev = {0};
    static struct ehci_urb transfers[2];
    ehci->regs = &regs;
    ehci->async = &head;
    ehci->asyncqh = &active;
    for (unsigned i = 0; i < EHCI_MAX_QTD; ++i)
        ehci->qtds[i] = &pool[i];
    for (unsigned i = 0; i < 2; ++i) {
        owner = &transfers[i];
        *owner = (struct ehci_urb){.ep = 1,
                                   .maxpacket = 512,
                                   .transfer_buffer = payload,
                                   .transfer_buffer_length = sizeof(payload),
                                   .input = i};
        halt_qtd = i == 0 ? 1 : -1;
        qtd_unmaps = payload_unmaps = 0;
        int result = ehci_do_urb(&dev, owner);
        assert(result == (i == 0 ? -1 : (int)sizeof(payload) - 7));
        assert(owner->actual_length == (u32)result && !ehci->qtd_used);
        assert(descriptor_count == 3 && qtd_unmaps == descriptor_count && payload_unmaps == 1);
        assert(head.hw_next == QH_NEXT(head.qh_dma));
    }
    assert(transfers[0].actual_length == UINT32_MAX);
}

static s32 __sd0_sdhc;
static unsigned selects, deselects, commands, select_failures, command_failures;
static u32 card_address, card_count, card_command;
static s32 __sd0_select(void) { return ++selects <= select_failures ? -1 : 0; }
static s32 __sd0_deselect(void)
{
    ++deselects;
    return 0;
}
static s32 __sdio_sendcommand(u32 cmd, u32 type, u32 response, u32 addr, u32 count, u32 size,
                              void *buffer, void *reply, u32 rlen);
#include "sd_retries.inc"

static s32 __sdio_sendcommand(u32 cmd, u32 type, u32 response, u32 addr, u32 count, u32 size,
                              void *buffer, void *reply, u32 rlen)
{
    assert(cmd == card_command && addr == card_address && count == card_count && size == 512);
    assert(type == SDIOCMD_TYPE_AC && response == SDIO_RESPONSE_R1);
    assert(buffer == payload && !reply && !rlen && selects == select_failures + commands + 1);
    return ++commands <= command_failures ? -1 : 0;
}

static void check_sd(void)
{
    for (__sd0_sdhc = 0; __sd0_sdhc <= 1; ++__sd0_sdhc) {
        for (int write = 0; write <= 1; ++write) {
            card_command = write ? SDIO_CMD_WRITEMULTIBLOCK : SDIO_CMD_READMULTIBLOCK;
            u32 sector = __sd0_sdhc ? 0xfffffffe : 0x7ffffe;
            card_address = __sd0_sdhc ? sector : 0xfffffc00;
            card_count = 2;
            for (int exhaust = 0; exhaust <= 1; ++exhaust) {
                selects = commands = deselects = 0;
                select_failures = 1;
                command_failures = exhaust ? 10 : 2;
                bool ok = write ? sdio_WriteSectors(sector, card_count, payload)
                                : sdio_ReadSectors(sector, card_count, payload);
                assert(ok == !exhaust && selects == (exhaust ? 10u : 4u));
                assert(commands == selects - 1 && deselects == commands);
            }
            selects = 0;
            assert(!sdio_ReadSectors(sector + 1, 2, payload));
            assert(!sdio_WriteSectors(sector + 1, 2, payload));
            assert(!sdio_ReadSectors(0, UINT32_MAX / 512 + 1, payload));
            assert(!sdio_WriteSectors(0, 1, NULL));
            if (!__sd0_sdhc)
                assert(!sdio_ReadSectors(0x800000, 1, payload));
            assert(!selects);
        }
    }
}

int main(void)
{
    check_packets();
    check_completions();
    check_sd();
    return 0;
}
