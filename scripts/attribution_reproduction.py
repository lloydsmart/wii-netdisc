"""Historical witness comparisons and independent reconstruction from each link's scratch inputs."""

from collections import Counter, deque
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tarfile
from types import SimpleNamespace

from . import experimental_dip_build as paired
from . import experimental_dip_inspect as inspect
from . import experimental_selector as selector
from . import stock_dip_build as stock
from .attribution_elf import EvidenceError, Unresolved, require
from .attribution_map import ORIGIN

MEASURED = "e4e47eba2468d4fc9657c1122475fa0e4e04b580"
MANIFEST = stock.ROOT / "research/selector-footprint-inventory.json"
MANIFEST_HASH = "5c8fc74f099a0a6191eaa86ad08ffce5aa666fd5d483e16d1b18b7889bed1d88"
ARCHIVES = {
    "stock": (68818, "c0bb423faee32d808b7c1453a2cad6d910fe9f32dfbdf0d0c7aa7ffa7b6eb1d6"),
    "selector": (68818, "2117b0443e91367cf3982ede131aff0f1a478eace92f720e56628a27b7d7492f"),
}
CONSTRUCTION = dict(zip(selector.OBJECTS, (
    "fe7cd20cf4a5fb4fb7d2b51772feb85beeee16df6b160116f9ddbf3eaa51c54c",
    "1d4819e05dd810f9ef3acaadf743f73832b2cc5f807be083ba62c85726e49a14")))
HISTORICAL_LINK = "20f0a5287dc0aeb20430a7adf230b42b6585f95d74f0128f3c6863300670af04"
PARTIAL_MAP = (27705, "41a29ae86908cb3b0950763c739cf983f274af3b4610a75485bcc8ea33884428")
SIDES = {"stock": "control", "selector": "probe"}
OBJECTS = [Path(p).name for p in selector.LINK_INPUTS[:-1]]
LIB_ORDER = [name + ".o" for name in """direct_syscalls fat_tools ios ipc isfs libc log mem sdhc_server
    sdio stealth str_utils swi_mload syscalls syscalls_dbg timer tools usbstorage vsprintf
    libwbfs/libwbfs libwbfs/rijndael libwbfs/wiidisc""".split()]
ARCH = selector.compile_argv("plugin.o")[1:5]
LIB_START = "$ make --trace -C source/cios-lib"
DIP_START = "$ make --trace -C source/dip-plugin STRIP=../../stripios"
LIB = "../cios-lib/cios-lib.a"


class Witness:
    def __init__(self, policy=selector):
        self.rows = []
        self.policy = policy

    def write(self, *fields):
        self.rows.append(list(fields))


def identity(path):
    require(path.is_file() and path.resolve() == path)
    return path.stat().st_size, stock.digest(path)


def reference():
    require(stock.digest(MANIFEST) == MANIFEST_HASH)
    objects = {s: {} for s in SIDES}
    for path, size, digest, *override in json.loads(MANIFEST.read_bytes()):
        require(path not in objects["stock"] and len(override) in (0, 2))
        objects["stock"][path] = (size, digest)
        objects["selector"][path] = tuple(override or (size, digest))
    require(set(objects["stock"]) == {p for p in selector.ARTIFACTS if p.endswith(".o")})
    return objects


def inventory(root):
    return {str(p.relative_to(root)): identity(p) for p in root.rglob("*.o")}


def source_inputs(work):
    require(stock.digest(work/"inputs.tar") == stock.SOURCE_HASH)
    require(stock.digest(selector.FIXTURE/"integration.patch") == selector.PINS["integration.patch"])
    require(stock.digest(work/"probe/integration.patch") == selector.PINS["integration.patch"])
    observed = set()
    with tarfile.open(work/"inputs.tar", "r:") as source:
        for entry in source:
            if entry.isdir():
                continue
            require(entry.isfile())
            digest = hashlib.sha256(source.extractfile(entry).read()).hexdigest()
            for side in SIDES.values():
                path = work/side/entry.name
                expected = selector.PATCHED.get(path.name, digest) if (
                    side == "probe" and str(Path(entry.name).parent) == "source/dip-plugin") else digest
                require(identity(path)[1] == expected)
            if entry.name in {"source/dip-plugin/"+n for n in selector.PREIMAGES}:
                require(digest == selector.PREIMAGES[Path(entry.name).name])
                observed.add(Path(entry.name).name)
    require(observed == set(selector.PREIMAGES))


def lib_recipe(toolchain):
    driver = str(toolchain/"bin/arm-eabi-gcc")
    flags = ARCH + "-I. -ffreestanding -fno-builtin -ffunction-sections -fomit-frame-pointer -Os -Wall -Wstrict-prototypes".split()
    vectors = []
    for name in LIB_ORDER:
        asm = name in ("direct_syscalls.o", "syscalls.o", "tools.o")
        src = str(Path(name).with_suffix(".s" if asm else ".c"))
        language = ["-D_LANGUAGE_ASSEMBLY", "-c", "-x", "assembler-with-cpp"] if asm else ["-c"]
        vectors.append([driver, *flags, *language, "-o", name, src])
    vectors.append([str(toolchain/"bin/arm-eabi-ar"), "rcs", "cios-lib.a", *LIB_ORDER])
    return vectors


