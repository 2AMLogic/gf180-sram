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
  again, and neither standalone checker imports ``layout.common``, nor does
  the ``views/antenna.py`` the LEF checker measures with: the generators keep
  it for its own sake, the checkers need nothing from it;
* both standalone checkers run by path from an export of the tracked source
  -- no ``.git``, from a directory outside it. The GDS checker passes there
  with the PASS line a checkout gives. The LEF checker is run on its default
  paths with ``CLK`` removed from the export's own LEF, so it fails only if
  those paths resolve against its own root: the checkout's LEF still has the
  pin. With ``CLK`` removed, each reports the missing pin and the correct
  path, including when invoked through a symlink to the export with a
  relative input path (needs klayout, skipped without it). A missing pin
  fails before the antenna measurement, so the export never runs it (issue
  #2428): the LEF checker's full pass is ``npm run test:lef`` on the
  checkout, and the import check above is what keeps ``layout.common`` out
  of the measurement.

The LEF reader has the same shape (issue #875). ``views/lef_syntax.py`` is
the one reader of the delivered LEF -- ``views/check_lef.py`` and
``views/route/check_route.py`` each read the abstract through it, where
two line grammars used to disagree on one file, and ``views/gen_liberty.py``
reads the ``MACRO``'s ``SIZE`` through it for the cell area (issue #901).
These tests hold it to the standard library alone, to one definition of the
grammar under ``views/``, and carry it in the export the LEF checker is run
from above.

Run: python3 scripts/ci/test_view_pin_imports.py   (or via `npm run test`)
"""

from __future__ import annotations

import ast
import importlib.util
import json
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

# The two standalone checkers, the pin checker they import, the LEF reader
# and the antenna measurement the LEF checker imports, the layout helper an
# export still carries, and the inputs the CLIs read by default.
EXPORT_FILES = (
    "design/check_macro_pins.py",
    "layout/common.py",
    "layout/macro/check_pins.py",
    "layout/macro/sram_256x32.gds",
    "views/lef_syntax.py",
    "views/antenna.py",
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


@unittest.skipUnless(
    HAS_KLAYOUT, "klayout not installed (build_macro_descriptor reads the GDS with it)"
)
class SocketMacroDescriptor(unittest.TestCase):
    def test_the_committed_descriptor_is_what_it_builds(self):
        built = gen_socket.build_macro_descriptor(
            str(ROOT / gen_socket.MACRO_GDS), str(ROOT / gen_socket.MACRO_MODEL)
        )
        committed = json.loads(
            (ROOT / "views" / "sram_256x32.socket.json").read_text(encoding="utf-8")
        )
        self.assertEqual(built, committed)

    def test_label_counts_and_error_order(self):
        top_name = gen_socket.MACRO_TOP
        cases = (
            ("GWEN", ["CLK", "CLK"], f"0 label(s) named GWEN in {top_name}, expected one"),
            (None, ["CLK", "CLK"], f"3 label(s) named CLK in {top_name}, expected one"),
            (None, [], f"label(s) in {top_name} that are not macro pins: ['EXTRA_A', 'EXTRA_Z']"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            gds = str(Path(tmp) / "labels.gds")
            for missing, duplicates, message in cases:
                with self.subTest(message=message):
                    layout = kdb.Layout()
                    top = layout.create_cell(top_name)
                    labels = top.shapes(layout.layer(36, 10))
                    for name in check_macro_pins.expected():
                        if name != missing:
                            labels.insert(kdb.Text(name, 0, 0))
                    other_layer = top.shapes(layout.layer(42, 10))
                    for x, name in enumerate(["EXTRA_Z", "EXTRA_A", "EXTRA_Z"] + duplicates):
                        other_layer.insert(kdb.Text(name, x, 1))
                    layout.write(gds)
                    with self.assertRaises(SystemExit) as error:
                        gen_socket.build_macro_descriptor(gds, str(ROOT / gen_socket.MACRO_MODEL))
                    self.assertEqual(str(error.exception), f"{gds}: {message}")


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
        # views/antenna.py is the LEF checker's: the export run below fails on
        # a missing pin before measure(), so an import inside it shows only here.
        offenders = sorted(
            rel
            for rel in ("layout/macro/check_pins.py", "views/antenna.py", "views/check_lef.py")
            if by_name.search((ROOT / rel).read_text(encoding="utf-8"))
        )
        self.assertEqual(
            offenders, [],
            "a standalone pin checker derives ROOT from its own location, and the antenna "
            "measurement needs none; layout.common's .git assertion fails a source export",
        )


class SharedLefReader(unittest.TestCase):
    """``views/lef_syntax.py``: one grammar, read by both LEF checks and the
    Liberty generator (issues #875, #901)."""

    def test_the_grammar_is_defined_once_under_views(self):
        defines = re.compile(r"^def (?:_statements|parse_lef)\(", re.MULTILINE)
        definers = sorted(
            path.relative_to(ROOT).as_posix()
            for path in (ROOT / "views").rglob("*.py")
            if defines.search(path.read_text(encoding="utf-8"))
        )
        self.assertEqual(definers, ["views/lef_syntax.py"], "a second LEF grammar under views/")

    def test_each_lef_reader_imports_the_reader_by_name(self):
        by_name = re.compile(r"^from lef_syntax import ", re.MULTILINE)
        by_path = re.compile(r"load_module\([^)]*lef_syntax\.py")
        for rel in (
            "views/check_lef.py",
            "views/route/check_route.py",
            "views/gen_liberty.py",
        ):
            with self.subTest(tool=rel):
                source = (ROOT / rel).read_text(encoding="utf-8")
                self.assertRegex(source, by_name)
                self.assertIsNone(by_path.search(source))

    def test_the_reader_imports_the_standard_library_only(self):
        tree = ast.parse((ROOT / "views" / "lef_syntax.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertEqual(sorted(imported - set(sys.stdlib_module_names)), [])
        self.assertTrue(imported)

    def test_the_route_check_still_needs_no_klayout(self):
        by_name = re.compile(r"^\s*(?:from|import)\s+klayout\b", re.MULTILINE)
        for rel in ("views/route/check_route.py", "views/lef_syntax.py"):
            with self.subTest(tool=rel):
                self.assertIsNone(by_name.search((ROOT / rel).read_text(encoding="utf-8")))


@unittest.skipUnless(
    HAS_KLAYOUT, "klayout not installed (both checkers import klayout.db)"
)
class StandaloneCheckersNeedNoGit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        tmp = Path(cls._tmp.name).resolve()
        cls.export = tmp / "real" / "export"
        for rel in EXPORT_FILES:
            (cls.export / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / rel, cls.export / rel)
        cls.export_alias = tmp / "alias"
        cls.export_alias.symlink_to(cls.export, target_is_directory=True)
        cls.outside = tmp / "outside"
        cls.outside.mkdir()

    def run_checker(self, script: str, *args: str, through_symlink: bool = False):
        script_root = self.export_alias if through_symlink else self.export
        cwd = self.export_alias if through_symlink else self.outside
        proc = subprocess.run(
            [sys.executable, str(script_root / script), *args],
            cwd=cwd,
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

    def test_gds_checker_reports_a_missing_label_by_its_export_relative_path(self):
        gone = self.export / "no-clk.gds"
        ly = kdb.Layout()
        ly.read(str(self.export / "layout/macro/sram_256x32.gds"))
        labels = ly.cell("sram_256x32").shapes(ly.find_layer(36, 10))
        clk = [s for s in labels.each() if s.is_text() and s.text.string == "CLK"]
        self.assertEqual(len(clk), 1)
        for shape in clk:
            labels.erase(shape)
        ly.write(str(gone))
        for through_symlink, path in ((False, str(gone)), (True, gone.name)):
            with self.subTest(through_symlink=through_symlink):
                rc, out, err = self.run_checker(
                    "layout/macro/check_pins.py", path, through_symlink=through_symlink
                )
                self.assertEqual(rc, 1, err)
                self.assertEqual(
                    out.splitlines()[:2],
                    [
                        f"FAIL: 1 pin problem(s) in {gone.name}",
                        "  missing pins: ['CLK']",
                    ],
                )

    def test_lef_checker_reports_a_missing_pin_by_its_export_relative_path(self):
        rel = "views/sram_256x32.lef"
        lef = self.export / rel
        text = lef.read_text(encoding="utf-8")
        lines = text.splitlines(keepends=True)
        start = [i for i, line in enumerate(lines) if line.strip() == "PIN CLK"]
        end = [i for i, line in enumerate(lines) if line.strip() == "END CLK"]
        self.assertEqual((len(start), len(end)), (1, 1))
        # Over the export's own LEF, so the default path is the one read: the
        # checkout's copy still has CLK and would pass. Put back for the class.
        self.addCleanup(lef.write_text, text, encoding="utf-8")
        lef.write_text("".join(lines[: start[0]] + lines[end[0] + 1 :]), encoding="utf-8")
        for through_symlink, args in ((False, ()), (True, ("--lef", rel))):
            with self.subTest(through_symlink=through_symlink):
                rc, out, err = self.run_checker(
                    "views/check_lef.py", *args, through_symlink=through_symlink
                )
                self.assertEqual(rc, 1, err)
                self.assertRegex(out, rf"(?m)^FAIL: \d+ problem\(s\) in {re.escape(rel)}$")
                self.assertIn("  missing pins: ['CLK']", out.splitlines())


if __name__ == "__main__":
    unittest.main(verbosity=2)
