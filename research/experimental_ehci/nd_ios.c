// SPDX-License-Identifier: GPL-3.0-only
#include <string.h>
#include "nd_net.h"
#include "nd_arena.h"
#include "nd_vectors.h"
#include "syscalls.h"

#define LINE __attribute__((aligned(32)))
#define DVD5_SIZE UINT64_C(4699979776)
enum { MAX_ROOTS = 32, ROOT_BASE = 0x40000000, RX_EMPTY = -7, MAX_US = 60000000 };

/* d2x declares the acknowledgement veneer void. Its IOS syscall returns a
 * signed status in r0. Bind that existing symbol without introducing a trap. */
extern s32 nd_reply_status(void *, s32) __asm__("os_message_queue_ack");

struct job {
    uint32_t sequence, root, command, start, budget, length;
    uint64_t offset;
} LINE;
struct completion {
    uint32_t sequence, root;
    int status;
} LINE;
static struct job work;
static struct completion done;
/* The IPC payload is 236 bytes on ILP32. Reserve the full final cache
 * line privately before the worker invalidates it. */
static union {
    struct nd_profile value;
    uint8_t lines[(sizeof(struct nd_profile) + 31u) & ~31u];
} saved_profile LINE;
static struct nbd_client client;

/* Only the dispatcher touches these fields. The job and reply each have
 * private cache lines. Queue sends transfer ownership of their backing. */
struct lines {
    uintptr_t first;
    uint32_t bytes;
};
/* One IPC, one table and at most seven operands for generic USB control.
 * Two independent immediate replies can be uncertain in addition to the one
 * worker loan. A slot is reserved before inspecting or replying to a message. */
enum { MAX_SPANS = 9, IMMEDIATE_SLOTS = 2 };
struct loan {
    ipcmessage *message;
    unsigned count;
    struct lines spans[MAX_SPANS];
};
#if UINTPTR_MAX == UINT32_MAX
typedef char loan_must_match_accounted_bytes[(sizeof(struct loan) == 80) ? 1 : -1];
#endif
static struct {
    struct loan pending, immediate[IMMEDIATE_SLOTS];
    struct loan *current;
    void *destination;
    uint32_t roots[MAX_ROOTS], last_root, control, candidate, bound, sequence;
    uint32_t start, budget, length, owner;
    enum nd_state state;
    int initialized, active, halted;
} provider;
static int jobs = -1, replies = -1, cancel = -1, deadlines = -1;
static int wake_timer = -1, dispatch_timer = -1, worker_timer = -1;
static u32 job_queue[1] LINE, reply_queue[1] LINE, cancel_queue[1] LINE, deadline_queue[1] LINE;
static char wake_word LINE, expiry_word LINE;

static uint64_t wide(uint32_t high, uint32_t low) { return ((uint64_t)high << 32) | low; }

static uint32_t ticks(void) { return (uint32_t)os_timer_now(0); }

/* A difference of two sampled counters at U microseconds can be either
 * floor(243*U/128) or its ceiling. Expiry wins at either phase. This raw
 * guard can refuse just under two ticks early (one tick is 128/243 us). */
static uint32_t tick_budget(uint32_t us) { return us / 128 * 243 + us % 128 * 243 / 128; }

static uint32_t ceil_us(uint32_t count)
{
    return count / 243 * 128 + (count % 243 * 128 + 242) / 243;
}

/* Accept only the original Wii RAM banks, in physical form or the bit-31
 * spelling used by d2x VirtToPhys/PhysToVirt. Other IOS mappings and the PPC
 * uncached segments do not establish a shared identity for this contract. */
static int physical_ram(uintptr_t address, u32 bytes)
{
    return (address >= 32 && address < 0x01800000 && bytes <= 0x01800000 - address) ||
           (address >= 0x10000000 && address < 0x14000000 && bytes <= 0x14000000 - address);
}

