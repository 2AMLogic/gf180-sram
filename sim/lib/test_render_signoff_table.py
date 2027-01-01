#!/usr/bin/env python3
"""Lockstep tests for render_signoff_table's per-corner table (#488), the
text entry point of its record parser (#675), and its claim selector
returning the bytes it read (#729).

No ngspice, no PDK, no fleet: each test renders the real committed records
with a synthetic sixth RECORD_CLAIMS family patched in, or parses a
synthetic record written into a scratch directory.

Why these tests exist. #487 drove render()'s per-corner table *body* from
RECORD_CLAIMS, but the header row and its `|---|` separator were still
hardcoded 12-column text and the "Source records" / "Aggregate" loops
still iterated FAMILY_LABELS. A sixth family therefore rendered 14-cell
body rows under a 12-column header -- a malformed Markdown table, not an
error -- and a family with no FAMILY_LABELS entry was silently dropped
from two sections. The CI byte-identity gate cannot see either: a
regenerated artifact is always "in sync" with its own generator. These
tests make the invariant mechanical.

Run: python3 sim/lib/test_render_signoff_table.py
"""
from __future__ import annotations

import math
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(LIB))

import render_signoff_table as rst  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

REPO = find_repo_root(Path(__file__))

# The synthetic sixth family, bound to read SNM's committed record so
# render() resolves it from real evidence with nothing stubbed on disk.
SIXTH = "read-snm-dup"
SIXTH_LABEL = "Read SNM (again)"

# A synthetic read-SNM record for the parser's text entry point, and what
# it parses to: one measured corner, one carrying two keys, one OPEN.
A, B, C = rst.CORNER_ORDER[0], rst.CORNER_ORDER[1], rst.CORNER_ORDER[2]
RECORD_TEXT = (
    "# Record 20990101-000000-0000000\n"
    "\n"
    "- **Claim**: spec/sram.md Characterization -- read SNM\n"
    "- **Result**:\n"
    f"  - **{A}**: RESULT: read_snm_v = 0.25;\n"
    f"  - **{B}**: RESULT: read_snm_v = 0.2; RESULT: read_snm_lobe_low_v = 0.3;\n"
    f"  - **{C}**: OPEN (no valid RESULT line)\n"
    "- **Overall**: synthetic test fixture\n"
)
RECORD_PARSED = {
    A: {"read_snm_v": 0.25},
    B: {"read_snm_v": 0.2, "read_snm_lobe_low_v": 0.3},
    C: "OPEN",
}


def render_with(with_label: bool = True) -> str:
    """render() over the committed records with SIXTH appended to
    RECORD_CLAIMS. Its label, when present, is placed *first* in
    FAMILY_LABELS, so a section that iterates FAMILY_LABELS puts the sixth
    family first while one that iterates RECORD_CLAIMS puts it last."""
    claims = {**rst.RECORD_CLAIMS, SIXTH: rst.RECORD_CLAIMS["read-snm"]}
    labels = dict(rst.FAMILY_LABELS)
    if with_label:
        labels = {SIXTH: SIXTH_LABEL, **labels}
    with mock.patch.object(rst, "RECORD_CLAIMS", claims), \
            mock.patch.object(rst, "FAMILY_LABELS", labels):
        return rst.render(REPO)


def section(text: str, heading: str) -> list[str]:
    """The lines between `## <heading>` and the next `## ` heading."""
    return text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0].splitlines()


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip("|").split("|")]


def bullets(text: str, heading: str) -> list[str]:
    return [ln for ln in section(text, heading) if ln.startswith("- ")]


class PerCornerTableFollowsRecordClaimsTest(unittest.TestCase):
    """Header, `|---|` separator and body rows are one table: same width,
    columns in RECORD_CLAIMS order, each `<label> (<unit>)` then `Verdict`."""

    def setUp(self):
        table = [cells(ln) for ln in section(render_with(), "Per-corner results")
                 if ln.startswith("|")]
        self.header, self.separator, *self.body = table
        self.width = 2 + 2 * (len(rst.RECORD_CLAIMS) + 1)

    def test_header_separator_and_every_body_row_have_the_same_width(self):
        self.assertEqual(len(self.header), self.width)
        self.assertEqual(self.separator, ["---"] * self.width)
        self.assertTrue(self.body, "no per-corner rows rendered")
        for row in self.body:
            self.assertEqual(len(row), self.width, row)

    def test_header_columns_are_the_record_claims_families_with_their_units(self):
        self.assertEqual(self.header[0], "Corner")
        self.assertEqual(self.header[-1], "Row overall (SNM + margin + access times)")
        labels = self.header[1:-1:2]
        verdicts = self.header[2:-1:2]
        self.assertEqual(verdicts, ["Verdict"] * (len(rst.RECORD_CLAIMS) + 1))
        self.assertEqual(
            labels,
            [
                "Read SNM (V)",
                "Hold SNM (V)",
                "Write margin (V)",
                "Single-bitcell read access time (s)",
                "Single-bitcell write access time (s)",
                "Read SNM (again) (V)",
            ],
        )

    def test_body_rows_carry_the_sixth_familys_record(self):
        for row in self.body:
            self.assertEqual(row[-1], "PASS", row)
            self.assertEqual(row[11], row[1], row)
            self.assertEqual(row[12], "RECORDED", row)


