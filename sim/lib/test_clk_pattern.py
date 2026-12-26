#!/usr/bin/env python3
"""Offline contract tests for sim/clk-pattern/pattern.py (#1006).

The fixtures here are synthetic klt-sim reports built from SCENARIOS; no
fixture result is a measurement. Pinned:

- the stated per-corner minimum pair is the one the committed min-clock-pulse
  record's Result table states (parsed from that record, all 27 rows), and
  the four pair variants partition the matrix the way the bench claims;
- the per-cycle clock and stimulus are pulse.py's rule at a uniform shape:
  a 10/10 ns schedule reproduces the committed macro-smoke `V1CLK` card and
  stimulus cards, and a pair variant's times are `pulse.derived()`;
- the `phase` and `idle` schedules are the ones the decision record
  describes, every sampled op has a probe inside its own high phase, and no
  input transition leaves the low phase before its edge;
- gen-klt regenerates the committed bodies and requests byte for byte;
- the grader: PASS / FAIL / OPEN, a repeated corner_id refused (#839) by
  the guard it shares with pulse.py (#1043), and `fold-pairs` reporting a
  corner whose stated pair was not run as MISSING;
- the expected `wl_en` widths: the variant's own request probes, derived
  once per pair report after that guard and applied to each corner's own
  measurements (#1055).

Run: python3 sim/lib/test_clk_pattern.py   (or via `npm run test`)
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
from unittest.mock import patch

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "macro-smoke"))
sys.path.insert(0, str(LIB.parent / "min-clock-pulse"))
sys.path.insert(0, str(LIB.parent / "clk-pattern"))

import pattern  # noqa: E402
import pulse  # noqa: E402
import smoke  # noqa: E402
import klt_bench  # noqa: E402
from klt_bench import matrix_keys, report_label  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO = find_repo_root(Path(__file__))
MIN_PULSE_RECORD = REPO / "sim/min-clock-pulse/records/20261222-123251-f385d44c.md"
MACRO_SMOKE_BODY = REPO / "sim/macro-smoke/testbench/tb_macro_write_read.klt.spice"
ROW = re.compile(r"^\| `(?P<label>[^`]+)` \| (?P<high>[\d.]+) ns[^|]*\| `[^`]*` \| (?P<low>[\d.]+) ns[^|]*\| `[^`]*` \|$")


def recorded_pairs() -> dict:
    """label -> (high, low) from the committed record's Result table."""
    pairs = {}
    for line in MIN_PULSE_RECORD.read_text().splitlines():
        m = ROW.match(line)
        if m:
            pairs[m["label"]] = (float(m["high"]), float(m["low"]))
    return pairs


def vclk(body: str) -> str:
    return next(l for l in body.splitlines() if l.startswith("V1CLK "))


def stimulus_cards(body: str) -> dict:
    """{source: card} of the body's 0..1 input sources: every `V1` card but the clock."""
    return {l.split()[0]: l for l in body.splitlines() if l.startswith("V1") and not l.startswith("V1CLK ")}


def content_lines(text: str) -> list[str]:
    return [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("*")]


def without_tail(text: str) -> list[str]:
    """Content lines minus `pattern.TAIL`, which render_body writes before
    its final `.option` card."""
    lines = content_lines(text)
    return lines[: -len(pattern.TAIL) - 1] + [lines[-1]]


