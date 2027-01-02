#!/usr/bin/env python3
"""Tests for the LEF checker, its reader and the antenna measurement
(views/check_lef.py, views/lef_syntax.py and views/antenna.py).

``FAULTS`` lists one change per row to a four-pin LEF or its GDS, and the error
it must cause. The block's lower-left corner is at (1, -5) um, so a LEF written
in GDS coordinates fails. The rows that change the GDS alone hold the rules on
its pin labels: one label per pin and no other text, each on its label layer and
over its own drawn metal, the supplies' in the top 12 um, and the slice buses in
bit order (issue #2703). CI also runs the checker on the real macro
(``npm run test:lef``).

Run: python3 scripts/ci/test_check_lef.py   (or via `npm run test`)
"""
from __future__ import annotations

import importlib.util
import io
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "views"))

from lef_syntax import LefError, parse_lef  # noqa: E402  (standard library only: needs no klayout)

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None

if HAS_KLAYOUT:  # views/check_lef.py imports klayout.db at module level
    import klayout.db as kdb  # noqa: E402

    from layout.common import load_module  # noqa: E402

    check_lef = load_module("_check_lef_test", "views/check_lef.py")
    antenna = load_module("_antenna_test", "views/antenna.py")

# ---------------------------------------------------------------------------
# The fixture: 20 x 30 um, lower-left corner at (1, -5) um, dbu 1 nm
# ---------------------------------------------------------------------------
TOP = "tiny"
NAMES = ["A[0]", "Q[0]", "VDD", "VSS"]
DIRECTIONS = {"A[0]": "INPUT", "Q[0]": "OUTPUT", "VDD": "INOUT", "VSS": "INOUT"}

# Two Metal2 stubs at the bottom edge and an interior wire; two Metal3 straps
# at the top edge; an L-shaped Metal1 block; a Poly2 gate that no abstract
# represents.
GDS_BOXES = {
    (34, 0): [(4000, 0, 8000, 1000), (4000, 1000, 5000, 2000)],
    (36, 0): [(2000, -5000, 3000, -2000), (5000, -5000, 6000, -2000), (15000, 1000, 19000, 1500)],
    (42, 0): [(1000, 24000, 21000, 24500), (1000, 24500, 21000, 25000)],
    (30, 0): [(12000, -3000, 14000, -2000)],
}
GDS_LABELS = {
    (36, 10): [("A[0]", 2500, -4000), ("Q[0]", 5500, -4000)],
    (42, 10): [("VSS", 11000, 24250), ("VDD", 11000, 24750)],
}

# The delivered view records the GDS lower-left in FOREIGN and uses local geometry.
LEF = """\
VERSION 5.7 ;
BUSBITCHARS "[]" ;
DIVIDERCHAR "/" ;

MACRO tiny
  CLASS BLOCK ;
  FOREIGN tiny 1 -5 ;
  ORIGIN 0 0 ;
  SIZE 20.0000 BY 30.0000 ;
  PIN A[0]
    DIRECTION INPUT ;
    USE SIGNAL ;
    PORT
      LAYER Metal2 ;
        RECT 1.0000 0.0000 2.0000 3.0000 ;
    END
  END A[0]
  PIN Q[0]
    DIRECTION OUTPUT ;
    USE SIGNAL ;
    PORT
      LAYER Metal2 ;
        RECT 4.0000 0.0000 5.0000 3.0000 ;
    END
  END Q[0]
  PIN VDD
    DIRECTION INOUT ;
    USE POWER ;
    PORT
      LAYER Metal3 ;
        RECT 0.0000 29.5000 20.0000 30.0000 ;
    END
  END VDD
  PIN VSS
    DIRECTION INOUT ;
    USE GROUND ;
    PORT
      LAYER Metal3 ;
        RECT 0.0000 29.0000 20.0000 29.5000 ;
    END
  END VSS
  OBS
    LAYER Metal1 ;
        POLYGON 3.0000 5.0000 7.0000 5.0000 7.0000 6.0000 4.0000 6.0000 4.0000 7.0000 3.0000 7.0000 ;
    LAYER Metal2 ;
        RECT 14.0000 6.0000 18.0000 6.5000 ;
  END
END tiny
END LIBRARY
"""
# The antenna fixture (issue #1059), drawn over the fixture: each signal stub
# reaches, through Via1, Metal1 and Contact, a Poly2 wire. A[0]'s ends on an
# n+ diffusion; Q[0]'s crosses a gate, an n+ diffusion and, under an N-well,
# a p+ diffusion.
ANTENNA_ADDS = {
    (22, 0): [(2000, -1900, 2600, -1300), (5000, -1400, 5600, -800), (6000, -1900, 6600, -1300)],
    (32, 0): [(2000, -2000, 2600, -1200), (5000, -1500, 5600, -700)],
    (31, 0): [(6000, -2000, 6600, -1200)],
    (21, 0): [(6000, -2000, 6600, -1200)],
    (30, 0): [(5000, -1900, 6000, -1300)],
    (33, 0): [(2200, -1900, 2300, -1800), (5200, -1950, 5300, -1850), (5950, -1850, 6050, -1750),
              (5200, -1350, 5300, -1250)],
    (34, 0): [(2100, -2100, 2500, -1700), (5100, -2100, 5500, -1700)],
    (35, 0): [(2200, -2300, 2400, -1900), (5200, -2300, 5400, -1900)],
}
ANTENNA_BOXES = {key: GDS_BOXES.get(key, []) + ANTENNA_ADDS.get(key, [])
                 for key in sorted(set(GDS_BOXES) | set(ANTENNA_ADDS))}
ANTENNA_LABELS = dict(GDS_LABELS)
ANTENNA_AREAS = {
    "A[0]": {"gate": 0.0, "diff": 0.36},
    "Q[0]": {"gate": 0.06, "diff": 0.66},
    "VDD": {"gate": 0.0, "diff": 0.0},
    "VSS": {"gate": 0.0, "diff": 0.0},
}
# The two Metal1 pieces the antenna fixture adds, as OBS in the LEF's frame;
# the statements the GDS backs; and the fixture LEF with both.
ANTENNA_OBS = ("        POLYGON 3.0000 5.0000 7.0000 5.0000 7.0000 6.0000 4.0000 6.0000 4.0000 7.0000 3.0000 7.0000 ;",
               "        POLYGON 3.0000 5.0000 7.0000 5.0000 7.0000 6.0000 4.0000 6.0000 4.0000 7.0000 3.0000 7.0000 ;\n"
               "        RECT 1.1000 2.9000 1.5000 3.3000 ;\n        RECT 4.1000 2.9000 4.5000 3.3000 ;")
