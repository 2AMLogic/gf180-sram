#!/usr/bin/env python3
"""Check obstacle clearance at the first and last anchors of the routing grid."""
import importlib.util
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


class TestObstacleBounds(unittest.TestCase):
    def setUp(self):
        if importlib.util.find_spec("klayout") is None:
            if os.environ.get("CI"):
                self.fail("klayout is required to test the routing grid")
            self.skipTest("klayout not installed")
        from layout.periphery import engine

        self.engine = engine

    def test_forward_edges_at_last_anchor(self):
        e = self.engine
        spacing = e.M1_SPACE
        col, row = 3, -1
        for layer in (e.M1, e.M2, e.M3):
            for direction in ("h", "v"):
                for inset in (0, 0.5e-9, 2e-9):
                    with self.subTest(layer=layer, direction=direction, inset=inset):
                        router = e.Router(-3, row, col + 1)
                        # Place the obstacle beyond the far end of just this edge.
                        if direction == "h":
                            x = e.X(col + 1) + e.HWIRE + spacing - inset
                            y = e.Y(row)
                        else:
                            x = e.X(col)
                            y = e.Y(row + 1) + e.HWIRE + spacing - inset
                        router.add_obstacle(layer, (x, y, x + 0.1, y + 0.1), "a", spacing)
                        key = (layer, col, row, direction)
                        self.assertEqual(router.enear, {key: "a"} if inset > 1e-9 else {})
                        self.assertEqual(router.near, {})

    def test_metal1_pad_at_first_anchor(self):
        e = self.engine
        router = e.Router(-2, 2, 4)
        # From below the first row this reaches the wider M1 node only.
        x = e.X(0)
        y = e.Y(-2) - e.HPAD - e.M1_SPACE + 0.001
        router.add_obstacle(e.M1, (x, y - 0.1, x + 0.1, y), "a", e.M1_SPACE)
        self.assertEqual(router.near, {(e.M1, 0, -2): "a"})
        self.assertEqual(router.enear, {})


if __name__ == "__main__":
    unittest.main()
