#!/usr/bin/env python3
"""Offline tests for sim/write-pulse/writepulse.py (#1006) and for the two
checks in sim/lib/record_markdown.py that it reads the clock sweep through.

Reports and waveforms here are synthetic; no value is a measurement. The
ngspice tests are skipped where ngspice is not installed.

Run: python3 sim/lib/test_write_pulse.py   (or via `npm run test`)
"""
from __future__ import annotations

import itertools
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "write-pulse"))

import writepulse as wp  # noqa: E402  (first: it puts the two benches below on the path)
import bl_load  # noqa: E402
import pulse  # noqa: E402
from record_markdown import RecordError, pulse_corner_rows, pulse_minimum  # noqa: E402

# The ratified matrix in order, as `klt sim` names its corners.
LABELS = [f"{p}/{v}0V/{t}C" for p in ("ff", "tt", "ss") for t in (-40, 25, 125) for v in ("2.97", "3.30", "3.63")]
COLD, ROOM = "tt/3.300V/-40C", "tt/3.300V/25C"
PROBES = ("drv10", "drv50", "drv90", "wl10", "wl50", "wl90")
TAG, DECK = "h06_l04", "tb_wrpulse_h06_l04.klt.spice"
SWEEP = (wp.ROOT / wp.PULSE_RECORD_LAYOUT).read_text()
SWEEP_LABEL = "ss/2.970V/25C"
MAP = "4:F 6:F 8:P 10:P 12:P 14:P"


def sweep_row(high="8 ns", high_map=MAP, low="4 ns (grid floor)", low_map="4:P 6:P 8:P 10:P", label=SWEEP_LABEL):
    """A row of the sweep record; by default SWEEP_LABEL's committed row."""
    return f"| `{label}` | {high} | `{high_map}` | {low} | `{low_map}` |\n"


SWEEP_ROW_6NS = sweep_row("6 ns", "4:F 6:P 8:P 10:P 12:P 14:P")
# (rows standing where SWEEP_LABEL's row stood, the refusal after the record's name).
# test_delivered_margin_mc.py stages and folds against the same records.
SWEEP_FAULTS = [
    ((sweep_row(), SWEEP_ROW_6NS), f"`{SWEEP_LABEL}`: listed twice"),
    ((SWEEP_ROW_6NS, sweep_row()), f"`{SWEEP_LABEL}`: listed twice"),
    ((sweep_row(), sweep_row()), f"`{SWEEP_LABEL}`: listed twice"),
    ((sweep_row(), sweep_row(label="sf/2.970V/25C")), "`sf/2.970V/25C`: not a ratified corner"),
    ((), f"no row for {SWEEP_LABEL}"),
    ((sweep_row("6 ns"),), f"`{SWEEP_LABEL}`: high width '6 ns' does not follow from its map '{MAP}'"),
    ((sweep_row("8 ns (grid floor)"),), f"`{SWEEP_LABEL}`: high width '8 ns (grid floor)' misstates the grid floor"),
    ((sweep_row(high_map="4:F 8:O"),), f"`{SWEEP_LABEL}`: cannot read the high width: '8 ns' / '4:F 8:O'"),
    *(((sweep_row(cell),), f"`{SWEEP_LABEL}`: cannot read the high width: {cell!r}") for cell in ("6 ns (OPEN)", "OPEN", ">= 14 ns", "")),
]


@contextmanager
def sweep_record(*rows, text=SWEEP):
    """The bench reading a copy of the sweep record with `rows` standing where
    SWEEP_LABEL's row stood; yields the copy's path."""
    if text.count(sweep_row()) != 1:
        raise AssertionError(f"{wp.PULSE_RECORD_LAYOUT}: expected {sweep_row()!r} once")
    with tempfile.TemporaryDirectory() as d:
        path = Path(d, "widths.md")
        path.write_text(text.replace(sweep_row(), "".join(rows)))
        with mock.patch.object(wp, "PULSE_RECORD_LAYOUT", str(path)):
            yield path