class SectionsFollowRecordClaimsTest(unittest.TestCase):
    """Source records and Aggregate iterate RECORD_CLAIMS and index
    FAMILY_LABELS[family] -- never iterate the label table itself."""

    def test_source_records_and_aggregate_list_every_family_in_record_claims_order(self):
        text = render_with()
        for heading in ("Source records", "Aggregate"):
            with self.subTest(heading=heading):
                lines = bullets(text, heading)
                self.assertEqual(len(lines), len(rst.RECORD_CLAIMS) + 1)
                self.assertTrue(lines[0].startswith("- Read SNM: "), lines[0])
                self.assertTrue(lines[-1].startswith(f"- {SIXTH_LABEL}: "), lines[-1])

    def test_family_without_a_label_is_a_loud_keyerror(self):
        with self.assertRaises(KeyError) as cm:
            render_with(with_label=False)
        self.assertEqual(cm.exception.args, (SIXTH,))


class AggregateVerdictTest(unittest.TestCase):
    def test_aggregate_and_footnote_use_the_first_ratified_minimum(self):
        records, values = rst.load_evidence(REPO)
        values["read-snm"] = {"off-matrix": 0.25}
        values["write-margin"] = {"off-matrix": -1.0, C: 0.0, B: -0.0, A: None}
        text = rst.render(REPO, rst.CornerEvidence(records, values))
        total = len(rst.CORNER_ORDER)
        aggregate = bullets(text, "Aggregate")
        self.assertIn(f"- Read SNM: 0/{total} PASS (min n/a V)", aggregate)
        self.assertIn(f"- Write margin: 0/{total} PASS (min -0.000000 V)", aggregate)
        self.assertIn(f"The smallest margin in the table, -0.000000 V at `{B}`", text)

    def test_signoff_requires_both_access_times_and_passing_margins(self):
        total = len(rst.CORNER_ORDER)
        records = rst.load_evidence(REPO).records
        for changes, expected, overall in (
            ({}, {}, "PASS"),
            ({"read-access": 0.0, "write-access": 0.0}, {}, "PASS"),
            ({"read-access": None}, {"read-access": "OPEN"}, "FAIL"),
            ({"write-access": None}, {"write-access": "OPEN"}, "FAIL"),
            (
                {"read-access": None, "write-access": None},
                {"read-access": "OPEN", "write-access": "OPEN"},
                "FAIL",
            ),
            ({"read-snm": None}, {"read-snm": "OPEN"}, "FAIL"),
            ({"read-snm": rst.BOUNDED_LIMIT_MIN}, {"read-snm": "FAIL"}, "FAIL"),
        ):
            with self.subTest(changes=changes):
                values = {
                    family: dict.fromkeys(rst.CORNER_ORDER, 1.0)
                    for family in rst.RECORD_CLAIMS
                }
                for family, value in changes.items():
                    values[family][A] = value
                text = rst.render(REPO, rst.CornerEvidence(records, values))
                table = [
                    cells(line) for line in section(text, "Per-corner results")
                    if line.startswith("|")
                ]
                rows = table[2:]
                self.assertEqual(len(rows), total)
                self.assertEqual(rows[0][0], A)
                self.assertEqual(rows[0][-1], overall)
                self.assertTrue(all(row[-1] == "PASS" for row in rows[1:]))

                aggregate = "\n".join(section(text, "Aggregate"))
                for family, verdict in zip(rst.RECORD_CLAIMS, rows[0][2:-1:2]):
                    success = "PASS" if family in rst.BOUNDED_FAMILIES else "RECORDED"
                    self.assertEqual(verdict, expected.get(family, success))
                    count = total - int(family in expected)
                    self.assertIn(
                        f"- {rst.FAMILY_LABELS[family]}: {count}/{total} {success}", aggregate
                    )
                self.assertIn(f"all {total} corner points", aggregate)
                self.assertIn(f"definition): {overall}.**", aggregate)


