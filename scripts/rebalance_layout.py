"""Private original/converted image reconciliation for the two ADR 0013 layouts."""

import re
import struct
from typing import NamedTuple

from .attribution_elf import Elf, extent, require, string_bytes
from .dip_footprint import REGIONS
from .experimental_dip_inspect import SECTION_ORDER
from .stock_dip_build import DIP

PAGE = 0x1000
REBALANCED = dict(REGIONS, exe=(0x13800000, 0x13803000), ram=(0x13803000, 0x13842000))
# stripios_src/main.cpp:main at the measured d2x revision, without the optional strip argument.
IOS_FLAGS = 0x00f00000
ELF_HEADER = struct.Struct(">16sHHIIIIIHHHHHH")
PHDR = struct.Struct(">8I")


class Segment(NamedTuple):
    kind: int
    offset: int
    virtual: int
    physical: int
    filesz: int
    memsz: int
    flags: int
    align: int


def disjoint(ranges):
    ranges = sorted(ranges)
    require(all(end <= start for (_, end), (start, _) in zip(ranges, ranges[1:])))


def placements(loads, regions):
    result = {}
    for space in ("virtual", "physical"):
        byte_ranges = {}
        pages = {}
        for name, load in zip(("exe", "ram"), loads, strict=True):
            start = getattr(load, space)
            end = start + load.memsz
            low, high = regions[name]
            byte_ranges[name] = start, end
            pages[name] = start & -PAGE, (end + PAGE - 1) & -PAGE
            require(low <= start < end <= high and low <= pages[name][0] < pages[name][1] <= high)
        disjoint(byte_ranges.values())
        disjoint(pages.values())
        result[space] = dict(bytes=byte_ranges, pages=pages)
    return result


def original_alignment(data):
    header = ELF_HEADER.unpack(extent(data, 0, 52))
    return header[7], [p[7] for p in PHDR.iter_unpack(extent(data, header[5], header[10]*32))]


def converted_headers(original, converted, regions):
    header = ELF_HEADER.unpack(extent(original, 0, 52))
    _, kind, machine, version, entry, phoff, _, _, ehsize, stride, count, *_ = header
    require((kind, machine, version, ehsize, stride, count) == (2, 40, 1, 52, 32, 3))
    require(phoff >= ehsize and phoff % 4 == 0)
    loads = [Segment(*p) for p in PHDR.iter_unpack(extent(original, phoff, count*stride))]
    for name, flags, p in zip(("table", "exe", "ram"), (5, 5, 6), loads, strict=True):
        require(p.kind == 1 and p.flags == flags and p.virtual == p.physical == regions[name][0])
        require(0 < p.filesz <= p.memsz and p.offset >= phoff + count*stride)
        require(p.align > 0 and not p.align & (p.align-1) and (p.offset-p.virtual) % p.align == 0)
        extent(original, p.offset, p.filesz)
    disjoint((p.offset, p.offset+p.filesz) for p in loads)
    table, exe, ram = loads
    require(table.filesz == table.memsz == 52 and exe.filesz == exe.memsz and ram.filesz < ram.memsz)
    placement = placements((exe, ram), regions)
    ident = bytes.fromhex("7f454c46010201610100000000000000")
    require(ELF_HEADER.unpack(extent(converted, 0, 52)) ==
            (ident, 2, 40, 1, entry, 52, 0, 0x606, 52, 32, 5, 0, 0, 0))
    observed = [Segment(*p) for p in PHDR.iter_unpack(extent(converted, 52, 160))]
    metadata = 160 + table.filesz
    expected = [(6, 52, 0, 0, 160, 160, IOS_FLAGS, 4),
                (4, 212, 160, 160, 52, 52, IOS_FLAGS, 4),
                (1, 52, 0, 0, metadata, metadata, IOS_FLAGS, 0x4000)]
    cursor = 212
    for p in loads:
        require(extent(converted, cursor, p.filesz) == extent(original, p.offset, p.filesz))
        if p != table:
            expected.append(p._replace(offset=cursor, align=4, flags=p.flags | IOS_FLAGS))
        cursor += p.filesz
    require(observed == expected and len(converted) == cursor)
    return entry, loads, placement, extent(converted, observed[1].offset, observed[1].filesz)


def mapped_symbol(raw, name, address):
    matches = re.findall(r"^\s*(0x[0-9a-fA-F]+)\s+" + re.escape(name) + r"[ \t]*$", raw, re.M)
    require([int(value, 16) for value in matches] == [address])


