// SPDX-License-Identifier: GPL-3.0-only
/* Scripted byte streams and wire oracle. No socket or server is involved.
 * The big-endian fixture can call nbd_fixture() in a separate trial. */
#include "../../research/experimental_ehci/nbd.h"
#include <stdio.h>
#include <string.h>

#define CHECK(expr)                                                                                \
    do {                                                                                           \
        if (!(expr)) {                                                                             \
            fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #expr);                             \
            return -1;                                                                             \
        }                                                                                          \
    } while (0)

enum { GUARD = 32, DEADLINE = 1000000, STREAM_SIZE = 50000 };
#define SIZE UINT64_C(4699979776)
#define ALIGNED __attribute__((aligned(32)))

static struct {
    uint8_t input[STREAM_SIZE], sent[8192];
    uint8_t rx[NBD_RX + 2 * GUARD] ALIGNED;
    uint8_t edge[NBD_EDGE + 2 * GUARD] ALIGNED;
    uint8_t window[NBD_WINDOW + 2 * GUARD] ALIGNED;
    uint32_t end, pos, written, sends, receives, recv_first_byte;
    uint64_t now, deadline, expire_at;
    int invalid_count, bad_call;
} script;
static struct nbd_client client;

/* Literal, independently transcribed request for "trial.iso", including
 * client flags, the exact 17-byte option payload, name length and INFO list. */
static const uint8_t go[] = {
    0,  0, 0, 3, 'I', 'H', 'A', 'V', 'E', 'O', 'P', 'T', 0,   0,   0, 7, 0, 0, 0,
    17, 0, 0, 0, 9,   't', 'r', 'i', 'a', 'l', '.', 'i', 's', 'o', 0, 1, 0, 3,
};
static const uint8_t greeting[] = {'N', 'B', 'D', 'M', 'A', 'G', 'I', 'C', 'I',
                                   'H', 'A', 'V', 'E', 'O', 'P', 'T', 0,   3};
static const uint8_t reply_prefix[] = {0, 3, 0xe8, 0x89, 4, 0x55, 0x65, 0xa9, 0, 0, 0, 7};
static const uint8_t export_info[] = {0, 0, 0, 0, 0, 1, 0x18, 0x24, 0, 0, 0, 3};
static const uint8_t block_info[] = {0, 3, 0, 0, 2, 0, 0, 0, 2, 0, 0, 0, 4, 1};

static void append(const uint8_t *bytes, uint32_t n)
{
    if (n > sizeof(script.input) - script.end) {
        script.bad_call = 1;
        return;
    }
    memcpy(script.input + script.end, bytes, n);
    script.end += n;
}

static void number(uint64_t n, uint32_t width)
{
    uint8_t field[8];
    for (uint32_t i = width; i; --i) {
        field[i - 1] = n & 255;
        n /= 256;
    }
    append(field, width);
}

static uint64_t read_number(const uint8_t *p, unsigned width)
{
    uint64_t value = 0;
    while (width--)
        value = value * 256 + *p++;
    return value;
}

static void reply(uint32_t type, const uint8_t *payload, uint32_t length)
{
    append(reply_prefix, sizeof(reply_prefix));
    number(type, 4);
    number(length, 4);
    if (length)
        append(payload, length);
}

static uint64_t now(void *ctx)
{
    if (ctx != &script)
        script.bad_call = 1;
    return script.now;
}

static int32_t send_some(void *ctx, const uint8_t *p, uint32_t n, uint64_t deadline)
{
    if (ctx != &script || deadline != script.deadline || !n || n > NBD_SEND_FRAGMENT ||
        n > sizeof(script.sent) - script.written || script.now >= deadline) {
        script.bad_call = 1;
        return -1;
    }
    ++script.sends;
    ++script.now;
    if (script.invalid_count == 1)
        return (int32_t)n + 1;
    if (script.sends % 3 == 1)
        n = 1;
    memcpy(script.sent + script.written, p, n);
    script.written += n;
    return n;
}

static int32_t recv_some(void *ctx, uint8_t *p, uint32_t n, uint64_t deadline)
{
    if (ctx != &script || deadline != script.deadline || p != script.rx + GUARD ||
        ((uintptr_t)p & 31) || !n || n > NBD_RX || script.now >= deadline) {
        script.bad_call = 1;
        return -1;
    }
    ++script.now;
    ++script.receives;
    if (script.invalid_count == 2)
        return (int32_t)n + 1;
    if (script.invalid_count == 3)
        return -1;
    if (script.pos == script.recv_first_byte || script.receives % 7 == 1)
        n = 1;
    if (n > script.end - script.pos)
        n = script.end - script.pos;
    memcpy(p, script.input + script.pos, n);
    script.pos += n;
    if (script.expire_at && script.pos >= script.expire_at)
        script.now = deadline;
    return n;
}

