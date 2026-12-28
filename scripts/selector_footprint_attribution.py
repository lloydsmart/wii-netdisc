"""Owner-gated ADR 0010 build entry and restricted, read-only evidence collector."""

from contextlib import contextmanager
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
from .attribution_archive import (Archive, LinkInputs, archive_member, bind_archive_references,
                                  contributing_members, selection_evidence, verify_archive_references)
from .attribution_elf import Elf, ElfSections, EvidenceError, Unresolved, require
from .attribution_map import LinkMap, account, account_cells, validate_contributions
from .attribution_publication import PLACEMENT, coverage_limited, publish, terminal
from .attribution_reproduction import SIDES, Witness, identity
from .dip_footprint import plain_text

stock = repro.stock
DIP = selector.direct.DIP
WORKFLOW = "selector-footprint-attribution.yml"
HISTORICAL_TOOLS = "/home/runner/work/_temp/dip-sizing/devkitARM"
MAP = stock.DIP.with_suffix(".map")
ORIGINAL = stock.DIP.with_suffix(".elf.orig")


# Reserved process exit statuses for the workflow's fixed-line failure handler.
JOURNAL, STOCK_REPLAY, SELECTOR_REPLAY, COMPARISON, PUBLICATION = range(20, 25)


class CollectionFailure(ValueError):
    def __init__(self, status):
        super().__init__("collection stopped")
        self.status = status


@contextmanager
def operation(status):
    try:
        yield
    except CollectionFailure:
        raise
    except (KeyError, tarfile.TarError, *stock.ERRORS) as exc:
        raise CollectionFailure(status) from exc


def checkout(env):
    git = ["git", "-C", str(stock.ROOT)]
    head = subprocess.check_output(git+["rev-parse", "HEAD"], text=True).strip()
    selector.adapter.require_dispatch(env, head, WORKFLOW)
    require(subprocess.run(git+["symbolic-ref", "-q", "HEAD"], stdout=subprocess.DEVNULL).returncode == 1)
    return head


def read_journal(path):
    require(path.resolve() == path and path.is_file() and path.stat().st_size <= 16*1024**2)
    rows = [json.loads(line) for line in plain_text(path.read_bytes()).splitlines()]
    require(all(type(r) is list and r for r in rows))
    return rows


def private_rows(path, steps, env):
    rows = read_journal(path)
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


def listing_tool(toolchain, name):
    distribution = toolchain.parent.parent/"dip-sizing-inputs/r32.tar.gz"
    require(stock.digest(distribution) == stock.R32_HASH)
    tool = toolchain/("bin/arm-eabi-" + name)
    with tarfile.open(distribution, "r:gz") as archive:
        members = {m.name.removeprefix("./"): m for m in archive.getmembers()}
        require(repro.distribution_digest(archive, members, toolchain, tool) == stock.digest(tool))
    return tool


def private_listing(root, toolchain, label, args, elf, sink):
    require(root.name == "control" and label == "symbols" and args == ["nm", "-nS"])
    path = root.parent/"control-symbols.txt"
    _, digest = identity(path)
    recorded = path.read_bytes()
    try:
        nm = listing_tool(toolchain, "nm")
        fresh = subprocess.check_output([nm, "-nS", elf], stderr=subprocess.PIPE)
    except (OSError, subprocess.CalledProcessError):
        # Replay the producer's remaining writes against its digest-bound bytes.
        # The independent symbol checkpoint was unavailable at this boundary.
        sink.listing_verified = False
    else:
        require(fresh == recorded)
    sink.write("private-digest", "control", "symbols", digest)
    return recorded.decode("ascii")


class EndOfPrefix(Exception):
    """The last observed write was verified. The next operation was never witnessed."""


class JournalReplay:
    policy = selector

    def __init__(self, observed, complete):
        self.observed = observed
        self.complete = complete
        self.position = 0
        self.listing_verified = True

    def write(self, *fields):
        require(self.position < len(self.observed) and list(fields) == self.observed[self.position])
        self.position += 1
        if not self.complete and self.position == len(self.observed):
            raise EndOfPrefix

    def finish(self):
        require(self.position == len(self.observed))