class FamilyClassificationTest(unittest.TestCase):
    """#490: every RECORD_CLAIMS family is explicitly bounded or record-only,
    and every unit has a formatter."""

    def check(self, claims, bounded, record_only):
        rst.check_family_classification(claims, frozenset(bounded), frozenset(record_only))

    def test_committed_classification_is_a_partition(self):
        self.check(rst.RECORD_CLAIMS, rst.BOUNDED_FAMILIES, rst.RECORD_ONLY_FAMILIES)

    def test_unclassified_family_fails(self):
        claims = {**rst.RECORD_CLAIMS, SIXTH: rst.RECORD_CLAIMS["read-snm"]}
        with self.assertRaisesRegex(AssertionError, SIXTH):
            self.check(claims, rst.BOUNDED_FAMILIES, rst.RECORD_ONLY_FAMILIES)

    def test_family_in_both_sets_fails(self):
        with self.assertRaisesRegex(AssertionError, "read-snm"):
            self.check(rst.RECORD_CLAIMS, rst.BOUNDED_FAMILIES,
                       rst.RECORD_ONLY_FAMILIES | {"read-snm"})

    def test_unknown_unit_raises_keyerror(self):
        with self.assertRaises(KeyError):
            rst.fmt_value(1.0, "A")

    def test_committed_claim_units_have_formatters(self):
        rst.check_claim_units(rst.RECORD_CLAIMS, rst.UNIT_FORMATTERS)

    def test_claim_unit_without_formatter_fails(self):
        claims = {**rst.RECORD_CLAIMS,
                  SIXTH: (*rst.RECORD_CLAIMS["read-snm"][:3], "A")}
        with self.assertRaisesRegex(AssertionError, "'A'"):
            rst.check_claim_units(claims, rst.UNIT_FORMATTERS)

    def test_known_units_format(self):
        self.assertEqual(rst.fmt_value(0.5, "V"), "0.500000")
        self.assertEqual(rst.fmt_value(None, "A"), "--")


class VerdictThresholdTest(unittest.TestCase):
    """verdict_threshold() is the one bounded verdict the signoff summary,
    the characterization report and the minted sim envelope all apply
    (#824): strictly above BOUNDED_LIMIT_MIN passes, the limit itself and
    anything below fails, and only a missing value is OPEN."""

    def test_only_a_value_strictly_above_the_limit_passes(self):
        limit = rst.BOUNDED_LIMIT_MIN
        self.assertEqual(rst.verdict_threshold(limit + 0.25), "PASS")
        self.assertEqual(rst.verdict_threshold(math.nextafter(limit, math.inf)), "PASS")
        self.assertEqual(rst.verdict_threshold(limit), "FAIL")
        self.assertEqual(rst.verdict_threshold(limit - 0.25), "FAIL")
        self.assertEqual(rst.verdict_threshold(None), "OPEN")