def corner(high=6, low=4, label=COLD, drv=3.0, status="pass"):
    """A report row with matching Q samples and one pulse per write: `drv` ns
    wide at the driver and 3 ns at the wordline, 0.4 ns more at 10 % and less at 90 %."""
    process, supply, temp = label.split("/")
    vdd = float(supply[:-1])
    values = {f"q{b}_op{i}": vdd * (op[6] >> b & 1) for i, op in enumerate(wp.OPS) if op[6] is not None for b in range(32)}
    for i in (1, 2, 5):
        start = wp.FIRST_EDGE + i * (high + low) + 1
        for (kind, width), (level, edge) in itertools.product((("drv", drv), ("wl", 3.0)), ((10, -0.2), (50, 0), (90, 0.2))):
            values[f"rise_{kind}{level}_op{i}"] = (start + edge) / 1e9
            values[f"fall_{kind}{level}_op{i}"] = (start + width - edge) / 1e9
    return {"corner_id": label, "process": process, "temperature_c": int(temp[:-1]), "supply_v": {"vvdd": vdd},
            "status": status, "measurements": [{"name": n, "value": v} for n, v in values.items()]}


def edited(row, **values):
    """`row` with the named measurements replaced."""
    return {**row, "measurements": [{**m, "value": values.get(m["name"], m["value"])} for m in row["measurements"]]}


def report(tag=TAG, corners=()):
    """A report carrying the identity of the committed deck and DUT."""
    names = (f"tb_wrpulse_{tag}.klt.spice", "sram_256x32.noarray.spice")
    closure = [{"path": f"testbench/{n}", "sha256": sha256((wp.TB_DIR / n).read_bytes()).hexdigest()} for n in names]
    return {"netlist": {"path": closure[0]["path"]}, "corners": list(corners),
            "environment": {"netlist_sha256": closure[0]["sha256"], "netlist_closure": closure}}


def all_reports():
    return {tag: report(tag, [corner(*pair, label) for label in labels])
            for tag, (pair, labels) in wp.variants(wp.offered()).items()}


def check(*reports):
    """`check-klt` on one file per report: (exit code, stdout, stderr)."""
    out, err = StringIO(), StringIO()
    with tempfile.TemporaryDirectory() as d, redirect_stdout(out), redirect_stderr(err):
        paths = [Path(d, f"{i}.json") for i in range(len(reports))]
        for path, rep in zip(paths, reports):
            path.write_text(json.dumps(rep))
        code = wp.main(["check-klt", *map(str, paths)])
    return code, out.getvalue(), err.getvalue()


class Clocks(unittest.TestCase):
    def test_each_corner_offers_its_liberty_pair_and_its_high_minimum(self):
        offered = wp.offered()
        self.assertEqual(list(offered), LABELS)
        self.assertEqual({tuple(src for src, _ in clocks) for clocks in offered.values()}, {("liberty", "high")})
        self.assertEqual(offered["ss/2.970V/125C"], [("liberty", (10.0, 6.0)), ("high", (8.0, 10.0))])
        self.assertEqual(offered["ff/3.300V/-40C"][1], ("high", (4.0, 10.0)))  # marked "(grid floor)"

    def test_a_view_without_exactly_one_pulse_width_group_is_refused(self):
        cid = "tt_25c_3.30v"
        name = f"sram_256x32__{wp.liberty_corner(cid)}.lib"
        for copies in (0, 2):
            with self.subTest(copies=copies), tempfile.TemporaryDirectory() as d:
                Path(d, name).write_text((wp.LIB_DIR / name).read_text() * copies)
                with mock.patch.object(wp, "LIB_DIR", Path(d)), self.assertRaises(ValueError) as refused:
                    wp.liberty_pair(cid)
                self.assertEqual(str(refused.exception), f"{cid}: expected one min_pulse_width group, found {copies}")

    def test_probes_sit_on_the_rows_the_writes_select(self):
        self.assertEqual(wp.WRITES, [(1, 41), (2, 15), (5, 41)])
        netlist = (wp.ROOT / "design/netlist/row_path.spice").read_text()
        for row, ph, pl in ((41, "ph5", "pl1"), (15, "ph1", "pl7")):
            self.assertEqual(wp.nodes(row), (f"xdut.xxrow.{ph}", f"xdut.xxrow.{pl}", f"xdut.wl{row}"))
            self.assertIn(f"XXrow{row} {ph} {pl} wl{row} ", netlist)

    def test_corners_are_selected_in_matrix_order_once_each(self):
        picked = [LABELS[20], "tt/3.301V/25C", LABELS[3], "other", LABELS[20]]
        self.assertEqual([wp.report_label(*key) for key in wp.variant_keys(picked)], [LABELS[3], LABELS[20]])
        self.assertEqual(wp.labels(), LABELS)


