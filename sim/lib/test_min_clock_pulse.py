#!/usr/bin/env python3
"""Offline contract tests for sim/min-clock-pulse/pulse.py (#328).

The offline fixtures use SCENARIOS below to build synthetic klt-sim reports.
They exercise per-corner VDD bit definedness, OPEN vs FAIL, the fold rule
(smallest passing width with no failing or unmeasured width above it), the
>= max-grid sentinel and pass islands. No fixture result may be quoted as
a measurement.

Two pins beyond the grader:
- the derived stimulus constants (PERIOD == high + low, SAMPLE < high,
  SETUP < low) hold at every grid point, so the macro-smoke stimulus
  confound cannot silently return;
- the generated (10, 10) body is line-for-line smoke.py's committed
  `tb_macro_write_read.klt.spice` modulo comment lines, so the 10/10 ns
  variant is provably the same bench as the ratified baseline.

One input rule and one replay (#839): a report repeating a corner_id is
refused by both entry points whatever the row order (DuplicateCornerRowTest),
and the nine COMMITTED reports of the recorded sweep -- real evidence, read
offline, not stubs -- still fold to the 27 minimum rows their record states
(CommittedSweepReplayTest), each report file read exactly once per grade-set
run (#1049). The record's rows are the ones its readers take, the first table
under `Result` (`record_markdown.pulse_result_rows`, #2412): a row under any
other heading is not compared, so it can neither stand in for a missing
`Result` row nor vouch for a changed one.

Run: python3 sim/lib/test_min_clock_pulse.py   (or via `npm run test`)
"""
from __future__ import annotations

import hashlib
import io
import json
import contextlib
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "macro-smoke"))
sys.path.insert(0, str(LIB.parent / "min-clock-pulse"))

import corner_matrix as cm  # noqa: E402
import klt_bench  # noqa: E402
import pulse  # noqa: E402
import smoke  # noqa: E402
from record_markdown import PULSE_HEAD, PULSE_RECORD, PULSE_RECORD_LAYOUT, pulse_result_rows  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO = find_repo_root(Path(__file__))
MACRO_SMOKE_BODY = REPO / "sim/macro-smoke/testbench/tb_macro_write_read.klt.spice"

# Each scenario reads left to right in this (process, temperature, VDD) order.
FIXTURE_CORNERS = (
    ("tt", "25", "3.30"),
    ("ff", "-40", "2.97"),
    ("ss", "125", "2.97"),
    ("ff", "125", "3.63"),
    ("ss", "-40", "3.63"),
    ("tt", "125", "2.97"),
    ("tt", "-40", "3.63"),
)
# P uses the expected rails. F and U drive q0_op3 to 0 V and 2.40 V,
# respectively. E simulates an errored corner with no measurements.
SCENARIOS = {
    "h04_l10": "PFFFPUU",
    "h06_l10": "PFFPEUU",
    "h08_l10": "PPFFPUU",
    "h10_l04": "PFFFPUU",
    "h10_l06": "PFPFPUU",
    "h10_l08": "PFFPPUU",
    "h10_l10": "PPFPPUU",
    "h12_l10": "PPFPPUU",
    "h14_l10": "PPFPPUU",
}

# Expected (high-axis display, low-axis display) after folding the scenarios.
EXPECTED_FOLD = {
    "tt_25c_3.30v": ("4 ns", "4 ns"),
    "ff_-40c_2.97v": ("8 ns", ">= 10 ns"),
    "ss_125c_2.97v": ("OPEN", ">= 10 ns"),
    "ff_125c_3.63v": ("10 ns", "8 ns"),
    "ss_-40c_3.63v": ("OPEN", "4 ns"),
    "tt_125c_2.97v": ("4 ns", "4 ns"),
    "tt_-40c_3.63v": ("OPEN", "OPEN"),
}


def stub_corner(process: str, temp: str, supply: str, case: str) -> dict:
    vdd = float(supply)
    measurements = []
    diagnostics = []
    if case == "E":
        diagnostics.append({"severity": "error", "code": "sim_errored", "message": "fixture"})
    else:
        q0_op3_override = {"P": None, "F": 0.0, "U": 2.40}[case]
        for i, op in enumerate(pulse.OPS):
            word = op[6]
            if word is None:
                continue
            for bit in range(32):
                value = vdd if (word >> bit) & 1 else 0.0
                if (i, bit) == (3, 0) and q0_op3_override is not None:
                    value = q0_op3_override
                measurements.append({"name": f"q{bit}_op{i}", "value": value, "unit": "V", "status": "pass"})
    return {
        "corner_id": cm.corner_id(process, temp, supply),
        "process": process,
        "supply_v": {"vvdd": vdd},
        "temperature_c": int(temp),
        "status": "error" if case == "E" else "pass",
        "measurements": measurements,
        "diagnostics": diagnostics,
    }


def fixture(tag: str, cases: str | None = None) -> dict:
    if cases is None:
        cases = SCENARIOS[tag]
    corners = [stub_corner(*corner, case) for corner, case in zip(FIXTURE_CORNERS, cases, strict=True)]
    return {
        "schema_version": 3,
        "netlist": {"path": f"sim/min-clock-pulse/testbench/tb_min_clk_{tag}.klt.spice", "scope": "repo"},
        "status": "pass",
        "corner_count": len(corners),
        "corners": corners,
    }


def content_lines(path: Path) -> list[str]:
    """A generated body minus comment/blank lines (the generated part)."""
    return [l for l in path.read_text().splitlines() if l.strip() and not l.lstrip().startswith("*")]


