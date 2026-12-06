"""Select PC validation from a GitHub event. Outputs contain only fixed labels and SHAs."""

import json
import os
from pathlib import Path, PurePosixPath
import re
import signal
import subprocess

QUALITY = {"python", "c", "shell", "yaml", "actions", "markdown"}
SUITES = {"tcp", "fixture", "dip", "other"}
LANGUAGES = {"python", "c-cpp", "actions"}
CPP = {".c", ".cc", ".cpp", ".cxx", ".h", ".hpp", ".hh", ".hxx"}
SHELL = {".sh", ".bash", ".bats", ".ksh", ".dash"}
RUNBOOKS = {
    "research/private-attribution-diagnostics.md": "local-attribution",
    "research/dip-rebalance-sizing.md": "rebalance",
}
RUNBOOK_SUITES = set(RUNBOOKS.values())
MEASUREMENT_WORKFLOWS = {
    ".github/workflows/stock-dip.yml",
    ".github/workflows/experimental-dip.yml",
    ".github/workflows/experimental-adapter.yml",
    ".github/workflows/experimental-selector.yml",
    ".github/workflows/selector-footprint-attribution.yml",
}
SHA = re.compile(r"[0-9a-f]{40}")
SHELL_HEADER = re.compile(rb"^#![^\n]*[/ \t](bash|dash|sh|ksh)(?:\s|$)")


def shell_dialect(name, prefix):
    header = SHELL_HEADER.match(prefix)
    if header:
        return header[1].decode()
    suffix = PurePosixPath(name).suffix.lower()
    if not suffix or suffix in SHELL:
        directive = re.search(rb"(?m)^#\s*shellcheck shell=(bash|dash|sh|ksh)\b", prefix)
        if directive:
            return directive[1].decode()
    if suffix in SHELL:
        return {".bash": "bash", ".bats": "bash", ".ksh": "ksh"}.get(suffix, "sh")
    return None


def empty():
    return {"quality": set(), "tests": set(), "languages": set()}


def full():
    return dict(quality=set(QUALITY), tests=set(SUITES), languages=set(LANGUAGES))


