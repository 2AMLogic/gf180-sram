#!/usr/bin/env python3
"""Tests for views/check_lef.py (issue #199).

``views/check_lef.py`` holds the full-macro LEF abstract against three
things it must agree with: the macro GDS it was abstracted from, the #198
pin list, and the behavioural model's port directions. These tests pin that
on a four-pin block small enough to read, with no PDK, no klt and no netlist:

* the outline is the GDS bounding box and every LEF coordinate is the GDS
  one less the bounding box's lower-left corner -- the fixture's origin sits
  at (1, -5) um, so an abstract written in raw GDS coordinates fails, and
  FOREIGN must track a move of the design in the GDS frame;
* PIN + OBS together cover exactly the drawn routing metal: a RECT or POLYGON
  vertex over no metal, and drawn metal in neither, each fail;
* a pin's PORT is one rectangle on its layer that contains its GDS label; a
  signal pin reaches the bottom edge, a supply strap lies in the top 12 um
  and touches an edge (VSS misses the top edge -- VDD's strap is above it --
  and reaches the left and right edges instead); DIRECTION is the model's and
  USE is SIGNAL, POWER or GROUND;
* the pin set is exactly the expected one: a missing, an extra and a
  duplicated PIN each fail, as does a second MACRO or an unclosed block;
* geometry other than RECT and POLYGON is refused by name, in a PORT and in
  an OBS alike: it is outside what ``klt lef-abstract`` emits, and ignoring
  it would grade an abstract against metal it never read;
* standalone and combined ``--abstract`` checks each open and parse the
  committed LEF once, load the GDS once and measure its antenna areas once;
* each signal pin's ``ANTENNAGATEAREA`` and ``ANTENNADIFFAREA`` equal the
  areas ``views/antenna.py`` measures on the GDS (issue #1059): a missing
  statement, one the GDS does not back, a value off by 0.01 um^2, a
  ``LAYER`` qualifier, a second statement and a statement on ``VDD`` each
  fail, and the three negative controls ``--controls`` runs are each
  reported on a passing LEF. ``Antenna`` below reads the module itself: the
  areas it measures on a two-transistor block are hand-computed, the
  statements it writes are the ones the checker reads, and a GDS drawing
  Dualgate is refused rather than approximated.

The LEF text itself is read by ``views/lef_syntax.py``, the one reader the
routed-net check uses as well (issue #875); ``views/check_lef.py`` imports
``parse_lef`` and ``LefError`` from it, and keeps its own checks. ``LefSyntax``
below reads that module alone, with no klayout: floats by default, the
written text as ``Decimal`` on request, and the OBS left out for a reader
that grades only the pins. It splits the text into lines a batch at a time
(issue #2350): the lines are ``str.splitlines()``'s wherever a batch ends,
and a read that skips the OBS holds a few batches, not the file's lines. A
statement complete on one line -- every one of both delivered LEFs -- is
yielded from the line, not buffered and joined (issue #2458).

Each failing case changes one thing and leaves the rest consistent, so the
one error reported is the rule's own.

Run: python3 scripts/ci/test_check_lef.py   (or via `npm run test`)
"""
from __future__ import annotations

import importlib.util
import io
import itertools
import os
import sys
import tempfile
import tracemalloc
import unittest
from contextlib import redirect_stdout
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "views"))

import lef_syntax  # noqa: E402  (standard library only: needs no klayout)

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
VSS_STRAP = "RECT 0.0000 29.0000 20.0000 29.5000"
# A second OBS holding the two ends of a VSS strap shortened in its PORT.
VSS_ENDS = ("  OBS\n    LAYER Metal3 ;\n      RECT 0.0000 29.0000 1.0000 29.5000 ;\n"
            "      RECT 19.0000 29.0000 20.0000 29.5000 ;\n  END\nEND tiny\n")
# The PASS line the CLI prints for the fixture.
PASS = ("PASS: MACRO tiny, SIZE 20 BY 30 um, the GDS bounding box; 4 pins, exactly the #198 list, "
        "no duplicate; every DIRECTION is the model's; 2 signal pins on Metal2 reach the bottom edge, "
        "VDD/VSS on Metal3 lie in the top 12 um and touch an edge; PIN + OBS (6 shapes) are exactly the "
        "drawn Metal1/Metal2/Metal3 once the GDS origin (1, -5) is subtracted; "
        "0 ANTENNAGATEAREA and 0 ANTENNADIFFAREA equal the areas measured on the GDS")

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
ANTENNA_PASS = ("PASS: MACRO tiny, SIZE 20 BY 30 um, the GDS bounding box; 4 pins, exactly the #198 list, "
                "no duplicate; every DIRECTION is the model's; 2 signal pins on Metal2 reach the bottom edge, "
                "VDD/VSS on Metal3 lie in the top 12 um and touch an edge; PIN + OBS (8 shapes) are exactly the "
                "drawn Metal1/Metal2/Metal3 once the GDS origin (1, -5) is subtracted; "
                "1 ANTENNAGATEAREA and 2 ANTENNADIFFAREA equal the areas measured on the GDS")
ANTENNA_GDS = {"boxes": ANTENNA_BOXES, "labels": ANTENNA_LABELS}


def write_gds(path: str, boxes=GDS_BOXES, labels=GDS_LABELS, shift=(0, 0)) -> None:
    """Write the fixture; ``shift`` moves every shape and label in the GDS
    frame without changing the design."""
    dx, dy = shift
    ly = kdb.Layout()
    ly.dbu = 0.001
    top = ly.create_cell(TOP)
    for (layer, datatype), rects in boxes.items():
        shapes = top.shapes(ly.layer(layer, datatype))
        for x0, y0, x1, y1 in rects:
            shapes.insert(kdb.Box(x0 + dx, y0 + dy, x1 + dx, y1 + dy))
    for (layer, datatype), texts in labels.items():
        shapes = top.shapes(ly.layer(layer, datatype))
        for string, x, y in texts:
            shapes.insert(kdb.Text(string, kdb.Trans(x + dx, y + dy)))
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
ANTENNA_FULL_LEF = mutated(ANTENNA_OBS, *ANTENNA_PINS)

