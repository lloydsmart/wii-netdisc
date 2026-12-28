"""One matched stock control and one complete, independently authorised sizing link."""

import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

from . import stock_dip_build as stock
from . import experimental_dip_evidence as direct
from .experimental_dip_evidence import DIAG_FILES, SECTIONS, Journal
from .experimental_dip_inspect import ControlMismatch, OverflowUnresolved, inspect, overflow

FIXTURE = direct.FIXTURE


def verify_fixture(source, log, journal):
    for name, expected in journal.policy.PINS.items():
        stock.verify(source / name, expected, log)
        journal.write("pin", name, expected)


def integrate(root, inputs, log, journal):
    # Both extraction and mutation are confined to this fresh scratch tree.
    stock.verify(inputs, stock.SOURCE_HASH, log)
    if any(root.iterdir()):
        raise ValueError("probe extraction requires an empty directory")
    stock.command(["tar", "-xf", inputs], log, cwd=root)
    for name, expected in getattr(journal.policy, "PREIMAGES", {}).items():
        stock.verify(root / stock.DIP.parent / name, expected, log)
        journal.write("pin", "stock/" + direct.DIP + name, expected)
    verify_fixture(journal.policy.FIXTURE, log, journal)
    patch = root / "integration.patch"
    shutil.copyfile(journal.policy.FIXTURE / patch.name, patch)
    stock.verify(patch, journal.policy.PINS[patch.name], log)
    cmd = ["git", "apply", "--no-index", "--unidiff-zero", "--whitespace=error"]
    stock.command(cmd + ["--check", patch], log, cwd=root)
    stock.command(cmd + [patch], log, cwd=root)
    for name, expected in journal.policy.PATCHED.items():
        path = stock.DIP.parent / name
        stock.verify(root / path, expected, log)
        journal.write("pin", path, expected)
    for name, expected in journal.policy.PINS.items():
        if name != patch.name:
            dest = root / stock.DIP.parent / name
            if dest.exists():
                raise ValueError("experimental source collision")
            shutil.copyfile(journal.policy.FIXTURE / name, dest)
            stock.verify(dest, expected, log)

    if any((root / name).exists() for name in journal.policy.ARTIFACTS):
        raise ValueError("build outputs present before compilation")
    makefile = (root / stock.DIP.parent / "Makefile").read_text().replace("\\\n", " ")
    assignment = re.search(r"^OBJS\s*=([^\n]+)$", makefile, re.M)
    if not assignment:
        raise ValueError("missing patched link inputs")
    objects = assignment[1].split()
    expected = {Path(n).name for n in journal.policy.ARTIFACTS if n.startswith(direct.DIP) and n.endswith(".o")}
    if len(objects) != len(expected) or set(objects) != expected:
        raise ValueError("unexpected inputs to the patched link recipe")
    return tuple(objects)


def complete_link(root, toolchain, objects, log, journal, failed):
    """The verified fresh Makefile fixes the ordered inputs and driver arguments."""
    if not isinstance(objects, tuple) or not objects:
        return False
    required = journal.policy.ARTIFACTS - {direct.DIP + "dip-plugin" + ext for ext in (".elf", ".elf.orig")}
    if any(not (root / n).is_file() or not (root / n).stat().st_size for n in required):
        return False
    driver = str(toolchain / "bin/arm-eabi-gcc")
    flags = ("-mcpu=arm926ej-s -mthumb -mthumb-interwork -mbig-endian -nostartfiles -nostdlib "
             "-Wl,-T,link.ld,-Map,dip-plugin.map -Wl,--gc-sections -Wl,-static").split()
    argv = [driver, *flags, *objects, "../cios-lib/cios-lib.a", "-lgcc", "-o", "dip-plugin.elf.orig"]
    lines = log.splitlines()
    links = [i for i, line in enumerate(lines) if line.startswith(driver + " ") and shlex.split(line) == argv]
    if len(links) != 1:
        return False
    before = "\n".join(lines[:links[0]])
    if any(r[3] != "warning" for r in diagnostics(before)) or re.search(r"(?m)^make(?:\[\d+\])?: \*\*\*", before):
        return False
    if failed:
        # Once the final recipe runs, only its range messages and its own
        # failure/exit summaries can accompany an attributable overflow.
        summary = r"make(?:\[\d+\])?: \*\*\* \[(?:[^\]]*: )?dip-plugin\.elf\] Error [1-9]\d*"
        tail = [line for line in lines[links[0]+1:] if line.strip()]
        if not any(re.fullmatch(summary, line) for line in tail):
            return False
        allowed = (summary, r"\S*\bld: .*", r"collect2: (?:error: )?ld returned [1-9]\d* exit status",
                   r"make(?:\[\d+\])?: Leaving directory .+")
        if any(not any(re.fullmatch(expr, line) for expr in allowed) for line in tail):
            return False
    construct = getattr(journal.policy, "record_construction", None)
    if construct and not construct(root, driver, lines, links[0], journal, objects, failed):
        return False
    journal.write("build", "probe", "complete-link-invoked")
    return True