class SweepRecord(unittest.TestCase):
    """The `high` clock comes from the sweep record, or the record is refused."""

    def test_an_unusable_record_offers_grades_and_generates_nothing(self):
        graded = report(corners=[corner()])
        self.assertEqual(check(graded)[0], 2)
        for rows, reason in SWEEP_FAULTS:
            with self.subTest(reason), sweep_record(*rows) as path:
                self.assertEqual(check(graded), (1, "", f"ERROR: {path}: {reason}\n"))
                bench = path.parent / "bench"
                with self.assertRaises(RecordError):
                    wp.gen_all(bench / "testbench", bench / "requests")
                self.assertEqual([p.name for p in bench.rglob("*.*")], ["sram_256x32.noarray.spice"])

    def test_row_order_the_low_axis_and_a_pass_below_the_minimum_change_nothing(self):
        rows = re.findall(r"^\| `.+/.+/.+` \| \d+ ns.*\n", SWEEP, re.M)
        self.assertEqual(len(rows), 27)
        text = SWEEP.replace("".join(rows), "".join(rows[::-1]))
        self.assertNotEqual(text, SWEEP)
        committed = wp.offered()
        for row in (sweep_row(), sweep_row(high_map="4:P 6:F 8:P", low="OPEN", low_map="4:O")):
            with self.subTest(row), sweep_record(row, text=text):
                self.assertEqual(list(wp.offered().items()), list(committed.items()))


