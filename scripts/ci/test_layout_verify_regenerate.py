#!/usr/bin/env python3
"""Offline tests for steps 1 and 2 of layout/verify.sh (issue #723).

Step 1 regenerates the ten committed GDS outputs and fails if any differs
from the committed bytes (layout/README.md "Reproducing and re-checking");
step 2 runs ``klt precheck`` over the same ten files. Here the script's own
bytes run in a scratch Git repository with the generators and ``klt``
replaced by test doubles and Git real, so neither klt, klayout nor the PDK
is needed:

* a clean regeneration passes step 1 and issues exactly ten prechecks, in
  the documented order, before the first DRC;
* a regenerated file that differs from its committed bytes fails step 1,
  is named in the diff summary and stops the run before any precheck --
  whether the change is left unstaged, or staged right after its generator
  returned, so that the working tree equals the index and only HEAD still
  holds the committed bytes. Measured against the index, the staged case
  printed PASS and ran every precheck; it is the regression this file pins,
  for each of the ten outputs in turn.

Every case asserts the exit code and reads the verdict and the precheck
calls from the output a reader of ``verify.sh`` sees. The fixture directory
is proven exec-capable before the script starts, because on a noexec mount
a PATH lookup silently skips a stub and reaches the real tool of the same
name (issue #621).

Run: python3 scripts/ci/test_layout_verify_regenerate.py   (or via `npm run test`)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = ("layout/verify.sh", "layout/lvs_request.sh")

GENERATOR_OUTPUTS = {
    "layout/bitcell/generate.py": ("layout/bitcell/sram_bitcell_6t.gds",),
    "layout/sram_256x32/generate.py": ("layout/sram_256x32/sram_256x32_array.gds",),
    "layout/periphery/column/generate.py": (
        "layout/periphery/column/precharge_slice.gds",
        "layout/periphery/column/io_slice.gds",
        "layout/periphery/column/column_band.gds",
    ),
    "layout/periphery/row/generate.py": ("layout/periphery/row/row_path.gds",),
    "layout/periphery/control/generate.py": (
        "layout/periphery/control/sram_ctrl.gds",
        "layout/periphery/control/col_decode.gds",
    ),
    "layout/macro/generate.py": ("layout/macro/sram_256x32.gds",),
}
PRECHECKS = (
    "layout/bitcell/sram_bitcell_6t.gds",
    "layout/sram_256x32/sram_256x32_array.gds",
    "layout/sram_64x128/sram_64x128_array.gds",
    "layout/periphery/column/precharge_slice.gds",
    "layout/periphery/column/io_slice.gds",
    "layout/periphery/column/column_band.gds",
    "layout/periphery/row/row_path.gds",
    "layout/periphery/control/sram_ctrl.gds",
    "layout/periphery/control/col_decode.gds",
    "layout/macro/sram_256x32.gds",
)

STEP1 = "\n=== 1. regenerate (determinism: the committed GDS must not change) ===\n"
STEP2 = "\n=== 2. layout hygiene (klt precheck, 5 nm grid) ===\n"
PASS = "PASS: re-running the generators reproduced the committed GDS byte-for-byte\n"
FAIL = "FAIL: regenerated GDS differs from the committed GDS\n"

STUB = '''#!{python}
import os
import subprocess
import sys

argv = sys.argv[1:]
if os.path.basename(sys.argv[0]) == "klt":
    with open(os.environ["LV_LOG"], "a") as log:
        log.write(" ".join(argv) + "\\n")
    sys.exit(0)

args = argv[argv.index("python3") + 1:]
outputs = {outputs}.get(args[0], ())
if "-o" in args:
    outputs = (args[args.index("-o") + 1],)
drift = os.environ.get("LV_DRIFT", "")
for rel in outputs:
    data = b"GDS:" + rel.encode() + b"\\n"
    if rel == drift:
        data += b"DRIFT"
    with open(rel, "wb") as out:
        out.write(data)
    if rel == drift and os.environ.get("LV_STAGE") == "1":
        subprocess.run(["git", "add", "--", rel], check=True)
'''


def git_local_env_vars() -> frozenset:
    """Names of the repository-local variables Git itself lists (GIT_INDEX_FILE,
    GIT_DIR, GIT_WORK_TREE, ...). A caller such as a pre-commit hook exports
    them, and they would redirect the fixture's Git at the caller's repository."""
    out = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True,
                         text=True, check=True).stdout
    return frozenset(out.split())


def committed(rel: str) -> bytes:
    return b"GDS:" + rel.encode() + b"\n"


def precheck(rel: str) -> str:
    return f"precheck --deck gf180mcu --grid-um 0.005 {rel}"


def exec_capable_dir() -> Path:
    """A new temporary directory where an executable file really runs: the
    default temp dir may be mounted noexec."""
    bases = filter(None, (os.environ.get("TMPDIR"), "/tmp", "/dev/shm",
                          os.environ.get("XDG_RUNTIME_DIR"),
                          str(Path.home() / ".cache")))
    for base in dict.fromkeys(bases):
        try:
            tmp = Path(tempfile.mkdtemp(prefix="layout-verify.", dir=os.path.abspath(base)))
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
        "test_layout_verify_regenerate: no exec-capable directory for the tool stubs "
        "(tried TMPDIR, /tmp, /dev/shm, XDG_RUNTIME_DIR, ~/.cache); verify.sh was NOT run")


class Fixture:
    """A scratch Git repository holding verify.sh, its sourced helper, the
    tool stubs and the ten GDS outputs at their committed bytes."""

    def __init__(self):
        tmp = exec_capable_dir()
        self.tmp = tmp
        self.tree = tmp / "tree"
        for rel in SCRIPTS:
            (self.tree / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / rel, self.tree / rel)
        for rel in PRECHECKS:
            (self.tree / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.tree / rel).write_bytes(committed(rel))
        self.bin = tmp / "bin"
        self.bin.mkdir()
        stub = STUB.replace("{python}", sys.executable).replace("{outputs}", repr(GENERATOR_OUTPUTS))
        for name in ("klt", "uv"):
            (self.bin / name).write_text(stub)
            (self.bin / name).chmod(0o755)
        self.log = tmp / "calls.log"
        self.log.write_text("")
        subprocess.run([str(self.bin / "klt"), "probe"], env=self.env(), capture_output=True,
                       check=False)
        if self.calls() != ["probe"]:
            raise RuntimeError(
                "the klt stub did not execute from the fixture directory; "
                "a PATH lookup would reach the real tool")
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "committed GDS")

    def cleanup(self):
        shutil.rmtree(self.tmp, True)

    def env(self, **scenario):
        drop = {"BASH_ENV", "ENV"} | git_local_env_vars()
        env = {k: v for k, v in os.environ.items() if k not in drop}
        env["PATH"] = f"{self.bin}{os.pathsep}{env['PATH']}"
        env["GIT_CONFIG_GLOBAL"] = os.devnull
        env["GIT_CONFIG_SYSTEM"] = os.devnull
        env["LV_LOG"] = str(self.log)
        env.update({f"LV_{key}": value for key, value in scenario.items()})
        return env

    def git(self, *args, check=True):
        env = self.env()
        env.update(
            GIT_AUTHOR_NAME="fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
            GIT_COMMITTER_NAME="fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid",
        )
        return subprocess.run(["git", "-C", str(self.tree), *args], env=env,
                              capture_output=True, text=True, check=check)

    def calls(self):
        return self.log.read_text().splitlines()

    def verify(self, **scenario):
        self.log.write_text("")
        return subprocess.run(["bash", "layout/verify.sh", "--quick"], cwd=self.tree,
                              env=self.env(**scenario), capture_output=True, text=True,
                              check=False)


class Regenerate(unittest.TestCase):
    def fixture(self):
        fx = Fixture()
        self.addCleanup(fx.cleanup)
        return fx

    def test_clean_regeneration_passes_and_prechecks_in_order(self):
        fx = self.fixture()
        proc = fx.verify()
        self.assertEqual(proc.stderr, "")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertTrue(proc.stdout.startswith(STEP1 + PASS + STEP2), proc.stdout)
        self.assertEqual(fx.calls()[:11],
                         [precheck(rel) for rel in PRECHECKS]
                         + [f"drc --deck gf180mcu {PRECHECKS[0]}"])
        self.assertEqual(sum(call.startswith("precheck ") for call in fx.calls()), 10)

    def assert_fails_before_precheck(self, fx, proc, rel):
        self.assertEqual(proc.stderr, "")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertTrue(proc.stdout.startswith(STEP1 + FAIL), proc.stdout)
        self.assertIn(rel, proc.stdout[len(STEP1 + FAIL):])
        self.assertNotIn(STEP2, proc.stdout)
        self.assertEqual(fx.calls(), [])

    def test_unstaged_change_fails_before_precheck(self):
        for rel in PRECHECKS:
            with self.subTest(gds=rel):
                fx = self.fixture()
                self.assert_fails_before_precheck(fx, fx.verify(DRIFT=rel), rel)

    def test_staged_change_fails_before_precheck(self):
        for rel in PRECHECKS:
            with self.subTest(gds=rel):
                fx = self.fixture()
                self.assert_fails_before_precheck(fx, fx.verify(DRIFT=rel, STAGE="1"), rel)
                self.assertEqual(fx.git("diff", "--quiet").returncode, 0,
                                 "the drifted bytes were not staged: working tree != index")
                self.assertEqual(fx.git("diff", "--quiet", "HEAD", check=False).returncode, 1,
                                 "the drifted bytes do not differ from HEAD")


class CallerRepository(unittest.TestCase):
    """The fixture must not touch the repository of whoever runs the test."""

    def test_alternate_index_in_caller_environment_is_left_intact(self):
        caller = exec_capable_dir()
        self.addCleanup(shutil.rmtree, caller, True)
        base = {k: v for k, v in os.environ.items() if k not in git_local_env_vars()}
        base.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)

        def git(*args, **extra):
            return subprocess.run(["git", "-C", str(caller), *args], env={**base, **extra},
                                  capture_output=True, text=True, check=True).stdout

        git("init", "-q")
        (caller / "design-note.txt").write_text("staged note\n")
        git("add", "design-note.txt")
        index = str(caller / ".git" / "index")  # absolute, as a pre-commit hook exports it
        before = git("ls-files", "--stage")
        self.assertIn("design-note.txt", before)

        saved = os.environ.get("GIT_INDEX_FILE")
        os.environ["GIT_INDEX_FILE"] = index
        try:
            fx = Fixture()
            self.addCleanup(fx.cleanup)
            proc = fx.verify()
        finally:
            if saved is None:
                del os.environ["GIT_INDEX_FILE"]
            else:
                os.environ["GIT_INDEX_FILE"] = saved
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(git("ls-files", "--stage"), before,
                         "the fixture rewrote the caller's index")


if __name__ == "__main__":
    unittest.main(verbosity=2)
