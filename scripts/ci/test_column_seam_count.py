#!/usr/bin/env python3
"""The column seam check refuses a short or repeated bit-line stub plan (#1690).

``check_bitline_seams`` probes where ``_bl_stub_plan()`` says, so a missing
entry would drop a stub and its probe together. These run the check on
synthetic geometry -- one continuous Metal1 stripe per bit line -- so no PDK
or committed GDS is needed. Without klayout the tests skip locally but FAIL
when ``CI`` is set.

Run: python3 scripts/ci/test_column_seam_count.py   (or via `npm run test`)
"""
from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from layout.common import load_module  # noqa: E402


class TestSeamCrossingCount(unittest.TestCase):
    def setUp(self):
        if importlib.util.find_spec("klayout") is None:
            if os.environ.get("CI"):
                self.fail("klayout is not importable in CI; the seam check was not tested")
            self.skipTest("klayout not installed")
        self.gen = load_module("_column_generate_under_test", "layout/periphery/column/generate.py")
        self.plan = self.gen._bl_stub_plan()
        kdb = self.gen.kdb
        self.layout = kdb.Layout()
        self.layout.dbu = 0.001
        self.top = self.layout.create_cell("seams")
        shapes = self.top.shapes(self.layout.layer(*self.gen.L_METAL1))
        self.arr_h = 10_000
        for i in range(self.gen.N_SLICES):
            for _net, x_um, _toward in self.plan:
                x = i * self.gen.nm(self.gen.SLICE_W) + self.gen.nm(x_um)
                shapes.insert(kdb.Box(x - 150, -2000, x + 150, self.arr_h + 2000))

    def check(self, plan):
        with mock.patch.object(self.gen, "_bl_stub_plan", return_value=plan):
            return self.gen.check_bitline_seams(self.layout, self.top, 0, self.arr_h)

    def test_full_plan_checks_512_crossings(self):
        self.assertEqual(self.check(self.plan), 512)

    def test_omitted_stub_raises(self):
        with self.assertRaisesRegex(RuntimeError, "checked 448 .* expected 512"):
            self.check(self.plan[:-1])

    def test_repeated_stub_raises(self):
        with self.assertRaisesRegex(RuntimeError, "checked 448 .* expected 512"):
            self.check(self.plan[:-1] + self.plan[:1])


if __name__ == "__main__":
    unittest.main()
