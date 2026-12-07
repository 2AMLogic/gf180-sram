#!/usr/bin/env python3
"""Offline contract tests for sim/macro-timing/timing.py (#559).

No ngspice, no PDK, no fleet. The reports built here are hand-made STUBS in
the real klt-sim-report shape: they exercise the generator's stimulus
contract (where an input transition lands, what each trial samples) and the
grader's contract (50 %-of-VDD crossing delays, PASS/FAIL/OPEN verdicts, the
setup/hold bracket and its sentinels), not physical evidence, and nothing
here may be quoted as a measurement.

Run: python3 sim/lib/test_macro_timing.py   (or via `npm run test`)
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "macro-smoke"))
sys.path.insert(0, str(LIB.parent / "macro-timing"))

import timing as mt  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO = find_repo_root(Path(__file__))
SMOKE_BODY = REPO / "sim/macro-smoke/testbench/tb_macro_write_read.klt.spice"


def array_block(text: str) -> list[str]:
    lines = text.splitlines()
    a = next(i for i, l in enumerate(lines) if l.startswith(".subckt sram_64x128_array"))
    b = next(i for i, l in enumerate(lines[a:], a) if l == ".ends")
    return lines[a : b + 1]


def stub_corner(cid, vdd, values, crossings=None):
    meas = [{"name": n, "value": v, "status": "pass"} for n, v in values.items()]
    for n, xs in (crossings or {}).items():
        meas.append({"name": n, "value": len(xs), "status": "pass",
                     "crossings": {"times": [t for t, _ in xs], "edges": [e for _, e in xs], "truncated": False}})
    return {"corner_id": cid, "status": "pass", "supply_v": {"vvdd": vdd}, "measurements": meas}


def stub_report(deck, corners):
    """The stub corner at every ratified corner, in a report's own corner
    shape (`process` / `temperature_c` / `supply_v` axes, klt's label): the
    grader enumerates the whole matrix, and a stub with one corner would read
    as 26 uncollected."""
    import corner_matrix as cm

    out = []
    for proc, temp, vdd in cm.corners():
        for c in corners:
            d = dict(c, corner_id=f"{proc}/{float(vdd):.3f}V/{temp}C", process=proc, temperature_c=int(temp), supply_v={"vvdd": float(vdd)})
            out.append(d)
    return {"netlist": {"path": f"sim/macro-timing/testbench/tb_macro_timing_{deck.name}.klt.spice"}, "corners": out}


def full_words(dk, k_by_label, vdd, word):
    """Every sampled cycle of `dk` returns `word` (the all-ones/all-zeros rail)."""
    return {f"q{b}_op{k}": vdd if word >> b & 1 else 0.0 for k, o in enumerate(dk.ops) if o[6] is not None for b in range(32)}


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
        committed = {p.name: p.read_bytes() for p in (mt.TB_DIR).glob("*")}
        committed.update({p.name: p.read_bytes() for p in mt.REQ_DIR.glob("*")})
        self.assertEqual(first, committed, "run: python3 sim/macro-timing/timing.py gen-klt")

    def test_dut_copy_and_reduced_array_are_the_macro_smoke_bench(self):
        src = REPO / "sim/macro-smoke/testbench/sram_256x32.noarray.spice"
        self.assertEqual((mt.TB_DIR / "sram_256x32.noarray.spice").read_bytes(), src.read_bytes())
        body = mt.gen_klt(mt.deck_clkq(20))
        self.assertIn(".include './sram_256x32.noarray.spice'", body)
        self.assertEqual(array_block(body), array_block(SMOKE_BODY.read_text()))

    def test_requests_sweep_the_ratified_matrix(self):
        import corner_matrix as cm

        for name in mt.DECKS:
            req = mt.klt_request(mt.DECKS[name]())
            self.assertEqual([p["name"] for p in req["corners"]["process"]], list(cm.PROCESSES))
            self.assertEqual(req["corners"]["temperature_c"], [int(t) for t in cm.TEMPS])
            self.assertEqual(req["corners"]["supply_v"]["vvdd"], [float(v) for v in cm.VDDS])
            self.assertTrue(req["analysis"]["args"].startswith("0.02n "))
            self.assertEqual(req["options"]["timeout_s"], 1500)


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

    def test_every_late_transition_is_a_change(self):
        for name, fn in mt.DECKS.items():
            dk = fn()
            for k, lates in dk.late.items():
                before = mt.signals(_DeckUpTo(dk, k, ignore_cycle=k))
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


class _DeckUpTo(mt.Deck):
    """`dk` with its nominal transitions up to cycle `k` and no late entry in `k`."""

    def __init__(self, dk, k, ignore_cycle):
        super().__init__(dk.name)
        self.ops, self.late = dk.ops[: k + 1], {c: v for c, v in dk.late.items() if c < k}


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
        self.assertEqual(f["kind"], "ceiling")
        self.assertIn("non-monotonic", f["note"])


class PulseReuseTest(unittest.TestCase):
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


class GradeTest(unittest.TestCase):
    def clkq_corner(self, delay_rise=4.0, delay_fall=4.5, drop=(), flip=()):
        dk = mt.deck_clkq(20)
        vdd = 3.3
        clk = [((mt.edge(k) + mt.TRISE / 2) * 1e-9, "rise") for k in range(len(dk.ops))]
        values = {}
        x = {}
        for k, o in enumerate(dk.ops):
            if o[6] is None:
                continue
            up = o[6] == mt.DATA_T
            for b in range(32):
                values[f"q{b}_op{k}"] = vdd if up else 0.0
                if k >= mt.TIMED_FIRST:
                    t = clk[k][0] + (delay_rise if up else delay_fall) * 1e-9
                    if (k, b) not in drop:
                        x.setdefault(f"q{b}_x", []).append((t, ("fall" if (k, b) in flip else "rise") if up else "fall"))
        return dk, stub_report(dk, [stub_corner("tt_25c_3.30v", vdd, values, dict(clk_x=clk, **x))])

    def test_clkq_delays_and_status(self):
        dk, rep = self.clkq_corner()
        g = mt.grade_clkq(rep["corners"][0], dk)
        self.assertEqual(g["status"], "PASS")
        self.assertEqual(g["arcs"], g["arcs_expected"])
        self.assertAlmostEqual(min(g["rise"]), 4.0, places=6)
        self.assertAlmostEqual(max(g["rise"]), 4.0, places=6)
        self.assertAlmostEqual(min(g["fall"]), 4.5, places=6)
        self.assertAlmostEqual(max(g["fall"]), 4.5, places=6)
        self.assertEqual(mt.check_klt(rep), 0)

    def test_clkq_missing_or_wrong_way_crossing_is_an_unmeasured_arc(self):
        dk, rep = self.clkq_corner(drop={(4, 0)})
        g = mt.grade_clkq(rep["corners"][0], dk)
        self.assertEqual(g["status"], "FAIL")
        self.assertEqual(g["arcs"], g["arcs_expected"] - 1)
        dk, rep = self.clkq_corner(flip={(6, 3)})
        self.assertEqual(mt.grade_clkq(rep["corners"][0], dk)["arcs"], g["arcs_expected"] - 1)

    def test_clkq_bad_word_fails_even_with_crossings(self):
        dk, rep = self.clkq_corner()
        c = rep["corners"][0]
        for m in c["measurements"]:
            if m["name"] == "q7_op6":
                m["value"] = 1.6  # inside the middle 20 % band: undefined
        self.assertEqual(mt.grade_clkq(c, dk)["status"], "FAIL")
        self.assertEqual(mt.check_klt(rep), 1)

    def arc_corner(self, name, word_fn, missing=()):
        dk = mt.DECKS[name]()
        vdd = 3.3
        values = {}
        for k, o in enumerate(dk.ops):
            if o[6] is None:
                continue
            for b in range(32):
                values[f"q{b}_op{k}"] = None if (k, b) in missing else vdd if word_fn(k, b) else 0.0
        return dk, stub_report(dk, [stub_corner("ss_125c_2.97v", vdd, values)])

    def test_single_pin_trial_verdicts(self):
        dk0 = mt.deck_arc_a("r")
        trials = {(t["kind"], t["off"]): t["result"] for t in dk0.trials}

        def words(k, b):
            hit = next(((kind, off) for (kind, off), r in trials.items() if r == k), None)
            if hit is None:
                return dk0.ops[k][6] >> b & 1  # every other sampled cycle returns its own word
            kind, off = hit
            captured = off <= 0.0 if kind == "setup" else off >= 0.25  # the modeled flop
            return (mt.DATA_T if captured else mt.DATA_P) >> b & 1

        dk, rep = self.arc_corner("arc_a_r", words)
        maps = mt.grade_arc(rep["corners"][0], dk)["maps"]
        self.assertEqual(maps[("A", "read", "setup")], {0.0: "PASS", 0.75: "FAIL"})
        self.assertEqual(mt.bracket_text(mt.fold(maps[("A", "read", "setup")], "setup"), "setup"), "-0.75 < T_su <= 0.00 ns")
        self.assertEqual(maps[("A", "read", "hold")], {0.0: "FAIL", 0.75: "PASS"})
        self.assertEqual(mt.bracket_text(mt.fold(maps[("A", "read", "hold")], "hold"), "hold"), "0.00 < T_h <= +0.75 ns")

    def test_precondition_miss_makes_the_trial_open(self):
        dk0 = mt.deck_arc_cen("r")
        idle = [t["pre"][0] for t in dk0.trials if t["kind"] == "setup" and t["mode"] == "read"]
        dk, rep = self.arc_corner("arc_cen_r", lambda k, b: (mt.DATA_T >> b & 1) if k in idle else dk0.ops[k][6] >> b & 1)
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

        dk, rep = self.arc_corner("arc_d", words)
        maps = mt.grade_arc(rep["corners"][0], dk)["maps"]
        cells = maps[("D", "write", "hold")]
        self.assertEqual(cells[0.1], "FAIL")
        self.assertEqual(cells[0.2], "PASS")
        self.assertEqual(mt.bracket_text(mt.fold(cells, "hold"), "hold"), "+0.10 < T_h <= +0.20 ns")
        self.assertEqual(cells[-1.6], "FAIL")
        self.assertEqual(maps[("D", "write", "setup")][-1.6], "PASS")

    def test_unmeasured_bit_is_open_never_fail(self):
        dk0 = mt.deck_arc_wen()
        setup = next(t for t in dk0.trials if t["kind"] == "setup")
        dk, rep = self.arc_corner("arc_wen", lambda k, b: dk0.ops[k][6] >> b & 1, missing={(setup["result"], 5)})
        cells = mt.grade_arc(rep["corners"][0], dk)["maps"][("WEN", "write", "setup")]
        self.assertEqual(cells[round(-1.6 + 0.5, 2)], "OPEN")
        self.assertEqual(mt.fold(cells, "setup")["kind"], "OPEN")
        self.assertEqual(mt.check_klt(rep), 2)

    def test_record_tables_name_every_corner_and_sweep(self):
        dk, rep = self.clkq_corner()
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "r.json"
            p.write_text(json.dumps(rep))
            text = mt.record_markdown([p])
        self.assertIn("CLK-to-Q rise (ns)", text)
        self.assertIn("`tt_25c_3.30v`", text)
        self.assertIn("4.000..4.000 / 4.000..4.000", text)
        self.assertIn("| 160/160 | 0 |", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
