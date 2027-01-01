#!/usr/bin/env python3
"""Offline contract tests for sim/macro-timing/timing.py (#559).

No ngspice, no PDK, no fleet. The reports built here are hand-made STUBS in
the real klt-sim-report shape: they exercise the generator's stimulus
contract (where an input transition lands, what each trial samples) and the
grader's contract (50 %-of-VDD crossing delays, PASS/FAIL/OPEN verdicts, the
setup/hold bracket and its sentinels, the Q transition decks' paired 10-90 %
edges with their ambiguous, missing and unmeasured outcomes (#838), and
since #582 the fail-closed join of
report rows to the matrix: a corner carried twice is OPEN by name in either
row order and an off-grid supply or temperature fills no row), not physical
evidence, and
nothing here may be quoted as a measurement.

Run: python3 sim/lib/test_macro_timing.py   (or via `npm run test`)
"""
from __future__ import annotations

import copy
import gc
import hashlib
import io
import json
import math
import re
import sys
import tempfile
import unittest
import weakref
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "macro-smoke"))
sys.path.insert(0, str(LIB.parent / "macro-timing"))

import klt_bench  # noqa: E402
import record_markdown as rm  # noqa: E402
import timing as mt  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO = find_repo_root(Path(__file__))
SMOKE_BODY = REPO / "sim/macro-smoke/testbench/tb_macro_write_read.klt.spice"

# The first timed read of the committed CLK-to-Q decks as the stubs below
# expect it, stated here and not read from the module under test: three
# opening cycles, the settling read at cycle 3, the five timed reads at
# cycles 4 to 8. A grader that times any other cycle disagrees with them.
FIRST_TIMED = 4


def array_block(text: str) -> list[str]:
    lines = text.splitlines()
    a = next(i for i, l in enumerate(lines) if l.startswith(".subckt sram_64x128_array"))
    b = next(i for i, l in enumerate(lines[a:], a) if l == ".ends")
    return lines[a : b + 1]


def stub_report(deck, values=None, crossings=None):
    """Build independent measurements across the ratified matrix, or an
    empty report when values are omitted. Only crossing levels scale with
    the corner supply. Scalar samples keep their supplied values."""
    import corner_matrix as cm

    path = f"sim/macro-timing/testbench/tb_macro_timing_{deck.name}.klt.spice"
    report = {"netlist": {"path": path}, "corners": []}
    if values is None:
        return report

    crossings = crossings or {}
    fractions = {mt.CLK_SERIES: mt.CLK_FRACTION}
    if crossings:
        fractions.update((name, fraction) for _, name, fraction in mt.q_probes(deck))

    for proc, temp, supply in cm.corners():
        vdd = float(supply)
        measurements = [{"name": name, "value": value, "status": "pass"} for name, value in values.items()]
        for name, points in crossings.items():
            measurements.append({
                "name": name, "value": len(points), "status": "pass",
                "crossings": {
                    "times": [t for t, _ in points],
                    "edges": [edge for _, edge in points],
                    "truncated": False,
                    "level": fractions[name] * vdd,
                },
            })
        report["corners"].append({
            "corner_id": klt_bench.report_label(proc, vdd, temp),
            "status": "pass",
            "supply_v": {"vvdd": vdd},
            "measurements": measurements,
            "process": proc,
            "temperature_c": int(temp),
        })
    return report


class GenTest(unittest.TestCase):
    def test_gen_is_idempotent_and_regenerates_committed_files(self):
        with tempfile.TemporaryDirectory() as td:
            mt.TB_DIR, mt.REQ_DIR = Path(td) / "tb", Path(td) / "req"
            try:
                first = {p.name: p.read_bytes() for p in mt.gen_all()}
                second = {p.name: p.read_bytes() for p in mt.gen_all()}
            finally:
                mt.TB_DIR, mt.REQ_DIR = mt.HERE / "testbench", mt.HERE / "requests"
        self.assertEqual(first, second)
        # the decks' own requests sit directly in requests/; requests/followup/
        # is derived from the committed reports and pinned by FollowupTest
        committed = {p.name: p.read_bytes() for p in (mt.TB_DIR).glob("*")}
        committed.update({p.name: p.read_bytes() for p in mt.REQ_DIR.glob("*.json")})
        self.assertEqual(first, committed, "run: python3 sim/macro-timing/timing.py gen-klt")

    def test_generated_deck_and_followup_use_the_request_netlist_name(self):
        klt_request = mt.klt_request

        def renamed_request(dk, **kwargs):
            request = klt_request(dk, **kwargs)
            request["netlist"] = "../testbench/renamed.spice"
            return request

        dk = mt.deck_clkq(20)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            out = root / "campaign" / "recollection" / "retry"
            out.mkdir(parents=True)
            with patch.multiple(
                mt, TB_DIR=root / "testbench", REQ_DIR=root / "requests", klt_request=renamed_request
            ):
                body, request_path = mt.gen_all([dk.name])
                followup = mt.followup_request(dk, klt_bench.matrix_keys()[:1], out)

            request = json.loads(request_path.read_text())
            self.assertEqual((request_path.parent / request["netlist"]).resolve(strict=True), body)
            self.assertEqual(body.read_text(), mt.gen_klt(dk))
            self.assertFalse(Path(followup["netlist"]).is_absolute())
            self.assertEqual((out / followup["netlist"]).resolve(strict=True), body)

    def test_dut_include_and_reduced_array_are_the_macro_smoke_bench(self):
        body = mt.gen_klt(mt.deck_clkq(20))
        self.assertIn(mt.DUT_INCLUDE, body.splitlines())
        self.assertEqual(array_block(body), array_block(SMOKE_BODY.read_text()))

    def test_reduced_array_follows_the_ops_it_is_given(self):
        """smoke.reduced_array() populates the rows of the `ops` passed in and
        defaults to smoke's own OPS."""
        import smoke

        def rows(ops=None):
            out = []
            smoke.reduced_array(out.append) if ops is None else smoke.reduced_array(out.append, ops)
            return {m.group(1) for m in (re.match(r"Xr(\d+)c0 ", x) for x in out) if m}

        self.assertEqual(rows(), {"0", "15", "41"})
        other = [(0, 1, 1, 0x08, 0, 0)]  # address 0x08 -> row 2
        self.assertEqual(rows(other), {"2"})

    def test_requests_sweep_the_ratified_matrix(self):
        import corner_matrix as cm

        for name in mt.DECKS:
            req = mt.klt_request(mt.DECKS[name]())
            self.assertEqual([p["name"] for p in req["corners"]["process"]], list(cm.PROCESSES))
            self.assertEqual(req["corners"]["temperature_c"], [int(t) for t in cm.TEMPS])
            self.assertEqual(req["corners"]["supply_v"]["vvdd"], [float(v) for v in cm.VDDS])
            self.assertTrue(req["analysis"]["args"].startswith("0.02n "))
            self.assertEqual(req["options"]["timeout_s"], 1500)

    def test_transition_decks_are_the_delay_decks_circuit_with_wider_series(self):
        """A transition deck is its delay deck's circuit, stimulus, transient
        and load: the bodies agree from the `.include` down, and the request
        differs only in the netlist it names and in each Q bit's two extra
        crossing series, at 10 % and 90 % of the corner's own VDD."""
        for load_ff in (20, 100):
            with self.subTest(load_ff=load_ff):
                delay, slew = mt.deck_clkq(load_ff), mt.deck_clkq(load_ff, slew=True)
                self.assertEqual((slew.name, slew.qload, slew.ops, slew.late), (f"clkq_slew_c{load_ff}", load_ff, delay.ops, delay.late))
                self.assertEqual(slew.levels, (0.1, 0.5, 0.9))
                circuit = lambda dk: mt.gen_klt(dk).split(".include", 1)[1]
                self.assertEqual(circuit(slew), circuit(delay))
                a, b = mt.klt_request(delay), mt.klt_request(slew)
                self.assertEqual({k: v for k, v in a.items() if k not in ("netlist", "measurements")}, {k: v for k, v in b.items() if k not in ("netlist", "measurements")})
                self.assertEqual(a["measurements"][:193], b["measurements"][:193])
                self.assertEqual(len(b["measurements"]), 289)
                self.assertEqual([m["name"] for m in b["measurements"][192:195]], ["clk_x", "q0_x10", "q0_x"])
                self.assertEqual([m["crossings"]["level"]["fraction"] for m in b["measurements"][192:195]], [0.5, 0.1, 0.5])
                self.assertEqual(b["measurements"][195], {"name": "q0_x90", "crossings": {"signal": "v(Qn0)", "level": {"frac_of": "vvdd", "fraction": 0.9}, "edge": "either"}})


class StimulusTest(unittest.TestCase):
    def test_offset_is_the_50_percent_distance_to_the_clk_50_percent(self):
        """An input PWL corner at edge+off ramps over TRISE, so its 50 % point
        sits edge+off+TRISE/2: exactly `off` after the CLK 50 % point
        (edge+TRISE/2). The convention the record states is the one drawn."""
        dk = mt.deck_arc_a("r")
        sig = mt.signals(dk)
        t = mt.deck_arc_d()
        sd = mt.signals(t)
        k = next(k for k, o in enumerate(t.ops) if o[0].startswith("D setup"))
        for i, off in enumerate(mt.BIT_OFFSETS):
            corner = next(x for x in sd[f"D{i}"][1:] if mt.edge(k) - 5 < x[0] < mt.edge(k) + 2)
            self.assertAlmostEqual(corner[0], mt.edge(k) + off, places=9)
            self.assertEqual(corner[1], 1)
        self.assertEqual(sig["A2"][1:], [(mt.edge(1) - mt.SETUP, 1)], "A2 is 1 in both 0xA7 and 0x3C: only the init write moves it")

    def test_write_zero_deck_moves_d_against_a_word_of_ones(self):
        """`arc_d_zero` (#840) is `arc_d`'s opposite polarity on the same grid:
        the setup sweep's `D[i]` FALLS at grid point i out of a steady 1, the
        hold sweep's `D[i]` RISES at grid point i after falling SETUP before
        the edge, and the word is written all ones and read back first with
        `D` and `WEN` held still through that read."""
        dk = mt.deck_arc_d_zero()
        sd = mt.signals(dk)
        self.assertEqual([t["kind"] for t in dk.trials], ["setup", "hold"])
        for t in dk.trials:
            c, (pre,) = t["cycle"], t["pre"]
            self.assertEqual((t["sig"], t["mode"], t["reads"], t["bit_offs"]), ("D", mt.WRITE_ZERO, 0, mt.BIT_OFFSETS))
            self.assertEqual(pre, c - 1)
            restore, read = dk.ops[c - 2], dk.ops[pre]
            self.assertEqual((restore[1], restore[2], restore[3], restore[4], restore[5]), (0, 0, mt.T_ADDR, mt.DATA_T, 0))
            self.assertEqual((read[1], read[2], read[3], read[6]), (0, 1, mt.T_ADDR, mt.DATA_T), "the precondition reads the ones back")
            self.assertEqual(dk.ops[t["result"]][6], mt.DATA_P, "a word of captured zeros is the all-pass outcome")
            for i, off in enumerate(mt.BIT_OFFSETS):
                around = [x for x in sd[f"D{i}"][1:] if mt.edge(pre) - mt.SETUP - 1 < x[0] < mt.edge(c) + 2]
                wen = [x for x in sd[f"WEN{i}"][1:] if mt.edge(c - 2) < x[0] < mt.edge(c) + 2]
                self.assertEqual(wen, [], "WEN stays enabled from the restore through the trial")
                if t["kind"] == "setup":
                    self.assertEqual(len(around), 1, "D holds 1 through the read; the swept fall is its only move")
                    self.assertAlmostEqual(around[0][0], mt.edge(c) + off, places=9)
                    self.assertEqual(around[0][1], 0)
                else:
                    (fall_t, fall_v), (rise_t, rise_v) = around
                    self.assertAlmostEqual(fall_t, mt.edge(c) - mt.SETUP, places=9)
                    self.assertAlmostEqual(rise_t, mt.edge(c) + off, places=9)
                    self.assertEqual((fall_v, rise_v), (0, 1))

    def test_every_late_transition_is_a_change(self):
        for name, fn in mt.DECKS.items():
            dk = fn()
            for k, lates in dk.late.items():
                # nominal inputs of cycle k, late transitions of earlier cycles only
                prefix = mt.Deck(dk.name)
                prefix.ops = dk.ops[: k + 1]
                prefix.late = {c: v for c, v in dk.late.items() if c < k}
                before = mt.signals(prefix)
                for sig, off, value in lates:
                    # A moves as a whole address: only the bits that differ move
                    targets = [(f"A{b}", value >> b & 1) for b in range(8) if (value >> b & 1) != before[f"A{b}"][-1][1]] if sig == "A" else [(sig, value)]
                    self.assertTrue(targets, f"{name} cycle {k}: {sig} late no-op")
                    for s, v in targets:
                        self.assertNotEqual(before[s][-1][1], v, f"{name} cycle {k}: {s} late no-op")

    def test_trial_result_cycles_are_sampled_and_single_pin_trials_move_one_input(self):
        for name, fn in mt.DECKS.items():
            dk = fn()
            for t in dk.trials:
                self.assertIsNotNone(dk.ops[t["result"]][6], f"{name}: trial result unsampled")
                for k in t["pre"]:
                    self.assertIsNotNone(dk.ops[k][6], f"{name}: precondition unsampled")
                self.assertIn(t["cycle"], dk.late, f"{name}: trial cycle carries no transition")
                if t["bit_offs"] is None:
                    self.assertEqual(len(dk.late[t["cycle"]]), 1)
                    self.assertEqual(dk.late[t["cycle"]][0][1], t["off"])
                    self.assertIn(dk.late[t["cycle"]][0][0], ("A", "CEN", "GWEN"))
                    self.assertEqual(t["result"], t["cycle"] + (0 if t["mode"] == "read" else 1))
                else:
                    self.assertEqual(len(dk.late[t["cycle"]]), 32)
                    self.assertEqual(t["result"], t["cycle"] + 1)
                self.assertLessEqual(t["off"] if t["off"] is not None else 0, 8.0, "hold offsets must leave the next cycle's setup intact")


    def test_clkq_decks_mark_their_timed_reads(self):
        """#2373: a CLK-to-Q deck keeps the cycles its builder gave the timed
        reads -- the five alternating reads behind the settling read, the
        same on the delay and the transition deck at either load -- and it
        times one edge per bit of each."""
        for load_ff in (20, 100):
            for slew in (False, True):
                with self.subTest(load_ff=load_ff, slew=slew):
                    dk = mt.deck_clkq(load_ff, slew=slew)
                    self.assertEqual([o[0] for o in dk.ops[3:]], ["read P (untimed settle)"] + [f"timed read {i}" for i in range(5)])
                    self.assertEqual(dk.timed, [FIRST_TIMED + i for i in range(5)])
                    self.assertEqual([dk.ops[k][6] for k in dk.timed], [mt.DATA_T, mt.DATA_P, mt.DATA_T, mt.DATA_P, mt.DATA_T])
                    self.assertEqual(mt.timed_edges(dk), 160)


class FoldTest(unittest.TestCase):
    def test_setup_bracket(self):
        f = mt.fold({-1.0: "PASS", -0.75: "PASS", -0.5: "PASS", -0.25: "PASS", 0.0: "FAIL", 0.25: "FAIL"}, "setup")
        self.assertEqual((f["kind"], f["pass"], f["fail"]), ("bracket", -0.25, 0.0))
        self.assertEqual(mt.bracket_text(f, "setup"), "0.00 < T_su <= +0.25 ns")

    def test_hold_bracket(self):
        f = mt.fold({-1.0: "FAIL", -0.75: "FAIL", -0.5: "FAIL", -0.25: "PASS", 0.0: "PASS"}, "hold")
        self.assertEqual((f["kind"], f["pass"], f["fail"]), ("bracket", -0.25, -0.5))
        self.assertEqual(mt.bracket_text(f, "hold"), "-0.50 < T_h <= -0.25 ns")

    def test_sentinels(self):
        self.assertEqual(mt.fold({-1.0: "PASS", -0.75: "PASS"}, "hold")["kind"], "floor")
        self.assertEqual(mt.fold({-1.0: "FAIL"}, "setup")["kind"], "ceiling")
        f = mt.fold({-1.0: "PASS", -0.75: "OPEN"}, "setup")
        self.assertEqual((f["kind"], f["pass"]), ("OPEN", -1.0))
        self.assertEqual(mt.fold({-1.0: "OPEN", -0.75: "FAIL"}, "setup")["kind"], "OPEN")

    def test_pass_island_is_noted_not_smoothed(self):
        f = mt.fold({-1.0: "FAIL", -0.75: "PASS"}, "setup")
        self.assertEqual(f["kind"], "unresolved")  # a pass beyond the failure: no ceiling claim
        self.assertIn("non-monotonic", f["note"])
        text = mt.bracket_text(f, "setup")
        self.assertNotIn("fails at every swept offset", text)
        self.assertIn("non-monotonic: PASS at -0.75", text)

    def test_unmeasured_beyond_the_failure_is_not_a_ceiling(self):
        f = mt.fold({0.0: "FAIL", 0.75: "OPEN"}, "setup")
        self.assertEqual(f["kind"], "unresolved")
        text = mt.bracket_text(f, "setup")
        self.assertNotIn("fails at every swept offset", text)
        self.assertIn("unmeasured at +0.75", text)
        self.assertEqual(mt.fold({0.0: "FAIL", 0.75: "FAIL"}, "setup")["kind"], "ceiling")

    def test_bracket_text_carries_its_note(self):
        f = mt.fold({-1.0: "PASS", -0.5: "FAIL", 0.0: "PASS", 0.5: "OPEN"}, "setup")
        self.assertEqual(f["kind"], "bracket")
        self.assertIn("non-monotonic: PASS at +0", mt.bracket_text(f, "setup"))
        self.assertIn("unmeasured at +0.5", mt.bracket_text(f, "setup"))


