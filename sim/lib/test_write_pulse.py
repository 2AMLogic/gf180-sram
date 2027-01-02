#!/usr/bin/env python3
"""Offline contract tests for sim/write-pulse/writepulse.py (#1006).

Reports here are synthetic; no fixture value is a measurement. Pinned: the two
clocks offered per corner come from the Liberty views and the layout-load sweep
record; gen-klt regenerates the committed decks and requests byte for byte; and
the grader's PASS / FAIL / OPEN rules.

Run: python3 sim/lib/test_write_pulse.py   (or via `npm run test`)
"""
from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from hashlib import sha256
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "write-pulse"))

from corner_matrix import corner_ids  # noqa: E402
import klt_bench  # noqa: E402
import writepulse as wp  # noqa: E402
import bl_load  # noqa: E402
import pulse  # noqa: E402
from record_markdown import RecordError, pulse_corner_rows, pulse_minimum, pulse_result_rows  # noqa: E402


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


def klt_report(tag, corners):
    """A synthetic report with the committed deck and DUT identity."""
    deck = wp.deck_name(tag)
    closure = [
        {"path": f"sim/write-pulse/testbench/{name}", "scope": "repo",
         "sha256": sha256((wp.TB_DIR / name).read_bytes()).hexdigest()}
        for name in (deck, wp.DUT_COPY)
    ]
    return {
        "netlist": {"path": closure[0]["path"], "scope": "repo"},
        "environment": {"netlist_sha256": closure[0]["sha256"], "netlist_closure": closure},
        "corners": corners,
    }


@contextmanager
def check_args(*reports):
    """The `check-klt` arguments for one temporary JSON file per report."""
    with tempfile.TemporaryDirectory() as d:
        args = ["check-klt"]
        for i, report in enumerate(reports):
            path = Path(d) / f"{i}.json"
            path.write_text(json.dumps(report))
            args.append(str(path))
        yield args


def check_reports(*reports):
    with check_args(*reports) as args:
        return subprocess.run([sys.executable, wp.__file__, *args], capture_output=True, text=True)


SWEEP_LABEL = "ss/2.970V/25C"
# That corner's row of the committed layout-load sweep record.
SWEEP_ROW = "| `ss/2.970V/25C` | 8 ns | `4:F 6:F 8:P 10:P 12:P 14:P` | 4 ns (grid floor) | `4:P 6:P 8:P 10:P` |"
# The widths and maps of the committed row above it (`ss/3.630V/-40C`) under
# this corner's label: every cell is valid, and the 6 ns high is a width this
# corner's own map records as failing.
SWEEP_ROW_6NS = "| `ss/2.970V/25C` | 6 ns | `4:F 6:P 8:P 10:P 12:P 14:P` | 4 ns (grid floor) | `4:P 6:P 8:P 10:P` |"
# name -> (the rows standing where SWEEP_ROW stood, the refusal after the
# record's name): tables that do not state each ratified corner once (#2590).
CORNER_ROW_FAULTS = {
    "8 ns then 6 ns": ((SWEEP_ROW, SWEEP_ROW_6NS), "`ss/2.970V/25C`: listed twice"),
    "6 ns then 8 ns": ((SWEEP_ROW_6NS, SWEEP_ROW), "`ss/2.970V/25C`: listed twice"),
    "identical duplicate": ((SWEEP_ROW, SWEEP_ROW), "`ss/2.970V/25C`: listed twice"),
    "extra corner": ((SWEEP_ROW, SWEEP_ROW.replace("`ss/", "`sf/")), "`sf/2.970V/25C`: not a ratified corner"),
    "missing row": ((), "no row for ss/2.970V/25C"),
}
SWEEP_HIGH_MAP = "4:F 6:F 8:P 10:P 12:P 14:P"
# name -> (the row standing where SWEEP_ROW stood, the refusal after the
# record's name): one row per corner, whose high minimum the high-axis map
# beside it does not bear out (#2701). The first is SWEEP_ROW with only its
# stated minimum moved to the 6 ns its map records as failing.
MAP_FAULTS = {
    "a width the map fails": (
        (SWEEP_ROW.replace("| 8 ns |", "| 6 ns |"),),
        f"`ss/2.970V/25C`: high width '6 ns' does not follow from its map '{SWEEP_HIGH_MAP}'",
    ),
    "a width the map both passes and fails": (
        (SWEEP_ROW.replace("8:P", "8:F 8:P"),),
        "`ss/2.970V/25C`: high width '8 ns' does not follow from its map '4:F 6:F 8:F 8:P 10:P 12:P 14:P'",
    ),
    "floor marker on a bracketed width": (
        (SWEEP_ROW.replace("| 8 ns |", "| 8 ns (grid floor) |"),),
        "`ss/2.970V/25C`: high width '8 ns (grid floor)' misstates the grid floor",
    ),
    "a map with an unmeasured width": (
        (SWEEP_ROW.replace("10:P 12:P", "10:O 12:P"),),
        "`ss/2.970V/25C`: cannot read the high width: '8 ns' / '4:F 6:F 8:P 10:O 12:P 14:P'",
    ),
}


