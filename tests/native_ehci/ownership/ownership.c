/* SPDX-License-Identifier: GPL-3.0-only */
/* Ordinary Linux source-level checks. The synthetic OS owns the queues,
 * failure injection and two virtual mappings of one physical page store. */
#define _GNU_SOURCE
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "nd_ios.c"

enum { REGION = 0x10000, BUFFER = 0x4000, PUBLIC_QUEUE = 4096 };
static uint8_t *cpu, *alias;
static uint8_t ram[REGION];
static unsigned watched[REGION / 32];
static unsigned invalidations[REGION / 32];
static ipcmessage *ambiguous, *held;
static unsigned held_replies, ambiguous_replies, ordinary_replies;
static int held_result, lose_held_reply;
static uint32_t next_completion;
static u32 raw_counter = 1, armed_us;
static u32 (*worker_entry)(void *);
static void *worker_arg;
static u32 queued_job;
static int completion_flushed, private_error, wake_error, wake_attempts, public_wake;

#ifdef ND_EHCI_FIXTURE
/* Treat the relocated host image as its own backing, as in the PPC fixture.
 * This allows independent checks on the real private provider and arena. */
int nd_fixture_backing(uintptr_t first, uint32_t bytes, uintptr_t *backing)
{
    extern char __executable_start[], _end[];
    if (first < (uintptr_t)__executable_start || first >= (uintptr_t)_end ||
        bytes > (uintptr_t)_end - first)
        return 0;
    *backing = first;
    return 1;
}
#endif

static void watch(unsigned offset, size_t n)
{
    assert(!(offset & 31) && !(n & 31));
    for (; n; offset += 32, n -= 32)
        watched[offset / 32] = 1;
}

static void transfer_lines(void *p, u32 n, int clean)
{
    uintptr_t address = (uintptr_t)p;
    if (address >= (uintptr_t)alias && address < (uintptr_t)alias + REGION)
        address -= (uintptr_t)alias - (uintptr_t)cpu;
    if (address < (uintptr_t)cpu || address >= (uintptr_t)cpu + REGION)
        return; /* Private model memory is singly owned. */
    unsigned offset = address - (uintptr_t)cpu;
    assert(!(offset & 31) && n && !(n & 31) && n <= REGION - offset);
    for (; n; offset += 32, n -= 32) {
        if (!watched[offset / 32])
            continue;
        if (clean)
            memcpy(ram + offset, cpu + offset, 32);
        else {
            ++invalidations[offset / 32];
            memcpy(cpu + offset, ram + offset, 32);
        }
    }
}

void os_sync_after_write(void *p, u32 n)
{
    if (p == &done && n == sizeof(done))
        completion_flushed = 1;
    transfer_lines(p, n, 1);
}
void os_sync_before_read(void *p, u32 n) { transfer_lines(p, n, 0); }

s32 os_message_queue_ack(void *m, s32 result)
{
    if (m == held) {
        ++held_replies;
        held_result = result;
        if (lose_held_reply)
            return -1;
    } else if (m == ambiguous) {
        ++ambiguous_replies;
        return -1;
    } else {
        ++ordinary_replies;
    }
    return 0;
}

