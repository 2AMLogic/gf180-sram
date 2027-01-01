#!/usr/bin/env python3
"""Offline tests for two gates in scripts/ci/check_evidence_format.py:
the receipt "Files in" gate (issue #356) and the T1 item-9
testbench-attestation gate (issue #357).

The receipt gate resolves every backticked path in a receipt's "## Files
in `<dir>/`" table against the committed file list. The attestation gate
requires every tracked sim/**/testbench/tb_* bench (any depth under
sim/, issue #392) to be pinned by sim/testbenches.signoff.json. These
tests exercise the pure helpers in
both directions -- a missing concrete path and a zero-match placeholder
row fail; an exempt row and the repo's two real deck-parity receipts
pass; an unpinned bench fails naming it while pinned non-bench paths and
the tb_-prefixless DUT copies pass -- with no git, no PDK and no
simulator.

Run: python3 scripts/ci/test_check_evidence_format.py   (or via `npm run test`)
"""
from __future__ import annotations

import contextlib
import hashlib
import inspect
import io
import ntpath
import posixpath
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from typing import Iterable
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_evidence_format as cef  # noqa: E402

REPO = cef.REPO_ROOT
RECEIPT_DOCS = ("20261114-tt_25c_3.30v.md", "20261115-full-grid.md")


def deck_parity_files() -> set[str]:
    """Files committed under the two receipt dirs, as repo-relative paths."""
    files: set[str] = set()
    base = REPO / "sim" / "deck-parity"
    for doc in RECEIPT_DOCS:
        receipt_dir = base / doc.removesuffix(".md")
        for p in receipt_dir.rglob("*"):
            if p.is_file():
                files.add(p.relative_to(REPO).as_posix())
    return files


def receipt(dir_name: str, file_cell: str, what_cell: str = "description") -> str:
    """A minimal receipt: heading, header row, separator, one data row."""
    return (
        f"## Files in `{dir_name}/`\n\n"
        "| File | What |\n"
        "|---|---|\n"
        f"| {file_cell} | {what_cell} |\n"
        "\nTimestamp / author: test.\n"
    )


def ungated_headings(doc_text: str) -> list[tuple[str, str]]:
    """The advisory scan over bare receipt text: walk the sections once and
    hand the scan the header positions that walk consumed, the way the
    entry point does (issue #702)."""
    gated_headers: set[int] = set()
    cef.resolve_files_tables(
        cef.walk_files_table_sections(doc_text), "", (), header_lines=gated_headers
    )
    return cef.ungated_receipt_headings(doc_text, gated_headers)


def parse_files_tables(
    doc_text: str,
) -> list[tuple[str, list[tuple[list[str], bool]]]]:
    """The directory and parsed rows of each section, for inventory assertions."""
    return [
        (section.dir_name, section.rows)
        for section in cef.walk_files_table_sections(doc_text)
    ]


def walk_files_tables(
    doc_text: str, base_dir: str, file_list: Iterable[str]
) -> tuple[list[tuple[str, str]], cef.FilesTableCoverage]:
    """Resolve a receipt's "Files in" tables from its text through the
    production parser and resolver (issue #760): the unresolved
    ``(token, glob_pattern)`` findings and the coverage counted in the
    same pass, so a test needing only the findings drops the counts."""
    sections = cef.walk_files_table_sections(doc_text)
    return cef.resolve_files_tables(sections, base_dir, file_list)


class ParseFilesTablesTest(unittest.TestCase):
    def test_separator_only_table_consumes_the_slot_without_a_header(self):
        text = (
            "## Files in `run-a/`\n"
            "|---|---|\n\n"
            "| File | What |\n"
            "| `ignored.json` | second table |\n"
        )
        self.assertEqual(list(cef.walk_files_table_sections(text)), [("run-a", -1, [])])

    def test_heading_dir_and_cells_parsed(self):
        tables = parse_files_tables(
            receipt("run-a", "`ok.json`", "the `klt sim` envelope (none committed)")
        )
        self.assertEqual(tables, [("run-a", [(["ok.json"], True)])])

    def test_multi_token_cell(self):
        tables = parse_files_tables(receipt("run-a", "`a.json`, `b.json`"))
        self.assertEqual(tables[0][1], [(["a.json", "b.json"], False)])

    def test_non_receipt_heading_ignored(self):
        # .loom/README.md's "## Files in This Directory" must not parse
        # (defense in depth; it is also under LOOM_MANAGED).
        text = (
            "## Files in This Directory\n\n"
            "| File | What |\n|---|---|\n| `nope.json` | x |\n"
        )
        self.assertEqual(parse_files_tables(text), [])

    def test_prose_before_table_and_after_it(self):
        text = (
            "## Files in `run-a/`\n\n"
            "Committed per the bounded-bytes rule: `request.json`, prose...\n\n"
            "| File | What |\n|---|---|\n| `a.json` | the `units/` scratch is not committed |\n"
            "\nTimestamp.\n\n## Next section\n"
        )
        tables = parse_files_tables(text)
        self.assertEqual(tables[0][1], [(["a.json"], False)])


class UnresolvedRowsTest(unittest.TestCase):
    FILES = [
        "sim/deck-parity/run-a/batch-set-envelope.json",
        "sim/deck-parity/run-a/hold-snm/request.json",
    ]

    def test_missing_concrete_path_fails(self):
        findings, _ = walk_files_tables(
            receipt("run-a", "`missing-artifact.json`"), "sim/deck-parity", self.FILES
        )
        self.assertEqual(
            findings,
            [
                (
                    "missing-artifact.json",
                    "sim/deck-parity/run-a/missing-artifact.json",
                )
            ],
        )

    def test_zero_match_placeholder_fails(self):
        # The #346 shape: <family>/stdout.log with no stdout.log under any
        # family. Placeholders must be expanded, not skipped.
        findings, _ = walk_files_tables(
            receipt("run-a", "`<family>/stdout.log`"), "sim/deck-parity", self.FILES
        )
        self.assertEqual(len(findings), 1)
        token, pattern = findings[0]
        self.assertEqual(token, "<family>/stdout.log")
        self.assertEqual(pattern, "sim/deck-parity/run-a/*/stdout.log")

    def test_none_committed_row_accepted_with_zero_matches(self):
        findings, _ = walk_files_tables(
            receipt("run-a", "`<family>/stdout.log`", "engine stdout (none committed)"),
            "sim/deck-parity",
            self.FILES,
        )
        self.assertEqual(findings, [])

    def test_placeholder_never_literal(self):
        # <family> expands inconsistently across one token (`hold-snm` the
        # directory vs `hold_snm_sweep.txt` the file), so each <...> is a
        # glob, never a literal substitution.
        files = ["receipts/run/hold-snm/c01/hold_snm_sweep.txt"]
        findings, _ = walk_files_tables(
            receipt("run", "`<family>/<corner-id>/<family>_sweep.txt`"),
            "receipts",
            files,
        )
        self.assertEqual(findings, [])

    def test_placeholder_does_not_cross_directories(self):
        # <family>/stdout.log is not satisfied by a deeper a/b/stdout.log.
        findings, _ = walk_files_tables(
            receipt("run-a", "`<family>/stdout.log`"),
            "sim/deck-parity",
            ["sim/deck-parity/run-a/a/b/stdout.log"],
        )
        self.assertEqual(len(findings), 1)

    def test_resolution_scoped_to_heading_dir(self):
        findings, _ = walk_files_tables(
            receipt("run-b", "`request.json`"),
            "sim/deck-parity",
            ["sim/deck-parity/run-a/request.json"],
        )
        self.assertEqual(len(findings), 1)

    def test_what_cell_tokens_never_scanned(self):
        # Only the table's first column is parsed: the What cell is full of
        # backticked non-paths that must never produce a finding.
        what = "the `klt sim` envelope; its `units/` scratch, `--batch-set` flag and `x_gf180_sram_adapter` sha256 are not paths here"
        findings, _ = walk_files_tables(
            receipt("run-a", "`batch-set-envelope.json`", what),
            "sim/deck-parity",
            ["sim/deck-parity/run-a/batch-set-envelope.json"],
        )
        self.assertEqual(findings, [])

    def test_multi_token_cell_reports_only_missing(self):
        findings, _ = walk_files_tables(
            receipt("run-a", "`batch-set-envelope.json`, `gone.json`"),
            "sim/deck-parity",
            ["sim/deck-parity/run-a/batch-set-envelope.json"],
        )
        self.assertEqual([t for t, _ in findings], ["gone.json"])

    def test_full_grid_row_shape_resolves(self):
        files = [
            "r/run/hold-snm/c01/corner.inc",
            "r/run/read-snm/c02/corner.inc",
            "r/run/hold-snm/c01/hold_snm_sweep.txt",
        ]
        for cell in (
            "`<family>/<corner-id>/corner.inc`",
            "`<family>/<corner-id>/<family>_sweep.txt`",
        ):
            self.assertEqual(
                walk_files_tables(receipt("run", cell), "r", files)[0],
                [],
                cell,
            )

    def test_error_message_names_doc_row_and_pattern(self):
        msg = cef.files_table_error(
            "sim/deck-parity/20261115-full-grid.md",
            "<family>/<corner-id>/stdout.log",
            "sim/deck-parity/20261115-full-grid/*/stdout.log",
        )
        self.assertIn("20261115-full-grid.md", msg)
        self.assertIn("<family>/<corner-id>/stdout.log", msg)
        self.assertIn("(none committed)", msg)


