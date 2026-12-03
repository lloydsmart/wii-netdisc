// SPDX-License-Identifier: GPL-3.0-only
#include "nbd.h"
#include <string.h>

/* NetworkBlockDevice/nbd@9c69969ca31187b65add9d769f98d3af94f34cd0,
 * doc/proto.md: fixed newstyle, GO, size constraints and simple replies. */
#define OPTION_MAGIC UINT64_C(0x49484156454f5054)
#define REPLY_MAGIC UINT64_C(0x0003e889045565a9)
enum {
    OPT_GO = 7,
    REP_ACK = 1,
    REP_INFO = 3,
    INFO_EXPORT = 0,
    INFO_BLOCK_SIZE = 3,
    FIXED_NEWSTYLE = 1,
    NO_ZEROES = 2,
    HAS_FLAGS = 1,
    READ_ONLY = 2,
    SEND_DF = 128,
    REQUEST_MAGIC = 0x25609513,
    SIMPLE_REPLY_MAGIC = 0x67446698,
    DEFAULT_MAXIMUM = 1 << 25,
    MAX_GO_REPLIES = 256
};

static uint32_t be16(const uint8_t *p) { return ((uint32_t)p[0] << 8) | p[1]; }

static uint32_t be32(const uint8_t *p) { return (be16(p) << 16) | be16(p + 2); }

static uint64_t be64(const uint8_t *p) { return ((uint64_t)be32(p) << 32) | be32(p + 4); }

static void put32(uint8_t *p, uint32_t n)
{
    p[0] = n >> 24;
    p[1] = n >> 16;
    p[2] = n >> 8;
    p[3] = n;
}

static void put64(uint8_t *p, uint64_t n)
{
    put32(p, (uint32_t)(n >> 32));
    put32(p + 4, (uint32_t)n);
}

/* r32 duplicated the clock callback and 64-bit comparison at each call site.
 * Keep a single implementation across the codec and its IOS transport. */
__attribute__((noinline)) int nbd_before(const struct nbd_client *c, uint64_t deadline)
{
    return c->now(c->context) < deadline;
}

int32_t nbd_checked_count(const struct nbd_client *c, uint32_t offered, int32_t count,
                          uint64_t deadline)
{
    return count > 0 && (uint32_t)count <= offered && nbd_before(c, deadline) ? count : -1;
}

static uint32_t smaller(uint32_t a, uint32_t b) { return a < b ? a : b; }

/* A NULL source selects receive. A NULL destination then discards the bytes.
 * Even after a one-byte fragment, SO receives into the same aligned base. */
static int transfer(struct nbd_client *c, const uint8_t *from, uint8_t *to, uint32_t length,
                    uint64_t deadline)
{
    while (length) {
        uint32_t want = smaller(length, from ? NBD_SEND_FRAGMENT : NBD_RX);
        if (!nbd_before(c, deadline))
            return 0;
        int32_t count = from ? c->send(c->context, from, want, deadline)
                             : c->recv(c->context, c->rx, want, deadline);
        if (nbd_checked_count(c, want, count, deadline) < 0)
            return 0;
        if (from)
            from += count;
        if (to) {
            memcpy(to, c->rx, count);
            to += count;
        }
        length -= count;
    }
    return 1;
}

static int receive(struct nbd_client *c, uint8_t *to, uint32_t length, uint64_t deadline)
{
    return transfer(c, NULL, to, length, deadline);
}

static int send_all(struct nbd_client *c, const uint8_t *from, uint32_t length, uint64_t deadline)
{
    return transfer(c, from, NULL, length, deadline);
}

static int disjoint(uintptr_t a, uint32_t a_len, uintptr_t b, uint32_t b_len)
{
    return a <= b ? b - a >= a_len : a - b >= b_len;
}

static int valid_buffers(const struct nbd_client *c)
{
    uintptr_t rx = (uintptr_t)c->rx, edge = (uintptr_t)c->edge, win = (uintptr_t)c->window;
    return rx && edge && win && !((rx | edge | win) & 31) && rx <= UINTPTR_MAX - (NBD_RX - 1) &&
           edge <= UINTPTR_MAX - (NBD_EDGE - 1) && win <= UINTPTR_MAX - (NBD_WINDOW - 1) &&
           disjoint(rx, NBD_RX, edge, NBD_EDGE) && disjoint(rx, NBD_RX, win, NBD_WINDOW) &&
           disjoint(edge, NBD_EDGE, win, NBD_WINDOW);
}

/* Validate the explicitly sized UTF-8 name without using a terminator or
 * accepting overlong encodings, surrogates, or values beyond U+10FFFF. */
int nbd_valid_name(const uint8_t *p, uint32_t n)
{
    if (!p || !n || n > NBD_NAME_MAX)
        return 0;
    while (n) {
        uint32_t head = *p++, count;
        n--;
        if (!head)
            return 0;
        if (head < 0x80)
            continue;
        if (head < 0xc2 || head > 0xf4)
            return 0;
        count = head < 0xe0 ? 1 : head < 0xf0 ? 2 : 3;
        if (n < count || (head == 0xe0 && *p < 0xa0) || (head == 0xed && *p >= 0xa0) ||
            (head == 0xf0 && *p < 0x90) || (head == 0xf4 && *p >= 0x90))
            return 0;
        n -= count;
        while (count--)
            if ((*p++ & 0xc0) != 0x80)
                return 0;
    }
    return 1;
}

