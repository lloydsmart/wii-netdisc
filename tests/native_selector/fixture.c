/* SPDX-License-Identifier: GPL-3.0-only
 * Linux i386. Compile with the three verified postimages and stock config/frag.
 * Inspect private state, but never assign to it or reset an instance. */
#include "plugin.c"
#include "wbfs.c"
#include "usbstorage.h"
#include "sdhc.h"

_Static_assert(sizeof(ioctl) == 20 && sizeof(ioctlv) == 8, "32-bit IPC");
_Static_assert(sizeof(struct dipConfigState) == 12, "stock save layout");
_Static_assert(sizeof(struct continuation) == 24, "i386 synchronous call frame");

static int sys3(int number, int fd, void *p, u32 size)
{
    int result;
    __asm__ volatile ("int $0x80" : "=a"(result)
                      : "0"(number), "b"(fd), "c"(p), "d"(size) : "memory");
    return result;
}
static void fail(char *expr, u32 len)
{
    sys3(4, 2, expr, len);
    sys3(1, 1, NULL, 0);
    __builtin_unreachable();
}
#define CHECK(x) do { if (!(x)) fail(#x "\n", sizeof(#x)); } while (0)

static const u8 discid[6] = { 'S', 'A', 'M', 'E', 'I', 'D' };
static u32 output[512] ATTRIBUTE_ALIGN(32);
static u32 foreign[1024] __attribute__((aligned(4096)));
static u32 list[] ATTRIBUTE_ALIGN(32) = { 2, 1, 1, 0, 7, 2 };
static u8 sector[512] ATTRIBUTE_ALIGN(32), layer[2048] ATTRIBUTE_ALIGN(32);
static u8 readctrl[2];
static s32 hash_result, forward_error;
static u32 callback_extent;
u8 *dip_readctrl = readctrl;

struct counts {
    unsigned roots[4], opens[4], reads[4], closes, outer, inner, motor, hash;
    unsigned frag_init, frag_close, frag_read, list_access, physical, custom, mounts, enables;
};
static struct counts calls;
static int active_route, active_fd, offered_fd, root_result, open_result, close_result;
static int read_result, layer_result, raw_status, last_inner, closed_fd = -1;
static int deny_title, es = 1, frag_ready = 1, pending_work, reenter_open, reenter_read, mutate;
static u8 late_scratch[32];
static u32 last_word, last_size, previous_word, previous_size;
static s32 last_fd, previous_fd;
static u32 tid = 7, low_id_copies;
static struct dipConfigState disk, written;
static u32 saved_list[6];
static int write_status = 12;
static int header_bytes = -1, list_bytes, disk_reads, writes, load_status, ffs_present;
static const char *scenario;

static int eq(const char *a, const char *b)
{
    while (*a && *a == *b) { ++a; ++b; }
    return *a == *b;
}
static int same(const void *a, const void *b, u32 len)
{
    const u8 *x = a, *y = b;
    for (u32 i = 0; i < len; ++i)
        if (x[i] != y[i]) return 0;
    return 1;
}
void *memset(void *dest, int value, size_t len)
{
    u8 *p = dest;
    while (len--) *p++ = value;
    return dest;
}
void *memcpy(void *dest, const void *src, size_t len)
{
    u8 *p = dest;
    const u8 *q = src;
    /* The target's low-memory disc ID at physical zero is external data. */
    if (q == NULL && len == 6) { q = discid; ++low_id_copies; }
    while (len--) *p++ = *q++;
    return dest;
}

static u8 backing(int device, u64 address)
{
    /* Same ID at zero, different immutable synthetic backing elsewhere.
       Include all high address bits in each expected byte. */
    if (address < 6) return discid[(u32)address];
    return (u8)(device * 61 + address + (address >> 8) + (address >> 24) + (address >> 32));
}
static void check_bytes(int device, u64 start, u32 len)
{
    for (u32 i = 0; i < len; ++i)
        CHECK(((u8 *)output)[i] == backing(device, start + i));
}
static int raw_inner(u32 cmd, u32 arg1, u32 arg2, u32 size)
{
    u32 in[8] = { cmd << 24, arg1, arg2 };
    return DI_EmulateCmd(in, output, size);
}
static int outer(u32 cmd, u32 *in, u32 inlen, u32 *out, u32 outlen)
{
    ioctl io = { cmd, in, inlen, out, outlen };
    return DI_EmulateIoctl(&io, 9);
}
static int wbfs(u32 device)
{
    u32 in[8] = { IOCTL_DI_WBFS_SET << 24, device };
    memcpy(in + 2, discid, 6);
    return outer(IOCTL_DI_WBFS_SET, in, sizeof(in), output, 4);
}
static int frag(u32 device, const void *p, u32 size)
{
    u32 in[] = { IOCTL_DI_FRAG_SET << 24, device, (u32)p, size };
    return outer(IOCTL_DI_FRAG_SET, in, 16, output, 4);
}
static void canonical(void)
{
    CHECK((config.mode & MODE_EMUL) == MODE_WBFS);
    CHECK(dipCfgState.mode == MODE_WBFS && dipCfgState.device == 3 && !dipCfgState.frag_size);
}
static void denied_both(u32 cmd, u32 device)
{
    u32 blocked_out[32];
    struct counts before = calls;
    u32 in[8] = { cmd << 24, device, (u32)foreign, 24 };
    memset(blocked_out, 0x87, sizeof(blocked_out));
    CHECK(outer(cmd, in, 32, blocked_out, 32) < 0);
    CHECK(DI_EmulateCmd(in, blocked_out, 32) < 0);
    CHECK(same(&before, &calls, sizeof(calls)));
    for (u32 i = 0; i < 32; ++i) CHECK(blocked_out[i] == 0x87878787U);
}
static void blocked_setters(void)
{
    for (unsigned d = 0; d <= 3; ++d) {
        denied_both(IOCTL_DI_WBFS_SET, d);
        denied_both(IOCTL_DI_FRAG_SET, d);
    }
}
static void blocked_media(void)
{
    static const u8 cmds[] = { IOCTL_DI_RESET, IOCTL_DI_READID, IOCTL_DI_LOW_READ,
        IOCTL_DI_READ_D0, IOCTL_DI_READ_A8, IOCTL_DI_UNENCREAD, IOCTL_DI_READBCA,
        IOCTL_DI_CUSTOMCMD, IOCTL_DI_COVER_REG, IOCTL_DI_OFFSET_SET, IOCTL_DI_CRYPT_SET,
        IOCTL_DI_RESET_DISABLE, 0x55 };
    for (u32 i = 0; i < sizeof(cmds); ++i) denied_both(cmds[i], 1);
}
static void controls(void)
{
    u32 in[] = { IOCTL_DI_MODE_GET << 24 };
    CHECK(outer(IOCTL_DI_MODE_GET, in, 4, output, 4) == 1);
    CHECK(output[0] == dipCfgState.mode);
    CHECK(DI_EmulateCmd(in, output, 4) == 0);
    deny_title = 1;
    denied_both(IOCTL_DI_MODE_GET, 0);
    deny_title = 0;
    es = 0;
    denied_both(IOCTL_DI_SAVE_CONFIG, 0);
    es = 1;
    in[0] = IOCTL_DI_SAVE_CONFIG << 24;
    CHECK(outer(IOCTL_DI_SAVE_CONFIG, in, 4, NULL, 0) == 1);
    CHECK(DI_EmulateCmd(in, NULL, 0) == 0);
    CHECK(same(&written, &dipCfgState, 12));
}

