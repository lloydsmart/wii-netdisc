/* SPDX-License-Identifier: GPL-3.0-only */
/* Ordinary regression: actual controller code with register, DMA and card I/O at the boundary. */
#include <assert.h>
#include <endian.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <sys/mman.h>

#include "ehci_types.h"
#include "ehci.h"
#include "sdio.h"

#define cpu_to_le32(x) htole32((u32)(x))
#define le32_to_cpu(x) le32toh((u32)(x))
#define ehci_dbg(...) ((void)0)

static struct ehci_hcd hcd;
struct ehci_hcd *ehci = &hcd;
static struct ehci_qtd pool[EHCI_MAX_QTD];
static struct ehci_qh head, active;
static struct {
    struct ehci_regs regs;
    u32 ports[EHCI_MAX_ROOT_PORTS];
} mmio;
static struct ehci_device *dev = &hcd.devices[0];
static usbctrlrequest setup;
static u8 payload[45000], bounce[64], *high;
static const char *trial;
static u32 now;
static int owned, count, submissions, retires, unlinks, late_reads, parks;
static int advance_reads, stop_reads, completions, releases, bounce_live, bounce_frees;
static int halt_qtd = -1;
static struct ehci_urb *owner;
static u32 command, status, port, cursor;
static u32 hw_cursor;
static unsigned executed, written_max, short_boundary, writes_after_short;
struct poll_samples {
    u32 first, changed;
    unsigned change_on;
};
static const struct poll_samples *poll_samples;
static unsigned poll_reads;

static int scenario(const char *name) { return !strcmp(trial, name); }
static u32 get_timer(void) { return now += 1000; }
static int disconnecting(void) { return scenario("disconnect"); }

dma_addr_t ehci_virt_to_dma(void *p) { return (dma_addr_t)(uintptr_t)p; }

dma_addr_t ehci_dma_map_to(void *p, u32 len)
{
    assert(!owned && len && p);
    return p == payload ? 0x11000ff0 : ehci_virt_to_dma(p);
}
dma_addr_t ehci_dma_map_from(void *p, u32 len) { return ehci_dma_map_to(p, len); }

void ehci_dma_unmap_to(dma_addr_t addr, u32 len)
{
    assert(!owned && addr && len);
    ++releases;
}
void ehci_dma_unmap_from(dma_addr_t addr, u32 len) { ehci_dma_unmap_to(addr, len); }

dma_addr_t ehci_dma_map_bidir(void *p, u32 len)
{
    if (p == &head) {
        if (head.hw_next == QH_NEXT(active.qh_dma)) {
            assert(!owned && (command & CMD_ASE) && (status & STS_ASS) && !(status & STS_INT));
            /* Both published horizontal links name the other QH with type 2. */
            assert(hc32_to_cpu(head.hw_next) == (active.qh_dma | 2u));
            assert(hc32_to_cpu(active.hw_next) == (head.qh_dma | 2u));
            owner = active.qtd_head->urb;
            count = ehci->qtd_used;
            assert(count && count <= EHCI_MAX_QTD);
            for (int i = 0; i < count; ++i) {
                assert(pool[i].urb == owner);
                u32 next = i + 1 < count ? pool[i + 1].qtd_dma : 1u;
                assert(hc32_to_cpu(pool[i].hw_next) == next);
                if (owner->ep && owner->input) {
                    u32 alternate = i + 1 < count ? pool[i].qtd_dma : 1u;
                    assert(hc32_to_cpu(pool[i].hw_alt_next) == alternate);
                }
                if (!owner->ep && owner->input && i > 0 && i < count - 1)
                    assert(pool[i].hw_alt_next == QTD_NEXT(pool[count - 1].qtd_dma));
                assert(pool[i].hw_token & cpu_to_hc32(QTD_STS_ACTIVE));
            }
            assert(active.hw_qtd_next == QTD_NEXT(pool[0].qtd_dma));
            hw_cursor = hc32_to_cpu(active.hw_qtd_next);
            executed = written_max = short_boundary = writes_after_short = 0;
            stop_reads = 0;
            owned = 1;
            ++submissions;
        } else {
            assert(head.hw_next == QH_NEXT(head.qh_dma));
            /* A live unlink changes RAM only. Keep our cached references
             * until the scripted HC independently services the doorbell. */
            if (owned)
                assert(!(pool[count - 1].hw_token & cpu_to_hc32(QTD_STS_ACTIVE)));
            ++unlinks;
        }
    } else {
        assert(!owned);
    }
    assert(len == sizeof(struct ehci_qh) || len == sizeof(struct ehci_qtd));
    return ehci_virt_to_dma(p);
}