# Severity and cause are derived from the private message. No message text,
# source identifiers from it, or caller-supplied paths cross the collector.
SOURCE_DIAG = re.compile(r"^(.+?\.[A-Za-z]+):(\d+):(?:\d+:)?\s*(fatal error|error|warning):\s*(.*)", re.I)
CAUSE_PATTERNS = (
    ("layout-assertion", r"(?:ipc_extent|pool_extent|pool_alignment|vector_extent|queue_extent|"
                         r"arm_extent|record_stride|commit_extent).*negative"),
    ("unknown-type", r"unknown type|type name"),
    ("undeclared-name", r"undeclared|was not declared"),
    ("missing-include", r"No such file or directory"),
    ("processor-instruction", r"(?:selected )?processor (?:does not|doesn't) support|"
                              r"instruction (?:is )?not supported (?:on|by|in)"),
    ("argument-count", r"too (?:few|many) arguments (?:to|for) (?:function|method)|"
                       r"(?:incorrect|wrong) number of arguments"),
    ("bad-instruction", r"bad instruction|unknown (?:instruction|opcode)|invalid instruction"),
    ("bad-operands", r"operand|immediate value|register expected"),
    ("syntax-error", r"expected|syntax error"),
    ("undefined-reference", r"undefined reference"),
    ("duplicate-definition", r"multiple definition"),
)


def diagnostics(log, diag_files=DIAG_FILES):
    for line in log.splitlines():
        source = SOURCE_DIAG.match(line)
        if source:
            path, number, severity, message = source.groups()
            label = Path(path).name
            label = label if label in diag_files else "other-input"
            stage = "assembler" if path.lower().endswith(".s") else "compile"
            fallback = "other-assembler" if stage == "assembler" else "other-compiler"
        elif re.match(r"^make(?:\[\d+\])?: \*\*\* \[(?:[^\]]*: )?[^\]]+\.o\] Error ", line):
            # Keep an earlier object-target failure visible in an interrupted
            # journal even if make supplied the only error and no outcome follows.
            yield "compile", "other-input", 0, "error", "other-compiler"
            continue
        elif re.match(r"^\S*\b(?:as|gcc|cc1):", line):
            stage = "assembler" if re.match(r"^\S*\bas:", line) else "compile"
            label, number, message = "other-input", 0, line
            severity = "warning" if re.match(r"^\S+: warning:", line) else "error"
            fallback = "other-assembler" if stage == "assembler" else "other-compiler"
        elif re.search(r"undefined reference|multiple definition|^\S*\bld: ", line):
            stage, label, number, severity, message = "link", "ld", 0, "error", line
            fallback = "region-range" if re.search(r"overflowed by|will not fit|overlaps section|is not within region", line) else "other-link"
        else:
            continue
        cause = next((key for key, pat in CAUSE_PATTERNS if re.search(pat, message, re.I)), fallback)
        yield stage, label, int(number), severity.lower().replace(" ", "-"), cause


