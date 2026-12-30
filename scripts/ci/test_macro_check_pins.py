#!/usr/bin/env python3
"""Tests for the macro GDS pin checker ``layout/macro/check_pins.py`` (issue #789).

The checker reads each pin's metal locally: the recursive touching iterator
on the expected drawing layer returns only the shapes under the 4 x 4 dbu
probe, which are subtracted from the probe (the subtraction covers their
union, so they are not merged first) -- no whole-layer region is built.
These tests pin that on a fixture small enough to read, with no PDK and no
klt (skipped when klayout is absent):

* the fixture -- all 109 #198 pins, every signal a one-instance Metal2 pad
  along the bottom edge and both supply labels over a Metal3 strap at the
  top edge -- passes, as does the committed macro GDS;
* two touching shapes in separate child instances still cover one probe;
* a one-dbu gap between them fails that pin alone;
* a label moved off its pad fails that pin alone;
* a layout with no Metal2 drawing layer at all fails every signal pin;
* a duplicate label left in a child cell fails as a duplicate, as outside the
  top cell and as off its pad and edge: the label scan covers every cell;
* a label on a layer no pin uses is still an extra: the scan covers every layer;
* a repeated unexpected label is reported both as extra and as duplicated.

Each failing case changes one thing, so the diagnostics are the rule's own.

Run: python3 scripts/ci/test_macro_check_pins.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None

if HAS_KLAYOUT:  # layout/macro/check_pins.py imports klayout.db at module level
    import klayout.db as kdb  # noqa: E402

    from layout.common import load_module  # noqa: E402

    check_pins = load_module("_check_pins_test", "layout/macro/check_pins.py")

    # The fixture: a 319 x 21.5 um block, dbu 1 nm, lower-left at (-0.5, -0.5) um.
    TOP = "sram_256x32"
    COMMITTED = os.path.join(ROOT, "layout", "macro", "sram_256x32.gds")
    METAL2, METAL2_LABEL, METAL3, METAL3_LABEL = (36, 0), (36, 10), (42, 0), (42, 10)
    SUPPLIES = ("VDD", "VSS")
    PITCH = 3000
    PAD = (-500, -500, 500, 500)
    SIGNALS = ([f"A[{i}]" for i in range(7, -1, -1)] + ["CEN", "GWEN", "CLK"]
               + [f"{bus}[{i}]" for bus in ("D", "WEN", "Q") for i in range(32)])
    X = {name: i * PITCH for i, name in enumerate(SIGNALS)}
    OUTLINE = (-500, -500, max(X.values()) + 500, 21000)
    STRAP = (-500, 19000, OUTLINE[2], OUTLINE[3])
    HALVES = [("half_l", (-500, -500, 0, 500)), ("half_r", (0, -500, 500, 500))]
    GAPPED = [("gap_l", (-500, -500, -1, 500)), ("gap_r", (0, -500, 500, 500))]
    PASS = ("PASS: 107 signal pins on Metal2 along the bottom edge + VDD/VSS Metal3 straps "
            "on the top edge; no missing, extra or duplicate label\n")


def off_metal(name: str, x_dbu: int, y_dbu: int = 0) -> str:
    return f"{name}: label at ({x_dbu / 1000:.3f}, {y_dbu / 1000:.3f}) is not over 36/0 metal"


def write_fixture(path: str, pieces=None, moved=None, metal=True, stray=None) -> None:
    """Write the fixture GDS: a ``pad`` child instance and a Metal2 label per
    signal at the bottom edge, a ``strap`` child instance under both Metal3
    labels at the top. ``pieces`` maps a signal to the ``(cell, box)`` Metal2
    children placed at its pad origin instead of ``pad``; ``moved`` maps a
    signal to the x its label moves to; ``metal`` False draws no Metal2.
    ``stray`` lists ``(cell, (layer, datatype), (x, y), text)`` labels beyond
    the pin set: each goes in a new child cell ``cell`` instantiated at the
    origin, or in the top cell when ``cell`` is None."""
    ly = kdb.Layout()
    ly.dbu = 0.001
    top = ly.create_cell(TOP)
    top.shapes(ly.layer(1, 0)).insert(kdb.Box(*OUTLINE))
    children = {}

    def child(name, lp, box):
        if name not in children:
            children[name] = ly.create_cell(name)
            children[name].shapes(ly.layer(*lp)).insert(kdb.Box(*box))
        return children[name]

    if metal:
        for name, x in X.items():
            for cell_name, box in (pieces or {}).get(name, [("pad", PAD)]):
                top.insert(kdb.CellInstArray(child(cell_name, METAL2, box).cell_index(), kdb.Trans(x, 0)))
    top.insert(kdb.CellInstArray(child("strap", METAL3, STRAP).cell_index(), kdb.Trans()))
    for name, x in X.items():
        top.shapes(ly.layer(*METAL2_LABEL)).insert(kdb.Text(name, kdb.Trans((moved or {}).get(name, x), 0)))
    for name, y in (("VDD", 20500), ("VSS", 19500)):
        top.shapes(ly.layer(*METAL3_LABEL)).insert(kdb.Text(name, kdb.Trans(0, y)))
    for in_cell, lp, (x, y), text in stray or ():
        if in_cell is None:
            cell = top
        else:
            cell = ly.create_cell(in_cell)
            top.insert(kdb.CellInstArray(cell.cell_index(), kdb.Trans()))
        cell.shapes(ly.layer(*lp)).insert(kdb.Text(text, kdb.Trans(x, y)))
    ly.write(path)


def run(path: str) -> tuple[int, str]:
    """The checker's exit status and output on ``path``."""
    out = io.StringIO()
    argv, sys.argv = sys.argv, ["check_pins.py", path]
    try:
        with contextlib.redirect_stdout(out):
            rc = check_pins.main()
    finally:
        sys.argv = argv
    return rc, out.getvalue()