class DerivedConstantsTest(unittest.TestCase):
    """The stimulus-confound guard: every grid point derives its own constants."""

    def test_relationships_hold_everywhere(self):
        for high, low in pulse.grid_points():
            d = pulse.derived(high, low)
            self.assertEqual(d["PERIOD"], high + low, f"h{high:g}_l{low:g} PERIOD")
            self.assertLess(d["SAMPLE"], high, f"h{high:g}_l{low:g}: SAMPLE must sit inside the high phase")
            self.assertGreater(d["SAMPLE"], 0.0, f"h{high:g}_l{low:g}: SAMPLE must be positive")
            self.assertLess(d["SETUP"], low, f"h{high:g}_l{low:g}: SETUP must sit inside the low phase")
            self.assertGreater(d["SETUP"], 0.0, f"h{high:g}_l{low:g}: SETUP must be positive")

    def test_grid_shape(self):
        """Two 1-D sweeps sharing the 10/10 baseline: 9 variants, not 10, and
        the high axis brackets above 10 ns (to 14 ns) per the second verified
        correction -- the control chain at ss_125c_2.97v already needs
        7.78-8.68 ns of the high phase."""
        self.assertEqual(len(pulse.grid_points()), 9)
        self.assertEqual(len({pulse.variant_tag(*p) for p in pulse.grid_points()}), 9)
        self.assertEqual(max(pulse.CLK_HIGH_GRID), 14.0)
        self.assertEqual(pulse.derived(10.0, 10.0), {"PERIOD": 20.0, "SAMPLE": 9.0, "SETUP": 6.0})
        self.assertEqual(pulse.derived(4.0, 4.0), {"PERIOD": 8.0, "SAMPLE": 3.0, "SETUP": 3.0})


class OPSSharedWithSmokeTest(unittest.TestCase):
    """The OPS table is imported from smoke.py, not copied (since #405; the
    access_power.py pattern), and since #837 the body, reduced array
    included, is written by smoke.render_body().

    Decision: keep test_ops_table_identical / test_reduced_array_identical
    as cheap anchors -- they fail loudly if a local copy is ever
    reintroduced. Folding them into the gen_klt body pin was rejected:
    that pin does not cover the OPS table or reduced_array() directly."""

    def test_ops_table_identical(self):
        self.assertEqual(pulse.OPS, smoke.OPS)

    def test_reduced_array_identical(self):
        """Every grid point's body carries smoke.reduced_array()'s own cards."""
        ref = []
        smoke.reduced_array(ref.append)
        for high, low in pulse.grid_points():
            body = pulse.gen_klt(high, low).splitlines()
            a = body.index(ref[0])
            self.assertEqual(body[a : a + len(ref)], ref, pulse.variant_tag(high, low))

    def test_h10_l10_body_is_the_macro_smoke_bench(self):
        """At (10, 10) the derived constants reproduce smoke.py's fixed ones,
        so the generated body must equal the committed baseline body except
        for its header comments and the path to the shared DUT netlist."""
        mine = content_lines(REPO / "sim/min-clock-pulse/testbench/tb_min_clk_h10_l10.klt.spice")
        theirs = [pulse.DUT_INCLUDE if ln == smoke.DUT_INCLUDE else ln for ln in content_lines(MACRO_SMOKE_BODY)]
        self.assertIn(pulse.DUT_INCLUDE, theirs)
        self.assertEqual(mine, theirs)
        # and the generated function itself, in a scratch tree
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "body.spice"
            p.write_text(pulse.gen_klt(10.0, 10.0))
            self.assertEqual(content_lines(p), theirs)