def classify(name, shell=False):
    path = PurePosixPath(name)
    ext = path.suffix.lower()
    quality, tests, languages = set(), set(), set()
    reason = "file type"
    if (path.parent == PurePosixPath("tests") and path.match("test_ci*.py")) or name in {
        "scripts/ci_changes.py",
        "scripts/ci_lint.py",
        "GNUmakefile",
        "makefile",
        "Makefile",
        "scripts/ci_result.py",
        ".github/ci/requirements-workflows.txt",
        ".editorconfig",
        ".gitignore",
        ".gitattributes",
        ".github/ci/requirements.txt",
    }:
        return full(), "shared CI or tool inputs"
    documentation = ext == ".md"
    workflow = name.startswith(".github/workflows/")
    action = path.name in {"action.yml", "action.yaml"}
    if (
        workflow
        and path.name.lower().endswith((".yml", ".yaml"))
        and name not in MEASUREMENT_WORKFLOWS
    ):
        return full(), "shared CI workflow"
    if name.startswith(".github/actions/") and not (action or documentation):
        return full(), "local action implementation"

    if documentation or path.name.startswith(".markdownlint"):
        quality.add("markdown")
    if name in RUNBOOKS:
        tests.add(RUNBOOKS[name])
        reason = "runbook commands exercised by the selected suite"
    if name.startswith(".github/codeql/") and not documentation:
        quality.add("yaml")
        languages.update(LANGUAGES)
        reason = "shared analysis configuration"
    if (workflow and not documentation) or action:
        quality.add("actions")
        languages.add("actions")
        if name in MEASUREMENT_WORKFLOWS:
            tests.add("dip")
            reason = "DIP tests inspect measurement workflows"
        else:
            tests.update(SUITES)
            reason = "workflow consumer validation"

    if path.name in {"ruff.toml", ".ruff.toml"}:
        quality.add("python")
    if path.name == ".clang-format":
        quality.add("c")
    if path.name.startswith((".shellcheckrc", ".shfmt")):
        quality.add("shell")
    if path.name.startswith(("actionlint.", ".actionlint.")):
        quality.add("actions")
    if path.name == ".yamllint" or (ext in {".yaml", ".yml"} and (not workflow or action)):
        quality.add("yaml")

    if (
        path.name.startswith(("requirements", "constraints")) and ext in {".txt", ".in"}
    ) or path.name in {
        "pyproject.toml",
        "Pipfile",
        "Pipfile.lock",
        "uv.lock",
        "poetry.lock",
        "setup.cfg",
        "setup.py",
    }:
        quality.add("python")
        tests.update(SUITES)
        languages.add("python")
        reason = "shared Python environment"
    if ext in {".py", ".pyi"}:
        quality.add("python")
        languages.add("python")
        component_tests = set()
        if name.startswith("research/tcp_peer/") or path.name == "test_tcp_peer.py":
            component_tests.add("tcp")
        if name.startswith("research/fixture_sim/") or path.name == "test_fixture_sim.py":
            component_tests.add("fixture")
        if name == "scripts/check-repository.py":
            reason = "repository hygiene runs on every change"
        elif name.startswith("scripts/") or path.match("tests/test_*dip.py"):
            component_tests.add("dip")
        elif not component_tests:
            component_tests.update(SUITES)
            reason = "unmapped Python component"
        tests.update(component_tests)

    if (
        ext in CPP | {".s", ".asm", ".ld", ".lds", ".mk", ".patch", ".cmake"}
        or path.name in {"CMakeLists.txt", "GNUmakefile", "Makefile", "makefile"}
        or ("toolchain" in name.lower() and not documentation)
        or path.match("tests/test_ehci*_dip.py")
        or name
        in {
            "research/selector-footprint-inventory.json",
            "scripts/rebalance_local.sh",
            "scripts/stock_dip_build.py",
            "scripts/experimental_dip_build.py",
            "scripts/experimental_dip_evidence.py",
            "scripts/attribution_reproduction.py",
            "scripts/local_attribution_diagnostics.py",
            "scripts/selector_footprint_attribution.py",
            "scripts/rebalance_local.py",
            "scripts/experimental_adapter.py",
            "scripts/experimental_selector.py",
            "scripts/rebalance_pair.py",
            "scripts/ehci_controller.py",
            "scripts/ehci_experiment.py",
            "scripts/ehci_footprint.py",
            "scripts/ehci_native.py",
            "scripts/ehci_poll_check.py",
            "tests/test_native_dip.py",
            "tests/test_selector_dip.py",
            "tests/test_adapter_dip.py",
        }
    ):
        quality.add("c")
        tests.add("dip")
        languages.add("c-cpp")
        reason = "native fixture and build inputs"
    if shell or ext in SHELL:
        quality.add("shell")
        tests.add("dip")
    if not quality:
        return full(), "unmapped path"
    return dict(quality=quality, tests=tests, languages=languages), reason


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], stderr=subprocess.PIPE)


BRANCHES = {"main", "develop"}
PR_ACTIONS = {"opened", "reopened", "synchronize", "edited"}
WEEKLY = "23 4 * * 3"


def commit_sha(value, allow_zero=False):
    if not isinstance(value, str) or not SHA.fullmatch(value) or not (allow_zero or int(value, 16)):
        raise ValueError("invalid event commit SHA")
    return value


