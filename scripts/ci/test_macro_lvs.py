#!/usr/bin/env python3
"""Tests for the macro LVS helpers (issue #247).

``layout/macro/lvs_hints.py`` derives the ``hints.same_nets`` pairs of the
macro compare from connectivity; ``layout/macro/lvs_inputs.py`` prepares its
inputs. Both are pinned here with no PDK, no klt and no klayout, on netlists
small enough to read: the committed macro netlist's stub substitution (8,192
calls, every other byte kept), the request shape, and -- on a 2 x 2 array
with a row driver and a precharge/sense finger per line -- the colour
refinement itself:

* a layout extraction whose nets are anonymous ``$<id>`` names pairs with the
  hierarchical schematic, internal nets included, and the pairs name the
  schematic's own top-level nets;
* a layout label and a schematic port sharing a name is the only name the
  derivation uses: with it, a pin pairs with itself; a pin labelled like
  another one, or two nets that are interchangeable, pair nothing rather
  than something guessed;
* a fault (a pin's net split, the negative control's cut) never refines
  cleanly, so it is refused -- but the intact pairs are carried over to its
  extraction by endpoints, the pin alone by name;
* a subcircuit called with the wrong number of nets, a card that is not a
  MOSFET, and a call naming neither a subcircuit nor a model each fail by name.

Run: python3 scripts/ci/test_macro_lvs.py   (or via `npm run test`)
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


hints = _load("_lvs_hints", "layout/macro/lvs_hints.py")
inputs = _load("_lvs_inputs", "layout/macro/lvs_inputs.py")

NETLIST = os.path.join(ROOT, "design", "netlist", "sram_256x32.spice")

# ---------------------------------------------------------------------------
# The 2 x 2 design
# ---------------------------------------------------------------------------
REFERENCE = """\
.subckt tiny A0 A1 B0 B1 OUT0 OUT1 VDD VSS
* a row driver through a two-stage buffer, per row
Xdrv0 A0 nA0 VDD VSS buf
Xdrv1 A1 nA1 VDD VSS buf
XMW0 nA0 WL0 VSS VSS nfet_03v3 W=2u
+ L=0.28u
XMW1 nA1 WL1 VSS VSS nfet_03v3 W=2u L=0.28u
* the array
Xr0c0 BL0 BLB0 WL0 VDD VSS cell
Xr1c0 BL0 BLB0 WL1 VDD VSS cell
Xr0c1 BL1 BLB1 WL0 VDD VSS cell
Xr1c1 BL1 BLB1 WL1 VDD VSS cell
* one precharge and one sense finger per column
XMP0 B0 BL0 VDD VDD pfet_03v3 W=1u
XMP1 B1 BL1 VDD VDD pfet_03v3 W=1u
XMPB0 B0 BLB0 VDD VDD pfet_03v3 W=1u
XMPB1 B1 BLB1 VDD VDD pfet_03v3 W=1u
XMN0 OUT0 BL0 VSS VSS nfet_03v3 W=1u
XMN1 OUT1 BL1 VSS VSS nfet_03v3 W=1u
.ends

.subckt buf a y VDD VSS
XMN mid a VSS VSS nfet_03v3 W=1u
XMP mid a VDD VDD pfet_03v3 W='2 * 1u'
XMN2 y mid VSS VSS nfet_03v3 W=4u
XMP2 y mid VDD VDD pfet_03v3 W=4u
.ends

.subckt cell BL BLB WL VDD VSS
.ends
"""

# What `klt extract` makes of it: the same graph, every net anonymous except
# the pins, numbered in no order that matches the schematic's (and the
# stub's ports in klt's own order, not the schematic's).
LAYOUT_NAMES = {"A0": "A0", "A1": "A1", "B0": "B0", "B1": "B1", "OUT0": "OUT0", "OUT1": "OUT1",
                "VDD": "VDD", "VSS": "VSS", "nA0": "$21", "nA1": "$3", "WL0": "$18", "WL1": "$9",
                "BL0": "$33", "BLB0": "$4", "BL1": "$26", "BLB1": "$11",
                "Xdrv0.mid": "$22", "Xdrv1.mid": "$5"}

# schematic net -> extracted name, for every net of the top subcircuit.
PAIRS = {name: LAYOUT_NAMES[name] for name in
         ("A0", "A1", "B0", "B1", "OUT0", "OUT1", "VDD", "VSS", "nA0", "nA1", "WL0", "WL1",
          "BL0", "BLB0", "BL1", "BLB1")}


def layout(n: dict[str, str]) -> str:
    return f"""\