s32 os_timer_now(s32 unused)
{
    (void)unused;
    return (s32)raw_counter;
}
s32 os_message_queue_receive(s32 queue, void *out, s32 flags)
{
    if (queue == jobs && queued_job) {
        assert(!flags);
        *(u32 *)out = queued_job;
        queued_job = 0;
        return 0;
    }
    if (queue == replies && next_completion) {
        *(u32 *)out = next_completion;
        next_completion = 0;
        return 0;
    }
    return RX_EMPTY;
}
s32 os_message_queue_send(s32 queue, u32 word, s32 flags)
{
    assert(queue >= 0 && word && flags == 1);
    if (queue == jobs) {
        queued_job = word;
    } else if (queue == replies) {
        assert(completion_flushed && !next_completion && done.sequence == word);
        if (private_error)
            return private_error;
        next_completion = word;
    } else if (queue == PUBLIC_QUEUE) {
        assert(word == (u32)(uintptr_t)&wake_word && next_completion == work.sequence);
        ++wake_attempts;
        if (wake_error)
            return wake_error;
        public_wake = 1;
    }
    return 0;
}
s32 os_message_queue_create(u32 *buffer, u32 count)
{
    static int next = 1;
    assert(buffer && count == 1);
    return next++;
}
s32 os_create_timer(s32 a, s32 b, s32 c, s32 d)
{
    static int next = 10;
    (void)a;
    (void)b;
    (void)c;
    (void)d;
    return next++;
}
s32 os_restart_timer(s32 timer, u32 us, s32 repeat)
{
    assert(timer >= 0 && us && !repeat);
    armed_us = us;
    return 0;
}
s32 os_stop_timer(s32 timer)
{
    assert(timer >= 0);
    return 0;
}
s32 os_get_thread_id(void) { return 1; }
s32 os_thread_get_priority(s32 id)
{
    assert(id == 1);
    return 20;
}
s32 os_thread_create(u32 (*entry)(void *), void *arg, void *top, u32 bytes, s32 prio, s32 flags)
{
    assert(entry && top && bytes == 8192 && prio == 19 && !flags);
    worker_entry = entry;
    worker_arg = arg;
    return 1;
}
s32 os_thread_continue(s32 id)
{
    assert(id == 1);
    return 0;
}
int nd_net_connect(struct nbd_client *c, const struct nd_profile *p, uint64_t end)
{
    (void)c;
    (void)p;
    (void)end;
    abort(); /* Worker is deliberately held at its OS boundary. */
}

static void initialize(void)
{
    memset(&provider, 0, sizeof(provider));
    memset(cpu, 0, REGION);
    memset(ram, 0, sizeof(ram));
    memset(watched, 0, sizeof(watched));
    memset(invalidations, 0, sizeof(invalidations));
    held_replies = ambiguous_replies = ordinary_replies = 0;
    ambiguous = held = NULL;
    lose_held_reply = 0;
    next_completion = 0;
    queued_job = 0;
    completion_flushed = private_error = wake_error = wake_attempts = public_wake = 0;
    raw_counter = 1;
    assert(nd_ios_init(PUBLIC_QUEUE) == 0);
    provider.control = nd_ios_open();
    provider.bound = nd_ios_open();
    provider.state = ND_BOUND;
    saved_profile.value.read_us = 1000;
}

static ipcmessage *message(unsigned off, unsigned cmd, unsigned ins, unsigned outs, unsigned table)
{
    ipcmessage *m = (void *)(cpu + off);
    m->command = IOS_IOCTLV;
    m->fd = cmd == ND_WFS_READ ? provider.bound : provider.control;
    m->ioctlv.command = cmd;
    m->ioctlv.num_in = ins;
    m->ioctlv.num_io = outs;
    m->ioctlv.vector = (void *)(cpu + table);
    return m;
}

static int dispatch(ipcmessage *m)
{
    assert(!nd_ios_message(m));
    nd_ioctlv call;
    nd_decode_ioctlv(&call, m);
    return nd_ios_dispatch(m, m->fd, &call);
}

