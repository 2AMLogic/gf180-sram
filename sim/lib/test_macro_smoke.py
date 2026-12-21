#!/usr/bin/env python3
"""Offline contract tests for sim/macro-smoke/smoke.py's `check-klt` grader (#843).

No ngspice, no PDK, no fleet. The stub reports are built in memory from
smoke.py's own OPS table over the ratified 27-corner matrix; they exercise the
grader's output contract, not physical evidence, and no stub result may be
quoted as a measurement.

Why these tests exist. Record 20261018-082302-37ba562 states "all 8 sampled
words match" at every corner, but its bench samples seven Q words (OPS rows
3-9, 7 x 32 = 224 FIND measurements) and its own archived report holds exactly
those. The count in that record was typed by hand, beside a grader line that
named no count at all. `check-klt` now prints the count it graded (`words=`)
and, with `--words`, every rebuilt word beside the expected one. These tests
pin both output shapes on stubs, then regrade the committed October report
itself, so the correction record's claim is checked rather than quoted.

`SingleReconstructionTest` pins that the grader rebuilds each sampled word
once (#890): the verdict line and the `--words` lines beside it are one
`ops_words` pass, rolled up by `grade_ops_words`, where the verdict used to
walk the corner's probes a second time through `grade_ops_corner`.

Run: python3 sim/lib/test_macro_smoke.py   (or via `npm test`)
"""
from __future__ import annotations

import contextlib
import functools
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "macro-smoke"))

import corner_matrix as cm  # noqa: E402
import klt_bench  # noqa: E402
import smoke  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO = find_repo_root(Path(__file__))
SMOKE_PY = REPO / "sim/macro-smoke/smoke.py"
# The archived report of record 20261018-082302-37ba562: the October 27-corner
# sweep this grader regrades. Committed evidence, read only.
ARCHIVED = REPO / "sim/macro-smoke/corners/20261018-082302-37ba562/klt-sim-report.json"

SAMPLED = [(i, o) for i, o in enumerate(smoke.OPS) if o[6] is not None]
SAMPLED_OPS = [i for i, _ in SAMPLED]
EXPECTED_WORDS = [o[6] for _, o in SAMPLED]
CORNER_LINE = re.compile(r"RESULT: \S+ (PASS|FAIL|OPEN) \(words=\d+ words_bad=\d+ unmeasured_bits=\d+ undefined_bits=\d+\)")
WORD_LINE = re.compile(r"RESULT: (\S+) op(\d+) \[(.*)\] Q = 0x([0-9A-F]{8}) expected 0x([0-9A-F]{8}) undefined_bits=(\d+) unmeasured_bits=(\d+) (PASS|FAIL|OPEN)$")
ROLLUP = "(7 sampled words per corner, 189 words, 6048 bit probes)"


def stub_report() -> dict:
    """A 27-corner klt-sim-report-shaped stub: every sampled word rail-clean
    at its corner's own VDD, 224 probes per corner as the request declares."""
    corners = []
    for p, t, v in cm.corners():
        vdd = float(v)
        corners.append(
            {
                "corner_id": klt_bench.report_label(p, v, t),
                "process": p,
                "supply_v": {"vvdd": vdd},
                "temperature_c": int(t),
                "status": "pass",
                "measurements": [
                    {"name": f"q{b}_op{i}", "value": vdd if (o[6] >> b) & 1 else 0.0, "unit": "V", "status": "pass"}
                    for i, o in SAMPLED
                    for b in range(32)
                ],
            }
        )
    return {"status": "pass", "corner_count": len(corners), "corners": corners}


def probe(corner: dict, op: int, bit: int) -> dict:
    return next(m for m in corner["measurements"] if m["name"] == f"q{bit}_op{op}")


