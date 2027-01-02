#!/usr/bin/env python3
"""Offline tests for access_power.py, the access-energy bench (issue #329).

No PDK, ngspice or fleet is needed. Each grading case edits a clean 27-corner
report and compares everything `check-klt` prints, so a case also shows that the
other corners kept their verdicts.

Run: python3 sim/access-power/test_access_power.py   (or `npm run test`)
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SIM = HERE.parent
sys.path.insert(0, str(HERE))
import access_power as ap  # noqa: E402
import corner_matrix  # noqa: E402
import smoke  # noqa: E402

WORD = 0xDEADBEEF
TT, FF = "tt/3.300V/25C", "ff/2.970V/-40C"
ABSENT = "OPEN (corner absent from report)"
OFF_GRID = "OPEN (corner not in the ratified 27-point matrix)"


def corner(process="tt", vdd=3.3, temp=25, word=WORD, **values):
    """One report row. `values` replaces measurements by name."""
    # Local tt/3.300V/25C probe, 2026-11-14. i(vvdd) is negative while VVDD
    # supplies the circuit.
    values = {"q_write": -8.54123e-11, "q_read": -8.25659e-11,
              **{f"q{b}_rd": vdd * (word >> b & 1) for b in range(32)}, **values}
    return {
        "corner_id": ap.report_label(process, vdd, temp),
        "process": process, "supply_v": {"vvdd": vdd}, "temperature_c": temp,
        "measurements": [{"name": n, "value": v} for n, v in values.items()],
    }


def clean():
    """{label: row} of a complete, passing report."""
    return {c["corner_id"]: c for c in (corner(*key) for key in ap.matrix_keys())}


def passed(vdd):
    """The verdict of `corner()` at supply `vdd`: E = Q x VDD."""
    write, read = {2.97: (253.7, 245.2), 3.3: (281.9, 272.5), 3.63: (310, 299.7)}[vdd]
    return f"PASS (e_write={write} pJ (q=85.41 pC) e_read={read} pJ (q=82.57 pC) vdd={vdd} V)"


def check(rows):
    """check_klt's exit code and output lines for a report of these rows."""
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out:
        report = Path(d, "report.json")
        report.write_text(json.dumps({"corners": list(rows)}))
        return ap.check_klt(report), out.getvalue().splitlines()


