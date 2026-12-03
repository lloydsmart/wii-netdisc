"""GNU ar containers and ld's archive-member extraction evidence (private)."""

from collections import Counter, defaultdict
from copy import copy
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
import re
import struct

from .attribution_elf import Elf, ElfSections, EvidenceError, Unresolved, extent, require


def archive_name(data):
    try:
        return data.decode("ascii")
    except UnicodeDecodeError as exc:
        raise Unresolved("unsupported private archive name") from exc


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
            name = archive_name(header[:16]).rstrip()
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
                    name = archive_name(long_names[start:stop])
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
        self.index = [(archive_name(name), headers[offset]) for name, (offset,) in zip(names, offsets)]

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


MEMBER_REFERENCE = re.compile(r"([^()\s]+)\(([^()\s/]+)\)")


def archive_member(path):
    match = MEMBER_REFERENCE.fullmatch(path)
    if match:
        return match.groups()
    if "(" in path or ")" in path or path.endswith(".a"):
        raise Unresolved("incomplete archive member reference")
    return None


class LinkInputs:
    """Identify each available input independently of the complete ordered LOAD check."""
    def __init__(self, directory, object_names, archives, spellings, *, runtime_known):
        self.directory = directory
        self.archives = archives
        inputs = {name: directory/name for name in object_names} | archives
        self.expected = list(inputs)
        identities = defaultdict(list)
        for name, path in inputs.items():
            identity = self.file_id(path)
            if identity is not None:
                identities[identity].append(name)
        self.names = {identity: names[0] for identity, names in identities.items() if len(names) == 1}
        self.identified = set(self.names.values())
        self.exhaustive = runtime_known and len(self.names) == len(inputs)
        self.load_ids = [self.file_id(directory/spelling) for spelling in spellings]
        self.known_loads = [self.names[i] for i in self.load_ids if i in self.names]
        self.loaded = set(self.known_loads)

    @staticmethod
    def file_id(path):
        try:
            stat = path.stat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        return stat.st_dev, stat.st_ino

    def input_name(self, spelling, *, allow_unknown=False):
        identity = self.file_id(self.directory/spelling)
        if identity in self.names:
            return self.names[identity]
        if allow_unknown:
            return spelling
        if identity is None or not self.exhaustive:
            raise Unresolved("missing or ambiguous input identity")
        raise EvidenceError("file outside the verified input identities")

    def verify_order(self):
        # Missing entries cannot explain a duplicate or reversal among known entries.
        require(self.known_loads == [name for name in self.expected if name in self.loaded])
        if not self.exhaustive:
            raise Unresolved("incomplete expected input identities")
        require(all(i is None or i in self.names for i in self.load_ids))
        if None in self.load_ids or self.known_loads != self.expected:
            raise Unresolved("missing loaded input")
        return True


def bind_archive_references(link_map, input_name, archives):
    """Bind known file identities without requiring every archive reference to be interpretable."""
    def canonical(path):
        member = MEMBER_REFERENCE.fullmatch(path)
        if member:
            library = input_name(member[1], allow_unknown=True)
            return f"{library}({member[2]})" if library in archives else path
        return input_name(path, allow_unknown=True)

    bound = copy(link_map)
    bound.inputs = [replace(row, path=canonical(row.path)) if row.path != "linker stubs" else row
                    for row in link_map.inputs]
    bound.extractions = [(canonical(target), canonical(caller), symbol)
                         for target, caller, symbol in link_map.extractions]
    bound.common_allocations = [(canonical(p), name, size) for p, name, size in link_map.common_allocations]
    bound.common_locations = [(canonical(p), name, addr) for p, name, addr in link_map.common_locations]
    return bound


