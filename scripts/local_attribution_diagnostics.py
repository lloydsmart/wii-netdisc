"""ADR 0012 local-only build and read-only collector replay. See the private runbook."""

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
import traceback

from . import local_attribution_scratch as scratch
from . import selector_footprint_attribution as collector
from .attribution_elf import require

repro = collector.repro
stock = repro.stock
selector = collector.selector
EVIDENCE = Path(collector.HISTORICAL_TOOLS).parents[1]
OUTPUT = Path("/diagnostics")
PLAN = Path("/contract/plan.json")
SNAPSHOT = Path("/contract/project.tar")
BASE = scratch.BASE
JOURNAL = "local-sizing.jsonl"


def readonly(path):
    return bool(os.statvfs(path).f_flag & os.ST_RDONLY)


def check_process():
    require(os.geteuid() != 0 and platform.system() == "Linux" and platform.machine() == "x86_64")
    require({p.name for p in Path("/sys/class/net").iterdir()} == {"lo"})
    status = Path("/proc/self/status").read_text().splitlines()
    require("NoNewPrivs:\t1" in status and "CapEff:\t0000000000000000" in status)


def isolated(replaying):
    check_process()
    for path in (EVIDENCE, OUTPUT):
        scratch.private_directory(path)
        require(not path.is_relative_to(stock.ROOT) and not stock.ROOT.is_relative_to(path))
    require(readonly(EVIDENCE) == replaying and readonly(OUTPUT) != replaying)
    require(all(readonly(p) for p in (stock.ROOT, PLAN, SNAPSHOT, EVIDENCE/"dip-sizing-inputs")))
    scratch.check_bind_mounts(EVIDENCE, OUTPUT, replaying)


def verify_snapshot(revision, digest):
    """Check the mounted export against the independently identified git archive."""
    require(re.fullmatch("[0-9a-f]{40}", revision) and stock.digest(SNAPSHOT) == digest)
    with tarfile.open(SNAPSHOT, "r:") as archive:
        require(archive.pax_headers.get("comment") == revision)
        seen = set()
        for member in archive:
            path = stock.ROOT/member.name
            require(path.is_relative_to(stock.ROOT) and path == path.resolve(strict=True))
            require(path not in seen)
            seen.add(path)
            if member.isdir():
                require(path.is_dir())
                continue
            require(member.isfile() and path.is_file())
            with archive.extractfile(member) as stream:
                require(stock.digest(path) == hashlib.file_digest(stream, "sha256").hexdigest())
        require(seen == set(stock.ROOT.rglob("*")))
    repro.reference()


def read_plan():
    data = PLAN.read_bytes()
    plan = json.loads(data)
    scratch.check_plan(plan, Path(os.environ["NETDISC_SCRATCH"]), EVIDENCE, OUTPUT, repro.MEASURED)
    return plan, hashlib.sha256(data).hexdigest()