def replay_stock_build(rows, work):
    marker = ["stage", "control"]
    if marker not in rows:
        return
    events = rows[rows.index(marker)+1:]
    stop = next((i for i,r in enumerate(events) if r[0] == "stage"), len(events))
    inspecting = events[stop:stop+1] == [["stage", "inspect"]]
    outer = ["diagnostic", "validation", "inspect", 0, "error", "validation-failed"]
    observed = split_failure(events[:stop], outer, "invalid-evidence")
    if not observed and not inspecting:
        return
    replay = JournalReplay(observed, inspecting)
    root, log = work/"control", work/"control.log"
    try:
        repro.paired.build_records("control", root, log, replay)
        trace = log.read_text(errors="replace")
        if any(r[:2] == ["build", "control"] for r in observed) or inspecting:
            require(not re.search(r"^make(?:\[\d+\])?: \*\*\*", trace, re.M))
            require(all((root/n).is_file() for n in selector.ARTIFACTS))
            replay.write("build", "control", "recipes-completed")
            replay.write("build", "control", "original-linked")
        else:
            repro.paired.finish(work, replay, repro.paired.build_outcome(trace))
    except EndOfPrefix:
        pass
    replay.finish()


def replay_stock_inspection(rows, work):
    marker = ["stage", "inspect"]
    if marker not in rows:
        return True
    events = rows[rows.index(marker)+1:]
    end = next((i for i,r in enumerate(events) if r[0] == "stage"), len(events))
    batch = events[:end]
    digest_record = ["private-digest", "control", "inspection"]
    mismatch = any(r[:3] == digest_record for r in batch)
    error = ["diagnostic", "validation", "inspect", 0, "error", "validation-failed"]
    if mismatch:
        stop = next(i for i,r in enumerate(batch) if r[:3] == digest_record)
        tail = batch[stop+1:]
        if tail:
            require(tail[0] == error)
            split_failure(tail, error, "control-mismatch")
        observed = batch[:stop]
    else:
        observed = split_failure(batch, error, "invalid-evidence")
    complete = ["stage", "patch"] in events or mismatch
    if not observed and not complete:
        return True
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
    return replay.listing_verified


def replay_partial_objects(root, replay):
    size = None
    for name in selector.OBJECTS:
        path = root/DIP/name
        if not path.is_file():
            continue
        if replay.observed[replay.position][:3] == ["private-digest", "probe", "inspection"]:
            return False
        if size is None:
            size = listing_tool(root.parent/"devkitARM", "size")
        # The measured producer consumes the SysV-format BFD listing. Its
        # section view is distinct from the ELF section-header table.
        report = subprocess.check_output([size, "-A", path], text=True, stderr=subprocess.PIPE)
        for section, count in re.findall(r"^([.\w]+)\s+(\d+)\s+\d+\s*$", report, re.M):
            family = next((n for n in selector.direct.SECTIONS | {".comment", ".ARM.attributes"}
                           if section == n or section.startswith(n+".")), "other")
            replay.write("object", name, family, int(count))
    return True


def replay_probe(rows, work):
    marker = ["stage", "probe"]
    if marker not in rows:
        return
    events = rows[rows.index(marker)+1:]
    validation_error = ["diagnostic", "validation", "inspect", 0, "error", "validation-failed"]
    inspection = ["private-digest", "probe", "inspection"]
    if validation_error in events:
        stop = events.index(validation_error)
        if not stop or events[stop-1][:3] != inspection:
            # main() caught an exceptional stop outside the local inspection handler.
            # It can only append its failure footer to the genuine prefix.
            events = split_failure(events, validation_error, "invalid-evidence")
    if not events:
        return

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
            # Bind any affirmed relative construction operands to this extraction.
            if any(r[:3] == ["private-digest", "probe", selector.OBJECTS[0]] for r in events):
                repro.recipe_frames(root, trace.splitlines())
            verified = repro.paired.complete_link(root, toolchain, tuple(repro.OBJECTS), trace, replay, failed)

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


def split_failure(events, diagnostic, outcome):
    """The outer producer handler may append only this footer to a genuine prefix."""
    if diagnostic not in events:
        return events
    stop = events.index(diagnostic)
    tail = events[stop+1:]
    require(len(tail) <= 2 and (not tail or tail[0][:3] == ["private-digest", "prepare", "environment"]))
    require(len(tail) < 2 or tail[1] == ["outcome", outcome])
    return events[:stop]


