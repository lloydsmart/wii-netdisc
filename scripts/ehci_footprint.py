"""One stock/replacement EHCI pair inside the ADR 0014 isolated runner."""

import hashlib
from pathlib import Path
import shlex
import struct
import subprocess
import zipfile

from . import attribution_reproduction as repro
from . import experimental_dip_inspect as inspect
from . import rebalance_layout as layout
from . import rebalance_pair as pairs
from . import stock_dip_build as stock
from .attribution_archive import (
    Archive,
    LinkInputs,
    bind_archive_references,
    selection_evidence,
    verify_archive_references,
    verify_common_allocations,
    verify_linked_common,
)
from .attribution_elf import Elf
from .attribution_map import LinkMap
from .dip_footprint import measure, plain_text
from .ehci_experiment import check, inventory_digest, output, record, source

REGIONS = {"table": (0, 0x4000), "exe": (0x13780000, 0x13785000), "ram": (0x13785000, 0x137A9000)}
EHCI = Path("source/ehci-module")
BASE = "ehci-module"
REMOVED = {
    "WBFS_OpenDisc",
    "WBFS_Read",
    "wbfs_open_hd",
    "wbfs_open_disc",
    "wbfs_disc_read",
    "USBStorage_Init",
    "USBStorage_Umount",
    "USBStorage_Get_Capacity",
    "USBStorage_Read_Sectors",
    "USBStorage_Write_Sectors",
    "USBStorage_Read_Stress",
}
SHARED = {
    "EHCI_Loop",
    "EHCI_Init",
    "ehci_discover",
    "ehci_release_ports",
    "ehci_open_device",
    "ehci_control_message",
    "ehci_bulk_message",
    "SDHC_Ioctlv",
    "Timer_Sleep",
}
RETAINED = SHARED | {
    "nd_ios_tick",
    "nd_ios_dispatch",
    "nd_net_connect",
    "nbd_negotiate",
    "nbd_read",
}


def dipp(plan, inputs):
    ids = {}
    reference = (inputs / "reference.app").read_bytes()
    archive = inputs / "d2x-v11-beta3.zip"
    check(stock.digest(archive) == plan["inputs"][archive.name], "upstream release identity")
    with zipfile.ZipFile(archive) as release:
        candidates = [info for info in release.infolist() if Path(info.filename).name == "DIPP.app"]
        check(
            len(candidates) == 1
            and candidates[0].filename == plan["reference_member"]
            and candidates[0].file_size == plan["reference_bytes"],
            "independently identified release module",
        )
        check(
            release.read(candidates[0]) == reference,
            "reference differs from original Wii release member",
        )
    for name in ("reference", "stock", "replacement"):
        p = inputs / (name + ".app")
        sha = stock.digest(p)
        check(
            p.stat().st_size == plan["reference_bytes"]
            and sha == plan["inputs"][p.name]
            and p.read_bytes() == reference,
            "stock DIPP bytes",
        )
        ids[name] = [len(reference), sha]
    return {
        "origin": plan["reference_origin"],
        "member": plan["reference_member"],
        "archive_sha256": plan["inputs"][archive.name],
        "modules": ids,
    }


def object_order(trace, driver):
    links = []
    for line in trace.splitlines():
        if line.startswith(str(driver) + " "):
            words = shlex.split(line)
            if "-nostdlib" in words:
                links.append(words)
    check(len(links) == 1, "one EHCI driver link")
    words = links[0]
    names = [w for w in words if w.endswith(".o")]
    expected = [
        str(driver),
        *repro.ARCH,
        "-nostartfiles",
        "-nostdlib",
        "-Wl,-T,link.ld,-Map,ehci-module.map",
        "-Wl,--gc-sections",
        "-Wl,-static",
        *names,
        repro.LIB,
        "-lgcc",
        "-o",
        "ehci-module.elf.orig",
    ]
    check(
        names and len(names) == len(set(names)) and words == expected,
        "ordered original EHCI link recipe",
    )
    return names