void ehci_dma_unmap_bidir(dma_addr_t address, u32 len)
{
    /* A cache invalidation can expose a token. It cannot retire hardware. */
    if (owned && address != head.qh_dma) {
        assert(address == pool[count - 1].qtd_dma && len == sizeof(pool[0]));
    }
}

static void retire(void)
{
    assert(owned && ehci->qtd_used == count);
    owned = 0;
    ++retires;
}

static u32 reg_read(volatile void *reg)
{
    if (reg == &mmio.ports[0])
        return port;
    if (reg == &mmio.regs.command)
        return command;
    assert(reg == &mmio.regs.status);
    if (poll_samples)
        return ++poll_reads < poll_samples->change_on ? poll_samples->first : poll_samples->changed;
    if (scenario("schedule-lost") && completions)
        status &= ~STS_ASS;
    if (owned && !(command & CMD_ASE)) {
        assert(head.hw_next == QH_NEXT(active.qh_dma) && ehci->qtd_used == count);
        if (++stop_reads == 4 && !scenario("bounce-stuck") && !scenario("discovery-stuck") &&
            !scenario("clear-halt-stuck")) {
            retire();
            status &= ~STS_ASS;
            cursor = active.qh_dma;
        }
    } else if (owned && (command & CMD_IAAD)) {
        assert(head.hw_next == QH_NEXT(head.qh_dma) && ehci->qtd_used == count);
        assert(active.qtd_head->urb == owner);
        ++late_reads;
        if (++advance_reads == 4 && !scenario("advance-stuck")) {
            retire();
            command &= ~CMD_IAAD;
            status |= STS_IAA;
        }
    }
    return status;
}

static void reg_write(u32 value, volatile void *reg)
{
    if (reg == &mmio.regs.status) {
        /* W1C can fail independently of MMIO writes and elapsed time. */
        if (owned && unlinks == submissions && scenario("stale-advance"))
            status |= STS_IAA;
        else
            status &= ~value;
    } else if (reg == &mmio.regs.async_next) {
        assert(!owned && !(command & CMD_ASE) && !(status & STS_ASS));
        cursor = value;
    } else {
        assert(reg == &mmio.regs.command);
        if (value & CMD_IAAD) {
            assert(owned && !(status & STS_IAA) && unlinks == submissions);
            advance_reads = 0;
        }
        if ((value & CMD_ASE) && !(command & CMD_ASE)) {
            assert(!owned && !(status & STS_ASS) && cursor == head.qh_dma);
            status |= STS_ASS;
        }
        command = value;
    }
}
#define ehci_readl(p) reg_read(p)
#define ehci_writel(v, p) reg_write(v, p)

static int short_control(void)
{
    return scenario("short-control") || scenario("short-control-status-halt") ||
           scenario("short-control-status-error") || scenario("short-control-status-timeout") ||
           scenario("short-control-status-halt-bounce") ||
           scenario("short-control-status-error-bounce") ||
           scenario("short-control-status-timeout-bounce");
}

static int zero_control(void)
{
    return scenario("zero-control") || scenario("zero-control-status-halt") ||
           scenario("zero-control-status-error") || scenario("zero-control-status-timeout");
}