def verify_archive_references(bound, input_name, archives):
    """Interpret the bound references after checking the map for duplicate placements."""
    references = [(target, "target") for target, _, _ in bound.extractions]
    references.extend((caller, "owner") for _, caller, _ in bound.extractions)
    references.extend((p, "owner") for p, _, _ in bound.common_allocations + bound.common_locations)
    references.extend((row.path, "placement") for row in bound.inputs)
    complete = True
    for path, role in references:
        try:
            pair = archive_member(path)
            if pair:
                require(input_name(pair[0]) in archives)
            elif role == "target":
                complete = False
            elif role == "owner" or path.endswith(".o"):
                input_name(path)
        except Unresolved:
            complete = False
    if not complete:
        raise Unresolved("incomplete archive references")
    return True


def contributing_members(link_map, library, archive):
    """Keep verified section tables and check contributing member payloads before selection."""
    names = set()
    for row in link_map.inputs:
        member = MEMBER_REFERENCE.fullmatch(row.path)
        if member and member[1] == library:
            names.add(member[2])
    members = defaultdict(list)
    for member in archive.members:
        members[member.name].append(member)
    tables = {}
    consistent = True
    for name in names:
        if name not in members:
            consistent = False
            continue
        if len(members[name]) != 1:
            continue
        try:
            table = ElfSections(members[name][0].data)
            tables[f"{library}({name})"] = table
            # A malformed symbol or relocation payload still contradicts the
            # archive check, including when incomplete selection cannot inspect it.
            Elf(table)
        except Unresolved:
            continue  # The selection check still requires interpretable evidence for this member.
        except EvidenceError:
            consistent = False
    return consistent, tables


def verify_common_allocations(link_map, roots, selected, libraries, *, loose_owners=None):
    """Reconcile COMMON declarations and ld allocations with retained or discarded storage."""
    common = {path: {s.name: s for s in obj.symbols if s.section == 0xfff2}
              for path, obj in selected.items()}
    relevant_names = {name for symbols in common.values() for name in symbols}
    allocations = defaultdict(dict)
    allocation_owner = {}
    for path, name, size in link_map.common_allocations:
        member = archive_member(path)
        if loose_owners is not None:
            require(path in selected and name in common[path])
        if not member and name not in relevant_names:
            continue
        if member and path not in selected:
            if member[0] in libraries:
                members = [m for m in libraries[member[0]].members if m.name == member[1]]
                require(members)
                if len(members) == 1:
                    require(any(s.section == 0xfff2 and s.name == name for s in Elf(members[0].data).symbols))
            raise Unresolved("missing selection evidence for common allocation owner")
        require(path in roots)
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
        if loose_owners is not None:
            require(name in allocation_owner)
        if name in allocation_owner:
            require(path == allocation_owner[name])

    if loose_owners is not None:
        require(all(row.path in selected for row in link_map.inputs if row.name == "COMMON"))
    storage = {}
    for path, symbols in common.items():
        contributions = [r for r in link_map.inputs if r.name == "COMMON" and r.path == path]
        if not symbols:
            require(not contributions)
            continue
        if not contributions or allocations[path].keys() != symbols.keys():
            raise Unresolved("missing member COMMON allocation or contribution")
        require(len(contributions) == 1)
        row, = contributions
        require(row.size_before_relaxing is None and row.input_size_known)
        end = row.address + row.size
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
        if row.output == "discarded":
            # ld 2.20.1 reports the synthetic input extent even after GC.
            # The allocation table still describes its layout from offset zero.
            require(row.address == 0 and row.size > 0 and not observed)
            storage.update(dict.fromkeys(symbols))
            continue
        require(row.output == ".bss")
        if len(link_map.bss) != 1:
            raise Unresolved("missing unique BSS bounds")
        lo, hi = link_map.bss[0]
        require(
            lo <= row.address <= end <= hi
            and row.address % max(s.value for s in symbols.values()) == 0
        )
        occupied = [
            (r.address, r.size) for r in link_map.inputs if r.output == ".bss" and r is not row
        ]
        require(
            all(
                n == 0 or a + n <= row.address or end <= a for a, n in occupied + link_map.bss_fills
            )
        )
        if loose_owners is not None and path in loose_owners:
            require(dict(observed) == addresses)
        require(len(dict(observed)) == len(observed) and all(addresses.get(n) == a for n,a in observed))
        storage.update({n: (addr, symbols[n].size) for n, addr in addresses.items()})
    return storage


