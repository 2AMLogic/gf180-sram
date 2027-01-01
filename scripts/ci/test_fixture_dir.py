#!/usr/bin/env python3
"""Tests for the exec-capable directory search (issue #2462).

scripts/ci/fixture_dir.py is the one search every Python tool-stub suite uses.
It must return one new, empty directory, or try every base its error names,
/tmp included when TMPDIR is set. Needs no klt, no network.

Run: python3 scripts/ci/test_fixture_dir.py   (or via `npm run test`)
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixture_dir import exec_capable_dir  # noqa: E402


class Search(unittest.TestCase):
    def test_returns_one_new_directory(self):
        tmp = exec_capable_dir("suite", "fixture-dir-test.", "the real tool")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertTrue(tmp.is_absolute() and tmp.is_dir(), tmp)
        self.assertTrue(tmp.name.startswith("fixture-dir-test."), tmp)
        self.assertEqual(list(tmp.iterdir()), [], "the probe script was left behind")

    def test_tries_every_base_the_error_names(self):
        tried = []

        def refuse(prefix, dir):
            tried.append(dir)
            raise OSError("refused")

        env = {"TMPDIR": "/base/tmpdir", "XDG_RUNTIME_DIR": "/base/runtime", "HOME": "/base/home"}
        with mock.patch.dict(os.environ, env), mock.patch.object(tempfile, "mkdtemp", refuse):
            with self.assertRaises(RuntimeError) as caught:
                exec_capable_dir("suite", "prefix.", "the real tool")
        self.assertEqual(tried, ["/base/tmpdir", "/tmp", "/dev/shm", "/base/runtime",
                                 "/base/home/.cache"])
        self.assertEqual(str(caught.exception),
                         "suite: no exec-capable directory for the tool stubs (tried TMPDIR, "
                         "/tmp, /dev/shm, XDG_RUNTIME_DIR, ~/.cache); the real tool was NOT run")


if __name__ == "__main__":
    unittest.main()