class StatedPairTest(unittest.TestCase):
    def test_matches_the_committed_record_row_by_row(self):
        recorded = recorded_pairs()
        self.assertEqual(len(recorded), 27)
        for p, v, t in matrix_keys():
            label = report_label(p, v, t)
            self.assertEqual(pattern.stated_pair(label), recorded[label], label)

    def test_pair_variants_partition_the_matrix(self):
        labels = [report_label(p, v, t) for p, v, t in matrix_keys()]
        seen = []
        for label in labels:
            tag = pulse.variant_tag(*pattern.stated_pair(label))
            self.assertIn(tag, pattern.PAIRS, label)
            if tag != pattern.ENVELOPE:
                seen.append(label)
                self.assertIn(label, pattern.stated_corners(tag))
        self.assertEqual(sorted(seen), sorted(set(seen)))
        self.assertEqual(len(seen), 26)
        self.assertEqual(pattern.stated_corners(pattern.ENVELOPE), ["ss/2.970V/125C"])  # its one tight corner; its request runs all 27
        for tag, (high, low) in pattern.PAIRS.items():
            self.assertEqual(tag, pulse.variant_tag(high, low))
            for label in pattern.stated_corners(tag):
                self.assertEqual(pattern.stated_pair(label), (high, low))

    def test_requests_carry_the_stated_corners(self):
        counts = {tag: len(pattern.request(tag)["corners"].get("units", [])) for tag in pattern.PAIRS}
        self.assertEqual(counts, {"h06_l04": 20, "h04_l04": 2, "h08_l04": 4, "h08_l06": 27})
        for tag in ("phase", "idle"):
            block = pattern.request(tag)["corners"]
            n = len(block["process"]) * len(block["supply_v"]["vvdd"]) * len(block["temperature_c"])
            self.assertEqual(n, 27, tag)


