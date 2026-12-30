#!/usr/bin/env python3
"""Check the positional macro connections in the pin-capacitance decks."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sim" / "pin-cap"))

import pincap  # noqa: E402
from design import check_macro_pins  # noqa: E402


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

    def corner(self):
        """One corner: every window of A[0], the reference and CLK moves 33 fC
        in its edge's direction (10 fF at 3.3 V)."""
        samples = {}
        for pins, windows in (([self.PIN, "ref"], pincap.DATA_WINDOWS), (["CLK"], pincap.CLK_WINDOWS)):
            for pin in pins:
                for start, end, direction in sorted(windows.values()):
                    level = samples.setdefault(pincap.meas_name(pin, start), 0.0)
                    samples[pincap.meas_name(pin, end)] = level + 0.033 * direction
        return {
            "process": "tt",
            "temperature_c": 25,
            "supply_v": {"vvdd": 3.3},
            "measurements": [{"name": n, "value": v} for n, v in samples.items()],
        }

    def grade(self, corner):
        return pincap.grade_corner(corner, [self.PIN])

    def assert_fails(self, corner, message):
        with self.assertRaises(ValueError) as caught:
            self.grade(corner)
        self.assertIn(message, str(caught.exception))

    def test_rising_and_falling_windows(self):
        got = self.grade(self.corner())
        self.assertEqual(len(got), 2 * len(pincap.DATA_WINDOWS) + len(pincap.CLK_WINDOWS))
        for key, value in got.items():
            with self.subTest(key=key):
                self.assertAlmostEqual(value, 10.0)

    def test_both_endpoints_unavailable_reports_the_start(self):
        corner = self.corner()
        ends = {pincap.meas_name(self.PIN, t) for t in pincap.DATA_WINDOWS["lo_r"][:2]}
        corner["measurements"] = [m for m in corner["measurements"] if m["name"] not in ends]
        self.assert_fails(corner, f"{pincap.meas_name(self.PIN, 2)} has no value")

    def test_duplicate_sample_is_unavailable(self):
        corner = self.corner()
        name = pincap.meas_name(self.PIN, 8)
        corner["measurements"].append({"name": name, "value": 0.033})
        self.assert_fails(corner, f"{name} has no value")

    def test_wrong_sign_charge(self):
        corner = self.corner()
        name = pincap.meas_name(self.PIN, 8)
        for m in corner["measurements"]:
            if m["name"] == name:
                m["value"] = -m["value"]
        self.assert_fails(corner, f"{self.PIN} lo_r: charge")


if __name__ == "__main__":
    unittest.main()