class RecordingSet(set):
    """A set that records every membership test made against it."""

    def __init__(self, items=()):
        super().__init__(items)
        self.lookups: list[str] = []

    def __contains__(self, item):
        self.lookups.append(item)
        return super().__contains__(item)


class IterationCounter:
    """A mixin that counts how many times a collection is iterated."""

    def __init__(self, items=()):
        super().__init__(items)
        self.iterations = 0

    def __iter__(self):
        self.iterations += 1
        return super().__iter__()


class CountingList(IterationCounter, list):
    """A list that counts how many times it is iterated."""


class CountingSet(IterationCounter, set):
    """A set that counts how many times it is iterated."""


class LiteralLookupTest(unittest.TestCase):
    """A literal File-cell token resolves by membership in the tracked set
    (issue #743); only a pattern carrying glob syntax reaches the segment
    matcher. `glob_segment_match` is wrapped, so the assertions pin which
    rows consult it alongside the diagnostics and coverage the shortcut
    must leave alone. FILES holds `run-a/a/b/stdout.log` as the file that
    satisfies `<family>/stdout.log` only by crossing a directory."""

    FILES = {
        "sim/deck-parity/run-a/batch-set-envelope.json",
        "sim/deck-parity/run-a/c01/corner.inc",
        "sim/deck-parity/run-a/a/b/stdout.log",
    }

    def setUp(self):
        matcher = mock.patch.object(
            cef, "glob_segment_match", wraps=cef.glob_segment_match
        )
        self.matcher = matcher.start()
        self.addCleanup(matcher.stop)

    def resolve(self, file_cell, what_cell="description", files=None):
        return walk_files_tables(
            receipt("run-a", file_cell, what_cell),
            "sim/deck-parity",
            self.FILES if files is None else files,
        )[0]

    def matcher_patterns(self):
        """The patterns the segment matcher was asked about, in order."""
        return [call.args[0] for call in self.matcher.call_args_list]

    def test_glob_syntax_is_the_three_fnmatch_wildcards(self):
        self.assertFalse(cef.has_glob_syntax("run-a/batch-set-envelope.json"))
        for pattern in ("run-a/*.json", "run-a/c?1/x.inc", "run-a/c[01]/x.inc"):
            self.assertTrue(cef.has_glob_syntax(pattern), pattern)

    def test_committed_literal_resolves_without_the_matcher(self):
        self.assertEqual(self.resolve("`batch-set-envelope.json`"), [])
        self.assertEqual(self.matcher.call_count, 0)

    def test_missing_literal_is_still_reported_by_its_pattern(self):
        self.assertEqual(
            self.resolve("`missing.json`"),
            [("missing.json", "sim/deck-parity/run-a/missing.json")],
        )
        self.assertEqual(self.matcher.call_count, 0)

    def test_literal_is_looked_up_in_the_tracked_set_itself(self):
        files = RecordingSet(self.FILES)
        self.assertEqual(
            self.resolve("`batch-set-envelope.json`, `gone.json`", files=files),
            [("gone.json", "sim/deck-parity/run-a/gone.json")],
        )
        self.assertEqual(
            files.lookups,
            [
                "sim/deck-parity/run-a/batch-set-envelope.json",
                "sim/deck-parity/run-a/gone.json",
            ],
        )
        self.assertEqual(self.matcher.call_count, 0)

    def test_bracket_glob_reaches_the_matcher(self):
        self.assertEqual(self.resolve("`c0[12]/corner.inc`"), [])
        self.assertEqual(
            set(self.matcher_patterns()), {"sim/deck-parity/run-a/c0[12]/corner.inc"}
        )

    def test_placeholder_glob_reaches_the_matcher(self):
        self.assertEqual(self.resolve("`<family>/corner.inc`"), [])
        self.assertEqual(
            set(self.matcher_patterns()), {"sim/deck-parity/run-a/*/corner.inc"}
        )

    def test_glob_syntax_in_the_heading_dir_reaches_the_matcher(self):
        """The whole pattern decides, not the token: a glob in the heading's
        directory still needs the matcher, and still matches, as before."""
        findings, _ = walk_files_tables(
            receipt("run-[ab]", "`batch-set-envelope.json`"),
            "sim/deck-parity",
            self.FILES,
        )
        self.assertEqual(findings, [])
        self.assertEqual(
            set(self.matcher_patterns()),
            {"sim/deck-parity/run-[ab]/batch-set-envelope.json"},
        )

    def test_placeholder_only_matching_at_the_wrong_depth_still_fails(self):
        self.assertEqual(
            self.resolve("`<family>/stdout.log`"),
            [("<family>/stdout.log", "sim/deck-parity/run-a/*/stdout.log")],
        )
        self.assertEqual(
            set(self.matcher_patterns()), {"sim/deck-parity/run-a/*/stdout.log"}
        )

    def test_exempt_row_consults_neither(self):
        files = RecordingSet(self.FILES)
        self.assertEqual(
            self.resolve(
                "`<family>/stdout.log`", "engine stdout (none committed)", files=files
            ),
            [],
        )
        self.assertEqual(files.lookups, [])
        self.assertEqual(self.matcher.call_count, 0)

    def test_list_input_is_materialized_once(self):
        files = CountingList(sorted(self.FILES))
        self.assertEqual(
            self.resolve("`batch-set-envelope.json`, `c0[12]/corner.inc`", files=files),
            [],
        )
        self.assertEqual(files.iterations, 1)

    def test_one_shot_iterator_input_resolves_every_token(self):
        """A one-shot iterator has no membership test and yields each path
        once; in sorted order the first two tokens drain it, so the third
        only resolves if the walk drew the whole iterator a single time."""
        files = iter(sorted(self.FILES))
        self.assertEqual(
            self.resolve(
                "`batch-set-envelope.json`, `c0[12]/corner.inc`, `<family>/corner.inc`",
                files=files,
            ),
            [],
        )

    def test_mixed_receipt_keeps_findings_and_coverage(self):
        """The issue's fixture: a missing literal, a bracket glob, an exempt
        row and a placeholder that only matches at the wrong depth. The
        first and last fail as before; only the two globs reach the matcher."""
        doc = (
            "## Files in `run-a/`\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `missing.json` | never committed |\n"
            "| `c0[12]/corner.inc` | the corner include |\n"
            "| `<family>/stdout.log` | engine stdout (none committed) |\n"
            "| `<family>/stdout.log` | engine stdout at the wrong depth |\n"
        )
        findings, coverage = walk_files_tables(doc, "sim/deck-parity", self.FILES)
        self.assertEqual(
            findings,
            [
                ("missing.json", "sim/deck-parity/run-a/missing.json"),
                ("<family>/stdout.log", "sim/deck-parity/run-a/*/stdout.log"),
            ],
        )
        self.assertEqual(
            coverage, cef.FilesTableCoverage(tables=1, rows=3, rows_exempt=1)
        )
        self.assertEqual(
            set(self.matcher_patterns()),
            {
                "sim/deck-parity/run-a/c0[12]/corner.inc",
                "sim/deck-parity/run-a/*/stdout.log",
            },
        )


    def matched_paths(self):
        """The candidate paths the segment matcher was handed."""
        return {call.args[1] for call in self.matcher.call_args_list}

    @mock.patch.object(cef.os, "path", posixpath)
    def test_sibling_directory_cannot_satisfy_a_glob(self):
        files = {"sim/deck-parity/run-a-old/c01/corner.inc"}
        self.assertEqual(
            self.resolve("`<family>/corner.inc`", files=files),
            [("<family>/corner.inc", "sim/deck-parity/run-a/*/corner.inc")],
        )
        self.assertEqual(self.matcher.call_count, 0)

    @mock.patch.object(cef.os, "path", posixpath)
    def test_glob_tokens_share_one_list_of_the_table_directory(self):
        outside = "sim/deck-parity/run-b/c01/corner.inc"
        files = CountingSet(self.FILES | {outside})
        self.assertEqual(
            self.resolve("`c0[12]/corner.inc`, `<family>/corner.inc`", files=files), []
        )
        self.assertEqual(files.iterations, 1)
        self.assertNotIn(outside, self.matched_paths())

    def test_literal_and_exempt_rows_need_no_scan(self):
        files = CountingSet(self.FILES)
        self.resolve("`batch-set-envelope.json`", files=files)
        self.resolve("`<family>/stdout.log`", "(none committed)", files=files)
        self.assertEqual(files.iterations, 0)

    def test_filename_normalizing_platform_matches_the_full_list(self):
        outside = "sim/deck-parity/run-b/c01/corner.inc"
        with mock.patch.object(cef.os, "path", ntpath):
            self.resolve("`<family>/stdout.log`", files=self.FILES | {outside})
        self.assertIn(outside, self.matched_paths())