def startup(elf, raw_map, link_map, entry, note, ram, high_page):
    words = struct.unpack(">13I", note)
    top = words[-1]
    require(words == (0, 40, 6, 11, 4, 9, entry, 125, 0x48, 126, PAGE, 127, top))
    for name, address, section in (("_start", entry, ".init"), ("ios_info_table", 0, ".ios_info_table"),
                                   ("ios_thread_stack", top, ".bss")):
        symbol, = (s for s in elf.symbols if s.name == name and s.section)
        require(symbol.value == address and elf.sections[symbol.section].name == section)
        mapped_symbol(raw_map, name, address)
        if name == "_start":
            require(entry % 4 == 0 and elf.sections[symbol.section].address == entry and
                    any(lo == 0 and mode == "a" for lo, _, mode in elf.modes(symbol.section)))
    for name, value in (("ios_thread_arg", words[4]), ("ios_thread_priority", words[8]),
                        ("ios_thread_stacksize", words[10])):
        require(all(s.section == 0xfff1 and s.value == value for s in elf.symbols if s.name == name))
    stack = top-PAGE, top
    reservation, = (r for r in link_map.inputs if r.name == ".ios_bss" and r.output == ".bss")
    require((reservation.path, reservation.address, reservation.size) == ("start.o", stack[0], PAGE))
    zero = ram.virtual+ram.filesz, ram.virtual+ram.memsz
    bss, = link_map.bss
    require(zero[0] <= bss[0] <= stack[0] < top == bss[1] == zero[1] and top % 8 == 0)
    return dict(entry=entry, argument=4, priority=0x48, stack=stack, zero_fill=zero, bss=bss,
                high_page=high_page, stack_bytes_in_high_page=max(0, min(top, high_page+PAGE)-max(stack[0], high_page)))


def section_ledger(link_map, section, low, high):
    parts = [(r.address, r.size, r.path, r.name) for r in link_map.inputs
             if r.output == section and not r.empty_interworking_stub]
    parts.extend((a, n, "linker", "fill") for a, n in link_map.output_fills[section])
    cursor = low
    ledger = []
    for address, size, owner, name in sorted(parts):
        require(low <= address <= address+size <= high)
        if size:
            require(address == cursor)
            ledger.append((owner, name, address, size))
            cursor += size
    require(cursor == high)
    return ledger


def verify_string_output(elf, section, link_map, objects):
    # The stock EHCI .rodata consists of unrelaxed SHF_MERGE | SHF_STRINGS
    # byte strings and a trailing alignment fill. Verify each mapped slice.
    require(section.stride == 1)
    data = extent(elf.data, section.offset, section.size)
    rows = [r for r in link_map.inputs if r.output == section.name and r.size]
    require(rows)
    for row in rows:
        require(row.path in objects and row.input_size_known and row.size_before_relaxing is None)
        obj = objects[row.path]
        matches = [s for s in obj.sections if s.name == row.name and s.size == row.size]
        require(len(matches) == 1)
        (source,) = matches
        require((source.kind, source.flags, source.stride) == (1, section.flags, 1))
        payload = extent(obj.data, source.offset, source.size)
        require(
            payload.endswith(b"\0")
            and extent(data, row.address - section.address, row.size) == payload
        )
    for addr, size in link_map.output_fills[section.name]:
        require(not any(extent(data, addr - section.address, size)))


def contributions(elf, link_map, loads, *, string_inputs=None):
    allocated = [s for s in elf.sections if s.flags & 2 and s.size]
    require([s.name for s in allocated] == [n for names in SECTION_ORDER.values() for n in names])
    ledger = []
    for (role, names), load in zip(SECTION_ORDER.items(), loads, strict=True):
        cursor = load.virtual
        for section in (s for s in allocated if s.name in names):
            expected_flags = 6 if role != "ram" else 2 if section.name == ".rodata" else 3
            if section.name == ".rodata" and section.flags == 0x32 and string_inputs is not None:
                verify_string_output(elf, section, link_map, string_inputs)
            else:
                require(section.flags == expected_flags)
            require(section.kind == (8 if section.name == ".bss" else 1))
            require(section.align and section.address == (cursor+section.align-1) & -section.align)
            require(section.kind == 8 or section.offset % section.align == 0)
            if cursor != section.address:
                backed = max(0, min(section.address, load.virtual+load.filesz)-cursor)
                require(not any(extent(elf.data, load.offset+cursor-load.virtual, backed)))
                ledger.append(("alignment", cursor, section.address-cursor))
            cursor = section.address
            ledger.extend(section_ledger(link_map, section.name, cursor, cursor+section.size))
            cursor += section.size
        require(cursor == load.virtual + load.memsz)
    return ledger


