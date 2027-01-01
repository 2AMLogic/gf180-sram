#!/usr/bin/env python3
"""Tests for the macro LVS helpers (issues #247, #665, #793).

``layout/macro/lvs_inputs.py`` prepares the inputs of the macro compare and
``layout/macro/lvs_verdict.py`` reads its report; both are pinned here with
no PDK and no klt. The bitcell scan and cut tests use KLayout when installed.

* the committed macro netlist's stub substitution (8,192 calls, every other
  byte kept);
* the pin declarations the request makes for the abstracted bitcell, from
  the labels in the standalone bitcell GDS;
* the request shape: the committed GDS compared as it is, the stub kept, the
  nets paired by klt itself under the pin anchors, no ``hints`` -- and two
  requests differing only in their layout path;
* the verdict: a ``match`` must bind the committed GDS by sha256, compare the
  whole periphery, rest on derived pairs and extract once; a ``mismatch``
  must refuse exactly the cut pin's anchor; each is refused on the report
  that lacks it;
* the negative control's cut (``cut_stub``): the gap out of the CLK stub, the
  committed macro's cut GDS byte for byte, and the guards a shape inside the
  gap trips -- Via1, Via2, residual Metal2, a rotated one two cells down --
  while shapes away from the gap or merely touching it do not. Only shapes
  touching the gap can trip them, so the recursive touching iterator is read
  and the exact intersection with the gap kept.

How ``layout/macro/lvs.sh`` dispatches those -- klt through uvx at the
released package in ``layout/macro/klt-version``, one compare a verdict, no
standalone extraction -- is pinned by the two suites that run the real script
through its callers with stubbed tools, ``scripts/ci/tests/test-verify-dispatch.sh`` and
``scripts/ci/tests/test-generate-dispatch.sh``, not by reading its source here.

Run: python3 scripts/ci/test_macro_lvs.py   (or via `npm run test`)
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

import layout.common as common  # noqa: E402  (repo root put on sys.path above)

inputs = common.load_module("_lvs_inputs", "layout/macro/lvs_inputs.py")
verdict = common.load_module("_lvs_verdict", "layout/macro/lvs_verdict.py")
macro_pins = common.load_module("_check_macro_pins", "design/check_macro_pins.py")
kdb = inputs.kdb

NETLIST = os.path.join(ROOT, "design", "netlist", "sram_256x32.spice")
GDS = os.path.join(ROOT, "layout", "macro", "sram_256x32.gds")
MACRO_CUT = (326840, -248050, 327190, -247950)    # the CLK stub's gap on the committed macro, dbu
MACRO_CUT_SHA256 = "7993773a71fc44a0d6649364c90b72dbd46c01259f2e246effaa4a2f399b4c1a"
LEAF_PINS = {
    "sram_bitcell_6t": {
        "BL": [[34, 10, 350, 2700]],
        "BLB": [[34, 10, 4110, 2700]],
        "WL": [[30, 10, 180, 1010]],
        "VDD": [[36, 10, 960, 2700]],
        "VSS": [[36, 10, 2230, 1350]],
    },
}
PROGRESS = "klt extract: extract_layout started (0s total)\nklt extract: extract_layout finished in 12.5s (13s total)\n"


# A report with the shape klt 0.10.1 writes for the two requests, at the counts
# the full-size compares gave; `mismatches` is the one difference.
def report(status: str) -> dict:
    errors = status == "mismatch"
    return {
        "status": status,
        "error_count": 4 if errors else 0,
        "category_error_counts": {"device.unmatched": 2, "hints.rejected": 1, "net.unmatched": 1}
        if errors else {},
        "counts": {"devices": {"layout": 4476, "reference": 4476, "matched": 4474 if errors else 4476},
                   "nets": {"layout": 1864 if errors else 1863, "reference": 1863},
                   "pins": {"layout": 109, "reference": 109}},
        "environment": {"layout_sha256": "0" * 64, "reference_sha256": "1" * 64},
        "derived_net_anchors": {"enabled": True, "method": "connectivity_refinement",
                                "pair_count": 1754, "skipped_occupied_count": 109 if not errors else 108,
                                "rounds": 37},
        "mismatches": [{"category": "hints.rejected", "severity": "error", "details": None},
                       {"category": "hints.rejected", "severity": "error",
                        "details": {"anchored_top_level_pin": "CLK"}}] if errors else [],
    }


@unittest.skipUnless(kdb is not None, "klayout not installed")
class TestPinDeclarations(unittest.TestCase):
    def test_the_leaf_texts_become_the_abstract_cell_pins(self):
        bitcell = inputs.read(inputs.BITCELL_GDS)
        bitcell.top_cell().shapes(bitcell.layer(34, 10)).insert(kdb.Text("other", kdb.Trans()))
        pins = inputs.leaf_pin_declarations(bitcell)
        self.assertEqual(pins, LEAF_PINS)
        self.assertEqual(list(pins["sram_bitcell_6t"]), list(LEAF_PINS["sram_bitcell_6t"]))

    def test_missing_and_duplicate_labels_report_every_occurrence(self):
        wanted = ["BL", "BLB", "VDD", "VSS", "WL"]
        for names in (["WL", "BL", "BLB", "VSS"],
                      ["WL", "BL", "BLB", "VSS", "VDD", "BL"],
                      ["WL", "BL", "BLB", "VSS", "BL"]):
            with self.subTest(names=names):
                layout = kdb.Layout()
                shapes = layout.create_cell("bitcell").shapes(layout.layer(34, 10))
                for name in names:
                    shapes.insert(kdb.Text(name, kdb.Trans()))
                with self.assertRaises(SystemExit) as ctx:
                    inputs.leaf_pin_declarations(layout)
                self.assertEqual(str(ctx.exception),
                                 f"FAIL: the standalone bitcell carries pin texts {sorted(names)}, "
                                 f"want one text each for {wanted}")


class TestStubReference(unittest.TestCase):
    SMALL = ("* head\n"
             ".subckt top a b\n"
             "Xc1 a b leaf\n"
             "Xc2 a\n"
             "+ b leaf\n"
             "Xk a b keep W=1u\n"
             "M1 a b vdd vss nfet\n"
             ".ends\n"
             ".SUBCKT LEAF a b\n"
             "XM a b vdd vss nfet W='2 * 3u'\n"
             "*.PININFO a:I b:B\n"
             ".ends leaf\n"
             "* tail\n")

    def stub(self, text: str, ports=("a", "b")):
        old = inputs.LEAF_SUBCKT, inputs.LEAF_CELL, inputs.LEAF_PORTS
        inputs.LEAF_SUBCKT, inputs.LEAF_CELL, inputs.LEAF_PORTS = "leaf", "gdsleaf", ports
        try:
            return inputs.stub_reference(text)
        finally:
            inputs.LEAF_SUBCKT, inputs.LEAF_CELL, inputs.LEAF_PORTS = old

    def test_the_leaf_block_and_its_calls_are_rewritten_nothing_else(self):
        text, calls = self.stub(self.SMALL)
        self.assertEqual(calls, 2)
        self.assertEqual(text, "* head\n"
                                ".subckt top a b\n"
                                "Xc1 a b gdsleaf\n"
                                "Xc2 a\n"
                                "+ b gdsleaf\n"
                                "Xk a b keep W=1u\n"
                                "M1 a b vdd vss nfet\n"
                                ".ends\n"
                                ".subckt gdsleaf a b\n"
                                ".ends gdsleaf\n"
                                "* tail\n")

    def test_leaf_name_and_ports_on_continuation_lines(self):
        for directive in (".SUBCKT\n", "+\n+ .SUBCKT\n"):
            with self.subTest(directive=directive):
                source = directive + "+ LEAF A\n+ b\nXinside a b leaf\n.ends\nXafter a b leaf\n"
                self.assertEqual(self.stub(source),
                                 (".subckt gdsleaf a b\n.ends gdsleaf\nXafter a b gdsleaf\n", 1))

    def test_a_missing_leaf_fails(self):
        with self.assertRaisesRegex(SystemExit,
                                    "FAIL: replaced 0 .subckt leaf blocks, want exactly 1"):
            self.stub(".subckt top a\n.ends\n")

    def test_a_leaf_with_other_ports_fails(self):
        with self.assertRaisesRegex(SystemExit, r"FAIL: .subckt leaf has ports \['a', 'b', 'c'\], "
                                                r"want \['a', 'b'\]"):
            self.stub(".SUBCKT leaf a b c\n.ends\n")

    def test_continued_ports_in_the_wrong_order_are_reported_as_written(self):
        with self.assertRaises(SystemExit) as ctx:
            self.stub(".subckt leaf B\n+ a\n.ends\n")
        self.assertEqual(str(ctx.exception), "FAIL: .subckt leaf has ports ['B', 'a'], want ['a', 'b']")

    def test_the_committed_netlist_keeps_every_other_byte(self):
        original = Path(NETLIST).read_text()
        text, calls = inputs.stub_reference(original)
        self.assertEqual(calls, 8192)
        head, _, rest = original.partition(".subckt bitcell_6t BL BLB WL VDD VSS\n")
        block, _, after = rest.partition(".ends\n")
        self.assertTrue(head and block and after)
        self.assertEqual(text, head.replace(" bitcell_6t\n", " sram_bitcell_6t\n")
                         + ".subckt sram_bitcell_6t BL BLB WL VDD VSS\n"
                         + ".ends sram_bitcell_6t\n" + after)
        self.assertNotIn(" bitcell_6t\n", text)
        self.assertEqual(sum(line.startswith("X") and line.endswith(" sram_bitcell_6t")
                             for line in text.splitlines()), 8192)


class TestRequest(unittest.TestCase):
    def req(self, gds: str, **override) -> dict:
        args = {"gds": gds, "stub": "stub.spice", "ports": ["A[0]", "B[1]", "VDD"],
                "cell_pins": copy.deepcopy(LEAF_PINS)}
        return inputs.request(**{**args, **override})

    def test_request_shape(self):
        self.assertEqual(self.req("scratch.gds"), {
            "layout": {"file": os.path.abspath("scratch.gds"), "deck": "gf180mcu",
                       "top": "sram_256x32",
                       "top_cell_pins": True, "declared_pins": ["A[0]", "B[1]", "VDD"],
                       "abstract_cells": ["sram_bitcell_6t"],
                       "abstract_cell_pins": LEAF_PINS},
            "reference": {"netlist": os.path.abspath("stub.spice"), "top": "sram_256x32",
                          "form": "subckt-call"},
            "options": {"flatten_reference": ["sram_bitcell_6t"], "derive_net_anchors": True,
                        "anchor_top_level_pins": True, "compare_timeout_s": 600},
        })
        # no hints: the pairs are klt's to derive inside the compare
        self.assertNotIn("hints", self.req("scratch.gds"))


@unittest.skipUnless(kdb is not None, "klayout not installed")
class TestEmittedRequests(unittest.TestCase):
    def test_the_two_emitted_requests_differ_only_in_their_layout_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            outdir = os.path.relpath(tmp)
            with mock.patch.object(sys, "argv", ["lvs_inputs.py", outdir, "--cut-net", "CLK"]), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(inputs.main(), 0)
            intact, cut = (json.loads(Path(tmp, name).read_text())
                           for name in (inputs.REQUEST, inputs.REQUEST_CUT))
            self.assertEqual(intact["layout"].pop("file"), inputs.MACRO_GDS)
            self.assertEqual(cut["layout"].pop("file"),
                             os.path.abspath(os.path.join(outdir, inputs.CUT_GDS)))
            self.assertEqual(intact, cut)
            self.assertEqual(intact["layout"]["declared_pins"], sorted(macro_pins.expected()))

    def test_a_duplicate_replacing_a_port_is_refused_before_any_request(self):
        ports = macro_pins.expected()
        ports[ports.index("CEN")] = "CLK"                    # same length, one name twice
        stub = ".subckt sram_256x32 " + " ".join(ports) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sys, "argv", ["lvs_inputs.py", tmp]), \
                    mock.patch.object(inputs, "stub_reference", return_value=(stub, 0)), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as ctx:
                inputs.main()
            self.assertIn("109 ports differ from the macro's 109 labels", str(ctx.exception))
            self.assertEqual(Path(tmp, inputs.STUB_SPICE).read_text(), stub)
            self.assertFalse(Path(tmp, inputs.REQUEST).exists())


def stub_layout(children=()):
    """A macro whose top cell holds one Metal2 stub, (-500,-500;500,5000), under
    a CLK label at the origin, and one cell per ``(name, (layer, datatype), box,
    trans)`` in ``children``, holding ``box`` and instantiated at ``trans``."""
    ly = kdb.Layout()
    ly.dbu = 0.001
    top = ly.create_cell(inputs.TOP)
    top.shapes(ly.layer(*inputs.L_M2)).insert(kdb.Box(-500, -500, 500, 5000))
    top.shapes(ly.layer(*inputs.L_M2_LBL)).insert(kdb.Text("CLK", kdb.Trans()))
    for name, lp, box, trans in children:
        cell = ly.create_cell(name)
        cell.shapes(ly.layer(*lp)).insert(kdb.Box(*box))
        top.insert(kdb.CellInstArray(cell.cell_index(), trans))
    return ly


@unittest.skipUnless(kdb is not None, "klayout not installed")
class TestCutStub(unittest.TestCase):
    CUT = (-500, 3975, 500, 4075)       # CUT_OFFSET_UM above the stub's bottom, CUT_GAP_UM tall
    IN_CUT = (2000, 2000, 3000, 2030)   # a child's 30 dbu slab, wherever its instance puts it

    def refuse(self, ly, message: str) -> None:
        with self.assertRaisesRegex(SystemExit, "FAIL: " + re.escape(message) + "$"):
            inputs.cut_stub(ly, "CLK")

    def test_the_gap_is_cut_out_of_the_stub_and_returned(self):
        ly = stub_layout()
        self.assertEqual(inputs.cut_stub(ly, "CLK"), kdb.Box(*self.CUT))
        m2 = ly.layer(*inputs.L_M2)
        self.assertEqual(sorted(str(s.box) for s in ly.cell(inputs.TOP).shapes(m2).each()),
                         ["(-500,-500;500,3975)", "(-500,4075;500,5000)"])

    def test_the_committed_macro_cut_is_byte_identical_to_the_baseline(self):
        ly = inputs.read(inputs.MACRO_GDS)
        self.assertEqual(inputs.cut_stub(ly, "CLK"), kdb.Box(*MACRO_CUT))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / inputs.CUT_GDS
            ly.write(str(path), common.save_options())
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), MACRO_CUT_SHA256)

    def test_a_via_in_a_child_cell_inside_the_gap_fails_its_layer_guard(self):
        cut = str(kdb.Box(*self.CUT))
        for lp in (inputs.L_V1, inputs.L_V2):
            with self.subTest(layer=lp):
                self.refuse(stub_layout([("stray", lp, self.IN_CUT, kdb.Trans(-2500, 2010))]),
                            f"layer {lp[0]}/{lp[1]} is drawn inside the cut box {cut}")

    def test_metal2_in_a_child_cell_inside_the_gap_still_crosses_it(self):
        self.refuse(stub_layout([("bridge", inputs.L_M2, self.IN_CUT, kdb.Trans(-2500, 2010))]),
                    "Metal2 still crosses the cut")

    def test_a_rotated_shape_two_cells_down_trips_the_guard(self):
        ly = stub_layout()
        leaf = ly.create_cell("leaf")
        leaf.shapes(ly.layer(*inputs.L_V1)).insert(kdb.Box(*self.IN_CUT))
        wrap = ly.create_cell("wrap")
        wrap.insert(kdb.CellInstArray(leaf.cell_index(), kdb.Trans(kdb.Trans.R90, 0, 0)))
        ly.cell(inputs.TOP).insert(kdb.CellInstArray(wrap.cell_index(), kdb.Trans(2400, 2000)))
        self.refuse(ly, f"layer 35/0 is drawn inside the cut box {kdb.Box(*self.CUT)}")

    def test_shapes_away_from_or_merely_touching_the_gap_pass(self):
        away = [("away", lp, self.IN_CUT, kdb.Trans(0, 0))
                for lp in (inputs.L_M2, inputs.L_V1, inputs.L_V2)]
        edge = [("edge_m2", inputs.L_M2, (500, 3975, 1500, 4075), kdb.Trans()),
                ("edge_v1", inputs.L_V1, (-500, 3875, 500, 3975), kdb.Trans()),
                ("edge_v2", inputs.L_V2, (-500, 4075, 500, 4175), kdb.Trans())]
        for children in (away, edge, away + edge):
            with self.subTest(cells=[c[0] for c in children]):
                self.assertEqual(inputs.cut_stub(stub_layout(children), "CLK"), kdb.Box(*self.CUT))


class TestVerdict(unittest.TestCase):
    def check(self, rep: dict, wanted: str, progress: str = PROGRESS, **kw) -> str:
        kw.setdefault("gds", GDS if wanted == "match" else None)
        kw.setdefault("refused", "CLK" if wanted == "mismatch" else None)
        kw.setdefault("devices", 4476)
        kw.setdefault("pins", 109)
        return verdict.check(rep, progress, wanted, "label", **kw)

    def bound(self, rep: dict) -> dict:
        rep["environment"]["layout_sha256"] = hashlib.sha256(
            Path(GDS).read_bytes()).hexdigest()
        return rep

    def test_each_verdict_passes_on_its_report(self):
        self.assertIn("`status: match` -- devices 4476/4476, nets 1863/1863, pins 109/109, errors 0, "
                      "1754 net pairs derived in 37 rounds (+109 pinned by name)",
                      self.check(self.bound(report("match")), "match"))
        self.assertIn("`status: mismatch` -- devices 4476/4476, nets 1864/1863, pins 109/109, "
                      "errors 4, device.unmatched 2, hints.rejected 1, net.unmatched 1",
                      self.check(report("mismatch"), "mismatch"))

    def test_the_other_status_is_refused(self):
        for rep, wanted in ((self.bound(report("match")), "mismatch"), (report("mismatch"), "match")):
            with self.subTest(wanted=wanted), self.assertRaisesRegex(verdict.Fail, "want `"):
                self.check(rep, wanted)

    def test_a_match_must_bind_the_committed_gds(self):
        with self.assertRaisesRegex(verdict.Fail, "the report binds layout sha256 0{64}"):
            self.check(report("match"), "match")
        with self.assertRaisesRegex(verdict.Fail, "binds layout sha256"):
            self.check(self.bound(report("match")), "match", gds=NETLIST)

    def test_a_match_must_have_equal_net_counts(self):
        split = self.bound(report("match"))
        split["counts"]["nets"]["layout"] = 1864
        with self.assertRaisesRegex(verdict.Fail, "nets 1864/1863 per side, want equal"):
            self.check(split, "match")

    def test_a_match_must_compare_the_whole_periphery_and_derive_its_pairs(self):
        small = self.bound(report("match"))
        small["counts"]["devices"]["layout"] = 4000
        with self.assertRaisesRegex(verdict.Fail, "devices 4000/4476 per side, want 4476"):
            self.check(small, "match")
        thin = self.bound(report("match"))
        thin["counts"]["pins"]["reference"] = 108
        with self.assertRaisesRegex(verdict.Fail, r"pins 109/108 per side, want 109"):
            self.check(thin, "match")
        unhinted = self.bound(report("match"))
        del unhinted["derived_net_anchors"]
        with self.assertRaisesRegex(verdict.Fail, "klt derived no net pairs"):
            self.check(unhinted, "match")
        with self.assertRaisesRegex(verdict.Fail, "`status: match` with 4 error"):
            self.check({**self.bound(report("match")), "error_count": 4,
                        "category_error_counts": {"net.unmatched": 4}}, "match")

    def test_a_mismatch_must_refuse_exactly_the_cut_pin(self):
        self.check(report("mismatch"), "mismatch")           # a details-null hints.rejected is no pin anchor
        with self.assertRaisesRegex(verdict.Fail, r"refused pin anchors \['CLK'\], want exactly \['CEN'\]"):
            self.check(report("mismatch"), "mismatch", refused="CEN")
        twice = copy.deepcopy(report("mismatch"))
        twice["mismatches"][0]["details"] = {"anchored_top_level_pin": "CLK"}
        with self.assertRaisesRegex(verdict.Fail, r"refused pin anchors \['CLK', 'CLK'\], want"):
            self.check(twice, "mismatch")
        silent = copy.deepcopy(report("mismatch"))
        silent["mismatches"] = []
        with self.assertRaisesRegex(verdict.Fail, r"refused pin anchors \[\], want exactly \['CLK'\]"):
            self.check(silent, "mismatch")
        with self.assertRaisesRegex(verdict.Fail, "`status: mismatch` with no error entry"):
            self.check({**report("mismatch"), "error_count": 0, "mismatches": [
                {"category": "hints.rejected", "severity": "warning",
                 "details": {"anchored_top_level_pin": "CLK"}}]}, "mismatch")

    def test_a_cut_must_rest_on_derived_pairs_too(self):
        for mutate in (lambda r: r.pop("derived_net_anchors"),
                       lambda r: r["derived_net_anchors"].update(enabled=False),
                       lambda r: r["derived_net_anchors"].update(pair_count=0)):
            rep = copy.deepcopy(report("mismatch"))
            mutate(rep)
            with self.assertRaisesRegex(verdict.Fail, "klt derived no net pairs"):
                self.check(rep, "mismatch", refused="CLK")

    def test_a_mixed_rejection_is_counted_not_a_keyerror(self):
        mixed = copy.deepcopy(report("mismatch"))
        mixed["mismatches"] += [
            {"category": "hints.rejected", "severity": "error",
             "details": {"anchored_derived_net": "n1"}},
            {"category": "hints.rejected", "severity": "error",
             "details": {"anchored_top_level_pin": "VDD"}},
            {"category": "hints.rejected", "severity": "error",
             "details": {"anchored_top_level_pin": "VSS"}}]
        with self.assertRaisesRegex(verdict.Fail,
                                    r"refused pin anchors \['CLK', 'VDD', 'VSS'\], want exactly"):
            self.check(mixed, "mismatch", refused="CLK")

    def test_each_verdict_costs_exactly_one_extraction(self):
        for rep, wanted in ((self.bound(report("match")), "match"), (report("mismatch"), "mismatch")):
            with self.subTest(wanted=wanted), self.assertRaisesRegex(verdict.Fail, "layout extractions, want exactly 1"):
                self.check(rep, wanted, progress=PROGRESS * 2)
            with self.subTest(wanted=wanted), self.assertRaisesRegex(verdict.Fail, "0 layout extractions"):
                self.check(rep, wanted, progress="klt lvs: compare started\n")


class TestScript(unittest.TestCase):
    """lvs_inputs.py main() needs the klayout module; the pure helpers above do not."""

    @unittest.skipIf(inputs.kdb is not None, "klayout is importable here, so main() would run")
    def test_main_refuses_without_klayout_which_only_the_pure_parts_need(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit) as ctx:
            inputs.main()
        self.assertEqual(str(ctx.exception), "FAIL: the klayout module is needed "
                                              "(uv run --with klayout python3 ...)")


if __name__ == "__main__":
    unittest.main()
