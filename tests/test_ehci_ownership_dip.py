"""Ordinary native ownership regressions using synthetic shared pages and IOS calls."""

from pathlib import Path
import subprocess
import tempfile
import unittest


class EHCIOwnershipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        fixture = root / "tests/native_ehci/ownership"
        production = root / "research/experimental_ehci"
        scratch = tempfile.TemporaryDirectory()
        cls.addClassCleanup(scratch.cleanup)
        cls.binary = Path(scratch.name) / "ownership"
        subprocess.run(
            [
                "cc",
                "-std=gnu11",
                "-O2",
                "-DND_EHCI_FIXTURE",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-I",
                str(fixture),
                "-I",
                str(production),
                str(fixture / "ownership.c"),
                str(production / "nd_arena.c"),
                str(production / "nbd.c"),
                "-o",
                str(cls.binary),
            ],
            check=True,
            timeout=20,
        )

    def test_ambiguous_replies_aliases_and_cache_handoff(self):
        subprocess.run([self.binary, "ownership"], check=True, timeout=5)

    def test_usb_quarantine_retains_dma_loan_and_settles_independent_read(self):
        subprocess.run([self.binary, "usb-fault"], check=True, timeout=5)

    def test_packed_snapshot_shared_input_and_disjoint_output_loans(self):
        subprocess.run([self.binary, "vectors"], check=True, timeout=5)

    def test_deadline_quantization_and_delayed_arms(self):
        subprocess.run([self.binary, "timers"], check=True, timeout=5)

    def test_worker_wakes_idle_dispatch_and_preserves_completion_on_notification_errors(self):
        subprocess.run([self.binary, "notifications"], check=True, timeout=5)
