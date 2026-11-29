"""GNU ar containers and ld's archive-member extraction evidence (private)."""

from collections import Counter, defaultdict
from copy import copy
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
import re
import struct

from .attribution_elf import Elf, Unresolved, extent, require


@dataclass
class Member:
    name: str
    data: bytes
    header: int


class Archive:
    def __init__(self, data):
        require(data.startswith(b"!<arch>\n"))
        pos = 8
        long_names = b""
        index = None
        self.members = []
        while pos < len(data):
            header = extent(data, pos, 60)
            require(header[58:] == b"`\n" and re.fullmatch(rb"[0-9]+ *", header[48:58]))
            for field, pattern in ((header[16:28], rb"[0-9]* *"), (header[28:34], rb"[0-9]* *"),
                                   (header[34:40], rb"[0-9]* *"), (header[40:48], rb"[0-7]* *")):
                require(re.fullmatch(pattern, field))
            name = header[:16].decode("ascii").rstrip()
            length = int(header[48:58])
            payload = extent(data, pos + 60, length)
            if name == "/":
                require(index is None and pos == 8)
                index = payload
            elif name == "//":
                require(not long_names and not self.members)
                long_names = payload
            else:
                if re.fullmatch(r"/\d+", name):
                    start = int(name[1:])
                    require(0 <= start < len(long_names) and (not start or long_names[start-1:start] == b"\n"))
                    stop = long_names.find(b"/\n", start)
                    require(stop > start)
                    name = long_names[start:stop].decode("ascii")
                else:
                    require(name.endswith("/"))
                    name = name[:-1]
                require(name and PurePosixPath(name).name == name)
                self.members.append(Member(name, payload, pos))
            pos += 60 + length
            if pos % 2:
                require(extent(data, pos, 1) == b"\n")
                pos += 1
        require(index is not None and self.members)
        count, = struct.unpack(">I", extent(index, 0, 4))
        offsets = list(struct.iter_unpack(">I", extent(index, 4, 4 * count)))
        names = index[4 + 4 * count:].split(b"\0")
        require(len(names) > count and all(names[:count]) and not any(names[count:]))
        headers = {m.header: i for i, m in enumerate(self.members)}
        require(all(offset in headers for offset, in offsets))
        self.index = [(name.decode("ascii"), headers[offset]) for name, (offset,) in zip(names, offsets)]

    def verify_index(self, objects):
        expected = [(name, i) for i, elf in enumerate(objects) for name in elf.definitions]
        require(Counter(self.index) == Counter(expected))
        # GNU ar appends definitions in member order, including competing weak/strong definitions.
        for name in {n for n, _ in self.index}:
            sequence = [i for n, i in self.index if n == name]
            require(sequence == sorted(sequence))

    def equivalent_key(self, paths, loose):
        require([m.name for m in self.members] == [PurePosixPath(p).name for p in paths])
        require(all(m.data == loose[p].data for p, m in zip(paths, self.members)))
        self.verify_index([loose[p] for p in paths])
        # Header uid/gid, timestamps, file modes, and long-name offsets are not linker inputs.
        # The parsed names, ordered payloads and resolved index include duplicate occurrences.
        return [(m.name, m.data) for m in self.members], self.index


def archive_member(path):
    match = re.fullmatch(r"([^()\s]+)\(([^()\s/]+)\)", path)
    if match:
        return match.groups()
    if "(" in path or ")" in path or path.endswith(".a"):
        raise Unresolved("incomplete archive member reference")
    return None


def resolve_link_loads(link_map, directory, object_names, archives):
    """Bind every LOAD to its ordered input file and return the same resolver for map entries."""
    inputs = {name: directory/name for name in object_names} | archives
    identities = {}
    for name, path in inputs.items():
        stat = path.stat()
        identity = stat.st_dev, stat.st_ino
        if identity in identities:
            raise Unresolved("ambiguous file identity in ordered link")
        identities[identity] = name

    def input_name(spelling):
        stat = (directory/spelling).stat()
        identity = stat.st_dev, stat.st_ino
        require(identity in identities)
        return identities[identity]

    loads = [input_name(n) for n in link_map.loads]
    require(len(set(loads)) == len(loads))
    if set(loads) != set(inputs):
        raise Unresolved("missing loaded input")
    require(loads == list(inputs))

    return input_name


def bind_archive_references(link_map, input_name, archives):
    """Canonicalise every archive record before inspecting either archive's members."""
    def member_name(pair):
        library, member = pair
        name = input_name(library)
        require(name in archives)
        return f"{name}({member})"

    def owner(path):
        pair = archive_member(path)
        return member_name(pair) if pair else input_name(path)

    bound = copy(link_map)
    bound.common_allocations = [(owner(p), name, size) for p, name, size in link_map.common_allocations]
    bound.common_locations = [(owner(p), name, addr) for p, name, addr in link_map.common_locations]
    bound.extractions = []
    for target, caller, symbol in link_map.extractions:
        selected = archive_member(target)
        if selected is None:
            raise Unresolved("missing archive extraction identity")
        parent = archive_member(caller)
        caller = member_name(parent) if parent else input_name(caller)
        bound.extractions.append((member_name(selected), caller, symbol))

    bound.inputs = []
    for row in link_map.inputs:
        member = archive_member(row.path)
        if member:
            row = replace(row, path=member_name(member))
        elif row.path.endswith(".o"):
            # Loose contributions use the same keys as their verified link arguments.
            row = replace(row, path=input_name(row.path))
        bound.inputs.append(row)
    require(len(bound.inputs) == len(set(bound.inputs)))
    return bound


