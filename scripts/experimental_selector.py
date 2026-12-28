"""ADR 0007–0009 selector inputs, review obligations and exact-SHA dispatch."""

from collections import defaultdict
import hashlib
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

from . import experimental_adapter as adapter
from . import experimental_dip_build as paired
from . import experimental_dip_evidence as direct
from .experimental_adapter import (
    layout_evidence as layout_evidence,
    literal_evidence as literal_evidence,
)

FIXTURE = direct.stock.ROOT / "research/experimental_selector"
PREIMAGES = {
    "plugin.c": "b3ac5b7f9b83069aaf4b6aec353d2b6d023ee95d473df54c6154aed7118221ab",
    "wbfs.c": "bff355bfada250fe5b0b512ef7a4306c606dc66aa780346905d4afd92b9b0aba",
    "wbfs.h": "89cb6b5af1a6b564a899d5b253d228109ff659e76fa4c001b378032ce8eeb5e9",
}
PATCHED = {
    "plugin.c": "75f8b75abacbda82336cbc83e1f37568dacb0b61753cf7ea518151a0ed7053f1",
    "wbfs.c": "d09e9750396eeaae1c804cbfd6e645debe21920c840eac239ccbe095ccc000ec",
    "wbfs.h": "d164335af19ee7a7f90f123690fe5f311a813accce461a1a97b942016d2d4d86",
}
PINS = {"integration.patch": "2cd77251d22fc661b09dfea1f3cd5fd5016413706476d9ffd16871ac18d9e010"}
INPUTS = (PINS | {direct.DIP + n: h for n, h in PATCHED.items()}
          | {"stock/" + direct.DIP + n: h for n, h in PREIMAGES.items()})
ADDED_OBJECTS = ()
OBJECTS = ("plugin.o", "wbfs.o")
ARTIFACTS = direct.ARTIFACTS - {direct.DIP + n for n in direct.OBJECTS}
DIAG_FILES = set(PATCHED) | {"integration.patch", "ld", "other-input", "inputs", "prepare", "inspect"}
ENTRIES = ("DI_EmulateIoctl", "DI_EmulateCmd", "DI_EmulateInitDrive")
STORAGE = dict(dispatchLock=4, saveLock=4, driveReady=4, closeDisposition=4)
STORAGE_ALIGNMENT = 4
REQUIRED_PATHS = set(ENTRIES) | set("""
WBFS_Open WBFS_Close WBFS_Read Frag_Init Frag_Close Frag_Read DI_HandleIoctl DI_HandleCmd
DI_Config_Load DI_Config_Save FFS_Config_Load DI_ReadWod DI_ReadDvd os_open os_ioctlv
os_close __os_sync_after_write __os_sync_before_read selector_take
""".split())
WITNESSES = {
    "local-forwarding": {("forwardIoctl", "DI_HandleIoctl"), ("originalCmd", "DI_HandleCmd")},
    "setter-admission": {("dispatchIoctl", "selectDevice"), ("selectDevice", "WBFS_Root")},
    "legacy-frag-extent": {("selectDevice", "listExtent"), ("command", "Frag_Init")},
    "virtual-title-and-root": {("selectDevice", "selectVirtual"), ("WBFS_Open", "os_open")},
    "exclusive-dispatch": {(n, "selector_take") for n in ENTRIES},
    "single-close": {("WBFS_Close", "os_close"), ("bindRoot", "os_close")},
    "geometry-and-commit": {("bindRoot", "resetGeometry"), ("bindRoot", "WBFS_Publish")},
    "d0-conversions": {("command", "convertD0")},
    "output-loan": {("DI_EmulateCmd", "readEnvelope"), ("__DI_ReadUnencrypted", "outputExtent")},
    "custom-refusal": {("command", "DI_CustomCmd"), ("dispatchIoctl", "forwardIoctl")},
    "scoped-continuation": {("DI_EmulateCmd", "admits"), ("originalCmd", "suspend")},
    "local-refusal-tuple": {("__DI_InitDriveEmulation", "DI_Config_Load"), ("blockedControl", "saveOnce")},
    "both-offset-additions": {("__DI_ReadUnencrypted", "WBFS_Read")},
    "signed-open-read": {(n, "os_ioctlv") for n in ("WBFS_Open", "WBFS_Read")},
    "readid-and-layer": {("__DI_CheckDisc", "__DI_ReadUnencrypted")},
    "terminal-and-save": {("blockedControl", "saveOnce"), ("saveConfig", "DI_Config_Save")},
    "fresh-restore-and-ffs": {("__DI_InitDriveEmulation", n) for n in ("DI_Config_Load", "FFS_Config_Load")},
}
CHECKLIST = set(WITNESSES)
SYMBOLS = (REQUIRED_PATHS | set(STORAGE) | {n for pairs in WITNESSES.values() for pair in pairs for n in pair}
           | {"other", "devFs", "devFd", "buffer", "vector", "active", "route", "continuing",
              "virtualIntent", "dipCfgState", "config", "virtualState", "signedStatus", "__DI_ReadDiscId"})
