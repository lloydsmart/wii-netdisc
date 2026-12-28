"""Check the Thumb polling loop produced by the qualified B-004 compilation recipe.

Run the qualified arm-eabi-objdump -dr on tinyehci.o and save its listing, then run
python3 -B -m scripts.ehci_poll_check LISTING tinyehci.o from the repository root.
A different instruction sequence needs a fresh data-flow review.
"""

import argparse
from pathlib import Path
import re

from .attribution_elf import Elf
from .experimental_dip_flow import COND, LITERAL, TARGET, disassembly, literal_value


# Reviewed Thumb-1 data flow under the qualified recipe. Match the encoding
# alongside each decoded operation so edited text cannot disguise another
# instruction. Branch destinations are instruction indices.
REVIEWED = [
    (0xB5F0, "push", "{r4, r5, r6, r7, lr}"),
    (0x4B0A, "literal", ("r3", "&ehci")),
    (0x4C0A, "literal", ("r4", 39999)),
    (0x681B, "ldr", "r3, [r3, #0]"),  # hcd = ehci
    (0x2510, "movs", "r5, #16"),  # STS_FATAL
    (0x689F, "ldr", "r7, [r3, #8]"),  # hcd->regs
    (0x4B09, "literal", ("r3", 0x0D800010)),  # HW_TIMER
    (0x681E, "ldr", "r6, [r3, #0]"),  # initial tick
    (0x687A, "ldr", "r2, [r7, #4]"),  # 8: fresh USBSTS word
    (0x4215, "tst", "r5, r2"),
    (0xD106, "bne", 18),
    (0x4002, "ands", "r2, r0"),  # same word & mask
    (0x428A, "cmp", "r2, r1"),  # wanted
    (0xD005, "beq", 20),
    (0x681A, "ldr", "r2, [r3, #0]"),  # next tick
    (0x1B92, "subs", "r2, r2, r6"),
    (0x42A2, "cmp", "r2, r4"),
    (0xD9F5, "bls", 8),  # elapsed <= 39999 restarts with the USBSTS load
    (0x2000, "movs", "r0, #0"),  # 18: fatal or timeout
    (0xE000, "b", 21),
    (0x2001, "movs", "r0, #1"),  # 20: matched
    (0xBDF0, "pop", "{r4, r5, r6, r7, pc}"),
]


def poll_section(text):
    sections = re.split(r"^Disassembly of section ([^:\n]+):\s*$", text, flags=re.M)
    matches = [
        body for name, body in zip(sections[1::2], sections[2::2]) if name == ".text.async_status"
    ]
    if len(matches) != 1:
        raise ValueError("expected exactly one .text.async_status section")
    # GNU objdump -dr interleaves relocation rows with instructions. Keep the
    # relocation at the literal slot so a zero placeholder cannot stand in for &ehci.
    relocs = {}
    raw = {}
    lines = []
    for line in matches[0].splitlines():
        relocation = re.fullmatch(r"\s*([\da-f]+):\s+(R_ARM_\w+)\s+(\S+)\s*", line)
        if relocation:
            pc, kind, name = int(relocation[1], 16), relocation[2], relocation[3]
            if pc in relocs:
                raise ValueError("ambiguous literal relocation")
            relocs[pc] = (kind, name)
        else:
            lines.append(line)
            row = re.fullmatch(r"\s*([\da-f]+):\s+([\da-f]{4}|[\da-f]{8})\s+.+", line)
            if row:
                raw[int(row[1], 16)] = bytes.fromhex(row[2])
    listing = disassembly("\n".join(lines))
    if set(listing.labels) != {"async_status"}:
        raise ValueError("expected a single async_status function")
    return listing, relocs, raw