static void begin_read(void)
{
    /* The table begins at byte 24 and therefore crosses cache lines. */
    unsigned table = 0xa18, scalar = 0xc04;
    held = message(0x300, ND_WFS_READ, 2, 1, table);
    ioctlv vectors[] = {{cpu + scalar, 4}, {cpu + 0xc40, 4}, {cpu + BUFFER + 3, 36}};
    watch(0xa00, 96);
    watch(0xc00, 32);
    watch(BUFFER, 64);
    memset(cpu + 0xa00, 0x71, 96);
    memset(cpu + 0xc00, 0x35, 32);
    memset(cpu + BUFFER, 0x51, 64);
    /* Producer owns complete lines. Its dirty neighbouring bytes reach RAM.
     * An independent producer update changes only the described payload in
     * RAM. Reader's CPU cache now contains stale descriptors/scalar/data. */
    os_sync_after_write(cpu + 0xa00, 96);
    os_sync_after_write(cpu + 0xc00, 32);
    os_sync_after_write(cpu + BUFFER, 64);
    memcpy(ram + table, vectors, sizeof(vectors));
    uint32_t offset = 8, length = 36;
    memcpy(ram + scalar, &offset, 4);
    memcpy(cpu + 0xc40, &length, 4);
    memset(ram + BUFFER + 3, 0x81, 36);
    assert(dispatch(held) == 0 && provider.active && held_replies == 0);
    assert(work.offset == 32 && work.length == 36);
    assert(invalidations[0xa00 / 32] && invalidations[0xa20 / 32] && invalidations[0xc00 / 32]);
    assert(cpu[table - 1] == 0x71 && cpu[scalar - 1] == 0x35);
}

static ipcmessage *status(void)
{
    ipcmessage *m = message(0x400, ND_STATUS, 0, 1, 0x1000);
    *m->ioctlv.vector = (ioctlv){cpu + 0x1903, 4};
    watch(0x1900, 32);
    memset(cpu + 0x1900, 0x91, 32);
    os_sync_after_write(cpu + 0x1900, 32);
    return m;
}

static void complete_read(void)
{
    memset(nd_ehci_window(), 0xab, work.length);
    done.sequence = work.sequence;
    done.root = work.root;
    done.status = 0;
    next_completion = work.sequence;
    nd_ios_tick();
}

static int32_t send_read(void *ctx, const uint8_t *p, uint32_t n, uint64_t deadline)
{
    assert(ctx == &client && n == 28 && p[15] == 1 && deadline == work.budget);
    return n;
}

static int32_t receive_read(void *ctx, uint8_t *p, uint32_t n, uint64_t deadline)
{
    const uint8_t reply[16] = {0x67, 0x44, 0x66, 0x98, [15] = 1};
    assert(ctx == &client && deadline == work.budget);
    if (n == sizeof(reply))
        memcpy(p, reply, n);
    else {
        assert(n == 36);
        memset(p, 0xab, n);
    }
    return n;
}

static void check_notification(int private_rc, int public_rc)
{
    initialize();
    begin_read();
    client = (struct nbd_client){.state = NBD_TRANSMISSION,
                                 .size = DVD5_SIZE,
                                 .minimum = 1,
                                 .maximum = 4096,
                                 .send = send_read,
                                 .recv = receive_read};
    private_error = private_rc;
    wake_error = public_rc;
    /* Drain any deliverable work before giving the real worker its job.
     * In the successful case only its public send can resume dispatch. */
    nd_ios_tick();
    assert(!next_completion && !public_wake && !held_replies);
    raw_counter = work.start + work.budget / 2;
    worker_entry(worker_arg);
    assert(completion_flushed && !held_replies && done.status == 0);
    assert(wake_attempts == !private_rc && public_wake == (!private_rc && !public_rc));
    assert(next_completion == (private_rc ? 0 : work.sequence));
    if (public_wake) {
        assert(nd_ios_message(&wake_word));
    } else if (public_rc == -8) {
        /* A saturated queue already contains deferred public work. */
        assert(!nd_ios_message(status()));
    } else {
        /* No completion wake arrived. The independent expiry wakes dispatch. */
        raw_counter = work.start + work.budget;
        assert(nd_ios_message(&expiry_word));
    }
    nd_ios_tick();
    int success = !private_rc && (!public_rc || public_rc == -8);
    assert(held_replies == 1 && (held_result == 0) == success);
    assert(ram[BUFFER + 3] == (success ? 0xab : 0x81));
    nd_ios_tick();
    assert(held_replies == 1);
}

