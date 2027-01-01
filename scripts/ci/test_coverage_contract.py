#!/usr/bin/env python3
"""Tests for the checked-work coverage contract check (issue #635).

The array ERC report cited for T1 item 11 must carry versioned coverage
blocks the pinned wheel's own validator accepts: every skipped or
inapplicable entry an `{id, reason}` work record. These tests pin three
things on the committed report -- both blocks validate, the connectivity
ledger is complete, and the historical placeholder strings substituted for
the real records are rejected -- and that `check_signoff_freshness.py`
fails on such a citation while staying inert for a manifest that cites
nothing it can read (the property the klt-free scratch tree of
test_signoff_grader.py relies on).

The validator cases need the pinned klt (klayout-tools) importable, as
CI's harness and signoff jobs install it; they skip without it rather than
passing.

Run: python3 scripts/ci/test_coverage_contract.py   (or via `npm run test`)
"""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent
REPO = SCRIPTS.parents[1]
sys.path.insert(0, str(SCRIPTS))

import check_signoff_freshness as freshness
import coverage_contract as contract

COMMITTED = REPO / "layout" / "reports" / "erc-array-supply.json"
ARCHIVE = REPO / "layout" / "reports" / "pre-issue-635" / "erc-array-supply.json"
MANIFEST = REPO / "layout" / "reports" / "erc-array-full.manifest.json"
SPEC = REPO / "layout" / "sram_256x32" / "erc-supply-spec.json"
KLT_VERSION = (REPO / "signoff" / "klt-version").read_text().strip()
HAS_KLT = importlib.util.find_spec("klayout_tools") is not None

WELL_FORMED = {
    "schema_version": 2,
    "coverage": {
        "scope": "antenna",
        "schema_version": 1,
        "known": True,
        "checked": [],
        "skipped": [{"id": "antenna:[]", "reason": "findings_only"}],
        "inapplicable": [
            {"id": 'antenna:["gate_reference_level"]', "reason": "gate_reference_level"}
        ],
        "unknown": [],
        "nothing_checked": True,
        "nothing_checked_reasons": ["findings_only", "gate_reference_level"],
    },
}


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def with_placeholder_records(envelope: dict) -> dict:
    """The negative fixture: the historical collapse in place of the real records.

    A deep copy of ``envelope`` whose antenna ``coverage.skipped`` and
    ``coverage.inapplicable`` hold the placeholder strings issue #159's
    abridgement wrote in place of the antenna scope's per-record work lists
    (``layout/reports/pre-issue-635/``) instead of their work records.
    Nothing else changes, so a reader that accepts this accepts the
    historical report.
    """
    fixture = copy.deepcopy(dict(envelope))
    fixture["coverage"]["skipped"] = ["<49920 entries omitted as bulk -- see _note>"]
    fixture["coverage"]["inapplicable"] = ["<16640 entries omitted as bulk -- see _note>"]
    return fixture