class GenKltTest(unittest.TestCase):
    """gen-klt writes the whole 9-point grid, idempotently."""

    def test_gen_all_uses_the_request_netlist_for_both_filenames(self):
        def renamed_request(high, low, load, *, schedule):
            return {"netlist": f"../testbench/tb_renamed_{pulse.variant_tag(high, low)}.klt.spice"}

        with tempfile.TemporaryDirectory() as tmp, patch.object(pulse, "klt_request", renamed_request):
            root = Path(tmp).resolve()
            written = pulse.gen_all(root / "testbench", root / "requests")
            for pair, deck, req in zip(pulse.grid_points(), written[::2], written[1::2], strict=True):
                stem = f"renamed_{pulse.variant_tag(*pair)}"
                self.assertEqual(req, root / "requests" / f"{stem}.json")
                netlist = json.loads(req.read_text())["netlist"]
                self.assertEqual(deck, (req.parent / netlist).resolve())
                self.assertTrue(deck.is_file())

    def test_gen_all_writes_grid_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            tb1, rq1 = Path(tmp) / "a" / "testbench", Path(tmp) / "a" / "requests"
            with contextlib.chdir(Path(tmp)):
                pulse.gen_all(tb1, rq1)
            bodies = sorted(p.name for p in tb1.glob("tb_min_clk_*.klt.spice"))
            reqs = sorted(p.name for p in rq1.glob("min_clk_*.json"))
            self.assertEqual(len(bodies), 9)
            self.assertEqual(len(reqs), 9)
            self.assertEqual(
                bodies, sorted(f"tb_min_clk_{pulse.variant_tag(h, l)}.klt.spice" for h, l in pulse.grid_points())
            )
            for h, l in pulse.grid_points():
                tag = pulse.variant_tag(h, l)
                req = json.loads((rq1 / f"min_clk_{tag}.json").read_text())
                self.assertEqual(req["netlist"], f"../testbench/tb_min_clk_{tag}.klt.spice")
            # second run: byte-identical (idempotency is the committed-files contract)
            tb2, rq2 = Path(tmp) / "b" / "testbench", Path(tmp) / "b" / "requests"
            pulse.gen_all(tb2, rq2)
            for d1, d2, pat in ((tb1, tb2, "*.spice"), (rq1, rq2, "*.json")):
                for p1 in sorted(d1.glob(pat)):
                    p2 = d2 / p1.name
                    self.assertTrue(p2.exists(), p1.name)
                    self.assertEqual(p1.read_bytes(), p2.read_bytes(), p1.name)

    def test_gen_all_regenerates_the_committed_files(self):
        """Both loads regenerate every committed byte with one schedule per point."""
        with tempfile.TemporaryDirectory() as tmp:
            tb, rq = Path(tmp) / "testbench", Path(tmp) / "requests"
            with (
                patch.object(pulse.bl_load, "LOAD_JSON", wraps=pulse.bl_load.LOAD_JSON) as source,
                patch.object(pulse, "derived", wraps=pulse.derived) as constants,
                patch.object(pulse, "edge", wraps=pulse.edge) as edges,
            ):
                pulse.gen_all(tb, rq)
                source.read_bytes.assert_not_called()
                pulse.gen_all(tb, rq, load="layout")
                source.read_bytes.assert_called_once_with()
            self.assertEqual([call.args for call in constants.call_args_list], pulse.grid_points() * 2)
            self.assertEqual(edges.call_count, constants.call_count * len(pulse.OPS))
            for new, committed in ((tb, pulse.TB_DIR), (rq, pulse.REQ_DIR)):
                self.assertEqual(
                    {p.name: p.read_bytes() for p in new.iterdir()},
                    {p.name: p.read_bytes() for p in committed.iterdir()},
                    "run: python3 sim/min-clock-pulse/pulse.py gen-klt [--load layout]",
                )

    def test_standalone_fractional_timing(self):
        # CEN changes before the second CLK rise. Q is first sampled at op 3.
        for pair, second_rise, cen_change, q_sample, stop in (
            ((6.25, 4.5), 15.75, 12.25, 42.5, 112.5),
            ((8.5, 7.25), 20.75, 14.75, 59.75, 162.5),
        ):
            for load in pulse.LOADS:
                with self.subTest(pair=pair, load=load):
                    body = pulse.gen_klt(*pair, load)
                    clock = next(line for line in body.splitlines() if line.startswith("V1CLK "))
                    self.assertIn(f" {second_rise:g}n 0 {second_rise + smoke.TRISE:g}n 1 ", clock)
                    self.assertIn(f"V1CEN CEN_s 0 PWL(0 1 {cen_change:g}n 1 ", body)
                    req = pulse.klt_request(*pair, load)
                    self.assertEqual(
                        req["measurements"][0]["spice"], f".meas tran q0_op3 FIND v(Q[0]) AT={q_sample:g}n"
                    )
                    self.assertEqual(req["analysis"]["args"], f"0.02n {stop:g}n")

    def test_layout_load_changes_only_banner_and_standin(self):
        """The `_blload` deck (#1010) is the 20 fF deck with the array
        stand-in cards swapped: same clock, stimulus and request but for the
        netlist name, and the banner names the load file's sha256."""
        sha = hashlib.sha256(pulse.bl_load.LOAD_JSON.read_bytes()).hexdigest()
        wire = pulse.bl_load.load_doc()["wire"]["deck_ff"]

        def harness(text):
            return [
                l for l in text.splitlines()
                if not l.startswith(("*", "Cbl", "XJbl"))
            ]

        for high, low in pulse.grid_points():
            base, layout = pulse.gen_klt(high, low), pulse.gen_klt(high, low, "layout")
            self.assertEqual(harness(base), harness(layout))
            self.assertIn(sha, layout)
            self.assertIn(f"Cbl0 BL0 VSS {wire}f", layout)
            self.assertNotIn(" 20f\n", layout.split("XDUT")[0])
            a, b = pulse.klt_request(high, low), pulse.klt_request(high, low, "layout")
            self.assertEqual(b.pop("netlist"), a.pop("netlist").replace(".klt.spice", "_blload.klt.spice"))
            self.assertEqual(a, b)

    def test_grade_set_refuses_mixed_loads(self):
        reports = [
            {"netlist": {"path": f"x/tb_min_clk_h10_l10{s}.klt.spice"}, "corners": []}
            for s in ("", "_blload")
        ]
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i, rep in enumerate(reports):
                paths.append(Path(tmp) / f"{i}.json")
                paths[-1].write_text(json.dumps(rep))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(pulse.grade_set(paths), 1)
        self.assertIn("mix bit-line loads", err.getvalue())

    def test_request_tracks_period(self):
        """Every .meas AT is this variant's edge(i)+SAMPLE and the tran ends
        at edge(9)+PERIOD -- the absolute times move with the swept pair."""
        n_ops = len(pulse.OPS)
        sampled = [i for i, o in enumerate(pulse.OPS) if o[6] is not None]
        for high, low in pulse.grid_points():
            tag = pulse.variant_tag(high, low)
            req = pulse.klt_request(high, low)
            d = pulse.derived(high, low)
            ats = set()
            for m in req["measurements"]:
                at = float(re.search(r"AT=([0-9.]+)n", m["spice"]).group(1))
                i = int(re.search(r"_op(\d+)$", m["name"]).group(1))
                self.assertEqual(at, pulse.edge(i, d["PERIOD"]) + d["SAMPLE"], (tag, m["name"]))
                ats.add(i)
            self.assertEqual(ats, set(sampled))
            self.assertEqual(len(req["measurements"]), len(sampled) * 32)
            self.assertEqual(
                req["analysis"]["args"],
                f"0.02n {pulse.edge(n_ops - 1, d['PERIOD']) + d['PERIOD']:g}n",
            )
            self.assertEqual(len(req["corners"]["process"]), len(cm.PROCESSES))
            self.assertEqual(req["corners"]["supply_v"]["vvdd"], [float(v) for v in cm.VDDS])
            self.assertEqual(req["corners"]["temperature_c"], [int(t) for t in cm.TEMPS])


class FoldAxisTest(unittest.TestCase):
    """The per-axis reduction rule, directly."""

    def test_monotonic_knee(self):
        s = {4.0: "FAIL", 6.0: "FAIL", 8.0: "PASS", 10.0: "PASS"}
        self.assertEqual(pulse.fold_axis(s), ("8 ns", ""))

    def test_smallest_width_passing(self):
        s = dict.fromkeys((4.0, 6.0, 8.0, 10.0), "PASS")
        self.assertEqual(pulse.fold_axis(s), ("4 ns", ""))

    def test_no_passing_width_is_open(self):
        s = dict.fromkeys((4.0, 6.0, 8.0, 10.0), "FAIL")
        display, note = pulse.fold_axis(s)
        self.assertEqual(display, "OPEN")
        self.assertIn("no passing width", note)

    def test_pass_island_not_smoothed(self):
        s = {4.0: "FAIL", 6.0: "PASS", 8.0: "FAIL", 10.0: "PASS", 12.0: "PASS", 14.0: "PASS"}
        display, note = pulse.fold_axis(s)
        self.assertEqual(display, "10 ns")
        self.assertIn("pass island at 6 ns", note)

    def test_min_at_largest_grid_point_is_sentinel(self):
        s = {4.0: "FAIL", 6.0: "FAIL", 8.0: "FAIL", 10.0: "PASS"}
        display, _ = pulse.fold_axis(s)
        self.assertEqual(display, ">= 10 ns")

    def test_unmeasured_width_is_open(self):
        s = {4.0: "PASS", 6.0: "OPEN", 8.0: "PASS", 10.0: "PASS"}
        display, note = pulse.fold_axis(s)
        self.assertEqual(display, "OPEN")
        self.assertIn("unmeasured", note)