def verify_setup(rows, *, local=False):
    sequence = [["stage", "inputs"], ["pin", "integration.patch"], ["stage", "prepare"],
                ["revision", "d2x"], ["check", "source-tar"], ["check", "r32"],
                *[["tool", name] for name in ("gcc", "ld", "make", "python")]]
    if not local:
        sequence = [["stage", "approval"], ["revision", "checkout"],
                    *[["runner", field] for field in ("image", "version", "run", "attempt", "uid")], *sequence]
    for stage in ("inputs", "prepare"):
        diagnostic = ["diagnostic", "validation", stage, 0, "error", "validation-failed"]
        if diagnostic in rows:
            rows = split_failure(rows, diagnostic, "input-error")
            require([r[1] for r in rows if r[0] == "stage"][-1] == stage)
    require([r[:2] for r in rows] == sequence[:len(rows)])


def replay_patch(rows, work):
    if not rows:
        return
    require(rows[0] == ["stage", "patch"])
    advanced = ["stage", "probe"] in rows
    events = rows[1:rows.index(["stage", "probe"])] if advanced else rows[1:]
    outer = ["diagnostic", "validation", "inspect", 0, "error", "validation-failed"]
    events = split_failure(events, outer, "invalid-evidence")
    pins = ["stock/"+DIP+n for n in selector.PREIMAGES] + list(selector.PINS) + [DIP+n for n in selector.PATCHED]
    end = next((i for i,r in enumerate(events) if r[0] != "pin"), len(events))
    require([r[1] for r in events[:end]] == pins[:end])
    if advanced:
        require(end == len(events) == len(pins))
    elif end < len(events):
        replay = JournalReplay(events[end:], False)
        try:
            repro.paired.build_records("probe", work/"probe", work/"probe.log", replay)
            replay.write("diagnostic", "validation", "integration.patch", 0, "error", "validation-failed")
            repro.paired.finish(work, replay, "patch-error")
        except EndOfPrefix:
            pass
        replay.finish()


def verify_record_files(rows, work, inputs):
    """Check each affirmative private checkpoint, including prefixes which stop mid-inspection."""
    parents = set()
    for tag, *v in rows:
        if tag == "artifact":
            run, name, _, _ = v
            path = work/run/name
            repro.regular_file(path, parents)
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
                path = work/paths[name]
                require(path.resolve() == path)
                if name in ("environment", "inspection"):
                    require(stock.digest(path) == digest)
            else:
                require(name in (*selector.OBJECTS, "link-inputs"))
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

def verify_private(rows, work, inputs, *, local=False):
    rows = [r for r in rows if r[0] != "workflow"]
    control = rows.index(["stage", "control"]) if ["stage", "control"] in rows else len(rows)
    patch = rows.index(["stage", "patch"]) if ["stage", "patch"] in rows else len(rows)
    with operation(JOURNAL):
        verify_setup(rows[:control], local=local)
        verify_record_files(rows[:control], work, inputs)
    with operation(STOCK_REPLAY):
        verify_record_files(rows[control:patch], work, inputs)
        replay_stock_build(rows, work)
        nm_verified = replay_stock_inspection(rows, work)
    with operation(SELECTOR_REPLAY):
        verify_record_files(rows[patch:], work, inputs)
        replay_patch(rows[patch:], work)
        replay_probe(rows, work)
    return nm_verified


def check_state(operation, *args):
    try:
        return "pass" if operation(*args) else "mismatch"
    except (FileNotFoundError, Unresolved):
        return "unresolved"
    except (EvidenceError, inspect.ControlMismatch):
        return "mismatch"


def all_pass(states):
    """Combine independently evaluated requirements of the same affirmative check."""
    if "mismatch" in states:
        return False
    if "unresolved" in states:
        raise Unresolved("incomplete comparison evidence")
    return True


def both_sides(operation):
    return all_pass([check_state(operation, side) for side in SIDES])


class Comparison:
    def __init__(self, run):
        self.rows = [run]
        self.checks = {}
        self.limited = False

    def record(self, name, state):
        require(name not in self.checks)
        self.checks[name] = state
        self.rows.append(["check", name, state])
        return state == "pass"

    def check(self, name, operation):
        return self.record(name, check_state(operation))

    def finish(self):
        return [*self.rows, terminal(self.checks, self.limited or coverage_limited(self.rows))]


def compare(temp, rows, run, *, local=False):
    work, inputs = temp/"dip-sizing", temp/"dip-sizing-inputs"
    nm_verified = verify_private(rows, work, inputs, local=local)
    with operation(COMPARISON):
        return reproduce(work, inputs, rows, run, nm_verified)


