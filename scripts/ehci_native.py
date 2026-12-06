"""Supervise the approved 32-bit big-endian Linux fixture in its own network namespace."""

import hashlib
import os
from pathlib import Path
import selectors
import socket
import struct
import subprocess
import time

from . import stock_dip_build as stock
from .ehci_controller import emit_controller
from .ehci_experiment import ROOT, check, record, source

SIZE = 0x46090000 * 4
# Independent of the guest constants, compiler byte order and negotiation encoder.
HEADER = bytes.fromhex("574e444530310001 0000000000000000 0000000000000000 5d1c9ea300000000")
TRIALS = (
    "codec",
    "startup-stall",
    "discovery-stall",
    "active-ffs",
    "uncertain-ffs",
    "empty-ffs",
    "short-ffs",
    "unreadable-ffs",
    "empty-disc",
    "short-disc",
    "unreadable-disc",
    "uncertain-disc",
    "mixed-disc",
    "foreign-disc",
    "unknown-disc-producer",
    "competing-opener",
    "skipped-probe",
    "unretired",
    "restore",
    "success",
    "disabled-ffs",
    "disabled-hash",
    "absent-export",
    "wrong-id",
    "missing-selection",
    "reload",
    "geometry",
    "identification",
    "partition-discovery",
    "partition-open",
    "apploader-header",
    "apploader-body",
    "section-one",
    "section-two",
    "binding",
    "entry",
    "kd-service-error",
    "kd-ipc-error",
    "prepare-header-mismatch",
    "prepare-sample-mismatch",
    "prepare-stuck",
    "prepare-late",
    "prepare-delayed",
    "prepare-wrap",
    "read-idle",
    "read-before",
    "read-at",
    "read-after",
    "read-saturated",
    "read-rearm",
    "read-status-ack",
    "read-controller-span",
    "read-publish-expiry",
    "read-held",
    "read-timeout",
    "read-close",
    "read-duplicate",
    "read-ack",
)
POSITIVE = {"success", "disabled-hash", "disabled-ffs"}
PREPARE_RACES = {"prepare-stuck", "prepare-late", "prepare-delayed", "prepare-wrap"}
PREFLIGHT_REFUSAL = {
    "active-ffs",
    "uncertain-ffs",
    "empty-ffs",
    "short-ffs",
    "unreadable-ffs",
    "empty-disc",
    "short-disc",
    "unreadable-disc",
    "uncertain-disc",
    "mixed-disc",
    "foreign-disc",
    "unknown-disc-producer",
    "competing-opener",
    "unretired",
}
PREPARE_REFUSAL = {
    "absent-export",
    "kd-service-error",
    "kd-ipc-error",
    "prepare-header-mismatch",
    "prepare-sample-mismatch",
}
LOADS = (
    ("partition-discovery", 0x100, 32),
    ("apploader-header", 0x180, 32),
    ("apploader-body", 0x200, 2048),
    ("section-one", 0x500, 1536),
    ("section-two", 0x700, 1024),
)


