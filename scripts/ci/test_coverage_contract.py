#!/usr/bin/env python3
"""Tests for coverage_contract.py. test_signoff_grader.py tests its use in CI.

Most need the pinned klt importable, as in CI, and are skipped without it.

Run: python3 scripts/ci/test_coverage_contract.py   (or via `npm run test`)
"""

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

import coverage_contract as contract

sys.path.insert(0, str(SCRIPTS.parent))
from check_artifact_manifests import manifest_problems

REPORTS = SCRIPTS.parents[1] / "layout" / "reports"
CITED = REPORTS / "erc-macro-supply.json"
CUT_BY_HAND = REPORTS / "pre-issue-635" / "erc-array-supply.json"
NO_KLT = {"klayout_tools": None, "klayout_tools.coverage": None}
needs_klt = unittest.skipUnless(importlib.util.find_spec("klayout_tools"), "needs the pinned klt")


def cited(**blocks) -> dict:
    return {**json.loads(CITED.read_text()), **blocks}


class CoverageContract(unittest.TestCase):
    @needs_klt
    def test_cli_passes_the_cited_report_and_fails_the_one_cut_by_hand(self):
        for files, code in ([CITED], 0), ([CITED, CUT_BY_HAND], 1), ([CUT_BY_HAND, CITED], 1):
            run = subprocess.run([sys.executable, SCRIPTS / "coverage_contract.py", *files],
                                 capture_output=True, text=True, check=False)
            self.assertEqual(run.returncode, code, run.stdout + run.stderr)
            self.assertEqual("coverage: skipped: work records require" in run.stdout, code == 1)

    @needs_klt
    def test_every_damaged_block_is_named(self):
        cut = {**cited()["erc_coverage"], "skipped": ["<9 entries omitted>"]}
        errors = contract.coverage_contract_errors(cited(coverage="omitted", erc_coverage=cut))
        self.assertEqual([e.split(":")[0] for e in errors], ["coverage", "erc_coverage"], errors)

    def test_klt_is_needed_only_when_there_is_a_block(self):
        with mock.patch.dict(sys.modules, NO_KLT):
            for report in {}, {"coverage": None}, {"coverage": {"rules_skipped": ["a"]}}:
                self.assertEqual(contract.coverage_contract_errors(report), [])
            with self.assertRaisesRegex(SystemExit, "FATAL"):
                contract.coverage_contract_errors(cited())

    def test_stored_array_report_manifest_is_valid(self):
        # check-artifact-manifests.sh reads only manifests/artifacts/.
        manifest = json.loads((REPORTS / "erc-array-full.manifest.json").read_text())
        self.assertEqual(manifest_problems(manifest), [])


if __name__ == "__main__":
    unittest.main()
