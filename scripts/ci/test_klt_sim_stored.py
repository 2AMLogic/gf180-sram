#!/usr/bin/env python3
"""Control flow of scripts/klt_sim_stored.sh under stubbed tools (issue #262).

The wrapper runs one `klt sim` request into the git-ignored
`.artifact-scratch/<bench>-<run-id>/` and stores what the run produced
under the run id, so a `klt sim` report bench can be recorded without
committing its report, batch receipts or unit tree. With `klt` and
`python3` stubbed (scripts/store_artifacts.py is the stub too -- its own
fail-closed paths are test_check_artifact_manifests.py's), this pins:

* the store preflight comes first, then `klt sim` on the batch fleet with
  `--wait-for-capacity 600`, then the store, under the run id given;
* the report and outdir land under the scratch tree, never under sim/;
* the staged tree is the report, the request as run and the unit tree, with
  `--skip-committed` and a note that names the request, not the host;
* a failed preflight spends no fleet time (no `klt sim` call); a failed run
  stores nothing; a failed store exits 10 and leaves the repo untouched.

Run: python3 scripts/ci/test_klt_sim_stored.py   (or via `npm test`)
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fixture_dir import exec_capable_dir  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
RUNNER = "scripts/klt_sim_stored.sh"
STORE = "store_artifacts.py"
BENCH, RUN_ID = "macro-smoke", "20261224-120000-abcdef0"
REQUEST = "sim/macro-smoke/requests/ctrl_pulse.json"

STUB = '''#!{python}
import json
import os
import sys

tool = os.path.basename(sys.argv[0])
argv = sys.argv[1:]
with open(os.environ["KS_LOG"], "a") as log:
    log.write(json.dumps({"tool": tool, "argv": argv}) + "\\n")

fail = os.environ.get("KS_FAIL", "")

if tool == "klt":
    if argv[0] == "sim":
        if fail == "sim":
            sys.exit(7)
        # what the real client brings home: the report, and a unit tree
        # under -o holding each unit's raw streams and the staged deck
        out = argv[argv.index("-o") + 1]
        os.makedirs(os.path.join(out, "tt_25c_3.30v"), exist_ok=True)
        with open(os.path.join(out, "tt_25c_3.30v", "stdout.bin"), "w") as unit:
            unit.write("RESULT: wr_wpn_width = 2.6e-09\\n")
        with open(os.path.join(out, "tt_25c_3.30v", "deck.spice"), "w") as deck:
            deck.write("* staged deck\\n")
        with open(argv[argv.index("--report-out") + 1], "w") as report:
            report.write("{}")
    sys.exit(0)

script = argv[0]
if script.endswith("store_artifacts.py"):
    step = "preflight" if argv[1] == "--preflight" else "store"
    if fail == step:
        sys.exit(10)
    if step == "store":
        staged = argv[3]
        with open(os.environ["KS_LOG"], "a") as log:
            log.write(json.dumps({"staged": sorted(
                os.path.relpath(os.path.join(d, f), staged)
                for d, _, fs in os.walk(staged) for f in fs)}) + "\\n")
    sys.exit(0)
sys.exit(3)
'''


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = exec_capable_dir("test_klt_sim_stored", "klt-stored.", "the wrapper")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.tree = tmp / "tree"
        self.runner = self.tree / RUNNER
        self.runner.parent.mkdir(parents=True)
        shutil.copyfile(REPO / RUNNER, self.runner)
        self.runner.chmod(0o755)
        (self.tree / "scripts" / "store_artifacts.py").write_text("# stub target\n")
        request = self.tree / REQUEST
        request.parent.mkdir(parents=True)
        request.write_text("{}\n")
        self.bin = tmp / "bin"
        self.bin.mkdir()
        stub = STUB.replace("{python}", sys.executable)
        for name in ("klt", "python3"):
            (self.bin / name).write_text(stub)
            (self.bin / name).chmod(0o755)
        self.log = tmp / "calls.log"
        self.log.write_text("")
        env = self.env()
        subprocess.run([str(self.bin / "klt"), "probe"], env=env, capture_output=True)
        self.assertEqual(self.calls(), [{"tool": "klt", "argv": ["probe"]}],
                         "the klt stub did not execute from the fixture directory; "
                         "a PATH lookup would reach the real tool")
        self.log.write_text("")

    def env(self, fail=""):
        env = {k: v for k, v in os.environ.items() if k not in ("BASH_ENV", "ENV")}
        env["PATH"] = f"{self.bin}{os.pathsep}{env['PATH']}"
        env["TMPDIR"] = str(self.tree.parent)
        env["KS_LOG"] = str(self.log)
        env["KS_FAIL"] = fail
        return env

    def run_wrapper(self, *extra, fail=""):
        self.log.write_text("")
        # The wrapper is run from outside the tree; the request resolves
        # against the caller's directory, so it is handed over absolute.
        return subprocess.run(
            [str(self.runner), BENCH, RUN_ID, str(self.tree / REQUEST), *extra],
            cwd=self.tree.parent, env=self.env(fail), capture_output=True, text=True, timeout=60)

    def records(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def calls(self):
        return [rec for rec in self.records() if "tool" in rec]

    def steps(self):
        steps = []
        for call in self.calls():
            tool, argv = call["tool"], call["argv"]
            if tool == "klt":
                steps.append("sim")
            elif Path(argv[0]).name == STORE:
                steps.append("preflight" if argv[1] == "--preflight" else "store")
        return steps

    def staged(self):
        return [rec["staged"] for rec in self.records() if "staged" in rec]

    def under_sim(self):
        """Files the run left under the tree's sim/: the request, nothing else."""
        return sorted(p.relative_to(self.tree).as_posix()
                      for p in (self.tree / "sim").rglob("*") if p.is_file())


