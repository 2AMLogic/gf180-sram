#!/usr/bin/env python3
"""Tests for signoff_grader.py and check-signoff-freshness.sh, which CI runs.

A fake `klt` prints a prepared report in a scratch copy of the scripts, so this
needs no klt and no network.

Run: python3 scripts/ci/test_signoff_grader.py   (or via `npm run test`)
"""

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import signoff_grader
from fixture_dir import exec_capable_dir

REPO = Path(__file__).resolve().parents[2]
VERSION = (REPO / "signoff" / "klt-version").read_text().strip()
RELEASE = {"package_version": VERSION, "git_tag": f"v{VERSION}", "is_release": True}
GRADE = ["signoff", "--manifest", "signoff/block-manifest.json", "--format", "json"]
FAKE_KLT = """#!/usr/bin/env sh
echo "$PWD $*" >> "$FAKE/calls"
cat "$FAKE/$1.json"
[ "$1" = version ] || { echo "fake stderr" >&2; exit "$FAKE_RC"; }
"""
FAKE_VALIDATOR = "def coverage_validation_error(block): return block.get('known')\n"
COUNTING_JQ = f"""#!/usr/bin/env sh
echo "$*" >> "$FAKE/jq-calls"
exec "{shutil.which('jq')}" "$@"
"""


def cite(file, verified):
    return {"file": file, "input_verified": verified}


def item(number, citation, status="met"):
    return {"tier": "T1", "id": number, "title": f"Title {number}", "text": "x\n" * 9,
            "status": status, "citation": citation}


def report(*items):
    return json.dumps({"t1_met_count": 1, "t1_item_count": 2, "items": items}, indent=2) + "\n"


GOOD = report(item(1, cite("a.json", True)), item(2, cite("b.json", None)))


