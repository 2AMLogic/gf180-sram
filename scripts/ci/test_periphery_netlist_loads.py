#!/usr/bin/env python3
"""Check that placement retries share one netlist read per block build."""
import contextlib
import importlib.util
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


class TestPeripheryNetlistLoads(unittest.TestCase):
    def test_one_load_per_build_across_retries(self):
        if importlib.util.find_spec("klayout") is None:
            if os.environ.get("CI"):
                self.fail("klayout is required to test placement retries in CI")
            self.skipTest("klayout not installed")

        import klayout.db as kdb
        from layout.periphery import engine
        from layout.periphery.column import generate as column
        from layout.periphery.control import generate as control

        for generator, block in (
            (column, "precharge_slice"), (column, "io_slice"),
            (control, "sram_ctrl"), (control, "col_decode"),
        ):
            with (
                self.subTest(block=block),
                mock.patch.object(engine, "parse_spice", wraps=engine.parse_spice) as parse,
                contextlib.redirect_stderr(io.StringIO()),
            ):
                layout = kdb.Layout()
                netlist = os.path.join(engine.NETLIST_DIR, f"{block}.spice")
                failure = RuntimeError("forced routing failure")
                with mock.patch.object(engine, "route", side_effect=failure) as route:
                    with self.assertRaisesRegex(RuntimeError, "forced routing failure"):
                        generator.build_cell(layout, block)
                    self.assertEqual(route.call_count, generator.MAX_BUMP + 1)
                parse.assert_called_once_with(netlist)
                parse.reset_mock()

                with mock.patch.object(engine, "route", side_effect=[failure, failure, None]) as route:
                    cell, _ = generator.build_cell(layout, block)
                    self.assertEqual(cell.name, block)
                    self.assertEqual(route.call_count, 3)
                parse.assert_called_once_with(netlist)


if __name__ == "__main__":
    unittest.main()