def event_range(event, data, tested_sha, tested_ref):
    """Establish identity before considering any recoverable comparison failure."""
    commit_sha(tested_sha)
    if git("rev-parse", "--verify", "HEAD^{commit}").decode().strip() != tested_sha:
        raise ValueError("checkout differs from tested SHA")
    if not isinstance(data, dict) or not isinstance(tested_ref, str) or not tested_ref:
        raise ValueError("invalid event context")
    if event == "workflow_dispatch":
        match = re.fullmatch(r"refs/(?:heads|tags)/(.+)", tested_ref)
        if not match or data["ref"] not in (tested_ref, match[1]):
            raise ValueError("dispatch ref differs from tested ref")
        return None
    if event == "schedule":
        if (
            data["schedule"] != WEEKLY
            or tested_ref != "refs/heads/" + data["repository"]["default_branch"]
        ):
            raise ValueError("unexpected schedule or default branch")
        return None
    if event == "pull_request":
        pr = data["pull_request"]
        base, head = commit_sha(pr["base"]["sha"]), commit_sha(pr["head"]["sha"])
        if (
            data["action"] not in PR_ACTIONS
            or pr["base"]["ref"] not in BRANCHES
            or ("number" in pr and pr["number"] != data["number"])
            or type(data["number"]) is not int
            or data["number"] <= 0
            or tested_ref != f"refs/pull/{data['number']}/merge"
        ):
            raise ValueError("unexpected pull request identity")
        # Read the commit's recorded parents even at a shallow history boundary.
        header = git("cat-file", "commit", tested_sha).split(b"\n\n", 1)[0]
        parents = [line[7:].decode() for line in header.splitlines() if line.startswith(b"parent ")]
        if parents != [base, head]:
            raise ValueError("tested merge has different parents")
        return base, head
    if event == "push":
        if (
            data["ref"] != tested_ref
            or tested_ref not in {f"refs/heads/{branch}" for branch in BRANCHES}
            or data.get("deleted", False)
        ):
            raise ValueError("unexpected push ref")
        if data.get("head_commit") is not None and data["head_commit"]["id"] != tested_sha:
            raise ValueError("push head commit differs from tested SHA")
        base, head = commit_sha(data["before"], allow_zero=True), commit_sha(data["after"])
    elif event == "merge_group":
        group = data["merge_group"]
        if (
            data["action"] != "checks_requested"
            or group["head_ref"] != tested_ref
            or not tested_ref.startswith("refs/heads/")
        ):
            raise ValueError("unexpected merge group identity")
        base, head = commit_sha(group["base_sha"]), commit_sha(group["head_sha"])
    else:
        raise ValueError("unsupported workflow event")
    if head != tested_sha:
        raise ValueError("event head differs from tested SHA")
    return base, tested_sha


