// SPDX-License-Identifier: GPL-3.0-only
/* One PowerPC Linux process per IOS lifetime. The ABI comes from the pinned
 * cios-lib headers, including resource-manager versus public fd identity.
 * The independent host supervisor bounds stuck guest syscalls and dispatch. */
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "ios_mock.h"
#include "nd_net.h"
#include "syscalls.h"
#include "module.h"

extern int fixture_socket(void), fixture_connect(int, unsigned);
extern int fixture_send(int, const void *, unsigned), fixture_recv(int, void *, unsigned);
extern void fixture_disconnect(int);

#define REQUIRE(x)                                                                                 \
    do {                                                                                           \
        if (!(x)) {                                                                                \
            fprintf(stderr, "IOS mock %d: %s\n", __LINE__, #x);                                    \
            abort();                                                                               \
        }                                                                                          \
    } while (0)

enum { QUEUES = 32, TIMERS = 32, LOANS = 1024, FDS = 64, NCD = 81, KD = 82, SO = 83 };
#define LINE __attribute__((aligned(32)))
enum gate { FREE, AT_LINK, AT_RECEIVE, AT_VERIFY, AT_READ_RESULT, AT_COMPLETION };
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t changed = PTHREAD_COND_INITIALIZER;
static struct {
    u32 *words;
    unsigned cap, head, used;
} queues[QUEUES];
static struct {
    uint64_t due;
    unsigned repeat, queue;
    u32 word;
    int active;
} timers[TIMERS];
static struct loan {
    ipcmessage message LINE;
    unsigned ack_count, ack_wakes, ack_drops;
    int result, ack_return;
    uint64_t ack_us;
} loans[LOANS] LINE;
static unsigned nqueues, ntimers, nloans, dispatch_queue, configured_port;
static int registered, entered, public_fd[FDS];
static unsigned timer_events, periodic_wakes, expiry_wakes, stale_wakes;
static unsigned notice_wakes, worker_receives;
static uint8_t public_worker_slot[32];
static struct loan *observed_loan;
static _Thread_local int observe_clock;
static u32 admission_counter, decision_counter;
static uint64_t admission_sample, decision_sample;
static uint64_t idle_at, notice_at, notice_dequeued;
static unsigned idle_enqueues;
static int public_waiting, watchdog = -1, public_expiry = -1, rearmed;
static struct {
    uint64_t due, queued, restart, dequeued;
    unsigned queue;
    u32 word;
} old_alarm;
static int span_bulk, inside_bulk, dispatcher_in_bulk;
static uint32_t tick_bias;
static uintptr_t stack_bottom, stack_top;
static uint64_t ready_at, delivered_at, verified_at, cleaned_at, bulk_enter, bulk_leave;
static int recording, wire_sample_received;
static uint8_t cache_cpu[128] LINE, cache_ram[128];
static uint8_t status_area[576] LINE;
static uint8_t *const output = cache_cpu + 35;
static const unsigned output_len = 32;
static ioctlv *crossing_table;
static unsigned table_acquired;

static uint64_t start_us, frozen_us;
static int frozen;
static pthread_t worker_tid;
static u32 (*worker_entry)(void *);
static void *worker_arg;
static _Thread_local int worker_thread;
static enum gate hold;
static int held, ambiguous_next, last_status, completion_seen;
static u32 completion_queue, completion_id;
static int net_fd = -1;
static int probe_seen;
static const char *trial;
static unsigned kd_calls, so_starts;
static int kd_ipc, kd_reply;
static uint8_t staged_header[32];
static unsigned stage_serial, public_drops, publish_flushes;
static uint64_t publish_cutoff;
static uint8_t publish_expected[32];
static uint8_t readid_stage[32], readid_wire[32];
static int witnessed_readid;

static uint64_t monotonic_us(void)
{
    struct timespec t;
    REQUIRE(clock_gettime(CLOCK_MONOTONIC, &t) == 0);
    return (uint64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}

/* Requires lock. Freezing is explicit and restricted to schedule trials. */
static uint64_t time_us(void) { return frozen ? frozen_us : monotonic_us() - start_us; }

static void notify(void) { REQUIRE(pthread_cond_broadcast(&changed) == 0); }

static void gate(enum gate point)
{
    while (hold == point) {
        held = 1;
        notify();
        pthread_cond_wait(&changed, &lock);
    }
}

static int put(unsigned id, u32 word)
{
    if (id >= nqueues || !queues[id].cap || queues[id].used == queues[id].cap)
        return -8;
    unsigned index = (queues[id].head + queues[id].used++) % queues[id].cap;
    queues[id].words[index] = word;
    if (registered && id == dispatch_queue) {
        REQUIRE(index < sizeof(public_worker_slot));
        public_worker_slot[index] = worker_thread;
        if (idle_at && !observed_loan->ack_count)
            ++idle_enqueues;
    }
    notify();
    return 0;
}

static void fire_due(unsigned i, uint64_t t)
{
    if (!timers[i].active || timers[i].due > t)
        return;
    if (put(timers[i].queue, timers[i].word) != 0 && timers[i].queue == dispatch_queue)
        ++public_drops;
    if (timers[i].repeat)
        timers[i].due += (1 + (t - timers[i].due) / timers[i].repeat) * timers[i].repeat;
    else
        timers[i].active = 0;
}

static void pump(void)
{
    for (unsigned i = 0; i < ntimers; ++i)
        fire_due(i, time_us());
}

static void *timer_thread(void *unused)
{
    (void)unused;
    const struct timespec interval = {.tv_nsec = 250000};
    for (;;) {
        nanosleep(&interval, NULL);
        pthread_mutex_lock(&lock);
        if (!frozen)
            pump();
        pthread_mutex_unlock(&lock);
    }
    return NULL;
}

void mock_start(const char *scenario, unsigned port)
{
    REQUIRE(scenario && port && port <= 65535);
    REQUIRE(sizeof(void *) == 4 && sizeof(u32) == 4 && sizeof(ipcmessage) == 32);
    configured_port = port;
    trial = scenario;
    for (unsigned i = 0; i < FDS; ++i)
        public_fd[i] = -1;
    pthread_attr_t attr;
    void *base;
    size_t bytes;
    REQUIRE(!pthread_getattr_np(pthread_self(), &attr));
    REQUIRE(!pthread_attr_getstack(&attr, &base, &bytes));
    stack_bottom = (uintptr_t)base;
    stack_top = stack_bottom + bytes - 1;
    REQUIRE(!pthread_attr_destroy(&attr));
    start_us = monotonic_us();
    pthread_t timer;
    REQUIRE(!pthread_create(&timer, NULL, timer_thread, NULL));
    REQUIRE(!pthread_detach(timer));
}

/* Only the formal Linux fixture has relocated image and stack storage. */
int nd_fixture_backing(uintptr_t first, uint32_t bytes, uintptr_t *backing)
{
    extern char __executable_start[], _end[];
    if (!bytes || bytes - 1 > UINTPTR_MAX - first)
        return 0;
    uintptr_t last = first + bytes - 1;
    if ((first >= stack_bottom && last <= stack_top) ||
        (first >= (uintptr_t)__executable_start && last < (uintptr_t)_end)) {
        *backing = first;
        return 1;
    }
    return 0;
}

void mock_bulk_boundary(void)
{
    pthread_mutex_lock(&lock);
    if (span_bulk) {
        inside_bulk = 1;
        dispatcher_in_bulk = observe_clock;
        bulk_enter = time_us();
        notify();
        while (span_bulk)
            pthread_cond_wait(&changed, &lock);
        bulk_leave = time_us();
        notify();
    }
    pthread_mutex_unlock(&lock);
}

void mock_wait_dispatch(void)
{
    pthread_mutex_lock(&lock);
    while (!entered)
        pthread_cond_wait(&changed, &lock);
    pthread_mutex_unlock(&lock);
}

s32 os_message_queue_create(void *words, u32 n)
{
    pthread_mutex_lock(&lock);
    REQUIRE(nqueues < QUEUES && words && n);
    unsigned id = nqueues++;
    queues[id].words = words;
    queues[id].cap = n;
    pthread_mutex_unlock(&lock);
    return id;
}

s32 os_message_queue_destroy(s32 id)
{
    pthread_mutex_lock(&lock);
    REQUIRE((unsigned)id < nqueues);
    queues[id].cap = 0;
    notify();
    pthread_mutex_unlock(&lock);
    return 0;
}

s32 os_message_queue_receive(s32 id, u32 *word, u32 flags)
{
    pthread_mutex_lock(&lock);
    REQUIRE((unsigned)id < nqueues && word);
    if (worker_thread && !flags) {
        ++worker_receives;
        notify();
    }
    if (registered && (unsigned)id == dispatch_queue && !entered) {
        puts("DISPATCH");
        fflush(stdout);
        entered = 1;
        notify();
    }
    while (!queues[id].used && !flags && queues[id].cap) {
        if (registered && (unsigned)id == dispatch_queue) {
            public_waiting = 1;
            notify();
        }
        pthread_cond_wait(&changed, &lock);
    }
    if (registered && (unsigned)id == dispatch_queue)
        public_waiting = 0;
    int status = -7;
    if (queues[id].cap && queues[id].used) {
        unsigned slot = queues[id].head;
        *word = queues[id].words[slot];
        queues[id].head = (queues[id].head + 1) % queues[id].cap;
        --queues[id].used;
        if (registered && (unsigned)id == dispatch_queue) {
            if (observed_loan && *word == (u32)(uintptr_t)&observed_loan->message)
                observe_clock = 1;
            if (public_worker_slot[slot]) {
                ++notice_wakes;
                if (idle_at && !observed_loan->ack_count)
                    notice_dequeued = time_us();
            } else if (!*word)
                ++timer_events;
            else if (public_expiry >= 0 && *word == timers[public_expiry].word) {
                ++expiry_wakes;
                if (rearmed == 1) {
                    ++stale_wakes;
                    old_alarm.dequeued = time_us();
                    rearmed = 2;
                }
            } else {
                for (unsigned i = 0; i < ntimers; ++i)
                    if (timers[i].queue == (unsigned)id && timers[i].repeat &&
                        timers[i].word == *word)
                        ++periodic_wakes;
            }
        }
        notify();
        status = 0;
    }
    pthread_mutex_unlock(&lock);
    return status;
}

s32 os_message_queue_send(s32 id, u32 word, s32 flags)
{
    pthread_mutex_lock(&lock);
    REQUIRE((unsigned)id < nqueues);
    int completion = worker_thread && queues[id].cap == 1;
    if (completion) {
        completion_queue = id;
        completion_id = word;
        if (recording)
            ready_at = time_us();
        gate(AT_COMPLETION);
    }
    while (!flags && queues[id].used == queues[id].cap)
        pthread_cond_wait(&changed, &lock);
    int result = put(id, word);
    if (!result && completion) {
        if (recording)
            delivered_at = time_us();
        ++completion_seen;
    }
    if (!result && worker_thread && (unsigned)id == dispatch_queue && flags == 1 && idle_at &&
        delivered_at && !observed_loan->ack_count)
        notice_at = time_us();
    pthread_mutex_unlock(&lock);
    return result;
}

s32 os_device_register(const char *name, s32 q)
{
    pthread_mutex_lock(&lock);
    REQUIRE(name && (unsigned)q < nqueues);
    if (!strcmp(name, "/dev/usb2")) {
        registered = 1;
        dispatch_queue = q;
    }
    pthread_mutex_unlock(&lock);
    return 0;
}

s32 os_create_timer(s32 us, s32 repeat, s32 q, s32 word)
{
    pthread_mutex_lock(&lock);
    REQUIRE(ntimers < TIMERS && (unsigned)q < nqueues && us >= 0 && repeat >= 0);
    unsigned id = ntimers++;
    if (registered && (unsigned)q == dispatch_queue && repeat && !word)
        watchdog = id;
    if (registered && (unsigned)q == dispatch_queue && !us && !repeat && word)
        public_expiry = id;
    timers[id].queue = q;
    timers[id].word = word;
    timers[id].repeat = repeat;
    timers[id].due = time_us() + us;
    timers[id].active = us > 0;
    pthread_mutex_unlock(&lock);
    return id;
}

s32 os_restart_timer(s32 id, s32 us, s32 repeat)
{
    pthread_mutex_lock(&lock);
    REQUIRE((unsigned)id < ntimers && us >= 0 && repeat >= 0);
    /* A restart of an armed timer can return zero without changing its
     * alarm. Model the pinned public kernel analogue's stricter behavior. */
    if (id == public_expiry && recording && !strcmp(trial, "read-rearm")) {
        REQUIRE(old_alarm.queued && old_alarm.queued <= time_us());
        unsigned q = timers[id].queue;
        unsigned matches = 0;
        for (unsigned i = 0; i < queues[q].used; ++i)
            matches += queues[q].words[(queues[q].head + i) % queues[q].cap] == old_alarm.word;
        REQUIRE(matches == 1);
        old_alarm.restart = time_us();
        rearmed = 1;
    }
    if (!timers[id].active) {
        timers[id].active = us > 0;
        timers[id].due = time_us() + us;
        timers[id].repeat = repeat;
    }
    pthread_mutex_unlock(&lock);
    return 0;
}

s32 os_stop_timer(s32 id)
{
    pthread_mutex_lock(&lock);
    REQUIRE((unsigned)id < ntimers);
    if (id == public_expiry && timers[id].active && !recording && !strcmp(trial, "read-rearm")) {
        /* Model a public alarm from the earlier successful PREPARE escaping
         * cancellation. Retain the actual armed generation's deadline and
         * destination. The two private deadline timers cancel normally. */
        old_alarm.due = timers[id].due;
        old_alarm.queue = timers[id].queue;
        old_alarm.word = timers[id].word;
    }
    timers[id].active = 0;
    timers[id].repeat = 0;
    pthread_mutex_unlock(&lock);
    return 0;
}
s32 os_destroy_timer(s32 id) { return os_stop_timer(id); }

s32 os_timer_now(s32 id)
{
    REQUIRE(id == 0);
    pthread_mutex_lock(&lock);
    uint64_t now = time_us();
    u32 ticks = tick_bias + (u32)(now * 243 / 128);
    /* Only the dispatch thread that took the selected IPC observes these
     * actual syscall results, up to that same IPC's acknowledgement. */
    if (observe_clock && !observed_loan->ack_count) {
        if (!admission_sample) {
            admission_sample = now;
            admission_counter = ticks;
        }
        decision_sample = now;
        decision_counter = ticks;
    }
    pthread_mutex_unlock(&lock);
    return (s32)ticks;
}

static void *thread_main(void *unused)
{
    (void)unused;
    worker_thread = 1;
    worker_entry(worker_arg);
    return NULL;
}

s32 os_thread_create(u32 (*entry)(void *), void *arg, void *stack, u32 size, u32 pri, s32 start)
{
    REQUIRE(entry && stack == nd_ehci_stack() + 8192 && size == 8192 && pri == 0x47 && !start);
    worker_arg = arg;
    worker_entry = entry;
    return 6;
}

s32 os_thread_continue(s32 id)
{
    REQUIRE(id == 6);
    return pthread_create(&worker_tid, NULL, thread_main, NULL) ? -1 : 0;
}

s32 os_thread_get_priority(s32 id)
{
    REQUIRE(id == 5);
    return 0x48;
}
s32 os_get_thread_id(void) { return worker_thread ? 6 : 5; }

/* Model both views of the unaligned caller loan. Other mock addresses
 * are coherent. A maintenance request touches every intersecting line.
 * Never silently turn invalid fixture pointers into valid host pointers. */
static void cache_lines(void *p, s32 size, int clean)
{
    if (!recording || size <= 0)
        return;
    uintptr_t addr = (uintptr_t)p, base = (uintptr_t)cache_cpu;
    uint64_t low = addr & ~UINT32_C(31), high = ((uint64_t)addr + size + 31) & ~UINT64_C(31);
    if (!clean && crossing_table && low <= (uintptr_t)crossing_table &&
        high >= (uintptr_t)crossing_table + 3 * sizeof(ioctlv))
        ++table_acquired;
    for (unsigned off = 0; off < sizeof(cache_cpu); off += 32) {
        if (base + off < low || base + off >= high)
            continue;
        if (clean)
            memcpy(cache_ram + off, cache_cpu + off, 32);
        else
            memcpy(cache_cpu + off, cache_ram + off, 32);
    }
    if (clean && low <= (uintptr_t)output && high >= (uintptr_t)output + output_len) {
        ++publish_flushes;
        if (!memcmp(cache_ram + 35, publish_expected, output_len)) {
            cleaned_at = time_us();
            if (publish_cutoff) {
                frozen_us = publish_cutoff;
                pump();
            }
        }
    }
}

void __os_sync_before_read(void *p, s32 size)
{
    pthread_mutex_lock(&lock);
    cache_lines(p, size, 0);
    pthread_mutex_unlock(&lock);
}

void __os_sync_after_write(void *p, s32 size)
{
    pthread_mutex_lock(&lock);
    cache_lines(p, size, 1);
    if (worker_thread && p == nd_ehci_window() && size == 32) {
        gate(AT_READ_RESULT);
        memcpy(staged_header, p, 32);
        ++stage_serial;
    } else if (worker_thread && p != nd_ehci_window() && size >= 12) {
        memcpy(&last_status, (uint8_t *)p + 8, 4);
    }
    pthread_mutex_unlock(&lock);
}

extern int __real_memcmp(const void *, const void *, size_t);
int __wrap_memcmp(const void *a, const void *b, size_t n)
{
    if (worker_thread && n == 32 && a == nd_ehci_window() && !strcmp(trial, "prepare-late")) {
        pthread_mutex_lock(&lock);
        if (wire_sample_received) {
            gate(AT_VERIFY);
            int result = __real_memcmp(a, b, n);
            REQUIRE(!result);
            verified_at = time_us();
            pthread_mutex_unlock(&lock);
            return result;
        }
        pthread_mutex_unlock(&lock);
    }
    return __real_memcmp(a, b, n);
}

/* The stock header declares the acknowledgement void. Model the kernel's
 * r3 result to match the production status-returning declaration. */
s32 fixture_ack(void *p, s32 result) __asm__("os_message_queue_ack");
s32 fixture_ack(void *p, s32 result)
{
    pthread_mutex_lock(&lock);
    struct loan *l = p; /* message is the first member. */
    REQUIRE((uintptr_t)p >= (uintptr_t)loans && (uintptr_t)p < (uintptr_t)(loans + nloans) &&
            ((uintptr_t)p - (uintptr_t)loans) % sizeof(*l) == 0);
    REQUIRE(++l->ack_count == 1);
    l->result = result;
    l->ack_us = time_us();
    l->ack_wakes = periodic_wakes + expiry_wakes + notice_wakes;
    l->ack_drops = public_drops;
    int ambiguous = ambiguous_next && l->message.command == IOS_IOCTLV &&
                    (u32)ambiguous_next == l->message.ioctlv.command;
    if (ambiguous)
        ambiguous_next = 0;
    int ack_return = ambiguous ? -1 : 0;
    l->ack_return = ack_return;
    notify();
    pthread_mutex_unlock(&lock);
    return ack_return;
}

static struct loan *submit_locked(const ipcmessage *m)
{
    REQUIRE(entered && nloans < LOANS);
    struct loan *l = &loans[nloans++];
    l->message = *m;
    REQUIRE(!put(dispatch_queue, (u32)(uintptr_t)&l->message));
    return l;
}

static struct loan *submit(const ipcmessage *m)
{
    pthread_mutex_lock(&lock);
    struct loan *l = submit_locked(m);
    pthread_mutex_unlock(&lock);
    return l;
}

static int wait_ack(struct loan *l)
{
    pthread_mutex_lock(&lock);
    while (!l->ack_count)
        pthread_cond_wait(&changed, &lock);
    int result = l->result;
    pthread_mutex_unlock(&lock);
    return result;
}

/* Deliberately overlap the actual kernel-side envelope, after allocation
 * but while the queue lock still prevents dispatcher access. */
void check_sd_envelope(int fd, ioctlv *v)
{
    void *saved = v[2].data;
    for (unsigned table = 0; table < 2; ++table) {
        ipcmessage m = {.command = IOS_IOCTLV, .fd = public_fd[fd]};
        m.ioctlv.command = 2;
        m.ioctlv.num_in = 2;
        m.ioctlv.num_io = 1;
        m.ioctlv.vector = v;
        pthread_mutex_lock(&lock);
        struct loan *l = submit_locked(&m);
        if (table)
            l->message.ioctlv.vector = (ioctlv *)&l->message;
        else
            v[2].data = &l->message;
        pthread_mutex_unlock(&lock);
        REQUIRE(wait_ack(l) < 0);
        v[2].data = saved;
    }
}

s32 os_open(const char *path, s32 mode)
{
    if (!strcmp(path, "/dev/net/ncd/manage"))
        return NCD;
    if (!strcmp(path, "/dev/net/kd/request"))
        return KD;
    if (!strcmp(path, "/dev/net/ip/top"))
        return SO;
    int fd;
    for (fd = 4; fd < FDS && public_fd[fd] != -1; ++fd)
        ;
    REQUIRE(fd < FDS);
    ipcmessage m = {.command = IOS_OPEN};
    m.open.device = (char *)path;
    m.open.mode = mode;
    m.open.resultfd = fd;
    int id = wait_ack(submit(&m));
    if (id < 0)
        return id;
    public_fd[fd] = id;
    return fd;
}

s32 os_close(s32 fd)
{
    if (fd == NCD || fd == KD)
        return 0;
    if ((unsigned)fd >= FDS || public_fd[fd] < 0)
        return -1;
    ipcmessage m = {.command = IOS_CLOSE, .fd = public_fd[fd]};
    int result = wait_ack(submit(&m));
    if (!result)
        public_fd[fd] = -1;
    return result;
}

/* Observe both directions of the real socket at the SO service boundary.
 * The observer never supplies reply bytes. Its framing is independent of
 * production parser state, and it retains just the current fixed header. */
static struct {
    uint8_t tx[28], rx[20], wire[32];
    unsigned tx_seen, tx_skip, tx_go, rx_seen, rx_goal, rx_skip, phase, reads, wire_bytes;
    uint32_t reply_type, read_length;
    uint64_t read_offset;
    int unknown;
} wire;

static uint64_t field(const uint8_t *p, unsigned n)
{
    uint64_t value = 0;
    while (n--)
        value = value * 256 + *p++;
    return value;
}

static void observe_tx(const uint8_t *p, unsigned n)
{
    while (n--) {
        uint8_t b = *p++;
        if (wire.tx_skip) {
            --wire.tx_skip;
            continue;
        }
        wire.tx[wire.tx_seen++] = b;
        if (!wire.tx_go && wire.tx_seen == 20) {
            REQUIRE(!memcmp(wire.tx + 4, "IHAVEOPT", 8) && field(wire.tx + 12, 4) == 7);
            wire.tx_skip = field(wire.tx + 16, 4);
            wire.tx_seen = 0;
            wire.tx_go = 1;
        } else if (wire.tx_go && wire.tx_seen == 28) {
            REQUIRE(wire.phase == 2 && field(wire.tx, 4) == 0x25609513 && !field(wire.tx + 4, 4));
            wire.read_offset = field(wire.tx + 16, 8);
            wire.read_length = field(wire.tx + 24, 4);
            REQUIRE(wire.read_length && !wire.rx_skip);
            if (!wire.read_offset)
                wire.wire_bytes = 0;
            ++wire.reads;
            wire.tx_seen = 0;
        }
    }
}

static void observe_rx(const uint8_t *p, unsigned n)
{
    while (n--) {
        uint8_t b = *p++;
        if (wire.rx_skip) {
            if (wire.phase == 2 && !wire.read_offset && wire.wire_bytes < 32)
                wire.wire[wire.wire_bytes++] = b;
            if (!--wire.rx_skip && wire.phase == 1 && wire.reply_type == 0x80000006)
                wire.unknown = 1;
            continue;
        }
        wire.rx[wire.rx_seen++] = b;
        if (wire.rx_seen != wire.rx_goal)
            continue;
        if (!wire.phase) {
            REQUIRE(!memcmp(wire.rx, "NBDMAGICIHAVEOPT", 16));
            wire.phase = 1;
            wire.rx_goal = 20;
        } else if (wire.phase == 1) {
            REQUIRE(field(wire.rx, 8) == UINT64_C(0x0003e889045565a9) &&
                    field(wire.rx + 8, 4) == 7);
            wire.reply_type = field(wire.rx + 12, 4);
            wire.rx_skip = field(wire.rx + 16, 4);
            if (wire.reply_type == 1 && !wire.rx_skip) {
                wire.phase = 2;
                wire.rx_goal = 16;
            }
            if (wire.reply_type == 0x80000006 && !wire.rx_skip)
                wire.unknown = 1;
        } else {
            REQUIRE(field(wire.rx, 4) == 0x67446698);
            if (!field(wire.rx + 4, 4))
                wire.rx_skip = wire.read_length;
        }
        wire.rx_seen = 0;
    }
}

s32 os_ioctl(s32 fd, s32 cmd, void *in, s32 ilen, void *out, s32 olen)
{
    const u32 *p = in;
    if (fd == KD && cmd == 6 && !ilen && olen == 32) {
        memset(out, 0, olen);
        pthread_mutex_lock(&lock);
        ++kd_calls;
        kd_ipc = !strcmp(trial, "kd-ipc-error") ? -1 : 0;
        kd_reply = !strcmp(trial, "kd-service-error") ? -1 : 0;
        memcpy(out, &kd_reply, 4);
        pthread_mutex_unlock(&lock);
        return kd_ipc;
    }
    if (fd != SO)
        return -1;
    if (cmd == 31 && !ilen && !olen) {
        pthread_mutex_lock(&lock);
        ++so_starts;
        pthread_mutex_unlock(&lock);
        return 0;
    }
    if (cmd == 16 && !ilen && !olen)
        return 0x7f000001;
    if (cmd == 15 && ilen == 12 && !olen && p[0] == 2 && p[1] == 1 && !p[2]) {
        pthread_mutex_lock(&lock);
        REQUIRE(net_fd == -1);
        net_fd = fixture_socket();
        wire.rx_goal = 18;
        pthread_mutex_unlock(&lock);
        return net_fd >= 0 ? 1 : -1;
    }
    if (cmd == 4 && ilen == 36 && !olen && p[0] == 1 && p[1] == 1 &&
        p[2] == (0x08020000U | configured_port) && p[3] == 0x7f000001)
        return fixture_connect(net_fd, configured_port);
    return -1;
}

s32 os_ioctlv(s32 fd, s32 cmd, s32 ins, s32 outs, ioctlv *v)
{
    if (fd == NCD && cmd == 7 && !ins && outs == 1 && v[0].len == 32) {
        pthread_mutex_lock(&lock);
        gate(AT_LINK);
        pthread_mutex_unlock(&lock);
        u32 *result = v[0].data;
        result[0] = 0;
        result[1] = 3;
        return 0;
    }
    if (fd == SO && cmd == 13 && ins == 2 && !outs && v[1].len == 40) {
        REQUIRE(((u32 *)v[1].data)[0] == 1 && !((uintptr_t)v[0].data & 31));
        int count = fixture_send(net_fd, v[0].data, v[0].len);
        if (count > 0) {
            pthread_mutex_lock(&lock);
            observe_tx(v[0].data, count);
            pthread_mutex_unlock(&lock);
        }
        return count;
    }
    if (fd == SO && cmd == 12 && ins == 1 && outs == 2 && v[0].len == 8) {
        REQUIRE(((u32 *)v[0].data)[0] == 1 && v[1].data == nd_ehci_rx() && v[1].len &&
                v[1].len <= NBD_RX && !v[2].len);
        pthread_mutex_lock(&lock);
        gate(AT_RECEIVE);
        pthread_mutex_unlock(&lock);
        int count = fixture_recv(net_fd, v[1].data, v[1].len);
        if (count > 0) {
            pthread_mutex_lock(&lock);
            observe_rx(v[1].data, count);
            if (wire.reads == 2 && wire.phase == 2 && !wire.rx_skip && wire.read_offset)
                wire_sample_received = 1;
            pthread_mutex_unlock(&lock);
        }
        return count;
    }
    if ((unsigned)fd >= FDS || public_fd[fd] < 0)
        return -1;
    int read = (unsigned)cmd == ND_WFS_READ && ins == 2 && outs == 1 && v && v[0].data &&
               v[0].len == 4 && v[1].data && v[1].len == 4;
    u32 offset = 0, length = 0;
    if (read) {
        memcpy(&offset, v[0].data, sizeof(offset));
        memcpy(&length, v[1].data, sizeof(length));
    }
    int layer = read && offset == 0x47000000 && length == 2048 && v[2].len == length;
    int header = read && offset == 0 && length == 32 && v[2].len == length;
    unsigned before = mock_reads();
    pthread_mutex_lock(&lock);
    unsigned serial = stage_serial;
    pthread_mutex_unlock(&lock);
    ipcmessage m = {.command = IOS_IOCTLV, .fd = public_fd[fd]};
    m.ioctlv.command = cmd;
    m.ioctlv.num_in = ins;
    m.ioctlv.num_io = outs;
    m.ioctlv.vector = v;
    int result = wait_ack(submit(&m));
    if (layer && result < 0 && mock_reads() == before)
        ++probe_seen;
    if (header && !result) {
        pthread_mutex_lock(&lock);
        REQUIRE(wire.reads > before && wire.wire_bytes == 32 && stage_serial == serial + 1);
        memcpy(readid_stage, staged_header, 32);
        memcpy(readid_wire, wire.wire, 32);
        witnessed_readid = 1;
        pthread_mutex_unlock(&lock);
    }
    return result;
}

int mock_probe(void) { return probe_seen == 1; }

unsigned mock_reads(void)
{
    pthread_mutex_lock(&lock);
    unsigned reads = wire.reads;
    pthread_mutex_unlock(&lock);
    return reads;
}

int mock_unknown_export(void)
{
    pthread_mutex_lock(&lock);
    int seen = wire.unknown && !wire.reads;
    pthread_mutex_unlock(&lock);
    return seen;
}

int mock_kd_refusal(void)
{
    pthread_mutex_lock(&lock);
    int fault = (!strcmp(trial, "kd-ipc-error") && kd_ipc < 0 && kd_reply == 0) ||
                (!strcmp(trial, "kd-service-error") && kd_reply < 0 && kd_ipc == 0);
    int refused = fault && kd_calls == 1 && !so_starts && net_fd == -1 && !wire.reads;
    pthread_mutex_unlock(&lock);
    return refused;
}

int mock_header(uint8_t staged[32], uint8_t raw[32])
{
    pthread_mutex_lock(&lock);
    int seen = witnessed_readid;
    if (seen) {
        memcpy(staged, readid_stage, 32);
        memcpy(raw, readid_wire, 32);
    }
    pthread_mutex_unlock(&lock);
    return seen;
}

void mock_break_transport(void)
{
    pthread_mutex_lock(&lock);
    REQUIRE(net_fd >= 0);
    fixture_disconnect(net_fd);
    pthread_mutex_unlock(&lock);
}

/* Drive the registered ten-second stock watchdog to its real due time.
 * Other overdue timers stay pending until the next scheduled timer service. */
static void generic_progress(int root)
{
    pthread_mutex_lock(&lock);
    unsigned previous = timer_events;
    frozen_us = timers[watchdog].due;
    fire_due(watchdog, frozen_us);
    pthread_mutex_unlock(&lock);
    check_retained_io(root);
    pthread_mutex_lock(&lock);
    REQUIRE(held && previous + 1 == timer_events);
    pthread_mutex_unlock(&lock);
    puts("HELD_PROGRESS control bulk sd watchdog");
}

static void wait_idle(void)
{
    pthread_mutex_lock(&lock);
    while (queues[dispatch_queue].used || !public_waiting)
        pthread_cond_wait(&changed, &lock);
    pthread_mutex_unlock(&lock);
}

static void generic_alias_refusal(int fd, void *alias)
{
    uint8_t max LINE = 1, selector LINE = 0, count LINE = 0;
    ioctlv v[] LINE = {{&max, 1}, {&selector, 1}, {&count, 1}, {alias, 8}};
    REQUIRE(os_ioctlv(fd, USB_IOCTL_GETDEVLIST, 2, 2, v) < 0 && !count);
}

static unsigned state_of(int fd)
{
    u32 state LINE = UINT32_MAX;
    ioctlv v LINE = {&state, 4};
    REQUIRE(os_ioctlv(fd, ND_STATUS, 0, 1, &v) == 0);
    return state;
}

static void release_worker(unsigned previous)
{
    hold = FREE;
    notify();
    while ((unsigned)completion_seen == previous)
        pthread_cond_wait(&changed, &lock);
}

static void advance(uint64_t now)
{
    REQUIRE(now >= frozen_us);
    frozen_us = now;
    pump();
}

static void check_output(int committed, const uint8_t *header)
{
    for (unsigned i = 0; i < sizeof(cache_ram); ++i) {
        uint8_t byte = i == 33 || i == 69 ? 0x39 : 0xb7;
        if (committed && i >= 35 && i < 35 + output_len)
            byte = header[i - 35];
        REQUIRE(cache_ram[i] == byte);
    }
}

static struct loan *ambiguous_status(int root, struct loan *read)
{
    static ioctlv v LINE;
    memset(status_area, 0x91, sizeof(status_area));
    v = (ioctlv){status_area + 4, 4};
    ipcmessage request = {.command = IOS_IOCTLV, .fd = public_fd[root]};
    request.ioctlv.command = ND_STATUS;
    request.ioctlv.num_io = 1;
    request.ioctlv.vector = &v;
    pthread_mutex_lock(&lock);
    ambiguous_next = ND_STATUS;
    pthread_mutex_unlock(&lock);
    struct loan *status = submit(&request);
    REQUIRE(wait_ack(status) == 0 && wait_ack(read) < 0);
    uint8_t expected[sizeof(status_area)];
    memcpy(expected, status_area, sizeof(expected));
    u32 value;
    memcpy(&value, expected + 4, 4);
    REQUIRE(value == ND_BOUND);
    pthread_mutex_lock(&lock);
    REQUIRE(!put(dispatch_queue, (u32)(uintptr_t)&status->message));
    pthread_mutex_unlock(&lock);
    /* Distinct virtual spellings of the same supported MEM2 line. Linux
     * never needs to dereference the second spelling: its use must refuse. */
    uintptr_t p = (uintptr_t)(status_area + 16);
    REQUIRE(p >= 0x10000000u && p + 512 <= 0x14000000u);
    generic_alias_refusal(root, status_area + 16);
    generic_alias_refusal(root, (void *)(p | 0x80000000u));
    check_sd_alias(status_area + 16);
    check_sd_alias((void *)(p | 0x80000000u));
    generic_alias_refusal(root, &v);
    check_retained_io(root);
    REQUIRE(state_of(root) == ND_FAILED && !memcmp(expected, status_area, sizeof(expected)));
    return status;
}

int mock_race(const char *scenario, int controlfd, const struct nd_profile *profile, int boundfd)
{
    int prep = !strncmp(scenario, "prepare-", 8);
    int stuck = !strcmp(scenario, "prepare-stuck"), late = !strcmp(scenario, "prepare-late");
    int delayed = !strcmp(scenario, "prepare-delayed"), wrap = !strcmp(scenario, "prepare-wrap");
    int closed = !strcmp(scenario, "read-close"), timeout = !strcmp(scenario, "read-timeout");
    int duplicate = !strcmp(scenario, "read-duplicate"), ambiguous = !strcmp(scenario, "read-ack");
    int independent = !strcmp(scenario, "read-status-ack"), rearm = !strcmp(scenario, "read-rearm");
    int before = !strcmp(scenario, "read-before"), at = !strcmp(scenario, "read-at");
    int idle = !strcmp(scenario, "read-idle");
    int after = !strcmp(scenario, "read-after"), saturate = !strcmp(scenario, "read-saturated");
    int span = !strcmp(scenario, "read-controller-span"),
        rollback = !strcmp(scenario, "read-publish-expiry");
    int timed =
        stuck || late || delayed || wrap || timeout || at || after || saturate || span || rollback;
    REQUIRE((prep || boundfd >= 4) && controlfd >= 4);
    u32 word LINE = 0, length LINE = output_len;
    /* Deliberately cross a line with three genuine ioctlv objects. */
    struct {
        uint8_t prefix[24];
        ioctlv v[3];
        uint8_t padding[16];
    } descriptors LINE;
    ioctlv *vec = descriptors.v;
    vec[0] = (ioctlv){&word, 4};
    vec[1] = (ioctlv){&length, 4};
    vec[2] = (ioctlv){output, length};
    ioctlv prepare LINE = {(void *)profile, sizeof(*profile)};
    ipcmessage m = {.command = IOS_IOCTLV, .fd = public_fd[prep ? controlfd : boundfd]};
    m.ioctlv.command = prep ? ND_PREPARE : ND_WFS_READ;
    m.ioctlv.num_in = prep ? 1 : 2;
    m.ioctlv.num_io = prep ? 0 : 1;
    m.ioctlv.vector = prep ? &prepare : vec;
    pthread_mutex_lock(&lock);
    REQUIRE(watchdog >= 0 && timers[watchdog].active);
    frozen_us = timers[watchdog].due - 1;
    frozen = 1;
    if (rearm && old_alarm.due + 128 > frozen_us) {
        frozen_us = old_alarm.due + 128;
        fire_due(watchdog, frozen_us);
        frozen_us = timers[watchdog].due - 1;
    }
    recording = 1;
    unsigned limit = prep ? profile->prepare_us : profile->read_us;
    uint64_t duration_ticks = (uint64_t)limit * 243 / 128;
    uint64_t admitted = frozen_us, start_ticks = admitted * 243 / 128;
    uint64_t deadline = admitted + limit;
    if (wrap)
        tick_bias = UINT32_MAX - (u32)(duration_ticks / 2) - (u32)start_ticks;
    unsigned completed = completion_seen;
    crossing_table = prep ? NULL : vec;
    memcpy(publish_expected, profile->header, 32);
    /* The caller publishes dirty guards and destination together. Its clean
     * backing differs from the stale EHCI view. Only acquire-before-store
     * can retain these boundary bytes on a successful partial-line write. */
    memset(cache_ram, 0xb7, sizeof(cache_ram));
    cache_ram[33] = cache_ram[69] = 0x39;
    memset(cache_cpu, 0x4e, sizeof(cache_cpu));
    hold = stuck || wrap                   ? AT_LINK
           : late                          ? AT_VERIFY
           : timeout                       ? AT_RECEIVE
           : idle || before || at || after ? AT_READ_RESULT
                                           : AT_COMPLETION;
    struct loan *l = submit_locked(&m);
    observed_loan = l;
    if (rearm) {
        REQUIRE(old_alarm.due && old_alarm.due <= frozen_us && old_alarm.queue == dispatch_queue);
        REQUIRE(!put(old_alarm.queue, old_alarm.word));
        old_alarm.queued = frozen_us;
    }
    while (!held)
        pthread_cond_wait(&changed, &lock);
    pthread_mutex_unlock(&lock);
    generic_progress(controlfd);
    if (!prep) {
        uintptr_t p = (uintptr_t)(output - 3);
        REQUIRE(p >= 0x10000000u && p + 512 <= 0x14000000u);
        generic_alias_refusal(controlfd, output - 3);
        generic_alias_refusal(controlfd, (void *)(p | 0x80000000u));
        check_sd_alias(output - 3);
        check_sd_alias((void *)(p | 0x80000000u));
        generic_alias_refusal(controlfd, (void *)(uintptr_t)0xffffffe4u);
        check_sd_alias((void *)(uintptr_t)0xffffff00u);
        ioctlv bad LINE = {(void *)(uintptr_t)0xfffffffcu, 4};
        REQUIRE(os_ioctlv(controlfd, ND_STATUS, 0, 1, &bad) < 0);
        bad.data = (void *)(uintptr_t)0xa0000100u;
        REQUIRE(os_ioctlv(controlfd, ND_STATUS, 0, 1, &bad) < 0);
        REQUIRE(table_acquired > 0);
    }
    unsigned reads = mock_reads();
    REQUIRE(wait_ack(submit(&m)) < 0 && mock_reads() == reads);
    check_output(0, profile->header);
    pthread_mutex_lock(&lock);
    unsigned wake0 = periodic_wakes + expiry_wakes + notice_wakes, drops = public_drops;
    pthread_mutex_unlock(&lock);
    struct loan *status = independent ? ambiguous_status(controlfd, l) : NULL;
    if (closed) {
        REQUIRE(os_close(boundfd) == 0 && wait_ack(l) < 0);
        int reopened = os_open("/dev/usb2", 1);
        REQUIRE(reopened == boundfd && public_fd[reopened] != (int)m.fd);
    }
    wait_idle();
    /* Keep unrelated progress and rollback trials outside the counter
     * quantization interval. Only read-before targets deadline minus one. */
    uint64_t before_edge = deadline - 4;
    if (stuck || idle) {
        /* Drain all prior traffic before the exclusively timer-driven or
         * worker-driven wake. Virtual time stays frozen during this drain. */
        pthread_mutex_lock(&lock);
        advance(idle ? deadline - 100 : before_edge);
        pthread_mutex_unlock(&lock);
        wait_idle();
        pthread_mutex_lock(&lock);
        REQUIRE(!l->ack_count && public_waiting && !queues[dispatch_queue].used);
        wake0 = periodic_wakes + expiry_wakes + notice_wakes;
        if (idle)
            idle_at = time_us();
        pthread_mutex_unlock(&lock);
    }
    pthread_t bulk_client;
    if (span) {
        pthread_mutex_lock(&lock);
        span_bulk = 1;
        pthread_mutex_unlock(&lock);
        REQUIRE(!pthread_create(&bulk_client, NULL, controller_bulk_client, NULL));
        pthread_mutex_lock(&lock);
        while (!inside_bulk)
            pthread_cond_wait(&changed, &lock);
        pthread_mutex_unlock(&lock);
    }
    pthread_mutex_lock(&lock);
    if (ambiguous)
        ambiguous_next = ND_WFS_READ;
    if (rollback)
        publish_cutoff = deadline;
    static struct {
        ioctlv vector LINE;
        u32 state LINE;
        struct loan *ipc;
    } queued_status[32];
    unsigned batched = 0;
    if (saturate) {
        /* Submit a full batch of independent caller STATUS IPCs before
         * scheduling the dispatcher. The actual expiry then meets a full
         * public queue and still has its dedicated private alarm mailbox. */
        REQUIRE(queues[dispatch_queue].cap == 32 && !queues[dispatch_queue].used);
        while (batched < 32) {
            ipcmessage request = {.command = IOS_IOCTLV, .fd = public_fd[controlfd]};
            request.ioctlv.command = ND_STATUS;
            request.ioctlv.num_io = 1;
            queued_status[batched].vector = (ioctlv){&queued_status[batched].state, 4};
            request.ioctlv.vector = &queued_status[batched].vector;
            queued_status[batched].ipc = submit_locked(&request);
            ++batched;
        }
    }
    if (idle) {
        unsigned receives = worker_receives;
        release_worker(completed);
        /* Observe the worker back at its job receiver, so an omitted public
         * send cannot be rescued by advancing virtual time prematurely. */
        while (worker_receives == receives)
            pthread_cond_wait(&changed, &lock);
    } else if (before || at) {
        frozen_us = before ? deadline - 1 : deadline;
        release_worker(completed);
        pump();
    } else if (timed && !rollback) {
        advance(deadline);
        if (span) {
            unsigned receives = worker_receives;
            release_worker(completed);
            /* An independent dispatcher can service the actual expiry wake
             * at this instant. A dispatcher held in bulk cannot progress. */
            while (!dispatcher_in_bulk && !l->ack_count &&
                   (worker_receives == receives || queues[dispatch_queue].used || !public_waiting))
                pthread_cond_wait(&changed, &lock);
            advance(deadline + 100);
            span_bulk = 0;
            notify();
            while (!bulk_leave)
                pthread_cond_wait(&changed, &lock);
        }
    } else {
        frozen_us = before_edge;
        release_worker(completed);
        pump();
    }
    pthread_mutex_unlock(&lock);
    /* With virtual time frozen, an idle queue cannot produce a future
     * alarm on its own. If this schedule has not settled the loan, let the
     * next genuinely armed public timer fire, preserving its actual time. */
    wait_idle();
    pthread_mutex_lock(&lock);
    if (!l->ack_count && !idle) {
        uint64_t next = UINT64_MAX;
        for (unsigned i = 0; i < ntimers; ++i)
            if (timers[i].active && timers[i].queue == dispatch_queue && timers[i].due < next)
                next = timers[i].due;
        REQUIRE(next != UINT64_MAX && next > frozen_us);
        advance(next);
    }
    pthread_mutex_unlock(&lock);
    wait_idle();
    pthread_mutex_lock(&lock);
    REQUIRE(l->ack_count);
    pthread_mutex_unlock(&lock);
    int rc = wait_ack(l);
    for (unsigned i = 0; i < batched; ++i)
        REQUIRE(wait_ack(queued_status[i].ipc) == 0 && queued_status[i].state == ND_FAILED);
    if (span)
        REQUIRE(!pthread_join(bulk_client, NULL));
    if (timed && !(before || at || rollback || span || stuck)) {
        pthread_mutex_lock(&lock);
        if (frozen_us < deadline + 1)
            advance(deadline + 1);
        release_worker(completed);
        pthread_mutex_unlock(&lock);
    }
    if ((duplicate && rc == 0) || ambiguous) {
        pthread_mutex_lock(&lock);
        if (duplicate) {
            REQUIRE(!put(completion_queue, completion_id));
            advance(frozen_us + 1000);
        } else {
            REQUIRE(!put(dispatch_queue, (u32)(uintptr_t)&l->message));
        }
        pthread_mutex_unlock(&lock);
    }
    int failed = rc < 0 || duplicate || ambiguous || independent;
    REQUIRE(state_of(controlfd) == (failed ? ND_FAILED : prep ? ND_READY : ND_BOUND));
    int committed = !prep && rc == 0;
    check_output(committed, profile->header);
    printf("LOAN_BYTES %u %u %u\n", (unsigned)cache_ram[33], (unsigned)cache_ram[69],
           (unsigned)(!memcmp(cache_ram + 35, profile->header, output_len)));
    if (independent) {
        generic_alias_refusal(controlfd, status_area + 16);
        check_sd_alias(status_area + 16);
        u32 saved;
        memcpy(&saved, status_area + 4, 4);
        REQUIRE(saved == ND_BOUND && !wait_ack(status) && status->ack_count == 1);
    }
    if (ambiguous) {
        generic_alias_refusal(controlfd, output - 3);
        void *parts[] = {&l->message, vec, &word, &length, output};
        for (unsigned i = 0; i < sizeof(parts) / sizeof(parts[0]); ++i) {
            ioctlv v LINE = {parts[i], 4};
            REQUIRE(os_ioctlv(controlfd, ND_STATUS, 0, 1, &v) < 0);
        }
    }
    if (failed) {
        int fd = os_open("/dev/usb2", 1);
        ioctlv id LINE = {(void *)profile->header, 6};
        reads = mock_reads();
        REQUIRE(fd >= 4 && os_ioctlv(fd, ND_WFS_OPEN, 1, 0, &id) < 0);
        REQUIRE(os_ioctlv(controlfd, ND_ARM, 0, 0, NULL) < 0 && mock_reads() == reads);
        if (!prep && !closed) {
            u32 w LINE = 0, bytes LINE = 32;
            uint8_t other[32] LINE;
            memset(other, 0x5f, sizeof(other));
            ioctlv fresh[] LINE = {{&w, 4}, {&bytes, 4}, {other, sizeof(other)}};
            REQUIRE(os_ioctlv(boundfd, ND_WFS_READ, 2, 1, fresh) < 0 && mock_reads() == reads);
            for (unsigned i = 0; i < sizeof(other); ++i)
                REQUIRE(other[i] == 0x5f);
        }
    }
    REQUIRE(l->ack_count == 1 && (!status || status->ack_count == 1));
    REQUIRE(!rearm || stale_wakes == 1);
    pthread_mutex_lock(&lock);
    printf("TIMING %llu %u %llu %llu %llu %llu %llu %d %d %u %u %u %u\n",
           (unsigned long long)admission_sample, admission_counter, (unsigned long long)verified_at,
           (unsigned long long)ready_at, (unsigned long long)delivered_at,
           (unsigned long long)cleaned_at, (unsigned long long)l->ack_us, rc, committed,
           l->ack_count, l->ack_wakes - wake0, l->ack_drops - drops, stale_wakes);
    printf("RESULT_COUNTER %llu %u\n", (unsigned long long)decision_sample, decision_counter);
    printf("ACK_RETURN %d\n", l->ack_return);
    if (idle)
        printf("IDLE_COMPLETION %llu %llu %llu %u\n", (unsigned long long)idle_at,
               (unsigned long long)notice_at, (unsigned long long)notice_dequeued, idle_enqueues);
    if (ready_at)
        printf("WORK_STATUS %d\n", last_status);
    if (span)
        printf("BULK_INTERVAL %llu %llu\n", (unsigned long long)bulk_enter,
               (unsigned long long)bulk_leave);
    if (saturate)
        printf("SATURATED %u\n", batched);
    if (rearm)
        printf("REARM %llu %llu %llu %llu\n", (unsigned long long)old_alarm.due,
               (unsigned long long)old_alarm.queued, (unsigned long long)old_alarm.restart,
               (unsigned long long)old_alarm.dequeued);
    if (status)
        printf("STATUS_ACK %u %d\n", status->ack_count, status->result);
    pthread_mutex_unlock(&lock);
    return 0;
}