class RealReceiptsTest(unittest.TestCase):
    def test_both_real_receipts_pass(self):
        files = deck_parity_files()
        self.assertTrue(files, "receipt artifact dirs missing from checkout")
        for doc in RECEIPT_DOCS:
            text = (REPO / "sim" / "deck-parity" / doc).read_text(encoding="utf-8")
            self.assertEqual(
                walk_files_tables(text, "sim/deck-parity", files)[0],
                [],
                f"{doc} must fully resolve",
            )

    def test_exemption_inventory(self):
        # The only intentional zero-match row in the repo is the full-grid
        # stdout row; the one-corner receipt has none.
        base = REPO / "sim" / "deck-parity"
        one = parse_files_tables((base / RECEIPT_DOCS[0]).read_text(encoding="utf-8"))
        grid = parse_files_tables((base / RECEIPT_DOCS[1]).read_text(encoding="utf-8"))
        self.assertEqual(sum(1 for _, ex in one[0][1] if ex), 0)
        self.assertEqual(sum(1 for _, ex in grid[0][1] if ex), 1)

    def test_full_grid_stdout_row_requires_exemption(self):
        # Without the (none committed) token the intentional stdout row
        # fails -- the exemption is what keeps main green.
        path = REPO / "sim" / "deck-parity" / RECEIPT_DOCS[1]
        text = path.read_text(encoding="utf-8")
        self.assertIn(cef.NONE_COMMITTED_TOKEN, text)
        stripped = text.replace(cef.NONE_COMMITTED_TOKEN, "(deliberately absent)")
        findings, _ = walk_files_tables(
            stripped, "sim/deck-parity", deck_parity_files()
        )
        self.assertEqual(
            [t for t, _ in findings], ["<family>/<corner-id>/stdout.log"]
        )