class SignoffGrader(unittest.TestCase):
    def setUp(self):
        self.tmp = exec_capable_dir("test_signoff_grader", "signoff-grader.", "the signoff grader")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "tree"
        for rel in ("scripts/ci/signoff_grader.py", "scripts/ci/check-signoff-freshness.sh",
                    "scripts/ci/coverage_contract.py", "signoff/klt-version"):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / rel, self.root / rel)
        (self.tmp / "klayout_tools").mkdir()
        (self.tmp / "klayout_tools" / "__init__.py").touch()
        (self.tmp / "klayout_tools" / "coverage.py").write_text(FAKE_VALIDATOR)
        (self.tmp / "klt").write_text(FAKE_KLT)
        (self.tmp / "klt").chmod(0o755)
        (self.tmp / "jq").write_text(COUNTING_JQ)
        (self.tmp / "jq").chmod(0o755)
        (self.root / "cited.json").write_text('{"coverage": {"known": null}}')
        self.cite_in_manifest({"1": {"file": "cited.json"}})

    def cite_in_manifest(self, evidence):
        (self.root / "signoff" / "block-manifest.json").write_text(json.dumps({"evidence": evidence}))

    def run_script(self, command, text=GOOD, rc=0, release=RELEASE, committed=None):
        (self.root / "signoff" / "signoff-report.json").write_text(committed or text)
        (self.tmp / "signoff.json").write_text(text)
        (self.tmp / "version.json").write_text(json.dumps(release))
        (self.tmp / "calls").write_text("")
        (self.tmp / "jq-calls").write_text("")
        done = subprocess.run(
            command, cwd=self.tmp, capture_output=True, text=True, check=False,
            env={**os.environ, "PATH": f"{self.tmp}{os.pathsep}{os.environ['PATH']}",
                 "PYTHONPATH": str(self.tmp), "FAKE": str(self.tmp), "FAKE_RC": str(rc)})
        self.calls = (self.tmp / "calls").read_text().splitlines()
        self.jq_calls = (self.tmp / "jq-calls").read_text().splitlines()
        self.assertNotIn("Traceback", done.stderr)
        return done

    def grade(self, *args, **kwargs):
        return self.run_script([sys.executable, self.root / "scripts/ci/signoff_grader.py",
                                "--klt", self.tmp / "klt"], *args, **kwargs)

    def check(self, *args, **kwargs):
        return self.run_script([self.root / "scripts/ci/check-signoff-freshness.sh"], *args, **kwargs)

    def assert_refused(self, message, *args, **kwargs):
        """Both scripts refuse, and regenerate.sh is given no report to save."""
        for script in self.grade, self.check:
            with self.subTest(script=script.__name__, message=message):
                done = script(*args, **kwargs)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertIn(message, done.stderr)
                self.assertNotIn("byte-identical", done.stdout)
                if script == self.grade:
                    self.assertEqual(done.stdout, "")
                else:
                    self.assertNotIn("regenerate.sh", done.stderr)
        return done.stderr

    def test_a_rendered_report_is_printed_and_matches_the_committed_one(self):
        root = self.root.resolve()
        for rc in 0, 3:
            done = self.grade(rc=rc)
            self.assertEqual((done.returncode, done.stdout), (0, GOOD), done.stderr)
            self.assertEqual(self.calls[1:], [f"{root} {' '.join(GRADE)}"])
            done = self.check(rc=rc)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("T1 1/2 items met, byte-identical", done.stdout)

    def test_only_the_pinned_release_may_grade(self):
        for change in ({"git_tag": "v0.0.1"}, {"git_tag": None}, {"package_version": "0.0.1"},
                       {"is_release": False}, {"is_release": "true"}, {"is_release": 1}):
            self.assert_refused("not the pinned released grader", release={**RELEASE, **change})
            self.assertEqual(len(self.calls), 1, "graded anyway")

    def test_a_failed_grade_is_refused(self):
        for rc in 1, 2:
            self.assert_refused(f"klt signoff exited {rc}", rc=rc)

    def test_a_changed_report_is_stale_and_the_item_is_named(self):
        for committed in GOOD.replace("b.json", "c.json"), GOOD.replace("\n", "\r\n"), GOOD + " ", GOOD + "\n":
            done = self.check(committed=committed)
            self.assertEqual(done.returncode, 1, done.stdout)
            self.assertIn("./signoff/regenerate.sh", done.stderr)
        done = self.check(committed=GOOD.replace("b.json", "c.json"))
        self.assertIn("--- committed\n+++ graded\n", done.stdout)
        self.assertRegex(done.stdout, r'@@ +"title": "Title 2"')
        self.assertIn('-        "file": "c.json"', done.stdout)
        self.assertIn('+        "file": "b.json"', done.stdout)

    def test_a_met_item_on_a_changed_input_is_refused(self):
        whole = {**cite("whole.json", False), "parts": [cite("ok.json", True), cite("old.json", False)]}
        for items, named in (
            ([item(2, cite("ok.json", True)), item(3, cite("old.json", False))], "item 3: old.json "),
            ([item(11, whole)], "item 11: old.json "),
            ([item(2, cite("ok.json", False), "unmet"), item(4, cite("old.json", False))], "item 4: old.json "),
        ):
            message = self.assert_refused(f"regenerate them first: {named}", report(*items), rc=3)
            self.assertNotIn("ok.json", message)

    def test_an_unmet_item_or_an_uncompared_input_is_accepted(self):
        parts = {**cite("a.json", True), "parts": [cite("a.json", True), cite("b.json", None)]}
        text = report(item(2, cite("a.json", False), "unmet"), item(11, parts), item(None, None, "unmet"))
        self.assertEqual(self.grade(text, rc=3).stdout, text)
        self.assertEqual(self.check(text, rc=3).returncode, 0)

    def test_an_unreadable_report_is_refused(self):
        for text in ("T1 11/11\n", '{"tier": "T1"}\n', report(item(3, None)),
                     report(item(3, {"input_verified": False}))):
            self.assert_refused("did not write a readable tier report", text)

    def test_a_damaged_coverage_block_in_any_citation_stops_the_check(self):
        (self.root / "damaged.json").write_text('{"erc_coverage": {"known": "damaged"}}')
        for evidence in ({"3": {"file": "damaged.json"}}, {"4": "damaged.json"},
                         {"1": {"file": "cited.json"},
                          "11": [{"command": ["klt"]}, {"file": "cited.json"}, {"file": "damaged.json"}]}):
            self.cite_in_manifest(evidence)
            done = self.check()
            self.assertEqual((done.returncode, self.calls), (1, []), done.stdout)
            self.assertIn("damaged.json: erc_coverage: damaged", done.stdout)
            self.assertIn("did not pass the coverage check", done.stderr)

    def test_a_failed_jq_does_not_skip_the_coverage_check(self):
        (self.root / "damaged.json").write_text('{"erc_coverage": {"known": "damaged"}}')
        self.cite_in_manifest({"3": {"file": "damaged.json"}})
        (self.tmp / "jq").write_text("#!/usr/bin/env sh\nexit 5\n")
        (self.tmp / "jq").chmod(0o755)
        done = self.check()
        self.assertEqual((done.returncode, self.calls), (1, []), done.stdout)
        self.assertIn("jq could not list the files cited", done.stderr)
        self.assertNotIn("byte-identical", done.stdout)

    def test_jq_lists_the_citations_once_and_reads_none(self):
        self.cite_in_manifest({"1": {"file": "cited.json"}, "2": "cited.json", "3": [{"file": "cited.json"}]})
        done = self.check()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(self.jq_calls), 2, self.jq_calls)
        self.assertNotIn("cited.json", " ".join(self.jq_calls))

    def test_an_unreadable_citation_is_left_to_the_grade(self):
        (self.root / "broken.json").write_text("{not json")
        (self.root / "list.json").write_text("[]")
        for evidence in ({"1": {"file": "cited.json"}, "2": {"file": "broken.json"},
                         "3": {"file": "absent.json"}, "4": "list.json"},
                        {"2": {"file": "broken.json"}, "4": "list.json"}):
            self.cite_in_manifest(evidence)
            self.assertEqual(self.check().returncode, 0, evidence)

    def test_the_committed_report_rests_on_no_changed_input(self):
        text = (REPO / "signoff" / "signoff-report.json").read_text()
        self.assertEqual(signoff_grader.stale_inputs(text), [])
        self.assertEqual(sum(i["status"] == "met" for i in json.loads(text)["items"]), 11)


if __name__ == "__main__":
    unittest.main()