@contextmanager
def sweep_record(*rows, replacing=SWEEP_ROW):
    """Point the write bench at a temporary copy of the committed layout-load
    sweep record in which `rows` stand where the row `replacing` stood, and
    yield the copy's path."""
    text = (wp.ROOT / wp.PULSE_RECORD_LAYOUT).read_text()
    line = replacing + "\n"
    if text.count(line) != 1:
        raise AssertionError(f"{wp.PULSE_RECORD_LAYOUT}: expected {replacing!r} once")
    with tempfile.TemporaryDirectory() as d:
        record = Path(d) / "widths.md"
        record.write_text(text.replace(line, "".join(row + "\n" for row in rows)))
        with mock.patch.object(wp, "PULSE_RECORD_LAYOUT", str(record)):
            yield record


class Clocks(unittest.TestCase):
    def test_two_clocks_at_every_corner(self):
        offered = wp.offered()
        self.assertEqual(len(offered), 27)
        for label, clocks in offered.items():
            self.assertEqual([s for s, _ in clocks], ["liberty", "high"], label)
            self.assertEqual(clocks[1][1][1], 10.0)
        self.assertEqual(offered["ss/2.970V/125C"], [("liberty", (10.0, 6.0)), ("high", (8.0, 10.0))])

    def test_variants_cover_each_offered_clock_once(self):
        self.assertEqual(sum(len(c) for _, c in wp.variants(wp.offered()).values()), 54)

    def test_write_cycles_and_rows(self):
        self.assertEqual(wp.WRITES, [(1, 41), (2, 15), (5, 41)])
        self.assertEqual(wp.nodes(41), ("xdut.xxrow.ph5", "xdut.xxrow.pl1", "xdut.wl41"))
        self.assertEqual(wp.nodes(15), ("xdut.xxrow.ph1", "xdut.xxrow.pl7", "xdut.wl15"))
        netlist = (LIB.parents[1] / "design/netlist/row_path.spice").read_text()
        for card in ("XXrow41 ph5 pl1 wl41 ", "XXrow15 ph1 pl7 wl15 "):
            self.assertIn(card, netlist)


class RecordedHighMinimum(unittest.TestCase):
    """The `high` clock is the minimum the sweep record states, read from the
    whole cell by the rule the clock-pattern and Liberty generators read it by
    (`record_markdown.PULSE_MIN`, #2455). Each record here is a temporary copy
    of the committed one with one cell of one row replaced."""

    LABEL = SWEEP_LABEL
    ROW = SWEEP_ROW

    @contextmanager
    def record_with(self, cell, replacement):
        row = self.ROW.replace(f"| {cell} |", f"| {replacement} |")
        self.assertNotEqual(row, self.ROW)
        with sweep_record(row) as record:
            yield record

    def refusal(self, record, cell):
        return f"{record}: `{self.LABEL}`: cannot read the high width: {cell!r}"

    def test_committed_row_offers_its_stated_high(self):
        self.assertEqual(wp.offered()[self.LABEL], [("liberty", (8.0, 4.0)), ("high", (8.0, 10.0))])
        # The sweep's floor marker follows the width it marks.
        self.assertEqual(wp.high_minimums()["ff/3.300V/-40C"], 4.0)

    def test_cell_that_states_no_minimum_is_refused(self):
        """`6 ns (OPEN)` used to read as 6 ns, a width the row's own map
        records as failing, and a bare `OPEN` raised AttributeError."""
        for cell in ("6 ns (OPEN)", "OPEN", ">= 14 ns", "8 ns (grid floor) (OPEN)", "8.5 ns", ""):
            with self.subTest(cell=cell), self.record_with("8 ns", cell) as record:
                for read in (wp.high_minimums, wp.offered):
                    with self.assertRaises(RecordError) as refused:
                        read()
                    self.assertEqual(str(refused.exception), self.refusal(record, cell))

    def test_grader_refuses_the_record(self):
        with self.record_with("8 ns", "6 ns (OPEN)") as record, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(wp.check_klt([]), 1)
        self.assertEqual(err.getvalue(), f"ERROR: {self.refusal(record, '6 ns (OPEN)')}\n")

    def test_low_cell_is_not_read(self):
        """The `high` clock runs with CLK low at 10 ns, so a low axis that
        states no minimum, or one its own map fails, does not withdraw it."""
        committed = wp.offered()
        for low in ("OPEN", ">= 10 ns"):
            with self.subTest(low=low), self.record_with("4 ns (grid floor)", low):
                self.assertEqual(wp.offered(), committed)
        for low_map in ("`4:F 6:P 8:P 10:P`", "`4:P 4:F 6:P 8:P 10:P`", "`4:O`", ""):
            with self.subTest(low_map=low_map), self.record_with("`4:P 6:P 8:P 10:P`", low_map):
                self.assertEqual(wp.offered(), committed)

    def test_minimum_the_high_map_does_not_bear_out_is_refused(self):
        """The stated high is held to the map beside it
        (`record_markdown.pulse_minimum`, #2701). `8 ns` rewritten as `6 ns`
        beside `6:F 8:P` used to offer 6 ns high / 10 ns low, and the grader
        and generator followed. Only the DUT copy is written first."""
        for name, (rows, reason) in MAP_FAULTS.items():
            with self.subTest(name), sweep_record(*rows) as record:
                refusal = f"{record}: {reason}"
                for read in (wp.high_minimums, wp.offered):
                    with self.assertRaises(RecordError) as refused:
                        read()
                    self.assertEqual(str(refused.exception), refusal)
                with redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(wp.check_klt([]), 1)
                self.assertEqual(err.getvalue(), f"ERROR: {refusal}\n")
                bench = record.parent / "bench"
                with self.assertRaisesRegex(RecordError, re.escape(refusal)):
                    wp.gen_all(bench / "testbench", bench / "requests")
                written = [p for p in bench.rglob("*") if p.is_file()]
                self.assertEqual(written, [bench / "testbench" / wp.DUT_COPY])

    def test_no_failed_point_of_the_committed_sweep_is_offered(self):
        """Each high width the committed record marks as failing, stated as
        its corner's minimum in a copy that changes nothing else: 25 at 4 ns
        and 5 at 6 ns, every one offered before #2701."""
        text = (wp.ROOT / wp.PULSE_RECORD_LAYOUT).read_text()
        failed = []
        for cells in pulse_result_rows(text, wp.PULSE_RECORD_LAYOUT):
            corner, high_map = cells[0], cells[2].strip("`")
            for width in re.findall(r"(\d+):F", high_map):
                stated = [corner, f"{width} ns", *cells[2:]]
                rows = (f"| {' | '.join(stated)} |", f"| {' | '.join(cells)} |")
                with self.subTest(corner=corner, width=width), sweep_record(rows[0], replacing=rows[1]) as record:
                    with self.assertRaises(RecordError) as refused:
                        wp.offered()
                    self.assertEqual(
                        str(refused.exception),
                        f"{record}: {corner}: high width '{width} ns' does not follow from its map {high_map!r}",
                    )
                failed.append(int(width))
        self.assertEqual(sorted(failed), [4] * 25 + [6] * 5)

    def test_pass_below_the_minimum_is_read_as_the_sweep_reads_it(self):
        """`grade-set` states the first pass above the last failure and
        notes a passing width below it, so that row offers its stated high."""
        with self.record_with(f"`{SWEEP_HIGH_MAP}`", "`4:P 6:F 8:P 10:P 12:P 14:P`"):
            self.assertEqual(wp.offered()[self.LABEL][1], ("high", (8.0, 10.0)))