def build_records(run, root, logfile, journal):
    journal.write("private-digest", run, "build-log", stock.digest(logfile))
    for name in sorted(journal.policy.ARTIFACTS):
        path = root / name
        if path.is_file():
            journal.write("artifact", run, name, path.stat().st_size, stock.digest(path))
    for row in diagnostics(logfile.read_text(errors="replace"), journal.policy.DIAG_FILES):
        journal.write("diagnostic", *row)


def build_outcome(log):
    failures = [row for row in diagnostics(log) if row[3] != "warning"]
    if any(row[-1] == "layout-assertion" for row in failures):
        return "abi-layout-error"
    if any(row[0] in ("compile", "assembler") for row in failures):
        return "compile-error"
    if "undefined reference" in log or re.search(r"(?m)^\S*ld: |collect2: ld returned", log):
        return "incomplete-link"
    if re.search(r"(?m)^(?:\.\./)+stripios dip-plugin\.elf\.orig dip-plugin\.elf$", log):
        return "conversion-error"
    return "build-error"


def partial_objects(root, toolchain, journal):
    # Relocatable sizes help explain overflow; they are never linked spans.
    for name in journal.policy.OBJECTS:
        obj = root / stock.DIP.parent / name
        if not obj.is_file():
            continue
        with (root.parent / "inspection.log").open("ab") as err:
            report = subprocess.check_output([toolchain / "bin/arm-eabi-size", "-A", obj], stderr=err, text=True)
        for section, size in re.findall(r"^([.\w]+)\s+(\d+)\s+\d+\s*$", report, re.M):
            family = next((n for n in SECTIONS | {".comment", ".ARM.attributes"}
                           if section == n or section.startswith(n + ".")), "other")
            journal.write("object", obj.name, family, int(size))


def record_inspection_error(work, run, error, journal):
    path = work / "inspection.log"
    with path.open("a") as out:
        print(error, file=out)
    journal.write("private-digest", run, "inspection", stock.digest(path))
    journal.write("diagnostic", "validation", "inspect", 0, "error", "validation-failed")


def finish(work, journal, outcome):
    if hasattr(journal.policy, "record_construction"):
        journal.write("private-digest", "prepare", "environment", stock.digest(work / "preparation.log"))
    journal.write("outcome", outcome)
    return int(outcome != "linked-review-required")


def measure_pair(work, env, journal, *, stop_at_selector_link=False):
    control = None
    objects = None
    for run in ("control", "probe"):
        root = work / run
        root.mkdir()
        log = work / (run + ".log")
        toolchain = Path(env["DEVKITARM"])
        with log.open("w") as out:
            if run == "probe":
                journal.write("stage", "patch")
                try:
                    objects = integrate(root, work / "inputs.tar", out, journal)
                except stock.ERRORS as exc:
                    print(exc, file=out, flush=True)
                    build_records(run, root, log, journal)
                    journal.write("diagnostic", "validation", "integration.patch", 0, "error", "validation-failed")
                    return finish(work, journal, "patch-error")
            journal.write("stage", run)
            try:
                if run == "control":
                    stock.build(root, work / "inputs.tar", env, out)
                else:
                    stock.compile_extraction(root, env, out)
            except subprocess.CalledProcessError:
                out.flush()
                build_records(run, root, log, journal)
                build_log = log.read_text(errors="replace")
                outcome = build_outcome(build_log)
                if run == "probe":
                    evidence = []
                    complete = complete_link(root, toolchain, objects, build_log, journal, failed=True)
                    try:
                        evidence = overflow(build_log, root / stock.DIP.with_suffix(".map"), journal)
                    except OverflowUnresolved:
                        if outcome not in ("compile-error", "abi-layout-error"):
                            outcome = "overflow-evidence-unresolved"
                    if evidence and outcome not in ("compile-error", "abi-layout-error"):
                        outcome = "overflow-evidence-unresolved"
                    try:
                        partial_objects(root, toolchain, journal)
                    except stock.ERRORS as exc:
                        record_inspection_error(work, run, exc, journal)
                    else:
                        if evidence and complete and outcome == "overflow-evidence-unresolved":
                            for row in evidence:
                                journal.write("overflow", *row)
                            outcome = "region-overflow"
                return finish(work, journal, outcome)
        # An incomplete inventory, converted ELF alone or unreconciled map
        # cannot produce a valid modified measurement.
        verify_recipes = hasattr(journal.policy, "record_construction")
        if not verify_recipes:
            journal.write("build", run, "recipes-completed")
            if (root / stock.DIP.with_suffix(".elf.orig")).is_file():
                journal.write("build", run, "original-linked")
        try:
            build_records(run, root, log, journal)
            stock.inventory(root, work)
            if run == "probe" and not complete_link(root, toolchain, objects, log.read_text(errors="replace"),
                                                    journal, failed=False):
                raise ValueError("complete patched link invocation unconfirmed")
            if verify_recipes:
                journal.write("build", run, "recipes-completed")
                journal.write("build", run, "original-linked")
            if run == "probe" and stop_at_selector_link:
                return finish(work, journal, "linked-inspection-unresolved")
            journal.write("stage", "inspect")
            control = inspect(root, toolchain, journal, control)
        except (KeyError, *stock.ERRORS) as exc:
            if run == "control":
                raise
            record_inspection_error(work, run, exc, journal)
            return finish(work, journal, "linked-inspection-unresolved")
    journal.write("stage", "finished")
    return finish(work, journal, "linked-review-required")