def blob_prefix(oid):
    # A large document needs only its first bytes for dialect detection.
    with subprocess.Popen(
        ["git", "--no-replace-objects", "cat-file", "blob", oid],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as reader:
        with reader.stdout:
            prefix = reader.stdout.read(4096)
        status = reader.wait()
        if status and not (len(prefix) == 4096 and status == -signal.SIGPIPE):
            raise subprocess.CalledProcessError(status, reader.args)
        return prefix


def changes(base, head):
    raw = git(
        "diff", "--raw", "--no-renames", "--no-ext-diff", "--abbrev=40", "-z", base, head, "--"
    )
    records = raw.split(b"\0")
    if records.pop() or len(records) % 2:
        raise ValueError("invalid diff")
    for metadata, filename in zip(records[::2], records[1::2], strict=True):
        name = os.fsdecode(filename)
        old_mode, new_mode, old, new, status = metadata.removeprefix(b":").split()
        if status not in {b"A", b"D", b"M"} or any(
            mode not in {b"000000", b"100644", b"100755"} for mode in (old_mode, new_mode)
        ):
            yield full(), "unmapped Git entry"
            continue
        for oid in {old, new} - {b"0" * 40}:
            yield classify(name, bool(shell_dialect(name, blob_prefix(oid))))


def has_other_tests(tested_sha):
    names = git("ls-tree", "-rz", "--name-only", tested_sha, "--", "tests").split(b"\0")
    for name in names:
        path = PurePosixPath(os.fsdecode(name))
        if (
            path.parent == PurePosixPath("tests")
            and path.match("test_*.py")
            and not path.match("test_ci*.py")
            and not path.match("test_*dip.py")
            and path.name not in {"test_tcp_peer.py", "test_fixture_sim.py"}
        ):
            return True
    return False


def plan(event, data, tested_sha, tested_ref):
    endpoints = event_range(event, data, tested_sha, tested_ref)
    reasons = set()
    ranges = []
    if event == "workflow_dispatch":
        strategy = "manual-full"
        selected = full()
        reasons.add("manual full validation")
    elif event == "schedule":
        strategy = "scheduled-analysis"
        selected = empty()
        selected["languages"].update(LANGUAGES)
        reasons.add("weekly full analysis")
    else:
        base, head = endpoints
        ranges = [[base, tested_sha]]
        strategy = "full-fallback"
        try:
            diff_ranges = ranges
            if event == "pull_request":
                ancestor = git("merge-base", base, head).decode().strip()
                diff_ranges = [[ancestor, head], *ranges]
            else:
                # A missing base falls back to full only after validating the tested head.
                if (
                    base == "0" * 40
                    or git("rev-parse", "--verify", f"{base}^{{commit}}").decode().strip() != base
                ):
                    raise ValueError("invalid comparison base")
            selected = empty()
            for start, end in diff_ranges:
                for part, why in changes(start, end):
                    reasons.add(why)
                    for key in selected:
                        selected[key].update(part[key])
            if reasons:
                ranges = diff_ranges
                strategy = "changed-files"
            else:
                selected = full()
                reasons.add("empty comparison")
        except (ValueError, subprocess.CalledProcessError):
            selected = full()
            reasons.add("missing or invalid comparison")
    if event == "pull_request" and data["pull_request"]["base"]["ref"] == "develop":
        selected["languages"] = set(LANGUAGES)
        reasons.add("develop CodeQL merge protection")
    if "dip" in selected["tests"]:
        selected["tests"].difference_update(RUNBOOK_SUITES)
    if "other" in selected["tests"] and not has_other_tests(tested_sha):
        selected["tests"].remove("other")
    selected["review"] = event == "pull_request"
    identity = {
        "event": event,
        "sha": tested_sha,
        "ref": tested_ref,
        "endpoints": {"base": endpoints[0], "head": endpoints[1]} if endpoints else None,
        "ranges": ranges,
        "strategy": strategy,
    }
    if event == "pull_request":
        identity["base_ref"] = data["pull_request"]["base"]["ref"]
    return (
        {k: sorted(v) if isinstance(v, set) else v for k, v in selected.items()},
        identity,
        sorted(reasons),
    )


def validate(p):
    if (
        not isinstance(p, dict)
        or set(p) != {"quality", "tests", "languages", "review"}
        or type(p["review"]) is not bool
    ):
        raise ValueError("invalid plan fields")
    for key, allowed in (
        ("quality", QUALITY),
        ("tests", SUITES | RUNBOOK_SUITES),
        ("languages", LANGUAGES),
    ):
        values = p[key]
        if (
            not isinstance(values, list)
            or values != sorted(set(values))
            or not set(values) <= allowed
        ):
            raise ValueError("invalid plan selection")
    if not any(p[key] for key in ("quality", "tests", "languages")):
        raise ValueError("empty validation plan")


def main():
    event = os.environ["GITHUB_EVENT_NAME"]
    tested_sha, tested_ref = os.environ["GITHUB_SHA"], os.environ["GITHUB_REF"]
    p, identity, reasons = plan(
        event,
        json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text()),
        tested_sha,
        tested_ref,
    )
    validate(p)
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print("plan=" + json.dumps(p, separators=(",", ":")), file=output)
        print("identity=" + json.dumps(identity), file=output)
        print("attempt=" + os.environ["GITHUB_RUN_ATTEMPT"], file=output)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(f"**{event}** · {identity['strategy']}\n", file=summary)
        if identity["endpoints"]:
            print(
                "- Event endpoints: `{base}..{head}`".format(**identity["endpoints"]), file=summary
            )
            for start, end in identity["ranges"]:
                print(f"- Comparison range: `{start}..{end}`", file=summary)
        for key, value in p.items():
            label = (
                (", ".join(value) or "none")
                if isinstance(value, list)
                else ("yes" if value else "no")
            )
            print(f"- {key}: {label}", file=summary)
        print("\n" + ". ".join(reasons) + ".", file=summary)


if __name__ == "__main__":
    main()
