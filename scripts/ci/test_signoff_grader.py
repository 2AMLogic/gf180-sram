#!/usr/bin/env python3
"""Tests for the shared pinned signoff grader (issue #623).

signoff/regenerate.sh (via the signoff_grader.py CLI) and
scripts/ci/check_signoff_freshness.py both grade through
scripts/ci/signoff_grader.py. A fake `klt` stands in for the real grader:
each entry point must reject a wrong tag, a missing tag, a same-version
development build and a non-Boolean release flag *before* calling
`signoff`, treat exits 0 and 3 as rendered reports, and fail on any other
exit. The freshness check runs in a scratch copy of the tree.
Needs no klt, no network.

Run: python3 scripts/ci/test_signoff_grader.py   (or via `npm run test`)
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
VERSION = (REPO / "signoff" / "klt-version").read_text().strip()
REPORT = '{"block": "fake", "kind": "x", "t1_met_count": 1, "t1_item_count": 1, "items": []}\n'

FAKE_KLT = """#!/usr/bin/env python3
import json, os, sys
log = os.environ["FAKE_KLT_LOG"]
open(log, "a").write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd()}) + "\\n")
if sys.argv[1] == "version":
    print(os.environ["FAKE_KLT_VERSION_JSON"])
    sys.exit(0)
if sys.argv[1] == "signoff":
    sys.stdout.write(os.environ["FAKE_KLT_REPORT"])
    sys.stderr.write("fake grade stderr")
    sys.exit(int(os.environ["FAKE_KLT_RC"]))
sys.exit(2)
"""


def release(**over):
    info = {"package_version": VERSION, "git_tag": f"v{VERSION}", "is_release": True}
    info.update(over)
    return json.dumps(info)


class Scratch(unittest.TestCase):
    def setUp(self):
        self.tmp = exec_capable_dir("test_signoff_grader", "signoff-grader.", "the signoff grader")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "tree"
        (self.root / "scripts" / "ci").mkdir(parents=True)
        (self.root / "sim" / "lib").mkdir(parents=True)
        (self.root / "signoff").mkdir()
        (self.root / ".git").mkdir()
        for rel in (
            "scripts/ci/signoff_grader.py",
            "scripts/ci/check_signoff_freshness.py",
            "scripts/ci/coverage_contract.py",
            "sim/lib/repo_root.py",
            "signoff/klt-version",
        ):
            shutil.copy(REPO / rel, self.root / rel)
        (self.root / "signoff" / "block-manifest.json").write_text("{}\n")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.klt = self.bin / "klt"
        self.klt.write_text(FAKE_KLT)
        self.klt.chmod(0o755)
        self.log = self.tmp / "calls.log"

    def env(self, version_json, rc=0, report=REPORT):
        return {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "FAKE_KLT_LOG": str(self.log),
            "FAKE_KLT_VERSION_JSON": version_json,
            "FAKE_KLT_RC": str(rc),
            "FAKE_KLT_REPORT": report,
        }

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def run_cli(self, env):
        return subprocess.run(
            [sys.executable, str(self.root / "scripts/ci/signoff_grader.py"),
             "--klt", str(self.klt)],
            capture_output=True, text=True, env=env, cwd=self.tmp)

    def run_freshness(self, env):
        return subprocess.run(
            [sys.executable, str(self.root / "scripts/ci/check_signoff_freshness.py")],
            capture_output=True, text=True, env=env, cwd=self.tmp)


class EntryPoints(Scratch):
    BAD_IDENTITIES = {
        "wrong tag": release(git_tag="v0.0.1"),
        "missing tag": release(git_tag=None),
        "dev build": release(git_tag=f"v{VERSION}-12-gabcdef", is_release=False),
        "string release flag": release(is_release="true"),
        "wrong version": release(package_version="0.0.1"),
    }

    def test_bad_identity_rejected_before_signoff(self):
        for name, info in self.BAD_IDENTITIES.items():
            for entry in ("cli", "freshness"):
                with self.subTest(name=name, entry=entry):
                    self.log.unlink(missing_ok=True)
                    (self.root / "signoff" / "signoff-report.json").write_text(REPORT)
                    env = self.env(info)
                    run = self.run_cli(env) if entry == "cli" else self.run_freshness(env)
                    self.assertEqual(run.returncode, 1, run.stderr)
                    self.assertIn("not the pinned released grader", run.stderr)
                    if entry == "cli":
                        self.assertEqual(run.stdout, "")
                    self.assertTrue(all(c["argv"][0] == "version" for c in self.calls()))

    def test_rendered_exit_codes(self):
        for rc in (0, 3):
            with self.subTest(rc=rc):
                self.log.unlink(missing_ok=True)
                run = self.run_cli(self.env(release(), rc=rc))
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(run.stdout, REPORT)
                sign = [c for c in self.calls() if c["argv"][0] == "signoff"]
                self.assertEqual(len(sign), 1)
                self.assertEqual(
                    sign[0]["argv"],
                    ["signoff", "--manifest", "signoff/block-manifest.json",
                     "--format", "json"])
                self.assertEqual(Path(sign[0]["cwd"]).resolve(), self.root.resolve())

    def test_failed_grade(self):
        for rc in (1, 2):
            with self.subTest(rc=rc):
                run = self.run_cli(self.env(release(), rc=rc))
                self.assertEqual(run.returncode, 1)
                self.assertIn(f"klt signoff exited {rc}", run.stderr)

    def test_freshness_same_exit_and_byte_compare(self):
        committed = self.root / "signoff" / "signoff-report.json"
        for rc in (0, 3):
            committed.write_text(REPORT)
            run = self.run_freshness(self.env(release(), rc=rc))
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("byte-identical", run.stdout)
        committed.write_text(REPORT + " ")
        run = self.run_freshness(self.env(release(), rc=3))
        self.assertEqual(run.returncode, 1)
        self.assertIn("signoff report is stale", run.stderr)
        run = self.run_freshness(self.env(release(), rc=2))
        self.assertEqual(run.returncode, 1)
        self.assertIn("klt signoff exited 2", run.stderr)


if __name__ == "__main__":
    unittest.main()