@unittest.skipUnless(HAS_KLT, "needs the pinned klt (klayout-tools) importable")
class CommittedErcReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = load(COMMITTED)

    def test_both_coverage_blocks_validate(self):
        names = [name for name, _ in contract.versioned_coverage_blocks(self.report)]
        self.assertEqual(names, ["coverage", "erc_coverage"])
        self.assertEqual(contract.coverage_contract_errors(self.report), [])

    def test_every_unperformed_work_entry_is_a_work_record(self):
        for name in ("coverage", "erc_coverage"):
            for field in ("skipped", "inapplicable", "unknown"):
                for record in self.report[name][field]:
                    with self.subTest(block=name, field=field):
                        self.assertIsInstance(record, dict, record)
                        self.assertIsInstance(record["id"], str)
                        self.assertTrue(record["id"])
                        self.assertIsInstance(record["reason"], str)
                        self.assertTrue(record["reason"])
            for identity in self.report[name]["checked"]:
                self.assertIsInstance(identity, str)

    def test_antenna_and_connectivity_scopes_stay_distinct(self):
        self.assertEqual(self.report["coverage"]["scope"], "antenna")
        self.assertEqual(self.report["erc_coverage"]["scope"], "connectivity")
        self.assertTrue(self.report["antenna_tables_omitted"])
        self.assertEqual(self.report["gates"], [])
        self.assertEqual(self.report["gate_count"], 16640)

    def test_connectivity_ledger_is_complete(self):
        ledger = self.report["erc_coverage"]
        self.assertEqual(self.report["erc_finding_count"], 0)
        self.assertEqual(self.report["erc_status"], "clean")
        self.assertEqual(ledger["skipped"], [])
        self.assertEqual(ledger["inapplicable"], [])
        self.assertFalse(ledger["nothing_checked"])
        spec = load(SPEC)
        ties = [tie["name"] for tie in spec["ties"]]
        supplies = [net["name"] for net in spec["nets"] if net["kind"] == "supply"]
        checked = set(ledger["checked"])
        for name in ties:
            self.assertIn(f'erc.missing_tie:["{name}"]', checked)
        for name in supplies:
            self.assertIn(f'erc.net_connectivity:["{name}"]', checked)
        self.assertEqual(ledger["checked_by_well_assertion"], ['erc.missing_tie:["substrate_tie"]'])
        self.assertEqual(ledger["checked_by_assertion"], [])
        self.assertEqual(ledger["layers_in_stream_without_declaration"], [])

    def test_historical_placeholder_substituted_for_real_records_is_rejected(self):
        fixture = with_placeholder_records(self.report)
        self.assertEqual(
            fixture["coverage"]["skipped"],
            ["<49920 entries omitted as bulk -- see _note>"],
        )
        self.assertEqual(
            fixture["coverage"]["inapplicable"],
            ["<16640 entries omitted as bulk -- see _note>"],
        )
        for key in fixture:
            if key != "coverage":
                self.assertEqual(fixture[key], self.report[key], key)
        errors = contract.coverage_contract_errors(fixture)
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith("coverage: skipped: work records require"), errors)
        # Only the first malformed list is reported per block, so the
        # inapplicable placeholder is shown up by repairing the skipped one.
        repaired = dict(fixture, coverage=dict(fixture["coverage"]))
        repaired["coverage"]["skipped"] = self.report["coverage"]["skipped"]
        errors = contract.coverage_contract_errors(repaired)
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith("coverage: inapplicable: work records require"), errors)

    def test_placeholder_in_any_versioned_block_is_named(self):
        fixture = with_placeholder_records(self.report)
        fixture["erc_coverage"]["skipped"] = fixture["coverage"]["skipped"]
        errors = contract.coverage_contract_errors(fixture)
        self.assertEqual(len(errors), 2, errors)
        self.assertEqual([error.split(":")[0] for error in errors], ["coverage", "erc_coverage"])

    def test_archive_holds_the_report_the_fixture_reproduces(self):
        historical = load(ARCHIVE)
        fixture = with_placeholder_records(self.report)
        self.assertEqual(
            historical["coverage"]["skipped"], fixture["coverage"]["skipped"]
        )
        self.assertEqual(
            historical["coverage"]["inapplicable"], fixture["coverage"]["inapplicable"]
        )
        self.assertIn("_note", historical)
        self.assertEqual(historical["provenance"]["klt_version"], "0.6.0")
        self.assertEqual(
            historical["provenance"]["input"]["content_hash"],
            self.report["provenance"]["input"]["content_hash"],
        )
        self.assertEqual(
            historical["provenance"]["spec"]["content_hash"],
            self.report["provenance"]["spec"]["content_hash"],
        )
        errors = contract.coverage_contract_errors(historical)
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith("coverage: skipped: work records require"), errors)

    def test_full_report_artifact_manifest_shape(self):
        manifest = load(MANIFEST)
        self.assertEqual(manifest["schema_version"], 1)
        self.assertEqual(len(manifest["entries"]), 1)
        entry = manifest["entries"][0]
        self.assertEqual(entry["name"], "layout/reports/erc-array-full.json")
        self.assertEqual(entry["kind"], "evidence")
        self.assertEqual(entry["media_type"], "application/json")
        self.assertEqual(len(entry["sha256"]), 64)
        self.assertGreater(entry["size"], 8 * 1024 * 1024)
        self.assertTrue(entry["uri"].startswith("artifact:"), entry["uri"])
        self.assertTrue(entry["uri"].endswith(entry["sha256"]), entry["uri"])
        self.assertEqual(entry["producer"]["tool"], "klt")
        self.assertEqual(entry["producer"]["version"], KLT_VERSION)


