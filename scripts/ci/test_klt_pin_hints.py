#!/usr/bin/env python3
"""Tests for the klayout-tools pin hints (issue #566).

PR #564 made signoff/klt-version the one owner of the klayout-tools
version, and left two kinds of hint unusable where they appear. The
`uvx --from` example in views/check_model.sh's header passed
`klayout-tools=<version>`, which uvx rejects (a requirement needs `==`);
and the missing-tool messages of scripts/ci/check-signoff-freshness.sh,
scripts/ci/check-provenance-hygiene.sh and layout/reports/commit_report.py
said `pip install "klayout-tools==$(cat signoff/klt-version)"`, a path that
only resolves from the repository root -- which none of them requires or
names.

Each test follows the hint the way a reader would: the command as printed
is run by Bash from the directory it appears in. Bash functions for `uvx`
and `pip` record their arguments even when the temporary directory is
mounted noexec. Each command must pass `klayout-tools==<signoff/klt-version>`.
The three recovery messages are produced outside the repository root with
`klt` absent from PATH. The model example is followed from the root as its
header says.
Needs no klt, no uv, no network.

Run: python3 scripts/ci/test_klt_pin_hints.py   (or via `npm run test`)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIN = ROOT / "signoff" / "klt-version"
BASH = shutil.which("bash") or "/bin/bash"
HINT_LINE = re.compile(r"^[ \t]*pip install .*$", re.MULTILINE)
TOOL_STUBS = r"""
record_args() { printf '%s\n' "$@" >"$KLT_HINT_TEST_LOG"; }
pip() { record_args "$@"; }
uvx() { record_args "$@"; }
"""


def pinned_requirement() -> str:
    return "klayout-tools==" + PIN.read_text().strip()


def path_without(tool: str) -> str:
    """The current PATH minus every directory that holds `tool`."""
    return os.pathsep.join(
        entry
        for entry in os.get_exec_path()
        if entry and shutil.which(tool, path=entry) is None
    )


class KltPinHintTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)
        self.outside_root = self.tmp / "elsewhere"
        self.outside_root.mkdir()
        self.log = self.tmp / "stub-args.log"
        self.env_without_klt = {**os.environ, "PATH": path_without("klt")}

    def follow(self, command: str, cwd: Path) -> list[str]:
        """Run the pasted hint and return the intercepted arguments."""
        self.log.unlink(missing_ok=True)
        env = {**os.environ, "KLT_HINT_TEST_LOG": str(self.log)}
        env.pop("BASH_ENV", None)
        proc = subprocess.run(
            [BASH, "-c", TOOL_STUBS + command],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertTrue(self.log.is_file(), f"no tool call intercepted for {command!r}")
        return self.log.read_text().splitlines()

    def assert_hint_installs_the_pin(self, message: str) -> None:
        hint = HINT_LINE.search(message)
        self.assertIsNotNone(hint, message)
        args = self.follow(hint.group(0), self.outside_root)
        self.assertIn(
            pinned_requirement(), args, f"hint {hint.group(0)!r} handed over {args}"
        )

    def test_model_header_example_pins_the_shared_version_from_the_root(self):
        header = (ROOT / "views" / "check_model.sh").read_text()
        example = re.search(r"`(uvx --from [^`]+)`", header)
        self.assertIsNotNone(example, header)
        args = self.follow(example.group(1), ROOT)
        self.assertIn(
            pinned_requirement(),
            args,
            f"example {example.group(1)!r} handed over {args}",
        )

    def test_ci_wrappers_missing_klt_hint_installs_the_pin_from_any_directory(self):
        for name in ("check-signoff-freshness.sh", "check-provenance-hygiene.sh"):
            with self.subTest(wrapper=name):
                proc = subprocess.run(
                    [BASH, str(ROOT / "scripts" / "ci" / name)],
                    cwd=self.outside_root,
                    env=self.env_without_klt,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("is required on PATH", proc.stderr)
                self.assert_hint_installs_the_pin(proc.stderr)

    def test_commit_report_missing_klt_hint_installs_the_pin_from_any_directory(self):
        raw = self.tmp / "raw.json"
        raw.write_text('{"status": "clean"}\n')
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                str(ROOT / "layout" / "reports" / "commit_report.py"),
                "commit",
                str(raw),
                str(self.tmp / "out.json"),
                "--root",
                str(self.tmp / "checkout"),
                "--work",
                str(self.tmp / "scratch"),
            ],
            cwd=self.outside_root,
            env=self.env_without_klt,
            capture_output=True,
            text=True,
            check=False,
        )
        out = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("is required on PATH", out)
        self.assert_hint_installs_the_pin(out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
