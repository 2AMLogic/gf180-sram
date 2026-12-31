#!/usr/bin/env python3
"""``emit_routes`` draws cuts from the successful routing attempt only (#1891).

A failed attempt leaves via reservations on the router; the retry must clear
them before emission, and exhaustion must raise before anything is emitted.
The path search is scripted so both cases are forced. Without klayout the
tests skip locally but FAIL when ``CI`` is set.

Run: python3 scripts/ci/test_periphery_emit_routes.py   (or via `npm run test`)
"""
from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)


class TestEmitRoutesAfterRetry(unittest.TestCase):
    def setUp(self):
        if importlib.util.find_spec("klayout") is None:
            if os.environ.get("CI"):
                self.fail("klayout is not importable in CI; emit_routes was not checked")
            self.skipTest("klayout not installed")
        from layout.periphery import engine

        self.engine = engine
        self.ctx = engine.Ctx(0, 20, 20)
        m1 = engine.M1
        self.ctx.term("a", [(m1, 1, 1)])
        self.ctx.term("a", [(m1, 2, 1)])
        self.ctx.term("a", [(m1, 9, 9)])

    def _boxes_at(self, layer, col, row, half):
        e = self.engine
        x, y = e.X(col), e.Y(row)
        want = tuple(round(v, 3) for v in (x - half, y - half, x + half, y + half))
        return want in self.ctx.shapes[layer]

    def test_partial_attempt_contributes_no_cuts(self):
        e = self.engine
        m1, m2, m3 = e.M1, e.M1 + 1, e.M1 + 2
        first = [(m1, 1, 1), (m2, 1, 1), (m2, 2, 1), (m1, 2, 1)]
        second = [(m1, 1, 1), (m1, 2, 1)]
        third = [(m1, 2, 1), (m2, 2, 1), (m3, 2, 1), (m3, 2, 9), (m3, 9, 9),
                 (m2, 9, 9), (m1, 9, 9)]
        # attempt 1: one leg commits vias, the next fails; attempt 2 succeeds
        paths = iter([first, None, second, third])
        with mock.patch.object(e.Router, "_search", lambda *_: next(paths)):
            e.route(self.ctx, "t")
        _, edges = self.ctx.router.routes["a"]
        self.assertEqual(edges, {
            ((m1, 1, 1), (m1, 2, 1)),
            ((m3, 2, 1), (m3, 2, 9)),
            ((m3, 2, 9), (m3, 9, 9)),
        })
        e.emit_routes(self.ctx)
        self.assertEqual(self.ctx.router.via1, {(2, 1), (9, 9)})
        self.assertEqual(len(self.ctx.shapes[e.L_VIA1]), 2)
        self.assertEqual(len(self.ctx.shapes[e.L_VIA2]), 2)
        self.assertTrue(self._boxes_at(e.L_VIA1, 2, 1, e.HVIA))
        self.assertTrue(self._boxes_at(e.L_VIA1, 9, 9, e.HVIA))
        self.assertTrue(self._boxes_at(e.L_VIA2, 2, 1, e.HVIA))
        self.assertTrue(self._boxes_at(e.L_VIA2, 9, 9, e.HVIA))
        # the abandoned via at (1, 1) widens no Metal1 pad either
        self.assertFalse(self._boxes_at(e.L_METAL1, 1, 1, e.HPAD))

    def test_exhaustion_raises(self):
        with mock.patch.object(self.engine.Router, "_search", lambda *_: None):
            with self.assertRaisesRegex(RuntimeError, "unrouted nets"):
                self.engine.route(self.ctx, "t")


if __name__ == "__main__":
    unittest.main()