static int start_go(struct nbd_client *c, const uint8_t *name, uint32_t length, uint64_t deadline)
{
    uint8_t header[24];
    static const uint8_t requested[] = {0, 1, 0, INFO_BLOCK_SIZE};
    if (!receive(c, header, 18, deadline) || memcmp(header, "NBDMAGIC", 8) ||
        be64(header + 8) != OPTION_MAGIC || !(be16(header + 16) & FIXED_NEWSTYLE))
        return 0;
    put32(header, be16(header + 16) & (FIXED_NEWSTYLE | NO_ZEROES));
    put64(header + 4, OPTION_MAGIC);
    put32(header + 12, OPT_GO);
    put32(header + 16, length + 8);
    put32(header + 20, length);
    return send_all(c, header, sizeof(header), deadline) && send_all(c, name, length, deadline) &&
           send_all(c, requested, sizeof(requested), deadline);
}

static int power_of_two(uint32_t n) { return n && !(n & (n - 1)); }

static int go_replies(struct nbd_client *c, uint64_t expected, uint64_t deadline)
{
    uint8_t hdr[20];
    int have_export = 0, have_blocks = 0;
    uint32_t budget = DEFAULT_MAXIMUM;
    for (unsigned i = 0; i < MAX_GO_REPLIES; ++i) {
        if (!receive(c, hdr, sizeof(hdr), deadline) || be64(hdr) != REPLY_MAGIC ||
            be32(hdr + 8) != OPT_GO)
            return 0;
        uint32_t reply = be32(hdr + 12), len = be32(hdr + 16);
        if (len > budget)
            return 0;
        budget -= len;
        if (reply == REP_ACK)
            return len == 0 && have_export && !(expected & (c->minimum - 1));
        if (reply & UINT32_C(0x80000000)) {
            if (len <= 4096 && receive(c, NULL, len, deadline))
                c->option_error = reply;
            return 0;
        }
        if (reply != REP_INFO || len < 2 || !receive(c, hdr, 2, deadline))
            return 0;
        switch (be16(hdr)) {
        case INFO_EXPORT: {
            if (have_export || len != 12 || !receive(c, hdr, 10, deadline) || be64(hdr) != expected)
                return 0;
            uint32_t flags = be16(hdr + 8);
            if ((flags & (HAS_FLAGS | READ_ONLY | SEND_DF)) != (HAS_FLAGS | READ_ONLY))
                return 0;
            have_export = 1;
            break;
        }
        case INFO_BLOCK_SIZE:
            if (have_blocks || len != 14 || !receive(c, hdr, 12, deadline))
                return 0;
            c->minimum = be32(hdr);
            c->preferred = be32(hdr + 4);
            c->maximum = be32(hdr + 8);
            if (!power_of_two(c->minimum) || c->minimum > NBD_EDGE || !power_of_two(c->preferred) ||
                c->preferred < 512 || c->preferred < c->minimum || c->maximum < c->preferred)
                return 0;
            have_blocks = 1;
            break;
        default:
            if (!receive(c, NULL, len - 2, deadline))
                return 0;
        }
    }
    return 0;
}

int nbd_negotiate(struct nbd_client *c, const uint8_t *name, uint32_t name_len,
                  uint64_t expected_size, uint64_t deadline)
{
    if (!c || c->state != NBD_NEW)
        return NBD_FAILED;
    c->state = NBD_DEAD;
    c->minimum = 512;
    c->preferred = 4096;
    c->maximum = DEFAULT_MAXIMUM;
    if (!c->recv || !c->send || !c->now || !valid_buffers(c) || !expected_size ||
        !nbd_valid_name(name, name_len) || !start_go(c, name, name_len, deadline) ||
        !go_replies(c, expected_size, deadline) || !nbd_before(c, deadline))
        return NBD_FAILED;
    c->size = expected_size;
    c->state = NBD_TRANSMISSION;
    return NBD_OK;
}

static int wire_read(struct nbd_client *c, uint8_t *out, uint64_t offset, uint32_t length,
                     uint64_t deadline)
{
    uint8_t hdr[28];
    if (c->cookie == UINT64_MAX)
        return 0;
    put32(hdr, REQUEST_MAGIC);
    put32(hdr + 4, 0); /* No flags, NBD_CMD_READ. */
    put64(hdr + 8, ++c->cookie);
    put64(hdr + 16, offset);
    put32(hdr + 24, length);
    return send_all(c, hdr, sizeof(hdr), deadline) && receive(c, hdr, 16, deadline) &&
           be32(hdr) == SIMPLE_REPLY_MAGIC && !be32(hdr + 4) && be64(hdr + 8) == c->cookie &&
           receive(c, out, length, deadline);
}

int nbd_read(struct nbd_client *c, uint64_t offset, uint32_t length, uint64_t deadline)
{
    if (!c || c->state != NBD_TRANSMISSION)
        return NBD_FAILED;
    if (length > NBD_WINDOW || offset > c->size || length > c->size - offset)
        return NBD_RANGE;
    uint8_t *out = c->window;
    uint32_t mask = c->minimum - 1;
    while (length) {
        uint32_t skip = (uint32_t)offset & mask;
        uint32_t copy;
        if (skip || length < c->minimum) {
            copy = smaller(c->minimum - skip, length);
            if (!wire_read(c, c->edge, offset - skip, c->minimum, deadline))
                break;
            memcpy(out, c->edge + skip, copy);
        } else {
            copy = smaller(length, c->maximum) & ~mask;
            if (!wire_read(c, out, offset, copy, deadline))
                break;
        }
        out += copy;
        offset += copy;
        length -= copy;
    }
    if (!length && nbd_before(c, deadline))
        return NBD_OK;
    c->state = NBD_DEAD;
    return NBD_FAILED;
}
