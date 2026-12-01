"""Synthetic ADR 0013 regressions. All binary fixtures are made with host Python."""

from contextlib import ExitStack
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from scripts import rebalance_layout as layout, rebalance_local as local, rebalance_pair as pair
from scripts.attribution_elf import Elf
from scripts.attribution_map import LinkMap
from test_attribution_dip import binary


def image(regions):
    exe, ram = regions["exe"][0], regions["ram"][0]
    top = ram+0x3c500
    note = struct.pack(">13I", 0, 40, 6, 11, 4, 9, exe, 125, 72, 126, 4096, 127, top)
    data = bytearray(64)
    data[12:16] = bytes.fromhex("ffffffff")
    data[16:20] = bytes.fromhex("ffffffff")
    names = b"/dev/usb2\0/dev/sdio/sdhc\0/dev/wnd\0"
    for i, string in enumerate(names.split(b"\0")[:-1]):
        struct.pack_into(">I", data, 4*i, ram+64+names.index(string))
    sections = [(".ios_info_table", note, 6, 1, 0), (".init", b"init", 6, 4, exe),
                (".text", b"text", 6, 4, exe+4), (".data", data, 3, 4, ram),
                (".rodata", names.ljust(64,b"\0"), 2, 4, ram+64),
                (".bss", bytes(top-ram-128), 3, 32, ram+128)]
    symbols = [("$a", exe, 0, 0, 2)]
    groups = {"wbfs.c": [("devFs", 0, 12), ("devFd", 12, 4), ("vector", 128, 32), ("buffer", 160, 36)],
              "plugin.c": [("dispatchLock", 196, 4), ("saveLock", 200, 4), ("continuing", 16, 4),
                           ("driveReady", 204, 4), ("closeDisposition", 208, 4), ("active", 212, 4),
                           ("route", 216, 1), ("config", 220, 28), ("dipCfgState", 248, 12)],
              "frag.c": [("frag_idx", 260, 1280)]}
    for unit, group in groups.items():
        symbols.append((unit, 0, 0, 4, 0xfff1))
        symbols.extend((n, ram+o, size, 1, 4 if o < 64 else 6) for n,o,size in group)
    symbols.extend([("frag_list", ram+1540, 4, 0x11, 6), ("fraglist_data", ram+1544, 240012, 0x11, 6),
                    ("_start", exe, 0, 0x10, 2), ("ios_info_table", 0, 0, 0x10, 1),
                    ("ios_thread_stack", top, 0, 0x10, 6)])
    original = bytearray(binary(sections, symbols, linked=True))
    shoff = struct.unpack_from(">I", original, 32)[0]+96
    original[52:52] = bytes(96)
    struct.pack_into(">III", original, 24, exe, 52, shoff)
    struct.pack_into(">H", original, 44, 3)
    for i in range(1, struct.unpack_from(">H", original, 48)[0]):
        field = shoff+i*40+16
        offset = struct.unpack_from(">I", original, field)[0]
        struct.pack_into(">I", original, field, offset+96)
    struct.pack_into(">I", original, shoff+6*40+4, 8)
    loads = [(1, 148, 0, 0, 52, 52, 5, 4), (1, 200, exe, exe, 8, 8, 5, 4),
             (1, 208, ram, ram, 128, top-ram, 6, 4)]
    original[52:148] = b"".join(struct.pack(">8I", *p) for p in loads)
    ident = bytes.fromhex("7f454c46010201610100000000000000")
    converted = bytearray(struct.pack(">16sHHIIIIIHHHHHH", ident, 2, 40, 1, exe, 52, 0, 0x606, 52, 32, 5, 0, 0, 0))
    converted_loads = [(6, 52, 0, 0, 160, 160, 0xf00000, 4), (4, 212, 160, 160, 52, 52, 0xf00000, 4),
                       (1, 52, 0, 0, 212, 212, 0xf00000, 16384),
                       (1, 264, exe, exe, 8, 8, 0xf00005, 4), (1, 272, ram, ram, 128, top-ram, 0xf00006, 4)]
    converted.extend(b"".join(struct.pack(">8I", *p) for p in converted_loads))
    converted.extend(original[148:336])
    lines = [f"{name} {a:#x} {b-a:#x}" for name,(a,b) in regions.items()]
    lines.append("Linker script and memory map")
    for name, payload, _, _, addr in sections:
        lines.append(f"{name} {addr:#x} {len(payload):#x}")
        if name == ".bss":
            lines.extend([f" .bss {addr:#x} {len(payload)-4096:#x} plugin.o",
                          f" .ios_bss {top-4096:#x} 0x1000 start.o", f" {top:#x} ios_thread_stack"])
        else:
            lines.append(f" {name} {addr:#x} {len(payload):#x} start.o")
        if name == ".init":
            lines.append(f" {exe:#x} _start")
        if name == ".ios_info_table":
            lines.append(" 0x0 ios_info_table")
    return original, converted, "\n".join(lines)+"\n"


def retained_tools(evidence):
    tools = evidence/"dip-sizing/devkitARM"
    (tools/"bin").mkdir(parents=True)
    runtime = tools/"libgcc.a"
    programs = [tools/"bin"/name for name in sorted(pair.repro.REVIEW_TOOLS)]
    for path in [runtime, *programs]:
        path.write_bytes(path.name.encode())
    for program in programs:
        program.chmod(0o700)
    archive = evidence/"dip-sizing-inputs/r32.tar.gz"
    archive.parent.mkdir(exist_ok=True)
    with tarfile.open(archive, "w:gz") as out:
        out.add(tools, arcname="devkitARM")
    witness = dict(libgcc=[str(local.local.EVIDENCE/"dip-sizing/devkitARM/libgcc.a"), pair.stock.digest(runtime)],
                   inspection={str(p.relative_to(tools)): pair.stock.digest(p) for p in programs})
    for side in ("control", "probe"):
        (tools.parent/(side+"-inputs.json")).write_text(json.dumps(witness))
    return runtime, programs, archive