def main(policy=direct, *, stop_at_selector_link=False):
    if os.geteuid() == 0:
        raise ValueError("run unprivileged")
    work, source, archive = (Path(os.environ[n]).resolve() for n in ("WORK_DIR", "D2X_REPO", "R32_ARCHIVE"))
    installed = Path(os.environ["DEVKITARM"]).resolve() if os.environ.get("DEVKITARM") else None
    stock.validate_work_path(work, source, archive, installed)
    os.umask(0o022)
    work.mkdir()
    # Hosted approval/provisioning evidence is created before prepare().
    external = os.environ.get("SIZING_JOURNAL_DIR")
    journal = Journal((Path(external) if external else work) / "sizing.jsonl", policy)
    return prepare_and_measure(work, source, archive, installed, journal, stop_at_selector_link=stop_at_selector_link)


def prepare_and_measure(work, source, archive, installed, journal, *, stop_at_selector_link, measure=None):
    stage = "inputs"
    try:
        with (work / "preparation.log").open("w") as log:
            journal.write("stage", stage)
            verify_fixture(journal.policy.FIXTURE, log, journal)
            stage = "prepare"
            journal.write("stage", stage)
            env = stock.prepare(work, source, archive, installed, log)
            journal.write("revision", "d2x", stock.REV)
            journal.write("check", "source-tar", stock.SOURCE_HASH)
            journal.write("check", "r32", stock.R32_HASH)
        versions = (work / "preparation.log").read_text()
        for tool, prefix in (("gcc", "arm-eabi-gcc (devkitARM release 32)"),
                             ("ld", "GNU ld (GNU Binutils)"), ("make", "GNU Make"),
                             ("python", "Python")):
            found = re.search("^" + re.escape(prefix) + r" ([0-9.]+)$", versions, re.M)
            if not found:
                raise ValueError("missing resolved version for " + tool)
            journal.write("tool", tool, found[1])
        stage = "inspect"
        if measure is not None:
            return measure(work, env, journal)
        return measure_pair(work, env, journal, stop_at_selector_link=stop_at_selector_link)
    except ControlMismatch as exc:
        record_inspection_error(work, "control", exc, journal)
        return finish(work, journal, "control-mismatch")
    except (KeyError, *stock.ERRORS) as exc:
        with (work / "preparation.log").open("a") as out:
            print(exc, file=out)
        journal.write("diagnostic", "validation", stage, 0, "error", "validation-failed")
        return finish(work, journal, "input-error" if stage in ("inputs", "prepare") else "invalid-evidence")
    finally:
        if not hasattr(journal.policy, "record_construction"):
            journal.write("private-digest", "prepare", "environment", stock.digest(work / "preparation.log"))


if __name__ == "__main__":
    sys.exit(main())