class SharedReaders(unittest.TestCase):
    """`pulse_corner_rows` and `pulse_minimum`, which the clock-pattern bench
    also reads the sweep through. The Liberty generator uses the second."""

    def test_corner_rows(self):
        a, b, c = "tt/3.300V/25C", "ss/2.970V/25C", "ff/3.630V/-40C"
        rows = [[f"`{b}`", "6 ns"], [c, "4 ns"], [f"`{a}`", "8 ns"]]
        self.assertEqual(pulse_corner_rows(rows, "r.md", iter((a, b, c))), list(zip((b, c, a), rows)))
        for cells, reason in (
            ((a, f"`{b}`", c, f"`{b}`"), f"`{b}`: listed twice"),
            ((a, f"`{b}`", b), f"{b}: listed twice"),
            ((a, "`tt/3.301V/25C`", c), "`tt/3.301V/25C`: not a ratified corner"),
            ((a, b, c, ""), ": not a ratified corner"),
            ((b,), f"no row for {c}, {a}"),
        ):
            with self.subTest(cells), self.assertRaises(RecordError) as refused:
                pulse_corner_rows([[cell] for cell in cells], "r.md", (a, b, c))
            self.assertEqual(str(refused.exception), f"r.md: {reason}")

    def test_a_stated_minimum(self):
        unread, follow, floor = "cannot read", "does not follow from its map", "misstates the grid floor"
        for cell, map_text, want in (
            ("8 ns", MAP, (8, False)),
            ("8 ns", "10:P 6:F 8:P 4:F 8:P", (8, False)),  # any order, a verdict repeated
            ("6 ns (grid floor)", "6:P", (6, True)),
            *((cell, "not a map", None) for cell in ("OPEN", ">= 14 ns", "6 ns (OPEN)", "8.5 ns", "8 ns\n", "-8 ns", "")),
            ("7 ns", MAP, follow),
            ("8 ns", "4:F 6:F 8:F 8:P 10:P", follow),
            ("8 ns", "4:F 6:P 6:F 8:P 10:P", follow),
            ("8 ns", "4:F 6:F 8:P 10:F 10:P", follow),
            ("4 ns (grid floor)", "4:P 4:F 6:P", follow),
            ("8 ns (grid floor)", MAP, floor),
            ("4 ns", "4:P 6:P", floor),
            *(("8 ns", text, unread) for text in ("", "4:F 6:O 8:P", "4:FAIL 8:PASS", "4:F  8:P", "8:P\n")),
        ):
            for map_cell in (map_text, f"`{map_text}`"):
                with self.subTest(cell=cell, map_cell=map_cell):
                    if not isinstance(want, str):
                        self.assertEqual(pulse_minimum(cell, map_cell, "r.md: c", "low"), want)
                        continue
                    with self.assertRaises(RecordError) as refused:
                        pulse_minimum(cell, map_cell, "r.md: c", "low")
                    tail = {unread: f"cannot read the low width: {cell!r} / {map_text!r}",
                            follow: f"low width {cell!r} {follow} {map_text!r}", floor: f"low width {cell!r} {floor}"}
                    self.assertEqual(str(refused.exception), f"r.md: c: {tail[want]}")

    def test_the_minimum_is_the_one_the_sweep_folds_from_the_same_map(self):
        """Every pass/fail map of the high grid, against `pulse.fold_axis`."""
        grid = [int(w) for w in pulse.CLK_HIGH_GRID]
        for verdicts in itertools.product((pulse.PASS, pulse.FAIL), repeat=len(grid)):
            seen = dict(zip(grid, verdicts))
            display, note = pulse.fold_axis({float(w): v for w, v in seen.items()})
            # `>= N ns` names the largest width, which may itself have failed.
            folded = next((w for w in grid if seen[w] == pulse.PASS and display in (f"{w} ns", f">= {w} ns")), None)
            for width, monotonic in itertools.product(grid, (False, True)):
                cell = f"{width} ns" + " (grid floor)" * (width == grid[0])
                try:
                    got = pulse_minimum(cell, " ".join(f"{w}:{v[0]}" for w, v in seen.items()), "", "high", monotonic=monotonic)
                except RecordError:
                    got = None
                want = (width, width == grid[0]) if width == folded and not (monotonic and "island" in note) else None
                self.assertEqual(got, want, (cell, seen, monotonic))