static void reset(void)
{
    memset(&script, 0, sizeof(script));
    memset(script.rx, 0x5a, sizeof(script.rx));
    memset(script.edge, 0x5a, sizeof(script.edge));
    memset(script.window, 0x5a, sizeof(script.window));
    script.deadline = DEADLINE;
    memset(&client, 0, sizeof(client));
    client.context = &script;
    client.send = send_some;
    client.recv = recv_some;
    client.now = now;
    client.rx = script.rx + GUARD;
    client.window = script.window + GUARD;
    client.edge = script.edge + GUARD;
    append(greeting, sizeof(greeting));
}

static int negotiate(void)
{
    return nbd_negotiate(&client, (const uint8_t *)"trial.iso", 9, SIZE, script.deadline);
}

static int guards(void)
{
    for (unsigned i = 0; i < GUARD; ++i) {
        CHECK(script.rx[i] == 0x5a && script.rx[GUARD + NBD_RX + i] == 0x5a);
        CHECK(script.edge[i] == 0x5a && script.edge[GUARD + NBD_EDGE + i] == 0x5a);
        CHECK(script.window[i] == 0x5a && script.window[GUARD + NBD_WINDOW + i] == 0x5a);
    }
    return 0;
}

static int accepted_go(unsigned order)
{
    static const uint8_t unknown[723] = {0x71, 0x72, 0x37};
    reset();
    if (order == 1)
        reply(3, block_info, sizeof(block_info));
    else
        reply(3, export_info, sizeof(export_info));
    reply(3, unknown, sizeof(unknown));
    if (order == 1)
        reply(3, export_info, sizeof(export_info));
    else if (order == 0)
        reply(3, block_info, sizeof(block_info));
    reply(1, NULL, 0);
    CHECK(negotiate() == NBD_OK);
    CHECK(script.written == sizeof(go) && !memcmp(script.sent, go, sizeof(go)));
    CHECK(script.pos == script.end && script.sends > 3 && !script.bad_call);
    CHECK(client.minimum == 512 && client.size == SIZE);
    CHECK(client.preferred == (order == 2 ? 4096U : 512U));
    CHECK(client.maximum == (order == 2 ? 33554432U : 1025U));
    return guards();
}

enum go_record { EXPORT, BLOCKS, FINAL_ACK, GO_RECORDS };
struct option_reply {
    uint32_t type;
    const uint8_t *payload;
    uint32_t length;
};

/* This control leaves room to vary a single size field: 256 minimum, 1024
 * preferred, 2049 maximum. A 1024-byte minimum is otherwise valid NBD. */
static const uint8_t go_blocks[] = {0, 3, 0, 0, 1, 0, 0, 0, 4, 0, 0, 0, 8, 1};
static const struct option_reply successful[GO_RECORDS] = {
    {3, export_info, sizeof(export_info)}, {3, go_blocks, sizeof(go_blocks)}, {1, NULL, 0}};

/* Replace or omit a single record in the positive control. Invalid ACK and
 * BLOCK_SIZE responses therefore follow the same complete, valid EXPORT. */
static uint32_t go_stream(enum go_record change, const struct option_reply *replacement)
{
    reset();
    uint32_t boundary = 0;
    for (unsigned i = 0; i < GO_RECORDS; ++i) {
        const struct option_reply *frame = i == (unsigned)change ? replacement : &successful[i];
        if (frame)
            reply(frame->type, frame->payload, frame->length);
        if (i == (unsigned)change)
            boundary = script.end;
    }
    return boundary;
}

static int terminal_go(uint32_t sent)
{
    CHECK(negotiate() == NBD_FAILED && client.state == NBD_DEAD);
    uint32_t received = script.receives;
    CHECK(nbd_read(&client, 0, 4, DEADLINE) == NBD_FAILED && script.receives == received);
    CHECK(script.written == sent && !memcmp(script.sent, go, sent) && !script.bad_call);
    return guards();
}

static int reject_record(enum go_record change, uint32_t type, const uint8_t *payload, uint32_t len)
{
    const struct option_reply altered = {type, payload, len};
    uint32_t end = go_stream(change, &altered);
    CHECK(!terminal_go(sizeof(go)));
    /* A rejection caused only by reading into the next record would hide
     * a parser which failed to recognize this damaged field. */
    CHECK(script.pos <= end);
    return 0;
}

