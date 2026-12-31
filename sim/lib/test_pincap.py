#!/usr/bin/env python3
"""Check the macro connections and report grading for the pin-capacitance bench."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim" / "pin-cap"))

import pincap  # noqa: E402
from corner_matrix import corner_ids  # noqa: E402
from design import check_macro_pins  # noqa: E402
from klt_bench import matrix_keys  # noqa: E402


def measured_corner(data_pins, process="tt", vdd=3.3, temp=25, pin_ff=10.0):
    """Integrator samples for a known load on each pin and the 10 fF reference."""
    samples = {}
    for pins, windows, load_ff in (
        (data_pins, pincap.DATA_WINDOWS, pin_ff),
        (["ref"], pincap.DATA_WINDOWS, 10.0),
        (["CLK"], pincap.CLK_WINDOWS, pin_ff),
    ):
        for pin in pins:
            for start, end, direction in sorted(windows.values()):
                level = samples.setdefault(pincap.meas_name(pin, start), 0.0)
                samples[pincap.meas_name(pin, end)] = level + direction * load_ff * vdd / 1000
    return {
        "process": process,
        "temperature_c": temp,
        "supply_v": {"vvdd": vdd},
        "measurements": [{"name": n, "value": v} for n, v in samples.items()],
    }


class PinCapInstanceTest(unittest.TestCase):
    def test_each_variant_follows_the_shared_port_order(self):
        # Move even the supply pins so a hard-coded suffix would be visible.
        pins = list(reversed(check_macro_pins.expected()))
        with patch.object(check_macro_pins, "expected", return_value=pins):
            for variant in ("main", "empty", "solo"):
                with self.subTest(variant=variant):
                    cards = [
                        line.split() for line in pincap.body(variant).splitlines()
                        if line.startswith("XDUT ")
                    ]
                    self.assertEqual(cards, [["XDUT", *pins, "sram_256x32"]])


class PinCapGradeCornerTest(unittest.TestCase):
    PIN = "A[0]"

    def grade(self, corner):
        return pincap.grade_corner(corner, [self.PIN])

    def assert_fails(self, corner, message):
        with self.assertRaises(ValueError) as caught:
            self.grade(corner)
        self.assertIn(message, str(caught.exception))

    def test_rising_and_falling_windows(self):
        got = self.grade(measured_corner([self.PIN]))
        self.assertEqual(len(got), 2 * len(pincap.DATA_WINDOWS) + len(pincap.CLK_WINDOWS))
        for key, value in got.items():
            with self.subTest(key=key):
                self.assertAlmostEqual(value, 10.0)

    def test_both_endpoints_unavailable_reports_the_start(self):
        corner = measured_corner([self.PIN])
        ends = {pincap.meas_name(self.PIN, t) for t in pincap.DATA_WINDOWS["lo_r"][:2]}
        corner["measurements"] = [m for m in corner["measurements"] if m["name"] not in ends]
        self.assert_fails(corner, f"{pincap.meas_name(self.PIN, 2)} has no value")

    def test_duplicate_sample_is_unavailable(self):
        corner = measured_corner([self.PIN])
        name = pincap.meas_name(self.PIN, 8)
        corner["measurements"].append({"name": name, "value": 0.033})
        self.assert_fails(corner, f"{name} has no value")

    def test_wrong_sign_charge(self):
        corner = measured_corner([self.PIN])
        name = pincap.meas_name(self.PIN, 8)
        for m in corner["measurements"]:
            if m["name"] == name:
                m["value"] = -m["value"]
        self.assert_fails(corner, f"{self.PIN} lo_r: charge")


class PinCapGradeMatrixTest(unittest.TestCase):
    def setUp(self):
        self.rows = [
            measured_corner(pincap.DATA_PINS, *key, pin_ff=pin_ff)
            for pin_ff, key in enumerate(matrix_keys(), start=1)
        ]

    def test_shuffled_rows_keep_their_corner_ids_and_ratified_order(self):
        graded = pincap.grade_matrix({"corners": self.rows[::-1]})
        ids = corner_ids()
        self.assertEqual(list(graded), ids)
        for expected_ff, cid in enumerate(ids, start=1):
            with self.subTest(cid=cid):
                self.assertAlmostEqual(graded[cid]["A[0]", "lo_r"], expected_ff)

    def test_complete_matrix_with_duplicate_is_refused(self):
        with self.assertRaisesRegex(ValueError, "the report's corners are not the ratified matrix, each once"):
            pincap.grade_matrix({"corners": [*self.rows, self.rows[0]]})


if __name__ == "__main__":
    unittest.main()