class RecordedCornerRows(unittest.TestCase):
    """The `high` clock of a corner is read from that corner's one row
    (`record_markdown.pulse_corner_rows`, the check the clock-pattern bench
    reads the same table by, #2590). The write bench used to keep the last row
    it met for a label, so a second `ss/2.970V/25C` row stating 6 ns after the
    committed 8 ns one moved that corner's `high` clock to 6 ns high / 10 ns
    low, and the same two rows in the other order left it at 8 ns. Each record
    here is a temporary copy of the committed one."""

    def test_the_second_row_is_the_row_above_under_this_corners_label(self):
        text = (wp.ROOT / wp.PULSE_RECORD_LAYOUT).read_text()
        above = SWEEP_ROW_6NS.replace(SWEEP_LABEL, "ss/3.630V/-40C")
        self.assertIn(f"{above}\n{SWEEP_ROW}\n", text)
        self.assertEqual(SWEEP_ROW_6NS.count(SWEEP_LABEL), 1)

    def test_either_row_alone_is_read_as_written(self):
        """Both rows are valid on their own, so what is refused below is the
        table, not a cell."""
        for row, high in ((SWEEP_ROW, 8.0), (SWEEP_ROW_6NS, 6.0)):
            with self.subTest(high=high), sweep_record(row):
                self.assertEqual(wp.high_minimums()[SWEEP_LABEL], high)
                self.assertEqual(wp.offered()[SWEEP_LABEL][1], ("high", (high, 10.0)))
                self.assertEqual(len(wp.high_minimums()), 27)

    def test_a_table_not_stating_each_corner_once_is_refused(self):
        for name, (rows, reason) in CORNER_ROW_FAULTS.items():
            with self.subTest(name), sweep_record(*rows) as record:
                for read in (wp.high_minimums, wp.offered):
                    with self.assertRaises(RecordError) as refused:
                        read()
                    self.assertEqual(str(refused.exception), f"{record}: {reason}")

    def test_grader_refuses_the_table(self):
        """Exit 1 with the corner named and no verdict printed, for a report
        the committed record grades. A corner without a row used to leave the
        grader through an uncaught KeyError."""
        with check_args(klt_report("h06_l04", [corner()])) as args:
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(wp.main(args), 2)
            self.assertIn("RESULT: PASS=1 FAIL=0 OPEN=0 MISSING=53", out.getvalue())
            for name, (rows, reason) in CORNER_ROW_FAULTS.items():
                with self.subTest(name), sweep_record(*rows) as record:
                    out, err = io.StringIO(), io.StringIO()
                    with redirect_stdout(out), redirect_stderr(err):
                        self.assertEqual(wp.main(args), 1)
                    self.assertEqual(err.getvalue(), f"ERROR: {record}: {reason}\n")
                    self.assertEqual(out.getvalue(), "")

    def test_generation_writes_no_deck_or_request_from_a_refused_table(self):
        """Only the DUT copy, which no record decides, is written first."""
        for name, (rows, reason) in CORNER_ROW_FAULTS.items():
            with self.subTest(name), sweep_record(*rows) as record:
                bench = record.parent / "bench"
                with self.assertRaisesRegex(RecordError, re.escape(f"{record}: {reason}")):
                    wp.gen_all(bench / "testbench", bench / "requests")
                written = [p for p in bench.rglob("*") if p.is_file()]
                self.assertEqual(written, [bench / "testbench" / wp.DUT_COPY])

    def test_rows_are_joined_by_label_whatever_their_order(self):
        """The committed table read bottom to top offers the same clocks."""
        text = (wp.ROOT / wp.PULSE_RECORD_LAYOUT).read_text()
        lines = text.splitlines(keepends=True)
        first = next(i for i, line in enumerate(lines) if line.startswith("| Corner | min CLK high")) + 2
        table = slice(first, first + 27)
        self.assertTrue(all(line.startswith("| `") for line in lines[table]))
        self.assertFalse(lines[first + 27].startswith("|"))
        committed_highs, committed = wp.high_minimums(), wp.offered()
        lines[table] = lines[table][::-1]
        with tempfile.TemporaryDirectory() as d:
            record = Path(d) / "widths.md"
            record.write_text("".join(lines))
            with mock.patch.object(wp, "PULSE_RECORD_LAYOUT", str(record)):
                highs = wp.high_minimums()
                self.assertEqual(list(highs), list(committed_highs)[::-1])
                self.assertEqual(highs, committed_highs)
                self.assertEqual(list(wp.offered().items()), list(committed.items()))


