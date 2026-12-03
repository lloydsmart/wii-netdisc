// SPDX-License-Identifier: GPL-3.0-only
/* Ordinary host fixture for the production SO wrappers, with no sockets. */
#include "nd_net.h"
#include "syscalls.h"
#include <assert.h>
#include <limits.h>
#include <stdlib.h>
#include <string.h>

enum { NCD = 40, KD = 41, SO = 42 };
enum call {
    OPEN_NCD,
    LINK,
    CLOSE_NCD,
    OPEN_SO,
    OPEN_KD,
    START_KD,
    CLOSE_KD,
    START_SO,
    HOST,
    SOCKET,
    CONNECT,
    SEND,
    RECV
};
static const enum call startup[] = {OPEN_NCD, LINK,     LINK,     CLOSE_NCD, OPEN_SO,
                                    OPEN_KD,  START_KD, START_KD, CLOSE_KD,  START_SO,
                                    HOST,     HOST,     SOCKET,   CONNECT};
static struct nbd_client client;
static const uint64_t deadline = UINT64_C(0x100000007);
static uint64_t ticks;
enum fault { HEALTHY, NCD_IPC, NCD_REPLY, KD_IPC, KD_REPLY };
static enum fault fault;
static unsigned calls, expire_on, samples, last_sample, invalidations;
static int result;
static uint32_t last_extent;

static uint64_t now(void *ctx)
{
    assert(ctx == &client);
    ++samples;
    return ticks;
}

static void step(enum call call)
{
    assert(ticks < deadline && samples > last_sample);
    last_sample = samples;
    if (calls < sizeof(startup) / sizeof(*startup))
        assert(call == startup[calls]);
    else
        assert(call == SEND || call == RECV);
    if (++calls == expire_on)
        ticks = deadline;
}

s32 os_open(const char *path, s32 mode)
{
    assert(!mode);
    if (!strcmp(path, "/dev/net/ncd/manage")) {
        step(OPEN_NCD);
        return NCD;
    }
    if (!strcmp(path, "/dev/net/ip/top")) {
        step(OPEN_SO);
        return SO;
    }
    assert(!strcmp(path, "/dev/net/kd/request"));
    step(OPEN_KD);
    return KD;
}

s32 os_close(s32 fd)
{
    assert(fd == NCD || fd == KD);
    step(fd == NCD ? CLOSE_NCD : CLOSE_KD);
    return 0;
}

s32 os_ioctl(s32 fd, s32 cmd, void *in, s32 ilen, void *out, s32 olen)
{
    if (fd == KD) {
        assert(cmd == 6 && !in && !ilen && out && olen == 32);
        step(START_KD);
        *(s32 *)out = startup[calls] == START_KD ? -29 : -15;
        if (fault == KD_REPLY)
            *(s32 *)out = -1;
        return fault == KD_IPC ? 1 : 0;
    }
    assert(fd == SO && !out && !olen);
    if (cmd == 31 || cmd == 16) {
        assert(!in && !ilen);
        step(cmd == 31 ? START_SO : HOST);
        return cmd == 16 && startup[calls] != HOST ? (s32)UINT32_C(0x80000001) : 0;
    }
    const u32 *words = in;
    if (cmd == 15) {
        assert(ilen == 12 && words[0] == 2 && words[1] == 1 && !words[2]);
        step(SOCKET);
    } else {
        assert(cmd == 4 && ilen == 36 && !words[0] && words[1] == 1 && words[2] == 0x08020440 &&
               words[3] == 0x7f000001);
        step(CONNECT);
    }
    return 0;
}

s32 os_ioctlv(s32 fd, s32 cmd, s32 ni, s32 no, ioctlv *v)
{
    if (fd == NCD) {
        assert(cmd == 7 && ni == 0 && no == 1 && v[0].len == 32);
        step(LINK);
        u32 *reply = v[0].data;
        reply[0] = fault == NCD_REPLY ? 1 : 0;
        reply[1] = startup[calls] == LINK ? 1 : 3;
        return fault == NCD_IPC ? 1 : 0;
    }
    assert(fd == SO);
    if (cmd == 12) {
        assert(ni == 1 && no == 2 && v[0].len == 8 && v[1].data == client.rx && v[1].len == 7 &&
               !v[2].data && !v[2].len);
        step(RECV);
    } else {
        assert(cmd == 13 && ni == 2 && !no && v[0].len == 7 && v[1].len == 40 &&
               !memcmp(v[0].data, "payload", 7));
        step(SEND);
    }
    return result;
}

void os_sync_after_write(void *p, u32 len) { assert(p && len); }

void os_sync_before_read(void *p, u32 len)
{
    if (p == client.rx) {
        ++invalidations;
        last_extent = len;
    }
}

int main(int argc, char **argv)
{
    assert(argc == 3);
    expire_on = (unsigned)atoi(argv[1]);
    fault = (enum fault)atoi(argv[2]);
    uint8_t rx[NBD_RX] __attribute__((aligned(32)));
    client.context = &client;
    client.now = now;
    client.rx = rx;
    ticks = deadline - 1;
    struct nd_profile profile = {
        .host_ipv4 = 0x80000001, .server_ipv4 = 0x7f000001, .server_port = 1088};
    int rc = nd_net_connect(&client, &profile, deadline);
    if (expire_on || fault != HEALTHY) {
        assert(rc < 0 && !client.send && !client.recv);
        if (expire_on)
            assert(calls == expire_on);
        else
            assert(calls == (fault == NCD_IPC || fault == NCD_REPLY ? 2U : 7U));
        return 0;
    }
    assert(rc == 0 && calls == sizeof(startup) / sizeof(*startup));
    const uint8_t *payload = (const uint8_t *)"payload";
    const int results[] = {-1, 0, 1, 7, 8, INT_MAX};
    for (unsigned i = 0; i < sizeof(results) / sizeof(*results); ++i) {
        result = results[i];
        int valid = result > 0 && result <= 7;
        assert(client.send(&client, payload, 7, deadline) == (valid ? result : -1));
        invalidations = 0;
        assert(client.recv(&client, rx, 7, deadline) == (valid ? result : -1));
        assert(invalidations == (valid ? 2U : 1U) && last_extent == (valid ? (u32)result : NBD_RX));
    }
    result = 3;
    expire_on = calls + 1;
    invalidations = 0;
    assert(client.recv(&client, rx, 7, deadline) == -1);
    assert(invalidations == 1 && last_extent == NBD_RX);
    ticks = deadline - 1;
    expire_on = calls + 1;
    assert(client.send(&client, payload, 7, deadline) == -1);
    assert(client.send(&client, payload, 7, deadline) == -1);
    assert(client.recv(&client, rx, 7, deadline) == -1);
    assert(calls == expire_on && invalidations == 1);
    return 0;
}
