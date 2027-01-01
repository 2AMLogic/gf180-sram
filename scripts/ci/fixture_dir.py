#!/usr/bin/env python3
"""The exec-capable fixture directory shared by every tool-stub suite.

A suite that replaces a tool its script calls (``klt``, ``uv``, ``python3``)
with a stub put first on PATH must keep that stub somewhere the kernel will
execute it from: the default tmp dir may be a noexec mount, and a PATH
lookup silently skips a non-executable stub and falls through to the REAL
tool of the same name (issue #621). So each candidate directory is probed
by executing a script in it before the suite runs anything, and the suite
aborts when no candidate passes.

``exec_capable_dir(suite, prefix, guarded)`` returns a new temporary
directory that passed the probe; the caller removes it. ``prefix`` is its
mkdtemp prefix, and the RuntimeError raised when no candidate is executable
names ``suite`` and ``guarded``, the script that was NOT run.

The shell dispatch-contract suite (scripts/ci/tests/test-verify-dispatch.sh)
uses the same search through the command line (issue #2462); its sibling
test-generate-dispatch.sh stubs its tools with exported shell functions
instead (issue #2637) and needs no directory to execute anything from:

    python3 scripts/ci/fixture_dir.py <suite> <prefix> <guarded>

prints the directory on stdout and exits 0, or prints that error on stderr,
nothing on stdout, and exits 1. A wrong argument count exits 2.

This file is a helper, not a suite, so its name must stay outside the
``test_*.py`` glob of scripts/ci/run_python_tests.py.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def exec_capable_dir(suite: str, prefix: str, guarded: str) -> Path:
    """A new temporary directory where an executable file really runs: the
    default temp dir may be mounted noexec."""
    bases = filter(None, (os.environ.get("TMPDIR"), "/tmp", "/dev/shm",
                          os.environ.get("XDG_RUNTIME_DIR"),
                          str(Path.home() / ".cache")))
    for base in dict.fromkeys(bases):
        try:
            tmp = Path(tempfile.mkdtemp(prefix=prefix, dir=os.path.abspath(base)))
        except OSError:
            continue

        try:
            probe = tmp / "probe.sh"
            probe.write_text("#!/bin/sh\nexit 0\n")
            probe.chmod(0o755)
            subprocess.run([str(probe)], capture_output=True, check=True)
            probe.unlink()
        except (OSError, subprocess.CalledProcessError):
            shutil.rmtree(tmp, ignore_errors=True)
            continue
        return tmp
    raise RuntimeError(
        f"{suite}: no exec-capable directory for the tool stubs "
        f"(tried TMPDIR, /tmp, /dev/shm, XDG_RUNTIME_DIR, ~/.cache); {guarded} was NOT run")


def main(argv: list[str] | None = None) -> int:
    """The shell suites' entry: print a new exec-capable directory."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3:
        print("usage: fixture_dir.py <suite> <prefix> <guarded>", file=sys.stderr)
        return 2
    try:
        print(exec_capable_dir(*args))
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


class StubToolCase(unittest.TestCase):
    """Scratch tree, shell runner and logged Python tool stubs for the runner tests."""

    def set_up_tree(self, suite, prefix, guarded, runner):
        """A scratch tree holding an executable copy of ``runner``, a path
        relative to the repository root, at the same relative path."""
        tmp = exec_capable_dir(suite, prefix, guarded)
        self.addCleanup(shutil.rmtree, tmp, True)
        self.tree = tmp / "tree"
        self.runner = self.tree / runner
        self.runner.parent.mkdir(parents=True)
        shutil.copyfile(REPO / runner, self.runner)
        self.runner.chmod(0o755)

    def install_stubs(self, stub, names, **expected_probe_fields):
        self.bin = self.tree.parent / "bin"
        self.bin.mkdir()
        stub = stub.replace("{python}", sys.executable)
        for name in names:
            path = self.bin / name
            path.write_text(stub)
            path.chmod(0o755)

        self.log = self.tree.parent / "calls.log"
        self.log.write_text("")
        # Checked before any stub runs: a ":" in the directory splits its PATH entry.
        path = self.env()["PATH"]
        for name in names:
            self.assertEqual(shutil.which(name, path=path), str(self.bin / name),
                             f"a PATH lookup of {name} does not reach its stub")
        # Some stubs reject "probe" after logging it. The log proves which tool ran.
        subprocess.run([str(self.bin / "klt"), "probe"], env=self.env(), capture_output=True,
                       check=False)
        expected = {**expected_probe_fields, "tool": "klt", "argv": ["probe"]}
        self.assertEqual(self.calls(), [expected],
                         "the klt stub did not execute from the fixture directory; "
                         "a PATH lookup would reach the real tool")

    def env(self):
        env = {k: v for k, v in os.environ.items() if k not in ("BASH_ENV", "ENV")}
        env["PATH"] = f"{self.bin}{os.pathsep}{env['PATH']}"
        env["TMPDIR"] = str(self.tree.parent)
        env["STUB_CALL_LOG"] = str(self.log)
        return env

    def run_runner(self, *args, env):
        """Run the copied runner from outside its tree, with an empty call log
        so that the log holds only this invocation."""
        self.log.write_text("")
        return subprocess.run([str(self.runner), *args], cwd=self.tree.parent, env=env,
                              capture_output=True, text=True, timeout=60)

    def records(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def calls(self):
        return [rec for rec in self.records() if "tool" in rec]

    def assert_no_scratch_path(self, text, msg):
        """``text`` holds neither the tree's path as created nor its physical
        path; the two differ when TMPDIR is a symlink."""
        for tree in {self.tree, self.tree.resolve()}:
            self.assertNotIn(str(tree), text, msg)

    def under_sim(self):
        return sorted(p.relative_to(self.tree).as_posix()
                      for p in (self.tree / "sim").rglob("*") if p.is_file())


if __name__ == "__main__":
    raise SystemExit(main())
