"""Routing and required-check contracts, including actual Git comparisons."""

from contextlib import chdir
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import ci_changes as ci


ROOT = Path(__file__).resolve().parents[1]
BRANCH = "refs/heads/develop"
QUEUE = "refs/heads/gh-readonly-queue/develop/fixture"
PR_REF = "refs/pull/4/merge"


def push(base, head):
    return {"before": base, "after": head, "ref": BRANCH}


def group(base, head):
    return {
        "action": "checks_requested",
        "merge_group": {"base_sha": base, "head_sha": head, "head_ref": QUEUE},
    }


class Classification(unittest.TestCase):
    def test_paths(self):
        cases = [
            ("README.md", "markdown", "", ""),
            (".github/actions/local/README.md", "markdown", "", ""),
            ("research/tcp_peer/README.md", "markdown", "", ""),
            ("docs/decisions/0013-dip-rebalance-sizing.md", "markdown", "", ""),
            ("research/dip-rebalance-sizing.md", "markdown", "rebalance", ""),
            ("research/private-attribution-diagnostics.md", "markdown", "local-attribution", ""),
            ("research/tcp_peer/client.py", "python", "tcp", "python"),
            ("tests/test_fixture_sim.py", "python", "fixture", "python"),
            ("research/tcp_peer/test_fixture_sim.py", "python", "fixture tcp", "python"),
            ("scripts/experimental_dip_build.py", "c python", "dip", "c-cpp python"),
            ("scripts/experimental_dip_evidence.py", "c python", "dip", "c-cpp python"),
            ("scripts/local_attribution_diagnostics.py", "c python", "dip", "c-cpp python"),
            ("scripts/selector_footprint_attribution.py", "c python", "dip", "c-cpp python"),
            ("scripts/rebalance_local.py", "c python", "dip", "c-cpp python"),
            ("scripts/attribution_reproduction.py", "c python", "dip", "c-cpp python"),
            ("scripts/ehci_native.py", "c python", "dip", "c-cpp python"),
            ("scripts/ehci_footprint.py", "c python", "dip", "c-cpp python"),
            ("scripts/ehci_controller.py", "c python", "dip", "c-cpp python"),
            ("scripts/ehci_poll_check.py", "c python", "dip", "c-cpp python"),
            ("tests/test_ehci_poll_dip.py", "c python", "dip", "c-cpp python"),
            ("scripts/ehci_experiment.py", "c python", "dip", "c-cpp python"),
            ("tests/test_ehci_dip.py", "c python", "dip", "c-cpp python"),
            ("tests/test_ehci_inputs_dip.py", "c python", "dip", "c-cpp python"),
            ("tests/test_ehci_ownership_dip.py", "c python", "dip", "c-cpp python"),
            ("tests/test_ehci_timing_dip.py", "c python", "dip", "c-cpp python"),
            ("research/experimental_ehci/integration.patch", "c", "dip", "c-cpp"),
            ("tests/native_ehci/launch.c", "c", "dip", "c-cpp"),
            ("research/experimental_ehci/README.md", "markdown", "", ""),
            ("tests/test_selector_dip.py", "c python", "dip", "c-cpp python"),
            ("research/experimental_adapter/adapter.c", "c", "dip", "c-cpp"),
            ("tests/native_dip/fixture.h", "c", "dip", "c-cpp"),
            ("research/experimental_adapter/netdisc_gate.s", "c", "dip", "c-cpp"),
            ("research/experimental_selector/integration.patch", "c", "dip", "c-cpp"),
            ("research/selector-footprint-inventory.json", "c", "dip", "c-cpp"),
            ("link.ld", "c", "dip", "c-cpp"),
            ("scripts/toolchain.sh", "c shell", "dip", "c-cpp"),
            ("cmake/toolchain.yml", "c yaml", "dip", "c-cpp"),
            ("scripts/rebalance_local.sh", "c shell", "dip", "c-cpp"),
            (".github/workflows/experimental-dip.yml", "actions", "dip", "actions"),
            (
                ".github/actions/local/action.yaml",
                "actions yaml",
                "dip fixture other tcp",
                "actions",
            ),
            (".github/codeql/config.yml", "yaml", "", "actions c-cpp python"),
            (".markdownlint-cli2.jsonc", "markdown", "", ""),
            (".clang-format", "c", "", ""),
            ("ruff.toml", "python", "", ""),
            (".yamllint", "yaml", "", ""),
            (".github/ISSUE_TEMPLATE/config.yml", "yaml", "", ""),
        ]
        for name, quality, tests, languages in cases:
            with self.subTest(name=name):
                actual, _ = ci.classify(name)
                for key, expected in (
                    ("quality", quality),
                    ("tests", tests),
                    ("languages", languages),
                ):
                    self.assertEqual(actual[key], set(expected.split()))

    def test_dependency_and_shared_inputs(self):
        for path in ["pyproject.toml", "requirements-dev.txt", "uv.lock", "poetry.lock"]:
            plan, _ = ci.classify(path)
            self.assertEqual(plan["languages"], {"python"})
            self.assertEqual(plan["tests"], ci.SUITES)
        for path in [
            "Makefile",
            "makefile",
            "GNUmakefile",
            "tests/test_ci_gate.py",
            "scripts/ci_result.py",
            ".github/workflows/ci-tools.yml",
            ".github/ci/requirements-workflows.txt",
            "scripts/ci_changes.py",
            "tests/test_ci.py",
            ".github/workflows/ci.yml",
            ".github/workflows/codeql.yml",
            ".github/ci/requirements.txt",
            "unexpected.xyz",
        ]:
            self.assertEqual(ci.classify(path)[0], ci.full())

    def test_overlapping_roles(self):
        for name, checks, languages in (
            (".github/workflows/helper.py", {"actions", "python"}, {"actions", "python"}),
            (".github/workflows/helper.yaml.py", {"actions", "python"}, {"actions", "python"}),
            (".github/workflows/helper.sh", {"actions", "shell"}, {"actions"}),
            (".github/workflows/helper.c", {"actions", "c"}, {"actions", "c-cpp"}),
            (".github/workflows/toolchain.py", {"actions", "python", "c"}, ci.LANGUAGES),
            (".github/codeql/toolchain.py", {"yaml", "python", "c"}, ci.LANGUAGES),
            ("scripts/toolchain.py", {"c", "python"}, {"c-cpp", "python"}),
            ("setup.py", {"python"}, {"python"}),
        ):
            with self.subTest(name=name):
                selected, _ = ci.classify(name)
                self.assertEqual(selected["quality"], checks)
                self.assertEqual(selected["languages"], languages)
                self.assertIn("dip", selected["tests"])

    def test_shell_dialects(self):
        for path, sample, expected in [
            ("runner", b"#!/usr/bin/env -S bash -eu\n", "bash"),
            ("hook", b"#!/bin/dash -e\n", "dash"),
            ("common.sh", b"# shellcheck shell=bash\n", "bash"),
            ("part", b"# shellcheck shell=sh\n", "sh"),
            ("source.bash", b"", "bash"),
            ("script.sh", b"", "sh"),
            ("README.md", b"# manual\n# shellcheck shell=sh\n", None),
        ]:
            self.assertEqual(ci.shell_dialect(path, sample), expected)