static int cache_lines(const void *p, uint32_t n, struct lines *out)
{
    uintptr_t address = (uintptr_t)p;
    if (!address || !n || n > UINTPTR_MAX - address || address + n > UINTPTR_MAX - 31)
        return 0;
    uintptr_t first = address & ~(uintptr_t)31;
    uintptr_t end = (address + n + 31) & ~(uintptr_t)31;
    if (end - first > INT32_MAX)
        return 0;
    out->bytes = (uint32_t)(end - first);
    uintptr_t phys = first & ~(uintptr_t)UINT32_C(0x80000000);
    if (physical_ram(phys, out->bytes)) {
        out->first = phys;
        return 1;
    }
#ifdef ND_EHCI_FIXTURE
    /* Explicit Linux image/stack relocations at the native OS boundary. */
    return nd_fixture_backing(first, out->bytes, &out->first);
#else
    return 0;
#endif
}

static int intersects(struct lines a, struct lines b)
{
    return a.first <= b.first ? b.first - a.first < a.bytes : a.first - b.first < b.bytes;
}

static int owned(const struct lines *spans, unsigned count, struct lines span)
{
    for (unsigned i = 0; i < count; ++i)
        if (intersects(spans[i], span))
            return 1;
    return 0;
}

static int retained(struct lines span)
{
    if (owned(provider.pending.spans, provider.pending.count, span))
        return 1;
    for (unsigned i = 0; i < IMMEDIATE_SLOTS; ++i)
        if (&provider.immediate[i] != provider.current &&
            owned(provider.immediate[i].spans, provider.immediate[i].count, span))
            return 1;
    return 0;
}

static void clear_loan(struct loan *loan)
{
    loan->message = NULL;
    loan->count = 0;
}

static int retire_pending(int result)
{
    /* This independent first reply is always attempted, even if an unrelated
     * reply just became uncertain or consumed the last immediate slot. */
    provider.active = 0;
    int rc = nd_reply_status(provider.pending.message, result);
    if (!rc) {
        clear_loan(&provider.pending);
        provider.destination = NULL;
    }
    return rc;
}

static void fail(void)
{
    if (provider.state != ND_FAILED) {
        provider.state = ND_FAILED;
        if (cancel >= 0)
            os_message_queue_send(cancel, 1, 1);
    }
    if (provider.active)
        (void)retire_pending(-1);
}

void nd_ios_usb_fault(void)
{
    /* Keep the USB request and every claimed line in its immediate slot.
     * Only the independent worker loan can be settled. Its worker never
     * received the caller's destination and loses publication authority. */
    provider.current = NULL;
    provider.halted = 1;
    fail();
}

int nd_ios_ack(ipcmessage *message, int result)
{
    struct loan *current = provider.current;
    if (!current || current->message != message)
        return -1;
    provider.current = NULL;
    int rc = nd_reply_status(message, result);
    if (rc)
        fail(); /* Keep every validated span in its preallocated slot. */
    else
        clear_loan(current);
    return rc;
}

static int root_slot(int fd)
{
    if (fd >= ROOT_BASE)
        for (unsigned i = 0; i < MAX_ROOTS; ++i)
            if (provider.roots[i] == (uint32_t)fd)
                return (int)i;
    return -1;
}

int nd_ios_open(void)
{
    for (unsigned i = 0; i < MAX_ROOTS; ++i)
        if (!provider.roots[i] && provider.last_root < 0x3ffffffe) {
            provider.roots[i] = ROOT_BASE + ++provider.last_root;
            if (provider.state == ND_ARMED) {
                if (provider.candidate)
                    fail();
                else
                    provider.candidate = provider.roots[i];
            }
            return (int)provider.roots[i];
        }
    return -1;
}

int nd_ios_close(int fd)
{
    if (fd < ROOT_BASE)
        return 0;
    int slot = root_slot(fd);
    if (slot >= 0) {
        if ((uint32_t)fd == provider.bound || (uint32_t)fd == provider.candidate ||
            ((uint32_t)fd == provider.control && provider.state != ND_BOUND))
            fail();
        provider.roots[slot] = 0;
    }
    return 1;
}