def verify_linked_common(elf, storage):
    """Corroborate the map dispositions with the successful, unstripped link."""
    require(not storage or elf.symtab is not None)
    for name, placement in storage.items():
        definitions = [
            s for s in elf.symbols if s.name == name and s.binding in (1, 2) and s.section
        ]
        if placement is None:
            require(not definitions)
        else:
            require(len(definitions) == 1)
            (symbol,) = definitions
            require(
                (symbol.value, symbol.size) == placement
                and symbol.section < len(elf.sections)
                and elf.sections[symbol.section].name == ".bss"
            )


def selection_evidence(link_map, objects, libraries):
    """Consume all archive extractions and contributions in link order, across both archives."""
    link_map.require_complete()
    roots = dict(objects)
    selected = {}
    available = {name for obj in roots.values() for name in obj.definitions}
    names = list(libraries)
    order = {name: index for index, name in enumerate(names)}
    last_archive = 0

    def common_callers(name):
        return {p for p, obj in roots.items() for s in obj.symbols
                if s.name == name and s.binding == 1 and s.section == 0xfff2}

    def common_target(archive, choices, name):
        # binutils 2.20.1 bfd/elflink.c, elf_link_add_archive_symbols:
        # a COMMON hash entry triggers a member search for a global data
        # definition. An index entry alone can designate another tentative.
        for i in choices:
            candidates = [s for s in Elf(archive.members[i].data).symbols
                          if s.name == name and s.binding in (1, 2) and s.section]
            require(candidates)
            if len(candidates) != 1:
                raise Unresolved("ambiguous archive definition")
            symbol, = candidates
            if symbol.binding == 2 or symbol.section == 0xfff2 or symbol.kind in (2, 13):
                continue
            if symbol.kind not in (0, 1):
                raise Unresolved("unsupported common resolution")
            return i
        return None

    def has_strong_definition(name):
        # bfd/linker.c link_action at 7f56ba6d9c7a2c4b27f54b3cabcb2524611937d3
        # keeps COMMON when combined with a weak definition in either input order.
        return any(s.name == name and s.binding == 1 and s.section not in (0, 0xfff2)
                   for obj in roots.values() for s in obj.symbols)

    resolved_commons = set()

    def finish_scan(archive):
        pending = set().union(*(obj.undefined for obj in roots.values())) - available
        for name in {n for n, _ in archive.index if n in available}:
            if common_callers(name) and not has_strong_definition(name):
                if common_target(archive, [i for n,i in archive.index if n == name], name) is not None:
                    raise Unresolved("missing extraction witness for tentative common")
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
        require(choices and any(archive.members[i].name == pair[1] for i in choices))
        callers = common_callers(symbol)
        if callers:
            if len(callers) != 1 or has_strong_definition(symbol):
                raise Unresolved("ambiguous tentative definition")
            require(caller in callers)
            index = common_target(archive, choices, symbol)
            require(index is not None)
            resolved_commons.add(symbol)
        else:
            require(symbol in roots[caller].undefined and symbol not in available)
            index = choices[0]
        require(archive.members[index].name == pair[1])
        if sum(m.name == pair[1] for m in archive.members) != 1:
            raise Unresolved("ambiguous archive occurrence")
        obj = Elf(archive.members[index].data)
        require(symbol in obj.definitions)
        roots[target] = selected[target] = obj
        available.update(obj.definitions)

    require(not any(name in resolved_commons for _, name, _ in
                    link_map.common_allocations + link_map.common_locations))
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
