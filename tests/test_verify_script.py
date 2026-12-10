"""Runs the committed reproducible verification script end to end."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "verify_shift.py"


class TestVerifyShiftScript(TestCase):
    def test_reproducible_walkthrough_passes(self):
        with TemporaryDirectory(prefix="crossload-verify-") as workdir:
            proc = subprocess.run(
                [sys.executable, str(SCRIPT), "--workdir", workdir],
                cwd=ROOT,
                text=True,
                capture_output=True,
                timeout=300,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"verification script failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            self.assertIn("ALL SHIFT VERIFICATION STAGES PASSED", proc.stdout)
            for marker in (
                "vault is confirmed disturbed",
                "shed is within the limit",
                "stable fallback plan 3",
                "vault is insufficient evidence inside the b3 window",
            ):
                self.assertIn(marker, proc.stdout)