def grade(rep: dict, words=False) -> tuple[int, list[str]]:
    """smoke.check_klt(rep) -> (exit code, printed lines)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "klt-sim-report.json"
        path.write_text(json.dumps(rep))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = smoke.check_klt(path, words=words)
    return code, out.getvalue().splitlines()


def read_word_calls(rep: dict, **flags) -> int:
    """How many Q words `smoke.check_klt` rebuilds while grading `rep`: the
    calls into `klt_bench.read_word`, the one place a word is reconstructed."""
    with patch.object(klt_bench, "read_word", wraps=klt_bench.read_word) as read:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "klt-sim-report.json"
            path.write_text(json.dumps(rep))
            with contextlib.redirect_stdout(io.StringIO()):
                smoke.check_klt(path, **flags)
    return read.call_count


@functools.cache
def archived() -> dict:
    """The committed October report, parsed once per process."""
    return json.loads(ARCHIVED.read_text())


class SampledWordsTest(unittest.TestCase):
    """What the bench samples, from its own table and request: seven words."""

    def test_the_sampled_rows_are_ops_3_to_9(self):
        self.assertEqual(SAMPLED_OPS, [3, 4, 5, 6, 7, 8, 9])
        self.assertEqual(len(SAMPLED), 7)

    def test_the_request_probes_exactly_those_seven_words(self):
        names = [m["name"] for m in smoke.klt_request()["measurements"]]
        self.assertEqual(len(names), 7 * 32)
        self.assertEqual(set(names), {f"q{b}_op{i}" for i in SAMPLED_OPS for b in range(32)})


class CheckKltLinesTest(unittest.TestCase):
    """The per-corner and rollup lines state the count of words they graded."""

    def test_corner_line_names_the_sampled_word_count(self):
        code, lines = grade(stub_report())
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 28)  # one line per corner, one rollup: no word lines
        self.assertEqual(lines[0], "RESULT: ff/2.970V/-40C PASS (words=7 words_bad=0 unmeasured_bits=0 undefined_bits=0)")
        self.assertEqual(lines[-1], "RESULT: smoke = PASS over 27 corners " + ROLLUP)

    def test_words_prints_every_rebuilt_word_before_its_corner_line(self):
        code, lines = grade(stub_report(), words=True)
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 27 * 8 + 1)
        self.assertEqual(
            lines[:8],
            [
                "RESULT: ff/2.970V/-40C op3 [read A7] Q = 0xDEADBEEF expected 0xDEADBEEF undefined_bits=0 unmeasured_bits=0 PASS",
                "RESULT: ff/2.970V/-40C op4 [read 3C] Q = 0x12345678 expected 0x12345678 undefined_bits=0 unmeasured_bits=0 PASS",
                "RESULT: ff/2.970V/-40C op5 [masked write A7] Q = 0x12345678 expected 0x12345678 undefined_bits=0 unmeasured_bits=0 PASS",
                "RESULT: ff/2.970V/-40C op6 [read A7 after mask] Q = 0xFFFFBEEF expected 0xFFFFBEEF undefined_bits=0 unmeasured_bits=0 PASS",
                "RESULT: ff/2.970V/-40C op7 [read 3C neighbour] Q = 0x12345678 expected 0x12345678 undefined_bits=0 unmeasured_bits=0 PASS",
                "RESULT: ff/2.970V/-40C op8 [idle (CEN=1) no write] Q = 0x12345678 expected 0x12345678 undefined_bits=0 unmeasured_bits=0 PASS",
                "RESULT: ff/2.970V/-40C op9 [read A7 after idle] Q = 0xFFFFBEEF expected 0xFFFFBEEF undefined_bits=0 unmeasured_bits=0 PASS",
                "RESULT: ff/2.970V/-40C PASS (words=7 words_bad=0 unmeasured_bits=0 undefined_bits=0)",
            ],
        )
        self.assertEqual(lines[-1], "RESULT: smoke = PASS over 27 corners " + ROLLUP)

    def test_every_word_line_parses_to_the_expected_word(self):
        _, lines = grade(stub_report(), words=True)
        word_lines = [WORD_LINE.fullmatch(line) for line in lines if " op" in line]
        self.assertEqual(len(word_lines), 27 * 7)
        self.assertTrue(all(word_lines))
        for k, m in enumerate(word_lines):
            op = SAMPLED_OPS[k % 7]
            self.assertEqual((int(m.group(2)), m.group(3), m.group(5), m.group(8)), (op, smoke.OPS[op][0], f"{smoke.OPS[op][6]:08X}", "PASS"))

    def test_bad_word_shows_what_was_read_and_fails_its_corner(self):
        rep = stub_report()
        c = rep["corners"][13]
        probe(c, 6, 4)["value"] = c["supply_v"]["vvdd"]  # reads 1 where 0xFFFFBEEF has 0
        code, lines = grade(rep, words=True)
        self.assertEqual(code, 1)
        cid = c["corner_id"]
        self.assertIn(f"RESULT: {cid} op6 [read A7 after mask] Q = 0xFFFFBEFF expected 0xFFFFBEEF undefined_bits=0 unmeasured_bits=0 FAIL", lines)
        self.assertIn(f"RESULT: {cid} FAIL (words=7 words_bad=1 unmeasured_bits=0 undefined_bits=0)", lines)
        self.assertEqual(lines[-1], "RESULT: smoke = FAIL over 27 corners " + ROLLUP)

    def test_undefined_bit_fails_and_an_unmeasured_bit_opens_their_corners(self):
        rep = stub_report()
        bad, open_ = rep["corners"][5], rep["corners"][6]
        probe(bad, 3, 0)["value"] = bad["supply_v"]["vvdd"] / 2  # mid-rail: reads 0 where 0xDEADBEEF has 1
        probe(open_, 9, 31)["value"] = None  # no value: contributes 0, the corner is OPEN
        code, lines = grade(rep, words=True)
        self.assertEqual(code, 1)  # a FAIL outranks the OPEN rows
        self.assertIn(f"RESULT: {bad['corner_id']} op3 [read A7] Q = 0xDEADBEEE expected 0xDEADBEEF undefined_bits=1 unmeasured_bits=0 FAIL", lines)
        self.assertIn(f"RESULT: {bad['corner_id']} FAIL (words=7 words_bad=1 unmeasured_bits=0 undefined_bits=1)", lines)
        self.assertIn(f"RESULT: {open_['corner_id']} op9 [read A7 after idle] Q = 0x7FFFBEEF expected 0xFFFFBEEF undefined_bits=0 unmeasured_bits=1 OPEN", lines)
        self.assertIn(f"RESULT: {open_['corner_id']} OPEN (words=6 words_bad=0 unmeasured_bits=1 undefined_bits=0)", lines)
        self.assertEqual(lines[-1], "RESULT: smoke = FAIL over 27 corners (7 scheduled words per corner, 188 words, 6047 bit probes)")

    def test_single_missing_bit_reduces_observed_coverage(self):
        rep = stub_report()
        c = rep["corners"][2]
        probe(c, 4, 0)["value"] = None  # expected zero, still unmeasured
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        self.assertIn(f"RESULT: {c['corner_id']} OPEN (words=6 words_bad=0 unmeasured_bits=1 undefined_bits=0)", lines)
        self.assertEqual(lines[-1], "RESULT: smoke = OPEN over 27 corners (7 scheduled words per corner, 188 words, 6047 bit probes)")

    def test_corner_without_measurements_contributes_no_words_or_probes(self):
        rep = stub_report()
        c = rep["corners"][0]
        c["measurements"] = []
        code, lines = grade(rep, words=True)
        self.assertEqual(code, 2)
        for line in lines[:7]:
            self.assertEqual(WORD_LINE.fullmatch(line).groups()[-2:], ("32", "OPEN"))
        self.assertEqual(lines[7], f"RESULT: {c['corner_id']} OPEN (words=0 words_bad=0 unmeasured_bits=224 undefined_bits=0)")
        self.assertEqual(lines[-1], "RESULT: smoke = OPEN over 27 corners (7 scheduled words per corner, 182 words, 5824 bit probes)")

    def test_partial_word_with_a_measured_mismatch_still_fails(self):
        rep = stub_report()
        c = rep["corners"][0]
        probe(c, 3, 0)["value"] = None
        probe(c, 3, 1)["value"] = 0.0  # expected one
        code, lines = grade(rep, words=True)
        self.assertEqual(code, 2)
        self.assertIn(f"RESULT: {c['corner_id']} op3 [read A7] Q = 0xDEADBEEC expected 0xDEADBEEF undefined_bits=0 unmeasured_bits=1 FAIL", lines)
        self.assertEqual(lines[7], f"RESULT: {c['corner_id']} OPEN (words=6 words_bad=1 unmeasured_bits=1 undefined_bits=0)")


class CliTest(unittest.TestCase):
    def test_dash_words_flag_reaches_the_grader(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "klt-sim-report.json"
            path.write_text(json.dumps(stub_report()))
            for flags, n_lines in (([], 28), (["--words"], 27 * 8 + 1)):
                with self.subTest(flags=flags):
                    proc = subprocess.run(
                        [sys.executable, str(SMOKE_PY), "check-klt", str(path), *flags],
                        capture_output=True,
                        text=True,
                        cwd=REPO,
                        timeout=120,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertEqual(len(proc.stdout.splitlines()), n_lines)


class ArchivedReportRegradeTest(unittest.TestCase):
    """The committed October report of record 20261018-082302-37ba562: it
    holds exactly seven words per corner, and all seven match."""

    def test_report_holds_exactly_the_seven_words_per_corner(self):
        rep = archived()
        self.assertEqual((rep["status"], rep["corner_count"], rep["passed"], rep["failed"], rep["errored"]), ("pass", 27, 27, 0, 0))
        self.assertEqual(rep["coverage"]["measurements_declared"], 7 * 32)
        names = {f"q{b}_op{i}" for i in SAMPLED_OPS for b in range(32)}
        self.assertEqual(len(rep["corners"]), 27)
        for c in rep["corners"]:
            with self.subTest(corner=c["corner_id"]):
                self.assertEqual(len(c["measurements"]), 7 * 32)  # no probe outside the seven words, valued or not
                valued = [m["name"] for m in c["measurements"] if m["value"] is not None]
                self.assertEqual(len(valued), 7 * 32)
                self.assertEqual(set(valued), names)

    def test_every_corner_reads_the_expected_sequence(self):
        for c in archived()["corners"]:
            with self.subTest(corner=c["corner_id"]):
                rows = klt_bench.ops_words(c, smoke.OPS)
                self.assertEqual([(r["op"], r["got"]) for r in rows], list(zip(SAMPLED_OPS, EXPECTED_WORDS)))
                self.assertEqual([(r["undefined_bits"], r["unmeasured_bits"], r["bad"]) for r in rows], [(0, 0, False)] * 7)

    def test_check_klt_regrades_to_pass_with_seven_words_a_corner(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = smoke.check_klt(ARCHIVED, words=True)
        self.assertEqual(code, 0)
        lines = out.getvalue().splitlines()
        corner_lines = [line for line in lines if CORNER_LINE.fullmatch(line)]
        word_lines = [line for line in lines if WORD_LINE.fullmatch(line)]
        self.assertEqual((len(corner_lines), len(word_lines)), (27, 27 * 7))
        self.assertEqual(len(lines), 27 * 8 + 1)
        self.assertTrue(all(line.endswith(" PASS (words=7 words_bad=0 unmeasured_bits=0 undefined_bits=0)") for line in corner_lines))
        self.assertTrue(all(line.endswith(" undefined_bits=0 unmeasured_bits=0 PASS") for line in word_lines))
        self.assertEqual(lines[-1], "RESULT: smoke = PASS over 27 corners " + ROLLUP)


class SingleReconstructionTest(unittest.TestCase):
    """One reading per corner (#890): the word lines, the coverage counts and
    the verdict are all taken from the one `ops_words` pass, where before the
    verdict called `grade_ops_corner` and rebuilt every word a second time."""

    ONCE = 27 * len(SAMPLED)  # one reconstruction per sampled word per corner

    def test_each_sampled_word_is_rebuilt_once_whatever_the_flags(self):
        rep = stub_report()
        rep["corners"][3]["measurements"] = []  # nothing measured: still its seven rows
        probe(rep["corners"][4], 5, 0)["value"] = rep["corners"][4]["supply_v"]["vvdd"] / 2  # a FAIL corner
        probe(rep["corners"][5], 6, 1)["value"] = None  # an OPEN corner
        for words in (False, True):
            for full_sweep in (False, True):
                with self.subTest(words=words, full_sweep=full_sweep):
                    self.assertEqual(read_word_calls(rep, words=words, full_sweep=full_sweep), self.ONCE)

    def test_the_archived_report_is_rebuilt_once_too(self):
        for words in (False, True):
            with self.subTest(words=words):
                self.assertEqual(read_word_calls(archived(), words=words), self.ONCE)


def check_report(report, *options):
    return subprocess.run(
        [sys.executable, str(SMOKE_PY), "check-klt", *options, report],
        check=False,
        capture_output=True,
        text=True,
    )


class SmokeCoverageTest(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(ARCHIVED.read_text())["corners"]

    def check_rows(self, rows, *options):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            report.write_text(json.dumps({"corners": rows}))
            return check_report(report, *options)

    def test_recorded_full_sweep(self):
        result = check_report(ARCHIVED, "--full-sweep")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RESULT: smoke = PASS over 27 corners", result.stdout)

    def test_single_debug_corner(self):
        result = self.check_rows(self.rows[:1])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("RESULT: smoke = PASS over 1 corner", result.stdout)

    def test_empty_report_is_open_in_both_modes(self):
        for options in [(), ("--full-sweep",)]:
            with self.subTest(options=options):
                result = self.check_rows([], *options)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("RESULT: smoke = OPEN", result.stdout)

    def test_missing_corner(self):
        result = self.check_rows(self.rows[1:], "--full-sweep")
        self.assertEqual(result.returncode, 2)
        self.assertIn(f"{self.rows[0]['corner_id']} OPEN (missing", result.stdout)

    def test_duplicate_uses_measured_axes_even_with_a_unique_label(self):
        duplicate = dict(self.rows[1], corner_id="renamed copy")
        for replace in [True, False]:
            with self.subTest(replace=replace):
                rows = self.rows[1:] if replace else self.rows
                result = self.check_rows([*rows, duplicate], "--full-sweep")
                self.assertEqual(result.returncode, 2)
                self.assertIn(
                    f"{self.rows[1]['corner_id']} OPEN (duplicate", result.stdout
                )
                if replace:
                    self.assertIn(
                        f"{self.rows[0]['corner_id']} OPEN (missing", result.stdout
                    )

    def test_extra_off_grid_row_with_a_ratified_label(self):
        extra = dict(self.rows[0], temperature_c=42)
        result = self.check_rows([*self.rows, extra], "--full-sweep")
        self.assertEqual(result.returncode, 2)
        self.assertIn("ff/2.970V/42C OPEN (off-grid", result.stdout)

    def test_wrong_word_fails_in_both_modes(self):
        # Bit 0 of the first read (0xDEADBEEF) should be high.
        bit = next(m for m in self.rows[0]["measurements"] if m["name"] == "q0_op3")
        bit["value"] = 0
        for options in [(), ("--full-sweep",)]:
            with self.subTest(options=options):
                result = self.check_rows(self.rows, *options)
                self.assertEqual(result.returncode, 1)
                self.assertIn("RESULT: smoke = FAIL", result.stdout)


if __name__ == "__main__":
    unittest.main()
