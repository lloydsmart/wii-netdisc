"""Closed ADR 0010 artifact schema, attribution result derivation and single-file publication."""

import json

from .attribution_elf import ROLES, require
from .attribution_map import CONTENTS, FUNCTIONS, OWNERS, account_cells, difference, union
from . import experimental_dip_inspect as inspect
from .attribution_reproduction import MEASURED
from .experimental_dip_evidence import SHA, U32, choices, integer, matches, optional_u32, pattern

SIDE = choices("stock selector")
OBJECT = set(FUNCTIONS)
U16 = integer(0, 65535)
STATE = choices("pass mismatch unresolved")
CHECKS = choices("""inputs stock-layout four-objects inventory stock-archive selector-archive
    stock-archive-reconstruction selector-archive-reconstruction archive-members libgcc ordered-recipes
    selector-construction ordered-link selector-link-digest-history selector-overflow selector-partial-map
    historical-placement stock-account selector-account""")
PLACEMENT = choices("""inputs stock-layout four-objects inventory archive-members libgcc ordered-recipes
    selector-construction ordered-link selector-overflow selector-partial-map""")
PREREQUISITES = {
    "inputs": {"stock-layout"},
    "four-objects": {"inputs"}, "inventory": {"four-objects"},
    "stock-archive": {"inventory"}, "selector-archive": {"inventory"},
    "stock-archive-reconstruction": {"stock-archive"}, "selector-archive-reconstruction": {"selector-archive"},
    "ordered-recipes": {"inventory"}, "selector-construction": {"ordered-recipes"},
    "selector-link-digest-history": {"selector-archive"}, "ordered-link": {"ordered-recipes", "selector-archive", "stock-archive"},
    "selector-overflow": {"ordered-recipes"}, "selector-partial-map": {"selector-overflow"},
    "archive-members": {"stock-archive", "selector-archive"}, "libgcc": {"archive-members"},
    "historical-placement": {"selector-partial-map", "libgcc", "selector-link-digest-history"},
    "stock-account": {"historical-placement"}, "selector-account": {"historical-placement"},
}
SCHEMA = {
    "run": [integer(1,1), {MEASURED}, pattern("[0-9a-f]{40}"), integer(1, 2**64-1), integer(1,1)],
    "check": [CHECKS, STATE],
    "control": [choices("original-elf normalised-map"), SHA],
    "object-id": [SIDE, OBJECT, U32, SHA],
    "span": [SIDE, choices("exe ram"), U32],
    "output": [SIDE, choices("init text"), U32, U32],
    "section": [SIDE, OBJECT, U16, choices("init text other unnamed"), U32, choices("placed discarded unresolved")],
    "symbol": [SIDE, OBJECT, U16, U16, lambda v: v is None or type(v) is str and any(v in d for d in FUNCTIONS.values()),
               choices("reviewed unnamed generated other"), optional_u32, optional_u32],
    "call-reloc": [SIDE, {"plugin"}, U16, set(ROLES), choices("complete incomplete unavailable"),
                   lambda v: v is None or U16(v)],
    "place": [SIDE, OBJECT, U16, U32, choices("init text"), U32, U32],
    "slice": [SIDE, U32, U32, set(OWNERS), set(CONTENTS)],
    "result": [choices("reconciled limited unresolved"), choices("none interrupted identity construction layout coverage ambiguous withheld"),
               choices("exact different unresolved"), STATE, choices("reproduced unresolved")],
}
KEYS = {"run": 0, "check": 1, "control": 1, "object-id": 2, "span": 2, "output": 2, "section": 3,
        "symbol": 4, "call-reloc": 4, "place": 4, "slice": 2, "result": 0}


def terminal(checks, limited=False, withheld=False):
    archives = [checks.get(s+"-archive") for s in ("stock", "selector")]
    actual = "different" if "mismatch" in archives else "exact" if archives == ["pass","pass"] else "unresolved"
    fresh = checks.get("archive-members", "unresolved")
    reproduced = checks.get("historical-placement") == "pass"
    if reproduced:
        require(all(checks.get(k) == "pass" for k in PLACEMENT))
        complete = all(checks.get(s+"-account") == "pass" for s in SIDE)
        state = "limited" if limited or withheld else "reconciled"
        reason = "withheld" if withheld else "coverage" if limited else "none"
        if not complete:
            state, reason = "unresolved", "interrupted"
    else:
        state, reason = "unresolved", "interrupted"
        for category, names in (
            ("identity", ("inputs", "four-objects", "inventory", "selector-partial-map")),
            ("construction", ("archive-members", "libgcc", "ordered-recipes", "selector-construction", "ordered-link")),
            ("layout", ("stock-layout", "selector-overflow"))):
            if any(checks.get(k) in ("mismatch", "unresolved") for k in names):
                reason = category
                break
    return ["result", state, reason, actual, fresh, "reproduced" if reproduced else "unresolved"]