def verify_common_allocations(link_map, roots, selected, libraries):
    """Reconcile archive COMMON ownership and the member's allocated extent in RAM."""
    common = {path: {s.name: s for s in obj.symbols if s.section == 0xfff2}
              for path, obj in selected.items()}
    relevant_names = {name for symbols in common.values() for name in symbols}
    allocations = defaultdict(dict)
    allocation_owner = {}
    for path, name, size in link_map.common_allocations:
        member = archive_member(path)
        if not member and name not in relevant_names:
            continue
        if member and path not in selected:
            if member[0] in libraries:
                members = [m for m in libraries[member[0]].members if m.name == member[1]]
                require(members)
                if len(members) == 1:
                    require(any(s.section == 0xfff2 and s.name == name for s in Elf(members[0].data).symbols))
            raise Unresolved("missing selection evidence for common allocation owner")
        matches = [s for s in roots[path].symbols if s.name == name and s.section == 0xfff2]
        require(matches and name not in allocations[path])
        definitions = [s for obj in roots.values() for s in obj.symbols
                       if s.name == name and s.binding in (1, 2) and s.section]
        if len(matches) != 1 or definitions != matches:
            raise Unresolved("ambiguous common definition")
        symbol, = matches
        require(size == symbol.size and symbol.value > 0 and symbol.value & (symbol.value-1) == 0)
        allocations[path][name] = symbol
        allocation_owner[name] = path

    for path, name, _ in link_map.common_locations:
        if name in allocation_owner:
            require(path == allocation_owner[name])

    for path, symbols in common.items():
        contributions = [r for r in link_map.inputs if r.name == "COMMON" and r.path == path]
        if not symbols:
            require(not contributions)
            continue
        if not contributions or allocations[path].keys() != symbols.keys():
            raise Unresolved("missing member COMMON allocation or contribution")
        require(len(contributions) == 1)
        row, = contributions
        require(row.output == ".bss" and row.size_before_relaxing is None)
        if len(link_map.bss) != 1:
            raise Unresolved("missing unique BSS bounds")
        lo, hi = link_map.bss[0]
        end = row.address + row.size
        require(lo <= row.address <= end <= hi and row.address % max(s.value for s in symbols.values()) == 0)
        occupied = [(r.address, r.size) for r in link_map.inputs if r.output == ".bss" and r is not row]
        require(all(n == 0 or a+n <= row.address or end <= a for a,n in occupied + link_map.bss_fills))

        # ld lists allocations in allocation order. Each symbol can introduce
        # only the padding necessary for its ELF alignment inside this member.
        cursor = row.address
        addresses = {}
        for name, symbol in allocations[path].items():
            cursor = (cursor + symbol.value-1) & -symbol.value
            addresses[name] = cursor
            cursor += symbol.size
        require(cursor == end)
        observed = [(name, addr) for p, name, addr in link_map.common_locations if p == path]
        require(len(dict(observed)) == len(observed) and all(addresses.get(n) == a for n,a in observed))


def selection_evidence(link_map, objects, libraries):
    """Consume all archive extractions and contributions in link order, across both archives."""
    roots = dict(objects)
    selected = {}
    available = {name for obj in roots.values() for name in obj.definitions}
    names = list(libraries)
    order = {name: index for index, name in enumerate(names)}
    last_archive = 0

    def finish_scan(archive):
        pending = set().union(*(obj.undefined for obj in roots.values())) - available
        if any(name in pending for name, _ in archive.index):
            raise Unresolved("missing extraction witness for unresolved symbol")

    for target, caller, symbol in link_map.extractions:
        pair = archive_member(target)
        if pair is None or pair[0] not in libraries or caller not in roots:
            raise Unresolved("unresolved extraction context")
        current = order[pair[0]]
        require(current >= last_archive)
        # A definition selected later cannot explain a missing extraction from an earlier archive.
        for previous in names[last_archive:current]:
            finish_scan(libraries[previous])
        last_archive = current
        require(target not in roots)
        archive = libraries[pair[0]]
        choices = [i for n, i in archive.index if n == symbol]
        require(choices and archive.members[choices[0]].name == pair[1])
        if sum(m.name == pair[1] for m in archive.members) != 1:
            raise Unresolved("ambiguous archive occurrence")
        obj = Elf(archive.members[choices[0]].data)
        require(symbol in roots[caller].undefined and symbol in obj.definitions and symbol not in available)
        roots[target] = selected[target] = obj
        available.update(obj.definitions)

    verify_common_allocations(link_map, roots, selected, libraries)
    represented = set()
    for row in link_map.inputs:
        pair = archive_member(row.path)
        if not pair:
            continue
        if pair[0] not in libraries:
            raise Unresolved("unresolved contributing archive")
        require(any(m.name == pair[1] for m in libraries[pair[0]].members))
        if row.path not in selected:
            raise Unresolved("missing extraction witness for contributing member")
        if row.name == "COMMON":
            index = "COMMON"
        else:
            matches = [i for i, s in enumerate(selected[row.path].sections)
                       if s.name == row.name and s.size == row.input_size]
            require(matches)
            if len(matches) != 1:
                raise Unresolved("ambiguous member contribution")
            index, = matches
        identity = row.path, index
        require(identity not in represented)
        represented.add(identity)
    allocated = {(path, i) for path, obj in selected.items() for i, section in enumerate(obj.sections)
                 if section.flags & 2 and section.size}
    if not represented.issuperset(allocated) or {path for path, _ in represented} != set(selected):
        raise Unresolved("incomplete member contributions")
    for name in names[last_archive:]:
        finish_scan(libraries[name])
    return selected