#ifdef ND_EHCI_FIXTURE
static int object_owns(struct lines span, const void *object, uint32_t size)
{
    struct lines other;
    return cache_lines(object, size, &other) && intersects(span, other);
}
#endif

static int caller_lines(const void *p, uint32_t n, struct lines *span)
{
    if (!cache_lines(p, n, span) || retained(*span) ||
        intersects(*span, (struct lines){0x13780000, 0x29000}))
        return 0;
#ifdef ND_EHCI_FIXTURE
    /* In the target link these objects all live inside the reservation
     * above. Linux relocates their backing outside the target interval. */
    if (object_owns(*span, &provider, sizeof(provider)) ||
        object_owns(*span, &work, sizeof(work)) || object_owns(*span, &done, sizeof(done)) ||
        object_owns(*span, &client, sizeof(client)) ||
        object_owns(*span, &saved_profile, sizeof(saved_profile)) ||
        object_owns(*span, (void *)((uintptr_t)nd_ehci_window() - ND_DMA_PREFIX), ND_ARENA_BYTES))
        return 0;
#endif
    return 1;
}

/* The first two entries belong to the IPC and the vector table. Inputs may
 * share lines with earlier inputs. Each output excludes all preceding lines.
 * Empty operands consume no loan entry. */
static int claim(const void *p, u32 n, unsigned metadata, int output)
{
    struct loan *slot = provider.current;
    struct lines span;
    if (!n)
        return 1;
    if (!slot || slot->count < metadata)
        return 0;
    unsigned prior = slot->count;
    if (prior >= MAX_SPANS || !caller_lines(p, n, &span) || owned(slot->spans, metadata, span))
        return 0;
    /* Once the operand itself is admitted, retain its entire extent even if
     * output disjointness fails and the ensuing negative reply is ambiguous. */
    slot->spans[slot->count++] = span;
    return !output || !owned(slot->spans + metadata, prior - metadata, span);
}

/* Only admitted operands or a prefix of the retained destination reach here.
 * caller_lines already checked bank, addition, line rounding and signed size.
 * Cache maintenance needs the submitted CPU alias, independently of ownership. */
static void cache_owned(void *p, u32 n, int release)
{
    if (!n)
        return;
    uintptr_t address = (uintptr_t)p;
    void *first = (void *)(address & ~(uintptr_t)31);
    u32 bytes = ((address & 31) + n + 31) & ~31u;
    if (release)
        os_sync_after_write(first, bytes);
    else
        os_sync_before_read(first, bytes);
}

int nd_list(const nd_ioctlv *call, u32 inputs, u32 outputs)
{
    if (call->num_in != inputs || call->num_io != outputs)
        return 0;
    /* All expected shapes are fixed by dispatch (at most seven operands). */
    unsigned count = inputs + outputs;
    if (!count)
        return 1;
    ioctlv *v = call->vector;
    u32 bytes = count * sizeof(*v);
    if (((uintptr_t)v & 3) || !claim(v, bytes, 1, 0))
        return 0;
    cache_owned(v, bytes, 0);
    for (unsigned i = 0; i < count; ++i)
        if (!claim(v[i].data, v[i].len, 2, i >= inputs))
            return 0;
    return 1;
}

int nd_transfer_list(const nd_ioctlv *call, u32 count, int allow_all_input)
{
    u32 outputs = call->num_io;
    return outputs <= 1 && (outputs || allow_all_input) && nd_list(call, count - outputs, outputs);
}

int nd_args(const ioctlv *v, unsigned count, u32 width)
{
    for (unsigned i = 0; i < count; ++i) {
        if (v[i].len != width || ((uintptr_t)v[i].data & (width - 1)))
            return 0;
        cache_owned(v[i].data, width, 0);
    }
    return 1;
}

