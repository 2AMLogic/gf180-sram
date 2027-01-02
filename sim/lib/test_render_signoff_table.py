#!/usr/bin/env python3
"""Tests for render_signoff_table.py. No PDK, ngspice or fleet is needed.

test_mint_sim_envelope.py covers measured_values() and binding_corner().

Run: python3 sim/lib/test_render_signoff_table.py   (or via `npm run test`)
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent
REPO = LIB.parents[1]
sys.path.insert(0, str(LIB))
import render_signoff_table as rst  # noqa: E402

A, B, C, *_ = rst.CORNER_ORDER
N = len(rst.CORNER_ORDER)
RECORD = f"""\
- **Claim**: spec/sram.md Characterization -- read SNM
- **Result**:
  - **{A}**: RESULT: read_snm_v = 0.25;
  - **{B}**: RESULT: read_snm_v = 2e-1; RESULT: read_snm_lobe_low_v = -0.3;
  - **{C}**: OPEN (RESULT: read_snm_v = 0.1 was rejected)
  - **not-measured**: no result line
  - **Overall**: RESULT: read_snm_v = 9;
"""
PARSED = {A: {"read_snm_v": 0.25}, B: {"read_snm_v": 0.2, "read_snm_lobe_low_v": -0.3}, C: "OPEN"}


def section(text: str, heading: str) -> list[str]:
    """The non-blank lines under `## heading`."""
    return [line for line in text.split(f"\n## {heading}\n")[1].split("\n## ")[0].splitlines() if line]


def table(text: str) -> list[list[str]]:
    return [line.strip("| ").split(" | ") for line in section(text, "Per-corner results")]


def render(**changes) -> str:
    """The summary when every value is 1.0 except `changes`, {family: {corner: value}}."""
    values = {f: dict.fromkeys(rst.CORNER_ORDER, 1.0) | changes.get(f.replace("-", "_"), {}) for f in rst.RECORD_CLAIMS}
    return rst.render(REPO, rst.CornerEvidence(rst.load_evidence(REPO).records, values))


class Summary(unittest.TestCase):
    def test_cli(self):
        def run(*args):
            done = subprocess.run([sys.executable, LIB / "render_signoff_table.py", *args], capture_output=True)
            return done.returncode, done.stdout, done.stderr.decode()

        self.assertEqual(run(), (0, (REPO / "sim" / "signoff-summary.md").read_bytes(), ""))
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(run(root), (
                1, b"", f"no record under {root}/sim/read-snm/records has a Claim containing 'read SNM'\n"))

    def test_verdicts(self):
        """One changed value: its verdict, the corner's, and the overall one."""
        for family, value, shown, verdict in (
            ("read-snm", 1e-9, "0.000000", "PASS"),
            ("read-snm", 0.0, "0.000000", "FAIL"),
            ("hold-snm", -0.5, "-0.500000", "FAIL"),
            ("write-margin", None, "--", "OPEN"),
            ("read-access", 0.0, "0.0000e+00", "RECORDED"),
            ("read-access", None, "--", "OPEN"),
            ("write-access", None, "--", "OPEN"),
        ):
            with self.subTest(family=family, value=value):
                text = render(**{family.replace("-", "_"): {B: value}})
                _, _, *rows = table(text)
                good = [row for row in rows if row[0] != B]
                changed = next(row for row in rows if row[0] == B)
                at = 1 + 2 * list(rst.RECORD_CLAIMS).index(family)
                self.assertEqual(changed[at:at + 2], [shown, verdict])
                expected = ["1.000000", "PASS"] * 3 + ["1.0000e+00", "RECORDED"] * 2
                self.assertEqual([row[1:] for row in good], [[*expected, "PASS"]] * (N - 1))
                ok = verdict in ("PASS", "RECORDED")
                self.assertEqual(changed[-1], "PASS" if ok else "FAIL")

                *lines, overall, _footnote = section(text, "Aggregate")
                for name, line in zip(rst.RECORD_CLAIMS, lines, strict=True):
                    bounded = name in rst.BOUNDED_FAMILIES
                    low = min(1.0, value) if name == family and value is not None else 1.0
                    self.assertEqual(line, f"- {rst.FAMILY_LABELS[name]}: {N - (name == family and not ok)}/{N} "
                                     + (f"PASS (min {low:.6f} V)" if bounded else "RECORDED"))
                self.assertTrue(overall.endswith(f"Signoff definition): {'PASS' if ok else 'FAIL'}.**"), overall)

    def test_a_family_with_no_values_has_no_minimum(self):
        text = render(write_margin=dict.fromkeys(rst.CORNER_ORDER))
        self.assertIn(f"- Write margin: 0/{N} PASS (min n/a V)", section(text, "Aggregate"))
        self.assertTrue(text.endswith(rst.write_margin_resolution_footnote(None) + "\n\n"))

    def test_a_new_family_reaches_every_section(self):
        with mock.patch.dict(rst.RECORD_CLAIMS, new=rst.RECORD_CLAIMS["read-access"]):
            with self.assertRaises(KeyError):
                rst.render(REPO)
            with mock.patch.dict(rst.FAMILY_LABELS, new="New"):
                text = rst.render(REPO)
        header, rule, *rows = table(text)
        self.assertEqual(header[-3:-1], ["New (s)", "Verdict"])
        self.assertEqual(rule, ["|".join(["---"] * len(header))])
        for row in rows:
            self.assertEqual((len(row), row[-3:-1]), (len(header), row[7:9]))
        for heading in ("Source records", "Aggregate"):
            self.assertEqual(sum(line.startswith("- New: ") for line in section(text, heading)), 1)

    def test_an_unknown_unit_fails_even_without_a_value(self):
        for value in (1.0, None):
            with self.assertRaises(KeyError):
                rst.fmt_value(value, "A")


