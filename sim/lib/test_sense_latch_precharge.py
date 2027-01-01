#!/usr/bin/env python3
"""Offline tests for sim/sense-latch-precharge/polarity.py (issue #854).

No PDK, no ngspice: the circuit side is checked as text, the grader against
synthetic `klt sim`-shaped reports. What is pinned:

* the simulation-only "inverted" DUT differs from the committed array-stripped
  macro netlist in exactly the 32 `XXio` instance lines, each only by the
  latch gate pin moving from `wl_en_n` to `wl_en`, so the paired experiment
  isolates that one connection and nothing else;
* both bodies are `smoke.gen_klt()`'s circuit and stimulus verbatim (only the
  banner and the DUT include differ), and every generated file regenerates
  byte-identically from the committed one;
* each request names one corner, the nominal `tt`/3.30 V/25 C point of the
  ratified matrix, and pins the repo's ngspice environment through
  `options.ngspice_init` with `deck_adapter.SPICEINIT_TEXT`'s own `set` lines;
* the grader's sign convention (`bl - blb` at the latch, energy
  `E = -INTEG(i(vvdd)) x VDD`), its fail-closed contract (a missing
  measurement, an absent, duplicated or off-nominal corner, or a crossing
  outside its own cycle is OPEN, never dropped; a wrong word, a non-physical
  charge or a leg whose gate polarity is not the one its name claims is
  FAIL), and the inverted-minus-baseline deltas the record quotes.

Run: python3 sim/lib/test_sense_latch_precharge.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB.parent / "macro-smoke"))
sys.path.insert(0, str(LIB.parent / "access-power"))

import deck_adapter  # noqa: E402
import klt_bench  # noqa: E402
import smoke  # noqa: E402

BENCH = LIB.parent / "sense-latch-precharge"
sys.path.insert(0, str(BENCH))
import polarity as pol  # noqa: E402

REPO_ROOT = LIB.parents[1]
LABEL = "tt/3.300V/25C"
VDD = 3.3
Q_WRITE = -8.54123e-11  # C, raw INTEG i(vvdd): negative while VVDD supplies
Q_READ = -8.25659e-11


def read(rel):
    return (REPO_ROOT / rel).read_text()


def generated():
    return {rel: (REPO_ROOT / rel).read_text() for rel in pol.OUTPUTS}


class TestInvertedDut(unittest.TestCase):
    def setUp(self):
        self.committed = read(pol.RECORDED_DUT).splitlines()
        header = pol.INVERTED_HEADER
        self.inverted = pol.inverted_dut()
        self.assertTrue(self.inverted.startswith(header))
        self.body = self.inverted[len(header):].splitlines()

    def test_only_the_32_io_slice_instance_lines_change(self):
        self.assertEqual(len(self.body), len(self.committed))
        changed = [(a, b) for a, b in zip(self.committed, self.body, strict=True) if a != b]
        self.assertEqual(len(changed), 32)
        for before, after in changed:
            self.assertTrue(before.startswith("XXio"), before)
            self.assertTrue(after.startswith("XXio"), after)
            bt, at = before.split(), after.split()
            self.assertEqual(bt.count("wl_en_n"), 1)
            self.assertEqual(at.count("wl_en_n"), 0)
            self.assertEqual(at.count("wl_en"), bt.count("wl_en") + 1)
            i = bt.index("wl_en_n")
            self.assertEqual(at[i], "wl_en")
            self.assertEqual(bt[:i], at[:i])
            self.assertEqual(bt[i + 1:], at[i + 1:])
        # one instance per bit, in order
        self.assertEqual([int(a.split()[0][4:]) for a, _ in changed], list(range(32)))

    def test_committed_shape_the_substitution_relies_on(self):
        io_lines = [ln for ln in self.committed if ln.startswith("XXio")]
        self.assertEqual(len(io_lines), 32)
        for ln in io_lines:
            self.assertEqual(ln.split().count("wl_en_n"), 1, ln)

    def test_controller_and_cells_are_untouched(self):
        # The controller still makes wl_en_n; the io_slice still names the
        # port; the latch cell is byte-identical. Only the top-level tie moved.
        self.assertIn("XXwe2 wl_en wl_en_n VDD VSS inv_x8", self.body)
        self.assertIn("+ wl_en_n wpn q_out bl0 bl1 bl2 bl3 blb0 blb1 blb2 blb3 VDD VSS",
                      self.body)
        self.assertIn("XXsa s_en wl_en_n mbl mblb VDD VSS sa_latch", self.body)
        for sub in ("sa_latch", "io_slice", "sram_ctrl"):
            a = smoke_block(self.committed, sub)
            b = smoke_block(self.body, sub)
            self.assertEqual(a, b, sub)
        # wl_en_n has no top-level consumer left; wl_en gained the 32 latches.
        self.assertEqual(sum("wl_en_n" in ln.split() for ln in self.body
                             if ln.startswith("XXio")), 0)
        self.assertEqual(sum("wl_en" in ln.split() for ln in self.body
                             if ln.startswith("XXio")), 32)

    def test_loud_on_an_unexpected_committed_shape(self):
        src = read(pol.RECORDED_DUT)
        # an io_slice instance without its latch-gate token
        broken = src.replace(" s_en wl_en_n wpn\n", " s_en wpn\n", 1)
        self.assertNotEqual(broken, src)
        with self.assertRaises(SystemExit):
            pol.inverted_dut(text=broken)
        # one instance too few
        with self.assertRaises(SystemExit):
            pol.inverted_dut(text=src.replace("XXio5 ", "ZZio5 ", 1))


def smoke_block(lines, name):
    """The `.subckt <name> ... .ends` block of a flattened netlist, as text."""
    out, inside = [], False
    for ln in lines:
        if ln.startswith(f".subckt {name} "):
            inside = True
        if inside:
            out.append(ln)
        if inside and ln.startswith(".ends"):
            return "\n".join(out)
    raise AssertionError(f"no .subckt {name}")


class TestBodies(unittest.TestCase):
    def test_bodies_are_smokes_circuit_verbatim(self):
        ref = smoke.gen_klt().splitlines()
        for leg in pol.LEGS:
            body = pol.body(leg).splitlines()
            n_banner = len(pol.banner(leg))
            self.assertEqual(body[:n_banner], pol.banner(leg))
            self.assertEqual(body[n_banner + 1:], ref[len(smoke.BANNER) + 1:], leg)

    def test_include_targets(self):
        inc = lambda leg: pol.body(leg).splitlines()[len(pol.banner(leg))]
        self.assertEqual(inc("baseline"), smoke.gen_klt().splitlines()[len(smoke.BANNER)]
                         .replace("'./sram_256x32.noarray.spice'",
                                  "'../../macro-smoke/netlist-snapshots/20261221-234509-c85f461-dut.spice'"))
        self.assertEqual(inc("inverted"),
                         ".include './sram_256x32.noarray.eqn_wl_en.spice'")
        for leg in pol.LEGS:
            target = inc(leg).split("'")[1]
            self.assertTrue((BENCH / "testbench" / target).resolve().is_file(), leg)

    def test_no_absolute_or_worktree_path_in_authored_text(self):
        # What this bench writes itself carries no host path (issue #109). The
        # inverted DUT copies the committed netlist byte for byte, xschem's own
        # `sch_path` comment lines included, so it may carry exactly those.
        def host_lines(text):
            return {ln for ln in text.splitlines() if "/home/" in ln or "/Users/" in ln}

        files = generated()
        dut = files[pol.OUTPUTS[0]]
        self.assertEqual(host_lines(dut), host_lines(read(pol.RECORDED_DUT)))
        self.assertNotIn("/home/", pol.INVERTED_HEADER)
        self.assertNotIn("/Users/", pol.INVERTED_HEADER)
        for rel in pol.OUTPUTS[1:]:
            self.assertEqual(host_lines(files[rel]), set(), rel)
            self.assertNotIn(str(REPO_ROOT), files[rel], rel)
            self.assertNotIn(".loom", files[rel], rel)


class TestRequests(unittest.TestCase):
    def test_one_nominal_corner_of_the_ratified_matrix(self):
        self.assertIn(pol.NOMINAL, klt_bench.matrix_keys())
        for leg in pol.LEGS:
            corners = pol.request(leg)["corners"]
            self.assertEqual([p["name"] for p in corners["process"]], ["tt"])
            self.assertEqual(corners["process"][0]["sections"], ["typical"])
            self.assertEqual(corners["supply_v"]["vvdd"], [3.3])
            self.assertEqual(corners["temperature_c"], [25])

    def test_half_supply_literal_follows_the_corner(self):
        self.assertEqual(pol.HALF_VDD, pol.NOMINAL[1] / 2)
        self.assertEqual(pol.HALF_VDD, 1.65)
        cards = [m["spice"] for m in pol.measurements("baseline")]
        self.assertTrue(any("WHEN v(xdut.s_en)=1.65 RISE=1" in c for c in cards))
        self.assertFalse(any("v(vdd)" in c for c in cards), "ngspice refuses an expression as a WHEN target")

    def test_environment_pinned_from_the_single_owner(self):
        expected = [ln for ln in deck_adapter.SPICEINIT_TEXT.splitlines() if ln.startswith("set ")]
        self.assertEqual(expected, ["set ngbehavior=hsa", "set num_threads=1", "set wnflag=1"])
        for leg in pol.LEGS:
            req = pol.request(leg)
            self.assertEqual(req["options"]["ngspice_init"], expected)
            self.assertTrue(req["options"]["keep_artifacts"])
            self.assertEqual(req["options"]["timeout_s"], klt_bench.TIMEOUT_S)
            self.assertEqual(req["analysis"], {"kind": "tran", "args": "0.02n 205n"})
            self.assertEqual(req["netlist"], f"../testbench/tb_sa_polarity_{leg}.klt.spice")
            self.assertEqual(req["models"]["lib"], klt_bench.MODELS_LIB)
            self.assertNotIn("remote", req)

    def test_measurement_set(self):
        names = [m["name"] for m in pol.measurements("baseline")]
        self.assertEqual(len(names), len(set(names)), "measurement names must be unique")
        s = set(names)
        probes = {n for n in s if n.startswith("q") and "_op" in n}
        self.assertEqual(s - probes, {
            "q_write", "q_read",
            "eqn_idle_40n", "eqn_idle_174n", "eqn_sen_rdA7",
            "bl_b0_sen_rdA7", "blb_b0_sen_rdA7", "bl_b4_sen_rdA7", "blb_b4_sen_rdA7",
            "bl_b0_sen_rd3C", "blb_b0_sen_rd3C", "bl_b4_sen_rd3C", "blb_b4_sen_rd3C",
            "bl_b0_sample_rdA7", "blb_b0_sample_rdA7", "bl_b4_sample_rdA7", "blb_b4_sample_rdA7",
            "t_wlen_rdA7", "t_sen_rdA7", "t_qclk_rdA7", "t_sen_rd3C",
        })
        # every sampled Q word of the smoke stimulus, under the smoke names
        sampled = {i for i, o in enumerate(smoke.OPS) if o[6] is not None}
        self.assertEqual(sampled, {3, 4, 5, 6, 7, 8, 9})  # incl. the masked write and the idle cycle
        self.assertEqual({int(n.split("_")[1][2:]) for n in names if n.startswith("q") and "_op" in n}, sampled)

    def test_legs_differ_only_in_the_net_the_gate_cards_read(self):
        base = {m["name"]: m for m in pol.measurements("baseline")}
        inv = {m["name"]: m for m in pol.measurements("inverted")}
        self.assertEqual(list(base), list(inv), "same names in the same order")
        gate = [n for n in base if n.startswith("eqn_")]
        self.assertEqual(len(gate), 3)
        for name, m in base.items():
            if name in gate:
                self.assertEqual(m["spice"], inv[name]["spice"].replace("v(xdut.wl_en)", "v(xdut.wl_en_n)"), name)
            else:
                self.assertEqual(m, inv[name], name)

    def test_energy_windows_are_access_powers(self):
        import access_power as ap

        charge = ("q_write", "q_read")
        theirs = [m for m in ap.klt_request()["measurements"] if m["name"] in charge]
        self.assertEqual([m["name"] for m in theirs], list(charge))
        for leg in pol.LEGS:
            meas = pol.measurements(leg)
            self.assertEqual([m for m in meas if m["name"] in charge], theirs, leg)
            cards = {m["name"]: m["spice"] for m in meas}
            for name, label in (("q_write", ap.WRITE_LABEL), ("q_read", ap.READ_LABEL)):
                t0, t1 = ap.window(ap.op_index(label))
                self.assertEqual(cards[name], f".meas tran {name} INTEG i(vvdd) FROM={t0:g}n TO={t1:g}n")

    def test_rise_ordinals_follow_the_ops_table(self):
        i = pol.ap.op_index("read A7")
        self.assertEqual(pol.rise_ordinal(i, "wl_en"), 3)  # after the two writes
        self.assertEqual(pol.rise_ordinal(i, "s_en"), 1)   # first read
        self.assertEqual(pol.rise_ordinal(pol.ap.op_index("read 3C"), "s_en"), 2)
        self.assertEqual(pol.rise_ordinal(i, "q_clk"), 1)

    def test_probe_nodes_are_the_latch_pins_inside_the_dut(self):
        base = {m["name"]: m["spice"] for m in pol.measurements("baseline")}
        inv = {m["name"]: m["spice"] for m in pol.measurements("inverted")}
        # The latch's eqn pin is the controller net it is wired to (ngspice
        # merges a port node into its net), so the gate is read on that net.
        self.assertEqual(pol.GATE_NET, {"baseline": "wl_en_n", "inverted": "wl_en"})
        self.assertEqual(base["eqn_sen_rdA7"],
                         ".meas tran eqn_sen_rdA7 FIND v(xdut.wl_en_n) WHEN v(xdut.s_en)=1.65 RISE=1")
        self.assertEqual(inv["eqn_sen_rdA7"],
                         ".meas tran eqn_sen_rdA7 FIND v(xdut.wl_en) WHEN v(xdut.s_en)=1.65 RISE=1")
        self.assertEqual(base["eqn_idle_40n"], ".meas tran eqn_idle_40n FIND v(xdut.wl_en_n) AT=40n")
        self.assertEqual(inv["eqn_idle_40n"], ".meas tran eqn_idle_40n FIND v(xdut.wl_en) AT=40n")
        i = pol.ap.op_index(pol.IDLE_LABEL)
        self.assertEqual(inv["eqn_idle_174n"],
                         f".meas tran eqn_idle_174n FIND v(xdut.wl_en) AT={smoke.edge(i) + smoke.SAMPLE:g}n")
        # the latch's bl/blb pins resolve to the slice's mbl/mblb
        self.assertEqual(base["blb_b4_sen_rd3C"],
                         ".meas tran blb_b4_sen_rd3C FIND v(xdut.xxio4.mblb) WHEN v(xdut.s_en)=1.65 RISE=2")
        self.assertEqual(base["bl_b0_sample_rdA7"],
                         ".meas tran bl_b0_sample_rdA7 FIND v(xdut.xxio0.mbl) AT=74n")
        self.assertEqual(base["t_wlen_rdA7"],
                         ".meas tran t_wlen_rdA7 WHEN v(xdut.wl_en)=1.65 RISE=3")
        self.assertEqual(base["t_sen_rd3C"],
                         ".meas tran t_sen_rd3C WHEN v(xdut.s_en)=1.65 RISE=2")


class TestGenerated(unittest.TestCase):
    def test_committed_files_regenerate_byte_identically(self):
        on_disk = generated()
        self.assertEqual(set(on_disk), set(pol.OUTPUTS))
        fresh = pol.generated()
        self.assertEqual(fresh, on_disk)


class TestPinnedDutReadOnlyForGeneration(unittest.TestCase):
    """Import, help and report replay consume no netlist bytes; generation does."""

    def test_snapshot_read_blocked_from_a_fresh_import(self):
        pinned = REPO_ROOT / pol.RECORDED_DUT
        real_open = io.open
        attempts = []

        def blocked_open(file, *args, **kwargs):
            if isinstance(file, (str, Path)) and Path(file) == pinned:
                attempts.append(file)
                raise PermissionError(f"blocked: {file}")
            return real_open(file, *args, **kwargs)

        spec = importlib.util.spec_from_file_location("polarity_fresh", pol.__file__)
        fresh = importlib.util.module_from_spec(spec)
        # Both names: pathlib opens through `io.open`, bare `open` is builtins'.
        with patch("io.open", blocked_open), patch("builtins.open", blocked_open):
            spec.loader.exec_module(fresh)
            with self.assertRaises(SystemExit) as helped, contextlib.redirect_stdout(io.StringIO()):
                fresh.main(["--help"])
            self.assertEqual(helped.exception.code, 0)

            for run, expected in (("20261221-191732-0606f37", 2), ("20261221-204412-771e5be", 0)):
                reports = [
                    str(BENCH / "corners" / run / leg / "klt-sim-report.json") for leg in fresh.LEGS
                ]
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(fresh.main(["check-klt", *reports]), expected, run)
            self.assertEqual(attempts, [])

            with self.assertRaises(PermissionError):
                fresh.generated()
        self.assertEqual(len(attempts), 1)


# --- grader -----------------------------------------------------------------

def ideal_corner(leg, meas_values, status="pass"):
    corner = {
        "corner_id": LABEL,
        "process": "tt",
        "supply_v": {"vvdd": VDD},
        "temperature_c": 25,
        "status": status,
        "measurements": [],
    }
    for m in pol.measurements(leg):
        v = meas_values.get(m["name"])
        corner["measurements"].append({"name": m["name"], "value": v, "unit": m["unit"], "status": "pass"})
    return corner


def leg_values(leg, **over):
    """Plausible values for one leg. Every Q word is the expected one."""
    idle = 3.3 if leg == "baseline" else 0.0  # committed wiring: eqn = wl_en_n
    at_sen = 3.3 - idle
    vals = {
        "q_write": Q_WRITE, "q_read": Q_READ,
        "eqn_idle_40n": idle, "eqn_idle_174n": idle,
        "eqn_sen_rdA7": at_sen,
        "bl_b0_sen_rdA7": 1.9, "blb_b0_sen_rdA7": 1.7,   # data 1: bl above blb
        "bl_b4_sen_rdA7": 1.7, "blb_b4_sen_rdA7": 1.9,   # data 0
        "bl_b0_sen_rd3C": 1.7, "blb_b0_sen_rd3C": 1.9,   # 0x12345678 bit 0 = 0
        "bl_b4_sen_rd3C": 1.9, "blb_b4_sen_rd3C": 1.7,   # bit 4 = 1
        "bl_b0_sample_rdA7": 3.3, "blb_b0_sample_rdA7": 0.0,
        "bl_b4_sample_rdA7": 0.0, "blb_b4_sample_rdA7": 3.3,
        "t_wlen_rdA7": 68.1e-9, "t_sen_rdA7": 69.5e-9, "t_qclk_rdA7": 71.0e-9,
        "t_sen_rd3C": 89.5e-9,
    }
    vals.update(over)
    return vals


def leg_report(leg, corners=None, **over):
    if corners is None:
        vals = q_probes(leg_values(leg))
        vals.update(over)
        corners = [ideal_corner(leg, vals)]
    return {"status": "pass", "corners": corners}


def q_probes(vals):
    """Fill the `q{b}_op{i}` probes with each sampled word's expected bits."""
    for i, o in enumerate(smoke.OPS):
        if o[6] is None:
            continue
        for b in range(32):
            vals[f"q{b}_op{i}"] = VDD if (o[6] >> b) & 1 else 1.0e-8
    return vals