def make_iso(path):
    with path.open("xb") as iso:
        iso.truncate(SIZE)
        for start, length in ((0, 65536), (2**32 - 4096, 8192), (SIZE - 4096, 4096)):
            iso.seek(start)
            iso.write(
                bytes(
                    (57 + 29 * x + 7 * (x // 256) + 97 * (x // 2**32)) % 256
                    for x in range(start, start + length)
                )
            )
        iso.seek(0)
        iso.write(HEADER)
    path.chmod(0o400)


def sysroot_digest(path):
    digest = hashlib.sha256()
    check(path.is_dir() and path == path.resolve(), "canonical prepared sysroot")
    for p in sorted(path.rglob("*")):
        mode = p.lstat().st_mode
        if p.is_symlink():
            value = "link " + os.readlink(p)
        elif p.is_dir():
            value = "directory"
        else:
            check(p.is_file(), "unexpected sysroot entry")
            value = stock.digest(p)
        digest.update(os.fsencode(f"{p.relative_to(path)}\0{mode:o}\0{value}\0"))
    return digest.hexdigest()


def guest_link_command(compiler, original, replacement, out):
    src = replacement / "source"
    ehci = src / "ehci-module"
    fixture = ROOT / "tests/native_ehci"
    dip = original / "source/dip-plugin"
    # -iquote keeps the pinned IOS errno.h and iovec ABI out of Linux libc headers.
    argv = [
        *compiler,
        "-std=gnu11",
        "-O1",
        "-fcommon",
        "-fno-strict-aliasing",
        "-fno-builtin",
        "-fno-pie",
        "-no-pie",
        "-static",
        "-pthread",
        "-DND_EHCI_SD_ONLY",
        "-DND_EHCI_FIXTURE",
        "-D_GNU_SOURCE",
        "-fno-builtin-memcmp",
        "-Wl,--wrap=memcmp",
        "-include",
        "string.h",
    ]
    for p in (out, fixture, original / "source", ehci, ehci / "tinyehci", dip, src / "cios-lib"):
        argv += ["-iquote", p]
    argv += [
        *(
            fixture / n
            for n in (
                "stock.c",
                "launch.c",
                "controller.c",
                "ios_mock.c",
                "loopback.c",
                "nbd_fixture.c",
            )
        ),
        *(ehci / n for n in ("loop.c", "nd_arena.c", "nd_ios.c", "nd_net.c", "nbd.c")),
        src / "cios-lib/ipc.c",
        ehci / "sdhc_local.c",
        "-o",
        out / "fixture-ppc",
    ]
    return argv


def compile_guest(plan, inputs, out):
    original = out / "stock"
    replacement = out / "replacement"
    record(out / "stock-source.json", source(original, inputs, plan, replacement=False))
    record(out / "replacement-source.json", source(replacement, inputs, plan, replacement=True))
    emit_controller(original, replacement, out)
    check(sysroot_digest(Path(plan["sysroot"])) == plan["sysroot_sha256"], "guest sysroot contents")
    dip = original / "source/dip-plugin"
    for n, expected in (
        ("plugin.c", "b3ac5b7f9b83069aaf4b6aec353d2b6d023ee95d473df54c6154aed7118221ab"),
        ("wbfs.c", "bff355bfada250fe5b0b512ef7a4306c606dc66aa780346905d4afd92b9b0aba"),
    ):
        check(stock.digest(dip / n) == expected, "unchanged DIPP client/branches")
    guest = out / "fixture-ppc"
    argv = guest_link_command(
        [plan["tools"]["cc"][0], "--sysroot=" + plan["sysroot"], "-m32", "-mbig-endian"],
        original,
        replacement,
        out,
    )
    with (out / "compile.log").open("x") as log:
        stock.command(argv, log)
    header = guest.read_bytes()[:52]
    check(
        header[:7] == b"\x7fELF\x01\x02\x01" and struct.unpack_from(">HH", header, 16) == (2, 20),
        "guest ELF class/order/machine",
    )
    record(
        out / "guest.json",
        {
            "class": 32,
            "encoding": "big-endian",
            "machine": 20,
            "sha256": stock.digest(guest),
            "stock_c": ["wbfs.c", "plugin.c"],
        },
    )
    return guest


def supervise(command, case, startup_ms, total_seconds, log_path):
    """Only the independent host can grant launch after the three milestones."""
    start = time.monotonic_ns()
    gate = start + startup_ms * 1_000_000
    end = start + total_seconds * 1_000_000_000
    required = ["STARTING", "STARTED", "DISPATCH", "ROOT_READY"]
    stall = {
        "startup-stall": (["STARTING"], "STALL_PORT_POLL"),
        "discovery-stall": (required[:3], "STALL_DESCRIPTOR_RETRY"),
    }
    milestones, extra, rows = [], [], []
    admission = False
    pending = b""
    with (
        log_path.open("xb") as log,
        subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, bufsize=0
        ) as child,
    ):
        try:
            with selectors.DefaultSelector() as poll:
                poll.register(child.stdout, selectors.EVENT_READ)
                while True:
                    deadline = end if admission or case == "codec" else gate
                    remaining = (deadline - time.monotonic_ns()) / 1e9
                    if remaining <= 0 or not poll.select(remaining):
                        check(
                            case in stall and not admission and child.poll() is None,
                            "unexpected guest timeout or early exit",
                        )
                        expected, witness = stall[case]
                        check(
                            milestones == expected and witness in extra,
                            "stalled before the required hardware witness",
                        )
                        return {
                            "case": case,
                            "milestones": milestones,
                            "witness": witness,
                            "admitted": False,
                            "guest": extra,
                            "observations": rows,
                            "elapsed_ns": time.monotonic_ns() - start,
                        }
                    block = os.read(child.stdout.fileno(), 4096)
                    if not block:
                        break
                    log.write(block)
                    log.flush()
                    pending += block
                    check(log.tell() <= 262144 and len(pending) <= 16384, "guest output bound")
                    while b"\n" in pending:
                        line, pending = pending.split(b"\n", 1)
                        line = line.decode("ascii")
                        if line in required:
                            check(
                                not admission and milestones == required[: required.index(line)],
                                "missing/duplicate startup milestone",
                            )
                            milestones.append(line)
                            if line == "ROOT_READY":
                                check(
                                    case not in stall and time.monotonic_ns() < gate,
                                    "late discovery",
                                )
                                child.stdin.write(b"G")
                                child.stdin.flush()
                                admission = True
                        elif line.startswith("RESULT "):
                            rows.append(line.split())
                        else:
                            extra.append(line)
            check(
                not pending
                and child.wait(timeout=max(0.01, (end - time.monotonic_ns()) / 1e9)) == 0,
                "guest failure",
            )
            check("ABI 4 4 01020304" in extra, "guest endian/width witness")
            if case != "codec":
                check(
                    admission
                    and len(rows) == 1
                    and rows[0][:3] == ["RESULT", case, str(int(case in POSITIVE))],
                    "launch/result observation",
                )
            return {
                "case": case,
                "milestones": milestones,
                "admitted": admission,
                "observations": rows,
                "guest": extra,
                "elapsed_ns": time.monotonic_ns() - start,
            }
        finally:
            if child.poll() is None:
                child.kill()
            child.wait()


def timing_row(rows):
    found = [row[1:] for row in rows if row and row[0] == "TIMING"]
    check(len(found) == 1 and len(found[0]) == 13, "timing observation shape")
    return list(map(int, found[0]))


def timing_report(rows, operation_us):
    admit, start, verify, ready, delivery, clean, ack, status, committed, *_ = timing_row(rows)
    deadline = admit + operation_us
    report = {
        "admitted_us": admit,
        "admission_counter": start,
        "deadline_us": deadline,
        "final_verification_us": verify or None,
        "worker_result_ready_us": ready or None,
        "mailbox_delivery_us": delivery or None,
        "caller_writeback_us": clean or None,
        "acknowledged_us": ack,
        "ipc_reply_result": status,
        "acknowledgement_latency_us": ack - admit,
        "deadline_miss_us": max(0, ack - deadline),
        "published": bool(committed),
    }
    for row in rows:
        if row and row[0] == "BULK_INTERVAL":
            report["controller_start_us"], report["controller_finish_us"] = map(int, row[1:])
        elif row and row[0] == "RESULT_COUNTER":
            report["decision_sample_us"], report["decision_counter"] = map(int, row[1:])
        elif row and row[0] == "ACK_RETURN":
            (report["acknowledgement_syscall_result"],) = map(int, row[1:])
        elif row and row[0] == "WORK_STATUS":
            (report["worker_status"],) = map(int, row[1:])
    return report


def verify_timing(case, rows, operation_us):
    """Use only plan time and observed events. Zero denotes an absent event."""
    check(type(operation_us) is int and 1000 <= operation_us <= 30_000_000, "plan duration")

    def record(tag):
        values = [row[1:] for row in rows if row and row[0] == tag]
        check(len(values) == 1, f"{case}: missing or duplicate {tag}")
        return values[0]

    check(record("HELD_PROGRESS") == ["control", "bulk", "sd", "watchdog"], "incomplete held I/O")
    timing = timing_row(rows)
    (
        admit,
        start,
        verify,
        ready,
        delivery,
        clean,
        ack,
        status,
        committed,
        replies,
        wakes,
        drops,
        stale,
    ) = timing
    deadline = admit + operation_us
    positive = case in (
        "read-held",
        "read-idle",
        "read-before",
        "read-rearm",
        "read-duplicate",
        "read-ack",
    )
    check(admit > 0 and 0 <= start < 2**32 and ack >= admit, "admission and clock")
    check(wakes >= 0 and drops >= 0 and stale >= 0, "invalid timer counters")
    check((status == 0 if positive else status < 0) and replies == 1, "IPC final reply")
    check(record("ACK_RETURN") == ["-1" if case == "read-ack" else "0"], "IOS ACK syscall result")
    check(record("LOAN_BYTES") == ["57", "57", str(committed)], "dirty boundaries or caller bytes")
    check(committed == int(positive), "caller publication")
    check(all(t >= admit or not t for t in (verify, ready, delivery, clean)), "pre-admission event")
    check(
        (0 < ready <= delivery) if case != "prepare-stuck" else ready == delivery == 0,
        "result order",
    )
    sample, counter = map(int, record("RESULT_COUNTER"))
    check(admit <= sample <= ack and 0 <= counter < 2**32, "decision clock observation")
    elapsed = sample * 243 // 128 - admit * 243 // 128
    check(elapsed < 2**32 and (counter - start) % 2**32 == elapsed, "observed counter elapsed")
    check((counter < start) == (case == "prepare-wrap"), "counter wrap placement")
    if case == "prepare-wrap":
        check(sample == deadline, "wrapped decision outside original operation budget")
    check(drops > 0 if case == "read-saturated" else drops == 0, "public queue saturation")
    check(stale == int(case == "read-rearm"), "queued old alarm at rearm")
    if case == "read-saturated":
        check(record("SATURATED") == ["32"], "incomplete saturated STATUS batch")
    if case == "read-rearm":
        due, queued, restart, dequeued = map(int, record("REARM"))
        check(0 < due <= queued <= restart <= dequeued < deadline, "earlier alarm ordering")
    if case not in ("read-close", "read-status-ack", "read-saturated", "read-controller-span"):
        check(wakes >= 1, "missing public wake")
    if ready:
        worker_status = int(record("WORK_STATUS")[0])
        if case in ("read-timeout", "prepare-wrap"):
            check(worker_status < 0, "expired transport kept working")
        else:
            check(worker_status == 0, "verification or read failed before the tested race")
    check(
        (verify == ready > deadline) if case == "prepare-late" else verify == 0,
        "late final comparison",
    )
    if positive:
        check(delivery <= clean <= ack < deadline, "late success or unordered publication")
    elif case == "read-publish-expiry":
        check(delivery <= clean < deadline == ack, "copy did not cross deadline and roll back")
    else:
        check(clean == 0, "failed operation published bytes")
    if case == "prepare-delayed":
        check(ready < deadline < delivery, "result was not already successful before expiry")
    if case == "read-idle":
        idle, sent, dequeued, enqueues = map(int, record("IDLE_COMPLETION"))
        check(
            idle == deadline - 100
            and idle <= ready <= delivery <= sent <= dequeued <= clean <= ack < deadline
            and enqueues == wakes == 1,
            "idle READ required one nonblocking worker wake after private completion",
        )
    if case in ("read-before", "read-at", "read-after"):
        shift = {"read-before": -1, "read-at": 0, "read-after": 1}[case]
        check(ready == delivery == deadline + shift, "wrong completion edge")
    if case == "read-controller-span":
        entered, left = map(int, record("BULK_INTERVAL"))
        check(
            admit <= entered < deadline and left == deadline + 100, "controller did not span expiry"
        )
        check(delivery == deadline and ack >= deadline, "controller-span completion or refusal")
    elif case in ("read-close", "read-status-ack"):
        check(ack < delivery < deadline, "late completion or independent refusal missing")
    elif case == "prepare-stuck":
        check(ack >= deadline, "premature idle expiry")
    elif not positive:
        check(ack == deadline, "acknowledgement missed the independent operation deadline")
    if case == "read-status-ack":
        check(record("STATUS_ACK") == ["1", "0"], "independent STATUS acknowledgement")
    return timing_report(rows, operation_us)


def verify_observations(result, operation_us=None):
    """An independent host oracle checks raw guest observations before accepting a trial."""
    case = result["case"]
    lines = [row.split() for row in result["guest"]]

    def records(tag):
        return [row[1:] for row in lines if row and row[0] == tag]

    def one(tag):
        found = records(tag)
        check(len(found) == 1, f"{case}: expected one {tag} observation")
        return found[0]

    check(one("ABI") == ["4", "4", "01020304"], "PowerPC native load")
    if case in ("startup-stall", "discovery-stall", "codec"):
        check(
            not result["admitted"] and not result["observations"] and not records("PREPARE"),
            "pre-dispatch or standalone codec trial admitted work",
        )
        return

    check(result["admitted"] and len(result["observations"]) == 1, "missing launch outcome")
    row = result["observations"][0]
    check(len(row) == 7 and row[:2] == ["RESULT", case], "invalid result fields")
    transfers, consumed, hashes, wod, reads = map(int, row[2:])
    check(transfers == int(case in POSITIVE) and reads >= 0, "handoff or READ count")
    prepare_race = case in PREPARE_RACES
    read_race = case.startswith("read-")
    stops = {
        **dict.fromkeys(PREFLIGHT_REFUSAL, "preflight"),
        **dict.fromkeys(PREPARE_REFUSAL, "prepare"),
        **dict.fromkeys((name for name, _, _ in LOADS), "load"),
        "restore": "restore",
        "missing-selection": "selection",
        "wrong-id": "setter",
        "identification": "identification",
        "skipped-probe": "layer-probe",
        "geometry": "geometry",
        "partition-open": "partition-open",
        "reload": "instance",
        "binding": "binding",
        "entry": "entry",
    }
    stop = "prepare-race" if prepare_race else "read-race" if read_race else stops.get(case)
    check(case in POSITIVE or stop is not None, "unmapped trial")
    check(records("STOP") == ([[stop]] if stop else []), f"{case}: stopped at a different stage")

    saved = list(map(int, one("PREFLIGHT")))
    # Pinned plugin.h and cios-lib/isfs.h give two u32s and a 64-byte path.
    check(len(saved) == 12 and saved[-1] == 72, "saved FFS record size")
    has_disc = case in ("restore", "mixed-disc", "foreign-disc", "unknown-disc-producer")

    def lookup(file, present):
        if case == "uncertain-" + file:
            return 0
        if case == "unreadable-" + file:
            return 3
        return 2 if present or case in ("empty-" + file, "short-" + file) else 1

    has_ffs = case in ("active-ffs", "disabled-ffs")
    check(
        saved[:-1]
        == [
            lookup("disc", has_disc),
            12 if has_disc else 11 if case == "short-disc" else 0,
            20 if case == "mixed-disc" else 4 if has_disc else 0,
            3 if case == "foreign-disc" else int(has_disc),
            0,
            int(has_disc and case != "unknown-disc-producer"),
            lookup("ffs", has_ffs),
            72 if has_ffs else 71 if case == "short-ffs" else 0,
            int(case == "active-ffs"),
            int(case != "unretired"),
            int(case != "competing-opener"),
        ],
        "wrong preflight input",
    )
    check(
        list(map(int, one("DI_INIT")))
        == [
            int(case not in PREFLIGHT_REFUSAL),
            int(case not in PREFLIGHT_REFUSAL),
            int(case == "restore"),
            0,
            0,
        ],
        "DI open, initialization, restore and FFS side effects",
    )
    started = case not in PREFLIGHT_REFUSAL and case != "restore" and not prepare_race
    check(len(records("PREPARE")) == int(started), "prepare admission")
    if started:
        rc, state, n = map(int, one("PREPARE"))
        if case in PREPARE_REFUSAL:
            expected = {"prepare-header-mismatch": 1, "prepare-sample-mismatch": 2}.get(case, 0)
            check(rc < 0 and state == 5 and n == expected, "prepare refusal observables")
        else:
            check(rc == 0 and state == 2 and n == 2, "header and sample verification")
    elif not prepare_race:
        check(reads == 0, "wire traffic before preparation")
    selected = started and case not in PREPARE_REFUSAL and case != "missing-selection"
    check(len(records("SETTER")) == int(selected), "stock selector invocation")
    wfs_open = [int(values[0]) for values in records("WFS_OPEN") if len(values) == 1]
    check(
        len(wfs_open) == len(records("WFS_OPEN")) == int(selected or case == "restore"),
        "stock WFS OPEN count",
    )
    if selected:
        outer, mode, state = map(int, one("SETTER"))
        if case == "wrong-id":
            check(outer < 0 and mode == 0 and state == 5 and wfs_open[0] < 0, "wrong ID")
        else:
            check(
                (outer, mode, state, wfs_open[0]) == (1, 4, 4, 0), "selection and exact WFS result"
            )
    elif case == "restore":
        check(wfs_open[0] < 0, "saved tuple bypassed lock")

    identified = selected and not read_race and case not in ("wrong-id", "identification")
    check(len(records("READID")) == int(identified), "READID observations")
    check(len(records("HEADER")) == 3 * int(identified), "header observation count")
    check(
        wod == int(identified) and hashes == int(identified and case != "disabled-hash"),
        "WOD branch and hash continuation",
    )
    wfs_reads = [tuple(map(int, values)) for values in records("WFS_READ")]
    check(all(len(item) == 4 for item in wfs_reads), "malformed WFS read record")
    expected_reads = []
    if not identified and case == "identification":
        expected_reads.append((0, 32, "error"))
    if identified:
        check(
            records("HEADER") == [[where, HEADER.hex()] for where in ("wire", "staged", "caller")],
            "header bytes differ from the independent ISO oracle",
        )
        check(
            list(map(int, one("READID"))) == [1, 1, hashes, int(case != "skipped-probe")],
            "READID status and geometry",
        )
        expected_reads.append((0, 32, "ok"))
        if case != "skipped-probe":
            expected_reads.extend(((0x47000000, 2048, "refuse"), (16, 32, "ok")))
        if case not in ("geometry", "skipped-probe"):
            expected_reads.extend(
                (
                    (1, 32769, "refuse"),
                    (512, 34816, "refuse"),
                    (SIZE // 4 - 1, 5, "refuse"),
                    (SIZE // 4, 0, "empty"),
                    (0x3FFFFFFF, 8, "ok"),
                    (SIZE // 4 - 1, 4, "ok"),
                    (1, 32768, "ok"),
                )
            )

    after_geometry = identified and case not in ("geometry", "skipped-probe")
    loads = records("LOAD")
    expected_loads = []
    complete = 0
    if after_geometry:
        for stage, word, length in LOADS:
            expected_loads.append((stage, word, length))
            if stage == case:
                break
            complete += 1
            if case == "partition-open":
                break
    check(len(loads) == len(expected_loads) and consumed == complete, "loaded stage count")
    for values, (name, word, length) in zip(loads, expected_loads):
        check(len(values) == 4 and values[:3] == [name, str(word), str(length)], "load order/units")
        check(
            int(values[3]) < 0 if case == name else int(values[3]) == 1,
            "failed or consumed section",
        )
        expected_reads.append((word, length, "error" if case == name else "ok"))
    has_partition = after_geometry and case != LOADS[0][0]
    check(
        records("PARTITION") == ([[str(int(case != "partition-open"))]] if has_partition else []),
        "partition-open continuation",
    )
    if transfers:
        expected_reads.append((2048, 64, "ok"))
    check(len(wfs_reads) == len(expected_reads), "unexpected stock reads or reads after refusal")
    for (word, length, rc, traffic), (want_word, want_length, kind) in zip(
        wfs_reads, expected_reads
    ):
        check((word, length) == (want_word, want_length), "stock WFS read order or units")
        if kind == "empty":
            check(rc == 0 and traffic == 0, "empty WFS end read status or network I/O")
        else:
            check(
                traffic >= 0 and (rc == 0 and traffic > 0 if kind == "ok" else rc < 0),
                "stock WFS read result or incomplete transmission witness",
            )
        if kind == "refuse":
            check(traffic == 0, "stock range refusal issued network I/O")
    if started and not read_race:
        check(
            reads == int(one("PREPARE")[2]) + sum(r[3] for r in wfs_reads),
            "unattributed NBD transmission requests",
        )
    if prepare_race or read_race:
        expected = (0 if case in ("prepare-stuck", "prepare-wrap") else 2) if prepare_race else 3
        check(reads == expected, "held operation wire request count")
        return verify_timing(case, lines, operation_us)
    return None


def run(plan, inputs, out):
    guest = compile_guest(plan, inputs, out)
    directory = out / "exports"
    directory.mkdir(mode=0o700)
    iso = directory / "trial.iso"
    make_iso(iso)
    directory.chmod(0o500)
    check(
        stock.digest(iso) == plan["iso_sha256"]
        and [p.name for p in directory.iterdir()] == [iso.name],
        "synthetic ISO identity",
    )
    server = [
        plan["tools"]["nbdkit"][0],
        "-f",
        "-v",
        "-r",
        "-i",
        "127.0.0.1",
        "-p",
        str(plan["port"]),
        plan["tools"]["plugin"][0],
        "dir=" + str(directory),
    ]
    record(
        out / "server.json",
        {
            "argv": server,
            "nbdkit_revision": plan["nbdkit_revision"],
            "tools": plan["tools"],
            "iso_bytes": SIZE,
            "iso_sha256": plan["iso_sha256"],
            "header": HEADER.hex(),
        },
    )
    with (
        (out / "nbdkit.log").open("x") as log,
        subprocess.Popen(server, stdout=log, stderr=subprocess.STDOUT) as proc,
    ):
        try:
            until = time.monotonic() + plan["startup_ms"] / 1000
            while True:
                check(proc.poll() is None and time.monotonic() < until, "nbdkit startup")
                try:
                    with socket.create_connection(("127.0.0.1", plan["port"]), timeout=0.1):
                        break
                except ConnectionRefusedError:
                    time.sleep(0.02)
            timing_misses, timing_failures = {}, {}
            for case in TRIALS:
                args = [
                    plan["tools"]["qemu"][0],
                    "-L",
                    plan["sysroot"],
                    str(guest),
                    case,
                    str(plan["port"]),
                    str(plan["operation_us"]),
                ]
                result = supervise(
                    args, case, plan["startup_ms"], plan["limit_seconds"], out / (case + ".log")
                )
                record(
                    out / (case + ".json"),
                    dict(
                        result, argv=args, operation_us=plan["operation_us"], max_read_bytes=32768
                    ),
                )
                race = case in PREPARE_RACES or case.startswith("read-")
                try:
                    if race:
                        # Retain observed latency even when the oracle rejects
                        # this schedule, e.g. an early refusal at a clock edge.
                        timing = timing_report(
                            [row.split() for row in result["guest"]],
                            plan["operation_us"],
                        )
                        record(out / (case + "-timing.json"), timing)
                        if timing["deadline_miss_us"]:
                            timing_misses[case] = timing
                    verify_observations(result, plan["operation_us"])
                except ValueError as error:
                    if not race:
                        raise
                    timing_failures[case] = str(error)
                check(proc.poll() is None, "server exited during trial")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    check(
        iso.stat().st_mode & 0o222 == 0 and stock.digest(iso) == plan["iso_sha256"],
        "export changed",
    )
    record(out / "deadline-misses.json", timing_misses)
    record(out / "timing-failures.json", timing_failures)
    check(not timing_failures, "race observation failed; see timing-failures.json")
    check(
        not timing_misses, "operation acknowledgement missed its deadline; see deadline-misses.json"
    )