static int generic(ipcmessage *m, void *output)
{
    assert(!nd_ios_message(m));
    m->ioctlv.vector[0] = (ioctlv){cpu + 0x1800, 4};
    m->ioctlv.vector[1] = (ioctlv){cpu + 0x1840, 4};
    m->ioctlv.vector[2] = (ioctlv){output, 4};
    nd_ioctlv call;
    nd_decode_ioctlv(&call, m);
    int ok = nd_list(&call, 2, 1);
    if (ok) {
        nd_cache_vectors(call.vector, 0, 3, 0);
        memset(output, 0xee, 4);
        nd_cache_vectors(call.vector, 2, 3, 1);
    }
    assert(nd_ios_ack(m, ok ? 0 : -1) == 0);
    return ok;
}

static int available(const void *p, u32 size)
{
    struct lines span;
    return caller_lines(p, size, &span);
}

static void check_usb_fault(int ambiguous_read_reply)
{
    initialize();
    begin_read();
    lose_held_reply = ambiguous_read_reply;
    ipcmessage *usb = message(0x500, 1, 2, 1, 0x1500);
    ioctlv *v = usb->ioctlv.vector;
    v[0] = (ioctlv){cpu + 0x1800, 1};
    v[1] = (ioctlv){cpu + 0x1840, 2};
    v[2] = (ioctlv){cpu + BUFFER + 64, 128};
    nd_ioctlv call;
    nd_decode_ioctlv(&call, usb);
    assert(!nd_ios_message(usb) && nd_transfer_list(&call, 3, 1));
    nd_ios_usb_fault();
    assert(provider.state == ND_FAILED && provider.halted && !provider.active);
    assert(!available(usb, sizeof(*usb)) && !available(v, 3 * sizeof(*v)));
    assert(!available(alias + BUFFER + 64, 1) && !available(alias + BUFFER + 191, 1));
    assert(held_replies == 1 && held_result < 0 && !ordinary_replies);
    assert(available(alias + BUFFER, 64) == !ambiguous_read_reply);
    assert(nd_ios_ack(usb, -1) < 0 && nd_ios_ack(usb, 0) < 0);
    assert(nd_ios_message(status()));
    complete_read();
    assert(held_replies == 1 && !ordinary_replies && ram[BUFFER + 3] == 0x81);
}

static void check_ambiguity(int also_lose_read)
{
    initialize();
    lose_held_reply = also_lose_read;
    begin_read();
    ipcmessage *other = message(0x500, 0, 2, 1, 0x1400);
    assert(!generic(other, alias + BUFFER + 40)); /* Same physical boundary line. */
    ambiguous = status();
    assert(dispatch(ambiguous) == 0);
    assert(ambiguous_replies == 1 && held_replies == 1 && held_result < 0 && !provider.active);
    assert(provider.state == ND_FAILED && nd_ios_message(ambiguous));
    assert(available(alias + BUFFER, 1) == !also_lose_read);
    assert(nd_ios_message((void *)(alias + 0x400)));
    assert(!generic(other, alias + 0x1903) && !generic(other, cpu + 0x191c));
    assert(generic(other, cpu + 0x1a03));
    assert(ram[0x1902] == 0x91 && ram[0x1907] == 0x91);
    complete_read();
    assert(held_replies == 1 && ambiguous_replies == 1);
    for (unsigned i = 0; i < 64; ++i)
        assert(ram[BUFFER + i] == (i >= 3 && i < 39 ? 0x81 : 0x51));
    /* Fill the final independent slot without losing the first identity. */
    ipcmessage *second = message(0x600, ND_STATUS, 0, 1, 0x1500);
    *second->ioctlv.vector = (ioctlv){cpu + 0x1b00, 4};
    ambiguous = second;
    assert(dispatch(second) == 0 && ambiguous_replies == 2);
    assert(nd_ios_message(other) && provider.halted && !available(alias + 0x1903, 4) &&
           !available(alias + 0x1b00, 4));
}