class CornerRows(unittest.TestCase):
    """`record_markdown.pulse_corner_rows` on its own: the join both benches
    read the sweep's `Result` rows through (#2590)."""

    CORNERS = ("tt/3.300V/25C", "ss/2.970V/25C", "ff/3.630V/-40C")

    def rows(self, *labels):
        return [[label, "6 ns", "", "4 ns", ""] for label in labels]

    def test_each_row_is_returned_as_written_under_its_label(self):
        """In the record's order, with or without the record's backticks."""
        rows = self.rows("`ss/2.970V/25C`", "ff/3.630V/-40C", "`tt/3.300V/25C`")
        joined = pulse_corner_rows(rows, "record.md", self.CORNERS)
        self.assertEqual([corner for corner, _ in joined], ["ss/2.970V/25C", "ff/3.630V/-40C", "tt/3.300V/25C"])
        for (_, row), written in zip(joined, rows, strict=True):
            self.assertIs(row, written)
        self.assertEqual(rows[0][0], "`ss/2.970V/25C`")

    def test_refusals_quote_the_corner_cell_as_written(self):
        first, second, third = (f"`{c}`" for c in self.CORNERS)
        for name, labels, error in (
            ("repeated", (first, second, third, second), "record.md: `ss/2.970V/25C`: listed twice"),
            ("repeated, spelled without backticks", (first, second, "ss/2.970V/25C", third),
             "record.md: ss/2.970V/25C: listed twice"),
            ("repeated in place of another", (first, second, second), "record.md: `ss/2.970V/25C`: listed twice"),
            ("unknown", (first, second, third, "`sf/2.970V/25C`"), "record.md: `sf/2.970V/25C`: not a ratified corner"),
            ("unknown in place of another", (first, "`tt/3.301V/25C`", third),
             "record.md: `tt/3.301V/25C`: not a ratified corner"),
            ("empty cell", (first, second, third, ""), "record.md: : not a ratified corner"),
            ("missing", (second,), "record.md: no row for ff/3.630V/-40C, tt/3.300V/25C"),
            ("no rows", (), "record.md: no row for ff/3.630V/-40C, ss/2.970V/25C, tt/3.300V/25C"),
        ):
            with self.subTest(name), self.assertRaises(RecordError) as refused:
                pulse_corner_rows(self.rows(*labels), "record.md", self.CORNERS)
            self.assertEqual(str(refused.exception), error, name)

    def test_the_benchs_corners_are_read_not_consumed(self):
        """A bench passes the label map it selects corners with (#2424)."""
        for corners in (dict.fromkeys(self.CORNERS), list(self.CORNERS), iter(self.CORNERS)):
            with self.subTest(type(corners).__name__):
                joined = pulse_corner_rows(self.rows(*self.CORNERS), "record.md", corners)
                self.assertEqual([corner for corner, _ in joined], list(self.CORNERS))
        before = list(wp.CORNER_KEY_BY_LABEL.items())
        wp.high_minimums()
        with sweep_record(), self.assertRaises(RecordError):
            wp.high_minimums()
        self.assertEqual(list(wp.CORNER_KEY_BY_LABEL.items()), before)
        self.assertEqual(wp.variant_keys(wp.labels()), klt_bench.matrix_keys())


