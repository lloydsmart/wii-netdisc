"""Synthetic Thumb object and GNU listing for the qualified async_status check."""

import unittest

from scripts.ehci_poll_check import check
from test_attribution_dip import binary


ROWS = """
b5f0 push {{r4, r5, r6, r7, lr}}
4b0a ldr r3, [pc, #40]
4c0a ldr r4, [pc, #40]
681b ldr r3, [r3, #0]
2510 movs r5, #16
689f ldr r7, [r3, #8]
4b09 ldr r3, [pc, #36]
681e ldr r6, [r3, #0]
687a ldr r2, [r7, #4]
4215 tst r5, r2
d106 bne.n {fail:x}
4002 ands r2, r0
428a cmp r2, r1
d005 beq.n {success:x}
681a ldr r2, [r3, #0]
1b92 subs r2, r2, r6
42a2 cmp r2, r4
d9f5 bls.n {sample:x}
2000 movs r0, #0
e000 b.n {done:x}
2001 movs r0, #1
bdf0 pop {{r4, r5, r6, r7, pc}}
00000000 .word 0x00000000
00009c3f .word 0x00009c3f
0d800010 .word 0x0d800010
""".strip()


def fixture(rows=ROWS, base=0, pointer_offset=0):
    lines = ["Disassembly of section .text.async_status:", f"{base:08x} <async_status>:"]
    payload = bytearray()
    for line in rows.format(
        fail=base + 0x24, success=base + 0x28, sample=base + 0x10, done=base + 0x2A
    ).splitlines():
        word, assembly = line.split(" ", 1)
        offset = len(payload)
        lines.append(f"{base + offset:4x}: {word}  {assembly}")
        if offset == 0x2C:
            lines.append(f"      {base + offset:x}: R_ARM_ABS32 .data")
        payload.extend(bytes.fromhex(word))
    sections = [(".text.async_status", payload, 6, 4, 0), (".data", bytes(8), 3, 4, 0)]
    symbols = [
        ("", 0, 0, 3, 2),
        ("async_status", 1, len(payload), 0x12, 1),
        ("ehci", pointer_offset, 4, 0x11, 2),
    ]
    return "\n".join(lines), binary(sections, symbols, [(1, [(0x2C, 1, 2)])])


class EHCIPollTests(unittest.TestCase):
    def test_relocated_listing(self):
        for base in (0, 0x1234):
            with self.subTest(base=base):
                check(*fixture(base=base))

    def test_timer_only_backedge_and_status_width(self):
        for old, new in (
            ("d9f5 bls.n {sample:x}", "d9fb bls.n 1c"),  # retry begins at HW_TIMER
            ("687a ldr r2, [r7, #4]", "793a ldrb r2, [r7, #4]"),
            ("687a ldr r2, [r7, #4]", "88ba ldrh r2, [r7, #4]"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, "32-bit USBSTS"):
                check(*fixture(ROWS.replace(old, new)))

    def test_status_data_flow_and_exit_edges(self):
        for old, new in (
            ("4215 tst r5, r2", "4235 tst r5, r6"),  # stale input to fatal test
            ("4002 ands r2, r0", "4030 ands r0, r6"),  # masked compare consumes raw USBSTS
            ("d106 bne.n {fail:x}", "d108 bne.n {success:x}"),
            ("d9f5 bls.n {sample:x}", "ddf5 ble.n {sample:x}"),  # signed bound
            ("00009c3f .word 0x00009c3f", "00009c40 .word 0x00009c40"),  # allows tick 40000
            ("0d800010 .word 0x0d800010", "0d800014 .word 0x0d800014"),
        ):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, "register flow"):
                check(*fixture(ROWS.replace(old, new)))

    def test_object_identity_and_relocated_symbol(self):
        listing, _ = fixture()
        _, wrong_instruction = fixture(ROWS.replace("4215 tst", "4235 tst"))
        with self.assertRaisesRegex(ValueError, "bytes differ"):
            check(listing, wrong_instruction)
        with self.assertRaisesRegex(ValueError, "resolve to ehci"):
            check(*fixture(pointer_offset=4))

    def test_mnemonics_cannot_conceal_other_machine_code(self):
        for old, new in (("687a ldr", "793a ldr"), ("d9f5 bls", "d9fb bls")):
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, "register flow"):
                check(*fixture(ROWS.replace(old, new)))
        with self.assertRaisesRegex(ValueError, "inconsistent literal"):
            check(*fixture(ROWS.replace("00009c3f .word", "00009c40 .word")))
        with self.assertRaisesRegex(ValueError, "literal displacement"):
            check(*fixture(ROWS.replace("4c0a ldr r4, [pc, #40]", "4c0a ldr r4, [pc, #44]")))
