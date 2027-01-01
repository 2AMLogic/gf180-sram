#!/usr/bin/env python3
"""Tests for the exec-capable directory search and its command line (issue #2462).

scripts/ci/fixture_dir.py is the one search every tool-stub suite uses. The
shell dispatch suite, scripts/ci/tests/test-verify-dispatch.sh, reads its
command line and builds its stubs in the directory it prints, so that
contract is pinned here: one new directory on
stdout with exit 0, or the error on stderr with nothing on stdout and exit 1.
The search must also try every base its error names, /tmp included when
TMPDIR is set. Needs no klt, no network.

Run: python3 scripts/ci/test_fixture_dir.py   (or via `npm run test`)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixture_dir import exec_capable_dir  # noqa: E402

HELPER = Path(__file__).resolve().parent / "fixture_dir.py"
NO_DIRECTORY = ("{suite}: no exec-capable directory for the tool stubs "
                "(tried TMPDIR, /tmp, /dev/shm, XDG_RUNTIME_DIR, ~/.cache); {guarded} was NOT run")


def run_cli(*args):
    return subprocess.run([sys.executable, str(HELPER), *args], capture_output=True, text=True,
                          timeout=60)


class CommandLine(unittest.TestCase):
    def test_prints_one_new_directory(self):
        proc = run_cli("suite", "fixture-dir-test.", "the real tool")
        self.assertEqual((proc.returncode, proc.stderr), (0, ""))
        tmp = Path(proc.stdout.removesuffix("\n"))
        self.assertTrue(tmp.is_absolute() and tmp.is_dir(), proc.stdout)
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertTrue(tmp.name.startswith("fixture-dir-test."), proc.stdout)
        self.assertEqual(list(tmp.iterdir()), [], "the probe script was left behind")

    def test_no_usable_directory_exits_1_with_nothing_on_stdout(self):
        # A prefix inside a missing subdirectory makes mkdtemp fail in every base.
        proc = run_cli("suite", f"{uuid.uuid4().hex}/x.", "the real tool")
        self.assertEqual((proc.returncode, proc.stdout), (1, ""))
        self.assertEqual(proc.stderr,
                         NO_DIRECTORY.format(suite="suite", guarded="the real tool") + "\n")

    def test_wrong_argument_count_exits_2(self):
        for args in ((), ("suite", "prefix."), ("suite", "prefix.", "guarded", "extra")):
            with self.subTest(args=args):
                proc = run_cli(*args)
                self.assertEqual((proc.returncode, proc.stdout), (2, ""))
                self.assertIn("usage:", proc.stderr)


class SearchOrder(unittest.TestCase):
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
                         NO_DIRECTORY.format(suite="suite", guarded="the real tool"))


if __name__ == "__main__":
    unittest.main()
