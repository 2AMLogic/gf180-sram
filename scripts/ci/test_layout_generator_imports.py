#!/usr/bin/env python3
"""Import every layout generator that layout/verify.sh step 1 runs (#1020).

The verify.sh dispatch tests replace the generators with stubs, so without
this check a broken import (a name dropped from a module another one
re-imports it from) reaches ``main`` with CI green. Importing runs each
module's top level only; no GDS is written and no PDK is needed.

Each generator is loaded in its own process, so one module's ``sys.path`` or
``sys.modules`` state cannot satisfy another's imports. Without klayout the
import tests skip locally but FAIL when ``CI`` is set.

Run: python3 scripts/ci/test_layout_generator_imports.py   (or via `npm run test`)
"""
from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

GENERATORS = (
    "layout/bitcell/generate.py",
    "layout/sram_256x32/generate.py",
    "layout/periphery/column/generate.py",
    "layout/periphery/row/generate.py",
    "layout/periphery/control/generate.py",
    "layout/macro/generate.py",
)

LOAD = (
    "import sys; sys.path.insert(0, '.'); "
    "from layout.common import load_module; "
    "load_module('_generator_under_test', sys.argv[1])"
)


class TestGeneratorList(unittest.TestCase):
    def test_covers_every_generator_verify_sh_runs(self):
        with open(os.path.join(ROOT, "layout", "verify.sh"), encoding="utf-8") as fh:
            text = fh.read()
        # Expand the ``NAME_DIR=path`` assignments used in the invocations.
        for name, value in re.findall(r"^(\w+_DIR)=(\S+)$", text, flags=re.M):
            text = text.replace(f"${name}/", f"{value}/")
        run = set(re.findall(r"^\$PY (\S*generate\.py)", text, flags=re.M))
        self.assertEqual(run, set(GENERATORS))


class TestGeneratorImports(unittest.TestCase):
    def setUp(self):
        if importlib.util.find_spec("klayout") is None:
            if os.environ.get("CI"):
                self.fail("klayout is not importable in CI; generators were not checked")
            self.skipTest("klayout not installed")

    def test_each_generator_imports(self):
        for rel in GENERATORS:
            with self.subTest(generator=rel):
                proc = subprocess.run(
                    [sys.executable, "-c", LOAD, rel],
                    cwd=ROOT, capture_output=True, text=True, check=False,
                )
                self.assertEqual(proc.returncode, 0, f"{rel}:\n{proc.stderr}")


if __name__ == "__main__":
    unittest.main()