def grade(baseline, inverted):
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for name, rep in (("baseline.json", baseline), ("inverted.json", inverted)):
            p = Path(d) / name
            p.write_text(json.dumps(rep))
            paths.append(str(p))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = pol.check_klt(*paths)
    return code, [ln for ln in buf.getvalue().splitlines() if ln.startswith("RESULT:")]


def line(lines, leg, key):
    hits = [ln for ln in lines if ln.startswith(f"RESULT: {leg} {key}")]
    assert len(hits) == 1, (leg, key, hits)
    return hits[0]


class TestGraderPass(unittest.TestCase):
    def test_well_formed_pair_passes(self):
        code, lines = grade(leg_report("baseline"), leg_report("inverted"))
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[-1], "RESULT: sense_latch_precharge = PASS over 2 legs (0 open, 0 fail)")
        self.assertEqual(len(lines), 18)  # 7 per leg + 3 pair + rollup

    def test_words_named_by_operation(self):
        code, lines = grade(leg_report("baseline"), leg_report("inverted"))
        for leg in pol.LEGS:
            self.assertEqual(line(lines, leg, "words"), (
                f"RESULT: {leg} words op3=0xDEADBEEF op4=0x12345678 op5=0x12345678 "
                "op6=0xFFFFBEEF op7=0x12345678 op8=0x12345678 op9=0xFFFFBEEF"))

    def test_gate_voltage_and_its_reading(self):
        code, lines = grade(leg_report("baseline"), leg_report("inverted"))
        self.assertEqual(line(lines, "baseline", "eqn_v"),
                         "RESULT: baseline eqn_v idle_40n=3.3000 idle_174n=3.3000 "
                         "sen_rdA7=0.0000 (pull-ups on during an access, off in idle)")
        self.assertEqual(line(lines, "inverted", "eqn_v"),
                         "RESULT: inverted eqn_v idle_40n=0.0000 idle_174n=0.0000 "
                         "sen_rdA7=3.3000 (pull-ups off during an access, on in idle)")

    def test_differential_sign_convention(self):
        code, lines = grade(leg_report("baseline"), leg_report("inverted"))
        self.assertEqual(line(lines, "baseline", "d_sen_v"),
                         "RESULT: baseline d_sen_v bl-blb b0_rdA7=+0.2000 (bl=1.9000 blb=1.7000 data=1 sign_ok=1) "
                         "b4_rdA7=-0.2000 (bl=1.7000 blb=1.9000 data=0 sign_ok=1) "
                         "b0_rd3C=-0.2000 (bl=1.7000 blb=1.9000 data=0 sign_ok=1) "
                         "b4_rd3C=+0.2000 (bl=1.9000 blb=1.7000 data=1 sign_ok=1)")
        self.assertEqual(line(lines, "baseline", "d_sample_v"),
                         "RESULT: baseline d_sample_v bl-blb b0_rdA7=+3.3000 b4_rdA7=-3.3000")

    def test_sign_disagreement_is_reported_not_hidden(self):
        base = leg_report("baseline", **{"bl_b0_sen_rdA7": 1.7, "blb_b0_sen_rdA7": 1.9})
        code, lines = grade(base, leg_report("inverted"))
        self.assertEqual(code, 0)  # the words still read correctly
        self.assertIn("b0_rdA7=-0.2000 (bl=1.7000 blb=1.9000 data=1 sign_ok=0)", line(lines, "baseline", "d_sen_v"))

    def test_energy_arithmetic_and_sign(self):
        code, lines = grade(leg_report("baseline"), leg_report("inverted"))
        # 85.4123 pC x 3.30 V = 281.9 pJ; 82.5659 pC x 3.30 V = 272.5 pJ
        self.assertEqual(line(lines, "baseline", "e_write"),
                         "RESULT: baseline e_write=281.9 pJ (q=85.41 pC); e_read=272.5 pJ (q=82.57 pC)")

    def test_times_and_cycle_window(self):
        code, lines = grade(leg_report("baseline"), leg_report("inverted"))
        self.assertEqual(line(lines, "inverted", "t_ns"),
                         "RESULT: inverted t_ns wlen_rdA7=68.1000 sen_rdA7=69.5000 qclk_rdA7=71.0000 sen_rd3C=89.5000")

    def test_pair_deltas_are_inverted_minus_baseline(self):
        inv = leg_report("inverted", **{
            "bl_b0_sen_rdA7": 2.6, "blb_b0_sen_rdA7": 1.2,   # +1.4 vs +0.2
            "q_write": Q_WRITE * 0.9, "q_read": Q_READ * 1.1,
            "t_wlen_rdA7": 68.2e-9, "t_sen_rdA7": 69.6e-9, "t_qclk_rdA7": 71.0e-9,
        })
        code, lines = grade(leg_report("baseline"), inv)
        self.assertEqual(code, 0, lines)
        self.assertEqual(line(lines, "pair", "d_sen_v"),
                         "RESULT: pair d_sen_v inverted-baseline b0_rdA7=+1.2000 b4_rdA7=+0.0000 "
                         "b0_rd3C=+0.0000 b4_rd3C=+0.0000")
        self.assertEqual(line(lines, "pair", "e_pj"),
                         "RESULT: pair e_pj inverted-baseline write=-28.19 (-10.0%) read=+27.25 (+10.0%)")
        self.assertEqual(line(lines, "pair", "t_ns"),
                         "RESULT: pair t_ns inverted-baseline wlen_rdA7=+0.1000 sen_rdA7=+0.1000 qclk_rdA7=+0.0000 sen_rd3C=+0.0000")


