// SPDX-License-Identifier: GPL-3.0-only
#ifndef NETDISC_EHCI_NET_H
#define NETDISC_EHCI_NET_H

#include "nbd.h"
#include "nd_ios.h"

/* Called only by the socket owner. Client clock and reservations are set. */
int nd_net_connect(struct nbd_client *client, const struct nd_profile *profile, uint64_t deadline);
#endif
