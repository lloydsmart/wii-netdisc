// SPDX-License-Identifier: GPL-3.0-only
/* Keep Linux socket headers separate from cios-lib's struct iovec. The
 * production client still negotiates, marshals and checks every frame. */
#include <arpa/inet.h>
#include <stdint.h>
#include <sys/socket.h>

int fixture_socket(void) { return socket(AF_INET, SOCK_STREAM, 0); }

int fixture_connect(int fd, unsigned port)
{
    struct sockaddr_in a = {
        .sin_family = AF_INET, .sin_port = htons(port), .sin_addr = {htonl(INADDR_LOOPBACK)}};
    return connect(fd, (const struct sockaddr *)&a, sizeof(a));
}

int fixture_send(int fd, const void *p, unsigned n) { return send(fd, p, n, MSG_NOSIGNAL); }
int fixture_recv(int fd, void *p, unsigned n) { return recv(fd, p, n, 0); }
void fixture_disconnect(int fd) { shutdown(fd, SHUT_RDWR); }