def recipe(toolchain, names):
    driver = str(toolchain / "bin/arm-eabi-gcc")
    flags = [
        *repro.ARCH,
        "-I.",
        "-Itinyehci",
        "-I../cios-lib",
        "-fomit-frame-pointer",
        "-Os",
        "-Wall",
        "-Wstrict-prototypes",
        "-ffunction-sections",
        "-Wno-address-of-packed-member",
        "-Wno-builtin-macro-redefined",
        '-D__TIME__="21:10:01"',
        '-D__DATE__="Mar 22 2025"',
    ]
    rows = []
    for name in names:
        src = Path(name).with_suffix(".c").name
        opts = []
        if name == "start.o":
            src = "start.s"
            opts = ["-D_LANGUAGE_ASSEMBLY", "-c", "-x", "assembler-with-cpp"]
        elif name == "sdhc_local.o":
            opts = ["-DND_EHCI_SD_ONLY", "-c"]
        elif name == "sdio_local.o":
            opts = ["-ffreestanding", "-fno-builtin", "-c"]
        else:
            opts = (
                ["-std=gnu99"] if name in ("nd_arena.o", "nd_ios.o", "nd_net.o", "nbd.o") else []
            ) + ["-c"]
        rows.append([driver, *flags, *opts, "-o", name, src])
    return rows


def trace_inputs(root, tools, trace, names, failed):
    lines = trace.splitlines()
    lib_start = "$ make --trace -C source/cios-lib ARFLAGS=rcsD"
    module_start = "$ make --trace -C source/ehci-module STRIP=../../stripios"
    check(lines.count(lib_start) == lines.count(module_start) == 1, "build trace scopes")
    first, second = lines.index(lib_start), lines.index(module_start)
    check(
        first < second and lines[first - 1] == "$ g++ stripios_src/main.cpp -o stripios",
        "host converter build",
    )
    lib_body = repro.make_directory_body(lines[first + 1 : second], root / stock.LIB.parent)
    ehci_body = repro.make_directory_body(lines[second + 1 :], root / EHCI)
    prefix = str(tools / "bin") + "/"
    lib_rows = [shlex.split(line) for line in lib_body if line.startswith(prefix)]
    ehci_rows = [shlex.split(line) for line in ehci_body if line.startswith(prefix)]
    ordinary_recipe = repro.lib_recipe(tools)
    ordinary_recipe[-1][1] = "rcsD"
    check(lib_rows == ordinary_recipe, "cios-lib compile/archive order and flags")
    check(ehci_rows[:-1] == recipe(tools, names), "EHCI compile order and flags")
    converter = "../../stripios ehci-module.elf.orig ehci-module.elf"
    check(ehci_body.count(converter) == int(not failed), "single expected converter invocation")
    all_rows = [["g++", "stripios_src/main.cpp", "-o", "stripios"], *lib_rows, *ehci_rows]
    if not failed:
        all_rows.append(shlex.split(converter))
    return all_rows


