#!/usr/bin/env python3
"""Tests for the minted sim envelope's rollup over incomplete corner records
(issue #647), its single read of each selected record (#675, #729), and for
the one binding-corner selector it shares with measurements/generate_report.py.

No ngspice, no PDK, no fleet. Every record below is a synthetic fixture
written into a scratch tree -- nothing here is physical evidence and no
fixture value may be quoted as a measurement -- so the append-only records
under sim/*/records/ stay intact. What is under test is the minting
CONTRACT:

  - render_signoff_table.binding_corner() takes the minimum of a bounded
    family / the maximum of a record-only one over the ratified corner
    order, keeps the first corner on a tie, and returns None when nothing
    was measured;
  - a measured bounded value's verdict, at the per-corner entry and at the
    family rollup, is the one shared verdict_threshold() lowercased
    (#824): positive passes, zero and negative fail, and a missing value
    is the envelope's own error -- it never reaches the shared verdict;
  - the envelope CLI mints its documented error envelope for one OPEN
    corner and for a whole-OPEN family, bounded and record-only alike: the
    OPEN rows stay, they drive `status: error`, the binding case comes from
    the measured corners and is omitted only when the family has none;
  - the characterization report's worst-case rows bind at the same corner
    as the envelope;
  - each selected record is opened once, by the claim selector that reads
    it to recognize its Claim line, and the values, the per-record digests
    and the aggregate pin all come from that one buffer: a record replaced
    under the generator afterwards cannot split them, and the digests are
    over the bytes as written -- CRLF line endings included, with a newer
    record whose Claim does not match beside the selected one;
  - complete evidence is byte-identical to the committed envelope;
  - the pinned released `klt signoff` grades the errored envelope `unmet`
    for T1 item 5 while the same fixture's complete envelope is `met`
    (those cases need the pinned klt on PATH, as CI's harness job installs
    it; they skip without it rather than passing).

Run: python3 sim/lib/test_mint_sim_envelope.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent
REPO = LIB.parents[1]
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(REPO / "measurements"))
sys.path.insert(0, str(REPO / "scripts" / "ci"))

import generate_report  # noqa: E402
import mint_sim_envelope as mse  # noqa: E402
import render_signoff_table as rst  # noqa: E402
import signoff_grader  # noqa: E402

MINTER = LIB / "mint_sim_envelope.py"
COMMITTED_ENVELOPE = REPO / "sim" / "signoff-sim-envelope.json"
#: The Path readers the generator reaches a selected record through,
#: unpatched.
READ_BYTES, READ_TEXT = Path.read_bytes, Path.read_text
#: The shared claim selector, unpatched: the envelope resolves it through
#: render_signoff_table.load_evidence(), so the wrapper below replaces it
#: there and must call this copy rather than the module attribute.
SELECT_CLAIMS = rst.latest_records_for_claims
#: One record id per family in RECORD_CLAIMS order -- distinct even for the
#: two access-time families, which share one records directory.
RECORD_IDS = {
    family: f"20990101-{i:06d}-0000000" for i, family in enumerate(rst.RECORD_CLAIMS)
}
#: A record with a later id in each family's records dir, whose Claim
#: matches no family: the latest record in the directory is never the one
#: selected.
NEWER_IDS = {
    family: f"20990102-{i:06d}-0000000" for i, family in enumerate(rst.RECORD_CLAIMS)
}
FIRST, LAST = rst.CORNER_ORDER[0], rst.CORNER_ORDER[-1]
N = len(rst.CORNER_ORDER)
ALL_OPEN = dict.fromkeys(rst.CORNER_ORDER, None)


def value(family: str, index: int) -> float:
    """The fixture value for the index-th ratified corner: positive and
    strictly increasing, so a bounded family binds at the first corner and a
    record-only one at the last."""
    return float(index + 1) if family in rst.BOUNDED_FAMILIES else 1e-9 * (index + 1)


def record_text(family: str, values: dict[str, float | None]) -> str:
    """One family's record in the committed per-corner Result-row format."""
    _sub, claim, key, _unit = rst.RECORD_CLAIMS[family]
    rows = [
        f"  - **{corner}**: "
        + (
            f"RESULT: {key} = {values[corner]!r};"
            if values[corner] is not None
            else "OPEN (no valid RESULT line)"
        )
        for corner in rst.CORNER_ORDER
    ]
    return "\n".join(
        [
            f"# Record {RECORD_IDS[family]}",
            "",
            f"- **Claim**: spec/sram.md Characterization -- {claim}",
            "- **Result**:",
            *rows,
            "- **Overall**: synthetic test fixture",
        ]
    ) + "\n"


