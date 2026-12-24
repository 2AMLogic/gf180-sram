#!/usr/bin/env python3
"""Control flow of sim/pex/access-time/generate.sh under stubbed tools (issue #262).

The runner re-mints the two `klt pex` access-time reports and, since the
artifact store was adopted, no longer writes a run's raw output into the
committed `reports/klt-pex-artifacts/` tree: `klt pex` runs into the
git-ignored `.artifact-scratch/pex-access-time-<run-id>/`, the store takes
what it wrote there, and only then are the two reports installed into
`reports/`. With `klt`, `python3` (scripts/store_artifacts.py and the
runner's own inline snippets), `git` and `date` stubbed, this pins:

* the store preflight comes first, then one `klt pex` per bench from the
  testbench directory with the extracted netlist and `--outdir` under the
  run directory, then the store, then the install;
* the staged tree is each bench's outdir plus the request as run, and
  nothing under sim/ but the two reports is written;
* a failed preflight spends no fleet time and a failed run stores nothing;
* a failed store exits 10 with the committed reports untouched, no manifest,
  and the run directory kept for the retry it names.

Nothing here is physical evidence and no stub value may be quoted as a
measurement. Run: python3 scripts/ci/test_pex_access_time_generate.py
(or via `npm test`).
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
RUNNER = "sim/pex/access-time/generate.sh"
STORE = "store_artifacts.py"
BENCHES = ("write-access-time", "read-access-time")
RUN_ID = "20261224-120000-abc1234"
RUN_DIR = f".artifact-scratch/pex-access-time-{RUN_ID}"
PDK = "/tmp/test_pex_access_time_generate/pdk/gf180mcuD"
LEG_FILES = (
    "00-{name}.request.extracted-dut-testbench.spice",
    "00-{name}.request.extracted-request.json",
    "00-{name}.request/extracted/batch-receipt.json",
    "00-{name}.request/schematic/batch-receipt.json",
)
COMMITTED_ARTIFACT = "sim/pex/access-time/reports/klt-pex-artifacts/read-access-time/extracted-netlist.spice"

STUB = '''#!{python}
import json
import os
import sys

tool = os.path.basename(sys.argv[0])
argv = sys.argv[1:]


def log(record):
    with open(os.environ["PX_LOG"], "a") as handle:
        handle.write(json.dumps(record) + "\\n")


fail = os.environ.get("PX_FAIL", "")

if tool in ("git", "date"):
    log({"tool": tool, "argv": argv})
    print("abc1234" if tool == "git" else "20261224-120000")
    sys.exit(0)

if tool == "klt":
    # every call is logged where it ran: klt pex must run from ./testbench/
    log({"tool": tool, "argv": argv, "cwd": os.getcwd()})
    if argv[0] != "pex":
        sys.exit(3)
    stem = os.path.splitext(os.path.basename(argv[2]))[0].removesuffix(".request")
    outdir = argv[argv.index("--outdir") + 1]
    if fail == "pex:" + stem:
        print(json.dumps({"status": "error"}))
        sys.exit(int(os.environ.get("PX_PEX_EXIT", "1")))
    # what the real client writes beside its report: the extracted netlist
    # at -o, and under --outdir the generated copies and batch bookkeeping
    with open(argv[argv.index("-o") + 1], "w") as out:
        out.write("* extracted by the stub\\n")
    # the layout the committed tree shows: two sibling copies named
    # 00-<request>.request.<kind>, and a 00-<request>.request/ leg directory
    # holding each side's batch bookkeeping
    os.makedirs(os.path.join(outdir, "00-" + stem + ".request", "extracted"), exist_ok=True)
    os.makedirs(os.path.join(outdir, "00-" + stem + ".request", "schematic"), exist_ok=True)
    for rel in ("00-" + stem + ".request.extracted-dut-testbench.spice",
                "00-" + stem + ".request.extracted-request.json",
                "00-" + stem + ".request/extracted/batch-receipt.json",
                "00-" + stem + ".request/schematic/batch-receipt.json"):
        with open(os.path.join(outdir, rel), "w") as out:
            out.write("stub " + rel + "\\n")
    print(json.dumps({"status": "pass", "corner_count": 27, "delta": [{}] * 27,
                      "passed": 27, "failed": 0, "errored": 0,
                      "reference_netlist": {"path": "sim/pex/access-time/dut/x.spice", "scope": "repo"},
                      "pin_count_mismatch": None}))
    sys.exit(0)

if argv and argv[0] == "-c":  # the runner's own inline python
    os.execv(sys.executable, [sys.executable, *argv])

script = argv[0]
if script.endswith("store_artifacts.py"):
    step = "preflight" if argv[1] == "--preflight" else "store"
    if step == "store":
        staged = argv[3]
        log({"tool": "python3", "argv": argv, "staged": sorted(
            os.path.relpath(os.path.join(d, f), staged)
            for d, _, fs in os.walk(staged) for f in fs)})
    else:
        log({"tool": "python3", "argv": argv})
    if fail == step:
        sys.exit(10)
    if step == "store":
        # the real writer lands the manifest beside its script's repo root
        root = os.path.dirname(os.path.dirname(script))
        manifest = os.path.join(root, "manifests/artifacts",
                                argv[1] + "-" + argv[2] + ".manifest.json")
        os.makedirs(os.path.dirname(manifest), exist_ok=True)
        with open(manifest, "w") as out:
            out.write('{"schema_version": 1, "entries": []}\\n')
    sys.exit(0)
sys.exit(3)
'''

PDK_ENV_STUB = '''#!/usr/bin/env bash
# stands in for the real resolver (a PDK install is not this test's subject)
GF180_VARIANT_DIR="$PX_PDK/gf180mcuD"
export GF180_VARIANT_DIR
'''


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = exec_capable_dir("test_pex_access_time_generate", "pex-access-time.", "the runner")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.tree = tmp / "tree"
        self.runner = self.tree / RUNNER
        self.runner.parent.mkdir(parents=True)
        shutil.copyfile(REPO / RUNNER, self.runner)
        self.runner.chmod(0o755)
        self.pdk_env = self.tree / "sim/lib/pdk_env.sh"
        self.pdk_env.parent.mkdir(parents=True)
        self.pdk_env.write_text(PDK_ENV_STUB)
        (self.tree / "scripts").mkdir()
        (self.tree / "scripts/store_artifacts.py").write_text("# stub target\n")
        (self.tree / "layout/bitcell").mkdir(parents=True)
        (self.tree / "layout/bitcell/sram_bitcell_6t.gds").write_text("")
        for name in BENCHES:
            self.put(f"sim/pex/access-time/requests/{name}.request.json", "{}\n")
        (self.tree / "sim/pex/access-time/testbench").mkdir(parents=True)
        # what the last mint left committed: the graded reports, and the
        # pre-store raw artifact tree the baseline pins
        for name in BENCHES:
            self.put(f"sim/pex/access-time/reports/{name}.pex.json", f"committed {name}\n")
        self.put(COMMITTED_ARTIFACT, "committed extracted netlist\n")
        self.before = self.under_sim()
        self.bin = tmp / "bin"
        self.bin.mkdir()
        stub = STUB.replace("{python}", sys.executable)
        for name in ("klt", "python3", "git", "date"):
            (self.bin / name).write_text(stub)
            (self.bin / name).chmod(0o755)
        self.log = tmp / "calls.log"
        self.log.write_text("")
        subprocess.run([str(self.bin / "klt"), "probe"], env=self.env(), capture_output=True)
        probe = self.calls()
        self.assertEqual([(c["tool"], c["argv"]) for c in probe], [("klt", ["probe"])],
                         "the klt stub did not execute from the fixture directory; "
                         "a PATH lookup would reach the real tool")
        self.log.write_text("")

    def put(self, rel: str, text: str) -> None:
        path = self.tree / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def env(self, fail=""):
        env = {k: v for k, v in os.environ.items() if k not in ("BASH_ENV", "ENV")}
        env["PATH"] = f"{self.bin}{os.pathsep}{env['PATH']}"
        env["TMPDIR"] = str(self.tree.parent)
        env["PX_LOG"] = str(self.log)
        env["PX_FAIL"] = fail
        env["PX_PDK"] = PDK.rsplit("/gf180mcuD", 1)[0]
        env["PX_PEX_EXIT"] = "1"
        return env

    def generate(self, fail="", pex_exit="1"):
        self.log.write_text("")
        env = self.env(fail)
        env["PX_PEX_EXIT"] = pex_exit
        return subprocess.run([str(self.runner)], cwd=self.tree.parent, env=env,
                              capture_output=True, text=True, timeout=60)

    def records(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def calls(self):
        return [rec for rec in self.records() if "tool" in rec]

    def steps(self):
        """The run as ordered step labels."""
        steps = []
        for call in self.calls():
            argv = call["argv"]
            if call["tool"] == "klt" and argv[0] == "pex":
                # klt pex <layout> <testbench-request> ...: the bench names its request
                steps.append("pex:" + Path(argv[2]).name.split(".")[0])
            elif call["tool"] == "python3" and Path(argv[0]).name == STORE:
                steps.append("preflight" if argv[1] == "--preflight" else "store")
        return steps

    def pex_calls(self):
        return [c for c in self.calls() if c["tool"] == "klt" and c["argv"][0] == "pex"]

    def store_call(self):
        return next(c for c in self.calls()
                    if c["tool"] == "python3" and Path(c["argv"][0]).name == STORE
                    and c["argv"][1] != "--preflight")

    def under_sim(self):
        return sorted(p.relative_to(self.tree).as_posix()
                      for p in (self.tree / "sim").rglob("*") if p.is_file())

    def committed_reports_untouched(self):
        for name in BENCHES:
            self.assertEqual((self.tree / f"sim/pex/access-time/reports/{name}.pex.json").read_text(),
                             f"committed {name}\n")
        self.assertEqual((self.tree / COMMITTED_ARTIFACT).read_text(), "committed extracted netlist\n")

    def assert_kept_run_dir(self, run):
        self.assertIn(f"run directory kept: {self.tree / RUN_DIR}", run.stderr)
        self.assertTrue((self.tree / RUN_DIR).is_dir())


class ControlFlow(Scratch):
    def test_run_is_stored_then_its_reports_installed(self):
        run = self.generate()
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.steps(), ["preflight", "pex:write-access-time", "pex:read-access-time", "store"])

        # one klt pex per bench, from the testbench directory, every echoed
        # path argument relative to it and every output under the run directory
        testbench = self.tree / "sim/pex/access-time/testbench"
        for name, call in zip(BENCHES, self.pex_calls()):
            stem = f"{name}.request"
            artifacts = f"{RUN_DIR}/store/klt-pex-artifacts/{name}"
            self.assertEqual(call["cwd"], str(testbench))
            self.assertEqual(call["argv"], [
                "pex",
                os.path.relpath(self.tree / "layout/bitcell/sram_bitcell_6t.gds", testbench),
                os.path.relpath(self.tree / f"sim/pex/access-time/requests/{stem}.json", testbench),
                "--deck", "gf180mcu", "--pdk", "gf180mcuD", "--pdk-root", PDK.rsplit("/", 1)[0],
                "-o", os.path.relpath(self.tree / artifacts / "extracted-netlist.spice", testbench),
                "--outdir", str(self.tree / artifacts),
                "--format", "json",
            ])

        # the staged tree: each bench's outdir and the request as run -- and
        # neither report, which is the committed record (never a stored object)
        store = self.store_call()
        self.assertEqual(store["argv"][1:5], [
            "pex-access-time", RUN_ID, str(self.tree / RUN_DIR / "store"), "--skip-committed"])
        self.assertEqual(store["argv"][5], "--note")
        self.assertNotIn(str(self.tree), store["argv"][6], "no host path in the note")
        self.assertIn("sim/pex/access-time/reports/*.pex.json", store["argv"][6])
        self.assertEqual(store["staged"], sorted(
            [f"klt-pex-artifacts/{name}/{leg.format(name=name)}" for name in BENCHES for leg in LEG_FILES]
            + [f"klt-pex-artifacts/{name}/extracted-netlist.spice" for name in BENCHES]
            + [f"requests/{name}.request.json" for name in BENCHES]))

        # the repo gains the manifest and the two re-minted reports, nothing else
        self.assertEqual(self.under_sim(), self.before)
        for name in BENCHES:
            installed = (self.tree / f"sim/pex/access-time/reports/{name}.pex.json").read_text()
            self.assertEqual(json.loads(installed)["status"], "pass", "the staged report was not installed")
        self.assertEqual((self.tree / COMMITTED_ARTIFACT).read_text(), "committed extracted netlist\n")
        self.assertEqual([p.relative_to(self.tree).as_posix() for p in (self.tree / "manifests").rglob("*") if p.is_file()],
                         [f"manifests/artifacts/pex-access-time-{RUN_ID}.manifest.json"])
        self.assertFalse((self.tree / RUN_DIR).exists(), "a stored run's directory was kept")
        self.assertIn(f"stored: manifests/artifacts/pex-access-time-{RUN_ID}.manifest.json", run.stdout)
        self.assertIn("./signoff/regenerate.sh", run.stdout)

    def test_failed_preflight_spends_no_fleet_time(self):
        run = self.generate(fail="preflight")
        self.assertEqual(run.returncode, 10, run.stderr)
        self.assertEqual(self.steps(), ["preflight"])
        self.assertFalse((self.tree / RUN_DIR).exists())
        self.committed_reports_untouched()

    def assert_failed_run(self, fail, code, steps):
        run = self.generate(fail=fail, pex_exit=str(code))
        self.assertEqual(run.returncode, code, run.stderr)
        self.assertEqual(self.steps(), steps)
        self.committed_reports_untouched()
        self.assertFalse((self.tree / "manifests").exists())
        self.assert_kept_run_dir(run)
        return run

    def test_a_run_that_fails_to_run_stores_nothing(self):
        # klt pex exit 1: the first bench never ran; its error report and
        # the run directory stay for diagnosis, the second grid is not spent
        run = self.assert_failed_run("pex:write-access-time", 1, ["preflight", "pex:write-access-time"])
        self.assertIn("klt pex exited 1 (failed to run) for write-access-time", run.stderr)

    def test_a_run_with_errored_corners_stores_nothing(self):
        # klt pex exit 4 (a delta row errored) is a failed run too (#492):
        # klt's own status propagates, before any store
        self.assert_failed_run("pex:read-access-time", 4,
                               ["preflight", "pex:write-access-time", "pex:read-access-time"])

    def test_a_delta_row_failure_exits_3_is_a_completed_run(self):
        run = self.generate(fail="pex:write-access-time", pex_exit="3")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.steps()[-1], "store")
        self.assertEqual(json.loads((self.tree / "sim/pex/access-time/reports/write-access-time.pex.json").read_text()),
                         {"status": "error"})

    def test_failed_store_keeps_the_run_directory_and_the_committed_reports(self):
        run = self.generate(fail="store")
        self.assertEqual(run.returncode, 10, run.stderr)
        self.assertEqual(self.steps(), ["preflight", "pex:write-access-time", "pex:read-access-time", "store"])
        self.committed_reports_untouched()
        self.assertFalse((self.tree / "manifests").exists(), "a failed store wrote a manifest")
        self.assert_kept_run_dir(run)
        kept = self.tree / RUN_DIR
        self.assertEqual(sorted(p.name for p in (kept / "reports").iterdir()),
                         sorted(f"{name}.pex.json" for name in BENCHES),
                         "the pending reports a retry installs were removed")
        self.assertTrue((kept / "store/klt-pex-artifacts/read-access-time/extracted-netlist.spice").is_file(),
                        "the staged bytes a retry stores were removed")
        self.assertIn("NOT installed", run.stderr)
        self.assertIn(f"scripts/store_artifacts.py pex-access-time {RUN_ID} {kept / 'store'} --skip-committed", run.stderr)

    def test_run_ids_are_append_only(self):
        (self.tree / RUN_DIR).mkdir(parents=True)
        run = self.generate()
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(self.steps(), ["preflight"])
        self.assertIn("run ids are append-only", run.stderr)
        self.committed_reports_untouched()

    def test_an_unresolvable_pdk_stops_before_the_grid(self):
        self.pdk_env.write_text('echo "pdk_env.sh: no gf180mcu install found" >&2\nreturn 1\n')
        run = self.generate()
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(self.steps(), ["preflight"])
        self.assertIn("no gf180mcu install found", run.stderr)
        self.committed_reports_untouched()


if __name__ == "__main__":
    unittest.main()
