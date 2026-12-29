#!/usr/bin/env python3
"""Offline contract tests for sim/write-pulse/writepulse.py (#1006).

Reports here are synthetic; no fixture value is a measurement. Pinned: the two
clocks offered per corner come from the Liberty views and the layout-load sweep
record; gen-klt regenerates the committed decks and requests byte for byte; and
the grader's PASS / FAIL / OPEN rules.

Run: python3 sim/lib/test_write_pulse.py   (or via `npm run test`)
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "write-pulse"))

import writepulse as wp  # noqa: E402


def corner(drv_ns=3.0, skip=None):
    """A report row whose every sampled word matches."""
    meas = []
    for i, op in enumerate(wp.OPS):
        if op[6] is not None:
            meas += [
                {"name": f"q{b}_op{i}", "value": 3.3 if op[6] >> b & 1 else 0.0} for b in range(32)
            ]
    for name in wp.width_names():
        meas.append({"name": name, "value": (drv_ns if name.startswith("wdrv50") else 3.0) * 1e-9})
    for i, _ in wp.WRITES:
        meas += [{"name": f"t{k}_op{i}", "value": 1.5e-9} for k in ("drv", "wl")]
    return {"corner_id": "c", "status": "pass", "supply_v": {"vvdd": 3.3}, "measurements": [m for m in meas if m["name"] != skip]}


class Clocks(unittest.TestCase):
    def test_two_clocks_at_every_corner(self):
        offered = wp.offered()
        self.assertEqual(len(offered), 27)
        for label, clocks in offered.items():
            self.assertEqual([s for s, _ in clocks], ["liberty", "high"], label)
            self.assertEqual(clocks[1][1][1], 10.0)
        self.assertEqual(offered["ss/2.970V/125C"], [("liberty", (10.0, 6.0)), ("high", (8.0, 10.0))])

    def test_variants_cover_each_offered_clock_once(self):
        self.assertEqual(sum(len(c) for _, c in wp.variants().values()), 54)

    def test_write_cycles_and_rows(self):
        self.assertEqual(wp.WRITES, [(1, 41), (2, 15), (5, 41)])
        self.assertEqual(wp.nodes(41), {"drv": "xdut.xxrow.ph5", "wl": "xdut.wl41"})
        netlist = (LIB.parents[1] / "design/netlist/row_path.spice").read_text()
        for card in ("XXrow41 ph5 pl1 wl41 ", "XXrow15 ph1 pl7 wl15 "):
            self.assertIn(card, netlist)


class Generated(unittest.TestCase):
    def test_committed_decks_and_requests_regenerate(self):
        with tempfile.TemporaryDirectory() as d:
            for path in wp.gen_all(Path(d) / "testbench", Path(d) / "requests"):
                committed = wp.HERE / path.relative_to(d)
                self.assertEqual(path.read_bytes(), committed.read_bytes(), committed)


class Grade(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(wp.grade(corner(), 6, 4)["status"], wp.PASS)

    def test_short_driver_pulse_is_open(self):
        self.assertEqual(wp.grade(corner(drv_ns=1.9), 6, 4)["status"], wp.OPEN)

    def test_missing_width_is_open(self):
        self.assertEqual(wp.grade(corner(skip="wwl50_op2"), 6, 4)["status"], wp.OPEN)


if __name__ == "__main__":
    unittest.main()
