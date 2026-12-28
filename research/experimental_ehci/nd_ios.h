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

/* The member's native layout is the pinned ABI. Its containing IPC can
 * start on any byte. Copy it into aligned dispatch storage before use. */
typedef __typeof__(((ipcmessage *)0)->ioctlv) nd_ioctlv;

static inline void nd_decode_ioctlv(nd_ioctlv *call, const ipcmessage *message)
{
    *call = message->ioctlv;
}

int nd_ios_init(int dispatch_queue);
int nd_ios_open(void);
int nd_ios_open_path(const char *path);
void nd_ios_ignore_hook(void);
int nd_ios_close(int fd);
int nd_ios_dispatch(ipcmessage *message, uint32_t fd, const nd_ioctlv *call);
int nd_ios_ack(ipcmessage *message, int result);
void nd_ios_tick(void);
int nd_ios_message(void *message);
#ifdef ND_EHCI_FIXTURE
int nd_fixture_backing(uintptr_t first, uint32_t bytes, uintptr_t *backing);
#endif

/* Supplied by the bounded EHCI arena. Stack accessor returns its base. */
unsigned char *nd_ehci_window(void);
unsigned char *nd_ehci_edge(void);
unsigned char *nd_ehci_stack(void);
unsigned char *nd_ehci_rx(void);
#endif
