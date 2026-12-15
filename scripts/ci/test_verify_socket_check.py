#!/usr/bin/env python3
"""PDK-free tests for the socket-check verdict of views/verify.sh (issue #725),
run through the script's own entry point (issue #775).

Steps 2 and 3 of views/verify.sh run ``check_view()`` on each committed view:
``klt socket-check`` writes its JSON report into the scratch directory, the
report's ``status`` is read once into a shell variable, and that value both
decides the verdict and fills the FAIL line. The report itself stays in the
scratch directory for the step 5 comparison with the committed macro report.
The status used to be read into a ``.socket-check.status`` file by a Python
one-liner with the report's path pasted into its source, so a scratch
directory holding an apostrophe turned a passing report into a Python syntax
error.

The script runs here the way a reader runs it, ``bash views/verify.sh``, over
the checkout's own descriptors, and neither klt nor uv is ever run: ``uv``
and ``uvx`` are Bash functions in a file Bash sources through ``BASH_ENV``
before the script's first line, so they run under the script's own
``set -euo pipefail``. The suite used to cut ``check_view()`` out of the
script's text and run the body under a wrapper of its own, so a
whitespace-only edit to the function's header failed every case while a
change to the way the script calls the function escaped them. A function
needs no exec bit, so the fixture also works from a scratch directory mounted
noexec:

* the ``uv`` stub answers step 1 by copying the two committed descriptors to
  the output paths the script names;
* the ``uvx`` stub answers ``socket-check`` from a fixture report and refuses
  ``lef-abstract`` with exit 99, first reading the report left in the scratch
  directory and looking for a ``.socket-check.status`` file beside it -- the
  script's EXIT trap removes that directory, so that is the last moment the
  two exist.

Each stub appends one line to a log, and the exit code -- 99 only once
``lef-abstract`` was reached -- tells a run that went on to LEF abstraction
from one that stopped at the verdict. So a passing report passes from a plain
scratch directory and from one whose name holds an apostrophe, printing the
same line and leaving the fixture's bytes as the report with no status file;
a report whose status is not ``pass`` fails the step naming that status, and
a report that is not JSON stops the step with the decoder's error and no
verdict line; neither reaches ``lef-abstract``.

PATH is a directory of symlinks to every other tool on the real PATH, so a
stub that failed to install cannot reach the real ``uv`` or ``uvx`` while Bash
and the verifier's utilities stay available. Verdicts are compared as the
complete list of stdout lines holding ``klt socket-check status=``.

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
ARRAY = "sram_256x32_array"
PINS = 322
REFUSED = 99

PASSING = {"schema_version": 1, "status": "pass", "check_count": 4}
PASS = f"PASS: klt socket-check status=pass (outline + all {PINS} pins)\n"
FAIL = "FAIL: klt socket-check status={} (expected pass)\n"
VERDICT = "klt socket-check status="

GEN_SOCKET = "uv gen_socket"
SOCKET_CHECK = "klt socket-check"
STOPPED_AT_VERDICT = [GEN_SOCKET, SOCKET_CHECK]
REACHED_LEF = [
    *STOPPED_AT_VERDICT,
    f"klt lef-abstract {ARRAY} report=identical status-file=absent",
]

STUBS = f"""\
record() {{ printf '%s\\n' "$*" >> "$VERIFY_STUB_LOG"; }}
uv() {{
  local out='' macro_out=''
  while [ $# -gt 0 ]; do
    case "$1" in
      --out) out=$2; shift 2 ;;
      --macro-out) macro_out=$2; shift 2 ;;
      *) shift ;;
    esac
  done
  cp "views/${{out##*/}}" "$out"
  cp "views/${{macro_out##*/}}" "$macro_out"
  record "{GEN_SOCKET}"
}}
uvx() {{
  local sub='' name='' out=''
  while [ $# -gt 0 ]; do
    case "$1" in
      klt) sub=$2; shift 2 ;;
      --macro-name) name=$2; shift 2 ;;
      -o) out=$2; shift 2 ;;
      *) shift ;;
    esac
  done
  case "$sub" in
    socket-check) cat "$SOCKET_CHECK_REPORT"; record "{SOCKET_CHECK}" ;;
    lef-abstract)
      local work="${{out%/*}}" report='' status=''
      if cmp -s "$work/$name.socket-check.json" "$SOCKET_CHECK_REPORT"; then report=identical; else report=differs; fi
      if [ -e "$work/$name.socket-check.status" ]; then status=present; else status=absent; fi
      record "klt lef-abstract $name report=$report status-file=$status"
      exit {REFUSED} ;;
  esac
}}
"""


def bin_without(dest: Path, *tools: str) -> str:
    """A PATH value for a directory of symlinks to every executable on the
    current PATH except tools, first match winning as in a normal lookup. Bash,
    Python and the core utilities stay reachable even when they share a
    directory with uv or uvx."""
    dest.mkdir()
    for entry in os.get_exec_path():
        if not entry or not os.path.isdir(entry):
            continue
        for name in os.listdir(entry):
            target = os.path.join(entry, name)
            link = dest / name
            if name in tools or link.is_symlink():
                continue
            if os.path.isfile(target) and os.access(target, os.X_OK):
                link.symlink_to(target)
    return str(dest)


class SocketCheckVerdict(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stubs = self.tmp / "stubs.bash"
        self.stubs.write_text(STUBS)
        self.report = self.tmp / "report.json"
        self.log = self.tmp / "stub.log"
        self.bin = bin_without(self.tmp / "bin", "uv", "uvx")

    def run_verifier(self, report: str, scratch: str) -> subprocess.CompletedProcess:
        """Run views/verify.sh with the stubs installed, report as the
        socket-check fixture and the script's scratch directory created under
        self.tmp/scratch; return the completed bash process."""
        self.report.write_text(report)
        self.log.write_text("")
        (self.tmp / scratch).mkdir()
        return subprocess.run(
            ["bash", str(VERIFY)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            env={
                **os.environ,
                "PATH": self.bin,
                "BASH_ENV": str(self.stubs),
                "TMPDIR": str(self.tmp / scratch),
                "SOCKET_CHECK_REPORT": str(self.report),
                "VERIFY_STUB_LOG": str(self.log),
            },
        )

    def calls(self) -> list[str]:
        """One line per call either stub took, in order."""
        return self.log.read_text().splitlines()

    @staticmethod
    def verdicts(proc: subprocess.CompletedProcess) -> list[str]:
        """Every stdout line that reports a socket-check verdict."""
        return [line + "\n" for line in proc.stdout.splitlines() if VERDICT in line]

    def test_passing_report_passes(self):
        proc = self.run_verifier(json.dumps(PASSING), "plain")
        self.assertEqual((proc.returncode, proc.stderr, self.calls()),
                         (REFUSED, "", REACHED_LEF), proc.stdout)
        self.assertEqual(self.verdicts(proc), [PASS], proc.stdout)

    def test_passing_report_passes_from_a_scratch_directory_with_an_apostrophe(self):
        proc = self.run_verifier(json.dumps(PASSING), "it's here")
        self.assertEqual((proc.returncode, proc.stderr, self.calls()),
                         (REFUSED, "", REACHED_LEF), proc.stdout)
        self.assertEqual(self.verdicts(proc), [PASS], proc.stdout)

    def test_non_pass_status_fails_naming_the_status(self):
        report = copy.deepcopy(PASSING)
        report["status"] = "fail"
        proc = self.run_verifier(json.dumps(report), "plain")
        self.assertEqual((proc.returncode, proc.stderr, self.calls()),
                         (1, "", STOPPED_AT_VERDICT), proc.stdout)
        self.assertEqual(self.verdicts(proc), [FAIL.format("fail")], proc.stdout)

    def test_malformed_report_stops_the_step(self):
        proc = self.run_verifier('{"status": "pass"', "plain")
        self.assertEqual((proc.returncode, self.calls()), (1, STOPPED_AT_VERDICT), proc.stdout)
        self.assertEqual(self.verdicts(proc), [], proc.stdout)
        self.assertIn("JSONDecodeError", proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