def diagnostics(output: str) -> list[str]:
    return [line[2:] for line in output.splitlines() if line.startswith("  ")]


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed")
class CheckPins(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.gds = str(Path(self._tmp.name) / "macro.gds")

    def tearDown(self):
        self._tmp.cleanup()

    def check(self, **fixture) -> tuple[int, str]:
        write_fixture(self.gds, **fixture)
        return run(self.gds)

    def test_fixture_carries_exactly_the_expected_pins(self):
        self.assertEqual(sorted(SIGNALS + list(SUPPLIES)), sorted(check_pins.expected()))

    def test_fixture_passes(self):
        self.assertEqual(self.check(), (0, PASS))

    def test_committed_macro_gds_passes(self):
        self.assertEqual(run(COMMITTED), (0, PASS))

    def test_touching_shapes_in_separate_instances_cover_one_probe(self):
        self.assertEqual(self.check(pieces={"CLK": HALVES}), (0, PASS))

    def test_a_one_dbu_gap_between_them_fails_that_pin(self):
        rc, out = self.check(pieces={"CLK": GAPPED})
        self.assertEqual(rc, 1)
        self.assertTrue(out.startswith("FAIL: 1 pin problem(s) in "), out)
        self.assertEqual(diagnostics(out), [off_metal("CLK", X["CLK"])])

    def test_a_label_off_its_pad_fails_that_pin(self):
        x = X["CLK"] + 1500
        rc, out = self.check(moved={"CLK": x})
        self.assertEqual(rc, 1)
        self.assertTrue(out.startswith("FAIL: 1 pin problem(s) in "), out)
        self.assertEqual(diagnostics(out), [off_metal("CLK", x)])

    def test_no_metal2_drawing_layer_fails_every_signal_pin(self):
        rc, out = self.check(metal=False)
        self.assertEqual(rc, 1)
        self.assertTrue(out.startswith(f"FAIL: {len(SIGNALS)} pin problem(s) in "), out)
        self.assertCountEqual(diagnostics(out), [off_metal(name, x) for name, x in X.items()])

    def test_a_duplicate_label_in_a_child_cell_fails_as_such(self):
        x, y = X["CLK"], 15000
        rc, out = self.check(stray=[("leftover", METAL2_LABEL, (x, y), "CLK")])
        self.assertEqual(rc, 1)
        self.assertTrue(out.startswith("FAIL: 4 pin problem(s) in "), out)
        self.assertEqual(diagnostics(out), [
            "duplicated labels: ['CLK']",
            "labels outside the top cell, in ['leftover']",
            off_metal("CLK", x, y),
            "CLK: not on the bottom edge (y=15.000, bottom=-0.500)",
        ])

    def test_a_label_on_an_unrelated_layer_fails_as_extra(self):
        rc, out = self.check(stray=[(None, (1, 0), (0, 10000), "STRAY")])
        self.assertEqual(rc, 1)
        self.assertTrue(out.startswith("FAIL: 1 pin problem(s) in "), out)
        self.assertEqual(diagnostics(out), ["extra labels: ['STRAY']"])

    def test_a_repeated_unexpected_label_fails_as_extra_and_duplicated(self):
        label = (None, METAL2_LABEL, (0, 10000), "STRAY")
        rc, out = self.check(stray=[label, label])
        self.assertEqual(rc, 1)
        self.assertEqual(diagnostics(out),
                         ["extra labels: ['STRAY']", "duplicated labels: ['STRAY']"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