# Every line ending ``str.splitlines()`` splits at, so every one a batch of
# the reader's lines may end with (issue #2350).
ENDINGS = ("\n", "\r", "\r\n", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")


def cut_at(text: str, marker: str, shift: int = 0, ending: str = "\n") -> str:
    """``text`` behind one comment line long enough that the reader's first
    batch of lines (issue #2350) is cut ``shift`` characters into ``marker``."""
    pad = lef_syntax._BATCH_CHARS - text.index(marker) - shift
    return "#" * (pad - len(ending)) + ending + text


def peak_allocation(call, *args, **kwargs):
    """``(bytes, result)``: the most ``call(*args, **kwargs)`` held at once
    above what was held before it, and what it returned."""
    started = not tracemalloc.is_tracing()
    if started:
        tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        before = tracemalloc.get_traced_memory()[0]
        result = call(*args, **kwargs)
        return tracemalloc.get_traced_memory()[1] - before, result
    finally:
        if started:
            tracemalloc.stop()


def vss_moved_to(y_dbu: int):
    """The fixture with VSS's strap and label at GDS ``y_dbu`` instead of the
    top edge: boxes and labels for a rewritten GDS, and the matching LEF
    rectangle in the shifted frame."""
    boxes = {lp: [r for r in rects if r != (1000, 24000, 21000, 24500)] for lp, rects in GDS_BOXES.items()}
    boxes[(42, 0)].append((1000, y_dbu, 21000, y_dbu + 500))
    labels = {lp: [(s, x, y_dbu + 250) if s == "VSS" else (s, x, y) for s, x, y in texts]
              for lp, texts in GDS_LABELS.items()}
    return boxes, labels, f"RECT 0.0000 {(y_dbu + 5000) / 1000:.4f} 20.0000 {(y_dbu + 5500) / 1000:.4f}"


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed")
class CheckLef(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.gds = str(self.dir / "tiny.gds")
        write_gds(self.gds)
        self.lef = str(self.dir / "tiny.lef")

    def tearDown(self):
        self._tmp.cleanup()

    def _write_fixture(self, text: str, gds: dict) -> None:
        """Write ``text`` as the LEF, and the GDS only when ``gds`` holds
        overrides: with none the default GDS ``setUp`` wrote is kept."""
        Path(self.lef).write_text(text)
        if gds:
            write_gds(self.gds, **gds)

    def check(self, text: str = LEF, **gds) -> list:
        self._write_fixture(text, gds)
        return check_lef.check(self.lef, self.gds, top=TOP, names=NAMES, directions=DIRECTIONS)

    def validate(self, text: str = LEF, controls: bool = False, **gds) -> tuple:
        self._write_fixture(text, gds)
        return check_lef.validate(self.lef, self.gds, top=TOP, names=NAMES, directions=DIRECTIONS,
                                  controls=controls)

    def assert_one_error(self, errors: list, message: str) -> None:
        self.assertEqual(len(errors), 1, errors)
        self.assertIn(message, errors[0])

    # -- the outline: the GDS bounding box, and the frame its origin sets ----

    def test_matching_abstract_passes(self):
        self.assertEqual(self.check(), [])

    def test_integer_and_short_precision_numbers_parse(self):
        text = mutated(("SIZE 20.0000 BY 30.0000", "SIZE 20 BY 30.0"),
                       ("RECT 1.0000 0.0000 2.0000 3.0000", "RECT 1.0 0 2 3"))
        self.assertEqual(self.check(text), [])

    def test_missing_lef_file(self):
        errors = check_lef.check(str(self.dir / "absent.lef"), self.gds,
                                 top=TOP, names=NAMES, directions=DIRECTIONS)
        self.assert_one_error(errors, "not a readable LEF abstract")

    def test_size_must_be_the_gds_bounding_box(self):
        self.assert_one_error(self.check(mutated(("SIZE 20.0000 BY 30.0000", "SIZE 20.0000 BY 30.5000"))),
                              "SIZE 20 BY 30.5: differs from the GDS bounding box 20 BY 30 um")

    def test_gds_coordinates_without_the_origin_shift_fail(self):
        errors = self.check(mutated(("RECT 1.0000 0.0000 2.0000 3.0000", "RECT 1.0000 -5.0000 2.0000 -2.0000")))
        self.assertIn("A[0]: PORT (1, -5) .. (2, -2) um does not contain its GDS label at (1.5, 1) um "
                      "once the GDS origin (1, -5) is subtracted", errors)
        self.assertIn("A[0]: PORT (1, -5) .. (2, -2) um does not reach the bottom edge of the macro", errors)
        self.assertTrue(any(e.startswith("Metal2: ") for e in errors), errors)

    def test_only_foreign_changes_when_the_gds_moves(self):
        moved = mutated(("FOREIGN tiny 1 -5", "FOREIGN tiny 8 -2"))
        self.assertEqual(self.check(moved, shift=(7000, 3000)), [])

    def test_zero_foreign_offset_misplaces_the_block(self):
        self.assert_one_error(self.check(mutated(("FOREIGN tiny 1 -5", "FOREIGN tiny 0 0"))),
                              "FOREIGN tiny 0 0: expected the GDS lower-left (1, -5) um")

    def test_a_nonzero_origin_is_refused(self):
        self.assert_one_error(self.check(mutated(("ORIGIN 0 0", "ORIGIN 1 2"))),
                              "ORIGIN 1 2: expected 0 0")

    def test_macro_name_must_be_the_gds_top_cell(self):
        self.assert_one_error(self.check(mutated(("MACRO tiny", "MACRO other"), ("END tiny", "END other"))),
                              "MACRO other: expected the GDS top cell name tiny")

    def test_foreign_must_name_the_gds_cell(self):
        self.assert_one_error(self.check(mutated(("FOREIGN tiny 1 -5", "FOREIGN other 1 -5"))),
                              "FOREIGN other: expected the GDS cell tiny")

    def test_two_macros_fail(self):
        self.assert_one_error(self.check(LEF + LEF), "expected exactly one MACRO, found 2")

    def test_unclosed_macro_is_malformed(self):
        self.assert_one_error(self.check(LEF.replace("END tiny\n", "")),
                              "not a readable LEF abstract (unclosed block at the end of the file)")

    def test_end_closing_nothing_is_malformed(self):
        self.assert_one_error(self.check(LEF.replace("  END VSS\n", "  END VSS\n  END VSS\n")),
                              "END VSS closes nothing that is open")

    def test_the_reader_is_the_shared_one(self):
        # views/lef_syntax.py owns the grammar; this checker's names are its objects
        self.assertIs(check_lef.parse_lef, lef_syntax.parse_lef)
        self.assertIs(check_lef.LefError, lef_syntax.LefError)

    def test_a_statement_wrapped_across_lines_reads_the_same(self):
        # a statement runs to its ';' whatever lines it takes: the route check,
        # which reads the same file through the same reader, agrees (issue #875)
        text = mutated(("SIZE 20.0000 BY 30.0000 ;", "SIZE 20.0000\n    BY 30.0000 ;"),
                       ("RECT 1.0000 0.0000 2.0000 3.0000 ;", "RECT 1.0000 0.0000\n          2.0000 3.0000 ;"))
        self.assertEqual(self.validate(text), ([], PASS))

    def test_geometry_other_than_rect_and_polygon_is_refused_by_name(self):
        in_port = ("RECT 1.0000 0.0000 2.0000 3.0000 ;", "PATH 1.0000 0.0000 1.0000 3.0000 ;")
        in_obs = ("RECT 14.0000 6.0000 18.0000 6.5000 ;", "VIA via1 ;")
        for old, shape in (in_port, in_obs):
            with self.subTest(shape=shape):
                keyword = shape.split()[0]
                self.assert_one_error(self.check(mutated((old, shape))),
                                      f"not a readable LEF abstract ({keyword}: not read, only RECT and "
                                      "POLYGON geometry is)")

    def test_class_must_be_block(self):
        self.assert_one_error(self.check(mutated(("CLASS BLOCK", "CLASS CORE"))),
                              "MACRO tiny: CLASS CORE, expected BLOCK")

    def test_a_gds_without_the_top_cell(self):
        Path(self.lef).write_text(LEF)
        errors = check_lef.check(self.lef, self.gds, top="absent", names=NAMES, directions=DIRECTIONS)
        self.assert_one_error(errors, "no top cell absent")

    # -- the pin set ---------------------------------------------------------

    def test_missing_pin_fails(self):
        pin = ("  PIN Q[0]\n    DIRECTION OUTPUT ;\n    USE SIGNAL ;\n    PORT\n      LAYER Metal2 ;\n"
               "        RECT 4.0000 0.0000 5.0000 3.0000 ;\n    END\n  END Q[0]\n")
        # the freed stub is kept as an OBS, so the pin set is the only change
        obs, obs_with_stub = "    LAYER Metal2 ;\n        RECT 14.0000", (
            "    LAYER Metal2 ;\n        RECT 4.0000 0.0000 5.0000 3.0000 ;\n        RECT 14.0000")
        self.assert_one_error(self.check(mutated((pin, ""), (obs, obs_with_stub))),
                              "missing pins: ['Q[0]']")

    def test_extra_pin_fails(self):
        spare = "  PIN SPARE\n    DIRECTION INPUT ;\n    USE SIGNAL ;\n  END SPARE\n  OBS\n"
        self.assertIn("unexpected pins: ['SPARE']", self.check(mutated(("  OBS\n", spare))))

    def test_duplicate_pin_fails(self):
        pin = ("  PIN A[0]\n    DIRECTION INPUT ;\n    USE SIGNAL ;\n    PORT\n      LAYER Metal2 ;\n"
               "        RECT 1.0000 0.0000 2.0000 3.0000 ;\n    END\n  END A[0]\n")
        self.assert_one_error(self.check(mutated((pin, pin + pin))), "duplicate PIN blocks: ['A[0]']")

    # -- one pin: direction, use, layer, label, edge ---------------------------

    def test_direction_must_be_the_model_port_direction(self):
        self.assert_one_error(self.check(mutated(("    DIRECTION OUTPUT ;", "    DIRECTION INPUT ;"))),
                              "Q[0]: DIRECTION INPUT, the model declares OUTPUT")

    def test_use_of_a_supply_pin(self):
        self.assert_one_error(self.check(mutated(("    USE POWER ;", "    USE SIGNAL ;"))),
                              "VDD: USE SIGNAL, expected POWER")

    def test_use_of_a_signal_pin(self):
        a0 = "  PIN A[0]\n    DIRECTION INPUT ;\n    USE SIGNAL ;"
        self.assert_one_error(self.check(mutated((a0, a0.replace("SIGNAL", "GROUND")))),
                              "A[0]: USE GROUND, expected SIGNAL")

    def test_signal_pin_must_be_on_its_metal_layer(self):
        old = "      LAYER Metal2 ;\n        RECT 1.0000 0.0000 2.0000 3.0000 ;\n    END\n  END A[0]"
        errors = self.check(mutated((old, old.replace("Metal2", "Metal3"))))
        self.assertIn("A[0]: expected one PORT on Metal2 with one RECT, "
                      "found PORT on Metal3 with 1 shape(s)", errors)

    def test_a_portless_pin_is_reported(self):
        old = ("    PORT\n      LAYER Metal2 ;\n        RECT 1.0000 0.0000 2.0000 3.0000 ;\n"
               "    END\n  END A[0]")
        stub_in_obs = ("    LAYER Metal2 ;\n        RECT 1.0000 0.0000 2.0000 3.0000 ;\n"
                       "        RECT 14.0000")
        errors = self.check(mutated((old, "  END A[0]"), ("    LAYER Metal2 ;\n        RECT 14.0000",
                                                         stub_in_obs)))
        self.assertIn("A[0]: expected one PORT on Metal2 with one RECT, found no PORT", errors)

    def test_signal_pin_must_reach_the_bottom_edge(self):
        text = mutated(("RECT 1.0000 0.0000 2.0000 3.0000", "RECT 1.0000 0.5000 2.0000 3.0000"),
                       ("    LAYER Metal2 ;\n        RECT 14.0000",
                        "    LAYER Metal2 ;\n        RECT 1.0000 0.0000 2.0000 0.5000 ;\n        RECT 14.0000"))
        self.assert_one_error(self.check(text),
                              "A[0]: PORT (1, 0.5) .. (2, 3) um does not reach the bottom edge of the macro")

    def test_supply_pin_must_touch_an_edge(self):
        # shortened, with its two ends kept as OBS: the ends are the only edges it reached
        short = "RECT 1.0000 29.0000 19.0000 29.5000"
        errors = self.check(mutated((VSS_STRAP, short), ("END tiny\n", VSS_ENDS)))
        self.assert_one_error(errors, "VSS: PORT (1, 29) .. (19, 29.5) um touches no edge of the macro")

    def test_supply_pin_must_lie_along_the_top_edge(self):
        boxes, labels, rect = vss_moved_to(1000)  # LEF y 6 .. 6.5: it touches the left and right edges
        errors = self.check(mutated((VSS_STRAP, rect)), boxes=boxes, labels=labels)
        self.assert_one_error(errors, "VSS: PORT (0, 6) .. (20, 6.5) um does not lie in the top 12 um "
                                      "of the macro")

    def test_port_must_contain_the_gds_label(self):
        # the label moves onto the interior wire: still metal, still OBS, no longer under its pin
        labels = dict(GDS_LABELS)
        labels[(36, 10)] = [("A[0]", 2500, -4000), ("Q[0]", 16000, 1250)]
        self.assert_one_error(self.check(labels=labels),
                              "Q[0]: PORT (4, 0) .. (5, 3) um does not contain its GDS label "
                              "at (15, 6.25) um once the GDS origin (1, -5) is subtracted")

    def test_pin_without_a_gds_label_fails(self):
        labels = dict(GDS_LABELS)
        labels[(36, 10)] = [("A[0]", 2500, -4000), ("Q", 5500, -4000)]
        self.assert_one_error(self.check(labels=labels),
                              "Q[0]: 0 GDS label(s) named like the pin, expected one")

    def test_pin_with_two_gds_labels_fails(self):
        labels = dict(GDS_LABELS)
        labels[(36, 10)] = GDS_LABELS[(36, 10)] + [("Q[0]", 5501, -4000)]
        self.assert_one_error(self.check(labels=labels),
                              "Q[0]: 2 GDS label(s) named like the pin, expected one")

    def test_a_label_on_another_gds_layer_fails(self):
        labels = dict(GDS_LABELS)
        labels[(36, 10)] = [("Q[0]", 5500, -4000)]
        labels[(34, 10)] = [("A[0]", 2500, -4000)]
        self.assert_one_error(self.check(labels=labels),
                              "A[0]: GDS label on GDS layer 34, which is not Metal2 (36)")

    def test_a_label_on_a_layer_no_routing_layer_uses_fails(self):
        labels = dict(GDS_LABELS)
        labels[(36, 10)] = [("Q[0]", 5500, -4000)]
        labels[(30, 10)] = [("A[0]", 2500, -4000)]
        self.assert_one_error(self.check(labels=labels),
                              "A[0]: GDS label on GDS layer 30, which is not Metal2 (36)")

    def _add_child(self, labels: list, transforms: list) -> None:
        """Instance a cell holding ``labels`` (``(layer, string, x, y)``)
        in the written GDS's top cell, once per transform."""
        ly = kdb.Layout()
        ly.read(self.gds)
        child = ly.create_cell("child")
        for layer, string, x, y in labels:
            child.shapes(ly.layer(layer, 10)).insert(kdb.Text(string, kdb.Trans(x, y)))
        for trans in transforms:
            ly.cell(TOP).insert(kdb.CellInstArray(child.cell_index(), trans))
        ly.write(self.gds)

    def test_a_unique_label_in_a_child_cell_is_read_where_it_is_placed(self):
        labels = dict(GDS_LABELS)
        labels[(36, 10)] = [("Q[0]", 5500, -4000)]
        write_gds(self.gds, labels=labels)
        # rotated by 90 degrees, (100, 200) lands on (2500, -4000)
        self._add_child([(36, "A[0]", 100, 200)], [kdb.Trans(1, False, 2700, -4100)])
        self.assertEqual(self.check(), [])

    def test_labels_count_across_cells_and_layers_for_every_declared_pin(self):
        extra = ("  PIN X\n    DIRECTION INPUT ;\n    USE SIGNAL ;\n    PORT\n      LAYER Metal2 ;\n"
                 "        RECT 14.0000 6.0000 18.0000 6.5000 ;\n    END\n  END X\n  OBS\n")
        self._write_fixture(mutated(("  OBS\n", extra)), {})
        # an internal label and the unexpected pin's in every instance, and a
        # second A[0] on another layer, one level down
        self._add_child([(36, "internal", 0, 0), (36, "X", 0, 0)],
                        [kdb.Trans(2000 + 100 * i, 0) for i in range(64)])
        self._add_child([(34, "A[0]", 2500, -4000)], [kdb.Trans()])
        errors = check_lef.check(self.lef, self.gds, top=TOP, names=NAMES, directions=DIRECTIONS)
        self.assertEqual(errors, [
            "unexpected pins: ['X']",
            "A[0]: 2 GDS label(s) named like the pin, expected one",
            "X: DIRECTION INPUT, the model declares None",
            "X: 64 GDS label(s) named like the pin, expected one",
        ])

    # -- PIN + OBS cover exactly the drawn routing metal ---------------------

    def test_drawn_metal_in_neither_pin_nor_obs_fails(self):
        self.assert_one_error(
            self.check(mutated(("        RECT 14.0000 6.0000 18.0000 6.5000 ;\n", ""))),
            "Metal2: PIN + OBS differ from the drawn metal on GDS layer 36: "
            "2 um^2 of metal in neither PIN nor OBS, 0 um^2 of PIN/OBS over no metal")

    def test_obs_over_no_metal_fails(self):
        self.assert_one_error(
            self.check(mutated(("RECT 14.0000 6.0000 18.0000 6.5000", "RECT 14.0000 6.0000 19.0000 6.5000"))),
            "Metal2: PIN + OBS differ from the drawn metal on GDS layer 36: "
            "0 um^2 of metal in neither PIN nor OBS, 0.5 um^2 of PIN/OBS over no metal")

    def test_obs_crossing_the_outline_counts_its_full_excess_area(self):
        # Shift the OBS 3 um right so its last 1 um lies beyond the 20 um outline.
        text = mutated(("RECT 14.0000 6.0000 18.0000 6.5000", "RECT 17.0000 6.0000 21.0000 6.5000"))
        self.assert_one_error(self.check(text),
                              "Metal2: PIN + OBS differ from the drawn metal on GDS layer 36: "
                              "1.5 um^2 of metal in neither PIN nor OBS, 1.5 um^2 of PIN/OBS over no metal")

    def test_obs_polygon_vertex_moved_fails(self):
        self.assert_one_error(
            self.check(mutated(("7.0000 5.0000 7.0000 6.0000", "6.0000 5.0000 6.0000 6.0000"))),
            "Metal1: PIN + OBS differ from the drawn metal on GDS layer 34: "
            "1 um^2 of metal in neither PIN nor OBS, 0 um^2 of PIN/OBS over no metal")

    def test_obs_on_an_unmapped_lef_layer_fails(self):
        metal4 = "  OBS\n    LAYER Metal4 ;\n      RECT 0.0000 0.0000 1.0000 1.0000 ;\n  END\n  OBS\n"
        self.assert_one_error(self.check(mutated(("  OBS\n", metal4))),
                              "LEF layer(s) no GDS layer is mapped to: ['Metal4']")

    def test_a_stale_abstract_of_a_regenerated_gds_fails(self):
        # the GDS is regenerated with a wider stub: the committed abstract no longer covers it
        boxes = {lp: [(x0 - 1000, y0, x1, y1) if (x0, y0) == (2000, -5000) else (x0, y0, x1, y1)
                      for x0, y0, x1, y1 in rects] for lp, rects in GDS_BOXES.items()}
        self.assert_one_error(self.check(boxes=boxes),
                              "Metal2: PIN + OBS differ from the drawn metal on GDS layer 36: "
                              "3 um^2 of metal in neither PIN nor OBS, 0 um^2 of PIN/OBS over no metal")

    def test_metal2_pins_and_obstruction_on_different_datatypes_match(self):
        *stubs, wire = GDS_BOXES[(36, 0)]
        boxes = {**GDS_BOXES, (36, 0): stubs, (36, 1): [wire]}
        self.assertEqual(self.validate(boxes=boxes), ([], PASS))

    def test_metal_on_another_datatype_of_a_routing_layer_is_drawn(self):
        boxes = dict(GDS_BOXES)
        boxes[(34, 16)] = [(8000, 1000, 9000, 2000)]
        self.assert_one_error(self.check(boxes=boxes),
                              "Metal1: PIN + OBS differ from the drawn metal on GDS layer 34: "
                              "1 um^2 of metal in neither PIN nor OBS, 0 um^2 of PIN/OBS over no metal")

    # -- the antenna areas (issue #1059) ------------------------------------

    def antenna(self, text: str = ANTENNA_FULL_LEF, areas=ANTENNA_AREAS) -> list[str]:
        return check_lef.antenna_errors(check_lef.parse_lef(text)[0]["pins"], areas)

    def test_antenna_statements_equal_the_gds(self):
        errors, summary = self.validate(ANTENNA_FULL_LEF, **ANTENNA_GDS)
        self.assertEqual((errors, summary), ([], ANTENNA_PASS))

    def test_the_controls_are_run_on_the_same_read(self):
        reads = []
        parse = check_lef.parse_lef

        def counting_parse(text):
            reads.append("lef")
            return parse(text)

        check_lef.parse_lef = counting_parse
        try:
            self.assertEqual(self.validate(ANTENNA_FULL_LEF, controls=True, **ANTENNA_GDS),
                             ([], ANTENNA_PASS + "; 3 negative controls reported"))
        finally:
            check_lef.parse_lef = parse
        self.assertEqual(reads, ["lef"])

    def test_a_control_whose_diagnostic_is_suppressed_fails(self):
        real = check_lef.antenna_errors
        for suppressed, control in (
            (": ANTENNAGATEAREA ", "ANTENNAGATEAREA rewritten on its pin"),
            ("no ANTENNADIFFAREA", "ANTENNADIFFAREA rewritten on its pin"),
            ("VDD: carries ", "an antenna statement on a supply pin"),
        ):
            with self.subTest(suppressed=suppressed):
                check_lef.antenna_errors = lambda pins, areas: [
                    e for e in real(pins, areas) if suppressed not in e]
                try:
                    errors, summary = self.validate(ANTENNA_FULL_LEF, controls=True, **ANTENNA_GDS)
                finally:
                    check_lef.antenna_errors = real
                self.assertIsNone(summary)
                self.assert_one_error(errors, control)

    def test_a_missing_antenna_statement_fails(self):
        errors, summary = self.validate(mutated(ANTENNA_OBS), **ANTENNA_GDS)
        self.assertIsNone(summary)
        self.assertEqual(sorted(errors), [
            "A[0]: no ANTENNADIFFAREA, the GDS measures 0.3600 um^2 on the pin's net",
            "Q[0]: no ANTENNADIFFAREA, the GDS measures 0.6600 um^2 on the pin's net",
            "Q[0]: no ANTENNAGATEAREA, the GDS measures 0.0600 um^2 on the pin's net",
        ])

    def test_an_antenna_area_0_01_um2_off_fails(self):
        self.assert_one_error(
            self.antenna(mutated(("ANTENNADIFFAREA 0.3600 ;", "ANTENNADIFFAREA 0.3700 ;"),
                                 text=ANTENNA_FULL_LEF)),
            "A[0]: ANTENNADIFFAREA 0.3700, the GDS measures 0.3600 um^2")

    def test_a_written_area_is_held_to_half_its_last_decimal(self):
        for value, fails in (("0.3600", False), ("0.3601", True)):
            with self.subTest(value=value):
                errors = self.antenna(mutated(("ANTENNADIFFAREA 0.3600 ;", f"ANTENNADIFFAREA {value} ;"),
                                              text=ANTENNA_FULL_LEF))
                self.assertEqual(bool(errors), fails)

    def test_an_antenna_statement_the_gds_does_not_back_fails(self):
        errors = self.antenna(mutated(("    ANTENNADIFFAREA 0.3600 ;\n",
                                       "    ANTENNAGATEAREA 0.0600 ;\n    ANTENNADIFFAREA 0.3600 ;\n"),
                                      text=ANTENNA_FULL_LEF))
        self.assertEqual(errors, ["A[0]: ANTENNAGATEAREA 0.0600, the GDS measures no gate on the pin's net"])

    def test_an_antenna_statement_on_a_supply_pin_fails(self):
        errors = self.antenna(mutated(("    USE POWER ;\n", "    USE POWER ;\n    ANTENNADIFFAREA 1.0000 ;\n"),
                                      text=ANTENNA_FULL_LEF))
        self.assertEqual(errors, ["VDD: carries ANTENNADIFFAREA, a supply pin carries no antenna statement"])

    def test_a_supply_pin_reports_each_keyword_once_in_first_seen_order(self):
        for first, second in ((check_lef.DIFF, check_lef.GATE), (check_lef.GATE, check_lef.DIFF)):
            with self.subTest(first=first):
                pin = {"name": "VSS", "antenna": [(first, 1.0, None), (second, 1.0, "Metal2"),
                                                  (first, 2.0, None)]}
                areas = {"VSS": {"gate": 1.0, "diff": 1.0}}
                self.assertEqual(check_lef.antenna_errors([pin], areas), [
                    f"VSS: carries {kw}, a supply pin carries no antenna statement"
                    for kw in (first, second)])

    def test_a_layer_qualified_or_repeated_statement_fails(self):
        self.assert_one_error(
            self.antenna(mutated(("ANTENNADIFFAREA 0.3600 ;", "ANTENNADIFFAREA 0.3600 LAYER Metal2 ;"),
                                 text=ANTENNA_FULL_LEF)),
            "A[0]: ANTENNADIFFAREA is written 1 time(s), LAYER Metal2: expected it once, without a layer")
        self.assert_one_error(
            self.antenna(mutated(("ANTENNADIFFAREA 0.3600 ;", "ANTENNADIFFAREA 0.3600 ;\n    ANTENNADIFFAREA 0.3600 ;"),
                                 text=ANTENNA_FULL_LEF)),
            "A[0]: ANTENNADIFFAREA is written 2 time(s), LAYER None: expected it once, without a layer")

    def test_a_pin_with_no_measured_area_carries_nothing(self):
        nothing = {pin: {"gate": 0.0, "diff": 0.0} for pin in NAMES}
        self.assertEqual(self.antenna(LEF, nothing), [])
        self.assertEqual(self.antenna(ANTENNA_FULL_LEF, nothing)[:1],
                         ["A[0]: ANTENNADIFFAREA 0.3600, the GDS measures no diffusion on the pin's net"])

    # -- the bare klt abstract compared with the LEF (issue #1723) -----------

    @staticmethod
    def bare(text: str) -> str:
        return "".join(l for l in text.splitlines(keepends=True) if "ANTENNA" not in l)

    def run_cli(self, *args: str) -> tuple[int, str]:
        argv = ["check_lef.py", "--lef", self.lef, "--gds", self.gds, *args]
        stdout = io.StringIO()
        with (
            patch.object(sys, "argv", argv),
            patch.object(check_lef, "TOP", TOP),
            patch.object(check_lef.check_macro_pins, "expected", return_value=NAMES),
            redirect_stdout(stdout),
        ):
            status = check_lef.main()
        return status, stdout.getvalue()

    def test_annotated_abstract_equal_to_the_lef_has_no_diff(self):
        bare = self.bare(ANTENNA_FULL_LEF)
        expected = antenna.add_to_lef(bare, ANTENNA_AREAS).encode()
        self.assertEqual(check_lef.abstract_diff(expected, ANTENNA_FULL_LEF.encode()), [])

    def test_abstract_diff_consumes_only_the_first_60_lines(self):
        lines = [f"diff line {i}" for i in range(61)]
        source = iter(lines)
        with patch.object(check_lef.difflib, "unified_diff", return_value=source):
            diff = check_lef.abstract_diff(b"old", b"new")
        self.assertEqual(diff, lines[:60])
        self.assertEqual(next(source), lines[60])

    def test_regeneration_drift_is_a_readable_diff(self):
        self._write_fixture(ANTENNA_FULL_LEF, ANTENNA_GDS)
        bare = self.dir / "bare.lef"
        bare.write_text(mutated(("SIZE 20.0000", "SIZE 21.0000"), text=self.bare(ANTENNA_FULL_LEF)))
        status, output = self.run_cli("--abstract", str(bare), "--controls")
        self.assertEqual(status, 1, output)
        diff = output.splitlines()
        self.assertEqual(diff[:3], [
            f"FAIL: regenerated LEF differs from the committed {os.path.relpath(self.lef, ROOT)}",
            "--- regenerated", "+++ committed",
        ])
        self.assertTrue(any(l.startswith("-") and "SIZE 21.0000" in l for l in diff), diff)
        self.assertTrue(any(l.startswith("+") and "SIZE 20.0000" in l for l in diff), diff)

    def test_a_line_ending_difference_alone_is_shown(self):
        self._write_fixture(ANTENNA_FULL_LEF.replace("\n", "\r\n"), ANTENNA_GDS)
        bare = self.dir / "bare.lef"
        bare.write_text(self.bare(ANTENNA_FULL_LEF))
        status, output = self.run_cli("--abstract", str(bare))
        self.assertEqual(status, 1, output)
        self.assertIn("\\r\\n", output)

    def test_an_abstract_that_already_carries_statements_is_refused(self):
        self._write_fixture(ANTENNA_FULL_LEF, ANTENNA_GDS)
        status, output = self.run_cli("--abstract", self.lef)
        self.assertEqual(status, 1, output)
        self.assertIn("already carries an ANTENNA", output)

    # -- the PASS line the CLI prints ----------------------------------------

    def test_pass_line_comes_from_the_validated_inputs(self):
        self.assertEqual(self.validate(), ([], PASS))

    def test_no_pass_line_beside_a_diagnostic(self):
        errors, summary = self.validate(mutated(("SIZE 20.0000 BY 30.0000", "SIZE 20.0000 BY 30.5000")))
        self.assertEqual(len(errors), 1, errors)
        self.assertIsNone(summary)

    def test_no_pass_line_for_an_unreadable_lef(self):
        _, summary = check_lef.validate(str(self.dir / "absent.lef"), self.gds,
                                        top=TOP, names=NAMES, directions=DIRECTIONS)
        self.assertIsNone(summary)

    def test_cli_opens_and_parses_the_lef_and_loads_and_measures_the_gds_once(self):
        self._write_fixture(ANTENNA_FULL_LEF, ANTENNA_GDS)
        bare = self.dir / "bare.lef"
        bare.write_text(self.bare(ANTENNA_FULL_LEF))

        class CountingLayout(kdb.Layout):
            def read(self, path, *options):
                reads.append(path)
                return super().read(path, *options)

        for args in ((), ("--abstract", str(bare))):
            with self.subTest(args=args):
                reads = []
                with (
                    patch("builtins.open", wraps=open) as opened,
                    patch.object(io, "open", opened),
                    patch.object(kdb, "Layout", CountingLayout),
                    patch.object(check_lef, "parse_lef", wraps=check_lef.parse_lef) as parse,
                    patch.object(check_lef, "measure", wraps=check_lef.measure) as measure,
                ):
                    status, output = self.run_cli("--controls", *args)
                self.assertEqual(status, 0, output)
                self.assertEqual(output.splitlines()[-1], ANTENNA_PASS + "; 3 negative controls reported")
                paths = [str(call.args[0]) for call in opened.call_args_list]
                self.assertEqual(paths.count(self.lef), 1)
                self.assertEqual(reads, [self.gds])
                parse.assert_called_once_with(ANTENNA_FULL_LEF)
                measure.assert_called_once()

    def test_gds_layers_are_enumerated_once(self):
        calls = []

        class CountingLayout(kdb.Layout):
            def layer_indexes(self):
                calls.append("layer_indexes")
                return super().layer_indexes()

            def get_info(self, li):
                calls.append("get_info")
                return super().get_info(li)

        with patch.object(kdb, "Layout", CountingLayout):
            self.assertEqual(self.validate(), ([], PASS))
        self.assertEqual(calls.count("layer_indexes"), 1, calls)
        self.assertEqual(calls.count("get_info"), len(GDS_BOXES) + len(GDS_LABELS), calls)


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


class LefSyntax(unittest.TestCase):
    """``views/lef_syntax.py`` alone, with no klayout: the one reader of the
    LEF subset, and the two knobs each check sets for itself (issue #875)."""

    def test_floats_by_default(self):
        macro, = lef_syntax.parse_lef(LEF)
        self.assertEqual(macro["size"], (20.0, 30.0))
        kind, values = macro["pins"][0]["ports"][0]["layers"][0][1][0]
        self.assertEqual((kind, [type(v) for v in values]), ("RECT", [float] * 4))
        self.assertEqual(len(macro["obs"][0]["layers"]), 2)

    def test_decimals_keep_the_written_text(self):
        # what the route check needs: the text's own Decimal lands exactly on a
        # grid, where a float of the same text can round off it
        macro, = lef_syntax.parse_lef(LEF, number=Decimal)
        self.assertEqual(tuple(str(v) for v in macro["size"]), ("20.0000", "30.0000"))
        self.assertEqual([str(v) for v in macro["pins"][0]["ports"][0]["layers"][0][1][0][1]],
                         ["1.0000", "0.0000", "2.0000", "3.0000"])

    def test_a_number_neither_conversion_reads_is_a_named_error(self):
        text = mutated(("RECT 1.0000 0.0000 2.0000 3.0000 ;", "RECT 1 x 2 3 ;"))
        for number in (float, Decimal):
            with self.subTest(number=number.__name__), self.assertRaisesRegex(
                    lef_syntax.LefError, "^1 x 2 3: not numbers$"):
                lef_syntax.parse_lef(text, number=number)

    def test_antenna_statements_are_kept_and_no_other_is_read(self):
        macro, = lef_syntax.parse_lef(ANTENNA_LEF)
        self.assertEqual([p["antenna"] for p in macro["pins"]],
                         [[("ANTENNADIFFAREA", 0.36, None)], [("ANTENNAGATEAREA", 0.06, None),
                                                              ("ANTENNADIFFAREA", 0.66, None)], [], []])
        macro, = lef_syntax.parse_lef(ANTENNA_LEF, number=Decimal)
        self.assertEqual(macro["pins"][1]["antenna"][0][1], Decimal("0.0600"))
        qualified, = lef_syntax.parse_lef(mutated(("USE SIGNAL ;", "ANTENNADIFFAREA 1.035 LAYER Metal2 ;\n    USE SIGNAL ;")))
        self.assertEqual(qualified["pins"][0]["antenna"], [("ANTENNADIFFAREA", 1.035, "Metal2")])
        for text, message in (
            (mutated(("USE SIGNAL ;", "ANTENNAPARTIALMETALAREA 1.0 ;")), "ANTENNAPARTIALMETALAREA: not read"),
            (mutated(("MACRO tiny", "MACRO tiny\n  ANTENNAGATEAREA 1 ;")), "ANTENNAGATEAREA outside a PIN"),
            (mutated(("    PORT", "    PORT\n      ANTENNAGATEAREA 1 ;")), "ANTENNAGATEAREA outside a PIN"),
            (mutated(("USE SIGNAL ;", "USE SIGNAL ;\n    ANTENNAGATEAREA 1 LAYER ;")), "expected ANTENNAGATEAREA value"),
            (mutated(("USE SIGNAL ;", "USE SIGNAL ;\n    ANTENNADIFFAREA x ;")), "x: not numbers"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(lef_syntax.LefError, message):
                lef_syntax.parse_lef(text)
        # a statement wrapped across lines reads the same
        macro, = lef_syntax.parse_lef(mutated(("ANTENNADIFFAREA 0.3600 ;", "ANTENNADIFFAREA\n 0.3600 ;"),
                                                text=ANTENNA_LEF))
        self.assertEqual(macro["pins"][0]["antenna"], [("ANTENNADIFFAREA", 0.36, None)])

    def test_a_wrapped_polygon_is_converted_like_an_unwrapped_one(self):
        flat = "POLYGON 3.0000 5.0000 7.0000 5.0000 7.0000 6.0000 4.0000 6.0000 4.0000 7.0000 3.0000 7.0000 ;"
        text = mutated((flat, "POLYGON  # first vertices\n\t3.0000 5.0000 7.0000 5.0000\n\n"
                              "  # a comment line ;\n  7.0000 6.0000 4.0000 6.0000   # not the end ;\n"
                              "  4.0000 7.0000 3.0000 7.0000\n  ;  # done"))
        coordinates = flat.split()[1:-1]
        for number in (float, Decimal):
            with self.subTest(number=number.__name__):
                macro, = lef_syntax.parse_lef(text, number=number)
                kind, values = macro["obs"][0]["layers"][0][1][0]
                self.assertEqual((kind, values), ("POLYGON", [number(w) for w in coordinates]))
                self.assertEqual({type(v) for v in values}, {number})
                self.assertEqual(macro, lef_syntax.parse_lef(LEF, number=number)[0])

    def test_an_unfinished_statement_is_quoted_without_its_comments(self):
        text = "  SIZE 20.0000  # width\n\n# a whole-line comment ;\n\tBY 30.0000   # height ;\n"
        with self.assertRaises(lef_syntax.LefError) as caught:
            lef_syntax.parse_lef(text)
        self.assertEqual(str(caught.exception), "unterminated statement 'SIZE 20.0000 BY 30.0000'")

    def test_skipping_the_obstructions_leaves_the_pins_whole(self):
        macro, = lef_syntax.parse_lef(LEF, number=Decimal, skip_obs=True)
        self.assertEqual(macro["obs"], [])
        self.assertEqual([p["name"] for p in macro["pins"]], NAMES)
        self.assertEqual(len(macro["pins"][0]["ports"][0]["layers"][0][1]), 1)
        # an OBS is a block still: it must close before its MACRO does
        with self.assertRaisesRegex(lef_syntax.LefError, "unclosed block at the end of the file"):
            lef_syntax.parse_lef(mutated(("  END\nEND tiny\n", "END tiny\n")), skip_obs=True)

    def test_a_skipped_obstruction_statement_is_still_read_to_its_terminator(self):
        # a lone END inside a wrapped statement is part of it, not the OBS's END
        text = mutated(("POLYGON 3.0000 5.0000", "POLYGON  # END\n  END\n  3.0000 5.0000"))
        macro, = lef_syntax.parse_lef(text, skip_obs=True)
        self.assertEqual(macro, lef_syntax.parse_lef(LEF, skip_obs=True)[0])
        text = "MACRO tiny\n  OBS\n    RECT 1.0 2.0  # first corner\n      3.0 4.0\n"
        with self.assertRaises(lef_syntax.LefError) as caught:
            lef_syntax.parse_lef(text, skip_obs=True)
        self.assertEqual(str(caught.exception), "unterminated statement 'RECT 1.0 2.0 3.0 4.0'")

    def test_an_empty_statement_is_refused_in_both_modes(self):
        inside_obs = mutated(("  OBS\n", "  OBS\n    ;\n"))
        outside_obs = mutated(("MACRO tiny\n", "MACRO tiny\n  ; # nothing\n"))
        for text in (inside_obs, outside_obs):
            for skip_obs in (False, True):
                with self.subTest(skip_obs=skip_obs), self.assertRaisesRegex(lef_syntax.LefError, "empty statement"):
                    lef_syntax.parse_lef(text, skip_obs=skip_obs)
        # a ';' on its own line still ends the statement pending before it
        wrapped = mutated(("POLYGON 3.0000 5.0000", "POLYGON 3.0000 5.0000\n  "))
        wrapped = wrapped.replace(" ;\n", "\n  ;\n")
        for skip_obs in (False, True):
            self.assertEqual(lef_syntax.parse_lef(wrapped, skip_obs=skip_obs),
                             lef_syntax.parse_lef(LEF, skip_obs=skip_obs))

    def test_batched_lines_are_the_lines_of_splitlines(self):
        # the reader's first batch is cut before, inside and after each pair
        # of endings: "\r\n" stays one ending, and nothing else ends a batch
        size = lef_syntax._BATCH_CHARS
        rest = "".join(sorted(set(map(chr, range(0x3000))) - set(ENDINGS)))
        texts = ["", "no ending", "x" * (2 * size + 1), "\r" * (size - 1) + "\r\n\r\n\r", "a\r\n" * size]
        for first, second in itertools.product(ENDINGS, repeat=2):
            texts += ["h" * (size + offset) + first + second + rest + second + "t"
                      for offset in range(-3, 2)]
        for text in texts:
            if list(lef_syntax._lines(text)) != text.splitlines():
                self.fail(f"lines differ with {text[size - 4:size + 4]!r} around the cut of {len(text)} characters")

    def test_a_statement_reads_the_same_across_a_batch_of_lines(self):
        # the first batch is cut in a wrapped statement's comment, at the
        # line break inside it, in a block's name and between two blocks, with
        # each ending a file may be written with
        wrapped = mutated(("POLYGON 3.0000 5.0000", "POLYGON  # first ; vertices\n  3.0000 5.0000"))
        for ending in ("\n", "\r\n", "\r"):
            text = wrapped.replace("\n", ending)
            for marker, shifts in (("POLYGON  #", (0, 7, 15)), (f"{ending}  3.0000 5.0000", (0, 1, 2)),
                                   ("PIN Q[0]", (2, 5)), (f"{ending}END tiny", (0, 1, 2))):
                for shift in shifts:
                    cut = cut_at(text, marker, shift, ending)
                    with self.subTest(ending=ending, marker=marker, shift=shift):
                        self.assertEqual(list(lef_syntax._lines(cut)), cut.splitlines())
                        for number in (float, Decimal):
                            for skip_obs in (False, True):
                                self.assertEqual(lef_syntax.parse_lef(cut, number=number, skip_obs=skip_obs),
                                                 lef_syntax.parse_lef(LEF, number=number, skip_obs=skip_obs))

    def test_an_unfinished_last_statement_is_quoted_whole_across_a_batch(self):
        for ending in ("\n", "\r\n", "\r"):
            text = f"MACRO tiny{ending}  SIZE 20.0000  # width{ending}\tBY 30.0000   # height ;"
            for marker, shift in (("SIZE", 2), (f"{ending}\tBY", 0), (f"{ending}\tBY", len(ending)), ("BY", 1)):
                for skip_obs in (False, True):
                    with self.subTest(ending=ending, marker=marker, shift=shift, skip_obs=skip_obs):
                        with self.assertRaises(lef_syntax.LefError) as caught:
                            lef_syntax.parse_lef(cut_at(text, marker, shift, ending), skip_obs=skip_obs)
                        self.assertEqual(str(caught.exception), "unterminated statement 'SIZE 20.0000 BY 30.0000'")

    def test_a_read_without_the_obstructions_holds_batches_not_the_files_lines(self):
        # what the route check and the Liberty generator read: 48 batches of
        # obstructions nobody keeps, and a CR-only file is batched like the
        # rest. The read holds a batch, its lines and the list of them, about
        # three batches in bytes; the lines of the whole text are near 100.
        size = lef_syntax._BATCH_CHARS
        shape = "        RECT 14.0000 6.0000 18.0000 6.5000 ;\n"
        for ending in ("\n", "\r\n", "\r"):
            text = mutated((shape, shape * (48 * size // len(shape)))).replace("\n", ending)
            self.assertGreater(len(text), 48 * size)
            with self.subTest(ending=ending):
                peak, macros = peak_allocation(lef_syntax.parse_lef, text, number=Decimal, skip_obs=True)
                self.assertEqual(macros, lef_syntax.parse_lef(LEF, number=Decimal, skip_obs=True))
                self.assertLess(peak, 8 * size)

    def test_a_statement_on_one_line_never_goes_through_the_buffer(self):
        # what klt lef-abstract emits: every statement of both delivered LEFs
        # ends on its own line, so none is buffered to be joined back alone
        # (#2458). Each statement is one line of its file: that premise is
        # checked first, so a LEF rewritten with wrapped statements fails as
        # that, and only a one-line statement joined again fails as a join.
        joins = []
        code = lef_syntax._statements.__code__

        def profile(frame, event, arg):
            if event == "c_call" and frame.f_code is code and getattr(arg, "__name__", None) == "join":
                joins.append(len(frame.f_locals["pending"]))

        for name in ("sram_256x32.lef", "sram_256x32_array.lef"):
            with open(os.path.join(ROOT, "views", name), encoding="utf-8") as f:
                text = f.read()
            lines = {raw.split("#", 1)[0].strip() for raw in text.splitlines()}
            joins.clear()
            sys.setprofile(profile)
            try:
                statements = list(lef_syntax._statements(text))
            finally:
                sys.setprofile(None)
            with self.subTest(lef=name):
                self.assertGreater(len(statements), 1000)
                self.assertEqual([s for s in statements if s not in lines and s + ";" not in lines], [])
                self.assertEqual(joins, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