static int bounce_control(void)
{
    return scenario("short-control-status-halt-bounce") ||
           scenario("short-control-status-error-bounce") ||
           scenario("short-control-status-timeout-bounce");
}

static int status_halt(void)
{
    return scenario("short-control-status-halt") || scenario("short-control-status-halt-bounce") ||
           scenario("zero-control-status-halt");
}

static int status_error(void)
{
    return scenario("short-control-status-error") ||
           scenario("short-control-status-error-bounce") || scenario("zero-control-status-error");
}

static int status_timeout(void)
{
    return scenario("short-control-status-timeout") ||
           scenario("short-control-status-timeout-bounce") ||
           scenario("zero-control-status-timeout");
}

static struct ehci_qtd *hardware_qtd(u32 link)
{
    if (link & 1)
        return NULL;
    for (int i = 0; i < count; ++i)
        if ((u32)pool[i].qtd_dma == (link & ~0x1fu))
            return &pool[i];
    abort();
}

static unsigned data_offset(struct ehci_qtd *q)
{
    unsigned offset = 0;
    for (struct ehci_qtd *p = active.qtd_head; p != q; p = p->next) {
        assert(p);
        if (p->length && QTD_PID(hc32_to_cpu(p->hw_token)) != 2)
            offset += p->length;
    }
    return offset;
}

void ehci_usleep(int delay)
{
    assert(delay == 10 && owned);
    if (disconnecting())
        port = 0;
    if (scenario("timeout") || disconnecting() || scenario("bounce-stuck") ||
        scenario("discovery-stuck") || (scenario("clear-halt-stuck") && submissions == 3))
        return;
    if (scenario("stale-completion")) {
        status |= STS_INT;
        return;
    }
    for (int steps = 0; steps < count + 1; ++steps) {
        struct ehci_qtd *q = hardware_qtd(hw_cursor);
        if (!q || !(hc32_to_cpu(q->hw_token) & QTD_STS_ACTIVE))
            break;
        int index = q - pool;
        if (status_timeout() && !owner->ep && index == count - 1)
            return;
        u32 token = hc32_to_cpu(q->hw_token);
        unsigned length = q->length;
        unsigned offset = 0;
        int is_data = length && QTD_PID(token) != 2;
        int short_packet =
            owner->input && is_data && QTD_PID(token) == 1 &&
            ((scenario("short-bulk") && index == 0) || (short_control() && index == 1) ||
             (scenario("ordinary") && owner->ep && !q->next));
        unsigned received = length - (short_packet ? 7 : 0);
        if (is_data) {
            offset = data_offset(q);
            if (owner->transfer_buffer == payload)
                assert(hc32_to_cpu(q->hw_buf[0]) == 0x11000ff0 + offset);
            else
                assert(hc32_to_cpu(q->hw_buf[0]) ==
                       (u32)(uintptr_t)owner->transfer_buffer + offset);
            if (owner->input) {
                assert(offset + received <= owner->transfer_buffer_length);
                memset((u8 *)owner->transfer_buffer + offset, 0x4b, received);
                if (short_boundary && offset >= short_boundary)
                    writes_after_short += received;
                if (written_max < offset + received)
                    written_max = offset + received;
            }
        }
        if (index == halt_qtd) {
            token = QTD_STS_HALT | QTD_STS_XACT;
            status |= STS_ERR;
        } else if (index == count - 1 && !owner->ep && status_halt()) {
            token = QTD_STS_HALT; /* exact HALT-only status writeback: 0x40 */
            status |= STS_ERR;
        } else if (index == count - 1 && !owner->ep && status_error()) {
            token = QTD_STS_HALT | QTD_STS_XACT;
            status |= STS_ERR;
        } else {
            token = (token & ~(0x7fff0000u | QTD_STS_ACTIVE)) | ((length - received) << 16);
            if (short_packet || (token & QTD_IOC))
                status |= STS_INT;
        }
        q->hw_token = cpu_to_hc32(token);
        executed |= 1u << index;
        /* EHCI 4.10.2: a short IN selects Alternate only when its T bit
         * is clear. A terminated Alternate falls through to Next. */
        u32 alternate = hc32_to_cpu(q->hw_alt_next);
        hw_cursor = hc32_to_cpu(short_packet && !(alternate & 1) ? q->hw_alt_next : q->hw_next);
        if (short_packet) {
            short_boundary = offset + received;
            /* EHCI 4.15.1.3 reports a short IN through USBINT before a
             * control transfer's status qTD may finish. The next call
             * resumes from the descriptor-selected successor. */
            if (!owner->ep)
                break;
        }
        if (token & QTD_STS_HALT)
            break;
    }
    ++completions;
}

