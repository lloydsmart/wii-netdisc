// SPDX-License-Identifier: GPL-3.0-only
/* PPC Linux launch contract. IOS permissions, original DI continuations and
 * PPC title handoff are modelled. The media commands traverse stock C. */
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "disc.h"
#include "nd_ios.h"
#include "ios_mock.h"
#include "module.h"
#include "syscalls.h"

#define CHECK(c)                                                                                   \
    do {                                                                                           \
        if (!(c)) {                                                                                \
            fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #c);                                \
            abort();                                                                               \
        }                                                                                          \
    } while (0)
#define ALIGNED __attribute__((aligned(32)))
const uint8_t disc_header[32] = {'W', 'N', 'D',  'E',  '0',  '1',  0, 1, 0, 0, 0,
                                 0,   0,   0,    0,    0,    0,    0, 0, 0, 0, 0,
                                 0,   0,   0x5d, 0x1c, 0x9e, 0xa3, 0, 0, 0, 0};
static const char *trial;
static struct nd_profile profile ALIGNED;
static int controlfd, handoffs, consumed;
static unsigned char guarded[32 + 34816 + 32] ALIGNED;
static uint8_t *const destination = guarded + 32;
int controller_start(const char *);
void check_retained_io(int root_fd);
int nbd_fixture(void);

uint8_t expected_byte(uint64_t address)
{
    if (address < sizeof(disc_header))
        return disc_header[address];
    uint64_t boundary = UINT64_C(1) << 32;
    if (address >= 65536 && (address < boundary - 4096 || address >= boundary + 4096) &&
        address < DISC_BYTES - 4096)
        return 0;
    return (uint8_t)(0x39 + 29 * (uint8_t)address + 7 * (uint8_t)(address >> 8) +
                     97 * (uint8_t)(address >> 32));
}

static void verify_bytes(const uint8_t *p, uint64_t offset, uint32_t len)
{
    for (uint32_t i = 0; i < len; ++i)
        CHECK(p[i] == expected_byte(offset + i));
}

static int is(const char *name) { return strcmp(trial, name) == 0; }
static int status(void)
{
    uint32_t result ALIGNED = UINT32_MAX;
    ioctlv v ALIGNED = {&result, 4};
    return os_ioctlv(controlfd, ND_STATUS, 0, 1, &v) == 0 ? (int)result : -1;
}
static int prepare(void)
{
    ioctlv v ALIGNED = {&profile, sizeof(profile)};
    return os_ioctlv(controlfd, ND_PREPARE, 1, 0, &v);
}
static void *controller(void *arg)
{
    (void)arg;
    fprintf(stderr, "controller returned %d\n", controller_start(trial));
    abort();
}
static void discover(void)
{
    pthread_t thread;
    CHECK(pthread_create(&thread, NULL, controller, NULL) == 0);
    mock_wait_dispatch();
    controlfd = os_open("/dev/usb2", 1);
    CHECK(controlfd >= 0);
    uint8_t maxdev ALIGNED = 4, unused ALIGNED = 0, count ALIGNED = 0;
    uint16_t list[16] ALIGNED = {0};
    ioctlv v[4] ALIGNED = {{&maxdev, 1}, {&unused, 1}, {&count, 1}, {list, sizeof(list)}};
    CHECK(os_ioctlv(controlfd, USB_IOCTL_GETDEVLIST, 2, 2, v) == 0);
    CHECK(count == 1 && list[2] == 0x1234 && list[3] == 0x5678);
    puts("ROOT_READY");
    /* The independent supervisor opens launch admission before any PREPARE. */
    CHECK(getchar() == 'G');
}

static void refused_open(int fd)
{
    uint8_t id[6] ALIGNED;
    memcpy(id, disc_header, 6);
    ioctlv v ALIGNED = {id, 6};
    unsigned before = mock_reads();
    CHECK(os_ioctlv(fd, ND_WFS_OPEN, 1, 0, &v) < 0 && mock_reads() == before);
}

static void untouched(void)
{
    for (size_t i = 0; i < sizeof(guarded); ++i)
        CHECK(guarded[i] == 0xa5);
}
static void refused_read(int fd)
{
    uint32_t word ALIGNED = 0, length ALIGNED = 32;
    ioctlv v[3] ALIGNED = {{&word, 4}, {&length, 4}, {destination, 32}};
    unsigned before = mock_reads();
    memset(guarded, 0xa5, sizeof(guarded));
    CHECK(os_ioctlv(fd, ND_WFS_READ, 2, 1, v) < 0 && mock_reads() == before);
    untouched();
}