def read_placement_inputs(root, inputs):
    try:
        link_map = LinkMap(plain_text((root/MAP).read_bytes()))
        bound = bind_archive_references(link_map, inputs.input_name, inputs.archives)
        bound.check_unique_placements()
        tables = {}
        dip = {}
        for name in repro.OBJECTS:
            if name in inputs.identified:
                try:
                    tables[name] = ElfSections((root/DIP/name).read_bytes())
                    dip[name] = Elf(tables[name])
                except (FileNotFoundError, Unresolved):
                    continue
    except EvidenceError as exc:
        raise CollectionFailure(COMPARISON) from exc

    return bound, tables, dip


def reproduce(work, inputs, rows, run, nm_verified):
    c = Comparison(run)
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
    if not nm_verified or "probe" not in stages:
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
    def recipes(side):
        failed = side == "selector" and not (roots[side]/ORIGINAL).is_file()
        repro.ordered_trace(roots[side], work/"devkitARM", logs[side], failed)
        return True

    recipes_pass = c.check("ordered-recipes", lambda: both_sides(recipes))
    if recipes_pass:
        c.check("selector-construction", lambda: all(selector.construction_digest(n, inv["selector"][DIP+n][1]) == expected and
                ["private-digest", "probe", n, expected] in rows for n,expected in repro.CONSTRUCTION.items()))
    if "selector" in digest:
        c.check("selector-link-digest-history", lambda: digest["selector"] == repro.HISTORICAL_LINK)
    else:
        c.record("selector-link-digest-history", "unresolved")
    if ["outcome", "region-overflow"] not in rows:
        return c.finish()
    c.check("selector-overflow", lambda: bool(repro.historical_overflow(logs["selector"], roots["selector"]/MAP)))
    if c.checks["selector-overflow"] == "pass":
        c.rows.extend([["span", "selector", "exe", 8932], ["span", "selector", "ram", 246976]])
    c.check("selector-partial-map", lambda: identity(roots["selector"]/MAP) == repro.PARTIAL_MAP and
            str(work/"devkitARM") == HISTORICAL_TOOLS)
    link_inputs, load_states, runtime_states = {}, {}, {}
    for side, root in roots.items():
        paths = {repro.LIB: root/stock.LIB}
        runtime_states[side] = "unresolved"
        if side in tools:
            runtime, expected = tools[side]
            paths[str(runtime)] = runtime
            runtime_states[side] = check_state(lambda: stock.digest(runtime) == expected)
        try:
            spellings = repro.load_spellings(root/MAP)
        except FileNotFoundError:
            spellings = []
        link_inputs[side] = LinkInputs(root/DIP, repro.OBJECTS, paths, spellings, runtime_known=side in tools)
        load_states[side] = check_state(link_inputs[side].verify_order)

    def input_digest(side):
        if side not in digest:
            raise Unresolved("unconfirmed link archive")
        private_inputs = {r[2]: (r[3], r[4]) for r in rows if r[:2] == ["artifact", SIDES[side]]}
        require(selector.link_digest(private_inputs) == digest[side])
        if historical is not None and actual[side] == repro.ARCHIVES[side] and inv[side] == historical[side]:
            require(digest[side] == selector.link_digest({**historical[side], str(stock.LIB): repro.ARCHIVES[side]}))
            if side == "selector":
                require(digest[side] == repro.HISTORICAL_LINK)
        return side == "stock" or ["private-digest", "probe", "link-inputs", digest[side]] in rows

    if recipes_pass:
        order_and_digests = [*load_states.values(), *(check_state(input_digest, s) for s in roots)]
        c.check("ordered-link", lambda: all_pass(order_and_digests))
    maps, objects, owners, keys = {}, {}, {}, {}

    def archive_side(side):
        root = roots[side]
        inputs_for_side = link_inputs[side]
        bound, dip_tables, dip = read_placement_inputs(root, inputs_for_side)

        libraries = {}
        members = {}

        def inspect_library(name, path):
            archive = Archive(path.read_bytes())
            libraries[name] = archive
            consistent, identified = contributing_members(bound, name, archive)
            members.update(identified)
            return consistent

        states = [load_states[side]]
        if side in actual and repro.LIB in inputs_for_side.loaded:
            states.append(check_state(inspect_library, repro.LIB, root/stock.LIB))
        if runtime_states[side] == "pass":
            runtime, _ = tools[side]
            if str(runtime) in inputs_for_side.loaded:
                states.append(check_state(inspect_library, str(runtime), runtime))
        try:
            _, consistent = validate_contributions(bound, dip_tables | members, members)
            if not consistent:
                states.append("mismatch")
        except EvidenceError as exc:
            raise CollectionFailure(COMPARISON) from exc

        def container():
            if repro.LIB not in libraries:
                raise Unresolved("unconfirmed archive container")
            loose = {n: Elf((root/selector.direct.LIB/n).read_bytes()) for n in repro.LIB_ORDER}
            keys[side] = libraries[repro.LIB].equivalent_key(repro.LIB_ORDER, loose)
            return True

        states.append(check_state(container))
        reference_state = check_state(verify_archive_references, bound, inputs_for_side.input_name,
                                      inputs_for_side.archives)
        states.append(reference_state)

        def select():
            if (reference_state != "pass" or load_states[side] != "pass"
                    or len(dip) != len(repro.OBJECTS) or repro.LIB not in libraries):
                raise Unresolved("incomplete link inputs for selection")
            selected = selection_evidence(bound, dip, libraries)
            maps[side] = bound
            objects[side] = dip | selected
            owners[side] = {n: n[:-2] if n in selector.OBJECTS else "other-dip" for n in dip}
            owners[side].update({n: "cios-lib" if archive_member(n)[0] == repro.LIB else "libgcc" for n in selected})
            return True

        states.append(check_state(select))
        return all_pass(states)

    archive_states = [check_state(archive_side, s) for s in roots]
    container_match = "unresolved"
    if keys.keys() == roots.keys():
        container_match = "pass" if keys["stock"] == keys["selector"] else "mismatch"
    c.check("archive-members", lambda: all_pass([*archive_states, container_match]))
    selections_verified = "pass" if all(s == "pass" for s in archive_states) else "unresolved"
    c.check("libgcc", lambda: all_pass([*runtime_states.values(), selections_verified]))

    def placement():
        if any(c.checks.get(k) == "mismatch" for k in PLACEMENT):
            return False
        if any(c.checks.get(k) != "pass" for k in PLACEMENT):
            raise Unresolved("incomplete placement prerequisites")
        return True
    if not c.check("historical-placement", placement):
        return c.finish()
    for side in roots:
        try:
            linked = Elf((roots[side]/ORIGINAL).read_bytes(), 2) if side == "stock" else None
            attribution, limited = account(side, maps[side], objects[side], owners[side], linked)
        except Unresolved:
            c.record(side+"-account", "unresolved")
            continue
        span = next(r[3] for r in c.rows if r[:3] == ["span", side, "exe"])
        account_cells(attribution, side, span)
        c.record(side+"-account", "pass")
        c.limited |= limited
        c.rows.extend(attribution)
    return c.finish()