s32 os_get_thread_id(void) { return tid; }
void *VirtToPhys(void *p) { return (void *)((u32)p & 0x7fffffff); }
s32 Swi_MLoad(u32 op, u32 thread, u32 rights, u32 unused)
{
    CHECK(op == 36 && thread == tid && rights == TID_RIGHTS_OPEN_FAT);
    return 0;
}
s32 Stealth_CheckRunningTitle(const char *cmd) { return deny_title; }
s32 Stealth_CheckEsRequest(const char *cmd) { return es; }
static void *alloc(u32 size, u32 align)
{
    CHECK(align == 32);
    if (size == 512) return sector;
    CHECK(size == sizeof(layer));
    return layer;
}
static void drop(void *p) { CHECK(p == sector || p == layer); }
static void competing(void)
{
    int before = writes;
    blocked_setters();
    denied_both(IOCTL_DI_SAVE_CONFIG, 0);
    denied_both(IOCTL_DI_RESET, 0);
    denied_both(IOCTL_DI_OFFSET_SET, 123);
    denied_both(IOCTL_DI_OFFSET, 123);
    denied_both(IOCTL_DI_CRYPT_SET, 1);
    CHECK(before == writes);
}
static s32 hash(void)
{
    ++calls.hash;
    if (eq(scenario, "nested-reads")) {
        u32 in[] = { (u32)IOCTL_DI_READ_A8 << 24, 32, 9 };
        u32 data[8];
        competing();
        denied_both(IOCTL_DI_UNENCREAD, 8);
        ++tid;
        CHECK(DI_EmulateCmd(in, data, sizeof(data)) < 0);
        --tid;
        reenter_read = 1;
        CHECK(!DI_EmulateCmd(in, data, sizeof(data)));
        competing();
        CHECK(last_word == 9 && last_size == sizeof(data));
    }
    return hash_result;
}
void *(*DI_Alloc)(u32, u32) = alloc;
void (*DI_Free)(void *) = drop;
s32 (*DI_ReadHash)(void) = hash;

s32 DI_HandleIoctl(void *p, u32 fd)
{
    ioctl *io = p;
    ++calls.outer;
    if (forward_error) return forward_error;
    int check_ticket = mutate;
    if (mutate) {
        /* The original still sees the long legacy packet. The patched inner
           consumes the validated device and ID, even if those bytes change. */
        CHECK(io->inlen == 32 && io->inbuf[6] == 0xf00d);
        ++tid;
        CHECK(DI_EmulateCmd(io->inbuf, io->iobuf, io->iolen) < 0);
        --tid;
        io->inbuf[1] = 3;
        io->inbuf[2] = 0;
        mutate = 0;
    }
    if (eq(scenario, "nested-reads")) {
        u32 copy[3];
        memcpy(copy, io->inbuf, sizeof(copy));
        CHECK(DI_EmulateCmd(copy, io->iobuf, io->iolen) < 0);
        CHECK(DI_EmulateCmd(io->inbuf, io->iobuf, io->iolen + 1) < 0);
    }
    last_inner = DI_EmulateCmd(io->inbuf, io->iobuf, callback_extent ? callback_extent : io->iolen);
    if (check_ticket || eq(scenario, "nested-reads"))
        CHECK(DI_EmulateCmd(io->inbuf, io->iobuf, io->iolen) < 0);
    /* Synthetic original-handler translation; raw PPC translation is unknown. */
    return last_inner == 0 ? 1 : last_inner;
}
s32 DI_HandleCmd(void *in, const void *out, u32 size)
{
    ++calls.inner;
    if (eq(scenario, "nested-reads") && (*(u32 *)in >> 24) == IOCTL_DI_LOW_READ) {
        u32 raw[] = { (u32)IOCTL_DI_UNENCREAD << 24, size, 12 };
        u32 alternate[8];
        competing();
        denied_both(IOCTL_DI_READ_A8, 8);
        CHECK(DI_EmulateCmd(raw, alternate, size) < 0);
        CHECK(DI_EmulateCmd(raw, (u32 *)out, size + 1) < 0);
        reenter_read = 1;
        s32 result = DI_EmulateCmd(raw, (u32 *)out, size);
        competing();
        return result;
    }
    return 17;
}
s32 DI_HandleInitDrive(void) { return 0; }
s32 DI_StopMotor(void) { ++calls.motor; return 0; }
s32 DI_ReadDvd(u8 *p, u32 len, u32 off) { ++calls.physical; memset(p, 0xd8, len); return 0; }
s32 DI_ReadWod(void *p, u32 len, u32 off) { ++calls.physical; memset(p, 0xae, len); return 0; }
u32 DI_CustomCmd(void *in, void *out) { ++calls.custom; return 0; }
void __os_sync_before_read(void *p, s32 len)
{
    CHECK(p != foreign);
    if (p == list) ++calls.list_access;
}
void __os_sync_after_write(void *p, s32 len) { CHECK(p != foreign); }