ANTENNA_PINS = (
    ("    USE SIGNAL ;\n    PORT\n      LAYER Metal2 ;\n        RECT 1.0000 0.0000 2.0000 3.0000 ;",
     "    USE SIGNAL ;\n    ANTENNADIFFAREA 0.3600 ;\n    PORT\n      LAYER Metal2 ;\n"
     "        RECT 1.0000 0.0000 2.0000 3.0000 ;"),
    ("    USE SIGNAL ;\n    PORT\n      LAYER Metal2 ;\n        RECT 4.0000 0.0000 5.0000 3.0000 ;",
     "    USE SIGNAL ;\n    ANTENNAGATEAREA 0.0600 ;\n    ANTENNADIFFAREA 0.6600 ;\n    PORT\n"
     "      LAYER Metal2 ;\n        RECT 4.0000 0.0000 5.0000 3.0000 ;"),
)
ANTENNA_GDS = {"boxes": ANTENNA_BOXES, "labels": ANTENNA_LABELS}


def write_gds(path: str, boxes=GDS_BOXES, labels=GDS_LABELS, shift=(0, 0), pieces=None, dbu=0.001) -> None:
    """Write the fixture; ``shift`` moves every shape and label in the GDS
    frame without changing the design. Each box of ``pieces`` is drawn in a
    child cell of its own, placed once. ``dbu`` scales the whole fixture: its
    coordinates are whole dbu."""
    dx, dy = shift
    ly = kdb.Layout()
    ly.dbu = dbu
    top = ly.create_cell(TOP)
    for (layer, datatype), rects in boxes.items():
        shapes = top.shapes(ly.layer(layer, datatype))
        for x0, y0, x1, y1 in rects:
            shapes.insert(kdb.Box(x0 + dx, y0 + dy, x1 + dx, y1 + dy))
    for (layer, datatype), texts in labels.items():
        shapes = top.shapes(ly.layer(layer, datatype))
        for string, x, y in texts:
            shapes.insert(kdb.Text(string, kdb.Trans(x + dx, y + dy)))
    for (layer, datatype), rects in (pieces or {}).items():
        for x0, y0, x1, y1 in rects:
            child = ly.create_cell("piece")
            child.shapes(ly.layer(layer, datatype)).insert(kdb.Box(0, 0, x1 - x0, y1 - y0))
            top.insert(kdb.CellInstArray(child.cell_index(), kdb.Trans(x0 + dx, y0 + dy)))
    ly.write(path)


def mutated(*replacements: tuple[str, str], text: str = LEF) -> str:
    """A fixture LEF (``text``, the plain one by default) with statements
    rewritten; a replacement that does not apply cannot pass as a passing
    control."""
    for old, new in replacements:
        assert old in text, old
        text = text.replace(old, new)
    return text


# The fixture LEF with the statements the antenna GDS backs, and with the
# two Metal1 pieces as OBS besides.
ANTENNA_LEF = mutated(*ANTENNA_PINS)
FULL_LEF = mutated(ANTENNA_OBS, *ANTENNA_PINS)

