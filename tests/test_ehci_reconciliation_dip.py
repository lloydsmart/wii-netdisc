"""Stock EHCI reconciliation with synthetic ELF, archive and GNU ld map records."""

from dataclasses import replace
import unittest

from scripts import attribution_archive as ar
from scripts import ehci_footprint as footprint
from scripts import rebalance_layout as layout
from scripts.attribution_elf import Elf
from scripts.attribution_map import Contribution, LinkMap
from test_attribution_dip import archive, binary
from test_rebalance_dip import image


MEMBER = "cios-lib.a(rijndael.o)"
LOOSE = "tinyehci.o"
# Allocation table order, sizes and alignment from the first stock EHCI link.
DISCARDED = {"fkey": 480, "Nb": 4, "fi": 24, "Nk": 4, "rkey": 480, "ri": 24, "Nr": 4}
RETAINED = {"_old_udd": 22, "__usbfd": 164, "_ehci": 252}


def declarations(symbols):
    return [(name, 4, size, 0x11, 0xFFF2) for name, size in symbols.items()]


class CommonTests(unittest.TestCase):
    def setUp(self):
        self.base = 0x13799344
        member = binary(
            [(".text.aes", b"code", 6, 4, 0)], [("aes", 0, 4, 0x12, 1), *declarations(DISCARDED)]
        )
        self.archive = ar.Archive(
            archive([("rijndael.o", member)], [(n, 0) for n in Elf(member).definitions])
        )
        self.objects = {LOOSE: Elf(binary([], [("aes", 0, 0, 0x10, 0), *declarations(RETAINED)]))}
        self.rows = [
            "Archive member included because of file (symbol)",
            f"{MEMBER} {LOOSE} (aes)",
            "Allocating common symbols",
            *(f"{name} {size:#x} {MEMBER}" for name, size in DISCARDED.items()),
            *(f"{name} {size:#x} {LOOSE}" for name, size in RETAINED.items()),
            "Discarded input sections",
            f" .text.aes 0x0 0x4 {MEMBER}",
            f" COMMON 0x0 0x3fc {MEMBER}",
            "Memory Configuration",
            "table 0x0 0x4000",
            "exe 0x13780000 0x5000",
            "ram 0x13785000 0x24000",
            "Linker script and memory map",
            ".init 0x13780000 0x14",
            ".text 0x13780020 0x10",
            ".bss 0x13785000 0x174fc",
            f" COMMON {self.base:#x} 0x1b8 {LOOSE}",
            " 0x13799344 _old_udd",
            " 0x1379935c __usbfd",
            " 0x13799400 _ehci",
        ]

    def verify(self, raw):
        m = LinkMap(raw, footprint.REGIONS, strict_fills=True)
        libraries = {"cios-lib.a": self.archive}
        selected = ar.selection_evidence(m, self.objects, libraries)
        all_inputs = self.objects | selected
        return ar.verify_common_allocations(
            m, all_inputs, all_inputs, libraries, loose_owners=set(self.objects)
        )

    def test_allocation_table_includes_discarded_and_retained_common(self):
        storage = self.verify("\n".join(self.rows))
        self.assertEqual(
            storage,
            dict.fromkeys(DISCARDED)
            | {
                "_old_udd": (self.base, 22),
                "__usbfd": (self.base + 24, 164),
                "_ehci": (self.base + 188, 252),
            },
        )
        linked = [(name, *storage[name], 0x11, 1) for name in RETAINED]

        def check(symbols):
            ar.verify_linked_common(
                Elf(binary([(".bss", b"", 3, 4, self.base)], symbols, linked=True), kind=2), storage
            )

        check(linked)
        for bad in (linked[1:], linked + [("Nb", self.base, 4, 0x11, 1)], linked + [linked[0]]):
            with self.assertRaises(ValueError):
                check(bad)

    def test_reject_inconsistent_common_records(self):
        raw = "\n".join(self.rows)
        for old, new in (
            ("0x0 0x3fc", "0x0 0x3f8"),
            ("0x0 0x3fc", "0x4 0x3fc"),
            (f"Nb 0x4 {MEMBER}", ""),
            (f"Nb 0x4 {MEMBER}", f"Nb 0x8 {MEMBER}"),
            (f"Nb 0x4 {MEMBER}", f"Nb 0x4 {LOOSE}"),
            ("fkey 0x1e0", "unknown 0x1e0"),
            (f" COMMON 0x0 0x3fc {MEMBER}", ""),
            ("\nMemory Configuration", "\n 0x0 Nb\nMemory Configuration"),
            (" 0x13799400 _ehci", ""),
            ("0x13799344 0x1b8", "0x13799345 0x1b8"),
            (" 0x13799400 _ehci", " 0x13799400 _ehci\n *fill* 0x13799348 0x4"),
            (" 0x13799400 _ehci", f" 0x13799400 _ehci\n COMMON 0x13799600 0x3fc {MEMBER}"),
        ):
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                self.verify(raw.replace(old, new))
        self.objects["other.o"] = Elf(binary([], declarations({"fkey": 480})))
        with self.assertRaises(ValueError):
            self.verify(raw)

    def test_loose_discard_uses_same_allocation_evidence(self):
        raw = "\n".join(self.rows)
        raw = raw[: raw.index(f" COMMON {self.base:#x}")] + "\n"
        raw = raw.replace(
            "Memory Configuration", f" COMMON 0x0 0x1b8 {LOOSE}\nMemory Configuration"
        )
        self.assertEqual(self.verify(raw), dict.fromkeys(DISCARDED | RETAINED))
        with self.assertRaises(ValueError):
            self.verify(raw.replace(f"0x1b8 {LOOSE}", "0x1b8 other.o"))