int nd_dma_payload(ioctlv slot, u32 bytes, enum nd_dma_path path)
{
    uintptr_t address = (uintptr_t)slot.data;
    if (slot.len < bytes)
        return 0;
    if (!address)
        return !bytes;
    /* Ownership accepts the bit-31 spelling. The controllers take physical
     * addresses. Only control can bounce a start above its direct limit. */
    if (!physical_ram(address, bytes))
        return 0;
    if (path == ND_SD_DMA)
        return 1;
    const uintptr_t last = 0x13880000;
    if (address > last)
        return path == ND_USB_CONTROL_DMA;
    return !bytes || bytes - 1 <= last - address;
}

void nd_cache_vectors(ioctlv *v, unsigned first, unsigned end, int release)
{
    for (; first < end; ++first)
        cache_owned(v[first].data, v[first].len, release);
}

static int scalar(ioctlv v, void *target, uint32_t size)
{
    if (v.len != size)
        return 0;
    cache_owned(v.data, size, 0);
    memcpy(target, v.data, size);
    return 1;
}

static int ip(uint32_t addr) { return (addr >> 24) && (addr >> 24) < 224; }

static int valid_plan(const struct nd_profile *p)
{
    uint64_t size = wide(p->size_hi, p->size_lo), sample = wide(p->sample_hi, p->sample_lo);
    return p->version == 1 && ip(p->host_ipv4) && ip(p->server_ipv4) && p->server_port &&
           p->server_port <= 65535 && p->name_len <= sizeof(p->name) &&
           nbd_valid_name(p->name, p->name_len) && p->prepare_us && p->prepare_us <= MAX_US &&
           p->read_us && p->read_us <= MAX_US && size == DVD5_SIZE && sample >= sizeof(p->header) &&
           sample <= size - sizeof(p->sample) && !memcmp(p->header + 24, "\x5d\x1c\x9e\xa3", 4) &&
           memcmp(p->header + 28, "\xc2\x33\x9f\x3d", 4);
}

/* Worker clock is relative to the immutable admission sample. An explicit
 * cancellation is sticky even if a synchronous socket call spans a wrap. */
static uint64_t worker_now(void *unused)
{
    static int cancelled;
    u32 word;
    (void)unused;
    if (!cancelled && os_message_queue_receive(cancel, &word, 1) != RX_EMPTY)
        cancelled = 1;
    return cancelled ? UINT64_MAX : (uint32_t)(ticks() - work.start);
}

static int verify_export(void)
{
    const struct nd_profile *p = &saved_profile.value;
    uint64_t end = work.budget;
    if (nd_net_connect(&client, p, end) ||
        nbd_negotiate(&client, p->name, p->name_len, DVD5_SIZE, end) ||
        nbd_read(&client, 0, sizeof(p->header), end) ||
        memcmp(client.window, p->header, sizeof(p->header)) ||
        nbd_read(&client, wide(p->sample_hi, p->sample_lo), sizeof(p->sample), end))
        return -1;
    return memcmp(client.window, p->sample, sizeof(p->sample)) ? -1 : 0;
}

static u32 worker(void *queue_arg)
{
    int dispatch_queue = (int)(uintptr_t)queue_arg;
    client.rx = nd_ehci_rx();
    client.edge = nd_ehci_edge();
    client.window = nd_ehci_window();
    client.context = &client;
    client.now = worker_now;
    for (;;) {
        u32 id;
        if (os_message_queue_receive(jobs, &id, 0) != 0)
            return 1;
        os_sync_before_read(&work, sizeof(work));
        if (id != work.sequence)
            return 1;
        int status = -1;
        if (worker_now(NULL) < work.budget) {
            if (work.command == ND_PREPARE) {
                os_sync_before_read(&saved_profile, sizeof(saved_profile));
                status = verify_export();
            } else if (work.command == ND_WFS_READ) {
                status = nbd_read(&client, work.offset, work.length, work.budget);
                if (!status && work.length)
                    os_sync_after_write(client.window, (work.length + 31u) & ~31u);
            }
        }
        done.sequence = id;
        done.root = work.root;
        done.status = status;
        os_sync_after_write(&done, sizeof(done));
        /* No producer touches work, done, or the window after this send
         * until the next successful dispatcher-to-worker handoff. */
        if (os_message_queue_send(replies, id, 1) != 0)
            return 1;
        /* The private record is durable. A full public queue already has
         * work to dispatch. On any other send error, the periodic wake and
         * separate expiry alarms still apply. Never block or retry here. */
        (void)os_message_queue_send(dispatch_queue, (u32)(uintptr_t)&wake_word, 1);
        if (status)
            return 1;
    }
}