class ScheduleTest(unittest.TestCase):
    def test_uniform_10_10_is_the_macro_smoke_clock_and_stimulus(self):
        """A uniform 10/10 ns schedule writes the committed macro-smoke cards:
        the clock by `clk_card`, each input by the breakpoints `body()` times
        per cycle through the shared `klt_bench.pwl` (#1042)."""
        rises = [pulse.edge(i, 20.0) for i in range(len(smoke.OPS))]
        self.assertEqual(pattern.clk_card(rises, [10.0] * len(rises)), vclk(MACRO_SMOKE_BODY.read_text()))
        with patch.object(pattern, "schedule", return_value=[(10.0, 10.0)] * len(smoke.OPS)):
            ours = stimulus_cards(pattern.body("phase"))
        theirs = stimulus_cards(MACRO_SMOKE_BODY.read_text())
        self.assertEqual(len(theirs), 2 + 8 + 32 + 32)  # CEN, GWEN, A0..7, D0..31, WEN0..31
        self.assertEqual(ours, theirs)

    def test_pair_timing_is_pulse_derived(self):
        for tag, (high, low) in pattern.PAIRS.items():
            tm = pattern.timing(tag)
            d = pulse.derived(high, low)
            self.assertEqual(tm["rises"], [pulse.edge(i, d["PERIOD"]) for i in range(len(smoke.OPS))])
            self.assertEqual(tm["samples"][1:], [d["SAMPLE"]] * (len(smoke.OPS) - 1))
            self.assertEqual(tm["setups"][1:], [d["SETUP"]] * (len(smoke.OPS) - 1))
            self.assertEqual(tm["end"], pulse.edge(len(smoke.OPS) - 1, d["PERIOD"]) + d["PERIOD"])
            body = pattern.body(tag)
            self.assertEqual(vclk(body), vclk(pulse.gen_klt(high, low)))
            # this bench keeps its own DUT copy; the pulse-width bench includes the macro-smoke file
            expect = [smoke.DUT_INCLUDE if ln == pulse.DUT_INCLUDE else ln for ln in content_lines(pulse.gen_klt(high, low))]
            self.assertEqual(without_tail(body), expect)

    def test_one_body_one_v1clk_and_the_probes(self):
        for tag in pattern.tags():
            body = pattern.body(tag)
            self.assertEqual(sum(l.startswith("V1CLK ") for l in body.splitlines()), 1, tag)
            self.assertEqual(content_lines(body)[-len(pattern.TAIL) - 1:-1], pattern.TAIL, tag)
            self.assertEqual(content_lines(body)[-1], ".option method=gear reltol=2e-3 abstol=1e-12 itl4=100", tag)

    def test_phase_alters_exactly_four_phases(self):
        sched = pattern.schedule("phase")
        altered = [i for i, s in enumerate(sched) if s != (pattern.NORMAL, pattern.NORMAL)]
        self.assertEqual(altered, [2, 3, 4, 6])
        self.assertEqual([sched[i] for i in altered], [(8.0, 10.0), (10.0, 6.0), (10.0, 100.0), (100.0, 10.0)])
        self.assertEqual(pattern.ops_of("phase"), list(smoke.OPS))
        card = vclk(pattern.body("phase"))
        for want in ("45n 0 45.1n 1 53n 1 53.1n 0 63n 0", "73n 1 73.1n 0 79n 0", "89n 1 89.1n 0 189n 0", "209.1n 1 309n 1 309.1n 0 319n 0"):
            self.assertIn(want, card)

    def test_idle_cycles_are_cen_high_and_unsampled(self):
        ops = pattern.ops_of("idle")
        self.assertEqual(ops[:8], list(smoke.OPS[:8]))
        self.assertEqual(ops[13:], [smoke.OPS[9], ("read 3C after idle", 0, 1, 0x3C, 0x00000000, smoke.M32, 0x12345678)])
        for label, op in zip([c[0] for c in pattern.IDLE_CYCLES], ops[8:13]):
            self.assertEqual(op, (label, 1, 0, 0xA7, 0x00000000, 0x00000000, None))
        sched = pattern.schedule("idle")
        self.assertEqual([sched[i][0] for i in range(8, 13)], [0.5, 1.0, 10.0, None, 3.0])
        self.assertEqual([sched[i][1] for i in range(8, 13)], [10.0, 1.0, 10.0, 10.0, 10.0])
        card = vclk(pattern.body("idle"))
        self.assertNotIn("195.1n", card)  # the no-edge cycle leaves CLK low from 187.6n to 207.5n
        self.assertIn("187.5n 1 187.6n 0 207.5n 0 207.6n 1 210.5n 1", card)

    def test_idle_cycles_change_no_input(self):
        bits = smoke.op_bits(pattern.ops_of("idle"))
        for i in range(9, 13):
            self.assertFalse(any(v[i] != v[i - 1] for v in bits.values()), i)  # the 1 ns low before op 10 carries no transition

    def test_probe_inside_high_and_inputs_inside_low(self):
        for tag in pattern.tags():
            tm, sched = pattern.timing(tag), pattern.schedule(tag)
            for i, (high, _) in enumerate(sched):
                if pattern.ops_of(tag)[i][6] is not None:
                    self.assertIsNotNone(high, (tag, i))
                    self.assertLess(tm["samples"][i], high, (tag, i))
                    self.assertGreater(tm["samples"][i], 0.0, (tag, i))
                setup = tm["setups"][i]
                low_before = sched[i - 1][1] if i else smoke.FIRST_EDGE
                self.assertGreaterEqual(setup, 0.0, (tag, i))
                self.assertLess(setup, low_before, (tag, i))
                changes = any(v[i] != v[i - 1] for v in smoke.op_bits(pattern.ops_of(tag)).values())
                if changes:
                    self.assertGreater(setup, 0.0, (tag, i))
                if high is None:
                    self.assertIsNone(tm["rises"][i], (tag, i))
                    self.assertIsNone(pattern.ops_of(tag)[i][6], (tag, i))

    def test_wlen_probes_count_active_cycles(self):
        names = [m["name"] for m in pattern.wlen_measures("h06_l04")]
        self.assertEqual([n for n in names if n.startswith("wlen_")], [f"wlen_op{i}" for i in (1, 2, 3, 4, 5, 6, 7, 9)])
        self.assertEqual([m["spice"] for m in pattern.wlen_measures("h06_l04") if m["name"] == "clk_to_wlen_op9"],
                         [".meas tran clk_to_wlen_op9 trig v(d_clk) val=0.5 rise=10 targ v(d_wlen) val=0.5 rise=8"])
        self.assertEqual([m["name"] for m in pattern.wlen_measures("idle") if m["name"].startswith("wlen_")][-1], "wlen_op14")

    def test_wlen_measures_builds_its_schedule_once(self):
        """The card builder reads its variant's schedule once per call, not once per op (#1055)."""
        for tag in pattern.tags():
            with self.subTest(tag=tag), patch.object(pattern, "schedule", wraps=pattern.schedule) as sched:
                pattern.wlen_measures(tag)
            self.assertEqual(sched.call_count, 1)


