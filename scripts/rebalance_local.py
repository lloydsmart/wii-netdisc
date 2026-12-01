"""Private ADR 0013 plan, single-use local measurement and digest-bound review."""

import hashlib
import fcntl
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import traceback
import tarfile

from . import local_attribution_diagnostics as local
from . import rebalance_pair as pair
from .attribution_elf import require

stock = pair.stock
IMAGE = "sha256:e9e16c61ea044ea620807493e57f40d165265fb16845747ba71a06bfaabf0167"
NAMESPACE = "approve-one-local-rebalance"
LABEL = "adr0013-rebalance"
PINS = dict(source_revision=stock.REV, source_tar=stock.SOURCE_HASH, distribution=stock.R32_HASH,
            patch=pair.selector.PINS["integration.patch"], fixture=pair.FIXTURE_HASH,
            inventory=pair.repro.MANIFEST_HASH, linker_pre=pair.PREIMAGE, linker_post=pair.POSTIMAGE,
            preimages=pair.selector.PREIMAGES, postimages=pair.selector.PATCHED)
PREP_RECORDS = ("provision.log", "retrieve.log", "uname.txt", "os-release.txt", "image.id",
                "docker-version.txt", "image-inspect.json", "tools.txt")
ROOT_NAME = "adr0013-pair-002"


def mounts_for(root):
    return {"project": [str(root/"project"), "/project", "ro"],
            "snapshot": [str(root/"project.tar"), str(local.SNAPSHOT), "ro"],
            "plan": [str(root/"plan.json"), str(local.PLAN), "ro"],
            "inputs": [str(root/"evidence/dip-sizing-inputs"), str(local.EVIDENCE/"dip-sizing-inputs"), "ro"],
            "evidence": [str(root/"evidence"), str(local.EVIDENCE), "build:rw,review:ro"],
            "notes": [str(root/"replays"), str(local.OUTPUT), "build:ro,review:rw"]}


def check_plan_fields(plan, root):
    require(root.name == ROOT_NAME and plan["experiment"] == LABEL and plan["pins"] == PINS)
    require(plan["mounts"] == mounts_for(root) and plan["image"] == IMAGE)
    require(plan["environment"] == {"HOME": "/tmp", "LC_ALL": "C", "TZ": "UTC", "PATH": "/usr/bin:/bin"})
    sessions = plan["sessions"]
    require(set(sessions) == {"implementation", "review"} and all(isinstance(v, str) and v.strip() for v in sessions.values()))
    require(sessions["implementation"] != sessions["review"])


def check_inputs(plan, inputs):
    require(stock.digest(stock.ROOT/"tests/native_selector/fixture.c") == pair.FIXTURE_HASH)
    for name in PREP_RECORDS:
        require(stock.digest(inputs/name) == plan[name])
    require(stock.digest(inputs/"r32.tar.gz") == stock.R32_HASH and stock.digest(inputs/"selected.tar") == stock.SOURCE_HASH)
    local.verify_preparation(plan, inputs)


def check_contract(plan, root):
    require(stock.ROOT == Path("/project"))
    check_plan_fields(plan, root)
    require(all(os.environ.get(k) == v for k,v in plan["environment"].items()))
    inputs = local.EVIDENCE/"dip-sizing-inputs"
    check_inputs(plan, inputs)
    require((inputs/"os-release.txt").read_bytes() == Path("/etc/os-release").read_bytes())
    require((inputs/"uname.txt").read_bytes() == subprocess.check_output(["uname", "-a"]))
    require((inputs/"tools.txt").read_bytes() == versions())


def versions():
    return b"".join(subprocess.check_output([name, "--version"]) for name in ("git", "g++", "make", "python3", "ldd"))