SCHEMA = adapter.evidence_schema(sys.modules[__name__])


# Digest of the normalized, verified compile argv, postimage and object bytes.
# The selector adds closed digest labels for these two objects and their link inputs.
SCHEMA["private-digest"] = [direct.SCHEMA["private-digest"][0],
                            direct.SCHEMA["private-digest"][1] | set(OBJECTS) | {"link-inputs"}, direct.SHA]


def compile_argv(name):
    assembly = name in ("dip_calls.o", "start.o")
    source = Path(name).with_suffix(".s" if assembly else ".c").name
    language = ["-D_LANGUAGE_ASSEMBLY", "-c", "-x", "assembler-with-cpp"] if assembly else ["-c"]
    return ["arm-eabi-gcc", *("-mcpu=arm926ej-s -mthumb -mthumb-interwork -mbig-endian -I. -I../cios-lib "
                              "-ffreestanding -fno-builtin -ffunction-sections -fomit-frame-pointer -Os -Wall "
                              "-Wno-address-of-packed-member -Wno-builtin-macro-redefined").split(),
            '-D__TIME__="21:10:01"', '-D__DATE__="Mar 22 2025"', *language, "-o", name, source]


def construction_digest(name, object_hash):
    argv = compile_argv(name)
    return hashlib.sha256("\0".join([*argv, PATCHED[argv[-1]], object_hash]).encode("ascii")).hexdigest()


def make_message(line):
    return bool(re.fullmatch(r"make(?:\[\d+\])?: (?:Entering|Leaving) directory '[^']+'", line)
                or re.fullmatch(r"Makefile:\d+: update target '[\w.-]+' due to: [\w./ +\-]+", line))


def strip_message(line):
    return (not line.strip() or make_message(line) or line in (
        "../../stripios dip-plugin.elf.orig dip-plugin.elf",
        "stripios - IOS ELF stripper - by neimod", "modded and fixed by Leseratte")
        or re.fullmatch(r"Writing segment 0x[0-9A-F]+ to 0x[0-9A-F]+ \(\d+ bytes\) - [a-f0-9]+ (?:- Stripped)?",
                        line)
        or re.fullmatch(r"Skipping segment 0x[0-9A-F]+", line))