class LayoutTests(unittest.TestCase):
    def test_readonly_merged_strings_require_matching_input_bytes_and_flags(self):
        orig, converted, raw = image(layout.REBALANCED)
        _, loads, _, _ = layout.converted_headers(orig, converted, layout.REBALANCED)
        elf = Elf(orig, kind=2)
        i = next(i for i, s in enumerate(elf.sections) if s.name == ".rodata")
        sec = elf.sections[i] = replace(elf.sections[i], flags=0x32, stride=1)
        m = LinkMap(raw, layout.REBALANCED)
        data = elf.payload(i)
        obj = Elf(binary([(".rodata", data, 0x32, 1, 0)]))
        obj.sections[1] = replace(obj.sections[1], stride=1)

        def check():
            return layout.contributions(elf, m, loads, string_inputs={"start.o": obj})

        check()
        for flags, stride in ((0x33, 1), (0x36, 1), (0x32, 2)):
            elf.sections[i] = replace(sec, flags=flags, stride=stride)
            with self.assertRaises(ValueError):
                check()
        elf.sections[i] = sec
        obj.sections[1] = replace(obj.sections[1], flags=2)
        with self.assertRaises(ValueError):
            check()
        obj.sections[1] = replace(obj.sections[1], flags=0x32)
        obj.data = obj.data.replace(data, b"X" + data[1:])
        with self.assertRaises(ValueError):
            check()

    def test_stock_stack_checks_object_map_and_end_of_ram(self):
        obj = Elf(binary([(".ios_bss", bytes(12288), 2, 1, 0)]))
        obj.sections[1] = replace(obj.sections[1], kind=8)
        m = LinkMap(
            "\n".join(
                [
                    "table 0x0 0x4000",
                    "exe 0x13780000 0x5000",
                    "ram 0x13785000 0x24000",
                    "Linker script and memory map",
                    ".init 0x13780000 0x14",
                    ".text 0x13780020 0x10",
                    ".bss 0x13785140 0x173bc",
                    " .ios_bss 0x137994fc 0x3000 start.o",
                ]
            ),
            footprint.REGIONS,
        )
        ram = layout.Segment(1, 0, 0x13785000, 0x13785000, 300, 95484, 6, 4)
        top = ram.virtual + ram.memsz
        footprint.verify_stack("stock", top, ram, obj, m)
        for side, end in (("replacement", top), ("stock", top - 4), ("stock", top - 2)):
            with self.assertRaises(ValueError):
                footprint.verify_stack(side, end, ram, obj, m)
        m.inputs = [Contribution(".bss", ".ios_bss", top - 12284, 12288, "start.o")]
        with self.assertRaises(ValueError):
            footprint.verify_stack("stock", top, ram, obj, m)