class GradeTest(unittest.TestCase):
    maxDiff = None

    def expect(self, rows, code, changed=None, extra=()):
        """Every line: the 27 corners in matrix order, `changed` where it says
        so and passing elsewhere, then the `extra` rows, then the rollup."""
        verdicts = {ap.report_label(*k): passed(k[1]) for k in ap.matrix_keys()} | (changed or {})
        lines = [f"{label} {verdict}" for label, verdict in verdicts.items()] + list(extra)
        opens, fails = (sum(f" {s} (" in line for line in lines) for s in ("OPEN", "FAIL"))
        roll = ("PASS", "FAIL", "OPEN")[code]
        lines.append(f"access_power = {roll} over {len(lines)} corners ({opens} open, {fails} fail)")
        self.assertEqual(check(rows), (code, [f"RESULT: {line}" for line in lines]))

    def test_clean_report_passes(self):
        self.expect(clean().values(), 0)

    def test_whole_number_float_temperature_is_the_grid_corner(self):
        self.expect([c | {"temperature_c": float(c["temperature_c"])} for c in clean().values()], 0)

    def test_empty_report_is_open_at_every_corner(self):
        self.expect([], 2, dict.fromkeys(clean(), ABSENT))

    def test_one_bad_corner(self):
        """Q is judged before charge, and a missing charge before a bad one."""
        for values, verdict in (
            ({"q_write": None}, "OPEN (q_write=unmeasured)"),
            ({"q_read": "invalid"}, "OPEN (q_read=unmeasured)"),
            ({"q_write": "invalid", "q_read": "-inf"}, "OPEN (q_write=unmeasured q_read=infC non-physical)"),
            ({"q_write": 8.5e-11}, "FAIL (q_write=-8.5e-11C non-physical)"),
            ({"q_read": 0.0}, "FAIL (q_read=-0C non-physical)"),
            ({"q_read": "-inf"}, "FAIL (q_read=infC non-physical)"),
            ({"q_write": "nan"}, "FAIL (q_write=nanC non-physical)"),
            ({"word": WORD - 1}, "OPEN (read_word=0xDEADBEEE expected=0xDEADBEEF)"),
            ({"word": 0xEADBEEF}, "OPEN (read_word=0x0EADBEEF expected=0xDEADBEEF)"),
            ({"q0_rd": 1.5}, "OPEN (undefined_q_bits=1)"),
            ({"q3_rd": None, "q31_rd": None}, "OPEN (unmeasured_q_bits=2)"),
            *(({"q0_rd": v, "q_read": 0.0}, "OPEN (unmeasured_q_bits=1)") for v in ("inf", False, "invalid")),
        ):
            with self.subTest(values=values):
                code = 1 if verdict.startswith("FAIL") else 2
                self.expect((clean() | {FF: corner("ff", 2.97, -40, **values)}).values(), code, {FF: verdict})

    def test_fail_outranks_open_in_the_exit_code(self):
        rows = clean() | {TT: corner(q_read=0.0)}
        del rows[FF]
        self.expect(rows.values(), 1, {TT: "FAIL (q_read=-0C non-physical)", FF: ABSENT})

    def test_repeated_measurement_is_unmeasured_in_either_order(self):
        for at in (0, 99):
            rows = clean()
            rows[TT]["measurements"].insert(at, {"name": "q_write", "value": "inf"})
            self.expect(rows.values(), 2, {TT: "OPEN (q_write=unmeasured)"})

    def test_repeated_corner_is_open_in_either_order(self):
        bad = corner(word=0)
        for rows in ([bad, *clean().values()], [*clean().values(), bad]):
            self.expect(rows, 2, {TT: "OPEN (duplicate corner in report)"})

    def test_off_grid_row_never_stands_in_for_a_corner(self):
        """#841: 25.75 C is not the 25 C corner. The row is an extra OPEN line
        under its own axes, whether or not the real corner is there too."""
        for key, grid, name in (
            (("tt", 3.3, 25.75), TT, "tt/3.300V/25.75C"),
            (("ff", 2.97, -40.5), FF, "ff/2.970V/-40.5C"),
            (("tt", 3.0, 25), TT, "tt/3.000V/25C"),
        ):
            with self.subTest(row=name):
                off, extra = corner(*key), [f"{name} {OFF_GRID}"]
                self.expect((clean() | {grid: off}).values(), 2, {grid: ABSENT}, extra)
                self.expect([off, *clean().values()], 2, extra=extra)
                self.expect([*clean().values(), off], 2, extra=extra)
                twice = OFF_GRID.replace("(", "(duplicate corner in report; ")
                self.expect([*clean().values(), off, off], 2, extra=[f"{name} {twice}"])
                relabelled = OFF_GRID.replace(")", f"; reported as {grid})")
                self.expect([*clean().values(), off | {"corner_id": grid}], 2, extra=[f"{name} {relabelled}"])

    def test_a_row_is_named_by_its_axes_not_its_label(self):
        self.expect([c | {"corner_id": FF} for c in clean().values()], 0)
        unlabelled = corner(temp=85)
        del unlabelled["corner_id"]
        self.expect([*clean().values(), unlabelled], 2, extra=[f"tt/3.300V/85C {OFF_GRID}"])

    def test_stimulus_without_an_expected_read_word_is_refused(self):
        ops = [(*op[:6], None, *op[7:]) for op in smoke.OPS]
        with mock.patch.object(smoke, "OPS", ops), self.assertRaisesRegex(SystemExit, "no expected word"):
            check(clean().values())