class FilesTableCoverageTest(unittest.TestCase):
    """The coverage line and the ungated-table warning (issue #372)."""

    def test_coverage_counts_from_the_error_walk(self):
        # One walk returns the findings and the counts together: 2 tables,
        # 1 non-exempt row, 1 exempt row, 1 unresolved token.
        doc = (
            receipt("run-a", "`missing.json`")
            + "\n"
            + receipt("run-b", "`ok.json`", "(none committed)")
        )
        findings, coverage = walk_files_tables(
            doc, "sim/deck-parity", ["sim/deck-parity/run-b/ok.json"]
        )
        self.assertEqual([t for t, _ in findings], ["missing.json"])
        self.assertEqual(
            coverage, cef.FilesTableCoverage(tables=2, rows=1, rows_exempt=1)
        )

    def test_coverage_clause_reports_counts(self):
        clause = cef.files_table_coverage_clause(
            cef.FilesTableCoverage(tables=3, rows=26, rows_exempt=1)
        )
        self.assertIn("3", clause)
        self.assertIn('receipt "Files in" tables gated', clause)
        self.assertIn("26 rows resolved", clause)
        self.assertIn("1 exempt row skipped", clause)
        zero = cef.files_table_coverage_clause(cef.FilesTableCoverage(0, 0, 0))
        self.assertIn('0 receipt "Files in" tables gated', zero)
        self.assertIn("0 rows resolved", zero)

    def test_coverage_clause_pluralizes_exempt_rows(self):
        clause = cef.files_table_coverage_clause(
            cef.FilesTableCoverage(tables=1, rows=2, rows_exempt=2)
        )
        self.assertIn("2 exempt rows skipped", clause)

    def test_main_success_line_uses_the_coverage_clause(self):
        source = inspect.getsource(cef.main)
        self.assertIn("files_table_coverage_clause", source)

    def test_matching_heading_produces_no_warning(self):
        self.assertEqual(
            ungated_headings(receipt("run-a", "`ok.json`")), []
        )

    def test_each_heading_deviation_warns_but_does_not_fail(self):
        # The five measured deviations (issue #372): the identical table
        # under each is invisible to the gate -- a warning naming the
        # heading, and zero findings (so the run still exits 0).
        deviations = [
            "## Files in `run-a`",  # no trailing slash
            "## Files in run-a/",  # no backticks
            "### Files in `run-a/`",  # h3
            "## Files committed in `run-a/`",  # extra words before
            "## Files in `run-a/` (committed bytes)",  # extra words after
        ]
        table = "| File | What |\n|---|---|\n| `whatever.json` | x |\n"
        for heading in deviations:
            text = f"{heading}\n\n{table}\n"
            unmatched = ungated_headings(text)
            self.assertEqual(
                unmatched, [(heading, cef.UNGATED_REASON_GRAMMAR)], heading
            )
            warning = cef.ungated_files_table_warning(
                "sim/deck-parity/r.md", *unmatched[0]
            )
            self.assertIn("sim/deck-parity/r.md", warning)
            self.assertIn(heading, warning)
            self.assertIn("Fix the heading", warning)
            findings, _ = walk_files_tables(
                text, "sim/deck-parity", ["sim/deck-parity/run-a/whatever.json"]
            )
            self.assertEqual(findings, [], heading)

    def test_table_with_no_preceding_heading_warns(self):
        text = "| File | What |\n|---|---|\n| `a.json` | x |\n"
        self.assertEqual(
            ungated_headings(text), [("", cef.UNGATED_REASON_GRAMMAR)]
        )

    def test_fenced_comment_between_heading_and_table_is_not_warned(self):
        # Issue #408 shape (1): a bash fence between a gated heading and
        # its table must not make the warning fire -- the gate gates this
        # table, so the warning shadowing the gate stays silent.
        text = (
            "## Files in `run-a/`\n\n"
            "```bash\n"
            "# regenerate\n"
            "./x.sh\n"
            "```\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `ok.json` | the thing |\n"
        )
        self.assertEqual(
            parse_files_tables(text), [("run-a", [(["ok.json"], False)])]
        )
        self.assertEqual(ungated_headings(text), [])

    def test_second_table_under_one_heading_warns(self):
        # Issue #408 shape (2): the parser consumes only the FIRST table
        # in a section, so a second "| File | What |" table under the same
        # gated heading is ungated and must be warned about.
        text = (
            "## Files in `run-a/`\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `a.json` | one |\n"
            "\nSome prose.\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `b.json` | two |\n"
        )
        self.assertEqual(
            parse_files_tables(text), [("run-a", [(["a.json"], False)])]
        )
        self.assertEqual(
            ungated_headings(text),
            [("## Files in `run-a/`", cef.UNGATED_REASON_CONSUMED)],
        )

    def test_second_table_message_tells_the_author_to_split_not_fix(self):
        # Issue #415: for the #408 shape (2) the heading DOES match the
        # gated grammar -- the ungated row is a SECOND table whose slot
        # the parser already consumed. The warning must name that cause
        # and the split-under-its-own-heading fix, not "Fix the heading"
        # (a no-op here: the heading is already correct).
        text = (
            "## Files in `run-a/`\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `a.json` | one |\n"
            "\nSome prose.\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `b.json` | two |\n"
        )
        unmatched = ungated_headings(text)
        self.assertEqual(
            unmatched, [("## Files in `run-a/`", cef.UNGATED_REASON_CONSUMED)]
        )
        warning = cef.ungated_files_table_warning(
            "sim/deck-parity/r.md", *unmatched[0]
        )
        self.assertIn("## Files in `run-a/`", warning)
        self.assertNotIn("Fix the heading", warning)
        self.assertIn("own '## Files in `<dir>/`' heading", warning)

    def test_fenced_table_example_is_not_warned(self):
        # Issue #420: a "| File | What |" row inside a fenced example
        # after the section's real table is fenced text, not a second
        # table -- the warning must stay silent for it.
        text = (
            "## Files in `run-a/`\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `a.json` | one |\n"
            "\nExample of the shape to avoid:\n\n"
            "```\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `b.json` | two |\n"
            "```\n"
        )
        self.assertEqual(ungated_headings(text), [])

    def test_fenced_tilde_table_example_is_not_warned(self):
        # Same shape with a ~~~ fence: fence tracking covers both fence
        # characters.
        text = (
            "## Files in `run-a/`\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `a.json` | one |\n"
            "\n~~~\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `b.json` | two |\n"
            "~~~\n"
        )
        self.assertEqual(ungated_headings(text), [])

    def test_fenced_info_string_fence_is_tracked(self):
        # An opening fence with an info string (```markdown) still opens
        # a fence; its content must be suppressed too.
        text = (
            "## Files in `run-a/`\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `a.json` | one |\n"
            "\n```markdown\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `b.json` | two |\n"
            "```\n"
        )
        self.assertEqual(ungated_headings(text), [])

    def test_unterminated_fence_suppresses_later_rows(self):
        # An unclosed fence runs to end of document (CommonMark), so the
        # rows after it are fenced text, not tables.
        text = (
            "## Files in `run-a/`\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `a.json` | one |\n"
            "\nExample:\n\n"
            "```\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `b.json` | two |\n"
        )
        self.assertEqual(ungated_headings(text), [])

    def test_real_second_table_after_fenced_example_still_warns(self):
        # Regression: fence suppression must not swallow a REAL second
        # table sitting outside the fence -- only that one is ungated.
        text = (
            "## Files in `run-a/`\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `a.json` | one |\n"
            "\nExample of the shape to avoid:\n\n"
            "```\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `b.json` | two |\n"
            "```\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `c.json` | three |\n"
        )
        self.assertEqual(
            ungated_headings(text),
            [("## Files in `run-a/`", cef.UNGATED_REASON_CONSUMED)],
        )

    def test_fenced_hash_line_is_quoted_for_a_later_ungated_table(self):
        # Issue #1293: the heading named in the warning is the nearest
        # preceding "#" line, even one inside an already-closed fence.
        text = (
            "## Files in `run-a/`\n\n"
            "```sh\n"
            "# regenerate the records\n"
            "```\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `a.json` | one |\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `b.json` | two |\n"
        )
        self.assertEqual(
            ungated_headings(text),
            [("# regenerate the records", cef.UNGATED_REASON_GRAMMAR)],
        )

    def test_fenced_example_between_heading_and_real_table_warns_consumed(self):
        # Issue #423: the gate's walk (walk_files_table_sections) is
        # fence-blind, so a fenced "| File | What |" example between the
        # gated heading and the section's real table OPENS the section's
        # table slot -- the walk consumes the fenced rows as the table.
        # The real table after the fence is then the "second table" shape
        # and warns CONSUMED, exactly as it did before the #420
        # forward-scan fix; #420 changed only which rows the forward scan
        # itself reports, not what the walk consumes.
        text = (
            "## Files in `run-a/`\n\n"
            "~~~\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `b.json` | two |\n"
            "~~~\n\n"
            "| File | What |\n"
            "|---|---|\n"
            "| `a.json` | one |\n"
        )
        # header_line 3 is the FENCED "| File | What |" line: the fenced
        # row did open the slot.
        self.assertEqual(
            list(cef.walk_files_table_sections(text)),
            [("run-a", 3, [(["b.json"], False)])],
        )
        self.assertEqual(
            ungated_headings(text),
            [("## Files in `run-a/`", cef.UNGATED_REASON_CONSUMED)],
        )

    def test_is_receipt_doc_scope(self):
        docs = {
            "sim/deck-parity/20261114-tt_25c_3.30v.md": True,  # top-level receipt
            "sim/deck-parity/README.md": False,  # excluded
            "sim/deck-parity/20261115-full-grid/parity-compare.md": False,  # nested
            "sim/macro-smoke/README.md": False,  # other experiment
            "README.md": False,  # repo root
        }
        for doc, expected in docs.items():
            self.assertEqual(cef.is_receipt_doc(doc), expected, doc)

    def test_non_receipt_readme_tables_stay_silent(self):
        # The three sim/*/README.md directory listings are not receipts:
        # they carry | File | What | tables under unmatched headings, and
        # the warning must emit nothing for them (issue #372 AC).
        for readme in (
            "sim/access-power/README.md",
            "sim/macro-smoke/README.md",
            "sim/min-clock-pulse/README.md",
        ):
            text = (REPO / readme).read_text(encoding="utf-8")
            self.assertTrue(
                ungated_headings(text),
                f"{readme} fixture: expected an ungated-shaped table",
            )
            self.assertFalse(cef.is_receipt_doc(readme), f"{readme} must be out of scope")

    def test_collector_free_walk_keeps_errors_and_empty_set_still_warns(self):
        # A non-receipt collects no header positions but still resolves its
        # rows; a receipt that gates nothing has an empty set, not None.
        table = "| File | What |\n|---|---|\n| `gone.log` | x |\n"
        errors: list[str] = []
        warnings: list[str] = []
        cef.check_receipt_files_tables(
            "sim/x/README.md", f"## Files in `run/`\n\n{table}", set(), errors, warnings
        )
        cef.check_receipt_files_tables(
            "sim/deck-parity/r.md", f"## Other\n\n{table}", set(), errors, warnings
        )
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("sim/x/README.md", errors[0])
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("sim/deck-parity/r.md", warnings[0])

    def test_live_receipts_emit_no_warnings(self):
        # Only the warnings are under test: the stand-in file list resolves
        # nothing, so the errors it produces are not asserted.
        tracked = set(p.relative_to(REPO).as_posix()
                      for p in (REPO / "sim" / "deck-parity").glob("*.md"))
        errors: list[str] = []
        warnings: list[str] = []
        cef.check_markdown_docs(tracked, errors, warnings)
        self.assertEqual(warnings, [])

    def test_live_coverage_is_nonzero_and_consistent(self):
        # Same walk, both outputs: the counts must equal the per-doc parse
        # totals, and the shipped tree must gate every receipt table.
        _, coverage = walk_files_tables(
            (REPO / "sim" / "deck-parity" / "20261115-full-grid.md").read_text(
                encoding="utf-8"
            ),
            "sim/deck-parity",
            [],
        )
        self.assertEqual(coverage.tables, 1)
        self.assertEqual(coverage.rows + coverage.rows_exempt, 10)


class LinkCheckDocsTest(unittest.TestCase):
    def test_every_document_loom_does_not_manage_is_checked(self):
        own = {
            "ROADMAP.md",
            "spec/sram.md",
            "sim/README.md",
            "sim/pex/README.md",
            "manifests/artifacts/run.summary.md",
            ".github/PULL_REQUEST_TEMPLATE.md",
        }
        loom = {
            ".agents/skills/loom-accelerate/SKILL.md",
            ".claude/skills/repo/SKILL.md",
            ".loom/README.md",
            ".github/CONFIGURATION.md",
        }
        other = {"package.json", "sim/README.md.bak", ".loom/config.json"}
        self.assertEqual(cef.link_check_docs(own | loom | other), own)


class MarkdownLinkLookupTest(unittest.TestCase):
    def test_resolves_only_after_direct_lookup_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "present.md").touch()
            (root / "alias.md").symlink_to("present.md")
            (root / "dangling.md").symlink_to("gone.md")
            text = (
                "[direct](present.md) [alias](alias.md#section) "
                "[normalized](missing/../present.md) [dangling](dangling.md)"
            )
            errors = []
            with mock.patch.object(cef, "REPO_ROOT", root), mock.patch.object(
                Path, "resolve", autospec=True, side_effect=Path.resolve
            ) as resolve:
                cef.check_markdown_links("README.md", text, errors)

            self.assertEqual(resolve.call_args_list, [
                mock.call(root / "missing/../present.md"),
                mock.call(root / "dangling.md"),
            ])
            self.assertEqual(errors, [
                "broken relative link in README.md: target 'dangling.md' "
                f"does not resolve to an existing file ({root / 'gone.md'})"
            ])


class ScratchRepoFixture(unittest.TestCase):
    """A scratch tree standing in for the repo, with the gate patched onto it.

    The base tree is the root README, linking to `RECEIPT`, and every
    deliverable README. A document written through `write` is recorded in
    `self.texts` and, the first time it is written, committed -- appended to
    `self.tracked`, the committed file list; a subclass appends the paths it
    creates by other means. The gate reads that list when it runs, so a
    document written after setUp is still committed.
    """

    RECEIPT: str

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.texts: dict[str, str] = {}
        self.tracked: list[str] = []
        self.write("README.md", f"# Fixture\n\nSee [the receipt]({self.RECEIPT}).\n")
        for d in cef.DELIVERABLE_DIRS:
            self.write(f"{d}/README.md", f"# {d}\n")
        gate = mock.patch.multiple(
            cef, REPO_ROOT=self.tmp, tracked_files=lambda: set(self.tracked)
        )
        gate.start()
        self.addCleanup(gate.stop)
        # The scratch tree's own (empty) raw-run-output baseline, written
        # beside the gate but never tracked: the real one lists the real
        # tree, and a scratch run must not see it.
        self.set_baseline()

    def set_baseline(self, *paths: str) -> None:
        """Pin each path to the bytes it holds in the scratch tree right now,
        the way the real baseline pins the committed bytes."""
        path = self.tmp / cef.RAW_BASELINE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "# fixture baseline\n"
            + "".join(f"{cef.sha256_of(self.tmp / p)}  {p}\n" for p in paths),
            encoding="utf-8",
        )

    def write(self, rel: str, text: str) -> None:
        path = self.tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if rel not in self.texts:
            self.tracked.append(rel)
        self.texts[rel] = text