class LatestRecordForClaimTest(unittest.TestCase):
    """latest_record_for_claim() returns the lexicographically latest record
    whose Claim line matches -- a newer record whose Claim does not match
    does not win -- together with the bytes it read to recognize that line
    (#729): every candidate is opened exactly once, oldest to newest, and
    the chosen record's bytes come back as written, line endings included."""

    OLDER, CRLF, NEWER = (
        "20990101-000000-0000000",
        "20990102-000000-0000000",
        "20990103-000000-0000000",
    )

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.records = Path(tmp.name)
        self.crlf_bytes = self.write(self.CRLF, RECORD_TEXT.replace("\n", "\r\n"))
        self.write(self.OLDER, RECORD_TEXT)
        self.write(self.NEWER, RECORD_TEXT.replace("-- read SNM", "-- write margin"))

    def write(self, record_id: str, text: str) -> bytes:
        data = text.encode()
        (self.records / f"{record_id}.md").write_bytes(data)
        return data

    def test_returns_the_latest_matching_record_with_the_bytes_it_read(self):
        path, data = rst.latest_record_for_claim(self.records, "read SNM")
        self.assertEqual(path, self.records / f"{self.CRLF}.md")
        self.assertEqual(data, self.crlf_bytes)

    def test_one_record_can_win_for_multiple_claim_substrings(self):
        data = self.write(self.CRLF, RECORD_TEXT + "- **Claim**: hold SNM\n")
        with mock.patch.object(rst, "decode_record", wraps=rst.decode_record) as decode:
            selected = rst.latest_records_for_claims(
                self.records, ["read SNM", "hold SNM", "SNM", "write margin"]
            )
        self.assertCountEqual(
            [call.args[0] for call in decode.call_args_list],
            [path.read_bytes() for path in self.records.glob("*.md")],
        )
        for claim in ("read SNM", "hold SNM", "SNM"):
            self.assertEqual(selected[claim], (self.records / f"{self.CRLF}.md", data))
        self.assertEqual(selected["write margin"].path, self.records / f"{self.NEWER}.md")

    def test_opens_each_candidate_once_oldest_to_newest(self):
        opens: list[str] = []
        read_bytes, read_text = Path.read_bytes, Path.read_text

        def counting(read):
            def wrapped(path: Path):
                opens.append(path.name)
                return read(path)

            return wrapped

        with mock.patch.object(Path, "read_bytes", counting(read_bytes)), \
                mock.patch.object(Path, "read_text", counting(read_text)):
            rst.latest_record_for_claim(self.records, "read SNM")
        self.assertEqual(
            opens,
            [f"{record_id}.md" for record_id in (self.OLDER, self.CRLF, self.NEWER)],
        )

    def test_a_missing_claim_exits_naming_the_directory_and_the_claim(self):
        with self.assertRaises(SystemExit) as cm:
            rst.latest_record_for_claim(self.records, "hold SNM")
        self.assertEqual(
            str(cm.exception),
            f"no record under {self.records} has a Claim containing 'hold SNM'",
        )

    def test_a_match_for_one_claim_does_not_hide_a_missing_claim(self):
        with self.assertRaises(SystemExit) as cm:
            rst.latest_records_for_claims(self.records, ["read SNM", "hold SNM"])
        self.assertEqual(
            str(cm.exception),
            f"no record under {self.records} has a Claim containing 'hold SNM'",
        )


class ParseRecordTextTest(unittest.TestCase):
    """parse_record_text() is parse_record()'s parse over text the caller
    already holds (#675): load_evidence() decodes each selected record's
    bytes once for its values -- the same bytes
    sim/lib/mint_sim_envelope.py hashes for the record's digest and the
    aggregate pin -- so the text entry point must parse what
    decode_record() makes of a record exactly as the path entry point
    parses the file, whatever its line endings."""

    def test_parses_result_rows_from_text(self):
        self.assertEqual(rst.parse_record_text(RECORD_TEXT), RECORD_PARSED)

    def test_every_line_ending_parses_the_same_from_text_and_from_the_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in (
                ("lf", RECORD_TEXT.encode()),
                ("crlf", RECORD_TEXT.replace("\n", "\r\n").encode()),
                ("cr", RECORD_TEXT.replace("\n", "\r").encode()),
            ):
                with self.subTest(line_endings=name):
                    path = Path(tmp) / f"{name}.md"
                    path.write_bytes(data)
                    self.assertEqual(rst.decode_record(data), path.read_text())
                    self.assertEqual(
                        rst.parse_record_text(rst.decode_record(data)), RECORD_PARSED
                    )
                    self.assertEqual(rst.parse_record(path), RECORD_PARSED)


class LoadEvidenceTest(unittest.TestCase):
    """load_evidence() parses each family's record from the bytes its claim
    selection read (#729). The selector used to hand back a bare path and
    the rollup reopened it through parse_record(), so a record replaced
    between the two could pass the Claim check as one version and render
    its per-corner values from another, with no error and nothing for the
    byte-identity gate to see."""

    def test_each_candidate_is_opened_once_during_selection_per_load(self):
        baseline = rst.load_evidence(REPO)
        select_claims = rst.latest_records_for_claims
        selecting = False
        lookups: list[tuple[Path, str]] = []
        opened: list[Path] = []
        reopened: list[Path] = []
        read_bytes, read_text = Path.read_bytes, Path.read_text

        def select(records_dir: Path, claims: list[str]):
            nonlocal selecting
            lookups.extend((records_dir, claim) for claim in claims)
            selecting = True
            try:
                return select_claims(records_dir, claims)
            finally:
                selecting = False

        def counting(read):
            def wrapped(path: Path):
                if selecting:
                    opened.append(path)
                elif path.suffix == ".md":
                    reopened.append(path)
                return read(path)

            return wrapped

        with (
            mock.patch.object(rst, "latest_records_for_claims", select),
            mock.patch.object(Path, "read_bytes", counting(read_bytes)),
            mock.patch.object(Path, "read_text", counting(read_text)),
        ):
            evidence = rst.load_evidence(REPO)
        expected = [
            (REPO / "sim" / sub, claim)
            for sub, claim, _metric, _unit in rst.RECORD_CLAIMS.values()
        ]
        self.assertCountEqual(lookups, expected)
        candidates = {
            path for directory, _claim in expected for path in directory.glob("*.md")
        }
        self.assertCountEqual(opened, candidates)
        self.assertEqual(reopened, [])
        self.assertEqual(evidence, baseline)

    def test_shared_directory_preserves_nonadjacent_family_order(self):
        claims = {"read-access": rst.RECORD_CLAIMS["read-access"], **rst.RECORD_CLAIMS}
        with mock.patch.object(rst, "RECORD_CLAIMS", claims):
            evidence = rst.load_evidence(REPO)
        self.assertEqual(list(evidence.records), list(claims))
        self.assertEqual(list(evidence.values), list(claims))


