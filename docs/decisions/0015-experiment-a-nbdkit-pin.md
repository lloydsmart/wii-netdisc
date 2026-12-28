# ADR 0015: Use nbdkit 1.48.1 for Experiment A

- Status: Accepted by Lloyd Smart on 3 December 2026 after independent review
- Date: 2026-12-03
- Decision owner: Lloyd Smart
- Amends: [ADR 0014](0014-stock-dipp-ehci-network-backend.md), Experiment A server revision

## Context

The [first attempt](../../research/experimental_ehci/first-attempt.md)
passed 22 trials before the reference server terminated during the absent-export
trial. The client refused preparation and issued zero transmission reads.
Acceptance also requires observing the server's specific GO error reply.

**Source-verified diagnosis.** In the original file plugin, both
`open_file_by_name` and its caller `file_open` released the same handle on
an unsuccessful directory-mode file open. The allocator diagnostic and
missing reply in the retained logs agree with this ownership error. The
normal GO open-failure branch sends `NBD_REP_ERR_UNKNOWN` after control
returns to the handshake. The logs contain no allocation backtrace.
[Original file plugin][old-file] · [Original handshake][old-go]

The 1.36 release notes mention a negotiation-time double free. Upstream
commit `39d62de98b1dd19ec529c9f4caee802b16cb2e18` identifies the
relevant change. It removes the release of the caller-owned handle from
the failed-open branch in `open_file_by_name`.
[Upstream fix][fix] · [1.36 release notes][notes]

## Decision

For future A plans, pin the unmodified upstream **1.48.1 stable release**.
Its annotated tag `v1.48.1` has object ID
`4f0abc3dcfe405817f477412127cb4130762bab7`, commit
`fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56` and root tree
`e22def797138049e2d7b3ec2fad93bf622e46c9d`. The commit and tag come
from the official GitLab repository. The tree ID was checked from its root
entries in Git tree order. This stable point release includes the ownership
fix and has upstream release provenance. A development snapshot or a local
backport would introduce a different server identity.
[Official tag][tag] · [Stable release distribution][dist]

**Source-verified compatibility.** In 1.48.1 the helper returns failure
without releasing the handle. In directory mode `file_open` obtains the
negotiated export name, opens relative to the directory, closes the
directory descriptor and takes its common error path on failure. That path
releases the name and handle once. A read-only open selects `O_RDONLY`
and disables writing. `protocol_common_open` obtains the backing size
and sets the read-only export flag. Failed GO open returns
`NBD_REP_ERR_UNKNOWN`; success sends export information and ACK.
[Released helper and caller][file] · [Caller cleanup][cleanup] ·
[Export flags][flags] · [GO option handling][go]

The regular-file plugin leaves block-size constraints at zero for this
backing type. The handshake can omit that optional information. The
existing client's `nbd_negotiate` accepts that case with its 512-byte
alignment default, verifies the exact read-only size, and uses simple
READ replies. Interoperability
with the new binaries still requires measurement.
[File geometry][geometry] · [GO information and ACK][info] ·
[Client codec](../../research/experimental_ehci/nbd.c)

## Preparation and consequences

After review and merge, propose fresh owner-only A scratch.
Reverify the qualified Noble toolchain image
`sha256:aa817ff13d5639d7efcf3d823d1530fd5fb6860d0719883516918347eb3cf389`
and its 119-package closure (manifest SHA-256
`2f9e6aed088f39375e5de602f5db9f2a2a2b9e43437ce32fc2d45dfb85641761`).
The release documents Linux, GCC or Clang, Bash 4 or later and GNU Make;
Git sources use `autoreconf -i`. The prepared environment supplies GCC 13,
Bash 5.2, Make 4.3, Autoconf, Automake, libtool and pkgconf. TLS is optional
for contained loopback. Actual build and plugin qualification are pending.
[Release build instructions][build]

Obtain fresh preparation approval before retrieving the released source.
Check tag, commit, tree and pristine build inputs. Build the server and
file plugin offline from that tree, stage them in a new derivative image
and record the actual binary, plugin, build-log, provenance and image
digests. Recheck the guest tools, sysroot, synthetic ISO and isolation.
Bind a new plan to the reviewed merged changes and fresh scratch. One
formal run requires separate owner approval for its exact plan digest.

All 58 trials apply, including the absent-export error reply, the existing
timing limits and strict failure for a late positive or negative
acknowledgement. The original execution record retains its original pin
and consumed approval. R0 remains open and the hardware recovery gate
remains closed.

[old-file]: https://gitlab.com/nbdkit/nbdkit/-/blob/45b72f5bd8fc1b475fa130d06c86cd877bf595d5/plugins/file/file.c#L485-560
[old-go]: https://gitlab.com/nbdkit/nbdkit/-/blob/45b72f5bd8fc1b475fa130d06c86cd877bf595d5/server/protocol-handshake-newstyle.c#L558-729
[fix]: https://gitlab.com/nbdkit/nbdkit/-/commit/39d62de98b1dd19ec529c9f4caee802b16cb2e18
[notes]: https://libguestfs.org/nbdkit-release-notes-1.36.1.html
[tag]: https://gitlab.com/nbdkit/nbdkit/-/tags/v1.48.1
[dist]: https://download.libguestfs.org/nbdkit/1.48-stable/
[file]: https://gitlab.com/nbdkit/nbdkit/-/blob/fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56/plugins/file/file.c#L541-628
[cleanup]: https://gitlab.com/nbdkit/nbdkit/-/blob/fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56/plugins/file/file.c#L817-825
[flags]: https://gitlab.com/nbdkit/nbdkit/-/blob/fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56/server/protocol-handshake.c#L74-107
[go]: https://gitlab.com/nbdkit/nbdkit/-/blob/fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56/server/protocol-handshake-newstyle.c#L623-647
[geometry]: https://gitlab.com/nbdkit/nbdkit/-/blob/fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56/plugins/file/file.c#L718-783
[info]: https://gitlab.com/nbdkit/nbdkit/-/blob/fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56/server/protocol-handshake-newstyle.c#L695-731
[build]: https://gitlab.com/nbdkit/nbdkit/-/blob/fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56/README.md#building-from-source
