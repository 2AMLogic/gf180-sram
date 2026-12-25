#!/usr/bin/env python3
"""Offline tests for sim/lib/compare_corner_records.py (issue #950).

No ngspice, no PDK, no fleet: the records below are STUBS in the committed
record format. Nothing here is physical evidence and no stub value may be
quoted as a measurement.

Run: python3 sim/lib/test_compare_corner_records.py   (or via `npm test`)
"""
from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import compare_corner_records as ccr  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "sim/lib/compare_corner_records.py"

RECORD = """# Record {rid}

- **Record ID**: {rid}
- **Claim**: spec/sram.md Characterization -- write margin (write trip voltage)
- **Result**:
{rows}
- **Overall: recorded** -- all {n} corners produced a measured result
"""


def record(rid, values, key="write_trip_voltage_v", n=3):
    rows = []
    for cid, v in values.items():
        body = f"RESULT: {key} = {v};" if v is not None else "OPEN -- no RESULT line captured; see the corner log under corners/"
        rows.append(f"  - **{cid}**: {body}")
    return RECORD.format(rid=rid, rows="\n".join(rows), n=n)


class Compare(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.corners = ["ff_-40c_2.97v", "tt_25c_3.30v", "ss_125c_2.97v"]
        self.corner_args = [a for c in self.corners for a in ("--corners", c)]
        self.prior = {"ff_-40c_2.97v": 2.0, "tt_25c_3.30v": 1.5, "ss_125c_2.97v": 1.0}
        self.corrected = {"ff_-40c_2.97v": 1.8, "tt_25c_3.30v": 1.2, "ss_125c_2.97v": 0.5}

    def write(self, rid, values):
        (self.dir / f"{rid}.md").write_text(record(rid, values), encoding="utf-8")

    def test_delta_per_corner(self):
        key = "write_trip_voltage_v"
        parsed = lambda values: {c: ({key: v} if v is not None else "OPEN") for c, v in values.items()}
        rows = ccr.compare(parsed(self.prior), parsed(self.corrected), key, self.corners)
        self.assertEqual([r[0] for r in rows], self.corners)
        for row, want in zip(rows, (-0.2, -0.3, -0.5)):
            self.assertAlmostEqual(row[3], want)
        self.assertEqual([round(r[4], 3) for r in rows], [-10.0, -20.0, -50.0])

    def test_render_reports_range_and_verdicts(self):
        self.write("old", self.prior)
        self.write("new", self.corrected)
        out = io.StringIO()
        with redirect_stdout(out):
            rc = ccr.main([str(self.dir), "old", "new", "write_trip_voltage_v", *self.corner_args])
        text = out.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("| `ss_125c_2.97v` | 1 | 0.5 | -0.5 | -50.00 % |", text)
        self.assertIn("Corrected minus prior over the 3 paired corners: -0.5 to -0.2", text)
        self.assertIn("No corner's strictly-positive verdict changed", text)
        self.assertIn("`old`", text)
        self.assertIn("`new`", text)

    def test_labels_name_both_legs(self):
        self.write("sch", self.prior)
        self.write("ext", self.corrected)
        out = io.StringIO()
        with redirect_stdout(out):
            rc = ccr.main([str(self.dir), "sch", "ext", "write_trip_voltage_v",
                           "--labels", "schematic", "extracted", *self.corner_args])
        text = out.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("| Corner | schematic `sch` write_trip_voltage_v | extracted `ext` write_trip_voltage_v "
                      "| Extracted minus schematic | Change |", text)
        self.assertIn("Extracted minus schematic over the 3 paired corners: -0.5 to -0.2", text)
        self.assertNotIn("Corrected minus prior", text)

    def test_verdict_change_is_named(self):
        flipped = dict(self.corrected, **{"ss_125c_2.97v": -0.0001})
        self.write("old", self.prior)
        self.write("new", flipped)
        out = io.StringIO()
        with redirect_stdout(out):
            ccr.main([str(self.dir), "old", "new", "write_trip_voltage_v", *self.corner_args])
        self.assertIn("Strictly-positive verdict changed at: `ss_125c_2.97v` (PASS -> FAIL)", out.getvalue())

    def test_open_corner_is_counted_not_dropped(self):
        partial = dict(self.corrected, **{"tt_25c_3.30v": None})
        self.write("old", self.prior)
        self.write("new", partial)
        out = io.StringIO()
        with redirect_stdout(out):
            ccr.main([str(self.dir), "old", "new", "write_trip_voltage_v", *self.corner_args])
        text = out.getvalue()
        self.assertIn("| `tt_25c_3.30v` | 1.5 | OPEN | OPEN | n/a |", text)
        self.assertIn("Corrected minus prior over the 2 paired corners", text)
        self.assertIn("Open in at least one record (1): `tt_25c_3.30v`", text)

    def test_recorded_rule(self):
        partial = dict(self.corrected, **{"tt_25c_3.30v": None})
        self.write("old", self.prior)
        self.write("new", partial)
        out = io.StringIO()
        with redirect_stdout(out):
            ccr.main([str(self.dir), "old", "new", "write_trip_voltage_v", "--recorded", *self.corner_args])
        self.assertIn("RECORDED -> OPEN", out.getvalue())

    def test_cli_runs_against_committed_records(self):
        p = subprocess.run([sys.executable, str(SCRIPT), str(REPO / "sim/write-margin/records"),
                            "20260817-105029-ce56f59", "20261117-122609-3aa0490", "write_trip_voltage_v"],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.count("\n| `"), 27)
        self.assertIn("over the 27 paired corners", p.stdout)

    def test_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            ccr.main([str(self.dir), "old", "new"])
        self.assertEqual(stop.exception.code, 2)

    def test_missing_record_refuses(self):
        with self.assertRaises(SystemExit) as stop, contextlib.redirect_stderr(io.StringIO()):
            ccr.main([str(self.dir), "absent", "new", "write_trip_voltage_v"])
        self.assertIn("no record", str(stop.exception.code))


if __name__ == "__main__":
    unittest.main()