Overrides = dict[str, dict[str, float | None]]


def build_tree(root: Path, overrides: Overrides | None = None) -> None:
    """Write the five families' records under root/sim: every ratified corner
    carries value(family, index) unless `overrides[family]` names it."""
    for family, (sub, _claim, _key, _unit) in rst.RECORD_CLAIMS.items():
        values = {c: value(family, i) for i, c in enumerate(rst.CORNER_ORDER)}
        values.update((overrides or {}).get(family, {}))
        path = root / "sim" / sub / f"{RECORD_IDS[family]}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(record_text(family, values))


def rewrite_as_crlf_with_a_newer_nonmatching_record(root: Path) -> list[bytes]:
    """Rewrite every family's record with CRLF line endings and write into
    its records dir a record with a later id whose Claim matches no
    family, so the selected record is neither the newest in its directory
    nor LF-terminated. Returns the CRLF bytes in RECORD_CLAIMS order."""
    raw = []
    for family, (sub, claim, _key, _unit) in rst.RECORD_CLAIMS.items():
        path = root / "sim" / sub / f"{RECORD_IDS[family]}.md"
        data = path.read_bytes().replace(b"\n", b"\r\n")
        path.write_bytes(data)
        raw.append(data)
        values = {c: value(family, i) for i, c in enumerate(rst.CORNER_ORDER)}
        newer = record_text(family, values).replace(
            f"- **Claim**: spec/sram.md Characterization -- {claim}",
            "- **Claim**: spec/sram.md Characterization -- no such measurement",
        )
        (root / "sim" / sub / f"{NEWER_IDS[family]}.md").write_bytes(newer.encode())
    return raw


def mint(root: Path) -> dict:
    """Run the minter CLI over `root` and parse the envelope it prints."""
    run = subprocess.run(
        [sys.executable, str(MINTER), str(root)],
        capture_output=True,
        text=True,
        check=False,
    )
    if run.returncode != 0:
        raise AssertionError(f"minter exited {run.returncode}:\n{run.stderr}")
    return json.loads(run.stdout)


def pinned_klt() -> str | None:
    """The `klt` on PATH when it is the pinned released grader, else None."""
    klt = shutil.which("klt")
    if klt is None:
        return None
    try:
        signoff_grader.assert_release(klt, signoff_grader.pinned_version(REPO))
    except (signoff_grader.GraderError, OSError, ValueError):
        return None
    return klt


PINNED_KLT = pinned_klt()


def measurement(envelope: dict, family: str) -> dict:
    key = rst.RECORD_CLAIMS[family][2]
    return next(m for m in envelope["measurements"] if m["name"] == key)


def binding_id(envelope: dict, family: str) -> str | None:
    case = measurement(envelope, family).get(
        "worst_case" if family in rst.BOUNDED_FAMILIES else "slowest_case"
    )
    return None if case is None else case["corner_id"]


def transcribed(envelope: dict) -> dict:
    """The envelope without its two digests, which follow the record bytes
    alone: everything transcribed from the records."""
    stripped = json.loads(json.dumps(envelope))
    for record in stripped["mint"]["recorded_from"]:
        del record["sha256"]
    del stripped["provenance"]["input"]["content_hash"]
    return stripped


class MeasuredValuesTest(unittest.TestCase):
    def test_open_result_and_missing_key_read_as_none(self):
        parsed = {
            FIRST: {"read_snm_v": 0.25, "read_snm_lobe_low_v": 0.3},
            LAST: "OPEN",
            rst.CORNER_ORDER[1]: {"read_snm_lobe_low_v": 0.4},
        }
        self.assertEqual(
            rst.measured_values(parsed, "read_snm_v"),
            {FIRST: 0.25, LAST: None, rst.CORNER_ORDER[1]: None},
        )


