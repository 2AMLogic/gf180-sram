#!/usr/bin/env python3
"""A failed periphery route releases its partial tree and nothing else (#1884).

Net "a" claims wire nodes and a via reaching its second terminal, then fails on
a third that lies off the grid. No PDK or committed GDS is needed. Without
klayout the tests skip locally but FAIL when ``CI`` is set.

Run: python3 scripts/ci/test_router_failed_route.py   (or via `npm run test`)
"""
from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)


class TestFailedRouteRelease(unittest.TestCase):
    def setUp(self):
        if importlib.util.find_spec("klayout") is None:
            if os.environ.get("CI"):
                self.fail("klayout is not importable in CI; the router was not tested")
            self.skipTest("klayout not installed")
        from layout.periphery import engine

        self.engine = engine
        self.router = engine.Router(0, 5, 10)
        m1, m2 = engine.M1, engine.M2
        self.terms = {
            "a": [frozenset({(m1, 0, 0)}), frozenset({(m2, 3, 0), (m2, 3, 1)}),
                  frozenset({(m1, 100, 0)})],
            "b": [frozenset({(m1, 0, 4)}), frozenset({(m1, 3, 4)})],
        }
        for net, ts in self.terms.items():
            self.router.terms[net].extend(ts)
        self.reserved = {n: net for net, ts in self.terms.items() for t in ts for n in t}

    def test_failure_keeps_only_terminals_and_vias(self):
        r = self.router
        r.reset_routes()
        self.assertTrue(r.route_net("b"))
        before = dict(r.owner)
        claimed = set()
        commit = r._commit

        def spy(net, path, tree, edges):
            commit(net, path, tree, edges)
            claimed.update(path)

        with mock.patch.object(r, "_commit", side_effect=spy):
            self.assertFalse(r.route_net("a"))
        self.assertTrue(claimed - set(self.reserved), "no nonterminal was claimed")
        self.assertTrue(r.via1, "no via was claimed")
        self.assertEqual(r.owner, before)
        self.assertNotIn("a", r.routes)

    def test_each_retry_starts_from_the_reset_state(self):
        r = self.router
        seen = []
        route_net = r.route_net

        def spy(net):
            if net == "a":
                seen.append((dict(r.owner), set(r.via1), set(r.via2), dict(r.routes)))
            return route_net(net)

        with mock.patch.object(r, "route_net", side_effect=spy):
            self.assertEqual(r.route_all(["a", "b"]), ["a"])
        self.assertEqual(seen, [(self.reserved, set(), set(), {})] * self.engine.ROUTE_TRIES)


if __name__ == "__main__":
    unittest.main()
