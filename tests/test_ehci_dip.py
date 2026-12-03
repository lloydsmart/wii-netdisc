"""Ordinary synthetic checks. No experiment inputs, server, emulator or ARM tools."""

import ctypes
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
import zipfile

from scripts import ehci_experiment as ex
from scripts import ehci_footprint as footprint
from scripts import ehci_native as native


class EHCITests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def test_native_host_oracle_checks_nonfirst_section_and_wire_bytes(self):
        # Independent synthetic IPC transcript. This ordinary test never starts
        # the guest, a socket, an ISO writer or the experiment runner.
        case = "section-two"
        header = "574e444530310001000000000000000000000000000000005d1c9ea300000000"
        guest = [
            "ABI 4 4 01020304",
            "PREFLIGHT 1 0 0 0 0 0 1 0 0 1 1 72",
            "DI_INIT 1 1 0 0 0",
            "PREPARE 0 2 2",
            "WFS_OPEN 0",
            "SETTER 1 4 4",
            "READID 1 1 1 1",
            "PARTITION 1",
            "STOP load",
            *(f"HEADER {stage} {header}" for stage in ("wire", "staged", "caller")),
            "WFS_READ 0 32 0 1",
            "WFS_READ 1191182336 2048 -1 0",
            "WFS_READ 16 32 0 1",
            "WFS_READ 1 32769 -1 0",
            "WFS_READ 512 34816 -1 0",
            "WFS_READ 1174994943 5 -1 0",
            "WFS_READ 1174994944 0 0 0",
            "WFS_READ 1073741823 8 0 2",
            "WFS_READ 1174994943 4 0 1",
            "WFS_READ 1 32768 0 3",
        ]
        for stage, word, length in (
            ("partition-discovery", 256, 32),
            ("apploader-header", 384, 32),
            ("apploader-body", 512, 2048),
            ("section-one", 1280, 1536),
            ("section-two", 1792, 1024),
        ):
            ok = stage != "section-two"
            guest.extend(
                (
                    f"LOAD {stage} {word} {length} {1 if ok else -1}",
                    f"WFS_READ {word} {length} {0 if ok else -1} {int(ok)}",
                )
            )
        row = ["RESULT", case, "0", "4", "1", "1", "14"]
        evidence = dict(case=case, admitted=True, observations=[row], guest=guest)
        native.verify_observations(evidence)
        for old, new in (
            ("HEADER staged " + header, "HEADER staged " + header[:-2] + "ff"),
            ("WFS_READ 1191182336 2048 -1 0", "WFS_READ 1191182336 2048 -1 1"),
            ("LOAD section-two 1792 1024 -1", "LOAD section-one 1280 1536 -1"),
            ("WFS_READ 1792 1024 -1 0", "WFS_READ 1792 1024 0 0"),
            ("WFS_OPEN 0", "WFS_OPEN 1"),
            ("WFS_READ 1174994944 0 0 0", "WFS_READ 1174994944 0 -1 0"),
            ("WFS_READ 1174994944 0 0 0", "WFS_READ 1174994944 0 0 1"),
        ):
            with self.subTest(old=old), self.assertRaises(ValueError):
                native.verify_observations(
                    dict(evidence, guest=[new if line == old else line for line in guest])
                )
        with self.assertRaises(ValueError):
            native.verify_observations(
                dict(evidence, observations=[["RESULT", case, "0", "5", "1", "1", "14"]])
            )

    def test_saved_file_lookup_and_extent_are_independent(self):
        library = self.work / "preflight.so"
        # Exercise the fixture's own predicate without the PPC/IOS environment.
        wrapper = """
        #include "disc.h"
        int test_admit(unsigned disc, unsigned dlen, unsigned ffs, unsigned flen, unsigned mode) {
            struct saved_inputs s = {.disc = disc, .ffs = ffs, .disc_length = dlen,
                                     .mode = 4, .device = 1, .known_producer = 1,
                                     .ffs_length = flen, .ffs_mode = mode,
                                     .exclusive = 1, .producers_retired = 1};
            return admit_di(s, 72);
        }
        """
        subprocess.run(
            [
                "gcc",
                "-std=c99",
                "-shared",
                "-fPIC",
                "-Wall",
                "-Werror",
                "-I",
                ex.ROOT / "tests/native_ehci",
                "-x",
                "c",
                "-",
                "-o",
                library,
            ],
            input=wrapper,
            text=True,
            check=True,
        )
        admit = ctypes.CDLL(str(library)).test_admit
        admit.argtypes = [ctypes.c_uint] * 5
        self.assertEqual(admit(1, 0, 1, 0, 0), 1)
        self.assertEqual(admit(2, 12, 2, 72, 0), 1)
        self.assertEqual(admit(1, 0, 2, 72, 1), 0)
        for state in (0, 1, 2, 3, 4):
            for width, index in ((12, 0), (72, 2)):
                for size in (0, width - 1, width, width + 1):
                    args = [1, 0, 1, 0, 0]
                    args[index : index + 2] = state, size
                    with self.subTest(args=args):
                        expected = (state == 1 and size == 0) or (state == 2 and size == width)
                        self.assertEqual(admit(*args), int(expected))

    def test_preflight_refusal_requires_observed_file_status_and_no_di_open(self):
        for file in ("disc", "ffs"):
            for condition, lookup in (
                ("empty", 2),
                ("unreadable", 3),
                ("uncertain", 0),
                ("short", 2),
            ):
                case = f"{condition}-{file}"
                saved = [1, 0, 0, 0, 0, 0, 1, 0, 0, 1, 1, 72]
                index = 0 if file == "disc" else 6
                saved[index] = lookup
                if condition == "short":
                    saved[index + 1] = 11 if file == "disc" else 71
                guest = [
                    "ABI 4 4 01020304",
                    "PREFLIGHT " + " ".join(map(str, saved)),
                    "DI_INIT 0 0 0 0 0",
                    "STOP preflight",
                ]
                evidence = dict(
                    case=case,
                    admitted=True,
                    observations=[["RESULT", case, "0", "0", "0", "0", "0"]],
                    guest=guest,
                )
                with self.subTest(case=case):
                    native.verify_observations(evidence)
                    with self.assertRaises(ValueError):
                        native.verify_observations(
                            dict(evidence, guest=[*guest[:2], "DI_INIT 1 0 0 0 0", guest[-1]])
                        )
                    saved[index] = 1
                    with self.assertRaises(ValueError):
                        native.verify_observations(
                            dict(
                                evidence,
                                guest=[
                                    guest[0],
                                    "PREFLIGHT " + " ".join(map(str, saved)),
                                    *guest[2:],
                                ],
                            )
                        )

    def test_bounded_codec(self):
        program = self.work / "codec"
        subprocess.run(
            [
                "gcc",
                "-std=c99",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-O2",
                "-DNBD_CODEC_UNIT_MAIN",
                "-I",
                ex.MODULE,
                ex.MODULE / "nbd.c",
                ex.ROOT / "tests/native_ehci/nbd_fixture.c",
                "-o",
                program,
            ],
            check=True,
        )
        subprocess.run([program], check=True, timeout=5)

    def test_socket_wrapper_deadlines_and_partial_counts(self):
        fixture = ex.ROOT / "tests/native_ehci"
        program = self.work / "socket-fixture"
        subprocess.run(
            [
                "gcc",
                "-std=c99",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-O2",
                "-iquote",
                fixture / "ownership",
                "-iquote",
                ex.MODULE,
                fixture / "net_fixture.c",
                ex.MODULE / "nd_net.c",
                ex.MODULE / "nbd.c",
                "-o",
                program,
            ],
            check=True,
        )
        # Successful connection with partial/invalid/late socket I/O, then
        # reach the deadline inside each of the 14 startup calls in isolation.
        for expire_on in range(15):
            with self.subTest(expire_on=expire_on):
                subprocess.run([program, str(expire_on), "0"], check=True, timeout=5)
        # Each management service can independently report an IPC or service failure.
        for fault in range(1, 5):
            with self.subTest(fault=fault):
                subprocess.run([program, "0", str(fault)], check=True, timeout=5)

    def test_dma_allocations_and_quarantined_tail(self):
        path = self.work / "arena.so"
        subprocess.run(
            [
                "gcc",
                "-std=c99",
                "-shared",
                "-fPIC",
                "-Wall",
                "-Werror",
                ex.MODULE / "nd_arena.c",
                "-o",
                path,
            ],
            check=True,
        )
        arena = ctypes.CDLL(str(path))
        names = ["window", "edge", "stack", "rx"]
        tail = []
        for n in names:
            accessor = getattr(arena, "nd_ehci_" + n)
            accessor.restype = ctypes.c_void_p
            tail.append(accessor())
        self.assertEqual([p - tail[0] for p in tail], [0, 32768, 33280, 41472])
        self.assertTrue(all(p % 32 == 0 for p in tail))
        ctypes.memset(tail[0], 0x72, 41984)
        allocate = arena.nd_ehci_dma_alloc
        allocate.argtypes = [ctypes.c_int] * 3
        allocate.restype = ctypes.c_void_p
        self.assertIsNone(allocate(4097, 32, 4096))
        self.assertIsNone(allocate(512, 0, 4096))
        start = allocate(4096, 32, 4096)
        self.assertEqual(start % 4096, 0)
        self.assertGreaterEqual(start, tail[0] - 23552)
        end = start + 4096
        for _ in range(10):
            p = allocate(96, 32, 4096)
            self.assertEqual(p, end)
            end = p + 96
        self.assertLessEqual(end, tail[0] - 23552 + 9120)
        while True:
            p = allocate(32, 32, 4096)
            if p is None:
                break
            self.assertEqual(p, end)
            end = p + 32
        self.assertEqual(end, tail[0])
        self.assertIsNone(allocate(1, 32, 4096))
        self.assertEqual(ctypes.string_at(tail[0], 41984), b"r" * 41984)

    def plan(self, side):
        sha = "1" * 64
        p = dict(
            experiment=side,
            merge="1" * 40,
            implementation="2" * 40,
            signer="A" * 40,
            d2x=ex.stock.REV,
            source_manifest=sha,
            image="sha256:" + sha,
            inputs=dict.fromkeys(ex.INPUTS[side], sha),
            tools={k: ["/usr/bin/" + k, sha] for k in ex.TOOLS[side]},
            limit_seconds=20,
            memory_mib=256,
            commands=["python3", "-B", "-m", "scripts.ehci_experiment", "inside", "PLAN_SHA256"],
            scratch=str(self.work),
            kernel="test",
            reviewer="fixture",
            environment="fixture",
            preparation_record=sha,
        )
        if side == "A":
            p.update(
                protocol=ex.NBD,
                nbdkit_revision="fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56",
                guest="ELF32-MSB-PowerPC",
                export="trial.iso",
                iso_bytes=native.SIZE,
                iso_sha256=sha,
                startup_ms=1000,
                operation_us=2000000,
                port=14854,
                sysroot="/opt/ppc",
                sysroot_sha256=sha,
                server_provenance=sha,
            )
        else:
            p.update(
                reference_bytes=1024,
                reference_origin=ex.WII_RELEASE,
                reference_member="d2x-v11-beta3/DIPP.app",
                converter_sha256=sha,
                build_inputs={"stock": sha, "replacement": sha},
            )
            p["inputs"]["r32.tar.gz"] = ex.stock.R32_HASH
        return p

    def test_plans_require_specific_identity_and_inputs(self):
        path = self.work / "plan"
        for side in ("A", "B"):
            plan = self.plan(side)
            path.write_text(json.dumps(plan))
            self.assertEqual(ex.load_plan(path, ex.stock.digest(path)), plan)
            with self.assertRaises(ValueError):
                ex.load_plan(path, "0" * 64)
            for key in ("commands", "inputs", "tools", "implementation"):
                bad = dict(plan, **{key: []})
                path.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    ex.load_plan(path, ex.stock.digest(path))
        plan = self.plan("B")
        plan["inputs"]["replacement.app"] = "2" * 64
        path.write_text(json.dumps(plan))
        with self.assertRaises(ValueError):
            ex.load_plan(path, ex.stock.digest(path))

    def test_a_rejects_first_attempt_server_in_plan_and_provenance(self):
        plan = self.plan("A")
        retired = "45b72f5bd8fc1b475fa130d06c86cd877bf595d5"
        path = self.work / "plan.json"
        path.write_text(json.dumps(dict(plan, nbdkit_revision=retired)))
        with self.assertRaisesRegex(ValueError, "protocol/server revision"):
            ex.load_plan(path, ex.stock.digest(path))

        log = self.work / "nbdkit-build.log"
        log.write_text("synthetic build log\n")
        provenance = self.work / "nbdkit-provenance.json"
        identity = {
            "revision": plan["nbdkit_revision"],
            "pristine": True,
            "server_sha256": plan["tools"]["nbdkit"][1],
            "file_plugin_sha256": plan["tools"]["plugin"][1],
            "build_log_sha256": ex.stock.digest(log),
        }
        provenance.write_text(json.dumps(identity))
        plan["server_provenance"] = ex.stock.digest(provenance)
        ex.server_identity(self.work, plan)

        provenance.write_text(json.dumps(dict(identity, revision=retired)))
        plan["server_provenance"] = ex.stock.digest(provenance)
        with self.assertRaisesRegex(ValueError, "server/file plugin identities"):
            ex.server_identity(self.work, plan)

    def test_page_sets_checked_in_each_address_space(self):
        def image(physical, virtual):
            return {
                "ranges": {
                    key: {"pages": {"exe": [0x1000, hi], "ram": [0x8000, 0x9000]}}
                    for key, hi in (("physical", physical), ("virtual", virtual))
                }
            }

        observed = footprint.compare(image(0x3000, 0x4000), image(0x4000, 0x4000))
        self.assertEqual(
            observed, {"physical": {"exe": [0x3000], "ram": []}, "virtual": {"exe": [], "ram": []}}
        )

    def test_dipp_identity_includes_independent_release_member(self):
        plan = self.plan("B")
        member = plan["reference_member"]
        data = bytes(range(256)) * 4
        archive = self.work / "d2x-v11-beta3.zip"
        with zipfile.ZipFile(archive, "w") as release:
            release.writestr(member, data)
        plan["inputs"][archive.name] = ex.stock.digest(archive)
        for side in ("reference", "stock", "replacement"):
            path = self.work / (side + ".app")
            path.write_bytes(data)
            plan["inputs"][path.name] = ex.stock.digest(path)
        identities = footprint.dipp(plan, self.work)
        self.assertEqual(set(identities["modules"]), {"reference", "stock", "replacement"})
        replacement = self.work / "replacement.app"
        replacement.write_bytes(data[::-1])
        plan["inputs"][replacement.name] = ex.stock.digest(replacement)
        with self.assertRaises(ValueError):
            footprint.dipp(plan, self.work)
        # Agreement between all three local copies cannot replace the official member.
        for name in ("stock.app", "reference.app"):
            (self.work / name).write_bytes(data[::-1])
            plan["inputs"][name] = plan["inputs"][replacement.name]
        with self.assertRaises(ValueError):
            footprint.dipp(plan, self.work)

    def test_recipe_rejects_changed_flags_and_input_order(self):
        tc = Path("/reviewed/r32")
        driver = str(tc / "bin/arm-eabi-gcc")
        names = [
            "loop.o",
            "main.o",
            "start.o",
            "tinyehci.o",
            "usb_os.o",
            "sdhc_local.o",
            "sdio_local.o",
            "nd_arena.o",
            "nd_ios.o",
            "nd_net.o",
            "nbd.o",
        ]
        libdir = self.work / ex.stock.LIB.parent
        ehci = self.work / footprint.EHCI
        libdir.mkdir(parents=True)
        ehci.mkdir(parents=True)
        commands = footprint.recipe(tc, names)
        self.assertIn("-DND_EHCI_SD_ONLY", commands[5])
        self.assertEqual(commands[5][-1], "sdhc_local.c")
        self.assertEqual(commands[6][-3:], ["-o", "sdio_local.o", "sdio_local.c"])
        self.assertTrue(all("-std=gnu99" in command for command in commands[-4:]))
        link = [
            driver,
            *footprint.repro.ARCH,
            "-nostartfiles",
            "-nostdlib",
            "-Wl,-T,link.ld,-Map,ehci-module.map",
            "-Wl,--gc-sections",
            "-Wl,-static",
            *names,
            footprint.repro.LIB,
            "-lgcc",
            "-o",
            "ehci-module.elf.orig",
        ]
        ordinary_recipe = footprint.repro.lib_recipe(tc)
        ordinary_recipe[-1][1] = "rcsD"
        trace = "\n".join(
            [
                "$ g++ stripios_src/main.cpp -o stripios",
                "$ make --trace -C source/cios-lib ARFLAGS=rcsD",
                f"make: Entering directory '{libdir}'",
                *map(shlex.join, ordinary_recipe),
                f"make: Leaving directory '{libdir}'",
                "$ make --trace -C source/ehci-module STRIP=../../stripios",
                f"make: Entering directory '{ehci}'",
                *map(shlex.join, commands),
                shlex.join(link),
                "../../stripios ehci-module.elf.orig ehci-module.elf",
                f"make: Leaving directory '{ehci}'",
            ]
        )
        self.assertEqual(footprint.object_order(trace, driver), names)
        self.assertIn(link, footprint.trace_inputs(self.work, tc, trace, names, False))
        with self.assertRaisesRegex(ValueError, "cios-lib compile/archive order and flags"):
            footprint.trace_inputs(self.work, tc, trace.replace("ar rcsD", "ar rcs"), names, False)
        with self.assertRaises(ValueError):
            footprint.trace_inputs(
                self.work, tc, trace.replace("-DND_EHCI_SD_ONLY", "-DOTHER"), names, False
            )
        with self.assertRaises(ValueError):
            footprint.object_order(
                trace.replace("nbd.o ../cios-lib/cios-lib.a", "../cios-lib/cios-lib.a nbd.o"),
                driver,
            )

    def test_supervisor_observes_stall_and_refuses_early_or_late_child(self):
        def trial(script, name, ms=500):
            return native.supervise(
                [sys.executable, "-u", "-c", script],
                name,
                ms,
                2,
                self.work / (name + str(len(list(self.work.iterdir())))),
            )

        hit = trial(
            'import time;print("STARTING");print("STALL_PORT_POLL");time.sleep(2)', "startup-stall"
        )
        self.assertEqual(hit["milestones"], ["STARTING"])
        self.assertFalse(hit["admitted"])
        with self.assertRaises(ValueError):
            trial('print("STARTING")', "startup-stall")
        with self.assertRaises(ValueError):
            trial('import time;print("STARTING");time.sleep(1);print("ROOT_READY")', "success")
        guest = 'print("ABI 4 4 01020304");print("STARTING");print("STARTED");print("DISPATCH");print("ROOT_READY");import sys;assert sys.stdin.read(1)=="G";print("RESULT success 1 5 1 1 12")'
        self.assertTrue(trial(guest, "success")["admitted"])
