#!/usr/bin/env python3
"""Offline tests for sim/min-clock-pulse/pulse.py (#328).

No ngspice and no klt. The generator is held to its committed decks and
requests, and the grader to the records of the two sweeps whose reports are in
git. The made-up reports below reach the verdicts those sweeps do not; nothing
graded from them is a measurement.

Run: python3 sim/lib/test_min_clock_pulse.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

LIB = Path(__file__).resolve().parent
for folder in (LIB, LIB.parent / "macro-smoke", LIB.parent / "min-clock-pulse"):
    sys.path.insert(0, str(folder))

import pulse  # noqa: E402
import smoke  # noqa: E402
from record_markdown import PULSE_RECORD, PULSE_RECORD_LAYOUT, pulse_result_rows  # noqa: E402

BENCH = LIB.parent / "min-clock-pulse"
TAGS = [pulse.variant_tag(*point) for point in pulse.grid_points()]

# One letter per corner, in this order: P passes, F reads a wrong bit, U reads
# 2.40 V where a 1 is due, E was not measured.
CORNERS = {"a_2.97v": 2.97, "b_3.30v": 3.30, "c_3.63v": 3.63, "d_3.30v": 3.30, "e_3.30v": 3.30}
SWEEP = {
    "h04_l10": "PFPFF", "h06_l10": "PFFPF", "h08_l10": "PPPEF", "h10_l10": "PPPPF", "h12_l10": "PPPPF",
    "h14_l10": "PPPPF", "h10_l04": "UPUFP", "h10_l06": "PPPFF", "h10_l08": "PPPFP",
}
SWEEP_OUTPUT = """\
MIN: a_2.97v high=4 ns low=4 ns  [high 4:P 6:P 8:P 10:P 12:P 14:P | low 4:P 6:P 8:P 10:P]
MIN: b_3.30v high=8 ns low=4 ns  [high 4:F 6:F 8:P 10:P 12:P 14:P | low 4:P 6:P 8:P 10:P]
MIN: c_3.63v high=8 ns low=6 ns  [high 4:P 6:F 8:P 10:P 12:P 14:P | low 4:F 6:P 8:P 10:P]
NOTE: c_3.63v high: pass island at 4 ns
MIN: d_3.30v high=OPEN low=>= 10 ns  [high 4:F 6:P 8:O 10:P 12:P 14:P | low 4:F 6:F 8:F 10:P]
NOTE: d_3.30v high: unmeasured at ['8 ns']
NOTE: d_3.30v low: smallest passing width is the largest grid point; the grid does not bracket the minimum
MIN: e_3.30v high=OPEN low=>= 10 ns  [high 4:F 6:F 8:F 10:F 12:F 14:F | low 4:P 6:F 8:P 10:F]
NOTE: e_3.30v high: no passing width in the swept grid
NOTE: e_3.30v low: every passing width has a failing width above it (pass islands); no bracketed minimum
RESULT: grade-set over 5 corners x 9 variants (4 sentinel axes: OPEN or >= max grid)
"""


def report(tag, cases=None, suffix=""):
    """A made-up klt sim report of one variant."""
    corners = []
    for (cid, vdd), case in zip(CORNERS.items(), cases or SWEEP.get(tag, "PPPPP")):
        bits = {f"q{b}_op{i}": vdd * (op[6] >> b & 1)
                for i, op in enumerate(pulse.OPS) if op[6] is not None for b in range(32)}
        bits["q0_op3"] = {"F": 0.0, "U": 2.40}.get(case, bits["q0_op3"])
        corners.append({
            "corner_id": cid, "supply_v": {"vvdd": vdd}, "status": "error" if case == "E" else "pass",
            "measurements": [] if case == "E" else [
                {"name": name, "value": value, "status": "pass"} for name, value in bits.items()],
        })
    return {"netlist": {"path": f"x/tb_min_clk_{tag}{suffix}.klt.spice"}, "corners": corners}


def graded(grade, reports):
    """(exit code, stdout, stderr) of one grading command."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = grade(reports)
    return code, out.getvalue(), err.getvalue()


def cards(body):
    return [line for line in body.splitlines() if line and not line.startswith("*")]


