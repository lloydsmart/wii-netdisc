"""Offline, separately owner-dispatched ADR 0014 experiments. No CI entry point."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile

from . import stock_dip_build as stock
from .local_attribution_scratch import private_directory

ROOT = stock.ROOT
MODULE = ROOT / "research/experimental_ehci"
NBD = "9c69969ca31187b65add9d769f98d3af94f34cd0"
NBDKIT = "fb1624d38bdc5e9e2376ac00e39b2d6a6bc62b56"
AREAS = ["source/cios-lib", "source/dip-plugin", "source/ehci-module", "stripios_src"]
WII_RELEASE = "https://github.com/wiidev/d2x-cios/releases/download/d2x-v11-beta3/d2x-v11-beta3.zip"
INPUTS = {
    "A": {"selected.tar"},
    "B": {
        "selected.tar",
        "r32.tar.gz",
        "reference.app",
        "stock.app",
        "replacement.app",
        "d2x-v11-beta3.zip",
    },
}
TOOLS = {
    "A": {"cc", "qemu", "nbdkit", "plugin"},
    "B": {"make", "g++", "git"},
}
COMMON = {
    "experiment",
    "merge",
    "implementation",
    "signer",
    "d2x",
    "source_manifest",
    "image",
    "inputs",
    "tools",
    "scratch",
    "kernel",
    "limit_seconds",
    "memory_mib",
    "commands",
    "reviewer",
    "preparation_record",
    "environment",
}
DETAILS = {
    "A": {
        "protocol",
        "nbdkit_revision",
        "guest",
        "export",
        "iso_bytes",
        "iso_sha256",
        "startup_ms",
        "operation_us",
        "port",
        "sysroot",
        "sysroot_sha256",
        "server_provenance",
    },
    "B": {
        "build_inputs",
        "reference_origin",
        "reference_bytes",
        "reference_member",
        "converter_sha256",
    },
}


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def output(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def record(path, obj):
    with path.open("x") as stream:
        json.dump(obj, stream, sort_keys=True, indent=2)
        stream.write("\n")


def exact_hex(value, length):
    return (
        isinstance(value, str)
        and bool(re.fullmatch(rf"[0-9a-f]{{{length}}}", value))
        and int(value, 16) != 0
    )


def digest_map(value, names):
    return (
        isinstance(value, dict)
        and value.keys() == names
        and all(exact_hex(v, 64) for v in value.values())
    )


def canonical_path(value):
    return (
        isinstance(value, str)
        and value.startswith("/")
        and str(Path(value)) == value
        and ".." not in Path(value).parts
        and not any(c in value for c in ("\0", "\n", "\r"))
    )


def load_plan(path, expected):
    check(exact_hex(expected, 64) and stock.digest(path) == expected, "execution plan digest")
    plan = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
    check(
        isinstance(plan, dict) and isinstance(plan.get("experiment"), str), "experiment plan object"
    )
    side = plan["experiment"]
    check(side in INPUTS and plan.get("d2x") == stock.REV, "experiment/source")
    check(plan.keys() == COMMON | DETAILS[side], "execution plan fields")
    check(
        isinstance(plan["signer"], str)
        and exact_hex(plan["signer"].lower(), 40)
        and plan["signer"].upper() == plan["signer"],
        "owner primary signing fingerprint",
    )
    check(
        canonical_path(plan["scratch"])
        and all(
            isinstance(plan[k], str) and plan[k].strip()
            for k in ("kernel", "reviewer", "environment")
        ),
        "host/review binding",
    )
    check(exact_hex(plan["preparation_record"], 64), "preparation provenance digest")
    check(
        exact_hex(plan["merge"], 40) and exact_hex(plan["source_manifest"], 64), "source identities"
    )
    check(
        isinstance(plan["image"], str)
        and plan["image"].startswith("sha256:")
        and exact_hex(plan["image"][7:], 64),
        "immutable Linux image",
    )
    check(digest_map(plan["inputs"], INPUTS[side]), "input digest set")
    check(exact_hex(plan["implementation"], 40), "reviewed implementation identity")
    check(
        isinstance(plan["tools"], dict) and plan["tools"].keys() == TOOLS[side], "tool digest set"
    )
    for pair in plan["tools"].values():
        check(
            isinstance(pair, list)
            and len(pair) == 2
            and canonical_path(pair[0])
            and exact_hex(pair[1], 64),
            "tool path/digest",
        )
    check(type(plan["limit_seconds"]) is int and 0 < plan["limit_seconds"] <= 3600, "wall limit")
    check(type(plan["memory_mib"]) is int and 0 < plan["memory_mib"] <= 8192, "memory limit")
    check(
        plan["commands"]
        == ["python3", "-B", "-m", "scripts.ehci_experiment", "inside", "PLAN_SHA256"],
        "entry point",
    )
    if side == "B":
        check(exact_hex(plan["converter_sha256"], 64), "reviewed converter pin")
        check(
            digest_map(plan["build_inputs"], {"stock", "replacement"}),
            "matched source manifest pins",
        )
        check(plan["source_manifest"] == plan["build_inputs"]["stock"], "stock manifest identity")
        check(
            plan["inputs"]["r32.tar.gz"] == stock.R32_HASH
            and plan["reference_origin"] == WII_RELEASE,
            "toolchain/reference origin",
        )
        check(
            len({plan["inputs"][key] for key in ("reference.app", "stock.app", "replacement.app")})
            == 1,
            "DIPP identity",
        )
        check(isinstance(plan["reference_member"], str), "original Wii release member")
        member = Path(plan["reference_member"])
        check(
            not member.is_absolute()
            and ".." not in member.parts
            and str(member) == plan["reference_member"]
            and member.name == "DIPP.app",
            "original Wii release member",
        )
        check(
            type(plan["reference_bytes"]) is int and plan["reference_bytes"] > 0, "reference extent"
        )
    else:
        check(
            exact_hex(plan["sysroot_sha256"], 64)
            and canonical_path(plan["sysroot"])
            and exact_hex(plan["server_provenance"], 64),
            "guest/server provenance",
        )
        check(
            plan["protocol"] == NBD and plan["nbdkit_revision"] == NBDKIT,
            "protocol/server revision",
        )
        check(
            plan["guest"] == "ELF32-MSB-PowerPC" and plan["export"] == "trial.iso", "guest/export"
        )
        check(
            type(plan["iso_bytes"]) is int
            and plan["iso_bytes"] == 0x46090000 * 4
            and exact_hex(plan["iso_sha256"], 64),
            "fixture identity",
        )
        for key in ("startup_ms", "operation_us"):
            check(type(plan[key]) is int and plan[key] > 0, "timing")
        check(
            1000 <= plan["operation_us"] <= 30_000_000
            and plan["startup_ms"] < plan["limit_seconds"] * 1000,
            "deadline bounds",
        )
        check(type(plan["port"]) is int and 1024 <= plan["port"] <= 65535, "loopback port")
    return plan


def unique_fields(pairs):
    result = dict(pairs)
    check(len(pairs) == len(result), "duplicate plan/evidence field")
    return result


def inventory(root):
    return {
        str(p.relative_to(root)): [p.stat().st_size, stock.digest(p)]
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def inventory_digest(files):
    return hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def source(root, inputs, plan, *, replacement):
    """Verify each file against the pinned Git object database, in a new extraction."""
    root.mkdir(mode=0o700)
    git = ["git", "--no-replace-objects", "--git-dir", str(inputs / "d2x.git")]
    check(
        output(*git, "show", "-s", "--format=%H %T %ct", stock.REV).split()
        == [stock.REV, stock.TREE, stock.EPOCH],
        "pinned d2x identity",
    )
    listed = subprocess.check_output([*git, "ls-tree", "-rz", stock.REV, "--", *AREAS]).split(b"\0")
    blobs = {}
    for row in filter(None, listed):
        fields, name = row.split(b"\t", 1)
        mode, kind, oid = fields.split()
        check(mode in (b"100644", b"100755") and kind == b"blob", "unsupported source type")
        blobs[name.decode()] = oid.decode()
    original = {}
    with tarfile.open(inputs / "selected.tar", "r:") as tar:
        check(tar.pax_headers.get("comment") == stock.REV, "source archive commit")
        for item in tar:
            if item.isdir():
                continue
            check(
                item.isfile() and item.name in blobs and item.name not in original,
                "unexpected source archive entry",
            )
            data = tar.extractfile(item).read()
            oid = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
            check(oid == blobs[item.name], "source differs from pinned Git blob")
            path = root / item.name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
            original[item.name] = [len(data), hashlib.sha256(data).hexdigest()]
    check(blobs.keys() == original.keys(), "complete selected source inventory")
    if plan is not None:
        check(inventory_digest(original) == plan["source_manifest"], "source manifest")
    if replacement:
        apply_overlay(root, blobs)
    return inventory(root)


def apply_overlay(root, blobs):
    # Both ordinary library members come from the untouched cios-lib tree.
    private = {
        "source/ehci-module/sdhc_local.c": "source/cios-lib/sdhc_server.c",
        "source/ehci-module/sdio_local.c": "source/cios-lib/sdio.c",
    }
    for dest, original in private.items():
        check(original in blobs and not (root / dest).exists(), "private SD source input")
        shutil.copyfile(root / original, root / dest)
    patch = MODULE / "integration.patch"
    # Normalize only paths named in the reviewed diff. Preserve original script and DIPP bytes.
    old = re.findall(r"^--- a/([^\n\t]+)", patch.read_text(), re.M)
    new = re.findall(r"^\+\+\+ b/([^\n\t]+)", patch.read_text(), re.M)
    check(
        old == new and private.keys() <= set(old) and len(old) == len(set(old)),
        "in-place patch inventory",
    )
    for name in old:
        check(
            (name in blobs or name in private)
            and name
            not in (
                "source/ehci-module/link.ld",
                "source/ehci-module/start.s",
                "source/ehci-module/main.c",
            )
            and name.startswith("source/ehci-module/"),
            "patch scope",
        )
        path = root / name
        path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    subprocess.run(
        ["git", "apply", "--no-index", "--unidiff-zero", "--whitespace=error", str(patch)],
        cwd=root,
        check=True,
    )
    dest = root / "source/ehci-module"
    for p in sorted(MODULE.iterdir()):
        if p.suffix in {".h", ".c"}:
            check(not (dest / p.name).exists(), "overlay collides with upstream")
            shutil.copyfile(p, dest / p.name)


def host(plan_path, sha, approval):
    plan = load_plan(plan_path, sha)
    side = plan["experiment"]
    check(approval == f"execute-{side}-{plan['merge']}-{sha}", "exact owner execution approval")
    git = ["git", "--no-replace-objects", "-C", str(ROOT)]
    check(
        output(*git, "rev-parse", "HEAD") == plan["merge"]
        and not output(*git, "status", "--porcelain", "--untracked-files=all"),
        "clean exact reviewed merge checkout",
    )
    check(
        plan["merge"]
        in output(*git, "rev-list", "--first-parent", "refs/remotes/origin/develop").splitlines(),
        "reviewed develop merge",
    )
    parents = output(*git, "show", "-s", "--format=%P", plan["merge"]).split()
    check(
        len(parents) == 2 and parents[1] == plan["implementation"],
        "signed implementation merge parent",
    )
    # GitHub may sign the merge with a different key than the owner's
    # signed implementation. Require both signatures to verify locally.
    subprocess.run([*git, "verify-commit", plan["merge"], plan["implementation"]], check=True)
    check(
        output(*git, "show", "-s", "--format=%GP", plan["implementation"]) == plan["signer"],
        "signed submission fingerprint",
    )
    check(os.uname().release == plan["kernel"] and os.getuid() != 0, "host execution identity")
    scratch = Path(plan["scratch"])
    private_directory(scratch)
    check(
        not scratch.is_relative_to(ROOT) and not ROOT.is_relative_to(scratch),
        "experiment scratch location",
    )
    inputs = scratch / "inputs"
    private_directory(inputs)
    check(
        stock.digest(inputs / "preparation.json") == plan["preparation_record"],
        "reviewed preparation record",
    )
    if side == "A":
        server_identity(inputs, plan)
    check(plan_path.resolve() == inputs / "plan.json", "plan location")
    for name, pin in plan["inputs"].items():
        path = inputs / name
        check(path.resolve(strict=True) == path and stock.digest(path) == pin, f"input {name}")
    check(
        (inputs / "d2x.git").resolve(strict=True) == inputs / "d2x.git", "Git provenance database"
    )
    evidence = scratch / "attempt"
    # Single-use even on failed launch. The plan binds the scratch path and digest.
    evidence.mkdir(mode=0o700)
    record(
        evidence / "authorization.json", {"merge": plan["merge"], "plan": sha, "experiment": side}
    )
    # Export only versioned code. The checkout may contain an ignored historical archive.
    project = evidence / "project"
    project.mkdir()
    tree = evidence / "project.tar"
    subprocess.run(
        [
            *git,
            "archive",
            "--format=tar",
            "-o",
            tree,
            plan["merge"],
            "scripts",
            "research/experimental_ehci",
            "tests/native_ehci",
        ],
        check=True,
    )
    with tarfile.open(tree) as archive:
        archive.extractall(project, filter="data")
    out = evidence / "results"
    out.mkdir(mode=0o700)
    record(out / "dispatch.json", {"plan": sha, "merge": plan["merge"], "experiment": side})
    args = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--platform=linux/amd64",
        "--pids-limit=128",
        f"--memory={plan['memory_mib']}m",
        "--ulimit=core=0",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "--tmpfs",
        "/tmp:nosuid,nodev",
        "-w",
        "/project",
        "-e",
        "LC_ALL=C",
        "-e",
        "TZ=UTC",
        "-e",
        "HOME=/tmp",
    ]
    for path, target, mode in (
        (project, "/project", ",readonly"),
        (inputs, "/inputs", ",readonly"),
        (out, "/out", ""),
    ):
        check(not any(c in str(path) for c in ',"\n'), "unsupported mount path")
        args += ["--mount", f"type=bind,src={path},dst={target}{mode},bind-recursive=disabled"]
    # A gets only the container loopback. B has no external network device.
    cid = evidence / "container.id"
    args += [
        "--cidfile",
        str(cid),
        "--entrypoint",
        plan["commands"][0],
        plan["image"],
        *plan["commands"][1:-1],
        sha,
    ]
    record(evidence / "invocation.json", args)
    with (evidence / "experiment.log").open("xb") as log:
        try:
            subprocess.run(
                args,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=plan["limit_seconds"],
            )
        except subprocess.TimeoutExpired:
            if cid.is_file() and exact_hex(cid.read_text().strip(), 64):
                subprocess.run(
                    ["docker", "kill", cid.read_text().strip()], stdout=log, stderr=log, check=False
                )
            raise


def server_identity(inputs, plan):
    path = inputs / "nbdkit-provenance.json"
    check(stock.digest(path) == plan["server_provenance"], "prepared server record")
    identity = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
    check(
        isinstance(identity, dict)
        and identity.keys()
        == {"revision", "pristine", "server_sha256", "file_plugin_sha256", "build_log_sha256"}
        and exact_hex(identity["build_log_sha256"], 64)
        and identity["revision"] == NBDKIT
        and identity["pristine"] is True
        and identity["server_sha256"] == plan["tools"]["nbdkit"][1]
        and identity["file_plugin_sha256"] == plan["tools"]["plugin"][1]
        and stock.digest(inputs / "nbdkit-build.log") == identity["build_log_sha256"],
        "reviewed unmodified server/file plugin identities",
    )


def prepared_manifests(inputs, work):
    # Preparation-only command. Do not run against an implementation checkout
    # before independent review, merge and separate environment approval.
    private_directory(inputs)
    check(
        not any(p.is_relative_to(ROOT) or ROOT.is_relative_to(p) for p in (inputs, work))
        and not work.is_relative_to(inputs)
        and not inputs.is_relative_to(work),
        "separate preparation and input directories outside the repository",
    )
    work.mkdir(mode=0o700)
    result = {}
    for side in ("stock", "replacement"):
        manifest = source(work / side, inputs, None, replacement=side == "replacement")
        record(work / (side + "-source.json"), manifest)
        result[side] = inventory_digest(manifest)
    print(json.dumps({"source_manifest": result["stock"], "build_inputs": result}))


def inside(sha):
    inputs = Path("/inputs")
    plan = load_plan(inputs / "plan.json", sha)
    check(os.getuid() != 0 and Path.cwd() == Path("/project"), "isolated runner identity")
    check(
        os.statvfs(inputs).f_flag & os.ST_RDONLY and os.statvfs(ROOT).f_flag & os.ST_RDONLY,
        "read-only inputs and tooling",
    )
    check(set(os.listdir("/sys/class/net")) == {"lo"}, "loopback-only network namespace")
    check(
        all(stock.digest(inputs / name) == pin for name, pin in plan["inputs"].items()),
        "mounted input identity",
    )
    if plan["experiment"] == "B":
        # Use the same PATH during identity checks, Git verification and the
        # subsequent clean Make subprocess. The actual drivers must agree.
        os.environ["PATH"] = "/usr/bin:/bin"
    for name, (path, sha256) in plan["tools"].items():
        check(stock.digest(Path(path)) == sha256, f"mounted tool identity {name}")
        if name in {"git", "make", "g++"}:
            actual = shutil.which(name)
            check(actual is not None and Path(actual).samefile(path), f"tool resolution {name}")
    out = Path("/out")
    check(
        [p.name for p in out.iterdir()] == ["dispatch.json"]
        and json.loads((out / "dispatch.json").read_bytes())
        == {"plan": sha, "merge": plan["merge"], "experiment": plan["experiment"]},
        "single fresh owner-dispatched attempt",
    )
    check(
        os.uname().release == plan["kernel"]
        and stock.digest(inputs / "preparation.json") == plan["preparation_record"],
        "prepared host identity",
    )
    if plan["experiment"] == "A":
        server_identity(inputs, plan)
    record(out / "plan.json", plan)
    if plan["experiment"] == "A":
        from .ehci_native import run
    else:
        from .ehci_footprint import run
    run(plan, inputs, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    for action in ("validate", "execute"):
        sub = commands.add_parser(action)
        sub.add_argument("plan", type=Path)
        sub.add_argument("sha256")
        if action == "execute":
            sub.add_argument("owner_approval")
    manifests = commands.add_parser(
        "prepared-manifests",
        help="fingerprint previously approved preparation inputs in a fresh preparation directory",
    )
    manifests.add_argument("inputs", type=Path)
    manifests.add_argument("work", type=Path)
    commands.add_parser("inside").add_argument("sha256")
    args = parser.parse_args()
    if args.action == "prepared-manifests":
        prepared_manifests(args.inputs.resolve(), args.work.resolve())
    elif args.action == "inside":
        inside(args.sha256)
    elif args.action == "validate":
        load_plan(args.plan, args.sha256)
    else:
        host(args.plan, args.sha256, args.owner_approval)


if __name__ == "__main__":
    main()
