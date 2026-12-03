// SPDX-License-Identifier: GPL-3.0-only
/* This TU compiles the complete stock setter, READID, sector conversion and
 * WFS client. Only the fixed-address low-memory disc ID needs a load shim. */
#include <stdio.h>
#include <stdlib.h>
#include "disc.h"
#include "ios_mock.h"
#include "syscalls.h"
#include "dip-plugin/plugin.c"
static s32 observe_storage(s32 fd, s32 cmd, s32 ins, s32 outs, ioctlv *vectors);
static void *guest_copy(void *dest, const void *src, size_t len)
{
    return memcpy(dest, src || len != FIXTURE_ID_BYTES ? src : disc_header, len);
}
#define memcpy guest_copy
#define os_ioctlv observe_storage
#include "dip-plugin/wbfs.c"
#undef os_ioctlv
#undef memcpy

/* Observe the syscall boundary of the unchanged WFS client, including the
 * results returned to the real setter and READID branches. */
static s32 observe_storage(s32 fd, s32 cmd, s32 ins, s32 outs, ioctlv *vectors)
{
    unsigned before = mock_reads();
    s32 result = os_ioctlv(fd, cmd, ins, outs, vectors);
    if (cmd == IOCTL_WBFS_OPEN)
        printf("WFS_OPEN %ld\n", (long)result);
    if (cmd == IOCTL_WBFS_READ) {
        u32 word, length;
        memcpy(&word, vectors[0].data, sizeof(word));
        memcpy(&length, vectors[1].data, sizeof(length));
        printf("WFS_READ %u %u %ld %u\n", word, length, (long)result, mock_reads() - before);
    }
    return result;
}

_Static_assert(sizeof(void *) == 4 && sizeof(s32) == 4 && sizeof(ioctlv) == 8, "IOS vector ABI");
_Static_assert(sizeof(struct dipConfigState) == 12, "saved producer layout");
_Static_assert(sizeof(struct ffsConfigState) == 72, "two u32 fields and ISFS_MAXPATH");
static unsigned char read_control[2];
u8 *dip_readctrl = read_control;
static unsigned hashes, di_opens, initialized, restores, mounts, enables;
static const char *saved_state;
FragList fraglist_data;
FragList *frag_list;
static unsigned char layer[2048] __attribute__((aligned(32)));

static void forbidden(void)
{
    fputs("unexpected stock continuation\n", stderr);
    abort();
}