class BindingCornerTest(unittest.TestCase):
    def test_bounded_family_binds_at_its_minimum_and_record_only_at_its_maximum(self):
        values = dict.fromkeys(rst.CORNER_ORDER, 1.0)
        values[FIRST], values[LAST] = 3.0, 2.0
        self.assertEqual(rst.binding_corner(values, True), (rst.CORNER_ORDER[1], 1.0))
        self.assertEqual(rst.binding_corner(values, False), (FIRST, 3.0))

    def test_equal_values_keep_the_first_ratified_corner(self):
        for bounded in (True, False):
            with self.subTest(bounded=bounded):
                self.assertEqual(
                    rst.binding_corner(dict.fromkeys(rst.CORNER_ORDER, 0.5), bounded),
                    (FIRST, 0.5),
                )

    def test_unmeasured_and_unratified_corners_are_not_candidates(self):
        values = dict.fromkeys(rst.CORNER_ORDER, None)
        values[rst.CORNER_ORDER[5]] = 0.25
        values["zz_25c_3.30v"] = 0.01
        values["zz_125c_5.00v"] = 9.0
        for bounded in (True, False):
            with self.subTest(bounded=bounded):
                self.assertEqual(
                    rst.binding_corner(values, bounded), (rst.CORNER_ORDER[5], 0.25)
                )

    def test_nothing_measured_returns_none(self):
        for name, empty in (("no corners", {}), ("every corner OPEN", ALL_OPEN)):
            for bounded in (True, False):
                with self.subTest(values=name, bounded=bounded):
                    self.assertIsNone(rst.binding_corner(empty, bounded))


class ScratchTree(unittest.TestCase):
    def tree(self, **overrides: dict[str, float | None]) -> tuple[Path, dict]:
        root = Path(tempfile.mkdtemp(prefix="issue647-")).resolve()
        self.addCleanup(shutil.rmtree, root, True)
        build_tree(root, overrides)
        return root, mint(root)

    def corner_entry(self, envelope: dict, corner: str, family: str) -> tuple[str, dict]:
        key = rst.RECORD_CLAIMS[family][2]
        row = next(c for c in envelope["corners"] if c["corner_id"] == corner)
        entry = next(m for m in row["measurements"] if m["name"] == key)
        return row["status"], entry

    def assert_open_row_kept(self, envelope: dict, corner: str, family: str) -> None:
        key, unit = rst.RECORD_CLAIMS[family][2], rst.RECORD_CLAIMS[family][3]
        self.assertEqual((envelope["status"], envelope["errored"]), ("error", 1))
        self.assertEqual(
            self.corner_entry(envelope, corner, family),
            ("error", {"name": key, "unit": unit, "value": None, "status": "error"}),
        )
        self.assertEqual(measurement(envelope, family)["status"], "error")