class GenKltTest(unittest.TestCase):
    def test_gen_all_regenerates_the_committed_files(self):
        for p in pattern.gen_all():
            self.assertTrue(p.exists(), p)

    def test_gen_all_is_idempotent(self):
        before = {t: pattern.body(t) for t in pattern.tags()}
        pattern.gen_all()
        self.assertEqual(before, {t: pattern.body(t) for t in pattern.tags()})
        self.assertEqual(json.loads((pattern.REQ_DIR / "clkpat_idle.json").read_text()), pattern.request("idle"))


def stub_corner(label: str, vdd: float, case: str, tag: str) -> dict:
    process, temp = label.split("/")[0], int(label.split("/")[2][:-1])
    measurements = []
    if case != "E":
        for i, op in enumerate(pattern.ops_of(tag)):
            if op[6] is None:
                continue
            for bit in range(32):
                value = vdd if (op[6] >> bit) & 1 else 0.0
                if (i, bit) == (3, 0) and case == "F":
                    value = 0.0 if (op[6] >> bit) & 1 else vdd
                if (i, bit) == (3, 0) and case == "U":
                    value = vdd / 2
                measurements.append({"name": f"q{bit}_op{i}", "value": value, "unit": "V", "status": "pass"})
        if tag in pattern.PAIRS:
            for i in (1, 2, 3, 4, 5, 6, 7, 9):
                measurements.append({"name": f"wlen_op{i}", "value": 2.5e-9, "unit": "s", "status": "pass"})
                measurements.append({"name": f"clk_to_wlen_op{i}", "value": 1.5e-9, "unit": "s", "status": "pass"})
    return {
        "corner_id": label,
        "process": process,
        "supply_v": {"vvdd": vdd},
        "temperature_c": temp,
        "status": "error" if case == "E" else "pass",
        "measurements": measurements,
        "diagnostics": [],
    }


def fixture(tag: str, cases: dict) -> dict:
    return {
        "schema_version": 3,
        "netlist": {"path": f"sim/clk-pattern/testbench/tb_clkpat_{tag}.klt.spice", "scope": "repo"},
        "status": "pass",
        "corners": [stub_corner(lbl, 3.3, case, tag) for lbl, case in cases.items()],
    }