def verify_object(data, listing, relocs, raw):
    elf = Elf(data)
    functions = [s for s in elf.symbols if s.name == "async_status" and s.function_state == "t"]
    pointers = [s for s in elf.symbols if s.name == "ehci" and s.kind == 1 and s.size == 4]
    if len(functions) != 1 or len(pointers) != 1:
        raise ValueError("missing Thumb function or controller pointer")
    section, pointer = functions[0].section, pointers[0]
    if (
        section >= len(elf.sections)
        or pointer.section >= len(elf.sections)
        or elf.sections[section].name != ".text.async_status"
        or elf.sections[pointer.section].name != ".data"
    ):
        raise ValueError("unexpected function or controller pointer section")
    base = listing.labels["async_status"]
    payload = elf.payload(section)
    cursor = 0
    for pc, word in sorted(raw.items()):
        if pc - base != cursor or payload[cursor : cursor + len(word)] != word:
            raise ValueError("object and disassembly bytes differ")
        cursor += len(word)
    if cursor != len(payload) or functions[0].address != 0:
        raise ValueError("incomplete poll section")
    records = elf.relocations[section]
    if len(records) != 1:
        raise ValueError("expected one controller pointer relocation")
    record = records[0]
    target = elf.symbols[record.symbol]
    if (
        record.kind != 2  # R_ARM_ABS32 to .data + 0 (ehci)
        or record.addend is not None
        or target.kind != 3
        or target.section != pointer.section
        or target.value != 0
        or pointer.value != 0
        or relocs != {record.site + base: ("R_ARM_ABS32", ".data")}
    ):
        raise ValueError("literal does not resolve to ehci")


def normalized(listing, relocs, raw):
    """Resolve Thumb branch targets to instruction indices and PC loads to literal identities."""
    code = listing.code
    pcs = sorted(pc for pc, ins in code.items() if not ins.op.startswith("."))
    if not pcs or pcs[0] != listing.labels["async_status"]:
        raise ValueError("missing function entry")
    for index, pc in enumerate(pcs):
        ins = code[pc]
        if ins.mode != "thumb" or ins.width != 2 or pc != pcs[0] + index * 2:
            raise ValueError("unexpected Thumb instruction extent")
        word = int.from_bytes(raw[pc], "big")
        op, args = ins.op.removesuffix(".n"), ins.args
        if re.fullmatch(rf"b(?:{COND})?", op):
            target = TARGET.fullmatch(args)
            if not target or int(target[1], 16) not in pcs:
                raise ValueError("branch outside async_status")
            args = pcs.index(int(target[1], 16))
        elif op == "ldr" and (load := LITERAL.fullmatch(args)):
            distance = int(load[2] or "0", 0)
            if distance != 4 * (word & 0xFF):
                raise ValueError("literal displacement disagrees with Thumb encoding")
            slot = ((pc + 4) & ~3) + distance
            value = literal_value(code, pc, ins, load)
            if value is None or raw.get(slot) != value.to_bytes(4, "big"):
                raise ValueError("missing or inconsistent literal word")
            relocation = relocs.pop(slot, None)
            if relocation:
                if relocation != ("R_ARM_ABS32", ".data") or value:
                    raise ValueError("unexpected controller pointer relocation")
                value = "&ehci"
            op, args = "literal", (load[1], value)
        yield word, op, args
    if relocs:
        raise ValueError("unexpected remaining relocation")


def check(text, data):
    listing, relocs, raw = poll_section(text)
    verify_object(data, listing, relocs, raw)
    code = list(normalized(listing, relocs, raw))
    back = [
        (i, target)
        for i, (_, _, target) in enumerate(code)
        if isinstance(target, int) and target <= i
    ]
    if len(back) != 1:
        raise ValueError("expected one polling back-edge")
    end, start = back[0]
    if not any(
        op == "ldr" and re.fullmatch(r"r\d+, \[r\d+, #4\]", args)
        for _, op, args in code[start : end + 1]
    ):
        raise ValueError("polling back-edge skips the 32-bit USBSTS read")
    if code != REVIEWED:
        raise ValueError("unrecognised async_status register flow or branch destinations")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("listing", type=Path, help="relocatable tinyehci.o disassembly (-dr)")
    parser.add_argument("object", type=Path, help="matching relocatable tinyehci.o")
    args = parser.parse_args()
    try:
        check(args.listing.read_text(), args.object.read_bytes())
    except (OSError, ValueError) as error:
        parser.exit(1, f"async_status: {error}\n")
    print("async_status: each retry reads a USBSTS word and tests its fatal bit and masked state")


if __name__ == "__main__":
    main()
