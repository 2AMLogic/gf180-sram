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
is run by a shell from the directory it appears in, with `uvx`/`pip`
replaced by a stub that records its arguments, and the requirement it was
handed must be `klayout-tools==<signoff/klt-version>`. The three recovery
messages are produced with no `klt` on PATH, from outside the repository
root; the model example is followed from the root, as its header says.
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
STUB = '#!/bin/sh\nprintf \'%s\\n\' "$@" >"$KLT_HINT_TEST_LOG"\n'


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
        self.bin = self.tmp / "bin"
        self.bin.mkdir()

    def env_stubbing(self, *tools: str) -> dict[str, str]:
        """An environment with `tools` stubbed and no `klt` on PATH."""
        for tool in tools:
            stub = self.bin / tool
            stub.write_text(STUB)
            stub.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if k != "PATH"}
        env["PATH"] = os.pathsep.join([str(self.bin), path_without("klt")])
        env["KLT_HINT_TEST_LOG"] = str(self.log)
        return env

    def follow(self, command: str, cwd: Path, env: dict[str, str]) -> list[str]:
        """Run a hint's command line as pasted; return the stub's arguments."""
        proc = subprocess.run(
            [BASH, "-c", command],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        return self.log.read_text().splitlines()

    def assert_hint_installs_the_pin(self, message: str, env: dict[str, str]) -> None:
        hint = HINT_LINE.search(message)
        self.assertIsNotNone(hint, message)
        args = self.follow(hint.group(0), self.outside_root, env)
        self.assertIn(
            pinned_requirement(), args, f"hint {hint.group(0)!r} handed over {args}"
        )

    def test_model_header_example_pins_the_shared_version_from_the_root(self):
        header = (ROOT / "views" / "check_model.sh").read_text()
        example = re.search(r"`(uvx --from [^`]+)`", header)
        self.assertIsNotNone(example, header)
        args = self.follow(example.group(1), ROOT, self.env_stubbing("uvx"))
        self.assertIn(
            pinned_requirement(),
            args,
            f"example {example.group(1)!r} handed over {args}",
        )

    def test_ci_wrappers_missing_klt_hint_installs_the_pin_from_any_directory(self):
        for name in ("check-signoff-freshness.sh", "check-provenance-hygiene.sh"):
            with self.subTest(wrapper=name):
                env = self.env_stubbing("pip")
                proc = subprocess.run(
                    [BASH, str(ROOT / "scripts" / "ci" / name)],
                    cwd=self.outside_root,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
                self.assertIn("is required on PATH", proc.stderr)
                self.assert_hint_installs_the_pin(proc.stderr, env)

    def test_commit_report_missing_klt_hint_installs_the_pin_from_any_directory(self):
        raw = self.tmp / "raw.json"
        raw.write_text('{"status": "clean"}\n')
        env = self.env_stubbing("pip")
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
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        out = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, 1, out)
        self.assertIn("is required on PATH", out)
        self.assert_hint_installs_the_pin(out, env)


if __name__ == "__main__":
    unittest.main(verbosity=2)
