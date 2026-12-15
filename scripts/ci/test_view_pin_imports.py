#!/usr/bin/env python3
"""Tests that the view tools take the macro pin checker through a regular
import (issue #737).

``design/check_macro_pins.py`` owns the ordered #198 pin list and the
behavioural model's port directions. Four view tools read them: the LEF
checker and the socket generator, the Liberty checker and the Liberty
generator. Each used to load that file by path under a private alias, which
for the two Liberty tools was the only reason to import ``layout.common.py``
-- a module that asserts its tree is a Git checkout. So
``python3 views/check_liberty.py --fresh`` on an export of the tracked source
(no ``.git``) died at that assertion before reading a single Liberty file.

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
  again. The ``layout/`` checkers keep ``load_module``: they are run by path
  from ``layout/verify.sh`` and import ``layout.common`` for its own sake.

Run: python3 scripts/ci/test_view_pin_imports.py   (or via `npm run test`)
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