static void check_handoff(void)
{
    initialize();
    begin_read();
    assert(!available(alias + BUFFER, 1));
    complete_read();
    assert(held_replies == 1 && held_result == 0 && available(alias + BUFFER, 1));
    for (unsigned i = 0; i < 64; ++i)
        assert(ram[BUFFER + i] == (i >= 3 && i < 39 ? 0xab : 0x51));
    assert(!available((void *)(UINTPTR_MAX - 31), 1));
    assert(!available((void *)(UINTPTR_MAX - 7), 16));
    assert(!available((void *)0xc1000040, 32));
    assert(!available((void *)0x017ffffc, 8));
    assert(!available((void *)0x93780004, 1));
    ipcmessage *hook = message(0x600, 0, 0, 0, 0);
    for (unsigned i = 0; i < 6; ++i) {
        assert(!nd_ios_message(hook));
        nd_ios_ignore_hook();
    }
    ipcmessage *opened = (void *)(cpu + 0x800);
    /* Intra-ARM kernel IPC has the opposite owner from a PPC/DMA producer.
     * Its just-written envelope and bounded path are current in the CPU view.
     * Invalidating either would replace fresh stores with stale backing. */
    watch(0x800, (sizeof(*opened) + 31) & ~31u);
    watch(0x1c00, 64);
    opened->command = IOS_OPEN;
    opened->open.device = (char *)cpu + 0x1c1d;
    strcpy(opened->open.device, "/dev/usb2");
    assert(!nd_ios_message(opened) && opened->command == IOS_OPEN &&
           nd_ios_open_path(opened->open.device));
    assert(!strcmp(opened->open.device, "/dev/usb2") && !invalidations[0x800 / 32] &&
           !invalidations[0x1c00 / 32] && !invalidations[0x1c20 / 32]);
    ambiguous = opened;
    assert(nd_ios_ack(opened, provider.control) != 0);
    assert(!available(alias + 0x1c00, 1) && !available(alias + 0x1c3f, 1));
    ipcmessage *next = (void *)(cpu + 0x900);
    next->command = IOS_OPEN;
    next->open.device = (char *)alias + 0x1c1d;
    assert(!nd_ios_message(next) && !nd_ios_open_path(next->open.device) &&
           nd_ios_ack(next, -1) == 0);
}