s32 FAT_Mount(u32 device, u32 partition) { CHECK(!device && partition == 2); ++calls.mounts; return 0; }
s32 FAT_GetPartition(u32 device, u32 *part) { *part = 2; return 0; }
s32 ISFS_SetMode(u32 mode, char *path) { ++calls.enables; return 0; }
s32 ISFS_GetMode(u32 *mode, char *path) { *mode = 0; return 0; }
s32 ISFS_Open(void) { return 0; }
void ISFS_Close(void) {}
s32 ISFS_CreateFile(const char *name) { return 0; }
s32 ISFS_Delete(const char *name) { return 0; }
s32 os_open(const char *name, s32 mode)
{
    if (eq(name, "/sys/dip.cfg")) return mode == ISFS_OPEN_WRITE ? 21 : header_bytes < 0 ? -6 : 20;
    if (eq(name, "/sys/ffs.cfg")) return ffs_present ? 22 : -6;
    int d = eq(name, "/dev/usb2") ? 1 : eq(name, "/dev/sdio/sdhc") ? 2 : 3;
    CHECK(d != 3 || eq(name, "/dev/wnd"));
    CHECK(mode == 1);
    ++calls.roots[d];
    if (root_result < 0) { pending_work = 1; return root_result; }
    active_route = d;
    active_fd = offered_fd;
    return active_fd;
}
s32 os_read(s32 fd, void *p, s32 len)
{
    if (fd == 22) {
        struct ffsConfigState ffs = { .mode = ISFS_MODE_SDHC, .partition = 2 };
        CHECK(len == sizeof(ffs));
        memcpy(p, &ffs, sizeof(ffs));
        return len;
    }
    CHECK(fd == 20);
    if (++disk_reads == 1) {
        CHECK(len == 12);
        memcpy(p, &disk, header_bytes);
        return header_bytes;
    }
    CHECK(len == disk.frag_size && list_bytes <= sizeof(list));
    memcpy(p, eq(scenario, "reload") ? saved_list : list, list_bytes);
    return list_bytes;
}
s32 os_write(s32 fd, void *p, s32 len)
{
    CHECK(fd == 21);
    if (p == &fraglist_data) {
        CHECK(len == sizeof(list));
        memcpy(saved_list, p, len);
        return len;
    }
    CHECK(len == sizeof(written));
    if (write_status > 0)
        memcpy(&written, p, write_status < len ? write_status : len);
    ++writes;
    return write_status;
}
s32 os_close(s32 fd)
{
    if (fd >= 20 && fd <= 22) return 0;
    CHECK(fd == active_fd && devFd < 0);
    closed_fd = fd;
    ++calls.closes;
    return close_result;
}
s32 os_ioctlv(s32 fd, s32 op, s32 ni, s32 no, ioctlv *v)
{
    CHECK(fd == active_fd && v == vector && !((u32)v & 31));
    if (op == 0x57465301) {
        ++calls.opens[active_route];
        CHECK(ni == 1 && !no && v[0].data == buffer && v[0].len == 6);
        CHECK(same(v[0].data, discid, 6));
        if (active_route == 3) {
            CHECK(route == SELECTING && devFd < 0);
            canonical();
            if (eq(scenario, "stall")) {
                char reply;
                CHECK(!calls.closes && sys3(4, 1, "pending\n", 8) == 8);
                CHECK(sys3(3, 0, &reply, 1) == 1 && reply == 'x');
            }
            if (reenter_open) {
                blocked_setters();
                blocked_media();
                controls();
                DI_EmulateInitDrive();
                CHECK(devFd < 0 && route == SELECTING);
            }
        }
        if (open_result) pending_work = 1;
        return raw_status = open_result;
    }
    CHECK(op == 0x57465302 && ni == 2 && no == 1 && devFd == fd);
    CHECK(v[0].data == buffer && v[0].len == 4 && v[1].data == buffer + 8 && v[1].len == 4);
    previous_word = last_word;
    previous_size = last_size;
    previous_fd = last_fd;
    last_fd = fd;
    last_word = *(u32 *)v[0].data;
    last_size = *(u32 *)v[1].data;
    CHECK(v[2].len == last_size);
    ++calls.reads[active_route];
    if (reenter_read) {
        reenter_read = 0;
        competing();
        denied_both(IOCTL_DI_READ_A8, 8);
        denied_both(IOCTL_DI_UNENCREAD, 8);
        ++tid;
        denied_both(IOCTL_DI_RESET, 0);
        denied_both(IOCTL_DI_SAVE_CONFIG, 0);
        blocked_setters();
        DI_EmulateInitDrive();
        --tid;
        CHECK(devFd == fd && buffer[0] == last_word && buffer[8] == last_size);
    }
    int status = last_word == 0x47000000 ? layer_result : read_result;
    if (status) return raw_status = status;
    CHECK(last_size <= sizeof(output));
    u8 *dest = v[2].data;
    for (u32 i = 0; i < last_size; ++i) dest[i] = backing(active_route, (u64)last_word * 4 + i);
    if (!last_word && last_size >= 32) ((u32 *)dest)[6] = WOD_MAGIC;
    return raw_status = 0;
}

