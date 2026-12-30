#!/usr/bin/env python3
"""Offline contract tests for sim/write-pulse/writemargin.py (#1006).

Values here are synthetic; none is a measurement. Pinned: gen-klt regenerates
the committed decks, requests and row copy byte for byte; the observers only
read DUT nodes; and the PASS / FAIL / OPEN rules of one write case.

Run: python3 sim/lib/test_write_margin_delivered.py   (or via `npm run test`)
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "write-pulse"))

import writemargin as wm  # noqa: E402

VDD = 3.0


def values(passing: int, vmin: float = 0.0, d: int = 0, *, key=None, start=21.0) -> dict:
    """A case whose first `passing` floors write and the rest do not."""
    key = key or f"1d{d}"
    preset = 1.0 if d == 0 else -1.0
    v = {"vdd_v": VDD, f"vmin{key}": vmin, f"farpk{key}": VDD,
         f"farrise{key}": (start + 1) / 1e9, f"farfall{key}": (start + 4) / 1e9}
    for j in range(len(wm.FLOORS)):
        v[f"pre{key}f{j}"] = preset
        v[f"end{key}f{j}"] = -preset if j < passing else preset
    return v


def grade(v: dict, d: int = 0) -> dict:
    return wm.grade_case(v, f"1d{d}", d, 21.0, 33.0)


class Generated(unittest.TestCase):
    def test_masked_write_samples_held_and_switching_dut_bits(self):
        masked = [c for c in wm.cases() if c.op == 5]
        self.assertEqual([(c.bit, c.previous, c.data) for c in masked], [(16, 1, 1), (17, 0, 1)])
        for c in masked:
            self.assertEqual(wm.OPS[5][5] >> c.bit & 1, 0)
            self.assertEqual(wm.OPS[1][4] >> c.bit & 1, c.previous)
            self.assertEqual(wm.OPS[5][4] >> c.bit & 1, c.data)

    def test_committed_inputs_are_current(self):
        with tempfile.TemporaryDirectory() as d:
            tb, req = Path(d) / "testbench", Path(d) / "requests"
            tb.mkdir()
            req.mkdir()
            for path in wm.gen_all(tb, req):
                committed = (wm.TB_DIR if path.parent == tb else wm.REQ_DIR) / path.name
                self.assertEqual(path.read_bytes(), committed.read_bytes(), path.name)

    def test_floor_trials_are_electrically_independent(self):
        """Trials may share only nodes an ideal source holds, or a supply."""
        lines = [t for t in (x.split() for x in wm.fixture(6.0, 4.0)) if t and t[0][0] in "BXR"]
        held = {t[1] for t in lines if t[0][0] == "B"} | {"0", "VDD"}
        owner: dict[str, str] = {}
        trials = set()
        for t in lines:
            m = re.fullmatch(r"(?:Rl|Rh|Xc)(\d+d[01](?:from[01])?f\d+)", t[0])
            if not m:
                continue
            trials.add(m[1])
            for node in (t[1:3] if t[0][0] == "R" else t[1:-1]):
                if node not in held:
                    self.assertEqual(owner.setdefault(node, m[1]), m[1], node)
        self.assertEqual(len(trials), len(list(wm.cases())) * len(wm.FLOORS))

    def test_row_carries_only_its_own_far_cell(self):
        lines = wm.fixture(6.0, 4.0)
        for row in wm.wp.ROWS:
            on_far = [x.split()[0] for x in lines if f"mfar{row}" in x.split()]
            self.assertEqual(on_far, [f"Xma{row}"])

    def test_split_cell_differs_only_in_the_blb_gate(self):
        cell = "\n".join(wm.split_cell())
        self.assertIn("XMAL BL WL Q ", cell)
        self.assertIn("XMAR BLB WLB QB ", cell)

    def test_floor_and_preset_keep_physical_bit_line_and_gate_pairing(self):
        components = {}
        for line in wm.fixture(6.0, 4.0):
            fields = line.split(maxsplit=1)
            if fields and fields[0][0] in "BRX":
                components[fields[0]] = fields[1]
        for case in wm.cases():
            key, row, d = case.key, case.row, case.data
            index = 4 * case.bit + case.col
            bl = f"xdut.bl{index}"
            blb = f"xdut.blb{index}"
            low, high = (bl, blb) if d == 0 else (blb, bl)
            self.assertIn(f"v(xma{row}.wl0__t120)*", components[f"Bwl{key}"])
            self.assertIn(f"v(mfar{row})*", components[f"Bwlb{key}"])
            self.assertIn(f"(1-v(pb))*v({high})", components[f"Bh{key}"])
            for j in range(len(wm.FLOORS)):
                trial = f"{key}f{j}"
                with self.subTest(trial=trial):
                    low_source, low_terminal, _ = components[f"Rl{trial}"].split()
                    high_source, high_terminal, _ = components[f"Rh{trial}"].split()
                    self.assertIn(
                        f"v(VDD)*v(pb) + (1-v(pb))*max(v({low}),",
                        components[f"Bl{trial}"],
                    )
                    self.assertEqual(components[f"Bl{trial}"].split()[0], low_source)
                    self.assertEqual(components[f"Bh{key}"].split()[0], high_source)
                    bl_terminal, blb_terminal = (
                        (low_terminal, high_terminal) if d == 0 else (high_terminal, low_terminal)
                    )
                    self.assertEqual(
                        components[f"Xc{trial}"].split(),
                        [bl_terminal, blb_terminal, f"wlc{key}", f"wlcb{key}", "VDD", "0", wm.SPLIT],
                    )
                    self.assertIn(f"v(xc{trial}.q) - v(xc{trial}.qb)", components[f"Bs{trial}"])

    def test_observers_drive_no_dut_node(self):
        for line in wm.fixture(6.0, 4.0):
            tokens = line.split()
            if not tokens or tokens[0].startswith(("*", ".")):
                continue
            # E and B sources may only read `xdut.` nodes; no element connects to one
            terminals = tokens[1:3] if tokens[0][0] in "EBVR" else tokens[1:-1]
            self.assertFalse([t for t in terminals if t.startswith("xdut.")], line)


class CaseRules(unittest.TestCase):
    def test_pass_headroom_is_last_floor_minus_low_line(self):
        for d in (0, 1):
            with self.subTest(data=d):
                got = grade(values(5, vmin=0.01, d=d), d)
                self.assertEqual(got["status"], wm.PASS)
                self.assertAlmostEqual(got["headroom"], wm.FLOORS[4] * VDD - 0.01)

    def test_actual_waveform_not_writing_is_fail(self):
        for d in (0, 1):
            for vmin in (0, 1.6):
                with self.subTest(data=d, vmin=vmin):
                    self.assertEqual(grade(values(0, vmin=vmin, d=d), d)["status"], wm.FAIL)

    def test_only_the_actual_waveform_writing_is_open(self):
        self.assertEqual(grade(values(1, vmin=0.001))["status"], wm.OPEN)

    def test_non_monotonic_ladder_is_open(self):
        v = values(3)
        v["end1d0f6"] = -1.0
        self.assertEqual(grade(v)["status"], wm.OPEN)

    def test_unsettled_or_unpreset_cell_is_open(self):
        for name, value in (("end1d0f2", 0.1), ("pre1d0f2", -1.0), ("end1d0f2", None)):
            with self.subTest(name=name, value=value):
                self.assertEqual(grade(values(5) | {name: value})["status"], wm.OPEN)

    def test_write_one_preset_must_be_zero(self):
        self.assertEqual(grade(values(5, d=1) | {"pre1d1f0": 1.0}, 1)["status"], wm.OPEN)

    def test_pulse_outside_the_cycle_or_line_never_low_is_open(self):
        self.assertEqual(grade(values(5) | {"farfall1d0": 34e-9})["status"], wm.OPEN)
        self.assertEqual(grade(values(5, vmin=2.0))["status"], wm.OPEN)

    def test_uncollected_rows_are_open(self):
        result = wm.fold([])
        self.assertEqual(len(result), 54)
        self.assertEqual(wm.counts(result), {wm.PASS: 0, wm.FAIL: 0, wm.OPEN: 54})


class ReportRules(unittest.TestCase):
    def test_each_masked_write_slice_can_limit_or_fail_the_row(self):
        start = {i: s for i, _, s, _ in wm.wp.write_windows(8, 4)}
        samples = {}
        for i, op in enumerate(wm.OPS):
            if op[6] is not None:
                for bit in range(32):
                    samples[f"q{bit}_op{i}"] = VDD * (op[6] >> bit & 1)
        for case in wm.cases():
            samples.update(values(6, d=case.data, key=case.key, start=start[case.op]))
        for key in ("5d1from0", "5d1from1"):
            for passing, expected in ((3, wm.PASS), (0, wm.FAIL)):
                with self.subTest(case=key, passing=passing):
                    data = samples | values(passing, d=1, key=key, start=start[5])
                    row = wm.grade({"status": "pass", "supply_v": {"vvdd": VDD},
                                    "measurements": [{"name": k, "value": v} for k, v in data.items()]}, 8, 4)
                    self.assertEqual(row["status"], expected)
                    self.assertEqual(row["cases"][key]["status"], expected)
                    if expected == wm.PASS:
                        line = wm.table({("test", "liberty"): row | {"pair": (8, 4)}})[-1]
                        self.assertIn(f"| {wm.FLOORS[passing - 1] * VDD:.3f} | op {key} |", line)

    def test_fold_binds_each_corner_to_the_requested_model_sections(self):
        deck = wm.deck_name("h10_l06")
        sha = wm.MODEL_SHA256["f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"]
        closure = [{"path": name, "sha256": sha256((wm.TB_DIR / name).read_bytes()).hexdigest()}
                   for name in (deck, wm.wp.DUT_COPY, wm.ROW_DUT)]
        env = {"netlist_sha256": closure[0]["sha256"], "netlist_closure": closure, "models_lib_sha256": sha}
        good = {"corner_id": "ss/2.970V/125C", "process": "ss", "supply_v": {"vvdd": 2.97},
                "temperature_c": 125, "status": "error",
                "process_sections": ["ss"], "process_section_lib_sha256": [sha]}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "report.json"

            def fold(corner):
                path.write_text(json.dumps({"netlist": {"path": deck}, "environment": env, "corners": [corner]}))
                return wm.fold([path])

            self.assertEqual(fold(good)["ss/2.970V/125C", "liberty"]["why"], "klt status error")
            for field, value in (("process_sections", ["ff"]), ("process_sections", None),
                                 ("process_section_lib_sha256", ["0" * 64]),
                                 ("process_section_lib_sha256", None)):
                bad = {k: v for k, v in (good | {field: value}).items() if v is not None}
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                    fold(bad)

    def test_published_headroom_is_rounded_down(self):
        case = {"headroom": 1.633772044, "floor": 0.55, "vmin": 0.0, "width": 1.0, "peak": 3.0}
        row = {"pair": (10, 6), "status": wm.PASS, "why": "", "cases": {"1d0": case}}
        self.assertIn("| 1.633 |", wm.table({("test", "liberty"): row})[-1])

    def test_fold_requires_pinned_model_and_extracted_row(self):
        deck = wm.deck_name("h08_l04")
        closure = [{"path": name, "sha256": sha256((wm.TB_DIR / name).read_bytes()).hexdigest()}
                   for name in (deck, wm.wp.DUT_COPY, wm.ROW_DUT)]
        env = {"netlist_sha256": closure[0]["sha256"], "netlist_closure": closure}
        model = {"models_lib_sha256": "f6f4a96e18fc5ad11270ad3451aaecc7ac37fc81eb61e15b0d7d94c7bc594a24"}
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "report.json"

            def fold(environment):
                report = {"netlist": {"path": deck}, "environment": environment, "corners": []}
                path.write_text(json.dumps(report))
                return wm.fold([path])

            self.assertEqual(wm.counts(fold(env | model))[wm.OPEN], 54)
            for field in ({}, {"models_lib_sha256": "0" * 64}):
                with self.subTest(model=field), self.assertRaisesRegex(ValueError, "environment.models_lib_sha256"):
                    fold(env | field)
            with self.assertRaisesRegex(ValueError, wm.ROW_DUT):
                fold(env | model | {"netlist_closure": closure[:-1]})


if __name__ == "__main__":
    unittest.main()