def final_link_positions(lines, toolchain):
    driver = str(toolchain/"bin/arm-eabi-gcc")
    tail = [driver, *ARCH, "-nostartfiles", "-nostdlib", "-Wl,-T,link.ld,-Map,dip-plugin.map",
            "-Wl,--gc-sections", "-Wl,-static", *OBJECTS, LIB, "-lgcc", "-o", "dip-plugin.elf.orig"]
    return [i for i,l in enumerate(lines) if l.startswith(driver+" ") and shlex.split(l) == tail]


def make_directory_body(lines, cwd):
    """Both pinned Makefiles have a single nonrecursive recipe frame per invocation."""
    require(cwd.is_dir() and cwd.resolve() == cwd and len(lines) >= 2)
    marker = re.fullmatch(r"(make(?:\[\d+\])?): Entering directory '([^']+)'", lines[0])
    require(marker and marker[2] == str(cwd) and lines[-1] == f"{marker[1]}: Leaving directory '{cwd}'")
    body = lines[1:-1]
    require(not any(re.match(r"^make(?:\[\d+\])?: (?:Entering|Leaving) directory", line) for line in body))
    return body


def actual_archive(root, toolchain, trace):
    lines = trace.splitlines()
    positions = final_link_positions(lines, toolchain)
    if len(positions) != 1 or lines.count(DIP_START) != 1:
        raise Unresolved("unconfirmed actual archive input")
    cwd = root/"source/dip-plugin"
    try:
        body = make_directory_body(lines[lines.index(DIP_START)+1:], cwd)
        require(lines[positions[0]] in body)
    except EvidenceError as exc:
        raise Unresolved("unconfirmed archive link directory") from exc
    path = root/stock.LIB
    require((cwd/LIB).resolve() == path)
    raw = (root/stock.DIP.with_suffix(".map")).read_text()
    loads = (cwd/line[5:].strip() for line in raw.splitlines() if line.startswith("LOAD "))
    if sum(p.is_file() and p.samefile(path) for p in loads) != 1:
        raise Unresolved("unconfirmed mapped archive path")
    return identity(path)


def ordered_trace(root, toolchain, log, failed):
    lines = log.splitlines()
    require(lines.count(LIB_START) == lines.count(DIP_START) == 1)
    start, dip = lines.index(LIB_START), lines.index(DIP_START)
    require(start < dip and start and lines[start-1] == "$ g++ stripios_src/main.cpp -o stripios")
    # Earlier records cover extraction, fixture hashes and the host converter only.
    extraction = "$ tar -xf " + str(root.parent/"inputs.tar")
    patch_prefix = "$ git apply --no-index --unidiff-zero --whitespace=error "
    preamble = [extraction]
    if root.name == "probe":
        preamble.extend([patch_prefix + "--check " + str(root/"integration.patch"),
                         patch_prefix + str(root/"integration.patch")])
    commands = []
    for line in lines[:start-1]:
        if line.startswith("$ "):
            commands.append(line)
        else:
            require(root.name == "probe" and re.fullmatch(r"[0-9a-f]{64}  /[^\n]+ \(\d+ bytes\)", line))
    require(commands == preamble)
    lib_dir, dip_dir = root/stock.LIB.parent, root/stock.DIP.parent
    lib_body = make_directory_body(lines[start+1:dip], lib_dir)
    make_directory_body(lines[dip+1:], dip_dir)
    banners = set()
    for name in [*LIB_ORDER, "cios-lib.a"]:
        action = "AR" if name.endswith(".a") else "CC"
        banners.update((f'echo -e " {action}\\t{name}"', f" {action}\t{name}", f"-e  {action}\t{name}"))
    observed = []
    for line in lib_body:
        if (not line.strip() or line in banners or selector.make_message(line) or
                re.fullmatch(r"Makefile:\d+: update target 'libwbfs/[\w.-]+' due to: [\w./ +\-]+", line)):
            continue
        if re.fullmatch(r"[\w./-]+(?:\.c|\.s):\d+(?::\d+)?: warning: .*", line):
            continue
        # GCC 4.5 also emits context for warnings from the pinned sources.
        if re.fullmatch(r"[\w./-]+\.c: (?:In function '[\w.$]+'|At top level):", line):
            continue
        observed.append(shlex.split(line))
    require(observed == lib_recipe(toolchain))
    driver = str(toolchain/"bin/arm-eabi-gcc")
    links = final_link_positions(lines, toolchain)
    require(len(links) == 1 and selector.dip_compile_trace(driver, lines, links[0], tuple(OBJECTS), failed))
    # The vectors above fix the relative operands. Bind their sources, products and
    # linker script to the same scratch files used for the independent identity checks.
    paths = [lib_dir/argv[-1] for argv in observed[:-1]]
    paths.extend(lib_dir/name for name in LIB_ORDER)
    paths.extend(dip_dir/selector.compile_argv(name)[-1] for name in OBJECTS)
    paths.extend(root/name for name in selector.LINK_INPUTS)
    paths.extend((lib_dir/"Makefile", dip_dir/"Makefile", dip_dir/"link.ld", dip_dir/"dip-plugin.map",
                  root/"stripios_src/main.cpp", root/"stripios"))
    require(all(path.resolve() == path and path.is_file() for path in paths))
    if not failed:
        require(lines[links[0]+1:].count("../../stripios dip-plugin.elf.orig dip-plugin.elf") == 1)
    sink = Witness(selector if root.name == "probe" else SimpleNamespace(ARTIFACTS=selector.ARTIFACTS))
    require(paired.complete_link(root, toolchain, tuple(OBJECTS), log, sink, failed))
    return sink.rows