bool usbstorage_Init(void) { return frag_ready; }
bool sdhc_Init(void) { return frag_ready; }
u32 usbstorage_GetSectorSize(void) { return 512; }
bool __usbstorage_Read_Write(u32 write, u32 lba, u32 n, void *p)
{
    CHECK(!write && lba == 7 && n == 1);
    memset(p, 0x42, 512);
    return 1;
}
bool sdhc_Read(u32 lba, u32 n, void *p)
{
    CHECK(lba == 7 && n == 1);
    memset(p, 0x53, 512);
    return 1;
}
s32 __real_Frag_Init(u32, void *, s32);
s32 __wrap_Frag_Init(u32 device, void *p, s32 size)
{
    ++calls.frag_init;
    CHECK(p == list || p == &fraglist_data);
    return __real_Frag_Init(device, p, size);
}
void __real_Frag_Close(void);
void __wrap_Frag_Close(void) { ++calls.frag_close; __real_Frag_Close(); }
s32 __real_Frag_Read(void *, u32, u32);
s32 __wrap_Frag_Read(void *p, u32 size, u32 off)
{
    ++calls.frag_read;
    return __real_Frag_Read(p, size, off);
}
s32 __real_DI_Config_Load(struct dipConfigState *);
s32 __wrap_DI_Config_Load(struct dipConfigState *p)
{
    load_status = __real_DI_Config_Load(p);
    return load_status;
}

static void reject(u32 cmd, u32 *in, u32 len, u32 *out, u32 olen)
{
    struct counts before = calls;
    u32 old_mode = config.mode;
    CHECK(outer(cmd, in, len, out, olen) < 0);
    CHECK(config.mode == old_mode && same(&before, &calls, sizeof(calls)));
}
static void local(void)
{
    CHECK(raw_inner(IOCTL_DI_UNENCREAD, 8, 0, 8) == 0 && output[0] == 0xaeaeaeae);
    u32 in[8] = { IOCTL_DI_WBFS_SET << 24, 1 };
    memcpy(in + 2, discid, 6);
    in[6] = 0xf00d;
    mutate = 1;
    CHECK(outer(IOCTL_DI_WBFS_SET, in, 32, output, 4) == 1);
    CHECK(last_inner == 0 && calls.opens[1] == 1);
    for (u32 cmd = IOCTL_DI_WBFS_SET; cmd <= IOCTL_DI_FRAG_SET; cmd += 5) {
        in[0] = cmd << 24;
        in[1] = 1;
        in[2] = (u32)list;
        in[3] = sizeof(list);
        for (u32 len = 0; len < (cmd == IOCTL_DI_WBFS_SET ? 14U : 16U); ++len)
            reject(cmd, in, len, output, 4);
        reject(cmd, NULL, 32, output, 4);
        reject(cmd, (u32 *)((u8 *)in + 1), 32, output, 4);
        reject(cmd == IOCTL_DI_WBFS_SET ? IOCTL_DI_FRAG_SET : IOCTL_DI_WBFS_SET, in, 32, output, 4);
        reject(0x56, in, 32, output, 4);
        for (u32 i = 0; i < 3; ++i) {
            in[1] = i == 0 ? 4 : i == 1 ? 255 : ~0U;
            in[2] = in[3] = 0;
            reject(cmd, in, 32, output, 4);
        }
    }
    in[0] = IOCTL_DI_FRAG_SET << 24;
    in[1] = 3;
    reject(IOCTL_DI_FRAG_SET, in, 16, output, 4);
    in[1] = 2;
    in[3] = sizeof(list);
    const u32 bad[] = { 0x80000000, 0x92000001, 0x017ffffc, 0x13617ffc, 0x02000000, 0xfffffffc };
    for (u32 i = 0; i < sizeof(bad) / sizeof(*bad); ++i) {
        in[2] = bad[i];
        reject(IOCTL_DI_FRAG_SET, in, 16, output, 4);
    }
    in[2] = (u32)list;
    reject(IOCTL_DI_FRAG_SET, in, 16, NULL, 4);
    reject(IOCTL_DI_FRAG_SET, in, 16, output, 3);
    reject(IOCTL_DI_FRAG_SET, in, 16, (u32 *)((u8 *)output + 1), 8);
    in[3] = sizeof(FragList) + 1;
    reject(IOCTL_DI_FRAG_SET, in, 16, output, 4);
    in[0] = IOCTL_DI_WBFS_SET << 24;
    in[1] = 3;
    struct counts before = calls;
    deny_title = 1;
    CHECK(wbfs(3) < 0);
    deny_title = 0;
    CHECK(DI_EmulateCmd(in, output, 32) < 0);
    in[1] = 1;
    CHECK(DI_EmulateCmd(in, output, 32) < 0);
    CHECK(same(&before, &calls, sizeof(before)));

    CHECK(raw_inner(IOCTL_DI_UNENCREAD, 64, 1, 64) == 0);
    check_bytes(1, 4, 64);
    CHECK(frag(2, (void *)((u32)list | 0x80000000), sizeof(list)) == 1 && !output[0]);
    CHECK(calls.list_access == 1 && calls.frag_init == 1);
    in[0] = IOCTL_DI_FRAG_SET << 24;
    in[1] = 1; in[2] = (u32)list; in[3] = sizeof(list);
    reject(IOCTL_DI_FRAG_SET, in, 15, output, 4);
    reject(IOCTL_DI_FRAG_SET, in, 16, NULL, 0);
    before = calls;
    CHECK(DI_EmulateCmd(in, output, 4) < 0 && same(&before, &calls, sizeof(calls)));
    in[1] = 3; in[3] = 0;
    reject(IOCTL_DI_FRAG_SET, in, 16, output, 4);
    CHECK(raw_inner(IOCTL_DI_UNENCREAD, 512, 0, 512) == 0 && output[0] == 0x53535353);
    CHECK(wbfs(2) == 1 && calls.opens[2] == 1);
    CHECK(raw_inner(IOCTL_DI_UNENCREAD, 512, 0, 512) == 0 && output[0] == 0x53535353);
    CHECK(frag(1, NULL, sizeof(list)) == 1 && !(config.mode & MODE_FRAG));
    CHECK(raw_inner(IOCTL_DI_UNENCREAD, 64, 1, 64) == 0);
    check_bytes(2, 4, 64);
    frag_ready = 0;
    CHECK(frag(1, list, sizeof(list)) == 1 && (s32)output[0] == -4 && !last_inner);
    frag_ready = 1;
    CHECK(frag(1, list, sizeof(list)) == 1 && output[0] == 0);
    CHECK(wbfs(0) == 1);
    CHECK(raw_inner(IOCTL_DI_READ_A8, 512, 0, 512) == 0 && output[0] == 0x42424242);
    in[0] = IOCTL_DI_FRAG_SET << 24;
    in[1] = 2; in[2] = (u32)list; in[3] = 0;
    CHECK(outer(IOCTL_DI_FRAG_SET, in, 16, NULL, 0) == 1);
    CHECK(frag(0, foreign, ~0U) == 1);
    in[0] = IOCTL_DI_WBFS_SET << 24;
    in[1] = 0;
    CHECK(outer(IOCTL_DI_WBFS_SET, in, 8, NULL, 0) == 1);
    CHECK(!config.mode && raw_inner(IOCTL_DI_RESET, 0, 0, 0) == 17);
    CHECK(calls.physical == 1 && calls.inner == 1);
}

