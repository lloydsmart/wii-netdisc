/* SPDX-License-Identifier: GPL-3.0-only */
/* Minimal native mock ABI. The gated big-endian guest uses pinned d2x types. */
#ifndef ND_OWNERSHIP_IPC_H
#define ND_OWNERSHIP_IPC_H
#include <stdint.h>
typedef uint32_t u32;
typedef int32_t s32;
typedef struct {
    void *data;
    u32 len;
} ioctlv;
typedef struct {
    u32 command, result, fd;
    union {
        struct {
            char *device;
            u32 mode, resultfd;
        } open;
        struct {
            u32 command, num_in, num_io;
            ioctlv *vector;
        } ioctlv;
    };
} __attribute__((packed)) ipcmessage;
enum { IOS_OPEN = 1, IOS_IOCTLV = 7 };
#endif
