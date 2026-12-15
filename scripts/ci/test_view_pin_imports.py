#!/usr/bin/env python3
"""Tests that the view tools take the macro pin checker through a regular
import (issue #737), and that the standalone pin checkers need no Git
checkout (issue #788).

``design/check_macro_pins.py`` owns the ordered #198 pin list and the
behavioural model's port directions. Four view tools read them: the LEF
checker and the socket generator, the Liberty checker and the Liberty
generator. Each used to load that file by path under a private alias, which
for the two Liberty tools was the only reason to import ``layout.common.py``
-- a module that asserts its tree is a Git checkout. So
``python3 views/check_liberty.py --fresh`` on an export of the tracked source
(no ``.git``) died at that assertion before reading a single Liberty file.

Issue #788 finished that for the two standalone checkers: ``views/check_lef.py``
still took ``ROOT`` from ``layout.common``, and ``layout/macro/check_pins.py``
took ``ROOT`` and the loader, so an export of the tracked source failed both
at the assertion before either read its inputs. Each now derives ``ROOT`` from
its own location, and the GDS checker imports ``expected`` directly.

These tests pin the regular import, with no PDK and no klt:

* each Liberty tool imports, and answers its pin question, with ``layout``
  unimportable: a fresh interpreter holding ``sys.modules["layout"] = None``
  stands in for the missing ``.git``, since both make ``import
  layout.common`` fail. ``check_liberty.expected_pins()`` still returns the
  pin list with the model's directions and ``gen_liberty.pin_widths()`` the
  bus widths. The interpreter runs from an empty directory, so the repository
  root is on ``sys.path`` only because the tool put it there;
* ``gen_socket.build_macro_descriptor`` reads the pin list from the imported
  module, and what it builds from the committed GDS and model is the
  committed ``views/sram_256x32.socket.json`` (needs klayout, skipped without
  it). ``views/check_lef.py``'s own import is exercised by ``npm run
  test:lef``;
* no file under ``views/`` loads ``design/check_macro_pins.py`` by path
  again, and neither standalone checker imports ``layout.common``: the
  generators keep it for its own sake, the checkers need nothing from it;
* both standalone checkers pass when run by path from an export of the
  tracked source -- no ``.git``, from a directory outside it, so the LEF
  checker's default paths resolve against its own root -- with the PASS lines
  a checkout gives, and a removed ``CLK`` still fails each with ``missing
  pins`` (needs klayout, skipped without it).

Run: python3 scripts/ci/test_view_pin_imports.py   (or via `npm run test`)
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "views"))

import gen_socket  # noqa: E402  (repo root and views/ put on sys.path above)
from design import check_macro_pins  # noqa: E402

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None

if HAS_KLAYOUT:  # the standalone checkers import klayout.db at module level
    import klayout.db as kdb  # noqa: E402

# The two standalone checkers, the pin checker they import, the layout helper
# an export still carries, and the inputs the CLIs read by default.
EXPORT_FILES = (
    "design/check_macro_pins.py",
    "layout/common.py",
    "layout/macro/check_pins.py",
    "layout/macro/sram_256x32.gds",
    "views/check_lef.py",
    "views/sram_256x32.lef",
    "views/sram_256x32.v",
)


def answer_without_layout(module: str, question: str):
    """``question`` evaluated in a fresh interpreter that imported
    ``views/<module>.py`` with ``layout`` unimportable, run from an empty
    directory with only ``views/`` on ``sys.path``. Its exit status and
    ``repr`` are returned as they are, so a failure shows the interpreter's
    own traceback."""
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(ROOT / 'views')!r})\n"
        "sys.modules['layout'] = None\n"
        f"import {module} as tool\n"
        f"print(repr({question}))\n"
    )
    with tempfile.TemporaryDirectory() as nowhere:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=nowhere,
            capture_output=True,
            text=True,
            check=False,
        )
    return proc.returncode, proc.stdout, proc.stderr


class LibertyToolsNeedNoLayout(unittest.TestCase):
    def test_checker_pin_list_and_directions(self):
        rc, out, err = answer_without_layout("check_liberty", "tool.expected_pins()")
        self.assertEqual(rc, 0, err)
        names, directions = ast.literal_eval(out)
        self.assertEqual(names, check_macro_pins.expected())
        self.assertEqual(
            directions,
            {
                pin: direction.lower()
                for pin, direction in check_macro_pins.verilog_port_directions(
                    str(ROOT / "views" / "sram_256x32.v")
                ).items()
            },
        )

    def test_generator_bus_widths(self):
        rc, out, err = answer_without_layout("gen_liberty", "tool.pin_widths()")
        self.assertEqual(rc, 0, err)
        self.assertEqual(ast.literal_eval(out), {"A": 8, "D": 32, "WEN": 32, "Q": 32})


class SocketMacroDescriptor(unittest.TestCase):
    @unittest.skipUnless(
        HAS_KLAYOUT,
        "klayout not installed (build_macro_descriptor reads the GDS with it)",
    )
    def test_the_committed_descriptor_is_what_it_builds(self):
        built = gen_socket.build_macro_descriptor(
            str(ROOT / gen_socket.MACRO_GDS), str(ROOT / gen_socket.MACRO_MODEL)
        )
        committed = json.loads(
            (ROOT / "views" / "sram_256x32.socket.json").read_text(encoding="utf-8")
        )
        self.assertEqual(built, committed)


class NoPathLoadOfThePinChecker(unittest.TestCase):
    def test_no_view_tool_loads_the_pin_checker_by_path(self):
        by_path = re.compile(r"load_module\([^)]*design/check_macro_pins\.py")
        offenders = sorted(
            path.relative_to(ROOT).as_posix()
            for path in (ROOT / "views").glob("*.py")
            if by_path.search(path.read_text(encoding="utf-8"))
        )
        self.assertEqual(
            offenders, [], "a views/ tool imports design.check_macro_pins instead"
        )

    def test_the_standalone_pin_checkers_import_no_layout_common(self):
        by_name = re.compile(
            r"^\s*(?:from\s+layout\.common\b|import\s+layout\.common\b)", re.MULTILINE
        )
        offenders = sorted(
            rel
            for rel in ("layout/macro/check_pins.py", "views/check_lef.py")
            if by_name.search((ROOT / rel).read_text(encoding="utf-8"))
        )
        self.assertEqual(
            offenders, [],
            "a standalone pin checker derives ROOT from its own location; layout.common's "
            ".git assertion fails a source export",
        )


@unittest.skipUnless(
    HAS_KLAYOUT, "klayout not installed (both checkers import klayout.db)"
)
class StandaloneCheckersNeedNoGit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        tmp = Path(cls._tmp.name)
        cls.export = tmp / "export"
        for rel in EXPORT_FILES:
            (cls.export / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, cls.export / rel)
        cls.outside = tmp / "outside"
        cls.outside.mkdir()
        cls.scratch = tmp

    def run_checker(self, script: str, *args: str):
        proc = subprocess.run(
            [sys.executable, str(self.export / script), *args],
            cwd=self.outside,
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr

    def test_gds_checker_passes_on_the_exported_macro(self):
        rc, out, err = self.run_checker("layout/macro/check_pins.py")
        self.assertEqual(rc, 0, err)
        self.assertEqual(
            out,
            "PASS: 107 signal pins on Metal2 along the bottom edge + VDD/VSS Metal3 straps "
            "on the top edge; no missing, extra or duplicate label\n",
        )

    def test_lef_checker_passes_on_its_default_paths(self):
        rc, out, err = self.run_checker("views/check_lef.py")
        self.assertEqual(rc, 0, err)
        self.assertTrue(out.startswith("PASS: MACRO sram_256x32, SIZE "), out)
        self.assertIn("109 pins, exactly the #198 list", out)

    def test_gds_checker_reports_a_missing_label_by_its_export_relative_path(self):
        gone = self.scratch / "no-clk.gds"
        ly = kdb.Layout()
        ly.read(str(self.export / "layout/macro/sram_256x32.gds"))
        labels = ly.cell("sram_256x32").shapes(ly.find_layer(36, 10))
        clk = [s for s in labels.each() if s.is_text() and s.text.string == "CLK"]
        self.assertEqual(len(clk), 1)
        for shape in clk:
            labels.erase(shape)
        ly.write(str(gone))
        rc, out, err = self.run_checker("layout/macro/check_pins.py", str(gone))
        self.assertEqual(rc, 1, err)
        self.assertEqual(
            out.splitlines()[:2],
            [
                f"FAIL: 1 pin problem(s) in {os.path.relpath(gone, self.export)}",
                "  missing pins: ['CLK']",
            ],
        )

    def test_lef_checker_reports_a_missing_pin_by_its_export_relative_path(self):
        lines = (self.export / "views/sram_256x32.lef").read_text(
            encoding="utf-8"
        ).splitlines(keepends=True)
        start = [i for i, line in enumerate(lines) if line.strip() == "PIN CLK"]
        end = [i for i, line in enumerate(lines) if line.strip() == "END CLK"]
        self.assertEqual((len(start), len(end)), (1, 1))
        gone = self.scratch / "no-clk.lef"
        gone.write_text("".join(lines[: start[0]] + lines[end[0] + 1 :]), encoding="utf-8")
        rc, out, err = self.run_checker("views/check_lef.py", "--lef", str(gone))
        self.assertEqual(rc, 1, err)
        reported = os.path.relpath(gone, self.export)
        self.assertRegex(out, rf"(?m)^FAIL: \d+ problem\(s\) in {re.escape(reported)}$")
        self.assertIn("  missing pins: ['CLK']", out.splitlines())


if __name__ == "__main__":
    unittest.main(verbosity=2)
