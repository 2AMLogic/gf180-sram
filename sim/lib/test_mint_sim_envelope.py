#!/usr/bin/env python3
"""Tests for mint_sim_envelope.py and the worst-corner choice it shares with
measurements/generate_report.py.

The records are synthetic and live in a scratch tree: no value here is a
measurement. The grading test needs the pinned klt on PATH, as in CI.

Run: python3 sim/lib/test_mint_sim_envelope.py   (or via `npm run test`)
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent
REPO = LIB.parents[1]
sys.path[:0] = [str(LIB), str(REPO / "measurements"), str(REPO / "scripts" / "ci")]

import generate_report  # noqa: E402
import mint_sim_envelope as mse  # noqa: E402
import render_signoff_table as rst  # noqa: E402
import signoff_grader  # noqa: E402

CORNERS = rst.CORNER_ORDER
FIRST, SECOND, LAST = CORNERS[0], CORNERS[1], CORNERS[-1]
N = len(CORNERS)
OPEN = dict.fromkeys(CORNERS)
BOUNDED = sorted(rst.BOUNDED_FAMILIES)
NOTE = mse.RECORD_ONLY_NOTE


def pinned_klt() -> str | None:
    klt = shutil.which("klt")
    try:
        signoff_grader.assert_release(klt, signoff_grader.pinned_version(REPO))
    except (signoff_grader.GraderError, OSError, TypeError, ValueError):
        return None
    return klt


def cli(*root: Path) -> bytes:
    """What the script prints for `root`, or for this repository when given none."""
    return subprocess.run([sys.executable, LIB / "mint_sim_envelope.py", *root], capture_output=True, check=True).stdout


def measurement(envelope: dict, family: str) -> dict:
    """The family's rollup without its name and unit."""
    found = next(m for m in envelope["measurements"] if m["name"] == rst.RECORD_CLAIMS[family][2])
    return {k: v for k, v in found.items() if k not in ("name", "unit")}


def at(envelope: dict, corner: str, family: str) -> tuple[str, dict]:
    """The corner's status and the family's entry there."""
    row = next(c for c in envelope["corners"] if c["corner_id"] == corner)
    return row["status"], next(m for m in row["measurements"] if m["name"] == rst.RECORD_CLAIMS[family][2])


def totals(envelope: dict) -> tuple:
    return tuple(envelope[key] for key in ("status", "passed", "failed", "errored"))


class SharedRules(unittest.TestCase):
    def test_open_result_and_missing_key_read_as_none(self):
        parsed = {FIRST: {"read_snm_v": 0.25, "other": 0.3}, SECOND: {"other": 0.4}, LAST: "OPEN"}
        self.assertEqual(rst.measured_values(parsed, "read_snm_v"), {FIRST: 0.25, SECOND: None, LAST: None})

    def test_binding_corner_is_the_first_ratified_minimum_or_maximum(self):
        for values, lowest, highest in (
            ({**dict.fromkeys(CORNERS, 1.0), FIRST: 3.0, LAST: 2.0}, (SECOND, 1.0), (FIRST, 3.0)),
            (dict.fromkeys(CORNERS, 0.5), (FIRST, 0.5), (FIRST, 0.5)),
            ({**OPEN, LAST: 0.25, "zz_25c_3.30v": 0.01, "zz_25c_5.00v": 9.0}, (LAST, 0.25), (LAST, 0.25)),
            (OPEN, None, None),
            ({}, None, None),
        ):
            with self.subTest(values=values):
                self.assertEqual(rst.binding_corner(values, True), lowest)
                self.assertEqual(rst.binding_corner(values, False), highest)


