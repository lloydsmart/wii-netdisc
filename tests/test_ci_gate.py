"""Contracts between the hosted workflow graph, individual job evidence and required check."""

from contextlib import ExitStack, chdir, redirect_stderr
from copy import deepcopy
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

from scripts import ci_changes as ci
from scripts import ci_result as gate


ROOT = Path(__file__).resolve().parents[1]
REPO = "example/research"
HEAD = "1" * 40
BASE = "2" * 40
MERGE = "3" * 40
# Jobs API name for the skipped matrix in run 46752394546, attempt 1.
SKIPPED_ANALYSIS_EXPRESSION = (
    "matrix.language && format('Analyze ({0})', matrix.language) || 'CodeQL not selected'"
)


def workflow(name):
    # BaseLoader preserves GitHub's 'on' key and the literal expressions.
    return yaml.load((ROOT / ".github/workflows" / name).read_text(), Loader=yaml.BaseLoader)


class Wiring(unittest.TestCase):
    def setUp(self):
        self.workflow = workflow("codeql.yml")
        self.jobs = self.workflow["jobs"]

    def test_complete_required_graph(self):
        jobs = self.jobs
        p = {"quality": [], "tests": [], "languages": [], "review": False}
        required = set(gate.expected_jobs(p, "push"))
        self.assertEqual(set(jobs) - {"result"}, required)
        self.assertEqual(set(jobs["result"]["needs"]), required)
        self.assertEqual(jobs["result"]["if"], "${{ always() }}")
        self.assertEqual(jobs["result"]["name"], "Repository checks")
        self.assertEqual(
            jobs["result"]["permissions"],
            {"actions": "read", "contents": "read", "pull-requests": "read"},
        )
        step = jobs["result"]["steps"][-1]
        self.assertEqual(step["env"]["NEEDS"], "${{ toJSON(needs) }}")
        self.assertEqual(step["env"]["RESULT_CHECK_ID"], "${{ job.check_run_id }}")
        self.assertEqual(step["run"], "python3 -B -m scripts.ci_result")
        for job in jobs.values():
            self.assertNotIn("continue-on-error", job)

    def test_closed_execution_inventory_matches_workflows(self):
        inventory = {}
        for key, job in self.jobs.items():
            if key == "result":
                # This job checks its own in-progress identity while running the verifier.
                step = job["steps"][-1]
                self.assertEqual(step["name"], "Verify repository checks")
                self.assertNotIn("if", step)
                self.assertNotIn("continue-on-error", step)
                continue
            name = job.get("name", key)
            definition = job
            if "uses" in job:
                ((inner, definition),) = workflow(Path(job["uses"]).name)["jobs"].items()
                name += " / " + definition.get("name", inner)

            required = []
            for step in definition["steps"]:
                if step.get("uses", "").startswith(("actions/checkout@", "actions/setup-python@")):
                    continue
                if step.get("name") == "Record weekly coverage":
                    self.assertEqual(key, "analyze")
                    self.assertIn("GITHUB_STEP_SUMMARY", step["run"])
                    continue
                if step.get("if") == "inputs.suite == 'dip'":
                    self.assertEqual(step["name"], "Retrieve the public native fixture input")
                    if job["with"]["suite"] != "dip":
                        continue
                else:
                    self.assertNotIn("if", step)
                self.assertNotIn("continue-on-error", step)
                required.append(step["name"])
            self.assertTrue(required)
            step_names = [step.get("name") for step in definition["steps"]]
            for label in required:
                self.assertEqual(step_names.count(label), 1)
            if key == "analyze":
                self.assertEqual(tuple(required), gate.ANALYSIS_STEPS)
            else:
                inventory[key] = (name, tuple(required))

        self.assertEqual(gate.VALIDATION_JOBS, inventory)
        self.assertEqual(len(inventory), len({name for name, _ in inventory.values()}))
        self.assertLess(len(inventory) + len(ci.LANGUAGES) + 1, 100)

    def test_direct_job_selectors_and_entry_points(self):
        for check in ci.QUALITY:
            job = self.jobs[check if check in {"markdown", "actions"} else f"lint_{check}"]
            self.assertEqual(
                job["if"],
                "${{ contains(fromJSON(needs.detect.outputs.plan).quality, '" + check + "') }}",
            )
            self.assertEqual(job["needs"], "detect")
            self.assertNotIn("strategy", job)
            if check in {"python", "c", "yaml"}:
                self.assertEqual(job["uses"], "./.github/workflows/ci-tools.yml")
                self.assertEqual(job["with"], {"target": f"lint-{check}"})
            elif check == "shell":
                self.assertIn("make lint-shell", job["steps"][-1]["run"])
            else:
                self.assertIn(
                    "markdownlint" if check == "markdown" else "actionlint",
                    job["steps"][-1]["uses"],
                )
        for suite in ci.SUITES | ci.RUNBOOK_SUITES:
            job = self.jobs["test_" + suite.replace("-", "_")]
            self.assertEqual(job["needs"], "detect")
            self.assertEqual(
                job["if"],
                "${{ contains(fromJSON(needs.detect.outputs.plan).tests, '" + suite + "') }}",
            )
            self.assertNotIn("strategy", job)
            self.assertEqual(job["uses"], "./.github/workflows/ci.yml")
            self.assertEqual(job["with"], {"suite": suite})
        self.assertIn('make "test-$SUITE"', workflow("ci.yml")["jobs"]["test"]["steps"][-1]["run"])
        self.assertIn(
            'make "$TARGET"', workflow("ci-tools.yml")["jobs"]["check"]["steps"][-1]["run"]
        )

    def test_analysis_is_independent_and_full_when_required(self):
        for job_id in ("detect", "hygiene", "classifier", "review"):
            self.assertNotIn("needs", self.jobs[job_id])
        self.assertEqual(self.jobs["hygiene"]["steps"][-1]["run"], "make hygiene")
        self.assertEqual(self.jobs["classifier"]["with"]["target"], "test-ci")
        self.assertEqual(
            [s["run"] for s in self.jobs["detect"]["steps"] if "run" in s],
            ["python3 -B scripts/ci_changes.py"],
        )
        job = self.jobs["analyze"]
        self.assertEqual(job["needs"], "detect")
        force = "github.event_name == 'schedule' || github.base_ref == 'develop' || needs.detect.result != 'success'"
        self.assertEqual(
            job["if"],
            "${{ !cancelled() && ("
            + force
            + " || fromJSON(needs.detect.outputs.plan || '{}').languages[0] != null) }}",
        )
        fallback = json.dumps({"languages": sorted(ci.LANGUAGES)}, separators=(",", ":"))
        self.assertEqual(
            job["strategy"]["matrix"]["language"],
            "${{ fromJSON(("
            + force
            + ") && '"
            + fallback
            + "' || needs.detect.outputs.plan).languages }}",
        )
        self.assertEqual(
            job["name"],
            "${{ " + SKIPPED_ANALYSIS_EXPRESSION + " }}",
        )
        self.assertEqual(
            job["outputs"],
            {lang: "${{ steps.receipt.outputs." + lang + " }}" for lang in ci.LANGUAGES},
        )
        receipt = next(s for s in job["steps"] if s.get("id") == "receipt")
        self.assertEqual(receipt["env"]["CHECK_ID"], "${{ job.check_run_id }}")
        analyze = next(s for s in job["steps"] if s.get("id") == "analyze")
        self.assertTrue(analyze["uses"].startswith("github/codeql-action/analyze@"))
        self.assertEqual(receipt["env"]["SARIF_ID"], "${{ steps.analyze.outputs.sarif-id }}")
        self.assertLess(job["steps"].index(analyze), job["steps"].index(receipt))
        self.assertEqual(analyze["with"], {"category": "/language:${{ matrix.language }}"})

    def test_receipt_command_requires_sarif_upload_evidence(self):
        receipt = next(s for s in self.jobs["analyze"]["steps"] if s.get("id") == "receipt")
        self.assertEqual(receipt["shell"], "python")
        with tempfile.TemporaryDirectory() as tmp:
            script, output = Path(tmp, "receipt.py"), Path(tmp, "output")
            script.write_text(receipt["run"])
            for attempt in (1, 2):
                for sarif_id in (None, "", " ", "\t\r\n", "\u00a0", "upload-42"):
                    with self.subTest(attempt=attempt, sarif_id=sarif_id):
                        env = {
                            "GITHUB_OUTPUT": str(output),
                            "LANGUAGE": "python",
                            "CHECK_ID": "42",
                            "GITHUB_RUN_ATTEMPT": str(attempt),
                        }
                        if sarif_id is not None:
                            env["SARIF_ID"] = sarif_id
                        output.write_text("existing=value\n")
                        result = subprocess.run(
                            [sys.executable, script], env=env, capture_output=True
                        )
                        if sarif_id == "upload-42":
                            self.assertEqual(result.returncode, 0, result.stderr)
                            self.assertEqual(
                                output.read_text(), f"existing=value\npython={attempt}:42\n"
                            )
                        else:
                            self.assertNotEqual(result.returncode, 0)
                            self.assertIn(b"no SARIF upload ID", result.stderr)
                            self.assertEqual(output.read_text(), "existing=value\n")

    def test_owner_measurements_stay_dispatch_only(self):
        for file in (
            "stock-dip.yml",
            "experimental-dip.yml",
            "experimental-adapter.yml",
            "experimental-selector.yml",
            "selector-footprint-attribution.yml",
        ):
            self.assertEqual(set(workflow(file)["on"]), {"workflow_dispatch"})
            self.assertEqual(
                ci.classify(".github/workflows/" + file)[0],
                {"quality": {"actions"}, "tests": {"dip"}, "languages": {"actions"}},
            )
        for file in ("ci.yml", "ci-tools.yml"):
            w = workflow(file)
            self.assertEqual(set(w["on"]), {"workflow_call"})
            (inner,) = w["jobs"].values()
            self.assertNotIn("if", inner)
            self.assertNotIn("continue-on-error", inner)
            self.assertNotIn("if", inner["steps"][-1])

    def test_initial_pr_cancellation_is_scoped_to_tested_identity(self):
        concurrency = self.workflow["concurrency"]
        initial = "github.event_name == 'pull_request' && github.run_attempt == '1'"
        self.assertEqual(concurrency["cancel-in-progress"], "${{ " + initial + " }}")
        # Exercise the workflow's actual format string and argument order.
        group = concurrency["group"]
        complete = (
            "github.event.pull_request.number && github.base_ref && github.event.pull_request.base.sha && "
            "github.event.pull_request.head.sha && github.sha"
        )
        prefix = "${{ " + initial + " && " + complete + " && "
        suffix = " || format('ci-run-{0}-{1}', github.run_id, github.run_attempt) }}"
        self.assertTrue(group.startswith(prefix) and group.endswith(suffix))
        fmt, arguments = re.fullmatch(
            r"format\('([^']+)', ([^)]+)\)", group[len(prefix) : -len(suffix)]
        ).groups()
        fields = {
            "github.event.pull_request.number": 7,
            "github.base_ref": "main",
            "github.event.pull_request.base.sha": BASE,
            "github.event.pull_request.head.sha": HEAD,
            "github.sha": MERGE,
            "github.run_id": 42,
        }

        def key(identity):
            return fmt.format(*(identity[arg] for arg in arguments.split(", "))).casefold()

        for old, new in (("main", "develop"), ("develop", "main")):
            self.assertNotEqual(
                key(fields | {"github.base_ref": old}), key(fields | {"github.base_ref": new})
            )
        for field in (
            "github.event.pull_request.base.sha",
            "github.event.pull_request.head.sha",
            "github.sha",
            "github.event.pull_request.number",
        ):
            self.assertNotEqual(key(fields), key(fields | {field: "4" * 40}))
        self.assertEqual(key(fields), key(fields | {"github.run_id": 43}))
        self.assertNotEqual(key(fields), "ci-run-42-2")

    def test_event_and_dependency_review_wiring(self):
        triggers = self.workflow["on"]
        self.assertEqual(
            set(triggers["pull_request"]["types"]), {"opened", "reopened", "synchronize", "edited"}
        )
        self.assertEqual(set(triggers["pull_request"]["branches"]), {"main", "develop"})
        self.assertEqual(set(triggers["pull_request"]["types"]), ci.PR_ACTIONS)
        self.assertEqual(set(triggers["push"]["branches"]), ci.BRANCHES)
        self.assertEqual(set(triggers["pull_request"]["branches"]), ci.BRANCHES)
        self.assertEqual(triggers["schedule"], [{"cron": ci.WEEKLY}])
        for key in ("detect", "result"):
            self.assertEqual(self.jobs[key]["steps"][0]["with"]["fetch-depth"], "0")
        self.assertEqual(
            self.jobs["detect"]["outputs"]["identity"], "${{ steps.select.outputs.identity }}"
        )
        review = self.jobs["review"]
        self.assertEqual(review["if"], "github.event_name == 'pull_request'")
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        self.assertNotIn("permissions", review)
        self.assertEqual(
            review["steps"][-1],
            {
                "name": "Review dependencies",
                "uses": "actions/dependency-review-action@bbc44d14a204704ccc493733616cd1e93a0321ec",
            },
        )