class WriteMarginResolutionFootnoteTest(unittest.TestCase):
    """The closing footnote states the resolution of the search the
    write-margin bench runs, and the bench is the only thing that can say
    what that is. The CI byte-identity gate cannot: a regenerated footnote
    always matches its own generator, which is how a `VDD/40` linear-scan
    description went on being rendered after the bench had moved to a
    14-step bisection (#963). So the first two tests read the bench, and
    the rest read the footnote."""

    BENCH = REPO / "sim" / "write-margin" / "testbench" / "tb_write_margin.spice"

    def test_bit_count_and_step_are_the_benchs_own(self):
        bench = self.BENCH.read_text()
        bits = re.search(r"^let wtv_bits = (\d+)$", bench, re.M)
        self.assertIsNotNone(bits, "the bench no longer declares wtv_bits")
        self.assertEqual(int(bits.group(1)), rst.WTV_BISECTION_BITS)
        self.assertIn(
            f"\nlet wtv_resolution = vddc_ctl/{2 ** rst.WTV_BISECTION_BITS}\n", bench
        )

    def test_bench_reports_what_the_footnote_says_it_reports(self):
        # "understated, never overstated" rests on the bench echoing the
        # last trial that wrote; "one step below zero" on its failure value.
        bench = self.BENCH.read_text()
        self.assertIn("\n    echo RESULT: write_trip_voltage_v = $&vw_lo\n", bench)
        self.assertIn("\nlet wtv_fail = 0 - wtv_resolution\n", bench)
        self.assertIn("\n  echo RESULT: write_trip_voltage_v = $&wtv_fail\n", bench)

    def test_states_the_bisection_step_at_the_supply_extremes(self):
        note = rst.write_margin_resolution_footnote(None)
        bits = rst.WTV_BISECTION_BITS
        self.assertIn(f"`wtv_bits = {bits}`", note)
        self.assertIn(f"`VDD/2^{bits}`", note)
        for vdd in (min(rst.VDDS, key=float), max(rst.VDDS, key=float)):
            self.assertIn(f"{float(vdd) / 2 ** bits * 1e3:.2f} mV at {vdd} V", note)
        self.assertNotIn("VDD/40", note)
        self.assertNotIn("optimistic", note)

    def test_smallest_margin_and_its_step_count_come_from_the_binding(self):
        note = rst.write_margin_resolution_footnote(("ss_-40c_2.97v", 1.33762))
        self.assertIn(
            "The smallest margin in the table, 1.337620 V at `ss_-40c_2.97v`,"
            " is about 7,379 steps.",
            note,
        )
        # The step is that corner's own supply's, not a fixed one.
        self.assertIn(
            f"about {1.0 / (3.63 / 2 ** rst.WTV_BISECTION_BITS):,.0f} steps",
            rst.write_margin_resolution_footnote(("ss_-40c_3.63v", 1.0)),
        )

    def test_a_cell_that_never_wrote_is_not_counted_in_steps(self):
        failed_margin = -(2.97 / 2 ** rst.WTV_BISECTION_BITS)
        note = rst.write_margin_resolution_footnote((A, failed_margin))
        self.assertIn(f"at `{A}`", note)
        self.assertIn("is that did-not-write value.", note)
        self.assertNotIn("steps.", note)

    def test_no_measured_margin_names_no_smallest_margin(self):
        self.assertNotIn("smallest margin", rst.write_margin_resolution_footnote(None))

    def test_render_closes_with_the_footnote_for_the_record_it_cites(self):
        values = rst.load_evidence(REPO).values["write-margin"]
        binding = rst.binding_corner(values, True)
        note = rst.write_margin_resolution_footnote(binding)
        self.assertTrue(rst.render(REPO).endswith(note + "\n\n"))
        corner, worst = binding
        self.assertIn(f"{rst.fmt_v(worst)} V at `{corner}`", note)


if __name__ == "__main__":
    unittest.main()
