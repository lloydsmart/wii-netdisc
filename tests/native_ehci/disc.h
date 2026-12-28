// SPDX-License-Identifier: GPL-3.0-only
#ifndef NETDISC_FIXTURE_DISC_H
#define NETDISC_FIXTURE_DISC_H
#include <stdint.h>

enum { FIXTURE_ID_BYTES = 6, FIXTURE_HEADER_BYTES = 32 };
#define DISC_BYTES UINT64_C(4699979776)
#define PROBE_WORD UINT32_C(0x47000000)

/* A successful read carries its actual byte count, including zero. Only a
 * positive absence observation permits the launcher to skip a saved file. */
enum saved_lookup { SAVED_UNKNOWN, SAVED_ABSENT, SAVED_READ, SAVED_UNREADABLE };
struct saved_inputs {
    enum saved_lookup disc, ffs;
    unsigned disc_length, mode, device, frag_bytes, known_producer;
    unsigned ffs_length, ffs_mode, producers_retired, exclusive;
};

static inline int admit_di(struct saved_inputs s, unsigned ffs_size)
{
    int disc_ok = (s.disc == SAVED_ABSENT && !s.disc_length) ||
                  (s.disc == SAVED_READ && s.disc_length == 12 && s.known_producer && s.mode == 4 &&
                   s.device == 1 && s.frag_bytes == 0);
    int ffs_ok = (s.ffs == SAVED_ABSENT && !s.ffs_length) ||
                 (s.ffs == SAVED_READ && ffs_size && s.ffs_length == ffs_size && !s.ffs_mode);
    return disc_ok && ffs_ok && s.producers_retired && s.exclusive;
}

extern const uint8_t disc_header[FIXTURE_HEADER_BYTES];
uint8_t expected_byte(uint64_t address);
void stock_init(const char *saved, int hash_disabled);
int stock_select(const uint8_t *id);
int stock_readid(uint8_t *out);
int stock_read(uint32_t word, uint32_t bytes, void *out);
int stock_wfs_read(uint32_t word, uint32_t bytes, void *out);
int stock_sectors(uint32_t lba, uint32_t sectors, void *out);
void stock_close(void);
int stock_mode(void);
int stock_geometry(void);
int stock_hash_calls(void);
int stock_wod_seen(void);
int stock_initializations(void);
int stock_di_opens(void);
int stock_mounts(void);
int stock_mode_changes(void);
int stock_restore_attempts(void);
int stock_bound_fd(void);
unsigned stock_ffs_size(void);

#endif
