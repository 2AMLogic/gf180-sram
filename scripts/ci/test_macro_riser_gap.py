#!/usr/bin/env python3
"""Tests for the macro's top-channel riser score, ``riser_gap`` (issue #762).

``layout/macro/generate.py`` places the control block at the offset that
maximises the smallest x distance between two top-channel risers on different
nets. Issue #762 replaced the all-pairs scan (595 pairs for the 35 risers)
with a sorted adjacent-pairs scan (34 pairs). The two scores are equal
because the closest pair on different nets always has a net transition
between its endpoints, and an adjacent transition is never farther apart than
that pair -- for coincident risers and for runs of risers on one net too.

Pinned here against ``all_pairs``, an exact copy of the expression the scan
replaced, on hand-written cases and on seeded random inputs:

* three risers on one net closer together than any scored gap;
* coincident risers on different nets (score 0);
* nearest different-net risers that are not neighbours in net order, so the
  score depends on sorting by x first.

Loading ``layout/macro/generate.py`` needs ``klayout``, which it imports at
module level; without it every test here is skipped. Run it under the
generators' interpreter so nothing is skipped:

    uv run --with klayout python3 scripts/ci/test_macro_riser_gap.py

Run: python3 scripts/ci/test_macro_riser_gap.py   (or via `npm test`)
"""
from __future__ import annotations

import importlib.util
import os
import random
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

import layout.common as common  # noqa: E402  (repo root put on sys.path above)

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None

GENERATOR = "layout/macro/generate.py"

if HAS_KLAYOUT:
    gen = common.load_module("_sram_macro_generate_test", GENERATOR)


def all_pairs(pts: dict[str, dict[str, float]]) -> float:
    """The scan ``riser_gap`` replaced: every pair of risers on different nets."""
    flat = [(x, n) for n, xs in pts.items() for x in xs.values()]
    return min(abs(a[0] - b[0]) for i, a in enumerate(flat) for b in flat[i + 1:] if a[1] != b[1])


def keyed(*xs: float) -> dict[str, float]:
    """One net's risers, keyed by source block as ``top_xs`` returns them."""
    return dict(zip(("ctrl", "strip", "col_decode"), xs, strict=False))


def _grid(rng: random.Random) -> float:
    """A coarse grid, so coincident risers and equal gaps are common."""
    return 0.25 * rng.randrange(0, 40)


def _scattered(rng: random.Random) -> float:
    """The generator's rounding: a 1 nm grid over a few tens of um."""
    return round(rng.uniform(0.0, 50.0), 3)


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (layout/macro/generate.py imports it)")
class TestRiserGap(unittest.TestCase):
    def test_scores_the_closest_risers_on_different_nets(self):
        pts = {"aq0": keyed(10.0, 12.0), "aqb0": keyed(11.0, 15.0)}
        self.assertEqual(gen.riser_gap(pts), 1.0)

    def test_same_net_run_closer_than_any_scored_gap(self):
        # aq0's three risers are 0.125 apart; the closest different-net pair is
        # aq0 (10.25) to aqb0 (10.5). The same-net neighbours must not be scored.
        pts = {"aq0": keyed(10.0, 10.125, 10.25), "aqb0": keyed(10.5), "wl_en": keyed(11.0)}
        self.assertEqual(gen.riser_gap(pts), 0.25)
        self.assertEqual(gen.riser_gap(pts), all_pairs(pts))

    def test_coincident_risers_on_different_nets_score_zero(self):
        pts = {"aq0": keyed(10.0, 12.0, 12.0), "aqb0": keyed(12.0, 13.0), "wl_en": keyed(10.0)}
        self.assertEqual(gen.riser_gap(pts), 0.0)

    def test_nearest_risers_in_x_order_not_in_net_order(self):
        # In pts order the neighbours are (aq0 1.0, aq0 4.0), (aq0 4.0, aqb0 2.0),
        # (aqb0 2.0, aqb0 5.0): an unsorted adjacent scan would score 2.0.
        pts = {"aq0": keyed(1.0, 4.0), "aqb0": keyed(2.0, 5.0)}
        self.assertEqual(gen.riser_gap(pts), 1.0)
        self.assertEqual(gen.riser_gap(pts), all_pairs(pts))

    def test_equal_gaps_between_three_nets(self):
        pts = {"aq0": keyed(0.0, 1.0), "aqb0": keyed(0.5), "wl_en": keyed(1.5)}
        self.assertEqual(gen.riser_gap(pts), 0.5)

    def test_matches_the_all_pairs_scan_on_seeded_random_inputs(self):
        rng = random.Random(762)
        zero = 0
        for case in range(3000):
            nets = [f"n{i}" for i in range(rng.randint(2, 17))]
            draw = _grid if case % 2 else _scattered
            pts = {n: keyed(*(draw(rng) for _ in range(rng.randint(1, 3)))) for n in nets}
            with self.subTest(case=case):
                gap = gen.riser_gap(pts)
                self.assertEqual(gap, all_pairs(pts))
            zero += gap == 0.0
        # the fixture must actually reach the coincident-riser path
        self.assertGreater(zero, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