class PulseReuseTest(unittest.TestCase):
    FLOOR_ROW = "| `ff/3.300V/-40C` | 4 ns (grid floor) |"  # the pinned record's own `ff` high-supply grid-floor row

    def pinned_lines(self) -> list[str]:
        return mt.PULSE_RECORD.read_text().splitlines(keepends=True)

    def table_of(self, lines) -> list[str]:
        """`pulse_width_table` of a record holding `lines` in place of the pinned one."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "r.md"
            p.write_text("".join(lines))
            return mt.pulse_width_table(p)

    def test_pulse_table_is_the_ratified_sweep_in_matrix_order(self):
        import corner_matrix as cm

        rows = mt.pulse_width_table()
        self.assertEqual(len(rows), len(cm.corner_ids()) + 2)
        self.assertEqual([r.split("|")[1].strip().strip("`") for r in rows[2:]], cm.corner_ids())
        self.assertEqual(sum(r.count("grid floor") for r in rows[2:]), 28, "2 high-axis + 26 low-axis floors")

    def test_pulse_table_refuses_a_record_without_rows(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "r.md"
            p.write_text("# nothing\n")
            with self.assertRaises(ValueError):
                mt.pulse_width_table(p)

    def test_pulse_table_accepts_a_string_path(self):
        self.assertEqual(mt.pulse_width_table(str(mt.PULSE_RECORD)), mt.pulse_width_table())

    def test_pulse_table_refuses_a_row_filed_under_another_voltage(self):
        # `3.301V` rounds to the same `3.30v` id: no row may be accepted for a corner it does not name
        lines = self.pinned_lines()
        i = next(k for k, l in enumerate(lines) if l.startswith(self.FLOOR_ROW))
        lines[i] = lines[i].replace("ff/3.300V/-40C", "ff/3.301V/-40C")
        with self.assertRaisesRegex(ValueError, r"missing: \['ff/3\.300V/-40C'\]; unexpected: \['ff/3\.301V/-40C'\]"):
            self.table_of(lines)

    def test_pulse_table_refuses_a_missing_corner(self):
        lines = [l for l in self.pinned_lines() if not l.startswith(self.FLOOR_ROW)]
        with self.assertRaisesRegex(ValueError, r"missing: \['ff/3\.300V/-40C'\]"):
            self.table_of(lines)

    def test_pulse_table_refuses_a_repeated_corner(self):
        # a second row under the same label used to replace the corner's own 4 ns grid-floor bound
        lines = self.pinned_lines()
        i = next(k for k, l in enumerate(lines) if l.startswith(self.FLOOR_ROW))
        lines.insert(i + 1, lines[i].replace("| 4 ns (grid floor) | `4:P", "| 12 ns | `4:F"))
        with self.assertRaisesRegex(ValueError, r"duplicate: \['ff/3\.300V/-40C'\]"):
            self.table_of(lines)

    def test_pulse_table_names_a_row_labelled_off_the_matrix_axes(self):
        # a label no axis spells (`3.3V`) is unexpected by name, not silently skipped as a non-row
        lines = self.pinned_lines()
        i = next(k for k, l in enumerate(lines) if l.startswith(self.FLOOR_ROW))
        lines[i] = lines[i].replace("ff/3.300V/-40C", "ff/3.3V/-40C")
        with self.assertRaisesRegex(ValueError, r"missing: \['ff/3\.300V/-40C'\]; unexpected: \['ff/3\.3V/-40C'\]"):
            self.table_of(lines)

    def test_pulse_table_takes_no_row_from_outside_result(self):
        # the corner's own valid row, filed under an appendix with the table's header: the corner is missing
        pinned = self.pinned_lines()
        row = next(l for l in pinned if l.startswith(self.FLOOR_ROW))
        lines = [l for l in pinned if l is not row]
        lines += ["\n", "### Appendix\n", "\n", "| Corner | min CLK high (ns) | high-axis map | min CLK low (ns) | low-axis map |\n", "|---|---|---|---|---|\n", row]
        with self.assertRaisesRegex(ValueError, r"missing: \['ff/3\.300V/-40C'\]\)$"):
            self.table_of(lines)

    def test_pulse_table_refuses_a_renamed_result_heading(self):
        # every row intact, all under another heading: the sweep's result is gone, not relocated
        lines = [l.replace("### Result", "### Appendix") for l in self.pinned_lines()]
        with self.assertRaisesRegex(ValueError, r"no 'Result' section"):
            self.table_of(lines)

    def test_higher_level_heading_ends_pulse_result(self):
        for heading in ("# Appendix", "## Appendix"):
            with self.subTest(heading=heading):
                lines = self.pinned_lines()
                header = next(i for i, line in enumerate(lines) if line.startswith("| Corner | min CLK high"))
                lines.insert(header, heading + "\n\n")
                with self.assertRaisesRegex(ValueError, "Result: no markdown table"):
                    self.table_of(lines)

    def test_pulse_row_requires_a_width_and_quoted_map_on_each_axis(self):
        for col, field in enumerate(("high width", "high map", "low width", "low map"), start=2):
            values = ("", "``", "`   `", "4:P", "`4:P") if field.endswith("map") else ("",)
            for value in values:
                with self.subTest(field=field, value=value):
                    lines = self.pinned_lines()
                    i = next(k for k, line in enumerate(lines) if line.startswith(self.FLOOR_ROW))
                    cells = lines[i].split("|")
                    cells[col] = f" {value} "
                    lines[i] = "|".join(cells)
                    with self.assertRaisesRegex(ValueError, rf"ff/3\.300V/-40C.*{field}"):
                        self.table_of(lines)

    def test_pulse_table_refuses_a_result_table_under_another_header(self):
        lines = [l.replace("| Corner | min CLK high (ns) |", "| Corner | minimum CLK high (ns) |") for l in self.pinned_lines()]
        with self.assertRaisesRegex(ValueError, r"Result: header is"):
            self.table_of(lines)

    def test_pulse_table_names_an_unquoted_corner_cell(self):
        lines = self.pinned_lines()
        i = next(k for k, l in enumerate(lines) if l.startswith(self.FLOOR_ROW))
        lines[i] = lines[i].replace("| `ff/3.300V/-40C` |", "| ff/3.300V/-40C |")
        with self.assertRaisesRegex(ValueError, r"not a quoted label: 'ff/3\.300V/-40C'"):
            self.table_of(lines)

    def test_record_headings_are_the_shared_ones(self):
        """The record's table headers and section titles have one owner,
        ``record_markdown`` (#1052): the renderer heads its CLK-to-Q,
        transition and reused-width tables and its exercised-patterns and
        reused-width sections with the very objects the Liberty generator
        reads them by."""
        for name in (
            "CLKQ_HEAD",
            "SLEW_HEAD",
            "PULSE_REUSE_HEAD",
            "PULSE_REUSE_SECTION",
            "EXERCISED_SECTION",
        ):
            self.assertIs(getattr(mt, name), getattr(rm, name), name)
        self.assertEqual(
            ["| " + " | ".join(rm.PULSE_REUSE_HEAD) + " |", "|" + "---|" * len(rm.PULSE_REUSE_HEAD)],
            self.table_of(self.pinned_lines())[:2],
        )


class GradeTest(unittest.TestCase):
    def clkq_corner(self, delay_rise=4.0, delay_fall=4.5, drop=(), load_ff=20, dk=None, first_timed=FIRST_TIMED):
        """A delay-deck stub where every sampled cycle reads its
        word and every bit crosses 50 % of VDD once in each read from cycle
        `first_timed` on. `dk` stands in for the committed deck."""
        dk = dk or mt.deck_clkq(load_ff)
        vdd = 3.3
        clk = [((mt.edge(k) + mt.TRISE / 2) * 1e-9, "rise") for k in range(len(dk.ops))]
        values = {}
        crossings = {mt.CLK_SERIES: clk}
        for k, o in enumerate(dk.ops):
            if o[6] is None:
                continue
            up = o[6] == mt.DATA_T
            for b in range(32):
                values[f"q{b}_op{k}"] = vdd if up else 0.0
                if k >= first_timed:
                    t = clk[k][0] + (delay_rise if up else delay_fall) * 1e-9
                    if (k, b) not in drop:
                        crossings.setdefault(f"q{b}_x", []).append((t, "rise" if up else "fall"))
        return dk, stub_report(dk, values, crossings)

    def test_clkq_delays_and_status(self):
        dk, rep = self.clkq_corner()
        g = mt.grade_clkq(rep["corners"][0], dk)
        self.assertEqual(g["status"], "PASS")
        self.assertEqual(g["arcs"], g["arcs_expected"])
        self.assert_span(g["rise"], 4.0, 4.0)
        self.assert_span(g["fall"], 4.5, 4.5)
        self.assertEqual(mt.check_klt(rep), 0)

    def assert_span(self, span, low, high):
        self.assertAlmostEqual(span[0], low, places=6)
        self.assertAlmostEqual(span[1], high, places=6)

    def test_clkq_first_and_last_crossing_spans_are_independent(self):
        dk, rep = self.clkq_corner()
        corner = rep["corners"][0]
        measurements = {m["name"]: m for m in corner["measurements"]}
        t0 = measurements["clk_x"]["crossings"]["times"][FIRST_TIMED]
        q5 = measurements["q5_x"]["crossings"]
        q5["times"][0:0] = [t0 + 1e-9]
        q5["edges"][0:0] = ["rise"]
        g = mt.grade_clkq(corner, dk)
        self.assertEqual((g["status"], g["arcs"], g["multi"]), ("PASS", 160, 1))
        self.assert_span(g["rise_first"], 1.0, 4.0)
        self.assert_span(g["rise"], 4.0, 4.0)
        self.assert_span(g["fall_first"], 4.5, 4.5)
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(mt.check_klt(rep), 0)
        self.assertIn("rise[min 1.000 .. max 4.000] fall[min 4.500 .. max 4.500] ns", stdout.getvalue())

    def test_clkq_complete_series_without_an_expected_crossing_fails(self):
        dk, rep = self.clkq_corner(drop={(4, 0)})
        g = mt.grade_clkq(rep["corners"][0], dk)
        self.assertEqual(g["status"], "FAIL")
        self.assertEqual(g["arcs"], g["arcs_expected"] - 1)
        self.assertEqual(g["missing"], 1)

    def assert_incomplete_series_are_open(self, corner_of, grade, names, flaw, counts):
        """Each series in `names` leaves its corner OPEN when it is absent,
        truncated or one edge short of its times, at both loads. One report
        per load gives every such case a corner of its own and leaves the
        other corners clean. The report's exit code cannot say which corner
        earned it, so each case is graded directly and matched to the
        checker's line for its own corner, and each clean corner to its own
        PASS. `flaw` names the grade's count of proven failures beside
        `missing`, and `counts` is the line's text for a corner's `timed` and
        `unmeasured` edges."""
        cases = [(name, defect) for name in names for defect in ("absent", "truncated", "unpaired")]
        ids_by_key = klt_bench.matrix_key_ids()
        for load_ff in (20, 100):
            dk, rep = corner_of(load_ff=load_ff)
            for corner, (name, defect) in zip(rep["corners"], cases):
                measurement = next(m for m in corner["measurements"] if m["name"] == name)
                if defect == "absent":
                    corner["measurements"].remove(measurement)
                elif defect == "truncated":
                    measurement["crossings"]["truncated"] = True
                else:
                    measurement["crossings"]["edges"].pop()
            with redirect_stdout(io.StringIO()) as stdout:
                code = mt.check_klt(rep)
            with self.subTest(load_ff=load_ff):
                self.assertEqual(code, 2)
            lines = stdout.getvalue().splitlines()
            for i, corner in enumerate(rep["corners"]):
                cid = ids_by_key[klt_bench.corner_key(corner)]
                own = [line for line in lines if line.startswith(f"RESULT: {cid} {dk.name} ")]
                if i >= len(cases):
                    with self.subTest(load_ff=load_ff, corner=cid):
                        self.assertEqual(len(own), 1, own)
                        self.assertTrue(own[0].startswith(f"RESULT: {cid} {dk.name} PASS ("), own)
                    continue
                name, defect = cases[i]
                with self.subTest(load_ff=load_ff, name=name, defect=defect):
                    # CLK bounds every edge and a Q series its own bit's five;
                    # a truncated series still covers all but the final read.
                    whole, final = (160, 32) if name == "clk_x" else (5, 1)
                    unmeasured = final if defect == "truncated" else whole
                    g = grade(corner, dk)
                    self.assertEqual(g["status"], "OPEN")
                    self.assertEqual((g[flaw], g["missing"]), (0, 0))
                    self.assertLess(g["arcs"], g["arcs_expected"])
                    self.assertEqual(g["unmeasured"], unmeasured)
                    line = f"RESULT: {cid} {dk.name} OPEN ({counts.format(timed=160 - unmeasured, unmeasured=unmeasured)}"
                    self.assertEqual(len(own), 1, own)
                    self.assertTrue(own[0].startswith(line), (own, line))

    def test_clkq_incomplete_crossing_series_are_open(self):
        self.assert_incomplete_series_are_open(
            self.clkq_corner,
            mt.grade_clkq,
            ("clk_x", "q3_x"),
            "glitch",
            "arcs={timed}/160 multi_crossing=0 glitch=0 missing=0 unmeasured={unmeasured} words_bad=0",
        )

    def test_clkq_late_glitches_fail_even_with_incomplete_evidence(self):
        for load_ff in (20, 100):
            for cycle, delay in ((4, 18.5), (4, 20.1), (8, 19.5)):
                with self.subTest(load_ff=load_ff, cycle=cycle, delay=delay):
                    dk, rep = self.clkq_corner(load_ff=load_ff)
                    corner = rep["corners"][0]
                    measurements = {m["name"]: m for m in corner["measurements"]}
                    clk = measurements["clk_x"]["crossings"]["times"]
                    if delay > 20:
                        clk[cycle + 1] += 0.5e-9
                    q = measurements["q3_x"]["crossings"]
                    index = cycle - FIRST_TIMED + 1
                    q["times"][index:index] = [clk[cycle] + delay * 1e-9, clk[cycle] + (delay + 0.2) * 1e-9]
                    q["edges"][index:index] = ["fall", "rise"]
                    measurements["q3_x"]["value"] += 2
                    # The wrong-way crossing is known even though later Q
                    # crossings and a separate functional probe are unavailable.
                    q["truncated"] = True
                    measurements["q0_op3"]["value"] = None
                    g = mt.grade_clkq(corner, dk)
                    self.assertEqual(g["status"], "FAIL")
                    self.assertEqual(g["glitch"], 1)
                    crossings = [("rise", 4.0), ("fall", delay), ("rise", round(delay + 0.2, 3))]
                    self.assertEqual(g["glitches"][0], (cycle, 3, crossings))
                    self.assertEqual(g["unmeasured"], int(cycle != len(dk.ops) - 1))
                    with redirect_stdout(io.StringIO()) as stdout:
                        self.assertEqual(mt.check_klt(rep), 1)
                    self.assertIn(f"glitch cycle={cycle} Q[3]", stdout.getvalue())
                    self.assertEqual(stdout.getvalue().count(f" {dk.name} PASS "), len(rep["corners"]) - 1)

    def test_clkq_clock_prefix_bounds_a_read_with_a_late_glitch(self):
        for load_ff in (20, 100):
            with self.subTest(load_ff=load_ff):
                dk, rep = self.clkq_corner(load_ff=load_ff)
                corner = rep["corners"][0]
                measurements = {m["name"]: m for m in corner["measurements"]}
                clk = measurements["clk_x"]["crossings"]
                read = FIRST_TIMED
                t0 = clk["times"][read]
                del clk["times"][read + 2:]
                del clk["edges"][read + 2:]
                clk["truncated"] = True
                q = measurements["q3_x"]["crossings"]
                q["times"][1:1] = [t0 + 18.5e-9, t0 + 19e-9]
                q["edges"][1:1] = ["fall", "rise"]

                g = mt.grade_clkq(corner, dk)
                self.assertEqual(g["status"], "FAIL")
                self.assertEqual((g["arcs"], g["glitch"], g["missing"], g["unmeasured"]), (31, 1, 0, 128))
                self.assertEqual(g["glitches"], [(read, 3, [("rise", 4.0), ("fall", 18.5), ("rise", 19.0)])])
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(mt.check_klt(rep), 1)

    def test_clkq_q_prefix_proves_a_missing_crossing_in_a_covered_read(self):
        for load_ff in (20, 100):
            with self.subTest(load_ff=load_ff):
                read = FIRST_TIMED
                dk, rep = self.clkq_corner(drop={(read, 3)}, load_ff=load_ff)
                corner = rep["corners"][0]
                measurements = {m["name"]: m for m in corner["measurements"]}
                q = measurements["q3_x"]["crossings"]
                del q["times"][1:]
                del q["edges"][1:]
                q["truncated"] = True
                measurements[f"q3_op{read}"]["value"] = None

                g = mt.grade_clkq(corner, dk)
                self.assertEqual(g["status"], "FAIL")
                self.assertEqual((g["arcs"], g["glitch"], g["missing"], g["unmeasured"]), (155, 0, 1, 4))
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(mt.check_klt(rep), 1)

    def test_clkq_final_read_ends_at_the_request_stop(self):
        dk, rep = self.clkq_corner()
        corner = rep["corners"][0]
        q = next(m for m in corner["measurements"] if m["name"] == "q3_x")["crossings"]
        stop = int(mt.klt_request(dk)["analysis"]["args"].split()[1].removesuffix("n")) * 1e-9
        q["times"].append(stop + 0.01e-9)
        q["edges"].append("fall")
        self.assertEqual(mt.grade_clkq(corner, dk)["status"], "PASS")
        q["times"][-1] = stop
        self.assertEqual(mt.grade_clkq(corner, dk)["status"], "FAIL")

    def test_clkq_bad_word_fails_even_with_crossings(self):
        dk, rep = self.clkq_corner()
        c = rep["corners"][0]
        for m in c["measurements"]:
            if m["name"] == "q7_op6":
                m["value"] = 1.6  # inside the middle 20 % band: undefined
        self.assertEqual(mt.grade_clkq(c, dk)["status"], "FAIL")
        self.assertEqual(mt.check_klt(rep), 1)

    def test_clkq_wrong_sample_fails_with_other_probes_missing(self):
        for load_ff in (20, 100):
            for missing_op in (3, 4, 5):
                for clock_available in (True, False):
                    with self.subTest(load_ff=load_ff, missing_op=missing_op, clock_available=clock_available):
                        dk, rep = self.clkq_corner(load_ff=load_ff)
                        corner = rep["corners"][0]
                        measurements = {m["name"]: m for m in corner["measurements"]}
                        t0 = measurements["clk_x"]["crossings"]["times"][FIRST_TIMED]
                        measurements["q3_x"]["crossings"]["times"][0] = t0 + 10e-9
                        measurements["q3_op4"]["value"] = 0
                        measurements[f"q0_op{missing_op}"]["value"] = None
                        if not clock_available:
                            corner["measurements"].remove(measurements["clk_x"])

                        g = mt.grade_clkq(corner, dk)
                        self.assertEqual(g["status"], "FAIL")
                        self.assertEqual(g["functional"]["words_bad"], 1)
                        self.assertEqual(g["functional"]["unmeasured_bits"], 1)
                        with redirect_stdout(io.StringIO()) as stdout:
                            self.assertEqual(mt.check_klt(rep), 1)
                        self.assertIn("words_bad=1", stdout.getvalue())

    def test_clkq_report_requires_resolved_crossing_levels(self):
        """#941: the delay grader admits its CLK and Q series through the same
        resolved-voltage rule as the transition grader. A correctly named
        series at the wrong voltage cannot time a delay, nor can a CLK
        series at the wrong voltage bound reads, and a missing level is as
        unavailable as a wrong one. Each leaves its arcs unmeasured (OPEN,
        never FAIL) and names itself in the checker and in the record."""
        for load_ff in (20, 100):
            for name, fraction in (("q3_x", 0.4), ("q3_x", None), ("clk_x", 0.4), ("clk_x", None)):
                with self.subTest(load_ff=load_ff, name=name, fraction=fraction):
                    dk, rep = self.clkq_corner(load_ff=load_ff)
                    corner = next(c for c in rep["corners"] if c["supply_v"]["vvdd"] == 2.97)
                    cid = "ff_-40c_2.97v"
                    series = next(m["crossings"] for m in corner["measurements"] if m["name"] == name)
                    if fraction is None:
                        del series["level"]
                    else:
                        series["level"] = fraction * corner["supply_v"]["vvdd"]
                    g = mt.grade_clkq(corner, dk)
                    timed = 0 if name == "clk_x" else mt.CLKQ_READS * 31
                    self.assertEqual((g["status"], g["arcs"], g["glitch"], g["missing"]), ("OPEN", timed, 0, 0))
                    self.assertEqual(g["unmeasured"], g["arcs_expected"] - timed)
                    self.assertIn(f"invalid crossing levels: {name} level", g["note"])
                    with redirect_stdout(io.StringIO()) as stdout:
                        self.assertEqual(mt.check_klt(rep), 2)
                    rows = mt.record_markdown([rep])
                    self.assertIn(
                        f"RESULT: {cid} clkq_c{load_ff} OPEN (arcs={timed}/160 multi_crossing=0 glitch=0 missing=0"
                        f" unmeasured={160 - timed} words_bad=0",
                        stdout.getvalue(),
                    )
                    self.assertIn(f"invalid crossing levels: {name} level", stdout.getvalue())
                    row = next(line for line in rows.splitlines() if line.startswith(f"| `{cid}` | PASS ("))
                    self.assertIn(f"| {timed}/160 | 0 | 0 | 0 | {160 - timed} | OPEN (", row)
                    self.assertIn(f"invalid crossing levels: {name} level", row)
                    self.assertEqual(stdout.getvalue().count(f" clkq_c{load_ff} PASS "), len(rep["corners"]) - 1)

    def test_clkq_proven_failures_outrank_an_unresolved_threshold(self):
        """A proven failure keeps precedence (#926) over the unmeasured
        evidence a wrong or missing threshold leaves: a bad functional word,
        or a glitch on a series that did resolve at its threshold, FAILs the
        corner, and the checker still names the invalid level."""
        for name, fraction in (("q3_x", 0.4), ("clk_x", None)):
            with self.subTest(name=name, fraction=fraction):
                dk, rep = self.clkq_corner()
                corner = rep["corners"][0]
                series = next(m["crossings"] for m in corner["measurements"] if m["name"] == name)
                if fraction is None:
                    del series["level"]
                else:
                    series["level"] = fraction * corner["supply_v"]["vvdd"]
                undefined_sample = 0.5 * corner["supply_v"]["vvdd"]
                next(m for m in corner["measurements"] if m["name"] == "q7_op6")["value"] = undefined_sample
                g = mt.grade_clkq(corner, dk)
                self.assertEqual((g["status"], g["functional"]["words_bad"], g["glitch"]), ("FAIL", 1, 0))
                with redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(mt.check_klt(rep), 1)
                self.assertIn("RESULT: ff_-40c_2.97v clkq_c20 FAIL (arcs=", stdout.getvalue())
                self.assertIn("words_bad=1", stdout.getvalue())
                self.assertIn(f"invalid crossing levels: {name} level", stdout.getvalue())
        dk, rep = self.clkq_corner()
        corner = rep["corners"][0]
        measurements = {m["name"]: m for m in corner["measurements"]}
        measurements["q3_x"]["crossings"]["level"] = 0.4 * corner["supply_v"]["vvdd"]
        t0 = measurements["clk_x"]["crossings"]["times"][FIRST_TIMED]
        q5 = measurements["q5_x"]["crossings"]
        q5["times"][0:0] = [t0 + 1e-9]
        q5["edges"][0:0] = ["fall"]
        g = mt.grade_clkq(corner, dk)
        self.assertEqual((g["status"], g["arcs"], g["glitch"], g["unmeasured"]), ("FAIL", 154, 1, 5))
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(mt.check_klt(rep), 1)
        self.assertIn("glitch cycle=4 Q[5]", stdout.getvalue())
        self.assertIn("invalid crossing levels: q3_x level", stdout.getvalue())

    def slew_corner(self, load_ff=20, rise=(4.0, 0.5), fall=(4.5, 0.8), edge_of=None, dk=None, first_timed=FIRST_TIMED):
        """A transition-deck stub where every sampled cycle reads
        its word, and every timed bit's edge crosses 10 %, 50 % and 90 % of
        VDD in order -- `edge_of(k, b)` gives that edge's `(50 % delay,
        transition)` in ns, else the direction's `rise` / `fall` default, the
        outer crossings straddling the 50 % one by half the transition. The
        timed reads are the cycles from `first_timed` on, and `dk` stands in
        for the committed deck."""
        dk = dk or mt.deck_clkq(load_ff, slew=True)
        vdd = 3.3
        clk = [((mt.edge(k) + mt.TRISE / 2) * 1e-9, "rise") for k in range(len(dk.ops))]
        values = {}
        crossings = {mt.CLK_SERIES: clk}
        for k, o in enumerate(dk.ops):
            if o[6] is None:
                continue
            up = o[6] == mt.DATA_T
            for b in range(32):
                values[f"q{b}_op{k}"] = vdd if up else 0.0
                if k < first_timed:
                    continue
                delay, width = (edge_of or (lambda k, b: None))(k, b) or (rise if up else fall)
                t0, edge = clk[k][0], "rise" if up else "fall"
                for fraction, offset in ((0.1 if up else 0.9, -width / 2), (0.5, 0.0), (0.9 if up else 0.1, width / 2)):
                    crossings.setdefault(mt.q_series(b, fraction), []).append((t0 + (delay + offset) * 1e-9, edge))
        return dk, stub_report(dk, values, crossings)

    def test_slew_pairs_each_edges_own_crossings(self):
        for load_ff in (20, 100):
            with self.subTest(load_ff=load_ff):
                dk, rep = self.slew_corner(load_ff=load_ff, edge_of=lambda k, b: (4.0, 0.9) if (k, b) == (4, 3) else None)
                g = mt.grade_slew(rep["corners"][0], dk)
                self.assertEqual(g["status"], "PASS")
                self.assertEqual((g["arcs"], g["ambiguous"], g["missing"], g["unmeasured"]), (160, 0, 0, 0))
                self.assert_span(g["rise"], 0.5, 0.9)
                self.assert_span(g["fall"], 0.8, 0.8)
                self.assert_span(g["rise_delay"], 4.0, 4.0)
                self.assert_span(g["fall_delay"], 4.5, 4.5)
                with redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(mt.check_klt(rep), 0)
                self.assertIn(
                    f"{dk.name} PASS (paired=160/160 ambiguous=0 missing=0 unmeasured=0 words_bad=0"
                    " rise[min 0.500 .. max 0.900] fall[min 0.800 .. max 0.800] ns)",
                    stdout.getvalue(),
                )

    def test_slew_report_requires_resolved_crossing_levels(self):
        # Correctly named but wrong-voltage series cannot support 10-90 %
        # durations, nor can a CLK series at the wrong voltage bound reads.
        for load_ff in (20, 100):
            for name, fraction in (("q3_x10", 0.2), ("q3_x", 0.4), ("q3_x90", 0.8), ("clk_x", 0.4), ("q3_x10", None)):
                with self.subTest(load_ff=load_ff, name=name, fraction=fraction):
                    dk, rep = self.slew_corner(load_ff=load_ff)
                    corner = next(c for c in rep["corners"] if c["supply_v"]["vvdd"] == 2.97)
                    cid = "ff_-40c_2.97v"
                    series = next(m["crossings"] for m in corner["measurements"] if m["name"] == name)
                    if fraction is None:
                        del series["level"]
                    else:
                        series["level"] = fraction * corner["supply_v"]["vvdd"]
                    with redirect_stdout(io.StringIO()) as stdout:
                        self.assertEqual(mt.check_klt(rep), 2)
                    rows = mt.record_markdown([rep])
                    paired = 0 if name == "clk_x" else 155
                    self.assertIn(f"RESULT: {cid} {dk.name} OPEN (paired={paired}/160", stdout.getvalue())
                    self.assertIn(f"invalid crossing levels: {name} level", stdout.getvalue())
                    row = next(line for line in rows.splitlines() if line.startswith(f"| `{cid}` | PASS ("))
                    self.assertIn(f"| {paired}/160 | 0 | 0 | {160 - paired} | OPEN (", row)
                    self.assertIn(f"invalid crossing levels: {name} level", row)

    def test_slew_missing_crossing_fails(self):
        """A level a bit never reaches in a fully covered read is a proven
        missing crossing, never a transition read from the other levels."""
        for load_ff in (20, 100):
            for name in ("q0_x10", "q0_x", "q0_x90"):
                with self.subTest(load_ff=load_ff, name=name):
                    dk, rep = self.slew_corner(load_ff=load_ff)
                    corner = rep["corners"][0]
                    series = next(m for m in corner["measurements"] if m["name"] == name)["crossings"]
                    del series["times"][0]
                    del series["edges"][0]
                    g = mt.grade_slew(corner, dk)
                    self.assertEqual(g["status"], "FAIL")
                    self.assertEqual((g["arcs"], g["ambiguous"], g["missing"], g["unmeasured"]), (159, 0, 1, 0))
                    with redirect_stdout(io.StringIO()) as stdout:
                        self.assertEqual(mt.check_klt(rep), 1)
                    self.assertIn("paired=159/160 ambiguous=0 missing=1 unmeasured=0", stdout.getvalue())
                    self.assertEqual(stdout.getvalue().count(f" {dk.name} PASS "), len(rep["corners"]) - 1)

    def test_slew_missing_crossing_with_another_level_truncated(self):
        # The last two reads are a fall then a rise. Truncate the 90% series
        # in the chosen read so it cannot establish coverage of that window.
        for load in (20, 100):
            for read in (3, 4):
                with self.subTest(load=load, read=read):
                    dk, rep = self.slew_corner(load_ff=load)
                    corner = rep["corners"][0]
                    series = {
                        m["name"]: m["crossings"] for m in corner["measurements"] if "crossings" in m
                    }
                    for field in ("times", "edges"):
                        del series["q3_x10"][field][read]
                        del series["q3_x90"][field][read + 1:]
                    series["q3_x90"]["truncated"] = True
                    g = mt.grade_slew(corner, dk)
                    self.assertEqual((g["status"], g["missing"], g["ambiguous"]), ("FAIL", 1, 0))
                    self.assertEqual(g["unmeasured"], 4 - read)

    def test_slew_equal_threshold_times_are_ambiguous(self):
        for load in (20, 100):
            for read in (0, 1):  # rise, fall
                for level in ("q3_x10", "q3_x90"):
                    with self.subTest(load=load, read=read, level=level):
                        dk, rep = self.slew_corner(load_ff=load)
                        corner = rep["corners"][0]
                        times = {
                            m["name"]: m["crossings"]["times"]
                            for m in corner["measurements"] if "crossings" in m
                        }
                        times[level][read] = times["q3_x"][read]
                        g = mt.grade_slew(corner, dk)
                        self.assertEqual((g["status"], g["arcs"], g["ambiguous"]), ("FAIL", 159, 1))
                        self.assertEqual(g["ambiguities"][0][:2], (FIRST_TIMED + read, 3))

                        # Losing the third threshold leaves the other four
                        # edges open, but the observed tie still proves one failure.
                        other = "q3_x90" if level == "q3_x10" else "q3_x10"
                        corner["measurements"] = [m for m in corner["measurements"] if m["name"] != other]
                        g = mt.grade_slew(corner, dk)
                        self.assertEqual((g["status"], g["ambiguous"], g["unmeasured"]), ("FAIL", 1, 4))

    def test_slew_ambiguous_edges_fail_and_are_listed(self):
        """A wrong-way crossing, a second crossing of one level and crossings
        out of order each make the edge ambiguous: counted, listed with its
        crossings, and never paired."""
        for defect in ("wrong-way", "doubled", "out-of-order"):
            with self.subTest(defect=defect):
                dk, rep = self.slew_corner(edge_of=lambda k, b: (4.0, 0.9) if (k, b) == (FIRST_TIMED, 3) else None)
                corner = rep["corners"][0]
                measurements = {m["name"]: m for m in corner["measurements"]}
                t0 = measurements["clk_x"]["crossings"]["times"][FIRST_TIMED]
                series = measurements["q3_x10" if defect != "out-of-order" else "q3_x"]["crossings"]
                if defect == "wrong-way":
                    series["times"][1:1] = [t0 + 4.5e-9]
                    series["edges"][1:1] = ["fall"]
                elif defect == "doubled":
                    series["times"][1:1] = [t0 + 3.6e-9, t0 + 3.7e-9]
                    series["edges"][1:1] = ["rise", "rise"]
                else:
                    series["times"][0] = t0 + 4.5e-9
                g = mt.grade_slew(corner, dk)
                self.assertEqual(g["status"], "FAIL")
                self.assertEqual((g["arcs"], g["ambiguous"], g["missing"], g["unmeasured"]), (159, 1, 0, 0))
                self.assertEqual(g["ambiguities"][0][:2], (FIRST_TIMED, 3))
                self.assert_span(g["rise"], 0.5, 0.5)
                with redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(mt.check_klt(rep), 1)
                self.assertIn(f"{dk.name} ambiguous cycle={FIRST_TIMED} Q[3] crossings=", stdout.getvalue())
                if defect == "wrong-way":
                    self.assertIn("10%fall@", stdout.getvalue())
                    self.assertIn("50%rise@", stdout.getvalue())
                    self.assertIn("90%rise@", stdout.getvalue())

    def test_slew_incomplete_crossing_series_are_open(self):
        self.assert_incomplete_series_are_open(
            self.slew_corner,
            mt.grade_slew,
            ("clk_x", "q3_x10", "q3_x", "q3_x90"),
            "ambiguous",
            "paired={timed}/160 ambiguous=0 missing=0 unmeasured={unmeasured} words_bad=0",
        )

    def test_slew_final_read_ends_at_the_request_stop(self):
        """#1086: the transition grader reads its crossings through the delay
        grader's window rule (`_window_hits`). A wrong-way 50 % crossing of
        the final read is no edge of it after the request's transient stop;
        exactly at the stop, which is inclusive, it makes that edge
        ambiguous."""
        dk, rep = self.slew_corner()
        corner = rep["corners"][0]
        q = next(m for m in corner["measurements"] if m["name"] == "q3_x")["crossings"]
        stop = int(mt.klt_request(dk)["analysis"]["args"].split()[1].removesuffix("n")) * 1e-9
        last = len(dk.ops) - 1
        q["times"].append(stop + 0.01e-9)
        q["edges"].append("fall")
        self.assertEqual(mt.grade_slew(corner, dk)["status"], "PASS")
        q["times"][-1] = stop
        g = mt.grade_slew(corner, dk)
        self.assertEqual((g["status"], g["arcs"], g["ambiguous"], g["missing"], g["unmeasured"]), ("FAIL", 159, 1, 0, 0))
        self.assertEqual(g["ambiguities"], [(last, 3, [(0.1, "rise", 3.75), (0.5, "rise", 4.0), (0.5, "fall", 19.95), (0.9, "rise", 4.25)])])
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(mt.check_klt(rep), 1)
        self.assertIn(f"{dk.name} ambiguous cycle={last} Q[3] crossings=10%rise@+3.750ns,50%rise@+4.000ns,50%fall@+19.950ns,90%rise@+4.250ns", stdout.getvalue())

    def test_edge_graders_use_last_row_for_repeated_crossing_name(self):
        for corner_of in (self.clkq_corner, self.slew_corner):
            dk, rep = corner_of()
            with self.subTest(deck=dk.name):
                corner = rep["corners"][0]
                rows = corner["measurements"]
                original = mt.grade_deck(corner, dk)
                rows.append({"name": "q3_x"})
                grade = mt.grade_deck(corner, dk)
                self.assertEqual((grade["status"], grade["unmeasured"]), ("OPEN", mt.CLKQ_READS))
                self.assertEqual(grade["functional"], original["functional"])
                rows.insert(0, rows.pop())
                self.assertEqual(mt.grade_deck(corner, dk), original)

    def test_combined_invalid_level_note_names_q_before_clk(self):
        for corner_of in (self.clkq_corner, self.slew_corner):
            dk, rep = corner_of()
            with self.subTest(deck=dk.name):
                corner = rep["corners"][0]
                for m in corner["measurements"]:
                    if m["name"] in ("clk_x", "q3_x"):
                        del m["crossings"]["level"]
                note = mt.grade_deck(corner, dk)["note"]
                self.assertLess(note.index("q3_x level"), note.index("clk_x level"))

    def test_edge_windows_exclude_both_clk_rises(self):
        """#1086: one crossing rule (`_window_hits`) selects a read's
        crossings for both edge graders, its own CLK rise and the next one
        both exclusive. A wrong-way 50 % falling crossing of Q[3] in the
        first timed read (a rise) is no read's exactly at either rise and
        leaves a clean corner PASS -- through the stop rule alone
        (`t <= window_end`) the next rise's would be the read's -- while
        10 ps inside the window it is the read's and fails the corner."""
        for corner_of, grade in ((self.clkq_corner, mt.grade_clkq), (self.slew_corner, mt.grade_slew)):
            for bound, step in (("own rise", 0.01e-9), ("next rise", -0.01e-9)):
                for inside in (False, True):
                    with self.subTest(grader=grade.__name__, bound=bound, inside=inside):
                        dk, rep = corner_of()
                        corner = rep["corners"][0]
                        measurements = {m["name"]: m for m in corner["measurements"]}
                        read = FIRST_TIMED
                        rise = measurements["clk_x"]["crossings"]["times"][read + (bound == "next rise")]
                        q = measurements["q3_x"]["crossings"]
                        q["times"].append(rise + step if inside else rise)
                        q["edges"].append("fall")
                        self.assertEqual(grade(corner, dk)["status"], "FAIL" if inside else "PASS")

    def extra_settle_deck(self, load_ff, slew):
        """`deck_clkq`'s own deck with one more settling read ahead of its
        settling read: the builder's cycles, each read one cycle later than
        in the committed deck."""
        init_words = mt.Deck.init_words

        def init_and_settle(dk):
            init_words(dk)
            mt._read(dk, "read T (extra settle)", mt.T_ADDR, mt.DATA_T)

        with patch.object(mt.Deck, "init_words", init_and_settle):
            return mt.deck_clkq(load_ff, slew=slew)

    def test_edge_graders_time_the_reads_the_deck_marks(self):
        """#2373: the timed reads are the cycles the deck builder recorded,
        not a fixed offset into the cycle list. With one more settling read
        in front, the five timed reads are cycles 5 to 9 and both graders
        expect and time their 160 edges (an offset of 4 expects 192 and
        reports the 32 of the second settling read missing). Every other
        check stands: a wrong-way crossing fails the corner at its own cycle,
        a bad word of either settling read fails the functional grade, a
        truncated CLK series bounds the early reads under the full
        denominator, and an uncollected corner's row names that denominator."""
        first = FIRST_TIMED + 1
        for load_ff in (20, 100):
            for corner_of, slew, counted, proven in (
                (self.clkq_corner, False, "arcs", "glitch"),
                (self.slew_corner, True, "paired", "ambiguous"),
            ):
                deck = self.extra_settle_deck(load_ff, slew)

                def graded(mutate=None):
                    dk, rep = corner_of(dk=deck, first_timed=first)
                    corner = rep["corners"][0]
                    if mutate is not None:
                        mutate({m["name"]: m for m in corner["measurements"]})
                    with patch.dict(mt.DECKS, {dk.name: lambda: dk}), redirect_stdout(io.StringIO()) as stdout:
                        code = mt.check_klt(rep)
                    text = stdout.getvalue()
                    # Each injected defect affects only the first corner.
                    self.assertEqual(text.count(f" {deck.name} PASS ({counted}=160/160 "), 27 if mutate is None else 26)
                    g = mt.grade_deck(corner, dk)
                    return g, code, text, (g["status"], g["arcs"], g[proven], g["missing"], g["unmeasured"])

                with self.subTest(deck=deck.name, case="clean"):
                    self.assertEqual(len(deck.ops), 10)
                    self.assertEqual(deck.timed, [5, 6, 7, 8, 9])
                    g, code, text, counts = graded()
                    self.assertEqual((g["arcs_expected"], counts, code), (160, ("PASS", 160, 0, 0, 0), 0))

                with self.subTest(deck=deck.name, case="wrong-way crossing"):
                    def glitch(measurements):
                        t0 = measurements["clk_x"]["crossings"]["times"][first]
                        q = measurements["q3_x"]["crossings"]
                        q["times"][1:1] = [t0 + 10e-9, t0 + 10.2e-9]
                        q["edges"][1:1] = ["fall", "rise"]

                    g, code, text, counts = graded(glitch)
                    self.assertEqual((g["arcs_expected"], counts, code), (160, ("FAIL", 159, 1, 0, 0), 1))
                    listed = g["ambiguities" if slew else "glitches"]
                    self.assertEqual([edge[:2] for edge in listed], [(first, 3)])
                    self.assertIn(f" {deck.name} {proven} cycle={first} Q[3] crossings=", text)

                for settle in (3, 4):
                    with self.subTest(deck=deck.name, case="bad settling word", cycle=settle):
                        def undefined(measurements):
                            measurements[f"q7_op{settle}"]["value"] = 1.6  # inside the middle band

                        g, code, text, counts = graded(undefined)
                        self.assertEqual(deck.ops[settle][0], ("read T (extra settle)", "read P (untimed settle)")[settle - 3])
                        self.assertEqual((g["functional"]["words_bad"], counts, code), (1, ("FAIL", 160, 0, 0, 0), 1))
                        self.assertIn(f" {deck.name} FAIL ({counted}=160/160 ", text)

                with self.subTest(deck=deck.name, case="truncated clock"):
                    def prefix(measurements):
                        clk = measurements["clk_x"]["crossings"]
                        del clk["times"][first + 2:]
                        del clk["edges"][first + 2:]
                        clk["truncated"] = True

                    g, code, text, counts = graded(prefix)
                    self.assertEqual((g["arcs_expected"], counts, code), (160, ("OPEN", 32, 0, 0, 128), 2))
                    self.assertIn(f" {deck.name} OPEN ({counted}=32/160 ", text)
                    self.assertIn("clk_x has 7 recorded rising edges, need a complete series of 10", text)

                with self.subTest(deck=deck.name, case="uncollected row"):
                    _, rep = corner_of(dk=deck, first_timed=first)
                    rep["corners"][0] = lost(rep["corners"][0])
                    with patch.dict(mt.DECKS, {deck.name: lambda: deck}):
                        rows = [line for line in mt.record_markdown([rep]).splitlines() if line.startswith("| `") and line.endswith(" |")]
                    cid = mt.corner_ids()[0]
                    (open_row,) = [line for line in rows if line.startswith(f"| `{cid}` | not collected (lost_shard) | ")]
                    self.assertIn(" | 0/160 | ", open_row)
                    self.assertEqual(sum(" | 160/160 | " in line for line in rows), 26)

    def test_slew_bad_word_fails_even_with_paired_edges(self):
        dk, rep = self.slew_corner()
        c = rep["corners"][0]
        for m in c["measurements"]:
            if m["name"] == "q7_op6":
                m["value"] = 1.6
        self.assertEqual(mt.grade_slew(c, dk)["status"], "FAIL")
        self.assertEqual(mt.check_klt(rep), 1)

    def test_slew_record_holds_the_transition_tables_and_nothing_of_the_arcs(self):
        dk, rep = self.slew_corner()
        text = mt.record_markdown([rep])
        self.assertIn(f"#### `{dk.name}` -- Q load 20 fF per bit", text)
        self.assertIn("| " + " | ".join(mt.SLEW_HEAD) + " |", text)
        self.assertIn("| `tt_25c_3.30v` | PASS (bad=0, undefined=0, unmeasured=0) | 0.500..0.500 | 0.800..0.800 | 4.000..4.000 | 4.500..4.500 | 160/160 | 0 | 0 | 0 | PASS |", text)
        for absent in ("Exercised patterns", "Measured envelope", "min CLK high"):
            self.assertNotIn(absent, text)

    def test_slew_duplicate_corner_is_open_and_its_row_says_so(self):
        import corner_matrix as cm

        cid = cm.corner_ids()[0]
        _, rep = self.slew_corner()
        rep = self.with_duplicate(rep, 0, True)
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(mt.check_klt(rep), 2)
        self.assertIn(f"RESULT: {cid} clkq_slew_c20 OPEN (duplicate corner in report, 2 rows)", stdout.getvalue())
        text = mt.record_markdown([rep])
        why = f"| `{cid}` | duplicate corner in report, 2 rows |"
        rows = [ln for ln in text.splitlines() if ln.startswith(why)]
        self.assertEqual(rows, [f"{why} n/a | n/a | n/a | n/a | 0/160 | 0 | n/a | n/a | OPEN |"])

    def test_slew_lost_shard_row_is_not_collected(self):
        import corner_matrix as cm

        ids = cm.corner_ids()
        dk, rep = self.slew_corner()
        by_key = klt_bench.matrix_key_ids()
        i = next(i for i, c in enumerate(rep["corners"]) if by_key[klt_bench.corner_key(c)] == ids[5])
        rep["corners"][i] = lost(rep["corners"][i])
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(mt.check_klt(rep), 2)
        self.assertIn(f"RESULT: {ids[5]} clkq_slew_c20 OPEN (not collected (lost_shard))", stdout.getvalue())
        text = mt.record_markdown([rep])
        self.assertIn(f"| `{ids[5]}` | not collected (lost_shard) | n/a | n/a | n/a | n/a | 0/160 | 0 | n/a | n/a | OPEN |", text)

    def test_slew_followup_keeps_every_level_of_the_series(self):
        ids = mt.corner_ids()
        dk, rep = self.slew_corner()
        by_key = klt_bench.matrix_key_ids()
        for i, c in enumerate(rep["corners"]):
            if by_key[klt_bench.corner_key(c)] in ids[:2]:
                rep["corners"][i] = lost(c)
        missing = mt.merged([rep], missing_only=True)[dk.name][3]
        req = mt.followup_request(dk, missing, mt.FOLLOWUP_DIR)
        self.assertEqual(len(req["corners"]["units"]), 2)
        want = mt.klt_request(dk)
        self.assertEqual([m for m in req["measurements"] if "crossings" in m], [m for m in want["measurements"] if "crossings" in m])
        self.assertEqual(sum("crossings" in m for m in req["measurements"]), 97)

    def arc_corner(self, dk, word_fn, missing=()):
        vdd = 3.3
        values = {}
        for k, o in enumerate(dk.ops):
            if o[6] is None:
                continue
            for b in range(32):
                values[f"q{b}_op{k}"] = None if (k, b) in missing else vdd if word_fn(k, b) else 0.0
        return dk, stub_report(dk, values)

    def test_single_pin_trial_verdicts(self):
        dk, rep, _ = self.arc_a_read_corner()
        maps = mt.grade_arc(rep["corners"][0], dk)["maps"]
        self.assertEqual(maps[("A", "read", "setup")], {0.0: "PASS", 0.75: "FAIL"})
        self.assertEqual(mt.bracket_text(mt.fold(maps[("A", "read", "setup")], "setup"), "setup"), "-0.75 < T_su <= 0.00 ns")
        self.assertEqual(maps[("A", "read", "hold")], {0.0: "FAIL", 0.75: "PASS"})
        self.assertEqual(mt.bracket_text(mt.fold(maps[("A", "read", "hold")], "hold"), "hold"), "0.00 < T_h <= +0.75 ns")

    def test_whole_word_trial_ranks_an_unmeasured_bit_above_a_wrong_one(self):
        dk, rep, trials = self.arc_a_read_corner()
        k = trials[("setup", 0.0)]  # a trial that passes
        for missing, want in ((True, "OPEN"), (False, "FAIL")):
            with self.subTest(missing=missing):
                c = copy.deepcopy(rep["corners"][0])
                samples = {m["name"]: m for m in c["measurements"]}
                samples[f"q0_op{k}"]["value"] = 0.0 if dk.ops[k][6] & 1 else c["supply_v"]["vvdd"]
                if missing:
                    samples[f"q1_op{k}"]["value"] = None
                maps = mt.grade_arc(c, dk)["maps"]
                self.assertEqual(maps[("A", "read", "setup")][0.0], want)

    def test_precondition_miss_makes_the_trial_open(self):
        dk0 = mt.deck_arc_cen("r")
        idle = [t["pre"][0] for t in dk0.trials if t["kind"] == "setup" and t["mode"] == "read"]
        dk, rep = self.arc_corner(dk0, lambda k, b: (mt.DATA_T >> b & 1) if k in idle else dk0.ops[k][6] >> b & 1)
        maps = mt.grade_arc(rep["corners"][0], dk)["maps"]
        self.assertTrue(all(v == "OPEN" for v in maps[("CEN", "read", "setup")].values()))
        self.assertEqual(mt.check_klt(rep), 2)

    def test_per_bit_trial_maps_bit_i_to_grid_point_i(self):
        dk0 = mt.deck_arc_d()
        hold = next(t for t in dk0.trials if t["kind"] == "hold")
        captured_after = 0.2  # a bit is captured iff it leaves no earlier than this

        def words(k, b):
            if k == hold["result"]:
                return mt.BIT_OFFSETS[b] >= captured_after
            return dk0.ops[k][6] >> b & 1

        dk, rep = self.arc_corner(dk0, words)
        maps = mt.grade_arc(rep["corners"][0], dk)["maps"]
        cells = maps[("D", "write", "hold")]
        self.assertEqual(cells[0.1], "FAIL")
        self.assertEqual(cells[0.2], "PASS")
        self.assertEqual(mt.bracket_text(mt.fold(cells, "hold"), "hold"), "+0.10 < T_h <= +0.20 ns")
        self.assertEqual(cells[-1.6], "FAIL")
        self.assertEqual(maps[("D", "write", "setup")][-1.6], "PASS")

    def test_write_zero_trial_passes_on_the_bits_that_read_back_zero(self):
        """#840: the word starts as ones, so a captured bit reads 0 and a
        missed capture leaves the 1 it held. The modeled flop captures a
        falling `D` that arrives by +0.3 ns and a rising `D` that leaves no
        earlier than +0.4 ns."""
        dk, rep, _ = self.arc_d_zero_corner()
        g = mt.grade_arc(rep["corners"][0], dk)
        setup, hold = g["maps"][("D", mt.WRITE_ZERO, "setup")], g["maps"][("D", mt.WRITE_ZERO, "hold")]
        self.assertEqual(g["pre_bad"], 0)
        self.assertEqual((setup[0.3], setup[0.4]), ("PASS", "FAIL"))
        self.assertEqual(mt.bracket_text(mt.fold(setup, "setup"), "setup"), "-0.40 < T_su <= -0.30 ns")
        self.assertEqual((hold[0.3], hold[0.4]), ("FAIL", "PASS"))
        self.assertEqual(mt.bracket_text(mt.fold(hold, "hold"), "hold"), "+0.30 < T_h <= +0.40 ns")
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(mt.check_klt(rep), 0)
        self.assertIn(f"D/{mt.WRITE_ZERO}/setup", stdout.getvalue())

    def test_write_zero_missed_write_is_a_failure_at_every_offset(self):
        """A write that never lands leaves the word at ones: every offset
        FAILS (`ceiling`), where the ones-writing rule would read 32 passes."""
        dk0 = mt.deck_arc_d_zero()
        results = {t["result"] for t in dk0.trials}
        dk, rep = self.arc_corner(dk0, lambda k, b: 1 if k in results else dk0.ops[k][6] >> b & 1)
        maps = mt.grade_arc(rep["corners"][0], dk)["maps"]
        for kind in ("setup", "hold"):
            cells = maps[("D", mt.WRITE_ZERO, kind)]
            self.assertEqual(set(cells.values()), {"FAIL"}, kind)
            self.assertEqual(mt.fold(cells, kind)["kind"], "ceiling", kind)

    def test_write_zero_sweep_is_open_unless_the_word_read_back_ones(self):
        """The read of the restored word is the precondition: a word that did
        not hold ones (or was not sampled) makes the sweep OPEN, never a
        column of failures or passes."""
        dk0 = mt.deck_arc_d_zero()
        primes = {t["kind"]: t["pre"][0] for t in dk0.trials}
        ok = lambda k, b: dk0.ops[k][6] >> b & 1
        # bit 9 of the setup sweep's restored word reads 0
        dk, rep = self.arc_corner(dk0, lambda k, b: 0 if (k, b) == (primes["setup"], 9) else ok(k, b))
        g = mt.grade_arc(rep["corners"][0], dk)
        self.assertEqual(g["pre_bad"], 1)
        self.assertEqual(set(g["maps"][("D", mt.WRITE_ZERO, "setup")].values()), {"OPEN"})
        self.assertEqual(set(g["maps"][("D", mt.WRITE_ZERO, "hold")].values()), {"PASS"})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(mt.check_klt(rep), 2)
        dk, rep = self.arc_corner(dk0, ok, missing={(primes["hold"], 0)})
        g = mt.grade_arc(rep["corners"][0], dk)
        self.assertEqual(set(g["maps"][("D", mt.WRITE_ZERO, "hold")].values()), {"OPEN"})

    def test_record_of_the_write_zero_deck_states_its_own_pattern(self):
        """A record grading `arc_d_zero` alone prints that deck's exercised
        row and no other family's, titles its table by the captured level,
        and leaves the reused CLK width table out when asked to."""
        _, rep = deck_stub("arc_d_zero")
        text, bare = mt.record_markdown([rep]), mt.record_markdown([rep], pulse_widths=False)
        self.assertIn("| Corner | sweep | D (write, capturing 0): T_su | D (write, capturing 0): T_h |", text)
        self.assertIn("| `arc_d_zero` | D (write, capturing 0) | setup | 0 of 27 complete | n/a | n/a | 27 |", text)
        rows = [l for l in text.splitlines() if l.startswith("| `") and "Exercised" not in l and "grid offset" in l]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].startswith("| `D` (write, capturing 0) | setup: `D[i]` falls `1 -> 0`"), rows[0])
        self.assertIn("hold: `D[i]` rises `0 -> 1`", rows[0])
        self.assertIn("#### External `CLK` high / low width", text)
        self.assertNotIn("External `CLK`", bare)
        self.assertEqual(text[: len(bare)], bare)

    def test_record_of_the_first_decks_prints_the_four_rows_their_records_carry(self):
        """The exercised-patterns table follows the decks graded: the #559
        decks print the four rows of the committed records, unchanged."""
        committed = (REPO / "sim/macro-timing/records/20261207-161405-0f6deee1.md").read_text()
        first = set(mt.DECKS) - {"arc_d_zero"}
        self.assertIn("\n".join(mt.coverage_lines(first)), committed)
        self.assertEqual(len(mt.coverage_lines(set(mt.DECKS))), len(mt.coverage_lines(first)) + 1)
        self.assertEqual(mt.coverage_lines({"clkq_c20"}), mt.COVERAGE_HEAD + [""])

    def test_committed_write_zero_record_is_its_report_s_own_rendering(self):
        """The `arc_d_zero` record's Result section is `record
        --no-pulse-widths` of the committed fleet report, byte for byte, so
        every bracket the record states is the grader's reading of that
        report; all 27 corners grade PASS with no precondition miss; and the
        report ran the body frozen as the record's netlist snapshot (issue
        #840)."""
        rid = "20261221-162319-8bb55827"
        report = REPO / f"sim/macro-timing/corners/{rid}/arc_d_zero/report.json"
        committed = (REPO / f"sim/macro-timing/records/{rid}.md").read_text()
        rendered = mt.record_markdown([str(report)], pulse_widths=False).replace(f"{REPO}/", "")
        self.assertNotIn(str(REPO), rendered)
        self.assertIn("\n### Result\n\n" + rendered.rstrip("\n") + "\n\n### Collection note\n", committed)
        rep = json.loads(report.read_text())
        dk = mt.deck_arc_d_zero()
        grades = [mt.grade_deck(c, dk) for c in rep["corners"]]
        self.assertEqual([(g["status"], g["pre_bad"]) for g in grades], [(mt.PASS, 0)] * 27)
        snapshot = (REPO / f"sim/macro-timing/netlist-snapshots/{rid}.arc_d_zero.spice").read_bytes()
        self.assertEqual(rep["environment"]["netlist_sha256"], hashlib.sha256(snapshot).hexdigest())

    REFRESH = "20261222-123250-f385d44c"  # the #939 campaign: ten decks here, the transition decks and `arc_d_zero` in their own records
    REFRESH_SLEW = "20261222-143706-d6f81402"
    REFRESH_D_ZERO = "20261222-123920-f385d44c"

    def refresh_report(self, deck: str, rid: str) -> Path:
        """Path to the committed fleet report of `deck` in campaign `self.REFRESH`,
        checked to have run the body frozen as record `rid`'s netlist snapshot
        over the committed DUT copy, and to grade PASS at all 27 corners."""
        camp = REPO / f"sim/macro-timing/corners/{self.REFRESH}"
        report = camp / f"{deck}/report.json"
        rep = json.loads(report.read_text())
        self.assertEqual(rep["corner_count"], 27)
        snapshot = (REPO / f"sim/macro-timing/netlist-snapshots/{rid}.{deck}.spice").read_bytes()
        self.assertEqual(rep["environment"]["netlist_sha256"], hashlib.sha256(snapshot).hexdigest())
        closure = {Path(e["path"]).name: e["sha256"] for e in rep["environment"]["netlist_closure"]}
        dut = (REPO / "sim/macro-smoke/testbench/sram_256x32.noarray.spice").read_bytes()
        self.assertEqual(closure["sram_256x32.noarray.spice"], hashlib.sha256(dut).hexdigest())
        self.assertEqual(closure[f"tb_macro_timing_{deck}.klt.spice"], rep["environment"]["netlist_sha256"])
        self.assertEqual(mt.check_klt(rep), 0, deck)
        return report

    def test_committed_refresh_records_are_their_reports_own_rendering(self):
        """The #939 re-collection on the committed netlist (#869's `wl_en`-gated
        sense latch): the ten-deck record's Result section is `record` of
        the committed fleet reports, byte for byte, its reused `CLK` width
        table being the pinned pulse record's; the transition record is
        `record` of its two reports; the `arc_d_zero` record is
        `record --no-pulse-widths` of its report; every report ran the body
        frozen as its netlist snapshot over the committed DUT copy; and every
        corner of every deck grades PASS."""
        decks = [d for d in mt.DECKS if not (d.startswith("clkq_slew") or d == "arc_d_zero")]
        reports = [self.refresh_report(d, self.REFRESH) for d in decks]
        rendered = mt.record_markdown(reports).replace(f"{REPO}/", "")
        self.assertNotIn(str(REPO), rendered)
        committed = (REPO / f"sim/macro-timing/records/{self.REFRESH}.md").read_text()
        self.assertIn("\n### Result\n\n" + rendered.rstrip("\n") + "\n\n### Collection note\n", committed)
        self.assertTrue(all(line in committed for line in mt.pulse_width_table()))
        self.assertNotIn("| not collected |", rendered)
        slews = [self.refresh_report(d, self.REFRESH_SLEW) for d in ("clkq_slew_c20", "clkq_slew_c100")]
        rendered_slew = mt.record_markdown(slews).replace(f"{REPO}/", "")
        self.assertNotIn("External `CLK`", rendered_slew)
        committed = (REPO / f"sim/macro-timing/records/{self.REFRESH_SLEW}.md").read_text()
        self.assertIn("\n### Result\n\n" + rendered_slew.rstrip("\n") + "\n\n### Collection note\n", committed)
        report = self.refresh_report("arc_d_zero", self.REFRESH_D_ZERO)
        bare = mt.record_markdown([report], pulse_widths=False).replace(f"{REPO}/", "")
        self.assertNotIn(str(REPO), bare)
        self.assertNotIn("External `CLK`", bare)
        committed = (REPO / f"sim/macro-timing/records/{self.REFRESH_D_ZERO}.md").read_text()
        self.assertIn("\n### Result\n\n" + bare.rstrip("\n") + "\n\n### Collection note\n", committed)

    def test_unmeasured_bit_is_open_never_fail(self):
        dk0 = mt.deck_arc_wen()
        setup = next(t for t in dk0.trials if t["kind"] == "setup")
        dk, rep = self.arc_corner(dk0, lambda k, b: dk0.ops[k][6] >> b & 1, missing={(setup["result"], 5)})
        cells = mt.grade_arc(rep["corners"][0], dk)["maps"][("WEN", "write", "setup")]
        self.assertEqual(cells[round(-1.6 + 0.5, 2)], "OPEN")
        self.assertEqual(mt.fold(cells, "setup")["kind"], "OPEN")
        self.assertEqual(mt.check_klt(rep), 2)

    def test_clkq_glitch_is_counted_apart_from_a_missing_arc(self):
        dk, rep = self.clkq_corner()
        c = rep["corners"][0]
        clk_k = (mt.edge(4) + mt.TRISE / 2) * 1e-9
        q3 = next(m for m in c["measurements"] if m["name"] == "q3_x")["crossings"]
        # an up-read (cycle 4: T) where Q[3] rises, falls, rises again
        base = [i for i, t in enumerate(q3["times"]) if abs(t - (clk_k + 4.0e-9)) < 1e-12]
        self.assertEqual(len(base), 1)
        q3["times"] += [clk_k + 5.0e-9, clk_k + 6.0e-9]
        q3["edges"] += ["fall", "rise"]
        order = sorted(range(len(q3["times"])), key=q3["times"].__getitem__)
        q3["times"], q3["edges"] = [q3["times"][i] for i in order], [q3["edges"][i] for i in order]
        g = mt.grade_clkq(c, dk)
        self.assertEqual((g["arcs"], g["glitch"], g["missing"], g["multi"]), (g["arcs_expected"] - 1, 1, 0, 0))
        self.assertEqual(g["status"], "FAIL")
        (k, b, xs), = g["glitches"]
        self.assertEqual((k, b), (4, 3))
        self.assertEqual([e for e, _ in xs], ["rise", "fall", "rise"])
        self.assertEqual([t for _, t in xs], [4.0, 5.0, 6.0])
        # a dropped crossing is a missing arc, not a glitch
        dk, rep = self.clkq_corner(drop={(4, 0)})
        g = mt.grade_clkq(rep["corners"][0], dk)
        self.assertEqual((g["glitch"], g["missing"]), (0, 1))

    def test_per_bit_rail_rule_uses_each_bits_own_sample(self):
        for name, kind in (("arc_d", "setup"), ("arc_wen", "setup")):
            dk0 = mt.DECKS[name]()
            t = next(t for t in dk0.trials if t["kind"] == kind)
            dk, rep = self.arc_corner(dk0, lambda k, b: dk0.ops[k][6] >> b & 1 if dk0.ops[k][6] is not None else 0)
            c = rep["corners"][0]
            for m in c["measurements"]:
                if m["name"] == f"q7_op{t['result']}":
                    m["value"] = 0.6 * c["supply_v"]["vvdd"]  # in the undefined band
                elif m["name"] == f"q0_op{t['result']}":
                    m["value"] = c["supply_v"]["vvdd"]  # a clean 1 next to it
            cells = mt.grade_arc(c, dk)["maps"][(t["sig"], "write", kind)]
            self.assertEqual(cells[mt.BIT_OFFSETS[7]], "FAIL", name)
            self.assertEqual(cells[mt.BIT_OFFSETS[0]], "PASS", name)

    def test_per_bit_capture_at_both_strict_limits(self):
        for name, mode, expected in (
            ("arc_d", "write", ["FAIL", "FAIL", "FAIL", "PASS", "OPEN"]),
            ("arc_d_zero", mt.WRITE_ZERO, ["PASS", "FAIL", "FAIL", "FAIL", "OPEN"]),
        ):
            with self.subTest(deck=name):
                dk, rep = deck_stub(name)
                result = next(t["result"] for t in dk.trials if t["kind"] == "setup")
                c = rep["corners"][0]
                vdd = c["supply_v"]["vvdd"]
                low, high = 0.2 * vdd, 0.8 * vdd
                samples = [math.nextafter(low, -math.inf), low, high, math.nextafter(high, math.inf), None]
                by_name = {m["name"]: m for m in c["measurements"]}
                for b, sample in enumerate(samples):
                    by_name[f"q{b}_op{result}"]["value"] = sample
                cells = mt.grade_arc(c, dk)["maps"][("D", mode, "setup")]
                self.assertEqual([cells[off] for off in mt.BIT_OFFSETS[:len(samples)]], expected)

    def test_failed_or_missing_prime_makes_the_write_setup_trial_open(self):
        for name, key in (("arc_gwen_w", ("GWEN", "write", "setup")), ("arc_wen", ("WEN", "write", "setup"))):
            dk0 = mt.DECKS[name]()
            setup = [t for t in dk0.trials if t["kind"] == "setup"]
            self.assertTrue(all(t["pre"] for t in setup), name)
            primes = {k for t in setup for k in t["pre"]}
            self.assertTrue(all(dk0.ops[k][6] == mt.DATA_P for k in primes))
            ok = lambda k, b: dk0.ops[k][6] >> b & 1
            dk, rep = self.arc_corner(dk0, ok)
            self.assertEqual(mt.grade_arc(rep["corners"][0], dk)["pre_bad"], 0)
            # prime reads back the written word instead of its own: failed prime
            dk, rep = self.arc_corner(dk0, lambda k, b: (mt.DATA_T >> b & 1) if k in primes else ok(k, b))
            g = mt.grade_arc(rep["corners"][0], dk)
            self.assertTrue(g["pre_bad"] >= 1 and all(v == "OPEN" for v in g["maps"][key].values()), name)
            # prime unmeasured: also OPEN
            dk, rep = self.arc_corner(dk0, ok, missing={(k, 0) for k in primes})
            g = mt.grade_arc(rep["corners"][0], dk)
            self.assertTrue(all(v == "OPEN" for v in g["maps"][key].values()), name)

    def arc_a_read_corner(self):
        """`arc_a_r` under a modeled flop that captures `DATA_T` on a setup
        trial at or before 0.0 ns and on a hold trial from +0.25 ns, and
        otherwise keeps `DATA_P`: setup passes at 0 and fails at +0.75 ns,
        hold the reverse. Every other sampled cycle returns its own word."""
        dk0 = mt.deck_arc_a("r")
        trials = {(t["kind"], t["off"]): t["result"] for t in dk0.trials}

        def words(k, b):
            hit = next(((kind, off) for (kind, off), r in trials.items() if r == k), None)
            if hit is None:
                return dk0.ops[k][6] >> b & 1  # every other sampled cycle returns its own word
            kind, off = hit
            captured = off <= 0.0 if kind == "setup" else off >= 0.25  # the modeled flop
            return (mt.DATA_T if captured else mt.DATA_P) >> b & 1

        return (*self.arc_corner(dk0, words), trials)

    def arc_d_zero_corner(self):
        """`arc_d_zero` under a modeled flop that captures, per bit, on the
        setup trial while the bit's offset is at most +0.3 ns and on the hold
        trial from +0.4 ns, so a captured bit reads 0 where the word was
        ones: the setup sweep passes through +0.3 ns, the hold sweep from
        +0.4 ns."""
        dk0 = mt.deck_arc_d_zero()
        result = {t["kind"]: t["result"] for t in dk0.trials}

        def words(k, b):
            off = mt.BIT_OFFSETS[b]
            if k == result["setup"]:
                return 0 if off <= 0.3 else 1
            if k == result["hold"]:
                return 0 if off >= 0.4 else 1
            return dk0.ops[k][6] >> b & 1

        return (*self.arc_corner(dk0, words), result)

    def test_repeated_q_name_in_a_whole_word_result_is_open_in_either_row_order(self):
        """#906: `grade_arc` reads its samples through the shared scalar
        reader, so a sample the report carries under a repeated name is
        unavailable -- its trial is OPEN whichever copy is last and whether
        the copies conflict or agree, never the verdict the last one would
        give -- and the other trials keep their own."""
        dk, rep, trials = self.arc_a_read_corner()
        want = mt.grade_arc(rep["corners"][0], dk)
        self.assertEqual(
            want["maps"],
            {("A", "read", "setup"): {0.0: "PASS", 0.75: "FAIL"}, ("A", "read", "hold"): {0.0: "FAIL", 0.75: "PASS"}},
        )
        sample = f"q0_op{trials[('setup', 0.0)]}"  # of the trial that passes
        for last in (True, False):
            for value in (0.0, 3.3):  # the opposite rail (a miss) and the original's own
                with self.subTest(last=last, value=value):
                    g = mt.grade_arc(repeated(copy.deepcopy(rep["corners"][0]), sample, value, last), dk)
                    self.assertEqual(g["maps"][("A", "read", "setup")], {0.0: "OPEN", 0.75: "FAIL"})
                    self.assertEqual(g["maps"][("A", "read", "hold")], want["maps"][("A", "read", "hold")])
                    self.assertEqual(g["pre_bad"], 0)
                    self.assertEqual(mt.fold(g["maps"][("A", "read", "setup")], "setup")["kind"], "OPEN")
        cid = mt.corner_ids()[0]
        rep["corners"][0] = repeated(copy.deepcopy(rep["corners"][0]), sample, 0.0)
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(mt.check_klt(rep), 2)
        self.assertEqual(
            [ln for ln in stdout.getvalue().splitlines() if ln.startswith(f"RESULT: {cid} ")],
            [
                f"RESULT: {cid} arc_a_r A/read/setup [+0:O +0.75:F] -> OPEN (first swept offset unmeasured)",
                f"RESULT: {cid} arc_a_r A/read/hold [+0:F +0.75:P] -> 0.00 < T_h <= +0.75 ns",
                f"RESULT: {cid} arc_a_r OPEN (precondition_misses=0)",
            ],
        )
        self.assertEqual(stdout.getvalue().count(" PASS (precondition_misses=0)\n"), 26)  # every other corner keeps its verdict

    def test_repeated_q_name_in_a_precondition_misses_it_in_either_row_order(self):
        """A precondition sample under a repeated name is not the PASS the
        trial needs: the trial is OPEN (a precondition miss, counted),
        whichever copy is last, and a trial with its own precondition keeps
        its verdict."""
        dk, rep, trials = self.arc_a_read_corner()
        want = mt.grade_arc(rep["corners"][0], dk)
        pre = next(t for t in dk.trials if (t["kind"], t["off"]) == ("setup", 0.0))["pre"][0]
        for last in (True, False):
            for value in (0.0, 3.3):
                with self.subTest(last=last, value=value):
                    g = mt.grade_arc(repeated(copy.deepcopy(rep["corners"][0]), f"q0_op{pre}", value, last), dk)
                    self.assertEqual(g["maps"][("A", "read", "setup")], {0.0: "OPEN", 0.75: "FAIL"})
                    self.assertEqual(g["maps"][("A", "read", "hold")], want["maps"][("A", "read", "hold")])
                    self.assertEqual(g["pre_bad"], 1)

    def test_repeated_q_name_in_a_per_bit_result_is_open_in_either_row_order(self):
        """#906: a per-bit trial's sample under a repeated name is OPEN at
        that bit's offset only -- one that would turn a PASS into a FAIL and
        one that would turn a FAIL into a PASS alike -- every other offset
        keeps its own verdict, the sweep reads OPEN where its boundary was,
        and a repeated name in the precondition misses it for the whole
        sweep."""
        dk, rep, result = self.arc_d_zero_corner()
        want = mt.grade_arc(rep["corners"][0], dk)
        setup, hold = (want["maps"][("D", mt.WRITE_ZERO, kind)] for kind in ("setup", "hold"))
        self.assertEqual((setup[-1.6], setup[0.3], setup[0.4], hold[0.3], hold[0.4]), ("PASS", "PASS", "FAIL", "FAIL", "PASS"))
        prime = next(t for t in dk.trials if t["kind"] == "setup")["pre"][0]
        for last in (True, False):
            for b, value in ((0, 3.3), (20, 0.0)):  # bit 0 passes at -1.6 and bit 20 fails at +0.4: the copy reads the other rail
                with self.subTest(last=last, bit=b):
                    off = mt.BIT_OFFSETS[b]
                    g = mt.grade_arc(repeated(copy.deepcopy(rep["corners"][0]), f"q{b}_op{result['setup']}", value, last), dk)
                    got = g["maps"][("D", mt.WRITE_ZERO, "setup")]
                    self.assertEqual(got[off], "OPEN")
                    self.assertEqual({o: s for o, s in got.items() if o != off}, {o: s for o, s in setup.items() if o != off})
                    self.assertEqual(g["maps"][("D", mt.WRITE_ZERO, "hold")], hold)
                    self.assertEqual(g["pre_bad"], 0)
                    self.assertEqual(mt.fold(got, "setup")["kind"], "OPEN")
            with self.subTest(last=last, sample="precondition"):
                g = mt.grade_arc(repeated(copy.deepcopy(rep["corners"][0]), f"q0_op{prime}", 0.0, last), dk)
                self.assertEqual(set(g["maps"][("D", mt.WRITE_ZERO, "setup")].values()), {"OPEN"})
                self.assertEqual(g["maps"][("D", mt.WRITE_ZERO, "hold")], hold)
                self.assertEqual(g["pre_bad"], 1)

    def test_null_non_finite_and_malformed_samples_are_open(self):
        """A result sample that is null, non-finite or not a number, or that
        the report does not carry, is unmeasured: OPEN at its offset (per
        bit) or for its trial (whole word), never graded by what its
        comparison happens to say; as a precondition sample it misses the
        precondition."""
        bad = [
            ("null", lambda c, n: resample(c, n, None)),
            ("absent", absent),
            ("nan", lambda c, n: resample(c, n, float("nan"))),
            ("inf", lambda c, n: resample(c, n, float("inf"))),
            ("-inf", lambda c, n: resample(c, n, float("-inf"))),
            ("text", lambda c, n: resample(c, n, "n/a")),
            ("bool", lambda c, n: resample(c, n, True)),
        ]
        dk, rep, result = self.arc_d_zero_corner()
        want = mt.grade_arc(rep["corners"][0], dk)
        setup, hold = (want["maps"][("D", mt.WRITE_ZERO, kind)] for kind in ("setup", "hold"))
        for label, spoil in bad:
            for b in (0, 20):
                with self.subTest(sample=label, bit=b):
                    off = mt.BIT_OFFSETS[b]
                    g = mt.grade_arc(spoil(copy.deepcopy(rep["corners"][0]), f"q{b}_op{result['setup']}"), dk)
                    got = g["maps"][("D", mt.WRITE_ZERO, "setup")]
                    self.assertEqual(got[off], "OPEN")
                    self.assertEqual({o: s for o, s in got.items() if o != off}, {o: s for o, s in setup.items() if o != off})
                    self.assertEqual(g["maps"][("D", mt.WRITE_ZERO, "hold")], hold)
                    self.assertEqual(g["pre_bad"], 0)
        dk, rep, trials = self.arc_a_read_corner()
        want = mt.grade_arc(rep["corners"][0], dk)
        pre = next(t for t in dk.trials if (t["kind"], t["off"]) == ("setup", 0.0))["pre"][0]
        for label, spoil in bad:
            for sample_of, sample, pre_bad in (("result", f"q0_op{trials[('setup', 0.0)]}", 0), ("precondition", f"q0_op{pre}", 1)):
                with self.subTest(sample=label, sample_of=sample_of):
                    g = mt.grade_arc(spoil(copy.deepcopy(rep["corners"][0]), sample), dk)
                    self.assertEqual(g["maps"][("A", "read", "setup")], {0.0: "OPEN", 0.75: "FAIL"})
                    self.assertEqual(g["maps"][("A", "read", "hold")], want["maps"][("A", "read", "hold")])
                    self.assertEqual(g["pre_bad"], pre_bad)

    def test_record_keeps_each_decks_own_not_collected_rows(self):
        import corner_matrix as cm

        ids = cm.corner_ids()

        def deck_report(name, lost):
            dk = mt.DECKS[name]()
            words = lambda k, b: dk.ops[k][6] >> b & 1 if dk.ops[k][6] is not None else 0
            _, rep = self.arc_corner(dk, words)
            for c, cid in zip(rep["corners"], ids):  # stub_report emits the corners in matrix order
                if cid in lost:
                    c.update(status="error", measurements=[], diagnostics=[{"code": "lost_shard"}])
            return rep

        a = deck_report("arc_a_r", {ids[0]})
        b = deck_report("arc_cen_r", {ids[1]})

        def rows(order):
            text = mt.record_markdown(order)
            out = {}
            cur = None
            for line in text.splitlines():
                if line.startswith("#### `arc_"):
                    cur = line.split("`")[1]
                elif cur and line.startswith("| `") and "| not collected" in line or cur and line.startswith("| `") and "complete" in line:
                    out.setdefault(cur, []).append(line)
            return out

        fwd, rev = rows([a, b]), rows([b, a])
        self.assertEqual(fwd, rev)
        lost_a = [l for l in fwd["arc_a_r"] if "lost_shard" in l]
        lost_b = [l for l in fwd["arc_cen_r"] if "lost_shard" in l]
        self.assertEqual([l.split("`")[1] for l in lost_a], [ids[0]])
        self.assertEqual([l.split("`")[1] for l in lost_b], [ids[1]])
        self.assertTrue(any(l.startswith(f"| `{ids[1]}` | complete") for l in fwd["arc_a_r"]))
        self.assertTrue(any(l.startswith(f"| `{ids[0]}` | complete") for l in fwd["arc_cen_r"]))

    def test_record_uses_declared_sweep_order_without_collected_corners(self):
        dk = mt.Deck("arc_mixed")
        for mode, kind, off in (
            ("write", "hold", 0), ("read", "setup", 0), ("write", "setup", 0), ("write", "hold", 0.75),
        ):
            dk.trial("CEN", mode, kind, cycle=0, result=0, off=off)
        with patch.dict(mt.DECKS, {dk.name: lambda: dk}):
            lines = mt.record_markdown([stub_report(dk)]).splitlines()

        envelope = [line for line in lines if line.startswith("| `arc_mixed` | CEN")]
        self.assertEqual(envelope, [
            "| `arc_mixed` | CEN (write) | hold | 0 of 0 complete | n/a | n/a | 0 |",
            "| `arc_mixed` | CEN (read) | setup | 0 of 0 complete | n/a | n/a | 0 |",
            "| `arc_mixed` | CEN (write) | setup | 0 of 0 complete | n/a | n/a | 0 |",
        ])
        self.assertIn("| Corner | sweep | CEN (write): T_su | CEN (write): T_h | CEN (read): T_su | CEN (read): T_h |", lines)

    def test_record_tables_name_every_corner_and_sweep(self):
        dk, rep = self.clkq_corner()
        text = mt.record_markdown([rep])
        self.assertIn("CLK-to-Q rise (ns)", text)
        self.assertIn("`tt_25c_3.30v`", text)
        self.assertIn("| 4.000..4.000 | 4.500..4.500 | 160/160 | 0 | 0 | 0 |", text)

    def with_duplicate(self, rep, i, complete_last):
        """`rep` with corner `i` carried twice: its own complete row and a copy
        with an empty measurement list, the complete copy last or first."""
        full = copy.deepcopy(rep["corners"][i])
        empty = copy.deepcopy(full)
        empty["measurements"] = []
        rep["corners"][i : i + 1] = [empty, full] if complete_last else [full, empty]
        return rep

    def test_clkq_duplicate_corner_is_open_whichever_copy_is_last(self):
        """#582: a corner the report carries twice is ambiguous. Neither copy
        is graded, `check-klt` and `record` name the duplication, and the
        record does not depend on row order."""
        import corner_matrix as cm

        cid = cm.corner_ids()[0]
        self.assertEqual(cid, "ff_-40c_2.97v")
        texts = []
        for complete_last in (True, False):
            with self.subTest(complete_last=complete_last):
                _, rep = self.clkq_corner()
                rep = self.with_duplicate(rep, 0, complete_last)
                with redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(mt.check_klt(rep), 2)
                lines = [ln for ln in stdout.getvalue().splitlines() if ln.startswith(f"RESULT: {cid} ")]
                self.assertEqual(lines, [f"RESULT: {cid} clkq_c20 OPEN (duplicate corner in report, 2 rows)"])
                texts.append(mt.record_markdown([rep]))
        self.assertEqual(texts[0], texts[1])
        why = f"| `{cid}` | duplicate corner in report, 2 rows |"
        rows = [ln for ln in texts[0].splitlines() if ln.startswith(why)]
        self.assertEqual(rows, [f"{why} n/a | n/a | 0/160 | 0 | 0 | n/a | n/a | OPEN |"])
        self.assertIn("| `tt_25c_3.30v` | PASS (bad=0, undefined=0, unmeasured=0) | 4.000..4.000 | 4.500..4.500 | 160/160 |", texts[0])

    def test_arc_duplicate_corner_is_open_and_stays_out_of_the_envelope(self):
        import corner_matrix as cm

        dk0 = mt.DECKS["arc_a_r"]()
        dk, rep = self.arc_corner(dk0, lambda k, b: dk0.ops[k][6] >> b & 1 if dk0.ops[k][6] is not None else 0)
        cid = cm.corner_ids()[0]
        rep = self.with_duplicate(rep, 0, True)
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(mt.check_klt(rep), 2)
        lines = [ln for ln in stdout.getvalue().splitlines() if ln.startswith(f"RESULT: {cid} ")]
        self.assertEqual(lines, [f"RESULT: {cid} arc_a_r OPEN (duplicate corner in report, 2 rows)"])
        text = mt.record_markdown([rep])
        why = f"| `{cid}` | duplicate corner in report, 2 rows |"
        rows = [ln for ln in text.splitlines() if ln.startswith(why)]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].startswith(f"{why} duplicate corner in report |"), rows[0])
        self.assertEqual(rows[0].count("duplicate corner in report"), 1 + 2 * len({(t["sig"], t["mode"]) for t in dk0.trials}))
        self.assertNotIn(f"| `{cid}` | A/read/", text)  # no raw map of either copy
        self.assertNotIn("of 27 complete", text)
        self.assertEqual(text.count(" of 26 complete |"), len({(t["sig"], t["mode"], t["kind"]) for t in dk0.trials}))

    def test_merged_marks_a_triplicate_with_its_row_count_alone(self):
        cid = mt.corner_ids()[0]
        _, rep = self.clkq_corner()
        rep["corners"][0:1] = [copy.deepcopy(rep["corners"][0]) for _ in range(3)]
        picked = mt.merged([rep])["clkq_c20"][3]
        self.assertEqual(picked[cid], (0, {mt.DUPLICATE_KEY: 3}))
        self.assertIn(cid, mt.merged([rep], missing_only=True)["clkq_c20"][3].values())

    def test_checker_and_record_use_the_collected_corners_deck_grade(self):
        cid = mt.corner_ids()[0]
        for name in ("clkq_c20", "clkq_slew_c20", "arc_d"):
            with self.subTest(deck=name):
                dk, rep = deck_stub(name, keep={cid})
                grade = mt.grade_deck(rep["corners"][0], dk)
                # Give the grade a verdict and setup bracket the raw samples cannot produce.
                status = mt.OPEN if name == "arc_d" else mt.FAIL
                grade["status"] = status
                if name == "arc_d":
                    grade["folded"][("D", "write", "setup")] = mt.fold({0.2: mt.PASS, 0.3: mt.FAIL}, "setup")

                with patch.object(mt, "grade_deck", return_value=grade) as grader:
                    with redirect_stdout(io.StringIO()) as stdout:
                        exit_code = mt.check_klt(rep)
                    grader.assert_called_once()
                    grader.reset_mock()
                    record = mt.record_markdown([rep])
                    grader.assert_called_once()

                self.assertEqual(exit_code, 2 if status == mt.OPEN else 1)
                self.assertIn(f"RESULT: {cid} {name} {status} (", stdout.getvalue())
                if name == "arc_d":
                    bracket = "-0.30 < T_su <= -0.20 ns"
                    self.assertRegex(stdout.getvalue(), rf"D/write/setup \[[^\n]*\] -> {re.escape(bracket)}\n")
                    self.assertIn(f"| `{cid}` | open (precondition misses 0) | {bracket} |", record)
                else:
                    self.assertRegex(record, rf"\| `{cid}` \| [^\n]*\| FAIL\b")

    def test_record_derives_each_arc_rows_status_and_brackets_once(self):
        """The envelope and the per-corner table read one derivation per
        collected arc row: neither folds a bracket or grades a sweep status
        for itself."""
        ids = mt.corner_ids()
        _, arc = deck_stub("arc_a_r", lost_ids={ids[0]})
        _, clkq = deck_stub("clkq_c20")
        calls = {"fold": 0, "sweep_status": 0}
        fold, sweep_status = mt.fold, mt.sweep_status

        def counted(name, fn):
            def inner(*a, **kw):
                calls[name] += 1
                return fn(*a, **kw)

            return inner

        mt.fold, mt.sweep_status = counted("fold", fold), counted("sweep_status", sweep_status)
        try:
            mt.record_markdown([arc, clkq])
        finally:
            mt.fold, mt.sweep_status = fold, sweep_status
        sweeps = len({(t["sig"], t["mode"], t["kind"]) for t in mt.DECKS["arc_a_r"]().trials})
        self.assertEqual(calls, {"sweep_status": len(ids) - 1, "fold": (len(ids) - 1) * sweeps})

    def test_envelope_ranges_signed_bounds_across_corners(self):
        setup, hold = ("D", "write", "setup"), ("D", "write", "hold")
        rows = {}
        for cid, offset in enumerate((0.1, 0.0, 0.3)):
            folded = {
                setup: mt.fold({offset: mt.PASS, offset + 0.1: mt.FAIL}, "setup"),
                hold: mt.fold({offset: mt.FAIL, offset + 0.1: mt.PASS}, "hold"),
            }
            rows[cid] = {"status": mt.PASS, "folded": folded}

        lines = mt.envelope_lines([("arc_d", [setup, hold], rows, {})])
        self.assertIn("| `arc_d` | D (write) | setup | 3 of 3 complete | -0.30 .. 0.00 | -0.40 .. -0.10 | 0 |", lines)
        self.assertIn("| `arc_d` | D (write) | hold | 3 of 3 complete | +0.10 .. +0.40 | 0.00 .. +0.30 | 0 |", lines)

    def test_record_envelope_and_per_corner_table_read_one_folded_bracket(self):
        """A complete corner with a plain bracket is ranged by the envelope at
        the bounds its table row prints, a complete corner whose bracket
        carries a note is counted in `other`, and a corner with an unmeasured
        offset is `open` in the table and in neither envelope count."""
        import corner_matrix as cm

        ids = cm.corner_ids()
        dk, rep = deck_stub("arc_d")
        k = next(t for t in dk.trials if t["kind"] == "setup")["result"]
        ids_by_key = klt_bench.matrix_key_ids()
        by_id = {ids_by_key[klt_bench.corner_key(c)]: c for c in rep["corners"]}

        def setup_sample(corner, status_of):
            """Replace the D setup trial's result sample bit by bit: PASS reads the rail, FAIL reads 0, OPEN has no sample."""
            vdd = corner["supply_v"]["vvdd"]
            corner["measurements"] = [m for m in corner["measurements"] if not m["name"].endswith(f"_op{k}")] + [
                {"name": f"q{b}_op{k}", "value": vdd if status_of(b) == "PASS" else 0.0, "status": "pass"}
                for b in range(32)
                if status_of(b) != "OPEN"
            ]

        plain, noted, unmeasured = (by_id[cid] for cid in ids[:3])
        setup_sample(plain, lambda b: "PASS" if b < 20 else "FAIL")
        setup_sample(noted, lambda b: "PASS" if b < 20 or b == 31 else "FAIL")
        setup_sample(unmeasured, lambda b: "OPEN" if b == 0 else "PASS")
        text = mt.record_markdown([rep])
        lines = text.splitlines()
        self.assertIn("| `arc_d` | D (write) | setup | 1 of 26 complete | -0.30 .. -0.30 | -0.40 .. -0.40 | 25 |", lines)
        self.assertIn("| `arc_d` | D (write) | hold | 0 of 26 complete | n/a | n/a | 26 |", lines)
        floor = "passes at every swept offset (boundary beyond the grid)"
        self.assertIn(f"| `{ids[0]}` | complete | -0.40 < T_su <= -0.30 ns | {floor} |", lines)
        self.assertIn(f"| `{ids[1]}` | complete | -0.40 < T_su <= -0.30 ns [non-monotonic: PASS at +1.5] | {floor} |", lines)
        beyond = ", ".join(f"{o:+g}" for o in mt.BIT_OFFSETS[1:])
        self.assertIn(f"| `{ids[2]}` | open (precondition misses 0) | OPEN (first swept offset unmeasured; non-monotonic: PASS at {beyond}) | {floor} |", lines)

    def test_off_grid_supply_does_not_fill_the_nearest_matrix_row(self):
        """A 3.301 V row is not the 3.300 V corner (a two-decimal key merged
        them): the row it would have filled is not collected."""
        dk, rep = self.clkq_corner()
        off = next(c for c in rep["corners"] if (c["process"], c["temperature_c"], c["supply_v"]["vvdd"]) == ("tt", 25, 3.3))
        off["supply_v"]["vvdd"] = 3.301
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(mt.check_klt(rep), 2)
        out = stdout.getvalue()
        self.assertIn("RESULT: tt_25c_3.30v clkq_c20 OPEN (not collected)", out)
        self.assertEqual(sum(" PASS " in ln for ln in out.splitlines()), 26)

    # (matrix axes of the row, the fractional temperature beside it, the row's id)
    FRACTIONAL = ((("tt", 25, 3.3), 25.75, "tt_25c_3.30v"), (("ff", -40, 2.97), -40.5, "ff_-40c_2.97v"))

    def test_fractional_temperature_does_not_fill_the_nearest_matrix_row(self):
        """#841: a 25.75 C row is not the 25 C corner, nor a -40.5 C row the
        -40 C one (truncating the temperature toward zero joined each to the
        grid point beside it): the row it would have filled is not collected."""
        for axes, temp, cid in self.FRACTIONAL:
            with self.subTest(temp=temp):
                dk, rep = self.clkq_corner()
                off = next(c for c in rep["corners"] if (c["process"], c["temperature_c"], c["supply_v"]["vvdd"]) == axes)
                off["temperature_c"] = temp
                _, _, _, picked = mt.merged([rep])[dk.name]
                self.assertNotIn(cid, picked)
                with redirect_stdout(io.StringIO()) as stdout:
                    self.assertEqual(mt.check_klt(rep), 2)
                out = stdout.getvalue()
                self.assertIn(f"RESULT: {cid} clkq_c20 OPEN (not collected)", out)
                self.assertEqual(sum(" PASS " in ln for ln in out.splitlines()), 26)

    def test_matrix_row_stays_collected_beside_a_fractional_neighbour(self):
        """With both temperatures in the report the matrix row is its own one
        row -- graded, not OPEN as a duplicate of its neighbour -- in either
        row order."""
        for axes, temp, cid in self.FRACTIONAL:
            for first in (False, True):
                with self.subTest(temp=temp, off_grid_first=first):
                    dk, rep = self.clkq_corner()
                    on = next(c for c in rep["corners"] if (c["process"], c["temperature_c"], c["supply_v"]["vvdd"]) == axes)
                    neighbour = dict(copy.deepcopy(on), temperature_c=temp, measurements=[])
                    rep["corners"].insert(0 if first else len(rep["corners"]), neighbour)
                    _, _, _, picked = mt.merged([rep])[dk.name]
                    self.assertEqual(picked[cid], (0, on))
                    with redirect_stdout(io.StringIO()) as stdout:
                        self.assertEqual(mt.check_klt(rep), 0)
                    lines = stdout.getvalue().splitlines()
                    self.assertTrue(any(ln.startswith(f"RESULT: {cid} clkq_c20 PASS ") for ln in lines), lines)
                    self.assertEqual(sum(" clkq_c20 PASS " in ln for ln in lines), 27)
                    self.assertEqual(lines[-1], "RESULT: clkq_c20 = PASS over 27 corners from 1 report")