class StatedMinimum(unittest.TestCase):
    """`record_markdown.pulse_minimum` on its own: the check of a stated
    minimum against its pass/fail map that both benches and the Liberty
    generator share (#2701)."""

    WHERE = "record.md: `tt/3.300V/25C`"

    def read(self, cell, map_cell, **kwargs):
        return pulse_minimum(cell, map_cell, self.WHERE, "high", **kwargs)

    def test_a_minimum_its_map_bears_out_is_returned_with_its_floor_marker(self):
        for cell, map_cell, stated in (
            ("8 ns", "`4:F 6:F 8:P 10:P 12:P 14:P`", (8, False)),
            ("4 ns (grid floor)", "`4:P 6:P 8:P 10:P`", (4, True)),
            ("8 ns", "4:F 6:F 8:P 10:P", (8, False)),  # the map without its backticks
            ("8 ns", "`10:P 6:F 8:P 4:F 8:P`", (8, False)),  # in any order, a verdict repeated
            ("14 ns", "`12:F 14:P`", (14, False)),
            ("6 ns (grid floor)", "`6:P`", (6, True)),
        ):
            for monotonic in (False, True):
                with self.subTest(cell=cell, map_cell=map_cell, monotonic=monotonic):
                    self.assertEqual(self.read(cell, map_cell, monotonic=monotonic), stated)

    def test_a_cell_that_states_no_minimum_is_none_and_its_map_is_not_read(self):
        for cell in ("OPEN", ">= 14 ns", "6 ns (OPEN)", "8.5 ns", "8 ns ", "8 ns\n", "-8 ns", ""):
            for map_cell in ("`4:F 6:P`", "`4:F 6:O 8:P`", "not a map", ""):
                with self.subTest(cell=cell, map_cell=map_cell):
                    self.assertIsNone(self.read(cell, map_cell))

    def test_refusals_name_the_row_the_axis_and_the_cells(self):
        follow = "{where}: high width {cell!r} does not follow from its map {map!r}"
        floor = "{where}: high width {cell!r} misstates the grid floor"
        unread = "{where}: cannot read the high width: {cell!r} / {map!r}"
        for name, cell, map_text, error in (
            ("the width fails", "6 ns", "4:F 6:F 8:P 10:P", follow),
            ("a failure above the width", "6 ns", "4:F 6:P 8:F 10:P", follow),
            ("a shorter pass above the last failure", "10 ns", "4:F 6:F 8:P 10:P", follow),
            ("the width is not in the map", "7 ns", "4:F 6:F 8:P 10:P", follow),
            ("nothing passes", "8 ns", "4:F 6:F 8:F", follow),
            ("FAIL then PASS at the width", "8 ns", "4:F 6:F 8:F 8:P 10:P", follow),
            ("PASS then FAIL at the width", "8 ns", "4:F 6:F 8:P 8:F 10:P", follow),
            ("both verdicts below the width", "8 ns", "4:F 6:P 6:F 8:P 10:P", follow),
            ("both verdicts above the width", "8 ns", "4:F 6:F 8:P 10:F 10:P", follow),
            ("both verdicts at the floor width", "4 ns (grid floor)", "4:P 4:F 6:P", follow),
            ("floor marker on a bracketed width", "8 ns (grid floor)", "4:F 6:F 8:P 10:P", floor),
            ("no floor marker on the smallest width", "4 ns", "4:P 6:P 8:P 10:P", floor),
            ("an unmeasured width", "8 ns", "4:F 6:O 8:P", unread),
            ("a verdict spelled out", "8 ns", "4:FAIL 8:PASS", unread),
            ("two spaces", "8 ns", "4:F  8:P", unread),
            ("a trailing line break", "4 ns (grid floor)", "4:P\n", unread),
            ("no map", "8 ns", "", unread),
        ):
            for map_cell in (map_text, f"`{map_text}`"):
                with self.subTest(name, map_cell=map_cell), self.assertRaises(RecordError) as refused:
                    self.read(cell, map_cell)
                self.assertEqual(str(refused.exception), error.format(where=self.WHERE, cell=cell, map=map_text))
        with self.assertRaises(RecordError) as refused:
            pulse_minimum("4 ns", "`4:F 6:P`", "r.md: `c`", "low")
        self.assertEqual(str(refused.exception), "r.md: `c`: low width '4 ns' does not follow from its map '4:F 6:P'")

    def test_pass_below_the_minimum_is_refused_only_for_a_monotonic_reader(self):
        for cell, map_cell in (("8 ns", "`4:P 6:F 8:P 10:P`"), ("10 ns", "`4:F 6:P 8:F 10:P 12:P`")):
            with self.subTest(cell=cell):
                self.assertEqual(self.read(cell, map_cell), (int(cell.split()[0]), False))
                with self.assertRaises(RecordError) as refused:
                    self.read(cell, map_cell, monotonic=True)
                self.assertEqual(
                    str(refused.exception),
                    f"{self.WHERE}: high width {cell!r} does not follow from its map {map_cell.strip('`')!r}",
                )

    def test_the_minimum_is_the_one_the_sweep_folds_from_the_same_map(self):
        """Over every pass/fail map of the high grid, the only width read as
        a minimum is the passing one `pulse.py grade-set` names
        (`fold_axis`), whether it prints it bare or as its `>=` sentinel;
        where it names a failing width or `OPEN`, none is."""
        grid = [int(w) for w in pulse.CLK_HIGH_GRID]
        checked = 0
        for n in range(2 ** len(grid)):
            verdicts = {w: pulse.PASS if n >> i & 1 else pulse.FAIL for i, w in enumerate(grid)}
            display, note = pulse.fold_axis({float(w): v for w, v in verdicts.items()})
            named = display.removeprefix(">= ").removesuffix(" ns")
            folded = int(named) if named != pulse.OPEN and verdicts[int(named)] == pulse.PASS else None
            map_cell = "`" + " ".join(f"{w}:{v[0]}" for w, v in verdicts.items()) + "`"
            island = "pass island" in note
            for width in grid:
                cell = f"{width} ns" + (" (grid floor)" if width == grid[0] else "")
                for monotonic in (False, True):
                    try:
                        got = self.read(cell, map_cell, monotonic=monotonic)
                    except RecordError:
                        got = None
                    want = (width, width == grid[0]) if width == folded and not (monotonic and island) else None
                    self.assertEqual(got, want, (cell, map_cell, monotonic))
                    checked += 1
        self.assertEqual(checked, 64 * 6 * 2)