class SingleReadTest(ScratchRepoFixture):
    """The entry point reads each Markdown document once (issue #672).

    A scratch tree stands in for the repo: one receipt carrying a broken
    link, an unresolved "Files in" token and an ungated table, plus a
    document that cannot be read. `Path.read_text` is wrapped to record
    every read, so the assertions pin the property the issue is about --
    one read attempt per document -- alongside the diagnostics the
    refactor must leave alone.
    """

    RECEIPT = "sim/deck-parity/20261214-fixture.md"
    UNREADABLE = "spec/decisions/unreadable.md"
    RECEIPT_TEXT = (
        "# Fixture receipt\n\n"
        "See [gone](gone.md).\n\n"
        "## Files in `20261214-fixture/`\n\n"
        "| File | What |\n"
        "|---|---|\n"
        "| `missing.json` | the envelope |\n\n"
        "## Committed bytes\n\n"
        "| File | What |\n"
        "|---|---|\n"
        "| `other.json` | not gated |\n"
    )

    def setUp(self):
        super().setUp()
        self.write(self.RECEIPT, self.RECEIPT_TEXT)
        # A directory where a tracked document should be: read_text() fails
        # on it whoever runs the check, root or not (a chmod 000 file would
        # still be readable as root).
        (self.tmp / self.UNREADABLE).mkdir(parents=True)
        self.tracked.append(self.UNREADABLE)

        self.reads: list[str] = []
        read_text = Path.read_text

        def counting_read_text(path, *args, **kwargs):
            self.reads.append(path.as_posix())
            return read_text(path, *args, **kwargs)

        counted = mock.patch.object(Path, "read_text", counting_read_text)
        counted.start()
        self.addCleanup(counted.stop)

        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.stdout), contextlib.redirect_stderr(
            self.stderr
        ):
            self.rc = cef.main()

    def read_counts(self) -> Counter:
        """read_text() calls per repo-relative path."""
        return Counter(read[len(f"{self.tmp}/"):] for read in self.reads)

    def test_each_document_is_read_once(self):
        scope = cef.link_check_docs(set(self.tracked))
        for doc in (self.RECEIPT, self.UNREADABLE):
            self.assertIn(doc, scope)
        self.assertEqual(self.read_counts(), Counter({doc: 1 for doc in scope}) + Counter({cef.RAW_BASELINE: 1}))

    def test_unreadable_document_is_reported_once(self):
        self.assertEqual(self.rc, 1)
        read_errors = [
            line
            for line in self.stderr.getvalue().splitlines()
            if "could not read" in line
        ]
        self.assertEqual(len(read_errors), 1, read_errors)
        self.assertTrue(
            read_errors[0].startswith(f"  - could not read {self.UNREADABLE}: "),
            read_errors[0],
        )

    def test_link_table_and_warning_diagnostics_are_unchanged(self):
        receipt = self.RECEIPT
        expected = [
            (
                f"warning: ungated receipt table in {receipt}: a \"| File | What |\" "
                f'table sits under heading \'## Committed bytes\', which does not '
                "match the gated '## Files in `<dir>/`' heading grammar -- the "
                "table is NOT checked by the receipt files gate. Fix the heading "
                "(## Files in `<receipt-dir>/`) or document the artifacts in prose "
                "if they are not a committed-bytes inventory"
            ),
            "evidence-format check FAILED:",
            "",
            (
                f"  - broken relative link in {receipt}: target 'gone.md' does not "
                "resolve to an existing file "
                f"({self.tmp}/sim/deck-parity/gone.md)"
            ),
            (
                "  - could not read spec/decisions/unreadable.md: [Errno 21] Is a "
                f"directory: '{self.tmp / self.UNREADABLE}'"
            ),
            (
                f'  - unresolved "Files in" table entry in {receipt}: '
                "'missing.json' matches no committed file (pattern "
                "'sim/deck-parity/20261214-fixture/missing.json' resolved to 0 "
                "files); commit the artifact, or annotate the row's What cell with "
                "'(none committed)' if nothing is intentionally committed for it"
            ),
            "",
            "3 error(s)",
        ]
        self.assertEqual(self.stderr.getvalue().splitlines(), expected)
        self.assertEqual(self.stdout.getvalue(), "")

    def test_both_checks_use_the_same_text_before_the_next_read(self):
        tracked = set(self.tracked)
        checked = []
        check_tables = cef.check_receipt_files_tables

        def record_tables(doc, text, *args):
            self.assertEqual(self.reads[-1], (self.tmp / doc).as_posix())
            linked_doc, linked_text, _ = links.call_args.args
            self.assertEqual(linked_doc, doc)
            self.assertIs(linked_text, text)
            self.assertEqual(text, self.texts[doc])
            checked.append(doc)
            return check_tables(doc, text, *args)

        with mock.patch.object(
            cef, "check_markdown_links", wraps=cef.check_markdown_links
        ) as links, mock.patch.object(cef, "check_receipt_files_tables", record_tables):
            cef.check_markdown_docs(tracked, [], [])
        readable = cef.link_check_docs(tracked) - {self.UNREADABLE}
        self.assertEqual(checked, sorted(readable))


