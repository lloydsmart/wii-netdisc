// SPDX-License-Identifier: GPL-3.0-only
#include <string.h>
#include "nd_net.h"
#include "syscalls.h"

/* IOS ABI sources and independent status semantics are in the direct-DIP
 * runbook, Network path and ownership. Only this worker uses these objects.
 * A blocking service call may outlive the dispatcher's publication deadline. */
#define LINE __attribute__((aligned(32)))
enum {
    NCD_LINK = 7,
    KD_START = 6,
    SO_START = 31,
    SO_HOST = 16,
    SO_SOCKET = 15,
    SO_CONNECT = 4,
    SO_SEND = 13,
    SO_RECV = 12
};
static int ncd = -1, kd = -1, so = -1, sock = -1;
static char services[][32] LINE = {"/dev/net/ncd/manage", "/dev/net/ip/top", "/dev/net/kd/request"};
static uint32_t control[16] LINE, reply[8] LINE;
static uint8_t transmit[NBD_SEND_FRAGMENT] LINE;
static ioctlv vectors[3] LINE;

static int before(struct nbd_client *c, uint64_t deadline) { return c->now(c->context) < deadline; }

static int open_service(struct nbd_client *c, uint64_t end, unsigned index, int *fd)
{
    if (!before(c, end))
        return -1;
    os_sync_after_write(services[index], 32);
    *fd = os_open(services[index], 0);
    return *fd >= 0 && before(c, end) ? 0 : -1;
}

static int close_service(struct nbd_client *c, uint64_t end, int *fd)
{
    if (!before(c, end) || os_close(*fd) != 0)
        return -1;
    *fd = -1;
    return before(c, end) ? 0 : -1;
}

static void vector(unsigned i, void *data, unsigned length)
{
    vectors[i].data = data;
    vectors[i].len = length;
}

static int32_t send_part(void *ctx, const uint8_t *source, uint32_t len, uint64_t end)
{
    struct nbd_client *c = ctx;
    if (!len || len > sizeof(transmit) || !before(c, end))
        return -1;
    memcpy(transmit, source, len);
    memset(control, 0, sizeof(control));
    control[0] = sock;
    vector(0, transmit, len);
    vector(1, control, 40);
    os_sync_after_write(transmit, len);
    os_sync_after_write(control, 40);
    os_sync_after_write(vectors, 2 * sizeof(*vectors));
    int count = os_ioctlv(so, SO_SEND, 2, 0, vectors);
    return count > 0 && (uint32_t)count <= len && before(c, end) ? count : -1;
}

static int32_t recv_part(void *ctx, uint8_t *target, uint32_t len, uint64_t end)
{
    struct nbd_client *c = ctx;
    if (target != c->rx || !len || len > NBD_RX || !before(c, end))
        return -1;
    control[0] = sock;
    control[1] = 0;
    vector(0, control, 8);
    vector(1, target, len);
    vector(2, NULL, 0);
    os_sync_after_write(control, 8);
    os_sync_after_write(vectors, sizeof(vectors));
    /* This complete cache-line-aligned reservation is never shared with a
     * dirty cursor or caller data. Only a validated returned extent is read. */
    os_sync_before_read(target, NBD_RX);
    int count = os_ioctlv(so, SO_RECV, 1, 2, vectors);
    if (count <= 0 || (uint32_t)count > len || !before(c, end))
        return -1;
    os_sync_before_read(target, count);
    return count;
}

static int wired_link(struct nbd_client *c, uint64_t end)
{
    if (open_service(c, end, 0, &ncd))
        return -1;
    do {
        if (!before(c, end))
            return -1;
        memset(reply, 0xff, sizeof(reply));
        vector(0, reply, sizeof(reply));
        os_sync_after_write(reply, sizeof(reply));
        os_sync_after_write(vectors, sizeof(*vectors));
        if (os_ioctlv(ncd, NCD_LINK, 0, 1, vectors) != 0)
            return -1;
        os_sync_before_read(reply, sizeof(reply));
        if (reply[0] != 0 || (reply[1] != 1 && reply[1] != 3))
            return -1;
    } while (reply[1] == 1);
    return close_service(c, end, &ncd);
}

static int socket_startup(struct nbd_client *c, uint32_t host, uint64_t end)
{
    if (open_service(c, end, 1, &so) || open_service(c, end, 2, &kd) || so == kd)
        return -1;
    do {
        if (!before(c, end))
            return -1;
        memset(reply, 0xff, sizeof(reply));
        os_sync_after_write(reply, sizeof(reply));
        if (os_ioctl(kd, KD_START, NULL, 0, reply, sizeof(reply)) != 0)
            return -1;
        os_sync_before_read(reply, sizeof(reply));
    } while ((int32_t)reply[0] == -29);
    if (((int32_t)reply[0] != -15 && reply[0] != 0) || close_service(c, end, &kd) ||
        !before(c, end) || os_ioctl(so, SO_START, NULL, 0, NULL, 0) != 0)
        return -1;
    uint32_t ip;
    do {
        if (!before(c, end))
            return -1;
        ip = (uint32_t)os_ioctl(so, SO_HOST, NULL, 0, NULL, 0);
    } while (!ip);
    return ip == host && before(c, end) ? 0 : -1;
}

int nd_net_connect(struct nbd_client *c, const struct nd_profile *p, uint64_t end)
{
    /* Same direct-receive address requirement as the ARM reference. All
     * calls issue raw ioctlv with this sole RX base. No bounce allocator. */
    if (((uintptr_t)c->rx & 31) || (uintptr_t)c->rx < 0x10000000 || so >= 0 || wired_link(c, end) ||
        socket_startup(c, p->host_ipv4, end))
        return -1;
    memset(control, 0, sizeof(control));
    control[0] = 2;
    control[1] = 1;
    os_sync_after_write(control, 12);
    if (!before(c, end))
        return -1;
    sock = os_ioctl(so, SO_SOCKET, control, 12, NULL, 0);
    if (sock < 0 || !before(c, end))
        return -1;
    control[0] = sock;
    control[1] = 1; /* has_addr */
    control[2] = 0x08020000u | p->server_port;
    control[3] = p->server_ipv4;
    os_sync_after_write(control, 36);
    if (os_ioctl(so, SO_CONNECT, control, 36, NULL, 0) != 0 || !before(c, end))
        return -1;
    c->send = send_part;
    c->recv = recv_part;
    return 0;
}
