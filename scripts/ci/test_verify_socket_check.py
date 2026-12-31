#!/usr/bin/env python3
"""PDK-free tests for the socket and LEF checks in views/verify.sh, run
through the script's own entry point (issues #725, #775 and #1195).

Steps 2 and 3 of views/verify.sh run ``check_view()`` on each committed view:
``klt socket-check`` writes its JSON report into the scratch directory, the
report is read once, and its ``status`` both decides the verdict and fills the
FAIL line; a PASS line counts the pins of the descriptor that was checked.
The report itself stays in the scratch directory for the step 5 comparison
with the committed macro report.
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

* the socket generator copies the committed descriptors into scratch.
* socket-check emits the fixture report. At LEF abstraction the stub checks
  that the report is intact and that no status file was written.
* the array abstract matches its committed LEF directly. The macro abstract
  contains a marker that the check_lef stub must be handed as ``--abstract``
  (the script neither compares nor annotates it itself). The log records the
  GDS used by each tool.

The drift cases have a stub write a file that differs from the committed one
on many more lines than the script shows, so ``head`` closes the pipe while
``diff`` is still writing. The script must print its FAIL line and 60 lines of
diff, exit 1 and start no later stage.

A passing run reaches step 4 (where the stub exits 99) from a plain scratch
directory or one whose name holds an apostrophe. A failing or malformed
socket report must stop the script before LEF abstraction. PATH contains
only Bash and the utilities the script and stubs need for these steps.

Run: python3 scripts/ci/test_verify_socket_check.py   (or via `npm run test`)
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VERIFY = ROOT / "views" / "verify.sh"
ARRAY = "sram_256x32_array"
MACRO = "sram_256x32"
ARRAY_GDS = f"layout/sram_256x32/{ARRAY}.gds"
MACRO_GDS = f"layout/macro/{MACRO}.gds"
REFUSED = 99

PASSING = {"schema_version": 1, "status": "pass", "check_count": 4}
PASS = "PASS: klt socket-check status=pass (outline + all {} pins)\n"
FAIL = "FAIL: klt socket-check status={} (expected pass)\n"
VERDICT = "klt socket-check status="

GEN_SOCKET = "uv gen_socket"
SOCKET_CHECK = "klt socket-check"
STOPPED_AT_VERDICT = [GEN_SOCKET, f"{SOCKET_CHECK} {ARRAY_GDS}"]
CHECKED_BOTH_VIEWS = [
    *STOPPED_AT_VERDICT,
    f"klt lef-abstract {ARRAY} {ARRAY_GDS} report=identical status-file=absent",
    f"{SOCKET_CHECK} {MACRO_GDS}",
    f"klt lef-abstract {MACRO} {MACRO_GDS} report=identical status-file=absent",
    f"uv check_lef {MACRO_GDS} abstract=bare controls=yes",
]

STUBS = f"""\
record() {{ printf '%s\\n' "$*" >> "$VERIFY_STUB_LOG"; }}
drift() {{ # output file: overwrite it if its name is the one under test
  if [[ "${{1##*/}}" == "${{DRIFT_FILE:-}}" ]]; then printf 'drift %s\\n' {{1..20000}} > "$1"; fi
}}
uv() {{
  local script='' out='' macro_out='' abstract='' gds='' controls=no
  while [ $# -gt 0 ]; do
    case "$1" in
      views/*.py) script=$1; shift ;;
      --out|-o) out=$2; shift 2 ;;
      --macro-out) macro_out=$2; shift 2 ;;
      --abstract) abstract=$2; shift 2 ;;
      --controls) controls=yes; shift ;;
      --gds) gds=$2; shift 2 ;;
      *) shift ;;
    esac
  done
  case "$script" in
    views/gen_socket.py)
      cp "views/${{out##*/}}" "$out"
      cp "views/${{macro_out##*/}}" "$macro_out"
      drift "$out"
      drift "$macro_out"
      record "{GEN_SOCKET}" ;;
    views/check_lef.py)
      [[ $(< "$abstract") == 'bare macro abstract' ]]
      record "uv check_lef $gds abstract=bare controls=$controls"
      exit {REFUSED} ;;
    *) return 1 ;;
  esac
}}
uvx() {{
  local sub='' name='' out='' gds=''
  while [ $# -gt 0 ]; do
    case "$1" in
      klt) sub=$2; gds=$3; shift 3 ;;
      --macro-name) name=$2; shift 2 ;;
      -o) out=$2; shift 2 ;;
      *) shift ;;
    esac
  done
  case "$sub" in
    socket-check) cat "$SOCKET_CHECK_REPORT"; record "{SOCKET_CHECK} $gds" ;;
    lef-abstract)
      local work="${{out%/*}}" report='' status=''
      if cmp -s "$work/$name.socket-check.json" "$SOCKET_CHECK_REPORT"; then report=identical; else report=differs; fi
      if [ -e "$work/$name.socket-check.status" ]; then status=present; else status=absent; fi
      record "klt lef-abstract $name $gds report=$report status-file=$status"
      if [[ "$name" == "{MACRO}" ]]; then
        echo 'bare macro abstract' > "$out"
      else
        cp "views/$name.lef" "$out"
        drift "$out"
      fi
      cat "views/reports/$name.lef-abstract.json" ;;
    *) return 1 ;;
  esac
}}
"""


def verifier_bin(dest: Path) -> Path:
    """Link the commands used by the verifier and stubs through step 3."""
    dest.mkdir()
    for name in ("bash", "cat", "cmp", "cp", "diff", "dirname", "head", "mktemp", "python3", "rm"):
        target = shutil.which(name)
        if target is None:
            raise FileNotFoundError(f"{name} is required to test views/verify.sh")
        (dest / name).symlink_to(Path(target).absolute())
    return dest


class SocketCheckVerdict(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stubs = self.tmp / "stubs.bash"
        self.stubs.write_text(STUBS)
        self.report = self.tmp / "report.json"
        self.log = self.tmp / "stub.log"
        self.bin = verifier_bin(self.tmp / "bin")

    def run_verifier(
        self, report: str, scratch: str, drift: str = ""
    ) -> subprocess.CompletedProcess:
        """Run views/verify.sh with the stubs installed, report as the
        socket-check fixture and the script's scratch directory created under
        self.tmp/scratch; return the completed bash process. drift names a
        regenerated file the stubs overwrite."""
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
                "PATH": str(self.bin),
                "BASH_ENV": str(self.stubs),
                "TMPDIR": str(self.tmp / scratch),
                "SOCKET_CHECK_REPORT": str(self.report),
                "VERIFY_STUB_LOG": str(self.log),
                "DRIFT_FILE": drift,
            },
        )

    def calls(self) -> list[str]:
        """One line per call either stub took, in order."""
        return self.log.read_text().splitlines()

    @staticmethod
    def verdicts(proc: subprocess.CompletedProcess) -> list[str]:
        """Every stdout line that reports a socket-check verdict."""
        return [line + "\n" for line in proc.stdout.splitlines() if VERDICT in line]

    def assert_passing_report(self, scratch: str) -> None:
        """Both views pass from the named scratch directory."""
        proc = self.run_verifier(json.dumps(PASSING), scratch)
        self.assertEqual((proc.returncode, proc.stderr, self.calls()),
                         (REFUSED, "", CHECKED_BOTH_VIEWS), proc.stdout)
        self.assertEqual(self.verdicts(proc), [PASS.format(322), PASS.format(109)], proc.stdout)
        for name in (ARRAY, MACRO):
            # only the array is compared by the script; check_lef compares the macro
            (self.assertIn if name == ARRAY else self.assertNotIn)(
                f"PASS: regenerated LEF is byte-identical to the committed views/{name}.lef",
                proc.stdout.splitlines(),
            )

    def test_passing_report_checks_both_views_and_hands_the_macro_abstract_to_check_lef(self):
        self.assert_passing_report("plain")

    def test_passing_report_passes_from_a_scratch_directory_with_an_apostrophe(self):
        self.assert_passing_report("it's here")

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

    def assert_drift_fails(self, drift: str, message: str, calls: list[str]) -> None:
        """A broadly differing regenerated file stops the script at its FAIL
        line, followed by the first 60 lines of the diff."""
        proc = self.run_verifier(json.dumps(PASSING), drift, drift=drift)
        self.assertEqual((proc.returncode, proc.stderr, self.calls()),
                         (1, "", calls), proc.stdout)
        lines = proc.stdout.splitlines()
        self.assertIn(f"FAIL: {message}", lines)
        self.assertEqual(len(lines[lines.index(f"FAIL: {message}") + 1:]), 60, proc.stdout)

    def test_broad_descriptor_drift_exits_1_with_a_capped_diff(self):
        for name in (ARRAY, MACRO):
            with self.subTest(name=name):
                self.assert_drift_fails(
                    f"{name}.socket.json",
                    f"regenerated views/{name}.socket.json differs from the committed descriptor",
                    [GEN_SOCKET],
                )

    def test_broad_array_lef_drift_exits_1_with_a_capped_diff(self):
        self.assert_drift_fails(
            f"{ARRAY}.regen.lef",
            f"regenerated LEF differs from the committed views/{ARRAY}.lef",
            CHECKED_BOTH_VIEWS[:3],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
