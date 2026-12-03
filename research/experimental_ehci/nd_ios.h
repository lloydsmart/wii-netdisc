// SPDX-License-Identifier: GPL-3.0-only
#ifndef NETDISC_EHCI_IOS_H
#define NETDISC_EHCI_IOS_H

#include <stdint.h>
#include "ipc.h"

/* Private experimental controls on the existing EHCI root. All scalars use
 * native big-endian IOS order. Stock WFS selectors keep their existing ABI. */
enum {
    ND_PREPARE = 0x4e440001,
    ND_ARM = 0x4e440002,
    ND_STATUS = 0x4e440003,
    ND_WFS_OPEN = 0x57465301,
    ND_WFS_READ = 0x57465302,
};
enum nd_state { ND_IDLE, ND_PREPARING, ND_READY, ND_ARMED, ND_BOUND, ND_FAILED };

struct nd_profile {
    uint32_t version, server_ipv4, server_port, host_ipv4;
    uint32_t prepare_us, read_us, size_hi, size_lo, sample_hi, sample_lo, name_len;
    uint8_t name[128], header[32], sample[32];
};

int nd_ios_init(int dispatch_queue);
int nd_ios_open(void);
int nd_ios_open_path(ipcmessage *message);
void nd_ios_ignore_hook(void);
int nd_ios_close(int fd);
int nd_ios_dispatch(ipcmessage *message, int *result, int *ack);
int nd_ios_ack(ipcmessage *message, int result);
void nd_ios_tick(void);
int nd_ios_message(void *message);
int nd_ios_caller_span(const void *data, uint32_t length);

int nd_ios_overlap(const void *a, uint32_t a_len, const void *b, uint32_t b_len);
int nd_ios_claim(const void *p, uint32_t n);
void nd_ios_cache(void *p, uint32_t n, int release);
#ifdef ND_EHCI_FIXTURE
int nd_fixture_backing(uintptr_t first, uint32_t bytes, uintptr_t *backing);
#endif

/* Supplied by the bounded EHCI arena. Stack accessor returns its base. */
unsigned char *nd_ehci_window(void);
unsigned char *nd_ehci_edge(void);
unsigned char *nd_ehci_stack(void);
unsigned char *nd_ehci_rx(void);
#endif
