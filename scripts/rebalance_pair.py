"""One private ADR 0013 pair, using the historical extraction, recipes and input witnesses."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import traceback

from . import attribution_reproduction as repro
from . import experimental_dip_inspect as inspect
from . import rebalance_layout as layout
from .attribution_archive import Archive, LinkInputs, bind_archive_references, selection_evidence, verify_archive_references, verify_common_allocations
from .attribution_elf import Elf, require
from .attribution_map import LinkMap, validate_contributions
from .dip_footprint import EXPECTED_REGION, REGIONS, plain_text
from .experimental_dip_flow import sequential

paired, selector, stock = repro.paired, repro.selector, repro.stock
MERGED_METADATA = {".comment": (1, 0x30), ".ARM.attributes": (0x70000003, 0)}
LINKER = stock.DIP.parent/"link.ld"
PREIMAGE = "3f55779ff848e5330dc99a9720bd8bb9432ed4b6a8d6e31969aff4806d1d0055"
POSTIMAGE = "0d6a07e22e6d264027b7cacd33f75e51e5c9f3b37bb19e80ae5468ab139a884e"
FIXTURE_HASH = "b1e3020aea5ee098e1d540ff04738a04d76935e130b2130148fb1884aa8c91cd"
# Each old byte string includes its original line ending. No reserialisation.
EDITS = (
    (b"exe(rwx)\t: ORIGIN = 0x13800000, LENGTH = 0x2000\r\n",
     b"exe(rwx)\t: ORIGIN = 0x13800000, LENGTH = 0x3000\r\n"),
    (b"ram(rw)\t\t: ORIGIN = 0x13802000, LENGTH = 0x40000\r\n",
     b"ram(rw)\t\t: ORIGIN = 0x13803000, LENGTH = 0x3f000\r\n"),
    (b"__ram_start_phys__\t\t= 0x13802000;\r\n", b"__ram_start_phys__\t\t= 0x13803000;\r\n"),
)


def change_script(data):
    require(hashlib.sha256(data).hexdigest() == PREIMAGE)
    for old, new in EDITS:
        require(data.count(old) == 1)
        data = data.replace(old, new)
    require(hashlib.sha256(data).hexdigest() == POSTIMAGE)
    return data


def prepare_source(root, work, log, journal):
    inputs = work/"inputs.tar"
    probe = root.name == "probe"
    if probe:
        require(paired.integrate(root, inputs, log, journal) == tuple(repro.OBJECTS))
        path = root/LINKER
        original_stat = path.stat()
        path.write_bytes(change_script(path.read_bytes()))
        os.utime(path, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
    else:
        stock.command(["tar", "-xf", inputs], log, cwd=root)
    replacements = {**selector.PATCHED, "link.ld": POSTIMAGE} if probe else {}
    repro.verify_source_tree(root, inputs, replacements, extra_files={"integration.patch"} if probe else set())
    require(stock.digest(root/LINKER) == (POSTIMAGE if probe else PREIMAGE))
    if probe:
        marker = b"s32 WBFS_Read("
        old, new = [(work/side/stock.DIP.parent/"wbfs.c").read_bytes() for side in ("control", "probe")]
        require(old.count(marker) == new.count(marker) == 1 and old.partition(marker)[2] == new.partition(marker)[2])


def check_attempted_map(path, bound, regions, *, failed=True, metadata_inputs=None):
    bound.require_complete()
    ranges = inspect.attempted_ranges(path, regions)
    if failed:
        # A failed link has no final ELF to corroborate the claimed occupied spans.
        for section, (low, high) in ranges.items():
            layout.section_ledger(bound, section, low, high)
    # attempted_ranges returns only measured outputs. Even an omitted, empty
    # output must account for any occupied input or fill attributed to it.
    extras = [(r.output, r.address, r.size, r.size_before_relaxing is None) for r in bound.inputs
              if r.size and r.output != "discarded" and r.output not in ranges]
    extras.extend((section, address, size, False) for section, fills in bound.output_fills.items()
                  if section not in ranges for address, size in fills if size)
    merged_outputs = set()
    for section, address, size, unrelaxed_input in extras:
        (low, high), = bound.output_extents.get(section, ())
        if low <= address < address + size <= high:
            continue
        require(unrelaxed_input and low == 0 < high and section in MERGED_METADATA and metadata_inputs is not None)
        merged_outputs.add(section)

    # ld reports original input extents in these merged outputs. Once ordinary
    # containment fails, every input in that output must follow its convention.
    for output in merged_outputs:
        offset = 0
        for row in bound.inputs:
            if row.output != output:
                continue
            section = metadata_inputs.get((row.path, row.name, row.input_size))
            require(row.name == output and section is not None and
                    (section.kind, section.flags) == MERGED_METADATA[output] and row.address == offset)
            if output == ".ARM.attributes":
                offset += section.size


def verify_placements(path, bound, objects, selected, regions, failed):
    indices, consistent = validate_contributions(bound, objects, selected)
    require(consistent)
    for row in bound.inputs:
        if not row.size or row.output == "discarded":
            continue
        if row.name == "COMMON":
            require(row.output == ".bss" and row.path in objects and
                    any(s.section == 0xfff2 for s in objects[row.path].symbols))
        elif row.linker_veneer:
            require(row.output in (".init", ".text"))
        else:
            matches = indices.get((row.path, row.name, row.input_size))
            require(matches)
            sections = [objects[row.path].sections[i] for i in matches]
            require(all(bool(s.flags & 2) == (row.output in EXPECTED_REGION) for s in sections))
    metadata_inputs = {key: objects[key[0]].sections[matches[0]] for key, matches in indices.items()
                       if key[1] in MERGED_METADATA and len(matches) == 1}
    check_attempted_map(path, bound, regions, failed=failed, metadata_inputs=metadata_inputs)


def verify_link(root, work, trace, side, failed, regions):
    toolchain = work/"devkitARM"
    directory = root/stock.DIP.parent
    actual = repro.inventory(root)
    require(actual == repro.reference()[side])
    rows = repro.ordered_trace(root, toolchain, trace, failed)
    archive_id = repro.actual_archive(root, toolchain, trace)
    inputs = {**actual, str(stock.LIB): archive_id}
    link_digest = selector.link_digest(inputs)
    if side == "selector":
        if archive_id == repro.ARCHIVES[side]:
            require(link_digest == repro.HISTORICAL_LINK)
        require(["private-digest", "probe", "link-inputs", link_digest] in rows)
        for name, pin in repro.CONSTRUCTION.items():
            require(["private-digest", "probe", name, pin] in rows)
    distribution = work.parent/"dip-sizing-inputs/r32.tar.gz"
    inspection = {}
    runtime, pin = repro.resolve_tools(work, distribution, {side: directory}, extra_programs=("objdump",),
                                      inspection=inspection)[side]
    require(stock.digest(runtime) == pin)
    raw = plain_text((root/stock.DIP.with_suffix(".map")).read_bytes())
    link_map = LinkMap(raw, regions, strict_fills=True)
    archives = {repro.LIB: root/stock.LIB, str(runtime): runtime}
    ordered = LinkInputs(directory, repro.OBJECTS, archives, link_map.loads, runtime_known=True)
    ordered.verify_order()
    bound = bind_archive_references(link_map, ordered.input_name, archives)
    bound.check_unique_placements()
    verify_archive_references(bound, ordered.input_name, archives)
    libraries = {name: Archive(path.read_bytes()) for name, path in archives.items()}
    loose = {name: Elf((root/stock.LIB.parent/name).read_bytes()) for name in repro.LIB_ORDER}
    key = libraries[repro.LIB].equivalent_key(repro.LIB_ORDER, loose)
    dip = {name: Elf((directory/name).read_bytes()) for name in repro.OBJECTS}
    selected = selection_evidence(bound, dip, libraries)
    objects = dip | selected
    verify_common_allocations(bound, objects, objects, libraries, loose_owners=set(dip))
    verify_placements(root/stock.DIP.with_suffix(".map"), bound, objects, selected, regions, failed)
    witness = dict(objects=actual, archive=archive_id, historical_archive_identity=repro.ARCHIVES[side],
                   historical_archive_matches=archive_id == repro.ARCHIVES[side],
                   ordered_link_digest=link_digest, map_loads=link_map.loads, inspection=inspection, libgcc=[str(runtime), pin],
                   ordered_inputs=[[name, *inputs[name]] for name in selector.LINK_INPUTS], recipes=rows,
                   members=list(selected), archive_index=libraries[repro.LIB].index)
    return raw, bound, key, witness


def retain_listings(root, toolchain, journal, entry):
    elf = root/stock.DIP.with_suffix(".elf.orig")
    symbols = inspect.list_symbols(inspect.private_listing(root, toolchain, "symbols", ["nm", "-nS"], elf, journal))
    require("_start" in symbols and symbols["_start"][:2] == ("T", entry))
    asm = inspect.disassembly(inspect.private_listing(root, toolchain, "disassembly", ["objdump", "-dz"], elf, journal))
    require(asm.labels.get("_start") == entry and entry in asm.code)
    first = asm.code[entry]
    # Both pinned inputs enter start.s in ARM mode with a straight-line instruction.
    require(first.owner == "_start" and first.mode == "arm" and first.width == 4 and sequential(first))
    with (root.parent/(root.name+"-references.txt")).open("x") as out:
        for name in repro.OBJECTS:
            obj = root/stock.DIP.parent/name
            listing = subprocess.check_output([toolchain/"bin/arm-eabi-objdump", "-drs", obj], text=True)
            out.write(listing)
            banners = re.findall(r"^(.+):[ \t]+file format ([^\s]+)[ \t]*$", listing, re.M)
            require(len(banners) == 1 and banners[0][1] == "elf32-bigarm" and Path(banners[0][0]).name == name)
            require(re.search(r"^Contents of section [^\n]+:\n\s*[0-9a-f]+ (?:[0-9a-f]{2})+", listing, re.M))
            if any(s.executable and s.size for s in Elf(obj.read_bytes()).sections):
                require(re.search(r"^\s*[0-9a-f]+:\s+(?:[0-9a-f]{4,8}\s+)+[a-z][a-z0-9.]*\b", listing, re.M))


def section_changes(current, spans):
    """Explain a span delta arithmetically; its linker/instruction cause still needs review."""
    historical = repro.historical_selector_ranges()
    changes = []
    for role in ("exe", "ram"):
        before = REGIONS[role][0]
        after = layout.REBALANCED[role][0]
        differences = 0
        for name in inspect.SECTION_ORDER[role]:
            old_lo, old_hi = historical[name]
            lo, hi = current[name]
            gap = (lo-after) - (old_lo-before)
            size = (hi-lo) - (old_hi-old_lo)
            changes.append(dict(section=name, gap_change=gap, size_change=size))
            differences += gap+size
            before, after = old_hi, hi
        require(differences == spans[role]-(before-REGIONS[role][0]))
    return changes


def measure(work, env, journal):
    try:
        return measure_extractions(work, env, journal)
    except Exception:
        with (work/"inspection.log").open("a") as out:
            traceback.print_exc(file=out)
        raise


def measure_extractions(work, env, journal):
    toolchain = work/"devkitARM"
    control_key = None
    stock_ram_end = REGIONS["ram"][0] + inspect.STOCK_SPAN["ram"]
    for side, run in repro.SIDES.items():
        root = work/run
        root.mkdir()
        log = work/(run+".log")
        failed = False
        with log.open("x") as out:
            if run == "probe":
                journal.write("stage", "patch")
            prepare_source(root, work, out, journal)
            journal.write("stage", run)
            try:
                stock.compile_extraction(root, env, out)
            except subprocess.CalledProcessError:
                if run == "control":
                    raise
                failed = True
        regions = REGIONS if run == "control" else layout.REBALANCED
        trace = log.read_text()
        paired.build_records(run, root, log, journal)
        replacements = {**selector.PATCHED, "link.ld": POSTIMAGE} if run == "probe" else {}
        repro.verify_source_tree(root, work/"inputs.tar", replacements)
        raw, bound, key, witness = verify_link(root, work, trace, side, failed, regions)
        if run == "control":
            control_key = key
        else:
            require(key == control_key)
            witness["fresh_archive_equivalence"] = True
        with (work/(run+"-inputs.json")).open("x") as out:
            json.dump(witness, out)
        if failed:
            overflow = inspect.overflow(trace, root/stock.DIP.with_suffix(".map"), journal, regions)
            require(overflow)
            for row in overflow:
                journal.write("overflow", *row)
            return paired.finish(work, journal, "region-overflow")
        stock.inventory(root, work)
        original, link_map = (root/stock.DIP.with_suffix(ext) for ext in (".elf.orig", ".map"))
        journal.write("stage", "inspect")
        map_bytes, spans, _, _ = inspect.layout(original, link_map, regions)
        if run == "control":
            inspect.control_identity(stock.digest(original), map_bytes, toolchain, spans, journal)
            control_alignment = layout.original_alignment(original.read_bytes())
        else:
            require(layout.original_alignment(original.read_bytes()) == control_alignment)
        report = layout.inspect_image(root, raw, bound, regions, stock_ram_end)
        retain_listings(root, toolchain, journal, report["startup"]["entry"])
        current = inspect.attempted_ranges(link_map, regions)
        if run == "probe":
            layout.state_origins(root, bound, report["state"]["symbols"])
            report["projection_changes"] = section_changes(current, spans)
        projection = inspect.STOCK_SPAN if run == "control" else {"exe": 8932, "ram": 246976}
        report["regions"] = {name: dict(occupied=n, margin=regions[name][1]-regions[name][0]-n,
                                        delta_from_projection=n-projection[name]) for name,n in spans.items()}
        with (work/(run+"-layout.json")).open("x") as out:
            json.dump(report, out)
    return paired.finish(work, journal, "linked-review-required")