class CommandTest(unittest.TestCase):
    """The script as users run it."""

    def run_script(self, *args, script=HERE / "access_power.py"):
        return subprocess.run([sys.executable, "-B", script, *args], capture_output=True, text=True)

    def test_committed_report_gives_the_numbers_in_its_record(self):
        run = "20261222-033529-7051582"
        done = self.run_script("check-klt", HERE / "corners" / run / "klt-sim-report.json")
        self.assertEqual(done.returncode, 0, done.stderr)
        graded = re.findall(
            r"RESULT: (\S+) PASS \(e_write=(\S+) pJ \(q=(\S+) pC\) e_read=(\S+) pJ \(q=(\S+) pC\)", done.stdout)
        recorded = re.findall(
            r"\*\*(\S+)\*\*: e_write = (\S+) pJ \(q_write = (\S+) pC\); e_read = (\S+) pJ \(q_read = (\S+) pC\)",
            (HERE / "records" / f"{run}.md").read_text())
        numbers = lambda rows: {label: [float(v) for v in values] for label, *values in rows}
        self.assertEqual(len(graded), 27)
        self.assertEqual(numbers(graded), numbers(recorded))

    def test_exit_status_reaches_the_shell(self):
        with tempfile.TemporaryDirectory() as d:
            report = Path(d, "report.json")
            for rows, code in (([], 2), ([corner(q_read=0.0)], 1)):
                report.write_text(json.dumps({"corners": rows}))
                self.assertEqual(self.run_script("check-klt", report).returncode, code)

    def test_gen_klt_writes_the_committed_deck_and_request(self):
        with tempfile.TemporaryDirectory() as d:
            bench = Path(d, "sim", "access-power")
            for name in ("testbench", "requests"):
                (bench / name).mkdir(parents=True)
            for name in ("lib", "macro-smoke"):
                (bench.parent / name).symlink_to(SIM / name)
            done = self.run_script("gen-klt", script=shutil.copy(HERE / "access_power.py", bench))
            self.assertEqual(done.returncode, 0, done.stderr)
            for name in ("testbench/tb_access_power.klt.spice", "requests/access_power.json"):
                self.assertEqual((bench / name).read_bytes(), (HERE / name).read_bytes(), name)


class DeckTest(unittest.TestCase):
    """Rules that regenerating the committed files must not change."""

    def test_deck_is_the_macro_smoke_circuit_with_another_include_path(self):
        cards = lambda deck: [line for line in deck.splitlines() if not line.startswith("*")]
        self.assertEqual(cards(ap.gen_klt()),
                         [ap.OUR_INCLUDE if c == smoke.DUT_INCLUDE else c for c in cards(smoke.gen_klt())])

    def test_request_integrates_one_write_and_one_read_cycle_at_27_corners(self):
        request = ap.klt_request()
        charge = [
            {"name": "q_write", "spice": ".meas tran q_write INTEG i(vvdd) FROM=25n TO=45n", "unit": "C"},
            {"name": "q_read", "spice": ".meas tran q_read INTEG i(vvdd) FROM=65n TO=85n", "unit": "C"},
        ]
        self.assertEqual(request["measurements"][:2], charge)
        self.assertEqual([m["name"] for m in request["measurements"][2:]], [f"q{b}_rd" for b in range(32)])
        axes = request["corners"]
        self.assertEqual(
            list(product([(p["name"], p["sections"]) for p in axes["process"]], axes["temperature_c"],
                         axes["supply_v"]["vvdd"])),
            [((p, [corner_matrix.LIB_SECTION[p]]), int(t), float(v)) for p, t, v in corner_matrix.corners()])
        # Callers extend the list, so each call must return a new one.
        ap.charge_probes().append("another bench's probe")
        self.assertEqual(ap.charge_probes(), charge)

    def test_a_renamed_operation_is_refused(self):
        with self.assertRaisesRegex(SystemExit, "no operation labelled 'write A8'"):
            ap.op_index("write A8")

    def test_every_macro_bench_includes_the_one_shared_dut(self):
        dut = SIM / "macro-smoke/testbench/sram_256x32.noarray.spice"
        for pattern in ("access-power/testbench/tb_access_power.klt.spice",
                        "macro-smoke/testbench/tb_macro_write_read.klt.spice",
                        "macro-timing/testbench/tb_*.spice", "min-clock-pulse/testbench/tb_*.spice",
                        "clk-pattern/testbench/tb_*.spice"):
            decks = sorted(SIM.glob(pattern))
            self.assertTrue(decks, pattern)
            for deck in decks:
                with self.subTest(deck=deck.name):
                    names = re.findall(r"^\.include\s+'([^']+)'", deck.read_text(), re.MULTILINE)
                    targets = [(deck.parent / name).resolve() for name in names]
                    self.assertIn(dut, targets)
                    self.assertEqual([t for t in targets if not t.is_file()], [])


if __name__ == "__main__":
    unittest.main()