class Selection(unittest.TestCase):
    """`variant_keys` selects from the label map built on import (#2424)."""

    def test_map_is_the_shared_label_correspondence(self):
        self.assertEqual(list(wp.CORNER_KEY_BY_LABEL.items()), list(klt_bench.matrix_label_keys().items()))

    def test_selection_is_in_matrix_order_without_unknown_or_repeated_labels(self):
        keys, labels = klt_bench.matrix_keys(), wp.labels()
        self.assertEqual(wp.variant_keys(labels), keys)
        self.assertEqual(wp.variant_keys(labels[::-1]), keys)
        # Off-grid labels name no matrix key, so they select nothing.
        picked = [labels[20], "tt/3.301V/25C", labels[3], "tt/3.300V/25.75C", labels[20], "other"]
        self.assertEqual(wp.variant_keys(picked), [keys[3], keys[20]])
        self.assertEqual(wp.variant_keys([]), [])

    def test_each_selection_is_a_new_list(self):
        labels = wp.labels()
        wp.variant_keys(labels).clear()
        self.assertEqual(wp.variant_keys(labels), klt_bench.matrix_keys())

    def test_selecting_formats_no_label(self):
        keys, labels = klt_bench.matrix_keys(), wp.labels()
        with mock.patch.object(wp, "report_label", wraps=wp.report_label) as spell, \
                mock.patch.object(klt_bench, "report_label", wraps=klt_bench.report_label) as shared, \
                mock.patch.object(klt_bench, "matrix_key_ids", wraps=klt_bench.matrix_key_ids) as matrix:
            self.assertEqual(wp.variant_keys(labels[5:8]), keys[5:8])
        for rebuilt in (spell, shared, matrix):
            rebuilt.assert_not_called()