int nd_ios_init(int dispatch_queue)
{
    if (provider.initialized)
        return -1;
    provider.initialized = 1;
    jobs = os_message_queue_create(job_queue, 1);
    replies = os_message_queue_create(reply_queue, 1);
    cancel = os_message_queue_create(cancel_queue, 1);
    deadlines = os_message_queue_create(deadline_queue, 1);
    if (jobs < 0 || replies < 0 || cancel < 0 || deadlines < 0)
        goto failed;
    /* Dedicated mailbox capacity for completion. Even if the shared queue
     * fills and drops a wake, dispatch checks time and this mailbox at every
     * dequeue. The periodic wake continues after the queue becomes idle. */
    if (os_create_timer(1000, 1000, dispatch_queue, (s32)(uintptr_t)&wake_word) < 0)
        goto failed;
    wake_timer = os_create_timer(0, 0, dispatch_queue, (s32)(uintptr_t)&expiry_word);
    /* A dropped public wake or a whole counter wrap cannot erase these
     * independent one-shot records, each with exclusive mailbox capacity. */
    dispatch_timer = os_create_timer(0, 0, deadlines, 1);
    worker_timer = os_create_timer(0, 0, cancel, 1);
    int priority = os_thread_get_priority(os_get_thread_id());
    if (wake_timer < 0 || dispatch_timer < 0 || worker_timer < 0 || priority <= 0)
        goto failed;
    int thread = os_thread_create(worker, (void *)(uintptr_t)dispatch_queue, nd_ehci_stack() + 8192,
                                  8192, priority - 1, 0);
    if (thread < 0 || os_thread_continue(thread) != 0)
        goto failed;
    return 0;
failed:
    fail();
    return -1;
}

int nd_ios_message(void *message)
{
    if (message == &wake_word || message == &expiry_word)
        return 1;
    /* Successful or deliberately ignored messages relinquish their slot. */
    provider.current = NULL;
    if (provider.halted)
        return 1;
    struct lines span;
    if (!caller_lines(message, sizeof(ipcmessage), &span))
        return 1;
    for (unsigned i = 0; i < IMMEDIATE_SLOTS; ++i) {
        struct loan *slot = &provider.immediate[i];
        if (!slot->message) {
            provider.current = slot;
            slot->message = message;
            /* Stock EHCI consumes the kernel's ARM-produced IPC directly
             * after dequeue. A cache invalidate could discard live kernel
             * stores. The full lines are still reserved against other loans. */
            slot->spans[0] = span;
            slot->count = 1;
            return 0;
        }
    }
    /* No identity/extent record can be reserved for another reply. The
     * dispatcher stops admitting IPC, and still settles its independent loan. */
    provider.halted = 1;
    fail();
    return 1;
}

void nd_ios_ignore_hook(void)
{
    /* Pinned insertion/removal hooks neither issue ResourceReply, install a
     * producer nor retain the message for later use. There is no uncertain
     * reply to quarantine. IOS retains its own kernel-side lifetime. */
    if (provider.current) {
        clear_loan(provider.current);
        provider.current = NULL;
    }
}