class Generator(unittest.TestCase):
    def test_both_loads_regenerate_the_committed_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tb, req = Path(tmp) / "new" / "testbench", Path(tmp) / "new" / "requests"
            written = pulse.gen_all(tb, req) + pulse.gen_all(tb, req, load="layout")
            self.assertEqual(sorted(written), sorted([*tb.iterdir(), *req.iterdir()]))
            for new, committed in ((tb, pulse.TB_DIR), (req, pulse.REQ_DIR)):
                files = [{(p.name, p.read_bytes()) for p in folder.iterdir()} for folder in (new, committed)]
                self.assertEqual(sorted({name for name, _ in files[0] ^ files[1]}), [],
                                 "run: python3 sim/min-clock-pulse/pulse.py gen-klt [--load layout]")

    def test_the_10_ns_deck_is_the_macro_smoke_bench(self):
        baseline = (LIB.parent / "macro-smoke/testbench/tb_macro_write_read.klt.spice").read_text()
        baseline = baseline.replace(smoke.DUT_INCLUDE, pulse.DUT_INCLUDE)
        self.assertEqual(cards(pulse.gen_klt(10.0, 10.0)), cards(baseline))
        self.assertIs(pulse.OPS, smoke.OPS)

    def test_every_variant_samples_in_the_high_phase_and_sets_up_in_the_low_phase(self):
        """A schedule left at the 10/10 ns constants would measure the bench, not the macro."""
        array = []
        smoke.reduced_array(array.append)
        for high, low in pulse.grid_points():
            with self.subTest(high=high, low=low):
                constants = pulse.derived(high, low)
                self.assertEqual(constants["PERIOD"], high + low)
                self.assertTrue(0 < constants["SAMPLE"] < high and 0 < constants["SETUP"] < low, constants)
                self.assertIn("\n".join(array), pulse.gen_klt(high, low))
                committed = pulse.REQ_DIR / f"min_clk_{pulse.variant_tag(high, low)}.json"
                self.assertEqual(pulse.klt_request(high, low), json.loads(committed.read_text()))

    def test_layout_load_changes_only_banner_and_standin(self):
        """The layout-load record cites this test by name: same clock, stimulus and measurements."""
        sha = hashlib.sha256(pulse.bl_load.LOAD_JSON.read_bytes()).hexdigest()
        for point in pulse.grid_points():
            base, layout = pulse.gen_klt(*point), pulse.gen_klt(*point, "layout")
            self.assertEqual(*([card for card in cards(body) if not card.startswith(("Cbl", "XJbl"))]
                               for body in (base, layout)))
            self.assertIn(sha, layout)
            request, same = pulse.klt_request(*point), pulse.klt_request(*point, "layout")
            self.assertEqual(same.pop("netlist"), request.pop("netlist").replace(".klt", "_blload.klt"))
            self.assertEqual(same, request)


class Grader(unittest.TestCase):
    def test_check_klt(self):
        for cases, code, verdict in (("PPPPP", 0, "PASS"), ("PPEPP", 2, "OPEN"), ("PEPFP", 1, "FAIL")):
            with self.subTest(cases=cases):
                got, out, err = graded(pulse.check_klt, report("h10_l10", cases))
                self.assertEqual((got, err), (code, ""))
                self.assertEqual(out.splitlines()[-1], f"RESULT: h10_l10 = {verdict} over 5 corners")
        self.assertIn("RESULT: c_3.63v h10_l10 OPEN", graded(pulse.check_klt, report("h10_l10", "PPEPP"))[1])
        self.assertIn("klt_status=error", graded(pulse.check_klt, report("h10_l10", "PPEPP"))[1])

    def test_grade_set(self):
        self.assertEqual(graded(pulse.grade_set, [report(tag) for tag in TAGS]), (2, SWEEP_OUTPUT, ""))

    def test_grade_set_refuses_an_incomplete_or_mixed_set(self):
        full = {tag: report(tag) for tag in TAGS}
        short = report("h14_l10")
        del short["corners"][1]
        extra = report("h14_l10")
        extra["corners"][1]["corner_id"] = "z"
        twice = report("h06_l10")
        twice["corners"] += [report("h08_l10")["corners"][1]] * 2
        axis = "ERROR: a_2.97v: {} axis variant set does not match the grid ({})\n"
        for name, change, error in (
            ("no high or low point", {"h04_l10": None, "h10_l08": None}, axis.format("high", "missing: ['h04_l10']")),
            ("no low point", {"h10_l08": None}, axis.format("low", "missing: ['h10_l08']")),
            ("off the grid", {"h14_l10": report("h03_l10")},
             axis.format("high", "missing: ['h14_l10']; unexpected: ['h03_l10']")),
            ("off both axes", {"h10_l04": report("h06_l06")},
             axis.format("low", "missing: ['h10_l04']; unexpected: ['h06_l06']")),
            ("a variant twice", {"again": report("h06_l10")},
             "ERROR: a_2.97v: high axis has h06_l10 more than once (one report per variant)\n"),
            ("a corner short", {"h14_l10": short},
             "ERROR: h14_l10: corner set differs from h04_l10 (missing: ['b_3.30v'])\n"),
            ("short report first", {"h04_l10": {**short, "netlist": full["h04_l10"]["netlist"]}},
             "ERROR: h06_l10: corner set differs from h04_l10 (unexpected: ['b_3.30v'])\n"),
            ("another corner", {"h14_l10": extra},
             "ERROR: h14_l10: corner set differs from h04_l10 (missing: ['b_3.30v']; unexpected: ['z'])\n"),
            ("a corner twice", {"h06_l10": twice},
             "ERROR: h06_l10: corner b_3.30v appears 3 times in one report (one row per corner)\n"),
            ("both loads", {"h06_l10": {**twice, "netlist": report("h06_l10", suffix="_blload")["netlist"]}},
             "ERROR: reports mix bit-line loads: ['20ff', 'layout']\n"),
        ):
            with self.subTest(name):
                reports = [rep for rep in {**full, **change}.values() if rep]
                self.assertEqual(graded(pulse.grade_set, reports), (1, "", error))
        self.assertEqual(graded(pulse.check_klt, twice)[:2], (1, ""))

    def test_a_report_names_its_variant_and_load(self):
        for suffix, load in (("", "20ff"), ("_blload", "layout")):
            self.assertEqual(pulse.parse_report(report("h10_l04", suffix=suffix))[:2], ("h10_l04", load))
        with self.assertRaisesRegex(ValueError, "not a min-clock-pulse variant"):
            pulse.parse_report({"netlist": {"path": "x/tb_other.klt.spice"}, "corners": []})


