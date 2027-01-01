#!/usr/bin/env python3
"""Tests for the shared pinned signoff grader (issue #623).

signoff/regenerate.sh (via the signoff_grader.py CLI) and
scripts/ci/check_signoff_freshness.py both grade through
scripts/ci/signoff_grader.py. A fake `klt` stands in for the real grader:
each entry point must reject a wrong tag, a missing tag, a same-version
development build and a non-Boolean release flag *before* calling
`signoff`, treat exits 0 and 3 as rendered reports, and fail on any other
exit. Each must also refuse a rendered report in which a `met` item cites a
report made from a different input (`input_verified: false`, issue #2601).
The freshness check runs in a scratch copy of the tree.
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

import signoff_grader  # noqa: E402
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


def cite(file, verified):
    return {"file": file, "kind": "x", "input_verified": verified}


def item(item_id, citation, status="met"):
    return {"tier": "T1", "id": item_id, "status": status, "citation": citation}


def report(*items):
    return json.dumps({"block": "fake", "kind": "x", "t1_met_count": 1,
                       "t1_item_count": 1, "items": list(items)}) + "\n"


class StaleInputs(Scratch):
    """A `met` item must not rest on a report made from a different input.

    The pinned release renders `input_verified: false` as a note on the DRC,
    LVS, ERC and PEX citations, so regenerate.sh could re-pin a changed layout
    and CI would reproduce the resulting report byte for byte (issue #2601).
    """

    def run_both(self, text, rc=0):
        """Run both entry points on a grade whose committed copy is identical."""
        (self.root / "signoff" / "signoff-report.json").write_text(text)
        env = self.env(release(), rc=rc, report=text)
        return {"cli": self.run_cli(env), "freshness": self.run_freshness(env)}

    def assert_refused(self, text, named, not_named=(), rc=0):
        for entry, run in self.run_both(text, rc=rc).items():
            with self.subTest(entry=entry):
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertIn("made from a different input", run.stderr)
                for name in named:
                    self.assertIn(name, run.stderr)
                for name in not_named:
                    self.assertNotIn(name, run.stderr)
                if entry == "cli":
                    # regenerate.sh redirects this into the report it installs.
                    self.assertEqual(run.stdout, "")
                else:
                    self.assertNotIn("byte-identical", run.stdout)

    def assert_accepted(self, text, rc=0):
        runs = self.run_both(text, rc=rc)
        self.assertEqual(runs["cli"].returncode, 0, runs["cli"].stderr)
        self.assertEqual(runs["cli"].stdout, text)
        self.assertEqual(runs["freshness"].returncode, 0, runs["freshness"].stderr)
        self.assertIn("byte-identical", runs["freshness"].stdout)

    def test_met_item_on_a_changed_input_is_refused(self):
        self.assert_refused(
            report(item(2, cite("layout.signoff.json", True)),
                   item(3, cite("reports/drc.json", False))),
            named=["item 3: reports/drc.json"], not_named=["layout.signoff.json"])

    def test_each_stale_part_of_a_compound_citation_is_named(self):
        compound = {**cite("reports/erc.json", False),
                    "parts": [cite("reports/erc.json", True),
                              cite("reports/lvs.json", False)]}
        self.assert_refused(
            report(item(11, compound)),
            named=["item 11: reports/lvs.json"], not_named=["reports/erc.json"])

    def test_refused_at_either_rendered_exit(self):
        # Exit 3: some other item is unmet, and a met one is still stale.
        self.assert_refused(
            report(item(2, cite("layout.signoff.json", False), status="unmet"),
                   item(4, cite("reports/lvs.json", False))),
            named=["item 4: reports/lvs.json"], not_named=["layout.signoff.json"],
            rc=3)

    def test_verified_and_uncompared_inputs_are_accepted(self):
        # null: the grader compared nothing (the committed items 5 and 8).
        self.assert_accepted(
            report(item(3, cite("reports/drc.json", True)),
                   item(5, cite("sim-envelope.json", None)),
                   item(11, {**cite("reports/erc.json", True),
                             "parts": [cite("reports/erc.json", True),
                                       cite("reports/lvs.json", None)]})))

    def test_unmet_item_keeps_its_own_verdict(self):
        # An unmet row already says why; tier rows above T1 carry no citation.
        self.assert_accepted(
            report(item(2, cite("layout.signoff.json", False), status="unmet"),
                   {"tier": "T2", "id": None, "status": "unmet", "citation": None}),
            rc=3)

    def test_unreadable_report_is_refused_not_passed(self):
        unreadable = {
            "not JSON": "T1 11/11\n",
            "no items": '{"tier": "T1"}\n',
            "met item without a citation": report(item(3, None)),
            "citation without a file": report(item(3, {"input_verified": False})),
        }
        for name, text in unreadable.items():
            for entry, run in self.run_both(text).items():
                with self.subTest(name=name, entry=entry):
                    self.assertEqual(run.returncode, 1, run.stderr)
                    self.assertIn("did not write a readable tier report", run.stderr)
                    self.assertNotIn("Traceback", run.stderr)


class CommittedReport(unittest.TestCase):
    def test_verdict_of_record_rests_on_no_changed_input(self):
        """Offline half of the guard: the committed report itself is clean."""
        text = (REPO / "signoff" / "signoff-report.json").read_text()
        self.assertEqual(signoff_grader.stale_inputs(text), [])
        met = [i for i in json.loads(text)["items"] if i["status"] == "met"]
        self.assertEqual(len(met), 11)


if __name__ == "__main__":
    unittest.main()
