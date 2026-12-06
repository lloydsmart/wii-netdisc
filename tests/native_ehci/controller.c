/* SPDX-License-Identifier: GPL-3.0-only */
/* Guest-only EHCI register, USB transaction, clock and SD boundaries. */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "ehci_types.h"
#include "ehci.h"
#include "ios_mock.h"
#include "module.h"
#include "nd_arena.h"
#include "sdio.h"
#include "syscalls.h"
#include "tinyehci.h"

#define LINE __attribute__((aligned(32)))

static const char *trial;
static u32 ports[EHCI_MAX_ROOT_PORTS];
static usbctrlrequest setup;
static u8 sd_sector[512];
static int handshake_mode;
static unsigned port_polls;
static struct ehci_qh *cleaned_head;
static int head_published;
static unsigned final_failures;
static const void *last_payload;
static unsigned payload_calls;
static struct ehci_hcd _ehci;
struct ehci_hcd *ehci = &_ehci;

/* No access to a guest MMIO mapping. Translate the stock register address
 * into a modelled register using the same offsets as the controller. */
static int port_index(const volatile void *reg)
{
    uintptr_t addr = (uintptr_t)reg;
    uintptr_t first = (uintptr_t)&ehci->regs->port_status[0];
    if (addr < first || addr - first >= sizeof(ports) || ((addr - first) & 3))
        return -1;
    return (int)((addr - first) / sizeof(ports[0]));
}

static u32 reg_read(const volatile void *reg)
{
    if (reg == &ehci->caps->hc_capbase)
        return 32;
    if (reg == &ehci->caps->hcs_params)
        return EHCI_MAX_ROOT_PORTS;
    int port = port_index(reg);
    if (port == 2 && ports[port] == 0x1000) {
        if (port_polls < 2 && ++port_polls == 2) {
            puts("STALL_PORT_POLL");
            fflush(stdout);
        }
    } else {
        port_polls = 0;
    }
    return port < 0 ? 0 : ports[port];
}

static void reg_write(u32 value, volatile void *reg)
{
    if (reg == &ehci->regs->async_next) {
        if (!cleaned_head || value != ehci_virt_to_dma(cleaned_head))
            abort();
        head_published = 1;
    }
    if (reg == &ehci->regs->command && (value & CMD_ASE) && !head_published)
        abort();
    int port = port_index(reg);
    if (port < 0)
        return;
    /* The scripted high-speed device acquires PE when reset is released. */
    if (port == 0 && !(value & PORT_RESET) && (ports[port] & PORT_RESET))
        value |= PORT_PE;
    ports[port] = value;
}

static int handshake(void *status, void *reg, u32 mask, u32 done, int usec)
{
    (void)status;
    (void)usec;
    return (reg_read(reg) & mask) == done ? 0 : -1;
}

void ehci_usleep(int time)
{
    (void)time;
    struct timespec delay = {0, 1000000};
    nanosleep(&delay, NULL);
}

void ehci_msleep(int time)
{
    /* Yield for the independent supervisor in the final descriptor retry. */
    if (!strcmp(trial, "discovery-stall"))
        ehci_usleep(time);
}

void *ehci_maligned(int size, int alignment, int crossing)
{
    return nd_ehci_dma_alloc(size, alignment, crossing);
}

dma_addr_t ehci_virt_to_dma(void *address) { return (dma_addr_t)(uintptr_t)address; }

dma_addr_t ehci_dma_map_bidir(void *address, size_t length)
{
    if (!address || address != ehci->async || length != sizeof(*ehci->async) || head_published)
        abort();
    os_sync_after_write(address, length);
    cleaned_head = address;
    return ehci_virt_to_dma(address);
}

void *USB_Alloc(int size)
{
    /* Only the controller setup packet goes through the mocked stock heap. */
    return size == (int)sizeof(setup) ? &setup : NULL;
}

static int observe_payload(const void *buffer)
{
    ++payload_calls;
    last_payload = buffer;
    /* A failed validator must be observable without dereferencing an
     * unmapped high address in the Linux fixture. */
    return !((uintptr_t)buffer & UINT32_C(0x80000000));
}

