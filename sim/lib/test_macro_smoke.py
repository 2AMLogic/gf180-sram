"""Replay the macro smoke grader on the recorded sweep and edited copies."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1] / "macro-smoke"
REPORT = BENCH / "corners/20261018-082302-37ba562/klt-sim-report.json"


def check_report(report, *options):
    return subprocess.run(
        [sys.executable, BENCH / "smoke.py", "check-klt", *options, report],
        check=False,
        capture_output=True,
        text=True,
    )


class SmokeCoverageTest(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(REPORT.read_text())["corners"]

    def check_rows(self, rows, *options):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            report.write_text(json.dumps({"corners": rows}))
            return check_report(report, *options)

    def test_recorded_full_sweep(self):
        result = check_report(REPORT, "--full-sweep")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RESULT: smoke = PASS over 27 corners", result.stdout)

    def test_single_debug_corner(self):
        result = self.check_rows(self.rows[:1])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RESULT: smoke = PASS over 1 corner", result.stdout)

    def test_empty_report_is_open_in_both_modes(self):
        for options in [(), ("--full-sweep",)]:
            with self.subTest(options=options):
                result = self.check_rows([], *options)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("RESULT: smoke = OPEN", result.stdout)

    def test_missing_corner(self):
        result = self.check_rows(self.rows[1:], "--full-sweep")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{self.rows[0]['corner_id']} OPEN (missing", result.stdout)

    def test_duplicate_uses_measured_axes_even_with_a_unique_label(self):
        duplicate = dict(self.rows[1], corner_id="renamed copy")
        for replace in [True, False]:
            with self.subTest(replace=replace):
                rows = self.rows[1:] if replace else self.rows
                result = self.check_rows([*rows, duplicate], "--full-sweep")
                self.assertEqual(result.returncode, 2)
                self.assertIn(
                    f"{self.rows[1]['corner_id']} OPEN (duplicate", result.stdout
                )
                if replace:
                    self.assertIn(
                        f"{self.rows[0]['corner_id']} OPEN (missing", result.stdout
                    )

    def test_extra_off_grid_row_with_a_ratified_label(self):
        extra = dict(self.rows[0], temperature_c=42)
        result = self.check_rows([*self.rows, extra], "--full-sweep")
        self.assertEqual(result.returncode, 2)
        self.assertIn("ff/2.970V/42C OPEN (off-grid", result.stdout)

    def test_wrong_word_fails_in_both_modes(self):
        # Bit 0 of the first read (0xDEADBEEF) should be high.
        bit = next(m for m in self.rows[0]["measurements"] if m["name"] == "q0_op3")
        bit["value"] = 0
        for options in [(), ("--full-sweep",)]:
            with self.subTest(options=options):
                result = self.check_rows(self.rows, *options)
                self.assertEqual(result.returncode, 1)
                self.assertIn("RESULT: smoke = FAIL", result.stdout)


if __name__ == "__main__":
    unittest.main()
