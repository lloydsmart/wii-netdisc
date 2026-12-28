"""Read the private ELF32 MSB ARM tables used by the matched sizing recipes."""

from collections import defaultdict
from dataclasses import dataclass
import re
import struct


class EvidenceError(ValueError):
    """A structural contradiction. Never forward private parser input to a log."""


class Unresolved(ValueError):
    """The private inputs do not establish a unique answer."""


def require(condition):
    if not condition:
        raise EvidenceError("inconsistent measurement evidence")


def extent(data, start, length):
    require(0 <= start <= start + length <= len(data))
    return data[start:start + length]


def string_bytes(data, offset):
    require(0 <= offset < len(data))
    end = data.find(b"\0", offset)
    require(end >= offset)
    return data[offset:end]


def private_name(raw):
    try:
        return raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise Unresolved("unsupported private ELF name") from exc


@dataclass(frozen=True)
class Section:
    name: str
    kind: int
    flags: int
    address: int
    offset: int
    size: int
    link: int
    info: int
    align: int
    stride: int

    @property
    def executable(self):
        return self.flags & 6 == 6


@dataclass(frozen=True)
class Symbol:
    name: str
    value: int
    size: int
    info: int
    other: int
    section: int

    @property
    def binding(self):
        return self.info >> 4

    @property
    def kind(self):
        return self.info & 15

    @property
    def address(self):
        return self.value & ~1 if self.kind in (2, 13) else self.value

    @property
    def function_state(self):
        if self.kind in (2, 13):
            return "t" if self.kind == 13 or self.value & 1 else "a"
        return None


ROLES = {"running-title-check": "Stealth_CheckRunningTitle", "es-save-gate": "Stealth_CheckEsRequest"}


# Field widths in the pinned ELF32 ARM ABI. An unknown relocation cannot witness
# an unaffected literal instruction; for a known data relocation the kind itself
# excludes a direct-call relocation, even when its word resembles an opcode.
DATA_RELOCS = {0: 0, 2: 4, 3: 4, 4: 4, 5: 2, 8: 1, 9: 4, 11: 2, 26: 4, 38: 4, 40: 4, 42: 4}
BRANCH_WIDTHS = {1: 4, 10: 4, 27: 4, 28: 4, 29: 4, 30: 4, 102: 2, 103: 2}


@dataclass(frozen=True)
class Relocation:
    site: int
    kind: int
    symbol: int
    addend: int | None
    width: int | None