s32 ehci_control_message(struct ehci_device *dev, u8 type, u8 request, u16 value, u16 index,
                         u16 length, void *buffer)
{
    (void)type;
    (void)index;
    if (!observe_payload(buffer) || dev->port != 0)
        return -1;
    if (request == USB_REQ_SETADDRESS || request == USB_REQ_CLEARFEATURE)
        return 0;
    if (request != USB_REQ_GETDESCRIPTOR || value != USB_DT_DEVICE << 8 ||
        length < USB_DT_DEVICE_SIZE || !buffer)
        return -1;
    /* Initial descriptor succeeds. Each post-address query fails in the
     * discovery-stall trial, exercising the stock cnt<20 retry condition. */
    if (dev->id && !strcmp(trial, "discovery-stall")) {
        if (final_failures < 2 && ++final_failures == 2) {
            puts("STALL_DESCRIPTOR_RETRY");
            fflush(stdout);
        }
        return -1;
    }
    static const unsigned char descriptor[USB_DT_DEVICE_SIZE] = {
        18, USB_DT_DEVICE, 0, 2, 0, 0, 0, 64, 0x34, 0x12, 0x78, 0x56, 0, 1, 0, 0, 0, 1};
    memcpy(buffer, descriptor, sizeof(descriptor));
    return sizeof(descriptor);
}

s32 ehci_bulk_message(struct ehci_device *dev, u8 endpoint, u16 length, void *buffer)
{
    if (!observe_payload(buffer) || dev->port != 0 || (length && !buffer))
        return -1;
    mock_bulk_boundary();
    if (length && (endpoint & USB_ENDPOINT_IN))
        memset(buffer, 0xa5, length);
    return length;
}

#define ehci_readl(addr) reg_read(addr)
#define ehci_writel(value, addr) reg_write(value, addr)
#define ehci_dbg(...) ((void)0)
#define cpu_to_le32(x) __builtin_bswap32((u32)(x))
#define le16_to_cpu(x) __builtin_bswap16((u16)(x))
#include "controller_stock.inc"

bool sdio_Startup(void) { return true; }

bool sdio_Shutdown(void) { return true; }

bool sdio_IsInserted(void) { return true; }

static s32 __sd0_sdhc = 1;
static s32 __sd0_select(void) { return 0; }
static s32 __sd0_deselect(void) { return 0; }
static s32 __sdio_sendcommand(u32 cmd, u32 type, u32 response, u32 address, u32 count, u32 size,
                              void *buffer, void *reply, u32 reply_len);
#include "sd_retries.inc"

static s32 __sdio_sendcommand(u32 cmd, u32 type, u32 response, u32 address, u32 count, u32 size,
                              void *buffer, void *reply, u32 reply_len)
{
    if (!observe_payload(buffer) || !buffer || address || count != 1 || size != sizeof(sd_sector) ||
        type != SDIOCMD_TYPE_AC || response != SDIO_RESPONSE_R1 || reply || reply_len)
        return -1;
    if (cmd == SDIO_CMD_READMULTIBLOCK)
        memcpy(buffer, sd_sector, sizeof(sd_sector));
    else if (cmd == SDIO_CMD_WRITEMULTIBLOCK)
        memcpy(sd_sector, buffer, sizeof(sd_sector));
    else
        return -1;
    return 0;
}

static int dma_range(uintptr_t *next, const void *address, unsigned length)
{
    uintptr_t p = (uintptr_t)address, end = (uintptr_t)nd_ehci_window();
    if (p < *next || p >= end || length > end - p || (p & 31) || length > 4096 - (p & 4095))
        return 0;
    *next = p + length;
    return 1;
}

static int dma_layout(void)
{
    uintptr_t window = (uintptr_t)nd_ehci_window();
    uintptr_t next = window - ND_DMA_PREFIX;
    if ((window & 31) || (uintptr_t)nd_ehci_edge() != window + ND_WINDOW_BYTES ||
        (uintptr_t)nd_ehci_stack() != (uintptr_t)nd_ehci_edge() + ND_EDGE_BYTES ||
        (uintptr_t)nd_ehci_rx() != (uintptr_t)nd_ehci_stack() + ND_STACK_BYTES ||
        !dma_range(&next, ehci->periodic, DEFAULT_I_TDPS * sizeof(*ehci->periodic)))
        return 0;
    for (unsigned i = 0; i < EHCI_MAX_QTD; ++i)
        if (!dma_range(&next, ehci->qtds[i], sizeof(*ehci->qtds[i])))
            return 0;
    return dma_range(&next, ehci->asyncqh, sizeof(*ehci->asyncqh)) &&
           dma_range(&next, ehci->async, sizeof(*ehci->async)) && ehci_mem_init() < 0;
}

static void expect(int ok, const char *operation)
{
    if (!ok) {
        fprintf(stderr, "retained device check failed at %s\n", operation);
        abort();
    }
}

static void refuse_dma_alias(int fd, int cmd, int ins, int outs, ioctlv *v)
{
    ioctlv *payload = &v[ins + outs - 1];
    void *physical = payload->data;
    expect(!((uintptr_t)physical & UINT32_C(0x80000000)), "physical fixture address");
    payload->data = (void *)((uintptr_t)physical | UINT32_C(0x80000000));
    unsigned before = payload_calls;
    last_payload = NULL;
    expect(os_ioctlv(fd, cmd, ins, outs, v) < 0 && payload_calls == before,
           "alias reached controller");
    payload->data = physical;
}