class GraderTest(unittest.TestCase):
    def run_cmd(self, cmd, reports):
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out):
            paths = []
            for k, rep in enumerate(reports):
                p = Path(d) / f"{k}.json"
                p.write_text(json.dumps(rep))
                paths.append(p)
            code = pattern.main([cmd] + [str(p) for p in paths])
        return code, out.getvalue()

    def test_check_klt_pass_fail_open(self):
        status = {"P": "PASS", "F": "FAIL", "U": "FAIL", "E": "OPEN"}
        for case, code in (("P", 0), ("F", 1), ("U", 1), ("E", 2)):
            with self.subTest(case=case):
                code_got, out = self.run_cmd("check-klt", [fixture("phase", {"tt/3.300V/25C": case})])
                self.assertEqual(code_got, code)
                self.assertIn(f"RESULT: tt/3.300V/25C phase {status[case]} (", out)
                self.assertIn(f"RESULT: phase = {status[case]} over 1 corners", out)

    def test_pair_wlen_is_graded_against_2ns(self):
        for width, status, code in ((2.0e-9, "PASS", 0), (1.9e-9, "FAIL", 1), (None, "OPEN", 2)):
            with self.subTest(width=width):
                rep = fixture("h04_l04", {"ff/3.630V/-40C": "P"})
                m = next(m for m in rep["corners"][0]["measurements"] if m["name"] == "wlen_op3")
                m["value"] = width
                got, out = self.run_cmd("check-klt", [rep])
                self.assertEqual(got, code)
                self.assertIn(f"RESULT: ff/3.630V/-40C h04_l04 {status} (", out)
                _, out = self.run_cmd("fold-pairs", [rep])
                self.assertIn(f"variant=h04_l04 {status}", out)

    def test_check_klt_fail_outranks_a_later_open(self):
        reps = [fixture("phase", {"tt/3.300V/25C": "F"}), fixture("idle", {"tt/3.300V/25C": "E"})]
        self.assertEqual(self.run_cmd("check-klt", reps)[0], 1)

    def test_check_klt_refuses_repeated_corner(self):
        rep = fixture("idle", {"tt/3.300V/25C": "P"})
        rep["corners"] *= 2
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code, out = self.run_cmd("check-klt", [rep])
        self.assertEqual(code, 1)
        self.assertNotIn("RESULT:", out)
        self.assertIn("appears 2 times", err.getvalue())

    def test_each_clock_grader_refuses_through_the_shared_guard(self):
        """Neither clock grader counts ids of its own: each refusal is
        `klt_bench.refuse_repeated_corners` (#1043), called before any row is
        graded, so these bare repeated rows never reach an OPS walker."""
        repeated = [{"corner_id": "ff_-40c_2.97v"}] * 2
        for module, path, tag in (
            (pulse, "sim/min-clock-pulse/testbench/tb_min_clk_h06_l10.klt.spice", "h06_l10"),
            (pattern, "sim/clk-pattern/testbench/tb_clkpat_idle.klt.spice", "idle"),
        ):
            with self.subTest(grader=module.__name__):
                self.assertIs(module.refuse_repeated_corners, klt_bench.refuse_repeated_corners)
                self.assertIs(module.DuplicateCornerError, klt_bench.DuplicateCornerError)
                sentinel = klt_bench.DuplicateCornerError(tag, {})
                with patch.object(module, "refuse_repeated_corners", side_effect=sentinel) as guard:
                    with self.assertRaises(klt_bench.DuplicateCornerError) as ctx:
                        module.grade_report({"netlist": {"path": path}, "corners": repeated})
                guard.assert_called_once_with(tag, repeated)
                self.assertIs(ctx.exception, sentinel)

    def test_a_refused_pair_report_derives_no_width_names(self):
        """The names a pair report expects are derived after the shared guard
        (#1055), so a report the guard refuses builds no width card."""
        repeated = [{"corner_id": "ff/3.300V/-40C"}] * 2
        with patch.object(pattern, "wlen_measures", wraps=pattern.wlen_measures) as cards, self.assertRaises(klt_bench.DuplicateCornerError):
            pattern.grade_report({"netlist": {"path": "sim/clk-pattern/testbench/tb_clkpat_h04_l04.klt.spice"}, "corners": repeated})
        cards.assert_not_called()

    def test_expected_width_names_are_the_requests_probes(self):
        """The names a report expects are the `wl_en` widths its variant's
        committed request measures, in cycle order: the grader cannot ask
        for a width the deck does not measure."""
        for tag in pattern.PAIRS:
            req = json.loads((pattern.REQ_DIR / f"clkpat_{tag}.json").read_text())
            with self.subTest(tag=tag):
                self.assertEqual(pattern.wlen_names(tag), [m["name"] for m in req["measurements"] if m["name"].startswith("wlen_")])

    def test_report_derives_its_width_names_once(self):
        """`grade_report` derives the names a pair report expects once per
        report and grades each corner's own measurements against them
        (#1055): one card-list build and one schedule build over all 27
        corners, where every corner used to rebuild both. A pattern report,
        and a report with no corner to grade, build neither."""
        labels = [report_label(p, v, t) for p, v, t in matrix_keys()]
        self.assertEqual(len(labels), 27)
        for tag in pattern.tags():
            cases = dict.fromkeys(labels, "P")
            cases[labels[0]], cases[labels[1]] = "F", "E"
            want = dict.fromkeys(labels, "PASS")
            want[labels[0]], want[labels[1]] = "FAIL", "OPEN"
            rep = fixture(tag, cases)
            builds = (0, 0)
            if tag in pattern.PAIRS:
                builds = (1, 1)
                next(m for m in rep["corners"][2]["measurements"] if m["name"] == "wlen_op3")["value"] = 1.9e-9
                rep["corners"][3]["measurements"] = [m for m in rep["corners"][3]["measurements"] if m["name"] != "wlen_op3"]
                want[labels[2]], want[labels[3]] = "FAIL", "OPEN"
            with self.subTest(tag=tag), patch.object(pattern, "wlen_measures", wraps=pattern.wlen_measures) as cards, patch.object(pattern, "schedule", wraps=pattern.schedule) as sched:
                got, verdicts = pattern.grade_report(rep)
            self.assertEqual(got, tag)
            self.assertEqual({cid: v["status"] for cid, v in verdicts.items()}, want)
            self.assertEqual((cards.call_count, sched.call_count), builds)
        with patch.object(pattern, "wlen_measures", wraps=pattern.wlen_measures) as cards:
            self.assertEqual(pattern.grade_report(fixture("h04_l04", {})), ("h04_l04", {}))
        cards.assert_not_called()

    def test_grade_widths_reads_the_named_widths(self):
        """`grade_widths` takes the expected names and one corner's own
        widths: the 2 ns floor, a missing width opening only a PASS, and a
        short width failing any verdict."""
        names = ["wlen_op1", "wlen_op3"]
        full = {"wlen_op1": 2.5, "wlen_op3": 2.0, "clk_to_wlen_op1": 0.0}
        for wl, status, want in (
            (full, "PASS", "PASS"),
            (full, "FAIL", "FAIL"),
            ({**full, "wlen_op3": pattern.WLEN_MIN}, "PASS", "PASS"),
            ({**full, "wlen_op3": 1.999}, "PASS", "FAIL"),
            ({**full, "wlen_op1": -1.0}, "OPEN", "FAIL"),
            ({**full, "wlen_op3": None}, "PASS", "OPEN"),
            ({"wlen_op1": 2.5}, "PASS", "OPEN"),
            ({"wlen_op1": None}, "FAIL", "FAIL"),
            ({}, "OPEN", "OPEN"),
        ):
            with self.subTest(wl=wl, status=status):
                self.assertEqual(pattern.grade_widths(names, status, wl), want)

    def test_check_klt_uses_each_variants_ops(self):
        rep = fixture("idle", {"tt/3.300V/25C": "P"})
        for c in rep["corners"]:
            c["measurements"] = [m for m in c["measurements"] if not m["name"].endswith("_op13")]
        code, out = self.run_cmd("check-klt", [rep])
        self.assertEqual(code, 2)  # the idle bench's own read (op13) is unmeasured -> OPEN

    def test_fold_pairs_missing_not_inferred(self):
        reps = [
            fixture("h06_l04", {"ff/2.970V/-40C": "P"}),
            fixture("h04_l04", {"ff/3.300V/-40C": "P"}),
            fixture("h08_l04", {"ss/2.970V/25C": "P"}),
            fixture("h08_l06", {"ss/2.970V/125C": "P"}),
        ]
        code, out = self.run_cmd("fold-pairs", reps)
        self.assertEqual(code, 2)
        self.assertIn("PAIR: ff/2.970V/-40C stated=(6,4) variant=h06_l04 PASS wlen_min=2.500ns", out)
        self.assertIn("PAIR: ff/3.300V/-40C stated=(4,4) variant=h04_l04 PASS wlen_min=2.500ns", out)
        self.assertIn("PAIR: ss/2.970V/125C stated=(8,6) variant=h08_l06 PASS wlen_min=2.500ns", out)
        self.assertIn("PAIR: tt/3.300V/25C stated=(6,4) variant=h06_l04 MISSING (not run at this corner)", out)
        self.assertIn("0 FAIL, 23 OPEN or MISSING", out)
        self.assertNotIn("h08_l06 PASS", "".join(l for l in out.splitlines() if "tt/3.300V/25C" in l))

    def test_fold_pairs_fail_and_refuse_pattern_report(self):
        reps = [fixture("h08_l04", {"ss/2.970V/25C": "F"}), fixture("h08_l06", {"ss/2.970V/125C": "E"})]
        code, out = self.run_cmd("fold-pairs", reps)
        self.assertEqual(code, 1)
        self.assertIn("variant=h08_l04 FAIL", out)
        self.assertIn("variant=h08_l06 OPEN", out)
        code, out = self.run_cmd("fold-pairs", [fixture("phase", {"tt/3.300V/25C": "P"})])
        self.assertEqual(code, 1)