def validate(rows):
    require(2 <= len(rows) <= 8192 and rows[0][0] == "run" and rows[-1][0] == "result")
    seen = set()
    for row in rows:
        require(type(row) is list and row and type(row[0]) is str and row[0] in SCHEMA)
        kind, *v = row
        fields = SCHEMA[kind]
        require(len(v) == len(fields) and all(matches(rule, value) for rule, value in zip(fields, v)))
        key = tuple(row[:1 + KEYS[kind]])
        require(key not in seen)
        seen.add(key)
        if kind == "symbol":
            require(v[3] > 0)
            require((v[4] is not None) == (v[5] == "reviewed") and (v[4] is None or v[4] in FUNCTIONS[v[1]]))
        if kind == "call-reloc":
            require((v[4] == "complete") == (v[5] is not None))
        if kind in ("symbol", "call-reloc", "place"):
            require(("section", *v[:3]) in seen)
        if kind == "section":
            require(v[2] > 0 and ("object-id", *v[:2]) in seen)
        if kind == "place":
            require(("output", v[0], v[4]) in seen and v[6] > 0)
        if kind == "slice":
            require(("span", v[0], "exe") in seen and v[2] > 0)
    checks = {r[1]: r[2] for r in rows if r[0] == "check"}
    for name in checks:
        require(PREREQUISITES.get(name, set()) <= checks.keys())
    if "inputs" in checks:
        require(checks.get("stock-layout") == "pass")
    if checks.get("archive-members") == "pass" or checks.get("ordered-link") == "pass":
        require(all(checks.get(s+"-archive") in ("pass", "mismatch") for s in SIDE))
    if checks.get("selector-link-digest-history") == "pass":
        require(checks.get("selector-archive") == "pass")
    for name in ("selector-construction", "ordered-link"):
        if checks.get(name) == "pass":
            require(checks.get("ordered-recipes") == "pass")
    if checks.get("inventory") == "pass":
        require(checks.get("four-objects") == "pass")
    if checks.get("four-objects") == "pass":
        require(all(("object-id", s, o) in seen for s in SIDE for o in OBJECT))
    controls = {r[1]: r[2] for r in rows if r[0] == "control"}
    expected = {"original-elf": inspect.STOCK_ELF, "normalised-map": inspect.STOCK_MAP}
    require(all(expected[k] == digest for k,digest in controls.items()))
    if checks.get("stock-layout") == "pass":
        require(controls == expected)
    if "historical-placement" in checks:
        states = [checks.get(k) for k in PLACEMENT]
        derived = "mismatch" if "mismatch" in states else "pass" if all(s == "pass" for s in states) else "unresolved"
        require(checks["historical-placement"] == derived)
    if checks.get("historical-placement") == "pass" and checks.get("selector-archive") == "pass":
        require(checks.get("selector-link-digest-history") == "pass")
    validate_ranges(rows, checks)
    if all(checks.get(s+"-account") == "pass" for s in SIDE):
        difference(rows, {"stock": 6708, "selector": 8932})
    require(rows[-1] == terminal(checks, coverage_limited(rows)))
    return rows


def coverage_limited(rows):
    if any(r[0] == "slice" and r[-1] == "residual" or r[0] == "section" and r[-1] == "unresolved"
           or r[0] == "call-reloc" and r[-2] != "complete" or r[0] == "symbol" and None in r[-2:]
           for r in rows):
        return True
    roles = {tuple(r[1:5]) for r in rows if r[0] == "call-reloc"}
    if any((*r[1:4], role) not in roles for r in rows
           if r[0] == "section" and r[2] == "plugin" and r[4] in ("text", "init") for role in ROLES):
        return True
    # Even fully placed object payload can lack corroborated function ownership.
    symbols = {}
    for row in rows:
        if row[0] == "symbol":
            offset, size = row[-2:]
            symbols.setdefault(tuple(row[1:4]), []).append((offset, offset+size))
    outputs = {(r[1],r[2]): r[3] for r in rows if r[0] == "output"}
    mapped = {}
    data = [(r[1],r[2],r[2]+r[3]) for r in rows if r[0] == "slice" and r[-1] in ("embedded-data", "literal-pool")]
    for tag, *v in rows:
        if tag == "place":
            side, obj, index, start, out, offset, size = v
            address = outputs[side,out] + offset
            mapped.setdefault((side,obj), []).append((address,address+size))
            ranges = [*symbols.get((side,obj,index), ())]
            ranges.extend((start+max(a,address)-address, start+min(b,address+size)-address)
                          for s,a,b in data if s == side and a < address+size and address < b)
            if not any(a <= start and start+size <= b for a,b in union(ranges)):
                return True
    mapped = {key: union(ranges) for key,ranges in mapped.items()}
    for row in rows:
        if row[0] == "slice" and row[4] in OBJECT:
            _, side, offset, size, obj, _ = row
            if not any(a <= offset and offset+size <= b for a,b in mapped.get((side,obj), ())):
                return True
    return False