A0, WIRE = "RECT 1.0000 0.0000 2.0000 3.0000 ;", "RECT 14.0000 6.0000 18.0000 6.5000 ;"
VSS = "RECT 0.0000 29.0000 20.0000 29.5000 ;"
A0_PIN = FULL_LEF[FULL_LEF.index("  PIN A[0]"):FULL_LEF.index("  PIN Q[0]")]
A0_PORT = A0_PIN[A0_PIN.index("    PORT"):A0_PIN.index("  END A[0]")]
# What the checker must say about each edit of FULL_LEF, in order.
FAULTS = (
    ("MACRO", [("MACRO tiny", "MACRO other"), ("END tiny", "END other")], ["MACRO other, expected tiny"]),
    ("class", [("CLASS BLOCK", "CLASS CORE")], ["CLASS CORE"]),
    ("origin", [("ORIGIN 0 0", "ORIGIN 1 2")], ["ORIGIN (in dbu) (1000, 2000)"]),
    ("no origin", [("  ORIGIN 0 0 ;\n", "")], []),
    ("symmetry", [("  ORIGIN 0 0 ;", "  SYMMETRY X Y R90 ;\n  ORIGIN 0 0 ;")], []),
    ("origin after a SYMMETRY", [("  ORIGIN 0 0 ;", "  SYMMETRY X Y ;\n  ORIGIN 5 5 ;")],
     ["ORIGIN (in dbu) (5000, 5000), expected (0, 0)"]),
    # issue #2720: the SYMMETRY ran on through the ORIGIN, which then read as the default 0 0
    ("origin after a SYMMETRY with no ;", [("  ORIGIN 0 0 ;", "  SYMMETRY X Y\n  ORIGIN 5 5 ;")],
     ["not a readable LEF abstract (cannot read 'SYMMETRY X Y ORIGIN 5 5 ;' (expected only X, Y and R90))"]),
    ("size", [("BY 30.0000", "BY 30.5000")], ["SIZE (in dbu) (20000, 30500), expected (20000, 30000)"]),
    ("no size", [("  SIZE 20.0000 BY 30.0000 ;\n", "")], ["SIZE (in dbu) None"]),
    ("FOREIGN offset", [("tiny 1 -5", "tiny 0 0")], ["FOREIGN (in dbu) ('tiny', 0, 0), expected ('tiny', 1000, -5000)"]),
    ("FOREIGN cell", [("FOREIGN tiny", "FOREIGN other")], ["FOREIGN (in dbu) ('other'"]),
    ("no FOREIGN", [("  FOREIGN tiny 1 -5 ;\n", "")], ["FOREIGN (in dbu) None"]),
    ("two macros", [("END LIBRARY\n", FULL_LEF)], ["expected exactly one MACRO, found 2"]),
    ("malformed", [("END tiny\n", "")], ["not a readable LEF abstract (unclosed block at the end of the file)"]),
    ("off grid", [(WIRE, WIRE.replace("6.5000", "6.5004"))], ["6.5004 is off the 0.001 um grid"]),
    ("origin a billionth off", [("ORIGIN 0 0", "ORIGIN 0.0000000010 0")], ["0.0000000010 is off the 0.001 um grid"]),
    ("decimal point lost", [(WIRE, WIRE.replace("18.0000", "180000000"))], ["180000000 is beyond the coordinates a layout holds"]),
    ("statement after a comment and a bare CR", [(WIRE, WIRE + " # c\r RECT 0 0 1 1 ;")],
     ["Metal2: 0 um^2 of drawn metal in neither PIN nor OBS, 1 um^2"]),
    ("short numbers", [(A0, "RECT 1 0.0 2.0\n 3 ;")], []),
    ("missing pin", [(A0_PIN, ""), (WIRE, WIRE + "\n" + A0)], ["missing pins: ['A[0]']"]),
    ("repeated pin", [(A0_PIN, A0_PIN * 2)], ["unexpected or repeated pins: ['A[0]']"]),
    ("extra pin", [("  OBS\n", A0_PIN.replace("A[0]", "X") + "  OBS\n")],
     ["unexpected or repeated pins: ['X']", "X: DIRECTION INPUT, expected None", "X: GDS layer of each label []"]),
    ("direction", [("DIRECTION OUTPUT", "DIRECTION INPUT")], ["Q[0]: DIRECTION INPUT, expected OUTPUT"]),
    ("supply use", [("USE POWER", "USE SIGNAL")], ["VDD: USE SIGNAL, expected POWER"]),
    ("signal use", [(A0_PIN, A0_PIN.replace("SIGNAL", "GROUND"))], ["A[0]: USE GROUND, expected SIGNAL"]),
    ("port layer", [(A0_PORT, A0_PORT.replace("Metal2", "Metal3"))],
     ["A[0]: PORT [[('Metal3', ['RECT'])]]", "Metal2: 3 um^2 of drawn metal in neither", "Metal3: 0 um^2"]),
    ("no port", [(A0_PORT, ""), (WIRE, WIRE + "\n" + A0)], ["A[0]: PORT [], expected"]),
    ("two ports", [(A0_PORT, A0_PORT * 2)], ["A[0]: PORT [[('Metal2', ['RECT'])], [('Metal2', ['RECT'])]]"]),
    ("GDS coordinates", [(A0, "RECT 1 -5 2 -2 ;")],
     ["A[0]: PORT (1,-5;2,-2) um does not contain its GDS label at 1.5,1", "does not reach the bottom edge", "Metal2: 3"]),
    ("signal edge", [(A0, "RECT 1 0.5 2 3 ;"), (WIRE, WIRE + "\nRECT 1 0 2 0.5 ;")], ["A[0]: PORT (1,0.5;2,3) um does not reach"]),
    ("supply edge", [(VSS, "RECT 1 29 19 29.5 ;"), (WIRE, WIRE + "\nLAYER Metal3 ;\nRECT 0 29 1 29.5 ;\nRECT 19 29 20 29.5 ;")],
     ["VSS: PORT (1,29;19,29.5) um touches no edge"]),
    ("supply at the left edge", [(VSS, "RECT 0 29 19 29.5 ;"), (WIRE, WIRE + "\nLAYER Metal3 ;\nRECT 19 29 20 29.5 ;")], []),
    ("supply at the right edge", [(VSS, "RECT 1 29 20 29.5 ;"), (WIRE, WIRE + "\nLAYER Metal3 ;\nRECT 0 29 1 29.5 ;")], []),
    ("metal not covered", [("        " + WIRE + "\n", "")], ["Metal2: 2 um^2 of drawn metal in neither PIN nor OBS, 0 um^2"]),
    ("OBS over nothing", [(WIRE, "RECT 17 6 21 6.5 ;")], ["Metal2: 1.5 um^2 of drawn metal in neither PIN nor OBS, 1.5 um^2"]),
    ("polygon", [("7.0000 5.0000 7.0000 6.0000", "6.0000 5.0000 6.0000 6.0000")], ["Metal1: 1 um^2"]),
    ("other layer", [(WIRE, WIRE + "\nLAYER Metal4 ;\nRECT 0 0 1 1 ;")], ["LEF layer Metal4 is not one"]),
    ("no area", [("    ANTENNADIFFAREA 0.3600 ;\n", "")], ["A[0]: states the antenna areas []"]),
    ("area off by one digit", [("AREA 0.3600", "AREA 0.3601")], ["A[0]: states the antenna areas [('ANTENNADIFFAREA', 0.3601, None)]"]),
    ("area that is no number", [("AREA 0.3600", "AREA nan")], ["A[0]: states the antenna areas [('ANTENNADIFFAREA', nan, None)]"]),
    ("area on a layer", [("AREA 0.3600", "AREA 0.3600 LAYER Metal2")], ["A[0]: states"]),
    ("area twice", [("    ANTENNADIFFAREA 0.3600 ;\n", "    ANTENNADIFFAREA 0.3600 ;\n" * 2)], ["A[0]: states"]),
    ("area of no gate", [("ANTENNADIFFAREA 0.3600 ;", "ANTENNADIFFAREA 0.3600 ;\n ANTENNAGATEAREA 0.06 ;")], ["A[0]: states"]),
    ("area on a supply", [("USE POWER ;", "USE POWER ;\n ANTENNADIFFAREA 1 ;")], ["VDD: states"]),
)


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed")
class CheckLef(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.gds, self.lef, self.bare = (str(Path(tmp.name) / n) for n in ("tiny.gds", "tiny.lef", "bare.lef"))
        write_gds(self.gds, **ANTENNA_GDS)

    def errors(self, text: str = FULL_LEF, top: str = TOP) -> list[str]:
        Path(self.lef).write_text(text)
        return check_lef.check(self.lef, self.gds, top=top, names=NAMES, directions=DIRECTIONS)

    def expect(self, found: list[str], wanted: list[str]) -> None:
        self.assertEqual(len(found), len(wanted), found)
        for error, part in zip(found, wanted):
            self.assertIn(part, error)

    def test_each_fault_in_the_lef(self):
        for what, edits, wanted in FAULTS:
            with self.subTest(what):
                self.expect(self.errors(mutated(*edits, text=FULL_LEF)), wanted)

    def test_each_fault_in_the_gds(self):
        labels, boxes, a0, q0 = ANTENNA_LABELS, ANTENNA_BOXES, ("A[0]", 2500, -4000), ("Q[0]", 5500, -4000)
        (x0, y0, x1, y1), *metal2 = boxes[(36, 0)]  # A[0]'s stub, then the rest of Metal2
        lower, upper = boxes[(42, 0)]  # the VSS strap, and the VDD strap that touches it
        low = {**boxes, (42, 0): [(1000, 1000, 21000, 1500), upper]}
        tall = {"boxes": {**boxes, (42, 0): [(1000, 10000, 21000, 24500), upper]}}
        tall_vss = [(VSS, "RECT 0 15 20 29.5 ;")]

        def at(name, x, y, layer=(36, 10)):  # the fixture with one label moved
            kept = {pair: [text for text in texts if text[0] != name] for pair, texts in labels.items()}
            return {"labels": {**kept, layer: [*kept.get(layer, []), (name, x, y)]}}

        def bare(where, layer, area):  # what a label with too little metal under it is told
            return f"{where} um in the GDS frame: {layer} metal does not cover {area} dbu^2 of the 4 x 4 dbu square"

        for what, gds, edits, wanted in (
            ("moved", {"shift": (7000, 3000)}, [("tiny 1 -5", "tiny 8 -2")], []),
            # one label for each pin, on the label layer of its metal, and no other text
            ("no label", {"labels": {**labels, (36, 10): [a0]}}, [], ["Q[0]: GDS layer of each label [], expected ['36/10']"]),
            ("two labels", {"labels": {**labels, (36, 10): [a0, q0, q0]}}, [],
             ["Q[0]: GDS layer of each label ['36/10', '36/10'], expected ['36/10']"]),
            ("label on Metal1", at("A[0]", 2500, -4000, (34, 10)), [], ["A[0]: GDS layer of each label ['34/10'], expected ['36/10']"]),
            ("label on Poly2", at("A[0]", 2500, -4000, (30, 10)), [], ["label ['30/10'], expected ['36/10']"]),
            ("label on a datatype that is not measured", at("A[0]", 2500, -4000, (36, 1)), [],
             ["A[0]: GDS layer of each label ['36/1'], expected ['36/10']"]),
            ("signal label on its drawing layer", at("A[0]", 2500, -4000, (36, 0)), [],
             ["A[0]: GDS layer of each label ['36/0'], expected ['36/10']"]),
            ("supply label on its drawing layer", at("VDD", 11000, 24750, (42, 0)), [],
             ["VDD: GDS layer of each label ['42/0'], expected ['42/10']"]),
            ("supply label on the signals' label layer", at("VDD", 11000, 24750, (36, 10)), [],
             ["VDD: GDS layer of each label ['36/10'], expected ['42/10']"]),
            ("unrelated text", {"labels": {**labels, (63, 63): [("note", 9000, 9000)]}}, [],
             ["GDS text that labels no pin: ['note on 63/63']"]),
            ("unrelated text on a label layer, twice", {"labels": {**labels, (36, 10): [a0, q0, *[("note", 17000, 1250)] * 2]}}, [],
             ["GDS text that labels no pin: ['note on 36/10', 'note on 36/10']"]),
            # the 4 x 4 dbu square centred on a label is all drawn metal of its own layer
            ("A on the edge of its stub", at("A[0]", x0, -4000), [], [bare("A[0]: GDS label at 2,-4", "36/0", 8)]),
            ("A one dbu in", at("A[0]", x0 + 1, -4000), [], [bare("A[0]: GDS label at 2.001,-4", "36/0", 4)]),
            ("A two dbu in", at("A[0]", x0 + 2, -4000), [], []),
            ("A one dbu below the top of its stub", at("A[0]", 2500, y1 - 1), [], [bare("A[0]: GDS label at 2.5,-2.001", "36/0", 4)]),
            ("A in the corner of its stub", at("A[0]", x0 + 2, y1 - 2), [], []),
            ("strip of the stub on another datatype", {**at("A[0]", x0 + 2, -4000), "boxes": {
                **boxes, (36, 0): [(x0 + 1, y0, x1, y1), *metal2], (36, 1): [(x0, y0, x0 + 1, y1)]}}, [],
             [bare("A[0]: GDS label at 2.002,-4", "36/0", 4)]),
            ("stub on another datatype", {"boxes": {**boxes, (36, 0): metal2, (36, 1): [(x0, y0, x1, y1)]}}, [],
             [bare("A[0]: GDS label at 2.5,-4", "36/0", 16)]),
            # an outline on a layer of its own keeps the bounding box the stubs gave it
            ("no Metal2 drawn", {"boxes": {**{pair: rects for pair, rects in boxes.items() if pair != (36, 0)},
                                           (1, 0): [(1000, -5000, 21000, 25000)]}}, [],
             [bare("A[0]: GDS label at 2.5,-4", "36/0", 16), bare("Q[0]: GDS label at 5.5,-4", "36/0", 16),
              "Metal2: 0 um^2 of drawn metal in neither PIN nor OBS, 8 um^2"]),
            ("stub in two instances that touch under the label", {"boxes": {**boxes, (36, 0): metal2}, "pieces": {
                (36, 0): [(x0, y0, 2500, y1), (2500, y0, x1, y1)]}}, [], []),
            ("stub in two instances one dbu apart", {"boxes": {**boxes, (36, 0): metal2}, "pieces": {
                (36, 0): [(x0, y0, 2499, y1), (2500, y0, x1, y1)]}}, [],
             [bare("A[0]: GDS label at 2.5,-4", "36/0", 4), "Metal2: 0 um^2 of drawn metal in neither PIN nor OBS, 0.003 um^2"]),
            ("VDD on the outer edge of its strap", at("VDD", 11000, 25000, (42, 10)), [], [bare("VDD: GDS label at 11,25", "42/0", 8)]),
            ("VDD where the two straps touch", at("VDD", 11000, 24500, (42, 10)), [], []),
            ("straps in two instances that touch under VDD", {**at("VDD", 11000, 24500, (42, 10)), "boxes": {
                pair: rects for pair, rects in boxes.items() if pair != (42, 0)}, "pieces": {(42, 0): [lower, upper]}}, [], []),
            ("straps in two instances one dbu apart", {**at("VDD", 11000, 24500, (42, 10)), "boxes": {
                pair: rects for pair, rects in boxes.items() if pair != (42, 0)},
                "pieces": {(42, 0): [(*lower[:3], lower[3] - 1), upper]}}, [],
             [bare("VDD: GDS label at 11,24.5", "42/0", 4), "Metal3: 0 um^2 of drawn metal in neither PIN nor OBS, 0.02 um^2"]),
            ("strap on another datatype", {"boxes": {**boxes, (42, 0): [lower], (42, 1): [upper]}}, [],
             [bare("VDD: GDS label at 11,24.75", "42/0", 16)]),
            # the label and the PORT each answer for the place they are in
            ("label elsewhere", {"labels": {**labels, (36, 10): [a0, ("Q[0]", 16000, 1250)]}}, [],
             ["Q[0]: PORT (4,0;5,3) um does not contain its GDS label at 15,6.25"]),
            ("label off all metal", at("Q[0]", 9000, 9000), [],
             [bare("Q[0]: GDS label at 9,9", "36/0", 16), "Q[0]: PORT (4,0;5,3) um does not contain its GDS label at 8,14"]),
            ("signal label high in its stub", at("A[0]", 2500, y1 - 2), [], []),
            ("wider stub", {"boxes": {**boxes, (36, 0): [*boxes[(36, 0)], (1000, -5000, 2000, -2000)]}}, [], ["Metal2: 3 um^2"]),
            ("other datatype", {"boxes": {**boxes, (34, 16): [(8000, 1000, 9000, 2000)]}}, [], ["Metal1: 1 um^2"]),
            ("low supply", {"boxes": low, **at("VSS", 11000, 1250, (42, 10))}, [(VSS, "RECT 0 6 20 6.5 ;")],
             ["VSS: GDS label at 11,1.25 um in the GDS frame is below the top 12 um",
              "VSS: PORT (0,6;20,6.5) um is not in the top 12 um"]),
            ("tall supply, label one dbu below the top 12 um", {**tall, **at("VSS", 11000, 12999, (42, 10))}, tall_vss,
             ["VSS: GDS label at 11,12.999 um in the GDS frame is below the top 12 um"]),
            ("tall supply, label 12 um below the top", {**tall, **at("VSS", 11000, 13000, (42, 10))}, tall_vss, []),
            ("unmeasurable", {"boxes": {**boxes, (55, 0): [(5000, -1400, 5600, -800)]}}, [], ["not measurable (the layout draws Dualgate"]),
        ):
            with self.subTest(what):
                write_gds(self.gds, **{**ANTENNA_GDS, **gds})
                self.expect(self.errors(mutated(*edits, text=FULL_LEF)), wanted)
        self.expect(self.errors(top="absent"), ["no top cell absent"])

    def test_the_top_band_ends_at_the_last_whole_dbu_inside_it(self):
        # 12 um is 685.7 dbu of 0.0175 um, so 686 dbu below the top is out of the band. The VSS
        # PORT ends at the label's height and the rest of its strap is OBS: both meet the limit.
        scale = Decimal("17.5")  # from the fixture's 0.001 um
        text = "".join(line if line.startswith("VERSION") else re.sub(
            r"(?<= )-?\d+(\.\d+)?(?= )", lambda number: str(Decimal(number[0]) * scale ** (1 + ("ANTENNA" in line))), line)
            for line in FULL_LEF.splitlines(keepends=True))
        vss, wire = "RECT 0.00000 507.50000 350.00000 516.25000 ;", "RECT 245.00000 105.00000 315.00000 113.75000 ;"
        for below, wanted in (
            (685, []),
            (686, ["VSS: GDS label at 192.5,425.495 um in the GDS frame is below the top 12 um",
                   "VSS: PORT (0,507.5;350,512.995) um is not in the top 12 um"]),
        ):
            with self.subTest(below=below):
                y = 25000 - below
                write_gds(self.gds, boxes=ANTENNA_BOXES, dbu=0.0175, labels={
                    **ANTENNA_LABELS, (42, 10): [("VSS", 11000, y), ("VDD", 11000, 24750)]})
                cut = (y + 5000) * Decimal("0.0175")  # in the LEF's frame
                self.expect(self.errors(mutated(
                    (vss, f"RECT 0 507.5 350 {cut} ;"),
                    (wire, f"{wire}\nLAYER Metal3 ;\nRECT 0 {cut} 350 516.25 ;"), text=text)), wanted)

    def test_the_slice_buses_run_left_to_right_by_bit_number(self):
        # The LEF and the GDS agree on every pin in each case: only the order differs.
        for bus in check_lef.SLICE_BUSES:
            low, high = f"{bus}[2]", f"{bus}[10]"  # in order as numbers, reversed as text
            for what, left, right, at_right, wanted in (
                ("in order", low, high, (5500, -4000), []),
                ("reversed", high, low, (5500, -4000),
                 [f"{bus}[i]: the GDS labels do not run left to right as i increases: "
                  f"{bus}[10] at 2.5,-4 um is not right of {bus}[2] at 5.5,-4 um, both in the GDS frame"]),
                ("at one x", low, high, (2500, -3000),
                 [f"{high}: PORT (4,0;5,3) um does not contain its GDS label at 1.5,2",
                  f"{bus}[i]: the GDS labels do not run left to right as i increases: "
                  f"{bus}[10] at 2.5,-3 um is not right of {bus}[2] at 2.5,-4 um, both in the GDS frame"]),
            ):
                with self.subTest(bus=bus, what=what):
                    write_gds(self.gds, boxes=ANTENNA_BOXES, labels={
                        **ANTENNA_LABELS, (36, 10): [(left, 2500, -4000), (right, *at_right)]})
                    Path(self.lef).write_text(mutated(("A[0]", left), ("Q[0]", right), text=FULL_LEF))
                    self.expect(check_lef.check(self.lef, self.gds, top=TOP, names=[left, right, "VDD", "VSS"],
                                                directions={**DIRECTIONS, left: "INPUT", right: "OUTPUT"}), wanted)

    def test_text_in_any_cell_is_read(self):
        for what, string, pair, x, y, placed, wanted in (
            ("a note in a child", "note", (1, 0), 9000, 9000, True, ["GDS text that labels no pin: ['note on 1/0']"]),
            ("a second label in a child", "A[0]", (36, 10), 9000, 9000, True,
             ["A[0]: GDS layer of each label ['36/10', '36/10'], expected ['36/10']",
              "A[0]: GDS label at 9,9 um in the GDS frame: 36/0 metal does not cover 16 dbu^2",
              "A[0]: PORT (1,0;2,3) um does not contain its GDS label at 8,14"]),
            ("a label in a cell the top does not place", "A[0]", (36, 10), 2500, -4000, False,
             ["GDS text in cells that tiny does not place: ['A[0] on 36/10 in child']"]),
            ("a note in a cell the top does not place", "note", (63, 63), 9000, 9000, False,
             ["GDS text in cells that tiny does not place: ['note on 63/63 in child']"]),
        ):
            with self.subTest(what):
                write_gds(self.gds, **ANTENNA_GDS)
                ly = kdb.Layout()
                ly.read(self.gds)
                child = ly.create_cell("child")
                child.shapes(ly.layer(*pair)).insert(kdb.Text(string, kdb.Trans(x, y)))
                if placed:
                    ly.cell(TOP).insert(kdb.CellInstArray(child.cell_index(), kdb.Trans()))
                ly.write(self.gds)
                self.expect(self.errors(), wanted)

    def test_a_label_in_a_child_cell_is_read_where_it_is_placed(self):
        write_gds(self.gds, **{**ANTENNA_GDS, "labels": {**ANTENNA_LABELS, (36, 10): [("Q[0]", 5500, -4000)]}})
        ly = kdb.Layout()
        ly.read(self.gds)
        child = ly.create_cell("child")
        child.shapes(ly.layer(36, 10)).insert(kdb.Text("A[0]", kdb.Trans(100, 200)))
        # rotated by 90 degrees, (100, 200) lands on (2500, -4000)
        ly.cell(TOP).insert(kdb.CellInstArray(child.cell_index(), kdb.Trans(1, False, 2700, -4100)))
        ly.write(self.gds)
        self.assertEqual(self.errors(), [])

    def test_the_reader_is_the_one_the_other_checks_import(self):
        self.assertIs(check_lef.parse_lef, parse_lef)  # views/lef_syntax.py's (issue #875)
        self.assertIs(check_lef.LefError, LefError)

    def cli(self, *args: str, lef: str | None = FULL_LEF) -> tuple[int, str]:
        if lef is not None:
            Path(self.lef).write_bytes(lef.encode())
        out = io.StringIO()
        with (patch.object(sys, "argv", ["check_lef.py", "--lef", self.lef, "--gds", self.gds, *args]),
              patch.object(check_lef, "TOP", TOP), redirect_stdout(out),
              patch.object(check_lef.check_macro_pins, "expected", return_value=NAMES)):
            return check_lef.main(), out.getvalue()

    def test_the_command_line(self):
        bare = "".join(l for l in FULL_LEF.splitlines(keepends=True) if "ANTENNA" not in l)
        for what, abstract, lef, status, wanted in (
            ("same", bare, FULL_LEF, 0, "byte-identical"),
            ("drift", bare.replace("SIZE 20", "SIZE 21"), FULL_LEF, 1, "-  SIZE 21.0000 BY 30.0000 ;\n+  SIZE 20.0000"),
            ("line endings", bare, FULL_LEF.replace("\n", "\r\n"), 1, "only the line endings differ"),
            ("already annotated", FULL_LEF, FULL_LEF, 1, "already carries an ANTENNA"),
        ):
            with self.subTest(what):
                Path(self.bare).write_text(abstract)
                code, out = self.cli("--abstract", self.bare, "--controls", lef=lef)
                self.assertEqual((code, out.startswith("FAIL: ")), (status, status == 1), out)
                self.assertIn(wanted, out)
        code, out = self.cli("--controls")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"^PASS: MACRO tiny, SIZE 20 BY 30 um.* 4 pins.* 2 signal pins.*\(8 shapes\).*\(1, -5\).*"
                              r" 1 ANTENNAGATEAREA and 2 ANTENNADIFFAREA .*; 3 negative controls reported\n$")
        code, out = self.cli(lef=FULL_LEF.replace("CLASS BLOCK", "CLASS CORE"))
        self.assertEqual((code, out.splitlines()[1:]), (1, ["  CLASS CORE, expected BLOCK"]))
        for missing in (self.gds, self.lef):
            os.remove(missing)
            code, out = self.cli(lef=None)
            self.assertEqual((code, out.startswith("FAIL: ")), (1, True), out)

    def test_a_label_the_antenna_step_cannot_use_is_still_named(self):
        Path(self.bare).write_text("".join(l for l in FULL_LEF.splitlines(keepends=True) if "ANTENNA" not in l))
        q0 = ("Q[0]", 5500, -4000)
        for what, signals, stopped, wanted in (
            ("not on a label layer", {(36, 10): [q0], (36, 1): [("A[0]", 2500, -4000)]},
             "PIN A[0] has no GDS label on a routing layer",
             ["A[0]: GDS layer of each label ['36/1'], expected ['36/10']"]),
            ("on no metal", {(36, 10): [q0, ("A[0]", 2500, -1000)]}, "GDS label(s) on no drawn metal of a net: ['A[0]']",
             ["A[0]: GDS label at 2.5,-1 um in the GDS frame: 36/0 metal does not cover 16 dbu^2",
              "A[0]: PORT (1,0;2,3) um does not contain its GDS label at 1.5,4"]),
        ):
            with self.subTest(what):
                write_gds(self.gds, boxes=ANTENNA_BOXES, labels={**ANTENNA_LABELS, **signals})
                code, out = self.cli("--abstract", self.bare, "--controls")
                self.assertEqual(code, 1, out)
                self.expect(out.splitlines(), ["FAIL: ", stopped, *wanted])

    def test_a_control_that_is_not_reported_fails(self):
        real = check_lef.antenna_errors
        for what, hide in (("a gate area", "0.0699"), ("a missing diffusion", "areas []"), ("an area on VDD", "VDD")):
            with self.subTest(what), patch.object(check_lef, "antenna_errors", lambda pins, areas: [
                    e for e in real(pins, areas) if hide not in e]):
                code, out = self.cli("--controls")
                self.assertEqual((code, len(out.splitlines())), (1, 2), out)
                self.assertIn(f"negative control: {what}", out)


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed")
class Antenna(unittest.TestCase):
    """``views/antenna.py`` alone: what it measures, what it writes and what
    it refuses (issue #1059)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.gds = str(Path(self._tmp.name) / "antenna.gds")
        write_gds(self.gds, **ANTENNA_GDS)
        self.layout = antenna._read(self.gds)

    def tearDown(self):
        self._tmp.cleanup()

    def test_the_areas_are_the_hand_computed_ones(self):
        areas = antenna.measure(self.layout, top=TOP)
        lef_areas = antenna.measure(self.layout, top=TOP, include_metal=False)
        self.assertEqual(lef_areas, {pin: {"gate": values["gate"], "diff": values["diff"]}
                                     for pin, values in areas.items()})
        self.assertEqual(sorted(areas), sorted(ANTENNA_AREAS))
        for pin, expected in ANTENNA_AREAS.items():
            for kind in ("gate", "diff"):
                self.assertAlmostEqual(areas[pin][kind], expected[kind], places=9, msg=(pin, kind))

    def test_the_metal_of_a_pin_net_is_measured_for_the_record(self):
        areas = antenna.measure(self.layout, top=TOP)
        for pin, layer, area, side in (("A[0]", "Metal2", 3.0, 4.32), ("A[0]", "Metal1", 0.16, 0.864),
                                       ("A[0]", "poly2", 0.0, 0.0), ("Q[0]", "poly2", 0.6, 1.728)):
            with self.subTest(pin=pin, layer=layer):
                metal = areas[pin]["metal"][layer]
                self.assertAlmostEqual(metal["area"], area)
                self.assertAlmostEqual(metal["side"], side)

    def test_metal_measurement_includes_unprobed_polygons_on_the_same_layer(self):
        # Metal1 joins two Metal2 squares through Via1. Only the first square
        # touches the pin probe, at its corner.
        boxes = {
            (34, 0): [(0, 0, 3000, 1000)],
            (35, 0): [(400, 400, 600, 600), (2400, 400, 2600, 600)],
            (36, 0): [(0, 0, 1000, 1000), (2000, 0, 3000, 1000)],
        }
        write_gds(self.gds, boxes=boxes, labels={(36, 10): [("PIN", -1, -1)]})
        areas = antenna.measure(antenna._read(self.gds), top=TOP)
        self.assertEqual(areas["PIN"]["metal"]["Metal2"], {"area": 2.0, "side": 4.32})

    def test_a_layout_with_no_poly2_measures_no_gate(self):
        boxes = {key: rects for key, rects in ANTENNA_BOXES.items() if key != (30, 0)}
        write_gds(self.gds, boxes=boxes)
        layout = antenna._read(self.gds)
        self.assertIsNone(layout.find_layer(*antenna.DRAWN["poly2"]))
        areas = antenna.measure(layout, top=TOP)
        expected = {"A[0]": 0.36, "Q[0]": 0.0, "VDD": 0.0, "VSS": 0.0}
        self.assertEqual(sorted(areas), sorted(expected))
        for pin, diff in expected.items():
            self.assertAlmostEqual(areas[pin]["gate"], 0.0, places=9, msg=pin)
            self.assertAlmostEqual(areas[pin]["diff"], diff, places=9, msg=pin)
        self.assertEqual(areas["Q[0]"]["metal"]["poly2"], {"area": 0.0, "side": 0.0})

    def test_the_statements_it_adds_are_the_ones_the_checker_reads(self):
        areas = antenna.measure(self.layout, top=TOP)
        self.assertEqual(antenna.add_to_lef(LEF, areas), ANTENNA_LEF)
        self.assertEqual(antenna.statements("VDD", areas), [])

    def test_a_lef_that_already_carries_a_statement_is_refused(self):
        with self.assertRaisesRegex(antenna.AntennaError, "already carries an ANTENNA statement"):
            antenna.add_to_lef(ANTENNA_LEF, ANTENNA_AREAS)

    def test_a_pin_without_a_label_and_a_label_without_a_pin_are_refused(self):
        areas = antenna.measure(self.layout, top=TOP)
        with self.assertRaisesRegex(antenna.AntennaError, "PIN A\\[1\\] has no GDS label"):
            antenna.add_to_lef(mutated(("PIN A[0]", "PIN A[1]")), areas)
        spare = {**ANTENNA_LABELS, (36, 10): GDS_LABELS[(36, 10)] + [("SPARE", 17000, 1250)]}
        write_gds(self.gds, labels=spare)
        areas = antenna.measure(antenna._read(self.gds), top=TOP)
        with self.assertRaisesRegex(antenna.AntennaError, r"GDS label\(s\) with no PIN to carry them: \['SPARE'\]"):
            antenna.add_to_lef(LEF, areas)

    def test_a_dualgate_layer_is_refused_not_approximated(self):
        boxes = {**ANTENNA_BOXES, (55, 0): [(5000, -1400, 5600, -800)]}
        write_gds(self.gds, boxes=boxes)
        with self.assertRaisesRegex(antenna.AntennaError, "the layout draws Dualgate"):
            antenna.measure(antenna._read(self.gds), top=TOP)

    def test_a_label_on_no_metal_is_refused(self):
        labels = {**ANTENNA_LABELS, (36, 10): [("A[0]", 2500, -1000), ("Q[0]", 5500, -4000)]}
        write_gds(self.gds, labels=labels)
        with self.assertRaisesRegex(antenna.AntennaError, "on no drawn metal of a net: \\[\\'A\\[0\\]\\'\\]"):
            antenna.measure(antenna._read(self.gds), top=TOP)

    def test_a_label_over_a_via_with_no_metal_is_refused(self):
        # Via1 on Metal1, no Metal2 over it: probe_net() finds a net there.
        boxes = {(34, 0): [(0, 0, 1000, 1000)], (35, 0): [(400, 400, 600, 600)]}
        write_gds(self.gds, boxes=boxes, labels={(36, 10): [("PIN", 500, 500)]})
        layout = antenna._read(self.gds)
        with self.assertRaisesRegex(antenna.AntennaError, r"on no drawn metal of a net: \['PIN'\]"):
            antenna.measure(layout, top=TOP)
        write_gds(self.gds, boxes={**boxes, (36, 0): [(0, 0, 1000, 1000)]}, labels={(36, 10): [("PIN", 500, 500)]})
        self.assertEqual(antenna.measure(antenna._read(self.gds), top=TOP)["PIN"]["metal"]["Metal1"]["area"], 1.0)

    def test_a_label_touching_two_polygons_is_refused(self):
        # Two Metal2 boxes 2 dbu apart with the label between them; Metal1
        # and Via1 put both on one net in the second layout.
        apart = {(36, 0): [(0, 0, 1000, 1000), (1002, 0, 2000, 1000)]}
        joined = {**apart, (34, 0): [(0, 0, 2000, 1000)], (35, 0): [(400, 400, 600, 600), (1400, 400, 1600, 600)]}
        for boxes in (apart, joined):
            with self.subTest(layers=sorted(boxes)):
                write_gds(self.gds, boxes=boxes, labels={(36, 10): [("PIN", 1001, 500)]})
                with self.assertRaisesRegex(antenna.AntennaError, "label PIN touches 2 Metal2 polygons"):
                    antenna.measure(antenna._read(self.gds), top=TOP)

    def test_a_via_of_another_net_beside_the_label_is_never_measured(self):
        # Metal2 touches the probe at one corner. A Via1 with no Metal2 over
        # it, on another net, touches the opposite corner, and klayout
        # 0.30.14's probe_net() answers with the via's net.
        boxes = {(36, 0): [(0, 0, 1000, 1000)], (34, 0): [(-1000, -1000, -2, -2)], (35, 0): [(-200, -200, -2, -2)]}
        write_gds(self.gds, boxes=boxes, labels={(36, 10): [("PIN", -1, -1)]})
        try:
            areas = antenna.measure(antenna._read(self.gds), top=TOP)
        except antenna.AntennaError as exc:
            self.assertEqual(str(exc), "label PIN: the net probed there is not the one of the Metal2 polygon under it")
        else:  # a probe_net() that answers with the Metal2's net is right as well
            self.assertEqual(areas["PIN"]["metal"]["Metal2"], {"area": 1.0, "side": 2.16})
            self.assertEqual(areas["PIN"]["metal"]["Metal1"], {"area": 0.0, "side": 0.0})


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed")
class MacroPlacement(unittest.TestCase):
    def test_committed_gds_lands_at_the_def_placement(self):
        # Exercise the consumer's LEF/DEF reader, substituting the actual macro GDS.
        with tempfile.TemporaryDirectory() as tmp:
            design = Path(tmp) / "placed.def"
            design.write_text("""VERSION 5.8 ;