.SUBCKT tiny A0 A1 B0 B1 OUT0 OUT1 VDD VSS
M$1 {n['VSS']} {n['A0']} {n['Xdrv0.mid']} {n['VSS']} nfet L=0.28U W=1U
M$2 {n['VDD']} {n['A0']} {n['Xdrv0.mid']} {n['VDD']} pfet L=0.28U W=2U
M$3 {n['VSS']} {n['Xdrv0.mid']} {n['nA0']} {n['VSS']} nfet L=0.28U W=4U
M$4 {n['VDD']} {n['Xdrv0.mid']} {n['nA0']} {n['VDD']} pfet L=0.28U W=4U
M$5 {n['VSS']} {n['A1']} {n['Xdrv1.mid']} {n['VSS']} nfet L=0.28U W=1U
M$6 {n['VDD']} {n['A1']} {n['Xdrv1.mid']} {n['VDD']} pfet L=0.28U W=2U
M$7 {n['VSS']} {n['Xdrv1.mid']} {n['nA1']} {n['VSS']} nfet L=0.28U W=4U
M$8 {n['VDD']} {n['Xdrv1.mid']} {n['nA1']} {n['VDD']} pfet L=0.28U W=4U
M$9 {n['nA0']} {n['WL0']} {n['VSS']} {n['VSS']} nfet L=0.28U W=2U
M$10 {n['nA1']} {n['WL1']} {n['VSS']} {n['VSS']} nfet L=0.28U W=2U
Xcell0 {n['BL0']} {n['BLB0']} VDD VSS {n['WL0']} cell
Xcell1 {n['BL0']} {n['BLB0']} VDD VSS {n['WL1']} cell
Xcell2 {n['BL1']} {n['BLB1']} VDD VSS {n['WL0']} cell
Xcell3 {n['BL1']} {n['BLB1']} VDD VSS {n['WL1']} cell
M$11 {n['B0']} {n['BL0']} {n['VDD']} {n['VDD']} pfet L=0.28U W=1U
M$12 {n['B1']} {n['BL1']} {n['VDD']} {n['VDD']} pfet L=0.28U W=1U
M$13 {n['B0']} {n['BLB0']} {n['VDD']} {n['VDD']} pfet L=0.28U W=1U
M$14 {n['B1']} {n['BLB1']} {n['VDD']} {n['VDD']} pfet L=0.28U W=1U
M$15 {n['OUT0']} {n['BL0']} {n['VSS']} {n['VSS']} nfet L=0.28U W=1U
M$16 {n['OUT1']} {n['BL1']} {n['VSS']} {n['VSS']} nfet L=0.28U W=1U
.ENDS tiny

