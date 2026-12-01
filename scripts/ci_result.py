"""Verify the closed job inventory for the executing CI attempt."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys

from . import ci_changes
from .ci_changes import QUALITY, RUNBOOK_SUITES, SHA, SUITES, validate


class EvidenceError(ValueError):
    """A diagnostic safe to publish in a workflow summary."""


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def api(path):
    result = subprocess.run(
        ["gh", "api", "--hostname", "github.com", path],
        check=True,
        capture_output=True,
        timeout=30,
    )
    return json.loads(result.stdout)


# GitHub reports an executed reusable job as "caller / called job".
# The wiring tests compare job names and required steps with the caller and called workflows.
VALIDATION_JOBS = {
    "detect": ("Select checks", ("Build validation plan",)),
    "hygiene": ("hygiene", ("Check repository hygiene",)),
    "classifier": ("classifier / check", ("Run CI target",)),
    "markdown": ("markdown", ("Lint Markdown",)),
    "actions": ("actions", ("Lint workflows",)),
    "lint_python": ("lint_python / check", ("Run CI target",)),
    "lint_c": ("lint_c / check", ("Run CI target",)),
    "lint_yaml": ("lint_yaml / check", ("Run CI target",)),
    "lint_shell": ("lint_shell", ("Lint shell scripts",)),
    "review": ("review", ("Review dependencies",)),
    **{
        f"test_{suite.replace('-', '_')}": (
            f"test_{suite.replace('-', '_')} / test",
            ("Retrieve the public native fixture input", "Run PC test suite")
            if suite == "dip"
            else ("Run PC test suite",),
        )
        for suite in SUITES | RUNBOOK_SUITES
    },
}
ANALYSIS_STEPS = ("Initialize CodeQL", "Analyze and upload results", "Record CodeQL upload receipt")
ANALYSIS_ACTIONS = ("github/codeql-action/init@", "github/codeql-action/analyze@")


def succeeded(record):
    return record["status"] == "completed" and record["conclusion"] == "success"


def verify_execution(listing, expected, languages, receipts, run, repo, result_check_id):
    attempt = run["run_attempt"]
    inventory = {
        name: ("success" if expected[key] else "skipped", steps)
        for key, (name, steps) in VALIDATION_JOBS.items()
    }
    # A skipped call or unexpanded matrix can appear under the caller's job ID.
    aliases = {
        key: name
        for key, (name, _) in VALIDATION_JOBS.items()
        if not expected[key] and " / " in name
    }
    analyses = {f"Analyze ({language})": language for language in languages}
    inventory.update(dict.fromkeys(analyses, ("success", ANALYSIS_STEPS)))
    if not languages:
        inventory["CodeQL not selected"] = ("skipped", ())
        aliases["analyze"] = "CodeQL not selected"
        # The jobs API can return the skipped matrix's literal name without the ${{ }}.
        aliases[
            "matrix.language && format('Analyze ({0})', matrix.language) || 'CodeQL not selected'"
        ] = "CodeQL not selected"
    inventory["Repository checks"] = (None, ())

    jobs = listing["jobs"]
    require(
        isinstance(jobs, list)
        and type(listing["total_count"]) is int
        and listing["total_count"] == len(jobs) == len(inventory),
        "Incomplete or unexpected current-attempt job inventory",
    )
    require(set(receipts) == set(languages), "Missing or unexpected CodeQL receipt")
    ids, urls = set(), set()
    check_url = re.compile(
        re.escape(f"https://api.github.com/repos/{repo}/check-runs/") + r"([1-9][0-9]*)"
    )
    for job in jobs:
        name = aliases.get(job["name"], job["name"])
        require(name in inventory, "Unexpected or duplicate workflow job name")
        conclusion, mandatory_steps = inventory.pop(name)
        ident, url = job["id"], job["check_run_url"]
        require(
            type(ident) is int
            and ident > 0
            and ident not in ids
            and type(job["run_attempt"]) is int
            and job["run_attempt"] == attempt
            and type(job["run_id"]) is int
            and job["run_id"] == run["id"]
            and job["head_sha"] == run["head_sha"],
            "Duplicate job or inconsistent current-attempt identity",
        )
        check = check_url.fullmatch(url)
        require(check and url not in urls, "Invalid or duplicate check-run identity")
        ids.add(ident)
        urls.add(url)

        status = "in_progress" if conclusion is None else "completed"
        require(
            job["status"] == status and job["conclusion"] == conclusion,
            f"Unexpected job result for {name}",
        )
        steps = job["steps"]
        require(isinstance(steps, list), "Invalid workflow job steps")
        if conclusion == "success":
            require(
                all(
                    step["status"] == "completed" and step["conclusion"] in {"success", "skipped"}
                    for step in steps
                ),
                f"Inconsistent completed steps for {name}",
            )
            for label in mandatory_steps:
                matches = [step for step in steps if step["name"] == label]
                require(
                    len(matches) == 1 and succeeded(matches[0]),
                    f"Missing, duplicate or unsuccessful step for {name}: {label}",
                )
        if name in analyses:
            language = analyses[name]
            require(
                receipts[language] == f"{attempt}:{check[1]}",
                f"Unverified current-attempt receipt for {language}",
            )
        else:
            labels = (step["name"].removeprefix("Post ") for step in steps)
            require(
                not any(
                    label in ANALYSIS_STEPS
                    or label.removeprefix("Run ").startswith(ANALYSIS_ACTIONS)
                    for label in labels
                ),
                "CodeQL steps in a non-analysis job",
            )
            if conclusion == "skipped":
                require(not steps, "Skipped job contains execution steps")
            if name == "Repository checks":
                require(check[1] == result_check_id, "Current aggregate check identity mismatch")


def expected_jobs(plan, event):
    return {
        "detect": True,
        "hygiene": event != "schedule",
        "classifier": event != "schedule",
        "review": event == "pull_request",
        "analyze": bool(plan["languages"]),
        **{
            name if name in {"actions", "markdown"} else f"lint_{name}": name in plan["quality"]
            for name in QUALITY
        },
        **{
            f"test_{suite.replace('-', '_')}": suite in plan["tests"]
            for suite in SUITES | RUNBOOK_SUITES
        },
    }


def verify(needs, event, data, repo, run_id, attempt, tested_sha, tested_ref, result_check_id):
    require(needs["detect"]["result"] == "success", "Change detection failed")
    outputs = needs["detect"]["outputs"]
    require(outputs["attempt"] == str(attempt), "Planner must execute in the current attempt")
    plan = json.loads(outputs["plan"])
    validate(plan)
    verified, identity, _ = ci_changes.plan(event, data, tested_sha, tested_ref)
    require(
        json.loads(outputs["identity"]) == identity,
        "Planner event, revision or comparison mismatch",
    )
    require(plan == verified, "Plan differs from required validation for the tested revision")

    expected = expected_jobs(plan, event)
    require(needs.keys() == expected.keys(), "Incomplete aggregate dependencies")
    for job, selected in expected.items():
        require(
            needs[job]["result"] == ("success" if selected else "skipped"),
            f"Unexpected conclusion for {job}",
        )

    require(
        re.fullmatch(r"[\w.-]+/[\w.-]+", repo)
        and run_id > 0
        and attempt > 0
        and SHA.fullmatch(tested_sha),
        "Invalid workflow identity",
    )
    receipts = {
        key: value for key, value in needs["analyze"].get("outputs", {}).items() if value != ""
    }
    run_path = f"repos/{repo}/actions/runs/{run_id}"
    run = api(run_path)
    head = data["pull_request"]["head"]["sha"] if event == "pull_request" else tested_sha
    require(
        type(run["id"]) is int
        and run["id"] == run_id
        and type(run["run_attempt"]) is int
        and run["run_attempt"] == attempt
        and run["event"] == event
        and run["path"] == ".github/workflows/codeql.yml"
        and run["repository"]["full_name"] == repo
        and run["head_sha"] in {head, tested_sha},
        "Workflow identity mismatch",
    )
    verify_execution(
        api(f"{run_path}/attempts/{attempt}/jobs?per_page=100"),
        expected,
        plan["languages"],
        receipts,
        run,
        repo,
        result_check_id,
    )

    if event == "pull_request":
        number = data["number"]
        require(type(number) is int and number > 0, "Invalid pull request number")
        live = api(f"repos/{repo}/pulls/{number}")
        pr = data["pull_request"]
        require(
            live["number"] == number
            and live["state"] == "open"
            and live["base"]["repo"]["full_name"] == repo
            and live["base"]["ref"] == pr["base"]["ref"]
            and live["base"]["sha"] == pr["base"]["sha"]
            and live["head"]["sha"] == pr["head"]["sha"],
            "Pull request target or revision has changed",
        )


def main():
    message = "Repository checks passed."
    try:
        verify(
            json.loads(os.environ["NEEDS"]),
            os.environ["GITHUB_EVENT_NAME"],
            json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text()),
            os.environ["GITHUB_REPOSITORY"],
            int(os.environ["GITHUB_RUN_ID"]),
            int(os.environ["GITHUB_RUN_ATTEMPT"]),
            os.environ["GITHUB_SHA"],
            os.environ["GITHUB_REF"],
            os.environ["RESULT_CHECK_ID"],
        )
    except (
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        ValueError,
        subprocess.SubprocessError,
    ) as error:
        # Only our own fixed diagnostics and allowlisted language/job labels enter the summary.
        message = "Repository checks failed. Missing, invalid or unsuccessful execution evidence."
        if isinstance(error, EvidenceError):
            message = f"Repository checks failed. {error}."
        if os.environ.get("GITHUB_RUN_ATTEMPT") != "1":
            message += ' Use GitHub’s "Re-run all jobs" option for a complete attempt.'
        print(message, file=sys.stderr)
        passed = False
    else:
        passed = True
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(message, file=summary)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