def historical_overflow(log, path):
    witness = Witness()
    evidence = inspect.overflow(log, path, witness)
    ranges = inspect.attempted_ranges(path)
    ram = ORIGIN + 8192
    expected = {".ios_info_table": (0, 52), ".init": (ORIGIN, ORIGIN+20), ".text": (ORIGIN+32, ORIGIN+8932),
                ".data": (ram, ram+352), ".rodata": (ram+352, ram+852), ".bss": (ram+864, ram+246976)}
    require(ranges == expected)
    expected_rows = [["overflow-report", "exe", ".text", None, None], ["overflow-report", "exe", "region", 740, None],
                     ["overlap", ".data", *expected[".data"], ".text", *expected[".text"]]]
    require(Counter(tuple(r) for r in witness.rows if r[0] in ("overlap", "overflow-report")) ==
            Counter(map(tuple, expected_rows)))
    require(set(evidence) == {("exe", ".text", *ranges[".text"], 740), ("exe", "region", ORIGIN, ORIGIN+8932, 740)})
    return witness.rows + [["overflow", *v] for v in evidence]


def distribution_digest(archive, members, toolchain, path):
    require(path.is_absolute() and path.is_relative_to(toolchain))
    # Resolve the driver's spelling through the distribution as well as the extraction.
    # Hashing only the destination of a substituted symlink would bless a different multilib.
    pending = deque(path.relative_to(toolchain).parts)
    current = toolchain
    hops = 0
    while pending:
        part = pending.popleft()
        if part == "..":
            require(current != toolchain)
            current = current.parent
            continue
        current /= part
        entry = members.get(str(current.relative_to(toolchain.parent)))
        if entry is not None and entry.issym():
            target = Path(entry.linkname)
            require(not target.is_absolute() and current.is_symlink() and current.readlink() == target)
            hops += 1
            require(hops <= 40)
            current = current.parent
            pending.extendleft(reversed(target.parts))
        else:
            require(not current.is_symlink())
    require(current == path.resolve(strict=True))
    entry = members[str(current.relative_to(toolchain.parent))]
    require(entry.isfile() or entry.islnk())
    with archive.extractfile(entry) as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def resolve_tools(work, distribution, directories):
    """Recheck the measured driver and its helpers before trusting its two runtime selections."""
    require(stock.digest(distribution) == stock.R32_HASH)
    toolchain = work/"devkitARM"
    env = {"DEVKITARM": str(toolchain), "PATH": os.environ["PATH"], "LC_ALL": "C", "TZ": "UTC",
           "TMPDIR": str(work), "SOURCE_DATE_EPOCH": stock.EPOCH}
    driver = toolchain/"bin/arm-eabi-gcc"
    programs = [toolchain/("bin/arm-eabi-"+name) for name in ("gcc", "ar", "nm", "size", "as", "ld", "readelf")]
    with tarfile.open(distribution, "r:gz") as archive:
        members = {m.name.removeprefix("./"): m for m in archive.getmembers()}
        verified = set()

        def verify(path):
            if path not in verified:
                require(distribution_digest(archive, members, toolchain, path) == stock.digest(path))
                verified.add(path)

        for program in programs:
            verify(program)
        for name in ("cc1", "collect2", "as", "ld"):
            resolved = subprocess.check_output([driver, "-print-prog-name="+name], env=env, text=True).strip()
            path = Path(resolved)
            candidates = ([toolchain/"libexec/gcc/arm-eabi/4.5.1"/name] if name in ("cc1","collect2") else
                          [toolchain/"bin"/("arm-eabi-"+name), toolchain/"arm-eabi/bin"/name])
            require(any(p.is_file() and path.samefile(p) for p in candidates))
            verify(path)
        for program, version in ((driver, "arm-eabi-gcc (devkitARM release 32) 4.5.1"),
                                 (toolchain/"bin/arm-eabi-ld", "GNU ld (GNU Binutils) 2.20.1.20100303")):
            require(subprocess.check_output([program, "--version"], env=env, text=True).splitlines()[0] == version)
        runtimes = {}
        for side, directory in directories.items():
            name = subprocess.check_output([driver, *ARCH, "-print-libgcc-file-name"], cwd=directory,
                                           env=env, text=True).strip()
            path = Path(name)
            runtimes[side] = (path, distribution_digest(archive, members, toolchain, path))
    return runtimes