static void admitted(uint32_t word, uint32_t length)
{
    memset(guarded, 0xa5, sizeof(guarded));
    CHECK(stock_read(word, length, destination) == 1);
    verify_bytes(destination, (uint64_t)word * 4, length);
    for (size_t i = 0; i < 32; ++i)
        CHECK(guarded[i] == 0xa5);
    for (size_t i = 32 + length; i < sizeof(guarded); ++i)
        CHECK(guarded[i] == 0xa5);
}
static void invalid_reads(void)
{
    memset(guarded, 0xa5, sizeof(guarded));
    unsigned before = mock_reads();
    CHECK(stock_read(1, 32769, destination) < 0);
    untouched();
    CHECK(stock_sectors(1, 17, destination) < 0);
    untouched();
    CHECK(stock_read((uint32_t)(DISC_BYTES / 4 - 1), 5, destination) < 0);
    untouched();
    uint32_t word ALIGNED = 0, len ALIGNED = 32;
    ioctlv v[3] ALIGNED = {{&word, 4}, {&len, 4}, {destination, 32}};
    int fd = stock_bound_fd();
    CHECK(os_ioctlv(fd, ND_WFS_READ, 1, 1, v) < 0);
    v[0].len = 3;
    CHECK(os_ioctlv(fd, ND_WFS_READ, 2, 1, v) < 0);
    v[0].len = 4;
    v[2].len = 31;
    CHECK(os_ioctlv(fd, ND_WFS_READ, 2, 1, v) < 0);
    v[2].len = 32;
    CHECK(os_ioctlv(controlfd, ND_WFS_READ, 2, 1, v) < 0);
    CHECK(mock_reads() == before && status() == ND_BOUND);
    untouched();
}

static int checked_load(const char *stage, uint32_t word, uint32_t length)
{
    memset(guarded, 0xa5, sizeof(guarded));
    if (is(stage))
        mock_break_transport();
    int rc = stock_read(word, length, destination);
    printf("LOAD %s %u %u %d\n", stage, word, length, rc);
    if (rc != 1) {
        untouched();
        CHECK(status() == ND_FAILED);
        return 0;
    }
    verify_bytes(destination, (uint64_t)word * 4, length);
    ++consumed;
    return 1;
}

/* Values observed by the trusted launcher before it allows the first DI
 * open. Lengths and producer identity are independent of DIPP's loader.
 * Run one fresh guest process for every scripted input profile. */
static struct saved_inputs saved_inputs(void)
{
    struct saved_inputs s = {.disc = SAVED_ABSENT, .ffs = SAVED_ABSENT};
    if (is("restore") || is("foreign-disc") || is("mixed-disc") || is("unknown-disc-producer")) {
        s.disc = SAVED_READ;
        s.disc_length = 12;
        s.mode = is("mixed-disc") ? 0x14 : 4;
        s.device = is("foreign-disc") ? 3 : 1;
        s.known_producer = !is("unknown-disc-producer");
    } else if (is("short-disc") || is("empty-disc")) {
        s.disc = SAVED_READ;
        s.disc_length = is("short-disc") ? 11 : 0;
    } else if (is("unreadable-disc")) {
        s.disc = SAVED_UNREADABLE;
    } else if (is("uncertain-disc")) {
        s.disc = SAVED_UNKNOWN;
    }
    if (is("disabled-ffs") || is("active-ffs") || is("short-ffs") || is("empty-ffs")) {
        s.ffs = SAVED_READ;
        s.ffs_length = is("empty-ffs") ? 0 : stock_ffs_size() - (unsigned)is("short-ffs");
        s.ffs_mode = is("active-ffs") ? 1 : 0;
    } else if (is("unreadable-ffs")) {
        s.ffs = SAVED_UNREADABLE;
    } else if (is("uncertain-ffs")) {
        s.ffs = SAVED_UNKNOWN;
    }
    s.producers_retired = !is("unretired");
    s.exclusive = !is("competing-opener");
    return s;
}

static void header_bytes(const char *where, const uint8_t header[32])
{
    printf("HEADER %s ", where);
    for (unsigned i = 0; i < 32; ++i)
        printf("%02x", (unsigned)header[i]);
    putchar('\n');
}

static int stopped(const char *stage)
{
    printf("STOP %s\n", stage);
    return 0;
}