class ElfSections:
    """Checked ELF section headers and section names, independent of table payload interpretation."""

    def __init__(self, data, kind=1):
        self.data = data
        require(data[:7] == b"\x7fELF\x01\x02\x01")
        header = struct.unpack(">HHIIIIIHHHHHH", extent(data, 16, 36))
        etype, machine, version, _, _, start, flags, ehsize, _, _, stride, count, name_table = header
        require((etype, machine, version, ehsize, stride) == (kind, 40, 1, 52, 40))
        require(0 < name_table < count and not flags & 0x00800000)  # This pair uses BE32, never BE8.
        headers = list(struct.iter_unpack(">10I", extent(data, start, count * stride)))
        require(headers[0] == (0,) * 10 and headers[name_table][1] == 3)
        self.kind = etype
        symtabs = [i for i, h in enumerate(headers) if h[1] == 2]
        require(len(symtabs) <= 1)
        self.symtab = symtabs[0] if symtabs else None
        for _, section_type, _, _, offset, size, link, info, _, entry_size in headers:
            require(link < count)
            if section_type != 8:
                extent(data, offset, size)
            if section_type == 2:
                require(entry_size == 16 and link > 0 and headers[link][1] == 3 and size % 16 == 0)
                require(1 <= info <= size // 16)
            elif section_type in (4, 9):
                require(link == self.symtab and 0 < info < count and headers[info][1] not in (0, 2, 3, 4, 9))
                require(entry_size == (12 if section_type == 4 else 8) and size % entry_size == 0)
        strings = extent(data, *headers[name_table][4:6])
        names = [string_bytes(strings, h[0]) for h in headers]
        self.sections = [Section(private_name(name), *h[1:]) for name, h in zip(names, headers)]


class Elf:
    def __init__(self, data, kind=1):
        table = data if isinstance(data, ElfSections) else ElfSections(data, kind)
        require(table.kind == kind)
        self.data, self.sections, self.symtab = table.data, table.sections, table.symtab
        entries, names = [], []
        if self.symtab is not None:
            sec = self.sections[self.symtab]
            strings = self.payload(sec.link)
            entries = list(struct.iter_unpack(">IIIBBH", self.payload(self.symtab)))
            names = [string_bytes(strings, entry[0]) for entry in entries]
            require(not names[0] and entries[0][1:] == (0, 0, 0, 0, 0))
            for i, (_, _, _, info, _, section) in enumerate(entries):
                require(section < len(self.sections) or section in (0xfff1, 0xfff2))
                require((i < sec.info) == (info >> 4 == 0))
        self.relocations = defaultdict(list)
        for i, sec in enumerate(self.sections):
            if sec.kind not in (4, 9):
                continue
            target = self.sections[sec.info]
            for site, info, *addend in struct.iter_unpack(">IIi" if sec.kind == 4 else ">II", self.payload(i)):
                symbol, reloc = divmod(info, 256)
                width = DATA_RELOCS.get(reloc, BRANCH_WIDTHS.get(reloc))
                require(symbol < len(entries) and site < target.size and
                        (width is None or site + width <= target.size))
                self.relocations[sec.info].append(Relocation(site, reloc, symbol, addend[0] if addend else None, width))
        for records in self.relocations.values():
            end = 0
            for r in sorted(records, key=lambda r: r.site):
                require(r.site >= end)
                end = r.site + (r.width or 1)
        # An unsupported name must not hide a structural error in either payload.
        self.symbols = [Symbol(private_name(name), *entry[1:]) for name, entry in zip(names, entries)]
        self.definitions = [s.name for s in self.symbols if s.binding in (1, 2) and s.section and s.name]
        self.undefined = {s.name for s in self.symbols if s.binding == 1 and not s.section and s.name}

    def payload(self, index):
        sec = self.sections[index]
        require(sec.kind != 8)
        return extent(self.data, sec.offset, sec.size)

    def modes(self, index):
        sec = self.sections[index]
        points = {}
        for s in self.symbols:
            m = re.fullmatch(r"\$([atd])(?:\..+)?", s.name)
            if s.section == index and s.kind == 0 and s.binding == 0 and m:
                offset = s.value - sec.address
                alignment = {"a": 4, "t": 2, "d": 1}[m[1]]
                require(s.size == 0 and s.value % alignment == 0)
                require(0 <= offset <= sec.size and points.get(offset, m[1]) == m[1])
                points[offset] = m[1]
        starts = sorted(points)
        return [(lo, hi, points[lo]) for lo, hi in zip(starts, starts[1:] + [sec.size]) if lo < hi]

    def function_offset(self, index, symbol, modes):
        """Only typed functions carry an ARM/Thumb state bit."""
        section = self.sections[index]
        offset = symbol.address - section.address
        thumb = symbol.function_state == "t"
        width = 2 if thumb else 4
        if (not section.executable or section.kind != 1 or symbol.address % width or offset < 0 or
                offset + max(width, symbol.size) > section.size):
            return None
        mode = next((m for a, b, m in modes if a <= offset and offset+width <= b), None)
        if modes and mode != ("t" if thumb else "a"):
            return None
        if thumb and not self.thumb_boundary(index, offset, modes):
            return None
        return offset

    def thumb_boundary(self, index, offset, modes):
        if offset < 2 or any(a == offset and m == "t" for a, _, m in modes):
            return True
        first, second = struct.unpack_from(">HH", self.data, self.sections[index].offset + offset-2)
        return not (first & 0xf800 == 0xf000 and second & 0xf800 in (0xf800, 0xe800))

    def functions(self, index):
        """Keep typed entries and precisely co-located untyped function aliases."""
        section = self.sections[index]
        modes = self.modes(index)
        typed = {i: self.function_offset(index, s, modes) for i,s in enumerate(self.symbols)
                 if s.section == index and s.kind in (2, 13)}
        starts = {offset for offset in typed.values() if offset is not None}
        for i, s in enumerate(self.symbols):
            if i in typed:
                yield i, s, typed[i]
            elif (s.section == index and s.kind == 0 and s.name and not s.name.startswith("$")
                  and s.value - section.address in starts):
                # A byte-exact alias of an evidenced entry is a relevant function label.
                offset = s.value - section.address
                yield i, s, offset if offset + s.size <= section.size else None

    def call_counts(self, index, targets=None):
        sec = self.sections[index]
        require(sec.executable)
        if sec.kind != 1 or self.symtab is None:
            return {role: ("unavailable", None) for role in ROLES}
        counts = dict.fromkeys(ROLES, 0)
        unresolved = set()
        modes = self.modes(index)
        code = self.payload(index)
        for r in self.relocations[index]:
            if r.kind in DATA_RELOCS:
                continue
            mode = next((m for a, b, m in modes if a <= r.site and r.site + (r.width or 1) <= b), None)
            form, adjustment = direct_call(code, r.site, r.kind, mode)
            if form == "jump":
                continue
            if form != "call" or mode == "t" and not self.thumb_boundary(index, r.site, modes):
                unresolved.update(ROLES)
                continue
            if r.addend is not None:
                adjustment = r.addend + (4 if mode == "t" else 8)
            role = targets.role(self, self.symbols[r.symbol], adjustment) if targets is not None else None
            if role is None:
                unresolved.update(ROLES)
            elif role in ROLES:
                counts[role] += 1
        return {role: ("incomplete", None) if role in unresolved else ("complete", count)
                for role,count in counts.items()}


class CallTargets:
    """Resolve references within this link's loose objects and positively selected members."""
    def __init__(self, objects):
        self.externals = defaultdict(list)
        self.entries = {}
        self.labels = {}
        for obj in objects:
            for s in obj.symbols:
                if s.binding in (1, 2) and s.name and s.section:
                    self.externals[s.name].append((obj, s))
        self.gates = {}
        for role, name in ROLES.items():
            definitions = self.externals[name]
            if len(definitions) == 1:
                obj, sym = definitions[0]
                if sym.binding == 1 and sym.kind in (0, 2, 13):
                    entry = self.entry(obj, sym, 0)
                    if entry is not None and sym in self.labels[obj, sym.section]:
                        self.gates[role] = entry

    def entry(self, obj, sym, adjustment):
        idx = sym.section
        if not 0 < idx < len(obj.sections) or sym.kind not in (0, 2, 3, 13):
            return None
        key = obj, idx
        if key not in self.entries:
            self.labels[key] = {s: off for _, s, off in obj.functions(idx) if off is not None}
            states = defaultdict(set)
            for label, off in self.labels[key].items():
                if label.function_state:
                    states[off].add(label.function_state)
            self.entries[key] = states
        if sym.kind in (2, 13) and sym not in self.labels[key]:
            return None
        start = sym.address - obj.sections[idx].address
        offset = start + adjustment
        states = self.entries[key]
        # An interworking call takes its target state from the resolved definition.
        # The addend can change the byte address but cannot select a different ISA.
        # A section or untyped symbol has no function Thumb bit. Require a
        # unique typed entry in the state actually carried by the reference.
        state = sym.function_state or "a"
        if states.get(offset) == {state}:
            return obj, idx, offset, state
        return None

    def role(self, caller, ref, adjustment):
        if ref.binding == 0 and ref.section:
            obj, sym = caller, ref
        else:
            defs = self.externals[ref.name]
            if (ref.binding not in (1, 2) or ref.kind not in (0, 2, 13) or
                    (not ref.section and ref.value != 0) or len(defs) != 1):
                return None
            obj, sym = defs[0]
        entry = self.entry(obj, sym, adjustment)
        if entry is None:
            return None
        matched = [role for role, target in self.gates.items() if entry == target]
        if self.gates.keys() != ROLES.keys() or len(matched) > 1:
            return None
        return matched[0] if matched else "other"


def signed(value, width):
    return value - (1 << width) if value & (1 << (width - 1)) else value


def direct_call(code, offset, kind, mode):
    """Verify both the relocation and its BE32 instruction in the ARM926EJ-S instruction set."""
    if kind in (102, 103) and mode == "t" and offset % 2 == 0 and offset + 2 <= len(code):
        halfword = struct.unpack_from(">H", code, offset)[0]
        if ((kind == 102 and halfword & 0xf800 == 0xe000) or
                (kind == 103 and halfword & 0xf000 == 0xd000 and halfword >> 8 & 15 < 14)):
            return "jump", None
    if offset + 4 > len(code):
        return "unknown", None
    if kind == 10 and mode == "t" and offset % 2 == 0:
        first, last = struct.unpack_from(">HH", code, offset)
        branch = last & 0xf800 == 0xf800 or last & 0xf801 == 0xe800
        if first & 0xf800 == 0xf000 and branch:
            imm = signed((first & 0x7ff) << 12 | (last & 0x7ff) << 1, 23)
            return "call", imm + 4
    if kind in (1, 27, 28, 29) and mode == "a" and offset % 4 == 0:
        word = struct.unpack_from(">I", code, offset)[0]
        if word & 0x0f000000 == 0x0a000000 and word >> 28 != 15 and kind in (1, 27, 29):
            return "jump", None
        bl = word & 0x0f000000 == 0x0b000000 and word >> 28 != 15
        blx = word & 0xfe000000 == 0xfa000000
        # AAELF32 uses JUMP24 for a conditional BL, CALL for an unconditional BL/BLX.
        if kind == 29 and (not bl or word >> 28 == 14):
            return "unknown", None
        if kind == 28 and bl and word >> 28 != 14:
            return "unknown", None
        if bl or (blx and kind == 28):
            # For R_ARM_CALL, H is a linker-written bit, outside the REL addend.
            addend = signed((word & 0xffffff) << 2, 26)
            return "call", addend + 8
    return "unknown", None


def relocated_literal(elf, index, record, mode, immediate, pc, base):
    """The pinned ARM and Thumb PC-relative LDR forms with a local same-section reference."""
    target = elf.symbols[record.symbol]
    if (record.kind != (11 if mode == "t" else 4) or target.binding != 0 or
            target.section != index or target.kind not in (0, 1, 3)):
        return None
    bias = 4 if mode == "t" else 8
    # The pinned load handlers take the immediate from the instruction. Only
    # the REL form has one unambiguous source of the addend for this reader.
    if record.addend is not None:
        return None
    # For THM_PC8, GNU ld 2.20.1 uses P and an unsigned REL immediate.
    # AAELF32 uses aligned Pa and wraps 0x3fc to -4. Only use their common subset.
    if mode == "t" and ((base + record.site) % 4 or immediate == 1020):
        return None
    word = target.value - elf.sections[index].address + immediate + bias
    distance = word + base - pc
    if mode == "t" and not (0 <= distance <= 1020 and distance % 4 == 0):
        return None
    if mode == "a" and abs(distance) > 4095:  # G0 must encode the whole residual.
        return None
    return word


def content_ranges(elf, index, base=0):
    """Map data intervals and distinguish positively referenced aligned literal words."""
    code = elf.payload(index)
    modes = elf.modes(index)
    pools = set()
    relocations = elf.relocations[index]
    unknown_width = any(r.width is None for r in relocations)
    rewritten = {byte: r for r in relocations for byte in range(r.site, r.site + (r.width or 0))}
    for lo, hi, mode in modes:
        if mode == "d" or unknown_width:
            continue
        width = 2 if mode == "t" else 4
        # ARMv5T Thumb BL has a second halfword which cannot encode a literal load.
        for pos in range(lo, hi - width + 1, width):
            if (base + pos) % width:
                continue
            insn = int.from_bytes(code[pos:pos + width], "big")
            if mode == "t" and insn & 0xf800 == 0x4800:
                pc, immediate = (base + pos + 4) & ~3, (insn & 255) * 4
            elif mode == "a" and insn >> 28 != 15 and insn & 0x0f7f0000 == 0x051f0000:
                pc, immediate = base + pos + 8, (1 if insn & 0x00800000 else -1) * (insn & 4095)
            else:
                continue
            edits = {rewritten[b] for b in range(pos, pos+width) if b in rewritten}
            if edits:
                if len(edits) != 1:
                    continue
                record, = edits
                if record.site != pos or record.width != width:
                    continue
                target = relocated_literal(elf, index, record, mode, immediate, pc, base)
                if target is None:
                    continue
            else:
                target = pc + immediate - base
            if (base + target) % 4 == 0 and any(a <= target and target + 4 <= b and m == "d" for a, b, m in modes):
                pools.add(target)
    for a, b, m in modes:
        if m != "d":
            continue
        cursor = a
        for pos in sorted(p for p in pools if a <= p < b):
            if cursor < pos:
                yield cursor, pos, "embedded-data"
            yield pos, pos + 4, "literal-pool"
            cursor = pos + 4
        if cursor < b:
            yield cursor, b, "embedded-data"
