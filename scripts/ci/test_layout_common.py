#!/usr/bin/env python3
"""Tests for layout/common.py and its callers (issues #330, #475 and #518).

The shared helpers consolidated by issue #330 are pinned here with no PDK
and no netlists: ``ROOT`` resolves to the repository root, ``load_module``
registers each load under its own ``sys.modules`` name (one file held as two
independent modules -- the property the periphery generators' distinct
``_sram_*_generate`` names rely on), ``nm`` converts um to dbu, and
``save_options`` disables GDSII header timestamps (skipped when klayout is
not installed; importing ``layout.common`` itself must never need klayout,
which this file demonstrates by importing it first).

Issue #475 added the layer-registration consolidation: the array-level
Via2/Metal3 constants and their PDK names live in ``layout.common`` once
(were duplicated in ``layout/periphery/column/generate.py`` and
``layout/sram_256x32/generate.py``), and ``register_layer`` is the single
"create the layer and attach its name" helper the generators hand-copied
five times.

The anti-duplication tests assert the consolidation sticks: no local
``def _load(`` and no ``def save_options(`` definitions remain anywhere
under ``layout/``, ``views/`` or ``scripts/ci`` -- every generator must take
them from ``layout.common`` instead -- and (issue #475) no direct ``.set_info(``
layer-registration call remains either. Issue #518 added: no plain
``import generate`` remains under those trees -- a generator reaches a sibling
through ``load_module`` under a distinct ``sys.modules`` name, never the bare
``generate`` a sibling could also claim. Issue #595 walked ``scripts/ci`` as
well (a ``_load`` copy there was invisible while only ``layout/`` and
``views/`` were scanned) and added the last one: no direct
``spec_from_file_location`` call remains -- a repo file loaded by path goes
through ``load_module``, wrapped in a local ``_load`` or not. This file is
exempt from its own scan: its docstrings and failure messages name the
patterns.

Run: python3 scripts/ci/test_layout_common.py   (or via `npm run test`)
"""
from __future__ import annotations

import importlib.util
import os
import re
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

import layout.common as common  # noqa: E402  (repo root put on sys.path above)

HAS_KLAYOUT = importlib.util.find_spec("klayout") is not None

# A small, dependency-free repo file to load under scratch names.
_CHECK_PINS_REL = "design/check_macro_pins.py"


def _python_files():
    for base in ("layout", "views", "scripts/ci"):
        for dirpath, _dirnames, filenames in os.walk(os.path.join(ROOT, base)):
            for fn in sorted(filenames):
                if fn.endswith(".py"):
                    yield os.path.join(dirpath, fn)


class TestRoot(unittest.TestCase):
    def test_root_is_repo_root(self):
        self.assertEqual(os.path.realpath(common.ROOT), os.path.realpath(ROOT))
        self.assertTrue(os.path.exists(os.path.join(common.ROOT, ".git")),
                        "ROOT must be the repository root (.git present)")


class TestLoadModule(unittest.TestCase):
    NAMES = ("_loom_test_load_a", "_loom_test_load_b")

    def tearDown(self):
        for name in self.NAMES:
            sys.modules.pop(name, None)

    def test_registers_each_name_in_sys_modules(self):
        mod = common.load_module(self.NAMES[0], _CHECK_PINS_REL)
        self.assertIs(sys.modules[self.NAMES[0]], mod)
        self.assertTrue(hasattr(mod, "expected"))  # the file actually executed

    def test_one_file_two_names_two_modules(self):
        a = common.load_module(self.NAMES[0], _CHECK_PINS_REL)
        b = common.load_module(self.NAMES[1], _CHECK_PINS_REL)
        self.assertIsNot(a, b)
        self.assertIs(sys.modules[self.NAMES[0]], a)
        self.assertIs(sys.modules[self.NAMES[1]], b)

    def test_reload_under_same_name_replaces_entry(self):
        a = common.load_module(self.NAMES[0], _CHECK_PINS_REL)
        b = common.load_module(self.NAMES[0], _CHECK_PINS_REL)
        self.assertIsNot(a, b)
        self.assertIs(sys.modules[self.NAMES[0]], b)


