#!/usr/bin/env python3
"""Tests for scripts/ci/run_python_tests.py and the npm test harness (issue #637).

Run: python3 scripts/ci/test_run_python_tests.py   (or via `npm run test`)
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

SCRIPTS = Path(__file__).resolve().parent
REPO = SCRIPTS.parents[1]
RUNNER_REL = Path("scripts/ci/run_python_tests.py")

STUB_BODY = """import json, os, sys
from pathlib import Path


def main() -> int:
    log_path = os.environ["TEST_HARNESS_LOG"]
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(
            json.dumps({
                "label": %(label)r,
                "pid": os.getpid(),
                "argv0": sys.argv[0],
                "cwd": str(Path.cwd().resolve()),
            }) + "\\n"
        )
    print(%(marker)r, flush=True)
    return %(exit_code)d


if __name__ == "__main__":
    raise SystemExit(main())
"""


def write_stub(root: Path, rel: str, *, exit_code: int = 0) -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        STUB_BODY % {"label": rel, "marker": f"RAN:{rel}", "exit_code": exit_code},
        encoding="utf-8",
    )


class HarnessScratchBase(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)
        self.root = self.tmp / "repo"
        self.root.mkdir()
        shutil.copy(REPO / "package.json", self.root / "package.json")
        runner_src = REPO / RUNNER_REL
        if runner_src.is_file():
            dst = self.root / RUNNER_REL
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(runner_src, dst)
        self.log = self.tmp / "runs.jsonl"

    def run_env(self) -> dict[str, str]:
        return {**os.environ, "TEST_HARNESS_LOG": str(self.log)}

    def read_runs(self) -> list[dict[str, object]]:
        if not self.log.is_file():
            return []
        return [
            json.loads(line)
            for line in self.log.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def run_npm_test(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["npm", "test"],
            cwd=self.root,
            env=self.run_env(),
            capture_output=True,
            text=True,
            check=False,
        )

    def run_runner_directly(
        self, cwd: Path | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(self.root / RUNNER_REL)],
            cwd=cwd or self.root,
            env=self.run_env(),
            capture_output=True,
            text=True,
            check=False,
        )


class TestPythonHarnessDiscovery(HarnessScratchBase):
    @unittest.skipUnless(shutil.which("npm"), "npm not on PATH")
    def test_npm_test_discovers_direct_suites_and_reports_paths_before_run(
        self,
    ) -> None:
        write_stub(self.root, "sim/lib/test_b.py")
        write_stub(self.root, "sim/lib/test_a.py")
        write_stub(self.root, "sim/access-power/test_ap.py")
        write_stub(self.root, "scripts/ci/test_ci.py")

        write_stub(self.root, "sim/lib/helper.py", exit_code=9)
        write_stub(self.root, "sim/lib/foo_test.py", exit_code=9)
        write_stub(self.root, "sim/lib/nested/test_nested.py", exit_code=9)
        write_stub(self.root, "scripts/ci/tests/test_nested.py", exit_code=9)
        write_stub(self.root, "layout/reports/test_commit_report.py", exit_code=9)
        (self.root / "sim/lib/test_dir.py").mkdir()

        proc = self.run_npm_test()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

        expected = [
            "sim/lib/test_a.py",
            "sim/lib/test_b.py",
            "sim/access-power/test_ap.py",
            "scripts/ci/test_ci.py",
        ]
        runs = self.read_runs()
        self.assertEqual([r["label"] for r in runs], expected)
        self.assertEqual([r["argv0"] for r in runs], expected)

        pids = [r["pid"] for r in runs]
        self.assertEqual(len(set(pids)), len(expected))

        resolved_root = str(self.root.resolve())
        for entry in runs:
            self.assertEqual(entry["cwd"], resolved_root)

        for rel in expected:
            path_idx = proc.stdout.find(rel)
            marker_idx = proc.stdout.find(f"RAN:{rel}")
            self.assertNotEqual(
                path_idx, -1, f"missing path {rel!r} in stdout:\n{proc.stdout}"
            )
            self.assertNotEqual(
                marker_idx, -1, f"missing marker for {rel!r} in stdout:\n{proc.stdout}"
            )
            self.assertLess(
                path_idx,
                marker_idx,
                f"path {rel!r} must be reported before execution:\n{proc.stdout}",
            )

    @unittest.skipUnless(shutil.which("npm"), "npm not on PATH")
    def test_npm_test_fails_fast_when_matching_script_exits_nonzero(self) -> None:
        write_stub(self.root, "sim/lib/test_01_ok.py", exit_code=0)
        write_stub(self.root, "sim/lib/test_02_fail.py", exit_code=7)
        write_stub(self.root, "sim/lib/test_03_after.py", exit_code=0)
        write_stub(self.root, "sim/access-power/test_ap.py", exit_code=0)
        write_stub(self.root, "scripts/ci/test_ci.py", exit_code=0)

        proc = self.run_npm_test()
        self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(
            [r["label"] for r in self.read_runs()],
            ["sim/lib/test_01_ok.py", "sim/lib/test_02_fail.py"],
        )
        self.assertIn("sim/lib/test_02_fail.py", proc.stdout)

    def test_runner_propagates_exit_code_and_works_from_another_cwd(self) -> None:
        write_stub(self.root, "sim/lib/test_ok.py", exit_code=0)
        write_stub(self.root, "sim/access-power/test_ap.py", exit_code=0)
        write_stub(self.root, "scripts/ci/test_ci.py", exit_code=0)

        outside = self.tmp / "elsewhere"
        outside.mkdir()
        ok_proc = self.run_runner_directly(cwd=outside)
        self.assertEqual(ok_proc.returncode, 0, ok_proc.stdout + ok_proc.stderr)
        self.assertEqual(
            [r["label"] for r in self.read_runs()],
            [
                "sim/lib/test_ok.py",
                "sim/access-power/test_ap.py",
                "scripts/ci/test_ci.py",
            ],
        )

        self.log.unlink()
        write_stub(self.root, "sim/access-power/test_ap.py", exit_code=7)
        fail_proc = self.run_runner_directly(cwd=outside)
        self.assertEqual(fail_proc.returncode, 7, fail_proc.stdout + fail_proc.stderr)
        self.assertEqual(
            [r["label"] for r in self.read_runs()],
            ["sim/lib/test_ok.py", "sim/access-power/test_ap.py"],
        )

    def test_runner_fails_when_directory_is_missing_or_has_no_matches(self) -> None:
        write_stub(self.root, "sim/lib/test_ok.py")
        write_stub(self.root, "scripts/ci/test_ci.py")

        missing_proc = self.run_runner_directly()
        self.assertNotEqual(missing_proc.returncode, 0)
        self.assertIn("sim/access-power", missing_proc.stderr)

        (self.root / "sim/access-power").mkdir(parents=True)
        empty_proc = self.run_runner_directly()
        self.assertNotEqual(empty_proc.returncode, 0)
        self.assertIn("sim/access-power", empty_proc.stderr)

    def test_live_repo_discovery_matches_direct_files_and_excludes_provenance(
        self,
    ) -> None:
        sys.path.insert(0, str(SCRIPTS))
        import run_python_tests

        discovered = [
            p.relative_to(REPO).as_posix()
            for p in run_python_tests.discover_test_scripts(REPO)
        ]
        expected = [
            p.relative_to(REPO).as_posix()
            for rel_dir in ("sim/lib", "sim/access-power", "scripts/ci")
            for p in sorted(
                (REPO / rel_dir).glob("test_*.py"), key=lambda path: path.name
            )
            if p.is_file()
        ]
        self.assertEqual(discovered, expected)
        self.assertIn("sim/lib/test_snm_extract.py", discovered)
        self.assertIn("sim/access-power/test_access_power.py", discovered)
        self.assertIn("scripts/ci/test_check_evidence_format.py", discovered)
        self.assertIn("scripts/ci/test_run_python_tests.py", discovered)
        self.assertNotIn("layout/reports/test_commit_report.py", discovered)
        self.assertNotIn("scripts/ci/run_python_tests.py", discovered)


if __name__ == "__main__":
    unittest.main()