int nd_ios_open_path(const char *path)
{
    /* Limit this service to 63 path bytes plus NUL. Claim each
     * complete line before reading any byte from it, including the NUL. */
    uintptr_t start = (uintptr_t)path;
    unsigned used = 0;
    while (used < 64 && used <= UINTPTR_MAX - start) {
        char *p = (char *)(start + used);
        unsigned n = 32 - ((uintptr_t)p & 31);
        if (n > 64 - used)
            n = 64 - used;
        if (!claim(p, n, 1, 0))
            return 0;
        /* OpenFD also supplies its own kernel copy of the path. The same
         * intra-ARM queue handoff applies as for the IPC envelope. */
        for (unsigned i = 0; i < n; ++i)
            if (!p[i])
                return 1;
        used += n;
    }
    return 0;
}

static int expired(void)
{
    u32 word;
    return ticks() - provider.start >= provider.budget ||
           os_message_queue_receive(deadlines, &word, 1) != RX_EMPTY;
}

/* Called only after the completion queue transfers worker ownership back.
 * Both private mailboxes must be empty before the next request may use them.
 * A stale delivery always fails closed. */
static int finish_deadline(void)
{
    u32 word;
    if (expired() || os_stop_timer(wake_timer) || os_stop_timer(worker_timer) ||
        os_stop_timer(dispatch_timer))
        return -1;
    return expired() || os_message_queue_receive(cancel, &word, 1) != RX_EMPTY ? -1 : 0;
}

/* The caller has lent this entire interval until the reply. Keep its old
 * contents in the retired worker window until the final clock check. This
 * permits rollback if the copy or cache handoff crosses the deadline.
 * Byte transfers through stock memcpy also respect MEM1's word-store rules. */
static int publish(void)
{
    uint8_t *out = provider.destination, *window = nd_ehci_window(), *edge = nd_ehci_edge();
    uint32_t wrote = 0;
    os_sync_before_read(window, (provider.length + 31u) & ~31u);
    /* The producer relinquishes complete lines, including any dirty boundary
     * neighbours, before submission. Acquire current RAM before a partial
     * store. Writing back an old reader cache here could destroy that handoff. */
    cache_owned(out, provider.length, 0);
    while (wrote < provider.length && !expired()) {
        uint32_t part = provider.length - wrote;
        if (part > NBD_EDGE)
            part = NBD_EDGE;
        memcpy(edge, out + wrote, part);
        memcpy(out + wrote, window + wrote, part);
        memcpy(window + wrote, edge, part);
        wrote += part;
    }
    if (wrote == provider.length) {
        cache_owned(out, wrote, 1);
        if (!finish_deadline())
            return 0;
    }
    if (wrote) {
        memcpy(out, window, wrote);
        cache_owned(out, wrote, 1);
    }
    return -1;
}

void nd_ios_tick(void)
{
    u32 id;
    if (provider.active && expired())
        fail();
    if (replies < 0 || provider.state == ND_FAILED)
        return;
    int rc = os_message_queue_receive(replies, &id, 1);
    if (rc == RX_EMPTY)
        return;
    if (rc != 0 || !provider.active || id != provider.sequence) {
        fail();
        return;
    }
    os_sync_before_read(&done, sizeof(done));
    if (done.sequence != id || done.root != provider.owner || done.status != 0 || expired()) {
        fail();
        return;
    }
    /* Publication is serialized here, including its final time sample. */
    if (provider.state == ND_BOUND && provider.length) {
        if (publish()) {
            fail();
            return;
        }
    } else if (provider.state == ND_PREPARING) {
        if (finish_deadline()) {
            fail();
            return;
        }
        provider.state = ND_READY;
    }
    if (retire_pending(0))
        fail();
}

static int arm_deadline(int timer, uint32_t start, uint32_t budget, uint32_t duration_us)
{
    uint32_t elapsed = ticks() - start;
    if (elapsed >= budget)
        return -1;
    /* An unchanged counter supplies no measurable delay: pass the original
     * microseconds directly. Otherwise actual elapsed time is strictly less
     * than elapsed+1 ticks. Charge its ceiling so a later arm cannot renew
     * the original budget. Zero is not a valid remaining one-shot delay. */
    uint32_t charged = elapsed ? ceil_us(elapsed + 1) : 0;
    if (charged >= duration_us)
        return -1;
    return os_restart_timer(timer, duration_us - charged, 0);
}

