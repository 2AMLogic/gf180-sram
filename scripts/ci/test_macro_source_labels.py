#!/usr/bin/env python3
"""Tests for the macro's label index, ``source_labels`` (issue #2235).

Assembly reads one Metal3 point of the row path, the first ``wl0`` label in
shape order, so that is the only one the index keeps. The other blocks' Metal3
buses (the I/O slice's ``wl_en`` among them) keep every point.

Loading ``layout/macro/generate.py`` needs ``klayout``; without it every test
here is skipped:

    uv run --with klayout python3 scripts/ci/test_macro_source_labels.py

Run: python3 scripts/ci/test_macro_source_labels.py   (or via `npm test`)
"""
from __future__ import annotations

import importlib.util
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

import layout.common as common  # noqa: E402  (repo root put on sys.path above)

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None

if HAS_KLAYOUT:
    gen = common.load_module("_sram_macro_source_labels_test", "layout/macro/generate.py")


def index(block, texts):
    """``source_labels`` of a one-cell block holding ``texts``: (layer, name, y in um)."""
    ly = gen.kdb.Layout()
    ly.dbu = 0.001
    top = ly.create_cell("top")
    for lp, name, y in texts:
        top.shapes(ly.layer(*lp)).insert(gen.kdb.Text(name, gen.kdb.Trans(0, gen.nm(y))))
    return gen.source_labels(ly, top, block)


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (layout/macro/generate.py imports it)")
class SourceLabels(unittest.TestCase):
    def texts(self):
        m2, m3 = gen.L_M2_LBL, gen.L_M3_LBL
        return [(m3, "wl1", 1.0), (m3, "wl0", 2.0), (m3, "wl0", 3.0), (m3, "wl_en", 4.0),
                (m2, "wl_en", 5.0), (m2, "wl_en", 6.0)]

    def test_row_path_keeps_only_the_first_wl0_metal3_point(self):
        lab = index("row_path", self.texts())
        self.assertEqual(lab[gen.L_M3_LBL], {"wl0": [(0.0, 2.0)]})
        self.assertEqual(lab[gen.L_M2_LBL], {"wl_en": [(0.0, 5.0), (0.0, 6.0)]})

    def test_other_blocks_keep_every_metal3_point(self):
        lab = index("io_slice", self.texts())
        self.assertEqual(sum(map(len, lab[gen.L_M3_LBL].values())), 4)

    def test_missing_wl0_leaves_the_lookup_empty(self):
        lab = index("row_path", [(gen.L_M3_LBL, "wl1", 1.0)])
        self.assertEqual(gen.label_pts(lab, gen.L_M3_LBL, "wl0"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