class TestNm(unittest.TestCase):
    def test_um_to_dbu(self):
        self.assertEqual(common.nm(0.0), 0)
        self.assertEqual(common.nm(0.43), 430)
        self.assertEqual(common.nm(17.84), 17840)
        self.assertIsInstance(common.nm(0.28), int)


class TestSaveOptions(unittest.TestCase):
    @unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (lazy-imported by layout.common)")
    def test_timestamps_disabled(self):
        opts = common.save_options()
        self.assertIsNotNone(opts)
        self.assertFalse(opts.gds2_write_timestamps)


class TestArrayLayerConstants(unittest.TestCase):
    def test_layer_numbers_match_pdk(self):
        self.assertEqual(common.L_VIA2, (38, 0))
        self.assertEqual(common.L_METAL3, (42, 0))
        self.assertEqual(common.L_METAL3_LBL, (42, 10))

    def test_names_cover_exactly_the_array_level_layers(self):
        self.assertEqual(common.ARRAY_LAYER_NAMES, {
            common.L_VIA2: "Via2",
            common.L_METAL3: "Metal3",
            common.L_METAL3_LBL: "Metal3_Label",
        })


class TestRegisterLayer(unittest.TestCase):
    @unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (register_layer lazy-imports it)")
    def test_attaches_pdk_name_and_returns_index(self):
        import klayout.db as kdb

        ly = kdb.Layout()
        li = common.register_layer(ly, common.L_VIA2, common.ARRAY_LAYER_NAMES)
        self.assertEqual(li, ly.find_layer(*common.L_VIA2))
        self.assertEqual(ly.get_info(li).name, "Via2")

    @unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (register_layer lazy-imports it)")
    def test_idempotent_on_an_already_registered_layer(self):
        import klayout.db as kdb

        ly = kdb.Layout()
        first = common.register_layer(ly, common.L_METAL3, common.ARRAY_LAYER_NAMES)
        second = common.register_layer(ly, common.L_METAL3, common.ARRAY_LAYER_NAMES)
        self.assertEqual(first, second)

    @unittest.skipUnless(HAS_KLAYOUT, "klayout not installed (register_layer lazy-imports it)")
    def test_unknown_layer_registered_without_a_name(self):
        import klayout.db as kdb

        ly = kdb.Layout()
        li = common.register_layer(ly, (99, 0), common.ARRAY_LAYER_NAMES)
        self.assertEqual(li, ly.find_layer(99, 0))
        self.assertEqual(ly.get_info(li).name, "")


class TestNoDuplicateHelpers(unittest.TestCase):
    def _files_defining(self, pattern):
        offenders = []
        exempt = {os.path.realpath(p) for p in (os.path.join(ROOT, "layout", "common.py"), __file__)}
        for path in _python_files():
            if os.path.realpath(path) in exempt:
                continue  # the single shared definition site, and this guard's own prose
            with open(path, encoding="utf-8") as handle:
                if re.search(pattern, handle.read(), re.MULTILINE):
                    offenders.append(os.path.relpath(path, ROOT))
        return offenders

    def test_no_local_load_definitions(self):
        offenders = self._files_defining(r"^\s*def _load\(")
        self.assertEqual(offenders, [],
                         "def _load() copies must be replaced by layout.common.load_module")

    def test_no_save_options_definitions(self):
        offenders = self._files_defining(r"^\s*def save_options\(")
        self.assertEqual(offenders, [],
                         "def save_options() copies must be replaced by layout.common.save_options")

    def test_no_direct_set_info_calls(self):
        offenders = self._files_defining(r"\.set_info\(")
        self.assertEqual(offenders, [],
                         ".set_info() layer registration must go through layout.common.register_layer")

    def test_no_plain_generate_imports(self):
        offenders = self._files_defining(r"^\s*(import\s+generate\b|from\s+generate\b)")
        self.assertEqual(offenders, [],
                         "plain `import generate` claims sys.modules['generate']: a sibling is "
                         "loaded with layout.common.load_module under a distinct name")

    def test_no_direct_spec_from_file_location_calls(self):
        offenders = self._files_defining(r"\bspec_from_file_location\s*\(")
        self.assertEqual(offenders, [],
                         "spec_from_file_location() must go through layout.common.load_module")


if __name__ == "__main__":
    unittest.main(verbosity=2)
