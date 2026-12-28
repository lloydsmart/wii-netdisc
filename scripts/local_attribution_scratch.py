"""Check ADR 0012 host scratch paths and Linux bind-mount topology."""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tarfile
from typing import NamedTuple

BASE = "ubuntu@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b"


def private_directory(path):
    info = path.lstat()
    if (path != path.resolve(strict=True) or not stat.S_ISDIR(info.st_mode)
            or info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError("expected a canonical owner-only directory")


def check_plan(plan, root, evidence, output, measured):
    if plan["base"] != BASE or plan["platform"] != "linux/amd64" or plan["measured"] != measured:
        raise ValueError("unexpected build inputs or platform")
    fields = {"tooling": "[0-9a-f]{40}", "image": "sha256:[0-9a-f]{64}", "kernel": r"[^\s]+"}
    for name in ("snapshot", "packages", "provision.log", "retrieve.log", "uname.txt", "os-release.txt", "image.id"):
        fields[name] = "[0-9a-f]{64}"
    for name, pattern in fields.items():
        if not isinstance(plan[name], str) or not re.fullmatch(pattern, plan[name]):
            raise ValueError("invalid plan field: " + name)
    for key, expected in (("uid", os.getuid()), ("gid", os.getgid())):
        if type(plan[key]) is not int or plan[key] != expected:
            raise ValueError("unexpected execution identity")

    if plan["scratch"] != str(root) or not root.is_absolute() or ".." in root.parts:
        raise ValueError("scratch path differs from the plan")
    for key, path in (("evidence_identity", evidence), ("output_identity", output)):
        info = path.stat()
        values = plan[key]
        if (values != [info.st_dev, info.st_ino] or any(type(v) is not int for v in values)):
            raise ValueError("directory identity differs from the plan")
    if evidence.samefile(output):
        raise ValueError("scratch directories coincide")


class Mount(NamedTuple):
    device: str
    root: Path
    target: Path
    writable: bool


def mounts():
    def path(field):
        return Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), field))

    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        _, _, device, root, target, flags, _ = line.split(" ", 6)
        yield Mount(device, path(root), path(target), "rw" in flags.split(","))


def check_bind_mounts(evidence, output, replaying):
    # The targets are in different container paths. Compare their filesystem roots.
    table = list(mounts())
    ev, = (m for m in table if m.target == evidence)
    out, = (m for m in table if m.target == output)
    if (ev.device != out.device or ev.root.parent != out.root.parent
            or ev.root.name != "evidence" or out.root.name != "replays"):
        raise ValueError("expected disjoint sibling bind sources")
    protected = evidence if replaying else output
    if any(m.writable and m.target.is_relative_to(protected) for m in table):
        raise ValueError("writable mount inside a read-only tree")


def verify_export(root, snapshot, revision):
    """Reconcile the complete mounted tree before trusting any code from it."""
    with tarfile.open(snapshot, "r:") as archive:
        if archive.pax_headers.get("comment") != revision:
            raise ValueError("wrong project archive revision")
        seen = set()
        for member in archive:
            path = root/member.name
            if not path.is_relative_to(root) or path != path.resolve(strict=True) or path in seen:
                raise ValueError("invalid project archive path")
            seen.add(path)
            if member.isdir() and path.is_dir():
                continue
            if not member.isfile() or not path.is_file():
                raise ValueError("unexpected project entry type")
            with archive.extractfile(member) as original, path.open("rb") as actual:
                if hashlib.file_digest(original, "sha256").digest() != hashlib.file_digest(actual, "sha256").digest():
                    raise ValueError("project file differs from archive")
        if seen != set(root.rglob("*")):
            raise ValueError("unexpected project tree")


def check_host(root, evidence, inputs, measured, *, planned):
    output = root/"replays"
    if evidence != root/"evidence" or inputs != evidence/"dip-sizing-inputs":
        raise ValueError("unexpected scratch layout")
    if root.is_relative_to(Path.cwd()) or Path.cwd().is_relative_to(root):
        raise ValueError("scratch overlaps checkout")
    for path in (root, evidence, output, inputs):
        private_directory(path)
    if any(m.target.is_relative_to(evidence) or m.target.is_relative_to(output) for m in mounts()):
        raise ValueError("unexpected host mount in designated scratch")
    if planned:
        check_plan(json.loads((root/"plan.json").read_bytes()), root, evidence, output, measured)


if __name__ == "__main__":
    mode, measured, *paths = sys.argv[1:]
    if mode == "export" and len(paths) == 2:
        verify_export(Path(paths[0]), Path(paths[1]), measured)
        sys.exit(0)
    if mode not in ("layout", "planned") or len(paths) != 3:
        sys.exit(1)
    check_host(*map(Path, paths), measured, planned=mode == "planned")