class SingleWalkTest(ScratchRepoFixture):
    """The entry point walks each receipt's sections once (issue #702).

    A scratch tree stands in for the repo, as in SingleReadTest: one
    receipt carrying a missing "Files in" token, a second table and a
    fenced example. `walk_files_table_sections` is wrapped to record
    every walk, so the assertions pin the property the issue is about --
    one walk per document, feeding both the inventory gate and the
    advisory warning -- alongside the exit status, diagnostics and
    coverage totals the refactor must leave alone.
    """

    RECEIPT = "sim/deck-parity/20261215-fixture.md"
    ARTIFACT = "sim/deck-parity/20261215-fixture/present.json"
    # The synthetic receipt from the issue: a gated table with one committed
    # and one missing file, a second table under the same heading (ungated,
    # warned) and a fenced "| File | What |" example (not a table, silent).
    RECEIPT_TEXT = (
        "# Fixture receipt\n\n"
        "## Files in `20261215-fixture/`\n\n"
        "| File | What |\n"
        "|---|---|\n"
        "| `present.json` | the envelope |\n"
        "| `missing.json` | not committed |\n"
        "\nAlso committed:\n\n"
        "| File | What |\n"
        "|---|---|\n"
        "| `second.json` | a second table under one heading |\n"
        "\nExample of the shape to avoid:\n\n"
        "```\n"
        "| File | What |\n"
        "|---|---|\n"
        "| `fenced.json` | illustrative only |\n"
        "```\n"
    )
    # Nothing wrong but an ungated table: the run passes, and the warning
    # is its only stderr output.
    WARNING_ONLY_TEXT = (
        "# Fixture receipt\n\n"
        "## Files in `20261215-fixture/`\n\n"
        "| File | What |\n"
        "|---|---|\n"
        "| `present.json` | the envelope |\n\n"
        "## Committed bytes\n\n"
        "| File | What |\n"
        "|---|---|\n"
        "| `other.json` | not gated |\n"
    )

    def setUp(self):
        super().setUp()
        artifact = self.tmp / self.ARTIFACT
        artifact.parent.mkdir(parents=True)
        artifact.write_text("{}\n", encoding="utf-8")
        self.tracked.append(self.ARTIFACT)

        self.walks: list[str] = []
        walk = cef.walk_files_table_sections

        def counting_walk(doc_text, *args, **kwargs):
            self.walks.append(doc_text)
            return walk(doc_text, *args, **kwargs)

        counted = mock.patch.object(cef, "walk_files_table_sections", counting_walk)
        counted.start()
        self.addCleanup(counted.stop)

    def run_gate(self, receipt_text: str) -> tuple[int, str, str]:
        """Write the receipt and run the entry point over the scratch tree;
        return its exit status and output. `self.walks` holds the section
        walks the run made, one entry per call."""
        self.write(self.RECEIPT, receipt_text)
        self.walks.clear()
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = cef.main()
        return rc, stdout.getvalue(), stderr.getvalue()

    def test_each_document_is_walked_once(self):
        self.run_gate(self.RECEIPT_TEXT)
        # The Markdown scope: every document the fixture writes.
        scope = cef.link_check_docs(set(self.tracked))
        self.assertEqual(
            scope,
            {"README.md", self.RECEIPT, *(f"{d}/README.md" for d in cef.DELIVERABLE_DIRS)},
        )
        self.assertEqual(
            Counter(self.walks), Counter({self.texts[p]: 1 for p in scope})
        )

    def test_missing_file_fails_and_only_the_second_table_warns(self):
        rc, stdout, stderr = self.run_gate(self.RECEIPT_TEXT)
        receipt = self.RECEIPT
        self.assertEqual(rc, 1)
        self.assertEqual(stdout, "")
        self.assertEqual(
            stderr.splitlines(),
            [
                (
                    f"warning: ungated receipt table in {receipt}: a second "
                    '"| File | What |" table sits under heading '
                    "'## Files in `20261215-fixture/`', which does match the "
                    "gated heading grammar -- but only the section's first table "
                    "is checked by the receipt files gate, so this one is NOT "
                    "checked. Split it under its own '## Files in `<dir>/`' "
                    "heading, or document the artifacts in prose if they are "
                    "not a committed-bytes inventory"
                ),
                "evidence-format check FAILED:",
                "",
                (
                    f'  - unresolved "Files in" table entry in {receipt}: '
                    "'missing.json' matches no committed file (pattern "
                    "'sim/deck-parity/20261215-fixture/missing.json' resolved "
                    "to 0 files); commit the artifact, or annotate the row's "
                    "What cell with '(none committed)' if nothing is "
                    "intentionally committed for it"
                ),
                "",
                "1 error(s)",
            ],
        )

    def test_warning_only_run_passes_with_unchanged_coverage(self):
        rc, stdout, stderr = self.run_gate(self.WARNING_ONLY_TEXT)
        self.assertEqual(rc, 0)
        self.assertEqual(
            stderr.splitlines(),
            [
                (
                    f"warning: ungated receipt table in {self.RECEIPT}: a "
                    '"| File | What |" table sits under heading '
                    "'## Committed bytes', which does not match the gated "
                    "'## Files in `<dir>/`' heading grammar -- the table is "
                    "NOT checked by the receipt files gate. Fix the heading "
                    "(## Files in `<receipt-dir>/`) or document the artifacts "
                    "in prose if they are not a committed-bytes inventory"
                )
            ],
        )
        passed = (
            "evidence-format check passed: 9 tracked files, 6 deliverable "
            "READMEs present, no new raw run output (0 grandfathered, bytes "
            "as pinned), no broken relative "
            "doc links, every receipt \"Files in\" table entry resolves to "
            "committed files (1 receipt \"Files in\" tables gated, 1 rows "
            "resolved)"
        )
        self.assertTrue(stdout.startswith(passed), stdout)


class BenchAttestationTest(unittest.TestCase):
    """The item-9 gate (issue #357): every tracked
    sim/**/testbench/tb_* bench -- any experiment depth under sim/
    (issue #392) -- must be pinned by sim/testbenches.signoff.json."""

    PINNED = {
        "sim/README.md",
        "sim/lib/pdk_pin.txt",
        "sim/lib/run_corner_sweep.sh",
        "sim/macro-smoke/testbench/tb_ctrl_pulse.klt.spice",
        "sim/pex/access-time/testbench/tb_read_access_time.pex.spice",
        "sim/wordline-rc/testbench/tb_wl_rc_row64_x1.klt.spice",
    }
    BENCHES = {
        "sim/macro-smoke/testbench/tb_ctrl_pulse.klt.spice",
        "sim/pex/access-time/testbench/tb_read_access_time.pex.spice",
        "sim/wordline-rc/testbench/tb_wl_rc_row64_x1.klt.spice",
    }

    def test_exact_match_yields_no_gaps(self):
        self.assertEqual(cef.attestation_gaps(self.BENCHES, self.PINNED), [])

    def test_missing_bench_yields_one_gap_naming_it(self):
        benches = self.BENCHES | {
            "sim/access-power/testbench/tb_access_power.klt.spice"
        }
        self.assertEqual(
            cef.attestation_gaps(benches, self.PINNED),
            ["sim/access-power/testbench/tb_access_power.klt.spice"],
        )

    def test_pinned_non_bench_not_reported_spurious(self):
        # Gaps are computed over benches only: the wrapper's non-bench
        # pins (sim/README.md, sim/lib/*) are never flagged as extra.
        self.assertEqual(cef.attestation_gaps(set(), self.PINNED), [])

    def test_dut_copy_without_tb_prefix_is_not_a_bench(self):
        # sram_256x32.noarray.spice sits in testbench/ dirs but is an
        # array-stripped DUT netlist, not a bench -- the tb_ prefix rule
        # keeps it out of the bench set (issue #357, Out of Scope).
        for path in (
            "sim/macro-smoke/testbench/sram_256x32.noarray.spice",
            "sim/write-pulse/testbench/sram_256x32.noarray.spice",
        ):
            self.assertFalse(cef.is_bench_path(path), path)
        tracked = {
            *self.BENCHES,
            "sim/macro-smoke/testbench/sram_256x32.noarray.spice",
        }
        self.assertEqual(cef.attestation_gaps(tracked, self.PINNED), [])

    def test_bench_path_requires_at_least_one_experiment_level(self):
        # One experiment level (the classic shape) ...
        self.assertTrue(
            cef.is_bench_path(
                "sim/min-clock-pulse/testbench/tb_min_clk_h10_l10.klt.spice"
            )
        )
        # ... and any deeper nesting (issue #392: sim/pex/<experiment>/).
        self.assertTrue(
            cef.is_bench_path(
                "sim/pex/access-time/testbench/tb_read_access_time.pex.spice"
            )
            and cef.is_bench_path(
                "sim/a/b/c/testbench/tb_x.spice"
            )
        )
        # Still not benches: no experiment level at all, or outside sim/.
        self.assertFalse(cef.is_bench_path("sim/macro-smoke/tb_x.spice"))
        self.assertFalse(cef.is_bench_path("sim/testbench/tb_x.spice"))
        self.assertFalse(cef.is_bench_path("design/testbench/tb_x.spice"))

    def test_double_extension_name_is_a_bench(self):
        # The tb_ prefix rule is prefix-only: a `tb_*.pex.spice`
        # double-extension name (the klt-pex-native access-time benches,
        # issue #392) is a bench like any other.
        self.assertTrue(
            cef.is_bench_path(
                "sim/pex/access-time/testbench/tb_read_access_time.pex.spice"
            )
        )

    def test_testbench_dir_without_tb_files_yields_no_benches(self):
        tracked = {
            "sim/pex/write-margin/testbench/dut_copy.spice",
            "sim/macro-smoke/testbench/sram_256x32.noarray.spice",
        }
        self.assertEqual(cef.attestation_gaps(tracked, set()), [])

    def test_repo_wrapper_pins_every_committed_bench(self):
        # The shipped tree must satisfy the gate: walk the checkout (no
        # git) at every depth and compare against the committed wrapper.
        tracked = {
            p.relative_to(REPO).as_posix()
            for p in (REPO / "sim").glob("**/testbench/*")
            if p.is_file()
        }
        # Against an empty pinned set every bench is a gap.
        benches = cef.attestation_gaps(tracked, set())
        self.assertTrue(benches, "no benches found -- fixture broken")
        self.assertIn(
            "sim/pex/access-time/testbench/tb_read_access_time.pex.spice",
            benches,
            "nested walk missed the sim/pex benches -- fixture broken",
        )
        pinned = cef.pinned_attestation_paths(cef.TESTBENCH_ATTESTATION)
        self.assertEqual(cef.attestation_gaps(tracked, pinned), [])


class EnumerationTest(unittest.TestCase):
    def test_docstring_and_success_message_enumerate_the_check(self):
        self.assertIn("Files in", cef.__doc__ or "")
        self.assertIn("Files in", inspect.getsource(cef.main))


