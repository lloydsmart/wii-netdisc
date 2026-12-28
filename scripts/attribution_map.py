"""Read pinned ld map contexts and partition the two independent executable spans."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
import re

from .attribution_elf import CallTargets, Unresolved, content_ranges, require
from .dip_footprint import REGIONS, parse_map

ORIGIN = 0x13800000
OWNERS = ("plugin", "wbfs", "other-dip", "cios-lib", "libgcc", "linker", "unknown")
CONTENTS = ("input", "embedded-data", "literal-pool", "veneer", "fill", "alignment-gap", "residual")
FUNCTIONS = {
    "plugin": set("""DI_EmulateIoctl DI_EmulateCmd DI_EmulateInitDrive __DI_InitDriveEmulation
        __DI_ReadUnencrypted dispatchIoctl forwardIoctl command admits readEnvelope convertD0
        outputExtent selectDevice listExtent virtualState blocked blockedControl saveConfig saveOnce
        selectVirtual bindRoot""".split()),
    "wbfs": set("WBFS_Root WBFS_Open WBFS_Close WBFS_Publish WBFS_Read".split()),
}


@dataclass(frozen=True)
class Contribution:
    output: str
    name: str
    address: int
    size: int
    path: str
    size_before_relaxing: int | None = None
    input_size_known: bool = True

    @property
    def input_size(self):
        if not self.input_size_known:
            return None
        return self.size if self.size_before_relaxing is None else self.size_before_relaxing

    @property
    def linker_veneer(self):
        return self.path == "linker stubs" and (self.name in (".glue_7", ".glue_7t", ".vfp11_veneer")
                                                or self.name.endswith(".stub"))

    @property
    def empty_interworking_stub(self):
        # GNU ld reports address zero for these unused ARM/Thumb stubs in .text.
        return (self.output == ".text" and self.path == "linker stubs" and self.name in (".glue_7", ".glue_7t")
                and self.address == 0 and self.size == 0 and self.size_before_relaxing is None and self.input_size_known)


class LinkMap:
    def __init__(self, raw, regions=REGIONS, *, strict_fills=False):
        headers = parse_map(raw, regions)
        self.output_extents = defaultdict(list)
        for name, address, size in headers:
            self.output_extents[name].append((address, address + size))
        self.outputs = {name[1:]: (a, a + size) for name, a, size in headers if name in (".init", ".text")}
        require(len(self.outputs) == 2 and sum(n in (".init", ".text") for n, _, _ in headers) == 2)
        require(
            self.outputs["init"][0] == regions["exe"][0]
            and self.outputs["init"][1] <= self.outputs["text"][0]
        )
        self.inputs = []
        self.fills = []
        self.output_fills = defaultdict(list)
        self.bss = [(a, a+size) for name, a, size in headers if name == ".bss"]
        self.bss_fills = []
        self.common_allocations = []
        self.common_locations = []
        self.loads = []
        self.extractions = []
        self.uninterpreted_lines = set()
        context = pending = None
        extract = r"(\S+\([^()]+\))\s+(\S+)\s+\(([^()\s]+)\)"
        entry = r"\s+(\S+)\s+(0x[\da-fA-F]+)\s+(0x[\da-fA-F]+)\s+(.+?)\s*"
        member_spelling = re.compile(r"(?:^|\s)[^()\s*]+(?:\.a\(|\([^()\s]+\.o\))")
        last_input_line = None
        common_owner = None
        in_layout = False
        for number, line in enumerate(raw.splitlines(), 1):
            if common_owner is not None:
                location = re.fullmatch(r"\s+(0x[\da-fA-F]+)\s+(\S+)\s*", line)
                if location:
                    self.common_locations.append((common_owner, location[2], int(location[1], 16)))
                    continue
                common_owner = None
            if pending is not None:
                # A broken continuation cannot consume the next header or record.
                if context == "common" and not line.strip():
                    continue
                pending_line, name = pending
                pending = None
                if context == "archive":
                    continuation = re.fullmatch(extract, name + " " + line.strip())
                    if continuation and line[:1].isspace():
                        self.extractions.append(continuation.groups())
                        continue
                    self.uninterpreted_lines.add(pending_line)
                elif context == "common":
                    allocation = re.fullmatch(r"\s+(0x[\da-fA-F]+)\s+(\S+)\s*", line)
                    if allocation:
                        self.common_allocations.append((allocation[2], name, int(allocation[1], 16)))
                        continue
                    self.uninterpreted_lines.add(pending_line)
                elif re.match(r"^\s+0x[\da-fA-F]+\s+", line):
                    line = " " + name + " " + line.strip()
                else:
                    self.uninterpreted_lines.add(pending_line)
            if "size before relaxing" in line:
                original = re.fullmatch(r"\s+(0x[\da-fA-F]+)\s+\(size before relaxing\)\s*", line)
                if original is None or last_input_line != number - 1:
                    self.uninterpreted_lines.add(number)
                    if last_input_line == number - 1:
                        self.inputs[-1] = replace(self.inputs[-1], input_size_known=False)
                else:
                    self.inputs[-1] = replace(self.inputs[-1], size_before_relaxing=int(original[1], 16))
                continue
            if line.startswith("Archive member included"):
                context = "archive"
            elif line == "Allocating common symbols":
                context = "common"
            elif line in ("Discarded input sections", "There are no discarded input sections"):
                context = "discarded"
            elif line == "Memory Configuration":
                context = None
            elif line == "Linker script and memory map":
                context = "layout"
                in_layout = True
            elif line.startswith("LOAD "):
                self.loads.append(line[5:].strip())
            elif context == "archive":
                if not line.strip():
                    continue
                match = re.fullmatch(extract, line.rstrip())
                if match:
                    self.extractions.append(match.groups())
                elif re.fullmatch(r"\S+\([^()]+\)", line.rstrip()):
                    pending = (number, line.rstrip())
                else:
                    self.uninterpreted_lines.add(number)
            elif context == "common":
                if not line.strip() or re.fullmatch(r"Common symbol\s+size\s+file\s*", line):
                    continue
                if re.fullmatch(r"[^\s]+", line):
                    pending = (number, line)
                    continue
                allocation = re.fullmatch(r"\s*(\S+)\s+(0x[\da-fA-F]+)\s+(\S+)\s*", line)
                if allocation is None:
                    self.uninterpreted_lines.add(number)
                else:
                    self.common_allocations.append((allocation[3], allocation[1], int(allocation[2], 16)))
            elif line.startswith(".") or (strict_fills and in_layout and line and not line[0].isspace()):
                context = line.split()[0]
                if strict_fills:
                    require(context not in ("discarded", "archive", "common", "layout"))
            elif context and (context.startswith(".") or context == "discarded" or (strict_fills and in_layout)):
                if re.fullmatch(r" [\w.$-]+", line):
                    pending = (number, line.strip())
                    continue
                m = re.fullmatch(entry, line)
                if m:
                    name, address, size, path = m.groups()
                    if (name.startswith(".") or name == "COMMON" or member_spelling.search(path)
                            or (strict_fills and name != "*fill*")):
                        self.inputs.append(Contribution(context, name, int(address, 16), int(size, 16), path))
                        last_input_line = number
                        if name == "COMMON":
                            common_owner = path
                        continue
                if member_spelling.search(line) or re.match(r"^\s+(?:\.[\w.$-]+|COMMON)\s+\S", line):
                    self.uninterpreted_lines.add(number)
                    continue
                fill = re.fullmatch(r" \*fill\*\s+(0x[\da-fA-F]+)\s+(0x[\da-fA-F]+)(?:\s+\S+)?\s*", line)
                checked_fill = strict_fills or context in (".init", ".text", ".bss")
                if checked_fill and not fill and line.lstrip().startswith("*fill*"):
                    self.uninterpreted_lines.add(number)
                if fill:
                    self.output_fills[context].append((int(fill[1], 16), int(fill[2], 16)))
                if fill and context in (".init", ".text"):
                    self.fills.append((context[1:], int(fill[1], 16), int(fill[2], 16)))
                if fill and context == ".bss":
                    self.bss_fills.append((int(fill[1], 16), int(fill[2], 16)))
        if pending is not None:
            self.uninterpreted_lines.add(pending[0])
        self.check_unique_placements()

    def require_complete(self):
        if self.uninterpreted_lines:
            raise Unresolved("incomplete linker map interpretation")

    def check_unique_placements(self):
        positive = [row for row in self.inputs if row.output != "discarded"]
        require(len(positive) == len(set(positive)))
        require(all(row.address == 0 for row in self.inputs if row.output == "discarded"))

    def check_output_ranges(self, placements):
        # Every parsed extent must fit its output. Only independently supported
        # placements and explicit fills establish occupied ranges.
        entries = [(r.output[1:], r.address, r.size, r in placements)
                   for r in self.inputs if r.output.startswith(".") and not r.empty_interworking_stub]
        entries.extend((out, start, size, True) for out, start, size in self.fills if size)
        seen = defaultdict(list)
        for out, start, size, placed in entries:
            if out in self.outputs:
                lo, hi = self.outputs[out]
                require(lo <= start <= start + size <= hi)
                if size and placed:
                    seen[out].append((start, start + size))
        for ranges in seen.values():
            ranges.sort()
            require(all(b <= c for (_, b), (c, _) in zip(ranges, ranges[1:])))


def family(name):
    for label in ("init", "text"):
        if name == "." + label or name.startswith("." + label + "."):
            return label
    return "other" if name else "unnamed"


def union(ranges):
    result = []
    for a, b in sorted(ranges):
        require(0 <= a <= b <= 2**32)
        if a == b:
            continue
        if result and a <= result[-1][1]:
            result[-1] = (result[-1][0], max(b, result[-1][1]))
        else:
            result.append((a, b))
    return result


def savings_bound(witnessed, potentially_relevant=None):
    """Only an independently exhaustive, justified set of possible effects can close the bound."""
    length = lambda ranges: sum(b-a for a, b in union(ranges))
    bound = None if potentially_relevant is None else length([*witnessed, *potentially_relevant])
    return length(witnessed), bound, "ruled-out" if bound is not None and bound < 740 else "uncertain"


def function_ranges(rows, side, candidates):
    """Project each witnessed extent, tracking aliases and unbounded possible co-owners."""
    symbols, placements, outputs = defaultdict(list), defaultdict(list), {}
    for kind, *v in rows:
        if v[0] != side:
            continue
        if kind == "output":
            outputs[v[1]] = v[2]
        elif kind == "symbol":
            symbols[tuple(v[1:3])].append(v[3:])
        elif kind == "place":
            placements[tuple(v[1:3])].append(v[3:])
    exclusive, shared, unknown = [], [], []
    for key, fragments in placements.items():
        for start, output, offset, size in fragments:
            labels = symbols[key]
            known = [(i, name, lo, lo+n) for i, name, _, lo, n in labels if lo is not None and n is not None]
            cuts = sorted({start, start+size} | {p for _, _, a, b in known for p in (a,b) if start < p < start+size}
                          | {lo for _, _, _, lo, n in labels if n is None and lo is not None and start < lo < start+size})
            for a, b in zip(cuts, cuts[1:]):
                owners = [(i, name) for i, name, lo, hi in known if lo <= a and b <= hi]
                ambiguous = any(lo is None and n != 0 or n is None and (lo is None or lo < b)
                                for _, _, _, lo, n in labels)
                dest = outputs[output] + offset + a - start
                interval = (dest, dest + b-a)
                if ambiguous or not owners:
                    unknown.append(interval)
                elif any((key[0], n) in candidates for _, n in owners):
                    (shared if len(owners) > 1 else exclusive).append(interval)
    return tuple(map(union, (exclusive, shared, unknown)))


def stock_crosscheck(obj, index, linked, address, output):
    anchors = [s for s in linked.sections if s.name == "." + output and s.executable]
    require(len(anchors) == 1 and anchors[0].address <= address and
            address + obj.sections[index].size <= anchors[0].address + anchors[0].size)
    output_index = linked.sections.index(anchors[0])
    surviving = {i for i, _, offset in linked.functions(output_index) if offset is not None}
    for _, sym, offset in obj.functions(index):
        matches = [(i,s) for i,s in enumerate(linked.symbols) if s.name == sym.name and s.section and
                   sym.name and s.binding == sym.binding]
        if matches and offset is not None:
            require(any(i in surviving and s.kind == sym.kind and s.address == address + offset and s.size == sym.size and
                        s.value & 1 == sym.value & 1 for i,s in matches))


def validate_contributions(link_map, objects, member_paths):
    """Check proven extents and section assignments, retaining archive inventory mismatches."""
    indices = defaultdict(list)
    for path, obj in objects.items():
        for i, section in enumerate(obj.sections):
            indices[path, section.name, section.size].append(i)
    section_names = {(path, name) for path, name, _ in indices}
    claims = defaultdict(list)
    placements = set()
    members_consistent = True
    for row in link_map.inputs:
        key = row.path, row.name, row.input_size
        member = row.path in member_paths
        if member and row.name == "COMMON":
            continue  # COMMON has a separate allocation and alignment witness in RAM.
        if key in indices:
            claims[key].append(row)
            placements.add(row)
        elif member and ((row.path, row.name) not in section_names or row.input_size is not None):
            # Name absence is decisive even when the pre-relaxation size is unreadable.
            members_consistent = False
        elif row.linker_veneer:
            placements.add(row)
    link_map.check_output_ranges(placements)
    for key, rows in claims.items():
        matches = indices[key]
        if len(rows) > len(matches):
            require(key[0] in member_paths)
            members_consistent = False
        addresses = [r.address for r in rows if r.output != "discarded" and r.size and r.size_before_relaxing is None]
        if addresses:
            alignments = [objects[key[0]].sections[i].align or 1 for i in matches]
            require(all(a & (a-1) == 0 for a in alignments))
            # Power-of-two alignment makes the eligible sets nested. Restricted
            # placements must fit distinct compatible candidates. Unrestricted
            # placements only consume inventory, which was checked above.
            eligible = sorted(sum(address % a == 0 for a in alignments) for address in addresses)
            require(all(count == len(matches) or count >= n for n, count in enumerate(eligible, 1)))
    return indices, members_consistent


def account(side, link_map, objects, owners, linked=None):
    """objects contains loose inputs and positively selected members keyed by verified input identity."""
    member_paths = {path for path in objects if owners[path] in ("cios-lib", "libgcc")}
    indices, members_consistent = validate_contributions(link_map, objects, member_paths)
    require(members_consistent)
    link_map.require_complete()
    rows = []
    limited = False
    targets = CallTargets(objects.values())
    parts = defaultdict(list)
    placements = defaultdict(list)
    relaxed = set()
    discards = set()
    alignment = defaultdict(list)
    for out, (lo, hi) in link_map.outputs.items():
        rows.append(["output", side, out, lo - ORIGIN, hi - lo])
    for row in link_map.inputs:
        out = row.output.removeprefix(".")
        if out not in link_map.outputs and out != "discarded":
            continue
        obj = objects.get(row.path)
        if obj is None:
            # BFD appends .stub to its associated section's name. The map must also
            # identify the synthetic owner and put this extent in executable output.
            if row.linker_veneer and out in link_map.outputs and row.size:
                parts[out].append((row.address, row.address + row.size, "linker", "veneer"))
            continue
        matches = indices.get((row.path, row.name, row.input_size), ())
        if len(matches) != 1:
            if matches and row.size and out in link_map.outputs:
                # The file and output bytes are known even when its same-named input sections tie.
                parts[out].append((row.address, row.address+row.size, owners[row.path], "input"))
                limited = True
            continue
        index, = matches
        key = row.path, index
        if out == "discarded":
            require(row.address == 0)
            discards.add(key)
            continue
        if row.size_before_relaxing is not None:
            # ld identifies the original section and the resulting output extent.
            # Its map gives no correspondence for individual bytes through relaxation.
            relaxed.add(key)
            limited = True
            if row.size:
                parts[out].append((row.address, row.address+row.size, owners[row.path], "input"))
            continue
        placements[key].append(row)
        if not row.size:
            continue
        if linked and owners[row.path] in FUNCTIONS:
            stock_crosscheck(obj, index, linked, row.address, out)
        owner = owners[row.path]
        sec = obj.sections[index]
        alignment[out].append(sec.align)
        cursor = 0
        for a, b, content in content_ranges(obj, index, row.address) if sec.executable else ():
            if cursor < a:
                parts[out].append((row.address+cursor, row.address+a, owner, "input"))
            parts[out].append((row.address+a, row.address+b, owner, content))
            cursor = b
        if cursor < row.size:
            parts[out].append((row.address+cursor, row.address+row.size, owner,
                               "input" if sec.executable else "embedded-data"))
    for path, obj in objects.items():
        name = owners[path]
        if name not in FUNCTIONS:
            continue
        for i, s in enumerate(obj.sections):
            mappings = placements[path, i]
            if not (s.executable or mappings or (path, i) in relaxed):
                continue
            disposition = "placed" if mappings else "discarded" if (path, i) in discards else "unresolved"
            limited |= disposition == "unresolved" or obj.symtab is None
            rows.append(["section", side, name, i, family(s.name), s.size, disposition])
            known_extents = []
            for idx, sym, offset in obj.functions(i):
                public = sym.name if sym.name in FUNCTIONS[name] else None
                form = "reviewed" if public else "other" if sym.name else "unnamed"
                rows.append(["symbol", side, name, i, idx, public, form, offset, sym.size])
                limited |= offset is None
                if offset is not None:
                    known_extents.append((offset, offset+sym.size))
            if s.executable and mappings:
                known_extents.extend((a,b) for a,b,mode in obj.modes(i) if mode == "d")
                limited |= sum(b-a for a,b in union(known_extents)) < s.size
            if name == "plugin" and s.executable:
                for role, (coverage, count) in obj.call_counts(i, targets).items():
                    rows.append(["call-reloc", side, name, i, role, coverage, count])
                    limited |= coverage != "complete"
            for r in mappings:
                out = r.output[1:]
                if r.size:
                    rows.append(["place", side, name, i, 0, out, r.address-link_map.outputs[out][0], r.size])
    for out, a, n in link_map.fills:
        if n:
            parts[out].append((a, a+n, "linker", "fill"))
    previous = ORIGIN
    for out, (lo, hi) in sorted(link_map.outputs.items(), key=lambda item: item[1]):
        if previous < lo:
            align = max(alignment[out], default=1)
            proven = align > 1 and not align & (align-1) and (previous+align-1) // align * align == lo
            rows.append(["slice", side, previous-ORIGIN, lo-previous, "linker" if proven else "unknown",
                         "alignment-gap" if proven else "residual"])
            limited |= not proven
        cursor = lo
        chunks = []
        for a, b, owner, content in sorted(parts[out]):
            require(cursor <= a < b <= hi)
            if cursor < a:
                chunks.append((cursor, a, "unknown", "residual"))
            chunks.append((a, b, owner, content))
            cursor = b
        if cursor < hi:
            chunks.append((cursor, hi, "unknown", "residual"))
        merged = []
        for a, b, owner, content in chunks:
            limited |= content == "residual"
            if merged and merged[-1][2:] == (owner, content):
                merged[-1] = (merged[-1][0], b, owner, content)
            else:
                merged.append((a, b, owner, content))
        rows.extend(["slice", side, a-ORIGIN, b-a, owner, content] for a,b,owner,content in merged)
        previous = hi
    return rows, limited


def account_cells(rows, side, span):
    cells = Counter()
    end = 0
    for tag, *v in rows:
        if tag == "slice" and v[0] == side:
            _, offset, size, owner, content = v
            require(offset == end and size > 0)
            cells[owner, content] += size
            end += size
    require(end == span)
    return cells


def difference(rows, spans):
    require(all(["check", s+"-account", "pass"] in rows for s in ("stock", "selector")))
    cells = {s: account_cells(rows, s, n) for s,n in spans.items()}
    delta = {(o, c): cells["selector"][o,c] - cells["stock"][o,c] for o in OWNERS for c in CONTENTS}
    require(sum(delta.values()) == spans["selector"] - spans["stock"])
    return delta, {s: sum(n for (_, c), n in cells[s].items() if c == "residual") for s in spans}


def opportunity_bound(rows, candidates, exclusions=None):
    """Review a reproduced selector ledger. Exclusions need independent justification including layout effects."""
    require(rows[-1][0] == "result" and rows[-1][-1] == "reproduced")
    difference(rows, {"stock": 6708, "selector": 8932})
    # The witnessed union is independent of whether a function has an exclusive claim to those bytes.
    outputs = {r[2]:r[3] for r in rows if r[:2] == ["output","selector"]}
    places = defaultdict(list)
    for r in rows:
        if r[:2] == ["place", "selector"]:
            places[tuple(r[2:4])].append(r[4:])
    witnessed = []
    for r in rows:
        if r[:2] != ["symbol","selector"] or (r[2],r[5]) not in candidates or None in r[-2:]:
            continue
        for start, output, offset, size in places[r[2],r[3]]:
            lo, hi = max(start,r[-2]), min(start+size,r[-2]+r[-1])
            if lo < hi:
                base = outputs[output]+offset-start
                witnessed.append((base+lo,base+hi))
    if exclusions is None:
        return savings_bound(witnessed)
    # Reviewers can exclude an interval only against its particular ledger cell. All other bytes,
    # including residuals, shared ranges and changes to alignment, stay potentially relevant.
    ledger = {(r[2],r[2]+r[3],r[4],r[5]) for r in rows if r[:2] == ["slice","selector"]}
    excluded = []
    for cell, lo, hi, justification in exclusions:
        require(cell in ledger and cell[0] <= lo < hi <= cell[1] and justification.strip())
        require(not any(a < hi and lo < b for a,b in witnessed))
        excluded.append((lo,hi))
    relevant = []
    previous = 0
    for lo,hi in union(excluded):
        relevant.append((previous,lo))
        previous = hi
    relevant.append((previous,8932))
    return savings_bound(witnessed,relevant)