def validate_ranges(rows, checks):
    sections = {tuple(r[1:4]): r for r in rows if r[0] == "section"}
    outputs = {(r[1],r[2]): r for r in rows if r[0] == "output"}
    spans = {(r[1],r[2]): r[3] for r in rows if r[0] == "span"}
    sizes = {"stock": inspect.STOCK_SPAN, "selector": {"exe": 8932, "ram": 246976}}
    basis = {"stock": "stock-layout", "selector": "selector-overflow"}
    for (side, region), length in spans.items():
        require(checks.get(basis[side]) == "pass" and length == sizes[side][region])
    for side in SIDE:
        if checks.get(basis[side]) == "pass":
            require(all((side, r) in spans for r in ("exe", "ram")))
        if checks.get(side+"-account") == "pass":
            require(checks.get("historical-placement") == "pass" and checks.get(basis[side]) == "pass")
            require(all((side, out) in outputs for out in ("init", "text")))
            init, text = outputs[side,"init"], outputs[side,"text"]
            require(init[3:] == [0,20] and text[3:] == [32, spans[side,"exe"]-32])
    slices = {}
    output_ranges = {}
    symbol_ids = set()
    placed = {}
    destinations = {}
    owners = {s: [(r[2], r[2]+r[3], r[4]) for r in rows if r[:2] == ["slice", s]] for s in SIDE}
    for tag, *v in rows:
        if tag == "output":
            require((v[0], "exe") in spans and v[2] + v[3] <= spans[v[0], "exe"])
            output_ranges.setdefault(v[0], []).append((v[2], v[2]+v[3]))
        elif tag == "slice":
            end = v[1]+v[2]
            require(end <= spans[v[0], "exe"])
            slices.setdefault(v[0], []).append((v[1], end))
            inside = False
            for (side, _), output in outputs.items():
                if side == v[0]:
                    stop = output[3]+output[4]
                    require(not any(v[1] < edge < end for edge in (output[3], stop)))
                    inside |= output[3] <= v[1] and end <= stop
            if inside:
                require(v[4] != "alignment-gap")
            elif all((v[0], out) in outputs for out in ("init", "text")):
                require(v[3:] in (["unknown", "residual"], ["linker", "alignment-gap"]))
        elif tag == "symbol":
            side, obj, index, number, _, _, offset, size = v
            key = (side, obj, number)
            require(key not in symbol_ids)
            symbol_ids.add(key)
            require((offset or 0) + (size or 0) <= sections[side,obj,index][5])
        elif tag == "place":
            side, obj, index, offset, output, relative, size = v
            section = sections[side,obj,index]
            require(section[-1] != "discarded" and offset + size <= section[5])
            require(relative + size <= outputs[side,output][4])
            start = outputs[side,output][3]+relative
            require(all(owner == obj for a,b,owner in owners[side] if a < start+size and start < b))
            placed.setdefault((side,obj,index), []).append((offset, offset+size))
            destinations.setdefault((side,output), []).append((relative, relative+size))
    for ranges in [*placed.values(), *destinations.values(), *output_ranges.values(), *slices.values()]:
        ranges.sort()
        require(all(b <= c for (_,b),(c,_) in zip(ranges, ranges[1:])))
    for side in SIDE:
        if checks.get(side+"-account") == "pass":
            account_cells(rows, side, spans[side, "exe"])
    for key, section in sections.items():
        if section[-1] == "placed":
            require(sum(b-a for a,b in placed.get(key, ())) == section[5])


def publish(expected, destination, candidate=None, *, withhold=False):
    # The caller computes expected from read-only scratch. Never accept a self-attesting journal.
    if withhold:
        return False  # Suppress every identifying join, including the object and run identities.
    validate(expected)
    if candidate is not None:
        validate(candidate)
        require(candidate == expected)
    content = "".join(json.dumps(r, separators=(",", ":"), allow_nan=False)+"\n" for r in expected).encode("ascii")
    require(len(content) <= 1024*1024 and destination.resolve() == destination)
    destination.mkdir(mode=0o700)
    path = destination/"attribution.jsonl"
    with path.open("xb") as stream:
        stream.write(content)
    require(path.is_file() and path.resolve() == path and path.stat().st_nlink == 1 and list(destination.iterdir()) == [path])
    return True