static int submit(u32 fd, u32 cmd, uint32_t start, void *out, uint32_t len, uint64_t offset)
{
    uint32_t us = cmd == ND_PREPARE ? saved_profile.value.prepare_us : saved_profile.value.read_us;
    uint32_t budget = tick_budget(us);
    if (provider.sequence == UINT32_MAX || arm_deadline(dispatch_timer, start, budget, us) ||
        arm_deadline(worker_timer, start, budget, us) ||
        arm_deadline(wake_timer, start, budget, us)) {
        fail();
        return -1;
    }
    work.sequence = ++provider.sequence;
    work.root = fd;
    work.command = cmd;
    work.start = start;
    work.budget = budget;
    work.offset = offset;
    work.length = len;
    provider.start = start;
    provider.budget = budget;
    provider.owner = fd;
    provider.length = len;
    provider.destination = out;
    provider.pending = *provider.current;
    clear_loan(provider.current);
    provider.current = NULL;
    provider.active = 1;
    os_sync_after_write(&work, sizeof(work));
    if (os_message_queue_send(jobs, work.sequence, 1) != 0)
        fail();
    /* A failed nonblocking submission has already isolated and replied to
     * this loan. The caller must suppress the outer dispatcher's reply. */
    return 1;
}

static int request(u32 fd, const nd_ioctlv *call, uint32_t start)
{
    ioctlv *v = call->vector;
    uint32_t word, len;
    uint8_t id[6];
    if (root_slot((int)fd) < 0)
        return -1;
    switch (call->command) {
    case ND_STATUS:
        if (fd != provider.control || !nd_list(call, 0, 1) || v[0].len != 4)
            return -1;
        word = provider.state;
        cache_owned(v[0].data, 4, 0);
        memcpy(v[0].data, &word, 4);
        cache_owned(v[0].data, 4, 1);
        return 0;
    case ND_PREPARE:
        if (provider.state != ND_IDLE || !nd_list(call, 1, 0))
            return -1;
        provider.control = fd;
        provider.state = ND_PREPARING;
        if (!scalar(v[0], &saved_profile.value, sizeof(saved_profile.value)) ||
            !valid_plan(&saved_profile.value)) {
            fail();
            return -1;
        }
        os_sync_after_write(&saved_profile, sizeof(saved_profile));
        return submit(fd, call->command, start, NULL, 0, 0);
    case ND_ARM:
        if (fd != provider.control || provider.state != ND_READY || !nd_list(call, 0, 0))
            return -1;
        provider.state = ND_ARMED;
        return 0;
    case ND_WFS_OPEN:
        if (provider.state != ND_ARMED || fd != provider.candidate || !nd_list(call, 1, 0))
            return -1;
        if (!scalar(v[0], id, sizeof(id)) || memcmp(id, saved_profile.value.header, sizeof(id))) {
            fail();
            return -1;
        }
        provider.state = ND_BOUND;
        provider.bound = fd;
        return 0;
    case ND_WFS_READ:
        if (provider.state != ND_BOUND || fd != provider.bound || provider.active ||
            !nd_list(call, 2, 1) || !scalar(v[0], &word, 4) || !scalar(v[1], &len, 4) ||
            v[2].len != len || len > NBD_WINDOW)
            return -1;
        uint64_t offset = (uint64_t)word * 4;
        if (offset > DVD5_SIZE || len > DVD5_SIZE - offset)
            return -1;
        if (!len)
            return 0;
        return submit(fd, call->command, start, v[2].data, len, offset);
    default:
        return -1;
    }
}

int nd_ios_dispatch(ipcmessage *m, uint32_t fd, const nd_ioctlv *call)
{
    if (!provider.current || provider.current->message != m)
        return -1;
    int state = request(fd, call, ticks());
    int result = state < 0 ? -1 : 0;
    if (state <= 0)
        nd_ios_ack(m, result);
    return result;
}