static void check_vectors(void)
{
    initialize();
    /* Use an unaligned IPC and an aligned descriptor list in the next page.
     * Poison the packed fields after copying them so stale rereads cannot
     * silently pass. The original pointer remains the only reply identity. */
    ipcmessage *m = message(0x301, ND_STATUS, 0, 1, 0x1000);
    nd_ioctlv call;
    u32 fd = m->fd;
    m->ioctlv.vector[0] = (ioctlv){cpu + 0x2001, 4};
    assert(!nd_ios_message(m));
    nd_decode_ioctlv(&call, m);
    m->fd = m->ioctlv.command = m->ioctlv.num_io = UINT32_MAX;
    m->ioctlv.vector = NULL;
    assert(nd_ios_dispatch((ipcmessage *)((char *)m + 1), fd, &call) < 0 && ordinary_replies == 0);
    assert(!nd_ios_dispatch(m, fd, &call) && ordinary_replies == 1);
    assert(!nd_list(&call, 0, 1)); /* Reply has retired the admission slot. */
    u32 state;
    memcpy(&state, cpu + 0x2001, sizeof(state));
    assert(state == ND_BOUND);

    m = message(0x500, 0, 2, 2, 0x1000);
    nd_decode_ioctlv(&call, m);
    ioctlv *v = call.vector;
    v[0] = (ioctlv){cpu + 0x2000, 1};
    v[1] = (ioctlv){alias + 0x201f, 1};
    v[2] = (ioctlv){cpu + 0x2020, 1};
    v[3] = (ioctlv){alias + 0x2040, 1};
    assert(!nd_ios_message(m) && nd_list(&call, 2, 2));
    assert(provider.current->count == 6 && !nd_ios_ack(m, 0));

    v[3] = (ioctlv){alias + 0x203f, 34}; /* Hits output 2's final line. */
    ambiguous = m;
    assert(!nd_ios_message(m) && !nd_list(&call, 2, 2));
    assert(nd_ios_ack(m, -1) && ambiguous_replies == 1);
    assert(!available(cpu + 0x2060, 1) && available(cpu + 0x2080, 1));
    m = message(0x600, 0, 1, 0, 0x1800);
    nd_decode_ioctlv(&call, m);
    call.vector[0] = (ioctlv){alias + 0x181f, 1}; /* Same line as its table. */
    assert(!nd_ios_message(m) && !nd_list(&call, 1, 0) && !nd_ios_ack(m, -1));
    call.vector[0] = (ioctlv){alias + 0x61f, 1}; /* Same line as the IPC. */
    assert(!nd_ios_message(m) && !nd_list(&call, 1, 0) && !nd_ios_ack(m, -1));
    call.vector[0] = (ioctlv){(void *)UINTPTR_MAX, 0};
    assert(!nd_ios_message(m) && nd_list(&call, 1, 0) && provider.current->count == 2 &&
           !nd_ios_ack(m, 0));
    call.vector = (ioctlv *)(cpu + 0x1801);
    assert(!nd_ios_message(m) && !nd_list(&call, 1, 0) && !nd_ios_ack(m, -1));
    /* Match the declared shape before looking at even a single table byte. */
    call.vector = (void *)UINTPTR_MAX;
    call.num_io = UINT32_MAX;
    assert(!nd_ios_message(m) && !nd_transfer_list(&call, 7, 1) && provider.current->count == 1 &&
           !nd_ios_ack(m, -1));
#ifdef ND_EHCI_FIXTURE
    assert(!available(&provider, 1) && !available(&work, 1) && !available(&done, 1));
    assert(!available(&client, 1) && !available(&saved_profile, 1));
    assert(!available(nd_ehci_window() - 1, 1) && !available(nd_ehci_rx(), 1));
    assert(available(watched, sizeof(watched))); /* Relocated fixture backing is recognized. */
#endif
}

static u32 model_elapsed(unsigned phase, u32 us)
{
    return (u32)(((uint64_t)phase + us) * 243 / 128 - (uint64_t)phase * 243 / 128);
}

static void check_duration(u32 duration)
{
    u32 budget = tick_budget(duration);
    assert(budget == (uint64_t)duration * 243 / 128);
    provider.start = UINT32_MAX - 16; /* Exercise unsigned counter subtraction across wrap. */
    provider.budget = budget;
    for (unsigned phase = 0; phase < 128; ++phase) {
        const u32 delays[] = {0, 1, duration / 2, duration - 1, duration, duration + 1};
        for (unsigned i = 0; i < sizeof(delays) / sizeof(delays[0]); ++i) {
            u32 delay = delays[i], elapsed = model_elapsed(phase, delay);
            raw_counter = provider.start + elapsed;
            assert(expired() == (elapsed >= budget));
            if (delay >= duration)
                assert(expired());
            if (delay + 2 <= duration)
                assert(!expired());
            armed_us = 0;
            int rc = arm_deadline(12, provider.start, budget, duration);
            if (!elapsed) {
                assert(!rc && armed_us == duration);
                continue;
            }
            uint64_t charge = ((uint64_t)(elapsed + 1) * 128 + 242) / 243;
            if (elapsed >= budget || charge >= duration) {
                assert(rc < 0 && !armed_us);
            } else {
                assert(!rc && armed_us == duration - charge && armed_us + delay <= duration);
            }
        }
    }
}

static void check_quantization(void)
{
    for (u32 n = 1; n <= 128; ++n) {
        check_duration(n);
        check_duration(999 + n);
    }
    check_duration(30000000);
    check_duration(MAX_US - 1);
    check_duration(MAX_US);
    /* Equal counter difference, two distinct valid wall-clock outcomes.
     * A raw-counter-only expiry rule must refuse the earlier one as well. */
    assert(tick_budget(1005) == 1907);
    assert(model_elapsed(10, 1004) == 1907 && model_elapsed(0, 1005) == 1907);
}

