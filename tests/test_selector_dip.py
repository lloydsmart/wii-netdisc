"""Verified d2x inputs and actual freestanding i386 dispatch/restore fixtures."""

from io import StringIO
import json
import os
import selectors
from pathlib import Path
import struct
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from scripts import experimental_selector as selector
from scripts import experimental_dip_build as pair
from scripts import experimental_dip_inspect as inspect

ROOT = pair.stock.ROOT


def source_archive(scratch):
    supplied = os.environ.get("SELECTOR_SOURCE_TAR")
    if supplied:
        path = Path(supplied).resolve()
    else:
        # Public immutable input, fetched once per suite in disposable scratch.
        repo = scratch / "upstream"
        subprocess.run(["git", "init", "-q", "--bare", repo], check=True)
        git = ["git", "--no-replace-objects", "-C", repo]
        subprocess.run(git + ["fetch", "--depth=1", "--no-tags", "https://github.com/wiidev/d2x-cios.git",
                              pair.stock.REV], check=True, timeout=60)
        path = scratch / "inputs.tar"
        subprocess.run(git + ["archive", "--format=tar", "-o", path, pair.stock.REV,
                              "source/cios-lib", "source/dip-plugin", "stripios_src"], check=True)
    pair.stock.verify(path, pair.stock.SOURCE_HASH, StringIO())
    return path


class SelectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.archive = source_archive(cls.work)
        cls.root = cls.work / "patched"
        cls.root.mkdir()
        with (cls.work / "integrate.log").open("w") as log:
            cls.objects = pair.integrate(cls.root, cls.archive, log, selector.journal_at(cls.work / "pins"))
        dip = cls.root / "source/dip-plugin"
        with tarfile.open(cls.archive) as tar:
            original = tar.extractfile(pair.direct.DIP + "wbfs.c").read().split(b"s32 WBFS_Read(")[1]
        if original != (dip / "wbfs.c").read_bytes().split(b"s32 WBFS_Read(")[1]:
            raise AssertionError("WBFS_Read body differs from stock")
        (cls.work / "string.h").write_text("#include <stddef.h>\nvoid *memcpy(void *,const void *,size_t);\n"
                                           "void *memset(void *,int,size_t);\n")
        flags = ["gcc", "-m32", "-Os", "-std=gnu11", "-ffreestanding", "-fno-builtin", "-fno-pie",
                 "-Wall", "-Werror", "-I", cls.work, "-I", dip, "-I", dip.parent / "cios-lib"]
        subprocess.run(flags + ["-fsyntax-only", *(dip / name for name in ("plugin.c", "wbfs.c", "frag.c", "config.c"))],
                       check=True)
        cls.program = cls.work / "selector-native"
        wraps = ["Frag_Init", "Frag_Read", "Frag_Close", "DI_Config_Load"]
        subprocess.run(flags + ["-no-pie", "-nostdlib", "-Wl,-Ttext-segment=0x400000",
                                *["-Wl,--wrap=" + name for name in wraps],
                                ROOT / "tests/native_selector/fixture.c", dip / "config.c", dip / "frag.c",
                                "-o", cls.program], check=True)

    def case(self, name, saved=b""):
        result = subprocess.run([self.program, name], input=saved, capture_output=True, timeout=3)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        return result.stdout

    def test_rebalance_extractions_change_only_reviewed_script_bytes(self):
        from scripts import rebalance_pair as rebalance

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work/"inputs.tar").symlink_to(self.archive)
            journal = selector.journal_at(work/"pins.jsonl")
            for run in ("control", "probe"):
                root = work/run
                root.mkdir()
                with (work/(run+".log")).open("w") as log:
                    rebalance.prepare_source(root, work, log, journal)
            stock_path, probe_path = (work/run/rebalance.LINKER for run in ("control", "probe"))
            self.assertEqual(pair.stock.digest(stock_path), rebalance.PREIMAGE)
            self.assertEqual(pair.stock.digest(probe_path), rebalance.POSTIMAGE)
            original = stock_path.read_bytes()
            expected = original.replace(b"0x13802000", b"0x13803000").replace(
                b"LENGTH = 0x2000", b"LENGTH = 0x3000").replace(b"LENGTH = 0x40000", b"LENGTH = 0x3f000")
            self.assertEqual(probe_path.read_bytes(), expected)
            with self.assertRaises(ValueError):
                rebalance.change_script(original.replace(b"\r\n", b"\n"))

    def test_local_routes_and_separate_envelopes(self):
        self.case("local")

    def test_geometry_and_real_layer_reads(self):
        self.case("geometry")

    def test_arithmetic_limits_and_exact_bytes(self):
        self.case("arithmetic")

    def test_signed_reads_before_hash(self):
        self.case("signed-read")
        self.case("nested-reads")

    def test_temporary_bound_and_pending_read_guards(self):
        self.case("bound")
        self.case("frag-replacement")

    def test_virtual_output_loans_and_header_extent(self):
        self.case("read-extents")

    def test_physical_custom_commands_and_aliases(self):
        self.case("custom")

    def test_committed_save_status(self):
        self.case("bound-saves")

    def test_reachable_mixed_local_refusal_histories(self):
        for name, record in (("wbfs-frag", (20, 2, 24)), ("frag-wbfs", (20, 2, 0)),
                             ("crypt-frag", (18, 2, 24))):
            with self.subTest(history=name):
                saved = self.case(name)
                self.assertEqual(saved, struct.pack("<III", *record))
                for _ in range(2):
                    self.assertEqual(self.case("reload", saved), saved)

    def test_valid_local_set_save_restore_reads(self):
        for name, record in (("usb-only", (4, 1, 0)), ("sd-only", (4, 2, 0)), ("frag-only", (16, 2, 24))):
            with self.subTest(history=name):
                saved = self.case(name)
                tail = struct.pack("<6I", 2, 1, 1, 0, 7, 2) if name == "frag-only" else b""
                self.assertEqual(saved, struct.pack("<III", *record) + tail)
                self.assertEqual(self.case("reload", saved), b"")

    def test_ownership_and_compatible_reloads(self):
        for name in ("old-close", "old-positive", "root", "close-error", "open-negative", "open-one",
                     "open-positive", "failed-replacement"):
            with self.subTest(name=name):
                saved = self.case(name)
                self.assertEqual(saved, struct.pack("<III", 4, 3, 0))
                for _ in range(2):
                    self.assertEqual(self.case("reload", saved), saved)
        # Independently provisioned scripted backing in a fresh process, fd zero again.
        self.case("fresh")

    def test_pending_synchronous_open(self):
        with subprocess.Popen([self.program, "stall"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as child:
            try:
                with selectors.DefaultSelector() as poll:
                    poll.register(child.stdout, selectors.EVENT_READ)
                    self.assertTrue(poll.select(2))
                self.assertEqual(child.stdout.readline(), b"pending\n")
                self.assertIsNone(child.poll())
                _, error = child.communicate(input=b"x", timeout=2)
                self.assertEqual(child.returncode, 0, error)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.communicate()

    def test_fresh_config_destination_and_ffs(self):
        for length in range(13):
            with self.subTest(prefix=length):
                saved = self.case("prefix", bytes([length]))
                self.assertEqual(saved, struct.pack("<III", 4, 3, 0) if length >= 8 else b"")
        for name in ("short-list", "oversize", "partial", "virtual-prefix", "contradictory",
                     "mixed-local", "invalid", "zero", "restore-error", "restore-frag", "restore-usb"):
            with self.subTest(name=name):
                self.case(name)

    def test_synthetic_links_and_publication(self):
        from test_adapter_dip import AdapterSizingTests
        outcomes = {
            "linked": "linked-review-required", "complete": "region-overflow",
            "assembler": "compile-error", "object-failure": "compile-error",
            "wrong-argv": "overflow-evidence-unresolved", "missing-objects": "overflow-evidence-unresolved",
            "no-invocation": "overflow-evidence-unresolved", "other-ld": "overflow-evidence-unresolved",
            "mismatch": "overflow-evidence-unresolved",
        }
        def check_public(rows):
            self.assertNotIn("private source text", json.dumps(rows))
            self.assertEqual({r[2] for r in rows if r[:2] == ["artifact", "control"]}, selector.ARTIFACTS)
            for name in ("plugin.o", "wbfs.o"):
                self.assertIn(pair.direct.DIP + name, selector.ARTIFACTS)

        with tempfile.TemporaryDirectory() as tmp:
            self.root = Path(tmp)
            for name, outcome in outcomes.items():
                with self.subTest(name=name):
                    AdapterSizingTests.synthetic_pair(self, name, outcome, check_public,
                                                      policy=selector, source_archive=self.archive)

    def collect_prefix(self, rows, valid):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sizing.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
            dest = root / "public"
            if valid:
                pair.direct.collect(root, dest, selector.SCHEMA, selector.INPUTS, selector)
                self.assertEqual([json.loads(line) for line in (dest / "sizing.jsonl").read_text().splitlines()], rows)
            else:
                with self.assertRaises(ValueError):
                    pair.direct.collect(root, dest, selector.SCHEMA, selector.INPUTS, selector)
                self.assertFalse(list(dest.iterdir()))

    def test_exact_forwarded_readbca_extent(self):
        self.case("forwarded-extent")

    def test_duplicate_compiler_outputs(self):
        from test_adapter_dip import AdapterSizingTests
        def unresolved(rows):
            self.assertNotIn(["build", "probe", "complete-link-invoked"], rows)
            self.assertFalse(any(row[0] == "overflow" for row in rows))
        with tempfile.TemporaryDirectory() as tmp:
            self.root = Path(tmp)
            for run, outcome in (("linked", "linked-inspection-unresolved"), ("overflow", "overflow-evidence-unresolved")):
                for obj in ("plugin", "wbfs"):
                    for form in ("quoted", "implicit"):
                        name = f"{run}-{form}-{obj}"
                        with self.subTest(name=name):
                            AdapterSizingTests.synthetic_pair(self, name, outcome, unresolved,
                                                              policy=selector, source_archive=self.archive)

    def test_closed_dip_driver_inventory(self):
        from test_adapter_dip import AdapterSizingTests
        def unresolved(rows):
            self.assertNotIn(["build", "probe", "complete-link-invoked"], rows)
            self.assertFalse(any(row[0] == "overflow" for row in rows))
        with tempfile.TemporaryDirectory() as tmp:
            self.root = Path(tmp)
            cases = [f"{form}-{obj}" for obj in ("plugin", "wbfs")
                     for form in ("long-compile", "relocatable", "response", "two-outputs")]
            for run, outcome in (("linked", "linked-inspection-unresolved"), ("overflow", "overflow-evidence-unresolved")):
                for case in [*cases, "missing-config", "duplicate-assembly", "unknown-invocation"]:
                    with self.subTest(run=run, case=case):
                        AdapterSizingTests.synthetic_pair(self, f"{run}-{case}", outcome, unresolved,
                                                          policy=selector, source_archive=self.archive)

    def test_overflow_finalisation_boundaries(self):
        from test_adapter_dip import AdapterSizingTests
        def boundaries(rows):
            first = next(i for i, r in enumerate(rows) if r[0] == "overflow")
            env = next(i for i, r in enumerate(rows) if r[:3] == ["private-digest", "prepare", "environment"])
            verdict = rows.index(["outcome", "region-overflow"])
            footer = rows[-3:]
            self.assertEqual([r[0] for r in rows[first:verdict+1]],
                             ["overflow", "overflow", "private-digest", "outcome"])
            for end in range(first, verdict+2):
                with self.subTest(end=end-first):
                    # Hosted collection appends the workflow results after the measured process stops.
                    self.collect_prefix(rows[:end] + footer, True)
                    if end <= verdict:
                        self.collect_prefix(rows[:end], True)
            self.collect_prefix(rows[:env] + rows[env+1:], False)
            self.collect_prefix(rows[:env] + [rows[verdict], rows[env]] + footer, False)
        with tempfile.TemporaryDirectory() as tmp:
            self.root = Path(tmp)
            AdapterSizingTests.synthetic_pair(self, "complete", "region-overflow", boundaries,
                                              policy=selector, source_archive=self.archive)

    def test_contradictory_build_success_prefixes(self):
        from test_adapter_dip import AdapterSizingTests
        def claims(rows):
            marker = ["build", "probe", "complete-link-invoked"]
            invoked = rows[:rows.index(marker)+1]
            self.collect_prefix(invoked, True)
            facts = [["build", "probe", f] for f in ("recipes-completed", "original-linked")]
            with self.subTest(prefix="failed probe"):
                self.collect_prefix(invoked + facts + [["outcome", "incomplete-link"]], False)
                self.collect_prefix(invoked + facts[:1], False)
            with self.subTest(prefix="missing ELF"):
                self.collect_prefix([r for r in invoked if r[0] != "diagnostic"] + facts[:1], False)
            control = rows[:rows.index(["stage", "inspect"])]
            control = [r for r in control if r[:2] != ["build", "control"]]
            error = ["diagnostic", "compile", "plugin.c", 1, "error", "syntax-error"]
            self.collect_prefix(control + [error], True)
            with self.subTest(prefix="control compiler error"):
                self.collect_prefix(control + [error, ["build", "control", "recipes-completed"]], False)
        with tempfile.TemporaryDirectory() as tmp:
            self.root = Path(tmp)
            AdapterSizingTests.synthetic_pair(self, "complete", "region-overflow", claims,
                                              policy=selector, source_archive=self.archive)

    def test_modified_object_compile_recipes(self):
        from test_adapter_dip import AdapterSizingTests
        with tempfile.TemporaryDirectory() as tmp:
            self.root = Path(tmp)
            for name in ("stock-plugin", "stock-wbfs", "stock-both", "missing-compile", "duplicate-compile",
                         "wrong-source", "wrong-flags", "other-driver", "linked-missing-compile"):
                outcome = "linked-inspection-unresolved" if name.startswith("linked") else "overflow-evidence-unresolved"
                with self.subTest(case=name):
                    AdapterSizingTests.synthetic_pair(self, name, outcome, policy=selector, source_archive=self.archive,
                                                      reject_public=name.startswith("stock-"))

    def test_linked_overflow_and_partial_construction_identities(self):
        from test_adapter_dip import AdapterSizingTests
        def substitutions(rows):
            marker = rows.index(["build", "probe", "complete-link-invoked"])
            # Both successful passes and the failed-link pass emit evidence
            # before claiming it. Each genuine prefix through its build facts stands alone.
            end = max(i for i, r in enumerate(rows) if r[0] == "build")
            for i in range(1, end + 2):
                selector.adapter.validate_journal(rows[:i], selector)
            for evidence in (rows[:marker+1], rows):
                for names in (selector.OBJECTS[:1], selector.OBJECTS[1:], selector.OBJECTS):
                    altered = [row.copy() for row in evidence]
                    for n in names:
                        name = pair.direct.DIP + n
                        control = next(r for r in altered if r[:3] == ["artifact", "control", name])
                        modified = next(r for r in altered if r[:3] == ["artifact", "probe", name])
                        modified[3:] = control[3:]
                    self.collect_prefix(altered, False)
                for label in (*selector.OBJECTS, "link-inputs"):
                    key = ["private-digest", "probe", label]
                    self.collect_prefix([r for r in evidence if r[:3] != key], False)
                    self.collect_prefix([key + ["1"*64] if r[:3] == key else r for r in evidence], False)
                # Object order and the archive identity are committed by the link digest.
                key = ["artifact", "probe", pair.direct.LIB + "cios-lib.a"]
                self.collect_prefix([r[:4] + ["2"*64] if r[:3] == key else r for r in evidence], False)
        with tempfile.TemporaryDirectory() as tmp:
            self.root = Path(tmp)
            for name, verdict in (("linked", "linked-review-required"), ("complete", "region-overflow")):
                with self.subTest(name=name):
                    AdapterSizingTests.synthetic_pair(self, name, verdict, substitutions,
                                                      policy=selector, source_archive=self.archive)

    def test_partial_stages_identities_and_workflow(self):
        from test_adapter_dip import AdapterSizingTests
        def prefixes(rows):
            first = rows.index(["stage", "inputs"])
            approval = rows[:first]
            failed = [["workflow", "provision", "failure"], ["workflow", "retrieve", "skipped"],
                      ["workflow", "measure", "skipped"]]
            self.collect_prefix(approval + failed, True)
            self.collect_prefix(approval + failed[:1] + [["build", "probe", "complete-link-invoked"]], False)
            self.collect_prefix(approval + [failed[0], ["workflow", "retrieve", "success"]], False)
            self.collect_prefix(approval + [["stage", "prepare"]], False)
            self.collect_prefix(approval + [approval[-1]], False)
            probe = rows.index(["stage", "probe"])
            self.collect_prefix(rows[:probe+1] + failed, False)
            for identity in ("pin", "runner", "tool", "revision", "check", "artifact"):
                self.collect_prefix([r for r in rows[:probe+1] if r[0] != identity], False)
            end = rows.index(["outcome", "compile-error"])
            for i in range(1, end+2):
                selector.adapter.validate_journal(rows[:i], selector)
            self.collect_prefix(rows[:end] + [["build", "probe", "complete-link-invoked"]], False)
            self.collect_prefix(rows[:end+1] + [["stage", "inspect"]], False)
            self.collect_prefix(rows[:-1] + [["workflow", "measure", "success"]], False)
        with tempfile.TemporaryDirectory() as tmp:
            self.root = Path(tmp)
            AdapterSizingTests.synthetic_pair(self, "object-failure", "compile-error", prefixes,
                                              policy=selector, source_archive=self.archive)

    def test_reject_raw_and_cross_experiment_publication(self):
        for row in (["object", "mailbox.o", ".text", 8], ["diagnostic", "private source text"],
                    ["literal-site", 0xcafebabe], ["outcome", "region-overflow"]):
            with self.subTest(row=row), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                (work / "sizing.jsonl").write_text(json.dumps(row) + "\n")
                dest = work / "public"
                with self.assertRaises(ValueError):
                    pair.direct.collect(work, dest, selector.SCHEMA, selector.INPUTS, selector)
                self.assertEqual(list(dest.iterdir()), [])

    def test_exact_source_and_postimages(self):
        with tarfile.open(self.archive) as tar:
            expected = {m.name for m in tar.getmembers() if m.isfile()}
            extracted = {p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()}
            self.assertEqual(extracted, expected | {"integration.patch"})
            changed = {member.name for member in tar if member.isfile()
                       and (self.root / member.name).read_bytes() != tar.extractfile(member).read()}
        self.assertEqual(changed, {pair.direct.DIP + name for name in selector.PATCHED})
        self.assertEqual(selector.ARTIFACTS, pair.direct.ARTIFACTS - {pair.direct.DIP+n for n in pair.direct.OBJECTS})
        self.assertEqual(set(self.objects), {Path(n).name for n in selector.ARTIFACTS
                                             if n.startswith(pair.direct.DIP) and n.endswith(".o")})
        for field in ("PREIMAGES", "PATCHED", "PINS"):
            name = next(iter(getattr(selector, field)))
            with self.subTest(field=field), tempfile.TemporaryDirectory(dir=self.work) as tmp, \
                    patch.dict(getattr(selector, field), {name: "0"*64}), self.assertRaises(ValueError):
                with (self.work / "bad.log").open("w") as log:
                    pair.integrate(Path(tmp), self.archive, log, selector.journal_at(self.work / "bad-pins"))


class SelectorSizingTests(unittest.TestCase):
    def test_dispatch_and_workflow(self):
        import textwrap
        workflow = ".github/workflows/experimental-selector.yml"
        contents = (ROOT / workflow).read_text()
        repo, ref, sha = "lloydsmart/wii-netdisc", "refs/heads/develop", "a4"*20
        env = dict(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REPOSITORY=repo,
                   GITHUB_REPOSITORY_OWNER="lloydsmart", GITHUB_ACTOR="lloydsmart",
                   GITHUB_TRIGGERING_ACTOR="lloydsmart", GITHUB_RUN_ATTEMPT="1", GITHUB_REF=ref,
                   GITHUB_SHA=sha, GITHUB_WORKFLOW_SHA=sha, APPROVED_SHA=sha,
                   GITHUB_WORKFLOW_REF=f"{repo}/{workflow}@{ref}")
        gate = textwrap.dedent(contents.split("        run: |\n", 1)[1].split("\n\n", 1)[0])
        for field in [None, *env]:
            values = env if field is None else env | {field: "wrong"}
            with self.subTest(field=field):
                result = subprocess.run(["bash", "-eu", "-c", gate], env=values, capture_output=True)
                self.assertEqual(result.returncode == 0, field is None)
                if field:
                    with self.assertRaises(ValueError):
                        selector.adapter.require_dispatch(values, sha, Path(workflow).name)
                else:
                    selector.adapter.require_dispatch(values, sha, Path(workflow).name)
        for bad in (sha.upper(), sha[:-1], sha+"a"):
            with self.assertRaises(ValueError):
                selector.adapter.require_dispatch(env | {"APPROVED_SHA": bad, "GITHUB_SHA": bad,
                                                  "GITHUB_WORKFLOW_SHA": bad}, bad, Path(workflow).name)
        self.assertNotRegex(contents, r"(?:push|pull_request):")
        self.assertIn("ref: ${{ github.sha }}", contents)
        self.assertIn("permissions:\n  contents: read", contents)
        self.assertIn("persist-credentials: false", contents)
        self.assertLess(contents.index('git rev-parse --abbrev-ref HEAD'), contents.index("sudo apt-get"))
        self.assertEqual([line.strip() for line in contents.splitlines() if line.strip().startswith("path:")],
                         ["path: ${{ runner.temp }}/dip-sizing-public/sizing.jsonl"])
        for workflow_name in ("ci.yml", "codeql.yml"):
            automatic = ROOT / ".github/workflows" / workflow_name
            self.assertNotIn("experimental-selector-sizing", automatic.read_text())
        with patch.dict(os.environ, env), patch.object(subprocess, "check_output", return_value=sha), \
                patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)), \
                patch.object(pair, "main") as compile_pair, self.assertRaisesRegex(ValueError, "detached"):
            selector.main(["build"])
        compile_pair.assert_not_called()

    def test_control_mismatch_precedes_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            j = selector.journal_at(work / "journal")
            with patch.object(pair.stock, "build"), patch.object(pair.stock, "inventory"), \
                    patch.object(pair, "inspect", side_effect=inspect.ControlMismatch()), \
                    patch.object(pair, "integrate") as integrate, self.assertRaises(inspect.ControlMismatch):
                pair.measure_pair(work, {"DEVKITARM": "/unused"}, j)
            integrate.assert_not_called()

    def test_paths_from_all_three_entries(self):
        from scripts.experimental_dip_flow import disassembly, path_evidence
        with tempfile.TemporaryDirectory() as tmp:
            j = selector.journal_at(Path(tmp) / "journal")
            entries = zip(range(0x13800010, 0x1380001c, 4), selector.ENTRIES)
            listing = "\n".join(f"{addr:x} <{name}>:\n {addr:x}: e12fff1e bx lr" for addr, name in entries)
            self.assertEqual(len(path_evidence(disassembly(listing), j)), 3)
            rows = [json.loads(line) for line in j.path.read_text().splitlines()]
            self.assertEqual({r[1] for r in rows if r[0] == "review"}, selector.CHECKLIST)
            self.assertFalse(any(r[:1] == ["missing"] and r[1] in selector.ENTRIES for r in rows))