class Generated(unittest.TestCase):
    def test_committed_decks_and_requests_regenerate(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(bl_load, "LOAD_JSON", wraps=bl_load.LOAD_JSON) as source, \
                    mock.patch.object(wp, "timing", wraps=wp.timing) as schedule:
                written = wp.gen_all(Path(d) / "testbench", Path(d) / "requests")
            source.read_bytes.assert_called_once_with()
            self.assertEqual([c.args for c in schedule.call_args_list],
                             [pair for pair, _ in wp.variants(wp.offered()).values()])
            for path in written:
                committed = wp.HERE / path.relative_to(d)
                self.assertEqual(path.read_bytes(), committed.read_bytes(), committed)

    def simulate(self, waves, selects=None):
        """Run the generated probes and measurement cards in ngspice on ideal
        node waveforms (row -> PWL, VDD = 1 V) and grade the result at 6/4 ns.
        The select input stays high unless given a separate waveform.
        Returns (crossing times, missing card names, grade)."""
        selects = selects or {}
        lines = ["Ideal write-pulse waveforms", "Vdd vdd 0 1"]
        for row, wave in waves.items():
            ph, pl, wl = wp.nodes(row)
            select = f"PWL({selects[row]})" if row in selects else "1"
            lines.extend((f"Vph{row} {ph} 0 PWL({wave})",
                          f"Vpl{row} {pl} 0 {select}",
                          f"Vwl{row} {wl} 0 PWL({wave})"))
        lines.extend(wp.tail())
        lines.append(".tran 0.02n 65n")
        cards = wp.pulse_measures(wp.write_windows(6, 4))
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
    def test_late_select_shortens_driver_input_overlap(self):
        # ph is high for 3 ns. pl crosses 50% at 17.95 ns and stays high,
        # leaving only 1.10 ns through the fall of ph at 19.05 ns.
        times, missing, result = self.simulate({
            41: "0 0 16n 0 16.1n 1 19n 1 19.1n 0 56n 0 57n 1 60n 1 61n 0",
            15: "0 0 26n 0 27n 1 30n 1 31n 0",
        }, selects={41: "0 0 17.9n 0 18n 1 65n 1"})
        self.assertEqual(missing, set())
        self.assertAlmostEqual(float(times["rise_drv50_op1"]) * 1e9, 17.950, places=3)
        self.assertAlmostEqual(float(times["fall_drv50_op1"]) * 1e9, 19.050, places=3)
        self.assertAlmostEqual(result["drv50"], 1.100, places=3)
        self.assertAlmostEqual(result["wl50"], 3.000, places=3)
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

    def test_cli_refuses_old_deck_with_same_filename(self):
        report = klt_report("h06_l04", [corner()])
        control = check_reports(report)
        self.assertEqual(control.returncode, 2, control.stderr)
        self.assertIn("RESULT: PASS=1 FAIL=0 OPEN=0 MISSING=53", control.stdout)

        # The 0/1 comparator deck at 441ef6d had the same variant filename.
        old_digest = "ac3a30500a6f53c61b75e5ba68b529dd942a7d9352926e4b5bb42621a03c7683"
        env = report["environment"]
        env["netlist_sha256"] = env["netlist_closure"][0]["sha256"] = old_digest
        run = check_reports(report)
        self.assertEqual(run.returncode, 1)
        self.assertIn("tb_wrpulse_h06_l04.klt.spice: missing or mismatched environment.netlist_sha256",
                      run.stderr)
        self.assertEqual(run.stdout, "")

    def test_missing_or_mismatched_netlist_evidence_is_refused(self):
        report = klt_report("h06_l04", [corner()])
        env = report["environment"]
        closure = env["netlist_closure"]
        deck, dut = closure
        for unbound, reason in (
            ({}, "netlist_sha256"),
            ({"netlist_sha256": deck["sha256"]}, "netlist_closure"),
            ({**env, "netlist_closure": [dut]}, wp.deck_name("h06_l04")),
            ({**env, "netlist_closure": [deck]}, wp.DUT_COPY),
            ({**env, "netlist_closure": [deck, {**dut, "sha256": "0" * 64}]}, wp.DUT_COPY),
            ({**env, "netlist_closure": closure + [dut]}, wp.DUT_COPY),
        ):
            with self.subTest(environment=unbound):
                with self.assertRaisesRegex(ValueError, re.escape(reason)):
                    wp.fold([{**report, "environment": unbound}])

    def full_report_set(self):
        return {
            tag: klt_report(tag, [corner(high, low, label=label) for label in labels])
            for tag, ((high, low), labels) in wp.variants(wp.offered()).items()
        }

    def test_fold_reads_each_clock_source_and_netlist_file_once(self):
        reports = self.full_report_set()
        with mock.patch.object(wp, "liberty_pair", wraps=wp.liberty_pair) as liberty, \
                mock.patch.object(wp, "high_minimums", wraps=wp.high_minimums) as sweep, \
                mock.patch.object(Path, "read_bytes", autospec=True, side_effect=Path.read_bytes) as reads:
            result = wp.fold(reports.values())
        self.assertEqual([c.args[0] for c in liberty.call_args_list], corner_ids())
        self.assertEqual(sweep.call_count, 1)
        bodies = [wp.TB_DIR / wp.deck_name(tag) for tag in reports]
        paths_read = [call.args[0] for call in reads.call_args_list]
        self.assertCountEqual([p for p in paths_read if p.parent == wp.TB_DIR], [wp.TB_DIR / wp.DUT_COPY, *bodies])
        self.assertEqual(list(result), [(label, src) for label in wp.labels() for src in ("liberty", "high")])
        self.assertEqual({r["status"] for r in result.values()}, {wp.PASS})

    def test_fold_builds_windows_once_per_collected_clock_pair(self):
        reports = self.full_report_set()
        pairs = [pair for pair, _ in wp.variants(wp.offered()).values()]
        partial = {tag: reports[tag] for tag in ("h06_l04", "h10_l06")}
        for collected, expected in (
            (reports, pairs),
            (partial, [(6.0, 4.0), (10.0, 6.0)]),
            ({}, []),
        ):
            with self.subTest(reports=list(collected)), \
                    mock.patch.object(wp, "write_windows", wraps=wp.write_windows) as windows:
                wp.fold(list(collected.values()))
                self.assertCountEqual([c.args for c in windows.call_args_list], expected)

    def test_missing_closure_is_refused_before_reading_the_dut(self):
        tag = "h06_l04"
        report = klt_report(tag, [corner()])
        del report["environment"]["netlist_closure"]
        with tempfile.TemporaryDirectory() as d:
            shutil.copy(wp.TB_DIR / wp.deck_name(tag), d)
            with mock.patch.object(wp, "TB_DIR", Path(d)), \
                    self.assertRaisesRegex(ValueError, "missing or invalid environment.netlist_closure"):
                wp.fold([report])

    def test_dut_change_between_reports_applies_to_the_next_fold(self):
        with tempfile.TemporaryDirectory() as d:
            bench = shutil.copytree(wp.TB_DIR, Path(d) / "testbench")
            with mock.patch.object(wp, "TB_DIR", bench):
                def changing_reports():
                    yield klt_report("h10_l06", [])
                    (bench / wp.DUT_COPY).write_bytes(b"* revised test DUT\n")
                    yield klt_report("h06_l04", [corner()])

                error = (f"{wp.deck_name('h06_l04')}: missing, ambiguous or mismatched "
                         f"netlist closure entry for {wp.DUT_COPY}")
                with self.assertRaisesRegex(ValueError, re.escape(error)):
                    wp.fold(changing_reports())
                result = wp.fold([klt_report("h06_l04", [corner()])])
                self.assertEqual(result["tt/3.300V/-40C", "liberty"]["status"], wp.PASS)

    def test_fold_indexes_each_passing_corner_once(self):
        reports = self.full_report_set()
        total = sum(len(r["corners"]) for r in reports.values())
        expected = wp.fold(list(reports.values()))
        probed, skipped = reports["h06_l04"]["corners"][0], reports["h10_l06"]["corners"][0]
        # A repeated Q sample and a malformed width sample are both unmeasured.
        samples = {m["name"]: m for m in probed["measurements"]}
        probed["measurements"].append(dict(samples["q0_op3"]))
        samples["rise_wl90_op1"]["value"] = "not a number"
        skipped["status"] = "inconclusive"

        reader = mock.Mock(wraps=klt_bench.measurement_values)
        with mock.patch.object(klt_bench, "measurement_values", reader), \
                mock.patch.object(wp, "measurement_values", reader):
            result = wp.fold(list(reports.values()))

        self.assertEqual(total, 54)
        self.assertEqual(reader.call_count, total - 1)
        self.assertNotIn(skipped, [c.args[0] for c in reader.call_args_list])
        changed = {k: r for k, r in result.items() if r != expected[k]}
        self.assertEqual(len(changed), 2, changed)
        duplicated = next(r for r in changed.values() if r["klt_status"] == "pass")
        inconclusive = next(r for r in changed.values() if r["klt_status"] == "inconclusive")
        self.assertEqual(duplicated["status"], wp.OPEN)
        self.assertIsNone(duplicated["wl90"])
        self.assertEqual((duplicated["drv50"], duplicated["wl50"]), (3.0, 3.0))
        self.assertEqual(inconclusive["status"], wp.OPEN)
        self.assertIsNone(inconclusive["drv50"])

    def assert_refused(self, reports, message):
        """`main` reads the report files in this process and refuses them."""
        out, err = io.StringIO(), io.StringIO()
        with check_args(*reports.values()) as args, redirect_stdout(out), redirect_stderr(err):
            code = wp.main(args)
        self.assertEqual(code, 1, out.getvalue())
        self.assertIn(message, err.getvalue())
        self.assertEqual(out.getvalue(), "")

    def test_cli_refuses_replaced_circuit_with_matching_source_hashes(self):
        for key, value in (
            ("netlist_overrides", {"subckt": [{"name": "sram_256x32", "replacement_sha256": "0" * 64}]}),
            ("stimulus", {"signals": []}),
        ):
            with self.subTest(key=key):
                reports = self.full_report_set()
                reports["h10_l06"]["environment"][key] = value
                self.assert_refused(reports, f"environment.{key} replaces part of the committed circuit")

    def test_cli_refuses_corner_rows_that_do_not_match_their_label(self):
        cold, room = "tt/3.300V/-40C", "tt/3.300V/25C"
        reports = self.full_report_set()
        rows = reports["h06_l04"]["corners"]
        at = {row["corner_id"]: i for i, row in enumerate(rows)}
        # The -40 C row relabelled as 25 C, in place of the 25 C row.
        rows[at[room]] = {**rows[at[cold]], "corner_id": room}
        self.assert_refused(reports, f"corner_id {room} labels a row measured at {cold}")

    def test_cli_refuses_one_physical_corner_twice(self):
        reports = self.full_report_set()
        rows = reports["h06_l04"]["corners"]
        rows.append({**rows[0], "corner_id": "other"})
        self.assert_refused(reports, "corner_id other labels a row measured at")

    def test_cli_refuses_repeated_corner_id_before_variant_validation(self):
        tag, label = "h06_l04", "tt/3.300V/-40C"
        row = corner(label=label)
        off_variant = corner(label="tt/3.300V/85C")
        report = klt_report(tag, [off_variant, row, row])
        self.assert_refused({tag: report}, f"{tag}: corner {label} appears 2 times in one report")

    def test_cli_refuses_a_corner_outside_the_variant(self):
        reports = self.full_report_set()
        reports["h06_l04"]["corners"].append(corner(label="tt/3.300V/85C"))
        self.assert_refused(reports, "tt/3.300V/85C is not a corner of this variant")

    def test_inconclusive_corner_in_full_cli_report_set(self):
        reports = self.full_report_set()
        slow = next(row for row in reports["h10_l06"]["corners"] if row["corner_id"] == "ss/2.970V/125C")
        slow["status"] = "inconclusive"
        run = check_reports(*reports.values())
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertRegex(run.stdout, r"ss/2\.970V/125C liberty clk=10/6 OPEN .*klt_status=inconclusive")
        self.assertEqual(run.stdout.splitlines()[-1], "RESULT: PASS=53 FAIL=0 OPEN=1 MISSING=0")


if __name__ == "__main__":
    unittest.main()