def dip_compile_trace(driver, lines, link_index, objects, failed):
    start = "$ make --trace -C source/dip-plugin STRIP=../../stripios"
    if lines.count(start) != 1 or start not in lines[:link_index]:
        return False
    if tuple(direct.DIP + n for n in objects) != LINK_INPUTS[:-1]:
        return False
    # Serial make on the fresh pinned tree. Consume complete argv in recipe
    # order. Unknown lines are ambiguous, regardless of any option spelling.
    expected = [[driver, *compile_argv(n)[1:]] for n in objects]
    observed = []
    targets = (*objects, "dip-plugin.elf")
    banners = set()
    for target in targets:
        action = "LD" if target == "dip-plugin.elf" else "CC"
        banners.update((f'echo -e " {action}\\t{target}"', f" {action}\t{target}", f"-e  {action}\t{target}"))
    for line in lines[lines.index(start)+1:link_index]:
        if not line.strip() or line in banners or make_message(line):
            continue
        if re.fullmatch(r"[\w./-]+(?:\.c|\.s):\d+(?::\d+)?: warning: .*", line):
            continue
        try:
            observed.append(shlex.split(line))
        except ValueError:
            return False
    if observed != expected:
        return False
    # complete_link already checked the exact link argv and, on failure,
    # every subsequent diagnostic/exit line. A successful pass can only
    # convert the linked image and print the pinned converter's messages.
    if not failed and any(not strip_message(line) for line in lines[link_index+1:]):
        return False
    return True


def record_construction(root, driver, lines, link_index, journal, objects, failed):
    if not dip_compile_trace(driver, lines, link_index, objects, failed):
        return False
    control = root.parent / "control" / direct.DIP
    patched = root / direct.DIP
    hashes = {}
    for name in OBJECTS:
        source = compile_argv(name)[-1]
        hashes[name] = direct.stock.digest(patched / name)
        if (direct.stock.digest(patched / source) != PATCHED[source] or
                hashes[name] == direct.stock.digest(control / name)):
            return False
    for name in OBJECTS:
        journal.write("private-digest", "probe", name, construction_digest(name, hashes[name]))
    inputs = {name: ((root / name).stat().st_size, direct.stock.digest(root / name)) for name in LINK_INPUTS}
    journal.write("private-digest", "probe", "link-inputs", link_digest(inputs))
    return True


# OBJS in the hash-pinned stock DIP Makefile, followed by its archive input.
LINK_INPUTS = tuple(direct.DIP + name + ".o" for name in
                    "config dip dip_calls dma fat frag main patches plugin sdhc start wbfs".split()) + (
                        direct.LIB + "cios-lib.a",)


def link_digest(identities):
    fields = []
    for name in LINK_INPUTS:
        size, digest = identities[name]
        fields.extend([name, str(size), digest])
    return hashlib.sha256("\0".join(fields).encode("ascii")).hexdigest()