static void offsets(u32 base, u32 drive)
{
    CHECK(!raw_inner(IOCTL_DI_OFFSET_SET, base, 0, 0));
    CHECK(!raw_inner(IOCTL_DI_OFFSET, 0, drive, 0));
    CHECK(config.offset[0] == base && config.offset[1] == drive);
}
static void geometry(void)
{
    CHECK(wbfs(1) == 1);
    layer_result = -4;
    CHECK(!raw_inner(IOCTL_DI_READID, 0, 0, 32) && config.type == DISC_DVD5);
    CHECK(previous_word == 0 && last_word == 0x47000000 && calls.hash == 1);
    offsets(8, 0x8000);
    offered_fd = 4;
    layer_result = 0;
    CHECK(wbfs(3) == 1 && config.type == DISC_UNKNOWN);
    CHECK(!config.offset[0] && !config.offset[1] && !calls.motor && route == BOUND);
    CHECK(!raw_inner(IOCTL_DI_READID, 0, 0, 32) && config.type == DISC_DVD9);
    CHECK(calls.reads[3] == 2 && previous_word == 0 && previous_size == 32 && previous_fd == 4);
    CHECK(last_word == 0x47000000 && last_size == 2048 && last_fd == 4 && calls.hash == 2);
    CHECK(same(output, discid, 6) && output[6] == WOD_MAGIC);
    for (u32 i = 0; i < sizeof(layer); ++i)
        CHECK(layer[i] == backing(3, (u64)last_word * 4 + i));
    CHECK(!raw_inner(IOCTL_DI_RESET, 0, 0, 0) && route == BOUND && calls.motor == 1);
    layer_result = -4;
    CHECK(!raw_inner(IOCTL_DI_READID, 0, 0, 32) && config.type == DISC_DVD5);
    u32 count = calls.reads[3];
    CHECK(raw_inner(IOCTL_DI_READ_A8, 32, DVD5_LENGTH, 32) < 0 && calls.reads[3] == count);
}
static void arith_failure(u32 cmd, u32 len, u32 pos)
{
    struct counts before = calls;
    CHECK(raw_inner(cmd, len, pos, 32) < 0 && same(&before, &calls, sizeof(calls)));
}
static void arithmetic(void)
{
    CHECK(wbfs(3) == 1);
    offsets(0xffff8000, 0x8000);
    arith_failure(IOCTL_DI_READ_A8, 32, 0);
    offsets(0xffff7fff, 0x8000);
    arith_failure(IOCTL_DI_READ_A8, 32, 1);
    offsets(0, 0);
    arith_failure(IOCTL_DI_READ_D0, 0x00200000, 0);
    struct counts before = calls;
    CHECK(raw_inner(IOCTL_DI_READ_D0, 1, 0x00800000, 2048) < 0 && same(&before, &calls, sizeof(calls)));
    u32 length = 0x00200000, offset = 0;
    CHECK(!convertD0(&length, &offset));
    length = 0x001fffff;
    CHECK(convertD0(&length, &offset) && length == 0xfffff800 && offset == 0);
    read_result = -19;
    CHECK(raw_inner(IOCTL_DI_READ_D0, 1, 0x007fffff, 2048) == -19);
    CHECK(last_word == 0xfffffe00 && last_size == 2048);
    read_result = 0;
    offsets(8, 0);
    CHECK(!raw_inner(IOCTL_DI_READ_D0, 1, 2, 2048));
    CHECK(last_word == 1032 && last_size == 2048);
    check_bytes(3, 4128, 2048);
    offsets(0, 0);
    CHECK(!raw_inner(IOCTL_DI_UNENCREAD, 32, 0x3ffffffc, 32));
    check_bytes(3, 0xfffffff0ULL, 32);
}
static void signed_reads(void)
{
    CHECK(wbfs(3) == 1 && raw_status == 0 && !calls.outer);
    const int errors[] = { -65, 1, 78 };
    for (unsigned i = 0; i < 3; ++i) {
        read_result = errors[i];
        output[6] = WOD_MAGIC;
        CHECK(raw_inner(IOCTL_DI_READID, 0, 0, 32) == (i ? -101 : -65));
        CHECK(raw_status == errors[i] && output[6] == WOD_MAGIC && !readctrl[0]);
        CHECK(!calls.hash && !calls.outer && !calls.inner && !calls.physical && !calls.frag_read);
        CHECK(calls.reads[3] == i + 1 && !last_word && config.type == DISC_UNKNOWN);
    }
    read_result = 0;
    CHECK(!raw_inner(IOCTL_DI_READID, 0, 0, 32) && calls.hash == 1 && readctrl[0]);
}
static void read_extents(void)
{
    u32 header = IOCTL_DI_READID << 24;
    output[6] = WOD_MAGIC;
    output[7] = GC_MAGIC;
    CHECK(outer(IOCTL_DI_READID, &header, 4, output, 31) < 0);
    CHECK(DI_EmulateCmd(&header, output, 31) < 0);
    CHECK(!calls.outer && !calls.inner && !calls.physical && !calls.hash);
    CHECK(wbfs(3) == 1);
    CHECK(!raw_inner(IOCTL_DI_CRYPT_SET, 1, 0, 0));
    struct counts before = calls;
    output[6] = WOD_MAGIC;
    output[7] = GC_MAGIC;
    for (u32 size = 0; size < 32; ++size) {
        u32 in[] = { IOCTL_DI_READID << 24 };
        CHECK(outer(IOCTL_DI_READID, in, 4, output, size) < 0);
        CHECK(DI_EmulateCmd(in, output, size) < 0);
    }
    const u32 cmds[] = { IOCTL_DI_UNENCREAD, IOCTL_DI_READ_A8, IOCTL_DI_LOW_READ, IOCTL_DI_READ_D0 };
    for (u32 i = 0; i < 4; ++i) {
        u32 in[] = { cmds[i] << 24, cmds[i] == IOCTL_DI_READ_D0 ? 1 : 64, 0 };
        CHECK(outer(cmds[i], in, sizeof(in), output, 31) < 0);
        CHECK(DI_EmulateCmd(in, output, 31) < 0);
        CHECK(DI_EmulateCmd(in, NULL, 2048) < 0);
    }
    CHECK(same(&before, &calls, sizeof(calls)) && !readctrl[0] && config.type == DISC_UNKNOWN);
    CHECK(output[6] == WOD_MAGIC && output[7] == GC_MAGIC);
    CHECK(!raw_inner(IOCTL_DI_LOW_READ, 64, 2, 64));
    check_bytes(3, 8, 64);
}
static void custom(void)
{
    u32 in[] = { (u32)IOCTL_DI_CUSTOMCMD << 24, (u32)list };
    CHECK(!DI_EmulateCmd(in, output, 32) && calls.custom == 1);
    CHECK(outer(IOCTL_DI_CUSTOMCMD, in, sizeof(in), output, 32) == 1 && calls.custom == 2);
    CHECK(wbfs(3) == 1);
    for (deny_title = 0; deny_title < 2; ++deny_title) {
        denied_both(IOCTL_DI_CUSTOMCMD, 0);
        reject(0x55, in, sizeof(in), output, 32);
        in[0] = 0x55U << 24;
        reject(IOCTL_DI_CUSTOMCMD, in, sizeof(in), output, 32);
        in[0] = (u32)IOCTL_DI_CUSTOMCMD << 24;
    }
}
static void bound(void)
{
    reenter_open = 1;
    CHECK(wbfs(3) == 1 && raw_status == 0 && route == BOUND && devFd == 0);
    CHECK(!calls.outer && !calls.inner && calls.roots[3] == 1 && calls.opens[3] == 1);
    blocked_setters();
    reenter_read = 1;
    CHECK(!raw_inner(IOCTL_DI_UNENCREAD, 64, 1, 64));
    check_bytes(3, 4, 64);
    CHECK(last_fd == 0 && !calls.closes && calls.reads[3] == 1);
}

