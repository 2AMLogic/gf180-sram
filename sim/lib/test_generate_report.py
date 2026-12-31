#!/usr/bin/env python3
"""Tests for the characterization report's record selection (issues #664,
#669), for each campaign record being read once (#729), for each
27-corner record's provenance timestamp coming from the bytes its
selection read (#763), and for the introduction naming the PDK variant
the selected records cite (#961).

No ngspice, no PDK, no fleet, no scratch tree: every test runs
`generate_report.main()` -- the entry point
`scripts/ci/check_evidence_format.py` re-renders the committed report
through -- over the real committed records, with only
`render_signoff_table.latest_records_for_claims` wrapped (and, for the open
counts, `Path.read_bytes` / `Path.read_text`).

Why these tests exist. The report promises that every number traces to a
source record in its provenance table, and it cites each record in more
than one place: each Monte Carlo campaign in its provenance row, its
summary row and the "Source:" line of its embedded detail; each of the
five 27-corner records in its provenance row, its worst-case row and the
"Source records" list of the signoff section it embeds. The record
directories are append-only and nothing pins them while the report
renders, so selecting a record twice can land on two records: a record
superseded between the two selections made the provenance table and the
worst-case table cite one record while the embedded section cited another
-- no error, and invisible to the CI byte-identity gate (a regenerated
artifact always matches its own generator). The same held for reading a
selected record again: the selector read it for its Claim line, then the
Monte Carlo section reopened it for the text it embeds and the provenance
table reopened each 27-corner record for its timestamp, so a record
replaced in between was measured from one version and embedded or dated
as another. These tests make the guarantee mechanical:

  - each campaign, and each 27-corner claim, is selected exactly once per
    report, through the shared claim selector the provenance section
    names;
  - a selector that answers a second lookup with a different record
    cannot split the report: every section that cites a record cites the
    one the single selection chose;
  - each campaign record is opened exactly once per report, by that
    selection, and the embedded text is what that open read;
  - no 27-corner record is reopened after its selection: a timestamp that
    changes on disk after that selection never reaches the provenance
    table;
  - an explicit checkout root applies to its own run only: a later
    default run in the same process reads the default root;
  - under every wrapper the report is byte-identical to the committed
    `measurements/characterization-report.md`.

Run: python3 sim/lib/test_generate_report.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import io
import re
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent
REPO = LIB.parents[1]
sys.path.insert(0, str(REPO / "measurements"))

import generate_report  # noqa: E402

SELECT_LATEST = generate_report.signoff.latest_record_for_claim
SELECT_CLAIMS = generate_report.signoff.latest_records_for_claims
SelectedRecord = generate_report.signoff.SelectedRecord
Selector = Callable[[Path, list[str]], dict[str, SelectedRecord]]
COMMITTED_REPORT = REPO / "measurements" / "characterization-report.md"
MC_LOOKUPS = [
    (
        generate_report.REPO_ROOT / "sim" / slug / "mc" / "records",
        generate_report.signoff.RECORD_CLAIMS[slug][1],
    )
    for slug in generate_report.MC_FAMILIES
]
LABELS = [
    generate_report.signoff.FAMILY_LABELS[slug] for slug in generate_report.MC_FAMILIES
]
SECTIONS = ("provenance", "summary", "detail")
DETAIL_HEADING = " -- Monte Carlo / yield detail"
SECTION_HEADINGS = {
    "## Provenance (staleness check)": "provenance",
    "## Monte Carlo / yield summary (9-corner subset)": "summary",
}
CITED_RECORD = re.compile(r"`(sim/[^`|]+/mc/records/[^`|/]+\.md)`")
RECORD_CLAIMS = generate_report.signoff.RECORD_CLAIMS
CORNER_LOOKUPS = [
    (generate_report.REPO_ROOT / "sim" / records_rel, claim)
    for records_rel, claim, _key, _unit in RECORD_CLAIMS.values()
]
CORNER_SECTIONS = ("provenance", "worst case", "embedded")
CORNER_HEADINGS = {
    "## Provenance (staleness check)": "provenance",
    "## Per-spec-row summary (worst case across all 27 corners)": "worst case",
    "#### Source records": "embedded",
}
CITED_CORNER_RECORD = re.compile(r"`(sim/[^`|/]+/records/[^`|/]+\.md)`")
PDK_BULLET = re.compile(r"-\s+\*\*PDK\*\*:")
PDK_VARIANT = re.compile(r"gf180mcu[A-D]")
HISTORICAL_PARAGRAPH = "**Historical PDK-variant correction"
ROW_FAMILIES = {
    label: family
    for labels in (generate_report.WORST_CASE_ROWS, generate_report.signoff.FAMILY_LABELS)
    for family, label in labels.items()
}


def cited_record(line: str, pattern: re.Pattern[str]) -> str | None:
    """The first backticked record path on the line that `pattern` matches,
    if it cites one."""
    match = pattern.search(line)
    return None if match is None else match.group(1)


def mc_citations(report: str) -> dict[str, dict[str, str]]:
    """{campaign label: {section: cited record}} for every Monte Carlo
    record the report cites, read section by section: the provenance and
    summary table rows by their first cell, each detail section by its
    "Source:" line."""
    cited: dict[str, dict[str, str]] = {}
    section = label = ""
    for line in report.splitlines():
        if line.startswith("### ") and line.endswith(DETAIL_HEADING):
            section, label = "detail", line[len("### ") : -len(DETAIL_HEADING)]
            cited.setdefault(label, {})
        elif line.startswith("## "):
            section = SECTION_HEADINGS.get(line, "")
        elif section == "detail" and line.startswith("Source: `"):
            cited[label]["detail"] = cited_record(line, CITED_RECORD)
        elif section and line.startswith("|") and (
            record := cited_record(line, CITED_RECORD)
        ):
            row_label = line.split("|")[1].strip()
            if row_label in LABELS:
                cited.setdefault(row_label, {})[section] = record
    return cited


def corner_citations(report: str) -> dict[str, dict[str, str]]:
    """{family: {section: cited record}} for every 27-corner record the
    report cites, read section by section: the provenance and worst-case
    table rows by their first cell, the embedded signoff section's
    "Source records" bullets by their label."""
    cited: dict[str, dict[str, str]] = {}
    section = ""
    for line in report.splitlines():
        if line.startswith("#"):
            section = CORNER_HEADINGS.get(line, "")
        elif section == "embedded" and line.startswith("- ") and (
            record := cited_record(line, CITED_CORNER_RECORD)
        ):
            label = line[2:].split(":", 1)[0]
            cited.setdefault(ROW_FAMILIES[label], {})["embedded"] = record
        elif section and line.startswith("|"):
            record = cited_record(line, CITED_CORNER_RECORD)
            row_label = line.split("|")[1].strip()
            if record and row_label in ROW_FAMILIES:
                cited.setdefault(ROW_FAMILIES[row_label], {})[section] = record
    return cited


def latest_citations() -> dict[str, dict[str, str]]:
    """What the report must cite: in every section of every campaign, the
    record the shared claim selector picks right now."""
    return {
        label: {
            section: str(
                SELECT_LATEST(records_dir, claim).path.relative_to(
                    generate_report.REPO_ROOT
                )
            )
            for section in SECTIONS
        }
        for (records_dir, claim), label in zip(MC_LOOKUPS, LABELS)
    }


def latest_corner_citations() -> dict[str, dict[str, str]]:
    """What the report must cite: in every section of every 27-corner
    family, the record the shared claim selector picks right now."""
    return {
        family: {
            section: str(
                SELECT_LATEST(records_dir, claim).path.relative_to(
                    generate_report.REPO_ROOT
                )
            )
            for section in CORNER_SECTIONS
        }
        for family, (records_dir, claim) in zip(RECORD_CLAIMS, CORNER_LOOKUPS)
    }


class Report(unittest.TestCase):
    def render(self, selector: Selector = SELECT_CLAIMS, *args: str) -> str:
        """main()'s stdout with render_signoff_table's claim selector
        replaced by `selector`, called with the records dir and the Claim
        substrings the generator passes it. `args` are the command-line
        arguments."""
        out = io.StringIO()
        with (
            mock.patch.object(
                generate_report.signoff, "latest_records_for_claims", selector
            ),
            mock.patch.object(sys, "argv", ["generate_report.py", *args]),
            contextlib.redirect_stdout(out),
        ):
            status = generate_report.main()
        self.assertEqual(status, 0)
        return out.getvalue()

    def superseding_selector(self, lookups: list[tuple[Path, str]]) -> Selector:
        """A claim selector that answers the first lookup of each claim in
        `lookups` with its latest record and every later lookup of the same
        claim with a different record from the same directory: a second
        selection that lands elsewhere, as one would if a record became
        visible between the two."""
        looked_up: set[tuple[Path, str]] = set()

        def selector(records_dir: Path, claims: list[str]) -> dict[str, SelectedRecord]:
            latest = SELECT_CLAIMS(records_dir, claims)
            for claim in claims:
                key = (records_dir, claim)
                if key in lookups and key in looked_up:
                    others = [
                        p for p in sorted(records_dir.glob("*.md"))
                        if p != latest[claim].path
                    ]
                    self.assertTrue(others, f"{records_dir} holds a single record")
                    latest[claim] = SelectedRecord(others[0], others[0].read_bytes())
                looked_up.add(key)
            return latest

        return selector


class ExplicitRootLastsOneRun(Report):
    def test_a_default_run_after_an_explicit_root_reads_the_default_root(self):
        committed = COMMITTED_REPORT.read_text()
        self.assertEqual(self.render(), committed)
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "sim").symlink_to(
                generate_report.REPO_ROOT / "sim", target_is_directory=True
            )
            self.assertEqual(self.render(SELECT_CLAIMS, root), committed)
        # The explicit root is gone: a run that remembered it finds no evidence.
        self.assertEqual(self.render(), committed)


class OneSelectionPerClaim(Report):
    def test_each_corner_claim_and_campaign_is_selected_once(self):
        lookups: list[tuple[Path, str]] = []

        def counting_selector(records_dir: Path, claims: list[str]):
            lookups.extend((records_dir, claim) for claim in claims)
            return SELECT_CLAIMS(records_dir, claims)

        report = self.render(counting_selector)
        for expected in (CORNER_LOOKUPS, MC_LOOKUPS):
            self.assertEqual([key for key in lookups if key in expected], expected)
        self.assertEqual(report, COMMITTED_REPORT.read_text())


class SecondLookupCannotSplitTheReport(Report):
    def test_a_different_record_on_a_second_lookup_is_never_embedded(self):
        report = self.render(self.superseding_selector(MC_LOOKUPS))
        self.assertEqual(mc_citations(report), latest_citations())
        self.assertEqual(report, COMMITTED_REPORT.read_text())


class SecondLookupCannotSplitTheCornerEvidence(Report):
    def test_a_different_record_on_a_second_lookup_is_never_rendered(self):
        report = self.render(self.superseding_selector(CORNER_LOOKUPS))
        self.assertEqual(corner_citations(report), latest_corner_citations())
        self.assertEqual(report, COMMITTED_REPORT.read_text())


class ReadsEachCampaignRecordOnce(Report):
    """The Monte Carlo sections' text is what the selection read (#729).
    select_mc_record() used to reopen the chosen campaign record for the
    text it embeds, so a record replaced between the Claim check and that
    open was cited as one version and embedded as another. The claim
    selector now hands back the bytes it read, and that is the text: every
    campaign record on disk is opened exactly once per report, by the scan
    that selects it."""

    def test_each_campaign_record_is_opened_exactly_once_per_report(self):
        records = {
            path
            for records_dir, _claim in MC_LOOKUPS
            for path in records_dir.glob("*.md")
        }
        opens: list[Path] = []
        read_bytes, read_text = Path.read_bytes, Path.read_text

        def counting(read):
            def wrapped(path: Path):
                if path in records:
                    opens.append(path)
                return read(path)

            return wrapped

        with (
            mock.patch.object(Path, "read_bytes", counting(read_bytes)),
            mock.patch.object(Path, "read_text", counting(read_text)),
        ):
            report = self.render()
        self.assertEqual(sorted(opens), sorted(records))
        self.assertEqual(report, COMMITTED_REPORT.read_text())


class RecordTimestamp(unittest.TestCase):
    def test_first_matching_bullet_supplies_the_date(self):
        for text, expected in [
            ("- **Claim**: timestamp", "?"),
            ("- **Timestamp**:   \r\n- **Timestamp**: later", "?"),
            (
                "  -\t**Run TIMEstamp / author**: first,,,\tauthor\n- **Timestamp**: later",
                "first",
            ),
        ]:
            with self.subTest(text=text):
                self.assertEqual(generate_report.record_timestamp(text.splitlines()), expected)


class ProvenanceDatesTheSelectedContents(Report):
    """Each 27-corner record's provenance timestamp is what its selection
    read (#763). The worst-case rows used to hand the provenance table a
    bare path and the table reopened it for the record's Timestamp field,
    so a record replaced between the Claim check and that open had its
    per-corner values parsed from one version and was dated from another.
    The rows now carry the selection's SelectedRecord and the table decodes
    its bytes, so no 27-corner record is opened outside a claim selection:
    a reopen would be served a superseding version of the record -- the
    same record with a different timestamp -- and that timestamp never
    reaches the table."""

    def test_a_timestamp_that_changes_after_selection_never_reaches_the_table(self):
        records = {
            path
            for records_dir, _claim in CORNER_LOOKUPS
            for path in records_dir.glob("*.md")
        }
        selecting = False
        reopened: list[Path] = []
        read_bytes, read_text = Path.read_bytes, Path.read_text

        def select(records_dir: Path, claims: list[str]):
            nonlocal selecting
            selecting = True
            try:
                return SELECT_CLAIMS(records_dir, claims)
            finally:
                selecting = False

        def superseding(read, as_text: bool):
            """Path.read_bytes / read_text with every open of a 27-corner
            record outside a claim selection -- a reopen -- counted and
            served the same record with its timestamp's year changed."""

            def wrapped(path: Path):
                if selecting or path not in records:
                    return read(path)
                reopened.append(path)
                data = re.sub(
                    rb"(\*\*Timestamp / author\*\*: )\d{4}-",
                    rb"\g<1>1999-",
                    read_bytes(path),
                )
                return data.decode() if as_text else data

            return wrapped

        with (
            mock.patch.object(Path, "read_bytes", superseding(read_bytes, False)),
            mock.patch.object(Path, "read_text", superseding(read_text, True)),
        ):
            report = self.render(select)
        self.assertEqual(reopened, [])
        self.assertEqual(report, COMMITTED_REPORT.read_text())


class IntroductionAgreesWithTheRecordsOnPdkVariant(Report):
    """The introduction's PDK variant is the one the selected records cite
    (#961). The introduction is fixed text, and the records it introduces
    are replaced as claims are re-qualified: it went on saying that every
    record cites `gf180mcuC` after all eight selected records cited
    `gf180mcuD`, so one page named two variants for the same runs. The
    introduction now sends the reader to each record's own `PDK` field and
    keeps the 2026-08-19 correction in a paragraph labelled historical;
    outside that paragraph it may name only the variant the selected
    records cite."""

    def selected_record_variants(self) -> dict[str, set[str]]:
        """{record: the PDK variants its `PDK` field names} for the five
        27-corner records and three campaign records the report selects."""
        variants: dict[str, set[str]] = {}
        for records_dir, claim in CORNER_LOOKUPS + MC_LOOKUPS:
            record = SELECT_LATEST(records_dir, claim)
            text = generate_report.signoff.decode_record(record.data)
            pdk = next(
                (line for line in text.splitlines() if PDK_BULLET.match(line.lstrip())),
                "",
            )
            cited = str(record.path.relative_to(generate_report.REPO_ROOT))
            variants[cited] = set(PDK_VARIANT.findall(pdk))
        return variants

    def test_each_selected_record_names_one_variant_in_its_pdk_field(self):
        for record, variants in self.selected_record_variants().items():
            with self.subTest(record=record):
                self.assertEqual(len(variants), 1, variants)

    def test_only_the_historical_paragraph_names_another_variant(self):
        introduction = self.render().split("\n## ", 1)[0]
        named = {
            variant
            for paragraph in introduction.split("\n\n")
            if not paragraph.startswith(HISTORICAL_PARAGRAPH)
            for variant in PDK_VARIANT.findall(paragraph)
        }
        cited = set().union(*self.selected_record_variants().values())
        self.assertEqual(named, cited)


def control_record(rows: list[tuple[str, str, str]]) -> str:
    """A campaign record reduced to the one table mc_anchor() reads:
    (corner, distinct control value(s) as the record prints them, verdict)."""
    table = "\n".join(
        f"| `{corner}` | 4 | 0 | {values} | {verdict} |"
        for corner, values, verdict in rows
    )
    return (
        "# MC/yield record `20990101-000000-0000000`\n"
        "\n"
        "## Determinism control (mismatch off)\n"
        "\n"
        "| Corner | N | errored | distinct value(s) (V) | verdict |\n"
        "|---|---|---|---|---|\n"
        f"{table}\n"
        "\n"
        "## Negative control\n"
    )


class ControlsAreComparedWithTheCornerRecord(unittest.TestCase):
    """A campaign's `PINNED` verdict says only that its mismatch-off draws
    agreed with each other; the minter never looks at the 27-corner record.
    So a campaign could sit beside a deterministic row taken on a different
    fixture and still read `PINNED` at every corner -- which is what the
    write-margin row did once the bitcell VSS was grounded for the sweep
    and not yet for the campaign (#963). The report makes the comparison
    itself, from the two records it already cites, and says where the
    27-corner limiting corner falls outside the sampled subset."""

    SWEEP = {
        "ff_125c_2.97v": 1.72156,
        "ss_-40c_2.97v": 1.33762,
        "ss_25c_2.97v": 1.35883,
        "tt_-40c_3.63v": 2.035891,
    }

    def anchor(self, rows, sweep=None):
        return generate_report.mc_anchor(
            control_record(rows).splitlines(),
            self.SWEEP if sweep is None else sweep,
        )

    def test_controls_equal_at_the_precision_the_record_prints(self):
        anchor = self.anchor([
            ("ff_125c_2.97v", "1.72156", "PINNED"),
            # the record prints six significant figures of 2.035891
            ("tt_-40c_3.63v", "2.03589", "PINNED"),
        ])
        self.assertEqual(anchor["corners"], ["ff_125c_2.97v", "tt_-40c_3.63v"])
        self.assertEqual(anchor["differing"], [])

    def test_a_pinned_control_on_another_fixture_differs(self):
        anchor = self.anchor([
            ("ff_125c_2.97v", "1.64053", "PINNED"),
            ("ss_25c_2.97v", "1.35883", "PINNED"),
        ])
        self.assertEqual(anchor["differing"], ["ff_125c_2.97v"])

    def test_an_unpinned_or_missing_control_differs(self):
        anchor = self.anchor([
            ("ff_125c_2.97v", "1.72156, 1.72157", "**NOT PINNED**"),
            ("ss_25c_2.97v", "(none)", "PINNED"),
        ])
        self.assertEqual(anchor["differing"], ["ff_125c_2.97v", "ss_25c_2.97v"])

    def test_a_corner_the_sweep_left_open_differs(self):
        anchor = self.anchor(
            [("ff_125c_2.97v", "1.72156", "PINNED")], sweep={"ff_125c_2.97v": None}
        )
        self.assertEqual(anchor["differing"], ["ff_125c_2.97v"])

    def test_limiting_corner_outside_the_subset_is_reported_with_the_lowest_sampled(self):
        anchor = self.anchor([
            ("ff_125c_2.97v", "1.72156", "PINNED"),
            ("ss_25c_2.97v", "1.35883", "PINNED"),
        ])
        self.assertEqual(anchor["limiting"], ("ss_-40c_2.97v", 1.33762))
        self.assertFalse(anchor["limiting_sampled"])
        self.assertEqual(anchor["lowest_sampled"], ("ss_25c_2.97v", 1.35883))

    def test_limiting_corner_inside_the_subset(self):
        anchor = self.anchor([
            ("ss_-40c_2.97v", "1.33762", "PINNED"),
            ("ss_25c_2.97v", "1.35883", "PINNED"),
        ])
        self.assertTrue(anchor["limiting_sampled"])
        self.assertEqual(anchor["lowest_sampled"], anchor["limiting"])

    def test_an_anchored_campaign_that_samples_the_limiting_corner_needs_no_note(self):
        anchor = self.anchor([("ss_-40c_2.97v", "1.33762", "PINNED")])
        self.assertEqual(
            generate_report.mc_anchor_notes("Write margin", anchor, "RID"), []
        )

    def test_differing_controls_are_named_with_the_record_they_miss(self):
        anchor = self.anchor([
            ("ss_-40c_2.97v", "1.64053", "PINNED"),
            ("ss_25c_2.97v", "1.35883", "PINNED"),
        ])
        (note,) = generate_report.mc_anchor_notes("Write margin", anchor, "RID")
        self.assertIn("1 of 2 sampled corners", note)
        self.assertIn("`RID`", note)
        self.assertIn("`ss_-40c_2.97v`", note)
        self.assertNotIn("`ss_25c_2.97v`", note)

    def test_an_unsampled_limiting_corner_is_named_with_its_value(self):
        anchor = self.anchor([
            ("ff_125c_2.97v", "1.72156", "PINNED"),
            ("ss_25c_2.97v", "1.35883", "PINNED"),
        ])
        (note,) = generate_report.mc_anchor_notes("Write margin", anchor, "RID")
        self.assertIn("`ss_-40c_2.97v` (1.337620 V)", note)
        self.assertIn("not one of the 2 sampled corners", note)
        self.assertIn("minimum Cpk above does not describe it", note)
        self.assertIn("1.358830 V at `ss_25c_2.97v`", note)


class CommittedCampaignsStateTheirAnchor(Report):
    """Over the committed records: the summary row of each campaign carries
    the count the comparison gives, and the notes under the table are the
    ones the comparison produces -- none hand-written, none keyed to a
    record ID."""

    def test_summary_rows_and_notes_follow_the_comparison(self):
        report = self.render()
        evidence = generate_report.signoff.load_evidence(generate_report.REPO_ROOT)
        summary = report.split("## Monte Carlo / yield summary (9-corner subset)\n", 1)[1]
        summary = summary.split("\n### ", 1)[0]
        for (records_dir, claim), slug, label in zip(
            MC_LOOKUPS, generate_report.MC_FAMILIES, LABELS
        ):
            record = SELECT_LATEST(records_dir, claim)
            anchor = generate_report.mc_anchor(
                generate_report.signoff.decode_record(record.data).splitlines(),
                evidence.values[slug],
            )
            (row,) = [
                ln for ln in summary.splitlines() if ln.startswith(f"| {label} |")
            ]
            total = len(anchor["corners"])
            equal = total - len(anchor["differing"])
            self.assertIn(f"| {equal}/{total} |", row)
            for note in generate_report.mc_anchor_notes(
                label, anchor, evidence.records[slug].path.stem
            ):
                self.assertIn(note, summary)
        self.assertNotIn("floating", summary)


if __name__ == "__main__":
    unittest.main()