static int bad_negotiation(void)
{
    uint8_t payload[14];
    go_stream(GO_RECORDS, NULL);
    CHECK(negotiate() == NBD_OK && client.state == NBD_TRANSMISSION);
    CHECK(client.minimum == 256 && client.preferred == 1024 && client.maximum == 2049);
    CHECK(script.pos == script.end && script.written == sizeof(go) && !script.bad_call);
    CHECK(!reject_record(EXPORT, 3, export_info, 11));
    CHECK(!reject_record(BLOCKS, 3, go_blocks, 13));
    CHECK(!reject_record(BLOCKS, 3, go_blocks, 1));

    /* An ignored ACK before EXPORT would let the following EXPORT and ACK succeed. */
    go_stream(EXPORT, NULL);
    uint32_t early_ack_end = script.end;
    reply(3, export_info, sizeof(export_info));
    reply(1, NULL, 0);
    CHECK(!terminal_go(sizeof(go)) && script.pos == early_ack_end);

    /* With mandatory INFO already present, ignoring the payload would expose a valid final ACK. */
    const struct option_reply nonempty_ack = {1, export_info, 1};
    uint32_t nonempty_ack_end = go_stream(FINAL_ACK, &nonempty_ack);
    reply(1, NULL, 0);
    CHECK(!terminal_go(sizeof(go)));
    CHECK(script.pos >= nonempty_ack_end - nonempty_ack.length && script.pos <= nonempty_ack_end);

    CHECK(!reject_record(FINAL_ACK, 0x80000006U, (const uint8_t *)"unknown", 7));
    CHECK(client.option_error == 0x80000006U);
    memcpy(payload, export_info, sizeof(export_info));
    payload[11] = 1; /* Writable export. */
    CHECK(!reject_record(EXPORT, 3, payload, 12));
    payload[11] = 3;
    payload[9]++;
    CHECK(!reject_record(EXPORT, 3, payload, 12));
    for (unsigned i = 0; i < 5; ++i) {
        memcpy(payload, go_blocks, sizeof(go_blocks));
        switch (i) {
        case 0:
            payload[4] = 4;
            break; /* Unsupported minimum. */
        case 1:
            payload[5] = 1; /* 257 remains within the supported upper bound. */
            break;          /* Non-power-of-two minimum. */
        case 2:
            payload[8] = 1;
            break; /* Preferred below 512, still equal to minimum. */
        case 3:
            payload[9] = 7;
            break; /* Preferred not a power of two. */
        case 4:
            payload[12] = 1;
            break; /* Maximum below preferred. */
        }
        CHECK(!reject_record(BLOCKS, 3, payload, sizeof(payload)));
    }
    for (unsigned i = 0; i < 8; ++i) {
        go_stream(GO_RECORDS, NULL);
        switch (i) {
        case 0:
            script.input[0] ^= 1;
            break;
        case 1:
            script.input[17] = 0;
            break;
        case 2:
            script.input[18] ^= 1;
            break;
        case 3:
            script.input[29] ^= 1;
            break;
        case 4:
            script.input[34] = 0xff;
            break;
        case 5:
            script.expire_at = script.end;
            break;
        case 6:
            script.invalid_count = 1;
            break;
        case 7:
            --script.end;
            break;
        }
        CHECK(!terminal_go(i == 0 || i == 1 || i == 6 ? 0 : sizeof(go)));
    }
    return 0;
}

/* Build only the predetermined replies for the expected intervals. The
 * stream never parses the client's wire requests or adapts its response. */
static uint8_t pattern(uint64_t offset)
{
    return (uint8_t)((offset >> 32) * 91 + (offset >> 8) * 17 + offset * 59 + 3);
}

static void simple_reply(uint32_t cookie, uint64_t offset, uint32_t length)
{
    static const uint8_t simple[] = {0x67, 0x44, 0x66, 0x98, 0, 0, 0, 0};
    append(simple, sizeof(simple));
    number(cookie, 8);
    for (uint32_t i = 0; i < length; ++i) {
        uint8_t byte = pattern(offset + i);
        append(&byte, 1);
    }
}

static int request(uint32_t cookie, uint64_t offset, uint32_t length)
{
    uint32_t pos = sizeof(go) + (cookie - 1) * 28;
    static const uint8_t prefix[] = {0x25, 0x60, 0x95, 0x13, 0, 0, 0, 0};
    CHECK(pos + 28 <= script.written);
    const uint8_t *p = script.sent + pos;
    CHECK(!memcmp(p, prefix, 8) && read_number(p + 8, 8) == cookie);
    CHECK(read_number(p + 16, 8) == offset && read_number(p + 24, 4) == length);
    return 0;
}

