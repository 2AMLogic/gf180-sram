#!/usr/bin/env python3
"""Offline contract tests for sim/write-pulse/writemargin.py (#1006).

Values here are synthetic; none is a measurement. Pinned: gen-klt regenerates
the committed decks, requests and row copy byte for byte; the observers only
read DUT nodes; and the PASS / FAIL / OPEN rules of one write case.

Run: python3 sim/lib/test_write_margin_delivered.py   (or via `npm run test`)
"""
from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "write-pulse"))

import writemargin as wm  # noqa: E402

VDD = 3.0


def values(passing: int, vmin: float = 0.0) -> dict:
    """A case whose first `passing` floors write and the rest do not."""
    v = {"vdd_v": VDD, "vmin1d0": vmin, "farpk1d0": VDD,
         "farrise1d0": 22e-9, "farfall1d0": 25e-9}
    for j in range(len(wm.FLOORS)):
        v[f"pre1d0f{j}"] = 1.0
        v[f"end1d0f{j}"] = -1.0 if j < passing else 1.0
    return v


def grade(v: dict) -> dict:
    return wm.grade_case(v, "1d0", 21.0, 33.0)


class Generated(unittest.TestCase):
    def test_committed_inputs_are_current(self):
        with tempfile.TemporaryDirectory() as d:
            tb, req = Path(d) / "testbench", Path(d) / "requests"
            tb.mkdir()
            req.mkdir()
            for path in wm.gen_all(tb, req):
                committed = (wm.TB_DIR if path.parent == tb else wm.REQ_DIR) / path.name
                self.assertEqual(path.read_bytes(), committed.read_bytes(), path.name)

    def test_floor_trials_are_electrically_independent(self):
        """Trials may share only nodes an ideal source holds, or a supply."""
        lines = [t for t in (x.split() for x in wm.fixture(6.0, 4.0)) if t and t[0][0] in "BXR"]
        held = {t[1] for t in lines if t[0][0] == "B"} | {"0", "VDD"}
        owner: dict[str, str] = {}
        trials = set()
        for t in lines:
            m = re.fullmatch(r"(?:Rl|Rh|Xc)(\d+d[01]f\d+)", t[0])
            if not m:
                continue
            trials.add(m[1])
            for node in (t[1:3] if t[0][0] == "R" else t[1:-1]):
                if node not in held:
                    self.assertEqual(owner.setdefault(node, m[1]), m[1], node)
        self.assertEqual(len(trials), len(list(wm.cases())) * len(wm.FLOORS))

    def test_row_carries_only_its_own_far_cell(self):
        lines = wm.fixture(6.0, 4.0)
        for row in wm.wp.ROWS:
            on_far = [x.split()[0] for x in lines if f"mfar{row}" in x.split()]
            self.assertEqual(on_far, [f"Xma{row}"])

    def test_split_cell_differs_only_in_the_blb_gate(self):
        cell = "\n".join(wm.split_cell())
        self.assertIn("XMAL BL WL Q ", cell)
        self.assertIn("XMAR BLB WLB QB ", cell)

    def test_observers_drive_no_dut_node(self):
        for line in wm.fixture(6.0, 4.0):
            tokens = line.split()
            if not tokens or tokens[0].startswith(("*", ".")):
                continue
            # E and B sources may only read `xdut.` nodes; no element connects to one
            terminals = tokens[1:3] if tokens[0][0] in "EBVR" else tokens[1:-1]
            self.assertFalse([t for t in terminals if t.startswith("xdut.")], line)


class CaseRules(unittest.TestCase):
    def test_pass_headroom_is_last_floor_minus_low_line(self):
        got = grade(values(5, vmin=0.01))
        self.assertEqual(got["status"], wm.PASS)
        self.assertAlmostEqual(got["headroom"], wm.FLOORS[4] * VDD - 0.01)

    def test_actual_waveform_not_writing_is_fail(self):
        self.assertEqual(grade(values(0))["status"], wm.FAIL)

    def test_only_the_actual_waveform_writing_is_open(self):
        self.assertEqual(grade(values(1, vmin=0.001))["status"], wm.OPEN)

    def test_non_monotonic_ladder_is_open(self):
        v = values(3)
        v["end1d0f6"] = -1.0
        self.assertEqual(grade(v)["status"], wm.OPEN)

    def test_unsettled_or_unpreset_cell_is_open(self):
        for name, value in (("end1d0f2", 0.1), ("pre1d0f2", -1.0), ("end1d0f2", None)):
            with self.subTest(name=name, value=value):
                self.assertEqual(grade(values(5) | {name: value})["status"], wm.OPEN)

    def test_pulse_outside_the_cycle_or_line_never_low_is_open(self):
        self.assertEqual(grade(values(5) | {"farfall1d0": 34e-9})["status"], wm.OPEN)
        self.assertEqual(grade(values(5, vmin=2.0))["status"], wm.OPEN)

    def test_uncollected_rows_are_open(self):
        result = wm.fold([])
        self.assertEqual(len(result), 54)
        self.assertEqual(wm.counts(result), {wm.PASS: 0, wm.FAIL: 0, wm.OPEN: 54})


if __name__ == "__main__":
    unittest.main()
