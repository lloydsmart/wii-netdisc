"""Owner-gated ADR 0010 build entry and restricted, read-only evidence collector."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile

from . import attribution_reproduction as repro
from . import experimental_dip_inspect as inspect
from . import experimental_selector as selector
from .attribution_archive import Archive, archive_member, bind_archive_references, resolve_link_loads, selection_evidence
from .attribution_elf import Elf, EvidenceError, Unresolved, require
from .attribution_map import LinkMap, account, difference
from .attribution_publication import PLACEMENT, publish, terminal
from .attribution_reproduction import SIDES, Witness, identity
from .dip_footprint import plain_text

stock = repro.stock
DIP = selector.direct.DIP
WORKFLOW = "selector-footprint-attribution.yml"
HISTORICAL_TOOLS = "/home/runner/work/_temp/dip-sizing/devkitARM"
MAP = stock.DIP.with_suffix(".map")
ORIGINAL = stock.DIP.with_suffix(".elf.orig")


def checkout(env):
    git = ["git", "-C", str(stock.ROOT)]
    head = subprocess.check_output(git+["rev-parse", "HEAD"], text=True).strip()
    selector.adapter.require_dispatch(env, head, WORKFLOW)
    require(subprocess.run(git+["symbolic-ref", "-q", "HEAD"], stdout=subprocess.DEVNULL).returncode == 1)
    return head


def private_rows(path, steps, env):
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= 16*1024**2)
    rows = [json.loads(line) for line in plain_text(path.read_bytes()).splitlines()]
    footer = [["workflow", k, steps[k]] for k in ("provision", "retrieve", "measure")]
    if any(r[0] == "workflow" for r in rows):
        require(rows[-3:] == footer)
    else:
        rows.extend(footer)
    for row in rows:
        selector.direct.validate(row, selector.SCHEMA, selector.INPUTS)
    selector.adapter.validate_journal(rows, selector)
    require(rows[0] == ["stage", "approval"])
    runner = {"image": env["ImageOS"], "version": env["ImageVersion"], "attempt": 1,
              "run": int(env["GITHUB_RUN_ID"]), "uid": os.getuid()}
    require(all(r[2] == runner[r[1]] for r in rows if r[0] == "runner"))
    require(all(r[2] == env["APPROVED_SHA"] for r in rows if r[:2] == ["revision", "checkout"]))
    return rows


def private_listing(root, toolchain, label, args, elf, sink):
    require(root.name == "control" and label == "symbols" and args == ["nm", "-nS"])
    path = root.parent/"control-symbols.txt"
    _, digest = identity(path)
    distribution = toolchain.parent.parent/"dip-sizing-inputs/r32.tar.gz"
    require(stock.digest(distribution) == stock.R32_HASH)
    nm = toolchain/"bin/arm-eabi-nm"
    with tarfile.open(distribution, "r:gz") as archive:
        members = {m.name.removeprefix("./"): m for m in archive.getmembers()}
        require(repro.distribution_digest(archive, members, toolchain, nm) == stock.digest(nm))
    fresh = subprocess.check_output([nm, "-nS", elf], stderr=subprocess.PIPE)
    require(fresh == path.read_bytes())
    sink.write("private-digest", "control", "symbols", digest)
    return fresh.decode("ascii")


class EndOfPrefix(Exception):
    """The last observed write was verified. The next operation was never witnessed."""


class JournalReplay:
    policy = selector

    def __init__(self, observed, complete):
        self.observed = observed
        self.complete = complete
        self.position = 0

    def write(self, *fields):
        require(self.position < len(self.observed) and list(fields) == self.observed[self.position])
        self.position += 1
        if not self.complete and self.position == len(self.observed):
            raise EndOfPrefix

    def finish(self):
        require(self.position == len(self.observed))


def replay_stock_inspection(rows, work):
    inspected = {"section", "region", "load", "gap", "fill", "symbol", "dependency"}
    observed = [r for r in rows if r[0] in inspected or r[:2] in (["check", "stock-elf"], ["check", "map-normalised"])
                or r[:3] == ["private-digest", "control", "symbols"]]
    mismatch = ["outcome", "control-mismatch"] in rows
    complete = ["stage", "patch"] in rows or mismatch
    if not observed and not complete:
        return
    replay = JournalReplay(observed, complete)
    try:
        inspect.inspect(work/"control", work/"devkitARM", replay, listing_reader=private_listing)
    except EndOfPrefix:
        pass
    except inspect.ControlMismatch:
        require(mismatch)
    else:
        require(not mismatch)
    replay.finish()


def replay_partial_objects(root, replay):
    for name in selector.OBJECTS:
        path = root/DIP/name
        if not path.is_file():
            continue
        # size -A either returns the whole listing for one object or raises
        # before its first section is recorded.
        if replay.observed[replay.position][:3] == ["private-digest", "probe", "inspection"]:
            return False
        for section in Elf(path.read_bytes()).sections[1:]:
            if section.kind in (2, 3, 4, 9) or not re.fullmatch(r"[.\w]+", section.name):
                continue
            family = next((n for n in selector.direct.SECTIONS | {".comment", ".ARM.attributes"}
                           if section.name == n or section.name.startswith(n+".")), "other")
            replay.write("object", name, family, section.size)
    return True


def replay_probe(rows, work):
    marker = ["stage", "probe"]
    if marker not in rows:
        return False
    events = [r for r in rows[rows.index(marker)+1:] if r[0] != "workflow"]
    validation_error = ["diagnostic", "validation", "inspect", 0, "error", "validation-failed"]
    inspection = ["private-digest", "probe", "inspection"]
    if validation_error in events:
        stop = events.index(validation_error)
        if not stop or events[stop-1][:3] != inspection:
            # main() caught an exceptional stop outside the local inspection handler.
            # It can only append its failure footer to the genuine prefix.
            tail = events[stop+1:]
            require(len(tail) <= 2 and (not tail or tail[0][:3] == ["private-digest", "prepare", "environment"]))
            require(len(tail) < 2 or tail[1] == ["outcome", "invalid-evidence"])
            events = events[:stop]
    if not events:
        return False

    replay = JournalReplay(events, complete=False)
    root, log = work/"probe", work/"probe.log"
    toolchain = work/"devkitARM"
    verified = False
    try:
        # Use the producer's writes for the log, complete artifact inventory and
        # diagnostics. Each subsequent operation consumes the same journal cursor.
        repro.paired.build_records("probe", root, log, replay)
        trace = log.read_text(errors="replace")
        failed = not (root/ORIGINAL).is_file() or bool(re.search(r"^make(?:\[\d+\])?: \*\*\*", trace, re.M))
        inspection_error = not failed and events[replay.position][:3] == inspection
        if not inspection_error:
            # A failure before the link legitimately produces no construction records.
            # If complete_link would write them, they are mandatory even when the
            # offered journal starts its overflow inspection immediately instead.
            verified = repro.paired.complete_link(root, toolchain, tuple(repro.OBJECTS), trace, Witness(), failed)
            if verified:
                for row in repro.ordered_trace(root, toolchain, trace, failed):
                    replay.write(*row)

        if failed:
            outcome = repro.paired.build_outcome(trace)
            evidence = []
            try:
                evidence = inspect.overflow(trace, root/MAP, replay)
                unresolved = bool(evidence)
            except inspect.OverflowUnresolved:
                unresolved = True
            if unresolved and outcome not in ("compile-error", "abi-layout-error"):
                outcome = "overflow-evidence-unresolved"
            inspection_error = not replay_partial_objects(root, replay)
            if verified and evidence and outcome == "overflow-evidence-unresolved" and not inspection_error:
                require(not (root/ORIGINAL).exists())
                for record in evidence:
                    replay.write("overflow", *record)
                outcome = "region-overflow"
        else:
            outcome = "linked-inspection-unresolved"
            if not inspection_error:
                require(verified)
                replay.write("build", "probe", "recipes-completed")
                replay.write("build", "probe", "original-linked")
        if inspection_error:
            replay.write(*inspection, identity(work/"inspection.log")[1])
            replay.write(*validation_error)
        repro.paired.finish(work, replay, outcome)
    except EndOfPrefix:
        pass
    replay.finish()
    return verified


def verify_private(rows, work, inputs):
    """Check each affirmative private checkpoint, including prefixes which stop mid-inspection."""
    for tag, *v in rows:
        if tag == "artifact":
            run, path, size, digest = v
            require(identity(work/run/path) == (size, digest))
        elif tag == "pin":
            name, digest = v
            if name == "integration.patch":
                path = selector.FIXTURE/name
            elif name.startswith("stock/"):
                path = work/"control"/name[6:]
            else:
                path = work/"probe"/name
            require(identity(path)[1] == digest)
        elif tag == "private-digest":
            run, name, digest = v
            paths = {"build-log": run+".log", "environment": "preparation.log", "symbols": run+"-symbols.txt",
                     "inspection": "inspection.log"}
            if name in paths:
                require(identity(work/paths[name])[1] == digest)
            elif name == "link-inputs":
                require(selector.link_digest({n: identity(work/run/n) for n in selector.LINK_INPUTS}) == digest)
            elif name in selector.OBJECTS:
                require(selector.construction_digest(name, identity(work/run/DIP/name)[1]) == digest)
            else:
                raise EvidenceError("unexpected private listing")
        elif tag == "check" and v[0] in ("source-tar", "r32"):
            require(identity(work/"inputs.tar" if v[0] == "source-tar" else inputs/"r32.tar.gz")[1] == v[1])
        elif tag == "revision" and v[0] == "d2x":
            observed = subprocess.check_output(["git", "--no-replace-objects", "-C", inputs/"d2x", "show",
                                                "-s", "--format=%H %T %ct", stock.REV], text=True)
            require(observed.split() == [stock.REV, stock.TREE, stock.EPOCH])
        elif tag == "tool":
            prefix = {"gcc": "arm-eabi-gcc (devkitARM release 32)", "ld": "GNU ld (GNU Binutils)",
                      "make": "GNU Make", "python": "Python"}[v[0]]
            require(prefix+" "+v[1] in (work/"preparation.log").read_text().splitlines())
    replay_stock_inspection(rows, work)
    for run in SIDES.values():
        if ["build", run, "recipes-completed"] in rows:
            require((work/run/ORIGINAL).is_file() and (work/run/stock.DIP.with_suffix(".elf")).is_file())
    stage = None
    for row in rows:
        if row[0] == "stage":
            stage = row[1]
        if row[0] == "diagnostic" and row[1] in ("compile", "assembler", "link") and row[-1] != "unsupported-overflow":
            run = "probe" if stage in ("patch", "probe") else "control"
            observed = repro.paired.diagnostics((work/(run+".log")).read_text(), selector.DIAG_FILES)
            require(tuple(row[1:]) in observed)
    return replay_probe(rows, work)



class Comparison:
    def __init__(self, run):
        self.rows = [run]
        self.checks = {}
        self.limited = False

    def check(self, name, operation):
        require(name not in self.checks)
        try:
            result = operation()
            state = "pass" if result else "mismatch"
        except (FileNotFoundError, KeyError, Unresolved):
            state = "unresolved"
        except ValueError:
            state = "mismatch"
        self.checks[name] = state
        self.rows.append(["check", name, state])
        return state == "pass"

    def finish(self):
        return [*self.rows, terminal(self.checks, self.limited)]


def compare(temp, rows, run):
    c = Comparison(run)
    work, inputs = temp/"dip-sizing", temp/"dip-sizing-inputs"
    verified_probe_trace = verify_private(rows, work, inputs)
    roots = {s: work/r for s,r in SIDES.items()}
    stages = [r[1] for r in rows if r[0] == "stage"]
    for check, slot, digest in (("stock-elf", "original-elf", inspect.STOCK_ELF),
                                ("map-normalised", "normalised-map", inspect.STOCK_MAP)):
        if ["check", check, digest] in rows:
            c.rows.append(["control", slot, digest])
    if any(r[:2] == ["check", "stock-elf"] for r in rows):
        root = roots["stock"]
        def control():
            data, spans, _, _ = inspect.layout(root/ORIGINAL, root/MAP)
            size, digest = identity(root/ORIGINAL)
            inspect.control_identity(digest, data, work/"devkitARM", spans, Witness())
            return size == 84587
        if c.check("stock-layout", control):
            c.rows.extend(["span", "stock", k, n] for k,n in inspect.STOCK_SPAN.items())
    if "probe" not in stages:
        return c.finish()
    tools = {}
    def check_inputs():
        repro.source_inputs(work)
        tools.update(repro.resolve_tools(work, inputs/"r32.tar.gz", {s:root/DIP for s,root in roots.items()}))
        return True
    c.check("inputs", check_inputs)
    if ["build", "probe", "complete-link-invoked"] not in rows:
        return c.finish()

    inv = {s: repro.inventory(root) for s,root in roots.items()}
    try:
        historical = repro.reference()
    except FileNotFoundError:
        historical = None
    changed = [(s, name, inv[s].get(DIP+name)) for s in roots for name in selector.OBJECTS]
    for side, name, ident in changed:
        if historical is not None and ident == historical[side][DIP+name]:
            c.rows.append(["object-id", side, name[:-2], *ident])
    def references():
        if historical is None:
            raise Unresolved("missing reference inventory")
        return historical
    c.check("four-objects", lambda: all(t == references()[s][DIP+n] for s,n,t in changed))
    c.check("inventory", lambda: inv == references())
    logs = {s: (work/(r+".log")).read_text() for s,r in SIDES.items()}
    actual = {}
    def observed_archive(side):
        actual[side] = repro.actual_archive(roots[side], work/"devkitARM", logs[side])
        return actual[side] == repro.ARCHIVES[side]

    digest = {}
    for side, root in roots.items():
        c.check(side+"-archive", lambda: observed_archive(side))
        copy = work/(side+"-archive-reconstruction.a")
        if copy.exists():
            c.check(side+"-archive-reconstruction", lambda: identity(copy) == repro.ARCHIVES[side])
        if side in actual:
            digest[side] = selector.link_digest({**inv[side], str(stock.LIB): actual[side]})
    def recipes():
        repro.ordered_trace(roots["stock"], work/"devkitARM", logs["stock"], failed=False)
        return verified_probe_trace
    c.check("ordered-recipes", recipes)
    c.check("selector-construction", lambda: c.checks["ordered-recipes"] == "pass" and
            all(selector.construction_digest(n, inv["selector"][DIP+n][1]) == expected and
                ["private-digest", "probe", n, expected] in rows for n,expected in repro.CONSTRUCTION.items()))
    c.check("selector-link-digest-history", lambda: digest["selector"] == repro.HISTORICAL_LINK)
    if ["outcome", "region-overflow"] not in rows:
        return c.finish()
    c.check("selector-overflow", lambda: bool(repro.historical_overflow(logs["selector"], roots["selector"]/MAP)))
    if c.checks["selector-overflow"] == "pass":
        c.rows.extend([["span", "selector", "exe", 8932], ["span", "selector", "ram", 246976]])
    c.check("selector-partial-map", lambda: identity(roots["selector"]/MAP) == repro.PARTIAL_MAP and
            str(work/"devkitARM") == HISTORICAL_TOOLS)
    maps = {}
    for side, root in roots.items():
        try:
            maps[side] = LinkMap(plain_text((root/MAP).read_bytes()))
        except Unresolved:
            continue
    def archives_for(side):
        if side not in actual:
            raise Unresolved("archive identity unconfirmed at the final link")
        path, _ = tools[side]
        return {repro.LIB: roots[side]/stock.LIB, str(path): path}

    def links():
        for s in roots:
            resolve_link_loads(maps[s], roots[s]/DIP, repro.OBJECTS, archives_for(s))
            private_inputs = {r[2]: (r[3], r[4]) for r in rows if r[:2] == ["artifact", SIDES[s]]}
            require(selector.link_digest(private_inputs) == digest[s])
            if historical is not None and actual[s] == repro.ARCHIVES[s] and inv[s] == historical[s]:
                require(digest[s] == selector.link_digest({**historical[s], str(stock.LIB): repro.ARCHIVES[s]}))
                if s == "selector":
                    require(digest[s] == repro.HISTORICAL_LINK)
        return c.checks["ordered-recipes"] == "pass" and ["private-digest", "probe", "link-inputs", digest["selector"]] in rows
    c.check("ordered-link", links)
    objects, owners, keys = {}, {}, {}
    for side, root in roots.items():
        objects[side] = {n: Elf((root/DIP/n).read_bytes()) for n in repro.OBJECTS}
        owners[side] = {n: n[:-2] if n in selector.OBJECTS else "other-dip" for n in repro.OBJECTS}

    def archive_members():
        for side, root in roots.items():
            archive = Archive((root/stock.LIB).read_bytes())
            loose = {n: Elf((root/selector.direct.LIB/n).read_bytes()) for n in repro.LIB_ORDER}
            key = archive.equivalent_key(repro.LIB_ORDER, loose)
            paths = archives_for(side)
            resolve = resolve_link_loads(maps[side], root/DIP, repro.OBJECTS, paths)
            bound = bind_archive_references(maps[side], resolve, paths)
            path, expected = tools[side]
            libraries = {repro.LIB: archive}
            if stock.digest(path) == expected:
                libraries[str(path)] = Archive(path.read_bytes())
            # If the runtime changed, only a cios-lib selection independent of that input can pass.
            # Any member record naming the unavailable runtime makes this scan unresolved.
            selected = selection_evidence(bound, objects[side], libraries)
            maps[side] = bound
            objects[side].update(selected)
            owners[side].update({name: "cios-lib" if archive_member(name)[0] == repro.LIB else "libgcc"
                                 for name in selected})
            keys[side] = key
        return keys["stock"] == keys["selector"]

    def libgcc():
        for side in roots:
            path, expected = tools[side]
            if stock.digest(path) != expected:
                return False
            if side not in keys:
                raise Unresolved("incomplete archive selection evidence")
        return True

    c.check("archive-members", archive_members)
    c.check("libgcc", libgcc)
    def placement():
        if any(c.checks.get(k) == "mismatch" for k in PLACEMENT):
            return False
        if any(c.checks.get(k) != "pass" for k in PLACEMENT):
            raise Unresolved("incomplete placement prerequisites")
        return True
    if not c.check("historical-placement", placement):
        return c.finish()
    for side in roots:
        linked = Elf((roots[side]/ORIGINAL).read_bytes(), 2) if side == "stock" else None
        attribution, limited = account(side, maps[side], objects[side], owners[side], linked)
        size = {"stock": 6708, "selector": 8932}[side]
        if c.check(side+"-account", lambda: sum(r[3] for r in attribution if r[0] == "slice") == size):
            c.limited |= limited
            c.rows.extend(attribution)
    difference(c.rows, {"stock": 6708, "selector": 8932})
    return c.finish()


def collect_evidence(temp, path, steps, env, head, *, candidate=None, withhold=False):
    require(head == env["APPROVED_SHA"])
    rows = private_rows(path, steps, env)
    run = ["run", 1, repro.MEASURED, head, int(env["GITHUB_RUN_ID"]), 1]
    expected = compare(temp, rows, run)
    return publish(expected, temp/"dip-attribution-public", candidate, withhold=withhold)


def main(args, env):
    head = checkout(env)
    temp = Path(env["RUNNER_TEMP"])
    require(temp.resolve() == temp and os.geteuid() != 0)
    if args == ["build"]:
        required = {"WORK_DIR": temp/"dip-sizing", "D2X_REPO": temp/"dip-sizing-inputs/d2x",
                    "R32_ARCHIVE": temp/"dip-sizing-inputs/r32.tar.gz", "SIZING_JOURNAL_DIR": temp/"dip-sizing-evidence"}
        require(all(env.get(k) == str(v) for k,v in required.items()) and not env.get("DEVKITARM"))
        return repro.paired.main(selector, stop_at_selector_link=True)
    require(args == ["collect"])
    steps = {k: env[k.upper()] for k in ("provision", "retrieve", "measure")}
    if not collect_evidence(temp, temp/"dip-sizing-evidence/sizing.jsonl", steps, env, head):
        print("evidence-withheld")
        return 1
    with open(env["GITHUB_OUTPUT"], "a") as output:
        print("ready=true", file=output)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:], os.environ))
    except Exception:
        # No extracted string, parser exception or traceback crosses the scratch boundary.
        print("evidence-withheld")
        sys.exit(1)