static void map_shared_ram(void)
{
    int fd = memfd_create("nd-ownership", 0);
    assert(fd >= 0 && ftruncate(fd, REGION) == 0);
    cpu = mmap((void *)0x01000000, REGION, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_FIXED_NOREPLACE,
               fd, 0);
    alias = mmap((void *)0x81000000, REGION, PROT_READ | PROT_WRITE,
                 MAP_SHARED | MAP_FIXED_NOREPLACE, fd, 0);
    assert(cpu == (void *)0x01000000 && alias == (void *)0x81000000 && !close(fd));
    cpu[0] = 0x17;
    assert(alias[0] == 0x17);
}

#ifdef ND_PUBLIC_DMA
#include "dma.h"
#endif

#ifdef ND_CONTROLLER_LOAN
/* Called by the controller translation unit, which uses the public d2x ABI.
 * Keep its host-side register types separate from this synthetic IOS ABI. */
static ipcmessage *usb_loan;

void fixture_usb_submit(void *buffer, u32 bytes, unsigned operands)
{
    if (!cpu) {
        map_shared_ram();
        initialize();
        begin_read();
    }
    usb_loan = message(0x500, 1, operands ? operands - 1 : 0, !!operands, 0x1500);
    assert(!nd_ios_message(usb_loan));
    if (!operands) {
        usb_loan->command = IOS_OPEN;
        usb_loan->open.device = strcpy((char *)cpu + 0x1800, "/dev/usb2");
        assert(nd_ios_open_path(usb_loan->open.device));
        return;
    }
    ioctlv *v = usb_loan->ioctlv.vector;
    for (unsigned i = 0; i < operands - 1; ++i)
        v[i] = (ioctlv){cpu + 0x1800 + 32 * i, 1};
    v[operands - 1] = (ioctlv){buffer, bytes};
    nd_ioctlv call;
    nd_decode_ioctlv(&call, usb_loan);
    assert(nd_transfer_list(&call, operands, 1));
}

void fixture_usb_reply(int result)
{
    assert(provider.active && !held_replies && !nd_ios_ack(usb_loan, result));
}

void fixture_usb_parked(void)
{
    assert(provider.halted && provider.state == ND_FAILED && !provider.current);
    assert(held_replies == 1 && held_result < 0 && !ordinary_replies);
    assert(!available(usb_loan, sizeof(*usb_loan)) && nd_ios_ack(usb_loan, -1) < 0);
    if (usb_loan->command == IOS_IOCTLV) {
        ioctlv *v = usb_loan->ioctlv.vector + usb_loan->ioctlv.num_in;
        assert(!available(v->data, v->len));
    }
    assert(nd_ios_message(status()));
    complete_read();
    assert(held_replies == 1 && ram[BUFFER + 3] == 0x81);
}
#endif

int main(int argc, char **argv)
{
    assert(argc == 2);
    if (!strcmp(argv[1], "timers")) {
        check_quantization();
        return 0;
    }
    map_shared_ram();
    if (!strcmp(argv[1], "usb-fault")) {
        check_usb_fault(0);
        check_usb_fault(1);
        return 0;
    }
#ifdef ND_PUBLIC_DMA
    if (!strcmp(argv[1], "dma")) {
        check_dma();
        return 0;
    }
#endif
    if (!strcmp(argv[1], "vectors")) {
        check_vectors();
        return 0;
    }
    int notifications = !strcmp(argv[1], "notifications");
    assert(notifications || !strcmp(argv[1], "ownership"));
    if (notifications) {
        check_notification(0, 0);
        check_notification(0, -8);
        check_notification(0, -4);
        check_notification(-8, 0);
        return 0;
    }
    check_ambiguity(0);
    check_ambiguity(1);
    check_handoff();
    return 0;
}