static int launch(void)
{
    /* Unknown, mixed, foreign and active state is excluded by the trusted
     * preflight before the first DI access. The admitted WBFS-only tuple is
     * separately observed to attempt a locked restore and abort. */
    struct saved_inputs s = saved_inputs();
    printf("PREFLIGHT %u %u %u %u %u %u %u %u %u %u %u %u\n", (unsigned)s.disc, s.disc_length,
           s.mode, s.device, s.frag_bytes, s.known_producer, (unsigned)s.ffs, s.ffs_length,
           s.ffs_mode, s.producers_retired, s.exclusive, stock_ffs_size());
    if (!admit_di(s, stock_ffs_size()))
        return stopped("preflight");
    stock_init(trial, is("disabled-hash"));
    CHECK(stock_initializations() == 1 && !stock_mounts() && !stock_mode_changes());
    if (stock_restore_attempts() || stock_mode() || stock_geometry()) {
        CHECK(is("restore") && stock_restore_attempts() == 1 && stock_mode() == 4 &&
              mock_reads() == 0);
        CHECK(stock_bound_fd() >= 0);
        refused_read(stock_bound_fd());
        return stopped("restore");
    }
    CHECK(stock_mode() == 0 && stock_geometry() == 0);
    refused_open(controlfd);
    refused_read(controlfd);
    if (is("prepare-stuck") || is("prepare-late") || is("prepare-delayed") || is("prepare-wrap")) {
        CHECK(!mock_race(trial, controlfd, &profile, -1));
        return stopped("prepare-race");
    }
    if (is("prepare-header-mismatch"))
        profile.header[7] ^= 1;
    if (is("prepare-sample-mismatch"))
        profile.sample[0] ^= 1;
    int rc = prepare();
    printf("PREPARE %d %d %u\n", rc, status(), mock_reads());
    if (is("kd-service-error") || is("kd-ipc-error")) {
        CHECK(rc < 0 && mock_kd_refusal() && !mock_reads() && status() == ND_FAILED);
        refused_open(controlfd);
        return stopped("prepare");
    }
    if (is("prepare-header-mismatch") || is("prepare-sample-mismatch")) {
        CHECK(rc < 0 && status() == ND_FAILED &&
              mock_reads() >= (is("prepare-header-mismatch") ? 1u : 2u));
        refused_open(controlfd);
        return stopped("prepare");
    }
    if (is("absent-export")) {
        CHECK(rc < 0 && mock_unknown_export() && mock_reads() == 0 && status() == ND_FAILED);
        refused_open(controlfd);
        return stopped("prepare");
    }
    CHECK(rc == 0 && status() == ND_READY);
    refused_open(controlfd);
    CHECK(os_ioctlv(controlfd, ND_ARM, 0, 0, NULL) == 0 && status() == ND_ARMED);
    refused_open(controlfd);
    if (is("missing-selection")) {
        CHECK(status() != ND_BOUND && stock_mode() == 0);
        return stopped("selection");
    }
    uint8_t id[6];
    memcpy(id, disc_header, 6);
    if (is("wrong-id"))
        id[0] ^= 1;
    unsigned before = mock_reads();
    rc = stock_select(id);
    printf("SETTER %d %d %d\n", rc, stock_mode(), status());
    if (is("wrong-id")) {
        CHECK(rc < 0 && stock_mode() == 0 && status() == ND_FAILED && mock_reads() == before);
        return stopped("setter");
    }
    CHECK(rc == 1 && stock_mode() == 4 && status() == ND_BOUND);
    CHECK(stock_bound_fd() >= 0);
    if (is("success")) {
        check_retained_io(controlfd);
        CHECK(status() == ND_BOUND);
    }
    refused_open(stock_bound_fd());
    if (!strncmp(trial, "read-", 5)) {
        CHECK(!mock_race(trial, controlfd, &profile, stock_bound_fd()));
        return stopped("read-race");
    }
    memset(guarded, 0xa5, sizeof(guarded));
    CHECK(stock_wod_seen() == 0 && stock_hash_calls() == 0);
    if (is("identification"))
        mock_break_transport();
    rc = stock_readid(destination);
    if (is("identification")) {
        CHECK(rc < 0 && status() == ND_FAILED && !stock_wod_seen());
        untouched();
        return stopped("identification");
    }
    uint8_t staged[32], wire[32];
    CHECK(rc == 1 && mock_header(staged, wire));
    CHECK(!memcmp(wire, disc_header, 32) && !memcmp(staged, disc_header, 32));
    CHECK(!memcmp(destination, disc_header, 32) && stock_wod_seen() == 1);
    CHECK(stock_hash_calls() == !is("disabled-hash"));
    header_bytes("wire", wire);
    header_bytes("staged", staged);
    header_bytes("caller", destination);
    printf("READID %d %d %d %d\n", rc, stock_wod_seen(), stock_hash_calls(), stock_geometry());
    if (!mock_probe()) {
        CHECK(is("skipped-probe") && stock_geometry() == 0 && status() == ND_BOUND);
        return stopped("layer-probe");
    }
    CHECK(stock_geometry() == 1);
    admitted(16, 32);
    int expected_geometry = is("geometry") ? 2 : 1;
    if (stock_geometry() != expected_geometry)
        return stopped("geometry");
    invalid_reads();
    /* Stock DI rejects this word after DVD5 geometry is known. Exercise the
     * actual WFS client and its already-bound acquisition directly. */
    memset(guarded, 0xa5, sizeof(guarded));
    before = mock_reads();
    CHECK(stock_wfs_read((uint32_t)(DISC_BYTES / 4), 0, destination) == 0);
    CHECK(mock_reads() == before && status() == ND_BOUND);
    untouched();
    admitted(0x3fffffff, 8);
    admitted((uint32_t)(DISC_BYTES / 4 - 1), 4);
    admitted(1, 32768);

    /* Partition discovery and apploader inputs are scripted at their
     * external boundaries. Every payload consumed here crosses DI. */
    if (!checked_load("partition-discovery", 0x100, 32))
        return stopped("load");
    /* Script the original partition-open continuation; zero means it failed. */
    int partition_status = is("partition-open") ? 0 : 1;
    printf("PARTITION %d\n", partition_status);
    if (partition_status != 1)
        return stopped("partition-open");
    if (!checked_load("apploader-header", 0x180, 32) ||
        !checked_load("apploader-body", 0x200, 2048) || !checked_load("section-one", 0x500, 1536) ||
        !checked_load("section-two", 0x700, 1024))
        return stopped("load");
    if (is("binding") || is("reload"))
        stock_close();
    unsigned current_instance = is("reload") ? 2 : 1;
    if (current_instance != 1)
        return stopped("instance");
    const uint32_t section_base = 0x80004000, section_end = section_base + 1536;
    uint32_t entry = is("entry") ? section_end : section_base + 4;
    if (status() != ND_BOUND)
        return stopped("binding");
    if (entry % 4 || entry < section_base || entry >= section_end)
        return stopped("entry");
    ++handoffs;
    refused_open(stock_bound_fd());
    admitted(2048, 64);
    return 1;
}

