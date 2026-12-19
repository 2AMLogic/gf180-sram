#!/usr/bin/env python3
"""Tests for the macro's band rail bounds (issue #821).

``layout/macro/generate.py`` wires each supply rail of the io and the
precharge band to its trunk (a Metal1 bar and a Via1 onto the Metal2 trunk)
and bridges the array's supply stripes to the precharge rails (a Metal2
bridge and a Via1 onto the rail). Both need the same thing: the Metal1
bounds of the supply's rail where it meets the band's array-side edge, which
``rail_at_edge`` reads from a merged recursive Metal1 region of the imported
slice. Issue #821 looks those bounds up once per slice and supply -- four
lookups per build -- where the array-to-precharge seam used to repeat the
two precharge lookups on each side (eight). Pinned here on the committed
blocks, with no PDK:

* one build looks up ``(io_slice, VDD)``, ``(io_slice, VSS)``,
  ``(precharge_slice, VDD)`` and ``(precharge_slice, VSS)`` exactly once
  each, so the trunk bars on both sides and the seam bridges on both sides
  read one set of bounds. ``rail_at_edge`` is local to ``wire_macro``, so
  its calls are counted through a profile hook, not the module namespace.

Loading ``layout/macro/generate.py`` needs ``klayout``, which it imports at
module level; without it every test here is skipped. Run it under the
generators' interpreter so nothing is skipped:

    uv run --with klayout python3 scripts/ci/test_macro_rail_bounds.py

Run: python3 scripts/ci/test_macro_rail_bounds.py   (or via `npm test`)
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import sys
import unittest
from collections import Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

import layout.common as common  # noqa: E402  (repo root put on sys.path above)

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None

GENERATOR = "layout/macro/generate.py"

if HAS_KLAYOUT:
    gen = common.load_module("_sram_macro_rail_bounds_test", GENERATOR)

    ONCE_PER_SLICE_AND_SUPPLY = Counter({(block, net): 1 for block in ("io_slice", "precharge_slice")
                                         for net in ("VDD", "VSS")})


def rail_lookups() -> Counter:
    """``rail_at_edge`` calls during one ``build()``, counted by (slice, supply)."""
    calls = []

    def prof(frame, event, arg):
        if event == "call" and frame.f_code.co_name == "rail_at_edge":
            args = frame.f_locals
            calls.append((args["block"], args["net"]))

    previous = sys.getprofile()
    sys.setprofile(prof)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            gen.build()
    finally:
        sys.setprofile(previous)
    return Counter(calls)


@unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (layout/macro/generate.py imports it)")
class RailBounds(unittest.TestCase):
    def test_each_slice_and_supply_is_looked_up_once_per_build(self):
        self.assertEqual(rail_lookups(), ONCE_PER_SLICE_AND_SUPPLY)


if __name__ == "__main__":
    unittest.main(verbosity=2)
