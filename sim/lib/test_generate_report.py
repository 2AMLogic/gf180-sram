#!/usr/bin/env python3
"""Tests for the characterization report's Monte Carlo record selection
(issue #664).

No ngspice, no PDK, no fleet, no scratch tree: every test runs
`generate_report.main()` -- the entry point
`scripts/ci/check_evidence_format.py` re-renders the committed report
through -- over the real committed records, with only
`render_signoff_table.latest_record_for_claim` wrapped.

Why these tests exist. The report promises that every number traces to a
source record in its provenance table, and it cites each Monte Carlo
campaign in three places: that provenance row, its summary row, and the
"Source:" line of its embedded detail. `sim/*/mc/records/` is append-only
and nothing pins it while the report renders, so selecting a campaign twice
can land on two records: a campaign superseded between the two selections
made the provenance table and the summary cite one record while the detail
embedded another -- no error, and invisible to the CI byte-identity gate (a
regenerated artifact always matches its own generator). These tests make
the guarantee mechanical:

  - each campaign is selected exactly once per report, through the shared
    claim selector the provenance section names;
  - a selector that answers a second lookup of a campaign with a different
    record cannot split the report: provenance, summary and detail agree;
  - under either wrapper the report is byte-identical to the committed
    `measurements/characterization-report.md`.

Run: python3 sim/lib/test_generate_report.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import io
import re
import sys
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent
REPO = LIB.parents[1]
sys.path.insert(0, str(REPO / "measurements"))

import generate_report  # noqa: E402

SELECT_LATEST = generate_report.signoff.latest_record_for_claim
COMMITTED_REPORT = REPO / "measurements" / "characterization-report.md"
MC_LOOKUPS = [
    (generate_report.REPO_ROOT / "sim" / slug / "mc" / "records", claim)
    for slug, claim, _label in generate_report.MC_MEASUREMENTS
]
LABELS = [label for _slug, _claim, label in generate_report.MC_MEASUREMENTS]
SECTIONS = ("provenance", "summary", "detail")
DETAIL_HEADING = " -- Monte Carlo / yield detail"
SECTION_HEADINGS = {
    "## Provenance (staleness check)": "provenance",
    "## Monte Carlo / yield summary (9-corner subset)": "summary",
}
CITED_RECORD = re.compile(r"`(sim/[^`|]+/mc/records/[^`|/]+\.md)`")


def cited_record(line: str) -> str | None:
    """The first backticked `sim/*/mc/records/<record-id>.md` path on the
    line, if it cites one."""
    match = CITED_RECORD.search(line)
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
            cited[label]["detail"] = cited_record(line)
        elif section and line.startswith("|") and (record := cited_record(line)):
            row_label = line.split("|")[1].strip()
            if row_label in LABELS:
                cited.setdefault(row_label, {})[section] = record
    return cited


def latest_citations() -> dict[str, dict[str, str]]:
    """What the report must cite: in every section of every campaign, the
    record the shared claim selector picks right now."""
    return {
        label: {
            section: generate_report.rel(SELECT_LATEST(records_dir, claim))
            for section in SECTIONS
        }
        for (records_dir, claim), label in zip(MC_LOOKUPS, LABELS)
    }


class Report(unittest.TestCase):
    def render(self, selector: Callable[[Path, str], Path]) -> str:
        """main()'s stdout with render_signoff_table's claim selector
        replaced by `selector`, called with the records dir and the Claim
        substring the generator passes it."""
        out = io.StringIO()
        with (
            mock.patch.object(
                generate_report.signoff, "latest_record_for_claim", selector
            ),
            mock.patch.object(sys, "argv", ["generate_report.py"]),
            contextlib.redirect_stdout(out),
        ):
            status = generate_report.main()
        self.assertEqual(status, 0)
        return out.getvalue()


class OneSelectionPerCampaign(Report):
    def test_each_campaign_is_selected_once_in_report_order(self):
        lookups: list[tuple[Path, str]] = []

        def counting_selector(records_dir: Path, claim: str) -> Path:
            if (records_dir, claim) in MC_LOOKUPS:
                lookups.append((records_dir, claim))
            return SELECT_LATEST(records_dir, claim)

        report = self.render(counting_selector)
        self.assertEqual(lookups, MC_LOOKUPS)
        self.assertEqual(report, COMMITTED_REPORT.read_text())


class SecondLookupCannotSplitTheReport(Report):
    def test_a_different_record_on_a_second_lookup_is_never_embedded(self):
        looked_up: set[tuple[Path, str]] = set()

        def flipping_selector(records_dir: Path, claim: str) -> Path:
            latest = SELECT_LATEST(records_dir, claim)
            key = (records_dir, claim)
            if key in MC_LOOKUPS:
                if key in looked_up:
                    others = [p for p in sorted(records_dir.glob("*.md")) if p != latest]
                    self.assertTrue(others, f"{records_dir} holds a single record")
                    return others[0]
                looked_up.add(key)
            return latest

        report = self.render(flipping_selector)
        self.assertEqual(mc_citations(report), latest_citations())
        self.assertEqual(report, COMMITTED_REPORT.read_text())


if __name__ == "__main__":
    unittest.main()
