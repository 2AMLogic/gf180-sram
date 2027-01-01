#!/usr/bin/env python3
"""Check the macro connections and report grading for the pin-capacitance bench."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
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


class PinCapGenerationTest(unittest.TestCase):
    def test_gen_klt_reproduces_the_committed_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_tb, out_req = Path(tmp, "testbench"), Path(tmp, "requests")
            with patch.object(pincap, "TB_DIR", out_tb), patch.object(pincap, "REQ_DIR", out_req):
                self.assertIsNone(pincap.gen_klt())
            for out, committed in ((out_tb, pincap.TB_DIR), (out_req, pincap.REQ_DIR)):
                names = sorted(path.name for path in committed.iterdir())
                self.assertEqual(sorted(path.name for path in out.iterdir()), names)
                for name in names:
                    with self.subTest(name=name):
                        self.assertEqual((out / name).read_bytes(), (committed / name).read_bytes())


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
        graded, _ = pincap.grade_matrix({"corners": self.rows[::-1]})
        ids = corner_ids()
        self.assertEqual(list(graded), ids)
        for expected_ff, cid in enumerate(ids, start=1):
            with self.subTest(cid=cid):
                self.assertAlmostEqual(graded[cid]["A[0]", "lo_r"], expected_ff)

    def test_complete_matrix_with_duplicate_is_refused(self):
        with self.assertRaisesRegex(ValueError, "the report's corners are not the ratified matrix, each once"):
            pincap.grade_matrix({"corners": [*self.rows, self.rows[0]]})


class PinCapCliTest(unittest.TestCase):
    """`check-klt` and `record` on fixture reports: no simulator, no PDK."""

    def run_cli(self, ref_ff):
        """Both commands on a matrix whose one off-nominal reference sample is
        `ref_ff`: (exit codes, output lines, record text or None)."""
        rows = [measured_corner(pincap.DATA_PINS, *key) for key in matrix_keys()]
        start, end, direction = pincap.DATA_WINDOWS["h0_f"]
        samples = {m["name"]: m for m in rows[13]["measurements"]}
        samples[pincap.meas_name("ref", end)]["value"] = (
            samples[pincap.meas_name("ref", start)]["value"] + direction * ref_ff * rows[13]["supply_v"]["vvdd"] / 1000
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)

            def report(name, corners):
                path = tmp / name
                path.write_text(json.dumps({"corners": corners}))
                return str(path)

            main = report("main.json", rows[::-1])
            one = report("one.json", [measured_corner(pincap.DATA_PINS)])
            wire = tmp / "wire.json"
            nets = [{"net": p, "capacitance_ff": 1.0} for p in [*pincap.DATA_PINS, "CLK"]]
            wire.write_text(json.dumps({"parasitics": {"nets": nets}}))
            out = io.StringIO()
            with patch.object(pincap, "HERE", tmp), redirect_stdout(out):
                codes = [
                    pincap.main(["check-klt", main]),
                    pincap.main(["record", "--record-id", "test", "--report", main,
                                 "--wire", str(wire), "--empty-array", one, "--solo", one]),
                ]
            record = tmp / "records" / "test.md"
            return codes, out.getvalue().splitlines(), record.read_text() if record.exists() else None

    def test_record_prints_the_nonzero_worst_error(self):
        for ref_ff in (10.04, 9.96):
            with self.subTest(ref_ff=ref_ff):
                codes, _, record = self.run_cli(ref_ff)
                self.assertEqual(codes, [0, 0])
                self.assertIn("\nWorst error 0.400%; stated tolerance 0.5%. Met at all 27 corners.\n", record)

    def test_over_tolerance_sample_fails_without_a_record(self):
        codes, lines, record = self.run_cli(10.06)
        self.assertEqual(codes, [1, 1])
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertRegex(line, r"^FAIL: ValueError: .*: the 10 fF reference reads 10\.0600 fF in h0_f$")
        self.assertIsNone(record)


class PinCapRecordTest(unittest.TestCase):
    def test_comparison_follows_solo_pins_in_order_then_clk(self):
        pins = ["D[3]", "A[1]"]
        nominal = pincap.grade_corner(measured_corner(pincap.DATA_PINS))
        empty = pincap.grade_corner(measured_corner(pincap.DATA_PINS, pin_ff=12))
        solo = pincap.grade_corner(measured_corner(pins, pin_ff=9), pins)
        wire = dict.fromkeys([*pincap.DATA_PINS, "CLK"], 0.0)
        with patch.object(pincap, "SOLO_PINS", pins):
            record = pincap.record_text("test", {"tt_25c_3.30v": nominal}, 0.0, wire, empty, solo, [])

        comparison = record.split("### Array content and simultaneous switching", 1)[1].partition("\n##")[0]
        self.assertIn("`one bit toggling`: only `D[3]`, `A[1]` move.", comparison)
        rows = [line for line in comparison.splitlines() if line.startswith("| `")]
        expected = [
            f"| `{pin}` | {window} | 10.000 | 12.000 | 9.000 |"
            for pin in pins
            for window in pincap.DATA_WINDOWS
        ]
        self.assertEqual(rows, expected + [
            "| `CLK` | i0_r | 10.000 | 12.000 | 9.000 |",
            "| `CLK` | i0_f | 10.000 | 12.000 | 9.000 |",
            "| `CLK` | i1_r | 10.000 | 12.000 | -- |",
            "| `CLK` | i1_f | 10.000 | 12.000 | -- |",
        ])
        self.assertIn("Largest difference: 20.000% without bitcells, 10.000% with one bit toggling.", comparison)


if __name__ == "__main__":
    unittest.main()