DESIGN placed ;
UNITS DISTANCE MICRONS 1000 ;
DIEAREA ( 0 0 ) ( 800000 800000 ) ;
COMPONENTS 1 ;
- mem sram_256x32 + PLACED ( 40000 40000 ) N ;
END COMPONENTS
END DESIGN
""")
            options = kdb.LoadLayoutOptions()
            config = options.lefdef_config
            config.lef_files = [str(Path(ROOT) / check_lef.LEF)]
            config.macro_layout_files = [str(Path(ROOT) / check_lef.GDS)]
            config.macro_resolution_mode = 0  # substitute the GDS cell named by FOREIGN
            options.lefdef_config = config
            layout = kdb.Layout()
            layout.read(str(design), options)

        instance, = layout.top_cell().each_inst()
        self.assertEqual(instance.cell.name, check_lef.TOP)
        self.assertEqual(instance.dbbox().p1, kdb.DPoint(40, 40))


# Every line ending str.splitlines() splits at.
ENDINGS = ("\n", "\r", "\r\n", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")


class LefSyntax(unittest.TestCase):
    """views/lef_syntax.py alone, which needs no klayout."""

    def test_layout_of_the_text_does_not_matter(self):
        plain, = parse_lef(ANTENNA_LEF)
        self.assertEqual(plain["size"], (20.0, 30.0))
        self.assertEqual(plain["pins"][1]["antenna"], [("ANTENNAGATEAREA", 0.06, None), ("ANTENNADIFFAREA", 0.66, None)])
        self.assertEqual(plain["obs"][0]["layers"][1], ("Metal2", [("RECT", [14.0, 6.0, 18.0, 6.5])]))
        wrapped = ANTENNA_LEF.replace(" ;\n", "  # not the end ;\n\n  ;\n").replace("POLYGON", "POLYGON # END\n")
        self.assertEqual(parse_lef(wrapped), [plain])
        for text in (ANTENNA_LEF, wrapped, ANTENNA_LEF.replace("  END\nEND tiny", "  END # OBS\nEND tiny"),
                     ANTENNA_LEF.replace("    LAYER Metal2 ;\n        RECT 14", "    LAYER Metal2 ; # of the wire\n        RECT 14")):
            self.assertEqual(parse_lef(text, skip_obs=True), [{**plain, "obs": []}])

    def test_every_line_ending_ends_a_line_and_its_comment(self):
        plain, = parse_lef(ANTENNA_LEF)
        commented = ANTENNA_LEF.replace("  CLASS BLOCK ;\n", "  # CLASS CORE ;\n  CLASS BLOCK ;\n")
        for ending in ENDINGS:
            with self.subTest(ending=ending):
                text = commented.replace("\n", ending)
                # a comment that ran past its line ending would hide the CLASS
                self.assertEqual(parse_lef(text), [plain])
                self.assertEqual(parse_lef(text, skip_obs=True), [{**plain, "obs": []}])
                with self.assertRaisesRegex(LefError, "^END closes nothing that is open$"):  # its name is on the next line
                    parse_lef(text.replace("END VSS", "END" + ending + "VSS"))

    def test_numbers_are_converted_from_their_text(self):
        macro, = parse_lef(LEF, number=Decimal)
        self.assertEqual([str(v) for v in macro["size"]], ["20.0000", "30.0000"])
        self.assertEqual(str(macro["pins"][0]["ports"][0]["layers"][0][1][0][1]), str([Decimal(v) for v in A0.split()[1:5]]))

    def test_a_symmetry_is_checked_and_not_kept(self):
        text = mutated(("  ORIGIN 0 0 ;", "  SYMMETRY X Y R90 ;\n  ORIGIN 0 0 ;"))
        for skip_obs in (False, True):
            with self.subTest(skip_obs=skip_obs):
                self.assertEqual(parse_lef(text, skip_obs=skip_obs), parse_lef(LEF, skip_obs=skip_obs))

    def test_what_is_not_read_is_refused(self):
        for old, new, message in (
            (A0, "PATH 1 0 1 3 ;", "PATH: not read inside PORT"),
            (WIRE, "VIA via1 ;", "VIA: not read inside OBS"),
            ("USE SIGNAL ;", "ANTENNAPARTIALMETALAREA 1 ;", "not read inside PIN"),
            ("MACRO tiny", "MACRO tiny\n ANTENNAGATEAREA 1 ;", "not read inside MACRO"),
            ("MACRO tiny", "SIZE 1 BY 1 ;\nMACRO tiny", "not read outside a MACRO"),
            ("  OBS\n", "  OBS\n ;\n", ";: not read"),
            ("      LAYER Metal2 ;\n", "", "RECT outside a LAYER of a PORT or OBS"),
            (A0, "RECT 1 x 2 3 ;", "cannot read 'RECT 1 x 2 3 ;'"),
            (A0, "RECT 1 0 2 ;", "wrong number of coordinates"),
            ("30.0000 ;", "30.0000 ;\n SIZE 1 BY 1 ;", "second one in its block"),
            ("20.0000 BY", "20.0000 X", "expected 'SIZE w BY h'"),
            ("USE SIGNAL ;", "ANTENNAGATEAREA 1 LAYER ;", "expected LAYER name"),
            ("  END VSS\n", "  END VSS\n  END VSS\n", "END VSS closes nothing that is open"),
            ("END tiny\nEND LIBRARY\n", "", "unclosed block at the end of the file"),
            ("END LIBRARY\n", "SIZE 20 # width\n BY 30", "unterminated statement 'SIZE 20 BY 30'"),
            ("USE SIGNAL ;", "USE SIGNAL;", "';' is not the last word of its line in 'USE SIGNAL;'"),
            ("  ORIGIN 0 0 ;", "  ORIGIN 0 0 ; SYMMETRY X Y ;", "';' is not the last word of its line"),
            ("USE SIGNAL ;", "USE signal ;", "expected a keyword in upper case"),
            ("USE SIGNAL ;", "use SIGNAL ;", "use: not read inside PIN"),
            # an OBS is a block in its place whether or not its shapes are read
            ("  OBS\n", "  OBS extra\n", "cannot read 'OBS extra'"),
            ("    USE POWER ;\n", "    USE POWER ;\n  OBS\n  END\n", "OBS: not read inside PIN"),
            ("END LIBRARY", "OBS\nEND\nEND LIBRARY", "OBS: not read outside a MACRO"),
            ("  END\nEND tiny", "END tiny", "END tiny closes nothing that is open"),
            (WIRE, WIRE[:-2], "unterminated statement 'RECT 14.0000 6.0000 18.0000 6.5000 END END tiny END LIBRARY'"),
            (WIRE, WIRE[:-2] + " # ;", "unterminated statement 'RECT 14.0000 6.0000 18.0000 6.5000 END END tiny END LIBRARY'"),
            (WIRE, WIRE + " " + WIRE, "';' is not the last word of its line"),
            # a statement nothing uses still ends at its own ; and hides none after it (issue #2720)
            ("VERSION 5.7 ;", "VERSION 5.7", "cannot read 'VERSION 5.7 BUSBITCHARS \"[]\" ;' (expected one value)"),
            ('BUSBITCHARS "[]" ;', 'BUSBITCHARS "[]"', "cannot read 'BUSBITCHARS \"[]\" DIVIDERCHAR \"/\" ;' (expected one value)"),
            ('DIVIDERCHAR "/" ;', 'DIVIDERCHAR "/"', "cannot read 'DIVIDERCHAR \"/\" MACRO tiny CLASS BLOCK ;' (expected one value)"),
            ("  ORIGIN 0 0 ;", "  SYMMETRY X Y\n  ORIGIN 0 0 ;", "cannot read 'SYMMETRY X Y ORIGIN 0 0 ;' (expected only X, Y and R90)"),
            ("  ORIGIN 0 0 ;", "  SYMMETRY X R180 ;\n  ORIGIN 0 0 ;", "cannot read 'SYMMETRY X R180 ;' (expected only X, Y and R90)"),
            ("  ORIGIN 0 0 ;", "  SYMMETRY ;\n  ORIGIN 0 0 ;", "cannot read 'SYMMETRY ;' (expected only X, Y and R90)"),
            ("VERSION 5.7 ;", "VERSION ;", "cannot read 'VERSION ;' (expected one value)"),
        ):
            for skip_obs in (False, True):
                with self.subTest(new=new, skip_obs=skip_obs):  # so that a row that fails does not end the rest
                    with self.assertRaises(LefError) as caught:
                        parse_lef(mutated((old, new)), skip_obs=skip_obs)
                    self.assertIn(message, str(caught.exception))

    def test_only_the_shapes_of_a_skipped_obs_go_unread(self):
        skipped = parse_lef(LEF, skip_obs=True)
        for old, new, message in (
            ("POLYGON 3.0000", "POLYGON", "wrong number of coordinates"),
            (WIRE, "POLYGON 0 0 1 1 ;", "wrong number of coordinates"),
            (WIRE, "RECT 14 6 18 x ;", "cannot read 'RECT 14 6 18 x ;'"),
            (WIRE, "RECT 14 6\n 18 x ;", "cannot read 'RECT 14 6 18 x ;'"),  # wrapped or not
            ("    LAYER Metal1 ;\n", "", "POLYGON outside a LAYER of a PORT or OBS"),
        ):
            with self.subTest(new=new):
                with self.assertRaises(LefError) as caught:
                    parse_lef(mutated((old, new)))
                self.assertIn(message, str(caught.exception))
                self.assertEqual(parse_lef(mutated((old, new)), skip_obs=True), skipped)


if __name__ == "__main__":
    unittest.main(verbosity=2)