static void exact_saves(void)
{
    const int statuses[] = { -13, 0, 1, 11, 13, 12 };
    u32 cmd = (u32)IOCTL_DI_SAVE_CONFIG << 24;
    for (u32 i = 0; i < sizeof(statuses) / sizeof(*statuses); ++i) {
        enum route before = route;
        int count = writes;
        write_status = statuses[i];
        int expected = write_status < 0 ? write_status : write_status == 12 ? 0 : IPC_EINVAL;
        CHECK(DI_EmulateCmd(&cmd, NULL, 0) == expected);
        CHECK(outer(IOCTL_DI_SAVE_CONFIG, &cmd, 4, NULL, 0) == (expected ? expected : 1));
        CHECK(writes == count + 2 && route == before);
        if (blocked()) blocked_media();
        blocked_setters();
    }
    CHECK(same(&written, &dipCfgState, 12));
}
static void history(void)
{
    if (eq(scenario, "crypt-frag"))
        CHECK(!raw_inner(IOCTL_DI_CRYPT_SET, 1, 0, 0));
    if (eq(scenario, "wbfs-frag") || eq(scenario, "usb-only")) CHECK(wbfs(1) == 1);
    if (!eq(scenario, "sd-only") && !eq(scenario, "usb-only"))
        CHECK(frag(2, list, sizeof(list)) == 1 && output[0] == 0);
    if (eq(scenario, "frag-wbfs") || eq(scenario, "sd-only")) CHECK(wbfs(2) == 1);
    if (eq(scenario, "usb-only")) {
        write_status = 11;
        CHECK(!raw_inner(IOCTL_DI_SAVE_CONFIG, 0, 0, 0));
        write_status = 12;
    }
    CHECK(!raw_inner(IOCTL_DI_SAVE_CONFIG, 0, 0, 0));
    CHECK(sys3(4, 1, &written, 12) == 12);
    if (written.mode == MODE_FRAG) CHECK(sys3(4, 1, saved_list, sizeof(list)) == sizeof(list));
}
static void terminal(void)
{
    CHECK(route == REFUSED && devFd == -1);
    canonical();
    exact_saves();
    struct counts before = calls;
    /* Provider assumption: late work completes in its own scratch, even
       after an exact-zero close. The next open would reuse this number. */
    if (pending_work) {
        output[0] = 0x7722aabb;
        memset(late_scratch, 0x77, sizeof(late_scratch));
        pending_work = 0;
        CHECK(late_scratch[0] == 0x77 && output[0] == 0x7722aabb);
    }
    offered_fd = closed_fd < 0 ? 0 : closed_fd;
    root_result = open_result = close_result = 0;
    blocked_setters();
    blocked_media();
    controls();
    DI_EmulateInitDrive();
    CHECK(same(&before, &calls, sizeof(calls)) && writes >= 2 && route == REFUSED);
}
static void failure(void)
{
    if (eq(scenario, "old-close") || eq(scenario, "old-positive")) {
        CHECK(wbfs(1) == 1);
        CHECK(frag(1, list, sizeof(list)) == 1);
        close_result = eq(scenario, "old-close") ? -34 : 2;
        CHECK(wbfs(3) == (close_result < 0 ? -34 : -101) && closed_fd == 0 && calls.closes == 1 && !calls.roots[3]);
        CHECK(closeDisposition == close_result && frag_list == NULL);
    } else if (eq(scenario, "root")) {
        root_result = -9;
        CHECK(wbfs(3) == -9 && pending_work && !calls.opens[3] && !calls.closes);
    } else {
        if (eq(scenario, "failed-replacement")) {
            CHECK(frag(2, list, sizeof(list)) == 1);
            CHECK(wbfs(1) == 1);
        }
        unsigned closes = calls.closes, outer_calls = calls.outer, inner_calls = calls.inner;
        close_result = eq(scenario, "close-error") ? -23 : 0;
        open_result = eq(scenario, "open-one") ? 1 : eq(scenario, "open-positive") ? 76 : -13;
        CHECK(wbfs(3) == (open_result < 0 ? open_result : -101));
        CHECK(raw_status == open_result && closeDisposition == close_result && pending_work);
        CHECK(closed_fd == 0 && calls.closes == closes + 1 + eq(scenario, "failed-replacement"));
        CHECK(calls.outer == outer_calls && calls.inner == inner_calls && frag_list == NULL);
    }
    terminal();
}
int run(const char *name)
{
    scenario = name;
    CHECK(sys3(125, (int)foreign, (void *)sizeof(foreign), 0) == 0);
    if (eq(name, "prefix")) {
        u8 length;
        CHECK(sys3(3, 0, &length, 1) == 1 && length <= 12);
        header_bytes = length;
        disk.mode = MODE_WBFS;
        disk.device = 3;
    } else if (eq(name, "reload")) {
        CHECK(sys3(3, 0, &disk, sizeof(disk)) == sizeof(disk));
        header_bytes = 12;
        if (disk.mode == MODE_FRAG) {
            list_bytes = sys3(3, 0, saved_list, sizeof(saved_list));
            CHECK(list_bytes == sizeof(saved_list));
        }
    } else if (eq(name, "short-list") || eq(name, "restore-frag")) {
        header_bytes = 12;
        disk.mode = MODE_FRAG;
        disk.device = eq(name, "short-list") ? 3 : 2;
        disk.frag_size = sizeof(list);
        list_bytes = eq(name, "short-list") ? 4 : sizeof(list);
    } else if (eq(name, "mixed-local") || eq(name, "contradictory") || eq(name, "invalid") || eq(name, "zero") ||
               eq(name, "partial") || eq(name, "oversize") || eq(name, "virtual-prefix") ||
               eq(name, "restore-usb") || eq(name, "restore-error")) {
        header_bytes = eq(name, "partial") ? 7 : eq(name, "virtual-prefix") ? 8 : 12;
        disk.mode = eq(name, "contradictory") ? MODE_DVDROM : MODE_WBFS;
        disk.device = eq(name, "invalid") ? ~0U : eq(name, "zero") ? 0 :
                      eq(name, "restore-usb") || eq(name, "restore-error") ? 1 : 3;
        disk.frag_size = eq(name, "contradictory") ? 88 : 0;
        if (eq(name, "mixed-local")) { disk.mode = MODE_WBFS | MODE_FRAG; disk.device = 1; }
        if (eq(name, "oversize")) { disk.mode = MODE_FRAG; disk.frag_size = sizeof(FragList) + 1; }
        if (eq(name, "restore-error")) open_result = -8;
    }
    ffs_present = header_bytes >= 0;
    CHECK(wbfs(3) < 0 && !calls.roots[3]);
    DI_EmulateInitDrive();
    CHECK(calls.mounts == (u32)ffs_present && calls.enables == (u32)ffs_present);
    if (eq(name, "local")) local();
    else if (eq(name, "frag-replacement")) {
        CHECK(frag(1, list, sizeof(list)) == 1 && frag_list);
        unsigned closes = calls.frag_close;
        CHECK(wbfs(3) == 1 && !frag_list && calls.frag_close == closes + 1);
        blocked_setters();
        CHECK(!raw_inner(IOCTL_DI_UNENCREAD, 64, 2, 64));
        check_bytes(3, 8, 64);
        CHECK(!calls.frag_read);
    } else if (eq(name, "read-extents")) read_extents();
    else if (eq(name, "custom")) custom();
    else if (eq(name, "bound-saves")) { CHECK(wbfs(3) == 1); exact_saves(); }
    else if (eq(name, "wbfs-frag") || eq(name, "frag-wbfs") || eq(name, "crypt-frag") ||
             eq(name, "sd-only") || eq(name, "usb-only") || eq(name, "frag-only")) history();
    else if (eq(name, "geometry")) geometry();
    else if (eq(name, "arithmetic")) arithmetic();
    else if (eq(name, "forwarded-extent")) {
        u32 in = (u32)IOCTL_DI_READBCA << 24;
        CHECK(wbfs(3) == 1);
        memset(output, 0xa5, sizeof(output));
        const u32 mismatches[] = {32, 65};
        for (unsigned i = 0; i < 2; ++i) {
            callback_extent = mismatches[i];
            CHECK(outer(IOCTL_DI_READBCA, &in, sizeof(in), output, 64) < 0);
            CHECK(last_inner < 0 && !calls.reads[3]);
            for (unsigned j = 0; j < sizeof(output); ++j) CHECK(((u8 *)output)[j] == 0xa5);
        }
        callback_extent = 64;
        CHECK(outer(IOCTL_DI_READBCA, &in, sizeof(in), output, 64) == 1);
        CHECK(!last_inner && calls.reads[3] == 1);
        check_bytes(3, 0x40 * 4, 64);
    } else if (eq(name, "nested-reads")) {
        CHECK(wbfs(3) == 1);
        CHECK(!raw_inner(IOCTL_DI_READID, 0, 0, 32) && calls.hash == 1 && calls.reads[3] == 3);
        CHECK(!raw_inner(IOCTL_DI_LOW_READ, 32, 0, 32) && calls.inner == 1 && calls.reads[3] == 4);
        check_bytes(3, 48, 32);
        u32 in[] = { IOCTL_DI_LOW_READ << 24, 32, 0 };
        CHECK(outer(IOCTL_DI_LOW_READ, in, sizeof(in), output, 32) == 1);
        read_result = -19;
        CHECK(outer(IOCTL_DI_LOW_READ, in, sizeof(in), output, 32) == -19);
        CHECK(!active && continuing == -1 && !dispatchLock);
        blocked_setters();
        hash_result = -52;
        read_result = 0;
        in[0] = IOCTL_DI_READID << 24;
        u32 reads = calls.reads[3];
        CHECK(outer(IOCTL_DI_READID, in, sizeof(in), output, 32) == -52);
        CHECK(calls.reads[3] == reads + 2 && !active && continuing == -1 && !dispatchLock);
        forward_error = -6;
        CHECK(outer(IOCTL_DI_READID, in, sizeof(in), output, 32) == -6);
        CHECK(!active && continuing == -1 && !dispatchLock);
        blocked_setters();
    } else if (eq(name, "signed-read")) signed_reads();
    else if (eq(name, "bound") || eq(name, "fresh") || eq(name, "stall")) bound();
    else if (eq(name, "restore-usb") || (eq(name, "reload") && disk.mode == MODE_WBFS && disk.device < 3)) {
        CHECK(low_id_copies == 1 && calls.opens[disk.device] == 1 && load_status == 12);
        CHECK(!raw_inner(IOCTL_DI_READ_A8, 32, 2, 32));
        check_bytes(disk.device, 8, 32);
    } else if (eq(name, "restore-frag") || (eq(name, "reload") && disk.mode == MODE_FRAG)) {
        CHECK(load_status == 12 && !low_id_copies && calls.frag_init == 1);
        CHECK(!raw_inner(IOCTL_DI_READ_A8, 512, 0, 512) && output[0] == 0x53535353);
    } else if (eq(name, "partial") || (eq(name, "prefix") && header_bytes < 8)) {
        CHECK(load_status == -1 && route == LOCAL && !calls.roots[3]);
    } else if (header_bytes >= 0) {
        CHECK(!calls.roots[3] && !calls.roots[2] && !calls.frag_init);
        CHECK(calls.roots[1] == (u32)eq(name, "restore-error"));
        CHECK(low_id_copies == calls.roots[1]);
        if (eq(name, "short-list")) CHECK(load_status == -1 && disk_reads == 2);
        if (eq(name, "oversize") || eq(name, "virtual-prefix")) CHECK(load_status == -1 && disk_reads == 1);
        if (disk.device >= 1 && disk.device <= 2 && (disk.mode & MODE_FRAG) && disk.mode != MODE_FRAG) {
            CHECK(route == REFUSED_LOCAL && same(&disk, &dipCfgState, 12) && disk_reads == 1);
            CHECK(!calls.frag_init && !calls.physical && calls.mounts == 1 && calls.enables == 1);
            controls();
            exact_saves();
            CHECK(route == REFUSED_LOCAL && same(&disk, &written, 12));
            DI_EmulateInitDrive();
        } else terminal();
    } else if (eq(name, "old-close") || eq(name, "old-positive") || eq(name, "root") ||
               eq(name, "open-negative") || eq(name, "open-one") || eq(name, "open-positive") ||
               eq(name, "close-error") || eq(name, "failed-replacement")) failure();
    else CHECK(0);
    if (route == REFUSED || route == REFUSED_LOCAL) CHECK(sys3(4, 1, &written, sizeof(written)) == sizeof(written));
    return 0;
}

__asm__(".globl _start\n_start:\n push 8(%esp)\n call run\n mov %eax,%ebx\n mov $1,%eax\n int $0x80");