void *USB_Alloc(int len)
{
    assert(!bounce_live && !owned && len > 0 && len <= (int)sizeof(bounce));
    bounce_live = 1;
    return bounce;
}

void USB_Free(void *p)
{
    assert(!owned && bounce_live && p == bounce);
    bounce_live = 0;
    ++bounce_frees;
}

void fixture_usb_submit(void *buffer, u32 bytes, unsigned operands);
void fixture_usb_reply(int result);
void fixture_usb_parked(void);
int os_get_thread_id(void);

static int os_thread_stop(int id)
{
    fixture_usb_parked();
    assert(id == 1 && owned && active.qtd_head->urb == owner);
    assert(ehci->qtd_used == count && retires == submissions - 1);
    if (scenario("advance-stuck") || scenario("stale-advance")) {
        assert(owner->transfer_buffer == payload && !releases && !bounce_frees);
        assert(unlinks == 1 && (scenario("stale-advance") ? late_reads == 0 : late_reads >= 4));
    } else if (scenario("bounce-stuck")) {
        assert(bounce_live && !bounce_frees && !releases && owner->transfer_buffer == bounce);
        memset(bounce, 0xad, sizeof(bounce)); /* HC still owns this DMA buffer. */
        assert(high[0] == 0x32 && high[63] == 0x32);
    } else if (scenario("discovery-stuck")) {
        assert(submissions == 1 && owner->transfer_buffer == &dev->desc && !releases);
    } else if (scenario("schedule-lost")) {
        assert(submissions == 1 && !unlinks && (command & CMD_ASE) && !(status & STS_ASS));
        assert(!releases && owner->transfer_buffer == payload);
    } else {
        assert(scenario("clear-halt-stuck") && submissions == 3 && owner->setup_buffer == &setup);
        assert(setup.bRequest == USB_REQ_CLEARFEATURE && !owner->transfer_buffer_length);
    }
    if (++parks == 2)
        exit(0); /* Model an external resume once. The production frame still exists here. */
    return 0;
}

void ehci_msleep(int delay) { assert(delay > 0 && !parks); }
void ehci_adquire_port(int n)
{
    (void)n;
    abort();
}
int ehci_reset_usb_port(int n)
{
    (void)n;
    abort();
}
#define swab16(x) __builtin_bswap16(x)

/* Limit suppression to the two pinned upstream translation units. */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wsign-compare"
#pragma GCC diagnostic ignored "-Wunused-but-set-variable"
#pragma GCC diagnostic ignored "-Waddress-of-packed-member"
#pragma GCC diagnostic ignored "-Wpointer-to-int-cast"
#include "controller_transfers.inc"
#pragma GCC diagnostic pop

