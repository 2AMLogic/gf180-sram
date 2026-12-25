#!/usr/bin/env python3
"""Offline control-flow tests for sim/pex/write-margin/generate.sh (issue #645).

The runner regenerates the by-hand write-margin PEX evidence: an artifact
store preflight (issue #262), an extraction, then two deck-mode legs (build,
`klt sim`, reduce, mint, store), then compare_corner_records.py over the two minted
record ids. Here it runs from a scratch copy of its own bytes with every tool
stubbed on PATH: `klt`, and a `python3` that stands in for deck_adapter.py,
mint_corner_records.py, store_artifacts.py and compare_corner_records.py. Nothing
here is physical evidence and no stub value may be quoted as a measurement;
what is under test is the control flow:

* a successful pair hands compare_corner_records.py the two distinct ids the
  minter announced, schematic first, and writes its table to delta/, with the batch arguments and both
  claims intact, and each leg's raw run outputs to the store as a staged
  tree the writer can name objects by;
* a non-zero exit from any step of a leg (build, `klt sim`, reduce, mint,
  store) and a mint that announces no id each stop the run at that step:
  before that leg's mint where the failure precedes it, and always before
  the next leg and the comparison;
* a failed comparison leaves nothing under delta/;
* a failed store preflight stops the run before the extraction, and a failed
  store keeps the scratch tree (the staged bytes are what a retry needs) and
  says the minted record must not be committed. An OPEN grading is the reducer's exit 1: like the
  real reducer, the stub writes the grade, prints its diagnostic and fails,
  and the runner gates the mint on that exit status alone.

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
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fixture_dir import exec_capable_dir  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
RUNNER = "sim/pex/write-margin/generate.sh"

SCH, EXT = "pex-write-margin-schematic", "pex-write-margin-extracted"
LEG = {SCH: "sch", EXT: "ext"}
RECORD_IDS = {SCH: "20261214-120100-abc0001", EXT: "20261214-120101-abc0002"}
CLAIM = ("spec/sram.md Characterization -- write margin (write trip voltage), "
         "post-layout PEX by-hand workflow (issue #95), {} leg")
COMPARE = "sim/lib/compare_corner_records.py"
STORE = "store_artifacts.py"

LEG_STEPS = ["build", "sim", "reduce", "mint", "store"]
SUCCESS = ["preflight", "extract"] + [f"{step}:{leg}" for leg in ("sch", "ext") for step in LEG_STEPS]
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
    if argv[0] == "sim":
        if fail_step == "sim" and fail_family in argv[1]:
            sys.exit(int(os.environ.get("WM_FAIL_EXIT", "1")))
        # what the real client brings home: the report, and a unit tree
        # under -o holding each unit's raw streams
        out = argv[argv.index("-o") + 1]
        if os.environ.get("WM_NO_OUTDIR") != "1":
            os.makedirs(os.path.join(out, "tt_25c_3.30v"), exist_ok=True)
            with open(os.path.join(out, "tt_25c_3.30v", "stdout.bin"), "w") as unit:
                unit.write("RESULT: wtv_v = 0.5\\n")
        with open(argv[argv.index("--report-out") + 1], "w") as report:
            report.write("{}")
    sys.exit(0)

script = argv[0]
if script.endswith("deck_adapter.py"):
    step, family = argv[1], argv[2]
    if step == "build":  # the real build creates --stage-dir and the request
        request_path = argv[argv.index("--request-out") + 1]
        os.makedirs(os.path.dirname(request_path), exist_ok=True)
        with open(request_path, "w") as request:
            request.write("{}")
elif script.endswith("mint_corner_records.py"):
    step, family = "mint", argv[1]
elif script.endswith("store_artifacts.py"):
    step = "preflight" if argv[1] == "--preflight" else "store"
    family = "" if step == "preflight" else argv[1]
    if step == "store":
        # the staging tree as the writer sees it (it is gone once the run ends)
        staged = argv[3]
        with open(os.environ["WM_LOG"], "a") as log:
            log.write(json.dumps({"staged": family, "files": sorted(
                os.path.relpath(os.path.join(d, f), staged)
                for d, _, fs in os.walk(staged) for f in fs)}) + "\\n")
elif script.endswith("compare_corner_records.py"):
    step, family = "compare", ""
else:
    sys.exit(3)

if (step, family) == (fail_step, fail_family):
    sys.stderr.write(f"stub {step} failed\\n")
    sys.exit(int(os.environ.get("WM_FAIL_EXIT", "1")))

if step == "compare":
    print("stub delta table")
elif step == "reduce":
    overall = "OPEN" if family == os.environ.get("WM_OPEN_FAMILY") else "recorded"
    out = argv[argv.index("--json-out") + 1]
    with open(out, "w") as reduced:
        json.dump({"overall": overall}, reduced)
    print(f"overall: {overall}")
    if overall != "recorded":
        sys.exit(1)
elif step == "mint":
    record_id = {ids}[family]
    # the real minter writes the corner logs under --corner-logs-to (issue #262)
    logs_dir = os.path.join(argv[argv.index("--corner-logs-to") + 1], "corners")
    os.makedirs(logs_dir)
    with open(os.path.join(logs_dir, "tt_25c_3.30v.log"), "w") as log:
        log.write("RESULT: stub\\n")
    print(f"Wrote 27 corner logs under " + argv[argv.index("--corner-logs-to") + 1])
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


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = exec_capable_dir("test_write_margin_generate", "wm-generate.", "the runner")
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

    def records(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def calls(self):
        return [rec for rec in self.records() if "tool" in rec]

    def python_calls_to(self, script):
        return [call["argv"] for call in self.calls()
                if call["tool"] == "python3" and Path(call["argv"][0]).name == script]

    def trace(self):
        """The run as ordered step labels: preflight, extract, then per leg
        build/sim/reduce/mint/store, then compare."""
        steps = []
        for call in self.calls():
            tool, argv = call["tool"], call["argv"]
            if tool == "dut/generate.sh":
                steps.append("extract")
            elif tool == "klt":
                steps.append(f"sim:{self.leg(argv)}")
            elif argv[0] == COMPARE:
                steps.append("compare")
            elif Path(argv[0]).name == STORE:
                steps.append("preflight" if argv[1] == "--preflight"
                             else f"store:{self.leg(argv)}")
            else:
                step = argv[1] if Path(argv[0]).name == "deck_adapter.py" else "mint"
                steps.append(f"{step}:{self.leg(argv)}")
        return steps

    def delta_tables(self):
        """{name: text} of everything under the fixture's delta/."""
        delta = self.tree / "sim/pex/write-margin/delta"
        return {path.name: path.read_text() for path in delta.glob("*")}

    def staged_trees(self):
        """{family: sorted relative file list} of each leg's store staging
        dir, as it stood when the writer was called."""
        return {rec["staged"]: rec["files"] for rec in self.records() if "staged" in rec}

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
        # the per-corner logs are minted into the store staging tree, never
        # the repo's corners/ (issue #262: raw run output is not committed)
        for argv, store in zip(mints, self.python_calls_to(STORE)[1:]):
            scratch = Path(store[3]).parent
            self.assertEqual(argv[argv.index("--corner-logs-to") + 1], str(scratch / f"store-{argv[1]}"))
        # ... and the comparator reads the two minted records
        self.assertEqual(self.python_calls_to("compare_corner_records.py"),
                         [[COMPARE, "sim/pex/write-margin/records", RECORD_IDS[SCH], RECORD_IDS[EXT],
                           "write_trip_voltage_v", "--labels", "schematic", "extracted"]])
        self.assertEqual(self.delta_tables(),
                         {f"{RECORD_IDS[SCH]}_vs_{RECORD_IDS[EXT]}.md": "stub delta table\n"})
        stores = self.python_calls_to(STORE)
        self.assertEqual(stores[0][1:], ["--preflight"])
        for call, family in zip(stores[1:], (SCH, EXT)):
            argv = call[1:]
            scratch = Path(argv[2]).parent
            self.assertEqual(argv[:3], [family, RECORD_IDS[family], str(scratch / f"store-{family}")])
            self.assertEqual(argv[3:5], ["--skip-committed", "--note"])
            self.assertIn(f"records/{RECORD_IDS[family]}.md", argv[5])
            self.assertNotIn(str(scratch), argv[5], "the note must not name the host scratch path")
        self.assertEqual(self.staged_trees(), {
            SCH: ["corners/tt_25c_3.30v.log", "klt-sim-report.json",
                  "out/tt_25c_3.30v/stdout.bin", "reduced.json", "request.json"],
            EXT: ["corners/tt_25c_3.30v.log", "klt-sim-report.json",
                  "out/tt_25c_3.30v/stdout.bin", "reduced.json", "request.json"],
        })
        banners = ["--- SCHEMATIC leg (pex-write-margin-schematic) ---",
                   f"record-id: {RECORD_IDS[SCH]}",
                   "--- EXTRACTED leg (pex-write-margin-extracted) ---",
                   f"record-id: {RECORD_IDS[EXT]}",
                   "=== 3/3: compare_corner_records.py ==="]
        at = [run.stdout.find(banner) for banner in banners]
        self.assertTrue(all(pos >= 0 for pos in at) and at == sorted(at), run.stdout)
        self.assertEqual(run.stdout.count("record-id: "), 2)

    def test_failed_sim_stops_before_reduce_mint_and_compare(self):
        for family in (SCH, EXT):
            with self.subTest(leg=LEG[family]):
                run = self.generate(FAIL_STEP="sim", FAIL_FAMILY=family, FAIL_EXIT="42")
                self.assert_stopped(run, 42, f"sim:{LEG[family]}")

    def test_failed_build_reduce_mint_or_store_stops_the_run_there(self):
        for step, code in (("build", "4"), ("reduce", "5"), ("mint", "3"), ("store", "10")):
            for family in (SCH, EXT):
                with self.subTest(step=step, leg=LEG[family]):
                    run = self.generate(FAIL_STEP=step, FAIL_FAMILY=family, FAIL_EXIT=code)
                    self.assert_stopped(run, int(code), f"{step}:{LEG[family]}")

    def test_open_grading_stops_before_mint_and_compare(self):
        for family in (SCH, EXT):
            with self.subTest(leg=LEG[family]):
                run = self.generate(OPEN_FAMILY=family)
                self.assert_stopped(run, 1, f"reduce:{LEG[family]}")
                self.assertIn("overall: OPEN", run.stdout)

    def test_failed_store_keeps_scratch_and_disowns_the_record(self):
        for family in (SCH, EXT):
            with self.subTest(leg=LEG[family]):
                run = self.generate(FAIL_STEP="store", FAIL_FAMILY=family, FAIL_EXIT="10")
                self.assert_stopped(run, 10, f"store:{LEG[family]}", "do NOT commit")
                scratch = Path(self.python_calls_to(STORE)[1][3]).parent
                self.assertTrue(scratch.is_dir(), "the staged bytes a store retry needs were removed")
                self.assertIn(f"scratch kept for a store retry: {scratch}", run.stderr)

    def test_failed_staging_keeps_scratch_and_disowns_the_record(self):
        run = self.generate(NO_OUTDIR="1")
        self.assert_stopped(run, 10, "mint:sch", "do NOT commit")
        kept = run.stderr.split("scratch kept for a store retry: ")[1].strip()
        self.assertTrue(Path(kept, f"report-{SCH}.json").is_file())

    def test_failed_comparison_leaves_no_delta_table(self):
        run = self.generate(FAIL_STEP="compare", FAIL_FAMILY="", FAIL_EXIT="7")
        self.assert_stopped(run, 7, "compare")
        self.assertEqual(self.delta_tables(), {})

    def test_failed_preflight_stops_before_the_extraction(self):
        run = self.generate(FAIL_STEP="preflight", FAIL_FAMILY="", FAIL_EXIT="10")
        self.assert_stopped(run, 10, "preflight")

    def test_success_removes_scratch(self):
        run = self.generate()
        self.assertEqual(run.returncode, 0, run.stderr)
        scratch = Path(self.python_calls_to(STORE)[1][3]).parent
        self.assertFalse(scratch.exists(), run.stderr)

    def test_mint_without_record_id_stops_before_compare(self):
        for marker, why in (("0", "no record-id line"), ("empty", "record-id line names no id")):
            with self.subTest(marker=why):
                run = self.generate(MINT_MARKER=marker)
                self.assert_stopped(run, 1, "mint:sch", "record-id")


if __name__ == "__main__":
    unittest.main()
