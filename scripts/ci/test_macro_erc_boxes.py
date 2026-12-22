"""Check the macro ERC substrate assertions against the committed GDS and a buried row."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import klayout.db as kdb
except ImportError:
    kdb = None

MACRO = Path(__file__).resolve().parents[2] / "layout" / "macro"
GDS = MACRO / "sram_256x32.gds"
SPEC = MACRO / "erc-supply-spec.json"
CHECK = MACRO / "erc_periphery_boxes.py"


@unittest.skipIf(kdb is None, "klayout is required to read the macro GDS")
class TestMacroErcBoxes(unittest.TestCase):
    def test_committed_boxes_match(self):
        subprocess.run([sys.executable, CHECK, GDS, SPEC], check=True)

    def test_nwell_covering_row_taps_rejected(self):
        layout = kdb.Layout()
        layout.read(str(GDS))
        nwell = layout.top_cell().shapes(layout.layer(21, 0))
        # Cover all 64 P+ taps in row 0 of the right half and join the drawn well.
        nwell.insert(kdb.Box(388500, 190, 671920, 590))
        nwell.insert(kdb.Box(388500, 580, 388600, 3200))
        with tempfile.TemporaryDirectory() as tmp:
            gds = Path(tmp) / GDS.name
            spec = Path(tmp) / SPEC.name
            layout.write(str(gds))
            shutil.copyfile(SPEC, spec)
            for flags in ([], ["--write"]):
                with self.subTest(flags=flags):
                    result = subprocess.run(
                        [sys.executable, CHECK, gds, spec, *flags], capture_output=True, text=True
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("substrate_rows", result.stderr)
                    self.assertIn("N-well", result.stderr)
                    self.assertEqual(spec.read_bytes(), SPEC.read_bytes())


if __name__ == "__main__":
    unittest.main()
