/* SPDX-License-Identifier: GPL-3.0-only */
/* Only the native public-source regression includes this fixture. IOS cache,
 * message ownership and the two real shared mappings are in ownership.c. */
#include <endian.h>
#include <errno.h>
#include "module.h"

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint64_t u64;
typedef uint32_t dma_addr_t;
typedef uint32_t __hc32;
struct ehci_urb;
struct ehci_device;
static int ehci_do_urb(struct ehci_device *device, struct ehci_urb *urb);
#define USB_ENDPOINT_IN 0x80
#define EHCI_MAX_ROOT_PORTS 4
#define swab16(x) __builtin_bswap16(x)
#define cpu_to_hc32(x) htole32(x)
#define likely(x) __builtin_expect(!!(x), 1)
#define ehci_dbg(...) ((void)0)

/* The pinned source casts a pointer to the 32-bit controller type. All
 * mapped test addresses fit in 32 bits even on a 64-bit native host. */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wpointer-to-int-cast"
#pragma GCC diagnostic ignored "-Wsign-compare"
#include "dma_source.inc"
#pragma GCC diagnostic pop

static struct ehci_qtd descriptor;
static unsigned transfers;
static int ehci_do_urb(struct ehci_device *device, struct ehci_urb *urb)
{
    (void)device;
    ++transfers;
    assert(urb->ep);
    size_t len = urb->transfer_buffer_length;
    dma_addr_t buf;
    /* Give an empty packet a known previous value to detect accidental reuse. */
    if (!len)
        urb->transfer_dma = (dma_addr_t)(uintptr_t)(cpu + BUFFER);
#include "dma_map.inc"
#include "dma_buffer.inc"
    if (!len)
        assert(urb->transfer_dma == (dma_addr_t)(uintptr_t)(cpu + BUFFER));
    return qtd_fill(&descriptor, buf, len, 0, urb->maxpacket);
}

static void probe_dma(enum nd_dma_path path, int receive, void *address, int expected)
{
    unsigned n = path == ND_USB_CONTROL_DMA ? 7 : 3;
    unsigned cmd = path == ND_USB_CONTROL_DMA ? USB_IOCTL_CTRLMSG : USB_IOCTL_BLKMSG;
    if (path == ND_SD_DMA)
        cmd = receive ? SDHC_IOCTL_READ : SDHC_IOCTL_WRITE;
    ipcmessage *m = message(0x500, cmd, n - receive, receive, 0x1400);
    ioctlv *v = m->ioctlv.vector;
    assert(!nd_ios_message(m));
    for (unsigned i = 0; i < n - 1; ++i)
        v[i] = (ioctlv){cpu + 0x2000 + 32 * i, 1};
    unsigned bytes = 32;
    if (path == ND_SD_DMA) {
        v[0].len = v[1].len = 4;
        *(u32 *)v[0].data = 0;
        *(u32 *)v[1].data = 1;
        bytes = 512;
    } else {
        *(u8 *)v[0].data = (receive ? USB_ENDPOINT_IN : 0) | (path == ND_USB_BULK_DMA);
        if (path == ND_USB_BULK_DMA) {
            v[1].len = 2;
            *(u16 *)v[1].data = bytes;
        } else {
            v[2].len = v[3].len = v[4].len = 2;
            *(u16 *)v[4].data = swab16((u16)bytes);
        }
    }
    v[n - 1] = (ioctlv){address, bytes};
    unsigned before = transfers;
    nd_ioctlv call;
    nd_decode_ioctlv(&call, m);
    int accepted = path == ND_SD_DMA ? nd_valid_sd(&call) : valid_usb(&call);
    if (accepted && path == ND_USB_BULK_DMA) {
        s32 result = ehci_bulk_message(NULL, *(u8 *)v[0].data, *(u16 *)v[1].data, v[2].data);
        assert(result == (s32)bytes);
        /* The oracle uses the physical shared page independently of the
         * address spelling supplied to the validator and USB mapping. */
        assert(le32toh(descriptor.hw_buf[0]) == ((uintptr_t)address & UINT32_C(0x7fffffff)));
        assert(!descriptor.hw_buf_hi[0] && descriptor.length == bytes);
    }
    assert(transfers == before + (expected && path == ND_USB_BULK_DMA));
    assert(accepted == expected);
    assert(!nd_ios_ack(m, accepted ? 0 : -1));
}

static void check_dma(void)
{
    initialize();
    for (int receive = 0; receive <= 1; ++receive) {
        assert(nd_dma_payload((ioctlv){NULL, 0}, 0, ND_USB_BULK_DMA));
        assert(!nd_dma_payload((ioctlv){alias + BUFFER, 0}, 0, ND_USB_BULK_DMA));
        assert(ehci_bulk_message(NULL, receive ? 0x81 : 1, 0, NULL) == 0);
        assert(!descriptor.hw_buf[0] && !descriptor.hw_buf_hi[0] && !descriptor.length);
        for (enum nd_dma_path path = ND_SD_DMA; path <= ND_USB_CONTROL_DMA; ++path) {
            assert(available(alias + BUFFER, 512));
            probe_dma(path, receive, alias + BUFFER, 0);
            probe_dma(path, receive, cpu + BUFFER, 1);
        }
    }
    begin_read();
    for (int receive = 0; receive <= 1; ++receive) {
        probe_dma(ND_USB_BULK_DMA, receive, alias + BUFFER + 32, 0);
        probe_dma(ND_USB_BULK_DMA, receive, cpu + BUFFER + 32, 0);
        probe_dma(ND_USB_BULK_DMA, receive, cpu + BUFFER + 64, 1);
    }
    /* The start alone cannot decide direct EHCI reachability. Control can
     * bounce a high physical start, but cannot bounce a straddling span. */
    ioctlv edge = {(void *)0x1387ffff, 2};
    assert(nd_dma_payload(edge, 2, ND_USB_BULK_DMA));
    edge.len = 3;
    assert(!nd_dma_payload(edge, 3, ND_USB_BULK_DMA) &&
           !nd_dma_payload(edge, 3, ND_USB_CONTROL_DMA));
    edge.data = (void *)0x13880020;
    assert(!nd_dma_payload(edge, 3, ND_USB_BULK_DMA) &&
           nd_dma_payload(edge, 3, ND_USB_CONTROL_DMA));
}