def metadata_object(comment_size=4, comment_flags=0x30, attr_type=0x70000003, duplicate=False):
    sections = [(".comment", bytes(comment_size), comment_flags, 1, 0),
                (".ARM.attributes", bytes(6), 0, 1, 0)]
    data = bytearray(binary(sections + sections[:int(duplicate)]))
    shoff = struct.unpack_from(">I", data, 32)[0]
    struct.pack_into(">I", data, shoff + 2*40 + 4, attr_type)
    return Elf(data)


def verify_metadata_map(metadata, objects, failed):
    # Fills account for the six measured outputs independently of the metadata fixtures.
    raw = re.sub(r"^ \.\S+ (0x\w+) (0x\w+) \S+$", r" *fill* \1 \2",
                 image(layout.REGIONS)[2], flags=re.M) + metadata
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)/"link.map"
        path.write_text(raw)
        pair.verify_placements(path, LinkMap(raw, strict_fills=True), objects, {}, layout.REGIONS, failed)


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.original, self.converted, self.raw = image(layout.REBALANCED)

    def headers(self):
        return layout.converted_headers(self.original, self.converted, layout.REBALANCED)

    def test_layouts_and_full_startup_stack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dip = root/pair.stock.DIP
            dip.parent.mkdir(parents=True)
            for regions in (layout.REGIONS, layout.REBALANCED):
                original, converted, raw = image(regions)
                dip.with_suffix(".elf.orig").write_bytes(original)
                dip.with_suffix(".elf").write_bytes(converted)
                dip.with_suffix(".map").write_text(raw)
                _, spans, _, _ = pair.inspect.layout(dip.with_suffix(".elf.orig"), dip.with_suffix(".map"), regions)
                self.assertEqual(spans["ram"], 0x3c500)
                result = layout.inspect_image(root, raw, LinkMap(raw, regions), regions, 0x1383e480)
                self.assertEqual(result["startup"]["stack_bytes_in_high_page"], 0 if regions == layout.REGIONS else 0x500)
                if regions == layout.REBALANCED:
                    self.assertEqual(result["state"]["symbols"]["buffer"][1], 36)
                    with self.assertRaises(ValueError):
                        pair.inspect.layout(dip.with_suffix(".elf.orig"), dip.with_suffix(".map"))

    def test_converted_headers_payload_and_bounds(self):
        good = self.converted
        for index in (7, 24, 39, 45, 52, 52+32+7, 52+64+31, 52+96+7, 52+96+11,
                      52+96+15, 52+96+19, 52+96+23, 52+96+27, 52+96+31, 212, 265, len(good)-1):
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.converted = good.copy()
                self.converted[index] ^= 1
                self.headers()
        for self.converted in (good[:-1], good+b"\0"):
            with self.assertRaises(ValueError):
                self.headers()

    def test_original_program_header_alignment_and_physical_disagreement(self):
        good = self.original
        for field, value in ((1, 199), (3, 0x13802000), (4, 9), (6, 7), (7, 3)):
            self.original = good.copy()
            struct.pack_into(">I", self.original, 84+field*4, value)
            with self.assertRaises(ValueError):
                self.headers()

    def test_byte_and_page_placement_in_both_spaces(self):
        _, (_, exe, ram), _, _ = self.headers()
        for space in ("virtual", "physical"):
            # Disjoint bytes that would mix roles within one rounded page.
            boundary = exe.virtual+8
            regions = {"exe": (exe.virtual, boundary), "ram": (boundary, ram.virtual+ram.memsz)}
            with self.assertRaises(ValueError):
                layout.placements((exe, ram._replace(**{space: boundary})), regions)
            with self.assertRaises(ValueError):
                layout.placements((exe, ram._replace(**{space: 0x13842000})), layout.REBALANCED)
        with self.assertRaises(ValueError):
            layout.placements((exe._replace(memsz=0x3001), ram), layout.REBALANCED)

    def test_note_fields_entry_map_and_descending_reservation(self):
        entry, loads, _, note = self.headers()
        elf = Elf(self.original, kind=2)
        index = LinkMap(self.raw, layout.REBALANCED)
        for word in (0, 4, 6, 8, 10, 12):
            bad = bytearray(note)
            bad[4*word+3] ^= 1
            with self.assertRaises(ValueError):
                layout.startup(elf, self.raw, index, entry, bad, loads[2], 0x1383f000)
        for raw in (self.raw.replace("0x1000 start.o", "0xffc start.o"), self.raw.replace(" _start", " missing")):
            with self.assertRaises(ValueError):
                layout.startup(elf, raw, LinkMap(raw, layout.REBALANCED), entry, note, loads[2], 0x1383f000)

    def test_state_alignment_device_pointers_and_bss_extent(self):
        _, loads, _, _ = self.headers()
        ram = loads[2]
        elf = Elf(self.original, kind=2)
        table = elf.sections[elf.symtab]
        for name, offset in (("dispatchLock", 1), ("saveLock", 2), ("buffer", 4), ("vector", 16),
                             ("fraglist_data", ram.memsz)):
            index, symbol = next((i,s) for i,s in enumerate(elf.symbols) if s.name == name)
            bad = self.original.copy()
            struct.pack_into(">I", bad, table.offset+16*index+4, symbol.value+offset)
            with self.subTest(name=name), self.assertRaises(ValueError):
                layout.relocated_state(Elf(bad, kind=2), ram, (ram.virtual+ram.memsz-4096, ram.virtual+ram.memsz))
        self.original[ram.offset+3] ^= 1
        with self.assertRaises(ValueError):
            layout.relocated_state(Elf(self.original, kind=2), ram, (ram.virtual+ram.memsz-4096, ram.virtual+ram.memsz))

    def test_map_must_account_for_fills_and_every_section_byte(self):
        _, loads, _, _ = self.headers()
        elf = Elf(self.original, kind=2)
        for raw in (self.raw.replace("0x40 start.o", "0x3c start.o"),
                    self.raw.replace("0x1000 start.o", "0x1000 start.o\n *fill* 0x13803004 0x4")):
            with self.assertRaises(ValueError):
                layout.contributions(elf, LinkMap(raw, layout.REBALANCED), loads)