def validate_prefix(rows, *, local=False):
    from .experimental_dip_inspect import STOCK_ELF, STOCK_MAP
    order = ("approval", "inputs", "prepare", "control", "inspect", "patch", "probe", "inspect", "finished")
    if local:
        order = order[1:]  # Local approval is bound outside the measurement journal.
    stages = []
    identities = defaultdict(dict)
    artifacts = defaultdict(dict)
    builds = defaultdict(list)
    pins = defaultdict(dict)
    logs = {}
    layout = defaultdict(list)
    steps = []
    errors = []
    stage = run = verdict = None
    elf = direct.DIP + "dip-plugin.elf.orig"

    def require(condition, detail):
        if not condition:
            raise ValueError("inconsistent selector journal: " + detail)

    def add(mapping, key, value):
        require(key not in mapping, "duplicate identity " + str(key))
        mapping[key] = value

    def complete_run(which):
        require(set(artifacts[which]) == ARTIFACTS and all(size for size, _ in artifacts[which].values()),
                "incomplete " + which + " inventory")
        require("original-linked" in builds[which] and (which, "build-log") in logs, "missing build")

    for kind, *v in rows:
        if kind == "workflow":
            require(len(steps) < 3 and v[0] == ("provision", "retrieve", "measure")[len(steps)], "workflow order")
            if steps and steps[-1] != "success":
                require(v[1] == "skipped", "workflow continued after stop")
            if v[0] == "provision" and v[1] == "success":
                require(set(identities["runner"]) == set(direct.RUNNER) and "checkout" in identities["revision"],
                        "provisioning without approved checkout")
            if v[0] != "measure" and v[1] != "success":
                require(len(stages) <= 1, "measurement after failed prerequisite")
            if v[0] == "measure":
                if v[1] == "success":
                    require(verdict == "linked-review-required", "successful step without successful measurement")
                if v[1] == "skipped":
                    require(len(stages) <= 1, "skipped measurement ran")
                if verdict:
                    require((v[1] == "success") == (verdict == "linked-review-required"),
                            "workflow disagrees with outcome")
            steps.append(v[1])
            continue
        require(not steps, "evidence after workflow footer")
        if kind == "private-digest" and v[:2] == ["prepare", "environment"]:
            require("inputs" in stages and verdict not in ("region-overflow", "linked-review-required"),
                    "misplaced preparation environment")
            add(logs, ("prepare", "environment"), v[2])
            continue
        require(not verdict and (kind == "outcome" or ("prepare", "environment") not in logs),
                "evidence after measurement")
        if kind == "stage":
            stage = v[0]
            require(len(stages) < len(order) and stage == order[len(stages)], "stage order")
            stages.append(stage)
            if stage != "approval":
                require(not errors, "stage advanced after failure")
            if stage == "inputs" and not local:
                require(set(identities["runner"]) == set(direct.RUNNER) and "checkout" in identities["revision"],
                        "incomplete runner identity")
            elif stage == "prepare":
                require(pins["inputs"] == PINS, "incomplete fixture pins")
            elif stage == "control":
                require(set(identities["tool"]) == {"gcc", "ld", "make", "python"} and
                        identities["revision"].get("d2x") == direct.stock.REV and
                        identities["check"] == {"r32": direct.stock.R32_HASH, "source-tar": direct.stock.SOURCE_HASH},
                        "incomplete preparation")
            elif stage == "inspect":
                complete_run(run)
            elif stage == "patch":
                require(identities["check"].get("stock-elf") == STOCK_ELF and
                        identities["check"].get("map-normalised") == STOCK_MAP and ("control", "symbols") in logs,
                        "unmatched control")
                adapter.validate_linked_layout("control", layout)
            elif stage == "probe":
                require(pins["patch"] == INPUTS, "incomplete preimages or postimages")
            elif stage == "finished":
                require(("probe", "disassembly") in logs and ("probe", "symbols") in logs and
                        sorted(layout["review"]) == [(key, "manual-required") for key in sorted(CHECKLIST)],
                        "unfinished inspection")
                adapter.validate_linked_layout("probe", layout)
            if stage in direct.RUN:
                run = stage
            continue
        require(stage is not None, "missing stage")
        if kind in ("runner", "tool", "revision", "check"):
            add(identities[kind], v[0], v[1])
            if kind == "check" and v[0] == "stock-elf":
                require(v[1] == artifacts["control"][elf][1], "control ELF disagreement")
        elif kind == "pin":
            add(pins[stage], v[0], v[1])
        elif kind == "artifact":
            which, name, size, digest = v
            add(artifacts[which], name, (size, digest))
            if which == "probe" and name in (direct.DIP + n for n in OBJECTS):
                require(digest != artifacts["control"][name][1], "stock-identical modified object")
        elif kind == "private-digest":
            which, label, digest = v
            if label in (*OBJECTS, "link-inputs"):
                require((which, stage) == ("probe", "probe") and ("probe", "build-log") in logs,
                        "misplaced construction evidence")
                if label == "link-inputs":
                    require(all(("probe", n) in logs for n in OBJECTS) and
                            all(artifacts["probe"].get(n, (0,))[0] for n in LINK_INPUTS),
                            "unverified link inputs")
                    expected = link_digest(artifacts["probe"])
                else:
                    path = direct.DIP + label
                    require(artifacts["probe"].get(path, (0,))[0] > 0, "missing compiled object")
                    expected = construction_digest(label, artifacts["probe"][path][1])
                require(expected == digest, "construction digest disagrees")
            elif label == "build-log":
                require(stage == which or (stage, which) == ("patch", "probe"), "misplaced build log")
            elif label == "inspection":
                require(which == run and stage in ("inspect", run), "misplaced inspection failure")
            else:
                require(stage == "inspect" and which == run and
                        (label == "symbols" or (run, label) == ("probe", "disassembly")), "misplaced listing")
            add(logs, (which, label), digest)
        elif kind == "build":
            which, fact = v
            expected = ["recipes-completed", "original-linked"]
            if which == "probe":
                required = ARTIFACTS - {direct.DIP + "dip-plugin.elf", elf}
                require(all(artifacts[which].get(n, (0,))[0] for n in required), "incomplete link inventory")
                expected.insert(0, "complete-link-invoked")
                require(("probe", "link-inputs") in logs and
                        all(stage_name == "link" for stage_name, _ in errors), "unconfirmed probe link")
            if fact in ("recipes-completed", "original-linked"):
                require(not errors and (which, "build-log") in logs, "success without a clean build log")
                require(all(artifacts[which].get(n, (0,))[0] for n in ARTIFACTS),
                        "success without completed build artifacts")
            builds[which].append(fact)
            require(builds[which] == expected[:len(builds[which])], "recipe assertion order")
        elif kind == "diagnostic" and v[3] != "warning":
            errors.append((v[0], v[-1]))
            if "recipes-completed" in builds[run]:
                require(v[0] == "validation", "build diagnostic contradicts successful recipes")
            if "complete-link-invoked" in builds["probe"]:
                require(v[0] not in ("compile", "assembler"), "object failure after asserted link")
        elif kind == "object":
            require(stage == "probe", "misplaced partial object inspection")
        elif kind == "outcome":
            verdict = v[0]
            if verdict in ("region-overflow", "linked-review-required"):
                require(("prepare", "environment") in logs, "missing preparation environment")
            allowed = {
                "input-error": {"inputs", "prepare"}, "control-mismatch": {"inspect"}, "patch-error": {"patch"},
                "linked-inspection-unresolved": {"probe", "inspect"}, "region-overflow": {"probe"},
                "overflow-evidence-unresolved": {"probe"}, "linked-review-required": {"finished"},
                "invalid-evidence": {"control", "inspect", "patch", "probe"},
            }
            require(stage in allowed.get(verdict, {"control", "probe"}), "outcome in wrong stage")
            if verdict == "control-mismatch":
                require(run == "control", "control failure during probe")
            if verdict == "linked-inspection-unresolved":
                require(run == "probe", "probe failure during control")
            if verdict in ("incomplete-link", "conversion-error", "build-error", "overflow-evidence-unresolved"):
                require("recipes-completed" not in builds[run], "failed build after successful recipes")
            if verdict in ("abi-layout-error", "compile-error"):
                require(not builds[run], "failure after recipes")
        else:
            layout[kind].append(tuple(v))


def journal_at(path):
    return direct.Journal(path, sys.modules[__name__])


def main(args):
    if args == ["build"]:
        git = ["git", "-C", str(direct.stock.ROOT)]
        head = subprocess.check_output(git + ["rev-parse", "HEAD"], text=True).strip()
        adapter.require_dispatch(os.environ, head, "experimental-selector.yml")
        if subprocess.run(git + ["symbolic-ref", "-q", "HEAD"], stdout=subprocess.DEVNULL).returncode != 1:
            raise ValueError("expected detached approved checkout")
        return paired.main(sys.modules[__name__])
    if len(args) == 2 and args[0] == "collect":
        temp = Path(args[1]).resolve()
        direct.collect(temp / "dip-sizing-evidence", temp / "dip-sizing-public", SCHEMA, INPUTS, sys.modules[__name__])
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print("ready=true", file=out)
        return 0
    raise ValueError("expected build or collect RUNNER_TEMP")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