def lost(corner, code="lost_shard"):
    """A report corner as the fleet returns an unrun unit: `error`, no values."""
    return dict(corner, status="error", measurements=[], diagnostics=[{"code": code}])


def repeated(corner, name, value, last=True):
    """`corner` with a second measurement called `name`, valued `value`, after
    (`last`) or before the original measurement."""
    m = {"name": name, "value": value, "status": "pass"}
    corner["measurements"].append(m) if last else corner["measurements"].insert(0, m)
    return corner


def resample(corner, name, value):
    """`corner` with its measurement `name` valued `value`."""
    next(m for m in corner["measurements"] if m["name"] == name)["value"] = value
    return corner


def absent(corner, name):
    """`corner` with no measurement called `name` at all."""
    corner["measurements"] = [m for m in corner["measurements"] if m["name"] != name]
    return corner


def deck_stub(name, lost_ids=(), code="lost_shard", keep=()):
    """`name`'s complete stub report with the corners in `lost_ids` unrun and
    only the corners in `keep` present (every corner when `keep` is empty)."""
    dk = mt.DECKS[name]()
    values = {
        f"q{b}_op{k}": 3.3 if o[6] >> b & 1 else 0.0
        for k, o in enumerate(dk.ops)
        if o[6] is not None
        for b in range(32)
    }
    rep = stub_report(dk, values)
    corners = []
    ids_by_key = klt_bench.matrix_key_ids()
    for c in rep["corners"]:
        cid = ids_by_key[klt_bench.corner_key(c)]
        if keep and cid not in keep:
            continue
        corners.append(lost(c, code) if cid in lost_ids else c)
    return dk, dict(rep, corners=corners)