def resources(elf, image, stack):
    """Separate nested live reservations from occupancy in the original ELF."""
    units = {}
    unit = None
    for s in elf.symbols:
        if s.kind == 4:
            unit = s.name
        if s.kind == 1 and s.size and 0 < s.section < len(elf.sections):
            section = elf.sections[s.section]
            if section.flags & 2:
                check(
                    section.address <= s.value < s.value + s.size <= section.address + section.size,
                    "allocated object outside its ELF section",
                )
                units.setdefault(unit, []).append([s.name, s.value, s.size, section.name])

    def allocation(unit_name, name, size):
        records = [
            r
            for r in units.get(unit_name, [])
            if (r[0] == name or r[0].startswith(name + ".")) and r[2] == size
        ]
        check(
            len(records) == 1 and records[0][3] == ".bss" and records[0][1] % 32 == 0,
            "linked backing " + name,
        )
        return records[0][1]

    arena = allocation("nd_arena.c", "arena", 65536)
    heap = allocation("main.c", "heapspace", 16384)
    children = {
        "controller_dma": (0, 23552),
        "window": (23552, 32768),
        "edge": (56320, 512),
        "worker_stack": (56832, 8192),
        "receive": (65024, 512),
    }
    layout.disjoint([(arena, arena + 65536), (heap, heap + 16384), (stack - 12288, stack)])
    dma = (arena + 4095) & -4096
    # Lengths below are independently checked by the big-endian ILP32 fixture.
    dma_end = dma + 4096 + 8 * 96 + 2 * 96
    check(dma_end <= arena + 23552 and arena + 65024 >= 0x10000000, "controller/receive placement")
    return {
        "image": image,
        "arena": {
            "address": arena,
            "capacity": 65536,
            "slices": {n: [arena + off, extent] for n, (off, extent) in children.items()},
            "dma_first_init_bytes_including_padding": dma_end - arena,
            "allocation_metadata": "external four-byte cursor",
            "quarantine": "same window, edge, receive and stack remain reserved",
        },
        "general_heap": {
            "address": heap,
            "capacity": 16384,
            "known_live": [
                "8-byte controller setup request",
                "timer queue words",
                "conditional USB control bounce",
            ],
            "peak_with_allocator_metadata_and_concurrent_sd": None,
        },
        "stacks": {
            "dispatcher": {"top": stack, "capacity": 12288, "worst_call_depth": None},
            "worker": {"top": arena + 65024, "capacity": 8192, "worst_call_depth": None},
        },
        "state_objects": {
            unit: units.get(unit, [])
            for unit in ("loop.c", "nd_ios.c", "nd_net.c", "nd_arena.c", "timer.c")
        },
        "ipc_bookkeeping": {
            "location": "within the linked nd_ios.c provider object",
            "pending_records": 1,
            "immediate_records": 2,
            "bytes_per_record_ilp32": 80,
            "canonical_line_extents_per_record": 9,
            "record_bytes_within_provider_ilp32": 240,
            "source_provider_bytes_ilp32": 428,
            "source_provider_growth_ilp32": 184,
            "additional_allocation_on_quarantine": 0,
        },
        "saved_profile": {"payload_bytes": 236, "reserved_bytes_including_padding": 256},
        "completion_wake": {
            "public_queue_slots_per_notification": 1,
            "additional_static_bytes": 0,
            "additional_kernel_objects": 0,
        },
        "external": {
            "wfs_loans": 1,
            "pending_destination_bytes_max": 32768,
            "worker_threads": 1,
            "network_socket": 1,
            "network_rm_handles_max": 2,
            "worker_mailboxes": 4,
            "provider_timers": 4,
            "kernel_queue_timer_socket_bytes": None,
            "caller_cache_visibility": None,
        },
        "review": "Null bounds require independent evidence before a static-fit verdict.",
    }


def matched_inputs(ordinary_bytes, loose, objects):
    # equivalent_key checks loose-object equality, member order and symbol
    # index integrity per build. Retain the exact key for the pair comparison.
    ordinary = Archive(ordinary_bytes).equivalent_key(repro.LIB_ORDER, loose)
    common = {name: objects[name].data for name in ("main.o", "start.o")}
    members, index = ordinary
    evidence = {
        "ordinary_archive_sha256": hashlib.sha256(ordinary_bytes).hexdigest(),
        "ordered_ordinary_members": [
            [name, len(data), hashlib.sha256(data).hexdigest()] for name, data in members
        ],
        "ordinary_archive_index": index,
        "unchanged_ehci_objects": {
            name: hashlib.sha256(data).hexdigest() for name, data in common.items()
        },
    }
    if "sdhc_local.o" in objects:
        evidence["ehci_private_sd"] = {}
        for private, shared in (("sdhc_local.o", "sdhc_server.o"), ("sdio_local.o", "sdio.o")):
            data = objects[private].data
            check(data != loose[shared].data, "EHCI-private SD object equals ordinary SD")
            evidence["ehci_private_sd"][private] = hashlib.sha256(data).hexdigest()
    return (ordinary_bytes, ordinary, common), evidence


def compare_matched_inputs(stock_key, replacement_key, out):
    stock_archive, (stock_members, stock_index), stock_objects = stock_key
    new_archive, (new_members, new_index), new_objects = replacement_key
    agreement = {
        "ordinary_archive_bytes": stock_archive == new_archive,
        "ordinary_archive_member_order_and_bytes": stock_members == new_members,
        "ordinary_archive_symbol_index": stock_index == new_index,
        "common_ehci_object_bytes": stock_objects == new_objects,
    }
    record(out / "matched-inputs.json", agreement)
    check(all(agreement.values()), "stock/replacement ordinary archive or common objects differ")