class ControlFlow(Scratch):
    def test_run_is_stored_from_scratch_under_the_run_id(self):
        run = self.run_wrapper("--note", "the control-block pulse re-collected")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.steps(), ["preflight", "sim", "store"])
        sim = [c["argv"] for c in self.calls() if c["tool"] == "klt"][0]
        stage = f".artifact-scratch/{BENCH}-{RUN_ID}"
        self.assertEqual(sim, [
            "sim", str(self.tree / REQUEST),
            "--backend", "batch", "--wait-for-capacity", "600",
            "-o", f"{stage}/out", "--report-out", f"{stage}/klt-sim-report.json",
            "--format", "json",
        ])
        store = [c["argv"] for c in self.calls() if Path(c["argv"][0]).name == STORE][-1]
        self.assertEqual(store[:4], ["scripts/" + STORE, BENCH, RUN_ID, stage])
        self.assertEqual(store[4], "--skip-committed")
        self.assertEqual(store[-2:], ["--note", "the control-block pulse re-collected"])
        self.assertIn("klt_sim_stored.sh", store[6])
        self.assertNotIn(str(self.tree), " ".join(store), "no host path in the note")
        self.assertEqual(self.staged(), [["klt-sim-report.json", "out/tt_25c_3.30v/deck.spice",
                                          "out/tt_25c_3.30v/stdout.bin", "request.json"]])
        self.assertIn(f"stored: manifests/artifacts/{BENCH}-{RUN_ID}.manifest.json", run.stdout)
        self.assertIn(f"scratch kept for grading: {stage}/klt-sim-report.json", run.stdout)
        self.assertEqual(self.under_sim(), [REQUEST], "the run wrote into the repo's sim/")

    def test_extra_klt_sim_arguments_pass_through(self):
        run = self.run_wrapper("--", "--resume", "x")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual([c["argv"] for c in self.calls() if c["tool"] == "klt"][0][-2:],
                         ["--resume", "x"])

    def test_failed_preflight_spends_no_fleet_time(self):
        run = self.run_wrapper(fail="preflight")
        self.assertEqual(run.returncode, 10, run.stderr)
        self.assertEqual(self.steps(), ["preflight"])

    def test_failed_run_stores_nothing(self):
        run = self.run_wrapper(fail="sim")
        self.assertEqual(run.returncode, 7, run.stderr)
        self.assertEqual(self.steps(), ["preflight", "sim"])

    def test_failed_store_exits_10_and_leaves_the_repo_untouched(self):
        run = self.run_wrapper(fail="store")
        self.assertEqual(run.returncode, 10, run.stderr)
        self.assertEqual(self.steps(), ["preflight", "sim", "store"])
        self.assertFalse((self.tree / "manifests").exists(), "a failed store wrote a manifest")
        self.assertEqual(self.under_sim(), [REQUEST])
        self.assertTrue((self.tree / f".artifact-scratch/{BENCH}-{RUN_ID}/klt-sim-report.json").is_file(),
                        "the staged bytes a retry needs were removed")

    def test_run_ids_are_append_only(self):
        stage = self.tree / f".artifact-scratch/{BENCH}-{RUN_ID}"
        stage.mkdir(parents=True)
        run = self.run_wrapper()
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(self.steps(), [])


if __name__ == "__main__":
    unittest.main()