def write_reps(reps, td):
    paths = []
    for i, rep in enumerate(reps):
        p = Path(td) / f"r{i}.json"
        p.write_text(json.dumps(rep))
        paths.append(p)
    return paths


class FollowupTest(unittest.TestCase):
    def test_followup_request_holds_only_the_uncollected_corners(self):
        dk, rep = deck_stub("arc_d", lost_ids={"ss_25c_3.30v", "tt_25c_2.97v", "tt_125c_2.97v"})
        with tempfile.TemporaryDirectory() as td:
            missing = mt.merged(write_reps([rep], td), missing_only=True)["arc_d"][3]
            req = mt.followup_request(dk, missing, mt.FOLLOWUP_DIR)
        tt = {"name": "tt", "sections": ["typical"]}
        ss = {"name": "ss", "sections": ["ss"]}
        self.assertEqual(
            req["corners"],
            {
                "units": [
                    {"process": tt, "supply_v": {"vvdd": 2.97}, "temperature_c": 25},
                    {"process": tt, "supply_v": {"vvdd": 2.97}, "temperature_c": 125},
                    {"process": ss, "supply_v": {"vvdd": 3.3}, "temperature_c": 25},
                ]
            },
        )
        strip = lambda r: {k: v for k, v in r.items() if k not in ("corners", "netlist")}
        self.assertEqual(strip(req), strip(mt.klt_request(dk)))
        self.assertEqual(req["netlist"], "../../testbench/tb_macro_timing_arc_d.klt.spice")
        self.assertEqual(list(missing.values()), ["tt_25c_2.97v", "tt_125c_2.97v", "ss_25c_3.30v"])

    def test_followup_recollects_a_corner_measured_at_a_fractional_temperature(self):
        """#841: a report whose -40 C row was measured at -40.5 C has no values
        for the ratified corner, so the follow-up names that corner at its own
        grid temperature."""
        dk, rep = deck_stub("arc_d")
        off = next(c for c in rep["corners"] if (c["process"], c["temperature_c"], c["supply_v"]["vvdd"]) == ("ff", -40, 2.97))
        off["temperature_c"] = -40.5
        with tempfile.TemporaryDirectory() as td:
            missing = mt.merged(write_reps([rep], td), missing_only=True)["arc_d"][3]
        self.assertEqual(list(missing.values()), ["ff_-40c_2.97v"])
        self.assertEqual(
            mt.followup_request(dk, missing, mt.FOLLOWUP_DIR)["corners"],
            {"units": [{"process": {"name": "ff", "sections": ["ff"]}, "supply_v": {"vvdd": 2.97}, "temperature_c": -40}]},
        )

    def test_followup_is_none_once_every_corner_has_values(self):
        # a measured failure is a result: kept, never re-run
        dk, rep = deck_stub("arc_d")
        with tempfile.TemporaryDirectory() as td:
            missing = mt.merged(write_reps([rep], td), missing_only=True)["arc_d"][3]
        self.assertEqual(missing, {})
        self.assertIsNone(mt.followup_request(dk, missing, mt.FOLLOWUP_DIR))

    def test_write_followups_merges_reports_and_removes_a_stale_request(self):
        ids = mt.corner_ids()
        _, campaign = deck_stub("arc_d", lost_ids=set(ids[:3]))
        _, follow = deck_stub("arc_d", keep={ids[0]})
        _, complete = deck_stub("clkq_c20")
        with tempfile.TemporaryDirectory() as td:
            paths = write_reps([complete, campaign, follow], td)
            out = Path(td) / "requests" / "followup"
            out.mkdir(parents=True)
            stale = out / "clkq_c20.json"
            stale.write_text("{}")
            with redirect_stdout(io.StringIO()) as log:
                written = mt.write_followups(paths, out)
            self.assertEqual([p.name for p in written], ["arc_d.json"])  # deck priority order
            self.assertFalse(stale.exists())
            self.assertIn("clkq_c20: every corner collected", log.getvalue())
            units = json.loads((out / "arc_d.json").read_text())["corners"]["units"]
            self.assertEqual(len(units), 2)
            self.assertEqual(units[0]["supply_v"], {"vvdd": 3.3})
            self.assertTrue((out / "arc_d.json").read_text().endswith("\n"))

    def test_write_followups_writes_in_deck_priority_order_whatever_the_report_order(self):
        ids = mt.corner_ids()
        names = [n for n in mt.DECKS if n in ("arc_d", "clkq_c20")]
        reps = [deck_stub(n, lost_ids={ids[0]})[1] for n in reversed(names)]
        with tempfile.TemporaryDirectory() as td:
            with redirect_stdout(io.StringIO()) as log:
                written = mt.write_followups(write_reps(reps, td), Path(td) / "followup")
        self.assertEqual([p.name for p in written], [f"{n}.json" for n in names])
        self.assertEqual([ln.split()[1] for ln in log.getvalue().splitlines()], [str(p) for p in written])

    def test_write_followups_refuses_a_directory_holding_other_decks_requests(self):
        ids = mt.corner_ids()
        _, rep = deck_stub("arc_d", lost_ids={ids[0]})
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "followup"
            out.mkdir()
            other = out / "arc_a_r.json"
            other.write_text("{}")
            mine = out / "arc_d.json"
            mine.write_text("old")
            with self.assertRaises(SystemExit) as cm:
                mt.write_followups(write_reps([rep], td), out)
            self.assertIn("arc_a_r.json", str(cm.exception))
            self.assertEqual(other.read_text(), "{}")  # unrelated files preserved
            self.assertEqual(mine.read_text(), "old")  # nothing written or removed
            other.unlink()
            with redirect_stdout(io.StringIO()):
                self.assertEqual([p.name for p in mt.write_followups(write_reps([rep], td), out)], ["arc_d.json"])
            self.assertEqual([p.name for p in out.glob("*.json")], ["arc_d.json"])

    def test_merge_rejects_reports_with_different_netlist_identities(self):
        ids = mt.corner_ids()
        _, campaign = deck_stub("arc_d", lost_ids={ids[0]})
        _, follow = deck_stub("arc_d", keep={ids[0]})
        campaign["environment"] = {"netlist_identity": "sha256:21a3466e"}
        follow["environment"] = {"netlist_identity": "sha256:c92fa3ef"}
        with tempfile.TemporaryDirectory() as td:
            ps = write_reps([campaign, follow], td)
            for call in (mt.merged, mt.write_followups, mt.check_klt, mt.record_markdown):
                with self.subTest(call=call.__name__), redirect_stdout(io.StringIO()):
                    kw = {"out_dir": Path(td) / "o"} if call is mt.write_followups else {}
                    with self.assertRaisesRegex(ValueError, "different netlist identities"):
                        call(ps, **kw)
            follow["environment"]["netlist_identity"] = "sha256:21a3466e"
            self.assertEqual(len(mt.merged(write_reps([campaign, follow], td))["arc_d"][2]), 2)

    def test_in_memory_reports_are_named_by_deck_and_place(self):
        """A report passed as a dictionary has no path, so its source is its
        deck and its one-based place among that deck's reports: two of one
        deck stay apart, a report read from a file keeps its exact path beside
        them, and a source never holds the report's own contents."""
        ids = mt.corner_ids()
        _, campaign = deck_stub("arc_d", lost_ids={ids[0]})
        _, follow = deck_stub("arc_d", keep={ids[0]})
        _, other = deck_stub("clkq_c20")
        decks = mt.merged([campaign, other, follow])
        self.assertEqual(decks["arc_d"][2], ["in-memory arc_d report 1", "in-memory arc_d report 2"])
        self.assertEqual(decks["clkq_c20"][2], ["in-memory clkq_c20 report 1"])
        self.assertEqual(decks["arc_d"][3][ids[0]][0], 1)  # the follow-up's index into those sources
        with tempfile.TemporaryDirectory() as td:
            (path,) = write_reps([campaign], td)
            self.assertEqual(mt.merged([path, follow])["arc_d"][2], [str(path), "in-memory arc_d report 2"])
            self.assertEqual(mt.merged([follow, path])["arc_d"][2], ["in-memory arc_d report 1", str(path)])
            text = mt.record_markdown([path, follow])
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(mt.write_followups([path, follow], Path(td) / "o"), [])
        sources = [line for line in text.splitlines() if line.startswith("| `arc_d` | `")]
        self.assertEqual(len(sources), 2)
        self.assertTrue(sources[0].startswith(f"| `arc_d` | `{path}` | {len(ids) - 1}: "), sources[0])
        self.assertEqual(sources[1], f"| `arc_d` | `in-memory arc_d report 2` | 1: `{ids[0]}` | -- |")
        self.assertEqual(out.getvalue(), f"arc_d: every corner collected in {path}, in-memory arc_d report 2\n")

    def test_identity_mismatch_names_an_in_memory_report_by_its_label(self):
        ids = mt.corner_ids()
        _, campaign = deck_stub("arc_d", lost_ids={ids[0]})
        _, follow = deck_stub("arc_d", keep={ids[0]})
        campaign["environment"] = {"netlist_identity": "sha256:21a3466e"}
        follow["environment"] = {"netlist_identity": "sha256:c92fa3ef"}
        why = (
            " are both `arc_d` reports but declare different netlist identities ({} vs {}):"
            " they measured different circuits and cannot merge"
        )
        later, earlier = why.format("sha256:c92fa3ef", "sha256:21a3466e"), why.format("sha256:21a3466e", "sha256:c92fa3ef")
        with tempfile.TemporaryDirectory() as td:
            (path,) = write_reps([campaign], td)
            for reports, message in (
                ([campaign, follow], "in-memory arc_d report 2 and in-memory arc_d report 1" + later),
                ([path, follow], f"in-memory arc_d report 2 and {path}" + later),
                ([follow, path], f"{path} and in-memory arc_d report 1" + earlier),
            ):
                with self.subTest(message=message):
                    with self.assertRaises(ValueError) as refused:
                        mt.merged(reports)
                    self.assertEqual(str(refused.exception), message)

    def test_merging_builds_each_deck_once_and_keeps_only_the_selected_rows(self):
        ids = mt.corner_ids()
        _, campaign = deck_stub("arc_d", lost_ids={ids[0]})
        _, follow = deck_stub("arc_d", keep={ids[0]})
        _, other = deck_stub("clkq_c20")
        for rep in (campaign, follow):
            rep["environment"] = {"netlist_identity": "sha256:21a3466e"}
        built, orig = [], mt.Deck.__init__

        def counting(self, name):
            built.append(name)
            orig(self, name)

        mt.Deck.__init__ = counting
        try:
            with tempfile.TemporaryDirectory() as td, patch.object(mt, "matrix_key_ids", wraps=mt.matrix_key_ids) as matrix:
                paths = write_reps([campaign, follow, other], td)
                decks = mt.merged(paths)
                matrix.assert_called_once_with()
        finally:
            mt.Deck.__init__ = orig
        self.assertEqual(built, ["arc_d", "clkq_c20"])  # one Deck per deck name, however many reports name it
        self.assertEqual(list(decks), ["arc_d", "clkq_c20"])  # first-seen order
        dk, ident, srcs, picked = decks["arc_d"]
        self.assertEqual((dk.name, ident), ("arc_d", "sha256:21a3466e"))  # the first report's identity
        self.assertEqual(srcs, [str(p) for p in paths[:2]])
        self.assertEqual({i for i, _ in picked.values()}, {0, 1})  # every report index addresses `srcs`
        self.assertEqual([cid for cid, (i, _) in picked.items() if i == 1], [ids[0]])  # the re-collected corner
        self.assertEqual(picked[ids[0]][1], follow["corners"][0])
        row_of = {klt_bench.corner_key(c): c for c in campaign["corners"]}
        self.assertEqual(picked[ids[1]][1], row_of[klt_bench.matrix_keys()[1]])
        self.assertEqual(decks["clkq_c20"][2], [str(paths[2])])

    def test_merge_releases_discarded_rows_before_the_next_decode(self):
        class TrackedDict(dict):
            pass

        cid = mt.corner_ids()[0]
        dk, rep = deck_stub("arc_d", keep={cid})
        loads = json.loads
        reports, rows = [], []

        def decode(text):
            if len(rows) == 2:
                # The first report supplied the measurement. The second added nothing.
                gc.collect()
                self.assertIsNotNone(rows[0]())
                self.assertIsNone(rows[1]())
                self.assertTrue(all(report() is None for report in reports))
            report = loads(text, object_hook=TrackedDict)
            reports.append(weakref.ref(report))
            rows.append(weakref.ref(report["corners"][0]))
            return report

        with tempfile.TemporaryDirectory() as td, patch.object(mt.json, "loads", decode):
            paths = write_reps([rep] * 3, td)
            _, _, _, picked = mt.merged(paths)[dk.name]
        self.assertEqual(len(rows), 3)
        self.assertIs(picked[cid][1], rows[0]())

    def test_followup_keeps_no_report_row_past_its_own_decode(self):
        """A follow-up needs only which corners are missing, so not even a
        measured row (which `record` keeps to grade) outlives its report."""

        class TrackedDict(dict):
            pass

        ids = mt.corner_ids()
        _, campaign = deck_stub("arc_d", lost_ids={ids[0], ids[1]})
        _, follow = deck_stub("arc_d", keep={ids[0]})
        loads = json.loads
        decoded = []

        def decode(text):
            gc.collect()
            self.assertEqual([ref() for ref in decoded], [None] * len(decoded))
            report = loads(text, object_hook=TrackedDict)
            decoded.extend(weakref.ref(d) for d in [report, *report["corners"]])
            return report

        with tempfile.TemporaryDirectory() as td, patch.object(mt.json, "loads", decode), redirect_stdout(io.StringIO()):
            (request,) = mt.write_followups(write_reps([campaign, follow, campaign], td), Path(td) / "o")
            units = loads(request.read_text())["corners"]["units"]
        gc.collect()
        self.assertEqual(len(decoded), 3 + 27 + 1 + 27)  # three reports and every row of each
        self.assertEqual([ref() for ref in decoded], [None] * len(decoded))
        self.assertEqual(units, klt_bench.corner_units(klt_bench.matrix_keys()[1:2])["units"])  # only ids[1] is still open

    def test_followup_reads_every_report_once_nothing_is_missing(self):
        """The first report settles every corner. The later one is still
        listed as a source and still has to be the same circuit."""
        _, complete = deck_stub("arc_d")
        _, later = deck_stub("arc_d", keep={mt.corner_ids()[0]})
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "o"
            with redirect_stdout(io.StringIO()) as log:
                self.assertEqual(mt.write_followups([complete, later], out), [])
            self.assertEqual(log.getvalue(), "arc_d: every corner collected in in-memory arc_d report 1, in-memory arc_d report 2\n")
            later["environment"] = {"netlist_identity": "sha256:c92fa3ef"}
            with self.assertRaisesRegex(ValueError, "different netlist identities"):
                mt.write_followups([complete, later], out)

    def test_committed_followup_requests_are_the_campaigns_open_pairs(self):
        base = REPO / "sim/macro-timing/corners/20261207-002231-6b85c777"
        committed = {p.stem: json.loads(p.read_text()) for p in (mt.FOLLOWUP_DIR).glob("*.json")}
        paths = sorted(base.glob("*/report.json"))
        # the first campaign never ran clkq_c100; the transition decks (#838)
        # and arc_d_zero (#840) are later collections of their own
        later = {"clkq_c100", "arc_d_zero", "clkq_slew_c20", "clkq_slew_c100"}
        self.assertEqual({p.parent.name for p in paths}, set(mt.DECKS) - later)
        decks = mt.merged(paths, missing_only=True)
        self.assertEqual(set(committed), {name for name, (_, _, _, missing) in decks.items() if missing})
        for name, (dk, _, _, missing) in decks.items():
            # no request at all for a deck with nothing missing
            self.assertEqual(mt.followup_request(dk, missing, mt.FOLLOWUP_DIR), committed.get(name), name)

    def test_check_klt_merges_a_campaign_and_its_followup(self):
        ids = mt.corner_ids()
        dk, campaign = deck_stub("arc_a_r", lost_ids={ids[0]})
        _, follow = deck_stub("arc_a_r", keep={ids[0]})
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as td, redirect_stdout(out):
            self.assertEqual(mt.check_klt(write_reps([campaign, follow], td)), 0)
            self.assertEqual(mt.check_klt(write_reps([campaign], td)), 2)
        self.assertIn(f"RESULT: arc_a_r = PASS over {len(ids)} corners from 2 reports", out.getvalue())
        self.assertIn(f"RESULT: {ids[0]} arc_a_r OPEN (not collected (lost_shard))", out.getvalue())
        self.assertIn(f"RESULT: arc_a_r = OPEN over {len(ids)} corners from 1 report", out.getvalue())

    def test_record_reads_each_corner_from_the_first_report_with_values(self):
        ids = mt.corner_ids()
        _, campaign = deck_stub("arc_cen_w", lost_ids={ids[0], ids[1]})
        _, follow = deck_stub("arc_cen_w", keep={ids[0]})
        with tempfile.TemporaryDirectory() as td:
            ps = write_reps([campaign, follow], td)

            def corner_rows(order):
                text = mt.record_markdown(order)
                rows = [
                    l
                    for l in text.splitlines()
                    if (l.startswith(f"| `{ids[0]}` |") or l.startswith(f"| `{ids[1]}` |")) and ("complete" in l or "not collected" in l)
                ]
                return rows, text

            fwd, text = corner_rows(ps)
            rev, _ = corner_rows(ps[::-1])
        self.assertEqual(fwd, rev)
        self.assertEqual(len(fwd), 2)
        self.assertTrue(fwd[0].startswith(f"| `{ids[0]}` | complete |"), fwd[0])
        self.assertTrue(fwd[1].startswith(f"| `{ids[1]}` | not collected (lost_shard) |"), fwd[1])
        self.assertIn(f"| `arc_cen_w` | `{ps[0]}` | 25: ", text)
        self.assertIn(f"| `arc_cen_w` | `{ps[1]}` | 1: `{ids[0]}` | -- |", text)
        self.assertIn(f"| `arc_cen_w` | -- | 0 | 1 not collected (lost_shard): `{ids[1]}` |", text)
        # the re-collected corner is one row, never one per report
        self.assertEqual(sum(l.startswith(f"| `{ids[0]}` | complete |") for l in text.splitlines()), 1)

    def test_merge_keeps_a_measured_zero_even_on_a_failed_row(self):
        cid = mt.corner_ids()[0]
        _, campaign = deck_stub("arc_wen", keep={cid})
        _, follow = deck_stub("arc_wen", keep={cid})
        row = campaign["corners"][0]
        row.update(status="fail", measurements=[{"name": "q0_op4", "value": None}, {"name": "q1_op4", "value": 0}])
        source, picked = mt.merged([campaign, follow])["arc_wen"][3][cid]
        self.assertEqual(source, 0)
        self.assertIs(picked, row)
        # ...and is never retried: the failed row alone takes its corner off the follow-up
        missing = mt.merged([campaign], missing_only=True)["arc_wen"][3]
        self.assertEqual(list(missing.values()), mt.corner_ids()[1:])

    def test_a_still_uncollected_corner_keeps_the_latest_attempts_diagnostic(self):
        ids = mt.corner_ids()
        _, campaign = deck_stub("arc_wen", lost_ids={ids[0]}, code="lost_shard")
        _, follow = deck_stub("arc_wen", lost_ids={ids[0]}, code="batch_no_capacity", keep={ids[0]})
        follow["corners"][0]["measurements"] = [{"name": "q0_op4", "value": None}]
        original = copy.deepcopy(follow)
        picked = mt.merged([campaign, follow])["arc_wen"][3]
        self.assertEqual(picked[ids[0]], (1, {"diagnostics": [{"code": "batch_no_capacity"}]}))
        self.assertEqual(follow, original)
        with tempfile.TemporaryDirectory() as td:
            text = mt.record_markdown(write_reps([campaign, follow], td))
        self.assertIn(f"| `{ids[0]}` | not collected (batch_no_capacity) |", text)
        self.assertIn(f"| `arc_wen` | -- | 0 | 1 not collected (batch_no_capacity): `{ids[0]}` |", text)

if __name__ == "__main__":
    unittest.main(verbosity=2)