class TestDecisionRecordSetupHold(unittest.TestCase):
    """The Answer table's one-bound-for-all-corners setup/hold numbers are the
    most demanding (largest) Liberty value over all 27 views, not one corner's."""

    def test_answer_row_is_worst_case_over_the_views(self):
        worst: dict = {}
        views = sorted((REPO / "views" / "liberty").glob("*.lib"))
        self.assertEqual(len(views), 27)
        for view in views:
            pin, kind = None, None
            for line in view.read_text().splitlines():
                if m := re.match(r"\s*(?:pin|bus)\s*\((\w+)", line):
                    pin = m[1]
                elif m := re.search(r"timing_type\s*:\s*(\w+)", line):
                    kind = m[1].split("_")[0]
                elif kind in ("setup", "hold") and (m := re.search(r'values\s*\("([^"]+)"', line)):
                    key = (pin, kind)
                    worst[key] = max(float(m[1]), worst.get(key, float("-inf")))
        record = (REPO / "spec" / "clock-pulse-bound-decision.md").read_text()
        row = next(l for l in record.splitlines() if l.startswith("| `CEN`, `GWEN`, `WEN`, `A`, `D`"))
        clauses = re.findall(
            r"setup at least (-?[\d.]+) ns and hold at least (-?[\d.]+) ns for ((?:`\w+`(?:, )?)+)", row)
        stated = {}
        for setup, hold, pins in clauses:
            for pin in re.findall(r"`(\w+)`", pins):
                stated[pin, "setup"], stated[pin, "hold"] = float(setup), float(hold)
        self.assertEqual(stated, worst)

    def test_answer_rows_name_their_gaps(self):
        """The Answer table is read on its own, so each row carries its gap."""
        record = (REPO / "spec" / "clock-pulse-bound-decision.md").read_text()
        rows = {l.split("|")[1].strip(): l for l in record.splitlines() if l.startswith("| ")}
        for phase in ("high", "low"):
            row = rows[f"`CLK` {phase} width, per corner"]
            self.assertIn("20 fF", row)
            self.assertIn("not shown at the layout-derived", row)
        row = next(r for k, r in rows.items() if k.startswith("`CEN`, `GWEN`, `WEN`"))
        for gap in ("`CEN` rise in setup", "`CEN` fall in hold",
                    "`WEN` rise in setup", "`WEN` fall in hold"):
            self.assertIn(gap, row)


if __name__ == "__main__":
    unittest.main(verbosity=2)
