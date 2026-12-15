#!/usr/bin/env python3
"""PDK-free tests for the socket-check verdict of views/verify.sh (issue #725).

Steps 2 and 3 of views/verify.sh run ``check_view()`` on each committed view:
``klt socket-check`` writes its JSON report into the scratch directory, the
report's ``status`` is read once into a shell variable, and that value both
decides the verdict and fills the FAIL line. The report itself stays in the
scratch directory for the step 5 comparison with the committed macro report.
The status used to be read into a ``.socket-check.status`` file by a Python
one-liner with the report's path pasted into its source, so a scratch
directory holding an apostrophe turned a passing report into a Python syntax
error.

``check_view()`` is run here the way verify.sh runs it -- taken from the
script's own bytes -- with a stub ``klt`` that answers ``socket-check`` from a
fixture report and refuses ``lef-abstract`` with exit 99, so neither klt nor
the PDK is needed and the exit code tells a run that went on to LEF
abstraction from one that stopped at the verdict:

* a passing report passes from a plain scratch directory and from one whose
  name holds an apostrophe, printing the same line;
* a report whose status is not ``pass`` fails the step naming that status,
  and a report that is not JSON stops the step; neither reaches
  ``lef-abstract``;
* the run writes no ``.socket-check.status`` file and leaves the JSON report
  in the scratch directory.

Every case asserts the whole stdout and the exit code, so the verdict and
the diagnostic are read from the same output a reader of verify.sh sees.

Run: python3 scripts/ci/test_verify_socket_check.py   (or via `npm run test`)
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERIFY = ROOT / "views" / "verify.sh"
NAME = "sram_256x32_array"
PINS = 322
REFUSED = 99

PASSING = {"schema_version": 1, "status": "pass", "check_count": 4}
PASS = f"PASS: klt socket-check status=pass (outline + all {PINS} pins)\n"
FAIL = "FAIL: klt socket-check status={} (expected pass)\n"

STUB_KLT = f"""\
case "$1" in
  socket-check) cat "$SOCKET_CHECK_REPORT" ;;
  lef-abstract) exit {REFUSED} ;;
esac
"""

WRAPPER_HEAD = """\
set -euo pipefail
hr() { :; }
KLT_VERSION=stub
CELL_LIBRARY=stub
PDK_VARIANT=stub
# Bash finds the stub on PATH even when the scratch directory is mounted noexec.
KLT="bash klt"
WORK="$1"
"""
WRAPPER_TAIL = f"""
check_view 2 {NAME} layout/sram_256x32/sram_256x32_array.gds {PINS}
"""


def check_view_function() -> str:
    """check_view() from views/verify.sh, as bash source, through its closing brace."""
    lines = VERIFY.read_text().split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith("check_view() {"))
    return "\n".join(lines[start : lines.index("}", start) + 1]) + "\n"


class SocketCheckVerdict(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stub_dir = self.tmp / "stub bin"
        self.stub_dir.mkdir()
        (self.stub_dir / "klt").write_text(STUB_KLT)
        self.report = self.tmp / "report.json"

    def run_check_view(self, report: str, work: Path) -> subprocess.CompletedProcess:
        """Run check_view() with the stub klt answering from report in the
        scratch directory work; return the completed bash process."""
        self.report.write_text(report)
        work.mkdir(parents=True, exist_ok=True)
        return subprocess.run(
            ["bash", "-s", "--", str(work)],
            input=WRAPPER_HEAD + check_view_function() + WRAPPER_TAIL,
            cwd=self.tmp,
            capture_output=True,
            text=True,
            check=False,
            env={
                **os.environ,
                "PATH": os.pathsep.join([str(self.stub_dir), *os.get_exec_path()]),
                "SOCKET_CHECK_REPORT": str(self.report),
            },
        )

    def test_passing_report_passes(self):
        proc = self.run_check_view(json.dumps(PASSING), self.tmp / "plain")
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (REFUSED, PASS, ""))

    def test_passing_report_passes_from_a_scratch_directory_with_an_apostrophe(self):
        proc = self.run_check_view(json.dumps(PASSING), self.tmp / "it's here")
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (REFUSED, PASS, ""))

    def test_non_pass_status_fails_naming_the_status(self):
        report = copy.deepcopy(PASSING)
        report["status"] = "fail"
        proc = self.run_check_view(json.dumps(report), self.tmp / "plain")
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (1, FAIL.format("fail"), ""))

    def test_malformed_report_stops_the_step(self):
        proc = self.run_check_view('{"status": "pass"', self.tmp / "plain")
        self.assertEqual((proc.returncode, proc.stdout), (1, ""))
        self.assertIn("JSONDecodeError", proc.stderr)

    def test_report_stays_and_no_status_file_is_written(self):
        work = self.tmp / "it's here"
        report = json.dumps(PASSING)
        self.run_check_view(report, work)
        self.assertEqual((work / f"{NAME}.socket-check.json").read_text(), report)
        self.assertEqual((work / f"{NAME}.socket-check.status").exists(), False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