int main(int argc, char **argv)
{
    CHECK(argc == 4);
    setvbuf(stdout, NULL, _IONBF, 0);
    trial = argv[1];
    uint8_t order[] = {1, 2, 3, 4};
    uint32_t word;
    memcpy(&word, order, 4);
    CHECK(word == UINT32_C(0x01020304) && sizeof(void *) == 4 && sizeof(long) == 4);
    printf("ABI %zu %zu %08x\n", sizeof(void *), sizeof(word), word);
    if (is("codec"))
        return nbd_fixture() != 0;
    unsigned port = (unsigned)strtoul(argv[2], NULL, 10);
    unsigned duration = (unsigned)strtoul(argv[3], NULL, 10);
    profile.version = 1;
    profile.server_ipv4 = profile.host_ipv4 = 0x7f000001u;
    profile.server_port = port;
    profile.prepare_us = profile.read_us = duration;
    profile.size_hi = DISC_BYTES >> 32;
    profile.size_lo = (uint32_t)DISC_BYTES;
    profile.sample_hi = 1;
    profile.sample_lo = 64;
    const char *name = is("absent-export") ? "absent.iso" : "trial.iso";
    profile.name_len = strlen(name);
    memcpy(profile.name, name, profile.name_len);
    memcpy(profile.header, disc_header, 32);
    for (unsigned i = 0; i < sizeof(profile.sample); ++i)
        profile.sample[i] = expected_byte((UINT64_C(1) << 32) + 64 + i);
    mock_start(trial, port);
    discover();
    check_retained_io(controlfd);
    int result = launch();
    printf("DI_INIT %d %d %d %d %d\n", stock_di_opens(), stock_initializations(),
           stock_restore_attempts(), stock_mounts(), stock_mode_changes());
    int positive = is("success") || is("disabled-ffs") || is("disabled-hash");
    CHECK(result == positive && handoffs == positive);
    if (!admit_di(saved_inputs(), stock_ffs_size()))
        CHECK(!stock_di_opens() && !stock_initializations() && !stock_mounts() &&
              !stock_mode_changes() && !mock_reads());
    printf("RESULT %s %d %d %d %d %u\n", trial, handoffs, consumed, stock_hash_calls(),
           stock_wod_seen(), mock_reads());
    return 0;
}