class RawRunOutputKindTest(unittest.TestCase):
    """Check 2's classifier (issue #262): what counts as raw run output.

    Pure helper over path strings: every name a run's writers fix classifies
    under its kind, and a reduced record, a request, a snapshot or anything
    outside the evidence directories does not.
    """

    def test_klt_sim_reports(self):
        for path in (
            "sim/macro-smoke/corners/20261222-033730-7051582/klt-sim-report.json",
            "sim/deck-parity/20261221-pex-write-margin/pex-write-margin-schematic/report.json",
            "layout/reports/klt-sim-report.json",
        ):
            with self.subTest(path=path):
                self.assertEqual(cef.raw_run_output_kind(path), "klt sim report")

    def test_batch_bookkeeping(self):
        for name in (
            "batch-receipt-klt-sim-6aaade7a8230.json",
            "batch-receipt.json",
            "batch-run-history.json",
            "batch-set-b.json",
            "batch-shards.json",
            "batch-complete.json",
            "shard-map.initial-submit.json",
            "set-manifest.json",
        ):
            with self.subTest(name=name):
                self.assertEqual(
                    cef.raw_run_output_kind(f"sim/macro-timing/corners/id/arc_a_r/{name}"),
                    "batch bookkeeping",
                )

    def test_unit_tree_files(self):
        for name in (
            "unit.json",
            "stdout.bin",
            "stderr.bin",
            "result-lines.txt",
            "read_snm_sweep.txt",
        ):
            with self.subTest(name=name):
                self.assertEqual(
                    cef.raw_run_output_kind(f"sim/deck-parity/20261115-full-grid/read-snm/tt_25c_3.30v/{name}"),
                    "unit tree",
                )

    def test_logs_and_raw_dumps_wherever_they_sit(self):
        for path in (
            "sim/write-margin/corners/20261222-140345-5fd05e0a/tt_25c_3.30v.log",
            "sim/deck-parity/20261114-tt_25c_3.30v/write-margin/stdout.log",
            "sim/min-clock-pulse/corners/20261115-010427-185a422/local-stdout.log",
            "sim/access-power/corners/id/unit/out.spice.raw",
            "layout/reports/run.log",
            "measurements/x.vcd",
        ):
            with self.subTest(path=path):
                self.assertEqual(
                    cef.raw_run_output_kind(path), "raw/scratch simulator artifact"
                )

    def test_monte_carlo_raw_log_tree(self):
        for name in ("tt_25c_3.30v.log", "summary.json"):
            with self.subTest(name=name):
                self.assertEqual(
                    cef.raw_run_output_kind(f"sim/write-margin/mc/raw-logs/20261222-153210-bd8afa6f/{name}"),
                    "Monte Carlo raw log tree",
                )

    def test_monte_carlo_log_tree_matches_whole_components_only(self):
        for path, kind in (
            ("sim/write-margin/mc/raw-logs", "Monte Carlo raw log tree"),
            # The log tree takes precedence over the basename rules.
            ("sim/write-margin/mc/raw-logs/report.json", "Monte Carlo raw log tree"),
            ("sim/write-margin/premc/raw-logs/summary.json", None),
            ("sim/write-margin/mc/raw-logs-old/summary.json", None),
        ):
            with self.subTest(path=path):
                self.assertEqual(cef.raw_run_output_kind(path), kind)

    def test_batch_prefix_on_a_non_json_file_is_not_bookkeeping(self):
        for name in ("batch-notes.md", "shard-map.txt", "batch-receipt.JSON"):
            with self.subTest(name=name):
                self.assertIsNone(cef.raw_run_output_kind(f"sim/macro-timing/{name}"))

    def test_records_requests_and_snapshots_are_not_raw_output(self):
        for path in (
            "sim/macro-smoke/records/20261222-033730-7051582.md",
            "sim/macro-smoke/netlist-snapshots/20261222-033730-7051582.spice",
            "sim/macro-smoke/requests/ctrl_pulse.json",
            "sim/deck-parity/20261221-pex-write-margin/pex-write-margin-schematic/reduced.json",
            "sim/deck-parity/20261221-pex-write-margin/pex-write-margin-schematic/request.json",
            "sim/deck-parity/20261221-pex-write-margin/pex-write-margin-schematic/tt_25c_3.30v/corner.inc",
            "sim/pex/write-margin/corners/20261222-140345-5fd05e0a/inputs.json",
            "sim/vss-tie/20261222-131644-5fd05e0a/write-margin.tied/deck.spice",
            "sim/sa-offset/corners/20261221-233034-48a1ce9b/samples.tsv",
            "sim/write-margin/mc/samples/20261222-153210-bd8afa6f.json",
            "sim/write-margin/mc/yield-reports/20261222-153210-bd8afa6f.json",
            "manifests/artifacts/bitcell-leakage-20261224-092138-be1ab6ca.manifest.json",
            "scripts/ci/report.json",
            "design/netlist/x.log",
            "README.md",
        ):
            with self.subTest(path=path):
                self.assertIsNone(cef.raw_run_output_kind(path))