class Records(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, day: int, text: str) -> rst.SelectedRecord:
        path = self.dir / f"2099010{day}-000000-0000000.md"
        path.write_bytes(text.encode())
        return rst.SelectedRecord(path, text.encode())

    def test_latest_matching_claim_wins(self):
        self.write(1, RECORD)
        both = self.write(2, RECORD.replace("\n", "\r\n") + "- **Claim**: hold SNM\r\n")
        other = self.write(3, "- **Claim**: write margin\nread SNM, hold SNM\n")
        self.assertEqual(rst.latest_records_for_claims(self.dir, ["read SNM", "write margin", "hold SNM"]),
                         {"read SNM": both, "write margin": other, "hold SNM": both})
        self.assertEqual(rst.latest_record_for_claim(self.dir, "read SNM"), both)
        with self.assertRaises(SystemExit) as stop:
            rst.latest_records_for_claims(self.dir, ["read SNM", "access"])
        self.assertEqual(str(stop.exception), f"no record under {self.dir} has a Claim containing 'access'")

    def test_any_line_ending_parses_the_same(self):
        for ending in ("\n", "\r\n", "\r"):
            path, data = self.write(1, RECORD.replace("\n", ending))
            self.assertEqual(rst.decode_record(data), RECORD)
            self.assertEqual(rst.parse_record(path), PARSED)

    def test_each_record_is_read_once(self):
        """A record replaced after its Claim matched must not supply the values (#729)."""
        opened, read = [], Path.open

        def counting(path, *args, **kwargs):
            opened.append(path)
            return read(path, *args, **kwargs)

        with mock.patch.object(Path, "open", counting):
            evidence = rst.load_evidence(REPO)
        folders = {REPO / "sim" / claim[0] for claim in rst.RECORD_CLAIMS.values()}
        self.assertCountEqual(opened, [path for folder in folders for path in folder.glob("*.md")])
        for family, (_, _, metric, _) in rst.RECORD_CLAIMS.items():
            path, data = evidence.records[family]
            self.assertEqual(data, path.read_bytes())
            self.assertEqual(evidence.values[family], rst.measured_values(rst.parse_record(path), metric))


class Footnote(unittest.TestCase):
    def test_it_describes_the_search_the_bench_runs(self):
        bench = (REPO / "sim/write-margin/testbench/tb_write_margin.spice").read_text()
        steps = 2 ** rst.WTV_BISECTION_BITS
        for line in (
            f"let wtv_bits = {rst.WTV_BISECTION_BITS}",
            f"let wtv_resolution = vddc_ctl/{steps}",
            "let wtv_fail = 0 - wtv_resolution",
            "echo RESULT: write_trip_voltage_v = $&vw_lo",
            "echo RESULT: write_trip_voltage_v = $&wtv_fail",
        ):
            self.assertRegex(bench, rf"(?m)^ *{re.escape(line)}$")
        self.assertIn(f"({2970 / steps:.2f} mV at 2.97 V, {3630 / steps:.2f} mV at 3.63 V)",
                      rst.write_margin_resolution_footnote(None))

    def test_the_smallest_margin_is_counted_in_steps_of_its_own_supply(self):
        note = rst.write_margin_resolution_footnote(None)
        for corner, margin, ending in (
            ("ss_-40c_2.97v", 1.33762, "1.337620 V at `ss_-40c_2.97v`, is about 7,379 steps."),
            ("ss_-40c_3.63v", 1.33762, "1.337620 V at `ss_-40c_3.63v`, is about 6,037 steps."),
            (A, 0.0, f"0.000000 V at `{A}`, is about 0 steps."),
            (A, -0.00018, f"-0.000180 V at `{A}`, is that did-not-write value."),
        ):
            self.assertEqual(rst.write_margin_resolution_footnote((corner, margin)),
                             f"{note} The smallest margin in the table, {ending}")


if __name__ == "__main__":
    unittest.main()
