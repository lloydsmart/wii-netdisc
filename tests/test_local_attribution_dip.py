"""ADR 0012 entry boundaries using temporary private files and a mocked paired build."""

from contextlib import ExitStack, redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from scripts import local_attribution_diagnostics as local
from scripts import attribution_publication as publication


RUNBOOK = local.stock.ROOT/"research/private-attribution-diagnostics.md"
SCRATCH_CHECK = local.stock.ROOT/"scripts/local_attribution_scratch.py"


class LocalDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        previous = os.umask(0o077)
        self.addCleanup(os.umask, previous)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.evidence = root/"evidence"
        self.inputs = self.evidence/"dip-sizing-inputs"
        self.inputs.mkdir(parents=True)
        self.root = root
        self.output = root/"replays"
        self.output.mkdir()
        self.project = root/"project"
        self.project.mkdir()
        (self.project/"script.py").write_bytes(b"# synthetic\n")
        for attr, value in (("EVIDENCE", self.evidence), ("OUTPUT", self.output),
                            ("PLAN", root/"plan.json"), ("SNAPSHOT", root/"project.tar")):
            self.stack.enter_context(patch.object(local, attr, value))
        self.stack.enter_context(patch.object(local.stock, "ROOT", self.project))
        self.revision = "3"*40
        self.snapshot(self.revision)
        for name in ("provision.log", "retrieve.log"):
            (self.inputs/name).write_text("synthetic\nlocal exit 0\n")
        self.stack.enter_context(patch.dict(os.environ, NETDISC_SCRATCH=str(root)))
        (self.inputs/"packages.txt").write_bytes(b"packages")
        (self.inputs/"kernel.txt").write_text(platform.release() + "\n")
        (self.inputs/"image.id").write_text("sha256:" + "4"*64)
        for name in ("os-release.txt", "uname.txt"):
            (self.inputs/name).write_text("synthetic environment\n")
        self.plan = {
            "scratch": str(root),
            "base": local.BASE, "platform": "linux/amd64", "measured": local.repro.MEASURED,
            "uid": os.getuid(), "gid": os.getgid(), "image": "sha256:" + "4"*64,
            "evidence_identity": [self.evidence.stat().st_dev, self.evidence.stat().st_ino],
            "output_identity": [self.output.stat().st_dev, self.output.stat().st_ino],
            "tooling": self.revision, "snapshot": local.stock.digest(local.SNAPSHOT),
            "kernel": platform.release(), "packages": hashlib.sha256(b"packages").hexdigest(),
            **{n: local.stock.digest(self.inputs/n) for n in ("provision.log", "retrieve.log", "image.id", "uname.txt", "os-release.txt")},
        }
        self.approval = self.set_plan()
        self.stack.enter_context(patch.object(local, "check_process"))
        self.mounts = self.stack.enter_context(patch.object(local, "readonly"))
        self.mounts.side_effect = lambda p: p != self.evidence
        self.mount_table = self.stack.enter_context(patch.object(local.scratch, "mounts"))
        self.mount_table.side_effect = self.binds
        self.stack.enter_context(patch.object(local.subprocess, "check_output", return_value=b"packages"))
        self.builder = self.stack.enter_context(patch.object(local.repro.paired, "prepare_and_measure",
                                                              side_effect=self.producer))
        self.publish = self.stack.enter_context(patch.object(local.collector, "publish", side_effect=AssertionError))
        self.console = io.StringIO()
        self.stack.enter_context(redirect_stdout(self.console))
        self.stack.enter_context(redirect_stderr(self.console))

    def binds(self):
        # Container targets hide the original host paths. mountinfo retains the filesystem roots.
        return [local.scratch.Mount("8:1", self.evidence, local.EVIDENCE, not local.readonly(local.EVIDENCE)),
                local.scratch.Mount("8:1", self.output.resolve(), local.OUTPUT, not local.readonly(local.OUTPUT))]

    def tree(self):
        return {p.relative_to(self.evidence): (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in [self.evidence, *self.evidence.rglob("*")]}

    def runbook_shell(self, commands, *, reply="", standins="", **settings):
        # Start Bash without SHELLOPTS or startup files. Each documented block sets its own options.
        check = re.search(r"^check_scratch\(\) \{.*?^\}", RUNBOOK.read_text(), re.M | re.S)[0]
        shell = 'git() { cat "$helper"; }\ndocker() { return 99; }\n' + check + "\n" + standins + "\n" + commands
        env = dict(PATH=os.defpath, diag_rev=self.revision, diag_root=str(self.root), diag_ev=str(self.evidence),
                   diag_inputs=str(self.inputs), helper=str(SCRATCH_CHECK), diag_measured=local.repro.MEASURED,
                   diag_base=local.BASE, diag_temp="/home/runner/work/_temp", **settings)
        return subprocess.run(["bash", "--noprofile", "--norc", "-c", shell], env=env,
                              capture_output=True, text=True, input=reply)

    def snapshot(self, revision):
        with tarfile.open(local.SNAPSHOT, "w", pax_headers={"comment": revision}) as archive:
            archive.add(self.project/"script.py", arcname="script.py")

    def set_plan(self):
        local.PLAN.write_text(json.dumps(self.plan))
        return "approve-one-local-pair/" + self.plan.get("tooling", self.revision) + "/" + local.stock.digest(local.PLAN)

    def producer(self, work, source, archive, installed, journal, *, stop_at_selector_link):
        self.assertTrue((self.evidence/"consumed.json").is_file())
        self.assertTrue(stop_at_selector_link)
        self.assertEqual((work, source, archive, installed),
                         (self.evidence/"dip-sizing", self.inputs/"d2x", self.inputs/"r32.tar.gz", None))
        journal.write("stage", "inputs")
        journal.write("diagnostic", "validation", "inputs", 0, "error", "validation-failed")
        (work/"preparation.log").write_text("synthetic input failure\n")
        return local.repro.paired.finish(work, journal, "input-error")

    def replay(self, revision=None):
        self.mounts.side_effect = lambda p: p != self.output
        return local.main(["replay", revision or self.revision, local.stock.digest(local.SNAPSHOT)])

    def test_missing_or_wrong_approval(self):
        for args in (["build"], ["build", ""], ["build", "authorised"]):
            self.assertEqual(local.main(args), 1)
        self.builder.assert_not_called()
        self.assertFalse((self.evidence/"consumed.json").exists())

    def test_reviewed_plan_and_actual_environment_are_bound(self):
        self.plan["kernel"] += "-different"
        new_approval = self.set_plan()
        for approval in (self.approval, new_approval):
            self.assertEqual(local.main(["build", approval]), 1)
        self.builder.assert_not_called()

    def test_wrong_revision_and_modified_project_prevent_build(self):
        self.snapshot("a"*40)
        self.plan["snapshot"] = local.stock.digest(local.SNAPSHOT)
        self.assertEqual(local.main(["build", self.set_plan()]), 1)
        self.snapshot(self.revision)
        self.plan["snapshot"] = local.stock.digest(local.SNAPSHOT)
        (self.project/"script.py").write_text("different")
        self.assertEqual(local.main(["build", self.set_plan()]), 1)
        self.builder.assert_not_called()

    def test_consumption_survives_interruption(self):
        self.builder.side_effect = KeyboardInterrupt
        self.assertEqual(local.main(["build", self.approval]), 130)
        self.assertEqual(local.main(["build", self.approval]), 1)
        self.builder.assert_called_once()
        self.assertFalse((self.evidence/"completion.json").exists())

    def test_repeated_read_only_replay_with_later_collector(self):
        self.assertEqual(local.main(["build", self.approval]), 1)  # recorded input-error
        self.assertEqual(local.main(["build", self.approval]), 1)
        original = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.evidence.rglob("*") if p.is_file()}
        for revision in (self.revision, "a"*40):
            self.snapshot(revision)
            self.assertEqual(self.replay(revision), 0)
        reports = [json.loads(p.read_bytes()) for p in self.output.glob("*/comparison.json")]
        self.assertEqual({r[0][4] for r in reports}, {self.revision, "a"*40})
        for result in reports:
            self.assertEqual(result[0][:3], ["local-replay", local.repro.MEASURED, self.revision])
            with self.assertRaises(ValueError):
                publication.validate(result)
        self.assertEqual({p: (p.read_bytes(), p.stat().st_mtime_ns)
                          for p in self.evidence.rglob("*") if p.is_file()}, original)
        self.builder.assert_called_once()
        self.publish.assert_not_called()

    def test_private_cause_and_subprocess_stderr_stay_in_diagnosis(self):
        local.main(["build", self.approval])

        def failing_operation(*args):
            os.write(2, b"private-stderr\n")
            raise ValueError("private-cause")

        with patch.object(local.collector, "reproduce", side_effect=failing_operation):
            self.assertEqual(self.replay(), 1)
        diagnosis = next(self.output.glob("*/diagnosis.log")).read_text()
        for marker in ("Traceback", "private-stderr", "private-cause", "failing_operation", "CollectionFailure"):
            self.assertIn(marker, diagnosis)
            self.assertNotIn(marker, self.console.getvalue())
        self.builder.assert_called_once()
        self.publish.assert_not_called()

    def test_local_and_hosted_journal_boundaries(self):
        local.main(["build", self.approval])
        path = self.evidence/local.JOURNAL
        with self.assertRaises(ValueError):
            local.collector.private_rows(path, dict(provision="success", retrieve="success", measure="failure"), {})
        header = json.loads((self.evidence/"consumed.json").read_bytes())
        for foreign in (["runner", "uid", 1000], ["stage", "approval"], ["workflow", "measure", "failure"]):
            path.write_text(json.dumps(header) + "\n" + json.dumps(foreign) + "\n")
            self.assertEqual(self.replay(), 1)
        self.assertFalse(list(self.output.glob("*/comparison.json")))
        self.publish.assert_not_called()

    def test_isolation_rejects_a_writable_replay_input(self):
        self.assertEqual(local.main(["replay", self.revision, local.stock.digest(local.SNAPSHOT)]), 1)
        self.assertEqual(list(self.output.iterdir()), [])
        self.builder.assert_not_called()

    def test_complete_synthetic_measurement_uses_shared_replay(self):
        from test_attribution_dip import MatchedPairTests

        fixture = MatchedPairTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        rows = local.collector.read_journal(fixture.journal)
        body = rows[rows.index(["stage", "inputs"]):]
        info = fixture.temp.stat()
        self.plan["evidence_identity"] = [info.st_dev, info.st_ino]
        self.set_plan()
        header = ["local-build", self.revision, local.stock.digest(local.PLAN)]
        for p in self.inputs.iterdir():
            (fixture.inputs/p.name).write_bytes(p.read_bytes())
        with patch.object(local, "EVIDENCE", fixture.temp):
            local.save_new(fixture.temp/"consumed.json", header)
            path = fixture.temp/local.JOURNAL
            path.write_text("".join(json.dumps(row) + "\n" for row in [header, *body]))
            local.save_new(fixture.temp/"completion.json", {"exit": 1, "journal": local.stock.digest(path)})
            self.assertEqual(self.replay(), 0)
        result = json.loads(next(self.output.glob("*/comparison.json")).read_bytes())
        self.assertEqual(result[-1], ["result", "limited", "coverage", "exact", "pass", "reproduced"])
        self.builder.assert_not_called()
        self.publish.assert_not_called()

    def test_active_build_and_overlapping_output_block_replay(self):
        local.main(["build", self.approval])
        with local.evidence_lock(local.fcntl.LOCK_EX):
            self.assertEqual(self.replay(), 1)
        self.assertEqual(list(self.output.iterdir()), [])
        misplaced = self.evidence/"dip-sizing"
        with patch.object(local, "OUTPUT", misplaced):
            self.mounts.side_effect = lambda p: p != misplaced
            self.assertEqual(local.main(["replay", self.revision, local.stock.digest(local.SNAPSHOT)]), 1)
        self.assertEqual(list(misplaced.glob("replay-*")), [])

    def test_moved_approved_replay_inode_is_rejected_before_any_evidence_write(self):
        local.main(["build", self.approval])
        moved = self.evidence/"replays"
        self.output.rename(moved)
        self.output.symlink_to(moved, target_is_directory=True)
        self.assertEqual(self.plan["output_identity"], [moved.stat().st_dev, moved.stat().st_ino])
        before = self.tree()
        replay_commands = re.findall(r"^```bash\n(.*?)^```$", RUNBOOK.read_text(), re.M | re.S)[-1]
        host = self.runbook_shell(replay_commands)
        self.assertNotEqual(host.returncode, 0)
        self.assertIn("canonical owner-only directory", host.stderr)
        self.assertFalse(list(self.root.glob("*-invocation.*")))
        # Model Docker resolving the host symlink and handing the process a canonical bind.
        with patch.object(local, "OUTPUT", moved):
            self.mounts.side_effect = lambda p: p != moved
            self.assertEqual(local.main(["replay", self.revision, local.stock.digest(local.SNAPSHOT)]), 1)
        self.assertEqual(self.tree(), before)
        self.builder.assert_called_once()

    def test_mount_below_readonly_evidence_blocks_replay(self):
        local.main(["build", self.approval])
        child = local.scratch.Mount("8:1", self.output, self.evidence/"nested", True)
        self.mount_table.side_effect = lambda: [*self.binds(), child]
        before = self.tree()
        self.assertEqual(self.replay(), 1)
        self.assertEqual(self.tree(), before)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_replaced_output_is_rejected_at_build_preflight(self):
        self.output.rename(self.root/"retired")
        self.output.mkdir()
        host = self.runbook_shell("check_scratch planned")
        self.assertNotEqual(host.returncode, 0)
        self.assertIn("directory identity differs", host.stderr)
        self.assertEqual(local.main(["build", self.approval]), 1)
        self.assertFalse((self.evidence/"consumed.json").exists())
        self.builder.assert_not_called()

    def test_every_required_field_is_validated_before_consumption(self):
        valid = self.plan.copy()
        for field in valid:
            with self.subTest(missing=field):
                self.plan = valid.copy()
                del self.plan[field]
                self.assertEqual(local.main(["build", self.set_plan()]), 1)
                self.assertFalse((self.evidence/"consumed.json").exists())
                self.builder.assert_not_called()
        for key, invalid in (("scratch", "../relative"), ("image", "ubuntu"), ("kernel", "  "),
                             ("retrieve.log", "0"*63), ("output_identity", valid["evidence_identity"])):
            with self.subTest(invalid=key):
                self.plan = valid | {key: invalid}
                self.assertEqual(local.main(["build", self.set_plan()]), 1)
                self.assertFalse((self.evidence/"consumed.json").exists())
                self.builder.assert_not_called()
        self.plan = valid
        approval = self.set_plan()
        self.assertEqual(self.runbook_shell("check_scratch planned").returncode, 0)
        local.main(["build", approval])
        self.builder.assert_called_once()
        self.assertTrue((self.evidence/"consumed.json").exists())

    def test_changed_preparation_records_stop_comparison_privately(self):
        local.main(["build", self.approval])
        for path in sorted(self.inputs.iterdir()):
            with self.subTest(record=path.name):
                original = path.read_bytes()
                path.write_bytes(b"replacement\nlocal exit 0\n")
                before = self.tree()
                previous = set(self.output.iterdir())
                with patch.object(local.collector, "compare") as compare:
                    self.assertEqual(self.replay(), 1)
                    compare.assert_not_called()
                created, = set(self.output.iterdir()) - previous
                self.assertIn("differs from plan: " + path.name, (created/"diagnosis.log").read_text())
                self.assertNotIn(path.name, self.console.getvalue())
                self.assertFalse((created/"comparison.json").exists())
                self.assertEqual(self.tree(), before)
                path.write_bytes(original)
        self.assertEqual(self.replay(), 0)
        self.builder.assert_called_once()
        self.publish.assert_not_called()

    def test_runbook_preparation_log_refuses_overwrite(self):
        local.PLAN.rename(self.root/"future-plan")
        step = re.search(r"^record_step\(\).*?^\)", RUNBOOK.read_text(), re.M | re.S)[0]
        path = self.inputs/"fresh.log"
        command = step + '\nrecord_step "$diag_inputs/fresh.log" '
        self.assertEqual(self.runbook_shell(command + 'echo first').returncode, 0)
        before = self.tree()
        result = self.runbook_shell(command + 'touch "$diag_root/repeated"')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root/"repeated").exists())
        self.assertEqual(path.read_text(), "first\nlocal exit 0\n")
        self.assertEqual(self.tree(), before)

    def test_failed_directory_fsync_keeps_approval_spent(self):
        with patch.object(local.os, "fsync", side_effect=[None, OSError("sync failed")]):
            self.assertEqual(local.main(["build", self.approval]), 1)
        self.assertTrue((self.evidence/"consumed.json").exists())
        self.assertEqual(local.main(["build", self.approval]), 1)
        self.builder.assert_not_called()

    def test_runbook_frozen_plan_passes_both_preflights(self):
        local.PLAN.rename(self.root/"previous-plan")
        (self.root/"build-project.tar").write_bytes(local.SNAPSHOT.read_bytes())
        blocks = re.findall(r"^```bash\n(.*?)^```$", RUNBOOK.read_text(), re.M | re.S)
        freeze, = (b for b in blocks if "<<'PLAN'" in b)
        result = self.runbook_shell(freeze + "\ncheck_scratch planned")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(local.PLAN.read_bytes()), self.plan)
        approval = "approve-one-local-pair/" + self.revision + "/" + local.stock.digest(local.PLAN)
        local.main(["build", approval])
        self.builder.assert_called_once()
        self.assertEqual(self.replay(), 0)

    def test_runbook_replay_in_fresh_shell(self):
        doc = RUNBOOK.read_text()
        replay = re.findall(r"^```bash\n(.*?)^```$", doc, re.M | re.S)[-1]
        restored = [re.search(rf"^{name}\(\) \{{.*?^\}}", doc, re.M | re.S)[0]
                    for name in ("export_project", "mount_snapshot", "plan_image")]
        restored.append(re.search(r"^diag_run=\(.*?\)$", doc, re.M | re.S)[0])
        commands = "\n".join([*restored, replay])
        standins = '''
git() {
  case "$1 ${2-}" in
    "get-tar-commit-id ") echo "$diag_rev" ;;
    "--no-replace-objects show") cat "$helper" ;;
    "--no-replace-objects archive")
      cat "$diag_root/project.tar"
      if [[ $invalidate == late ]]; then chmod 755 "$diag_root/replays"; fi ;;
    *) return 99 ;;
  esac
}
docker() { printf '%s\\n' "$@" >>"$diag_root/docker.calls"; }
'''
        before = self.tree()
        calls = self.root/"docker.calls"
        for invalidation in ("early", "late", "none"):
            with self.subTest(invalidation=invalidation):
                self.output.chmod(0o755 if invalidation == "early" else 0o700)
                result = self.runbook_shell(commands, standins=standins, reply=self.revision + "\n",
                                            invalidate=invalidation)
                logs = list(self.root.glob("*-invocation.*"))
                if invalidation == "none":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(len(logs), 1)
                    argv = calls.read_text().splitlines()
                    self.assertEqual(argv[0], "run")
                    self.assertEqual(argv[-3:], ["replay", self.revision, local.stock.digest(local.SNAPSHOT)])
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("canonical owner-only directory", result.stderr)
                    self.assertFalse(calls.exists())
                    self.assertEqual(logs, [])
                self.assertEqual(before, self.tree())

    def test_runbook_provision_create_only_image_id(self):
        local.PLAN.rename(self.root/"future-plan")
        for name in ("provision.log", "retrieve.log"):
            (self.inputs/name).rename(self.root/("fixture-" + name))
        final_id = self.inputs/"image.id"
        final_id.chmod(0o400)
        provision, = (b for b in re.findall(r"^```bash\n(.*?)^```$", RUNBOOK.read_text(), re.M | re.S)
                      if "<<'DOCKERFILE'" in b)
        standin = '''
docker() {
  echo "$1" >>"$diag_root/docker.calls"
  case "$1" in
    build)
      while [[ $# -gt 1 && $1 != --iidfile ]]; do shift; done
      [[ $1 == --iidfile ]] || return 99
      echo "$2" >>"$diag_root/iid-paths"
      printf '%s' "$produced" >"$diag_root/standin.id"
      mv -T -- "$diag_root/standin.id" "$2"
      if [[ $racing == yes ]]; then echo concurrent >"$diag_inputs/image.id"; fi ;;
    image)
      if [[ $3 == -f ]]; then echo "linux/amd64 $expected"; else echo '{}'; fi ;;
    run) cat >/dev/null ;;
    *) return 99 ;;
  esac
}
'''
        expected = "sha256:" + "9"*64

        def run(produced=expected, racing="no"):
            return self.runbook_shell(provision, standins=standin, produced=produced, expected=expected, racing=racing)

        before = self.tree()
        original_inode = final_id.stat().st_ino
        self.assertNotEqual(run().returncode, 0)
        self.assertEqual(before, self.tree())
        self.assertEqual(final_id.stat().st_ino, original_inode)
        self.assertEqual(final_id.stat().st_mode & 0o777, 0o400)
        calls = self.root/"docker.calls"
        self.assertFalse(calls.exists())
        final_id.rename(self.root/"original.id")

        # Keep each stopped attempt's evidence while exercising the next synthetic case.
        for case, produced in (("invalid", "wrong-id"), ("raced", expected), ("valid", expected)):
            with self.subTest(case=case):
                result = run(produced, "yes" if case == "raced" else "no")
                candidate = Path((self.root/"iid-paths").read_text().splitlines()[-1])
                self.assertTrue(candidate.is_relative_to(self.root))
                self.assertNotEqual(candidate, final_id)
                self.assertEqual(candidate.parent.stat().st_mode & 0o777, 0o700)
                self.assertEqual(candidate.read_text(), produced)
                log = self.inputs/"provision.log"
                self.assertIn("local exit 0", log.read_text())
                if case == "valid":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(final_id.read_text().strip(), expected)
                    self.assertEqual(final_id.stat().st_mode & 0o777, 0o400)
                    self.assertEqual(calls.read_text().splitlines()[-1], "run")
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("run", calls.read_text().splitlines())
                    if case == "raced":
                        self.assertEqual(final_id.read_text(), "concurrent\n")
                        final_id.rename(self.root/"concurrent.id")
                    else:
                        self.assertFalse(final_id.exists())
                    log.rename(self.root/(case + ".log"))