static void *allocate(u32 size, u32 align)
{
    if (size != sizeof(layer) || align != 32)
        forbidden();
    return !strcmp(saved_state, "skipped-probe") ? NULL : layer;
}
static void drop(void *p)
{
    if (p != layer)
        forbidden();
}
static s32 hash(void)
{
    ++hashes;
    return 0;
}
void *(*DI_Alloc)(u32, u32) = allocate;
void (*DI_Free)(void *) = drop;
s32 (*DI_ReadHash)(void) = hash;
s32 DI_HandleInitDrive(void)
{
    ++initialized;
    return 0;
}
s32 DI_HandleIoctl(void *p, u32 fd)
{
    ioctl *io = p;
    (void)fd;
    /* The base DI continuation is modelled at its boundary. */
    int inner = DI_EmulateCmd(io->inbuf, io->iobuf, io->iolen);
    return inner == 0 ? 1 : inner;
}
s32 DI_Config_Load(struct dipConfigState *p)
{
    if (!strcmp(saved_state, "restore")) {
        ++restores;
        *p = (struct dipConfigState){.mode = MODE_WBFS, .device = 1, .frag_size = 0};
        return sizeof(*p);
    }
    return -1;
}
s32 FFS_Config_Load(struct ffsConfigState *p)
{
    if (!strcmp(saved_state, "disabled-ffs")) {
        memset(p, 0, sizeof(*p));
        return sizeof(*p);
    }
    if (!strcmp(saved_state, "active-ffs")) {
        p->mode = ISFS_MODE_SDHC;
        return sizeof(*p);
    }
    return -1;
}
s32 FAT_Mount(u32 device, u32 part)
{
    ++mounts;
    return -1;
}
s32 ISFS_SetMode(u32 mode, char *path)
{
    ++enables;
    return 0;
}
s32 Stealth_CheckRunningTitle(const char *cmd) { return 0; }
s32 Swi_MLoad(u32 op, u32 tid, u32 rights, u32 unused)
{
    if (op != 36 || rights != TID_RIGHTS_OPEN_FAT)
        forbidden();
    return 0;
}
s32 Stealth_CheckEsRequest(const char *cmd) { return 0; }
s32 DI_Config_Save(struct dipConfigState *p)
{
    forbidden();
    return -1;
}
s32 FFS_Config_Save(struct ffsConfigState *p)
{
    forbidden();
    return -1;
}
s32 FAT_GetPartition(u32 dev, u32 *part)
{
    forbidden();
    return -1;
}
s32 ISFS_GetMode(u32 *mode, char *path)
{
    forbidden();
    return -1;
}
s32 DI_HandleCmd(void *in, const void *out, u32 size)
{
    forbidden();
    return -1;
}
s32 DI_StopMotor(void)
{
    forbidden();
    return -1;
}
s32 DI_ReadWod(void *p, u32 len, u32 off)
{
    forbidden();
    return -1;
}
s32 DI_ReadDvd(u8 *p, u32 len, u32 off)
{
    forbidden();
    return -1;
}
u32 DI_CustomCmd(void *p, void *out)
{
    forbidden();
    return 1;
}
s32 Frag_Init(u32 dev, void *p, s32 len)
{
    forbidden();
    return -1;
}
void Frag_Close(void) { forbidden(); }
s32 Frag_Read(void *p, u32 len, u32 word)
{
    forbidden();
    return -1;
}
void *VirtToPhys(void *p)
{
    forbidden();
    return NULL;
}

void stock_init(const char *saved, int hash_disabled)
{
    ++di_opens; /* Entry into the launcher's first modelled DI acquisition. */
    saved_state = saved;
    read_control[1] = hash_disabled;
    DI_EmulateInitDrive();
}
static int outer(u32 *in, void *out, u32 size)
{
    ioctl io = {in[0] >> 24, in, 32, out, size};
    return DI_EmulateIoctl(&io, 9);
}
int stock_select(const uint8_t *id)
{
    u32 in[8] = {(u32)IOCTL_DI_WBFS_SET << 24, 1};
    memcpy(in + 2, id, 6);
    return outer(in, NULL, 0);
}
int stock_readid(uint8_t *out)
{
    u32 in[8] = {(u32)IOCTL_DI_READID << 24};
    return outer(in, out, 32);
}
int stock_read(uint32_t word, uint32_t bytes, void *out)
{
    u32 in[8] = {(u32)IOCTL_DI_READ_A8 << 24, bytes, word};
    return outer(in, out, bytes);
}
int stock_wfs_read(uint32_t word, uint32_t bytes, void *out) { return WBFS_Read(out, bytes, word); }
int stock_sectors(uint32_t lba, uint32_t sectors, void *out)
{
    u32 in[8] = {(u32)IOCTL_DI_READ_D0 << 24, sectors, lba};
    return outer(in, out, sectors * 2048);
}
void stock_close(void) { WBFS_Close(); }
int stock_mode(void) { return config.mode; }
int stock_geometry(void) { return config.type; }
int stock_hash_calls(void) { return hashes; }
int stock_wod_seen(void) { return read_control[0]; }
int stock_initializations(void) { return initialized; }
int stock_di_opens(void) { return di_opens; }
int stock_mounts(void) { return mounts; }
int stock_mode_changes(void) { return enables; }
int stock_restore_attempts(void) { return restores; }
int stock_bound_fd(void) { return devFd; }
unsigned stock_ffs_size(void) { return sizeof(struct ffsConfigState); }
