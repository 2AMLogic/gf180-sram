#!/usr/bin/env python3
"""Tests for the macro's local geometry predicates (issue #1877).

``layout/macro/generate.py`` picks its strap bars and seam bridges with
``clear`` and ``covered``. Both read the placed geometry near a candidate
rectangle as raw recursive shapes. Only the anchor exemption needs connected
polygons, so ``clear`` merges them there. Pinned here on synthetic layouts,
with no PDK: a connected pair anchored on one rectangle is exempt as a whole,
a disconnected obstruction still blocks, and coverage holds across two
touching rectangles. The seam bridge's candidate Via1 heights are pinned too.

Loading ``layout/macro/generate.py`` needs ``klayout``; without it every test
here is skipped:

    uv run --with klayout python3 scripts/ci/test_macro_clearance.py

Run: python3 scripts/ci/test_macro_clearance.py   (or via `npm test`)
"""
from __future__ import annotations

import importlib.util
import os
import sys
import types
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

import layout.common as common  # noqa: E402  (repo root put on sys.path above)

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None

if HAS_KLAYOUT:
    gen = common.load_module("_sram_macro_clearance_test", "layout/macro/generate.py")


def placed(*rects):
    """A stand-in macro holding ``rects`` (um) on Metal2, each in its own child cell."""
    ly = gen.kdb.Layout()
    ly.dbu = 0.001
    top = ly.create_cell("top")
    li = ly.layer(*gen.L_M2)
    for i, rect in enumerate(rects):
        child = ly.create_cell(f"c{i}")
        child.shapes(li).insert(gen.kdb.Box(*(gen.nm(v) for v in rect)))
        top.insert(gen.kdb.CellInstArray(child.cell_index(), gen.kdb.Trans()))
    return types.SimpleNamespace(ly=ly, top=top)


# Two rectangles that touch at x = 1, and a third 0.1 um above the second.
LEFT, RIGHT = (0.0, 0.0, 1.0, 0.4), (1.0, 0.0, 2.0, 0.4)
OTHER = (1.4, 0.5, 2.0, 0.9)
ANCHOR = [(0.2, 0.2)]  # on LEFT only


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (layout/macro/generate.py imports it)")
class LocalPredicates(unittest.TestCase):
    def test_coverage_spans_touching_rectangles(self):
        self.assertTrue(gen.covered(placed(LEFT, RIGHT), gen.L_M2, (0.8, 0.1, 1.2, 0.3)))

    def test_partial_coverage_is_not_covered(self):
        self.assertFalse(gen.covered(placed(LEFT, RIGHT), gen.L_M2, (1.8, 0.1, 2.2, 0.3)))

    def test_anchor_exempts_the_whole_connected_polygon(self):
        new = (1.4, 0.0, 1.8, 0.4)  # over RIGHT, which the anchor does not touch
        m = placed(LEFT, RIGHT)
        self.assertFalse(gen.clear(m, gen.L_M2, new))
        self.assertTrue(gen.clear(m, gen.L_M2, new, anchors=ANCHOR))

    def test_disconnected_obstruction_still_blocks_an_anchored_check(self):
        m = placed(LEFT, RIGHT, OTHER)
        self.assertFalse(gen.clear(m, gen.L_M2, (1.4, 0.0, 1.8, 0.4), anchors=ANCHOR))

    def test_absent_layer_is_clear_and_uncovered(self):
        m = placed(LEFT)
        self.assertTrue(gen.clear(m, gen.L_M3, LEFT))
        self.assertTrue(gen.clear(m, gen.L_M3, LEFT, anchors=ANCHOR))
        self.assertFalse(gen.covered(m, gen.L_M3, LEFT))


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (layout/macro/generate.py imports it)")
class SeamViaHeights(unittest.TestCase):
    def test_rail_exactly_half_a_micron_wide_keeps_every_candidate(self):
        self.assertEqual(gen.seam_via_heights(0.0, 0.5), (0.25, 0.45, 0.05, 0.65, -0.15))

    def test_wider_rail_keeps_candidates_on_the_inclusive_margin(self):
        # 0.9 and 0.1 lie exactly 0.1 um inside the edges.
        self.assertEqual(gen.seam_via_heights(0.0, 1.0), (0.5, 0.7, 0.3, 0.9, 0.1))

    def test_wider_rail_drops_candidates_outside_the_margin_in_order(self):
        self.assertEqual(gen.seam_via_heights(0.0, 0.8), (0.4, 0.6, 0.2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