static void refuse_wfs(int fd)
{
    unsigned char id[6] LINE = {0};
    unsigned char guard[32] __attribute__((aligned(32)));
    unsigned word LINE = 0, bytes LINE = 4;
    memset(guard, 0xbc, sizeof(guard));
    ioctlv open_vec LINE = {id, sizeof(id)};
    ioctlv read_vec[] LINE = {{&word, 4}, {&bytes, 4}, {guard + 4, 4}};
    expect(os_ioctlv(fd, USB_IOCTL_WBFS_OPEN_DISC, 1, 0, &open_vec) < 0, "foreign WFS OPEN");
    expect(os_ioctlv(fd, USB_IOCTL_WBFS_READ_DISC, 2, 1, read_vec) < 0, "foreign WFS READ");
    for (unsigned i = 0; i < sizeof(guard); ++i)
        expect(guard[i] == 0xbc, "foreign WFS destination");
}

/* A synchronous client on the guest launch thread, after dispatcher startup. */
void check_retained_io(int root_fd)
{
    unsigned reads = mock_reads();
    int fd = os_open("/dev/usb2/1234/5678", 1);
    expect(fd >= 0 && fd != root_fd, "VID/PID open");
    u8 type LINE = USB_ENDPOINT_IN, cmd LINE = USB_REQ_GETDESCRIPTOR, zero LINE = 0;
    u16 value LINE = __builtin_bswap16(USB_DT_DEVICE << 8), index LINE = 0;
    u16 length LINE = __builtin_bswap16(USB_DT_DEVICE_SIZE);
    static u8 frame[32 + USB_DT_DEVICE_SIZE + 32] LINE;
    memset(frame, 0xbc, sizeof(frame));
    ioctlv control[] LINE = {{&type, 1},
                             {&cmd, 1},
                             {&value, 2},
                             {&index, 2},
                             {&length, 2},
                             {&zero, 1},
                             {frame + 32, USB_DT_DEVICE_SIZE}};
    refuse_dma_alias(fd, USB_IOCTL_CTRLMSG, 6, 1, control);
    expect(os_ioctlv(fd, USB_IOCTL_CTRLMSG, 6, 1, control) == USB_DT_DEVICE_SIZE &&
               last_payload == frame + 32,
           "USB control address");
    expect(frame[40] == 0x34 && frame[41] == 0x12 && frame[42] == 0x78 && frame[43] == 0x56,
           "descriptor VID/PID");
    u8 ep LINE = 0x81;
    length = USB_DT_DEVICE_SIZE;
    ioctlv bulk[] LINE = {{&ep, 1}, {&length, 2}, {frame + 32, USB_DT_DEVICE_SIZE}};
    refuse_dma_alias(fd, USB_IOCTL_BLKMSG, 2, 1, bulk);
    expect(os_ioctlv(fd, USB_IOCTL_BLKMSG, 2, 1, bulk) == USB_DT_DEVICE_SIZE &&
               last_payload == frame + 32,
           "USB bulk address");
    ep = 0x80;
    expect(os_ioctlv(fd, USB_IOCTL_BLKMSG, 2, 1, bulk) < 0, "bulk endpoint zero");
    ep = 0x91;
    expect(os_ioctlv(fd, USB_IOCTL_BLKMSG, 2, 1, bulk) < 0, "reserved endpoint bits");
    ep = 0x81;
    bulk[2].data = bulk;
    ioctlv before[3];
    memcpy(before, bulk, sizeof(before));
    expect(os_ioctlv(fd, USB_IOCTL_BLKMSG, 2, 1, bulk) < 0 && !memcmp(before, bulk, sizeof(before)),
           "bulk destination overlaps descriptors");
    bulk[2].data = frame + 32;
    --bulk[2].len;
    expect(os_ioctlv(fd, USB_IOCTL_BLKMSG, 2, 1, bulk) < 0, "short bulk destination");
    expect(os_ioctlv(fd, USB_IOCTL_CTRLMSG, 0, 0, NULL) < 0, "missing control vectors");
    expect(os_ioctlv(fd, USB_IOCTL_UMS_READ_SECTORS, 0, 0, NULL) < 0, "removed disk command");
    u8 maxdev LINE = 1;
    u16 devices[4] LINE = {0xabcd, 0, 0, 0};
    ioctlv list[] LINE = {{&maxdev, 1}, {&zero, 1}, {devices, 1}, {devices, sizeof(devices)}};
    expect(os_ioctlv(root_fd, USB_IOCTL_GETDEVLIST, 2, 2, list) < 0 && devices[0] == 0xabcd,
           "device-list outputs overlap");
    for (unsigned i = 0; i < sizeof(frame); ++i)
        expect(frame[i] == (i >= 32 && i < 32 + length ? 0xa5 : 0xbc), "bulk data and guards");
    refuse_wfs(fd);
    expect(os_close(fd) == 0, "child close");

    /* These are the four ordinary commands in the pinned sdhc_server.c. */
    enum { SD_INIT = 1, SD_READ, SD_WRITE, SD_INSERTED };
    fd = os_open("/dev/sdio/sdhc", 1);
    expect(fd >= 0 && fd != root_fd, "SD open");
    expect(os_ioctlv(fd, SD_INIT, 0, 0, NULL) == 0, "SD init");
    expect(os_ioctlv(fd, SD_INSERTED, 0, 0, NULL) == 0, "SD inserted");
    u32 sector LINE = 0, count LINE = 1;
    static u8 block[32 + 512 + 32] LINE;
    memset(block, 0xbc, sizeof(block));
    for (unsigned i = 0; i < 512; ++i)
        block[32 + i] = (u8)(7 + 11 * i);
    ioctlv io[] LINE = {{&sector, 4}, {&count, 4}, {block + 32, 512}};
    refuse_dma_alias(fd, SD_READ, 2, 1, io);
    refuse_dma_alias(fd, SD_WRITE, 3, 0, io);
    check_sd_envelope(fd, io);
    io[0].data = io[2].data = block + 32;
    memset(io[0].data, 0, 4);
    expect(os_ioctlv(fd, SD_READ, 2, 1, io) < 0, "SD destination overlaps sector input");
    io[0].data = &sector;
    for (unsigned i = 0; i < 4; ++i)
        block[32 + i] = (u8)(7 + 11 * i);
    expect(os_ioctlv(fd, SD_WRITE, 3, 0, io) == 0 && last_payload == block + 32,
           "SD write address");
    memset(block + 32, 0, 512);
    last_payload = NULL;
    expect(os_ioctlv(fd, SD_READ, 2, 1, io) == 0 && last_payload == block + 32, "SD read address");
    --io[2].len;
    expect(os_ioctlv(fd, SD_READ, 2, 1, io) < 0, "short SD destination");
    for (unsigned i = 0; i < sizeof(block); ++i)
        expect(block[i] == (i >= 32 && i < 544 ? (u8)(7 + 11 * (i - 32)) : 0xbc),
               "SD sector data and guards");
    refuse_wfs(fd);
    expect(os_close(fd) == 0, "SD close");
    expect(mock_reads() == reads, "generic and SD traffic issued a network disc read");
}

