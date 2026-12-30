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


if __name__ == "__main__":
    unittest.main()