class RawRunOutputGateTest(unittest.TestCase):
    """Check 2 over a tracked set and a baseline (issue #262): pure helper.

    The output the baseline grandfathers passes while it holds its pinned
    bytes; a `klt sim` report, a unit tree file, a per-corner or per-sample
    log that is tracked and not in the baseline fails naming the file and the
    store, with or without a manifest; a grandfathered file whose bytes moved
    fails the same way -- the path alone cannot tell the committed bytes from
    a re-run's; and the baseline itself cannot rot.
    """

    # A real grandfathered per-corner log, so the pin is the committed bytes.
    GRANDFATHERED = "sim/access-time/corners/20260817-011948-4448966/tt_25c_3.30v.log"
    # The four batch receipts sim/pex/access-time/generate.sh used to
    # overwrite in place at a tracked path (issue #262).
    PEX_RECEIPTS = tuple(
        f"sim/pex/access-time/reports/klt-pex-artifacts/{name}/00-{name}.request/"
        f"{side}/batch-receipt.json"
        for name in ("read-access-time", "write-access-time")
        for side in ("extracted", "schematic")
    )

    def errors(self, tracked, baseline, root=None):
        errors: list[str] = []
        cef.check_raw_run_outputs(
            set(tracked), dict(baseline), errors, root=root or REPO
        )
        return errors

    @staticmethod
    def pins(root, *paths):
        """A baseline pinning each path to the bytes it holds under `root`."""
        return {path: cef.sha256_of(Path(root) / path) for path in paths}

    @classmethod
    def written_baseline(cls, root, pins):
        """`pins` as the baseline file under `root`, read back the way the
        gate reads it."""
        text = "".join(f"{sha}  {rel}\n" for rel, sha in pins.items())
        cls.scratch_file(root, cef.RAW_BASELINE, text)
        return cef.read_raw_baseline(root)

    @classmethod
    def scratch_file(cls, root, rel, text):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_grandfathered_output_passes(self):
        baseline = self.pins(REPO, self.GRANDFATHERED)
        self.assertEqual(
            self.errors([self.GRANDFATHERED, "sim/write-margin/records/x.md"], baseline),
            [],
        )

    def test_new_klt_sim_report_fails_with_or_without_a_manifest(self):
        # Whether or not manifests/artifacts/ names the run changes nothing:
        # the tracked bytes are what the gate sees.
        path = "sim/macro-smoke/corners/20261224-033730-7051582/klt-sim-report.json"
        baseline = self.pins(REPO, self.GRANDFATHERED)
        tracked = [path, self.GRANDFATHERED, "manifests/artifacts/macro-smoke-x.manifest.json"]
        errors = self.errors(tracked, baseline)
        self.assertEqual(errors, [cef.new_raw_output_message(path, "klt sim report")])
        self.assertIn("scripts/store_artifacts.py", errors[0])
        self.assertIn(cef.RAW_BASELINE, errors[0])

    def test_each_kind_of_new_output_fails(self):
        cases = {
            "sim/macro-timing/corners/20261224-123250-f385d44c/arc_a_r/report.json": "klt sim report",
            "sim/macro-timing/corners/20261224-123250-f385d44c/arc_a_r/batch-receipt-klt-sim-0.json": "batch bookkeeping",
            "sim/min-clock-pulse/corners/20261224-123251-f385d44c/set-manifest.json": "batch bookkeeping",
            "sim/deck-parity/20261224-x/read-snm/tt_25c_3.30v/stdout.bin": "unit tree",
            "sim/deck-parity/20261224-x/read-snm/tt_25c_3.30v/read_snm_sweep.txt": "unit tree",
            "sim/write-margin/corners/20261224-140345-5fd05e0a/tt_25c_3.30v.log": "raw/scratch simulator artifact",
            "sim/deck-parity/20261224-x/read-snm/stdout.log": "raw/scratch simulator artifact",
            "sim/write-margin/mc/raw-logs/20261224-153210-bd8afa6f/tt_25c_3.30v.log": "Monte Carlo raw log tree",
            "sim/write-margin/mc/raw-logs/20261224-153210-bd8afa6f/summary.json": "Monte Carlo raw log tree",
            "layout/reports/new/out.spice.raw": "raw/scratch simulator artifact",
        }
        errors = self.errors(list(cases), {})
        self.assertEqual(sorted(errors), sorted(cef.new_raw_output_message(p, k) for p, k in cases.items()))

    def test_stale_baseline_entry_fails(self):
        baseline = self.pins(REPO, self.GRANDFATHERED)
        errors = self.errors([], baseline)
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith(f"{cef.RAW_BASELINE}: {self.GRANDFATHERED} is no longer tracked"), errors[0])

    def test_baseline_entry_that_is_not_raw_output_fails(self):
        record = "sim/write-margin/records/x.md"
        errors = self.errors([record], {record: "0" * 64})
        self.assertEqual(len(errors), 1)
        self.assertIn("is not raw run output", errors[0])

    def test_missing_baseline_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(cef.read_raw_baseline(root), {})
            errors = self.errors([self.GRANDFATHERED], {}, root=root)
        self.assertEqual(
            errors,
            [
                f"{cef.RAW_BASELINE} is missing: grandfathered raw run output cannot be told from new",
                cef.new_raw_output_message(self.GRANDFATHERED, "raw/scratch simulator artifact"),
            ],
        )

    def test_changed_grandfathered_bytes_fail(self):
        """A re-run that overwrites a grandfathered file at its tracked path
        fails: the gate compares the pinned hash, not just the path."""
        for path in self.PEX_RECEIPTS:
            with self.subTest(path=path), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                committed = self.scratch_file(root, path, '{"job_id": "klt-sim-old"}\n')
                baseline = self.written_baseline(root, self.pins(root, path))
                self.assertEqual(self.errors([path], baseline, root), [])
                committed.write_text('{"job_id": "klt-sim-new"}\n', encoding="utf-8")
                found = cef.sha256_of(committed)
                errors = self.errors([path], baseline, root)
                self.assertEqual(errors, [cef.changed_raw_output_message(path, baseline[path], found)])
                # what the failure tells the author to do
                self.assertIn("scripts/store_artifacts.py", errors[0])
                self.assertIn(f"git checkout -- {path}", errors[0])
                self.assertIn("re-pinning the line is a decision, not a fix", errors[0])
                self.assertIn(f"pinned {baseline[path][:12]}, found {found[:12]}", errors[0])

    def test_baseline_line_without_a_hash_is_reported(self):
        """The pre-pin line form (a bare path) grandfathers nothing silently."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.scratch_file(root, self.GRANDFATHERED, "RESULT: stub\n")
            baseline_file = root / cef.RAW_BASELINE
            baseline_file.parent.mkdir(parents=True)
            for line in (self.GRANDFATHERED, f"not-a-hash  {self.GRANDFATHERED}"):
                with self.subTest(line=line):
                    baseline_file.write_text(f"{line}\n", encoding="utf-8")
                    baseline = cef.read_raw_baseline(root)
                    self.assertEqual(set(baseline), {self.GRANDFATHERED})
                    self.assertEqual(
                        self.errors([self.GRANDFATHERED], baseline, root),
                        [f"{cef.RAW_BASELINE}: {self.GRANDFATHERED} pins no content "
                         "hash; a line is `<sha256>  <path>`"],
                    )

    def test_unreadable_grandfathered_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            committed = self.scratch_file(root, self.GRANDFATHERED, "RESULT: stub\n")
            baseline = self.written_baseline(root, self.pins(root, self.GRANDFATHERED))
            committed.unlink()
            errors = self.errors([self.GRANDFATHERED], baseline, root)
        self.assertEqual(len(errors), 1)
        self.assertTrue(
            errors[0].startswith(
                f"{cef.RAW_BASELINE}: {self.GRANDFATHERED} is tracked but its "
                "bytes cannot be read"
            ),
            errors[0],
        )

    def test_real_baseline_is_one_hash_per_line(self):
        with open(REPO / cef.RAW_BASELINE, encoding="utf-8") as f:
            entries = [ln for ln in f.read().splitlines() if ln.strip() and not ln.startswith("#")]
        self.assertEqual(len(entries), 2175)
        for line in entries:
            with self.subTest(line=line[:80]):
                self.assertRegex(line, cef.RAW_BASELINE_LINE_RE)

    def test_committed_tree_is_exactly_the_baseline(self):
        """The gate passes on every file already tracked (issue #262): the
        raw run output in the real tree is the baseline, no more, no less,
        and every grandfathered file still holds its pinned bytes."""
        tracked = cef.tracked_files()
        baseline = cef.read_raw_baseline()
        self.assertEqual({p for p in tracked if cef.raw_run_output_kind(p)}, set(baseline))
        self.assertGreater(len(baseline), 2000)
        for path in self.PEX_RECEIPTS:
            self.assertEqual(baseline[path], cef.sha256_of(REPO / path))
        self.assertEqual(self.errors(list(tracked), baseline), [])


class StoredRunFixture(ScratchRepoFixture):
    """A run recorded the issue #262 way -- its raw output stored in the
    fleet artifact store, a manifest and the reduced record committed --
    passes the whole gate with no broker; the same run with its raw output
    committed fails on exactly that output.
    """

    RECEIPT = "sim/deck-parity/20261224-stored.md"
    RECORD = "sim/read-snm/records/20261224-120000-abcdef0.md"
    MANIFEST = "manifests/artifacts/deck-parity-20261224-stored.manifest.json"
    SUMMARY = "manifests/artifacts/deck-parity-20261224-stored.summary.md"
    RAW = (
        "sim/deck-parity/20261224-stored/read-snm/report.json",
        "sim/deck-parity/20261224-stored/read-snm/tt_25c_3.30v/stdout.bin",
    )
    RECEIPT_TEXT = (
        "# Fixture receipt\n\n"
        "The run's raw output is in the fleet artifact store "
        f"([the manifest](../../{MANIFEST})); nothing under the run directory "
        "is committed.\n\n"
        "## Files in `20261224-stored/`\n\n"
        "| File | What |\n"
        "|---|---|\n"
        "| `read-snm/report.json`, `read-snm/tt_25c_3.30v/stdout.bin` | stored in "
        "the artifact store, not committed (none committed) |\n"
    )

    def run_stored_run(self, *committed_raw: str) -> tuple[int, str, str]:
        self.write(self.RECEIPT, self.RECEIPT_TEXT)
        self.write(self.MANIFEST, '{"schema_version": 1, "entries": []}\n')
        self.write(self.SUMMARY, "# Stored evidence\n\nSee [the manifest](deck-parity-20261224-stored.manifest.json).\n")
        self.write(self.RECORD, "# Record 20261224-120000-abcdef0\n\n- **Record ID**: 20261224-120000-abcdef0\n")
        for rel in committed_raw:
            self.write(rel, "{}\n")
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = cef.main()
        return rc, stdout.getvalue(), stderr.getvalue()

    def test_stored_run_passes_without_committed_bytes(self):
        rc, stdout, stderr = self.run_stored_run()
        self.assertEqual((rc, stderr), (0, ""))
        self.assertIn("no new raw run output (0 grandfathered, bytes as pinned)", stdout)
        self.assertIn("1 receipt \"Files in\" tables gated, 0 rows resolved, 1 exempt row skipped", stdout)

    def test_the_same_run_with_committed_raw_output_fails(self):
        rc, _stdout, stderr = self.run_stored_run(*self.RAW)
        self.assertEqual(rc, 1)
        for rel, kind in zip(self.RAW, ("klt sim report", "unit tree")):
            self.assertIn(cef.new_raw_output_message(rel, kind), stderr)
        self.assertNotIn("unresolved", stderr)

    def test_a_rewritten_grandfathered_file_fails_the_whole_gate(self):
        """A grandfathered raw file passes while it holds its pinned bytes;
        the same tree fails on exactly that file once a re-run has
        overwritten it (issue #262: the gate compares content, not path)."""
        receipt = RawRunOutputGateTest.PEX_RECEIPTS[0]
        committed, rerun = '{"job_id": "klt-sim-old"}\n', '{"job_id": "klt-sim-new"}\n'
        self.write(receipt, committed)
        self.set_baseline(receipt)
        rc, stdout, stderr = self.run_stored_run()
        self.assertEqual((rc, stderr), (0, ""))
        self.assertIn("no new raw run output (1 grandfathered, bytes as pinned)", stdout)
        self.write(receipt, rerun)
        rc, _stdout, stderr = self.run_stored_run()
        self.assertEqual(rc, 1)
        self.assertEqual(stderr.count("  - "), 1, stderr)
        self.assertIn(cef.changed_raw_output_message(
            receipt, hashlib.sha256(committed.encode()).hexdigest(),
            hashlib.sha256(rerun.encode()).hexdigest()), stderr)


if __name__ == "__main__":
    unittest.main()