class TestSampleBinding(unittest.TestCase):
    def test_invalid_a7_crossing_withholds_the_gate_before_grading(self):
        for leg in pol.LEGS:
            for crossing in (50e-9, 85e-9, None):
                for gate in (0.0, VDD):
                    with self.subTest(leg=leg, crossing=crossing, gate=gate):
                        reports = {name: leg_report(name) for name in pol.LEGS}
                        reports[leg] = leg_report(
                            leg, t_sen_rdA7=crossing, eqn_sen_rdA7=gate
                        )
                        code, lines = grade(reports["baseline"], reports["inverted"])
                        self.assertEqual(code, 2, lines)
                        self.assertIn("unmeasured: ", line(lines, leg, LABEL))
                        self.assertIn("eqn_sen_rdA7", line(lines, leg, LABEL))
                        self.assertIn("sen_rdA7=unmeasured", line(lines, leg, "eqn_v"))
                        self.assertIn("b0_rdA7=unmeasured", line(lines, leg, "d_sen_v"))
                        self.assertIn("b0_rd3C=-0.2000", line(lines, leg, "d_sen_v"))
                        self.assertNotIn("eqn_polarity:", line(lines, leg, LABEL))

    def test_invalid_a7_crossing_does_not_hide_an_independent_gate_failure(self):
        base = leg_report("baseline", t_sen_rdA7=50e-9, eqn_idle_40n=0.0)
        code, lines = grade(base, leg_report("inverted"))
        self.assertEqual(code, 1, lines)
        self.assertIn("eqn_polarity: idle_40n=0.0000 is not high", lines[0])
        self.assertIn("sen_rdA7=unmeasured", line(lines, "baseline", "eqn_v"))

    def test_read_3c_crossing_outside_its_cycle_withholds_its_differentials(self):
        for bad in (71.5e-9, 105.0e-9, None):
            code, lines = grade(leg_report("baseline", **{"t_sen_rd3C": bad}), leg_report("inverted"))
            self.assertEqual(code, 2, lines)
            d = line(lines, "baseline", "d_sen_v")
            self.assertIn("b0_rd3C=unmeasured (bl=unmeasured blb=unmeasured", d)
            self.assertIn("b4_rd3C=unmeasured", d)
            self.assertIn("b0_rdA7=+0.2000", d)

    def test_zero_differential_has_no_sign(self):
        base = leg_report("baseline", **{"bl_b4_sen_rdA7": 1.9})
        _, lines = grade(base, leg_report("inverted"))
        self.assertIn("b4_rdA7=+0.0000 (bl=1.9000 blb=1.9000 data=0 sign_ok=no_sign)",
                      line(lines, "baseline", "d_sen_v"))

    def test_duplicate_q_probe_is_not_graded_as_its_last_copy(self):
        base = leg_report("baseline")
        base["corners"][0]["measurements"].insert(0, {"name": "q0_op3", "value": 0.0})
        code, lines = grade(base, leg_report("inverted"))
        self.assertEqual(code, 2, lines)
        self.assertIn("unmeasured_q_bits=1: op3 b0 unmeasured", lines[0])
        self.assertIn("op3=unresolved(b0) ", line(lines, "baseline", "words"))

    def test_undefined_q_bit_is_named_and_not_shown_as_a_word(self):
        code, lines = grade(leg_report("baseline", **{"q0_op3": 1.7}), leg_report("inverted"))
        self.assertEqual(code, 1, lines)
        self.assertIn("op3 b0 undefined (1.7000 V)", lines[0])
        self.assertIn("op3=unresolved(b0) ", line(lines, "baseline", "words"))