class Envelope(unittest.TestCase):
    def tree(self, overrides: dict | None = None) -> Path:
        """Five records whose values rise from corner to corner, so a bounded
        family binds at FIRST and a record-only one at LAST."""
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, root, True)
        for n, (family, (sub, claim, key, _unit)) in enumerate(rst.RECORD_CLAIMS.items()):
            values = {c: float(i + 1) for i, c in enumerate(CORNERS)} | (overrides or {}).get(family, {})
            path = root / "sim" / sub / f"20990101-{n:06d}-0000000.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"- **Claim**: {claim}\n- **Result**:\n" + "".join(
                f"  - **{c}**: " + ("OPEN (no valid RESULT line)" if v is None else f"RESULT: {key} = {v!r};") + "\n"
                for c, v in values.items()
            ))
        return root

    def mint(self, overrides: dict | None = None) -> dict:
        return mse.envelope(self.tree(overrides))

    def test_cli_reproduces_the_committed_envelope(self):
        self.assertEqual(cli(), (REPO / "sim" / "signoff-sim-envelope.json").read_bytes())

    def test_cli_mints_the_root_it_is_given(self):
        root = self.tree({"read-snm": {FIRST: None}})
        self.assertEqual(json.loads(cli(root)), mse.envelope(root))

    def test_bounded_value_passes_only_above_zero(self):
        for family in BOUNDED:
            for value, status in ((0.25, "pass"), (0.0, "fail"), (-0.25, "fail")):
                with self.subTest(family=family, value=value):
                    env = self.mint({family: {FIRST: value}})
                    _, _, name, unit = rst.RECORD_CLAIMS[family]
                    entry = {"name": name, "unit": unit, "value": value, "status": status, "margin": value}
                    self.assertEqual(at(env, FIRST, family), (status, entry))
                    self.assertEqual(measurement(env, family), {
                        "limits": {"min": 0.0},
                        "worst_case": {"corner_id": FIRST, "value": value, "margin": value},
                        "status": status,
                    })
                    failed = int(status == "fail")
                    self.assertEqual(totals(env), (status, N - failed, failed, 0))

    def test_verdict_is_the_shared_one_and_never_sees_a_missing_value(self):
        def above_five(value):
            return "PASS" if value > 5 else "FAIL"  # raises on None

        with mock.patch.object(mse, "verdict_threshold", above_five):
            env = self.mint({"read-snm": {LAST: None}})
        self.assertEqual([c["status"] for c in env["corners"]], ["fail"] * 5 + ["pass"] * (N - 6) + ["error"])
        self.assertEqual([measurement(env, f)["status"] for f in ("read-snm", "hold-snm")], ["error", "fail"])
        self.assertEqual(totals(env), ("error", N - 6, 5, 1))

    def test_open_corner_is_kept_and_the_next_one_binds(self):
        for family in rst.RECORD_CLAIMS:
            bounded = family in BOUNDED
            corner = FIRST if bounded else LAST
            with self.subTest(family=family):
                env = self.mint({family: {corner: None}})
                _, _, name, unit = rst.RECORD_CLAIMS[family]
                self.assertEqual(
                    at(env, corner, family),
                    ("error", {"name": name, "unit": unit, "value": None, "status": "error"}),
                )
                self.assertEqual(measurement(env, family), {
                    "limits": {"min": 0.0}, "status": "error",
                    "worst_case": {"corner_id": SECOND, "value": 2.0, "margin": 2.0},
                } if bounded else {
                    "status": "error", "slowest_case": {"corner_id": CORNERS[-2], "value": N - 1.0}, "note": NOTE,
                })
                self.assertEqual(totals(env), ("error", N - 1, 0, 1))

    def test_open_family_has_no_binding_corner(self):
        for family in rst.RECORD_CLAIMS:
            with self.subTest(family=family):
                env = self.mint({family: OPEN})
                rest = {"limits": {"min": 0.0}} if family in BOUNDED else {"note": NOTE}
                self.assertEqual(measurement(env, family), {**rest, "status": "error"})
                self.assertEqual(totals(env), ("error", 0, 0, N))

    def test_errored_counts_measurements_and_passed_counts_corners(self):
        env = self.mint({"read-snm": {FIRST: None}, "hold-snm": {FIRST: None}})
        self.assertEqual(totals(env), ("error", N - 1, 0, 2))
        self.assertEqual(list(env["metrics"].values()), [N, N - 1, 0, 2])

    def test_values_and_digests_come_from_one_read_of_the_bytes_as_written(self):
        root = self.tree()
        plain, raw = mse.envelope(root), []
        for path in sorted((root / "sim").glob("*/records/*.md"), key=lambda p: p.name):
            raw.append(path.read_bytes().replace(b"\n", b"\r\n"))
            path.write_bytes(raw[-1])
            # A newer record of something else is not the one to read.
            (path.parent / "20990102-000000-0000000.md").write_text("- **Claim**: something else\n")

        def load_then_delete(repo_root):
            evidence = rst.load_evidence(repo_root)
            shutil.rmtree(repo_root / "sim")
            return evidence

        with mock.patch.object(mse, "load_evidence", load_then_delete):
            env = mse.envelope(root)
        self.assertEqual([r["sha256"] for r in env["mint"]["recorded_from"]], [hashlib.sha256(d).hexdigest() for d in raw])
        self.assertEqual(env["provenance"]["input"]["content_hash"], "sha256:" + hashlib.sha256(b"".join(raw)).hexdigest())
        for key in ("measurements", "corners"):
            self.assertEqual(env[key], plain[key])

    def test_characterization_report_binds_at_the_same_corners(self):
        for name, overrides in {
            "complete": {},
            "binding corner open": {f: {FIRST if f in BOUNDED else LAST: None} for f in rst.RECORD_CLAIMS},
            "ties": {f: dict.fromkeys(CORNERS, 0.5) for f in rst.RECORD_CLAIMS},
            "whole families open": {"read-snm": OPEN, "read-access": OPEN},
        }.items():
            with self.subTest(case=name):
                root = self.tree(overrides)
                env = mse.envelope(root)
                rows = {r["measurement"]: r for r in generate_report.worst_case_rows(rst.load_evidence(root))}
                for family, label in generate_report.WORST_CASE_ROWS.items():
                    case = measurement(env, family).get("worst_case" if family in BOUNDED else "slowest_case")
                    row = rows[label]
                    if case:
                        self.assertEqual(row["corner"], case["corner_id"])
                    else:  # nothing measured: no corner, no value, and no verdict to show
                        self.assertEqual((row["corner"], row["value"], row["verdict"]), ("--", "--", "OPEN"))

    @unittest.skipUnless(pinned_klt(), "needs the klt pinned in signoff/klt-version on PATH")
    def test_klt_signoff_meets_item_5_only_without_an_open_corner(self):
        for overrides, expected in (
            ({}, ("met", None)),
            ({"read-snm": {FIRST: None}}, ("unmet", "check_failed")),
            ({"read-access": OPEN}, ("unmet", "check_failed")),
        ):
            with self.subTest(overrides=overrides):
                root = self.tree(overrides)
                env = mse.envelope(root)
                (root / "sim" / "signoff-sim-envelope.json").write_text(json.dumps(env))
                (root / "signoff").mkdir()
                shutil.copy(REPO / "signoff" / "klt-version", root / "signoff")
                citation = {"file": "sim/signoff-sim-envelope.json", "content_hash": env["provenance"]["input"]["content_hash"]}
                (root / "signoff" / "block-manifest.json").write_text(
                    json.dumps({"block": "gf180-sram", "kind": "analog", "evidence": {"5": citation}}))
                report = json.loads(signoff_grader.grade(pinned_klt(), root))
                item = next(i for i in report["items"] if i["id"] == 5)
                self.assertEqual((item["status"], item["reason"]), expected, item)


if __name__ == "__main__":
    unittest.main()
