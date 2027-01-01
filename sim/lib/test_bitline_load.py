#!/usr/bin/env python3
"""Offline tests for the layout-derived bit-line load bench (issues #851, #869):
`sim/macro-smoke/bl_load.py` and `sim/pex/bitline-load/derive.py`.

No PDK, no ngspice, no klt, no batch fleet -- synthetic `klt sim` and
`klt extract` reports only, so they run in CI. What they pin:

* the committed 20 fF deck and request still regenerate byte-identically
  through the stand-in argument this bench added to `smoke.py`;
* the new deck differs from that one only in the stand-in cards and the
  probes, and its 20 fF control differs only in the probes;
* every number in the stand-in is read from
  `sim/pex/bitline-load/bitline-load.json`, which restates the committed
  extraction report, whose input hash is the committed macro GDS;
* the grader's fail-closed contract: an absent or repeated corner, a missing
  probe and an `s_en` crossing outside its own cycle are written as
  uncollected, a wrong word is FAIL, and the differential -- signed towards
  the data -- never changes a word verdict;
* the read-path probes of #869 (the latch input nodes of every I/O slice at
  `q_clk`, and the half-VDD crossings): a crossing the cycle never reaches is
  recorded as `never` (klt `not_reached`), any other probe without a value is
  uncollected, and each probed bit-read is classified on time / late / never
  / wrong from the crossings alone, never from the sampled word.
* since #895 one reading per corner: `grade_report` takes the shared
  `ops_words` rows once and rolls them up with `grade_ops_words`; `check_klt`
  counts the wrong bits by direction off those same rows, so each sampled word
  is rebuilt once and a bit without a value is left out of the tally by the
  verdict's own mask. The three committed reports of record
  20261221-175221-518770e are regraded here too, and a report of that
  earlier request prints no read path.

Run: python3 sim/lib/test_bitline_load.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "sim" / "lib"))
sys.path.insert(0, str(REPO / "sim" / "macro-smoke"))
sys.path.insert(0, str(REPO / "sim" / "pex" / "bitline-load"))
import bl_load as bl  # noqa: E402  (path-injected imports)
import corner_matrix as cm  # noqa: E402
import derive  # noqa: E402
import klt_bench  # noqa: E402
import smoke  # noqa: E402

SMOKE_DIR = REPO / "sim" / "macro-smoke"
PEX_DIR = REPO / "sim" / "pex" / "bitline-load"
# The committed reports of record 20261221-175221-518770e: the 27-corner sweep
# at the layout-derived bit-line load, and its two 20 fF controls (batch
# fleet, local simulator). Committed evidence, read only.
ARCHIVED = SMOKE_DIR / "corners" / "20261221-175221-518770e" / "klt-sim-report.json"
CONTROLS = (
    ARCHIVED.parent / "control-20ff" / "klt-sim-report.json",
    ARCHIVED.parent / "control-20ff-local" / "klt-sim-report.json",
)
SAMPLED = [i for i, o in enumerate(smoke.OPS) if o[6] is not None]
STANDIN = re.compile(r"^(Cblb?|XJblb?)\d+ ")
PROBE = re.compile(r"^Bp_")


def cards(body: str) -> list:
    return [ln for ln in body.splitlines() if not ln.startswith("*")]


def sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


# -- synthetic klt sim reports ------------------------------------------------

T_WLEN = 5.2e-9  # wl_en rising crossing after the cycle's CLK edge
T_SEN = 6.2e-9  # s_en crossing after the cycle's CLK edge
T_QCLK = 6.9e-9  # q_clk rising crossing after the cycle's CLK edge
T_WLENF = 8.5e-9  # wl_en falling crossing after the cycle's CLK edge (s_en falls with it)
T_HALF = 0.4e-9  # the low-going latch node's half-VDD crossing after s_en
DIFF = 0.25  # |BL - BLB| at that crossing
LATCH_DIFF = 0.20  # |mbl - mblb| at that crossing: the pair behind the column mux


def unreached(name, unit="s"):
    """A probe whose target the cycle never reached, as klt reports it under
    `on_unreached: "null"`: no value, status `not_reached`."""
    return {"name": name, "value": None, "unit": unit, "status": "not_reached", "margin": None}


def path_probes(i, word, vdd, t_sen=T_SEN):
    """One read's read-path probes for `word`: the controller crossings in
    their committed order, every slice's stored-bit side at `q_clk` low, and
    (bits 0 and 4) the other side high there, the nodes at `s_en` and at the
    sample instant, the low-going side's half-VDD crossing `T_HALF` after
    `s_en` and the other side's crossing never reached."""
    edge = smoke.edge(i) * 1e-9
    meas = []
    for key, t in (("t_wlen", T_WLEN), ("t_wlenf", T_WLENF), ("t_qclk", T_QCLK)):
        meas.append({"name": f"{key}_op{i}", "value": edge + t})
    for b in range(32):
        data = word >> b & 1
        low = "mblb" if data else "mbl"
        meas.append({"name": f"low{b}_qclk_op{i}", "value": 0.1 * vdd})
        if b not in bl.LATCH_BITS:
            continue
        meas.append({"name": f"high{b}_qclk_op{i}", "value": 0.9 * vdd})
        for side in ("mbl", "mblb"):
            at_sen = vdd - (DIFF if side == low else DIFF - LATCH_DIFF)
            meas.append({"name": f"{side}{b}_sen_op{i}", "value": at_sen})
            meas.append({"name": f"{side}{b}_end_op{i}", "value": 0.02 * vdd if side == low else vdd})
            if side == low:
                meas.append({"name": f"thalf{side}{b}_op{i}", "value": edge + t_sen + T_HALF})
            else:
                meas.append(unreached(f"thalf{side}{b}_op{i}"))
    return meas


def corner(process, vdd, temp, words=None, diff=DIFF, t_sen=T_SEN):
    """One well-formed corner: every Q probe on its rail, every differential
    `diff` volts towards the data, `s_en` crossing `t_sen` into each read, and
    every read-path probe resolving the stored bit on time."""
    meas = []
    for i, o in enumerate(smoke.OPS):
        if o[6] is None:
            continue
        word = o[6] if words is None else words.get(i, o[6])
        for b in range(32):
            meas.append({"name": f"q{b}_op{i}", "value": vdd if word >> b & 1 else 0.0})
    for i, o in bl.read_ops():
        meas.append({"name": f"t_sen_op{i}", "value": smoke.edge(i) * 1e-9 + t_sen})
        for b in range(32):
            meas.append({"name": f"dbl{b}_op{i}", "value": diff if o[6] >> b & 1 else -diff})
        meas += path_probes(i, o[6], vdd, t_sen)
    return {
        "corner_id": bl.report_label(process, vdd, temp),
        "process": process,
        "supply_v": {"vvdd": vdd},
        "temperature_c": temp,
        "status": "pass",
        "measurements": meas,
    }


def full_report(**kw):
    return {"corners": [corner(p, float(v), int(t), **kw) for p, t, v in cm.corners()]}


def set_meas(c, name, value):
    for m in c["measurements"]:
        if m["name"] == name:
            m["value"] = value
            return
    raise KeyError(name)


def grade(report, subset=False):
    """check_klt(report) -> (exit code, RESULT: lines). `report` is a report
    dict, or the path of a committed one."""
    if isinstance(report, dict):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "klt-sim-report.json"
            path.write_text(json.dumps(report))
            return grade(str(path), subset)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = bl.check_klt(str(report), subset)
    return code, [ln for ln in buf.getvalue().splitlines() if ln.startswith("RESULT:")]


def grade_read_path(corner):
    never = {}
    vals = bl.measurement_values(corner, not_reached=never)
    return bl.grade_path(corner, vals, never)


def archived(path=ARCHIVED) -> dict:
    """A committed report of record 20261221-175221-518770e, parsed."""
    return json.loads(Path(path).read_text())


def line_for(lines, label, readpath=False):
    """The one RESULT line of `label`'s word verdict (default) or of its
    read path (`readpath`): each corner gets one of each."""
    hits = [ln for ln in lines if f" {label} " in ln and ("readpath " in ln) == readpath]
    assert len(hits) == 1, f"expected exactly one line for {label}, got {hits}"
    return hits[0]