static void check_polling(void)
{
    static const struct {
        struct poll_samples samples;
        u32 mask, wanted;
        unsigned reads;
        int result;
    } cases[] = {
        {{STS_ASS, STS_ASS | STS_IAA, 4}, STS_IAA, STS_IAA, 4, 1},
        {{STS_ASS, STS_INT, 4}, STS_ASS, 0, 4, 1},
        {{0, STS_FATAL | STS_IAA, 2}, STS_IAA, STS_IAA, 2, 0},
        {{0, UINT32_MAX, 2}, STS_IAA, STS_IAA, 2, 0},
        /* At 1,000 ticks per retry, sample 40 is at 39,000 elapsed ticks.
         * Reaching 40,000 after that miss must exclude sample 41. */
        {{0, STS_IAA, 40}, STS_IAA, STS_IAA, 40, 1},
        {{0, STS_IAA, 41}, STS_IAA, STS_IAA, 40, 0},
    };
    ehci->regs = &mmio.regs;
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        u32 before = UINT32_MAX - 1500;
        now = before;
        poll_reads = 0;
        poll_samples = &cases[i].samples;
        assert(async_status(cases[i].mask, cases[i].wanted) == cases[i].result);
        assert(poll_reads == cases[i].reads && now < before);
    }
    poll_samples = NULL;
}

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

