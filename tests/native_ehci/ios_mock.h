// SPDX-License-Identifier: GPL-3.0-only
#ifndef NETDISC_FIXTURE_IOS_MOCK_H
#define NETDISC_FIXTURE_IOS_MOCK_H

#include <stdint.h>
struct nd_profile;
struct iovec;
void mock_start(const char *scenario, unsigned port);
void mock_wait_dispatch(void);
void mock_bulk_boundary(void);
void *controller_bulk_client(void *unused);
void check_sd_alias(void *alias);
void check_sd_envelope(int fd, struct iovec *vectors);
void check_retained_io(int root_fd);
unsigned mock_reads(void);
int mock_unknown_export(void);
int mock_kd_refusal(void);
int mock_header(uint8_t staged[32], uint8_t wire[32]);
int mock_probe(void);
void mock_break_transport(void);
int mock_race(const char *scenario, int controlfd, const struct nd_profile *profile, int boundfd);

#endif