class ExecutionEvidence(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "quality": sorted(ci.QUALITY),
            "tests": sorted(ci.SUITES),
            "languages": sorted(ci.LANGUAGES),
            "review": True,
        }
        self.pr = {
            "number": 4,
            "state": "open",
            "base": {"sha": BASE, "ref": "develop", "repo": {"full_name": REPO}},
            "head": {"sha": HEAD},
        }
        self.data = {"action": "opened", "number": 4, "pull_request": deepcopy(self.pr)}
        self.run = {
            "id": 52,
            "run_attempt": 1,
            "event": "pull_request",
            "head_sha": HEAD,
            "repository": {"full_name": REPO},
            "path": ".github/workflows/codeql.yml",
        }
        self.set_event("pull_request")
        self.git_fixtures = self.enterContext(ExitStack())
        self.git_fixtures.enter_context(patch.object(ci, "git", side_effect=self.git))
        self.diff = self.git_fixtures.enter_context(
            patch.object(ci, "changes", side_effect=self.diff_selection)
        )
        self.git_fixtures.enter_context(patch.object(ci, "has_other_tests", return_value=True))
        self.complete_attempt(1)
        self.mock_api = self.enterContext(patch.object(gate, "api", side_effect=self.api))

    def set_event(self, event):
        self.event = self.run["event"] = event
        self.sha, self.ref = HEAD, "refs/heads/develop"
        if event == "pull_request":
            self.sha, self.ref = MERGE, "refs/pull/4/merge"
            self.data = {"action": "opened", "number": 4, "pull_request": deepcopy(self.pr)}
        elif event == "push":
            self.data = {"before": BASE, "after": HEAD, "ref": self.ref}
        elif event == "merge_group":
            self.ref = "refs/heads/gh-readonly-queue/develop/fixture"
            self.data = {
                "action": "checks_requested",
                "merge_group": {"base_sha": BASE, "head_sha": HEAD, "head_ref": self.ref},
            }
        elif event == "workflow_dispatch":
            self.data = {"ref": "develop"}
        elif event == "schedule":
            self.data = {"schedule": ci.WEEKLY, "repository": {"default_branch": "develop"}}

    def git(self, *args):
        if args == ("rev-parse", "--verify", "HEAD^{commit}"):
            return self.sha.encode()
        if args == ("cat-file", "commit", MERGE):
            return f"tree {'0' * 40}\nparent {BASE}\nparent {HEAD}\n\nfixture".encode()
        if args in (("merge-base", BASE, HEAD), ("rev-parse", "--verify", BASE + "^{commit}")):
            return BASE.encode()
        self.fail(f"Unexpected git read: {args}")

    def diff_selection(self, base, head):
        return [
            ({key: set(self.plan[key]) for key in ("quality", "tests", "languages")}, "fixture")
        ]

    def complete_attempt(self, attempt):
        event = self.run["event"]
        self.run["run_attempt"] = attempt
        expected = gate.expected_jobs(self.plan, event)
        self.needs = {
            key: {"result": "success" if selected else "skipped"}
            for key, selected in expected.items()
        }
        _, identity, _ = ci.plan(self.event, self.data, self.sha, self.ref)
        self.needs["detect"]["outputs"] = {
            "plan": json.dumps(self.plan),
            "attempt": str(attempt),
            "identity": json.dumps(identity),
        }
        names = {}
        for key, (name, labels) in gate.VALIDATION_JOBS.items():
            if not expected[key] and " / " in name:
                name = key
            names[name] = (self.needs[key]["result"], labels)
        analyses = {f"Analyze ({lang})": lang for lang in self.plan["languages"]}
        names.update(dict.fromkeys(analyses, ("success", gate.ANALYSIS_STEPS)))
        if not analyses:
            names["CodeQL not selected"] = ("skipped", ())
        names["Repository checks"] = (None, ())
        self.jobs = []
        self.receipts = {}
        for ident, (name, (conclusion, labels)) in enumerate(names.items(), start=100 * attempt):
            check_id = str(500 + ident)
            steps = []
            if conclusion == "success":
                steps = [
                    {"name": label, "status": "completed", "conclusion": "success"}
                    for label in ("Check out repository", *labels)
                ]
                steps.append(
                    {"name": "Optional cleanup", "status": "completed", "conclusion": "skipped"}
                )
            if name in analyses:
                self.receipts[analyses[name]] = f"{attempt}:{check_id}"
            self.jobs.append(
                {
                    "id": ident,
                    "run_id": 52,
                    "run_attempt": attempt,
                    "head_sha": self.run["head_sha"],
                    "check_run_url": f"https://api.github.com/repos/{REPO}/check-runs/{check_id}",
                    "name": name,
                    "status": "completed" if conclusion else "in_progress",
                    "conclusion": conclusion,
                    "steps": steps,
                }
            )
            if name == "Repository checks":
                self.result_check_id = check_id
        self.needs["analyze"]["outputs"] = self.receipts

    def job(self, name):
        return next(job for job in self.jobs if job["name"] == name)

    def api(self, path):
        root = f"repos/{REPO}/actions/runs/52"
        if path == root:
            return self.run
        if path == f"repos/{REPO}/pulls/4":
            return self.pr
        attempt = self.run["run_attempt"]
        self.assertEqual(path, f"{root}/attempts/{attempt}/jobs?per_page=100")
        return {"total_count": len(self.jobs), "jobs": self.jobs}

    def verify(self):
        event = self.event
        gate.verify(
            self.needs,
            event,
            self.data,
            REPO,
            52,
            self.run["run_attempt"],
            self.sha,
            self.ref,
            self.result_check_id,
        )

    def test_successful_initial_and_complete_rerun(self):
        for attempt in (1, 2):
            self.complete_attempt(attempt)
            self.verify()
            self.assertEqual(self.needs["test_rebalance"]["result"], "skipped")

    def test_selected_success_and_intentional_skip(self):
        for key in self.needs:
            with (
                self.subTest(key=key),
                patch.dict(self.needs[key], result="failure"),
                self.assertRaises(gate.EvidenceError),
            ):
                self.verify()
        del self.needs["lint_c"]
        with self.assertRaises(gate.EvidenceError):
            self.verify()

    def test_api_must_confirm_each_selected_job_in_current_attempt(self):
        self.complete_attempt(2)
        for job in self.jobs:
            with self.subTest(job=job["name"]):
                for change in (
                    {"run_attempt": 1},
                    {"status": "queued"},
                    {"conclusion": "cancelled"},
                ):
                    with patch.dict(job, change), self.assertRaises(gate.EvidenceError):
                        self.verify()
                with (
                    patch.object(self, "jobs", [j for j in self.jobs if j is not job]),
                    self.assertRaises(gate.EvidenceError),
                ):
                    self.verify()
        with (
            patch.dict(self.needs["detect"]["outputs"], attempt="1"),
            self.assertRaisesRegex(gate.EvidenceError, "Planner"),
        ):
            self.verify()

    def test_successful_parent_cannot_hide_an_unsuccessful_leg(self):
        job = self.job("Analyze (python)")
        for outcome in ("cancelled", "skipped", "failure", "timed_out", None):
            with patch.dict(job, conclusion=outcome), self.assertRaises(gate.EvidenceError):
                self.verify()
        for step in job["steps"]:
            for change in ({"conclusion": "cancelled"}, {"status": "in_progress"}):
                with patch.dict(step, change), self.assertRaises(gate.EvidenceError):
                    self.verify()
        for steps in ([], job["steps"] * 2):
            with patch.dict(job, steps=steps), self.assertRaises(gate.EvidenceError):
                self.verify()

    def test_each_mandatory_step_must_succeed_exactly_once(self):
        # The two narrow runbook suites are normally subsumed by the full DIP suite.
        for attempt in (1, 2):
            for suites in (ci.SUITES, ci.RUNBOOK_SUITES):
                self.plan["tests"] = sorted(suites)
                self.complete_attempt(attempt)
                self.verify()
                for job in self.jobs:
                    if job["conclusion"] != "success":
                        continue
                    steps = job["steps"]
                    for step in steps:
                        if step["name"] in {"Check out repository", "Optional cleanup"}:
                            continue
                        others = [s for s in steps if s is not step]
                        cases = {
                            "missing": others,
                            "duplicate": steps + [step.copy()],
                            "skipped": others + [step | {"conclusion": "skipped"}],
                            "cancelled": others + [step | {"conclusion": "cancelled"}],
                            "failed": others + [step | {"conclusion": "failure"}],
                            "incomplete": others
                            + [step | {"status": "in_progress", "conclusion": None}],
                        }
                        for fault, invalid in cases.items():
                            with (
                                self.subTest(
                                    attempt=attempt, job=job["name"], step=step["name"], fault=fault
                                ),
                                patch.dict(job, steps=invalid),
                                self.assertRaises(gate.EvidenceError),
                            ):
                                self.verify()

    def test_run_identity_and_current_pr(self):
        for change in ({"path": "other.yml"}, {"id": 53}, {"event": "push"}, {"head_sha": BASE}):
            with patch.dict(self.run, change), self.assertRaises(gate.EvidenceError):
                self.verify()
        for change in ({"run_id": 51}, {"head_sha": BASE}, {"check_run_url": "/other/123"}):
            with (
                patch.dict(self.job("Select checks"), change),
                self.assertRaises(gate.EvidenceError),
            ):
                self.verify()
        with (
            patch.object(self, "result_check_id", "1"),
            self.assertRaisesRegex(gate.EvidenceError, "aggregate"),
        ):
            self.verify()
        for field, value in (("ref", "main"), ("sha", "4" * 40)):
            with patch.dict(self.pr["base"], {field: value}), self.assertRaises(gate.EvidenceError):
                self.verify()
        with patch.dict(self.pr["head"], sha=BASE), self.assertRaises(gate.EvidenceError):
            self.verify()

    def test_distinct_jobs_share_python_check_run(self):
        old, receipt = self.job("Analyze (python)"), self.receipts["python"]
        self.complete_attempt(2)
        new = self.job("Analyze (python)")
        self.assertNotEqual(old["id"], new["id"])
        new["check_run_url"] = old["check_run_url"]
        self.receipts["python"] = receipt
        with self.assertRaisesRegex(gate.EvidenceError, "current-attempt receipt"):
            self.verify()
        self.jobs.append(old)
        with self.assertRaises(gate.EvidenceError):
            self.verify()

    def test_malformed_superseding_analysis(self):
        old, receipt = self.job("Analyze (python)"), self.receipts["python"]
        self.complete_attempt(2)
        new = self.job("Analyze (python)")
        self.receipts["python"] = receipt
        new.update(name="Analyze (python", conclusion="cancelled")
        with self.assertRaisesRegex(gate.EvidenceError, "job name"):
            self.verify()
        self.jobs.append(old)
        with self.assertRaises(gate.EvidenceError):
            self.verify()

    def test_closed_inventory_and_unique_identities(self):
        other = self.job("Analyze (actions)")
        python = self.job("Analyze (python)")
        for change in (
            {"id": other["id"]},
            {"check_run_url": other["check_run_url"]},
            {"name": other["name"]},
            {"name": "Other job"},
            {"name": "Analyze (unknown)"},
            {"name": SKIPPED_ANALYSIS_EXPRESSION},
        ):
            with patch.dict(python, change), self.assertRaises(gate.EvidenceError):
                self.verify()
        for bad in ("", self.receipts["actions"], "1:123"):
            with patch.dict(self.receipts, python=bad), self.assertRaises(gate.EvidenceError):
                self.verify()
        for key in ("lint_python / check", "test_dip / test"):
            with (
                patch.dict(self.job(key), name=key.split(" / ")[0]),
                self.assertRaises(gate.EvidenceError),
            ):
                self.verify()
        with (
            patch.dict(self.job("hygiene")["steps"][0], conclusion="failure"),
            self.assertRaises(gate.EvidenceError),
        ):
            self.verify()
        with (
            patch.dict(self.job("hygiene"), steps=python["steps"]),
            self.assertRaises(gate.EvidenceError),
        ):
            self.verify()

    def test_partial_rerun_instructs_rerun_all_jobs(self):
        self.complete_attempt(2)
        self.jobs.remove(self.job("classifier / check"))
        with tempfile.TemporaryDirectory() as tmp:
            event, summary = Path(tmp) / "event", Path(tmp) / "summary"
            event.write_text(json.dumps(self.data))
            env = dict(
                NEEDS=json.dumps(self.needs),
                GITHUB_EVENT_NAME="pull_request",
                GITHUB_EVENT_PATH=str(event),
                GITHUB_REPOSITORY=REPO,
                GITHUB_RUN_ID="52",
                GITHUB_RUN_ATTEMPT="2",
                GITHUB_SHA=MERGE,
                GITHUB_REF=self.ref,
                RESULT_CHECK_ID=self.result_check_id,
                GITHUB_STEP_SUMMARY=str(summary),
            )
            with patch.dict(gate.os.environ, env), redirect_stderr(io.StringIO()):
                self.assertEqual(gate.main(), 1)
            self.assertIn('"Re-run all jobs"', summary.read_text())

    def test_incomplete_listing_and_api_failures(self):
        for listing in ({"jobs": self.jobs, "total_count": 101}, {"jobs": [], "total_count": 0}):
            with (
                patch.object(gate, "api", side_effect=[self.run, listing]),
                self.assertRaises(gate.EvidenceError),
            ):
                self.verify()
        with (
            patch.object(gate, "api", side_effect=subprocess.CalledProcessError(1, "gh")),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            self.verify()

    def test_weekly_gate_accepts_full_analysis_without_pc_jobs(self):
        self.set_event("schedule")
        self.plan, _, _ = ci.plan(self.event, self.data, self.sha, self.ref)
        self.complete_attempt(1)
        self.verify()
        self.assertEqual(self.needs["hygiene"]["result"], "skipped")

    def test_documentation_only_initial_and_complete_rerun(self):
        self.data["pull_request"]["base"]["ref"] = self.pr["base"]["ref"] = "main"
        for event in ("push", "pull_request"):
            self.set_event(event)
            self.plan = dict(
                quality=["markdown"], tests=[], languages=[], review=event == "pull_request"
            )
            for attempt in (1, 2):
                self.complete_attempt(attempt)
                self.assertEqual(self.receipts, {})
                self.verify()
                if event == "pull_request":
                    self.mock_api.assert_called_with(f"repos/{REPO}/pulls/4")
                    with (
                        patch.dict(self.needs["review"], result="skipped"),
                        self.assertRaises(gate.EvidenceError),
                    ):
                        self.verify()
                skipped = self.job("CodeQL not selected")
                with patch.dict(skipped, name="analyze"):
                    self.verify()
                for change in (
                    {"name": "Analyze (python)"},
                    {"conclusion": "success"},
                    {"steps": [{"name": "Run tool"}]},
                ):
                    with patch.dict(skipped, change), self.assertRaises(gate.EvidenceError):
                        self.verify()

    def test_skipped_matrix_expression_on_documentation_push(self):
        self.set_event("push")
        self.diff.side_effect = None
        self.diff.return_value = [ci.classify("research/ios57-v5918-kernel-diagnostics.md")]
        self.plan, _, _ = ci.plan(self.event, self.data, self.sha, self.ref)
        self.assertEqual(self.plan["languages"], [])
        self.complete_attempt(1)
        skipped = self.job("CodeQL not selected")
        skipped["name"] = SKIPPED_ANALYSIS_EXPRESSION
        self.verify()

        for change, error in (
            ({"name": "${{ " + SKIPPED_ANALYSIS_EXPRESSION + " }}"}, "job name"),
            ({"status": "in_progress"}, "Unexpected job result"),
            ({"conclusion": "success"}, "Unexpected job result"),
            ({"steps": [{"name": "Run tool"}]}, "Skipped job contains execution steps"),
        ):
            with self.subTest(change=change), patch.dict(skipped, change):
                with self.assertRaisesRegex(gate.EvidenceError, error):
                    self.verify()
        # Replace another skipped job to keep the inventory count and identities valid.
        for duplicate in ("analyze", "CodeQL not selected"):
            with patch.dict(self.job("review"), name=duplicate):
                with self.assertRaisesRegex(gate.EvidenceError, "duplicate workflow job name"):
                    self.verify()
        with patch.dict(self.receipts, python="1:123"):
            with self.assertRaisesRegex(gate.EvidenceError, "unexpected CodeQL receipt"):
                self.verify()

    def test_each_mandatory_event_selection_is_enforced_independently(self):
        self.diff.side_effect = None
        # A documentation change selects only Markdown through the path classifier.
        self.diff.return_value = [
            ({"quality": {"markdown"}, "tests": set(), "languages": set()}, "document")
        ]
        for event, branch, fallback in (
            ("workflow_dispatch", "develop", False),
            ("schedule", "develop", False),
            ("pull_request", "main", False),
            ("pull_request", "develop", False),
            ("push", "develop", True),
            ("merge_group", "develop", True),
            ("pull_request", "main", True),
        ):
            self.pr["base"]["ref"] = branch
            self.set_event(event)
            self.diff.side_effect = subprocess.CalledProcessError(1, "git") if fallback else None
            baseline, _, _ = ci.plan(event, self.data, self.sha, self.ref)
            if event == "workflow_dispatch" or fallback:
                for key, values in ci.full().items():
                    self.assertEqual(set(baseline[key]), values)
            elif event == "schedule":
                self.assertEqual(
                    baseline,
                    dict(quality=[], tests=[], languages=sorted(ci.LANGUAGES), review=False),
                )
            else:
                self.assertEqual(
                    set(baseline["languages"]), ci.LANGUAGES if branch == "develop" else set()
                )
            self.plan = baseline
            self.complete_attempt(1)
            self.verify()
            for key in ("quality", "tests", "languages", "review"):
                for missing in [True] if key == "review" and baseline[key] else baseline[key] or []:
                    with self.subTest(event=event, fallback=fallback, key=key, missing=missing):
                        self.plan = deepcopy(baseline)
                        if key == "review":
                            self.plan[key] = False
                        else:
                            self.plan[key].remove(missing)
                        self.complete_attempt(1)  # All jobs agree with the reduced selection.
                        with self.assertRaises(ValueError):
                            self.verify()
        self.set_event("schedule")
        self.plan = dict(
            quality=["markdown"], tests=[], languages=sorted(ci.LANGUAGES), review=False
        )
        self.complete_attempt(1)
        with self.assertRaisesRegex(gate.EvidenceError, "required validation"):
            self.verify()

    def test_changed_workflow_source_cannot_report_docs_only_success(self):
        self.diff.side_effect = None
        self.diff.return_value = [ci.classify(".github/workflows/helper.py")]
        for event in ("push", "merge_group"):
            self.set_event(event)
            self.plan = dict(quality=["markdown"], tests=[], languages=[], review=False)
            self.complete_attempt(1)
            with (
                self.subTest(event=event),
                self.assertRaisesRegex(gate.EvidenceError, "required validation"),
            ):
                self.verify()

    def test_workflow_definition_cannot_pass_with_helper_routing(self):
        self.set_event("push")
        self.diff.side_effect = None
        for filename in (".yaml", ".yml", "experimental-pc-check.yaml", "pc-fixtures.yml"):
            with self.subTest(filename=filename):
                self.diff.return_value = [ci.classify(".github/workflows/" + filename)]
                self.plan = dict(
                    quality=["actions"],
                    tests=sorted(ci.SUITES),
                    languages=["actions"],
                    review=False,
                )
                self.complete_attempt(1)
                with self.assertRaisesRegex(gate.EvidenceError, "required validation"):
                    self.verify()

    def test_plan_identity_and_endpoints(self):
        for event in ("pull_request", "push", "merge_group", "workflow_dispatch", "schedule"):
            self.set_event(event)
            self.plan, _, _ = ci.plan(event, self.data, self.sha, self.ref)
            self.complete_attempt(1)
            outputs = self.needs["detect"]["outputs"]
            identity = json.loads(outputs["identity"])
            for key, value in (
                ("event", "other"),
                ("sha", BASE),
                ("ref", "refs/heads/other"),
                ("endpoints", {"base": HEAD, "head": BASE}),
                ("ranges", [[HEAD, BASE]]),
                ("strategy", "different-strategy"),
            ):
                with (
                    self.subTest(event=event, key=key),
                    patch.dict(outputs, identity=json.dumps(identity | {key: value})),
                    self.assertRaisesRegex(gate.EvidenceError, "comparison mismatch"),
                ):
                    self.verify()
            if event in {"push", "merge_group"}:
                payload, field = (
                    (self.data, "after")
                    if event == "push"
                    else (self.data["merge_group"], "head_sha")
                )
                with (
                    patch.dict(payload, {field: BASE}),
                    self.assertRaisesRegex(ValueError, "event head"),
                ):
                    self.verify()

    def test_fallback_rejects_changed_push_and_merge_group_bases(self):
        self.git_fixtures.close()
        base = "de093436f8e2970c6be0400e75e9c816a4267fe5"
        tested = "0a696e265a2de63f12d54835e8dab797ec9c9808"
        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            ci.git("clone", "--quiet", "--shared", "--no-checkout", str(ROOT), ".")
            ci.git("checkout", "--quiet", "--detach", tested)
            self.assertEqual(ci.git("diff", "--name-only", base, tested), b"")
            for event, replacement in (("push", "0" * 40), ("merge_group", "f" * 40)):
                with self.subTest(event=event):
                    self.set_event(event)
                    self.sha = self.run["head_sha"] = tested
                    if event == "push":
                        payload, key = self.data, "before"
                        payload["after"] = tested
                    else:
                        payload, key = self.data["merge_group"], "base_sha"
                        payload["head_sha"] = tested
                    payload[key] = base
                    self.plan, original, _ = ci.plan(event, self.data, tested, self.ref)
                    self.complete_attempt(1)
                    self.verify()
                    self.assertEqual(original["strategy"], "full-fallback")
                    self.assertEqual(original["endpoints"], {"base": base, "head": tested})

                    # Keep the original detector outputs and all successful execution evidence.
                    payload[key] = replacement
                    selected, revised, _ = ci.plan(event, self.data, tested, self.ref)
                    self.assertEqual(selected, self.plan)
                    self.assertEqual(revised["strategy"], original["strategy"])
                    self.assertEqual(revised["endpoints"], {"base": replacement, "head": tested})
                    with self.assertRaisesRegex(gate.EvidenceError, "comparison mismatch"):
                        self.verify()
                    self.complete_attempt(1)
                    self.verify()  # Matching fallback evidence succeeds without the old commit.

    def test_pr_fallback_without_merge_base_keeps_event_parents(self):
        def missing_history(*args):
            if args[0] == "merge-base":
                raise subprocess.CalledProcessError(1, args)
            return self.git(*args)

        # The detector found a merge base but could not read the diff. The aggregate
        # cannot resolve the merge base at all. Both still know the event's parents.
        self.diff.side_effect = subprocess.CalledProcessError(1, "git")
        self.plan, identity, _ = ci.plan(self.event, self.data, self.sha, self.ref)
        self.assertEqual(identity["endpoints"], {"base": BASE, "head": HEAD})
        self.assertEqual(identity["ranges"], [[BASE, MERGE]])
        self.assertEqual(identity["strategy"], "full-fallback")
        self.complete_attempt(1)
        with patch.object(ci, "git", side_effect=missing_history):
            self.verify()
            for side in ("base", "head"):
                with (
                    self.subTest(side=side),
                    patch.dict(self.data["pull_request"][side], sha="f" * 40),
                    self.assertRaisesRegex(ValueError, "different parents"),
                ):
                    self.verify()
            with (
                patch.dict(self.data["pull_request"]["base"], ref="main"),
                self.assertRaisesRegex(gate.EvidenceError, "comparison mismatch"),
            ):
                self.verify()

    def test_invalid_plan_or_protected_language_downgrade(self):
        for invalid in [
            {},
            self.plan | {"review": False},
            dict(quality=[], tests=[], languages=[], review=True),
            self.plan | {"languages": ["python"]},
            self.plan | {"quality": ["unknown"]},
        ]:
            with (
                patch.dict(self.needs["detect"]["outputs"], plan=json.dumps(invalid)),
                self.assertRaises(ValueError),
            ):
                self.verify()
