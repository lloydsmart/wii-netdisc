// SPDX-License-Identifier: GPL-3.0-only
#ifndef NETDISC_EHCI_NBD_H
#define NETDISC_EHCI_NBD_H

#include <stdint.h>

enum {
    NBD_WINDOW = 32768,
    NBD_EDGE = 512,
    NBD_RX = 512,
    NBD_NAME_MAX = 4096,
    NBD_SEND_FRAGMENT = 32,
    NBD_OK = 0,
    NBD_FAILED = -1,
    NBD_RANGE = -2
};

/* One worker and one connection per zero-initialised instance. Bind the
 * callbacks and three disjoint 32-byte-aligned reservations before GO.
 * Each callback owns its IOS loan until it returns. A callback can remain
 * blocked after dispatch expiry; the dispatcher must quarantine the worker.
 * recv always receives into rx. send gets at most NBD_SEND_FRAGMENT bytes.
 * Both return an actual positive byte count or a terminal error/EOF. */
struct nbd_client {
    void *context;
    int32_t (*send)(void *, const uint8_t *, uint32_t, uint64_t);
    int32_t (*recv)(void *, uint8_t *, uint32_t, uint64_t);
    uint64_t (*now)(void *);
    uint8_t *rx, *edge, *window;
    uint64_t size, cookie;
    uint32_t minimum, preferred, maximum, option_error;
    enum { NBD_NEW, NBD_TRANSMISSION, NBD_DEAD } state;
};

/* Before each transport call and on every accepted fragment, sample the same
 * worker clock. A failed count can never be used for a copy or cache operation. */
int nbd_before(const struct nbd_client *c, uint64_t deadline);
int32_t nbd_checked_count(const struct nbd_client *c, uint32_t offered, int32_t count,
                          uint64_t deadline);
int nbd_valid_name(const uint8_t *name, uint32_t name_len);
int nbd_negotiate(struct nbd_client *c, const uint8_t *name, uint32_t name_len,
                  uint64_t expected_size, uint64_t deadline);

/* Only complete success permits publication of window[0..length). A range
 * refusal does no I/O and preserves the binding. All deadlines are absolute
 * in the same monotonic domain as now(). No entry point accepts caller data
 * destinations. */
int nbd_read(struct nbd_client *c, uint64_t offset, uint32_t length, uint64_t deadline);

#endif