class ErroredEnvelopeTest(ScratchTree):
    def test_two_open_measurements_at_one_corner_reduce_passed_by_one(self):
        _root, env = self.tree(**{"read-snm": {FIRST: None}, "hold-snm": {FIRST: None}})
        self.assertEqual((env["passed"], env["errored"]), (N - 1, 2))
        metrics = env["metrics"]
        self.assertEqual(metrics["sim__corner__passed_count"], N - 1)
        self.assertEqual(metrics["sim__corner__errored_count"], 2)

    def test_one_open_bounded_corner_keeps_the_row_and_moves_the_binding_case(self):
        for family in sorted(rst.BOUNDED_FAMILIES):
            with self.subTest(family=family):
                _root, env = self.tree(**{family: {FIRST: None}})
                self.assert_open_row_kept(env, FIRST, family)
                m = measurement(env, family)
                self.assertEqual(m["limits"], {"min": 0.0})
                self.assertEqual(
                    m["worst_case"],
                    {
                        "corner_id": rst.CORNER_ORDER[1],
                        "value": value(family, 1),
                        "margin": value(family, 1),
                    },
                )
                for other in rst.RECORD_CLAIMS:
                    if other != family:
                        self.assertEqual(
                            binding_id(env, other),
                            FIRST if other in rst.BOUNDED_FAMILIES else LAST,
                        )

    def test_whole_open_bounded_family_omits_its_binding_case(self):
        for family in sorted(rst.BOUNDED_FAMILIES):
            with self.subTest(family=family):
                _root, env = self.tree(**{family: ALL_OPEN})
                key, unit = rst.RECORD_CLAIMS[family][2], rst.RECORD_CLAIMS[family][3]
                self.assertEqual((env["status"], env["errored"]), ("error", N))
                self.assertEqual(
                    measurement(env, family),
                    {"name": key, "unit": unit, "limits": {"min": 0.0}, "status": "error"},
                )

    def test_one_open_access_corner_keeps_the_row_and_moves_the_binding_case(self):
        for family in sorted(rst.RECORD_ONLY_FAMILIES):
            with self.subTest(family=family):
                _root, env = self.tree(**{family: {LAST: None}})
                self.assert_open_row_kept(env, LAST, family)
                self.assertEqual(
                    measurement(env, family)["slowest_case"],
                    {"corner_id": rst.CORNER_ORDER[-2], "value": value(family, N - 2)},
                )

    def test_whole_open_access_family_omits_its_binding_case(self):
        for family in sorted(rst.RECORD_ONLY_FAMILIES):
            with self.subTest(family=family):
                _root, env = self.tree(**{family: ALL_OPEN})
                m = measurement(env, family)
                self.assertEqual((env["status"], env["errored"]), ("error", N))
                self.assertEqual(m["status"], "error")
                self.assertNotIn("slowest_case", m)
                self.assertIn("note", m)

    def test_open_corner_that_was_not_binding_leaves_the_binding_case_alone(self):
        _root, env = self.tree(
            **{
                "read-snm": {rst.CORNER_ORDER[9]: None},
                "read-access": {rst.CORNER_ORDER[9]: None},
            }
        )
        self.assertEqual(binding_id(env, "read-snm"), FIRST)
        self.assertEqual(binding_id(env, "read-access"), LAST)

    def test_equal_values_bind_at_the_first_measured_ratified_corner(self):
        _root, env = self.tree(
            **{
                "read-snm": {**dict.fromkeys(rst.CORNER_ORDER, 0.5), FIRST: None},
                "read-access": {**dict.fromkeys(rst.CORNER_ORDER, 2e-10), FIRST: None},
            }
        )
        self.assertEqual(
            measurement(env, "read-snm")["worst_case"],
            {"corner_id": rst.CORNER_ORDER[1], "value": 0.5, "margin": 0.5},
        )
        self.assertEqual(
            measurement(env, "read-access")["slowest_case"],
            {"corner_id": rst.CORNER_ORDER[1], "value": 2e-10},
        )


class MeasuredBoundedVerdictTest(ScratchTree):
    """A measured bounded value's verdict, at the per-corner entry and at
    the family rollup, is the ratified strictly-positive rule the signoff
    summary and the characterization report apply too (#824): positive
    passes, zero and negative fail, and a missing value is an error at
    every level."""

    def test_value_passes_only_when_strictly_positive(self):
        for case, (recorded, status) in (
            ("positive", (0.25, "pass")),
            ("zero", (0.0, "fail")),
            ("negative", (-0.25, "fail")),
        ):
            for family in sorted(rst.BOUNDED_FAMILIES):
                with self.subTest(case=case, family=family):
                    _root, env = self.tree(**{family: {FIRST: recorded}})
                    key = rst.RECORD_CLAIMS[family][2]
                    unit = rst.RECORD_CLAIMS[family][3]
                    self.assertEqual(rst.verdict_threshold(recorded), status.upper())
                    self.assertEqual(
                        self.corner_entry(env, FIRST, family),
                        (
                            status,
                            {
                                "name": key,
                                "unit": unit,
                                "value": recorded,
                                "status": status,
                                "margin": recorded,
                            },
                        ),
                    )
                    m = measurement(env, family)
                    self.assertEqual(m["limits"], {"min": 0.0})
                    self.assertEqual(m["status"], status)
                    self.assertEqual(
                        m["worst_case"],
                        {"corner_id": FIRST, "value": recorded, "margin": recorded},
                    )
                    failed = int(status == "fail")
                    self.assertEqual(
                        (env["status"], env["passed"], env["failed"], env["errored"]),
                        (status, N - failed, failed, 0),
                    )
                    for other in rst.BOUNDED_FAMILIES - {family}:
                        self.assertEqual(measurement(env, other)["status"], "pass")

    def test_missing_value_is_an_error_at_every_level(self):
        for family in sorted(rst.BOUNDED_FAMILIES):
            with self.subTest(family=family):
                _root, env = self.tree(**{family: {FIRST: None}})
                self.assert_open_row_kept(env, FIRST, family)