class GitEvents(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(chdir(temp.name))
        self.enterContext(
            patch.dict(
                os.environ,
                dict(
                    GIT_AUTHOR_NAME="CI",
                    GIT_COMMITTER_NAME="CI",
                    GIT_AUTHOR_EMAIL="ci@example.invalid",
                    GIT_COMMITTER_EMAIL="ci@example.invalid",
                ),
            )
        )
        ci.git("init", "-q")

    def push_plan(self, base, head):
        ci.git("checkout", "-q", "--detach", head)
        return ci.plan("push", push(base, head), head, BRANCH)

    def tree(self, files, parent=None, directory=""):
        # Disposable Git objects, no refs or commits in the project checkout.
        rows = []
        for name, data in files.items():
            blob = subprocess.check_output(
                ["git", "hash-object", "-w", "--stdin"], input=data
            ).strip()
            rows.append(b"100644 blob " + blob + b"\t" + os.fsencode(name) + b"\0")
        tree = subprocess.check_output(["git", "mktree", "-z"], input=b"".join(rows)).strip()
        for folder in reversed(Path(directory).parts):
            tree = subprocess.check_output(
                ["git", "mktree", "-z"],
                input=b"040000 tree " + tree + b"\t" + os.fsencode(folder) + b"\0",
            ).strip()
        return (
            ci.git("commit-tree", tree, *(["-p", parent] if parent else []), "-m", "fixture")
            .decode()
            .strip()
        )

    def test_push_rename_add_delete_and_multiple_commits(self):
        old = self.tree({"old.h": b"old\n", "launcher\n::error::": b"#!/usr/bin/env bash\ntrue\n"})
        middle = self.tree({"new.py": b"old\n"}, old)
        head = self.tree({"new.py": b"old\n", "more.md": b"text\n"}, middle)
        plan, identity, reasons = self.push_plan(old, head)
        self.assertEqual(set(plan["quality"]), {"c", "python", "shell", "markdown"})
        self.assertEqual(set(plan["languages"]), {"c-cpp", "python"})
        self.assertEqual(identity["ranges"], [[old, head]])
        self.assertEqual(identity["strategy"], "changed-files")
        self.assertNotIn("::error::", str(reasons))
        group_plan = ci.plan("merge_group", group(old, head), head, QUEUE)
        self.assertEqual(group_plan[0], plan)

    def test_identical_reusable_workflows_receive_full_validation(self):
        contents = (ROOT / ".github/workflows/ci.yml").read_bytes()
        base = self.tree({})
        for filename in (
            ".yaml",
            ".yml",
            "experimental-pc-check.yaml",
            "pc-fixtures.yml",
            "experimental-pc-fixtures.yml",
            "experimental-pc-fixtures.yaml",
        ):
            with self.subTest(filename=filename):
                head = self.tree({filename: contents}, base, directory=".github/workflows")
                selected, identity, _ = self.push_plan(base, head)
                self.assertEqual(identity["strategy"], "changed-files")
                self.assertEqual(set(selected["quality"]), ci.QUALITY)
                self.assertEqual(set(selected["languages"]), ci.LANGUAGES)
                self.assertEqual(
                    set(selected["tests"]), ci.SUITES - {"other"}
                )  # No other tests in this tree.

    def merge(self, base, head):
        # Let Git's actual merge machinery place edits after a target-side rename.
        tree = ci.git("merge-tree", "--write-tree", base, head).splitlines()[0]
        tested = ci.git("commit-tree", tree, "-p", base, "-p", head, "-m", "merge").decode().strip()
        ci.git("update-ref", "HEAD", tested)
        return tested

    def test_pr_retarget_in_both_directions(self):
        common = self.tree({})
        base = self.tree({"unrelated.c": b"base"}, common)
        head = self.tree({"README.md": b"PR"}, common)
        tested = self.merge(base, head)
        for previous, branch in (("main", "develop"), ("develop", "main")):
            payload = {
                "action": "edited",
                "number": 4,
                "changes": {"base": {"ref": {"from": previous}}},
                "pull_request": {"base": {"ref": branch, "sha": base}, "head": {"sha": head}},
            }
            plan, identity, _ = ci.plan("pull_request", payload, tested, PR_REF)
            self.assertEqual(identity["ranges"], [[common, head], [base, tested]])
            self.assertEqual(identity["endpoints"], {"base": base, "head": head})
            self.assertEqual(identity["base_ref"], branch)
            self.assertEqual(plan["quality"], ["markdown"])
            self.assertEqual(set(plan["languages"]), ci.LANGUAGES if branch == "develop" else set())
            self.assertTrue(plan["review"])
            self.assertFalse(plan["tests"])

    def test_target_rename_relocates_pr_edit(self):
        original = b"line one\nline two\nline three\nline four\n"
        common = self.tree({"example.md": original})
        base = self.tree({"example.c": original}, common)
        head = self.tree({"example.md": original + b"edit\n"}, common)
        tested = self.merge(base, head)
        self.assertEqual(ci.git("show", f"{tested}:example.c"), original + b"edit\n")
        pr = {
            "action": "opened",
            "number": 4,
            "pull_request": {"base": {"ref": "main", "sha": base}, "head": {"sha": head}},
        }
        plan, _, _ = ci.plan("pull_request", pr, tested, PR_REF)
        self.assertEqual(plan["quality"], ["c", "markdown"])
        self.assertEqual(plan["languages"], ["c-cpp"])
        self.assertEqual(plan["tests"], ["dip"])
        for invalid in (None, "--help", base, head, "f" * 40):
            with self.assertRaises(ValueError):
                ci.plan("pull_request", pr, invalid, PR_REF)
        pr["pull_request"]["base"]["sha"] = common
        with self.assertRaises(ValueError):
            ci.plan("pull_request", pr, tested, PR_REF)

    def test_lockfile_only_pr_receives_review(self):
        common = self.tree({})
        base = self.tree({"README.md": b"base"}, common)
        head = self.tree({"uv.lock": b"changed"}, common)
        pr = {
            "action": "opened",
            "number": 4,
            "pull_request": {"base": {"ref": "main", "sha": base}, "head": {"sha": head}},
        }
        plan, _, _ = ci.plan("pull_request", pr, self.merge(base, head), PR_REF)
        self.assertTrue(plan["review"])
        self.assertEqual(plan["languages"], ["python"])

    def test_missing_commit_failed_diff_and_empty_range(self):
        head = self.tree({})
        for base in (head, "f" * 40, "0" * 40):
            plan, identity, reasons = self.push_plan(base, head)
            self.assertEqual(set(plan["quality"]), ci.QUALITY)
            self.assertEqual(identity["endpoints"], {"base": base, "head": head})
            self.assertEqual(identity["ranges"], [[base, head]])
            self.assertEqual(identity["strategy"], "full-fallback")
            self.assertTrue({"empty comparison", "missing or invalid comparison"} & set(reasons))
        with patch.object(ci, "changes", side_effect=subprocess.CalledProcessError(1, "git")):
            self.assertEqual(set(self.push_plan(head, head)[0]["languages"]), ci.LANGUAGES)

    def test_large_document_and_dialect_change(self):
        base = self.tree({"notes.md": b"documentation\n" * 120000})
        head = self.tree({"notes.md": b"more documentation\n" * 120000}, base)
        p, _, _ = self.push_plan(base, head)
        self.assertEqual(p["quality"], ["markdown"])
        self.assertFalse(p["tests"] or p["languages"])
        old = self.tree({"hook": b"unknown format"})
        new = self.tree({"hook": b"#!/bin/bash\n"}, old)
        self.assertEqual(set(self.push_plan(old, new)[0]["quality"]), ci.QUALITY)

    def test_reported_push_and_merge_group_commits(self):
        # Use the original commit objects in the disposable checkout, without moving project refs.
        objects = (
            ci.git("-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-path", "objects")
            .decode()
            .strip()
        )
        self.enterContext(patch.dict(os.environ, GIT_ALTERNATE_OBJECT_DIRECTORIES=objects))
        base = "17215b3893e78ea63d74ff1df73bc49f0ee4c015"
        event_head = "2d8287091e7061655691d0012b8322dbd742ce56"
        tested = "c55870becb6dcfcfc997be4973f4b7dd58ffdd54"
        docs = set(ci.git("diff", "--name-only", base, event_head).decode().splitlines())
        extra = set(ci.git("diff", "--name-only", base, tested).decode().splitlines()) - docs
        self.assertEqual(len(docs), 2)
        self.assertTrue(all(p.endswith(".md") for p in docs))
        self.assertEqual(len(extra), 6)
        self.assertTrue(all(p.startswith(".github/workflows/") for p in extra))
        for event, payload, ref in (("push", push, BRANCH), ("merge_group", group, QUEUE)):
            with self.subTest(event=event):
                ci.git("checkout", "-q", "--detach", event_head)
                reduced, _, _ = ci.plan(event, payload(base, event_head), event_head, ref)
                self.assertEqual(reduced["quality"], ["markdown"])
                with self.assertRaisesRegex(ValueError, "checkout"):
                    ci.plan(event, payload(base, tested), tested, ref)
                ci.git("checkout", "-q", "--detach", tested)
                with self.assertRaisesRegex(ValueError, "event head"):
                    ci.plan(event, payload(base, event_head), tested, ref)
                verified, identity, _ = ci.plan(event, payload(base, tested), tested, ref)
                self.assertEqual(identity["ranges"], [[base, tested]])
                self.assertIn("actions", verified["quality"])
                self.assertIn("actions", verified["languages"])

    def test_extensionless_shell_addition(self):
        base = self.tree({})
        head = self.tree({"helper": b"#!/bin/sh\ntrue\n"}, base)
        plan, _, _ = self.push_plan(base, head)
        self.assertEqual(plan["quality"], ["shell"])
        self.assertEqual(plan["tests"], ["dip"])
        self.assertFalse(plan["languages"])

    def test_new_python_tests_are_included(self):
        empty = self.tree({})
        ci.git("update-ref", "HEAD", empty)
        Path("tests").mkdir()
        Path("tests/test_future.py").touch()

        def manual(head):
            return ci.plan("workflow_dispatch", {"ref": "develop"}, head, BRANCH)[0]["tests"]

        self.assertNotIn("other", manual(empty))  # Untracked files are outside the tested commit.
        subtree = ci.git("rev-parse", self.tree({"test_future.py": b""}) + "^{tree}").strip()
        root = subprocess.check_output(
            ["git", "mktree"], input=b"040000 tree " + subtree + b"\ttests\n"
        ).strip()
        head = ci.git("commit-tree", root, "-m", "new tests").decode().strip()
        ci.git("update-ref", "HEAD", head)
        self.assertIn("other", manual(head))

    def test_invalid_event_metadata_fails_before_comparison(self):
        head = self.tree({})
        ci.git("update-ref", "HEAD", head)
        for event, data, ref in (
            ("unexpected", {}, BRANCH),
            ("push", {}, BRANCH),
            ("push", push("bad-base", head), BRANCH),
            ("push", push(head, head) | {"deleted": True}, BRANCH),
            ("push", push(head, head) | {"head_commit": {"id": "f" * 40}}, BRANCH),
            ("push", push(head, head), "refs/heads/main"),
            ("merge_group", group(head, head), BRANCH),
            ("merge_group", group(head, head) | {"action": "destroyed"}, QUEUE),
            ("workflow_dispatch", {"ref": "main"}, BRANCH),
            ("schedule", {"schedule": ci.WEEKLY, "repository": {"default_branch": "main"}}, BRANCH),
            (
                "schedule",
                {"schedule": "other", "repository": {"default_branch": "develop"}},
                BRANCH,
            ),
        ):
            with self.subTest(event=event, data=data), self.assertRaises((KeyError, ValueError)):
                ci.plan(event, data, head, ref)