@contextmanager
def evidence_lock(operation):
    # A read-only bind mount still observes an active writer on the same directory inode.
    fd = os.open(EVIDENCE, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, operation | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def save_new(path, data):
    with path.open("x") as stream:
        json.dump(data, stream)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


@contextmanager
def private_log(path):
    # Redirect OS descriptors too. Git and inspection tools can write directly to stderr.
    with path.open("x") as log:
        sys.stdout.flush()
        sys.stderr.flush()
        saved = [os.dup(fd) for fd in (1, 2)]
        try:
            for fd in (1, 2):
                os.dup2(log.fileno(), fd)
            yield log
        finally:
            sys.stdout.flush()
            sys.stderr.flush()
            for fd, original in enumerate(saved, 1):
                os.dup2(original, fd)
                os.close(original)


def verify_preparation(plan):
    inputs = EVIDENCE/"dip-sizing-inputs"
    for name in ("provision.log", "retrieve.log", "packages.txt", "kernel.txt", "uname.txt", "os-release.txt", "image.id"):
        path = inputs/name
        repro.regular_file(path, set())
        if name == "kernel.txt":
            matches = path.read_bytes() == (plan["kernel"] + "\n").encode()
        else:
            matches = stock.digest(path) == plan["packages" if name == "packages.txt" else name]
        if not matches:
            raise ValueError(f"retained preparation record differs from plan: {name}")
        if name == "image.id":
            require(path.read_text().strip() == plan["image"])
        if name in ("provision.log", "retrieve.log"):
            with path.open("rb") as log:
                success = b"local exit 0\n"
                log.seek(-len(success), os.SEEK_END)
                require(log.read() == success)


def build(approval):
    plan, digest = read_plan()
    revision = plan["tooling"]
    require(approval == f"approve-one-local-pair/{revision}/{digest}")
    verify_snapshot(revision, plan["snapshot"])
    inputs = EVIDENCE/"dip-sizing-inputs"
    packages = subprocess.check_output(["dpkg-query", "-W"])
    require(hashlib.sha256(packages).hexdigest() == plan["packages"] and platform.release() == plan["kernel"])
    verify_preparation(plan)
    header = ["local-build", revision, digest]
    # O_EXCL is the interprocess gate. Persist the name as well as the contents before either recipe.
    save_new(EVIDENCE/"consumed.json", header)
    work = EVIDENCE/"dip-sizing"
    work.mkdir(mode=0o700)
    path = EVIDENCE/JOURNAL
    save_new(path, header)
    with private_log(EVIDENCE/"driver.log") as log:
        try:
            # Preserve the measured file creation modes inside the owner-only work directory.
            previous = os.umask(0o022)
            try:
                code = repro.paired.prepare_and_measure(
                    work, inputs/"d2x", inputs/"r32.tar.gz", None, selector.journal_at(path),
                    stop_at_selector_link=True)
            finally:
                os.umask(previous)
        except (Exception, KeyboardInterrupt):
            traceback.print_exc(file=log)
            raise
        save_new(EVIDENCE/"completion.json", {"exit": code, "journal": stock.digest(path)})
    return code


def measurement_rows(header):
    path = EVIDENCE/JOURNAL
    rows = collector.read_journal(path)
    require(rows and rows[0] == header)
    rows = rows[1:]
    for row in rows:
        require(row[0] not in ("workflow", "runner") and row[:2] not in (["revision", "checkout"], ["stage", "approval"]))
        selector.direct.validate(row, selector.SCHEMA, selector.INPUTS)
    selector.adapter.validate_journal(rows, selector, local=True)
    completion = EVIDENCE/"completion.json"
    if completion.exists():
        result = json.loads(completion.read_bytes())
        require(result["journal"] == stock.digest(path) and rows and rows[-1][0] == "outcome")
        require(type(result["exit"]) is int and result["exit"] == int(rows[-1][1] != "linked-review-required"))
    return rows


def replay(revision, snapshot):
    plan, digest = read_plan()
    directory = Path(tempfile.mkdtemp(prefix="replay-", dir=OUTPUT))
    with private_log(directory/"diagnosis.log") as log:
        try:
            verify_snapshot(revision, snapshot)
            header = ["local-build", plan["tooling"], digest]
            require(json.loads((EVIDENCE/"consumed.json").read_bytes()) == header)
            run = ["local-replay", repro.MEASURED, plan["tooling"], digest, revision, snapshot]
            save_new(directory/"provenance.json", {
                "replay": run, "build_completion_recorded": (EVIDENCE/"completion.json").is_file(),
                "kernel": platform.release(), "uid": os.getuid(), "gid": os.getgid(),
            })
            verify_preparation(plan)
            rows = measurement_rows(header)
            result = collector.compare(EVIDENCE, rows, run, local=True)
            save_new(directory/"comparison.json", result)
        except (Exception, KeyboardInterrupt):
            traceback.print_exc(file=log)
            return 1
    return 0


def main(args):
    try:
        os.umask(0o077)
        if len(args) == 2 and args[0] == "build":
            isolated(False)
            with evidence_lock(fcntl.LOCK_EX):
                return build(args[1])
        if len(args) == 3 and args[0] == "replay":
            isolated(True)
            with evidence_lock(fcntl.LOCK_SH):
                return replay(*args[1:])
    except KeyboardInterrupt:
        return 130
    except Exception:
        pass
    print("Local diagnostic request could not proceed.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