class TestRetainedEvidence(unittest.TestCase):
    # The first committed run predates the retention convention. Its original
    # bytes (including the old host paths) are append-only evidence.
    LEGACY_RUN = "20261221-191732-0606f37"

    def test_superseded_evidence_is_still_available(self):
        for leg in pol.LEGS:
            run_dir = BENCH / "corners" / self.LEGACY_RUN / leg
            for name in ("klt-sim-report.json", "tt_25c_3.30v.log"):
                self.assertTrue((run_dir / name).is_file())
            snapshot = BENCH / "netlist-snapshots" / f"{self.LEGACY_RUN}.{leg}.spice"
            self.assertTrue(snapshot.is_file())
        self.assertTrue((BENCH / "records" / f"{self.LEGACY_RUN}.md").is_file())

    def test_committed_reports_link_their_logs_without_host_paths(self):
        reports = sorted(
            p for p in BENCH.glob("corners/*/*/klt-sim-report.json")
            if p.parent.parent.name != self.LEGACY_RUN
        )
        self.assertTrue(reports)
        for path in reports:
            report = json.loads(path.read_text())
            self.assertEqual(report["environment"]["ngspice_binary"], "ngspice", path)
            for corner in report["corners"]:
                self.assertIsNone(corner["artifacts"]["deck"], path)
                self.assertTrue((REPO_ROOT / corner["artifacts"]["log"]).is_file(), path)
                self.assertFalse(Path(corner["artifacts"]["log"]).is_absolute(), path)