static int data(void)
{
    uint32_t cookie = 0;
    CHECK(!accepted_go(0));
    uint32_t sends = script.sends, receives = script.receives;
    CHECK(nbd_read(&client, SIZE, 0, DEADLINE) == NBD_OK && client.state == NBD_TRANSMISSION);
    CHECK(script.sends == sends && script.receives == receives && client.cookie == 0);
    for (unsigned i = 0; i < sizeof(script.window); ++i)
        CHECK(script.window[i] == 0x5a);
    CHECK(!guards());
    CHECK(nbd_read(&client, UINT64_MAX - 1, 4, DEADLINE) == NBD_RANGE);
    CHECK(nbd_read(&client, SIZE, 1, DEADLINE) == NBD_RANGE);
    CHECK(nbd_read(&client, UINT64_C(0x47000000) * 4, 2048, DEADLINE) == NBD_RANGE);
    CHECK(nbd_read(&client, 0, 32769, DEADLINE) == NBD_RANGE);
    CHECK(nbd_read(&client, 0, 34816, DEADLINE) == NBD_RANGE && script.written == sizeof(go));
    simple_reply(++cookie, 0, 512);
    for (unsigned i = 0; i < 31; ++i)
        simple_reply(++cookie, 512 + 1024 * i, 1024);
    simple_reply(++cookie, 32256, 512);
    simple_reply(++cookie, 32768, 512);
    script.recv_first_byte = script.pos + 16; /* First payload delivery is one byte. */
    CHECK(nbd_read(&client, 4, 32768, DEADLINE) == NBD_OK);
    CHECK(!request(1, 0, 512));
    for (unsigned i = 0; i < 31; ++i)
        CHECK(!request(2 + i, 512 + 1024 * i, 1024));
    CHECK(!request(33, 32256, 512) && !request(34, 32768, 512));
    for (unsigned i = 0; i < 32768; ++i)
        CHECK(client.window[i] == pattern(4 + i));
    simple_reply(++cookie, UINT64_C(0xfffffe00), 512);
    simple_reply(++cookie, UINT64_C(0x100000000), 512);
    CHECK(nbd_read(&client, UINT64_C(0xfffffffc), 8, DEADLINE) == NBD_OK);
    for (unsigned i = 0; i < 8; ++i)
        CHECK(client.window[i] == pattern(UINT64_C(0xfffffffc) + i));
    CHECK(!request(35, UINT64_C(0xfffffe00), 512) && !request(36, UINT64_C(0x100000000), 512));
    simple_reply(++cookie, SIZE - 512, 512);
    CHECK(nbd_read(&client, SIZE - 4, 4, DEADLINE) == NBD_OK);
    CHECK(client.window[3] == pattern(SIZE - 1) && !request(37, SIZE - 512, 512));
    CHECK(script.pos == script.end && script.written == sizeof(go) + cookie * 28 &&
          !script.bad_call);
    return guards();
}

static int bad_reads(void)
{
    for (unsigned i = 0; i < 7; ++i) {
        CHECK(!accepted_go(2));
        uint32_t start = script.end;
        simple_reply(1, 0, 512);
        switch (i) {
        case 0:
            script.input[start] ^= 1;
            break;
        case 1:
            script.input[start + 15] ^= 1;
            break;
        case 2:
            script.input[start + 7] = 5;
            break;
        case 3:
            --script.end;
            break;
        case 4:
            script.invalid_count = 2;
            break;
        case 5:
            script.invalid_count = 3;
            break;
        case 6:
            script.expire_at = script.end;
            break;
        }
        CHECK(nbd_read(&client, 0, 512, DEADLINE) == NBD_FAILED && client.state == NBD_DEAD);
        CHECK(!request(1, 0, 512) && nbd_read(&client, 0, 512, DEADLINE) == NBD_FAILED);
        CHECK(script.written == sizeof(go) + 28 && !script.bad_call && !guards());
    }
    return 0;
}

int nbd_fixture(void)
{
    CHECK(!accepted_go(0) && !accepted_go(1) && !accepted_go(2));
    CHECK(!bad_negotiation() && !data() && !bad_reads());
    return 0;
}

#ifdef NBD_CODEC_UNIT_MAIN
int main(void) { return nbd_fixture() != 0; }
#endif