def collect_evidence(temp, path, steps, env, head, *, candidate=None, withhold=False):
    require(head == env["APPROVED_SHA"])
    with operation(JOURNAL):
        rows = private_rows(path, steps, env)
    run = ["run", 1, repro.MEASURED, head, int(env["GITHUB_RUN_ID"]), 1]
    expected = compare(temp, rows, run)
    with operation(PUBLICATION):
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
    try:
        return approved_collection(temp, env, head)
    except CollectionFailure as exc:
        if type(exc.status) is int and exc.status in (JOURNAL, STOCK_REPLAY, SELECTOR_REPLAY, COMPARISON, PUBLICATION):
            return exc.status
        return 1


def approved_collection(temp, env, head):
    with operation(JOURNAL):
        steps = {k: env[k.upper()] for k in ("provision", "retrieve", "measure")}
    if not collect_evidence(temp, temp/"dip-sizing-evidence/sizing.jsonl", steps, env, head):
        raise CollectionFailure(PUBLICATION)
    with operation(PUBLICATION):
        try:
            with open(env["GITHUB_OUTPUT"], "a") as output:
                print("ready=true", file=output)
        except Exception:
            (temp/"dip-attribution-public/attribution.jsonl").unlink()
            raise
    return 0


def entry(args, env):
    try:
        return main(args, env)
    except Exception:
        # No extracted string, parser exception or traceback crosses the scratch boundary.
        pass
    print("evidence-withheld")
    return 1


if __name__ == "__main__":
    sys.exit(entry(sys.argv[1:], os.environ))