def verify_stack(side, top, ram, start, link_map):
    size = 12288
    base = top - size
    # The stock script ends .bss at ALIGN(4). Its .ios_bss input has
    # sh_addralign 1. Keep the replacement's eight-byte stack check.
    alignment = 4 if side == "stock" else 8
    check(
        top % alignment == 0 and ram.virtual <= base and top == ram.virtual + ram.memsz,
        "startup stack bounds",
    )
    (section,) = [s for s in start.sections if s.name == ".ios_bss"]
    check(
        (section.kind, section.flags, section.size) == (8, 2, size)
        and section.align > 0
        and base % section.align == 0,
        "startup stack input",
    )
    rows = [r for r in link_map.inputs if r.name == ".ios_bss"]
    check(
        len(rows) == 1
        and rows[0].input_size_known
        and rows[0].size_before_relaxing is None
        and (rows[0].path, rows[0].output, rows[0].address, rows[0].size)
        == ("start.o", ".bss", base, size),
        "kept startup stack",
    )


def inspect_link(root, env, dist, trace, failed, side, out):
    directory = root / EHCI
    tools = Path(env["DEVKITARM"])
    driver = tools / "bin/arm-eabi-gcc"
    names = object_order(trace, driver)
    common = ["loop.o", "main.o", "start.o", "tinyehci.o", "usb_os.o"]
    expected = common + (
        ["wbfs.o"]
        if side == "stock"
        else ["sdhc_local.o", "sdio_local.o", "nd_arena.o", "nd_ios.o", "nd_net.o", "nbd.o"]
    )
    check(names == expected, "production object inventory")
    inspection_tools = {}
    runtimes = repro.resolve_tools(
        out, dist, {side: directory}, extra_programs=("objdump",), inspection=inspection_tools
    )
    check(side in runtimes, "unresolved compiler runtime")
    runtime, pin = runtimes[side]
    check(stock.digest(runtime) == pin, "compiler runtime selection")
    map_path = directory / (BASE + ".map")
    raw = plain_text(map_path.read_bytes())
    link_map = LinkMap(raw, REGIONS, strict_fills=True)
    libs = {repro.LIB: root / stock.LIB, str(runtime): runtime}
    ordered = LinkInputs(directory, names, libs, link_map.loads, runtime_known=True)
    ordered.verify_order()
    bound = bind_archive_references(link_map, ordered.input_name, libs)
    bound.check_unique_placements()
    bound.require_complete()
    verify_archive_references(bound, ordered.input_name, libs)
    archives = {name: Archive(path.read_bytes()) for name, path in libs.items()}
    loose = {n: Elf((root / stock.LIB.parent / n).read_bytes()) for n in repro.LIB_ORDER}
    objects = {n: Elf((directory / n).read_bytes()) for n in names}
    key, ordinary_evidence = matched_inputs(libs[repro.LIB].read_bytes(), loose, objects)
    selected = selection_evidence(bound, objects, archives)
    if side == "replacement":
        check(
            not any(f"{repro.LIB}({n})" in selected for n in ("sdhc_server.o", "sdio.o")),
            "replacement selected the ordinary SD implementation",
        )
    common_storage = verify_common_allocations(
        bound, objects | selected, objects | selected, archives, loose_owners=set(objects)
    )
    pairs.verify_placements(map_path, bound, objects | selected, selected, REGIONS, failed)
    recipes = trace_inputs(root, tools, trace, names, failed)
    inputs = {n: stock.digest(directory / n) for n in names}
    inputs.update({n: stock.digest(p) for n, p in libs.items()})
    info = dict(
        matched_inputs=ordinary_evidence,
        recipes=recipes,
        link_order=names + list(libs),
        inputs=inputs,
        archive_members={n: [m.name for m in lib.members] for n, lib in archives.items()},
        selected=list(selected),
        map_hash=stock.digest(map_path),
        converter=stock.digest(root / "stripios"),
        inspection_tools=inspection_tools,
    )
    with (out / (side + "-references.txt")).open("x") as log:
        for path in [*(directory / n for n in names), *libs.values()]:
            stock.command([tools / "bin/arm-eabi-objdump", "-dr", path], log, env=env)
    if failed:
        witness = repro.Witness()
        reports = inspect.overflow(trace, map_path, witness, REGIONS)
        check(reports, "failed link without corroborated overflow")
        return dict(info, overflow=reports, diagnostics=witness.rows), key
    original = directory / (BASE + ".elf.orig")
    converted = directory / (BASE + ".elf")
    with (out / (side + "-layout.txt")).open("x") as log:
        measure(original, map_path, log, regions=REGIONS)
        stock.command([tools / "bin/arm-eabi-readelf", "-hAlWS", original], log, env=env)
        stock.command([tools / "bin/arm-eabi-objdump", "-dz", original], log, env=env)
    elf = Elf(original.read_bytes(), kind=2)
    flags = struct.unpack_from(">I", elf.data, 36)[0]
    check(flags >> 24 == 5 and not flags & 0x00800000, "ARM EABI5 big-endian instruction encoding")
    info["original_elf_flags"] = flags
    entry, loads, ranges, note = layout.converted_headers(elf.data, converted.read_bytes(), REGIONS)
    verify_linked_common(elf, common_storage)
    ledger = layout.contributions(elf, bound, loads, string_inputs=objects | selected)
    stack = struct.unpack(">13I", note)[-1]
    check(
        struct.unpack(">13I", note)
        == (0, 40, 6, 11, 4, 9, entry, 125, 0x48, 126, 12288, 127, stack),
        "EHCI NOTE",
    )
    symbols = {s.name: s for s in elf.symbols if s.section and s.name}
    for name, addr in (
        ("_start", entry),
        ("ios_thread_stack", stack),
        ("ios_thread_stack_start", stack - 12288),
        ("ios_info_table", 0),
    ):
        check(symbols[name].value == addr, "ELF startup symbol")
        layout.mapped_symbol(raw, name, addr)
    check(entry == REGIONS["exe"][0], "EHCI entry")
    verify_stack(side, stack, loads[2], objects["start.o"], bound)
    # Non-inlined anchors complement instruction review. A missing anchor stays inconclusive.
    if side == "stock":
        check(SHARED | REMOVED <= symbols.keys(), "stock path inventory")
    else:
        controller = symbols["_ehci"]
        check(
            controller.size == 256 and controller.value % 8 == 0,
            "replacement controller state layout",
        )
        for function in ("sdio_ReadSectors", "sdio_WriteSectors"):
            check(
                any(
                    r.path == "sdio_local.o"
                    and r.name == ".text." + function
                    and r.output == ".text"
                    and r.size
                    for r in bound.inputs
                ),
                "replacement SD retry path",
            )
        info["live_resources"] = resources(elf, stock.digest(converted), stack)
        check(
            not REMOVED.intersection(symbols) and RETAINED <= symbols.keys(),
            "retained/removed path inventory",
        )
    info["local_storage_anchors"] = {
        name: symbols[name].value for name in sorted(REMOVED) if name in symbols
    }
    # Files and disassembly remain alongside this manifest for human review.
    info["linker_script"] = stock.digest(directory / "link.ld")
    return dict(
        info,
        ranges=ranges,
        ledger=ledger,
        entry=entry,
        stack=[stack - 12288, stack],
        note=note.hex(),
        ordinary_loads=[p._asdict() for p in loads[1:]],
        original=stock.digest(original),
        converted=stock.digest(converted),
        reachability_anchors={
            name: symbols[name].value for name in sorted(RETAINED) if name in symbols
        },
        occupancy={
            role: {"bytes": load.memsz, "margin": REGIONS[role][1] - (load.virtual + load.memsz)}
            for role, load in zip(("exe", "ram"), loads[1:], strict=True)
        },
    ), key


