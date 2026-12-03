"""Check the controller build inputs and B's matched archive independently on the PC."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import unittest

from scripts import ehci_experiment as ex
from scripts import ehci_footprint as footprint
from scripts.ehci_controller import emit_controller, excerpts
from test_attribution_dip import archive, binary


class EHCIInputTests(unittest.TestCase):
    def test_controller_excerpt_retains_arbitrary_bytes_and_line_endings(self):
        data = b"one\r\ntwo\xb4\r\nthree\n"
        digest = hashlib.sha256(data).hexdigest()
        parts = list(excerpts(data, "sample.c", digest, [(2, 3)]))
        self.assertEqual(b"".join(parts), b'#line 2 "d2x/sample.c"\ntwo\xb4\r\nthree\n\n')
        with self.assertRaisesRegex(ValueError, "unexpected controller source"):
            list(excerpts(data.replace(b"\xb4", b"?"), "sample.c", digest, [(2, 3)]))

    @contextmanager
    def public_trees(self):
        name = os.environ.get("EHCI_PUBLIC_SOURCE_TAR")
        if not name:
            self.skipTest("set EHCI_PUBLIC_SOURCE_TAR to the retained public d2x source archive")
        archive_path = Path(name)
        self.assertEqual(
            ex.stock.digest(archive_path),
            "1e935d276ce1bdcb3fd72c04592df37dee71e1a76204a60c84d794d2c5c9686d",
        )
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            original, replacement = work / "original", work / "replacement"
            with tarfile.open(archive_path, "r:gz") as tar:
                self.assertEqual(tar.pax_headers["comment"], ex.stock.REV)
                for member in tar:
                    parts = Path(member.name).parts
                    self.assertEqual(parts[0], "d2x-cios-" + ex.stock.REV)
                    relative = Path(*parts[1:])
                    if not member.isfile() or not any(
                        relative.is_relative_to(area) for area in ex.AREAS
                    ):
                        continue
                    target = original / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(tar.extractfile(member).read())
            pinned = ex.inventory(original)
            original_controller = (original / footprint.EHCI / "tinyehci/ehci.c").read_bytes()
            self.assertEqual(
                hashlib.sha1(
                    b"blob %d\0" % len(original_controller) + original_controller
                ).hexdigest(),
                "7222128aa6bb3664ebe8cf8d70453aa8feff20df",
            )
            self.assertEqual(original_controller[1234], 0xB4)
            shutil.copytree(original, replacement)
            ex.apply_overlay(replacement, pinned)
            yield original, replacement, work

    def test_public_controller_excerpts_and_shared_source_isolation(self):
        with self.public_trees() as (original, replacement, work):
            # Compare the whole ordinary library and DIPP trees, including their scripts.
            for group in ("source/cios-lib", "source/dip-plugin"):
                self.assertEqual(ex.inventory(original / group), ex.inventory(replacement / group))
            self.assertEqual(
                (original / footprint.EHCI / "link.ld").read_bytes(),
                (replacement / footprint.EHCI / "link.ld").read_bytes(),
            )
            emit_controller(original, replacement, work)
            inc = (work / "controller_stock.inc").read_bytes()
            # Build the independent oracle using LF delimiters. Keep CR, all other source
            # bytes and the documented one-based endpoints exactly as they appear on disk.
            expected = bytearray()
            for root, src, first, last in (
                (replacement, "tinyehci/ehci-mem.c", 43, 85),
                (replacement, "tinyehci/ehci.c", 260, 291),
                (original, "tinyehci/ehci.c", 794, 992),
                (original, "tinyehci/ehci.c", 1014, 1079),
                (original, "tinyehci/ehci.c", 1081, 1099),
                (original, "tinyehci/usb.c", 7, 7),
                (original, "tinyehci/usb.c", 229, 233),
                (original, "tinyehci.c", 60, 83),
            ):
                lines = (root / footprint.EHCI / src).read_bytes().split(b"\n")
                expected.extend(f'#line {first} "d2x/{src}"\n'.encode("ascii"))
                for line in lines[first - 1 : last]:
                    expected.extend(line + b"\n")
                expected.extend(b"\n")
            self.assertEqual(inc, expected)

    def test_private_controller_state_layout(self):
        with self.public_trees() as (original, replacement, work):
            source = work / "layout.c"
            # ILP32 compile-only check on the development machine. Compare every
            # software field with its offset in the pinned stock declaration.
            stock_dir = original / footprint.EHCI / "tinyehci"
            header = (stock_dir / "ehci.h").read_text()
            start = header.index("struct ehci_hcd {")
            end = header.index("\n};", start) + 3
            stock_state = header[start:end].replace("struct ehci_hcd {", "struct stock_hcd {", 1)
            fields = (
                "_regs caps regs debug device hcs_params async asyncqh qtds qtd_used "
                "next_statechange command periodic periodic_dma num_port devices ctrl_buffer"
            ).split()
            source.write_text(
                '#include "ehci_types.h"\n#include "ehci.h"\n'
                + stock_state
                + '\n_Static_assert(sizeof(void *) == 4, "ILP32");\n'
                + '_Static_assert(sizeof(struct stock_hcd) == 252, "stock state");\n'
                + '_Static_assert(sizeof(struct ehci_hcd) == 256, "private state");\n'
                + '_Static_assert(_Alignof(struct ehci_hcd) == 8, "private alignment");\n'
                + "".join(
                    f"_Static_assert(__builtin_offsetof(struct ehci_hcd, {f}) == "
                    f'__builtin_offsetof(struct stock_hcd, {f}), "{f}");\n'
                    for f in fields
                )
            )
            # Exclude changes to hardware descriptors and registers elsewhere in the header.
            patched_dir = replacement / footprint.EHCI / "tinyehci"
            aligned = (
                "} __attribute__((aligned(8))); /* EHCI-private state precedes the kept stack. */"
            )
            self.assertEqual((patched_dir / "ehci.h").read_text().replace(aligned, "};"), header)
            subprocess.run(
                [
                    "cc",
                    "-std=gnu11",
                    "-m32",
                    "-ffreestanding",
                    "-fsyntax-only",
                    "-iquote",
                    patched_dir,
                    "-iquote",
                    replacement / "source/cios-lib",
                    source,
                ],
                check=True,
                timeout=10,
            )

    def test_public_controller_transfer_and_sd_retries(self):
        with self.public_trees() as (original, replacement, work):
            emit_controller(original, replacement, work)
            controller = replacement / footprint.EHCI / "tinyehci"
            # Whole post-overlay functions from the same source identities the
            # emitter verified, including the URB entry and the qTD allocator.
            with (work / "controller_transfers.inc").open("xb") as out:
                for name, spans in (
                    ("ehci-mem.c", ((23, 41),)),
                    ("ehci.c", ((32, 37), (294, 666))),
                ):
                    lines = (controller / name).read_bytes().splitlines(keepends=True)
                    for first, last in spans:
                        out.writelines(lines[first - 1 : last])
            binary_path = work / "controller_paths"
            subprocess.run(
                [
                    "cc",
                    "-std=gnu11",
                    "-O2",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-iquote",
                    work,
                    "-iquote",
                    controller,
                    "-iquote",
                    replacement / "source/cios-lib",
                    ex.ROOT / "tests/native_ehci/controller_paths.c",
                    "-o",
                    binary_path,
                ],
                check=True,
                timeout=15,
            )
            subprocess.run([binary_path], check=True, timeout=5)

    def test_private_dispatchers_compile_with_pinned_headers(self):
        # TinyEHCI defines __GNUG__ in C. A later stddef.h can redefine NULL
        # to the G++-only __null, which a validator excerpt would miss.
        with self.public_trees() as (_, replacement, _work):
            ehci = replacement / footprint.EHCI
            subprocess.run(
                [
                    "cc",
                    "-std=gnu89",
                    "-fsyntax-only",
                    "-DND_EHCI_SD_ONLY",
                    "-iquote",
                    ehci,
                    "-iquote",
                    ehci / "tinyehci",
                    "-iquote",
                    replacement / "source/cios-lib",
                    ehci / "loop.c",
                    ehci / "sdhc_local.c",
                ],
                check=True,
                timeout=15,
            )

    def test_public_usb_and_sd_dma_addresses(self):
        with self.public_trees() as (original, replacement, work):
            ehci = replacement / footprint.EHCI
            fixture = ex.ROOT / "tests/native_ehci/ownership"

            def lines(relative, first, last):
                path = original / relative
                return b"".join(path.read_bytes().splitlines(keepends=True)[first - 1 : last])

            def function(relative, signature):
                body = (ehci / relative).read_bytes()
                start = body.index(signature)
                end = body.index(b"\n}", start) + 2
                return body[start:end] + b"\n"

            # Use the post-overlay validators and controller functions. The host
            # supplies the OS cache calls and stops at the filled descriptor.
            header = footprint.EHCI / "tinyehci/ehci.h"
            (work / "dma_source.inc").write_bytes(
                lines(header, 56, 68)
                + lines(header, 111, 142)
                + lines("source/cios-lib/sdhc_server.c", 29, 37)
                + function("loop.c", b"static int valid_usb(")
                + function("sdhc_local.c", b"int nd_valid_sd(")
                + function("usb_os.c", b"dma_addr_t ehci_dma_map_to(")
                + function("usb_os.c", b"dma_addr_t ehci_dma_map_from(")
                + function("tinyehci/ehci.c", b"static int\nqtd_fill(")
                + function("tinyehci/ehci.c", b"s32 ehci_bulk_message(")
            )
            (work / "dma_map.inc").write_bytes(lines(footprint.EHCI / "tinyehci/ehci.c", 533, 538))
            # Post-overlay qh_urb_transaction chooses the first data-buffer address.
            controller = (ehci / "tinyehci/ehci.c").read_bytes().splitlines(keepends=True)
            (work / "dma_buffer.inc").write_bytes(controller[438 - 1])
            binary_path = work / "dma"
            subprocess.run(
                [
                    "cc",
                    "-std=gnu11",
                    "-O2",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-DND_PUBLIC_DMA",
                    "-iquote",
                    fixture,
                    "-iquote",
                    work,
                    "-iquote",
                    ex.MODULE,
                    "-iquote",
                    ehci,
                    fixture / "ownership.c",
                    ex.MODULE / "nd_arena.c",
                    ex.MODULE / "nbd.c",
                    "-o",
                    binary_path,
                ],
                check=True,
                timeout=20,
            )
            subprocess.run([binary_path, "dma"], check=True, timeout=5)

    def test_matched_archive_and_common_objects_precede_page_verdict(self):
        names = footprint.repro.LIB_ORDER

        def obj(name, marker):
            return binary([(".text", bytes([marker, 0]), 6, 2, 0)], [(name, 1, 2, 0x12, 1)])

        def sample(*, replacement=False, stamp=0, sd=0, reverse_index=False, main=0):
            loose = {
                n: footprint.Elf(obj("sym" + str(i), sd if n == "sdhc_server.o" else 0))
                for i, n in enumerate(names)
            }
            members = [(Path(n).name, loose[n].data) for n in names]
            index = [("sym" + str(i), i) for i in range(len(names))]
            if reverse_index:
                index.reverse()
            lib = archive(members, index, stamp)
            objects = {
                "main.o": footprint.Elf(obj("main", main)),
                "start.o": footprint.Elf(obj("start", 0)),
            }
            if replacement:
                objects["sdhc_local.o"] = footprint.Elf(obj("sd_private", 5))
                objects["sdio_local.o"] = footprint.Elf(obj("sdio_private", 6))
            return footprint.matched_inputs(lib, loose, objects)

        clean, evidence = sample()
        self.assertEqual(
            [m[0] for m in evidence["ordered_ordinary_members"]], [Path(n).name for n in names]
        )
        self.assertEqual(len(evidence["ordinary_archive_index"]), len(names))
        ranges = {
            s: {"pages": {"exe": [4096, 8192], "ram": [8192, 12288]}}
            for s in ("physical", "virtual")
        }
        image = {"ranges": ranges}
        self.assertFalse(
            any(
                pages
                for roles in footprint.compare(image, image).values()
                for pages in roles.values()
            )
        )
        for change, failures in (
            ({}, set()),
            ({"stamp": 123}, {"ordinary_archive_bytes"}),
            ({"sd": 1}, {"ordinary_archive_bytes", "ordinary_archive_member_order_and_bytes"}),
            ({"reverse_index": True}, {"ordinary_archive_bytes", "ordinary_archive_symbol_index"}),
            ({"main": 2}, {"common_ehci_object_bytes"}),
        ):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as folder:
                candidate, details = sample(replacement=True, **change)
                self.assertEqual(set(details["ehci_private_sd"]), {"sdhc_local.o", "sdio_local.o"})
                if failures:
                    with self.assertRaisesRegex(
                        ValueError, "ordinary archive or common objects differ"
                    ):
                        footprint.compare_matched_inputs(clean, candidate, Path(folder))
                else:
                    footprint.compare_matched_inputs(clean, candidate, Path(folder))
                report = json.loads((Path(folder) / "matched-inputs.json").read_bytes())
                self.assertEqual(
                    {name for name, passed in report.items() if not passed},
                    failures,
                )