def freeze(root, revision, implementation, reviewer):
    """Run on the host from the reviewed export. Container mount targets are fixed."""
    require(root == Path.home()/".local/state/wii-netdisc"/ROOT_NAME)
    inputs = root/"evidence/dip-sizing-inputs"
    local.scratch.check_host(root, root/"evidence", inputs, pair.repro.MEASURED, planned=False)
    plan = dict(experiment=LABEL, tooling=revision, measured=pair.repro.MEASURED, pins=PINS,
                scratch=str(root), base=local.BASE, image=IMAGE, platform="linux/amd64",
                uid=os.getuid(), gid=os.getgid(), kernel=(inputs/"kernel.txt").read_text().strip(),
                packages=stock.digest(inputs/"packages.txt"), snapshot=stock.digest(root/"project.tar"),
                sessions={"implementation": implementation, "review": reviewer},
                environment={"HOME": "/tmp", "LC_ALL": "C", "TZ": "UTC", "PATH": "/usr/bin:/bin"})
    require(implementation.strip() and reviewer.strip() and implementation != reviewer)
    plan["mounts"] = mounts_for(root)
    for field, directory in (("evidence_identity", root/"evidence"), ("output_identity", root/"replays"),
                             ("inputs_identity", inputs), ("root_identity", root)):
        info = directory.stat()
        plan[field] = [info.st_dev, info.st_ino]
    for name in PREP_RECORDS:
        plan[name] = stock.digest(inputs/name)
    require((inputs/"image.id").read_text().strip() == IMAGE)
    for name in ("retrieve.log", "provision.log"):
        require((inputs/name).read_bytes().endswith(b"local exit 0\n"))
    require(stock.digest(inputs/"r32.tar.gz") == stock.R32_HASH and stock.digest(inputs/"selected.tar") == stock.SOURCE_HASH)
    local.scratch.check_plan(plan, root, root/"evidence", root/"replays", pair.repro.MEASURED)
    local.save_new(root/"plan.json", plan)


def inventory(evidence=None):
    """Hash every private build product, input extraction, listing, journal and log."""
    if evidence is None:
        evidence = local.EVIDENCE
    files = [evidence/"consumed.json", evidence/local.JOURNAL, evidence/"driver.log", evidence/"execution.json"]
    work = evidence/"dip-sizing"
    if work.is_dir():
        require(work.resolve(strict=True) == work)
        for child in work.iterdir():
            require(not child.is_symlink())
            if child.name != "devkitARM":  # the approved distribution is mounted and digest-checked separately
                files.extend(child.rglob("*") if child.is_dir() else [child])
    result = {}
    for path in files:
        require(not path.is_symlink())
        if not path.is_dir():
            result[str(path.relative_to(evidence))] = pair.repro.identity(path)
    return result


def verdict(last):
    if last == ["outcome", "region-overflow"]:
        return "failed candidate", "corroborated region overflow"
    if last == ["outcome", "linked-review-required"]:
        return "inconclusive", "linked measurement awaiting independent instruction and placement review"
    return "inconclusive", "prerequisite failed or evidence incomplete"


def build(plan, digest, approval):
    evidence = local.EVIDENCE
    header = local.consume_build(plan, digest, approval, NAMESPACE, LABEL)
    local.save_new(evidence/"execution.json", {
        "uid": os.getuid(), "gid": os.getgid(), "kernel": platform.release(),
        "uid_map": Path("/proc/self/uid_map").read_text(), "gid_map": Path("/proc/self/gid_map").read_text(),
        "mountinfo": Path("/proc/self/mountinfo").read_text(), "session": plan["sessions"]["implementation"],
    })
    inputs = evidence/"dip-sizing-inputs"
    path = evidence/local.JOURNAL
    local.save_new(path, header)
    code = 1
    with local.private_log(evidence/"driver.log") as log:
        previous = os.umask(0o022)
        try:
            work = evidence/"dip-sizing"
            work.mkdir(mode=0o700)
            journal = pair.paired.Journal(path, pair.selector, regions=pair.layout.REBALANCED)
            code = pair.paired.prepare_and_measure(work, inputs/"d2x", inputs/"r32.tar.gz", None, journal,
                                                   stop_at_selector_link=False, measure=pair.measure)
        except Exception:
            traceback.print_exc(file=log)
        finally:
            os.umask(previous)
    last = json.loads(path.read_bytes().splitlines()[-1])
    result, reason = verdict(last)
    local.save_new(evidence/"manifest.json", dict(pair=header, files=inventory(), exit=code, verdict=result, reason=reason))
    return code


def check_review_identity(evidence, plan, digest, manifest_digest):
    data = (evidence/"manifest.json").read_bytes()
    require(hashlib.sha256(data).hexdigest() == manifest_digest)
    record = json.loads(data)
    header = [LABEL, plan["tooling"], digest]
    require(record["pair"] == json.loads((evidence/"consumed.json").read_bytes()) == header)
    return record