def relocated_state(elf, ram, stack):
    # File-local names such as vector and buffer occur in several translation units.
    required = {
        "wbfs.c": {"devFs": (12, 4), "devFd": (4, 4), "vector": (32, 32), "buffer": (36, 32)},
        "plugin.c": {"dispatchLock": (4, 4), "saveLock": (4, 4), "continuing": (4, 4),
                     "driveReady": (4, 4), "closeDisposition": (4, 4), "active": (4, 4),
                     "route": (None, 1), "config": (28, 4), "dipCfgState": (12, 4)},
        "frag.c": {"frag_idx": (1280, 2)},
    }
    specs = {name: spec for group in required.values() for name, spec in group.items()}
    specs.update(frag_list=(4, 4), fraglist_data=(240012, 4))
    found = {}
    unit = None
    for sym in elf.symbols:
        if sym.kind == 4:
            unit = sym.name
        if sym.name not in specs or (sym.binding == 0 and sym.name not in required.get(unit, {})):
            continue
        name = sym.name
        size, align = specs[name]
        section = elf.sections[sym.section]
        require(name not in found and sym.kind == 1 and section.name in SECTION_ORDER["ram"])
        require(section.address <= sym.value < sym.value+sym.size <= section.address+section.size)
        require(ram.virtual <= sym.value and sym.value+sym.size <= stack[0] and sym.value % align == 0)
        require(size is None or sym.size == size)
        found[name] = (sym.value, sym.size, section.name)
    require(found.keys() == specs.keys())
    disjoint((a, a+n) for a,n,_ in found.values())
    require(found["route"][1] in (1, 2, 4) and found["fraglist_data"][2] == ".bss")
    for name in ("dispatchLock", "saveLock", "buffer", "vector"):
        require(found[name][2] == ".bss")
    image = extent(elf.data, ram.offset, ram.filesz)
    addr = found["devFs"][0]
    pointers = struct.unpack(">3I", extent(image, addr-ram.virtual, 12))
    for pointer, name in zip(pointers, (b"/dev/usb2", b"/dev/sdio/sdhc", b"/dev/wnd"), strict=True):
        require(string_bytes(image, pointer-ram.virtual) == name)
    for name in ("devFd", "continuing"):
        address, size, _ = found[name]
        require(extent(image, address-ram.virtual, size) == bytes.fromhex("ffffffff"))
    intent = [s for s in elf.symbols if s.name == "virtualIntent" and s.kind == 1]
    if intent:
        symbol, = intent
        require(symbol.size == 12 and extent(image, symbol.value-ram.virtual, 12) == struct.pack(">3I", 4, 3, 0))
    require(all(section in (".bss", ".data") for name, (_, _, section) in found.items() if name != "devFs"))
    return dict(symbols=found, device_pointers=pointers,
                virtual_intent_address=intent[0].value if intent else None)


def state_origins(root, link_map, symbols):
    """Resolve linked object addresses through their actual input sections and map placements."""
    groups = {"wbfs.o": ("devFs", "devFd", "buffer", "vector"),
              "frag.o": ("fraglist_data", "frag_list", "frag_idx")}
    groups["plugin.o"] = sorted(symbols.keys() - set(groups["wbfs.o"]) - set(groups["frag.o"]))
    for owner, names in groups.items():
        obj = Elf((root/DIP.parent/owner).read_bytes())
        for name in names:
            address, size, output = symbols[name]
            sym, = (s for s in obj.symbols if s.kind == 1 and s.name == name and s.section)
            require(sym.size == size)
            if sym.section == 0xfff2:
                require((owner, name, address) in link_map.common_locations and address % sym.value == 0)
                continue
            section = obj.sections[sym.section]
            offset = sym.value-section.address
            require(0 <= offset <= section.size-size)
            require(any(r.path == owner and r.output == output and r.name == section.name and
                        r.size == section.size and r.size_before_relaxing is None and r.address+offset == address
                        for r in link_map.inputs))


def inspect_image(root, raw_map, link_map, regions, stock_ram_end):
    elf = Elf((root/DIP.with_suffix(".elf.orig")).read_bytes(), kind=2)
    converted = (root/DIP.with_suffix(".elf")).read_bytes()
    entry, loads, ranges, note = converted_headers(elf.data, converted, regions)
    ledger = contributions(elf, link_map, loads)
    # The first page past the reproduced stock RAM LOAD, independent of the selector projection.
    high_page = (stock_ram_end+PAGE-1) & -PAGE
    info = startup(elf, raw_map, link_map, entry, note, loads[2], high_page)
    result = dict(ranges=ranges, original_loads=loads, ledger=ledger, startup=info)
    if regions == REBALANCED:
        result["state"] = relocated_state(elf, loads[2], info["stack"])
        result["former_low_page"] = REGIONS["ram"][0], regions["ram"][0]
        end = ranges["virtual"]["pages"]["ram"][1]
        result["new_writable_pages"] = (high_page, end) if high_page < end else None
    return result