class PairTests(unittest.TestCase):
    def test_byte_edits_preserve_unrelated_crlf_and_reject_wrong_pins(self):
        before = b"/* preserved */\r\n"+b"".join(a for a,_ in pair.EDITS)+b"}\r\n"
        after = b"/* preserved */\r\n"+b"".join(b for _,b in pair.EDITS)+b"}\r\n"
        with patch.object(pair, "PREIMAGE", hashlib.sha256(before).hexdigest()), \
             patch.object(pair, "POSTIMAGE", hashlib.sha256(after).hexdigest()):
            self.assertEqual(pair.change_script(before), after)
            for data in (before.replace(b"\r\n", b"\n"), before+b" ", after):
                with self.assertRaises(ValueError):
                    pair.change_script(data)
            with patch.object(pair, "POSTIMAGE", "0"*64), self.assertRaises(ValueError):
                pair.change_script(before)

    def test_actual_link_is_inconclusive_pending_review(self):
        for outcome in ("linked-review-required", "control-mismatch", "invalid-evidence", "incomplete-link"):
            self.assertEqual(local.verdict(["outcome", outcome])[0], "inconclusive")
        self.assertEqual(local.verdict(["outcome", "region-overflow"])[0], "failed candidate")

    def test_control_failure_stops_before_selector_extraction(self):
        with tempfile.TemporaryDirectory() as temp, ExitStack() as mocks:
            work = Path(temp)
            prepared = mocks.enter_context(patch.object(pair, "prepare_source"))
            mocks.enter_context(patch.object(pair.stock, "compile_extraction"))
            mocks.enter_context(patch.object(pair.paired, "build_records"))
            mocks.enter_context(patch.object(pair.repro, "verify_source_tree"))
            mocks.enter_context(patch.object(pair, "verify_link", return_value=("", None, [], {})))
            mocks.enter_context(patch.object(pair.stock, "inventory"))
            mocks.enter_context(patch.object(pair.inspect, "layout", return_value=(b"", {}, [], [])))
            mocks.enter_context(patch.object(pair.stock, "digest", return_value="0"*64))
            with self.assertRaises(pair.inspect.ControlMismatch):
                pair.measure(work, {}, pair.repro.Witness())
            self.assertEqual(prepared.call_count, 1)
            self.assertFalse((work/"probe").exists())

    def test_pair_reconciles_both_images_and_retains_projection_changes(self):
        self.listing_pair()

    def test_unusable_stock_listings_stop_before_probe(self):
        for label in ("symbols", "disassembly", "dip.o"):
            for output in ("", "  \n", "banner without records"):
                with self.subTest(label=label, output=output):
                    self.listing_pair(label, output)

    def test_stock_entry_data_directive_stops_before_probe(self):
        self.listing_pair("disassembly", "13800000 <_start>:\n13800000:\te3a00000 \t.word\t0xe3a00000\n")
        self.listing_pair("disassembly", "13800000 <_start>:\n13800004:\te3a00000 \tmov\tr0, #0\n")

    def test_wrong_object_basename_stops_before_probe(self):
        self.listing_pair("dip.o", "/tmp/input/other-dip.o:     file format elf32-bigarm\n"
                          "Contents of section .text:\n 0000 e1a00000\n   0: e1a00000 mov r0, r0\n")

    def listing_pair(self, invalid=None, output=None):
        with tempfile.TemporaryDirectory() as temp, ExitStack() as mocks:
            work = Path(temp)
            (work/"preparation.log").write_text("synthetic")
            journal = pair.paired.Journal(work/"private.jsonl", pair.selector, regions=layout.REBALANCED)

            def compile_image(root, env, log):
                regions = layout.REGIONS if root.name == "control" else layout.REBALANCED
                original, converted, raw = image(regions)
                dip = root/pair.stock.DIP
                dip.parent.mkdir(parents=True)
                dip.with_suffix(".elf.orig").write_bytes(original)
                dip.with_suffix(".elf").write_bytes(converted)
                dip.with_suffix(".map").write_text(raw)
                for name in pair.repro.OBJECTS:
                    (dip.parent/name).write_bytes(binary([(".text", bytes(4), 6, 4, 0)]))

            def listing(root, tools, label, args, elf, journal):
                if label == invalid:
                    return output
                return {"symbols": "13800000 T _start",
                        "disassembly": "13800000 <_start>:\n13800000:\te3a00000 \tmov\tr0, #0\t; 0x0\n"}[label]

            def references(argv, **kwargs):
                name = argv[-1].name
                if name == invalid:
                    return output
                identity = argv[-1] if name == "dip.o" else name
                return f"{identity}:     file format elf32-bigarm\nContents of section .text:\n 0000 e1a00000\n   0: e1a00000 mov r0, r0\n"

            def witness(root, work, trace, side, failed, regions):
                raw = (root/pair.stock.DIP.with_suffix(".map")).read_text()
                return raw, LinkMap(raw, regions), [], {"synthetic": True}

            mocks.enter_context(patch.object(pair, "prepare_source"))
            mocks.enter_context(patch.object(pair.stock, "compile_extraction", side_effect=compile_image))
            mocks.enter_context(patch.object(pair.repro, "verify_source_tree"))
            mocks.enter_context(patch.object(pair, "verify_link", side_effect=witness))
            mocks.enter_context(patch.object(pair.stock, "inventory"))
            mocks.enter_context(patch.object(pair.inspect, "control_identity"))
            mocks.enter_context(patch.object(pair.inspect, "private_listing", side_effect=listing))
            mocks.enter_context(patch.object(pair.subprocess, "check_output", side_effect=references))
            mocks.enter_context(patch.object(layout, "state_origins"))
            if invalid:
                with self.assertRaises(ValueError):
                    pair.measure(work, {}, journal)
                self.assertFalse((work/"probe").exists())
                return
            self.assertEqual(pair.measure(work, {}, journal), 0)
            rows = [json.loads(line) for line in journal.path.read_text().splitlines()]
            self.assertEqual(local.verdict(rows[-1])[0], "inconclusive")
            report = json.loads((work/"probe-layout.json").read_bytes())
            self.assertEqual(report["regions"]["exe"]["occupied"], 8)
            self.assertEqual(sum(row["gap_change"]+row["size_change"] for row in report["projection_changes"]
                                 if row["section"] in (".init", ".text")), 8-8932)

    def test_rebalanced_overflow_keeps_historical_journal_boundary(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            raw = image(layout.REBALANCED)[2]
            raw = raw.replace(".text 0x13800004 0x4", ".text 0x13800004 0x3000")
            path = work/"partial.map"
            path.write_text(raw)
            new = pair.paired.Journal(work/"rebalance", pair.selector, regions=layout.REBALANCED)
            old = pair.selector.journal_at(work/"historical")
            trace = "ld: region `exe' overflowed by 4 bytes"
            rows = pair.inspect.overflow(trace, path, new, layout.REBALANCED)
            self.assertEqual(rows, [("exe", "region", 0x13800000, 0x13803004, 4)])
            new.write("overflow", *rows[0])
            with self.assertRaises(ValueError):
                old.write("overflow", *rows[0])
            with self.assertRaises(ValueError):
                pair.inspect.overflow(trace.replace("4 bytes", "8 bytes"), path, new, layout.REBALANCED)

    def test_review_requires_exact_manifest_pair_and_retained_bytes(self):
        with tempfile.TemporaryDirectory() as temp, ExitStack() as mocks:
            evidence = Path(temp)
            work = evidence/"dip-sizing"
            work.mkdir()
            (work/"probe.log").write_text("synthetic trace")
            plan, digest = dict(tooling="a"*40, snapshot="b"*64), "c"*64
            header = [local.LABEL, plan["tooling"], digest]
            mocks.enter_context(patch.object(local.local, "EVIDENCE", evidence))
            mocks.enter_context(patch.object(local.local, "verify_snapshot"))
            mocks.enter_context(patch.object(local.local, "verify_preparation"))
            shell = mocks.enter_context(patch.object(local.subprocess, "call", return_value=0))
            local.local.save_new(evidence/"consumed.json", header)
            for name in (local.local.JOURNAL, "driver.log", "execution.json"):
                (evidence/name).write_text("synthetic")
            runtime, programs, distribution = retained_tools(evidence)
            mocks.enter_context(patch.object(pair.stock, "R32_HASH", pair.stock.digest(distribution)))
            (evidence/local.local.JOURNAL).write_text('["outcome","linked-review-required"]\n')
            manifest = evidence/"manifest.json"
            local.local.save_new(manifest, dict(pair=header, files=local.inventory()))
            pin = local.stock.digest(manifest)
            for supplied_plan, supplied_manifest in ((digest, "0"*64), ("0"*64, pin)):
                with self.assertRaises(ValueError):
                    local.review(plan, supplied_plan, supplied_manifest)
            self.assertEqual(local.review(plan, digest, pin), 0)
            for path in [runtime, *programs]:
                good = path.read_bytes()
                path.write_bytes(good+b"changed")
                with self.assertRaises(ValueError):
                    local.review(plan, digest, pin)
                path.unlink()
                with self.assertRaises((ValueError, FileNotFoundError)):
                    local.review(plan, digest, pin)
                outside = evidence/"outside"
                outside.write_bytes(good)
                outside.chmod(0o700)
                path.symlink_to(outside)
                with self.assertRaises(ValueError):
                    local.review(plan, digest, pin)
                path.unlink()
                path.write_bytes(good)
                if path in programs:
                    path.chmod(0o700)
            (work/"probe.log").write_text("altered")
            with self.assertRaises(ValueError):
                local.review(plan, digest, pin)
            shell.assert_called_once()

    def test_rebalance_approval_is_distinct_and_consumed_on_interruption(self):
        with tempfile.TemporaryDirectory() as temp, ExitStack() as mocks:
            ev = Path(temp)
            mocks.enter_context(patch.object(local.local, "EVIDENCE", ev))
            mocks.enter_context(patch.object(local.local, "verify_snapshot"))
            mocks.enter_context(patch.object(local.local, "verify_preparation"))
            mocks.enter_context(patch.object(local.local.subprocess, "check_output", return_value=b"packages"))
            builder = mocks.enter_context(patch.object(pair.paired, "prepare_and_measure", side_effect=KeyboardInterrupt))
            plan = dict(tooling="1"*40, snapshot="2"*64, packages=hashlib.sha256(b"packages").hexdigest(),
                        kernel=local.platform.release(), sessions={"implementation": "session-one"})
            digest = "3"*64
            tail = "/"+plan["tooling"]+"/"+digest
            for token in ("approve-one-local-pair"+tail, local.NAMESPACE+tail+"0"):
                with self.assertRaises(ValueError):
                    local.build(plan, digest, token)
            with self.assertRaises(KeyboardInterrupt):
                local.build(plan, digest, local.NAMESPACE+tail)
            self.assertEqual(json.loads((ev/"consumed.json").read_bytes()), [local.LABEL, plan["tooling"], digest])
            with self.assertRaises(FileExistsError):
                local.build(plan, digest, local.NAMESPACE+tail)
            builder.assert_called_once()

    def test_attempted_bss_overflow_requires_complete_extent(self):
        raw = image(layout.REBALANCED)[2]
        lo, end = 0x13803080, 0x13842004
        raw = re.sub(r'^\.bss .*', f'.bss {lo:#x} {end-lo:#x}', raw, flags=re.M)
        raw = re.sub(r'^ \.bss .*', f' .bss {lo:#x} {end-lo-4096:#x} plugin.o', raw, flags=re.M)
        raw = re.sub(r'^ \.ios_bss .*', f' .ios_bss {end-4096:#x} 0x1000 start.o', raw, flags=re.M)
        raw = raw.replace(" .text ", " .glue_7 0x0 0x0 linker stubs\n .text ")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"partial.map"
            path.write_text(raw)
            pair.check_attempted_map(path, LinkMap(raw, layout.REBALANCED), layout.REBALANCED)
            rows = pair.inspect.overflow("ld: region 'ram' overflowed by 4 bytes", path, pair.repro.Witness(), layout.REBALANCED)
            self.assertEqual(rows, [("ram", "region", layout.REBALANCED["ram"][0], end, 4)])
            for bad in (raw+f" *fill* {end:#x} 0x20\n", raw+f" *fill* {end-4:#x} 0x4\n",
                        raw.replace("0x1000 start.o", "0xffc start.o"),
                        raw.replace(".glue_7 0x0", ".other 0x0")):
                path.write_text(bad)
                with self.assertRaises(ValueError):
                    pair.check_attempted_map(path, LinkMap(bad, layout.REBALANCED), layout.REBALANCED)

    def test_zero_length_output_cannot_hide_verified_input_or_fill(self):
        regions = layout.REBALANCED
        limit = regions["ram"][1]
        discarded = " .text.discard 0x0 0x2 plugin.o\n"
        objects = {"plugin.o": Elf(binary([(".text.discard", b"xx", 6, 2, 0), (".comment", b"id", 0, 1, 0)]))}
        raw = "Discarded input sections\n" + discarded + "Memory Configuration\n"
        raw += "".join(f"{name} {lo:#x} {hi-lo:#x}\n" for name, (lo, hi) in regions.items())
        raw += "Linker script and memory map\n"
        for name, lo, size in ((".ios_info_table", 0, 52), (".init", 0x13800000, 4),
                               (".text", 0x13800004, 4), (".data", 0x13803000, 4),
                               (".rodata", 0x13803004, 0), (".bss", 0x13803004, limit-0x13803004+4)):
            raw += f"{name} {lo:#x} {size:#x}\n *fill* {lo:#x} {size:#x}\n"
        raw += f".comment 0x0 0x2\n .comment 0x0 0x2 plugin.o\n.other {limit:#x} 0x0\n"
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"partial.map"

            def verify(contents):
                path.write_text(contents)
                bound = LinkMap(contents, regions, strict_fills=True)
                pair.verify_placements(path, bound, objects, {}, regions, failed=True)

            verify(raw)
            self.assertEqual(pair.inspect.overflow("ld: region 'ram' overflowed by 4 bytes", path,
                                                   pair.repro.Witness(), regions),
                             [("ram", "region", regions["ram"][0], limit+4, 4)])
            moved = raw.replace(discarded, "") + f" .text.discard {limit:#x} 0x2 plugin.o\n"
            for bad in (moved, moved.replace(".other ", "other "),
                        raw + f" *fill* {limit:#x} 0x1\n", raw + " *fill* unreadable\n",
                        raw.replace(discarded, "").replace(" .comment 0x0", " .text.discard 0x0")):
                with self.subTest(tail=bad[-100:]), self.assertRaises(ValueError):
                    verify(bad)

    def test_merged_metadata_map_uses_input_sizes(self):
        raw = (".comment 0x0 0x3\n .comment 0x0 0x4 a.o\n .comment 0x0 0x4 b.o\n"
               ".ARM.attributes 0x0 0x5\n .ARM.attributes 0x0 0x6 a.o\n .ARM.attributes 0x6 0x6 b.o\n")
        obj = metadata_object()
        for failed in (False, True):
            verify_metadata_map(raw, {"a.o": obj, "b.o": obj}, failed)
            for bad, first in ((raw, metadata_object(comment_flags=0x32)), (raw, metadata_object(comment_flags=0)),
                               (raw, metadata_object(attr_type=1)), (raw, metadata_object(duplicate=True)),
                               (raw.replace("0x4 a.o", "0x4 unknown.o"), obj),
                               (raw.replace(".comment 0x0 0x3", ".other 0x0 0x0"), obj),
                               (raw.replace(".comment 0x0 0x3", ".comment 0x0 0x0"), obj),
                               (raw + " *fill* 0x5 0x1\n", obj),
                               (raw.replace(".ARM.attributes 0x6", ".ARM.attributes 0x9"), obj)):
                with self.subTest(failed=failed, contents=bad), self.assertRaises(ValueError):
                    verify_metadata_map(bad, {"a.o": first, "b.o": obj}, failed)

    def test_mixed_merged_metadata_checks_the_contained_contribution(self):
        attrs = ".ARM.attributes 0x0 0x8\n .ARM.attributes 0x0 0x6 a.o\n .ARM.attributes 0x6 0x6 b.o\n"
        comments = ".comment 0x0 0x8\n .comment 0x1 0x4 a.o\n .comment 0x0 0x9 b.o\n"
        objects = {"a.o": metadata_object(), "b.o": metadata_object(comment_size=9)}
        for failed in (False, True):
            verify_metadata_map(attrs, objects, failed)
            valid_comments = comments.replace("0x1 0x4", "0x0 0x4")
            verify_metadata_map(valid_comments, objects, failed)
            for case, raw, first in (
                ("contained attribute offset", attrs.replace("0x0 0x6 a.o", "0x1 0x6 a.o"), objects["a.o"]),
                ("contained comment offset", comments, objects["a.o"]),
                ("contained attribute type", attrs, metadata_object(attr_type=1)),
                ("ambiguous contained comment", valid_comments, metadata_object(duplicate=True)),
                ("contained input from a different section", attrs.replace(" .ARM.attributes 0x0 0x6 a.o",
                 " .comment 0x0 0x4 a.o"), objects["a.o"]),
                ("wrong offset after oversized comment", ".comment 0x0 0x8\n .comment 0x0 0x9 b.o\n"
                 " .comment 0x1 0x4 a.o\n", objects["a.o"]),
                ("unsupported oversized relaxed comment", valid_comments + "  0x9 (size before relaxing)\n",
                 objects["a.o"]),
            ):
                with self.subTest(case=case, failed=failed), self.assertRaises(ValueError):
                    verify_metadata_map(raw, {**objects, "a.o": first}, failed)

    def test_ordinary_and_merged_metadata_conventions(self):
        objects = {f"in{i}.o": metadata_object() for i in range(21)}
        comments = ".comment 0x0 0x3\n .comment 0x0 0x3 in0.o\n  0x4 (size before relaxing)\n"
        comments += "".join(f" .comment 0x0 0x4 in{i}.o\n" for i in range(1, 17))
        attrs = ".ARM.attributes 0x0 0x5\n"
        attrs += "".join(f" .ARM.attributes {6*i:#x} 0x6 in{i}.o\n" for i in range(21))
        for failed in (False, True):
            verify_metadata_map(comments + attrs, objects, failed)
            # A contained relaxed input contributes its original six bytes to the next offset.
            relaxed = attrs.replace("0x6 in0.o\n", "0x4 in0.o\n  0x6 (size before relaxing)\n")
            verify_metadata_map(relaxed, objects, failed)
            # With no oversized input, ordinary nonallocated placement rules apply.
            verify_metadata_map(".ARM.attributes 0x0 0x8\n .ARM.attributes 0x1 0x6 in0.o\n",
                                {"in0.o": metadata_object(attr_type=1)}, failed)

    def test_loose_common_requires_exact_sizes_padding_and_locations(self):
        obj = Elf(binary([], [("word", 4, 4, 0x11, 0xfff2), ("aligned", 16, 4, 0x11, 0xfff2)]))
        objects = {"dip.o": obj}
        base = 0x13803080
        raw = image(layout.REBALANCED)[2].replace("table 0x0", "Allocating common symbols\nword 0x4 dip.o\naligned 0x4 dip.o\nMemory Configuration\ntable 0x0", 1)
        raw = re.sub(r'^ \.bss .*', f' COMMON {base:#x} 0x14 dip.o\n {base:#x} word\n {base+16:#x} aligned', raw, flags=re.M)

        def verify(raw, objects):
            pair.verify_common_allocations(LinkMap(raw, layout.REBALANCED), objects, objects, {}, loose_owners=set(objects))
        verify(raw, objects)
        for bad in (raw.replace("0x14 dip.o", "0x40 dip.o"), raw.replace("aligned 0x4 dip.o\n", ""),
                    raw.replace(f" {base+16:#x} aligned", ""), raw.replace(f"{base+16:#x} aligned", f"{base+4:#x} aligned")):
            with self.assertRaises(ValueError):
                verify(bad, objects)
        single = {"dip.o": Elf(binary([], [("word", 4, 4, 0x11, 0xfff2)]))}
        raw = raw.replace("aligned 0x4 dip.o\n", "").replace(f" {base+16:#x} aligned\n", "").replace("0x14 dip.o", "0x4 dip.o")
        verify(raw, single)
        with self.assertRaises(ValueError):
            verify(raw.replace(f"COMMON {base:#x} 0x4", f"COMMON {base:#x} 0x40"), single)

    def test_documented_host_admission_precedes_docker_and_invocation_log(self):
        repo = pair.stock.ROOT
        rev = "1"*40
        blocks = re.findall(r"^```bash\n(.*?)^```$", (repo/"research/dip-rebalance-sizing.md").read_text(), re.M | re.S)
        preamble = blocks[0].split("run_pair prepare")[0]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            root = home/".local/state/wii-netdisc"/local.ROOT_NAME
            inputs = root/"evidence/dip-sizing-inputs"
            for directory in (root, root/"evidence", inputs, root/"replays"):
                directory.mkdir(mode=0o700, parents=True)
            project = root/"project"
            shutil.copytree(repo/"scripts", project/"scripts", ignore=shutil.ignore_patterns("__pycache__"))
            fixture = Path("tests/native_selector/fixture.c")
            (project/fixture.parent).mkdir(parents=True)
            shutil.copyfile(repo/fixture, project/fixture)
            evidence = root/"evidence"
            _, _, dist = retained_tools(evidence)
            for name in (*local.PREP_RECORDS, "kernel.txt", "packages.txt", "selected.tar"):
                (inputs/name).write_text("synthetic\n")
            for name in ("provision.log", "retrieve.log"):
                (inputs/name).write_text("local exit 0\n")
            (inputs/"kernel.txt").write_text(local.platform.release()+"\n")
            (inputs/"image.id").write_text(local.IMAGE)
            pins = project/"scripts/stock_dip_build.py"
            pins.write_text(pins.read_text().replace(pair.stock.R32_HASH, pair.stock.digest(dist)).replace(
                pair.stock.SOURCE_HASH, pair.stock.digest(inputs/"selected.tar")))
            with tarfile.open(root/"project.tar", "w", pax_headers={"comment": rev}) as archive:
                for path in project.iterdir():
                    archive.add(path, arcname=path.name)

            commands = home/"bin"
            commands.mkdir()
            calls = home/"docker.calls"
            for name, body in {
                "git": """shift
case "$1" in
cat-file|diff) exit 0 ;;
rev-list|rev-parse) echo "$REV" ;;
show) cat "$MODEL/project/${2#*:}" ;;
archive) cat "$MODEL/project.tar" ;;
*) exit 98 ;;
esac""",
                "docker": 'case "$*" in *retrieval-ca*|*--cacert*) exit 97 ;; esac\necho "$1" >> "$CALLS"\nif [ "$1" = image ]; then echo "linux/amd64 $IMAGE"; fi',
            }.items():
                command = commands/name
                command.write_text("#!/bin/sh\n"+body+"\n")
                command.chmod(0o700)
            env = dict(os.environ, HOME=str(home), MODEL=str(root), REV=rev, CALLS=str(calls),
                       IMAGE=local.IMAGE, PYTHONPATH=str(project), PATH=str(commands)+":"+os.defpath)
            subprocess.run(["python3", "-BsP", "-m", "scripts.rebalance_local", "freeze", root, rev, "writer", "reader"],
                           env=env, check=True)
            planfile = root/"plan.json"
            raw = planfile.read_bytes()
            digest = pair.stock.digest(planfile)
            token = f"{local.NAMESPACE}/{rev}/{digest}"
            def launch(mode, session, approval, valid=False):
                reader = session if mode == "review" else "reader"
                writer = session if mode == "build" else "writer"
                log_count = len(list(root.glob("build-invocation.*")))
                before = calls.read_text() if calls.exists() else ""
                result = subprocess.run(["bash", "-c", preamble+blocks[1 if mode == "build" else 2]], env=env,
                                        text=True, input=f"{rev}\n{writer}\n{reader}\n{approval}\n", capture_output=True)
                self.assertEqual(result.returncode == 0, valid, result.stderr)
                self.assertEqual(calls.read_text() if calls.exists() else "", before+("image\nrun\n" if valid else ""))
                self.assertEqual(len(list(root.glob("build-invocation.*"))), log_count+int(valid and mode == "build"))
            launch("build", "writer", "wrong")
            launch("build", "reader", token)
            old_root = root.with_name("adr0013-pair-001")
            old_rev = "2"*40
            old_plan = json.loads(raw) | {"scratch": str(old_root), "mounts": local.mounts_for(old_root),
                                          "tooling": old_rev}
            old_bytes = json.dumps(old_plan).encode()
            old_token = f"{local.NAMESPACE}/{old_rev}/{hashlib.sha256(old_bytes).hexdigest()}"
            launch("build", "writer", old_token)
            planfile.write_bytes(old_bytes)
            launch("build", "writer", old_token)
            planfile.write_bytes(raw+b" ")
            launch("build", "writer", token)
            planfile.write_bytes(raw)
            for change in ({"experiment": "other"}, {"tooling": old_rev}, {"scratch": str(old_root)},
                           {"inputs_identity": [0, 0]}, {"tools.txt": None}):
                planfile.write_text(json.dumps(json.loads(raw) | change))
                launch("build", "writer", f"{local.NAMESPACE}/{rev}/{pair.stock.digest(planfile)}")
            planfile.write_bytes(raw)
            saved = evidence/"saved-inputs"
            inputs.rename(saved)
            shutil.copytree(saved, inputs)
            launch("build", "writer", token)
            inputs.rename(evidence/"replacement")
            saved.rename(inputs)
            launch("build", "writer", token, valid=True)
            self.assertFalse((evidence/"consumed.json").exists())
            header = [local.LABEL, rev, digest]
            for name in (local.local.JOURNAL, "driver.log", "execution.json", "consumed.json"):
                (evidence/name).write_text(json.dumps(header))
            manifest = evidence/"manifest.json"
            manifest.write_text(json.dumps(dict(pair=header, files=local.inventory(evidence))))
            seal = pair.stock.digest(manifest)
            launch("build", "writer", token)
            launch("review", "reader", "wrong")
            launch("review", "writer", seal)
            launch("review", "writer", seal)
            planfile.write_bytes(raw+b" ")
            launch("review", "reader", seal)
            planfile.write_bytes(raw)
            launch("review", "reader", seal, valid=True)


class RetrievalTrustTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.root = self.home/".local/state/wii-netdisc"/local.ROOT_NAME
        self.launcher = pair.stock.ROOT/"scripts/rebalance_local.sh"
        self.rev = "1"*40
        self.bundle = self.home/"bundle with space.pem"
        commands = self.home/"bin"
        commands.mkdir()
        self.env = dict(os.environ, PATH=str(commands)+":"+os.defpath, HOME=str(self.home),
                        REV=self.rev, IMAGE=local.IMAGE)
        programs = {
            "id": "echo 1000",
            "git": """if [ "$1" = --no-replace-objects ]; then shift; fi
case "$1" in
rev-parse|rev-list|get-tar-commit-id) echo "$REV" ;;
diff|archive|show) exit 0 ;;
*) exit 1 ;;
esac""",
            "tar": "exit 0",
            "docker": """echo "$1" >> "$HOME/docker.calls"
case "$1" in
version) echo fixture ;;
image) printf '[{"Id":"%s","Os":"linux","Architecture":"amd64"}]' "$IMAGE" ;;
run) printf '%s\\n' "$@" > "$HOME/args"; cat > "$HOME/retrieve"; exit 77 ;;
*) exit 1 ;;
esac""",
        }
        for name, script in programs.items():
            path = commands/name
            path.write_text("#!/bin/sh\n"+script+"\n")
            path.chmod(0o700)

    def launch(self, *extra):
        return subprocess.run(["bash", self.launcher, "prepare", self.rev, "writer", "reader", *extra],
                              cwd=self.home, env=self.env, capture_output=True).returncode

    def test_prepare_exclusively_reserves_pair_002(self):
        old = self.root.with_name("adr0013-pair-001")
        (old/"evidence").mkdir(parents=True)
        spent = old/"evidence/consumed.json"
        spent.write_bytes(b"spent fixture")
        self.assertEqual(self.root.name, "adr0013-pair-002")
        self.root.mkdir()
        self.assertNotEqual(self.launch(), 0)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertFalse((self.home/"docker.calls").exists())
        self.root.rmdir()  # Release the synthetic reservation for the fresh-path case.
        self.assertEqual(self.launch(), 77)  # Docker stand-in reached retrieval.
        self.assertIn(f"type=bind,src={self.root}/evidence/dip-sizing-inputs,dst=/inputs",
                      (self.home/"args").read_text().splitlines())
        self.assertEqual(set(old.rglob("*")), {old/"evidence", spent})
        self.assertEqual(spent.read_bytes(), b"spent fixture")

    def test_prepare_rejects_invalid_bundle_before_reservation(self):
        self.bundle.write_text("fixture")
        pin = pair.stock.digest(self.bundle)
        for args in ((self.bundle,), ("", pin), (self.bundle, "invalid"), (self.bundle, "0"*64),
                     (self.home/"missing", pin), (self.home, pin)):
            with self.subTest(args=args):
                self.assertNotEqual(self.launch(*args), 0)
                self.assertFalse(self.root.exists())
                self.assertFalse((self.home/"docker.calls").exists())

    def release_step(self, supplemental, changed=False):
        pin = pair.stock.digest(self.bundle) if supplemental else "default"
        self.assertEqual(self.launch(*([self.bundle, pin] if supplemental else [])), 77)
        argv = (self.home/"args").read_text().splitlines()
        self.assertEqual(argv[-1], pin)
        ca_mount = f"type=bind,src={self.bundle},dst=/run/retrieval-ca.pem,readonly,bind-recursive=disabled"
        self.assertEqual([arg for arg in argv if "retrieval-ca" in arg], [ca_mount] if supplemental else [])
        script = (self.home/"retrieve").read_text()
        # Run the captured container script with synthetic mount targets and no network commands.
        script = script.replace("/run/retrieval-ca.pem", str(self.home/"mounted"))
        script = script.replace("/tmp/retrieval-ca.pem", str(self.home/"snapshot"))
        script = script.replace("/etc/ssl/certs/ca-certificates.crt", str(self.home/"base"))
        if supplemental:
            (self.home/"mounted").write_bytes(b"changed" if changed else self.bundle.read_bytes())
        prefix = """git() {
  if [[ "$*" == *"--format="* ]]; then
    echo '33ad1eeeb8f562df99e7d7ca428fdd36e0e31be7 b8e661b6535beb1d777ac21d25d25623bb5f0668 1742677801'
  fi
}
curl() { printf '%s\\n' "$@" > curl.args; }
"""
        result = subprocess.run(["bash", "-seuC", "--", pin], cwd=self.home, env=self.env,
                                input=prefix+script, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        args = self.home/"curl.args"
        if changed:
            self.assertFalse(args.exists())
            self.assertNotIn("release download trust:", result.stdout)
            return
        curl = args.read_text().splitlines()
        ca = ["--cacert", str(self.home/"snapshot")] if supplemental else []
        self.assertEqual(curl[:6+len(ca)], ["-q", "-fLsS", "--proto", "=https", "--proto-redir", "=https", *ca])
        self.assertNotIn("-k", curl)
        self.assertNotIn("--insecure", curl)
        for name, digest in (("selected.tar", pair.stock.SOURCE_HASH), ("r32.tar.gz", pair.stock.R32_HASH)):
            self.assertIn(digest+"  "+name, script)
            self.assertIn(name+": FAILED", result.stdout)
        return result.stdout

    def test_default_release_trust(self):
        self.assertIn("release download trust: default", self.release_step(False))

    def test_changed_mounted_bundle_stops_before_curl(self):
        self.bundle.write_bytes(b"approved bytes")
        self.release_step(True, changed=True)

    def test_supplemental_release_trust(self):
        certs = []
        for name in ("base", "additional"):
            cert = self.home/name
            subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                            "-nodes", "-subj", "/CN="+name, "-addext", "basicConstraints=critical,CA:TRUE",
                            "-keyout", os.devnull, "-out", cert], check=True, capture_output=True)
            certs.append(cert.read_bytes())
        self.bundle.write_bytes(b"".join(certs))
        der = subprocess.check_output(["openssl", "x509", "-in", self.home/"additional", "-outform", "DER"])
        self.assertIn("release download trust: supplemental bundle-sha256 "+pair.stock.digest(self.bundle)
                      +" root-der-sha256 "+hashlib.sha256(der).hexdigest(), self.release_step(True))