/* The synchronous controller entry can be held while the independent fixture
 * clock advances. Only the real bulk dispatch can reach mock_bulk_boundary. */
void *controller_bulk_client(void *unused)
{
    (void)unused;
    int fd = os_open("/dev/usb2/1234/5678", 1);
    static u8 ep LINE = 0x81, output[32] LINE = {0};
    static u16 bytes LINE = sizeof(output);
    static ioctlv v[] LINE = {{&ep, 1}, {&bytes, 2}, {output, sizeof(output)}};
    expect(fd >= 0 && os_ioctlv(fd, USB_IOCTL_BLKMSG, 2, 1, v) == sizeof(output), "spanning bulk");
    for (unsigned i = 0; i < sizeof(output); ++i)
        expect(output[i] == 0xa5, "spanning bulk bytes");
    expect(os_close(fd) == 0, "spanning child close");
    return NULL;
}

void check_sd_alias(void *alias)
{
    int fd = os_open("/dev/sdio/sdhc", 1);
    u32 sector LINE = 0, count LINE = 1;
    ioctlv io[] LINE = {{&sector, 4}, {&count, 4}, {alias, 512}};
    expect(fd >= 0 && os_ioctlv(fd, 2, 2, 1, io) < 0, "retained line SD overlap");
    expect(os_close(fd) == 0, "SD close");
}

int controller_start(const char *scenario)
{
    trial = scenario;
    ports[0] = PORT_CONNECT | PORT_POWER;
    ports[2] = !strcmp(scenario, "startup-stall") ? 0x1000 : 0;
    puts("STARTING");
    fflush(stdout);
    if (EHCI_Init() < 0 || !dma_layout())
        return -1;
    /* Check that the three detached/companion ports were handed back. */
    if ((ports[0] & PORT_OWNER) || !(ports[1] & ports[2] & ports[3] & PORT_OWNER))
        return -1;
    puts("STARTED");
    fflush(stdout);
    return EHCI_Loop();
}
