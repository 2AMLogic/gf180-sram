#!/usr/bin/env python3
"""Offline control-flow tests for sim/pex/write-margin/generate.sh (issue #645).

The runner regenerates the by-hand write-margin PEX evidence: an extraction,
then two deck-mode legs (build, `klt sim`, reduce, grade, mint), then
compare_records.py over the two minted record ids. Here it runs from a
scratch copy of its own bytes with every tool stubbed on PATH: `klt`, and a
`python3` that stands in for deck_adapter.py, mint_corner_records.py and
compare_records.py but runs the runner's inline grade check on the real
interpreter. Nothing here is physical evidence and no stub value may be
quoted as a measurement; what is under test is the control flow:

* a successful pair hands compare_records.py the two distinct ids the
  minter announced, schematic first, with the batch arguments and both
  claims intact;
* a non-zero exit from any step of a leg (build, `klt sim`, reduce, mint),
  an OPEN grading and a mint that announces no id each stop the run at that
  step: before that leg's mint where the failure precedes it, and always
  before the next leg and the comparison.

The copy is what keeps the fixture offline: the committed runner's first
step is the real dut/generate.sh, which needs the PDK and would truncate a
committed report under a stubbed klt. The fixture directory is proven
exec-capable before the runner starts, because on a noexec mount a PATH
lookup silently skips a stub and reaches the real tool of the same name
(issue #621).

Run: python3 scripts/ci/test_write_margin_generate.py   (or via `npm run test`)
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
RUNNER = "sim/pex/write-margin/generate.sh"

SCH, EXT = "pex-write-margin-schematic", "pex-write-margin-extracted"
LEG = {SCH: "sch", EXT: "ext"}
RECORD_IDS = {SCH: "20261214-120100-abc0001", EXT: "20261214-120101-abc0002"}
CLAIM = ("spec/sram.md Characterization -- write margin (write trip voltage), "
         "post-layout PEX by-hand workflow (issue #95), {} leg")
COMPARE = "sim/pex/write-margin/compare_records.py"

LEG_STEPS = ["build", "sim", "reduce", "grade", "mint"]
SUCCESS = ["extract"] + [f"{step}:{leg}" for leg in ("sch", "ext") for step in LEG_STEPS]
SUCCESS.append("compare")

STUB = '''#!{python}
import json
import os
import sys

tool = os.path.basename(sys.argv[0])
argv = sys.argv[1:]
with open(os.environ["WM_LOG"], "a") as log:
    log.write(json.dumps({"tool": tool, "argv": argv}) + "\\n")

fail_step = os.environ.get("WM_FAIL_STEP", "")
fail_family = os.environ.get("WM_FAIL_FAMILY", "")

if tool == "klt":
    if argv[0] == "sim" and fail_step == "sim" and fail_family in argv[1]:
        sys.exit(int(os.environ.get("WM_FAIL_EXIT", "1")))
    sys.exit(0)

if argv[0] == "-":
    os.execv(sys.executable, [sys.executable] + argv)
script = argv[0]
if script.endswith("deck_adapter.py"):
    step, family = argv[1], argv[2]
elif script.endswith("mint_corner_records.py"):
    step, family = "mint", argv[1]
elif script.endswith("compare_records.py"):
    step, family = "compare", ""
else:
    sys.exit(3)

if (step, family) == (fail_step, fail_family):
    sys.stderr.write(f"stub {step} failed\\n")
    sys.exit(int(os.environ.get("WM_FAIL_EXIT", "1")))

if step == "reduce":
    out = argv[argv.index("--json-out") + 1]
    with open(out, "w") as reduced:
        json.dump({"overall": "OPEN" if family == os.environ.get("WM_OPEN_FAMILY")
                   else "recorded"}, reduced)
elif step == "mint":
    record_id = {ids}[family]
    print(f"Wrote 27 corner logs under sim/pex/write-margin/corners/{record_id}")
    print(f"Wrote netlist snapshot: sim/pex/write-margin/netlist-snapshots/{record_id}.spice")
    print(f"Wrote record: sim/pex/write-margin/records/{record_id}.md")
    print("overall: recorded (27 corners, 0 open)")
    marker = os.environ.get("WM_MINT_MARKER", "1")
    if marker != "0":
        print(f"record-id: {'' if marker == 'empty' else record_id}")
'''

DUT_STUB = '''#!/usr/bin/env bash
printf '{"tool": "dut/generate.sh", "argv": []}\\n' >> "$WM_LOG"
'''


def exec_capable_dir() -> Path:
    """A new temporary directory where an executable file really runs: the
    default temp dir may be mounted noexec."""
    bases = filter(None, (os.environ.get("TMPDIR"), "/tmp", "/dev/shm",
                          os.environ.get("XDG_RUNTIME_DIR"),
                          str(Path.home() / ".cache")))
    for base in dict.fromkeys(bases):
        try:
            tmp = Path(tempfile.mkdtemp(prefix="wm-generate.", dir=os.path.abspath(base)))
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
        "test_write_margin_generate: no exec-capable directory for the tool stubs "
        "(tried TMPDIR, /tmp, /dev/shm, XDG_RUNTIME_DIR, ~/.cache); the runner was NOT run")


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = exec_capable_dir()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.tree = tmp / "tree"
        self.gen = self.tree / RUNNER
        self.gen.parent.mkdir(parents=True)
        shutil.copyfile(REPO / RUNNER, self.gen)
        self.gen.chmod(0o755)
        dut = self.tree / "sim/pex/write-margin/dut/generate.sh"
        dut.parent.mkdir(parents=True)
        dut.write_text(DUT_STUB)
        dut.chmod(0o755)
        self.bin = tmp / "bin"
        self.bin.mkdir()
        stub = STUB.replace("{python}", sys.executable).replace(
            "{ids}", json.dumps(RECORD_IDS))
        for name in ("klt", "python3"):
            (self.bin / name).write_text(stub)
            (self.bin / name).chmod(0o755)
        self.log = tmp / "calls.log"
        self.log.write_text("")
        subprocess.run([str(self.bin / "klt"), "probe"], env=self.env(), capture_output=True)
        self.assertEqual(self.calls(), [{"tool": "klt", "argv": ["probe"]}],
                         "the klt stub did not execute from the fixture directory; "
                         "a PATH lookup would reach the real tool")

    def env(self, **scenario):
        env = {k: v for k, v in os.environ.items() if k not in ("BASH_ENV", "ENV")}
        env["PATH"] = f"{self.bin}{os.pathsep}{env['PATH']}"
        env["TMPDIR"] = str(self.tree.parent)
        env["WM_LOG"] = str(self.log)
        env.update({f"WM_{key}": value for key, value in scenario.items()})
        return env

    def generate(self, **scenario):
        self.log.write_text("")
        return subprocess.run([str(self.gen)], cwd=self.tree.parent, env=self.env(**scenario),
                              capture_output=True, text=True, timeout=60)

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def python_calls_to(self, script):
        return [call["argv"] for call in self.calls()
                if call["tool"] == "python3" and Path(call["argv"][0]).name == script]

    def trace(self):
        """The run as ordered step labels: extract, then per leg
        build/sim/reduce/grade/mint, then compare."""
        steps = []
        for call in self.calls():
            tool, argv = call["tool"], call["argv"]
            if tool == "dut/generate.sh":
                steps.append("extract")
            elif tool == "klt":
                steps.append(f"sim:{self.leg(argv)}")
            elif argv[0] == COMPARE:
                steps.append("compare")
            elif argv[0] == "-":
                steps.append(f"grade:{self.leg(argv)}")
            else:
                step = argv[1] if Path(argv[0]).name == "deck_adapter.py" else "mint"
                steps.append(f"{step}:{self.leg(argv)}")
        return steps

    @staticmethod
    def leg(argv):
        return LEG[SCH] if any(SCH in arg for arg in argv) else LEG[EXT]

    def assert_stopped(self, run, rc, last_step, stderr_has=""):
        self.assertEqual(run.returncode, rc, run.stderr)
        self.assertEqual(self.trace(), SUCCESS[:SUCCESS.index(last_step) + 1])
        if stderr_has:
            self.assertIn(stderr_has, run.stderr)


class ControlFlow(Scratch):
    def test_success_hands_both_ids_to_the_comparator(self):
        run = self.generate()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.trace(), SUCCESS)
        sims = [call["argv"] for call in self.calls() if call["tool"] == "klt"]
        self.assertEqual(len(sims), 2, "one klt sim per leg")
        for family, argv in zip((SCH, EXT), sims):
            scratch = Path(argv[1]).parent.parent
            self.assertEqual(argv, [
                "sim", str(scratch / family / "request.json"),
                "--backend", "batch", "--wait-for-capacity", "600",
                "-o", str(scratch / f"out-{family}"),
                "--report-out", str(scratch / f"report-{family}.json"),
                "--format", "json",
            ])
        mints = self.python_calls_to("mint_corner_records.py")
        self.assertEqual([argv[1] for argv in mints], [SCH, EXT])
        self.assertEqual([argv[-2:] for argv in mints],
                         [["--claim", CLAIM.format("SCHEMATIC")],
                          ["--claim", CLAIM.format("EXTRACTED")]])
        self.assertEqual(self.python_calls_to("compare_records.py"),
                         [[COMPARE, RECORD_IDS[SCH], RECORD_IDS[EXT]]])
        banners = ["--- SCHEMATIC leg (pex-write-margin-schematic) ---",
                   f"record-id: {RECORD_IDS[SCH]}",
                   "--- EXTRACTED leg (pex-write-margin-extracted) ---",
                   f"record-id: {RECORD_IDS[EXT]}",
                   "=== 3/3: compare_records.py ==="]
        at = [run.stdout.find(banner) for banner in banners]
        self.assertTrue(all(pos >= 0 for pos in at) and at == sorted(at), run.stdout)
        self.assertEqual(run.stdout.count("record-id: "), 2)

    def test_failed_sim_stops_before_reduce_mint_and_compare(self):
        for family in (SCH, EXT):
            with self.subTest(leg=LEG[family]):
                run = self.generate(FAIL_STEP="sim", FAIL_FAMILY=family, FAIL_EXIT="42")
                self.assert_stopped(run, 42, f"sim:{LEG[family]}")

    def test_failed_build_reduce_or_mint_stops_the_run_there(self):
        for step, code in (("build", "4"), ("reduce", "5"), ("mint", "3")):
            for family in (SCH, EXT):
                with self.subTest(step=step, leg=LEG[family]):
                    run = self.generate(FAIL_STEP=step, FAIL_FAMILY=family, FAIL_EXIT=code)
                    self.assert_stopped(run, int(code), f"{step}:{LEG[family]}")

    def test_open_grading_stops_before_mint_and_compare(self):
        for family in (SCH, EXT):
            with self.subTest(leg=LEG[family]):
                run = self.generate(OPEN_FAMILY=family)
                self.assert_stopped(run, 1, f"grade:{LEG[family]}",
                                    "grading is 'OPEN' -- an OPEN grid never mints")

    def test_mint_without_record_id_stops_before_compare(self):
        for marker, why in (("0", "no record-id line"), ("empty", "record-id line names no id")):
            with self.subTest(marker=why):
                run = self.generate(MINT_MARKER=marker)
                self.assert_stopped(run, 1, "mint:sch", "record-id")


if __name__ == "__main__":
    unittest.main()