class Generated(unittest.TestCase):
    def test_every_committed_file_regenerates_from_one_read_of_the_load(self):
        with tempfile.TemporaryDirectory() as d:
            for _ in range(2):  # the second run replaces the files of the first
                with mock.patch.object(bl_load, "LOAD_JSON", wraps=bl_load.LOAD_JSON) as load:
                    written = [p.relative_to(d) for p in wp.gen_all(Path(d, "new/testbench"), Path(d, "new/requests"))]
                load.read_bytes.assert_called_once_with()
            files = [p.relative_to("new") for p in written]
            self.assertEqual([f for f in files if Path(d, "new", f).read_bytes() != (wp.HERE / f).read_bytes()], [])
        committed = [p.relative_to(wp.HERE) for p in wp.HERE.glob("*/*wrpulse_*")]
        self.assertCountEqual(files, [Path("testbench/sram_256x32.noarray.spice"), *committed])
        self.assertEqual(wp.gen_all.__defaults__, (wp.HERE / "testbench", wp.HERE / "requests"))
        out = StringIO()
        with mock.patch.object(wp, "gen_all", return_value=files), redirect_stdout(out):
            self.assertEqual(wp.main(["gen-klt"]), 0)
        self.assertEqual(out.getvalue().split(), [str(f) for f in files])

    @unittest.skipUnless(shutil.which("ngspice"), "ngspice is unavailable")
    def test_probes_time_the_pulse_in_ngspice(self):
        """The generated cards on ideal waveforms, VDD = 1 V, clock 6/4 ns.
        Op 1 writes row 41 at 15-25 ns; its later cycles are full pulses."""
        for name, op1, select, drv, wl in (
            ("80 % in op 1, full swing in the read at 35 ns",
             "16n 0 17n 0.8 20n 0.8 21n 0 36n 0 37n 1 40n 1 41n 0", "1", (4.75, 3.75, None), (4.75, 3.75, None)),
            ("just below the 2 ns floor", "16n 0 16.1n 1 17.994n 1 18.094n 0", "1", (2.074, 1.994, 1.914), (2.074, 1.994, 1.914)),
            ("pl rises 1.9 ns after ph", "16n 0 16.1n 1 19n 1 19.1n 0", "PWL(0 0 17.9n 0 18n 1 65n 1)",
             (1.18, 1.1, 1.02), (3.08, 3.0, 2.92)),
            ("a long 80 % pulse, then a short full one",
             "16n 0 16.1n 0.8 19n 0.8 19.1n 0 20n 0 20.1n 1 20.7n 1 20.8n 0", "1", (None,) * 3, (None,) * 3),
        ):
            waves = {41: f"0 0 {op1} 56n 0 57n 1 60n 1 61n 0", 15: "0 0 26n 0 27n 1 30n 1 31n 0"}
            lines = ["write pulse", "Vdd vdd 0 1"]
            for row, wave in waves.items():
                for node, source in zip(wp.nodes(row), (f"PWL({wave})", select if row == 41 else "1", f"PWL({wave})")):
                    lines.append(f"V{node.split('.')[-1]}_{row} {node} 0 {source}")
            cards = [m["spice"] for m in wp.pulse_measures(wp.write_windows(6, 4))]
            with self.subTest(name), tempfile.TemporaryDirectory() as d:
                Path(d, "t.cir").write_text("\n".join([*lines, *wp.tail(), ".tran 0.02n 65n", *cards, ".end", ""]))
                run = subprocess.run(["ngspice", "-b", "t.cir"], cwd=d, capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                times = dict(re.findall(r"^((?:rise|fall)_\w+)\s+=\s+(\S+)", run.stdout, re.M))
                row = corner()
                row["measurements"] = [m for m in row["measurements"] if m["name"][0] == "q"]
                row["measurements"] += [{"name": n, "value": t} for n, t in times.items()]
                got = wp.grade(row, 6, 4)
                self.assertEqual(got["status"], wp.OPEN)
                for probe, want in zip(PROBES, drv + wl):
                    if want is None:
                        self.assertIsNone(got[probe], probe)
                    else:
                        self.assertAlmostEqual(got[probe], want, places=3, msg=probe)


class Grade(unittest.TestCase):
    def test_verdict_and_shortest_widths(self):
        shorter = {"rise_drv50_op2": 26.1e-9, "fall_drv50_op2": 28.9e-9}
        wrong = {"q0_op3": 0.0}
        for name, row, status, drv50 in (
            ("pass", corner(), wp.PASS, 3.0),
            ("2 ns meets the floor", corner(drv=2.0), wp.PASS, 2.0),
            ("below the floor", corner(drv=1.999), wp.OPEN, 1.999),
            ("one shorter write", edited(corner(), **shorter), wp.PASS, 2.8),
            ("wrong word", edited(corner(), **wrong), wp.FAIL, 3.0),
            ("wrong word, short pulse", edited(corner(drv=1.0), **wrong), wp.FAIL, 1.0),
            ("Q sample missing", edited(corner(), q0_op3=None), wp.OPEN, 3.0),
            ("no completed solve", edited(corner(status="inconclusive"), **wrong), wp.OPEN, None),
        ):
            with self.subTest(name):
                got = wp.grade(row, 6, 4)
                self.assertEqual((got["status"], got["klt_status"]), (status, row["status"]))
                self.assertEqual(got["drv50"] and round(got["drv50"], 6), drv50)
        self.assertEqual(wp.grade(corner(drv=2.5), 6, 4), {
            "status": "PASS", "klt_status": "pass",
            "drv10": 2.9, "drv50": 2.5, "drv90": 2.1, "wl10": 3.4, "wl50": 3.0, "wl90": 2.6})
        self.assertEqual(wp.grade({"measurements": []}, 6, 4), {"status": "OPEN", "klt_status": "?", **dict.fromkeys(PROBES)})

    def test_a_pulse_outside_its_write_cycle_or_its_lower_level_is_open(self):
        """Op 1 writes at 15-25 ns; `corner` puts its 10 % pulse at 15.8-19.2 ns."""
        for probe in PROBES:
            for rise, fall in ((36, 38), (16, 38), (16, 25), (14, 18), (18, 16), (18, 18), (None, 18), (16, None)):
                with self.subTest(probe=probe, rise=rise, fall=fall):
                    times = {f"{e}_{probe}_op1": t and t / 1e9 for e, t in (("rise", rise), ("fall", fall))}
                    got = wp.grade(edited(corner(), **times), 6, 4)
                    self.assertEqual((got["status"], got[probe]), (wp.OPEN, None))
        edge = {f"{e}_drv{lv}_op1": t / 1e9 for lv in wp.LEVELS for e, t in (("rise", 15), ("fall", 24.9))}
        self.assertEqual(wp.grade(edited(corner(), **edge), 6, 4)["status"], wp.PASS)  # equal levels nest
        for times in (
            {"rise_drv90_op1": 15.9e-9},  # before the 50 % rise
            {"fall_drv50_op1": 19.3e-9},  # after the 10 % fall
            {"rise_drv50_op1": None, "fall_drv90_op1": 19.3e-9},  # 90 % against 10 %
        ):
            with self.subTest(times):
                got = wp.grade(edited(corner(), **times), 6, 4)
                self.assertEqual([got[p] for p in PROBES], [None] * 3 + [3.4, 3.0, 2.6])


class CheckKlt(unittest.TestCase):
    def test_exit_code_rows_and_counts(self):
        full = all_reports()
        code, out, err = check(*full.values())
        lines = out.splitlines()
        self.assertEqual((code, lines[-1], err), (0, "RESULT: PASS=54 FAIL=0 OPEN=0 MISSING=0", ""))
        self.assertEqual([line.split()[1:3] for line in lines[:-1]], [[la, src] for la in LABELS for src in ("liberty", "high")])
        self.assertIn(f"PULSE: {COLD} liberty clk=6/4 PASS drv10/50/90=3.400/3.000/2.600"
                      " wl10/50/90=3.400/3.000/2.600 ns klt_status=pass", lines)
        rows = full[TAG]["corners"]
        good = list(rows)
        for first, second, want, counts in (
            (good[0], {**good[1], "status": "timeout"}, 2, "PASS=53 FAIL=0 OPEN=1 MISSING=0"),
            (edited(good[0], q0_op3=0.0), {**good[1], "status": "timeout"}, 1, "PASS=52 FAIL=1 OPEN=1 MISSING=0"),
        ):
            rows[:2] = first, second
            code, out, _ = check(*full.values())
            self.assertEqual((code, out.splitlines()[-1]), (want, f"RESULT: {counts}"))
            self.assertIn("/4 OPEN drv10/50/90=-/-/- wl10/50/90=-/-/- ns klt_status=timeout\n", out)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "r.json")
            path.write_text(json.dumps(report(corners=[corner()])))
            run = subprocess.run([sys.executable, wp.__file__, "check-klt", path], capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout.splitlines()[-1]), (2, "RESULT: PASS=1 FAIL=0 OPEN=0 MISSING=53"))
        self.assertIn(f"PULSE: {COLD} high MISSING\n", run.stdout)

    def test_refused_reports(self):
        rep = report(corners=[corner()])
        env = rep["environment"]
        deck, dut = env["netlist_closure"]
        old = {**deck, "sha256": "0" * 64}
        entry = f"{DECK}: missing, ambiguous or mismatched netlist closure entry for "

        def environment(**changes):
            return {**rep, "environment": {**env, **changes}}

        def rows(*corners):
            return {**rep, "corners": corners}

        for reports, error in (
            ([rep, rep], f"{TAG} appears in more than one report"),
            ([{**rep, "netlist": {"path": None}}], "report is not a write-pulse variant: {'path': None}"),
            ([{**rep, "netlist": None}], "report is not a write-pulse variant: None"),
            ([{**rep, "environment": None}], f"{DECK}: missing report environment"),
            ([environment(netlist_overrides={})], f"{DECK}: environment.netlist_overrides replaces part of the committed circuit"),
            ([environment(stimulus={})], f"{DECK}: environment.stimulus replaces part of the committed circuit"),
            ([environment(netlist_sha256="0" * 64)], f"{DECK}: missing or mismatched environment.netlist_sha256"),
            ([environment(netlist_closure=None)], f"{DECK}: missing or invalid environment.netlist_closure"),
            ([environment(netlist_closure=[dut])], entry + DECK),
            ([environment(netlist_closure=[old, dut])], entry + DECK),
            ([environment(netlist_closure=[deck])], entry + wp.DUT_COPY),
            ([environment(netlist_closure=[deck, {**dut, "sha256": "0" * 64}])], entry + wp.DUT_COPY),
            ([environment(netlist_closure=[deck, dut, dut])], entry + wp.DUT_COPY),
            ([environment(netlist_closure=[deck, dut, {"path": "x.spice"}])],
             f"{DECK}: unexpected netlist closure entries beyond the committed circuit"),
            ([environment(netlist_closure=[deck, dut, {"path": 1}, "x"])],
             f"{DECK}: unexpected netlist closure entries beyond the committed circuit"),
            ([rows({**corner(), "corner_id": ROOM})], f"{TAG}: corner_id {ROOM} labels a row measured at {COLD}"),
            ([rows(corner(label="tt/3.300V/85C"))], f"{TAG}: tt/3.300V/85C is not a corner of this variant"),
            ([rows(corner(label="tt/3.300V/85C"), corner(), corner())],
             f"{TAG}: corner {COLD} appears 2 times in one report (one row per corner)"),
        ):
            with self.subTest(error):
                self.assertEqual(check(*reports), (1, "", f"ERROR: {error}\n"))

    def test_each_source_is_read_once_per_run_and_again_in_the_next(self):
        reports = [json.loads(json.dumps(rep)) for rep in all_reports().values()]
        opened = []
        real = Path.open

        def spy(path, *args, **kwargs):
            opened.append(path)
            return real(path, *args, **kwargs)

        with mock.patch.object(Path, "open", spy):
            result = wp.fold(reports)
        self.assertEqual(Counter(r["status"] for r in result.values()), {wp.PASS: 54})
        self.assertEqual(len(opened), 27 + 1 + 8 + 1)  # views, sweep record, decks, DUT
        self.assertEqual(len(set(opened)), len(opened))
        with tempfile.TemporaryDirectory() as d:
            bench = Path(shutil.copytree(wp.TB_DIR, Path(d, "testbench")))
            (bench / wp.DUT_COPY).write_text("* another DUT\n")
            with mock.patch.object(wp, "TB_DIR", bench), self.assertRaisesRegex(ValueError, f"entry for {wp.DUT_COPY}$"):
                wp.fold(reports)


if __name__ == "__main__":
    unittest.main()