static void check_transfers(void)
{
    memset(payload, 0x32, sizeof(payload));
    ehci->regs = &mmio.regs;
    ehci->async = &head;
    ehci->asyncqh = &active;
    ehci->ctrl_buffer = &setup;
    head.qh_dma = 0x1000;
    active.qh_dma = 0x2000;
    for (int i = 0; i < EHCI_MAX_QTD; ++i)
        ehci->qtds[i] = &pool[i];
    command = CMD_RUN | CMD_ASE;
    status = STS_ASS | STS_INT | STS_IAA;
    port = PORT_CONNECT;
    now = UINT32_MAX - 4000;
    high = mmap((void *)0x13900000, 4096, PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0);
    assert(high == (void *)0x13900000);
    memset(high, 0x32, 64);
    usb_timeout = 10000;
    if (scenario("discovery-stuck") || scenario("clear-halt-stuck")) {
        fixture_usb_submit(NULL, 0, 0);
        ehci_init_port(0);
        abort();
    }
    if (scenario("bounce-stuck")) {
        fixture_usb_submit(high, 64, 7);
        ehci_control_message(dev, USB_ENDPOINT_IN, 1, 0, 0, 64, high);
        abort();
    }
    int control = short_control() || zero_control();
    int zero = zero_control();
    int bounced = bounce_control();
    u8 *caller = bounced || zero ? high : payload;
    unsigned request_length = zero ? 0 : bounced ? 64 : sizeof(payload);
    fixture_usb_submit(caller, request_length, control ? 7 : 3);
    handshake_mode = scenario("timeout") || status_timeout();
    int result = control
                     ? ehci_control_message(dev, USB_ENDPOINT_IN, 1, 0, 0, request_length, caller)
                     : ehci_bulk_message(dev, 0x81, sizeof(payload), payload);
    assert(!parks && !owned && retires == 1 && releases == 1 + (control && !zero) && !bounce_live &&
           !ehci->qtd_used);
    assert(unlinks == 1 && head.hw_next == QH_NEXT(head.qh_dma));
    if (scenario("ordinary")) {
        assert(count == 3 && result == (int)sizeof(payload) - 7 && late_reads == 4 && !stop_reads);
        assert(short_boundary == sizeof(payload) - 7 && written_max == short_boundary);
        for (unsigned i = short_boundary; i < sizeof(payload); ++i)
            assert(payload[i] == 0x32);
    } else if (scenario("full-bulk")) {
        assert(count == 3 && result == (int)sizeof(payload) && executed == 0x7);
        assert(!short_boundary && written_max == sizeof(payload) && late_reads == 4);
        for (unsigned i = 0; i < sizeof(payload); ++i)
            assert(payload[i] == 0x4b);
    } else if (scenario("short-bulk")) {
        fprintf(stderr,
                "short-bulk: result=%d short=%u written=%u later=%u executed=0x%x alt=0x%08x\n",
                result, short_boundary, written_max, writes_after_short, executed,
                hc32_to_cpu(pool[0].hw_alt_next));
        assert(short_boundary == 16377 && written_max == short_boundary && !writes_after_short);
        assert(result == (int)pool[0].length - 7 && stop_reads == 4);
        assert(executed == 1 && pool[0].hw_alt_next == QTD_NEXT(pool[0].qtd_dma));
        for (unsigned i = short_boundary; i < sizeof(payload); ++i)
            assert(payload[i] == 0x32);
    } else if (control) {
        assert(count == (zero ? 2 : bounced ? 3 : 5));
        if (short_control()) {
            unsigned expected = bounced ? 57 : 16377;
            assert(short_boundary == expected && written_max == expected && !writes_after_short);
            assert(executed == (status_timeout() ? 0x3u : bounced ? 0x7u : 0x13u));
            if (!bounced)
                for (unsigned i = expected; i < sizeof(payload); ++i)
                    assert(payload[i] == 0x32);
        } else {
            assert(!written_max && !short_boundary && !bounce_frees);
        }
        if (status_halt()) {
            fprintf(stderr, "%s: status=0x%08x result=%d writes=%u\n", trial,
                    hc32_to_cpu(pool[count - 1].hw_token), result, written_max);
            assert(hc32_to_cpu(pool[count - 1].hw_token) == QTD_STS_HALT);
            assert(completions == (zero ? 1 : 2));
            if (!zero)
                assert(status & STS_ERR);
            assert(result < 0);
        } else if (status_error()) {
            assert(hc32_to_cpu(pool[count - 1].hw_token) == (QTD_STS_HALT | QTD_STS_XACT) &&
                   result < 0);
            assert(completions == (zero ? 1 : 2));
            if (!zero)
                assert(status & STS_ERR);
        } else if (status_timeout()) {
            assert(hc32_to_cpu(pool[count - 1].hw_token) & QTD_STS_ACTIVE);
            assert(executed == (zero ? 0x1u : 0x3u));
            assert(result == -ETIMEDOUT && stop_reads == 4);
        } else if (zero) {
            assert(result == 0 && executed == 0x3 && late_reads == 4);
        } else {
            assert(result == (int)short_boundary && completions == 2 && late_reads == 4);
        }
        if (bounced || zero) {
            for (unsigned i = 0; i < 64; ++i)
                assert(high[i] == 0x32);
        }
    } else {
        assert(result < 0 && stop_reads == 4 && !advance_reads);
    }
    if (scenario("timeout"))
        assert(result == -ETIMEDOUT);
    if (disconnecting())
        assert(result == -ENODEV);
    fixture_usb_reply(result);
    /* Reuse the same backing only after an acknowledged advance or stop.
     * Both ordinary wrappers, an input bounce and a halted qTD run here. */
    trial = "ordinary";
    port = PORT_CONNECT;
    fixture_usb_submit(high, 64, 7);
    result = ehci_control_message(dev, USB_ENDPOINT_IN, 1, 0, 0, 64, high);
    assert(result == 64 && !owned);
    fixture_usb_reply(result);
    assert(high[0] == 0x4b && high[63] == 0x4b && bounce_frees == 1 + bounced && !bounce_live);
    /* The only bulk IN descriptor is also the final descriptor. */
    memset(payload, 0x32, 64);
    fixture_usb_submit(payload, 64, 3);
    result = ehci_bulk_message(dev, 0x81, 64, payload);
    assert(count == 1 && executed == 1 && result == 57 && !owned);
    assert(written_max == 57 && payload[56] == 0x4b && payload[57] == 0x32);
    fixture_usb_reply(result);
    halt_qtd = 1;
    fixture_usb_submit(payload, sizeof(payload), 3);
    result = ehci_bulk_message(dev, 1, sizeof(payload), payload);
    assert(result < 0 && !owned);
    fixture_usb_reply(result);
    assert(!owned && retires == 4 && !ehci->qtd_used);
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

int main(int argc, char **argv)
{
    assert(argc == 2);
    trial = argv[1];
    check_polling();
    check_packets();
    check_transfers();
    check_sd();
    return 0;
}