class Contract(unittest.TestCase):
    def test_legacy_and_unrelated_blocks_are_not_validated(self):
        legacy = {"schema_version": 3, "status": "clean", "violations": [],
                  "coverage": {"rules_skipped": ["a"], "deck_scope": ["b"]}}
        self.assertEqual(contract.coverage_contract_errors(legacy), [])
        self.assertEqual(list(contract.versioned_coverage_blocks(legacy)), [])

    def test_non_object_coverage_is_named_without_the_validator(self):
        for value in ("<49920 entries omitted as bulk -- see _note>", 7, [], True):
            with self.subTest(value=value), mock.patch.object(contract, "_validator") as load:
                self.assertEqual(
                    contract.coverage_contract_errors({"coverage": value, "status": "clean"}),
                    ["coverage: coverage must be an object"],
                )
                load.assert_not_called()

    def test_validator_loads_only_once_a_block_claims_the_contract(self):
        with mock.patch.object(contract, "_validator") as load:
            for envelope in ({}, {"status": "clean"}, {"coverage": None},
                             {"coverage": {"rules_skipped": ["a"], "deck_scope": ["b"]}}):
                with self.subTest(envelope=envelope):
                    self.assertEqual(contract.coverage_contract_errors(envelope), [])
            load.assert_not_called()

    def test_validator_is_reused_for_each_block_in_order(self):
        first = {"known": True}
        second = {"checked": []}
        with mock.patch.object(contract, "_validator") as load:
            validate = load.return_value
            validate.return_value = None
            result = contract._validate_coverage_blocks({"erc_coverage": first, "coverage": second})
        self.assertEqual(result, ([], 2))
        load.assert_called_once_with()
        self.assertEqual(validate.call_args_list, [mock.call(first), mock.call(second)])

    @unittest.skipUnless(HAS_KLT, "needs the pinned klt (klayout-tools) importable")
    def test_non_object_coverage_is_named_first_then_each_block_in_order(self):
        placeholder = "<49920 entries omitted as bulk -- see _note>"
        malformed = dict(WELL_FORMED["coverage"], skipped=[placeholder])
        errors = contract.coverage_contract_errors(
            {"erc_coverage": malformed, "coverage": "placeholder", "other": malformed}
        )
        self.assertEqual(
            errors,
            [
                "coverage: coverage must be an object",
                "erc_coverage: skipped: work records require id and reason",
                "other: skipped: work records require id and reason",
            ],
        )

    def test_cited_evidence_files_walks_list_citations(self):
        manifest = {
            "evidence": {
                "3": {"file": "a/drc.json"},
                "4": "b/lvs.json",
                "11": [{"file": "c/erc.json"}, {"command": ["klt", "x"]}, "a/drc.json"],
            }
        }
        files = contract.cited_evidence_files(manifest)
        self.assertIs(iter(files), files)
        self.assertEqual(
            list(files), ["a/drc.json", "b/lvs.json", "c/erc.json", "a/drc.json"]
        )
        self.assertEqual(list(contract.cited_evidence_files({})), [])


class FreshnessGate(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.manifest = self.tmp / "block-manifest.json"
        self.root = self.tmp
        patch = mock.patch.multiple(
            freshness, MANIFEST=self.manifest, REPO_ROOT=self.tmp, COMMITTED_REPORT=self.tmp / "r"
        )
        patch.start()
        self.addCleanup(patch.stop)

    def cite(self, envelope) -> None:
        (self.tmp / "erc.json").write_text(json.dumps(envelope))
        self.manifest.write_text(
            json.dumps({"evidence": {"11": [{"file": "erc.json"}]}}) + "\n"
        )

    def test_inert_when_nothing_cited_is_readable(self):
        # The klt-free scratch tree of test_signoff_grader.py: no evidence
        # key, so the validator must never be imported.
        self.manifest.write_text("{}\n")
        with mock.patch.dict(sys.modules, {"klayout_tools": None}):
            self.assertEqual(freshness.malformed_cited_coverage(), [])
        self.manifest.write_text(
            json.dumps({"evidence": {"11": [{"file": "absent.json"}]}}) + "\n"
        )
        with mock.patch.dict(sys.modules, {"klayout_tools": None}):
            self.assertEqual(freshness.malformed_cited_coverage(), [])
        (self.tmp / "broken.json").write_text("{not json")
        self.manifest.write_text(
            json.dumps({"evidence": {"4": "broken.json"}}) + "\n"
        )
        self.assertEqual(freshness.malformed_cited_coverage(), [])

    @unittest.skipUnless(HAS_KLT, "needs the pinned klt (klayout-tools) importable")
    def test_placeholder_citation_fails_and_a_valid_one_passes(self):
        self.cite(with_placeholder_records(WELL_FORMED))
        errors = freshness.malformed_cited_coverage()
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith("erc.json: coverage: skipped: work records require"))
        self.cite(WELL_FORMED)
        self.assertEqual(freshness.malformed_cited_coverage(), [])

    @unittest.skipUnless(HAS_KLT, "needs the pinned klt (klayout-tools) importable")
    def test_cli_exit_codes(self):
        fixture = self.tmp / "fixture.json"
        fixture.write_text(json.dumps(with_placeholder_records(WELL_FORMED)))
        good = self.tmp / "good.json"
        good.write_text(json.dumps(WELL_FORMED))
        run = subprocess.run(
            [sys.executable, str(SCRIPTS / "coverage_contract.py"), str(good)],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(
            run.stdout.splitlines(),
            [f"coverage contract: {good} ok (1 versioned block(s) validated)"],
        )
        run = subprocess.run(
            [sys.executable, str(SCRIPTS / "coverage_contract.py"), str(good), str(fixture)],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("fixture.json is malformed", run.stderr)
        self.assertIn("skipped: work records require id and reason", run.stderr)


class MissingValidator(unittest.TestCase):
    def test_missing_pinned_wheel_is_a_hard_error(self):
        with (
            mock.patch.dict(
                sys.modules, {"klayout_tools": None, "klayout_tools.coverage": None}
            ),
            contextlib.redirect_stdout(io.StringIO()),
            self.assertRaises(SystemExit) as caught,
        ):
            contract.coverage_contract_errors(WELL_FORMED)
        self.assertIn("FATAL: the pinned klt (klayout-tools) is required", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
