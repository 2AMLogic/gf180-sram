#!/usr/bin/env python3
"""Offline contract tests for sim/write-pulse/writepulse.py (#1006).

Reports here are synthetic; no fixture value is a measurement. Pinned: the two
clocks offered per corner come from the Liberty views and the layout-load sweep
record; gen-klt regenerates the committed decks and requests byte for byte; and
the grader's PASS / FAIL / OPEN rules.

Run: python3 sim/lib/test_write_pulse.py   (or via `npm run test`)
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "write-pulse"))

import writepulse as wp  # noqa: E402


def corner(high=6, low=4, drv_ns=3.0, label="tt/3.300V/-40C"):
    """A synthetic report row with complete pulses and matching Q samples."""
    process, supply, temp = label.split("/")
    vdd = float(supply.removesuffix("V"))
    values = {}
    for i, op in enumerate(wp.OPS):
        if op[6] is not None:
            for b in range(32):
                values[f"q{b}_op{i}"] = vdd if op[6] >> b & 1 else 0.0
    for i, _ in wp.WRITES:
        start = wp.FIRST_EDGE + i * (high + low)
        for kind, width in (("drv", drv_ns), ("wl", 3.0)):
            for level, offset in ((10, -0.2), (50, 0.0), (90, 0.2)):
                values[f"rise_{kind}{level}_op{i}"] = (start + 1 + offset) / 1e9
                values[f"fall_{kind}{level}_op{i}"] = (start + 1 + width - offset) / 1e9
    return {
        "corner_id": label,
        "process": process,
        "temperature_c": int(temp.removesuffix("C")),
        "status": "pass",
        "supply_v": {"vvdd": vdd},
        "measurements": [{"name": name, "value": v} for name, v in values.items()],
    }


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

    def simulate(self, waves):
        """Run the generated probes and measurement cards in ngspice on ideal
        node waveforms (row -> PWL, VDD = 1 V) and grade the result at 6/4 ns.
        Returns (crossing times, missing card names, grade)."""
        lines = ["Ideal write-pulse waveforms", "Vdd vdd 0 1"]
        for row, wave in waves.items():
            for kind, node in wp.nodes(row).items():
                lines.append(f"V{kind}{row} {node} 0 PWL({wave})")
        lines.extend(wp.tail())
        lines.append(".tran 0.02n 65n")
        cards = wp.pulse_measures(6, 4)
        lines.extend(m["spice"] for m in cards)
        lines.append(".end")
        with tempfile.TemporaryDirectory() as d:
            deck = Path(d) / "test.cir"
            deck.write_text("\n".join(lines) + "\n")
            run = subprocess.run(["ngspice", "-b", str(deck)], cwd=d, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        times = dict(re.findall(r"^((?:rise|fall)_\w+)\s+=\s+([0-9.eE+-]+)", run.stdout, re.MULTILINE))
        report = corner()
        report["measurements"] = [m for m in report["measurements"] if m["name"].startswith("q")]
        report["measurements"].extend({"name": name, "value": t} for name, t in times.items())
        return times, {m["name"] for m in cards} - times.keys(), wp.grade(report, 6, 4)

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice is unavailable")
    def test_later_read_cannot_supply_a_write_crossing(self):
        # The 15–25 ns write to row 41 peaks at 80%. Its subsequent read and
        # masked write reach full swing.
        _, missing, result = self.simulate({
            41: "0 0 16n 0 17n 0.8 20n 0.8 21n 0 36n 0 37n 1 40n 1 41n 0 56n 0 57n 1 60n 1 61n 0",
            15: "0 0 26n 0 27n 1 30n 1 31n 0",
        })
        self.assertEqual(missing, {f"{edge}_{kind}90_op1" for kind in ("drv", "wl")
                                   for edge in ("rise", "fall")})
        self.assertEqual(result["status"], wp.OPEN)
        self.assertGreater(result["drv50"], wp.PW_MIN)
        self.assertIsNone(result["drv90"])
        self.assertIsNone(result["wl90"])

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice is unavailable")
    def test_near_floor_pulse_is_timed_on_the_analog_waveform(self):
        # Op 1's 50% width is 1.994 ns; a 0/1 comparator read it as 2.014 ns.
        _, missing, result = self.simulate({
            41: "0 0 16n 0 16.1n 1 17.994n 1 18.094n 0 56n 0 57n 1 60n 1 61n 0",
            15: "0 0 26n 0 27n 1 30n 1 31n 0",
        })
        self.assertEqual(missing, set())
        self.assertAlmostEqual(result["drv50"], 1.994, places=3)
        self.assertAlmostEqual(result["wl50"], 1.994, places=3)
        self.assertEqual(result["status"], wp.OPEN)

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice is unavailable")
    def test_levels_from_two_pulses_are_not_combined(self):
        # Within op 1: a long pulse to 80%, then a short full-swing one.
        times, missing, result = self.simulate({
            41: "0 0 16n 0 16.1n 0.8 19n 0.8 19.1n 0 20n 0 20.1n 1 20.7n 1 20.8n 0 "
                "56n 0 57n 1 60n 1 61n 0",
            15: "0 0 26n 0 27n 1 30n 1 31n 0",
        })
        self.assertEqual(missing, set())
        self.assertGreater(float(times["rise_drv90_op1"]), float(times["fall_drv50_op1"]))
        self.assertEqual(result["status"], wp.OPEN)
        for key in ("drv10", "drv50", "drv90", "wl10", "wl50", "wl90"):
            self.assertIsNone(result[key], key)


class Grade(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(wp.grade(corner(), 6, 4)["status"], wp.PASS)

    def test_short_driver_pulse_is_open(self):
        self.assertEqual(wp.grade(corner(drv_ns=1.9), 6, 4)["status"], wp.OPEN)

    def test_minimum_driver_pulse_passes(self):
        self.assertEqual(wp.grade(corner(drv_ns=2.0), 6, 4)["status"], wp.PASS)

    def test_invalid_crossings_are_open(self):
        # Op 1 writes row 41 at 15–25 ns. Op 3 reads the same row at 35–45 ns.
        for rise, fall in ((36.09e-9, 38.51e-9), (16e-9, 38.51e-9), (16e-9, 25e-9),
                           (14e-9, 18e-9), (18e-9, 16e-9), (18e-9, 18e-9),
                           (None, 18e-9), (16e-9, None)):
            for probe in ("drv10", "drv50", "drv90", "wl10", "wl50", "wl90"):
                with self.subTest(rise=rise, fall=fall, probe=probe):
                    row = corner()
                    samples = {m["name"]: m for m in row["measurements"]}
                    samples[f"rise_{probe}_op1"]["value"] = rise
                    samples[f"fall_{probe}_op1"]["value"] = fall
                    result = wp.grade(row, 6, 4)
                    self.assertEqual(result["status"], wp.OPEN)
                    self.assertIsNone(result[probe])

    def test_word_mismatch_fails_on_a_completed_solve(self):
        row = corner()
        next(m for m in row["measurements"] if m["name"] == "q0_op3")["value"] = 0.0
        self.assertEqual(wp.grade(row, 6, 4)["status"], wp.FAIL)
        row["status"] = "inconclusive"
        self.assertEqual(wp.grade(row, 6, 4)["status"], wp.OPEN)

    def test_external_netlist_without_a_variant_is_refused(self):
        report = {"netlist": {"path": None, "scope": "external"}, "corners": []}
        with self.assertRaisesRegex(ValueError, "not a write-pulse variant"):
            wp.fold([report])

    def test_inconclusive_corner_in_full_cli_report_set(self):
        with tempfile.TemporaryDirectory() as d:
            reports = []
            for tag, ((high, low), labels) in wp.variants().items():
                corners = []
                for label in labels:
                    row = corner(high, low, label=label)
                    if label == "ss/2.970V/125C" and (high, low) == (10, 6):
                        row["status"] = "inconclusive"
                    corners.append(row)
                path = Path(d) / f"{tag}.json"
                path.write_text(json.dumps({
                    "netlist": {"path": f"tb_wrpulse_{tag}.klt.spice"}, "corners": corners,
                }))
                reports.append(path)
            run = subprocess.run([sys.executable, wp.__file__, "check-klt", *reports],
                                 capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertRegex(run.stdout, r"ss/2\.970V/125C liberty clk=10/6 OPEN .*klt_status=inconclusive")
        self.assertEqual(run.stdout.splitlines()[-1], "RESULT: PASS=53 FAIL=0 OPEN=1 MISSING=0")


if __name__ == "__main__":
    unittest.main()
