#!/usr/bin/env python3
"""Tests for views/check_liberty_sta.py that need neither OpenROAD nor the PDK.

The transcript is OpenSTA's own text, cut to a macro with two data bits. Where
OpenROAD is installed, OpenStaTest in test_gen_liberty.py runs the real one.

Run: python3 scripts/ci/test_check_liberty_sta.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "views"), str(Path(__file__).resolve().parent)]
import check_liberty_sta as sta  # noqa: E402
from fixture_dir import exec_capable_dir  # noqa: E402

PORTS = (("CEN", None), ("CLK", None), ("D", 1), ("Q", 0))
ENTRY = {"liberty_corner": "slow", "file": "liberty/a view$x.lib", "tables": [
    {"pin": pin, "timing_type": kind, "when": when, "table": table, "values": values}
    for pin, kind, when, table, values in (
        ("Q", "rising_edge", "!CEN & GWEN", "cell_rise", ["6.039", "6.885"]),
        ("Q", "rising_edge", "!CEN & GWEN", "cell_fall", ["5.980", "6.729"]),
        ("Q", "rising_edge", "!CEN & GWEN", "rise_transition", ["0.567", "2.366"]),
        ("Q", "rising_edge", "!CEN & GWEN", "fall_transition", ["0.484", "1.923"]),
        ("CLK", "min_pulse_width", None, "rise_constraint", ["10.00"]),
        ("CLK", "min_pulse_width", None, "fall_constraint", ["6.00"]),
        ("CEN", "setup_rising", "GWEN", "fall_constraint", ["0.00"]),
        ("D", "hold_rising", "!CEN & !GWEN", "rise_constraint", ["0.80"]),
        ("D", "hold_rising", "!CEN & !GWEN", "fall_constraint", ["0.70"]),
    )
]}
LOAD = """\
LOAD 0.020
CLK -> Q[0] Reg Clk to Q
  Condition: !CEN*GWEN
  ^ -> ^ 6.0390:6.0390
  ^ -> v 5.9800:5.9800
CLK -> CLK width
  ^ -> v 10.0000:10.0000
  v -> ^ 6.0000:6.0000
CLK -> CEN setup
  Condition: GWEN
  ^ -> v 0.0000:0.0000
CLK -> D[0] hold
  Condition: !CEN*!GWEN
  ^ -> ^ 0.8000:0.8000
  ^ -> v 0.7000:0.7000
CLK -> D[1] hold
  Condition: !CEN*!GWEN
  ^ -> ^ 0.8000:0.8000
  ^ -> v 0.7000:0.7000
Q[0] -> Q[0] wire
  ^ -> ^ 0.0000:0.0000
  v -> v 0.0000:0.0000