class Records(unittest.TestCase):
    def test_the_committed_reports_replay_their_records(self):
        for record in ("20261115-010427-185a422", Path(PULSE_RECORD).stem):
            with self.subTest(record):
                reports = sorted((BENCH / "corners" / record).glob("*/*report.json"))
                with patch.object(Path, "read_text", autospec=True, side_effect=Path.read_text) as read:
                    code, out, err = graded(pulse.grade_set, reports)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual([call.args[0] for call in read.call_args_list], reports)  # one reading each (#1049)
                rows = pulse_result_rows((BENCH / f"records/{record}.md").read_text(), record)
                self.assertEqual(len(rows), 27)
                recorded = [(cid.strip("`"), high.removesuffix(" (grid floor)"), low.removesuffix(" (grid floor)"),
                             highs.strip("`"), lows.strip("`")) for cid, high, highs, low, lows in rows]
                replayed = re.findall(r"MIN: (.+) high=(.+) low=(.+)  \[high (.+) \| low (.+)\]", out)
                self.assertEqual(sorted(replayed), sorted(recorded))

    def test_the_command_line(self):
        reports = sorted((BENCH / "corners" / Path(PULSE_RECORD).stem).glob("*/report.json"))
        for args, code, last in (
            (["check-klt", reports[0]], 1, ["RESULT: h04_l10 = FAIL over 27 corners"]),
            (["grade-set", reports[0]], 1, []),
            (["grade-set", *reports], 0,
             ["RESULT: grade-set over 27 corners x 9 variants (0 sentinel axes: OPEN or >= max grid)"]),
        ):
            run = subprocess.run([sys.executable, BENCH / "pulse.py", *args], capture_output=True, text=True)
            self.assertEqual((run.returncode, run.stdout.splitlines()[-1:]), (code, last), run.stderr)

    def test_the_snapshots_are_the_decks_that_ran(self):
        dut = hashlib.sha256((LIB.parent / "macro-smoke/testbench/sram_256x32.noarray.spice").read_bytes()).hexdigest()
        standin, layout = Path(PULSE_RECORD).stem, Path(PULSE_RECORD_LAYOUT).stem
        for tag in TAGS:
            with self.subTest(tag):
                ran = json.loads((BENCH / f"corners/{standin}/min_clk_{tag}/report.json").read_text())["environment"]
                snapshot = (BENCH / f"netlist-snapshots/{standin}.{tag}.spice").read_bytes()
                self.assertEqual(ran["netlist_sha256"], hashlib.sha256(snapshot).hexdigest())
                self.assertIn(dut, [entry["sha256"] for entry in ran["netlist_closure"]])
                self.assertEqual((BENCH / f"netlist-snapshots/{layout}.{tag}.spice").read_bytes(),
                                 (pulse.TB_DIR / f"tb_min_clk_{tag}_blload.klt.spice").read_bytes())

    def test_the_layout_load_moved_no_minimum(self):
        texts = [(LIB.parents[1] / path).read_text() for path in (PULSE_RECORD, PULSE_RECORD_LAYOUT)]
        self.assertEqual(*(pulse_result_rows(text, "record") for text in texts))
        self.assertIn(hashlib.sha256(pulse.bl_load.LOAD_JSON.read_bytes()).hexdigest(), texts[1])


class CommandTest(unittest.TestCase):
    def test_gen_klt_writes_beside_a_copy_of_the_script(self):
        bench = Path(pulse.__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp).resolve() / "sim/min-clock-pulse"
            copy.mkdir(parents=True)
            shutil.copy(bench / "pulse.py", copy)
            for shared in ("lib", "macro-smoke"):
                (copy.parent / shared).symlink_to(bench.parent / shared)
            for load in ((), ("--load", "layout")):
                subprocess.run([sys.executable, copy / "pulse.py", "gen-klt", *load], check=True, capture_output=True)
            for folder in ("testbench", "requests"):
                new, old = ({p.name: p.read_bytes() for p in (b / folder).iterdir()} for b in (copy, bench))
                self.assertEqual(sorted(n for n in new.keys() | old.keys() if new.get(n) != old.get(n)), [])

    def test_times_off_the_grid(self):
        for high, low, rise, stop in ((6.25, 4.5, 15.75, 112.5), (8.5, 7.25, 20.75, 162.5)):
            self.assertIn(f" {rise:g}n 0 {rise + 0.1:g}n 1 {rise + high:g}n 1 ", pulse.gen_klt(high, low))
            self.assertEqual(pulse.klt_request(high, low)["analysis"]["args"], f"0.02n {stop:g}n")


if __name__ == "__main__":
    unittest.main()
