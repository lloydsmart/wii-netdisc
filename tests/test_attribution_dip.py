"""Synthetic private ELF, ar and GNU map witnesses. No cross-tool invocation."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import struct
import sys
import tarfile
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from scripts import attribution_archive as ar
from scripts import attribution_elf as elf
from scripts import attribution_map as maps
from scripts import attribution_publication as public
from scripts import attribution_reproduction as repro
from scripts import selector_footprint_attribution as collect

RUN = ["run", 1, repro.MEASURED, "1"*40, 123, 1]
GATES = list(elf.ROLES.values())
MEMORY = "table 0x0 0x4000\nexe 0x13800000 0x2000\nram 0x13802000 0x40000\n"
ORIGIN = maps.ORIGIN


def binary(sections, symbols=(), relocations=(), linked=False):
    """Construct actual section/symbol/REL tables, preserving repeated and empty names."""
    data = bytearray(52)
    headers = [(0,)*10]
    names = bytearray(b"\0")
    strings = bytearray(b"\0")

    def string(table, name):
        start = len(table)
        table.extend(name.encode("ascii")+b"\0")
        return start

    def section(name, kind, flags, content, link=0, info=0, align=1, stride=0, address=0):
        headers.append((string(names, name), kind, flags, address, len(data), len(content), link, info, align, stride))
        data.extend(content)

    for name, payload, flags, align, addr in sections:
        section(name, 1, flags, payload, align=align, address=addr)
    syms = bytearray(16)
    for name, value, size, info, idx in symbols:
        syms.extend(struct.pack(">IIIBBH", string(strings, name), value, size, info, 0, idx))
    symtab = len(headers)
    section(".symtab", 2, 0, syms, link=symtab+1, info=1+sum(info >> 4 == 0 for _,_,_,info,_ in symbols), stride=16)
    section(".strtab", 3, 0, strings)
    for target, entries in relocations:
        explicit = bool(entries and len(entries[0]) == 4)
        fmt = ">IIi" if explicit else ">II"
        payload = b"".join(struct.pack(fmt, site, s << 8 | kind, *addend) for site, s, kind, *addend in entries)
        section(".rela.text" if explicit else ".rel.text", 4 if explicit else 9, 0, payload,
                link=symtab, info=target, stride=struct.calcsize(fmt))
    names_index = len(headers)
    start = string(names, ".shstrtab")
    headers.append((start, 3, 0, 0, len(data), len(names), 0, 0, 1, 0))
    data.extend(names)
    shoff = len(data)
    for header in headers:
        data.extend(struct.pack(">10I", *header))
    data[:7] = b"\x7fELF\x01\x02\x01"
    struct.pack_into(">HHIIIIIHHHHHH", data, 16, 2 if linked else 1, 40, 1, 0, 0, shoff, 0,
                     52, 32 if linked else 0, 0, 40, len(headers), names_index)
    return bytes(data)


def code_object(role=0, duplicate=False, incomplete=False):
    # Two Thumb calls, one data relocation, one plain jump, PC-relative literal and mapped data.
    body = bytes.fromhex("f7fffffe f7fffffe 00000000 e000 4801 00000000 00000000")
    syms = [("$t", 0, 0, 0, 1), ("$d", 16, 0, 0, 1), ("command", 1, 24, 2, 1),
            ("private.helper.42", 1, 12, 2, 1), ("", 13, 0, 2, 1),
            (GATES[0], 0, 0, 0x10, 0), (GATES[1], 0, 0, 0x10, 0)]
    calls = [(0, 6+role, 10), (4, 7, 10), (8, 6, 2), (12, 6, 102)]
    if duplicate:
        calls.append(calls[0])
    if incomplete:
        calls[0] = (0, 6+role, 200)
    return binary([(".text.secret", body, 6, 32, 0), (".text.empty", b"", 6, 1, 0),
                   (".text.discard", b"xx", 6, 2, 0)], syms, [(1, calls)])


def gate_object(*, data_definition=False, commons=(), local_symbols=()):
    symbols = [("$t",0,0,0,1), *local_symbols, *[(gate,2*i+1,2,0x11 if data_definition else 0x12,1)
                                 for i,gate in enumerate(GATES)]]
    return binary([(".text.member",bytes(4),6,2,0)], [*symbols, *commons])


def archive(members, index, stamp=0):
    def entry(name, payload):
        header = f"{name:<16}{stamp:<12}{0:<6}{0:<6}{644:<8}{len(payload):<10}`\n".encode()
        return header + payload + b"\n"*(len(payload)%2)
    names = b"".join(n.encode()+b"\0" for n,_ in index)
    dummy = entry("/", struct.pack(">I", len(index))+bytes(4*len(index))+names)
    long_names = bytearray()
    labels = []
    for name, _ in members:
        if len(name) > 15:
            labels.append("/"+str(len(long_names)))
            long_names.extend(name.encode()+b"/\n")
        else:
            labels.append(name+"/")
    body = bytearray(entry("//", long_names) if long_names else b"")
    offsets = []
    for label, (_, payload) in zip(labels, members):
        offsets.append(8+len(dummy)+len(body))
        body.extend(entry(label, payload))
    payload = struct.pack(">I", len(index))+b"".join(struct.pack(">I", offsets[i]) for _,i in index)+names
    return b"!<arch>\n"+entry("/", payload)+body


def layout(size, *, section=".text.secret", amount=24, extra="", selection=""):
    return (selection+"Discarded input sections\n .text.discard 0x0 0x2 plugin.o\n"+
            "Memory Configuration\n"+MEMORY+"Linker script and memory map\n"+
            f".init {ORIGIN:#x} 0x14\n .init {ORIGIN:#x} 0x14 start.o\n"+
            f".text {ORIGIN+32:#x} {size-32:#x}\n {section}\n"
            f"                {ORIGIN+32:#x} {amount:#x} plugin.o\n"+extra)


def test_objects(role=0):
    start = elf.Elf(binary([(".init", bytes(20), 6, 4, 0)]))
    return ({"plugin.o": elf.Elf(code_object(role)), "start.o": start, "selected": elf.Elf(gate_object())},
            {"plugin.o": "plugin", "start.o": "other-dip", "selected": "cios-lib"})


class AttributionTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def accounts(self):
        checks = {name: "pass" for name in public.CHECKS if not name.endswith("-reconstruction")}
        rows = [RUN] + [["check", k, v] for k,v in sorted(checks.items())]
        rows.extend([["control", "original-elf", collect.inspect.STOCK_ELF],
                     ["control", "normalised-map", collect.inspect.STOCK_MAP]])
        for side, size, role in (("stock",6708,0), ("selector",8932,1)):
            objects, owners = test_objects(role)
            obj = objects["plugin.o"]
            rows.extend([["span", side, "exe", size], ["span", side, "ram", (246912,246976)[role]],
                         ["object-id", side, "wbfs", 2, hashlib.sha256(b"xx").hexdigest()],
                         ["object-id", side, "plugin", len(obj.data),
                                                      hashlib.sha256(obj.data).hexdigest()]])
            extra = (f" .glue_7 {ORIGIN+56:#x} 0x4 linker stubs\n"
                     f" *fill* {ORIGIN+60:#x} 0x2 00\n")
            data, limited = maps.account(side, maps.LinkMap(layout(size, extra=extra)), objects, owners)
            self.assertTrue(limited)
            rows.extend(data)
        return rows+[public.terminal(checks, True)]

    def test_symbols_scoped_aliases_and_thumb_offsets(self):
        rows = self.accounts()
        for side in ("stock", "selector"):
            syms = [r[4:] for r in rows if r[:4] == ["symbol",side,"plugin",1]]
            self.assertEqual(syms, [[3,"command","reviewed",0,24], [4,None,"other",0,12], [5,None,"unnamed",12,0]])
        exclusive, shared, unknown = maps.function_ranges(rows, "selector", {("plugin","command")})
        self.assertEqual((exclusive, shared), ([(44,56)], [(32,44)]))
        rows = copy.deepcopy(rows)
        next(r for r in rows if r[:5] == ["symbol","selector","plugin",1,4])[-1] = None
        self.assertEqual(maps.function_ranges(rows, "selector", {("plugin","command")}), ([], [], [(32,56)]))

    def test_relocation_counts_and_positive_zero(self):
        rows = self.accounts()
        for side, counts in (("stock",(1,1)), ("selector",(0,2))):
            for idx, expected in ((1,counts), (2,(0,0)), (3,(0,0))):
                self.assertEqual([r[4:] for r in rows if r[:4] == ["call-reloc",side,"plugin",idx]],
                                 [[k,"complete",v] for k,v in zip(elf.ROLES, expected)])
        self.assertEqual(elf.Elf(code_object(incomplete=True)).call_counts(1)["running-title-check"], ("incomplete",None))
        with self.assertRaises(ValueError):
            elf.Elf(code_object(duplicate=True)).call_counts(1)

    def test_relocation_missing_symtab_addend_and_instruction(self):
        original = code_object()
        for new in (bytes.fromhex("f7fffffd"), bytes.fromhex("47000000")):
            obj = elf.Elf(original.replace(bytes.fromhex("f7fffffe"), new, 1))
            self.assertEqual(obj.call_counts(1)["running-title-check"], ("incomplete",None))
        data = bytearray(original)
        start = struct.unpack_from(">I",data,32)[0]
        struct.pack_into(">I", data, start+40*4+4, 0)
        with self.assertRaises(ValueError):  # A surviving relocation now links to a non-symbol table.
            elf.Elf(data)
        struct.pack_into(">I", data, start+40*6+4, 0)  # No tables remain to inspect.
        self.assertEqual(set(elf.Elf(data).call_counts(1).values()), {("unavailable",None)})

    def test_arm_calls_jumps_and_indirect_register_branch(self):
        code = bytes.fromhex("ebfffffe eafffffe e12fff30")
        obj = elf.Elf(binary([(".text",code,6,4,0)],
                             [("$a",0,0,0,1),(GATES[0],0,0,16,0)],
                             [(1,[(0,2,28),(4,2,1)])]))
        self.assertEqual(obj.call_counts(1, elf.CallTargets([obj,elf.Elf(gate_object())]))["running-title-check"], ("complete",1))

    def test_unique_discard_missing_truncated_and_ambiguous_inputs(self):
        objects, owners = test_objects()
        for change in ({"section":".different"}, {"amount":12}):
            rows, limited = maps.account("selector", maps.LinkMap(layout(8932, **change)), objects, owners)
            self.assertIn(["section","selector","plugin",1,"text",24,"unresolved"], rows)
            self.assertIn(["section","selector","plugin",3,"text",2,"discarded"], rows)
            self.assertFalse(any(r[0] == "place" for r in rows))
        for name in (".text.secret", ""):
            dup = elf.Elf(binary([(name, bytes(24),6,1,0)]*2))
            rows,_ = maps.account("stock", maps.LinkMap(layout(6708)), {"plugin.o":dup}, {"plugin.o":"plugin"})
            self.assertTrue(all(r[-1] == "unresolved" for r in rows if r[0] == "section"))

    def test_ledger_cells_residuals_and_non_additive_aliases(self):
        rows = self.accounts()
        delta, residual = maps.difference(rows, {"stock":6708,"selector":8932})
        self.assertEqual(sum(delta.values()),2224)
        self.assertEqual(residual, {"stock":6646,"selector":8870})
        for owner, content, length in (("linker","alignment-gap",12),("linker","veneer",4),("linker","fill",2),
                                       ("plugin","embedded-data",4),("plugin","literal-pool",4)):
            self.assertTrue(any(r[0] == "slice" and r[3:] == [length,owner,content] for r in rows))
        with self.assertRaises(ValueError):
            maps.difference(rows+[["slice","stock",0,8,"linker","fill"]], {"stock":6708,"selector":8932})

    def test_empty_interworking_stubs_preserve_accounting(self):
        objects, owners = test_objects()
        empty = " .glue_7 0x0 0x0 linker stubs\n .glue_7t 0x0 0x0 linker stubs\n"
        ordinary = f" .text.empty {ORIGIN+56:#x} 0x0 plugin.o\n"
        baseline = maps.LinkMap(layout(80, extra=ordinary))
        observed = maps.LinkMap(layout(80, extra=ordinary + empty))
        self.assertEqual([r.name for r in observed.inputs if r.linker_veneer], [".glue_7", ".glue_7t"])
        expected = maps.account("stock", baseline, objects, owners)
        self.assertEqual(maps.account("stock", observed, objects, owners), expected)
        rows, _ = expected
        self.assertIn(["section", "stock", "plugin", 2, "text", 0, "placed"], rows)
        self.assertEqual(sum(r[3] for r in rows if r[0] == "slice"), 80)

    def test_empty_stub_exception_preserves_range_and_identity_checks(self):
        objects, owners = test_objects()
        stub = " .glue_7 0x0 0x0 linker stubs\n"
        cases = {
            "nonempty outside": " .glue_7t 0x0 0x2 linker stubs\n",
            "overlapping stubs": (f" .glue_7 {ORIGIN+56:#x} 0x4 linker stubs\n"
                                  f" .glue_7t {ORIGIN+58:#x} 0x4 linker stubs\n"),
            "unknown stub": " .other.stub 0x0 0x0 linker stubs\n",
            "other veneer": " .vfp11_veneer 0x0 0x0 linker stubs\n",
            "object owner": " .glue_7 0x0 0x0 plugin.o\n",
            "nonzero address": " .glue_7 0x1 0x0 linker stubs\n",
            "previously nonempty": stub + " 0x4 (size before relaxing)\n",
            "duplicate": stub * 2,
            "fill outside": " *fill* 0x0 0x2 00\n",
        }
        for label, extra in cases.items():
            with self.subTest(label=label), self.assertRaises(elf.EvidenceError):
                maps.account("stock", maps.LinkMap(layout(80, extra=extra)), objects, owners)
        wrong_output = layout(80).replace("\n.text ", "\n" + stub + ".text ")
        with self.assertRaises(elf.EvidenceError):
            maps.account("stock", maps.LinkMap(wrong_output), objects, owners)

    def test_crossing_duplicate_placement_and_unsupported_padding(self):
        objects, owners = test_objects()
        for extra in (f" .text.secret {ORIGIN+32:#x} 0x18 plugin.o\n",
                      f" .text.foo {ORIGIN+6707:#x} 0x4 other.o\n",
                      f" *fill* {ORIGIN+40:#x} 0x8 00\n"):
            with self.assertRaises(ValueError):
                maps.account("stock", maps.LinkMap(layout(6708, extra=extra)), objects, owners)
        objects.pop("plugin.o")
        rows,_ = maps.account("stock", maps.LinkMap(layout(6708)), objects, owners)
        self.assertIn(["slice","stock",20,12,"unknown","residual"],rows)

    def test_gross_saving_is_never_net_saving(self):
        self.assertEqual(maps.savings_bound([(0,700)],[(500,764)]), (700,764,"uncertain"))
        self.assertEqual(maps.savings_bound([(0,450),(100,700)],[]), (700,700,"ruled-out"))
        self.assertEqual(maps.savings_bound([(0,764)],[]), (764,764,"uncertain"))
        self.assertEqual(maps.savings_bound([(0,700)]), (700,None,"uncertain"))

    def test_source_manifest_shape_and_four_measured_objects(self):
        refs = repro.reference()
        self.assertEqual([len(inv) for inv in refs.values()],[34,34])
        changed = [p for p in refs["stock"] if refs["stock"][p] != refs["selector"][p]]
        self.assertEqual(changed, [collect.DIP+n for n in repro.selector.OBJECTS])
        self.assertEqual([refs["stock"][p][0] for p in changed], [4752,2092])
        self.assertEqual([refs["selector"][p][0] for p in changed], [10336,2552])
        for n in repro.selector.OBJECTS:
            self.assertEqual(repro.selector.construction_digest(n,refs["selector"][collect.DIP+n][1]), repro.CONSTRUCTION[n])
        self.assertEqual(repro.selector.link_digest(refs["selector"] | {str(repro.stock.LIB):repro.ARCHIVES["selector"]}),
                         repro.HISTORICAL_LINK)

    def test_archive_index_payload_order_metadata_and_link_selection(self):
        objects = [binary([(".text",bytes([i,0]),6,2,0)],[(name,1,2,0x12,1)]) for i,name in enumerate(("aa","bb"))]
        paths = ["first.o","second.o"]
        members = list(zip(paths,objects))
        loose = {p:elf.Elf(b) for p,b in members}
        index = [("aa",0),("bb",1)]
        base = ar.Archive(archive(members,index))
        self.assertEqual(base.equivalent_key(paths,loose), ar.Archive(archive(members,index,999)).equivalent_key(paths,loose))
        for bad in (archive(members,[("bb",0),("aa",1)]), archive(members[::-1],index),
                    archive([(paths[0],objects[1]),members[1]],index), b"!<thin>\n"+archive(members,index)[8:]):
            with self.assertRaises(ValueError):
                ar.Archive(bad).equivalent_key(paths,loose)
        for i, sym in enumerate(("aa","bb")):
            library = "../cios-lib/cios-lib.a"
            selected = f"{library}({paths[i]})"
            caller = elf.Elf(binary([],[(sym,0,0,0x10,0)]))
            header = f"Archive member included because of file (symbol)\n\n{selected}\n   caller.o ({sym})\n\n"
            extra = f" .text {ORIGIN+56:#x} 0x2 {selected}\n"
            m = maps.LinkMap(layout(6708,extra=extra,selection=header))
            observed = ar.selection_evidence(m,{"caller.o":caller},{library:base})
            self.assertEqual(set(observed),{selected})
            rows,_ = maps.account("stock",m,observed,{selected:"cios-lib"})
            self.assertEqual([r[3] for r in rows if r[0]=="slice" and r[4]=="cios-lib"],[2])
            with self.assertRaises(ValueError):
                ar.selection_evidence(m,{"caller.o":elf.Elf(binary([]))},{library:base})

    def test_archive_duplicate_name_occurrences_and_duplicate_definition_order(self):
        obj = binary([], [("same", 0, 0, 0x10, 0xfff1)])
        members = [("same.o",obj)]*2
        paths = ["a/same.o","b/same.o"]
        loose = dict.fromkeys(paths,elf.Elf(obj))
        ar.Archive(archive(members,[("same",0),("same",1)])).equivalent_key(paths,loose)
        with self.assertRaises(ValueError):
            ar.Archive(archive(members,[("same",1),("same",0)])).equivalent_key(paths,loose)

    def test_publication_recomputes_all_joins_and_balanced_cells(self):
        expected = self.accounts()
        self.assertTrue(public.publish(expected,self.root/"valid"))
        self.assertEqual(list((self.root/"valid").iterdir()),[self.root/"valid/attribution.jsonl"])
        body = (self.root/"valid/attribution.jsonl").read_text()
        for secret in [*GATES,"private.helper.42","text.secret","linker stubs"]:
            self.assertNotIn(secret,body)
        for kind, field, value in (("call-reloc",4,"es-save-gate"), ("call-reloc",1,"selector"),
                                   ("call-reloc",3,2), ("call-reloc",6,0),
                                   ("symbol",5,"admits"), ("slice",4,"libgcc"),
                                   ("section",6,"discarded"), ("place",4,1), ("result",1,"reconciled")):
            rows = copy.deepcopy(expected)
            next(r for r in rows if r[0] == kind)[field] = value
            with self.subTest(kind=kind, field=field), self.assertRaises(ValueError):
                public.publish(expected,self.root/"bad",rows)
        for kind in ("symbol","call-reloc","slice","section","place"):
            row = next(r for r in expected if r[0] == kind)
            for candidate in ([r for r in expected if r is not row], expected[:-1]+[row,expected[-1]]):
                with self.assertRaises(ValueError):
                    public.publish(expected,self.root/"bad",candidate)
        self.assertFalse((self.root/"bad").exists())

    def test_fragmented_function_identity_and_surviving_stock_elf_anchor(self):
        sections = [(".text.first",b"1234",6,4,0),(".text.second",b"5678",6,4,0)]
        obj = elf.Elf(binary(sections,[("command",1,4,2,1),("command",1,4,2,2)]))
        extra = f" .text.second {ORIGIN+44:#x} 0x4 plugin.o\n"
        m = maps.LinkMap(layout(6708,section=".text.first",amount=4,extra=extra))
        rows, _ = maps.account("selector",m,{"plugin.o":obj},{"plugin.o":"plugin"})
        self.assertEqual(maps.function_ranges(rows,"selector",{("plugin","command")})[0], [(32,36),(44,48)])
        linked = elf.Elf(binary([(".text",bytes(100),6,4,ORIGIN+32)],
                                [("command",ORIGIN+35,4,2,1)],linked=True),2)
        with self.assertRaises(ValueError):
            maps.account("stock",m,{"plugin.o":obj},{"plugin.o":"plugin"},linked)

    def test_manual_dispatch_gate_and_upload_boundary(self):
        import subprocess
        import textwrap
        source = (repro.stock.ROOT/".github/workflows"/collect.WORKFLOW).read_text()
        gate = textwrap.dedent(source.split("        run: |\n",1)[1].split("\n\n",1)[0])
        repo = "lloydsmart/wii-netdisc"
        ref = "refs/heads/develop"
        env = dict(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REPOSITORY=repo, GITHUB_REF=ref,
                   GITHUB_REPOSITORY_OWNER="lloydsmart", GITHUB_ACTOR="lloydsmart", GITHUB_TRIGGERING_ACTOR="lloydsmart",
                   GITHUB_RUN_ATTEMPT="1", APPROVED_SHA=RUN[3], GITHUB_SHA=RUN[3], GITHUB_WORKFLOW_SHA=RUN[3],
                   GITHUB_WORKFLOW_REF=f"{repo}/.github/workflows/{collect.WORKFLOW}@{ref}")
        for field in (None,*env):
            test = env if field is None else env | {field:"wrong"}
            result = subprocess.run(["bash","-ec",gate],env=test,capture_output=True)
            self.assertEqual(result.returncode == 0,field is None)
        self.assertNotRegex(source,r"(?:pull_request|push|schedule):")
        self.assertEqual(source.count("uses: actions/upload-artifact@"),1)
        self.assertIn("path: ${{ runner.temp }}/dip-attribution-public/attribution.jsonl",source)
        self.assertIn("retention-days: 30",source)
        self.assertIn("steps.collect.outcome == 'success' && steps.collect.outputs.ready == 'true'",source)
        self.assertNotIn("continue-on-error",source)
        self.assertNotIn("GITHUB_STEP_SUMMARY",source)
        self.assertLess(source.index("git symbolic-ref"),source.index("sudo apt-get"))
        result = subprocess.run(["python3","-B","-m","scripts.selector_footprint_attribution","collect"],
                                env=os.environ | {"APPROVED_SHA":"private unapproved input"},capture_output=True)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual((result.stdout,result.stderr),(b"evidence-withheld\n",b""))

    def test_closed_schema_types_caps_and_destination(self):
        rows = self.accounts()
        for bad in (["unknown"], {"tag":"symbol"}, ["slice","stock",0,1,"plugin","raw instruction"],
                    ["section","stock","plugin",65536,"text",1,"placed"],
                    ["call-reloc","stock","plugin",1,"es-save-gate","complete",None],
                    ["symbol","stock","plugin",1,2,"secret","other",0,3],
                    ["span","stock","exe",True], ["span","stock","exe",1.0],
                    ["span","stock","exe",2**32], ["symbol","stock","plugin",1,3,None,"reviewed",0,1],
                    ["call-reloc","stock","plugin",1,"es-save-gate","complete",1,"r0"], ["log","private source"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                public.publish(rows,self.root/"bad",rows[:-1]+[bad,rows[-1]])
        with self.assertRaises(ValueError):
            public.validate(rows+[rows[-1]]*8192)
        dest = self.root/"existing"
        dest.mkdir()
        (dest/"unapproved").touch()
        with self.assertRaises(FileExistsError):
            public.publish(rows,dest)
        (self.root/"alias").symlink_to(dest)
        with self.assertRaises(ValueError):
            public.publish(rows,self.root/"alias")
        self.assertFalse(public.publish(rows,self.root/"withheld",withhold=True))
        self.assertFalse((self.root/"withheld").exists())

    def test_actual_archive_and_placement_states_are_independent(self):
        required = dict.fromkeys(public.PLACEMENT | {"stock-account","selector-account","historical-placement"}, "pass")
        checks = required | {"stock-archive":"pass","selector-archive":"pass"}
        self.assertEqual(public.terminal(checks)[3:],["exact","pass","reproduced"])
        checks.update({"selector-archive":"mismatch","selector-archive-reconstruction":"pass",
                       "selector-link-digest-history":"mismatch"})
        self.assertEqual(public.terminal(checks)[3:],["different","pass","reproduced"])
        checks.update({"selector-archive":"pass","selector-partial-map":"mismatch","historical-placement":"mismatch"})
        self.assertEqual(public.terminal(checks),["result","unresolved","identity","exact","pass","unresolved"])
        with self.assertRaises(ValueError):
            public.terminal({"historical-placement":"pass"})

    def test_interrupted_collector_and_actual_workflow_footer(self):
        sha = RUN[3]
        env = {"APPROVED_SHA":sha,"GITHUB_RUN_ID":str(RUN[4]),"ImageOS":"ubuntu24","ImageVersion":"20261122.23.1"}
        rows = [["stage","approval"],["revision","checkout",sha],["runner","image",env["ImageOS"]],
                ["runner","version",env["ImageVersion"]],["runner","run",RUN[4]],["runner","attempt",1],
                ["runner","uid",os.getuid()]]
        path = self.root/"sizing.jsonl"
        path.write_text("".join(json.dumps(r)+"\n" for r in rows))
        steps = dict(provision="failure",retrieve="skipped",measure="skipped")
        with patch.dict(os.environ, {"GITHUB_SHA":sha}):
            private = collect.private_rows(path,steps,env)
        published = collect.compare(self.root,private,RUN)
        self.assertEqual(published,[RUN,["result","unresolved","interrupted","unresolved","unresolved","unresolved"]])
        public.publish(published,self.root/"stopped")
        for changed in (private+[["outcome","region-overflow"]], private[:-1]+[["workflow","measure","success"]]):
            path.write_text("".join(json.dumps(r)+"\n" for r in changed))
            with self.assertRaises(ValueError):
                collect.private_rows(path,steps,env)

    def test_one_sided_accounts_and_partial_range_validation(self):
        rows = self.accounts()
        checks = {r[1]:r[2] for r in rows if r[0] == "check"}
        for side in ("stock", "selector"):
            other = "selector" if side == "stock" else "stock"
            check = other+"-account"
            partial = [r for r in rows[:-1] if r[:2] != ["check",check] and
                       not (r[0] in ("slice","place","symbol","section","call-reloc","output") and r[1] == other)]
            partial += [public.terminal({k:v for k,v in checks.items() if k != check})]
            with patch.object(public, "difference", side_effect=AssertionError("unreached subtraction")):
                self.assertEqual(public.validate(partial)[-1],
                                 ["result","unresolved","interrupted","exact","pass","reproduced"])
            for label, tag, field, value in (
                    ("missing basis","check",2,"unresolved"), ("overlapping outputs","output",3,1),
                    ("overlapping slices","slice",2,1), ("gapped slices","slice",3,1),
                    ("crossing output","slice",3,33), ("absent section","place",3,65535)):
                candidate = copy.deepcopy(partial)
                if tag == "check":
                    item = next(r for r in candidate if r[:2] == [tag,"historical-placement"])
                elif tag == "slice" and label == "overlapping slices":
                    item = next(r for r in candidate if r[:2] == [tag,side] and r[2] > 0)
                else:
                    item = next(r for r in candidate if r[:2] == [tag,side] and (tag != "output" or r[2] == "text"))
                item[field] = value
                with self.subTest(side=side, case=label), self.assertRaises(ValueError):
                    public.validate(candidate)
            wrong_owner = copy.deepcopy(partial)
            next(r for r in wrong_owner if r[:2] == ["slice",side] and r[4] == "plugin")[4] = "wbfs"
            with self.assertRaises(ValueError):
                public.validate(wrong_owner)
            # Disjointness applies even when the side reports only partial slices.
            incomplete = [r for r in partial if r[:2] != ["check",side+"-account"]]
            slices = [r for r in incomplete if r[:2] == ["slice",side]]
            incomplete.insert(-1, ["slice",side,1,2,*slices[0][-2:]])
            with self.assertRaises(ValueError):
                public.validate(incomplete)

    def test_alignment_gap_with_one_known_output(self):
        controls = [RUN, ["check","stock-layout","pass"],
                    ["control","original-elf",collect.inspect.STOCK_ELF],
                    ["control","normalised-map",collect.inspect.STOCK_MAP],
                    ["span","stock","exe",6708], ["span","stock","ram",246912]]
        result = public.terminal({"stock-layout":"pass"})
        init = ["output","stock","init",0,20]
        text = ["output","stock","text",32,6676]
        for outputs in ([text], [init,text]):
            for start, length, valid in ((34,4,False), (30,4,False), (20,12,True)):
                rows = [*controls,*outputs,["slice","stock",start,length,"linker","alignment-gap"],result]
                with self.subTest(outputs=outputs, start=start):
                    if valid:
                        self.assertEqual(public.validate(rows),rows)
                    else:
                        with self.assertRaises(elf.EvidenceError):
                            public.validate(rows)
        for output, start in ((text,34), (init,0)):
            rows = [*controls,output,["slice","stock",start,4,"plugin","input"],result]
            self.assertEqual(public.validate(rows),rows)

    def check_workflow_cases(self, cases):
        source = (repro.stock.ROOT/".github/workflows"/collect.WORKFLOW).read_text()
        body = textwrap.dedent(source.split("id: collect\n",1)[1].split("        run: |\n",1)[1].split("\n\n",1)[0])
        driver = self.root/"python3"
        driver.write_text("#!"+sys.executable+"\nimport sys\nfrom test_attribution_dip import workflow_case\n"
                          "sys.exit(workflow_case(sys.argv[1:]))\n")
        driver.chmod(0o700)
        env = os.environ | {"PATH":str(self.root)+os.pathsep+os.environ["PATH"], "RUNNER_TEMP":str(self.root),
                            "PYTHONDONTWRITEBYTECODE":"1",
                            "PYTHONPATH":os.pathsep.join(map(str,(repro.stock.ROOT,Path(__file__).parent)))}
        def run_case(parameters):
            case, options, _ = parameters
            with tempfile.TemporaryDirectory(dir=self.root) as scratch:
                proc = subprocess.run(["bash","-ec",body], capture_output=True,
                                      env=env | options | {"CASE":case, "RUNNER_TEMP":scratch})
                eligibility = (Path(scratch)/"eligibility").read_text()
                log = (Path(scratch)/"attribution-collect.log").read_text()
                return proc, eligibility, log

        with ThreadPoolExecutor(max_workers=4) as workers:
            for parameters, (proc, eligibility, log) in zip(cases, workers.map(run_case, cases)):
                case, options, token = parameters
                with self.subTest(case=case, **options):
                    expected = b"" if token is None else ("evidence-withheld"+token+"\n").encode()
                    self.assertEqual((proc.returncode,proc.stdout,proc.stderr),(int(token is not None),expected,b""))
                    self.assertIn("private fixture noise",log)
                    self.assertEqual(eligibility, "ready" if token is None else "withheld")

    def test_exact_workflow_failure_lines(self):
        cases = (("journal"," journal"), ("stock"," stock-replay"), ("selector"," selector-replay"),
                 ("comparison"," comparison"), ("create"," publication"), ("ready"," publication"),
                 ("preapproval",""), ("attached",""), ("unexpected",""), ("injection",""), ("success",None))
        self.check_workflow_cases([(case, {}, token) for case, token in cases])

    def test_workflow_caller_and_placement_aliases(self):
        names = ("plugin.o", "plugin-alias", "alias.a")
        cases = [(caller, owner, True, "") for caller in names for owner in names]
        cases.append(("alias.a", "alias.a", False, ""))
        # A genuinely unresolved caller or a preceding unsupported placement must
        # still allow the independent canonical duplicate to be detected.
        cases += [("copy.a", "alias.a", True, ""), ("alias.a", "plugin-alias", True, "copy.a")]
        self.check_workflow_cases([
            ("duplicate-placement" if duplicate else "single-placement",
             {"CALLER":caller, "OWNER":owner, "UNRELATED":unrelated}, " comparison" if duplicate else None)
            for caller, owner, duplicate, unrelated in cases])

    def test_workflow_incomplete_map_keeps_independent_placements(self):
        cases = [("malformed-duplicate", {"POSITION":position, "FIRST":first}, " comparison")
                 for position in ("before", "between", "after") for first in ("plugin.o", "plugin-alias")]
        cases.append(("malformed-single", {"POSITION":"after", "FIRST":"alias.a"}, None))
        self.check_workflow_cases(cases)

    def check_comparison_cases(self, cases, *, original_size="", fill_offset=None, elf_input="original"):
        self.check_workflow_cases([
            ("independent-check", {"PROBLEM":problem, "UNAVAILABLE":unavailable, "EXPECTED":expected,
                                   "ORIGINAL_SIZE":original_size, "FILL_OFFSET":"" if fill_offset is None else str(fill_offset),
                                   "ELF_INPUT":elf_input},
             " comparison" if expected == "withheld" else None)
            for problem, unavailable, expected in cases])

    def test_workflow_independent_comparison_obligations(self):
        cases = [("none", "none", "pass"), ("none", "load-before", "unresolved"), ("none", "malformed-before", "unresolved")]
        for problem in ("duplicate", "fill", "loose-inventory"):
            for unavailable in ("none", "load-before", "load-after"):
                cases.append((problem, unavailable, "withheld"))
        for unavailable in ("none", "malformed-before", "malformed-after", "load-before"):
            cases.append(("member-inventory", unavailable, "mismatch"))
        cases.extend([("member-inventory", "unconfirmed-archive", "unresolved"), ("member-fill", "load-before", "withheld"),
                      ("member-fill", "unconfirmed-archive", "unresolved"), ("outside-output", "unconfirmed-archive", "withheld")])
        for unavailable in ("none", "load-before", "load-after"):
            cases.append(("reversed-loads", unavailable, "mismatch"))
        self.check_comparison_cases(cases)

    def test_workflow_member_alignment(self):
        self.check_comparison_cases([
            ("aligned-member", "none", "pass"), ("aligned-member", "malformed-after", "unresolved"),
            ("misaligned-member", "none", "withheld"), ("misaligned-member", "malformed-after", "withheld"),
            ("member-over-plugin", "none", "withheld"), ("member-over-plugin", "malformed-after", "withheld"),
            ("relaxed-member", "none", "pass"), ("unknown-relaxation", "none", "unresolved")])

    def test_workflow_unconfirmed_member_overlap(self):
        cases = [(problem, "unconfirmed-archive", "unresolved")
                 for problem in ("none", "truncated-member", "member-fill", "truncated-member-fill")]
        cases.extend((problem, "none", "unresolved")
                     for problem in ("truncated-member", "truncated-member-fill", "missing-object-fill"))
        self.check_comparison_cases(cases)

    def test_workflow_member_and_section_absence(self):
        for size in ("0x4", "unreadable"):
            cases = [(problem, unavailable, "mismatch")
                     for problem in ("absent-member", "absent-section") for unavailable in ("none", "malformed-after")]
            cases.extend((problem, "unconfirmed-archive", "unresolved") for problem in ("absent-member", "absent-section"))
            cases.extend([("absent-member", "unreadable-section-table", "mismatch"),
                          ("absent-section", "unreadable-section-table", "unresolved")])
            cases.extend([("present-section", "none", "pass" if size == "0x4" else "unresolved"),
                          ("present-section", "malformed-after", "unresolved")])
            self.check_comparison_cases(cases, original_size=size)
        self.check_comparison_cases([("present-section", "malformed-after", "mismatch")], original_size="0x5")

    def test_workflow_unmatched_plugin_ranges(self):
        for fill in (None, 40):
            self.check_comparison_cases([("unmatched-plugin", "none", "pass"), ("wrong-plugin-size", "none", "pass")],
                                        fill_offset=fill)
            self.check_comparison_cases([("unmatched-plugin", "none", "unresolved"), ("known-plugin", "none", "unresolved")],
                                        original_size="unreadable", fill_offset=fill)
        self.check_comparison_cases([("known-plugin", "none", "withheld")], fill_offset=40)

    def test_workflow_tied_sections_and_veneers_occupy_output(self):
        for problem in ("tied-plugin", "veneer"):
            self.check_comparison_cases([(problem, "none", "pass")])
            self.check_comparison_cases([(problem, "none", "withheld"), (problem, "malformed-after", "withheld")], fill_offset=70)

    def test_workflow_member_sections_with_unavailable_names(self):
        contradictions = [("missing-section", "mismatch"), ("member-inventory", "mismatch"),
                          ("misaligned-member", "withheld"), ("member-fill", "withheld")]
        for variant in ("member-readable", "member-unreadable-symbol", "member-unreadable-section"):
            cases = [(problem, unavailable, "unresolved" if variant == "member-unreadable-section" else disposition)
                     for problem, disposition in contradictions for unavailable in ("none", "malformed-after")]
            cases.extend([("aligned-member", "none", "pass" if variant == "member-readable" else "unresolved"),
                          ("aligned-member", "malformed-after", "unresolved")])
            self.check_comparison_cases(cases, elf_input=variant)

    def test_workflow_loose_sections_with_unavailable_symbols(self):
        for variant in ("original", "loose-unreadable-symbol"):
            cases = [(problem, unavailable, "withheld") for problem in ("loose-inventory", "misaligned-plugin", "fill")
                     for unavailable in ("none", "malformed-after")]
            cases.append(("none", "none", "pass" if variant == "original" else "unresolved"))
            self.check_comparison_cases(cases, elf_input=variant)
            # With no corresponding section, the fill has no supported plugin range to overlap.
            self.check_comparison_cases([("unmatched-plugin", "none", "pass" if variant == "original" else "unresolved")],
                                        elf_input=variant, fill_offset=40)

    def test_workflow_elf_structure_with_unreadable_symbols(self):
        self.check_comparison_cases([("none", "malformed-after", "withheld")], elf_input="loose-invalid-relocations")
        self.check_comparison_cases([("misaligned-member", "malformed-after", "mismatch"),
                                     ("member-fill", "none", "mismatch")], elf_input="member-invalid-section")

    def test_incomplete_map_records_resume_at_independent_boundaries(self):
        archive = "Archive member included because of file (symbol)\n"
        common = "Allocating common symbols\n"
        valid = f" .text.other {ORIGIN+70:#x} 0x2 other.o\n"
        cases = (("extraction", archive+"unsupported extraction\n", ""),
                 ("wrapped extraction", archive+"lib.a(member.o)\n", ""),
                 ("common allocation", common+"bad size file.o\n", ""),
                 ("wrapped common", common+"pending_symbol\n", ""),
                 ("unattached relaxation", "", "\n    0x2 (size before relaxing)\n"),
                 ("unknown original size", "", "    invalid (size before relaxing)\n"),
                 ("wrapped contribution", "", " .text.unfinished\n"),
                 ("fill", "", " *fill* invalid extent\n"))
        for label, header, incomplete in cases:
            with self.subTest(record=label):
                parsed = maps.LinkMap(layout(6708, selection=header, extra=incomplete+valid))
                self.assertTrue(parsed.uninterpreted_lines)
                self.assertEqual(parsed.extractions, [])
                self.assertEqual(parsed.common_allocations, [])
                self.assertEqual([(r.output, r.path) for r in parsed.inputs],
                                 [("discarded","plugin.o"),(".init","start.o"),(".text","plugin.o"),(".text","other.o")])
                self.assertEqual(parsed.inputs[2].input_size, None if label == "unknown original size" else 24)
                with self.assertRaises(elf.Unresolved):
                    ar.selection_evidence(parsed, {}, {})
                with self.assertRaises(elf.Unresolved):
                    maps.account("stock", parsed, {}, {})



def stock_image(thumb=True, function_section=3):
    ram = ORIGIN+8192
    specs = [(".ios_info_table",1,2,0,256,52),(".init",1,6,ORIGIN,512,20),
             (".text",1,6,ORIGIN+32,544,6676),(".data",1,3,ram,8192,352),
             (".rodata",1,2,ram+352,8544,476),(".bss",8,3,ram+832,9024,246080)]
    data = bytearray(84587)
    data[:7] = b"\x7fELF\x01\x02\x01"
    struct.pack_into(">HHIIIIIHHHHHH",data,16,2,40,1,ORIGIN,52,16384,0,52,32,3,40,10,7)
    for i, (offset, addr, file, mem) in enumerate([(256,0,52,52),(512,ORIGIN,6708,6708),(8192,ram,828,246912)]):
        struct.pack_into(">8I",data,52+32*i,1,offset,addr,addr,file,mem,7,4)
    names = b"\0"+b"\0".join(n.encode() for n,*_ in specs)+b"\0.shstrtab\0.symtab\0.strtab\0"
    data[12288:12288+len(names)] = names
    for i,(n,k,f,a,p,s) in enumerate([*specs,(".shstrtab",3,0,0,12288,len(names))],1):
        struct.pack_into(">10I",data,16384+i*40,names.index(n.encode()),k,f,a,p,s,0,0,4 if f else 1,0)
    strings = b"\0command\0private_stock_name\0"
    data[13200:13200+len(strings)] = strings
    struct.pack_into(">IIIBBH",data,12816,1,ORIGIN+32+int(thumb),24,2,0,function_section)
    struct.pack_into(">IIIBBH",data,12832,9,ORIGIN,4,0x12,0,2)
    struct.pack_into(">10I", data,16384+8*40,names.index(b".symtab"),2,0,0,12800,48,9,2,4,16)
    struct.pack_into(">10I", data,16384+9*40,names.index(b".strtab"),3,0,0,13200,len(strings),0,0,1,0)
    return bytes(data)


class ElfReviewCases:
    def finish_pair(self, *, plugin_factory=code_object, gate_payload=None):
        self.make_pair(plugin_factory, gate_payload)
        self.write_journal()
        return self.result()

    def test_conditional_arm_bl_with_jump24_and_plain_branches(self):
        def driver(role):
            # BLNE gate, B gate, BL gate, BLX gate (H=1 in the input), address reference.
            code = bytes.fromhex("1bfffffe eafffffe ebfffffe fbfffffe 00000000 00000000")
            symbols = [("$a",0,0,0,1),("$d",16,0,0,1),("command",0,24,2,1),
                       (GATES[0],0,0,0x10,0),(GATES[1],0,0,0x10,0)]
            calls = [(0,4+role,29),(4,4,29),(8,5,28),(12,4,28),(16,4,2)]
            return binary([(".text.secret",code,6,32,0)],symbols,[(1,calls)])
        self.original = stock_image(thumb=False)
        rows = self.finish_pair(plugin_factory=driver)
        for side,counts in (("stock",[2,1]),("selector",[1,2])):
            self.assertEqual([r[5:] for r in rows if r[:4] == ["call-reloc",side,"plugin",1]],
                             [["complete",count] for count in counts])

    def test_call_addend_must_land_on_the_selected_executable_gate_entry(self):
        def driver(role):
            # REL addend -2 plus Thumb PC bias reaches the second gate, two bytes past the first.
            code = bytes.fromhex("f7ffffff") + bytes(19)+bytes([role])
            symbols = [("$t",0,0,0,1),("command",1,24,2,1),(GATES[0],0,0,0x10,0),
                       (GATES[1],0,0,0x10,0)]
            return binary([(".text.secret",code,6,32,0)],symbols,[(1,[(0,3,10)])])
        rows = self.finish_pair(plugin_factory=driver)
        for side in ("stock","selector"):
            self.assertEqual([r[5:] for r in rows if r[:4] == ["call-reloc",side,"plugin",1]],
                             [["complete",0],["complete",1]])

    def test_selected_gate_data_definitions_leave_counts_incomplete(self):
        rows = self.finish_pair(gate_payload=gate_object(data_definition=True))
        for side in ("stock","selector"):
            self.assertEqual([r[5:] for r in rows if r[:4] == ["call-reloc",side,"plugin",1]],
                             [["incomplete",None]]*2)

    def test_call_addend_preserves_the_referenced_gate_state(self):
        def driver(role):
            # Thumb BL with zero encoded displacement and a four-byte PC bias.
            code = bytes.fromhex("f000f800") + bytes(19) + bytes([role])
            symbols = [("$t",0,0,0,1),("command",1,24,2,1), *[(name,0,0,0x10,0) for name in GATES]]
            return binary([(".text.secret",code,6,32,0)],symbols,[(1,[(0,3,10)])])

        for mode, expected in (("t", [["complete",0],["complete",1]]), ("a", [["incomplete",None]]*2)):
            symbols = [("$t",0,0,0,1),("$"+mode,4,0,0,1),
                       (GATES[0],1,4,0x12,1),(GATES[1],4+int(mode=="t"),4,0x12,1)]
            gate = binary([(".text.member",bytes(8),6,4,0)],symbols)
            rows = self.finish_pair(plugin_factory=driver, gate_payload=gate)
            for side in self.sides:
                with self.subTest(mode=mode, side=side):
                    self.assertEqual([r[5:] for r in rows if r[:4] == ["call-reloc",side,"plugin",1]], expected)

    def test_conflicting_literal_rela_addends_leave_both_words_embedded(self):
        for mode, opcode, kind, base in (("a","e59f0000",4,8), ("t","4800 46c0",11,12)):
            def driver(role):
                code = bytes.fromhex(opcode) + bytes(19) + bytes([role])
                symbols = [("$"+mode,0,0,0,1),("$d",16,0,0,1),("command",int(mode=="t"),24,2,1),
                           ("base",base,0,0,1), *[(name,0,0,0x10,0) for name in GATES]]
                return binary([(".text.secret",code,6,32,0)],symbols,[(1,[(0,4,kind,4)])])
            self.original = stock_image(thumb=mode=="t")
            rows = self.finish_pair(plugin_factory=driver)
            for side in self.sides:
                with self.subTest(mode=mode, side=side):
                    self.assertIn(["slice",side,48,8,"plugin","embedded-data"], rows)
                    self.assertFalse(any(r[:2] == ["slice",side] and r[-1] == "literal-pool" for r in rows))

    def test_arm_and_thumb_relocated_literal_loads_require_new_target_evidence(self):
        for mode, site, relocation, local, expected in (
                ("a",0,4,True,True), ("t",0,11,True,True),  # LDR_PC_G0, THM_PC8
                ("a",0,4,False,False), ("t",0,11,False,False),
                ("t",2,11,True,False),   # Halfword-aligned P disagrees with Pa in GNU 2.20.1.
                ("a",0,62,True,False)):  # LDR_PC_G1 needs the preceding group calculation.
            def driver(role):
                # The pre-link immediate names word 16. An aligned local G0/PC8
                # relocation moves the load to word 20.
                if mode == "t":
                    code = (bytes.fromhex("46c0 4803" if site else "4803 46c0") + bytes(20))
                else:
                    code = bytes.fromhex("e59f0008") + bytes(20)
                symbols = [("$"+mode,0,0,0,1),("$d",16,0,0,1),("command",int(mode=="t"),24,2,1),
                           ("base",4 if local else 0,0,0 if local else 0x10,int(local)),(GATES[0],0,0,0x10,0),(GATES[1],0,0,0x10,0)]
                return binary([(".text.secret",code[:-1]+bytes([role]),6,32,0)],symbols,[(1,[(site,4,relocation)])])
            self.original = stock_image(thumb=mode=="t")
            rows = self.finish_pair(plugin_factory=driver)
            for side in ("stock","selector"):
                if expected:
                    self.assertIn(["slice",side,48,4,"plugin","embedded-data"],rows)
                    self.assertIn(["slice",side,52,4,"plugin","literal-pool"],rows)
                else:
                    self.assertIn(["slice",side,48,8,"plugin","embedded-data"],rows)
                    self.assertFalse(any(r[:2] == ["slice",side] and r[-1] == "literal-pool" for r in rows))

    def test_untyped_thumb_label_requires_an_exact_corroborated_entry(self):
        def driver(role):
            code = bytes(23)+bytes([role])
            symbols = [("$t",0,0,0,1),("command",1,24,2,1),("admits",3,2,0,1),
                       ("bindRoot",0,0,0,1),(GATES[0],0,0,0x10,0),(GATES[1],0,0,0x10,0)]
            return binary([(".text.secret",code,6,32,0)],symbols)
        rows = self.finish_pair(plugin_factory=driver)
        for side in ("stock","selector"):
            syms = [r for r in rows if r[:4] == ["symbol",side,"plugin",1]]
            self.assertEqual([(r[5],r[7]) for r in syms],[("command",0),("bindRoot",0)])

    def test_stock_text_function_requires_corresponding_linked_section(self):
        self.assertIn(["place","stock","plugin",1,0,"text",0,24], self.result())
        self.original = stock_image(function_section=4)  # Same spelling, address, extent and type in .data.
        with self.assertRaises(ValueError):
            self.finish_pair()

    def test_symtab_partition_and_relocation_table_links_are_verified(self):
        for section,field,value in ((4,7,65535),(4,7,3),(4,6,1),(6,6,5),(6,7,4),(6,9,0)):
            def driver(role):
                data = bytearray(code_object(role))
                if role == 0:
                    headers = struct.unpack_from(">I",data,32)[0]
                    struct.pack_into(">I",data,headers+section*40+field*4,value)
                return bytes(data)
            with self.subTest(section=section,field=field), self.assertRaises(ValueError):
                self.finish_pair(plugin_factory=driver)


class MatchedPairTests(ElfReviewCases, unittest.TestCase):
    """Exercise the complete production producer/collector with byte-level synthetic reference pins."""

    def setUp(self):
        self.prepare_matched_pair()
        self.write_journal()

    def prepare_matched_pair(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.temp = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.work = self.temp/"dip-sizing"
        self.work.mkdir()
        self.inputs = self.temp/"dip-sizing-inputs"
        self.inputs.mkdir()
        self.journal = self.temp/"sizing.jsonl"
        self.toolchain = self.work/"devkitARM"
        self.runtime = self.toolchain/"lib/be/libgcc.a"
        self.original = stock_image()
        self.pins = {}
        self.actual = {}
        self.logs = {}
        self.sides = {s:self.work/r for s,r in repro.SIDES.items()}
        self.steps = dict(provision="success",retrieve="success",measure="failure")
        self.env = dict(APPROVED_SHA=RUN[3],GITHUB_RUN_ID=str(RUN[4]),ImageOS="ubuntu24",ImageVersion="20261122.23.1")
        self.stack.enter_context(patch.dict(os.environ, {"GITHUB_SHA":RUN[3]}))
        self.pin(collect, "HISTORICAL_TOOLS", str(self.toolchain))
        self.size_reports = {}
        self.prepare_inputs()
        self.make_pair()

    def pin(self, module, name, value):
        self.stack.enter_context(patch.object(module, name, value))

    def prepare_inputs(self):
        reference = self.work/"inputs.tar"
        originals = {n:("original "+n).encode() for n in repro.selector.PREIMAGES}
        patched = {n:("changed "+n).encode() for n in originals}
        sources = {collect.DIP+repro.selector.compile_argv(n)[-1]: b"synthetic DIP source" for n in repro.OBJECTS}
        sources.update({repro.selector.direct.LIB+argv[-1]: b"synthetic library source"
                        for argv in repro.lib_recipe(self.toolchain)[:-1]})
        sources[collect.DIP+"link.ld"] = b"synthetic linker script"
        sources[collect.DIP+"Makefile"] = sources[repro.selector.direct.LIB+"Makefile"] = b"synthetic recipe"
        sources["stripios_src/main.cpp"] = b"synthetic host tool source"
        sources.update({collect.DIP+n: b for n,b in originals.items()})
        with tarfile.open(reference,"w") as tar:
            for path,b in sources.items():
                t = tarfile.TarInfo(path)
                t.size = len(b)
                tar.addfile(t,io.BytesIO(b))
        for side,root in self.sides.items():
            for path,b in sources.items():
                dest = root/path
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(patched.get(dest.name, b) if side == "selector" and path.startswith(collect.DIP) else b)
        (self.sides["selector"]/"integration.patch").write_bytes((repro.selector.FIXTURE/"integration.patch").read_bytes())
        digest = lambda b: hashlib.sha256(b).hexdigest()
        self.pin(repro.stock,"SOURCE_HASH",repro.stock.digest(reference))
        self.pin(repro.selector,"PREIMAGES",{n:digest(b) for n,b in originals.items()})
        self.pin(repro.selector,"PATCHED",{n:digest(b) for n,b in patched.items()})
        pins = repro.selector.PINS | {collect.DIP+n:digest(b) for n,b in patched.items()} | {
            "stock/"+collect.DIP+n:digest(b) for n,b in originals.items()}
        self.pin(repro.selector,"INPUTS",pins)
        versions = "arm-eabi-gcc (devkitARM release 32) 4.5.1\nGNU ld (GNU Binutils) 2.20.1.20100303\nGNU Make 4.3\nPython 3.12.0\n"
        (self.work/"preparation.log").write_text(versions)
        runtime_obj = binary([(".text",b"xx",6,2,0)],[("lib_helper",1,2,0x12,1)])
        self.runtime.parent.mkdir(parents=True)
        self.runtime.write_bytes(archive([("runtime.o",runtime_obj)],[("lib_helper",0)]))
        (self.runtime.parent/"other.a").write_bytes(archive([("runtime.o",runtime_obj)],[("lib_helper",0)],stamp=77))
        for n in ["ar","as","ld","gcc","nm","size","readelf","cc1","collect2"]:
            path = (self.toolchain/"libexec/gcc/arm-eabi/4.5.1"/n if n in ("cc1","collect2") else
                    self.toolchain/"bin"/("arm-eabi-"+n))
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(("synthetic host tool identity "+n).encode())
        distribution = self.inputs/"r32.tar.gz"
        with tarfile.open(distribution,"w:gz") as tar:
            tar.add(self.toolchain,arcname="devkitARM")
        self.pin(repro.stock,"R32_HASH",repro.stock.digest(distribution))
        def query(argv, **options):
            # Simulate only external process observations. Every file, archive, index, trace and row is read normally.
            last = str(argv[-1])
            if argv[0] == "git" and "--format=%H %T %ct" in argv:
                return " ".join((repro.stock.REV,repro.stock.TREE,repro.stock.EPOCH))
            if last.startswith("-print-prog-name="):
                n = last.split("=")[1]
                return str(self.toolchain/"libexec/gcc/arm-eabi/4.5.1"/n if n in ("cc1","collect2") else
                           self.toolchain/"bin"/("arm-eabi-"+n))
            if list(argv[1:2]) == ["-nS"] and argv[0] == self.toolchain/"bin/arm-eabi-nm":
                return b"13800000 00000004 T private_stock_name\n13800020 00000018 t command\n"
            if list(argv[1:2]) == ["-A"] and argv[0] == self.toolchain/"bin/arm-eabi-size":
                return self.size_reports[Path(argv[-1]).name]
            if last == "-print-libgcc-file-name":
                self.assertEqual(list(argv[1:-1]), repro.ARCH)
                return str(self.runtime)
            if last == "--version":
                return versions.splitlines()[int(str(argv[0]).endswith("-ld"))]
            self.fail("unexpected external command")
        self.stack.enter_context(patch.object(repro.subprocess,"check_output",side_effect=query))

    def make_pair(self, plugin_factory=code_object, gate_payload=None, member_payloads=None):
        loose = {n: binary([]) for n in repro.LIB_ORDER}
        # An actual selected member defines both role targets. The other 21 members supply no placed bytes.
        loose[repro.LIB_ORDER[0]] = gate_payload or gate_object()
        # Generate the index and map size from the intended member, independently
        # of a fixture changing a private name in the on-disk payload.
        member = elf.Elf(loose[repro.LIB_ORDER[0]])
        loose.update(member_payloads or {})
        self.members = [(Path(n).name,b) for n,b in loose.items()]
        self.index = [(name,0) for name in member.definitions]
        for i,(side,root) in enumerate(self.sides.items()):
            for n,b in loose.items():
                p = root/repro.selector.direct.LIB/n
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_bytes(b)
            for n in repro.OBJECTS:
                b = binary([])
                if n == "plugin.o":
                    b = plugin_factory(i)
                if n == "wbfs.o":
                    b = binary([(".text.wbfs",bytes([0,i]),6,2,0)])
                if n == "start.o":
                    b = binary([(".init",bytes(20),6,4,0)])
                (root/collect.DIP/n).write_bytes(b)
                if i and n in repro.selector.OBJECTS:
                    # The default fixture contains only ordinary text and bookkeeping.
                    self.size_reports[n] = "".join(f"{s.name} {s.size} 0\n" for s in elf.ElfSections(b).sections
                                                   if s.kind == 1)
            (root/repro.stock.LIB).write_bytes(archive(self.members,self.index,i))
            map_path = root/collect.MAP
            selected = repro.LIB+"("+self.members[0][0]+")"
            extraction = f"Archive member included because of file (symbol)\n\n{selected}  plugin.o ({GATES[0]})\n\n"
            size = member.sections[1].size
            extra = f" .text.member {ORIGIN+56:#x} {size:#x} {selected}\n .text.wbfs {ORIGIN+56+size:#x} 0x2 wbfs.o\n"
            raw = layout((6708,8932)[i],extra=extra,selection=extraction)
            loads = "".join("LOAD "+str(p)+"\n" for p in [*repro.OBJECTS,repro.LIB,self.runtime])
            raw = raw.replace("Linker script and memory map\n","Linker script and memory map\n"+loads+".ios_info_table 0x0 0x34\n")
            raw += ".data 0x13802000 0x160\n.rodata 0x13802160 "+("0x1dc","0x1f4")[i]+"\n"
            raw += (".bss 0x13802340 0x3c140\n",".bss 0x13802360 0x3c160\n")[i]
            map_path.write_text(raw)
            (root/"stripios").write_bytes(b"host converter")
            if not i:
                (root/collect.ORIGINAL).write_bytes(self.original)
                (root/repro.stock.DIP.with_suffix(".elf")).write_bytes(b"synthetic converted image")
                self.pin(collect.inspect,"STOCK_ELF",repro.stock.digest(root/collect.ORIGINAL))
                normalised = raw.replace(str(self.toolchain)+"/",collect.inspect.STOCK_TOOLS+"/").encode()
                self.pin(collect.inspect,"STOCK_MAP",hashlib.sha256(normalised).hexdigest())
            else:
                self.pin(repro,"PARTIAL_MAP",repro.identity(map_path))
            self.pins[side] = repro.inventory(root)
            self.actual[side] = repro.identity(root/repro.stock.LIB)
            self.logs[side] = self.trace(root,bool(i))
            (self.work/(root.name+".log")).write_text(self.logs[side])
        self.pin(repro,"ARCHIVES",self.actual.copy())
        synthetic_manifest = self.temp/"historical.json"
        inv = self.pins
        synthetic_manifest.write_text(json.dumps([[p,*v,*(inv["selector"][p] if v!=inv["selector"][p] else [])]
                                                  for p,v in sorted(inv["stock"].items())]))
        self.pin(repro,"MANIFEST",synthetic_manifest)
        self.pin(repro,"MANIFEST_HASH",repro.stock.digest(synthetic_manifest))
        self.pin(repro,"CONSTRUCTION",{n:repro.selector.construction_digest(n,inv["selector"][collect.DIP+n][1])
                                       for n in repro.selector.OBJECTS})
        self.pin(repro,"HISTORICAL_LINK",repro.selector.link_digest(inv["selector"] | {str(repro.stock.LIB):self.actual["selector"]}))
        listing = self.work/"control-symbols.txt"
        listing.write_text("13800000 00000004 T private_stock_name\n13800020 00000018 t command\n")

    def trace(self, root, failed):
        driver = str(self.toolchain/"bin/arm-eabi-gcc")
        lib = root/"source/cios-lib"
        dip = root/"source/dip-plugin"
        lines = ["$ tar -xf " + str(root.parent/"inputs.tar")]
        if root.name == "probe":
            apply = "$ git apply --no-index --unidiff-zero --whitespace=error "
            lines.extend([apply+"--check "+str(root/"integration.patch"), apply+str(root/"integration.patch")])
        lines.extend(["$ g++ stripios_src/main.cpp -o stripios",repro.LIB_START,f"make: Entering directory '{lib}'",
                      *map(shlex.join,repro.lib_recipe(self.toolchain)),f"make: Leaving directory '{lib}'",repro.DIP_START,
                      f"make: Entering directory '{dip}'"])
        lines.extend(shlex.join([driver,*repro.selector.compile_argv(n)[1:]]) for n in repro.OBJECTS)
        lines.append(shlex.join([driver,*repro.ARCH,"-nostartfiles","-nostdlib","-Wl,-T,link.ld,-Map,dip-plugin.map",
                                 "-Wl,--gc-sections","-Wl,-static",*repro.OBJECTS,repro.LIB,"-lgcc","-o","dip-plugin.elf.orig"]))
        if failed:
            lines.extend(["arm-eabi-ld: section '.text' will not fit in region 'exe'",
                          "arm-eabi-ld: region 'exe' overflowed by 740 bytes",
                          "arm-eabi-ld: section .data loaded at [13802000,1380215f] overlaps section .text loaded at [13800020,138022e3]",
                          "collect2: ld returned 1 exit status","make: *** [Makefile:57: dip-plugin.elf] Error 1"])
        else:
            lines.append("../../stripios dip-plugin.elf.orig dip-plugin.elf")
        return "\n".join([*lines,f"make: Leaving directory '{dip}'",""])

    def write_journal(self):
        j = repro.Witness()
        j.write("stage","approval")
        j.write("revision","checkout",RUN[3])
        for k,v in (("image","ubuntu24"),("version",self.env["ImageVersion"]),("run",RUN[4]),("attempt",1),("uid",os.getuid())):
            j.write("runner",k,v)
        j.write("stage","inputs")
        j.write("pin","integration.patch",repro.selector.PINS["integration.patch"])
        j.write("stage","prepare")
        j.write("revision","d2x",repro.stock.REV)
        for k,v in (("source-tar",repro.stock.SOURCE_HASH),("r32",repro.stock.R32_HASH)):
            j.write("check",k,v)
        for k,v in (("gcc","4.5.1"),("ld","2.20.1.20100303"),("make","4.3"),("python","3.12.0")):
            j.write("tool",k,v)
        for side,root in self.sides.items():
            if side == "selector":
                j.write("stage","patch")
                for n in repro.selector.PREIMAGES:
                    j.write("pin","stock/"+collect.DIP+n,repro.selector.PREIMAGES[n])
                j.write("pin","integration.patch",repro.selector.PINS["integration.patch"])
                for n,h in repro.selector.PATCHED.items():
                    j.write("pin",collect.DIP+n,h)
            j.write("stage",root.name)
            log = self.work/(root.name+".log")
            repro.paired.build_records(root.name,root,log,j)
            if side == "stock":
                j.write("build","control","recipes-completed")
                j.write("build","control","original-linked")
                j.write("stage","inspect")
                collect.inspect.inspect(root,self.toolchain,j,listing_reader=collect.private_listing)
            else:
                self.assertTrue(repro.paired.complete_link(root,self.toolchain,tuple(repro.OBJECTS),log.read_text(),j,True))
                corroborated = collect.inspect.overflow(log.read_text(),root/collect.MAP,j)
                repro.paired.partial_objects(root,self.toolchain,j)
                for v in corroborated:
                    j.write("overflow",*v)
        j.write("private-digest","prepare","environment",repro.stock.digest(self.work/"preparation.log"))
        j.write("outcome","region-overflow")
        self.journal.write_text("".join(json.dumps(r)+"\n" for r in j.rows))

    def result(self):
        private = collect.private_rows(self.journal,self.steps,self.env)
        result = collect.compare(self.temp,private,RUN)
        return public.validate(result)

    def test_actual_pair_collector_after_expected_failure(self):
        rows = self.result()
        self.assertEqual(rows[-1],["result","limited","coverage","exact","pass","reproduced"])
        self.assertEqual(len([r for r in rows if r[0]=="object-id"]),4)
        self.assertEqual(len([r for r in rows if r[0]=="call-reloc"]),12)
        self.assertTrue(public.publish(rows,self.temp/"publication"))
        with self.assertRaises(ValueError):
            collect.private_rows(self.journal,self.steps | {"measure":"success"},self.env)

    def test_fresh_archive_digest_uses_link_input_and_ignores_separate_copy(self):
        path = self.sides["selector"]/repro.stock.LIB
        (self.work/"selector-archive-reconstruction.a").write_bytes(path.read_bytes())
        path.write_bytes(archive(self.members,self.index,999))
        self.write_journal()
        rows = self.result()
        self.assertEqual(rows[-1][3:],["different","pass","reproduced"])
        self.assertIn(["check","selector-archive-reconstruction","pass"],rows)
        self.assertIn(["check","selector-link-digest-history","mismatch"],rows)
        text = self.journal.read_text()
        current = next(r[3] for r in map(json.loads,text.splitlines()) if r[:3]==["private-digest","probe","link-inputs"])
        self.journal.write_text(text.replace(current,repro.HISTORICAL_LINK))
        with self.assertRaises(ValueError):
            self.result()

    def test_equal_historically_wrong_loose_objects_fail_on_both_sides(self):
        for p in (collect.DIP+"dip.o",repro.selector.direct.LIB+"sdio.o"):
            with self.subTest(p=p):
                original = (self.sides["stock"]/p).read_bytes()
                for root in self.sides.values():
                    (root/p).write_bytes(original+b"x")
                self.write_journal()
                rows = self.result()
                self.assertIn(["check","inventory","mismatch"],rows)
                self.assertEqual(rows[-1][-1],"unresolved")
                for root in self.sides.values():
                    (root/p).write_bytes(original)

    def test_selector_map_bytes_are_raw_even_when_extents_and_resolution_match(self):
        path = self.sides["selector"]/collect.MAP
        path.write_text(path.read_text().replace("Linker script and memory map","\nLinker script and memory map"))
        self.write_journal()
        rows = self.result()
        self.assertIn(["check","selector-overflow","pass"],rows)
        self.assertIn(["check","selector-partial-map","mismatch"],rows)
        self.assertEqual(rows[-1][3:],["exact","pass","unresolved"])

    def test_substituted_libgcc_and_archive_symbol_index(self):
        original = self.runtime.read_bytes()
        self.runtime.write_bytes(original+b"other runtime")
        rows = self.result()
        self.assertIn(["check","libgcc","mismatch"],rows)
        self.assertIn(["check","archive-members","pass"],rows)
        self.assertEqual(rows[-1][-1],"unresolved")
        self.runtime.write_bytes(original)
        path = self.sides["selector"]/repro.stock.LIB
        path.write_bytes(archive(self.members,[(GATES[0],1),(GATES[1],0)]))
        self.write_journal()
        rows = self.result()
        self.assertIn(["check","archive-members","mismatch"],rows)
        self.assertEqual(rows[-1][-1],"unresolved")

    def test_both_serial_traces_consume_every_driver_and_exact_link(self):
        for s,root in self.sides.items():
            lines = self.logs[s].splitlines()
            for obj in ("plugin.o","direct_syscalls.o"):
                i = next(i for i,l in enumerate(lines) if " -o "+obj+" " in l)
                for change in ([], [lines[i],lines[i]], [lines[i].replace("-Os","-O0")],
                               [lines[i+1],lines[i]]):
                    if change == [lines[i+1],lines[i]]:
                        modified = lines[:i]+change+lines[i+2:]
                    else:
                        modified = lines[:i]+change+lines[i+1:]
                    with self.subTest(side=s,object=obj,operation=change), self.assertRaises(ValueError):
                        repro.ordered_trace(root,self.toolchain,"\n".join(modified),s=="selector")
            with self.assertRaises(ValueError):
                repro.ordered_trace(root,self.toolchain,self.logs[s].replace("-lgcc","-lother"),s=="selector")

    def test_every_recipe_stays_in_its_verified_directory(self):
        for side, root in self.sides.items():
            log = self.work/(root.name+".log")
            original = log.read_text()
            for command in (" -o ios.o ", " -o direct_syscalls.o ", " rcs cios-lib.a ", " -o plugin.o ",
                            " -o dip_calls.o ", " -lgcc "):
                with self.subTest(side=side, command=command):
                    lines = original.splitlines()
                    i = next(i for i,line in enumerate(lines) if command in line)
                    lines[i:i+1] = ["make[1]: Entering directory '/other/dip'", lines[i],
                                    "make[1]: Leaving directory '/other/dip'"]
                    log.write_text("\n".join(lines)+"\n")
                    self.write_journal()
                    with self.assertRaises(ValueError):
                        repro.ordered_trace(root, self.toolchain, log.read_text(), side == "selector")
                    if side == "selector":
                        # The private selector construction claims now contradict their own trace.
                        with self.assertRaises(ValueError):
                            self.result()
                    else:
                        rows = self.result()
                        self.assertIn(["check","ordered-recipes","mismatch"], rows)
                        self.assertEqual(rows[-1][-1], "unresolved")
                        if command == " -lgcc ":
                            self.assertIn(["check","stock-archive","unresolved"], rows)
                            self.assertIn(["check","archive-members","unresolved"], rows)
            log.write_text(original)

    def test_relative_compile_input_cannot_leave_its_extraction(self):
        root = self.sides["selector"]
        source = root/repro.selector.direct.LIB/"ios.c"
        outside = self.temp/"other-ios.c"
        source.rename(outside)
        source.symlink_to(outside)
        with self.assertRaises(ValueError):
            repro.ordered_trace(root, self.toolchain, self.logs["selector"], failed=True)

    def test_honest_stock_stop_before_nm_requires_no_listing(self):
        rows = list(map(json.loads, self.journal.read_text().splitlines()))
        boundary = next(i+1 for i,r in enumerate(rows) if r[:2] == ["check","stock-elf"])
        self.journal.write_text("".join(json.dumps(r)+"\n" for r in rows[:boundary]))
        (self.work/"control-symbols.txt").rename(self.temp/"unreached-listing")
        with patch.object(collect, "private_listing", side_effect=AssertionError("unreached nm")):
            self.assertTrue(collect.collect_evidence(self.temp, self.journal, self.steps, self.env, RUN[3]))
        public_rows = list(map(json.loads, (self.temp/"dip-attribution-public/attribution.jsonl").read_text().splitlines()))
        self.assertIn(["check","stock-layout","pass"], public_rows)
        self.assertEqual(public_rows[-1][1:3], ["unresolved","interrupted"])

    def test_construction_claim_requires_its_actual_invocation_at_the_prefix(self):
        rows = list(map(json.loads, self.journal.read_text().splitlines()))
        log = self.work/"probe.log"
        original = log.read_text().splitlines()
        for name in (*repro.selector.OBJECTS, "link-inputs"):
            end = next(i+1 for i,r in enumerate(rows) if r[:3] == ["private-digest","probe",name])
            prefix = copy.deepcopy(rows[:end])
            self.journal.write_text("".join(json.dumps(r)+"\n" for r in prefix))
            self.assertEqual(self.result()[-1][1:3], ["unresolved","interrupted"])
            operand = " -lgcc " if name == "link-inputs" else " -o "+name+" "
            log.write_text("\n".join(l for l in original if operand not in l)+"\n")
            next(r for r in prefix if r[:3] == ["private-digest","probe","build-log"])[3] = repro.stock.digest(log)
            self.journal.write_text("".join(json.dumps(r)+"\n" for r in prefix))
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.result()
            log.write_text("\n".join(original)+"\n")

    def test_later_stage_or_overflow_requires_complete_preceding_inventories(self):
        rows = list(map(json.loads, self.journal.read_text().splitlines()))
        for kind, later in (("symbol", ["stage","patch"]), ("object", ["overflow"])):
            last = max(i for i,r in enumerate(rows) if r[0] == kind)
            # Ending before the last row is a possible interruption. Advancing past it proves completion.
            self.journal.write_text("".join(json.dumps(r)+"\n" for r in rows[:last]))
            self.assertEqual(self.result()[-1][1:3], ["unresolved","interrupted"])
            advanced = next(i+1 for i,r in enumerate(rows) if r[:len(later)] == later)
            for stop in (advanced, len(rows)):
                truncated = rows[:last]+rows[last+1:stop]
                self.journal.write_text("".join(json.dumps(r)+"\n" for r in truncated))
                with self.subTest(kind=kind, stop=stop), self.assertRaises(ValueError):
                    self.result()

    def test_failure_replay_stops_at_the_first_report_until_the_next_checkpoint(self):
        rows = list(map(json.loads, self.journal.read_text().splitlines()))
        first_report = next(i for i,r in enumerate(rows) if r[0] == "overflow-report")
        start = next(i for i,r in enumerate(rows) if r[:3] == ["private-digest","probe","plugin.o"])
        self.journal.write_text("".join(json.dumps(r)+"\n" for r in rows[:first_report+1]))
        with patch.object(collect.inspect, "attempted_ranges", side_effect=AssertionError("unreached map read")):
            self.assertEqual(self.result()[-1][1:3], ["unresolved","interrupted"])
        for keep in range(1, first_report-start):
            self.journal.write_text("".join(json.dumps(r)+"\n" for r in rows[:start+keep]+[rows[first_report]]))
            with self.subTest(construction_rows=keep), self.assertRaises(ValueError):
                self.result()

    def test_finish_checkpoint_requires_all_completed_failed_link_inspections(self):
        rows = list(map(json.loads, self.journal.read_text().splitlines()))
        finish = next(r for r in rows if r[:3] == ["private-digest","prepare","environment"])
        for kind in ("overflow-report","object","overflow"):
            positions = [i for i,r in enumerate(rows) if r[0] == kind]
            for stop in set((positions[0], positions[-1])):
                self.journal.write_text("".join(json.dumps(r)+"\n" for r in rows[:stop]+[finish]))
                with self.subTest(kind=kind, stop=stop), self.assertRaises(ValueError):
                    self.result()

    def test_failed_probe_diagnostics_and_construction_precede_overflow(self):
        rows = list(map(json.loads, self.journal.read_text().splitlines()))
        first = next(i for i,r in enumerate(rows) if r[:3] == ["private-digest","probe","plugin.o"])
        report = next(i for i,r in enumerate(rows) if r[0] == "overflow-report")
        self.assertEqual([r[:2] for r in rows[first-3:first]], [["diagnostic","link"]]*3)
        reordered = rows[:first-3]+rows[first:report]+rows[first-3:first]+rows[report:]
        skipped = rows[:first]+[rows[report]]
        for label, impossible in (("late diagnostics",reordered), ("absent construction",skipped),
                                  ("omitted diagnostics",rows[:first-3]+rows[first:first+1])):
            self.journal.write_text("".join(json.dumps(r)+"\n" for r in impossible))
            with self.subTest(label=label), self.assertRaises(ValueError):
                self.result()

        # If the real producer cannot confirm the recipe, it writes no
        # construction block and still inspects the linker's range reports.
        root = self.sides["selector"]
        log = self.work/"probe.log"
        trace = log.read_text().replace("-lgcc", "-lother")
        log.write_text(trace)
        sink = repro.Witness()
        repro.paired.build_records("probe", root, log, sink)
        self.assertFalse(repro.paired.complete_link(root,self.toolchain,tuple(repro.OBJECTS),trace,sink,True))
        prefix = rows[:rows.index(["stage","probe"])+1]+sink.rows+[rows[report]]
        self.journal.write_text("".join(json.dumps(r)+"\n" for r in prefix))
        self.assertEqual(self.result()[-1][1:3], ["unresolved","interrupted"])

    def test_collector_accepts_every_setup_and_measurement_write_boundary(self):
        lines = self.journal.read_text().splitlines(keepends=True)
        setup = next(i for i,line in enumerate(lines) if json.loads(line) == ["stage","inputs"])
        self.assertEqual((setup, len(lines)-setup), (7, 143))
        for stop in range(1, len(lines)+1):
            self.journal.write_text("".join(lines[:stop]))
            steps = dict.fromkeys(self.steps, "skipped") if stop <= setup else self.steps
            with self.subTest(stop=stop):
                self.assertTrue(collect.collect_evidence(self.temp,self.journal,steps,self.env,RUN[3]))
                (self.temp/"dip-attribution-public").rename(self.temp/f"prefix-{stop}")

    def test_four_individual_historical_identities_and_both_construction_digests(self):
        for s in self.sides:
            for name in repro.selector.OBJECTS:
                p = self.sides[s]/collect.DIP/name
                original = p.read_bytes()
                p.write_bytes(original+b"x")
                self.write_journal()
                rows = self.result()
                self.assertIn(["check","four-objects","mismatch"],rows)
                self.assertEqual(rows[-1][-1],"unresolved")
                p.write_bytes(original)
        self.write_journal()
        for n in repro.selector.OBJECTS:
            with patch.dict(repro.CONSTRUCTION,{n:"0"*64}):
                self.assertIn(["check","selector-construction","mismatch"],self.result())

    def test_verified_preimages_postimages_control_and_duplicate_paths(self):
        for side,root in self.sides.items():
            for n in repro.selector.PREIMAGES:
                p = root/collect.DIP/n
                original = p.read_bytes()
                p.write_bytes(original+b"x")
                with self.assertRaises(ValueError):
                    self.result()
                p.write_bytes(original)
        for suffix in (collect.ORIGINAL,collect.MAP):
            p = self.sides["stock"]/suffix
            original = p.read_bytes()
            p.write_bytes(original+b"x")
            with self.assertRaises(ValueError):
                self.result()
            p.write_bytes(original)
        root = self.sides["stock"]
        p = root/collect.DIP/"extra.o"
        p.write_bytes(binary([]))
        self.assertIn(["check","inventory","mismatch"],self.result())

    def test_forged_public_rows_and_private_diagnostics_without_witness(self):
        rows = self.result()
        forged = copy.deepcopy(rows)
        for r in forged:
            if r[0] == "slice" and r[4] in ("plugin","wbfs"):
                r[4] = {"plugin":"wbfs","wbfs":"plugin"}[r[4]]
        with self.assertRaises(ValueError):
            public.publish(self.result(),self.temp/"public",forged)
        path = self.work/"probe.log"
        path.write_text(path.read_text().replace("overflowed by 740","overflowed by 739"))
        with self.assertRaises(ValueError):
            self.result()

    def test_changed_map_toolchain_spelling_preserves_independent_archive_result(self):
        path = self.sides["selector"]/collect.MAP
        alternate = str(self.runtime.parent)+"/./"+self.runtime.name
        path.write_text(path.read_text().replace(str(self.runtime),alternate))
        self.write_journal()
        rows = self.result()
        self.assertEqual(rows[-1][3:],["exact","pass","unresolved"])
        self.assertIn(["check","selector-overflow","pass"],rows)
        self.assertIn(["check","ordered-link","pass"],rows)

    def archive_result(self, raw):
        """Give the synthetic historical map the same bytes so identity cannot mask false archive claims."""
        path = self.sides["selector"]/collect.MAP
        path.write_text(raw)
        self.write_journal()
        with patch.object(repro, "PARTIAL_MAP", repro.identity(path)):
            rows = self.result()
        self.assertIn(["check", "selector-partial-map", "pass"], rows)
        return rows

    def reject_comparison_map(self, raw):
        path = self.sides["selector"]/collect.MAP
        path.write_text(raw)
        self.write_journal()
        with patch.object(repro, "PARTIAL_MAP", repro.identity(path)):
            self.rejected_entry(collect.COMPARISON)

    def common_maps(self, commons):
        self.make_pair(gate_payload=gate_object(commons=commons))
        owner = f"{repro.LIB}({self.members[0][0]})"
        raw_maps = {}
        for side, root in self.sides.items():
            path = root/collect.MAP
            raw = path.read_text()
            address = (0x13802340, 0x13802360)[side == "selector"]
            end = address
            table = "Allocating common symbols\nCommon symbol       size              file\n\n"
            locations = ""
            for name, alignment, size, _, _ in commons:
                end = (end+alignment-1) & -alignment
                table += f"{name}\n                    {size:#x}               {owner}\n"
                locations += f"                {end:#x}                {name}\n"
                end += size
            raw = raw.replace("Discarded input sections",table+"\nDiscarded input sections")
            raw += f" *(COMMON)\n COMMON {address:#x} {end-address:#x} {owner}\n"+locations
            raw_maps[side] = raw
            path.write_text(raw)
            if side == "stock":
                normalised = raw.replace(str(self.toolchain)+"/",collect.inspect.STOCK_TOOLS+"/").encode()
                self.pin(collect.inspect,"STOCK_MAP",hashlib.sha256(normalised).hexdigest())
        return raw_maps["selector"], owner

    def test_archive_common_table_owner_and_extent_must_match_selected_member(self):
        name = "common_allocation_only"
        raw, owner = self.common_maps([(name,4,4,0x11,0xfff2)])
        table = f"{name}\n                    0x4               {owner}"
        contribution = f" COMMON 0x13802360 0x4 {owner}"
        self.assertIn(table,raw)
        self.assertIn(contribution,raw)
        other = "unlisted.a"
        (self.sides["selector"]/collect.DIP/other).write_bytes((self.sides["selector"]/repro.stock.LIB).read_bytes())
        for label, modified, state in (
                ("verified",raw,"pass"),
                ("equivalent table path",raw.replace(table,table.replace(repro.LIB,"../cios-lib/./cios-lib.a")),"pass"),
                ("unlisted table owner",raw.replace(table,table.replace(repro.LIB,other)),"mismatch"),
                ("member without symbol",raw.replace(table,table.replace(owner,repro.LIB+"(ios.o)")),"mismatch"),
                ("inflated BSS",raw.replace(contribution,contribution.replace(" 0x4 "," 0x4000 ")),"mismatch"),
                ("wrong table size",raw.replace(table,table.replace("0x4","0x8")),"mismatch"),
                ("second BSS owner",raw+f" COMMON 0x13802368 0x4 dma.o\n                0x13802368  {name}\n","mismatch"),
                ("missing table entry",raw.replace(table,""),"unresolved"),
                ("missing contribution",raw.replace(contribution,""),"unresolved")):
            with self.subTest(case=label):
                rows = self.archive_result(modified)
                self.assertIn(["check","archive-members",state],rows)
                self.assertEqual(rows[-1][4],state)

    def test_archive_common_internal_padding_stays_in_ram(self):
        raw, _ = self.common_maps([("first_common",4,4,0x11,0xfff2),("aligned_common",8,1,0x11,0xfff2)])
        # External linker fill begins at the exclusive end of the nine-byte member.
        raw += " *fill* 0x13802369 0x7\n"
        rows = self.archive_result(raw)
        self.assertEqual(rows[-1][3:], ["exact","pass","reproduced"])
        for side in self.sides:
            self.assertEqual([r[3] for r in rows if r[:2] == ["slice",side] and r[4] == "cios-lib"], [4])
        misplaced = raw.replace("0x13802368                aligned_common","0x13802364                aligned_common")
        self.assertNotEqual(misplaced,raw)
        self.assertIn(["check","archive-members","mismatch"],self.archive_result(misplaced))
        overlapping = raw.replace("*fill* 0x13802369","*fill* 0x13802364")
        self.assertIn(["check","archive-members","mismatch"],self.archive_result(overlapping))

    def test_archive_member_spelling_binds_to_loaded_files_and_ledger(self):
        root = self.sides["selector"]
        raw = (root/collect.MAP).read_text()
        alias = "../cios-lib/./cios-lib.a"
        # Use three spellings for LOAD, the extraction and its actual placed contribution.
        raw = raw.replace("LOAD "+repro.LIB+"\n", "LOAD "+alias+"\n")
        raw = raw.replace(repro.LIB+"(", str(root/repro.stock.LIB)+"(", 1)
        raw = raw.replace(repro.LIB+"(", alias+"(")
        rows = self.archive_result(raw)
        self.assertEqual(rows[-1][3:], ["exact", "pass", "reproduced"])
        for side in self.sides:
            charges = [r[3] for r in rows if r[:2] == ["slice",side] and r[4] == "cios-lib"]
            self.assertEqual(charges, [4])

    def test_archive_extractions_and_contributions_cannot_escape_or_duplicate_accounting(self):
        root = self.sides["selector"]
        raw = (root/collect.MAP).read_text()
        selected = f"{repro.LIB}({self.members[0][0]})"
        extraction = f"{selected}  plugin.o ({GATES[0]})"
        contribution = f" .text.member {ORIGIN+56:#x} 0x4 {selected}"
        self.assertIn(extraction, raw)
        self.assertIn(contribution, raw)
        unlisted = "unlisted-library.a"
        (root/collect.DIP/unlisted).write_bytes((root/repro.stock.LIB).read_bytes())
        alias = "../cios-lib/./cios-lib.a"
        for label, extra in (
                ("wrong member via alias", f"{alias}(ios.o) plugin.o ({GATES[0]})"),
                ("unlisted archive", f"{unlisted}(ios.o) plugin.o ({GATES[0]})"),
                ("duplicate member", extraction.replace(repro.LIB, alias)),
                ("unexplained runtime member", f"{self.runtime}(runtime.o) plugin.o (lib_helper)")):
            with self.subTest(extraction=label):
                rows = self.archive_result(raw.replace(extraction, extraction+"\n"+extra))
                self.assertIn(["check","archive-members","mismatch"],rows)
                self.assertEqual(rows[-1][-1],"unresolved")
        for label, extra in (
                ("unlisted contribution", contribution.replace(repro.LIB,unlisted)),
                ("duplicate member section", contribution.replace(repro.LIB,alias).replace(f"{ORIGIN+56:#x}",f"{ORIGIN+64:#x}")),
                ("invented member section", contribution.replace(repro.LIB,alias).replace(".text.member",".bogus")),
                ("unrecognised section name", contribution.replace(repro.LIB,unlisted).replace(".text.member","odd_name"))):
            with self.subTest(contribution=label):
                rows = self.archive_result(raw.replace(contribution, contribution+"\n"+extra))
                self.assertIn(["check","archive-members","mismatch"],rows)
                self.assertEqual(rows[-1][-1],"unresolved")

    def test_missing_relevant_archive_witness_leaves_equivalence_unresolved(self):
        raw = (self.sides["selector"]/collect.MAP).read_text()
        selected = f"{repro.LIB}({self.members[0][0]})"
        extraction = f"{selected}  plugin.o ({GATES[0]})"
        contribution = f" .text.member {ORIGIN+56:#x} 0x4 {selected}"
        for omitted in ((extraction,), (contribution,), (extraction, contribution)):
            with self.subTest(omitted=omitted):
                incomplete = raw
                for row in omitted:
                    self.assertIn(row,incomplete)
                    incomplete = incomplete.replace(row, "")
                rows = self.archive_result(incomplete)
                self.assertIn(["check","archive-members","unresolved"],rows)
                self.assertEqual(rows[-1][3:], ["exact","unresolved","unresolved"])

    def test_unparseable_archive_member_contribution_prevents_fresh_equivalence(self):
        raw = (self.sides["selector"]/collect.MAP).read_text()
        line = " .text.unplaced invalid-size ../cios-lib/./cios-lib.a(ios.o)\n"
        rows = self.archive_result(raw.replace(".data 0x13802000",line+".data 0x13802000"))
        self.assertIn(["check","archive-members","unresolved"],rows)

    def test_incomplete_load_cannot_publish_complete_account(self):
        complete = self.result()
        path = comparison_obligation_map(self.sides["selector"], "none", "load-before")
        self.pin(repro, "PARTIAL_MAP", repro.identity(path))
        self.write_journal()
        with self.assertRaises(collect.CollectionFailure) as failure:
            collect.collect_evidence(self.temp, self.journal, self.steps, self.env, RUN[3], candidate=complete)
        self.assertEqual(failure.exception.status, collect.PUBLICATION)
        self.assertFalse((self.temp/"dip-attribution-public/attribution.jsonl").exists())

    def test_partial_map_retains_independent_range_and_inventory_checks(self):
        root = self.sides["selector"]
        (root/collect.DIP/"alias.a").symlink_to("plugin.o")
        raw = malformed_contribution_map((root/collect.MAP).read_text(), "plugin.o", "after", False)
        for extra in (f" *fill* {ORIGIN+40:#x} 0x2 00\n",
                      f" .text.secret {ORIGIN+128:#x} 0x18 alias.a\n"):
            with self.subTest(record=extra):
                self.reject_comparison_map(raw.replace(".data 0x13802000", extra+".data 0x13802000"))

    def test_paired_links_can_select_different_members_from_the_same_libraries(self):
        root = self.sides["selector"]
        # Only this side gains a real undefined symbol supplied by the runtime archive.
        (root/collect.DIP/"dma.o").write_bytes(binary([], [("lib_helper",0,0,0x10,0)]))
        observed = (root/collect.MAP).read_text()
        alias = str(self.runtime.parent)+"/./"+self.runtime.name
        extraction = f"{alias}(runtime.o)   ./dma.o (lib_helper)\n\n"
        observed = observed.replace("Discarded input sections",extraction+"Discarded input sections")
        contribution = f" .text {ORIGIN+68:#x} 0x2 {self.runtime}(runtime.o)\n"
        observed = observed.replace(".data 0x13802000",contribution+".data 0x13802000")
        rows = self.archive_result(observed)
        self.assertIn(["check","archive-members","pass"],rows)
        self.assertIn(["check","libgcc","pass"],rows)

    def test_archive_index_requires_the_last_name_terminator_inside_the_payload(self):
        path = self.sides["selector"]/repro.stock.LIB
        data = bytearray(path.read_bytes())
        size = int(data[56:66])
        end = 68+size
        self.assertEqual(data[end-1], 0)
        data[56:66] = f"{size-1:<10}".encode()
        if size % 2:
            # Keep all member identities and indexed offsets correct after removing the old padding.
            del data[end-1:end+1]
            count, = struct.unpack_from(">I", data, 68)
            for i in range(count):
                offset = 72+4*i
                old, = struct.unpack_from(">I",data,offset)
                struct.pack_into(">I",data,offset,old-2)
        else:
            data[end-1] = 10
        with self.assertRaises(ValueError):
            ar.Archive(data)
        path.write_bytes(data)
        self.write_journal()
        rows = self.result()
        self.assertIn(["check","archive-members","mismatch"],rows)
        self.assertEqual(rows[-1][3:],["different","mismatch","unresolved"])

    def test_archive_path_and_size_are_bound_to_side_and_missing_reference_is_unresolved(self):
        manifest = repro.MANIFEST
        rows = json.loads(manifest.read_bytes())
        plugin = next(r for r in rows if r[0] == collect.DIP+"plugin.o")
        for change in ([plugin[0],*plugin[3:],*plugin[1:3]], [plugin[0],plugin[1]+1,*plugin[2:]]):
            manifest.write_text(json.dumps([change if r is plugin else r for r in rows]))
            with patch.object(repro,"MANIFEST_HASH",repro.stock.digest(manifest)):
                result = self.result()
                self.assertIn(["check","four-objects","mismatch"],result)
                self.assertEqual(result[-1][-1],"unresolved")
        with patch.object(repro,"MANIFEST",self.temp/"absent"):
            result = self.result()
            self.assertIn(["check","inventory","unresolved"],result)
            self.assertEqual(result[-1][-1],"unresolved")

    def test_collector_rejects_forged_aliases_and_withholds_the_identifying_join(self):
        rows = self.result()
        alias = next(r for r in rows if r[:5] == ["symbol","selector","plugin",1,4])
        false = [r for r in rows if r is not alias]
        with self.assertRaises(ValueError):
            collect.collect_evidence(self.temp,self.journal,self.steps,self.env,RUN[3],candidate=false)
        self.assertFalse(collect.collect_evidence(self.temp,self.journal,self.steps,self.env,RUN[3],withhold=True))
        self.assertFalse((self.temp/"dip-attribution-public").exists())
        self.assertTrue(collect.collect_evidence(self.temp,self.journal,self.steps,self.env,RUN[3]))
        destination = self.temp/"dip-attribution-public"
        self.assertEqual(list(destination.iterdir()),[destination/"attribution.jsonl"])
        self.assertEqual(list(map(json.loads,(destination/"attribution.jsonl").read_text().splitlines())),rows)

    def test_unexpected_link_stops_before_disassembly(self):
        import shutil
        work = self.temp/"synthetic-success"
        work.mkdir()
        (work/"preparation.log").write_bytes(b"synthetic")
        def control(root, inputs, env, stream):
            shutil.copytree(self.sides["stock"],root,dirs_exist_ok=True)
            stream.write(self.trace(root,False))
        def integrate(root, inputs, stream, sink):
            shutil.copytree(self.sides["selector"],root,dirs_exist_ok=True)
            return tuple(repro.OBJECTS)
        def linked(root, env, stream):
            (root/collect.ORIGINAL).write_bytes(self.original)
            (root/repro.stock.DIP.with_suffix(".elf")).write_bytes(b"synthetic")
            stream.write(self.trace(root,False))
        requests = []
        (work/"control-symbols.txt").write_bytes((self.work/"control-symbols.txt").read_bytes())
        def listing(*args):
            requests.append((args[0].name,args[2]))
            return collect.private_listing(*args)
        with patch.object(repro.stock,"build",control), patch.object(repro.stock,"compile_extraction",linked), \
                patch.object(repro.paired,"integrate",integrate), patch.object(collect.inspect,"private_listing",listing), \
                patch.object(repro.stock,"inventory"):
            sink = repro.Witness()
            self.assertEqual(repro.paired.measure_pair(work,{"DEVKITARM":str(self.toolchain)},sink,
                                                       stop_at_selector_link=True),1)
        self.assertEqual(requests,[("control","symbols")])
        self.assertEqual(sink.rows[-1],["outcome","linked-inspection-unresolved"])

    def test_relaxed_section_cannot_lend_its_placement_to_a_same_named_function(self):
        def plugin(side):
            if side == 0:
                return code_object(side)
            sections = [(".text.secret", bytes(24), 6, 2, 0),
                        (".text.secret", bytes(32), 6, 2, 0),
                        (".text.discard", bytes(2), 6, 2, 0)]
            symbols = [("$t", 0, 0, 0, 1), ("$t", 0, 0, 0, 2),
                       ("command", 1, 24, 2, 1), ("forwardIoctl", 1, 32, 0x12, 2),
                       (GATES[0], 0, 0, 0x10, 0), (GATES[1], 0, 0, 0x10, 0)]
            return binary(sections, symbols)

        self.make_pair(plugin_factory=plugin)
        path = self.sides["selector"]/collect.MAP
        placed = f"{ORIGIN+32:#x} 0x18 plugin.o\n"
        raw = path.read_text()
        self.assertEqual(raw.count(placed), 1)
        path.write_text(raw.replace(placed, placed + "                     0x20 (size before relaxing)\n"))
        self.pin(repro, "PARTIAL_MAP", repro.identity(path))
        self.write_journal()
        rows = self.result()

        self.assertEqual(rows[-1], ["result", "limited", "coverage", "exact", "pass", "reproduced"])
        self.assertIn(["slice", "selector", 32, 24, "plugin", "input"], rows)
        for i, length in ((1, 24), (2, 32)):
            self.assertIn(["section", "selector", "plugin", i, "text", length, "unresolved"], rows)
        self.assertFalse(any(r[:3] == ["place", "selector", "plugin"] for r in rows))
        for name in ("command", "forwardIoctl"):
            self.assertEqual(maps.opportunity_bound(rows, {("plugin", name)}), (0, None, "uncertain"))

    def test_backend_veneer_is_charged_separately_on_each_side(self):
        # Equal costs must be observable on each side even though they cancel in the delta.
        for side, root in self.sides.items():
            path = root/collect.MAP
            stub = f" .text.stub {ORIGIN+64:#x} 0x8 linker stubs\n"
            unknown = (f" .text.stub {ORIGIN+72:#x} 0x8 unrecognised owner\n"
                       f" .text.other {ORIGIN+80:#x} 0x8 linker stubs\n")
            raw = path.read_text().replace(".data 0x13802000", stub + unknown + ".data 0x13802000")
            path.write_text(raw)
            if side == "stock":
                normalised = raw.replace(str(self.toolchain)+"/", collect.inspect.STOCK_TOOLS+"/").encode()
                self.pin(collect.inspect, "STOCK_MAP", hashlib.sha256(normalised).hexdigest())
            else:
                self.pin(repro, "PARTIAL_MAP", repro.identity(path))
        self.write_journal()
        rows = self.result()
        delta, _ = maps.difference(rows, {"stock": 6708, "selector": 8932})
        self.assertEqual(delta["linker", "veneer"], 0)
        for side in self.sides:
            veneers = [r for r in rows if r[:2] == ["slice", side] and r[4:] == ["linker", "veneer"]]
            self.assertEqual(veneers, [["slice", side, 64, 8, "linker", "veneer"]])
            self.assertTrue(any(r[:2] == ["slice", side] and r[2] <= 72 and 88 <= r[2]+r[3]
                                and r[4:] == ["unknown", "residual"] for r in rows))

    def test_whole_ledger_saving_bound_and_explicit_exclusions(self):
        rows = self.result()
        candidates = {("plugin","command")}
        self.assertEqual(maps.opportunity_bound(rows,candidates),(24,None,"uncertain"))
        self.assertEqual(maps.opportunity_bound(rows,candidates,[]),(24,8932,"uncertain"))
        exclusions = []
        for r in rows:
            if r[:2] == ["slice","selector"] and r[4] != "plugin":
                a,b = r[2],r[2]+r[3]
                exclusions.append(((a,b,r[4],r[5]),a,b,"synthetic fixture fixes these bytes and their layout"))
        self.assertEqual(maps.opportunity_bound(rows,candidates,exclusions),(24,24,"ruled-out"))
        with self.assertRaises(ValueError):
            maps.opportunity_bound(rows,candidates,[((0,8932,"linker","fill"),0,8932,"unsupported")])

    def test_substituted_symlink_to_another_pinned_runtime_is_unresolved(self):
        self.runtime.rename(self.runtime.with_suffix(".original"))
        self.runtime.symlink_to("other.a")
        rows = self.result()
        self.assertIn(["check","inputs","mismatch"],rows)
        self.assertNotIn(["check","libgcc","pass"],rows)
        self.assertEqual(rows[-1][-1],"unresolved")

    def rejected_entry(self, status):
        env = self.env | {k.upper():v for k,v in self.steps.items()} | {
            "RUNNER_TEMP":str(self.temp),"GITHUB_OUTPUT":str(self.temp/"outputs")}
        path = self.temp/"dip-sizing-evidence/sizing.jsonl"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(self.journal.read_bytes())
        with patch.object(collect,"checkout",return_value=RUN[3]), patch.object(os,"geteuid",return_value=1000):
            self.assertEqual(collect.entry(["collect"],env),status)
        self.assertFalse((self.temp/"dip-attribution-public/attribution.jsonl").exists())
        self.assertFalse((self.temp/"outputs").exists())

    def check_result(self, rows, terminal, changes, omitted=()):
        expected = {n:"pass" for n in public.CHECKS if not n.endswith("-reconstruction") and n not in omitted}
        self.assertEqual({r[1]:r[2] for r in rows if r[0] == "check"},expected | changes)
        self.assertEqual(rows[-1],["result",*terminal])

    def test_ancillary_compiler_output_preserves_dip_construction_prefix(self):
        log = self.work/"probe.log"
        log.write_text(log.read_text().replace(
            f"make: Leaving directory '{self.sides['selector']/repro.stock.LIB.parent}'",
            f"In file included from ios.c:12:\nmake: Leaving directory '{self.sides['selector']/repro.stock.LIB.parent}'"))
        self.write_journal()
        rows = self.result()
        self.check_result(rows,("unresolved","construction","exact","pass","unresolved"),
                          {"ordered-recipes":"unresolved","historical-placement":"unresolved"},
                          ("ordered-link","selector-construction","stock-account","selector-account"))
        ancillary = log.read_text()
        lib = self.sides["selector"]/repro.stock.LIB.parent
        log.write_text(ancillary.replace(f"directory '{lib}'", "directory '/wrong'"))
        self.write_journal()
        self.rejected_entry(collect.SELECTOR_REPLAY)
        log.write_text(ancillary.replace(" -o ios.o ", " -o other.o "))
        self.write_journal()
        self.assertIn(["check","ordered-recipes","mismatch"],self.result())
        log.write_text(ancillary)
        self.write_journal()
        log.write_text(log.read_text().replace(" -o plugin.o ", " -o elsewhere.o "))
        entries = list(map(json.loads,self.journal.read_text().splitlines()))
        next(r for r in entries if r[:3] == ["private-digest","probe","build-log"])[3] = repro.stock.digest(log)
        self.journal.write_text("".join(json.dumps(r)+"\n" for r in entries))
        self.rejected_entry(collect.SELECTOR_REPLAY)

    def test_unavailable_and_contradictory_nm_reread(self):
        query = repro.subprocess.check_output.side_effect
        def missing(argv, **kwargs):
            if argv[1] == "-nS":
                raise subprocess.CalledProcessError(1,argv)
            return query(argv,**kwargs)
        with patch.object(repro.subprocess,"check_output",side_effect=missing):
            rows = self.result()
            self.assertEqual([r for r in rows if r[0] == "check"],[["check","stock-layout","pass"]])
            self.assertEqual(rows[-1],["result","unresolved","interrupted","unresolved","unresolved","unresolved"])
            self.assertEqual({r[0] for r in rows},{"run","control","span","check","result"})
        def conflict(argv, **kwargs):
            return b"conflicting private name" if argv[1] == "-nS" else query(argv,**kwargs)
        with patch.object(repro.subprocess,"check_output",side_effect=conflict):
            self.rejected_entry(collect.STOCK_REPLAY)

    def test_failed_runtime_query_preserves_identities(self):
        query = repro.subprocess.check_output.side_effect
        def missing(argv, **kwargs):
            if argv[-1] == "-print-libgcc-file-name":
                raise subprocess.CalledProcessError(1,argv)
            return query(argv,**kwargs)
        with patch.object(repro.subprocess,"check_output",side_effect=missing):
            self.check_result(self.result(),("unresolved","construction","exact","unresolved","unresolved"),
                              dict.fromkeys(("libgcc","ordered-link","archive-members","historical-placement"),"unresolved"),
                              ("stock-account","selector-account"))

    def test_size_listing_with_ordinary_string_table(self):
        root = self.sides["selector"]
        path = root/collect.DIP/"wbfs.o"
        data = bytearray(binary([(".text.wbfs",b"xx",6,2,0), (".strings",b"\0abc\0",0,1,0)]))
        headers = struct.unpack_from(">I",data,32)[0]
        struct.pack_into(">I",data,headers+2*40+4,3)  # Ordinary SHT_STRTAB, distinct from the symbol/name tables.
        path.write_bytes(data)
        self.size_reports["wbfs.o"] = "wbfs.o  :\nsection    size   addr\n.text.wbfs    2   0\n.strings    5   0\nTotal   7\n"
        self.write_journal()
        entries = list(map(json.loads,self.journal.read_text().splitlines()))
        observed = [r for r in entries if r[:2] == ["object","wbfs.o"]]
        self.assertEqual(observed,[["object","wbfs.o",".text",2],["object","wbfs.o","other",5]])
        self.check_result(self.result(),("unresolved","identity","exact","pass","unresolved"),
                          dict.fromkeys(("inventory","four-objects","selector-construction","selector-link-digest-history",
                                         "historical-placement"),"mismatch"),("stock-account","selector-account"))
        observed[-1][-1] += 1
        self.journal.write_text("".join(json.dumps(r)+"\n" for r in entries))
        self.rejected_entry(collect.SELECTOR_REPLAY)

    def test_unavailable_linked_symbols_preserve_selector_account(self):
        # A local label outside nm's retained kinds can occur in the linked
        # static table even when the stock producer's ASCII listing is valid.
        data = bytearray(self.original)
        struct.pack_into(">IIIBBH", data, 12848, 28, 0, 0, 0x10, 0, 0xfff1)
        data[13228:13230] = b"\xff\0"
        struct.pack_into(">I", data, 16384+9*40+20, 30)
        struct.pack_into(">I", data, 16384+8*40+20, 64)
        self.original = bytes(data)
        self.make_pair()
        self.write_journal()
        with patch.object(public, "difference", side_effect=AssertionError("unreached subtraction")):
            rows = self.result()
        self.check_result(rows, ("unresolved","interrupted","exact","pass","reproduced"), {"stock-account":"unresolved"})
        self.assertFalse(any(r[:2] == ["slice","stock"] for r in rows))
        self.assertEqual(sum(r[3] for r in rows if r[:2] == ["slice","selector"]),8932)

    def test_private_symbol_encoding_preserves_inventory_mismatch(self):
        path = self.sides["selector"]/collect.DIP/"plugin.o"
        path.write_bytes(path.read_bytes().replace(b"private.helper.42",b"private.helper.\xfe2"))
        self.write_journal()
        rows = self.result()
        self.check_result(rows,("unresolved","identity","exact","unresolved","unresolved"),
                          {"inventory":"mismatch","four-objects":"mismatch","selector-link-digest-history":"mismatch",
                           "selector-construction":"mismatch","historical-placement":"mismatch",
                           "archive-members":"unresolved","libgcc":"unresolved"},("stock-account","selector-account"))
        self.assertFalse(any(r[0] in ("section","place","symbol") for r in rows))
        self.assertNotIn("private.helper",json.dumps(rows))

    def test_stock_and_selector_artifact_require_preceding_log(self):
        rows = list(map(json.loads,self.journal.read_text().splitlines()))
        for run,token in (("probe",collect.SELECTOR_REPLAY),("control",collect.STOCK_REPLAY)):
            i = next(i for i,r in enumerate(rows) if r[:3] == ["private-digest",run,"build-log"])
            self.assertEqual(rows[i+1][:2],["artifact",run])
            self.journal.write_text("".join(json.dumps(r)+"\n" for r in rows[:i]+[rows[i+1]]))
            self.rejected_entry(token)
            # A physically absent later artifact need not be inspected at this boundary.
            later = next(r for r in rows[i+2:] if r[:2] == ["artifact",run])
            (self.work/run/later[2]).unlink()
            self.journal.write_text("".join(json.dumps(r)+"\n" for r in rows[:i+2]))
            partial = self.result()
            checks = [["check","stock-layout","pass"],["check","inputs","pass"]] if run == "probe" else []
            self.assertEqual([r for r in partial if r[0] == "check"],checks)
            self.assertEqual(partial[-1],["result","unresolved","interrupted","unresolved","unresolved","unresolved"])

    def make_pair_with_tied_sections(self, alignments=(2, 2)):
        def plugin(side):
            if not side:
                return code_object()
            sections = [(".text.secret",bytes(24),6,2,0)]
            sections.extend((".text.discard",b"xx",6,align,0) for align in alignments)
            return binary(sections,[(name,0,0,0x10,0) for name in GATES])
        self.make_pair(plugin_factory=plugin)

    def test_identical_discard_rows_and_duplicate_positive_placement(self):
        self.make_pair_with_tied_sections()
        path = self.sides["selector"]/collect.MAP
        raw = path.read_text().replace(" .text.discard 0x0 0x2 plugin.o\n"," .text.discard 0x0 0x2 plugin.o\n"*2)
        rows = self.archive_result(raw)
        self.assertEqual(rows[-1],["result","limited","coverage","exact","pass","reproduced"])
        for i in (2,3):
            self.assertIn(["section","selector","plugin",i,"text",2,"unresolved"],rows)
        repeated = f" .text.secret {ORIGIN+32:#x} 0x18 plugin.o\n"
        path.write_text(raw.replace(".data 0x13802000",repeated+".data 0x13802000"))
        self.write_journal()
        self.rejected_entry(collect.COMPARISON)

    def test_map_dispositions_share_the_input_inventory(self):
        self.make_pair_with_tied_sections()
        path = self.sides["selector"]/collect.MAP
        discard = " .text.discard 0x0 0x2 plugin.o\n"
        placement = f" .text.discard {ORIGIN+70:#x} 0x2 plugin.o\n"
        raw = path.read_text().replace(".data 0x13802000",placement+".data 0x13802000")
        rows = self.archive_result(raw)
        self.assertIn(["check","selector-account","pass"],rows)
        self.assertIn(["slice","selector",70,2,"plugin","input"],rows)
        for index in (2,3):
            self.assertIn(["section","selector","plugin",index,"text",2,"unresolved"],rows)
        self.reject_comparison_map(raw.replace(discard,discard*2))

    def test_tied_placements_require_compatible_section_alignments(self):
        self.make_pair_with_tied_sections(alignments=(2, 8))
        path = self.sides["selector"]/collect.MAP
        raw = path.read_text().replace(" .text.discard 0x0 0x2 plugin.o\n", "")
        for second in (74, 80):
            # Offsets 70 and 74 each need the sole two-byte-aligned section.
            placements = "".join(f" .text.discard {ORIGIN+offset:#x} 0x2 plugin.o\n" for offset in (70,second))
            modified = raw.replace(".data 0x13802000",placements+".data 0x13802000")
            with self.subTest(second=second):
                if second == 74:
                    self.reject_comparison_map(modified)
                else:
                    rows = self.archive_result(modified)
                    for offset in (70,second):
                        self.assertIn(["slice","selector",offset,2,"plugin","input"],rows)
                    for index in (2,3):
                        self.assertIn(["section","selector","plugin",index,"text",2,"unresolved"],rows)

    def test_duplicate_loose_placement_uses_canonical_identity(self):
        path = self.sides["selector"]/collect.MAP
        original = path.read_text()
        directory = self.sides["selector"]/collect.DIP
        (directory/"plugin-alias").symlink_to("plugin.o")
        for spelling in ("plugin.o","./plugin.o","plugin-alias"):
            with self.subTest(spelling=spelling):
                repeated = f" .text.secret {ORIGIN+32:#x} 0x18 {spelling}\n"
                self.reject_comparison_map(original.replace(".data 0x13802000",repeated+".data 0x13802000"))
        placed = f"{ORIGIN+32:#x} 0x18 plugin.o"
        rows = self.archive_result(original.replace(placed, placed.replace("plugin.o","plugin-alias")))
        self.assertIn(["place","selector","plugin",1,0,"text",0,24],rows)

    def test_bare_archive_spelling_requires_verified_loose_identity(self):
        root = self.sides["selector"]
        original = (root/collect.MAP).read_text()
        placed = f"{ORIGIN+32:#x} 0x18 plugin.o"
        alias = root/collect.DIP/"alias.a"
        single = original.replace(placed, placed.replace("plugin.o", alias.name))
        alias.write_bytes((root/collect.DIP/"plugin.o").read_bytes())
        self.assertIn(["check","archive-members","unresolved"], self.archive_result(single))
        alias.unlink()
        alias.symlink_to("plugin.o")
        rows = self.archive_result(single)
        self.assertIn(["place","selector","plugin",1,0,"text",0,24], rows)

    def test_single_placement_caller_and_owner_matrix(self):
        root = self.sides["selector"]
        directory = root/collect.DIP
        names = ("plugin.o", "plugin-alias", "alias.a")
        for alias in names[1:]:
            (directory/alias).symlink_to("plugin.o")
        link_map = root/collect.MAP
        original = link_map.read_text()
        for caller in names:
            for owner in names:
                with self.subTest(caller=caller, owner=owner):
                    raw = original.replace(f"plugin.o ({GATES[0]})", f"{caller} ({GATES[0]})")
                    placed = f"{ORIGIN+32:#x} 0x18"
                    link_map.write_text(raw.replace(placed+" plugin.o", placed+" "+owner))
                    self.write_journal()
                    with patch.object(repro, "PARTIAL_MAP", repro.identity(link_map)):
                        self.assertTrue(collect.collect_evidence(self.temp,self.journal,self.steps,self.env,RUN[3]))
                    artifact = self.temp/"dip-attribution-public"/"attribution.jsonl"
                    rows = list(map(json.loads, artifact.read_text().splitlines()))
                    self.assert_plugin_placement(rows)
                    artifact.parent.rename(self.temp/(caller+"-"+owner))

    def assert_plugin_placement(self, rows):
        self.assertIn(["check","archive-members","pass"], rows)
        self.assertIn(["check","selector-partial-map","pass"], rows)
        self.assertIn(["place","selector","plugin",1,0,"text",0,24], rows)
        slices = [r for r in rows if r[:2] == ["slice","selector"] and r[4] == "plugin"]
        self.assertEqual(sum(max(0, min(56,r[2]+r[3])-max(32,r[2])) for r in slices), 24)

    def test_helper_resolution_keeps_verified_stock_evidence(self):
        query = repro.subprocess.check_output.side_effect
        missing_queries = ["-print-prog-name="+n for n in ("cc1", "collect2", "as", "ld")] + ["--version"]
        cases = [(arg, "unresolved") for arg in missing_queries] + [("-print-prog-name=cc1", "mismatch")]
        for arg, state in cases:
            def helper(argv, **kwargs):
                if argv[-1] != arg:
                    return query(argv,**kwargs)
                if state == "unresolved":
                    raise subprocess.CalledProcessError(1,argv)
                return str(self.toolchain/"libexec/gcc/arm-eabi/4.5.1/collect2")
            with self.subTest(query=arg, state=state), patch.object(repro.subprocess,"check_output",side_effect=helper):
                self.assertTrue(collect.collect_evidence(self.temp,self.journal,self.steps,self.env,RUN[3]))
                output = self.temp/"dip-attribution-public"
                rows = list(map(json.loads,(output/"attribution.jsonl").read_text().splitlines()))
                output.rename(self.temp/(arg+state))
                self.check_result(rows, ("unresolved","identity","exact","unresolved","unresolved"),
                                  {"inputs":state, "libgcc":"unresolved", "ordered-link":"unresolved",
                                   "archive-members":"unresolved", "historical-placement":state},
                                  ("stock-account","selector-account"))
                self.assertIn(["control","original-elf",collect.inspect.STOCK_ELF],rows)
                self.assertIn(["control","normalised-map",collect.inspect.STOCK_MAP],rows)
                self.assertIn(["span","stock","exe",6708],rows)
                self.assertIn(["span","stock","ram",246912],rows)

    def test_weak_definition_preserves_common_archive_obligation(self):
        root = self.sides["selector"]
        original = (root/collect.MAP).read_text()
        name = "tentative"
        strong = binary([(".data.value",bytes(4),3,4,0)],[(name,0,4,0x11,1)])
        self.runtime.write_bytes(archive([("runtime.o",strong)],[(name,0)]))
        with tarfile.open(self.inputs/"r32.tar.gz","w:gz") as dist:
            dist.add(self.toolchain,arcname="devkitARM")
        self.pin(repro.stock,"R32_HASH",repro.stock.digest(self.inputs/"r32.tar.gz"))
        target = f"{self.runtime}(runtime.o)"
        for common,weak in (("dma.o","fat.o"),("fat.o","dma.o")):
            (root/collect.DIP/common).write_bytes(binary([],[(name,4,4,0x11,0xfff2)]))
            (root/collect.DIP/weak).write_bytes(binary([(".data.weak",bytes(4),3,4,0)],[(name,0,4,0x21,1)]))
            for witnessed in (False, True):
                raw = original
                if witnessed:
                    raw = raw.replace("Discarded input sections",f"{target} {common} ({name})\n\nDiscarded input sections")
                    raw = raw.replace(".data 0x13802000",f" .data.value {ORIGIN+68:#x} 0x4 {target}\n.data 0x13802000")
                with self.subTest(common=common, weak=weak, witnessed=witnessed):
                    rows = self.archive_result(raw)
                    state = "pass" if witnessed else "unresolved"
                    self.assertIn(["check","archive-members",state],rows)
                    self.assertEqual(rows[-1],["result","unresolved","identity","exact",state,"unresolved"])

    def test_tentative_common_archive_resolution(self):
        root = self.sides["selector"]
        (root/collect.DIP/"dma.o").write_bytes(binary([], [("tentative",4,4,0x11,0xfff2)]))
        raw = (root/collect.MAP).read_text()
        selected = f"{self.runtime}(runtime.o)"
        raw = raw.replace("Discarded input sections",f"{selected} dma.o (tentative)\n\nDiscarded input sections")
        raw = raw.replace(".data 0x13802000",f" .data.value {ORIGIN+68:#x} 0x4 {selected}\n.data 0x13802000")
        for kind,state in ((1,"pass"),(6,"unresolved")):
            member = binary([(".data.value",bytes(4),3,4,0)],[("tentative",0,4,0x10|kind,1)])
            self.runtime.write_bytes(archive([("runtime.o",member)],[("tentative",0)]))
            # Isolate extraction semantics with a distribution that really contains these bytes.
            with tarfile.open(self.inputs/"r32.tar.gz","w:gz") as dist:
                dist.add(self.toolchain,arcname="devkitARM")
            self.pin(repro.stock,"R32_HASH",repro.stock.digest(self.inputs/"r32.tar.gz"))
            rows = self.archive_result(raw)
            self.assertIn(["check","archive-members",state],rows)
            self.assertEqual(rows[-1],["result","unresolved","identity","exact",state,"unresolved"])
        self.assertIn(["check","archive-members","mismatch"],self.archive_result(raw.replace(selected,self.runtime.as_posix()+"(wrong.o)")))


def malformed_contribution_map(raw, first, position, duplicate):
    placed = f"{ORIGIN+32:#x} 0x18"
    original = f" .text.secret\n                {placed} plugin.o\n"
    assert raw.count(original) == 1
    records = [f" .text.secret {placed} {first}\n"]
    if duplicate:
        records.append(f" .text.secret {placed} alias.a\n")
    records.insert({"before":0, "between":1, "after":len(records)}[position],
                   " .text.unplaced invalid-size ../cios-lib/./cios-lib.a(ios.o)\n")
    return raw.replace(original, "".join(records))


def comparison_obligation_map(root, problem, unavailable, *, original_size="", fill_offset=None):
    (root/collect.DIP/"alias.a").symlink_to("plugin.o")
    path = root/collect.MAP
    raw = path.read_text()
    owner = f"{repro.LIB}(direct_syscalls.o)"
    member = f" .text.member {ORIGIN+56:#x} 0x4 {owner}\n"
    assert raw.count(member) == 1
    offsets = {"aligned-member":128, "misaligned-member":129, "member-over-plugin":40,
               "relaxed-member":129, "unknown-relaxation":129}
    extra = ""
    annotation = f"    {original_size} (size before relaxing)\n" if original_size else ""
    if problem == "missing-section":
        raw = raw.replace(member, member.replace(".text.member", ".text.nonexistent"))
    elif problem == "misaligned-plugin":
        placed = f"{ORIGIN+32:#x} 0x18 plugin.o"
        assert raw.count(placed) == 1
        raw = raw.replace(placed, f"{ORIGIN+129:#x} 0x18 plugin.o")
    elif problem in ("absent-member", "absent-section", "present-section"):
        placed = member.replace(" 0x4 ", " 0x2 ")
        if problem == "absent-member":
            placed = placed.replace("direct_syscalls.o", "absent.o")
        elif problem == "absent-section":
            placed = placed.replace(".text.member", ".text.nonexistent")
            if unavailable == "unreadable-section-table":
                placed = placed.replace("direct_syscalls.o", "ios.o")
        raw = raw.replace(member, placed+annotation)
    elif problem in ("unmatched-plugin", "wrong-plugin-size", "known-plugin"):
        placed = f" .text.secret\n                {ORIGIN+32:#x} 0x18 plugin.o\n"
        assert raw.count(placed) == 1
        claim = placed.replace(".text.secret", ".text.nonexistent") if problem == "unmatched-plugin" else placed
        if problem == "wrong-plugin-size":
            claim = claim.replace(" 0x18 ", " 0x17 ")
        raw = raw.replace(placed, claim+annotation)
    elif problem in offsets:
        placed = member.replace(f"{ORIGIN+56:#x}", f"{ORIGIN+offsets[problem]:#x}")
        if problem in ("relaxed-member", "unknown-relaxation"):
            size = "0x4" if problem == "relaxed-member" else "invalid"
            placed = placed.replace(" 0x4 ", " 0x2 ") + f"    {size} (size before relaxing)\n"
        raw = raw.replace(member, placed)
    elif problem in ("truncated-member", "truncated-member-fill", "missing-object-fill"):
        reference = "missing.o" if problem == "missing-object-fill" else owner[:-1]
        raw = raw.replace(member, member.replace(owner, reference))
        if problem.endswith("-fill"):
            extra = f" *fill* {ORIGIN+58:#x} 0x2 00\n"
    else:
        extra = {
            "none":"", "reversed-loads":"",
            "duplicate":f" .text.secret {ORIGIN+32:#x} 0x18 alias.a\n",
            "fill":f" *fill* {ORIGIN+40:#x} 0x2 00\n",
            "loose-inventory":f" .text.secret {ORIGIN+128:#x} 0x18 alias.a\n",
            "member-fill":f" *fill* {ORIGIN+58:#x} 0x2 00\n",
            "outside-output":f" .text.member {ORIGIN+8932:#x} 0x4 {owner}\n",
            "member-inventory":f" .text.member {ORIGIN+64:#x} 0x4 {owner}\n",
            "tied-plugin":f" .text.discard {ORIGIN+70:#x} 0x2 plugin.o\n",
            "veneer":f" .glue_7 {ORIGIN+70:#x} 0x2 linker stubs\n",
        }[problem]
    if fill_offset is not None:
        extra += f" *fill* {ORIGIN+fill_offset:#x} 0x2 00\n"
    if problem == "reversed-loads":
        raw = raw.replace("LOAD plugin.o\nLOAD sdhc.o\n", "LOAD sdhc.o\nLOAD plugin.o\n")
    malformed = " .text.unplaced invalid-size ../cios-lib/./cios-lib.a(ios.o)\n"
    if unavailable == "load-before":
        raw = raw.replace("LOAD dma.o\n", "LOAD missing-dma.o\n")
    elif unavailable == "load-after":
        raw = raw.replace("LOAD dma.o\n", "")
        extra += "LOAD missing-dma.o\n"
    elif unavailable == "malformed-before":
        raw = raw.replace(" .text.secret\n", malformed+" .text.secret\n")
    elif unavailable == "malformed-after":
        extra += malformed
    elif unavailable == "unconfirmed-archive":
        raw = raw.replace("LOAD "+repro.LIB+"\n", "LOAD missing-library.a\n")
    path.write_text(raw.replace(".data 0x13802000", extra+".data 0x13802000"))
    return path


def workflow_case(args):
    """Run inside the collect step's redirected command, with only synthetic observations."""
    assert args == ["-B", "-m", "scripts.selector_footprint_attribution", "collect"]
    case = os.environ["CASE"]
    fixture = MatchedPairTests()
    try:
        fixture.prepare_matched_pair()
        path = fixture.temp/"dip-sizing-evidence/sizing.jsonl"
        path.parent.mkdir()
        if case in ("single-placement", "duplicate-placement"):
            root = fixture.sides["selector"]
            directory = root/collect.DIP
            for alias in ("plugin-alias", "alias.a"):
                (directory/alias).symlink_to("plugin.o")
            (directory/"copy.a").write_bytes((directory/"plugin.o").read_bytes())
            link_map = root/collect.MAP
            caller, owner = os.environ["CALLER"], os.environ["OWNER"]
            raw = link_map.read_text().replace(f"plugin.o ({GATES[0]})", f"{caller} ({GATES[0]})")
            placed = f"{ORIGIN+32:#x} 0x18"
            if case == "single-placement":
                raw = raw.replace(placed+" plugin.o", placed+" "+owner)
            else:
                extra = f" .text.secret {placed} {owner}\n"
                if os.environ["UNRELATED"]:
                    extra = f" .text.other {ORIGIN+80:#x} 0x2 copy.a\n"+extra
                raw = raw.replace(".data 0x13802000", extra+".data 0x13802000")
            link_map.write_text(raw)
            fixture.pin(repro, "PARTIAL_MAP", repro.identity(link_map))
        elif case in ("malformed-duplicate", "malformed-single"):
            root = fixture.sides["selector"]
            for alias in ("alias.a", "plugin-alias"):
                (root/collect.DIP/alias).symlink_to("plugin.o")
            link_map = root/collect.MAP
            link_map.write_text(malformed_contribution_map(link_map.read_text(), os.environ["FIRST"],
                                                           os.environ["POSITION"], case == "malformed-duplicate"))
            fixture.pin(repro, "PARTIAL_MAP", repro.identity(link_map))
        elif case == "independent-check":
            problem = os.environ["PROBLEM"]
            variant = os.environ["ELF_INPUT"]
            if variant.startswith("member-"):
                original = gate_object(local_symbols=[("private.unused",0,0,0,1)])
                payload = original
                if variant == "member-unreadable-symbol":
                    payload = original.replace(b"private.unused\0", b"\xffrivate.unused\0")
                elif variant == "member-unreadable-section":
                    payload = original.replace(b".text.member\0", b"\xfftext.member\0")
                elif variant == "member-invalid-section":
                    payload = bytearray(original.replace(b"private.unused\0", b"\xffrivate.unused\0"))
                    shoff, = struct.unpack_from(">I", payload, 32)
                    struct.pack_into(">I", payload, shoff+40+16, len(payload))  # .text.member runs off the file.
                    payload = bytes(payload)
                if variant in ("member-unreadable-symbol", "member-unreadable-section"):
                    assert len(original) == len(payload) and sum(a != b for a,b in zip(original,payload)) == 1
                fixture.make_pair(gate_payload=original, member_payloads={repro.LIB_ORDER[0]:payload})
            elif variant in ("loose-unreadable-symbol", "loose-invalid-relocations"):
                def plugin(side):
                    if not side:
                        return code_object()
                    raw = code_object(side, duplicate=variant == "loose-invalid-relocations")
                    return raw.replace(b"private.helper.42\0", b"\xffrivate.helper.42\0")
                fixture.make_pair(plugin_factory=plugin)
            if problem == "tied-plugin":
                fixture.make_pair_with_tied_sections()
            if os.environ["UNAVAILABLE"] == "unreadable-section-table":
                # The archive lists ios.o, but its section-name table cannot be decoded.
                opaque = binary([(".opaque", bytes(4), 6, 2, 0)]).replace(b".opaque\0", b".opaqu\xff\0")
                fixture.make_pair(member_payloads={"ios.o":opaque})
            fill = os.environ["FILL_OFFSET"]
            link_map = comparison_obligation_map(fixture.sides["selector"], problem, os.environ["UNAVAILABLE"],
                                                 original_size=os.environ["ORIGINAL_SIZE"], fill_offset=int(fill) if fill else None)
            fixture.pin(repro, "PARTIAL_MAP", repro.identity(link_map))
        fixture.write_journal()
        fixture.journal.rename(path)
        outputs = fixture.temp/"outputs"
        fixture.pin(os, "geteuid", lambda: 1000)
        env = fixture.env | {k.upper():v for k,v in fixture.steps.items()} | {
            "RUNNER_TEMP":str(fixture.temp), "GITHUB_OUTPUT":str(outputs)}
        repo = "lloydsmart/wii-netdisc"
        ref = "refs/heads/develop"
        env.update(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REPOSITORY=repo, GITHUB_REPOSITORY_OWNER="lloydsmart",
                   GITHUB_ACTOR="lloydsmart", GITHUB_TRIGGERING_ACTOR="other" if case == "preapproval" else "lloydsmart",
                   GITHUB_REF=ref, GITHUB_RUN_ATTEMPT="1", GITHUB_SHA=RUN[3], GITHUB_WORKFLOW_SHA=RUN[3],
                   GITHUB_WORKFLOW_REF=f"{repo}/.github/workflows/{collect.WORKFLOW}@{ref}")
        query = repro.subprocess.check_output.side_effect
        def read(argv, **kwargs):
            return RUN[3] if argv[-2:] == ["rev-parse","HEAD"] else query(argv, **kwargs)
        def symbolic_ref(argv, **kwargs):
            assert argv[-3:] == ["symbolic-ref","-q","HEAD"]
            return subprocess.CompletedProcess(argv, int(case != "attached"))
        fixture.stack.enter_context(patch.object(subprocess,"check_output",side_effect=read))
        fixture.stack.enter_context(patch.object(subprocess,"run",side_effect=symbolic_ref))
        if case == "journal":
            path.write_text("invalid private text")
        elif case in ("stock","selector"):
            (fixture.sides[case]/collect.DIP/"dip.o").write_bytes(b"changed")
        elif case in ("comparison","unexpected","injection"):
            error = {"comparison":elf.EvidenceError("private evidence"),
                     "unexpected":RuntimeError("private unexpected"),
                     "injection":collect.CollectionFailure("private\nevidence-withheld journal")}[case]
            def fail(*args):
                raise error
            fixture.pin(collect, "reproduce", fail)
        elif case == "create":
            (fixture.temp/"dip-attribution-public").mkdir()
        elif case == "ready":
            env["GITHUB_OUTPUT"] = str(fixture.temp)
        print("private fixture noise")
        print("private fixture noise on stderr",file=sys.stderr)
        status = collect.entry(["collect"],env)
        artifact = fixture.temp/"dip-attribution-public/attribution.jsonl"
        ready = outputs.is_file() and outputs.read_text() == "ready=true\n"
        if case == "single-placement":
            rows = [json.loads(line) for line in artifact.read_text().splitlines()]
            fixture.assert_plugin_placement(rows)
        if case == "malformed-single":
            rows = list(map(json.loads, artifact.read_text().splitlines()))
            assert ["check","selector-partial-map","pass"] in rows
            assert ["check","archive-members","unresolved"] in rows
            assert rows[-1][3:] == ["exact","unresolved","unresolved"]
            assert not any(r[0] in ("place","slice") or r[:2] == ["check","selector-account"] for r in rows)
        if case in ("duplicate-placement", "malformed-duplicate"):
            assert status == collect.COMPARISON and not outputs.exists()
        successful = case in ("success", "single-placement", "malformed-single")
        if case == "independent-check":
            expected = os.environ["EXPECTED"]
            successful = expected != "withheld"
            if successful:
                contents = artifact.read_text()
                assert "private.unused" not in contents
                rows = list(map(json.loads, contents.splitlines()))
                assert ["check","selector-partial-map","pass"] in rows
                assert ["check","archive-members",expected] in rows
                unavailable = os.environ["UNAVAILABLE"]
                order = "unresolved" if unavailable.startswith("load-") or unavailable == "unconfirmed-archive" else "pass"
                if os.environ["PROBLEM"] == "reversed-loads":
                    order = "mismatch"
                assert ["check","ordered-link",order] in rows
                if expected == "pass":
                    assert rows[-1] == ["result","limited","coverage","exact","pass","reproduced"]
                    if problem in ("unmatched-plugin", "wrong-plugin-size"):
                        assert ["section","selector","plugin",1,"text",24,"unresolved"] in rows
                        assert not any(r[:3] == ["place","selector","plugin"] or
                                       r[:2] == ["slice","selector"] and r[4] == "plugin" for r in rows)
                        assert (["slice","selector",40,2,"linker","fill"] in rows) == bool(fill)
                    else:
                        fixture.assert_plugin_placement(rows)
                    if problem in ("aligned-member", "relaxed-member", "present-section"):
                        start, size = {"aligned-member":(128,4), "relaxed-member":(129,2), "present-section":(56,2)}[problem]
                        assert any(r[:5] == ["slice","selector",start,size,"cios-lib"] for r in rows)
                    if problem == "tied-plugin":
                        assert ["slice","selector",70,2,"plugin","input"] in rows
                        for i in (2,3):
                            assert ["section","selector","plugin",i,"text",2,"unresolved"] in rows
                            assert not any(r[:4] == ["place","selector","plugin",i] for r in rows)
                    if problem == "veneer":
                        assert ["slice","selector",70,2,"linker","veneer"] in rows
                else:
                    actual = "unresolved" if unavailable == "unconfirmed-archive" else "exact"
                    assert rows[-1] == ["result","unresolved","construction",actual,expected,"unresolved"]
                    assert ["check","inventory","pass"] in rows and ["span","selector","exe",8932] in rows
                    assert not any(r[0] in ("slice","place","section","symbol","call-reloc")
                                   or r[:2] in (["check","stock-account"], ["check","selector-account"])
                                   for r in rows)
            else:
                assert status == collect.COMPARISON and not outputs.exists()
        assert (artifact.is_file(),ready) == (successful,successful)
        (Path(os.environ["RUNNER_TEMP"])/"eligibility").write_text("ready" if ready else "withheld")
        return status
    finally:
        fixture.doCleanups()