Q[0] ^ 0.5670:0.5670 v 0.4840:0.4840
"""
GOOD = "[INFO ODB-0227] LEF file\n" + LOAD + LOAD.replace("0.020", "0.100").replace("6.0390", "6.8850").replace(
    "5.9800", "6.7290").replace("0.5670", "2.3660").replace("0.4840", "1.9230") + "DONE\n"
Q_ARC = "CLK -> Q[0] Reg Clk to Q !CEN*GWEN"


class RequiredTables(unittest.TestCase):
    def test_committed_views_have_these_and_the_two_of_arc_d_zero(self):
        when = "!CEN & !GWEN"
        self.assertEqual(sta.D_ZERO, {("D", "setup_rising", when, "fall_constraint"), ("D", "hold_rising", when, "rise_constraint")})
        report = json.loads((sta.ROOT / "views/reports/sram_256x32.liberty-coverage.json").read_text())
        for entry in report["shipped"]:
            with self.subTest(corner=entry["liberty_corner"]):
                self.assertEqual({sta.table_key(t) for t in entry["tables"]} - sta.D_ZERO, sta.REQUIRED_TABLES)


class CheckLibertySta(unittest.TestCase):
    def setUp(self):
        for name, value in (("SIGNAL_PORTS", PORTS), ("REQUIRED_TABLES", {sta.table_key(t) for t in ENTRY["tables"]})):
            patch = mock.patch.object(sta, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_bench_connects_every_port(self):
        self.assertEqual(sta.bench(), (
            "module tb (input CEN, input CLK, input [1:0] D, output [0:0] Q);\n"
            "  sram_256x32 u0 (.CEN(CEN), .CLK(CLK), .D(D), .Q(Q));\nendmodule\n"))

    def test_each_difference_is_reported(self):
        self.assertEqual(sta.problems(GOOD, 0, ENTRY), [])
        for old, new, expected in (
            ("6.8850:6.8850", "6.8860:6.8860", [f"{Q_ARC} ^ -> ^ at 0.100 pF: OpenSTA has 6.8860, the report 6.8850"]),
            ("6.0390:6.0390", "6.0380:6.0390", [f"{Q_ARC} ^ -> ^ at 0.020 pF: OpenSTA has 6.0380:6.0390, the report 6.0390"]),
            ("  v -> ^ 6.0000:6.0000\n", "  v -> ^ 6.0000:6.0000\n" * 2, [
                f"CLK -> CLK width v -> ^ at {load} pF: OpenSTA has 6.0000, 6.0000, the report 6.0000" for load in sta.LOADS]),
            ("v 0.4840:0.4840", "v 0.4850:0.4850", ["CLK -> Q[0] slew v at 0.020 pF: OpenSTA has 0.4850, the report 0.4840"]),
            (": GWEN\n", ": !GWEN\n", [
                f"CLK -> CEN setup {when} ^ -> v at {load} pF: OpenSTA has {has}, the report {report}"
                for load in sta.LOADS for when, has, report in (("!GWEN", "0.0000", "no arc"), ("GWEN", "no arc", "0.0000"))]),
            ("CLK -> D[1]", "CEN -> D[1]", [
                f"{pin} -> D[1] hold !CEN*!GWEN ^ -> {edge} at {load} pF: OpenSTA has {has}, the report {report}"
                for load in sta.LOADS for pin in ("CEN", "CLK") for edge, value in (("^", "0.8000"), ("v", "0.7000"))
                for has, report in [(value, "no arc") if pin == "CEN" else ("no arc", value)]]),
            ("  v -> ^ 6.0000:6.0000\n", "", [
                f"CLK -> CLK width v -> ^ at {load} pF: OpenSTA has no arc, the report 6.0000" for load in sta.LOADS]),
            ("CLK -> CLK width\n", "CEN -> Q[0] tristate enable\n  ^ -> Z1 1.0000:1.0000\nCLK -> CLK width\n", [
                f"CEN -> Q[0] tristate enable ^ -> Z1 at {load} pF: OpenSTA has 1.0000, the report no arc" for load in sta.LOADS]),
            ("  ^ -> v 0.0000:0.0000\n", "  ^ -> v 0.0000:0.0000 disabled\n", [
                *["OpenSTA listed a line this check cannot read: ^ -> v 0.0000:0.0000 disabled"] * 2,
                *[f"CLK -> CEN setup GWEN ^ -> v at {load} pF: OpenSTA has no arc, the report 0.0000" for load in sta.LOADS]]),
            ("  Condition: GWEN\n", "  Condition: GWEN\n  Mode: test 1\n", ["OpenSTA listed a line this check cannot read: Mode: test 1"] * 2),
            ("[INFO ", "[WARNING ", ["[WARNING ODB-0227] LEF file"]),
            ("[INFO ", "[ERROR ", ["[ERROR ODB-0227] LEF file"]),
            ("DONE\n", "", ["OpenROAD did not finish the script (exit status 0)"]),
        ):
            with self.subTest(new=new, old=old):
                self.assertEqual(sta.problems(GOOD.replace(old, new), 0, ENTRY), expected)
        self.assertEqual(sta.problems(GOOD, 3, ENTRY), ["OpenROAD did not finish the script (exit status 3)"])

    def test_a_value_is_compared_to_four_digits(self):
        entry = {"tables": [{**ENTRY["tables"][6], "values": ["0.00049"]}]}
        self.assertEqual(set(sta.expected(entry).values()), {"0.0005"})

    def test_a_table_missing_from_both_the_view_and_the_report_fails(self):
        entry = {**ENTRY, "tables": [t for t in ENTRY["tables"] if t["pin"] != "CEN"]}
        cut = GOOD.replace("CLK -> CEN setup\n  Condition: GWEN\n  ^ -> v 0.0000:0.0000\n", "")
        self.assertEqual(sta.problems(cut, 0, entry), ["the report has no CEN setup_rising GWEN fall_constraint"])

    def test_a_table_the_macro_does_not_have_fails_though_opensta_lists_it(self):
        """The view and the report agree on it. Only the two of arc_d_zero may be there beside the required ones."""
        keys = {sta.table_key(t) for t in ENTRY["tables"]}
        cen, d_zero = ("CEN", "setup_rising", "GWEN", "fall_constraint"), ("D", "hold_rising", "!CEN & !GWEN", "rise_constraint")
        for table, expected in ((d_zero, []), (cen, ["the report has a table the macro does not: CEN setup_rising GWEN fall_constraint"])):
            with self.subTest(table=table), mock.patch.object(sta, "REQUIRED_TABLES", keys - {table}):
                self.assertEqual(sta.problems(GOOD, 0, ENTRY), expected)

    def test_every_view_is_read_from_the_given_directory(self):
        """A stand-in prints the view it is given, so each view is a transcript."""
        work = exec_capable_dir("test_check_liberty_sta", "liberty-sta-test.", "views/check_liberty_sta.py")
        self.addCleanup(shutil.rmtree, work, True)
        (work / "openroad").write_text(f"#!{sys.executable}\n" + (
            "import os, sys\nassert os.path.isfile(sys.argv[-1]) and os.path.isfile(os.environ['OPENROAD_BENCH'])\n"
            "assert os.environ['OPENROAD_MACRO_LEF'] == os.path.join(os.getcwd(), 'views/sram_256x32.lef')\n"
            "print(open(os.environ['OPENROAD_LIBERTY']).read())\n"))
        (work / "openroad").chmod(0o755)
        # Checked before anything runs: a ":" in the directory splits it into several PATH entries.
        self.assertEqual(shutil.which("openroad", path=str(work)), str(work / "openroad"),
                         "a PATH lookup of openroad does not reach its stand-in")
        (work / "a view$x.lib").write_text(GOOD)
        (work / "other.lib").write_text(GOOD.replace("DONE", ""))
        (work / "renamed.lib").write_text(GOOD.replace("CLK -> ", "CEN -> "))
        for files, status, last in (
            (["a view$x.lib"], 0, "PASS: 0 of 1 views failed; compared 22 values with OpenSTA"),
            (["other.lib", "a view$x.lib"], 1, "FAIL: 1 of 2 views failed; compared 44 values with OpenSTA"),
            (["missing.lib"], 1, "FAIL: 1 of 1 views failed; compared 22 values with OpenSTA"),
            (["renamed.lib"], 1, "FAIL: 1 of 1 views failed; compared 22 values with OpenSTA"),
        ):
            (work / "coverage.json").write_text(json.dumps({"shipped": [{**ENTRY, "file": f"liberty/{f}"} for f in files]}))
            said = io.StringIO()
            with (
                self.subTest(files=files),
                mock.patch.dict(os.environ, PATH=str(work)),  # no other openroad can be found
                mock.patch.object(sta, "tech_lef", lambda: Path("tech.lef")),
                contextlib.chdir(work),  # the session still runs in the repository, which holds the macro LEF
                contextlib.redirect_stdout(said),
            ):
                self.assertEqual(sta.main(["--lib-dir", str(work), "--coverage", str(work / "coverage.json")]), status)
                self.assertEqual(said.getvalue().splitlines()[-1], last)
        # Its 18 arcs are each missing under one name and extra under the other. The first 20 are printed.
        self.assertEqual(said.getvalue().splitlines()[21:], ["  and 16 more", last])

    def test_what_openroad_said_is_printed_in_full_ahead_of_the_first_20_differences(self):
        warned = "".join(f"[WARNING ORD-2001] pin D[{n}]\n" for n in range(30)) + GOOD.replace("CLK -> ", "CEN -> ")
        found = sta.problems(warned, 0, ENTRY)
        self.assertEqual((found[:30], len(found), found[-1]), ([f"[WARNING ORD-2001] pin D[{n}]" for n in range(30)], 51, "and 16 more"))


if __name__ == "__main__":
    unittest.main()
