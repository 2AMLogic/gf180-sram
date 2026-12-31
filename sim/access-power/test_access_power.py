#!/usr/bin/env python3
"""Offline tests for the access-energy grader in access_power.py (issue #329).

Builds synthetic `klt-sim-report.json`-shaped dicts -- no PDK, no ngspice, no
batch fleet -- so they run in CI. Pins down the fail-closed contract the
measured record depends on: 27/27 well-formed corners grade `PASS` and exit
`0`; a corner missing from the report, a duplicated corner, a `null`
measurement, a repeated measurement name, a read cycle that
returned the wrong word, or a corner outside the ratified matrix is reported
`OPEN` (exit `2`) and never silently dropped; a non-physical charge is `FAIL`
(exit `1`). A row at a fractional temperature is outside the matrix (#841): it
does not fill the corner beside it, and is named by its own temperature. Also pins the `E = Q x VDD` arithmetic and the sign convention,
since those are what the committed record's numbers mean.

Run: python3 sim/access-power/test_access_power.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import access_power as ap  # noqa: E402  (path-injected import)

# The probe-measured tt/3.300V/25C charges (local single corner, 2026-11-14):
# raw `.meas ... INTEG i(vvdd)` is negative while VVDD supplies the circuit.
RAW_Q_WRITE = -8.54123e-11
RAW_Q_READ = -8.25659e-11

EXPECTED_WORD = 0xDEADBEEF

INCLUDE_CARD = re.compile(r"^\.include\s+'([^']+)'", re.MULTILINE)


def corner(process, vdd, temp, q_write=RAW_Q_WRITE, q_read=RAW_Q_READ, word=EXPECTED_WORD):
    """One well-formed report corner: both charge integrals plus 32 Q probes."""
    meas = [
        {"name": "q_write", "value": q_write, "unit": "C", "status": "pass"},
        {"name": "q_read", "value": q_read, "unit": "C", "status": "pass"},
    ]
    for b in range(32):
        v = vdd if word is not None and (word >> b) & 1 else 0.0
        meas.append({"name": f"q{b}_rd", "value": v, "unit": "V", "status": "pass"})
    return {
        "corner_id": ap.report_label(process, vdd, temp),
        "process": process,
        "supply_v": {"vvdd": vdd},
        "temperature_c": temp,
        "status": "pass",
        "measurements": meas,
    }


def full_report():
    """A 27/27 report over the ratified matrix, every corner well-formed."""
    return {"status": "pass", "corners": [corner(p, v, t) for p, v, t in ap.matrix_keys()]}


def grade(report):
    """check_klt(report) -> (exit_code, [RESULT: lines])."""
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "klt-sim-report.json"
        path.write_text(json.dumps(report))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = ap.check_klt(str(path))
    return code, [ln for ln in buf.getvalue().splitlines() if ln.startswith("RESULT:")]


def line_for(lines, label):
    """The one RESULT: line naming `label`."""
    hits = [ln for ln in lines if f" {label} " in ln]
    assert len(hits) == 1, f"expected exactly one line for {label}, got {hits}"
    return hits[0]


def include_targets(deck_text):
    """`.include` targets of a committed deck that must exist relative to the
    deck's own directory. A `@@REPO_ROOT@@` placeholder is not among them: the
    launcher substitutes the checkout path before the deck reaches ngspice, so
    there is no on-disk path to check for it here."""
    return [t for t in INCLUDE_CARD.findall(deck_text) if "@@REPO_ROOT@@" not in t]


class TestAllPass(unittest.TestCase):
    def test_27_well_formed_corners_pass(self):
        code, lines = grade(full_report())
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 28)  # 27 corners + the rollup
        self.assertEqual(sum(" PASS " in ln for ln in lines[:27]), 27)
        self.assertIn("access_power = PASS over 27 corners (0 open, 0 fail)", lines[-1])

    def test_energy_is_charge_times_that_corners_supply(self):
        _, lines = grade(full_report())
        # 85.41 pC x 3.30 V = 281.9 pJ; 85.41 pC x 2.97 V = 253.7 pJ.
        self.assertIn("e_write=281.9 pJ (q=85.41 pC)", line_for(lines, "tt/3.300V/25C"))
        self.assertIn("e_write=253.7 pJ (q=85.41 pC)", line_for(lines, "tt/2.970V/25C"))
        self.assertIn("vdd=3.63 V", line_for(lines, "ss/3.630V/125C"))

    def test_read_energy_reported_separately_from_write(self):
        _, lines = grade(full_report())
        self.assertIn("e_read=272.5 pJ (q=82.57 pC)", line_for(lines, "tt/3.300V/25C"))


class TestFailsClosed(unittest.TestCase):
    def test_missing_corner_is_open_not_dropped(self):
        rep = full_report()
        dropped = rep["corners"].pop(13)
        self.assertEqual(dropped["corner_id"], "tt/3.300V/25C")
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        self.assertEqual(len(lines), 28)  # the absent corner still gets a line
        self.assertIn("RESULT: tt/3.300V/25C OPEN (corner absent from report)", lines)
        self.assertIn("access_power = OPEN over 27 corners (1 open, 0 fail)", lines[-1])

    def test_26_corner_report_does_not_exit_zero(self):
        rep = full_report()
        rep["corners"].pop()
        self.assertEqual(len(rep["corners"]), 26)
        self.assertNotEqual(grade(rep)[0], 0)

    def test_null_charge_measurement_is_open(self):
        rep = full_report()
        rep["corners"][0] = corner("ff", 2.97, -40, q_write=None)
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        line = line_for(lines, "ff/2.970V/-40C")
        self.assertIn("OPEN", line)
        self.assertIn("q_write=unmeasured", line)
        self.assertNotIn("e_write=", line)

    def test_null_q_probe_is_open(self):
        rep = full_report()
        c = corner("ff", 2.97, -40)
        c["measurements"][5]["value"] = None
        rep["corners"][0] = c
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        self.assertIn("unmeasured_q_bits=1", line_for(lines, "ff/2.970V/-40C"))

    def test_wrong_read_word_is_open_and_carries_no_energy(self):
        rep = full_report()
        rep["corners"][0] = corner("ff", 2.97, -40, word=0xDEADBEEE)
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        line = line_for(lines, "ff/2.970V/-40C")
        self.assertIn("OPEN", line)
        self.assertIn("read_word=0xDEADBEEE expected=0xDEADBEEF", line)
        self.assertNotIn("e_write=", line)

    def test_unavailable_q_bit_takes_precedence_over_nonphysical_charge(self):
        for value in ("inf", False, "invalid"):
            with self.subTest(value=value):
                c = corner("tt", 3.3, 25, q_read=0.0)
                next(m for m in c["measurements"] if m["name"] == "q0_rd")["value"] = value
                self.assertEqual(ap.grade_corner(c, EXPECTED_WORD), ("OPEN", "unmeasured_q_bits=1"))

    def test_undefined_q_level_is_open(self):
        rep = full_report()
        c = corner("ff", 2.97, -40)
        c["measurements"][2]["value"] = 1.5  # between 0.2*VDD and 0.8*VDD
        rep["corners"][0] = c
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        self.assertIn("undefined_q_bits=1", line_for(lines, "ff/2.970V/-40C"))

    def test_non_physical_charge_is_fail(self):
        rep = full_report()
        # A positive raw integral means the rail absorbed net charge over the
        # cycle: not a draw, so not an access energy.
        rep["corners"][0] = corner("ff", 2.97, -40, q_write=+8.5e-11)
        code, lines = grade(rep)
        self.assertEqual(code, 1)
        line = line_for(lines, "ff/2.970V/-40C")
        self.assertIn("FAIL", line)
        self.assertIn("non-physical", line)
        self.assertIn("access_power = FAIL", lines[-1])

    def test_zero_charge_is_fail(self):
        rep = full_report()
        rep["corners"][0] = corner("ff", 2.97, -40, q_read=0.0)
        code, lines = grade(rep)
        self.assertEqual(code, 1)
        self.assertIn("(q_read=-0C non-physical)", line_for(lines, "ff/2.970V/-40C"))

    def test_nonfinite_charge_is_fail(self):
        for name, raw, signed in (("q_read", "-inf", "inf"), ("q_write", "nan", "nan")):
            with self.subTest(name=name):
                c = corner("tt", 3.3, 25, **{name: raw})
                self.assertEqual(ap.grade_corner(c, EXPECTED_WORD),
                                 ("FAIL", f"{name}={signed}C non-physical"))

    def test_unmeasured_charge_takes_precedence_over_nonphysical_charge(self):
        c = corner("tt", 3.3, 25, q_write="invalid", q_read="-inf")
        self.assertEqual(ap.grade_corner(c, EXPECTED_WORD),
                         ("OPEN", "q_write=unmeasured q_read=infC non-physical"))

    def test_corner_outside_the_ratified_matrix_is_open(self):
        rep = full_report()
        rep["corners"].append(corner("tt", 3.00, 85))
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        self.assertIn("access_power = OPEN over 28 corners (1 open, 0 fail)", lines[-1])
        self.assertTrue(
            any("not in the ratified 27-point matrix" in ln for ln in lines),
            lines,
        )

    def test_fractional_temperature_does_not_fill_the_grid_row(self):
        """#841: a 25.75 C row is not the 25 C corner, nor a -40.5 C row the
        -40 C one. The ratified corner is absent and the row that replaced it
        is off the grid under its own temperature -- two OPEN rows, where the
        truncated key graded the replacement as the corner and exited 0."""
        for process, vdd, temp, missing, off_grid in (
            ("tt", 3.30, 25.75, "tt/3.300V/25C", "tt/3.300V/25.75C"),
            ("ff", 2.97, -40.5, "ff/2.970V/-40C", "ff/2.970V/-40.5C"),
        ):
            with self.subTest(temp=temp):
                rep = full_report()
                at = [i for i, c in enumerate(rep["corners"]) if c["corner_id"] == missing]
                self.assertEqual(len(at), 1)
                rep["corners"][at[0]] = corner(process, vdd, temp)
                code, lines = grade(rep)
                self.assertEqual(code, 2)
                self.assertIn(f"RESULT: {missing} OPEN (corner absent from report)", lines)
                self.assertIn(f"RESULT: {off_grid} OPEN (corner not in the ratified 27-point matrix)", lines)
                self.assertEqual(sum(" PASS " in ln for ln in lines), 26)
                self.assertIn("access_power = OPEN over 28 corners (2 open, 0 fail)", lines[-1])

    def test_off_grid_row_is_named_by_its_axes_not_its_label(self):
        """The label a report gives a row is not evidence of its temperature.
        A 25.75 C row still labelled as the 25 C corner is named by the axes
        that put it off the grid, with the label it was reported under."""
        rep = full_report()
        row = next(c for c in rep["corners"] if c["corner_id"] == "tt/3.300V/25C")
        row["temperature_c"] = 25.75
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        self.assertIn("RESULT: tt/3.300V/25C OPEN (corner absent from report)", lines)
        self.assertIn(
            "RESULT: tt/3.300V/25.75C OPEN (corner not in the ratified 27-point matrix; reported as tt/3.300V/25C)",
            lines,
        )

    def test_grid_row_stays_gradable_beside_a_fractional_neighbour(self):
        """With both temperatures in the report the ratified corner is graded
        on its own row -- not OPEN as a duplicate of its neighbour -- and the
        neighbour is still an off-grid OPEN row, in either order."""
        for process, vdd, temp, grid, off_grid in (
            ("tt", 3.30, 25.75, "tt/3.300V/25C", "tt/3.300V/25.75C"),
            ("ff", 2.97, -40.5, "ff/2.970V/-40C", "ff/2.970V/-40.5C"),
        ):
            for first in (False, True):
                with self.subTest(temp=temp, off_grid_first=first):
                    rep = full_report()
                    rep["corners"].insert(0 if first else len(rep["corners"]), corner(process, vdd, temp))
                    code, lines = grade(rep)
                    self.assertEqual(code, 2)
                    line = line_for(lines, grid)
                    self.assertIn(" PASS ", line)
                    self.assertIn("e_write=", line)
                    self.assertIn(f"RESULT: {off_grid} OPEN (corner not in the ratified 27-point matrix)", lines)
                    self.assertIn("access_power = OPEN over 28 corners (1 open, 0 fail)", lines[-1])

    def test_integer_valued_float_temperature_is_the_grid_corner(self):
        """A report that types every temperature as a float (25.0) is the same
        27 corners."""
        rep = full_report()
        for c in rep["corners"]:
            c["temperature_c"] = float(c["temperature_c"])
        code, lines = grade(rep)
        self.assertEqual(code, 0)
        self.assertIn("access_power = PASS over 27 corners (0 open, 0 fail)", lines[-1])

    def test_duplicate_corner_is_open_whichever_copy_is_last(self):
        rep = full_report()
        # Bad copy first, good copy last -- exactly the order in which a
        # last-wins merge would silently keep the good one and exit 0.
        dup = [i for i, c in enumerate(rep["corners"]) if c["corner_id"] == "tt/3.300V/25C"]
        self.assertEqual(len(dup), 1)
        rep["corners"][dup[0]] = corner("tt", 3.30, 25, word=0xDEADBEEE)
        rep["corners"].append(corner("tt", 3.30, 25))
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        line = line_for(lines, "tt/3.300V/25C")
        self.assertIn("OPEN", line)
        self.assertIn("duplicate corner in report", line)
        self.assertNotIn("e_write=", line)
        self.assertIn("access_power = OPEN over 27 corners (1 open, 0 fail)", lines[-1])

    def test_duplicate_unexpected_corner_reports_the_duplication(self):
        rep = full_report()
        rep["corners"].append(corner("tt", 3.00, 85))
        rep["corners"].append(corner("tt", 3.00, 85))
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        self.assertIn("access_power = OPEN over 28 corners (1 open, 0 fail)", lines[-1])
        self.assertTrue(
            any("duplicate corner in report" in ln for ln in lines),
            lines,
        )

    def test_repeated_measurement_name_is_open_whichever_copy_is_last(self):
        for duplicate_first in (True, False):
            with self.subTest(duplicate_first=duplicate_first):
                rep = full_report()
                c = rep["corners"][0]
                rows = c["measurements"]
                rows.insert(0 if duplicate_first else len(rows), {"name": "q_write", "value": "inf"})
                code, lines = grade(rep)
                self.assertEqual(code, 2)
                self.assertEqual(line_for(lines, c["corner_id"]),
                                 f"RESULT: {c['corner_id']} OPEN (q_write=unmeasured)")

    def test_empty_report_is_27_open_rows(self):
        code, lines = grade({"status": "pass", "corners": []})
        self.assertEqual(code, 2)
        self.assertEqual(sum("corner absent from report" in ln for ln in lines), 27)


class TestGeneratorContract(unittest.TestCase):
    def test_windows_are_derived_from_the_macro_smoke_ops_table(self):
        import smoke

        wi = ap.op_index(ap.WRITE_LABEL)
        ri = ap.op_index(ap.READ_LABEL)
        self.assertEqual(ap.window(wi), (smoke.edge(wi), smoke.edge(wi) + smoke.PERIOD))
        self.assertEqual(smoke.OPS[ri][6], EXPECTED_WORD)

    def test_unknown_op_label_is_a_loud_failure(self):
        with self.assertRaises(SystemExit):
            ap.op_index("no such operation")

    def test_request_declares_the_27_point_matrix_and_both_integrals(self):
        import corner_matrix

        req = ap.klt_request()
        self.assertEqual(req["analysis"]["kind"], "tran")
        # The request's corners block is pinned against the matrix's single
        # owner, not against re-asserted literals -- so this test catches the
        # request drifting from the ratified matrix instead of pinning a
        # private copy of it.
        self.assertEqual(
            req["corners"]["process"],
            [
                {"name": p, "sections": [corner_matrix.LIB_SECTION[p]]}
                for p in corner_matrix.PROCESSES
            ],
        )
        self.assertEqual(
            req["corners"]["supply_v"]["vvdd"], [float(v) for v in corner_matrix.VDDS]
        )
        self.assertEqual(
            req["corners"]["temperature_c"], [int(t) for t in corner_matrix.TEMPS]
        )
        self.assertEqual(len(ap.matrix_keys()), 27)
        names = [m["name"] for m in req["measurements"]]
        self.assertEqual(names[:2], ["q_write", "q_read"])
        self.assertEqual(len(names), 34)  # 2 integrals + 32 Q probes
        by_name = {m["name"]: m["spice"] for m in req["measurements"]}
        self.assertEqual(
            by_name["q_write"], ".meas tran q_write INTEG i(vvdd) FROM=25n TO=45n"
        )
        self.assertEqual(
            by_name["q_read"], ".meas tran q_read INTEG i(vvdd) FROM=65n TO=85n"
        )

    def test_charge_probes_are_the_two_complete_cards_and_fresh_each_call(self):
        expect = [
            {
                "name": "q_write",
                "spice": ".meas tran q_write INTEG i(vvdd) FROM=25n TO=45n",
                "unit": "C",
            },
            {
                "name": "q_read",
                "spice": ".meas tran q_read INTEG i(vvdd) FROM=65n TO=85n",
                "unit": "C",
            },
        ]
        self.assertEqual(ap.charge_probes(), expect)
        self.assertEqual(ap.klt_request()["measurements"][:2], expect)
        held = ap.charge_probes()
        held.append("extended in place by a caller")
        self.assertEqual(ap.charge_probes(), expect)

    def test_body_is_the_macro_smoke_circuit_with_only_the_include_repointed(self):
        import smoke

        ours = [ln for ln in ap.gen_klt().splitlines() if not ln.startswith("*")]
        theirs = [ln for ln in smoke.gen_klt().splitlines() if not ln.startswith("*")]
        self.assertEqual(len(ours), len(theirs))
        diff = [(a, b) for a, b in zip(theirs, ours) if a != b]
        self.assertEqual(diff, [(smoke.DUT_INCLUDE, ap.OUR_INCLUDE)])

    def test_committed_body_and_request_match_the_generator(self):
        here = Path(__file__).resolve().parent
        self.assertEqual(
            (here / "testbench" / "tb_access_power.klt.spice").read_text(), ap.gen_klt()
        )
        self.assertEqual(
            json.loads((here / "requests" / "access_power.json").read_text()),
            ap.klt_request(),
        )

    def test_committed_decks_include_cards_resolve_to_checked_in_files(self):
        here = Path(__file__).resolve().parent
        timing = sorted((here.parent / "macro-timing" / "testbench").glob("tb_*.spice"))
        pulse = sorted((here.parent / "min-clock-pulse" / "testbench").glob("tb_*.spice"))
        pattern = sorted((here.parent / "clk-pattern" / "testbench").glob("tb_*.spice"))
        self.assertTrue(timing and pulse and pattern)
        shared_dut = here.parent / "macro-smoke" / "testbench" / "sram_256x32.noarray.spice"
        decks = (
            here / "testbench" / "tb_access_power.klt.spice",
            here.parent / "macro-smoke" / "testbench" / "tb_macro_write_read.klt.spice",
            *timing,
            *pulse,
            *pattern,
        )
        for deck in decks:
            with self.subTest(deck=deck.name):
                targets = [(deck.parent / name).resolve() for name in include_targets(deck.read_text())]
                self.assertIn(shared_dut, targets)
                for target in targets:
                    self.assertTrue(target.is_file(), f"{deck.name}: {target} is not a file")

    def test_repo_root_placeholder_include_is_skipped(self):
        text = (
            ".include '@@REPO_ROOT@@/design/netlist/bitcell_6t.spice'\n"
            ".include './sram_256x32.noarray.spice'\n"
        )
        self.assertEqual(include_targets(text), ["./sram_256x32.noarray.spice"])


if __name__ == "__main__":
    unittest.main()