class CommittedDecksTest(unittest.TestCase):
    def test_the_20ff_deck_and_request_regenerate_unchanged(self):
        """The stand-in argument's default is the committed 20 fF pair."""
        self.assertEqual(
            (SMOKE_DIR / "testbench" / "tb_macro_write_read.klt.spice").read_text(), smoke.gen_klt()
        )
        self.assertEqual(
            (SMOKE_DIR / "requests" / "macro_write_read.json").read_text(),
            json.dumps(smoke.klt_request(), indent=2) + "\n",
        )

    def test_reduced_array_default_standin_is_20ff_whatever_the_rows(self):
        out = []
        smoke.reduced_array(out.append)
        caps = [ln for ln in out if ln.startswith("C")]
        self.assertEqual(len(caps), 256)
        self.assertTrue(all(ln.endswith(" VSS 20f") for ln in caps))
        self.assertEqual(smoke.standin_20ff(5, 61), smoke.standin_20ff(5, 1))

    def test_committed_body_and_request_match_the_generator(self):
        self.assertEqual((SMOKE_DIR / bl.BODY).read_text(), bl.gen_klt(), "run: python3 sim/macro-smoke/bl_load.py gen-klt")
        self.assertEqual(
            (SMOKE_DIR / bl.REQUEST).read_text(), json.dumps(bl.klt_request(), indent=2) + "\n"
        )

    def test_committed_control_body_and_request_match_the_generator(self):
        """The 20 fF control of the read-path sweep (#869) is committed too."""
        deck = (SMOKE_DIR / bl.CONTROL_BODY).read_text()
        self.assertEqual(deck, bl.gen_klt("20ff"))
        self.assertEqual(
            (SMOKE_DIR / bl.CONTROL_REQUEST).read_text(),
            json.dumps(bl.klt_request("../" + bl.CONTROL_BODY), indent=2) + "\n",
        )
        ctl = cards(deck)
        self.assertIn("Cbl0 BL0 VSS 20f", ctl)
        self.assertFalse(any(ln.startswith("XJ") for ln in ctl))

    def test_staged_layout_and_control_requests_select_their_own_decks(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            layout, request = root / bl.BODY, root / bl.REQUEST
            layout.parent.mkdir()
            request.parent.mkdir()
            control = layout.with_name("control.spice")
            control_request = request.with_name("control.json")
            for standin, deck, req in (("layout", layout, request), ("20ff", control, control_request)):
                args = ["gen-klt", "--standin", standin, "--out", str(deck), "--request-out", str(req)]
                self.assertEqual(bl.main(args), 0)
            for deck, req, wire in (
                (layout, request, bl.load_doc()["wire"]["deck_ff"]),
                (control, control_request, 20),
            ):
                netlist = Path(json.loads(req.read_text())["netlist"])
                self.assertFalse(netlist.is_absolute())
                resolved = (req.parent / netlist).resolve()
                self.assertEqual(resolved, deck)
                self.assertIn(f"Cbl0 BL0 VSS {wire}f", resolved.read_text().splitlines())

    def test_default_output_paths_follow_the_standin(self):
        """Generating one load leaves the other load's deck and request alone."""
        pairs = {"layout": (bl.BODY, bl.REQUEST), "20ff": (bl.CONTROL_BODY, bl.CONTROL_REQUEST)}
        for standin, other in (("layout", "20ff"), ("20ff", "layout")):
            with self.subTest(standin=standin), tempfile.TemporaryDirectory() as d:
                root = Path(d).resolve()
                for rel in pairs[standin] + pairs[other]:
                    (root / rel).parent.mkdir(exist_ok=True)
                    (root / rel).write_text("untouched")
                load_path = bl.LOAD_JSON if standin == "layout" else root / "missing-bitline-load.json"
                with mock.patch.object(bl, "HERE", root), mock.patch.object(bl, "LOAD_JSON", load_path):
                    self.assertEqual(bl.main(["gen-klt", "--standin", standin]), 0)
                for rel in pairs[other]:
                    self.assertEqual((root / rel).read_text(), "untouched", rel)
                for rel in pairs[standin]:
                    self.assertEqual((root / rel).read_bytes(), (SMOKE_DIR / rel).read_bytes(), rel)

    def test_the_deck_differs_from_the_smoke_deck_only_in_standin_and_probes(self):
        theirs, ours = cards(smoke.gen_klt()), cards(bl.gen_klt())

        def rest(lines):
            return [ln for ln in lines if not STANDIN.match(ln) and not PROBE.match(ln)]

        self.assertEqual(rest(ours), rest(theirs))
        self.assertIn(smoke.DUT_INCLUDE, ours)
        self.assertEqual([ln for ln in theirs if PROBE.match(ln)], [])
        self.assertEqual(len([ln for ln in theirs if STANDIN.match(ln)]), 256)
        self.assertEqual(len([ln for ln in ours if STANDIN.match(ln)]), 512)

    def test_the_control_deck_is_the_smoke_deck_plus_probes(self):
        theirs, ctl = cards(smoke.gen_klt()), cards(bl.gen_klt("20ff"))
        self.assertEqual(ctl[: len(theirs)], theirs)
        added = ctl[len(theirs) :]
        self.assertEqual(len(added), 1 + len(bl.probed_columns()) + len(bl.path_sources()))
        self.assertTrue(all(PROBE.match(ln) for ln in added))

    def test_probes_only_read(self):
        """A B-source output node is named only on its own card: nothing in
        the circuit is connected to a probe."""
        body = bl.gen_klt()
        for ln in cards(body):
            if PROBE.match(ln):
                node = ln.split()[1]
                uses = [x for x in cards(body) if re.search(rf"(?<![\w.]){re.escape(node)}(?![\w.])", x)]
                self.assertEqual(uses, [ln])

    def test_unknown_standin_is_refused(self):
        with self.assertRaises(ValueError):
            bl.gen_klt("56ff")


class StandinTest(unittest.TestCase):
    def setUp(self):
        self.load = bl.load_doc()
        out = []
        smoke.reduced_array(out.append, standin=bl.standin_layout(self.load))
        self.out = out

    def test_wire_capacitor_is_the_load_files_deck_value(self):
        wire = self.load["wire"]["deck_ff"]
        caps = [ln for ln in self.out if ln.startswith("C")]
        self.assertEqual(len(caps), 256)
        self.assertEqual(caps[0], f"Cbl0 BL0 VSS {wire}f")
        self.assertEqual(caps[-1], f"Cblb127 BLB127 VSS {wire}f")
        self.assertEqual({ln.split()[-1] for ln in caps}, {f"{wire}f"})
        self.assertGreater(wire, smoke.BL_STANDIN_FF)

    def test_junction_cards_are_the_extracted_devices_times_the_rows_replaced(self):
        populated = {m.group(1) for m in (re.match(r"Xr(\d+)c0 ", ln) for ln in self.out) if m}
        replaced = smoke.ARRAY_ROWS - len(populated)
        self.assertEqual(replaced, 61)  # rows 0, 15 and 41 are populated
        j = self.load["junction"]
        self.assertIn(
            f"XJbl7 VDD VSS BL7 VSS nfet_03v3 L=0.28U W=0.24U AS={j['source_on_bit_line']['as_um2']}P "
            f"AD={j['source_on_bit_line']['ad_um2']}P PS={j['source_on_bit_line']['ps_um']}U "
            f"PD={j['source_on_bit_line']['pd_um']}U m={replaced}",
            self.out,
        )
        self.assertIn(
            f"XJblb7 BLB7 VSS VDD VSS nfet_03v3 L=0.28U W=0.24U AS={j['drain_on_bit_line']['as_um2']}P "
            f"AD={j['drain_on_bit_line']['ad_um2']}P PS={j['drain_on_bit_line']['ps_um']}U "
            f"PD={j['drain_on_bit_line']['pd_um']}U m={replaced}",
            self.out,
        )
        self.assertEqual(len([ln for ln in self.out if ln.startswith("XJ")]), 256)

    def test_the_multiplier_follows_the_rows_the_deck_populates(self):
        out = []
        smoke.reduced_array(out.append, [(0, 1, 1, 0x08, 0, 0)], standin=bl.standin_layout(self.load))
        self.assertTrue(all(ln.endswith(" m=63") for ln in out if ln.startswith("XJ")))

    def test_bit_line_side_carries_the_larger_diffusion(self):
        """XJbl's bit line is its source, XJblb's its drain: each card puts
        the extracted bit-line-side diffusion on the bit line."""
        j = self.load["junction"]
        self.assertEqual(j["source_on_bit_line"]["as_um2"], j["drain_on_bit_line"]["ad_um2"])
        self.assertEqual(j["source_on_bit_line"]["ps_um"], j["drain_on_bit_line"]["pd_um"])
        self.assertGreater(j["source_on_bit_line"]["as_um2"], j["source_on_bit_line"]["ad_um2"])


class RequestTest(unittest.TestCase):
    def test_q_probes_are_the_smoke_requests_own(self):
        ours, theirs = bl.klt_request(), smoke.klt_request()
        n = len(theirs["measurements"])
        self.assertEqual(ours["measurements"][:n], theirs["measurements"])
        for key in ("engine", "models", "corners", "analysis", "netlist_source", "options"):
            self.assertEqual(ours[key], theirs[key])
        self.assertEqual(ours["netlist"], "../" + bl.BODY)

    def test_one_crossing_and_32_differentials_per_read(self):
        extra = bl.diff_probes()
        reads = [i for i, _ in bl.read_ops()]
        self.assertEqual(reads, [3, 4, 6, 7, 9])
        self.assertEqual(len(extra), len(reads) * 33)
        by_name = {m["name"]: m["spice"] for m in extra}
        self.assertEqual(len(by_name), len(extra))
        self.assertEqual(by_name["t_sen_op3"], ".meas tran t_sen_op3 WHEN v(p_sen)=0 RISE=1 FROM=65n TO=85n")
        # read A7: A[1:0] = 3 selects column 4b+3; read 3C: A[1:0] = 0 selects 4b
        self.assertEqual(
            by_name["dbl5_op3"], ".meas tran dbl5_op3 FIND v(p_d23) WHEN v(p_sen)=0 RISE=1 FROM=65n TO=85n"
        )
        self.assertEqual(
            by_name["dbl5_op4"], ".meas tran dbl5_op4 FIND v(p_d20) WHEN v(p_sen)=0 RISE=1 FROM=85n TO=105n"
        )

    def test_every_measured_column_has_a_probe_and_no_other(self):
        body = bl.gen_klt()
        sources = {m.group(1) for m in re.finditer(r"^Bp_d(\d+) p_d\1 0 V='v\(XDUT\.BL\1\)-v\(XDUT\.BLB\1\)'$", body, re.M)}
        measured = {m.group(1) for x in bl.diff_probes() for m in re.finditer(r"v\(p_d(\d+)\)", x["spice"])}
        self.assertEqual(sources, measured)
        self.assertEqual(len(sources), 64)
        self.assertIn("Bp_sen p_sen 0 V='v(XDUT.s_en)-v(VDD)/2'", body)

    def test_request_is_sharded(self):
        self.assertEqual(bl.klt_request()["remote"], {"hosts": bl.REMOTE_HOSTS})

    def test_read_path_probes_name_the_committed_slices_and_control_nets(self):
        """#869: every I/O slice's latch inputs (`mbl` / `mblb`, the nets
        `sa_latch`'s `bl` / `blb` pins resolve to) at `q_clk`, the controller
        crossings in their own cycle, and -- on bits 0 and 4 only -- the
        nodes at `s_en`, at the sample instant and their half-VDD crossings."""
        extra = bl.path_probes()
        by_name = {m["name"]: m for m in extra}
        self.assertEqual(len(by_name), len(extra))
        reads = [i for i, _ in bl.read_ops()]
        # 3 crossings + 32 stored-bit sides at q_clk + 2 bits x (1 + 2 + 2 + 2) probes, per read
        self.assertEqual(len(extra), len(reads) * (3 + 32 + 2 * 7))
        win = "FROM=65n TO=85n"
        self.assertEqual(by_name["t_wlen_op3"]["spice"], f".meas tran t_wlen_op3 WHEN v(p_wlen)=0 RISE=1 {win}")
        self.assertEqual(by_name["t_wlenf_op3"]["spice"], f".meas tran t_wlenf_op3 WHEN v(p_wlen)=0 FALL=1 {win}")
        self.assertEqual(by_name["t_qclk_op3"]["spice"], f".meas tran t_qclk_op3 WHEN v(p_qclk)=0 RISE=1 {win}")
        # read A7 = 0xDEADBEEF: bit 5 is stored 1 (its low side is mblb), bit 8 is stored 0
        self.assertEqual(
            by_name["low5_qclk_op3"]["spice"],
            f".meas tran low5_qclk_op3 FIND v(XDUT.XXio5.mblb) WHEN v(p_qclk)=0 RISE=1 {win}",
        )
        self.assertEqual(
            by_name["low8_qclk_op3"]["spice"],
            f".meas tran low8_qclk_op3 FIND v(XDUT.XXio8.mbl) WHEN v(p_qclk)=0 RISE=1 {win}",
        )
        self.assertEqual(
            by_name["low31_qclk_op9"]["spice"],
            ".meas tran low31_qclk_op9 FIND v(XDUT.XXio31.mblb) WHEN v(p_qclk)=0 RISE=1 FROM=185n TO=205n",
        )
        self.assertEqual(
            by_name["high4_qclk_op3"]["spice"],
            f".meas tran high4_qclk_op3 FIND v(XDUT.XXio4.mblb) WHEN v(p_qclk)=0 RISE=1 {win}",
        )
        self.assertEqual(
            by_name["high0_qclk_op3"]["spice"],
            f".meas tran high0_qclk_op3 FIND v(XDUT.XXio0.mbl) WHEN v(p_qclk)=0 RISE=1 {win}",
        )
        self.assertEqual(
            by_name["mbl0_sen_op3"]["spice"],
            f".meas tran mbl0_sen_op3 FIND v(XDUT.XXio0.mbl) WHEN v(p_sen)=0 RISE=1 {win}",
        )
        self.assertEqual(by_name["mblb4_end_op3"]["spice"], ".meas tran mblb4_end_op3 FIND v(XDUT.XXio4.mblb) AT=74n")
        self.assertEqual(
            by_name["thalfmbl4_op3"],
            {
                "name": "thalfmbl4_op3",
                "spice": f".meas tran thalfmbl4_op3 WHEN v(p_mbl4_h)=0 FALL=1 {win}",
                "unit": "s",
                "on_unreached": "null",
            },
        )
        self.assertEqual(by_name["thalfmblb0_op4"]["spice"], ".meas tran thalfmblb0_op4 WHEN v(p_mblb0_h)=0 FALL=1 FROM=85n TO=105n")
        for b in (1, 5, 31):
            for stem in ("high{b}_qclk", "mbl{b}_sen", "mblb{b}_end", "thalfmbl{b}", "thalfmblb{b}"):
                self.assertNotIn(stem.format(b=b) + "_op3", by_name)
        for b in range(32):
            for side in ("mbl", "mblb"):
                self.assertNotIn(f"{side}{b}_qclk_op3", by_name)
        self.assertEqual(bl.LATCH_BITS, (0, 4))  # read A7: bit 0 = 1, bit 4 = 0; read 3C: the reverse

    def test_only_the_half_vdd_crossings_tolerate_an_unreached_target(self):
        extra = bl.klt_request()["measurements"]
        opted = {m["name"] for m in extra if m.get("on_unreached")}
        self.assertEqual(opted, {f"thalf{side}{b}_op{i}" for i, _ in bl.read_ops() for b in bl.LATCH_BITS for side in ("mbl", "mblb")})
        self.assertTrue(all(m["on_unreached"] == "null" for m in extra if m.get("on_unreached")))

    def test_every_read_path_source_has_its_probes_and_no_other(self):
        """Each half-VDD-referenced latch node is one B-source, read only by
        that node's crossing; the control crossings read the two control
        sources."""
        body = bl.gen_klt()
        found = {
            m.group("node"): m.group("expr")
            for m in re.finditer(r"^Bp_\w+ (?P<node>p_\w+_h) 0 V='v\(XDUT\.(?P<expr>[\w.]+)\)-v\(VDD\)/2'$", body, re.M)
        }
        self.assertEqual(found, {f"p_{side}{b}_h": f"XXio{b}.{side}" for b in bl.LATCH_BITS for side in ("mbl", "mblb")})
        measured = {m.group(1) for m in bl.path_probes() for m in re.finditer(r"v\((p_\w+)\)", m["spice"])}
        self.assertEqual(measured, {"p_wlen", "p_qclk", "p_sen"} | set(found))
        self.assertIn("Bp_wlen p_wlen 0 V='v(XDUT.wl_en)-v(VDD)/2'", body)
        self.assertIn("Bp_qclk p_qclk 0 V='v(XDUT.q_clk)-v(VDD)/2'", body)


class LoadFileTest(unittest.TestCase):
    """The deck value traces to the committed report, and the report to the GDS."""

    def setUp(self):
        self.load = bl.load_doc()
        self.report = json.loads((PEX_DIR / "extract-report.json").read_text())

    def test_report_input_is_the_committed_macro_gds(self):
        gds = REPO / "layout" / "macro" / "sram_256x32.gds"
        self.assertEqual(self.report["file"]["path"], "layout/macro/sram_256x32.gds")
        self.assertEqual(self.report["provenance"]["input"]["content_hash"], sha256(gds))
        self.assertEqual(self.load["source"]["input_content_hash"], sha256(gds))
        self.assertEqual(self.load["source"]["report"], "sim/pex/bitline-load/extract-report.json")
        self.assertEqual(self.load["source"]["klt_version"], self.report["provenance"]["klt_version"])

    def test_per_net_table_restates_the_report(self):
        par = self.report["parasitics"]
        nets = {n["net"]: n for n in par["nets"]}
        self.assertEqual(sorted(nets), sorted(par["parasitics_nets"]))
        self.assertEqual(par["lateral_coupling"], "computed")
        lines = {k: v for k, v in nets.items() if k not in derive.SUPPLIES}
        self.assertEqual(len(lines), 256)
        self.assertEqual(len(nets), 256 + len(derive.SUPPLIES))
        self.assertEqual(sorted(par["critical_nets"]), sorted(lines))
        self.assertEqual([n["net"] for n in self.load["nets"]], sorted(lines, key=lambda k: lines[k]["net_id"]))
        for row in self.load["nets"]:
            src = nets[row["net"]]
            # a scoped pass couples a bit line only to nets it was given
            self.assertTrue(all(c["net"] in nets for c in src["coupled"]))
            to_lines = sum(c["capacitance_ff"] for c in src["coupled"] if c["net"] in lines)
            to_supply = sum(c["capacitance_ff"] for c in src["coupled"] if c["net"] in derive.SUPPLIES)
            self.assertEqual(row["ground_ff"], src["capacitance_ff"])
            self.assertEqual(row["bit_line_coupling_ff"], round(to_lines, 6))
            self.assertEqual(row["supply_coupling_ff"], round(to_supply, 6))
            self.assertEqual(
                row["total_ff"],
                round(row["ground_ff"] + row["bit_line_coupling_ff"] + row["supply_coupling_ff"], 6),
            )
            self.assertEqual(row["resistance_ohm"], src["resistance_ohm"])
            self.assertEqual(row["access_devices"], 64)

    def test_deck_value_is_the_largest_per_net_sum(self):
        totals = [n["total_ff"] for n in self.load["nets"]]
        wire = self.load["wire"]
        self.assertEqual(wire["deck_ff"], max(totals))
        self.assertEqual(wire["total_ff"]["min"], min(totals))
        self.assertEqual(wire["total_ff"]["max"], max(totals))
        self.assertEqual(wire["ground_ff"]["max"], max(n["ground_ff"] for n in self.load["nets"]))
        self.assertEqual(
            next(n["total_ff"] for n in self.load["nets"] if n["net"] == wire["deck_net"]), wire["deck_ff"]
        )

    def test_no_line_couples_to_its_complement_or_to_a_column_selected_with_it(self):
        """What lets the deck lump the bit-line coupling to ground: every line
        a bit line runs beside belongs to a column on another column select,
        which is never read or written in the same cycle."""
        nb = self.load["wire"]["neighbours"]
        self.assertEqual((nb["column_selects"], nb["lines_per_column_select"]), (4, 64))
        self.assertEqual(nb["to_own_complement_ff_max"], 0)
        self.assertEqual(nb["to_same_column_select_ff_max"], 0)

    def test_junction_geometry_is_the_committed_bitcell_extractions(self):
        """The macro tiles the bitcell by translation, so the diffusion on a
        macro bit line is the bitcell's own, as its committed extraction
        (whose input is the committed bitcell GDS) reports it."""
        cell = json.loads((REPO / "sim" / "pex" / "extract-report.json").read_text())
        self.assertEqual(
            cell["provenance"]["input"]["content_hash"],
            sha256(REPO / "layout" / "bitcell" / "sram_bitcell_6t.gds"),
        )
        on_bl = next(d for d in cell["devices"] if d["nets"]["s"] == "BL")
        on_blb = next(d for d in cell["devices"] if d["nets"]["d"] == "BLB")
        j = self.load["junction"]
        for key in ("l_um", "w_um", "as_um2", "ad_um2", "ps_um", "pd_um"):
            self.assertEqual(j["source_on_bit_line"][key], on_bl["params"][key])
            self.assertEqual(j["drain_on_bit_line"][key], on_blb["params"][key])
        self.assertEqual(j["source_on_bit_line"]["devices"], 128 * 64)
        self.assertEqual(j["drain_on_bit_line"]["devices"], 128 * 64)

    def test_committed_report_omits_only_the_named_bulk(self):
        self.assertNotIn("devices", self.report)
        self.assertNotIn("nets", self.report)
        self.assertIn("_note", self.report)
        self.assertIn("_slim", self.report)
        self.assertNotIn("leg_resistance_spread", self.report["parasitics"])
        self.assertTrue(all("terminals" not in n for n in self.report["parasitics"]["nets"]))
        self.assertEqual(self.report["device_count"], 53628)


# -- derive.py on synthetic extraction reports --------------------------------


def access(name, s, d, cell=derive.BITCELL, w=0.24, g="wl"):
    return {
        "name": name,
        "class": "nfet",
        "nets": {"s": s, "g": g, "d": d, "b": "VSS"},
        "params": {"l_um": 0.28, "w_um": w, "as_um2": 0.1684, "ad_um2": 0.1022, "ps_um": 1.72, "pd_um": 0.96},
        "instance_path": [{"cell": "half", "array_index": None}, {"cell": cell, "array_index": [0, 0]}],
    }


def line(k):
    """Line 2p is the BL of column p and line 2p+1 its BLB; column p is on
    column select p % 4."""
    return f"\\$bl{k}"


def extraction(lines=derive.BITLINES, rows=derive.ROWS):
    devices = []
    for k in range(lines):
        for r in range(rows):
            # even lines hold the device's source, odd lines its drain
            if k % 2 == 0:
                devices.append(access(f"$a{k}_{r}", line(k), f"\\$q{k}_{r}"))
            else:
                dev = access(f"$a{k}_{r}", f"\\$q{k}_{r}", line(k))
                p = dev["params"]
                p["as_um2"], p["ad_um2"], p["ps_um"], p["pd_um"] = 0.1022, 0.1684, 0.96, 1.72
                devices.append(dev)
            # the cell's pull-down: gated by this line's storage node, driving the complement's
            devices.append(access(f"$n{k}_{r}", "VSS", f"\\$q{k ^ 1}_{r}", w=0.36, g=f"\\$q{k}_{r}"))
        # column periphery: a precharge device and a mux device, gated by the column's select
        sel = f"\\$csel{k // 2 % derive.MUX}"
        devices.append(access(f"$pc{k}", line(k), "VDD", cell="precharge_slice", w=1.0, g=sel))
        devices.append(access(f"$mux{k}", line(k), f"\\$mbl{k}", cell="io_slice", w=2.0, g=sel))
    return {"devices": devices}


class DeriveTest(unittest.TestCase):
    def test_bit_lines_are_the_nets_with_one_access_device_per_row(self):
        lines, _, _ = derive.bitline_nets_and_devices(extraction())
        self.assertEqual(len(lines), 256)
        # (source, drain): the fixture puts even lines on sources, odd on drains
        self.assertEqual(set(lines.values()), {(64, 0), (0, 64)})
        self.assertNotIn(line(0).replace("bl", "mbl"), lines)

    def test_a_short_bit_line_is_refused(self):
        rep = extraction()
        rep["devices"] = [d for d in rep["devices"] if d["name"] != "$a3_10"]
        with self.assertRaises(SystemExit):
            derive.bitline_nets_and_devices(rep)

    def test_a_missing_bit_line_is_refused(self):
        with self.assertRaises(SystemExit):
            derive.bitline_nets_and_devices(extraction(lines=254))

    def test_a_report_without_devices_is_refused(self):
        with self.assertRaises(SystemExit):
            derive.bitline_nets_and_devices({"devices": []})

    def test_slim_drops_the_leg_detail_and_nothing_else(self):
        raw = {
            "warnings": [derive.LEG_SPREAD_WARNING + "'x' differ", "another warning"],
            "parasitics": {
                "leg_resistance_spread": [{"net": "x"}],
                "total_capacitance_ff": 1.5,
                "nets": [{"net": "x", "capacitance_ff": 1.5, "coupled": [], "terminals": [{"device": "$1"}]}],
            },
        }
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "raw.json", Path(d) / "slim.json"
            src.write_text(json.dumps(raw))
            self.assertEqual(derive.main(["slim", str(src), "-o", str(dst)]), 0)
            out = json.loads(dst.read_text())
        self.assertEqual(out["warnings"], ["another warning"])
        self.assertEqual(out["parasitics"]["nets"], [{"net": "x", "capacitance_ff": 1.5, "coupled": []}])
        self.assertEqual(out["parasitics"]["total_capacitance_ff"], 1.5)
        self.assertIn("1 legs", out["_slim"])


def pex_report():
    """`extraction()` as the scoped parasitic pass reports it: every line 10 fF
    to substrate (line 7: 11), 1.5 fF to the supplies, and 2 fF to the line it
    runs beside -- the BLB of column p beside the BL of column p + 1, so the
    first and last lines, at the array edges, have no neighbour."""
    rep = extraction()
    lines = [line(k) for k in range(derive.BITLINES)]
    nets = []
    for k, name in enumerate(lines):
        coupled = [{"net": "VDD", "capacitance_ff": 1.0}, {"net": "VSS", "capacitance_ff": 0.5}]
        beside = k + 1 if k % 2 else k - 1
        if 0 <= beside < len(lines):
            coupled.append({"net": lines[beside], "capacitance_ff": 2.0})
        nets.append(
            {"net": name, "net_id": k, "capacitance_ff": 10.0 + (k == 7), "resistance_ohm": 100.0, "coupled": coupled}
        )
    for k, name in enumerate(derive.SUPPLIES):
        nets.append({"net": name, "net_id": 1000 + k, "capacitance_ff": 99.0, "resistance_ohm": 1.0, "coupled": []})
    rep["parasitics"] = {"lateral_coupling": "computed", "model_revision": 4, "nets": nets}
    rep["file"] = {"path": str(derive.REPO / "layout" / "macro" / "sram_256x32.gds")}
    rep["provenance"] = {
        "input": {"content_hash": "sha256:00"},
        "klt_version": "0.0.0",
        "klayout_version": "0.0.0",
        "deck": {"name": "gf180mcu", "content_hash": "sha256:11"},
    }
    return rep, lines


def derive_load(rep):
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "raw.json", Path(d) / "load.json"
        src.write_text(json.dumps(rep))
        with contextlib.redirect_stdout(io.StringIO()):
            derive.main(["load", str(src), "--report", "sim/pex/bitline-load/extract-report.json", "-o", str(dst)])
        return json.loads(dst.read_text())


class DeriveLoadTest(unittest.TestCase):
    def test_load_and_slim_match_standalone_outputs_with_one_read(self):
        rep, lines = pex_report()
        rep["parasitics"]["nets"][0]["terminals"] = [{"device": "$a0_0"}]
        rep["parasitics"]["leg_resistance_spread"] = [{"net": lines[0]}]
        rep["warnings"] = [derive.LEG_SPREAD_WARNING + lines[0], "other warning"]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            raw = root / "raw.json"
            raw.write_text(json.dumps(rep))
            args = ["load", str(raw), "--report", "sim/pex/bitline-load/extract-report.json"]
            load, slim = root / "load.json", root / "slim.json"
            with contextlib.redirect_stdout(io.StringIO()):
                derive.main([*args, "-o", str(root / "standalone-load.json")])
                derive.main(["slim", str(raw), "-o", str(root / "standalone-slim.json")])
                with (
                    patch.object(Path, "read_text", autospec=True, side_effect=Path.read_text) as read,
                    patch.object(derive, "is_access", wraps=derive.is_access) as classify,
                ):
                    self.assertEqual(derive.main([*args, "-o", str(load), "--slim-out", str(slim)]), 0)
                read.assert_called_once_with(raw)
                self.assertEqual(classify.call_count, len(rep["devices"]))
            self.assertEqual(load.read_bytes(), (root / "standalone-load.json").read_bytes())
            self.assertEqual(slim.read_bytes(), (root / "standalone-slim.json").read_bytes())

    def test_compact_handoff_publishes_the_same_bytes_as_slim_and_drop(self):
        rep, lines = pex_report()
        rep["device_count"], rep["net_count"] = len(rep["devices"]), 2
        rep["nets"] = [{"name": lines[0]}, {"name": lines[1]}]
        rep["parasitics"]["nets"][0]["terminals"] = [{"device": "$a0_0"}]
        rep["parasitics"]["leg_resistance_spread"] = [{"net": lines[0]}]
        rep["warnings"] = [derive.LEG_SPREAD_WARNING + lines[0], "other warning"]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            raw = root / "raw.json"
            raw.write_text(json.dumps(rep))
            args = ["load", str(raw), "--report", "sim/pex/bitline-load/extract-report.json"]
            with contextlib.redirect_stdout(io.StringIO()):
                for flag, name in (("--slim-out", "slim"), ("--compact-out", "compact")):
                    derive.main([*args, "-o", str(root / f"{name}-load.json"), flag, str(root / f"{name}.json")])
            slim = json.loads((root / "slim.json").read_text())
            compact = json.loads((root / "compact.json").read_text())
            del slim["devices"], slim["nets"]
            self.assertEqual(compact, slim)
            self.assertEqual(list(compact), list(slim))

            # Both through the shared writer and its real provenance lint.
            for name, drop in (("slim", ["--drop", "devices", "--drop", "nets"]), ("compact", [])):
                subprocess.run(
                    [
                        sys.executable,
                        str(derive.REPO / "layout" / "reports" / "commit_report.py"),
                        "commit",
                        str(root / f"{name}.json"),
                        str(root / f"{name}-report.json"),
                        "--root",
                        str(derive.REPO),
                        "--work",
                        d,
                        *drop,
                    ],
                    check=True,
                )
            for suffix in ("load", "report"):
                self.assertEqual(
                    (root / f"compact-{suffix}.json").read_bytes(), (root / f"slim-{suffix}.json").read_bytes()
                )

    def test_invalid_scope_writes_neither_load_nor_slim(self):
        rep, _ = pex_report()
        rep["parasitics"]["nets"].pop(3)
        with tempfile.TemporaryDirectory() as d:
            raw, load, slim = (Path(d) / name for name in ("raw.json", "load.json", "slim.json"))
            raw.write_text(json.dumps(rep))
            with self.assertRaisesRegex(SystemExit, "the parasitic pass measured 257 nets"):
                derive.main(["load", str(raw), "--report", "report.json", "-o", str(load), "--slim-out", str(slim)])
            self.assertFalse(load.exists())
            self.assertFalse(slim.exists())
            with self.assertRaisesRegex(SystemExit, "the parasitic pass measured 257 nets"):
                derive.main(["load", str(raw), "--report", "report.json", "-o", str(load), "--compact-out", str(slim)])
            self.assertFalse(load.exists())
            self.assertFalse(slim.exists())

    def test_a_supply_name_on_a_bit_line_is_refused(self):
        rep, lines = pex_report()
        for d in rep["devices"]:
            d["nets"] = {t: "VDD" if net == lines[3] else net for t, net in d["nets"].items()}
        # The label moved off the rail, so the scoped pass no longer has the rail.
        nets = [n for n in rep["parasitics"]["nets"] if n["net"] != "VDD"]
        for n in nets:
            n["coupled"] = [
                {**c, "net": "VDD" if c["net"] == lines[3] else c["net"]} for c in n["coupled"] if c["net"] != "VDD"
            ]
            if n["net"] == lines[3]:
                n["net"] = "VDD"
        rep["parasitics"]["nets"] = nets
        with tempfile.TemporaryDirectory() as d:
            raw, request, load, slim = (Path(d) / f"{name}.json" for name in ("raw", "request", "load", "slim"))
            raw.write_text(json.dumps(rep))
            for args in (
                ["request", str(raw), "--gds", "a.gds", "--netlist-out", "a.spice", "-o", str(request)],
                ["load", str(raw), "--report", "report.json", "-o", str(load), "--slim-out", str(slim)],
            ):
                with self.assertRaises(SystemExit) as error:
                    derive.main(args)
                self.assertEqual(str(error.exception), "derive: supply names on bit lines: VDD")
            self.assertFalse(request.exists())
            self.assertFalse(load.exists())
            self.assertFalse(slim.exists())

    def test_per_net_sum_and_the_deck_value(self):
        rep, lines = pex_report()
        doc = derive_load(rep)
        rows = {n["net"]: n for n in doc["nets"]}
        self.assertEqual(len(rows), 256)
        edge, heavy, plain = rows[lines[0]], rows[lines[7]], rows[lines[8]]
        self.assertEqual(
            (edge["ground_ff"], edge["bit_line_coupling_ff"], edge["supply_coupling_ff"], edge["total_ff"]),
            (10.0, 0, 1.5, 11.5),
        )
        self.assertEqual(plain["total_ff"], 13.5)
        self.assertEqual(heavy["total_ff"], 14.5)
        self.assertEqual(doc["wire"]["deck_ff"], 14.5)
        self.assertEqual(doc["wire"]["deck_net"], lines[7])
        self.assertEqual(doc["wire"]["total_ff"]["min"], 11.5)
        self.assertEqual(doc["source"]["layout"], "layout/macro/sram_256x32.gds")
        self.assertEqual(doc["source"]["input_content_hash"], "sha256:00")
        j = doc["junction"]
        self.assertEqual((j["source_on_bit_line"]["bit_line_terminal"], j["source_on_bit_line"]["devices"]), ("S", 8192))
        self.assertEqual((j["drain_on_bit_line"]["bit_line_terminal"], j["drain_on_bit_line"]["devices"]), ("D", 8192))
        self.assertEqual(j["drain_on_bit_line"]["ad_um2"], 0.1684)
        self.assertEqual(j["drain_on_bit_line"]["as_um2"], 0.1022)

    def test_neighbour_classes_are_recorded(self):
        """Coupling to a line's own complement, or to a line of a column on
        the same column select, is reported as such: neither can be lumped to
        ground without saying so."""
        rep, lines = pex_report()
        nb = derive_load(rep)["wire"]["neighbours"]
        self.assertEqual((nb["column_selects"], nb["lines_per_column_select"]), (4, 64))
        self.assertEqual((nb["to_own_complement_ff_max"], nb["to_same_column_select_ff_max"]), (0.0, 0.0))
        rep["parasitics"]["nets"][4]["coupled"] += [
            {"net": lines[5], "capacitance_ff": 0.7},  # column 2's own BLB
            {"net": lines[12], "capacitance_ff": 0.4},  # column 6, also on select 2
            {"net": lines[6], "capacitance_ff": 0.9},  # column 3, select 3
        ]
        nb = derive_load(rep)["wire"]["neighbours"]
        self.assertEqual((nb["to_own_complement_ff_max"], nb["to_same_column_select_ff_max"]), (0.7, 1.1))

    def test_repeated_partners_keep_the_ordered_sum_for_each_class(self):
        rep, lines = pex_report()
        caps = [1e16, 1.0, 1.0]
        rep["parasitics"]["nets"][0]["coupled"] = [
            {"net": partner, "capacitance_ff": cap} for cap in caps for partner in (lines[1], "VDD")
        ]
        doc = derive_load(rep)
        row = doc["nets"][0]
        neighbours = doc["wire"]["neighbours"]
        expected = sum(caps)
        self.assertEqual(row["bit_line_coupling_ff"], expected)
        self.assertEqual(row["supply_coupling_ff"], expected)
        self.assertEqual(neighbours["to_own_complement_ff_max"], expected)
        self.assertEqual(neighbours["to_same_column_select_ff_max"], expected)

    def test_lines_that_do_not_pair_or_group_are_refused(self):
        rep, _ = pex_report()
        rep["devices"].append(access("$stray", "VSS", "\\$q9_0", w=0.36, g="\\$q4_0"))
        with self.assertRaises(SystemExit):
            derive_load(rep)
        rep, _ = pex_report()
        rep["devices"] = [d for d in rep["devices"] if d["name"] not in ("$pc3", "$mux3")]
        with self.assertRaises(SystemExit):
            derive_load(rep)
        rep, _ = pex_report()
        next(d for d in rep["devices"] if d["name"] == "$pc3")["nets"]["g"] = "\\$csel0"
        with self.assertRaises(SystemExit):
            derive_load(rep)

    def test_a_pass_that_measured_other_nets_is_refused(self):
        """The net names are the run's own: a table of bit lines the run did
        not measure, or of nets that are not its bit lines, is not written."""
        rep, _ = pex_report()
        rep["parasitics"]["nets"].pop(3)
        with self.assertRaises(SystemExit):
            derive_load(rep)
        rep, _ = pex_report()
        rep["parasitics"]["nets"] = [n for n in rep["parasitics"]["nets"] if n["net"] != "VDD"]
        with self.assertRaises(SystemExit):
            derive_load(rep)
        rep, _ = pex_report()
        rep["parasitics"]["nets"].append({"net": "wl", "net_id": 5000, "capacitance_ff": 1.0, "coupled": []})
        with self.assertRaises(SystemExit):
            derive_load(rep)

    def test_coupling_to_an_unscoped_net_is_refused(self):
        rep, lines = pex_report()
        rep["parasitics"]["nets"][5]["coupled"] += [
            {"net": "wl", "capacitance_ff": 0.3},
            {"net": "addr", "capacitance_ff": 0.2},
        ]
        with self.assertRaises(SystemExit) as error:
            derive_load(rep)
        self.assertEqual(str(error.exception), f"derive: {lines[5]} couples to a net outside the scoped set: wl")

    def test_a_pass_without_lateral_coupling_is_refused(self):
        rep, _ = pex_report()
        rep["parasitics"]["lateral_coupling"] = "skipped"
        with self.assertRaises(SystemExit):
            derive_load(rep)

    def test_a_layout_outside_the_repository_is_refused(self):
        rep, _ = pex_report()
        rep["file"] = {"path": "/nonexistent/elsewhere/sram_256x32.gds"}
        with self.assertRaises(SystemExit):
            derive_load(rep)


class GradeTest(unittest.TestCase):
    def assert_q0_op3_unmeasured(self, c):
        rep = {"corners": [c]}
        code, lines = grade(rep, subset=True)
        self.assertEqual(code, 2)
        self.assertIn("OPEN (words_bad=0 unmeasured_bits=1 undefined_bits=0)", lines[0])
        self.assertIn("sampled bits = 223: a 1 read as 0 in 0, a 0 read as 1 in 0", lines[2])
        row, = bl.grade_report(rep, subset=True)
        self.assertIn("op3 (1 unmeasured, 0 undefined)", bl._word_summary(row["read"]))
        # the verdict's own mask names the bit the tally leaves out
        self.assertEqual((row["read"][0]["unknown_bits"], row["read"][0]["unmeasured_bits"]), (1 << 0, 1))

    def test_only_the_requested_q_probe_name_supplies_a_bit(self):
        for alias in ("q00_op3", "q0_op03", None):
            with self.subTest(alias=alias):
                c = corner("tt", 3.3, 25)
                next(m for m in c["measurements"] if m["name"] == "q0_op3")["name"] = alias
                self.assert_q0_op3_unmeasured(c)

    def test_alias_cannot_hide_a_measured_wrong_q_bit(self):
        c = corner("tt", 3.3, 25, words={3: 0xDEADBEEE})
        c["measurements"].append({"name": "q00_op3", "value": 3.3})
        rep = {"corners": [c]}
        code, lines = grade(rep, subset=True)
        self.assertEqual(code, 1)
        self.assertIn("FAIL (words_bad=1 unmeasured_bits=0 undefined_bits=0)", lines[0])
        self.assertIn("sampled bits = 224: a 1 read as 0 in 1, a 0 read as 1 in 0", lines[2])
        row, = bl.grade_report(rep, subset=True)
        self.assertEqual((row["read"][0]["got"], row["read"][0]["unknown_bits"]), (0xDEADBEEE, 0))

    def test_duplicate_q_probe_is_unmeasured_in_either_order(self):
        for first, second in ((0.0, 3.3), (3.3, 0.0), (3.3, 3.3), (None, 3.3), (3.3, None)):
            with self.subTest(first=first, second=second):
                c = corner("tt", 3.3, 25)
                set_meas(c, "q0_op3", first)
                c["measurements"].append({"name": "q0_op3", "value": second})
                self.assert_q0_op3_unmeasured(c)

    def test_unusable_q_probe_is_unmeasured(self):
        for value in (10**400, "1e400", "NaN", "-Infinity", "invalid", True):
            with self.subTest(value=value):
                c = corner("tt", 3.3, 25)
                set_meas(c, "q0_op3", value)
                self.assert_q0_op3_unmeasured(c)

    def test_full_well_formed_report_passes_and_names_the_minimum(self):
        rep = full_report()
        set_meas(rep["corners"][7], "dbl4_op6", 0.123 if smoke.OPS[6][6] >> 4 & 1 else -0.123)
        code, lines = grade(rep)
        self.assertEqual(code, 0)
        # per corner: its word line and its read-path line; then the three rollups
        self.assertEqual(len(lines), 27 * 2 + 3)
        self.assertEqual(lines[-1], "RESULT: smoke = PASS over 27 corners")
        sampled = 27 * 32 * sum(o[6] is not None for o in smoke.OPS)
        self.assertEqual(lines[-3], f"RESULT: sampled bits = {sampled}: a 1 read as 0 in 0, a 0 read as 1 in 0")
        label = rep["corners"][7]["corner_id"]
        self.assertIn(f"differential minimum = 123.0 mV at {label} ", lines[-2])
        self.assertIn("op6 [read A7 after mask] bit 4", lines[-2])
        self.assertIn("recorded, not graded", lines[-2])
        self.assertIn("diff_read1_min=250.0mV", lines[0])
        self.assertIn("diff_read0_min=250.0mV", lines[0])

    def test_differential_is_signed_towards_the_data(self):
        """A pair split the wrong way is negative for either polarity."""
        for bit_value in (1, 0):
            op = 3
            bit = next(b for b in range(32) if (smoke.OPS[op][6] >> b & 1) == bit_value)
            rep = full_report()
            set_meas(rep["corners"][0], f"dbl{bit}_op{op}", -0.04 if bit_value else 0.04)
            d = bl.grade_diff(bl.measurement_values(rep["corners"][0]))
            self.assertEqual(d[f"read{bit_value}"], (-0.04, op, bit))
            self.assertAlmostEqual(d[f"read{1 - bit_value}"][0], DIFF)
            code, lines = grade(rep)
            self.assertEqual(code, 0, "the differential is recorded, not graded")
            self.assertIn("differential minimum = -40.0 mV", lines[-2])

    def test_wrong_word_fails_and_keeps_the_differential(self):
        rep = full_report()
        rep["corners"][2] = corner("ff", 3.63, -40, words={3: 0xDEADBEEE})
        label = rep["corners"][2]["corner_id"]
        code, lines = grade(rep)
        self.assertEqual(code, 1)
        row = line_for(lines, label)
        self.assertIn(" FAIL (words_bad=1 ", row)
        self.assertIn("diff_read1_min=250.0mV", row)
        self.assertEqual(lines[-1], "RESULT: smoke = FAIL over 27 corners")
        # DEADBEEF read as DEADBEEE: one 1 read as 0, at this corner only
        self.assertTrue(lines[-3].endswith(": a 1 read as 0 in 1, a 0 read as 1 in 0"))

    def test_words_read_names_the_direction_of_every_wrong_bit(self):
        c = corner("ss", 2.97, -40, words={3: 0xFFFFFFFF, 4: 0x12345670})
        rows = klt_bench.ops_words(c, smoke.OPS)
        got = bl.words_read(rows)
        self.assertEqual(set(got), {"sampled", "one_as_zero", "zero_as_one"})
        first = rows[0]
        self.assertEqual(
            (first["op"], first["expected"], first["got"], first["undefined_bits"], first["unmeasured_bits"], first["unknown_bits"]),
            (3, 0xDEADBEEF, 0xFFFFFFFF, 0, 0, 0),
        )
        self.assertEqual(got["sampled"], 32 * len(rows))
        self.assertEqual(got["zero_as_one"], 32 - bin(0xDEADBEEF).count("1"))
        self.assertEqual(got["one_as_zero"], 1)
        # a bit without a value is in neither count, and not in `sampled`
        set_meas(c, "q3_op4", None)
        rows = klt_bench.ops_words(c, smoke.OPS)
        self.assertEqual((rows[1]["unknown_bits"], rows[1]["unmeasured_bits"]), (1 << 3, 1))
        got = bl.words_read(rows)
        self.assertEqual((got["sampled"], got["one_as_zero"]), (32 * len(rows) - 1, 0))
        # a measured bit is counted as it digitised, defined or not
        set_meas(c, "q3_op4", 2.97 / 2)
        rows = klt_bench.ops_words(c, smoke.OPS)
        self.assertEqual((rows[1]["unknown_bits"], rows[1]["undefined_bits"]), (0, 1))
        got = bl.words_read(rows)
        self.assertEqual((got["sampled"], got["one_as_zero"]), (32 * len(rows), 1))

    def test_absent_corner_is_written_as_uncollected(self):
        rep = full_report()
        gone = rep["corners"].pop(11)["corner_id"]
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        row = line_for(lines, gone)
        self.assertIn(" OPEN (uncollected: corner absent from the report) differential uncollected", row)
        self.assertEqual(lines[-1], "RESULT: smoke = OPEN over 27 corners")

    def test_repeated_corner_is_not_graded(self):
        rep = full_report()
        rep["corners"].append(copy.deepcopy(rep["corners"][0]))
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        self.assertIn("uncollected: corner carried 2 times", line_for(lines, rep["corners"][0]["corner_id"]))

    def test_off_matrix_corner_is_a_row(self):
        rep = full_report()
        rep["corners"].append(corner("tt", 3.0, 25))
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        self.assertIn("corner outside the ratified matrix", line_for(lines, "tt/3.000V/25C"))
        self.assertEqual(lines[-1], "RESULT: smoke = OPEN over 28 corners")

    def test_shuffled_duplicates_merge_to_one_row_per_key_off_grid_last(self):
        ratified = full_report()["corners"]
        high, low = corner("tt", 3.3, 25.75), corner("tt", 3.0, 25)
        rep = {"corners": [high, ratified[5], low, ratified[2], high, ratified[5], low]}
        off = [klt_bench.corner_key(c) for c in (high, low)]
        for subset, keys in (
            (False, klt_bench.matrix_keys()),
            (True, [klt_bench.matrix_keys()[i] for i in (2, 5)]),
        ):
            with self.subTest(subset=subset):
                labels = [klt_bench.report_label(*key) for key in keys + off]
                self.assertEqual([r["label"] for r in bl.grade_report(rep, subset=subset)], labels)

    def test_missing_probe_leaves_the_words_graded_and_the_differential_uncollected(self):
        rep = full_report()
        set_meas(rep["corners"][5], "dbl9_op7", None)
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        row = line_for(lines, rep["corners"][5]["corner_id"])
        self.assertIn(" PASS (", row)
        self.assertIn("differential uncollected (1 probes without a value)", row)

    def test_s_en_crossing_outside_its_cycle_discards_that_reads_probes(self):
        for t in (None, smoke.edge(4) * 1e-9 + 1e-9):  # no value / the next cycle's crossing
            rep = full_report()
            set_meas(rep["corners"][5], "t_sen_op3", t)
            d = bl.grade_diff(bl.measurement_values(rep["corners"][5]))
            self.assertFalse(d["collected"])
            self.assertEqual(d["missing"], 33)
            self.assertNotIn(3, d["t_sen"])
            self.assertEqual(grade(rep)[0], 2)

    def test_repeated_measurement_name_is_unmeasured(self):
        rep = full_report()
        c = rep["corners"][0]
        c["measurements"].append({"name": "dbl0_op3", "value": 0.9})
        c["measurements"].append({"name": "dbl0_op3", "value": 0.8})
        d = bl.grade_diff(bl.measurement_values(c))
        self.assertEqual(d["missing"], 1)

    def test_null_first_duplicate_cannot_supply_a_differential(self):
        c = corner("tt", 3.3, 25)
        c["measurements"].insert(0, {"name": "dbl0_op3", "value": None})
        code, lines = grade({"corners": [c]}, subset=True)
        self.assertEqual(code, 2)
        self.assertIn("differential uncollected (1 probes without a value)", lines[0])

    def test_unusable_differentials_are_uncollected(self):
        for value in ("NaN", "Infinity", "-Infinity", "invalid", False):
            with self.subTest(value=value):
                c = corner("tt", 3.3, 25)
                set_meas(c, "dbl0_op3", value)
                code, lines = grade({"corners": [c]}, subset=True)
                self.assertEqual(code, 2)
                self.assertIn("differential uncollected (1 probes without a value)", lines[0])

    def test_s_en_time_is_relative_to_the_cycles_own_edge(self):
        d = bl.grade_diff(bl.measurement_values(corner("tt", 3.3, 25)))
        self.assertEqual(sorted(d["t_sen"]), [3, 4, 6, 7, 9])
        for t in d["t_sen"].values():
            self.assertAlmostEqual(t, T_SEN)

    def test_subset_grades_only_the_corners_carried(self):
        rep = {"corners": [corner("tt", 3.3, 25)]}
        code, lines = grade(rep, subset=True)
        self.assertEqual(code, 0)
        self.assertEqual(lines[-1], "RESULT: smoke = PASS over 1 corners")
        self.assertEqual(grade(rep)[0], 2)

    def test_empty_report_is_open(self):
        code, lines = grade({"corners": []})
        self.assertEqual(code, 2)
        self.assertEqual(len(lines), 27 + 1)

    def test_empty_subset_is_open(self):
        for rep in ({}, {"corners": []}):
            with self.subTest(rep=rep):
                code, lines = grade(rep, subset=True)
                self.assertEqual(code, 2)
                self.assertEqual(lines[-1], "RESULT: smoke = OPEN over 0 corners")


class GradePathTest(unittest.TestCase):
    """#869: the read path from the latch inputs to the `Q` flop's strobe."""

    def half(self, c, op, bit, side, after_sen=T_HALF):
        """Set one half-VDD crossing `after_sen` after the read's `s_en`."""
        set_meas(c, f"thalf{side}{bit}_op{op}", smoke.edge(op) * 1e-9 + T_SEN + after_sen)

    def never(self, c, op, bit, side):
        set_meas(c, f"thalf{side}{bit}_op{op}", None)
        for m in c["measurements"]:
            if m["name"] == f"thalf{side}{bit}_op{op}":
                m["status"] = "not_reached"

    def test_well_formed_corner_has_every_probed_bit_read_on_time(self):
        p = grade_read_path(corner("tt", 3.3, 25))
        self.assertTrue(p["collected"])
        self.assertEqual(p["missing"], 0)
        self.assertEqual(sorted(p["reads"]), [3, 4, 6, 7, 9])
        for r in p["reads"].values():
            self.assertAlmostEqual(r["t"]["t_qclk"] - r["t"]["t_sen"], T_QCLK - T_SEN)
            self.assertAlmostEqual(r["t"]["t_sen"] - r["t"]["t_wlen"], T_SEN - T_WLEN)
            self.assertAlmostEqual(r["t"]["t_wlenf"] - r["t"]["t_sen"], T_WLENF - T_SEN)
            self.assertEqual(len(r["bits"]), 32)
        # bits 0 and 4: five bit-reads of each polarity over the five reads
        on_time = {"on_time": 5, "late": 0, "never": 0, "wrong": 0}
        self.assertEqual(p["counts"], {0: on_time, 1: on_time})
        # all 32 bits: the low-going side is below half of VDD at q_clk in every one of the
        # 160 bit-reads (108 of a stored 1, 52 of a stored 0, per the five read words)
        self.assertEqual(p["above_half"], {0: 0, 1: 0})
        self.assertEqual(p["below_half"], {0: 52, 1: 108})

    def test_the_low_going_side_follows_the_stored_bit(self):
        c = corner("tt", 3.3, 25)
        p = grade_read_path(c)
        op3, op4 = p["reads"][3]["bits"], p["reads"][4]["bits"]
        self.assertEqual((op3[0]["low"], op3[4]["low"], op4[0]["low"], op4[4]["low"]), ("mblb", "mbl", "mbl", "mblb"))
        self.assertLess(op3[0]["low_at_qclk"], 0.5 * 3.3)
        self.assertGreater(bl.measurement_values(c)["high0_qclk_op3"], 0.5 * 3.3)
        # a bit outside LATCH_BITS has no half-VDD crossing probe
        self.assertIsNone(op3[5]["half"])
        self.assertAlmostEqual(op3[4]["half"]["mbl"], T_HALF)
        self.assertIsNone(op3[4]["half"]["mblb"])  # the other side never fell: recorded, not missing

    def test_latch_differential_at_s_en_is_signed_towards_the_data_and_beside_the_bit_line(self):
        c = corner("tt", 3.3, 25)
        vals = bl.measurement_values(c)
        p = grade_read_path(c)
        self.assertEqual(sorted(p["reads"]), [3, 4, 6, 7, 9])
        for op, read in p["reads"].items():
            sampled = [bit for bit, row in read["bits"].items() if row["sen"] is not None]
            self.assertEqual(sorted(sampled), [0, 4])
            for bit in sampled:
                row = read["bits"][bit]
                signed, mbl, mblb = row["sen"]
                data = smoke.OPS[op][6] >> bit & 1
                self.assertAlmostEqual(signed, LATCH_DIFF)
                self.assertEqual((mbl, mblb), (vals[f"mbl{bit}_sen_op{op}"], vals[f"mblb{bit}_sen_op{op}"]))
                self.assertEqual(mbl > mblb, bool(data))

                end = row["end"]
                end_diff = end["mbl"] - end["mblb"]
                self.assertAlmostEqual(end_diff if data else -end_diff, 3.3 - 0.02 * 3.3)
        d = bl.grade_diff(vals)
        self.assertAlmostEqual(d["read1"][0], DIFF)

    def test_a_crossing_the_cycle_never_reaches_is_recorded_not_uncollected(self):
        c = corner("ss", 2.97, -40, words={i: 0xFFFFFFFF for i, o in enumerate(smoke.OPS) if o[6] is not None})
        for i, o in bl.read_ops():
            for b in bl.LATCH_BITS:
                if not o[6] >> b & 1:
                    self.never(c, i, b, "mbl")
        p = grade_read_path(c)
        self.assertTrue(p["collected"])
        self.assertEqual(p["counts"][0], {"on_time": 0, "late": 0, "never": 5, "wrong": 0})
        self.assertEqual(p["counts"][1], {"on_time": 5, "late": 0, "never": 0, "wrong": 0})
        self.assertEqual(p["above_half"], {0: 0, 1: 0})  # the q_clk values are the synthetic corner's own
        code, lines = grade({"corners": [c]}, subset=True)
        self.assertEqual(code, 1)  # the words are all ones: FAIL; the read path is recorded, not graded
        self.assertIn("readpath ", lines[1])

    def test_not_reached_status_accounts_for_a_half_crossing_without_a_value_key(self):
        c = corner("tt", 3.3, 25)
        expected = grade_read_path(c)
        probe = next(m for m in c["measurements"] if m["name"] == "thalfmblb4_op3")
        self.assertEqual(probe["status"], "not_reached")
        del probe["value"]
        self.assertEqual(grade_read_path(c), expected)

    def test_a_low_side_crossing_after_q_clk_is_late(self):
        c = corner("tt", 3.3, 25)
        self.half(c, 3, 4, "mbl", after_sen=T_QCLK - T_SEN + 0.3e-9)
        p = grade_read_path(c)
        self.assertEqual(p["counts"][0], {"on_time": 4, "late": 1, "never": 0, "wrong": 0})

    def test_a_crossing_exactly_at_q_clk_is_on_time(self):
        c = corner("tt", 3.3, 25)
        set_meas(c, "thalfmbl4_op3", smoke.edge(3) * 1e-9 + T_QCLK)
        self.assertEqual(grade_read_path(c)["counts"][0]["on_time"], 5)

    def test_the_other_side_falling_first_is_wrong(self):
        for low_after in (None, 0.8e-9):
            with self.subTest(low_after=low_after):
                c = corner("tt", 3.3, 25)
                if low_after is None:
                    self.never(c, 3, 4, "mbl")
                else:
                    self.half(c, 3, 4, "mbl", after_sen=low_after)
                self.half(c, 3, 4, "mblb", after_sen=0.2e-9)
                p = grade_read_path(c)
                self.assertEqual(p["counts"][0], {"on_time": 4, "late": 0, "never": 0, "wrong": 1})

    def test_the_low_side_first_stays_on_time_however_the_other_side_ends(self):
        c = corner("tt", 3.3, 25)
        self.half(c, 3, 4, "mblb", after_sen=1.0e-9)  # the other side falls after q_clk, later than mbl
        self.assertEqual(grade_read_path(c)["counts"][0]["on_time"], 5)

    def test_a_half_crossing_before_s_en_is_uncollected(self):
        c = corner("tt", 3.3, 25)
        self.half(c, 3, 4, "mbl", after_sen=-0.1e-9)
        p = grade_read_path(c)
        self.assertFalse(p["collected"])
        self.assertEqual(p["missing"], 1)
        self.assertEqual(p["counts"][0], {"on_time": 4, "late": 0, "never": 0, "wrong": 0})
        self.assertIsNone(p["reads"][3]["bits"][4]["sen"])
        self.assertEqual(grade({"corners": [c]}, subset=True)[0], 2)

    def test_a_half_crossing_outside_its_cycle_is_uncollected(self):
        c = corner("tt", 3.3, 25)
        set_meas(c, "thalfmbl4_op3", smoke.edge(4) * 1e-9 + T_SEN + T_HALF)
        self.assertFalse(grade_read_path(c)["collected"])

    def test_an_errored_half_crossing_is_not_never(self):
        c = corner("tt", 3.3, 25)
        set_meas(c, "thalfmbl4_op3", None)
        for m in c["measurements"]:
            if m["name"] == "thalfmbl4_op3":
                m["status"] = "error"
        p = grade_read_path(c)
        self.assertFalse(p["collected"])
        self.assertEqual(p["counts"][0]["never"], 0)

    def test_a_repeated_half_crossing_is_uncollected_in_either_order(self):
        later = {"name": "thalfmblb4_op3", "value": 1.0}
        for first, second in ((unreached("thalfmblb4_op3"), later), (later, unreached("thalfmblb4_op3"))):
            with self.subTest(first=first):
                c = corner("tt", 3.3, 25)
                c["measurements"] = [m for m in c["measurements"] if m["name"] != "thalfmblb4_op3"]
                c["measurements"] += [first, second]
                self.assertFalse(grade_read_path(c)["collected"])

    def test_a_missing_probe_is_uncollected_and_never_a_class(self):
        c = corner("tt", 3.3, 25)
        c["measurements"] = [m for m in c["measurements"] if m["name"] != "thalfmbl4_op3"]
        p = grade_read_path(c)
        self.assertFalse(p["collected"])
        self.assertEqual(p["missing"], 1)
        self.assertEqual(p["counts"][0], {"on_time": 4, "late": 0, "never": 0, "wrong": 0})

    def test_a_missing_latch_node_value_is_uncollected(self):
        for name in ("low5_qclk_op3", "high4_qclk_op3", "mbl0_sen_op4", "mblb4_end_op7"):
            with self.subTest(name=name):
                c = corner("tt", 3.3, 25)
                set_meas(c, name, None)
                p = grade_read_path(c)
                self.assertFalse(p["collected"])
                self.assertEqual(p["missing"], 1)
                self.assertEqual(grade({"corners": [c]}, subset=True)[0], 2)

    def test_a_control_crossing_out_of_order_or_out_of_cycle_drops_its_read(self):
        for name, value in (
            ("t_qclk_op3", smoke.edge(3) * 1e-9 + T_SEN - 0.1e-9),  # q_clk before s_en
            ("t_wlen_op3", smoke.edge(3) * 1e-9 + T_SEN + 0.1e-9),  # s_en before wl_en
            ("t_wlenf_op3", smoke.edge(3) * 1e-9 + T_QCLK - 0.1e-9),  # wl_en falls before q_clk
            ("t_qclk_op4", smoke.edge(5) * 1e-9 + T_QCLK),  # the next cycle's crossing
            ("t_qclk_op4", None),
        ):
            with self.subTest(name=name, value=value):
                c = corner("tt", 3.3, 25)
                set_meas(c, name, value)
                p = grade_read_path(c)
                self.assertFalse(p["collected"])
                self.assertNotIn(3 if name.endswith("op3") else 4, p["reads"])
                # the read's whole set: 3 crossings + 32 stored-bit sides + 2 bits x 7 probes
                self.assertEqual(p["missing"], 3 + 32 + 14)
                self.assertEqual(grade({"corners": [c]}, subset=True)[0], 2)

    def test_read_path_line_sums_a_corner_without_grading_it(self):
        c = corner("ss", 2.97, -40)
        self.half(c, 3, 4, "mbl", after_sen=1.5e-9)
        self.never(c, 4, 0, "mbl")
        set_meas(c, "low8_qclk_op3", 0.6 * 2.97)  # a stored 0 whose side is still above half of VDD
        row, = bl.grade_report({"corners": [c]}, subset=True)
        line = bl.path_line(row["label"], row["path"])
        self.assertTrue(line.startswith(f"RESULT: {row['label']} readpath "), line)
        self.assertIn("sen_qclk=0.700..0.700ns", line)
        self.assertIn("wlen_sen=1.000..1.000ns", line)
        self.assertIn("sen_rise_wlen_fall=2.300..2.300ns", line)
        self.assertIn("read0: on_time=3 late=1 never=1 wrong=0", line)
        self.assertIn("read1: on_time=5 late=0 never=0 wrong=0", line)
        self.assertIn("low side at q_clk above half: read0 1 of 52, read1 0 of 108", line)
        self.assertIn("half-VDD after s_en (bits 0, 4): read0 0.400..1.500ns never=1, read1 0.400..0.400ns never=0", line)
        self.assertIn("recorded, not graded", line)
        self.assertNotIn(" FAIL", line)

    def test_uncollected_read_path_is_said_so(self):
        c = corner("tt", 3.3, 25)
        set_meas(c, "t_qclk_op3", None)
        row, = bl.grade_report({"corners": [c]}, subset=True)
        self.assertEqual(bl.path_line(row["label"], row["path"]), f"RESULT: {row['label']} readpath uncollected (49 probes without a value)")

    def test_path_without_a_corner_is_uncollected(self):
        rows = bl.grade_report({"corners": []}, subset=True)
        self.assertEqual(rows, [])


class CommittedReportsTest(unittest.TestCase):
    """The committed reports of record 20261221-175221-518770e, regraded: the
    27-corner sweep at the layout-derived load fails with every wrong bit a 0
    read as 1, and both 20 fF controls pass -- the reading #869 starts from."""

    FAIL = " FAIL (words_bad=7 unmeasured_bits=0 undefined_bits=0) "

    def test_the_sweep_fails_with_every_wrong_bit_a_zero_read_as_one(self):
        code, lines = grade(ARCHIVED)
        self.assertEqual(code, 1)
        self.assertEqual(len(lines), 27 + 3)
        for line, (p, t, v) in zip(lines[:27], cm.corners()):
            self.assertIn(bl.report_label(p, v, t) + self.FAIL, line)
        self.assertEqual(lines[27], "RESULT: sampled bits = 6048: a 1 read as 0 in 0, a 0 read as 1 in 2400")
        self.assertEqual(lines[28], "RESULT: differential minimum = 243.3 mV at ss/2.970V/-40C (read of a 1, op3 [read A7] bit 0); recorded, not graded")
        self.assertEqual(lines[29], "RESULT: smoke = FAIL over 27 corners")

    def test_both_controls_pass_as_subsets(self):
        for control in CONTROLS:
            with self.subTest(control=control.parent.name):
                code, lines = grade(control, subset=True)
                self.assertEqual(code, 0)
                self.assertEqual(
                    lines,
                    [
                        "RESULT: tt/3.300V/25C PASS (words_bad=0 unmeasured_bits=0 undefined_bits=0) diff_read1_min=519.7mV (op9 bit 0) diff_read0_min=563.8mV (op9 bit 4)",
                        "RESULT: sampled bits = 224: a 1 read as 0 in 0, a 0 read as 1 in 0",
                        "RESULT: differential minimum = 519.7 mV at tt/3.300V/25C (read of a 1, op9 [read A7 after idle] bit 0); recorded, not graded",
                        "RESULT: smoke = PASS over 1 corners",
                    ],
                )


class SingleReconstructionTest(unittest.TestCase):
    """Each admitted corner has one scalar index and one reconstruction per sampled word."""

    MATRIX = [bl.report_label(*key) for key in klt_bench.matrix_keys()]

    def assert_grading_calls(self, report, expected_corners, grader=bl.check_klt, **flags):
        with tempfile.TemporaryDirectory() as d:
            if isinstance(report, dict):
                path = Path(d) / "klt-sim-report.json"
                path.write_text(json.dumps(report))
            else:
                path = report
            with (
                patch.object(klt_bench, "measurement_values", wraps=klt_bench.measurement_values) as index,
                patch.object(bl, "measurement_values", index),
                patch.object(klt_bench, "_decode_word", wraps=klt_bench._decode_word) as decode,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                grader(str(path), **flags)
        self.assertCountEqual([call.args[0]["corner_id"] for call in index.call_args_list], expected_corners)
        self.assertEqual(decode.call_count, len(expected_corners) * len(SAMPLED))

    def test_only_its_consumers_grade_each_diagnostic(self):
        rep = full_report()
        n = len(self.MATRIX)
        for grader, diffs, declared, graded in ((bl.table, n, 0, 0), (bl.check_klt, n, 1, n), (bl.path_table, 0, 1, n)):
            with (
                self.subTest(grader=grader.__name__),
                patch.object(bl, "grade_diff", wraps=bl.grade_diff) as diff,
                patch.object(bl, "declares_path", wraps=bl.declares_path) as declares,
                patch.object(bl, "grade_path", wraps=bl.grade_path) as path,
            ):
                self.assert_grading_calls(rep, self.MATRIX, grader=grader)
                self.assertEqual((diff.call_count, declares.call_count, path.call_count), (diffs, declared, graded))

    def test_the_read_path_takes_its_statuses_from_the_scalar_pass(self):
        rep = full_report()
        legacy = full_report()
        names = {m["name"] for m in bl.path_probes()}
        for c in legacy["corners"]:
            c["measurements"] = [m for m in c["measurements"] if m["name"] not in names]
        cases = (
            ("graded", rep, bl.check_klt, True),
            ("graded", rep, bl.path_table, True),
            ("not graded by the caller", rep, bl.table, False),
            ("not declared", legacy, bl.check_klt, False),
            ("not declared", legacy, bl.path_table, False),
        )
        for why, report, grader, requested in cases:
            with (
                self.subTest(why=why, grader=grader.__name__),
                tempfile.TemporaryDirectory() as d,
                patch.object(bl, "measurement_values", wraps=klt_bench.measurement_values) as index,
                patch.object(bl, "grade_path", wraps=bl.grade_path) as path,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                file = Path(d) / "klt-sim-report.json"
                file.write_text(json.dumps(report))
                grader(str(file))
                collected = [call.kwargs.get("not_reached") for call in index.call_args_list]
                self.assertEqual(len(collected), len(self.MATRIX))
                if requested:
                    self.assertEqual([id(call.args[2]) for call in path.call_args_list], [id(s) for s in collected])
                    self.assertTrue(all(collected))
                else:
                    self.assertEqual(collected, [None] * len(self.MATRIX))
                    path.assert_not_called()

    def test_each_sampled_word_is_rebuilt_once_whatever_the_corner(self):
        rep = full_report()
        rep["corners"][3]["measurements"] = []  # nothing measured: still its seven rows
        set_meas(rep["corners"][4], "q0_op3", None)  # an OPEN corner
        c = rep["corners"][5]  # a FAIL corner, on its own axes
        rep["corners"][5] = corner(c["process"], c["supply_v"]["vvdd"], c["temperature_c"], words={3: 0xDEADBEEE})
        self.assertEqual({r["words"] for r in bl.grade_report(rep)}, {"PASS", "OPEN", "FAIL"})
        for subset in (False, True):
            with self.subTest(subset=subset):
                self.assert_grading_calls(rep, self.MATRIX, subset=subset)
        for grader in (bl.table, bl.path_table):
            with self.subTest(grader=grader.__name__):
                self.assert_grading_calls(rep, self.MATRIX, grader=grader)

    def test_only_uniquely_present_ratified_corners_are_indexed(self):
        kept = corner("tt", 3.3, 25)
        repeated = corner("ss", 2.97, -40)
        rep = {"corners": [kept, repeated, repeated, corner("tt", 3.0, 25)]}
        self.assert_grading_calls(rep, [kept["corner_id"]])

    def test_the_committed_sweep_is_rebuilt_once_too(self):
        for grader in (bl.check_klt, bl.table, bl.path_table):
            with self.subTest(grader=grader.__name__):
                self.assert_grading_calls(ARCHIVED, self.MATRIX, grader=grader)

    def test_the_committed_controls_are_rebuilt_once_too(self):
        for control in CONTROLS:
            with self.subTest(control=control.parent.name):
                self.assert_grading_calls(control, ["tt/3.300V/25C"], subset=True)


class TableTest(unittest.TestCase):
    def render(self, rep):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r.json"
            path.write_text(json.dumps(rep))
            return bl.table(str(path)).splitlines()

    def test_27_rows_in_matrix_order_with_both_polarities(self):
        rows = self.render(full_report())
        self.assertEqual(rows[0], "| " + " | ".join(bl.TABLE_HEAD) + " |")
        self.assertEqual(len(rows), 2 + 27)
        labels = [r.split("|")[1].strip().strip("`") for r in rows[2:]]
        self.assertEqual(labels, [bl.report_label(p, v, t) for p, t, v in cm.corners()])
        self.assertTrue(all(r.count("|") == len(bl.TABLE_HEAD) + 1 for r in rows))
        self.assertIn("| PASS | 250.0 (op", rows[2])
        self.assertIn("| 6.20..6.20 | as expected |", rows[2])

    def test_a_failing_corner_shows_the_words_it_read(self):
        rep = full_report()
        every = {i: 0xFFFFFFFF for i, o in enumerate(smoke.OPS) if o[6] is not None}
        rep["corners"][0] = corner("ff", 2.97, -40, words={**every, 3: 0xDEBDFEFF})
        rows = self.render(rep)
        self.assertTrue(rows[2].endswith(f"| DEBDFEFF FFFFFFFF x{len(every) - 1} |"), rows[2])
        self.assertIn("| FAIL (words_bad=", rows[2])

    def test_shared_fail_verdict_lists_even_matching_words(self):
        c = corner("tt", 3.3, 25)
        verdict = {"status": "FAIL", "words_bad": 1, "unmeasured_bits": 0, "undefined_bits": 0}
        with patch.object(bl, "grade_ops_words", return_value=verdict):
            row = next(r for r in self.render({"corners": [c]}) if c["corner_id"] in r)
        self.assertIn("| FAIL (", row)
        self.assertTrue(row.endswith("| DEADBEEF 12345678 x2 FFFFBEEF 12345678 x2 FFFFBEEF |"), row)

    def render_path(self, rep):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "r.json"
            path.write_text(json.dumps(rep))
            return bl.path_table(str(path)).splitlines()

    def test_only_the_summary_tallies_and_once_over_the_campaign(self):
        rep = full_report()
        with mock.patch.object(bl, "words_read", wraps=bl.words_read) as tally:
            self.render(rep)
            self.render_path(rep)
        tally.assert_not_called()
        passed = []

        def count(words):
            passed.extend(words)
            return {"sampled": 0, "one_as_zero": 0, "zero_as_one": 0}

        with mock.patch.object(bl, "words_read", side_effect=count) as tally:
            grade(rep)
        tally.assert_called_once()
        self.assertEqual(len(passed), 27 * sum(o[6] is not None for o in smoke.OPS))

    def test_path_table_27_rows_in_matrix_order(self):
        rows = self.render_path(full_report())
        self.assertEqual(rows[0], "| " + " | ".join(bl.PATH_TABLE_HEAD) + " |")
        self.assertEqual(len(rows), 2 + 27)
        self.assertTrue(all(r.count("|") == len(bl.PATH_TABLE_HEAD) + 1 for r in rows))
        label = bl.report_label("tt", 3.3, 25)
        row, = [r for r in rows if r.startswith(f"| `{label}` |")]
        self.assertTrue(row.startswith(f"| `{label}` | PASS | 1.000..1.000ns | 0.700..0.700ns | 2.300..2.300ns | "), row)
        self.assertIn(" | 0.330..0.330 | 0.330..0.330 | 0 of 52, 0 of 108 | ", row)
        self.assertIn("stored 0 200.0 (op3 bit 4) / stored 1 200.0 (op3 bit 0) | ", row)
        self.assertIn("stored 0: 0.400..0.400ns never=0, stored 1: 0.400..0.400ns never=0 | ", row)
        self.assertIn("stored 0: on_time=5 late=0 never=0 wrong=0; stored 1: on_time=5 late=0 never=0 wrong=0 | ", row)
        self.assertTrue(row.endswith("stored 0: data=5 other=0 neither=0 both=0; stored 1: data=5 other=0 neither=0 both=0 |"), row)

    def test_path_table_keeps_each_polarity_extremes_and_first_smallest_sample(self):
        """Per stored polarity the row carries the lowest and highest
        stored-bit side at `q_clk` over every bit-read, wherever in the corner
        they fall, and the smallest signed differential at `s_en`: a later
        bit-read takes its place only when strictly smaller."""
        c = corner("tt", 3.3, 25)
        # Stored 0: the first bit-read (op3 bit 4) is neither end of the range.
        set_meas(c, "low0_qclk_op4", 0.210)
        set_meas(c, "low4_qclk_op9", 0.470)
        # Stored 1: the first bit-read (op3 bit 0) is the highest, the last the lowest.
        set_meas(c, "low0_qclk_op3", 0.520)
        set_meas(c, "low31_qclk_op9", 0.105)
        # Stored 0: the last latch sample is the smallest. Stored 1: two later
        # reads tie below the first, and the earlier of the two is named.
        set_meas(c, "mbl4_sen_op9", 3.3 - 0.10)
        set_meas(c, "mblb4_sen_op4", 3.3 - 0.15)
        set_meas(c, "mblb4_sen_op7", 3.3 - 0.15)
        row, = [r for r in self.render_path({"corners": [c]}) if r.startswith(f"| `{c['corner_id']}` |")]
        self.assertIn(
            " | 0.210..0.470 | 0.105..0.520 | 0 of 52, 0 of 108"
            " | stored 0 50.0 (op9 bit 4) / stored 1 100.0 (op4 bit 4) | ",
            row,
        )

    def test_path_cells_skip_a_missing_voltage_and_say_when_a_polarity_has_none(self):
        """A bit-read without a voltage at `q_clk` extends no range, and a
        stored polarity left with no voltage or no latch sample is written as
        such."""
        c = corner("tt", 3.3, 25)
        set_meas(c, "low31_qclk_op9", 0.5)
        r, = [r for r in bl.grade_report({"corners": [c]}, include_diff=False) if r["path"] is not None]
        for read in r["path"]["reads"].values():
            for row in read["bits"].values():
                if row["data"] == 0:
                    row["low_at_qclk"] = row["sen"] = None
        r["path"]["reads"][3]["bits"][0]["low_at_qclk"] = None  # the first stored 1
        cells = bl.path_cells(r)
        self.assertEqual(len(cells), len(bl.PATH_TABLE_HEAD) - 2)
        self.assertEqual(cells[3:5], ["uncollected", "0.330..0.500"])
        self.assertEqual(cells[6], "stored 0 - / stored 1 200.0 (op3 bit 0)")

    def test_a_report_of_the_earlier_request_has_no_read_path(self):
        """The committed reports of record 20261221-175221-518770e answer the
        request before the read-path probes: nothing on that path is printed,
        counted missing or graded, and the verdicts are as #895 recorded them."""
        rows = bl.table(ARCHIVED).splitlines()
        self.assertEqual(len(rows), 2 + 27)
        path = [ln for ln in bl.path_table(ARCHIVED).splitlines() if ln.startswith("| `")]
        self.assertEqual(len(path), 27)
        self.assertTrue(all(" | not probed | " in ln for ln in path), path[0][:200])
        graded = bl.grade_report(archived(ARCHIVED))
        self.assertTrue(all(r["path"] is None and r["read"] is not None for r in graded))
        rep = full_report()
        for c in rep["corners"]:
            c["measurements"] = [m for m in c["measurements"] if not m["name"].startswith(("t_wlen", "t_qclk", "low", "high", "mbl", "mblb", "thalf"))]
        code, lines = grade(rep)
        self.assertEqual((code, len(lines)), (0, 27 + 3))
        rep["corners"][0]["measurements"].append({"name": "t_qclk_op3", "value": 7e-08})
        code, lines = grade(rep)
        self.assertEqual(code, 2)
        self.assertIn(" readpath uncollected (", line_for(lines, rep["corners"][0]["corner_id"], readpath=True))

    def test_any_one_lost_read_path_probe_leaves_the_report_uncollected(self):
        """A probe gone from the report altogether, declaration and corners
        both, does not turn the read path into one that was never asked for."""
        for name in ("t_qclk_op3", "t_wlen_op3", "low8_qclk_op3"):
            with self.subTest(name=name):
                rep = full_report()
                rep["measurements"] = [{"name": m["name"]} for m in bl.path_probes() if m["name"] != name]
                for c in rep["corners"]:
                    c["measurements"] = [m for m in c["measurements"] if m["name"] != name]
                code, lines = grade(rep)
                self.assertEqual(code, 2)
                self.assertIn(" readpath uncollected (", line_for(lines, rep["corners"][0]["corner_id"], readpath=True))
                self.assertFalse(any("not probed" in r for r in self.render_path(rep)))

    def test_path_table_writes_an_uncollected_path_in_every_cell(self):
        rep = full_report()
        set_meas(rep["corners"][4], "high4_qclk_op7", None)
        rows = self.render_path(rep)
        row, = [r for r in rows if r.startswith(f"| `{rep['corners'][4]['corner_id']}` |")]
        cells = [c.strip() for c in row.split("|")[1:-1]]
        self.assertEqual(len(cells), len(bl.PATH_TABLE_HEAD))
        self.assertEqual(cells[2:], ["uncollected (1 probes without a value)"] * (len(bl.PATH_TABLE_HEAD) - 2))
        gone = rep["corners"].pop(11)["corner_id"]
        row, = [r for r in self.render_path(rep) if r.startswith(f"| `{gone}` |")]
        self.assertEqual([c.strip() for c in row.split("|")[1:-1]][2:], ["uncollected"] * (len(bl.PATH_TABLE_HEAD) - 2))

    def test_missing_and_undefined_bits_identify_the_affected_word(self):
        for probe, value, status, counts in (
            ("q4_op3", None, "OPEN", "1 unmeasured, 0 undefined"),
            ("q0_op3", 2.0, "FAIL", "0 unmeasured, 1 undefined"),
        ):
            with self.subTest(probe=probe):
                c = corner("tt", 3.3, 25)
                set_meas(c, probe, value)
                row = next(r for r in self.render({"corners": [c]}) if c["corner_id"] in r)
                self.assertIn(f"| {status} (", row)
                self.assertIn(f"| op3 ({counts}) 12345678 x2", row)
                self.assertNotIn("as expected", row)

    def test_uncollected_rows_say_so(self):
        rep = full_report()
        gone = rep["corners"].pop(0)["corner_id"]
        set_meas(rep["corners"][0], "dbl0_op3", None)
        rows = self.render(rep)
        self.assertEqual(len(rows), 2 + 27)
        self.assertEqual(
            rows[2],
            f"| `{gone}` | OPEN (uncollected: corner absent from the report) | uncollected | uncollected | uncollected | uncollected |",
        )
        self.assertIn("| PASS | uncollected (1 probes without a value) |", rows[3])


if __name__ == "__main__":
    unittest.main()