class VerdictComesFromTheSharedVerdict(ScratchTree):
    """Both JSON call sites -- the per-corner entry and the family rollup
    -- take a measured bounded value's verdict from the one
    `render_signoff_table.verdict_threshold()`, lowercased for the envelope
    (#824). The minter used to repeat the comparison in its own
    `bounded_status()`, so the rule lived in two places and one edit to it
    could verdict the same evidence differently in the Markdown rollups and
    the JSON: under a shared verdict that passes only values above 5 V, the
    envelope must say so -- each corner by its own value, each family by
    its binding value."""

    def mint_under(self, root: Path, verdict) -> tuple[dict, list[float | None]]:
        """main() in-process over `root`, with the shared verdict the minter
        resolves replaced by `verdict`. Returns the envelope and every value
        the minter handed the verdict."""
        seen: list[float | None] = []

        def recording(value: float | None) -> str:
            seen.append(value)
            return verdict(value)

        out = io.StringIO()
        with (
            mock.patch.object(mse, "verdict_threshold", recording),
            mock.patch.object(sys, "argv", [str(MINTER), str(root)]),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(mse.main(), 0)
        return json.loads(out.getvalue()), seen

    def test_both_call_sites_follow_the_shared_verdict(self):
        def above_five_volts(value: float | None) -> str:
            return "PASS" if value > 5 else "FAIL"

        root, _env = self.tree()
        env, seen = self.mint_under(root, above_five_volts)
        self.assertNotIn(None, seen)
        self.assertEqual(
            [row["status"] for row in env["corners"]],
            ["fail"] * 5 + ["pass"] * (N - 5),
        )
        for family in rst.BOUNDED_FAMILIES:
            self.assertEqual(measurement(env, family)["status"], "fail")
        self.assertEqual(
            (env["status"], env["passed"], env["failed"], env["errored"]),
            ("fail", N - 5, 5, 0),
        )

    def test_a_missing_measurement_never_reaches_the_verdict(self):
        root, _env = self.tree(**{"read-snm": {FIRST: None}})
        env, seen = self.mint_under(root, lambda value: "FAIL")
        self.assertNotIn(None, seen)
        self.assert_open_row_kept(env, FIRST, "read-snm")


class CompleteEvidenceTest(unittest.TestCase):
    def test_committed_envelope_is_reproduced_byte_for_byte(self):
        run = subprocess.run(
            [sys.executable, str(MINTER), str(REPO)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, COMMITTED_ENVELOPE.read_text())


class ReadsEachSelectedRecordOnce(ScratchTree):
    """Each selected record is opened once, by the claim selector while it
    scans for the record's Claim line, and the values, the per-record
    digests and the aggregate pin all come from that one buffer (#675,
    #729): the selector used to hand back a bare path and the generator
    reopened it, so a record replaced between the two could pass the Claim
    check as one version and be transcribed and hashed as another, with no
    error and nothing for the byte-identity gate to see."""

    def mint_counting_opens(
        self, root: Path
    ) -> tuple[dict, list[tuple[rst.SelectedRecord, dict[Path, int]]], dict[Path, int]]:
        """main() in-process over `root`, with the claim selector -- the one
        the shared load_evidence() resolves in render_signoff_table --
        wrapped to mark each selection and every open of a record counted
        by phase: per selection, the opens while it ran, and `after`, the
        opens outside any selection. A record opened outside a selection is
        served a superseding version of itself (its first RESULT value
        changed, so both a parse of it and a digest of it differ). Returns
        the envelope, the selections in RECORD_CLAIMS order as the selector
        returned them, each with its opens, and `after`."""
        selections: list[tuple[rst.SelectedRecord, dict[Path, int]]] = []
        after: dict[Path, int] = {}
        opened: dict[Path, int] | None = None

        def select(records_dir: Path, claims: list[str]):
            nonlocal opened
            opened = {}
            try:
                records = SELECT_CLAIMS(records_dir, claims)
                selections.extend((records[claim], opened) for claim in claims)
                return records
            finally:
                opened = None

        def superseded(data: bytes) -> bytes:
            return re.sub(
                rb"(RESULT: \w+ = )[-+0-9.eE]+", rb"\g<1>999.0", data, count=1
            )

        def reader(read, as_text: bool):
            def wrapped(self: Path):
                if opened is not None:
                    opened[self] = opened.get(self, 0) + 1
                    return read(self)
                after[self] = after.get(self, 0) + 1
                data = superseded(READ_BYTES(self))
                return data.decode() if as_text else data

            return wrapped

        out = io.StringIO()
        with (
            mock.patch.object(rst, "latest_records_for_claims", select),
            mock.patch.object(Path, "read_bytes", reader(READ_BYTES, False)),
            mock.patch.object(Path, "read_text", reader(READ_TEXT, True)),
            mock.patch.object(sys, "argv", [str(MINTER), str(root)]),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(mse.main(), 0)
        return json.loads(out.getvalue()), selections, after

    def test_no_record_is_opened_outside_a_claim_selection(self):
        root, _env = self.tree()
        _env, selections, after = self.mint_counting_opens(root)
        self.assertEqual(len(selections), len(rst.RECORD_CLAIMS))
        self.assertEqual(after, {})

    def test_each_chosen_record_is_opened_once_by_its_selection(self):
        root, _env = self.tree()
        _env, selections, _after = self.mint_counting_opens(root)
        self.assertEqual(
            [(record.path.name, opened[record.path]) for record, opened in selections],
            [(f"{RECORD_IDS[family]}.md", 1) for family in rst.RECORD_CLAIMS],
        )

    def test_values_and_both_digests_come_from_the_selections_buffer(self):
        root, plain = self.tree()
        env, selections, _after = self.mint_counting_opens(root)
        first = [record.data for record, _opened in selections]
        self.assertEqual(
            [r["sha256"] for r in env["mint"]["recorded_from"]],
            [hashlib.sha256(data).hexdigest() for data in first],
        )
        self.assertEqual(
            env["provenance"]["input"]["content_hash"],
            "sha256:" + hashlib.sha256(b"".join(first)).hexdigest(),
        )
        self.assertEqual(env, plain)

    def test_a_crlf_record_is_selected_over_a_newer_nonmatching_one(self):
        """With a newer record whose Claim does not match beside it, the
        matching CRLF record is selected -- opened once, by its selection --
        with its bytes as written, and both digests are over those bytes."""
        root, lf = self.tree()
        raw = rewrite_as_crlf_with_a_newer_nonmatching_record(root)
        env, selections, after = self.mint_counting_opens(root)
        self.assertEqual(
            [(record.path.name, opened[record.path]) for record, opened in selections],
            [(f"{RECORD_IDS[family]}.md", 1) for family in rst.RECORD_CLAIMS],
        )
        self.assertEqual([record.data for record, _opened in selections], raw)
        self.assertTrue(all(b"\r\n" in data for data in raw))
        self.assertEqual(after, {})
        self.assertEqual(
            [r["sha256"] for r in env["mint"]["recorded_from"]],
            [hashlib.sha256(data).hexdigest() for data in raw],
        )
        self.assertEqual(
            env["provenance"]["input"]["content_hash"],
            "sha256:" + hashlib.sha256(b"".join(raw)).hexdigest(),
        )
        self.assertEqual(transcribed(env), transcribed(lf))


class HashesTheBytesAsWritten(ScratchTree):
    """Both digests are over the record bytes as written -- CRLF line
    endings included -- concatenated in RECORD_CLAIMS order, and the line
    endings change no transcribed value (#675)."""

    def test_crlf_records_hash_as_written_and_mint_the_same_values(self):
        root, lf = self.tree()
        raw = []
        for family, (sub, _claim, _key, _unit) in rst.RECORD_CLAIMS.items():
            path = root / "sim" / sub / f"{RECORD_IDS[family]}.md"
            data = path.read_bytes().replace(b"\n", b"\r\n")
            path.write_bytes(data)
            raw.append(data)
        crlf = mint(root)
        self.assertEqual(
            [r["sha256"] for r in crlf["mint"]["recorded_from"]],
            [hashlib.sha256(data).hexdigest() for data in raw],
        )
        self.assertEqual(
            crlf["provenance"]["input"]["content_hash"],
            "sha256:" + hashlib.sha256(b"".join(raw)).hexdigest(),
        )
        self.assertEqual(transcribed(crlf), transcribed(lf))


class ReportAndEnvelopeBindTogether(ScratchTree):
    BINDING_CORNER_OPEN = {
        **{f: {FIRST: None} for f in rst.BOUNDED_FAMILIES},
        **{f: {LAST: None} for f in rst.RECORD_ONLY_FAMILIES},
    }
    CASES = {
        "complete": {},
        "one open corner per family": {
            f: {rst.CORNER_ORDER[i]: None} for i, f in enumerate(rst.RECORD_CLAIMS)
        },
        "binding corner open": BINDING_CORNER_OPEN,
        "ties": {f: dict.fromkeys(rst.CORNER_ORDER, 0.5) for f in rst.RECORD_CLAIMS},
        "whole families open": {"read-snm": ALL_OPEN, "read-access": ALL_OPEN},
    }

    def rows(self, root: Path) -> dict[str, dict]:
        return {
            row["measurement"]: row
            for row in generate_report.worst_case_rows(rst.load_evidence(root))
        }

    def test_worst_case_rows_name_the_envelopes_binding_corner(self):
        for name, overrides in self.CASES.items():
            with self.subTest(case=name):
                root, env = self.tree(**overrides)
                rows = self.rows(root)
                for family, label in generate_report.WORST_CASE_ROWS.items():
                    self.assertEqual(rows[label]["corner"], binding_id(env, family) or "--")

    def test_worst_case_rows_bind_where_the_fixture_says(self):
        root, _env = self.tree()
        for family, label in generate_report.WORST_CASE_ROWS.items():
            expected = FIRST if family in rst.BOUNDED_FAMILIES else LAST
            self.assertEqual(self.rows(root)[label]["corner"], expected)
        root, _env = self.tree(**self.BINDING_CORNER_OPEN)
        for family, label in generate_report.WORST_CASE_ROWS.items():
            expected = rst.CORNER_ORDER[1 if family in rst.BOUNDED_FAMILIES else -2]
            self.assertEqual(self.rows(root)[label]["corner"], expected)
        root, _env = self.tree(**{"read-snm": ALL_OPEN})
        row = self.rows(root)[generate_report.WORST_CASE_ROWS["read-snm"]]
        self.assertEqual((row["corner"], row["value"], row["verdict"]), ("--", "--", "OPEN"))


@unittest.skipUnless(
    PINNED_KLT, "needs the pinned released klt (signoff/klt-version) on PATH"
)
class PinnedSignoffGradesTheErroredEnvelopeUnmet(ScratchTree):
    def grade_item_5(self, **overrides: dict[str, float | None]) -> dict:
        root, envelope = self.tree(**overrides)
        (root / "sim" / "signoff-sim-envelope.json").write_text(
            json.dumps(envelope, indent=2) + "\n"
        )
        (root / "signoff").mkdir()
        shutil.copy(REPO / "signoff" / "klt-version", root / "signoff" / "klt-version")
        (root / "signoff" / "block-manifest.json").write_text(
            json.dumps(
                {
                    "block": "gf180-sram",
                    "kind": "analog",
                    "evidence": {
                        "5": {
                            "file": "sim/signoff-sim-envelope.json",
                            "content_hash": envelope["provenance"]["input"]["content_hash"],
                        }
                    },
                },
                indent=2,
            )
            + "\n"
        )
        report = json.loads(signoff_grader.grade(PINNED_KLT, root))
        return next(item for item in report["items"] if item["id"] == 5)

    def test_complete_fixture_is_met_and_the_errored_envelopes_are_unmet(self):
        control = self.grade_item_5()
        self.assertEqual(
            (control["status"], control["reason"], control["citation"]["check_status"]),
            ("met", None, "pass"),
            control,
        )
        for name, overrides in (
            ("one open bounded corner", {"read-snm": {FIRST: None}}),
            ("whole access family open", {"read-access": ALL_OPEN}),
        ):
            with self.subTest(case=name):
                item = self.grade_item_5(**overrides)
                # `check_failed`, not a stale-pin reason: the manifest cites
                # the errored envelope's own provenance hash.
                self.assertEqual((item["status"], item["reason"]), ("unmet", "check_failed"), item)


if __name__ == "__main__":
    unittest.main()