class ParseReportTest(unittest.TestCase):
    """`parse_report` is the one reader of a variant report (#1049): the
    decoded report or a path to it yields the variant tag, the bit-line load
    and the decoded rows from a single read, and a report of another bench
    is refused."""

    def test_both_input_kinds_yield_tag_load_and_report(self):
        for suffix, load in (("", "20ff"), ("_blload", "layout")):
            rep = fixture("h10_l10")
            rep["netlist"]["path"] = rep["netlist"]["path"].replace(".klt.spice", f"{suffix}.klt.spice")
            self.assertEqual(pulse.parse_report(rep), ("h10_l10", load, rep))
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "report.json"
                path.write_text(json.dumps(rep))
                self.assertEqual(pulse.parse_report(path), ("h10_l10", load, rep))

    def test_a_report_of_another_bench_is_refused(self):
        with self.assertRaises(ValueError):
            pulse.parse_report({"netlist": {"path": "x/tb_other.klt.spice"}, "corners": []})


class FixtureGradingTest(unittest.TestCase):
    """The grader against synthetic reports built from the scenario table."""

    def test_fixtures_cover_the_grid(self):
        self.assertEqual(set(SCENARIOS), {pulse.variant_tag(h, l) for h, l in pulse.grid_points()})
        for tag in SCENARIOS:
            report_tag, _ = pulse.grade_report(fixture(tag))
            self.assertEqual(report_tag, tag)

    def test_check_klt_exit_1_on_fail(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pulse.check_klt(fixture("h10_l10"))
        self.assertEqual(code, 1)
        lines = out.getvalue().splitlines()
        self.assertIn("RESULT: tt_25c_3.30v h10_l10 PASS", lines[0])
        self.assertTrue(any("tt_-40c_3.63v h10_l10 FAIL" in l for l in lines))
        self.assertIn("RESULT: h10_l10 = FAIL over 7 corners", lines[-1])

    def test_check_klt_exit_2_when_only_open(self):
        rep = fixture("h06_l10", "E" * len(FIXTURE_CORNERS))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pulse.check_klt(rep)
        self.assertEqual(code, 2)
        self.assertIn("klt_status=error", out.getvalue())
        self.assertIn("= OPEN over 7 corners", out.getvalue())

    def test_check_klt_exit_0_all_pass(self):
        rep = fixture("h10_l10", "P" * len(FIXTURE_CORNERS))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pulse.check_klt(rep)
        self.assertEqual(code, 0)

    def test_vdd_definedness_at_2_97_and_3_63(self):
        """The same 2.40 V '1'-bit voltage is defined (>0.8*VDD) at 2.97 V and
        undefined at 3.63 V: grading is against each corner's own VDD."""
        _, verdicts = pulse.grade_report(fixture("h04_l10"))
        lo = verdicts["tt_125c_2.97v"]
        hi = verdicts["tt_-40c_3.63v"]
        self.assertEqual(lo["status"], "PASS")
        self.assertEqual(lo["undefined_bits"], 0)
        self.assertEqual(hi["status"], "FAIL")
        self.assertEqual(hi["undefined_bits"], 1)
        self.assertEqual(hi["words_bad"], 1)

    def test_errored_corner_is_open_not_fail(self):
        """A corner klt sim did not measure (status error, no values) grades
        OPEN with the klt status named, never FAIL."""
        _, verdicts = pulse.grade_report(fixture("h06_l10"))
        v = verdicts["ss_-40c_3.63v"]
        self.assertEqual(v["status"], "OPEN")
        self.assertEqual(v["klt_status"], "error")
        self.assertEqual(v["unmeasured_bits"], 224)

    def test_grade_set_folds_to_expected_minima(self):
        reports = [fixture(tag) for tag in SCENARIOS]
        self.assertEqual(len(reports), 9)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = pulse.grade_set(reports)
        self.assertEqual(code, 2)  # sentinel axes present (recorded, not a crash)
        mins = {}
        for line in out.getvalue().splitlines():
            m = re.match(r"MIN: (\S+) high=(.+?) low=(.+?)\s+\[", line)
            if m:
                mins[m.group(1)] = (m.group(2).strip(), m.group(3).strip())
        self.assertEqual(mins, EXPECTED_FOLD)
        notes = out.getvalue()
        self.assertIn("pass island at 6 ns", notes)  # ff_125c_3.63v high
        self.assertIn("unmeasured at ['6 ns']", notes)  # ss_-40c_3.63v high
        self.assertIn("no passing width in the swept grid", notes)  # ss_125c_2.97v high
        self.assertIn("sentinel axes", notes)

    def test_grade_set_missing_variant_is_structural_error(self):
        reports = [fixture(tag) for tag in SCENARIOS if tag != "h14_l10"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = pulse.grade_set(reports)
        self.assertEqual(code, 1)

    def test_grade_set_duplicate_plus_omission_is_structural_error(self):
        """A repeated variant plus an omitted one passes today's occurrence
        count (#365). Either ordering is caller error: exit 1, an ERROR whose
        missing list names the omitted tag, and no MIN line on stdout."""
        for dup, omit in (("h06_l10", "h04_l10"), ("h04_l10", "h06_l10")):
            argv = [fixture(tag) for tag in SCENARIOS if tag != omit]
            argv.append(fixture(dup))
            self.assertEqual(len(argv), 9)
            code, out, err = captured(pulse.grade_set, argv)
            self.assertEqual(code, 1, f"{dup} twice, {omit} omitted")
            self.assertIn(f"missing: ['{omit}']", err)
            self.assertNotIn("Traceback", err)
            self.assertNotIn("MIN:", out)

    def test_grade_set_complete_set_plus_duplicate_is_structural_error(self):
        """A complete grid plus one repeated report (10 args) must exit 1 with
        the repeated-tag error, never the occurrence-count '7 of 6 variants
        (missing: [])' nonsense (#365)."""
        argv = [fixture(tag) for tag in SCENARIOS] + [fixture("h06_l10")]
        code, out, err = captured(pulse.grade_set, argv)
        self.assertEqual(code, 1)
        self.assertIn("h06_l10 more than once", err)
        self.assertIn("one report per variant", err)
        self.assertNotIn("(missing: [])", err)
        self.assertNotIn("Traceback", err)
        self.assertNotIn("MIN:", out)

    def test_grade_set_rejects_off_axis_variant(self):
        """A variant on neither 1-D axis (both widths off the held values) is
        a structural error, silently folded into no axis."""
        rep = fixture("h06_l06", SCENARIOS["h10_l04"])
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = pulse.grade_set([rep])
        self.assertEqual(code, 1)

    def short_report(self, src_tag: str, drop_cid: str) -> dict:
        """A fixture report minus one corners[] entry."""
        rep = fixture(src_tag)
        rep["corners"] = [c for c in rep["corners"] if c["corner_id"] != drop_cid]
        return rep

    def test_grade_set_rejects_off_grid_substitution(self):
        """An on-axis, off-grid tag (h07_l10) substituting for an omitted grid
        point (h04_l10) keeps a distinct count at 6 of 6 (#382 AC1) — the set
        test must reject it: exit 1, no MIN line, and the error names BOTH
        halves (missing h04_l10, unexpected h07_l10), with no "N of M" count
        framing to read as a 6-of-6 contradiction (AC2)."""
        argv = [fixture(tag) for tag in SCENARIOS if tag != "h04_l10"]
        argv.append(fixture("h07_l10", SCENARIOS["h04_l10"]))
        code, out, err = captured(pulse.grade_set, argv)
        self.assertEqual(code, 1)
        self.assertIn("missing: ['h04_l10']", err)
        self.assertIn("unexpected: ['h07_l10']", err)
        self.assertNotIn("of 6 variants", err)  # count framing invites "6 of 6, yet wrong"
        self.assertNotIn("Traceback", err)
        self.assertNotIn("MIN:", out)

    def test_grade_set_no_min_before_corner_short_error(self):
        """A report short one corners[] entry is a structural error before any
        minimum prints (#382 AC3): exit 1 and zero MIN lines, whichever end of
        sorted(corner_id) the dropped corner sits at. #365's AC3 held for the
        uniform-corner case only; this makes it unconditional."""
        others = [fixture(tag) for tag in SCENARIOS if tag != "h14_l10"]
        for drop in ("tt_25c_3.30v", "tt_-40c_3.63v"):  # sorts 7th of 7 / 5th of 7
            short = self.short_report("h14_l10", drop)
            code, out, err = captured(pulse.grade_set, others + [short])
            self.assertEqual(code, 1, f"dropped {drop}")
            self.assertEqual([l for l in out.splitlines() if l.startswith("MIN:")], [],
                             f"MIN printed before the error (dropped {drop})")
            self.assertIn(drop, err)
            self.assertNotIn("Traceback", err)

    def test_grade_set_corner_set_error_names_both_reports_when_short_is_first(self):
        """The corner-set baseline seeds from whichever report arrives first,
        so a short report placed FIRST in argv would make the error blame the
        next (complete) report (#403). The message must name both reports --
        the current tag and the report the baseline came from -- and keep
        exit 1 with zero MIN lines."""
        short = self.short_report("h14_l10", "tt_25c_3.30v")
        argv = [short] + [fixture(tag) for tag in SCENARIOS if tag != "h14_l10"]
        code, out, err = captured(pulse.grade_set, argv)
        self.assertEqual(code, 1)
        self.assertEqual([l for l in out.splitlines() if l.startswith("MIN:")], [])
        self.assertIn("corner set differs from h14_l10", err)  # baseline named
        self.assertIn("unexpected: ['tt_25c_3.30v']", err)  # vs the short baseline
        self.assertNotIn("missing:", err)  # empty half omitted, not "[]"
        self.assertNotIn("unexpected: []", err)
        self.assertNotIn("Traceback", err)

    def test_grade_set_corner_set_error_halves_follow_set_difference(self):
        """The cross-report error prints only the non-empty halves, relative
        to the baseline report (#403): a short baseline facing a report with
        an extra corner id prints only the unexpected half; a report with a
        corner id renamed past the baseline prints both halves."""
        baseline = self.short_report("h14_l10", "tt_25c_3.30v")  # 6 of 7 corners
        extra = fixture("h04_l10")
        extra["corners"].append(dict(extra["corners"][0], corner_id="tt_99c_9.99v"))
        code, out, err = captured(pulse.grade_set, [baseline, extra])
        self.assertEqual(code, 1)
        self.assertIn("corner set differs from h14_l10", err)
        self.assertIn("unexpected: ['tt_25c_3.30v', 'tt_99c_9.99v']", err)
        self.assertNotIn("missing:", err)
        self.assertNotIn("Traceback", err)
        self.assertNotIn("MIN:", out)

        renamed = fixture("h04_l10")
        corner = next(c for c in renamed["corners"] if c["corner_id"] == "tt_25c_3.30v")
        corner["corner_id"] = "tt_99c_9.99v"
        code, out, err = captured(pulse.grade_set, [fixture("h14_l10"), renamed])
        self.assertEqual(code, 1)
        self.assertIn("corner set differs from h14_l10", err)
        self.assertIn("missing: ['tt_25c_3.30v']", err)
        self.assertIn("unexpected: ['tt_99c_9.99v']", err)
        self.assertIn("; ", err)  # both halves, joined as in the per-corner error
        self.assertNotIn("Traceback", err)
        self.assertNotIn("MIN:", out)

    def test_grade_set_below_grid_substitution_is_structural_error(self):
        """A substitute below the grid floor (h03_l10 for an omitted h14_l10)
        used to reach fold_axis with the grid's top point missing and raise an
        uncaught KeyError: 14.0 (#382 AC4). The set test rejects it first:
        exit 1 with an ERROR, never a traceback."""
        argv = [fixture(tag) for tag in SCENARIOS if tag != "h14_l10"]
        argv.append(fixture("h03_l10", SCENARIOS["h14_l10"]))
        code, out, err = captured(pulse.grade_set, argv)
        self.assertEqual(code, 1)
        self.assertIn("missing: ['h14_l10']", err)
        self.assertIn("unexpected: ['h03_l10']", err)
        self.assertNotIn("KeyError", err)
        self.assertNotIn("Traceback", err)
        self.assertNotIn("MIN:", out)

    def test_grade_set_axis_errors_are_one_per_axis_and_prefer_high(self):
        """The axis diagnostics belong to the axis, not to a corner (#590):
        both tag lists are validated once, high before low, before anything
        folds. The message keeps naming the first sorted corner id as its
        attribution, so a defect on both axes reports only the high one, and
        a low-axis-only defect (a complete high axis) reports exactly one
        low-axis line under that same corner id -- always exit 1, zero MIN
        lines."""
        first = min(EXPECTED_FOLD)  # the first sorted fixture corner: ff_-40c_2.97v
        both = [fixture(tag) for tag in SCENARIOS if tag not in ("h04_l10", "h10_l04")]
        both.append(fixture("h07_l10", SCENARIOS["h04_l10"]))
        both.append(fixture("h10_l03", SCENARIOS["h10_l04"]))
        code, out, err = captured(pulse.grade_set, both)
        self.assertEqual(code, 1)
        self.assertEqual([l for l in out.splitlines() if l.startswith("MIN:")], [])
        self.assertIn(
            f"ERROR: {first}: high axis variant set does not match the grid"
            " (missing: ['h04_l10']; unexpected: ['h07_l10'])",
            err,
        )
        self.assertNotIn("low axis", err)  # the high axis is validated first
        self.assertNotIn("Traceback", err)
        low_only = [fixture(tag) for tag in SCENARIOS if tag != "h10_l08"]
        code, out, err = captured(pulse.grade_set, low_only)
        self.assertEqual(code, 1)
        self.assertEqual([l for l in out.splitlines() if l.startswith("MIN:")], [])
        self.assertEqual(
            err.splitlines(),
            [f"ERROR: {first}: low axis variant set does not match the grid (missing: ['h10_l08'])"],
        )


def captured(fn, arg):
    """Run a grader entry point with stdout/stderr captured; return
    (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(arg)
    return code, out.getvalue(), err.getvalue()


class DuplicateCornerRowTest(unittest.TestCase):
    """One variant report carries each corner_id on exactly one row (#839).

    The verdict map is keyed by corner_id, so a repeated id used to collapse
    to its LAST row before anything compared corner sets: the same two rows
    graded 6 ns or 8 ns depending only on their order. Both entry points must
    refuse the report instead -- exit 1, an ERROR naming the variant and the
    repeated id, and no verdict or minimum on stdout -- for a conflicting
    pair in either order and for a byte-identical repeat alike."""

    VARIANT = "h06_l10"
    CID = "ff_-40c_2.97v"  # FAIL at h06_l10, PASS at h08_l10 (EXPECTED_FOLD: high = 8 ns)

    def row(self, tag: str, cid: str) -> dict:
        return next(c for c in fixture(tag)["corners"] if c["corner_id"] == cid)

    def assert_rejected(self, rep: dict, want_err: list):
        """`rep` (a VARIANT report) is refused by check-klt and by grade-set
        with exactly `want_err` on stderr and nothing graded on stdout."""
        code, out, err = captured(pulse.check_klt, rep)
        self.assertEqual(code, 1)
        self.assertEqual(err.splitlines(), want_err)
        self.assertEqual(out, "")  # no RESULT line for a report that was not graded
        others = [fixture(tag) for tag in SCENARIOS if tag != self.VARIANT]
        self.assertEqual(len(others), 8)
        for argv in (others + [rep], [rep] + others):  # last and first in argv
            code, out, err = captured(pulse.grade_set, argv)
            self.assertEqual(code, 1)
            self.assertEqual(err.splitlines(), want_err)
            self.assertEqual(out, "")  # zero MIN rows, no RESULT summary

    def test_rows_conflict(self):
        """The premise of the conflicting case: the two rows grade differently."""
        self.assertEqual(pulse.grade_corner(self.row("h06_l10", self.CID))["status"], "FAIL")
        self.assertEqual(pulse.grade_corner(self.row("h08_l10", self.CID))["status"], "PASS")

    def test_conflicting_duplicate_is_rejected_in_either_row_order(self):
        passing = self.row("h08_l10", self.CID)
        want = [f"ERROR: {self.VARIANT}: corner {self.CID} appears 2 times in one report (one row per corner)"]
        appended, prepended = fixture(self.VARIANT), fixture(self.VARIANT)
        appended["corners"] = appended["corners"] + [passing]
        prepended["corners"] = [passing] + prepended["corners"]
        for rep in (appended, prepended):
            self.assertEqual(len(rep["corners"]), 8)
            self.assert_rejected(rep, want)

    def test_identical_duplicate_is_rejected(self):
        """A repeat that agrees with the row it repeats is still not one row
        per corner: the grader cannot tell a harmless copy from a merge that
        added a row where it should have replaced one."""
        rep = fixture(self.VARIANT)
        rep["corners"].append(self.row(self.VARIANT, self.CID))
        self.assert_rejected(
            rep,
            [f"ERROR: {self.VARIANT}: corner {self.CID} appears 2 times in one report (one row per corner)"],
        )

    def test_every_repeated_id_is_named_with_its_row_count(self):
        rep = fixture(self.VARIANT)
        rep["corners"] += [self.row("h08_l10", "tt_25c_3.30v")] + 2 * [self.row("h08_l10", self.CID)]
        self.assert_rejected(
            rep,
            [
                f"ERROR: {self.VARIANT}: corner {self.CID} appears 3 times in one report (one row per corner)",
                f"ERROR: {self.VARIANT}: corner tt_25c_3.30v appears 2 times in one report (one row per corner)",
            ],
        )

    def test_grade_report_does_not_return_a_collapsed_verdict_map(self):
        rep = fixture(self.VARIANT)
        rep["corners"].append(self.row("h08_l10", self.CID))
        with self.assertRaises(pulse.DuplicateCornerError) as ctx:
            pulse.grade_report(rep)
        self.assertEqual(ctx.exception.tag, self.VARIANT)
        self.assertEqual(ctx.exception.repeated, {self.CID: 2})

    def test_the_refusal_is_the_shared_exception(self):
        """`pulse.DuplicateCornerError` is klt_bench's own class, imported
        (#1043): the guard and its refusal are the clock-pattern grader's
        too, and this suite keeps catching it by its pulse name."""
        self.assertIs(pulse.DuplicateCornerError, klt_bench.DuplicateCornerError)
        self.assertIs(pulse.refuse_repeated_corners, klt_bench.refuse_repeated_corners)

    def test_a_mixed_load_set_is_refused_on_its_loads_even_with_a_repeated_corner(self):
        """The loads are compared over every parsed report before any corner
        is graded (#1049): the mix is the one error -- exit 1, that single
        ERROR line, nothing on stdout -- whichever position the mixed report
        holds, although it also repeats a corner id."""
        mixed = fixture(self.VARIANT)
        mixed["netlist"]["path"] = mixed["netlist"]["path"].replace(".klt.spice", "_blload.klt.spice")
        mixed["corners"].append(self.row("h08_l10", self.CID))
        others = [fixture(tag) for tag in SCENARIOS if tag != self.VARIANT]
        for argv in (others + [mixed], [mixed] + others):
            code, out, err = captured(pulse.grade_set, argv)
            self.assertEqual((code, out), (1, ""))
            self.assertEqual(err.splitlines(), ["ERROR: reports mix bit-line loads: ['20ff', 'layout']"])

    def test_one_corner_debug_report_is_still_valid(self):
        """The README's single-corner debug probe: a report with ONE corner row
        is short, not repeated, and grades as before -- alone under check-klt,
        and as a one-corner sweep under grade-set."""
        cid = "tt_25c_3.30v"  # EXPECTED_FOLD: bracketed on both axes
        reports = {tag: fixture(tag) for tag in SCENARIOS}
        for one in reports.values():
            one["corners"] = [c for c in one["corners"] if c["corner_id"] == cid]
        code, out, err = captured(pulse.check_klt, reports["h10_l10"])
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(
            [l.split(" (")[0] for l in out.splitlines()],
            [f"RESULT: {cid} h10_l10 PASS", "RESULT: h10_l10 = PASS over 1 corners"],
        )
        code, out, err = captured(pulse.grade_set, list(reports.values()))
        self.assertEqual((code, err), (0, ""))
        mins = [l for l in out.splitlines() if l.startswith("MIN:")]
        self.assertEqual(len(mins), 1)
        self.assertTrue(mins[0].startswith(f"MIN: {cid} high=4 ns low=4 ns "), mins[0])


class CommittedSweepReplayTest(unittest.TestCase):
    """The committed sweep still grades to its record (#839): rejecting a
    repeated corner_id must not reject, or move, the recorded evidence. The
    same grade-set run reads each of the nine report files exactly once
    (#1049).

    The record's side is its `Result` table as
    `record_markdown.pulse_result_rows` returns it (#2412), the rows the
    timing renderer and the Liberty generator read. Scanning the whole record
    for lines of the table's shape counted a row under any heading: a record
    whose `Result` table had lost a corner, or stated a shorter width than the
    reports support, replayed clean while the row it should have held sat
    elsewhere in the file. The sweep is graded once per class and every case
    compares against that one run."""

    RECORD_ID = "20261115-010427-185a422"
    REPORT_NAME = "klt-sim-report.json"  # the two-phase collection's merged per-variant report

    @classmethod
    def setUpClass(cls):
        cls.reports = sorted((REPO / "sim/min-clock-pulse/corners" / cls.RECORD_ID).glob(f"*/{cls.REPORT_NAME}"))
        with patch.object(Path, "read_text", autospec=True, side_effect=Path.read_text) as read:
            cls.code, cls.out, cls.err = captured(pulse.grade_set, cls.reports)
        # the spy ends with the grading, so the record read below is outside the count
        cls.read_paths = sorted(call.args[0] for call in read.call_args_list)
        cls.record = (REPO / "sim/min-clock-pulse/records" / f"{cls.RECORD_ID}.md").read_text()
        # grade-set's MIN lines by corner, parsed on their own. Each label and
        # map is wrapped in the backticks the record writes it in, so a record
        # cell without them does not compare equal.
        cls.replayed = {}
        for line in cls.out.splitlines():
            if m := re.fullmatch(r"MIN: (\S+) high=(.+?) low=(.+?)\s+\[high (.+?) \| low (.+?)\]", line):
                cid, high, low, high_map, low_map = m.groups()
                cls.replayed[f"`{cid}`"] = (high, low, f"`{high_map}`", f"`{low_map}`")

    def recorded(self, record: str) -> dict:
        """`record`'s `Result` rows by corner cell, each (min high, min low,
        high map, low map). Only a width's trailing "(grid floor)" is removed:
        the annotation is the record's own, not grade-set's. A corner stated
        twice in the table fails here instead of collapsing to its last row."""
        rows = pulse_result_rows(record, self.RECORD_ID)
        floor = " (grid floor)"
        out = {
            cid: (high.removesuffix(floor), low.removesuffix(floor), high_map, low_map)
            for cid, high, high_map, low, low_map in rows
        }
        self.assertEqual(len(out), len(rows), "the Result table states a corner twice")
        return out

    def result_row(self, label: str) -> str:
        """The committed record's one line stating corner `label`."""
        lines = [line for line in self.record.splitlines() if line.startswith(f"| `{label}` |")]
        self.assertEqual(len(lines), 1, label)
        return lines[0]

    @staticmethod
    def appendix(row: str) -> str:
        """A closing section holding `row` in a table under the `Result`
        table's own header."""
        head = f"| {' | '.join(PULSE_HEAD)} |"
        return f"\n### Appendix\n\n{head}\n|{'---|' * len(PULSE_HEAD)}\n{row}\n"

    def test_committed_reports_replay_the_recorded_minimum_rows(self):
        self.assertEqual(len(self.reports), 9)
        self.assertEqual((self.code, self.err), (0, ""))
        # nine `Path.read_text` calls, one per report, and nothing else read (#1049)
        self.assertEqual(self.read_paths, self.reports)
        recorded = self.recorded(self.record)
        self.assertEqual(len(recorded), 27)
        self.assertEqual(self.replayed, recorded)
        self.assertIn("RESULT: grade-set over 27 corners x 9 variants", self.out)

    def test_a_row_moved_to_an_appendix_is_missing_from_the_replay(self):
        """One corner's row moved, unchanged, out of `Result`: the record
        still holds 27 valid rows and the replay compares 26."""
        cell = "`ff/3.300V/-40C`"
        row = self.result_row(cell.strip("`"))
        moved = self.record.replace(row + "\n", "") + self.appendix(row)
        self.assertEqual(moved.count(row), 1)
        recorded = self.recorded(moved)
        self.assertEqual(len(recorded), 26)
        self.assertEqual(recorded, {c: stated for c, stated in self.replayed.items() if c != cell})

    def test_a_changed_row_is_not_vouched_for_by_its_original_in_an_appendix(self):
        """A `Result` row restated to a shorter high width than the reports
        support, its original kept under another heading: the replay compares
        the changed row, the one the record's readers take."""
        cell = "`ff/2.970V/-40C`"
        row = self.result_row(cell.strip("`"))
        supported, shorter = "| 6 ns | `4:F 6:P ", "| 4 ns (grid floor) | `4:P 6:P "
        self.assertEqual(row.count(supported), 1)
        changed = self.record.replace(row, row.replace(supported, shorter)) + self.appendix(row)
        self.assertEqual(changed.count(row), 1)
        recorded = self.recorded(changed)
        self.assertEqual(len(recorded), 27)
        self.assertEqual([c for c in recorded if recorded[c] != self.replayed[c]], [cell])
        self.assertEqual(self.replayed[cell], ("6 ns", "4 ns", "`4:F 6:P 8:P 10:P 12:P 14:P`", "`4:P 6:P 8:P 10:P`"))
        self.assertEqual(recorded[cell], ("4 ns", "4 ns", "`4:P 6:P 8:P 10:P 12:P 14:P`", "`4:P 6:P 8:P 10:P`"))

    def test_a_corner_stated_twice_in_the_result_table_is_refused(self):
        row = self.result_row("ff/2.970V/-40C")
        with self.assertRaisesRegex(AssertionError, "the Result table states a corner twice"):
            self.recorded(self.record.replace(row, f"{row}\n{row}"))


class CommittedRefreshReplayTest(CommittedSweepReplayTest):
    """The #939 re-collection on the committed netlist (the DUT copy of the
    #869 records, sha256 `62b5fa1d...`), one `klt sim --batch-set` report per
    variant: it replays its record the same way, every report ran the body
    frozen as the record's netlist snapshot, and the committed DUT copy is the
    one `sim/macro-smoke/testbench/` holds."""

    RECORD_ID = "20261222-123251-f385d44c"
    REPORT_NAME = "report.json"

    def test_every_report_ran_the_committed_dUT_and_its_snapshot(self):
        import hashlib

        dut = (REPO / "sim/macro-smoke/testbench/sram_256x32.noarray.spice").read_bytes()
        for report in sorted((REPO / "sim/min-clock-pulse/corners" / self.RECORD_ID).glob("*/report.json")):
            rep = json.loads(report.read_text())
            variant = report.parent.name.removeprefix("min_clk_")  # the member dir is the request stem
            snapshot = (REPO / f"sim/min-clock-pulse/netlist-snapshots/{self.RECORD_ID}.{variant}.spice").read_bytes()
            with self.subTest(variant=variant):
                self.assertEqual(rep["corner_count"], 27)
                self.assertEqual(rep["environment"]["netlist_sha256"], hashlib.sha256(snapshot).hexdigest())
                closure = {Path(e["path"]).name: e["sha256"] for e in rep["environment"]["netlist_closure"]}
                self.assertEqual(closure["sram_256x32.noarray.spice"], hashlib.sha256(dut).hexdigest())


def replayed_maps(rows) -> list:
    """The per-axis maps of a record's rows, as grade-set prints them."""
    return [[r[2].strip("`"), r[4].strip("`")] for r in rows]


class LayoutLoadRecordTest(unittest.TestCase):
    """The layout-load record (#1010) and the `_blload` decks it ran: its nine
    netlist snapshots are the committed decks byte for byte, its Result table
    reads through the one shared reader, it states no width the stand-in's
    record does not (no row moved), and it names the load file, its sha256
    and the part of the load that is not modelled."""

    def record(self) -> Path:
        path = REPO / PULSE_RECORD_LAYOUT
        self.assertTrue(path.is_file(), path)
        return path

    def test_snapshots_are_the_committed_decks(self):
        rid = self.record().stem
        for high, low in pulse.grid_points():
            tag = pulse.variant_tag(high, low)
            snapshot = REPO / f"sim/min-clock-pulse/netlist-snapshots/{rid}.{tag}.spice"
            deck = REPO / f"sim/min-clock-pulse/testbench/tb_min_clk_{tag}_blload.klt.spice"
            with self.subTest(variant=tag):
                self.assertEqual(snapshot.read_bytes(), deck.read_bytes(), "the snapshot is the deck as run")

    def test_result_table_reads_and_matches_the_stand_in_record(self):
        layout = pulse_result_rows(self.record().read_text(), "layout")
        standin = pulse_result_rows((REPO / PULSE_RECORD).read_text(), "stand-in")
        self.assertEqual(len(layout), 27)
        self.assertEqual([r[0] for r in layout], [r[0] for r in standin])
        self.assertEqual(layout, standin)  # no row moved between the two loads at the 2 ns grid
        self.assertEqual(replayed_maps(layout), replayed_maps(standin))

    def test_record_names_the_load_and_what_it_leaves_out(self):
        text = self.record().read_text()
        sha = hashlib.sha256(pulse.bl_load.LOAD_JSON.read_bytes()).hexdigest()
        self.assertIn(pulse.bl_load.LOAD_REL, text)
        self.assertIn(sha, text)
        self.assertIn("series resistance is not modelled", text)
        self.assertIn("243", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