.SUBCKT cell BL BLB VDD VSS WL
.ENDS cell
"""


# The negative control's cut, as extracted: A0's stub no longer reaches the
# driver, so the pin is a net of its own and the fragment behind the cut is a
# new one; every anonymous name after it is shifted.
CUT = (layout(LAYOUT_NAMES)
       .replace("M$1 VSS A0 $22", "M$1 VSS $900 $22")
       .replace("M$2 VDD A0 $22", "M$2 VDD $900 $22")
       .replace("$21", "$23"))


def run(argv: list[str], files: dict[str, str]) -> tuple[int, str, object]:
    """lvs_hints.main() with ``argv``; a file name that ``files`` holds is written
    to a scratch dir first. Returns (rc, stderr, stdout parsed)."""
    with TemporaryDirectory() as tmp:
        real = []
        for arg in argv:
            if arg in files:
                path = os.path.join(tmp, arg)
                Path(path).write_text(files[arg])
                real.append(path)
            else:
                real.append(arg)
        out, err = io.StringIO(), io.StringIO()
        saved, sys.argv = sys.argv, ["lvs_hints.py", *real]
        try:
            with redirect_stdout(out), redirect_stderr(err):
                rc = hints.main()
        finally:
            sys.argv = saved
        return rc, err.getvalue(), json.loads(out.getvalue() or "null")


def derive(*extra: str, files: dict[str, str] | None = None,
           layout_text: str = layout(LAYOUT_NAMES),
           reference_text: str = REFERENCE) -> tuple[int, str, object]:
    return run(["layout.spice", "reference.spice", "--top", "tiny", "--keep", "cell", *extra],
               {"layout.spice": layout_text, "reference.spice": reference_text, **(files or {})})


class TestSpice(unittest.TestCase):
    def test_tokenize_keeps_quoted_parameters_whole_and_unescapes(self):
        # the quotes themselves are dropped: a parameter is not looked at again
        self.assertEqual(hints.tokenize("XM a b c d pfet W='2 * 3u' L=0.28u"),
                         ["XM", "a", "b", "c", "d", "pfet", "W=2 * 3u", "L=0.28u"])
        self.assertEqual(hints.tokenize(r"M$1 \$12 A\[0\] VSS nfet"),
                         ["M$1", "$12", "A[0]", "VSS", "nfet"])
        with self.assertRaisesRegex(hints.Fail, "unterminated"):
            hints.tokenize("X a b 'oops")

    def test_statements_join_continuations_and_drop_comments(self):
        self.assertEqual(hints.statements("* head\nX a b\n+c sub W=1u\n\n* tail\n.End\n"),
                         [["X", "a", "b", "c", "sub", "W=1u"], [".End"]])
        with self.assertRaisesRegex(hints.Fail, "continuation line without a card"):
            hints.statements("+ c sub\n")

    def test_unbalanced_subckt_fails(self):
        with self.assertRaisesRegex(hints.Fail, "unterminated .subckt"):
            hints.Netlist(".subckt a\n", "x")
        with self.assertRaisesRegex(hints.Fail, r"\.ends without \.subckt"):
            hints.Netlist(".ends\n", "x")
        with self.assertRaisesRegex(hints.Fail, "outside every .subckt"):
            hints.Netlist("M1 a b c d nfet\n", "x")


class TestDerivation(unittest.TestCase):
    def test_anonymous_layout_nets_pair_by_connectivity(self):
        rc, err, out = derive()
        self.assertEqual(rc, 0, err)
        # 18 nets each side (16 of the top subcircuit, one inside each buffer),
        # 20 devices and instances each side: every net told apart.
        self.assertIn("16 pairs for 16 nets of the top subcircuit (18 layout / 18 reference nets, "
                      "20 devices and instances a side)", err)
        self.assertEqual({ref: lay for lay, ref in out["same_nets"]}, PAIRS)
        self.assertEqual(len(out["same_nets"]), len(PAIRS))
        self.assertNotIn("$22", [lay for lay, _ in out["same_nets"]])    # Xdrv0.mid: not the top's

    def test_into_writes_the_hints_into_a_request(self):
        with TemporaryDirectory() as tmp:
            lay, ref, req = (os.path.join(tmp, n) for n in ("l.spice", "r.spice", "req.json"))
            Path(lay).write_text(layout(LAYOUT_NAMES))
            Path(ref).write_text(REFERENCE)
            Path(req).write_text(json.dumps({"layout": {"file": "x.gds"}, "options": {}}))
            rc, err, out = run([lay, ref, "--top", "tiny", "--keep", "cell", "--into", req], {})
            self.assertEqual((rc, out), (0, None), err)
            request = json.loads(Path(req).read_text())
            self.assertEqual(request["layout"], {"file": "x.gds"})
            self.assertEqual({r: l for l, r in request["hints"]["same_nets"]}, PAIRS)

    def test_interchangeable_nets_pair_with_nothing(self):
        # Both columns now hang off the same pins (precharge gates on B0, sense
        # drains on OUT0): the two bit-lines, their bars, the fingers around
        # them and the cells on a row are interchangeable, in pairs.
        symmetric = (REFERENCE.replace("XMP1 B1 BL1", "XMP1 B0 BL1")
                     .replace("XMPB1 B1 BLB1", "XMPB1 B0 BLB1")
                     .replace("XMN1 OUT1 BL1", "XMN1 OUT0 BL1"))
        lay = (layout(LAYOUT_NAMES).replace("M$12 B1 $26", "M$12 B0 $26")
               .replace("M$14 B1 $11", "M$14 B0 $11").replace("M$16 OUT1 $26", "M$16 OUT0 $26"))
        rc, err, _ = derive(layout_text=lay, reference_text=symmetric)
        self.assertEqual(rc, 1)
        # two colours (the bit-lines, their bars), two nets a side in each; the
        # devices and instances around them share colours too but pair nothing
        self.assertIn("FAIL: 2 ambiguous colour(s), 8 net(s) not one-to-one", err)

    def test_a_mislabelled_pin_is_refused(self):
        # The labels say B0 where the schematic has B1, and B1 where it has
        # B0. A pin's colour is seeded with its name, so nothing behind the
        # two agrees any more and no net is paired rather than one wrongly.
        swapped = dict(LAYOUT_NAMES, B0="B1", B1="B0")
        rc, err, _ = derive(layout_text=layout(swapped))
        self.assertEqual(rc, 1)
        self.assertIn("FAIL: 36 ambiguous colour(s), 36 net(s) not one-to-one", err)

    def test_a_cut_layout_is_refused_and_the_intact_pairs_carried_over(self):
        rc, err, _ = derive(layout_text=CUT)
        self.assertEqual(rc, 1)
        self.assertIn("not one-to-one", err)

        rc, err, out = derive("--port-to", "cut.spice", files={"cut.spice": CUT})
        self.assertEqual(rc, 0, err)
        self.assertIn("; 16 moved to ", err)
        self.assertIn(", 1 of them by pin name", err)
        moved = {ref: lay for lay, ref in out["same_nets"]}
        self.assertEqual(moved["A0"], "A0")              # the pair the comparer must refuse
        self.assertEqual(moved["nA0"], "$23")            # carried by endpoints to a shifted name
        self.assertEqual({r: p for r, p in moved.items() if r not in ("A0", "nA0")},
                         {r: p for r, p in PAIRS.items() if r not in ("A0", "nA0")})

    def test_a_pair_that_cannot_move_fails(self):
        # The cut extraction lost WL0's driver transistor: no net of it has
        # the endpoints WL0 had, and WL0 is not a pin.
        broken = CUT.replace("M$9 $23 $18 VSS VSS nfet L=0.28U W=2U\n", "")
        rc, err, _ = derive("--port-to", "cut.spice", files={"cut.spice": broken})
        self.assertEqual(rc, 1)
        self.assertIn("FAIL: WL0: no net of the other extraction has the endpoints of $18, "
                      "and it is not a pin", err)


class TestBadCards(unittest.TestCase):
    def check(self, card: str, message: str) -> None:
        reference = REFERENCE.replace("* the array", card + "\n* the array")
        with self.assertRaisesRegex(hints.Fail, message):
            hints.build(hints.Netlist(reference, "ref"), "tiny", {"CELL"})

    def test_a_card_that_is_not_a_mosfet_fails(self):
        self.check("C1 BL0 BLB0 1f", r"C1: unsupported C card")

    def test_a_call_with_the_wrong_arity_fails(self):
        self.check("Xd A0 VDD VSS buf", r"Xd: 3 nets on a call to buf, which has 4 ports")

    def test_a_call_naming_no_subcircuit_and_no_model_fails(self):
        self.check("Xd A0 VDD VSS nosuch", "Xd: not a MOSFET with four terminals")

    def test_an_undefined_top_fails(self):
        with self.assertRaisesRegex(hints.Fail, "no .subckt missing in the netlist"):
            hints.build(hints.Netlist(REFERENCE, "ref"), "missing", {"CELL"})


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

    def test_a_missing_leaf_fails(self):
        with self.assertRaisesRegex(SystemExit,
                                    "FAIL: replaced 0 .subckt leaf blocks, want exactly 1"):
            self.stub(".subckt top a\n.ends\n")

    def test_a_leaf_with_other_ports_fails(self):
        with self.assertRaisesRegex(SystemExit, r"FAIL: .subckt leaf has ports \['a', 'b', 'c'\], "
                                                r"want \['a', 'b'\]"):
            self.stub(".SUBCKT leaf a b c\n.ends\n")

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
    def test_request_shape(self):
        req = inputs.request("scratch.gds", "stub.spice", ["B[1]", "A[0]", "VDD"])
        self.assertEqual(req, {
            "layout": {"file": os.path.abspath("scratch.gds"), "deck": "gf180mcu",
                       "top": "sram_256x32",
                       "top_cell_pins": True, "declared_pins": ["A[0]", "B[1]", "VDD"],
                       "abstract_cells": ["sram_bitcell_6t"]},
            "reference": {"netlist": os.path.abspath("stub.spice"), "top": "sram_256x32",
                          "form": "subckt-call"},
            "options": {"flatten_reference": ["sram_bitcell_6t"], "compare_timeout_s": 600},
        })


if __name__ == "__main__":
    unittest.main()