class TestRetain(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        repo_patch = patch.object(pol, "REPO_ROOT", self.repo)
        repo_patch.start()
        self.addCleanup(repo_patch.stop)

    def fresh_run(self, directory):
        corner = directory / "tt_3p300V_25C"
        corner.mkdir(parents=True)
        log = corner / "ngspice.log"
        deck = corner / "corner.cir"
        log.write_bytes(b"engine output\n")
        deck.write_text("generated deck\n")
        (corner / ".spiceinit").write_text("set ngbehavior=hsa\n")
        report = directory / "klt-sim-report.json"
        report.write_text(json.dumps({
            "corners": [{"artifacts": {"log": str(log), "deck": str(deck)}}],
            "environment": {
                "ngspice_binary": "/host/bin/ngspice",
                "engine_version": "47",
                "engine_build": {"binary_sha256": "abc"},
            },
        }))
        return report

    def tree(self):
        return {
            p.relative_to(self.root): (
                p.readlink() if p.is_symlink() else p.read_bytes() if p.is_file() else None
            )
            for p in self.root.rglob("*")
        }

    def assert_refuses_without_changes(self, report):
        before = self.tree()
        with self.assertRaises((ValueError, OSError)):
            pol.retain(report)
        self.assertEqual(self.tree(), before)

    def test_retains_only_the_log_and_updates_three_fields(self):
        report = self.fresh_run(self.repo / "baseline")
        expected = json.loads(report.read_text())
        pol.retain(report)
        expected["corners"][0]["artifacts"].update(log="baseline/tt_25c_3.30v.log", deck=None)
        expected["environment"]["ngspice_binary"] = "ngspice"
        self.assertEqual(json.loads(report.read_text()), expected)
        self.assertEqual((report.parent / "tt_25c_3.30v.log").read_bytes(), b"engine output\n")
        self.assertFalse((report.parent / "tt_3p300V_25C").exists())
        self.assert_refuses_without_changes(report)

    def test_copied_report_cannot_move_another_runs_log(self):
        source = self.fresh_run(self.repo / "source")
        copy = self.fresh_run(self.repo / "copy")
        copy.write_bytes(source.read_bytes())
        self.assert_refuses_without_changes(copy)

    def test_report_outside_repository_is_refused(self):
        report = self.fresh_run(self.root / "outside")
        self.assert_refuses_without_changes(report)

    def test_foreign_deck_cannot_be_removed_even_with_an_owned_log(self):
        report = self.fresh_run(self.repo / "baseline")
        other = self.fresh_run(self.repo / "other")
        payload = json.loads(report.read_text())
        other_artifacts = json.loads(other.read_text())["corners"][0]["artifacts"]
        payload["corners"][0]["artifacts"]["deck"] = other_artifacts["deck"]
        report.write_text(json.dumps(payload))
        self.assert_refuses_without_changes(report)

    def test_existing_retained_log_is_not_overwritten(self):
        report = self.fresh_run(self.repo / "baseline")
        (report.parent / "tt_25c_3.30v.log").write_text("retained evidence")
        self.assert_refuses_without_changes(report)

    def test_dangling_retained_log_symlink_is_not_overwritten(self):
        report = self.fresh_run(self.repo / "baseline")
        (report.parent / "tt_25c_3.30v.log").symlink_to(self.repo / "absent.log")
        self.assert_refuses_without_changes(report)

    def test_unexpected_artifact_directory_contents_are_refused(self):
        report = self.fresh_run(self.repo / "baseline")
        (report.parent / "tt_3p300V_25C" / "keep.txt").write_text("other evidence")
        self.assert_refuses_without_changes(report)

    def test_symlinked_artifact_directory_is_refused(self):
        source = self.fresh_run(self.repo / "source")
        directory = self.repo / "copy"
        directory.mkdir()
        corner = directory / "tt_3p300V_25C"
        corner.symlink_to(source.parent / corner.name, target_is_directory=True)
        report = directory / source.name
        payload = json.loads(source.read_text())
        payload["corners"][0]["artifacts"].update(
            log=str(corner / "ngspice.log"), deck=str(corner / "corner.cir")
        )
        report.write_text(json.dumps(payload))
        self.assert_refuses_without_changes(report)


class TestGraderFailsClosed(unittest.TestCase):
    def check(self, baseline, inverted, code, *fragments):
        c, lines = grade(baseline, inverted)
        self.assertEqual(c, code, lines)
        for f in fragments:
            self.assertTrue(any(f in ln for ln in lines), (f, lines))
        return lines

    def test_leg_whose_gate_polarity_is_not_its_namesake_fails(self):
        # the committed wiring simulated under the inverted name must not pass
        self.check(leg_report("baseline"), leg_report("baseline"), 1,
                   "RESULT: inverted tt/3.300V/25C FAIL (eqn_polarity:",
                   "idle_40n=3.3000 is not low", "sen_rdA7=0.0000 is not high")
        self.check(leg_report("inverted"), leg_report("inverted"), 1,
                   "RESULT: baseline tt/3.300V/25C FAIL (eqn_polarity:",
                   "idle_40n=0.0000 is not high", "sen_rdA7=3.3000 is not low")

    def test_gate_off_the_rail_fails(self):
        self.check(leg_report("baseline", **{"eqn_idle_40n": 1.6}), leg_report("inverted"), 1,
                   "eqn_polarity: idle_40n=1.6000 is not high")

    def test_missing_measurement_is_open(self):
        base = leg_report("baseline")
        base["corners"][0]["measurements"] = [
            m for m in base["corners"][0]["measurements"] if m["name"] != "blb_b4_sen_rd3C"]
        self.check(base, leg_report("inverted"), 2,
                   "RESULT: baseline tt/3.300V/25C OPEN (unmeasured: blb_b4_sen_rd3C)",
                   "b4_rd3C=unmeasured (bl=1.9000 blb=unmeasured data=1 sign_ok=unmeasured)",
                   "RESULT: sense_latch_precharge = OPEN over 2 legs (1 open, 0 fail)")

    def test_null_measurement_is_open(self):
        self.check(leg_report("baseline", **{"q_read": None}), leg_report("inverted"), 2,
                   "unmeasured: q_read")

    def test_nominal_row_with_all_gates_unmeasured_still_reports_pair_deltas(self):
        base = leg_report("baseline", eqn_idle_40n=None, eqn_idle_174n=None, eqn_sen_rdA7=None)
        self.check(base, leg_report("inverted"), 2,
                   "RESULT: baseline eqn_v idle_40n=unmeasured idle_174n=unmeasured sen_rdA7=unmeasured",
                   "RESULT: pair d_sen_v inverted-baseline b0_rdA7=+0.0000")

    def test_nonfinite_gate_differential_and_crossing_are_unmeasured(self):
        base = leg_report("baseline", eqn_idle_40n="inf", bl_b0_sen_rdA7="-inf", t_sen_rd3C="nan")
        result = pol.grade_leg("baseline", base)
        self.assertEqual(result["status"], "OPEN")
        self.assertEqual(result["open"], ["unmeasured: bl_b0_sen_rdA7, eqn_idle_40n, t_sen_rd3C"])
        self.assertEqual(result["sen"]["b0_rdA7"], (None, 1.7, None))
        self.assertNotIn("sen_rd3C", result["time"])
        self.assertEqual(result["sen"]["b4_rd3C"], (None, None, None))

    def test_unavailable_q_bit_is_open(self):
        for value in ("inf", True, "invalid"):
            with self.subTest(value=value):
                base = leg_report("baseline", q0_op3=value)
                result = pol.grade_leg("baseline", base)
                self.assertEqual(result["status"], "OPEN")
                self.assertEqual(result["open"], ["unmeasured_q_bits=1: op3 b0 unmeasured"])
                self.assertEqual(result["words"]["op3"], "unresolved(b0)")

    def test_nonphysical_charge_takes_precedence_over_unavailable_q_bit(self):
        base = leg_report("baseline", q0_op3="inf", q_write=0.0)
        result = pol.grade_leg("baseline", base)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["fail"], ["q_write=0 C non-physical"])
        self.assertEqual(result["open"], ["unmeasured_q_bits=1: op3 b0 unmeasured"])

    def test_duplicate_charge_is_unmeasured_in_either_order(self):
        for duplicate_first in (True, False):
            with self.subTest(duplicate_first=duplicate_first):
                base = leg_report("baseline")
                rows = base["corners"][0]["measurements"]
                rows.insert(0 if duplicate_first else len(rows), {"name": "q_read", "value": "nan"})
                self.check(base, leg_report("inverted"), 2, "unmeasured: q_read", "e_read=unmeasured")

    def test_corner_absent_duplicate_or_off_nominal_is_open(self):
        inv = leg_report("inverted")
        self.check({"status": "error", "corners": []}, inv, 2, "baseline tt/3.300V/25C OPEN (corner absent from report)")
        dup = leg_report("baseline")["corners"]
        self.check({"corners": dup + dup}, inv, 2, "baseline tt/3.300V/25C OPEN (duplicate corner, 2 rows)")
        other = ideal_corner("baseline", leg_values("baseline"))
        other.update(process="ss", corner_id="ss/3.300V/25C")
        self.check({"corners": [dup[0], other]}, inv, 2, "coverage ss/3.300V/25C OPEN (corner outside the nominal point)")
        hot = ideal_corner("baseline", leg_values("baseline"))
        hot.update(temperature_c=125, corner_id="tt/3.300V/125C")
        self.check({"corners": [hot]}, inv, 2, "baseline tt/3.300V/25C OPEN (corner absent from report)")

    def test_crossing_outside_its_cycle_is_open(self):
        self.check(leg_report("baseline", **{"t_sen_rdA7": 64.9e-9}), leg_report("inverted"), 2,
                   "t_sen_rdA7=64.9000ns outside its cycle window [65ns, 85ns)")
        self.check(leg_report("baseline"), leg_report("inverted", **{"t_qclk_rdA7": 85.0e-9}), 2,
                   "t_qclk_rdA7=85.0000ns outside its cycle window [65ns, 85ns)")

    def test_changed_word_fails_and_still_reports_its_energy(self):
        base = leg_report("baseline")
        for m in base["corners"][0]["measurements"]:
            if m["name"] == "q3_op6":
                m["value"] = 0.0  # 0xFFFFBEEF -> 0xFFFFBEE7
        self.check(base, leg_report("inverted"), 1,
                   "RESULT: baseline tt/3.300V/25C FAIL (words_bad=1: op6 b3 wrong (0.0000 V))",
                   "op6=0xFFFFBEE7",
                   "RESULT: baseline e_write=281.9 pJ")

    def test_undefined_bit_fails(self):
        self.check(leg_report("baseline", **{"q0_op3": 1.7}), leg_report("inverted"), 1,
                   "words_bad=1")

    def test_alternate_q_spelling_cannot_fill_a_missing_requested_probe(self):
        for leg in pol.LEGS:
            for alias in ("q00_op3", "q0_op03"):
                with self.subTest(leg=leg, alias=alias):
                    reports = {name: leg_report(name) for name in pol.LEGS}
                    for m in reports[leg]["corners"][0]["measurements"]:
                        if m["name"] == "q0_op3":
                            m["name"] = alias
                    lines = self.check(reports["baseline"], reports["inverted"], 2,
                                       "unmeasured_q_bits=1: op3 b0 unmeasured")
                    self.assertIn("op3=unresolved(b0)", line(lines, leg, "words"))

    def test_alternate_q_spelling_cannot_override_a_wrong_requested_probe(self):
        for leg in pol.LEGS:
            for alias in ("q00_op3", "q0_op03"):
                with self.subTest(leg=leg, alias=alias):
                    reports = {name: leg_report(name) for name in pol.LEGS}
                    reports[leg] = leg_report(leg, q0_op3=0.0)
                    reports[leg]["corners"][0]["measurements"].append(
                        {"name": alias, "value": VDD}
                    )
                    lines = self.check(reports["baseline"], reports["inverted"], 1,
                                       "words_bad=1: op3 b0 wrong (0.0000 V)")
                    self.assertIn("op3=0xDEADBEEE", line(lines, leg, "words"))

    def test_missing_q_bit_does_not_hide_measured_word_failure(self):
        for leg in pol.LEGS:
            for value, problem, word in ((0.0, "wrong", "0xDEADBEEE"),
                                         (1.7, "undefined", "unresolved(b0)")):
                with self.subTest(leg=leg, problem=problem):
                    reports = {name: leg_report(name) for name in pol.LEGS}
                    reports[leg] = leg_report(leg, q0_op3=value, q7_op9=None)
                    lines = self.check(reports["baseline"], reports["inverted"], 1,
                                       f"words_bad=1: op3 b0 {problem}",
                                       "unmeasured_q_bits=1: op9 b7 unmeasured",
                                       "RESULT: sense_latch_precharge = FAIL over 2 legs (0 open, 1 fail)")
                    self.assertIn(f"op3={word}", line(lines, leg, "words"))
                    self.assertIn("op9=unresolved(b7)", line(lines, leg, "words"))

    def test_non_physical_charge_fails(self):
        for name, raw, signed in (("q_write", 0.0, "0"), ("q_read", 1e-12, "-1e-12"),
                                  ("q_write", "inf", "-inf"), ("q_read", "nan", "nan")):
            with self.subTest(name=name, raw=raw):
                self.check(leg_report("baseline", **{name: raw}), leg_report("inverted"), 1,
                           f"{name}={signed} C non-physical")

    def test_open_outranks_fail_in_the_rollup_only_when_nothing_failed(self):
        base = leg_report("baseline", **{"bl_b0_sen_rdA7": None})
        self.check(base, leg_report("inverted", **{"q_read": 1e-12}), 1,
                   "RESULT: sense_latch_precharge = FAIL over 2 legs (1 open, 1 fail)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