def compare(stock_image, replacement):
    result = {}
    for space in ("physical", "virtual"):
        by_role = {}
        for role in ("exe", "ram"):

            def pages(image):
                first, end = image["ranges"][space]["pages"][role]
                return set(range(first, end, 4096))

            by_role[role] = sorted(pages(replacement) - pages(stock_image))
        result[space] = by_role
    return result


def run(plan, inputs, out):
    dist = inputs / "r32.tar.gz"
    status = {
        "stage": "DIPP input comparison",
        "evidence": "inconclusive",
        "interpretation": "independent review required",
    }
    try:
        record(out / "dipp-before.json", dipp(plan, inputs))
        status["stage"] = "verified toolchain extraction"
        # The outer container supplies the approved offline host environment.
        subprocess.run(["tar", "-xzf", dist, "-C", out], check=True)
        tools = out / "devkitARM"
        env = {
            "DEVKITARM": str(tools),
            "PATH": "/usr/bin:/bin",
            "TZ": "UTC",
            "LC_ALL": "C",
            "TMPDIR": "/tmp",
            "SOURCE_DATE_EPOCH": stock.EPOCH,
        }
        images = {}
        control_key = None
        for side in ("stock", "replacement"):
            status["stage"] = f"{side} source verification"
            root = out / side
            initial = source(root, inputs, plan, replacement=side == "replacement")
            check(
                inventory_digest(initial) == plan["build_inputs"][side],
                "prepared link source manifest",
            )
            record(out / (side + "-source.json"), initial)
            log_path = out / (side + "-build.txt")
            failed = False
            with log_path.open("x") as log:
                if side == "stock":
                    status["stage"] = "stock compiler and host dependency checks"
                    stock.check_programs(tools, env, log)
                    check(
                        output(tools / "bin/arm-eabi-gcc", "-dumpmachine", env=env) == "arm-eabi",
                        "target compiler triple",
                    )
                status["stage"] = f"{side} converter and cios-lib build"
                stock.command(
                    ["g++", "stripios_src/main.cpp", "-o", "stripios"], log, cwd=root, env=env
                )
                check(
                    stock.digest(root / "stripios") == plan["converter_sha256"],
                    "converter identity",
                )
                # r32 ar records wall-clock timestamps with the upstream default.
                # Its D modifier makes whole-archive equality reproducible.
                stock.command(
                    ["make", "--trace", "-C", "source/cios-lib", "ARFLAGS=rcsD"],
                    log,
                    cwd=root,
                    env=env,
                )
                try:
                    status["stage"] = f"{side} EHCI build"
                    stock.command(
                        ["make", "--trace", "-C", str(EHCI), "STRIP=../../stripios"],
                        log,
                        cwd=root,
                        env=env,
                    )
                except subprocess.CalledProcessError:
                    failed = True
            status["stage"] = f"{side} source and link reconciliation"
            check(
                all(stock.digest(root / n) == identity[1] for n, identity in initial.items()),
                "build changed source inputs",
            )
            script = (root / EHCI / "link.ld").read_bytes()
            check(
                output("git", "hash-object", "--stdin", input=script.decode())
                == "63d2afaf75fb746ac32930bfcf2b8107d516d4a1",
                "original EHCI linker script",
            )
            image, key = inspect_link(root, env, dist, log_path.read_text(), failed, side, out)
            record(out / (side + "-image.json"), image)
            images[side] = image
            if side == "stock":
                control_key = key
            else:
                status["stage"] = "matched ordinary archive and common object comparison"
                compare_matched_inputs(control_key, key, out)
            if failed:
                status.update(evidence="corroborated link overflow", side=side)
                raise ValueError(f"{side} link overflow")
        status["stage"] = "matched page comparison"
        pages = compare(images["stock"], images["replacement"])
        record(
            out / "comparison.json",
            {
                "added_pages": pages,
                "assessment": "awaiting independent interpretation",
                "review": "instruction paths and simultaneous live-resource bounds require independent interpretation",
            },
        )
        if any(p for roles in pages.values() for p in roles.values()):
            status["evidence"] = "observed additional LOAD pages"
            raise ValueError("new occupied pages")
        status.update(
            stage="independent path and live resource review", evidence="matched pair collected"
        )
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        struct.error,
        subprocess.CalledProcessError,
    ) as exc:
        status["reason"] = str(exc)
        raise
    finally:
        try:
            record(out / "dipp-after.json", dipp(plan, inputs))
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            status.update(
                stage="final DIPP input comparison", evidence="inconclusive", reason=str(exc)
            )
            raise
        finally:
            record(out / "collection-status.json", status)