def preflight(root, revision, mode, session, token):
    require(mode in ("build", "review") and root == Path.home()/".local/state/wii-netdisc"/ROOT_NAME)
    evidence = root/"evidence"
    inputs = evidence/"dip-sizing-inputs"
    for name in ("project", "project.tar", "plan.json"):
        path = root/name
        require(path.resolve(strict=True) == path and path.stat().st_uid == os.getuid())
    data = (root/"plan.json").read_bytes()
    plan = json.loads(data)
    digest = hashlib.sha256(data).hexdigest()
    local.scratch.check_plan(plan, root, evidence, root/"replays", pair.repro.MEASURED)
    check_plan_fields(plan, root)
    require(plan["kernel"] == platform.release())
    require(plan["tooling"] == revision and stock.digest(root/"project.tar") == plan["snapshot"])
    for key, path in (("root_identity", root), ("inputs_identity", inputs)):
        info = path.stat()
        require(plan[key] == [info.st_dev, info.st_ino] and all(type(v) is int for v in plan[key]))
    require(session == plan["sessions"]["implementation" if mode == "build" else "review"])
    with local.evidence_lock(fcntl.LOCK_EX if mode == "build" else fcntl.LOCK_SH, evidence):
        if mode == "build":
            require(token == f"{NAMESPACE}/{revision}/{digest}" and not os.path.lexists(evidence/"consumed.json"))
        else:
            verify_sealed_evidence(evidence, plan, digest, token)
        check_inputs(plan, inputs)


def verify_review_tools(evidence, record):
    work = evidence/"dip-sizing"
    tools = work/"devkitARM"
    require(tools == tools.resolve(strict=True))
    distribution = evidence/"dip-sizing-inputs/r32.tar.gz"
    require(stock.digest(distribution) == stock.R32_HASH)
    with tarfile.open(distribution, "r:gz") as archive:
        members = {m.name.removeprefix("./"): m for m in archive.getmembers()}
        witnesses = []
        for side in ("control", "probe"):
            path = work/(side+"-inputs.json")
            key = str(path.relative_to(evidence))
            if key not in record["files"]:
                require(not (work/side).exists())
                continue
            require(list(pair.repro.identity(path)) == record["files"][key])
            witness = json.loads(path.read_bytes())
            inspection = witness["inspection"]
            require(set(inspection) == {"bin/"+name for name in pair.repro.REVIEW_TOOLS})
            runtime, pin = witness["libgcc"]
            paths = {tools/name: value for name,value in inspection.items()}
            spelling = Path(runtime).relative_to(local.EVIDENCE/"dip-sizing/devkitARM")
            require(all(os.access(program, os.X_OK) for program in paths))
            paths[tools/spelling] = pin
            for subject, expected in paths.items():
                require(subject.resolve(strict=True).is_relative_to(tools))
                require(pair.repro.distribution_digest(archive, members, tools, subject) == expected == stock.digest(subject))
            witnesses.append(side)
        require(witnesses)
        last = json.loads((evidence/local.JOURNAL).read_bytes().splitlines()[-1])
        if last in (["outcome", "region-overflow"], ["outcome", "linked-review-required"]):
            require(witnesses == ["control", "probe"])


def verify_sealed_evidence(evidence, plan, digest, manifest_digest):
    record = check_review_identity(evidence, plan, digest, manifest_digest)
    require(record["files"] == {name: list(value) for name,value in inventory(evidence).items()})
    verify_review_tools(evidence, record)


def review(plan, digest, manifest_digest):
    local.verify_snapshot(plan["tooling"], plan["snapshot"])
    local.verify_preparation(plan)
    verify_sealed_evidence(local.EVIDENCE, plan, digest, manifest_digest)
    # Keep the shared evidence lock until the named reviewer leaves the read-only mount.
    return subprocess.call(["bash", "--noprofile", "--norc"], cwd=local.OUTPUT)


def main(args):
    os.umask(0o077)
    try:
        if len(args) == 5 and args[0] == "freeze":
            freeze(Path(args[1]), *args[2:])
            return 0
        if len(args) == 6 and args[0] == "preflight":
            preflight(Path(args[1]), *args[2:])
            return 0
        mode, session, token = args
        require(mode in ("build", "review"))
        reviewing = mode == "review"
        local.isolated(reviewing)
        with local.evidence_lock(fcntl.LOCK_SH if reviewing else fcntl.LOCK_EX):
            plan, digest = local.read_plan()
            check_contract(plan, Path(plan["scratch"]))
            info = (local.EVIDENCE/"dip-sizing-inputs").stat()
            require(plan["inputs_identity"] == [info.st_dev, info.st_ino])
            require(session == plan["sessions"]["review" if reviewing else "implementation"])
            return review(plan, digest, token) if reviewing else build(plan, digest, token)
    except KeyboardInterrupt:
        return 130
    except Exception:
        print("Private rebalance request could not proceed.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
