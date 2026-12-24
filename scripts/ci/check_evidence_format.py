#!/usr/bin/env python3
"""Validate repo-hygiene and evidence-record format invariants for gf180-sram.

Added for issue #28 (T1 checklist item 10) and run by the `evidence-record
format` CI job. Pure Python over committed files: no ngspice, no PDK, no
`klt`. These are format checks only; the spec tier verdict over the evidence
is graded by `klt signoff`, via scripts/ci/check-signoff-freshness.sh.

Index of checks (the numbers are cited by other docs; the detailed rules sit
beside the code that enforces them):

  1. Every deliverable directory (DELIVERABLE_DIRS) carries a README.md.
  2. No raw run output is newly committed under the evidence directories:
     every tracked file that is a `klt sim` report, a batch receipt, a unit
     tree file, a run log or a raw/scratch simulator artifact must be
     grandfathered in scripts/ci/raw-run-output-baseline.txt, and a
     grandfathered file must still hold the bytes it is pinned there with
     (issue #262).
  3. Relative markdown links between tracked docs resolve.
  4. `sim/signoff-summary.md` is in sync with its generator (DERIVED_FILES).
  5. `measurements/characterization-report.md` is in sync with its generator.
  6. `sim/signoff-sim-envelope.json` is in sync with its generator.
  7. File references in non-exempt receipt "Files in `<dir>/`" rows
     resolve to committed files.
  8. `sim/testbenches.signoff.json` attests every tracked sim testbench.

Checks 4-6 share one shape: re-render a committed derived artifact from the
records it derives from, byte-compare, and fail with the regeneration command
attached. A new derived artifact belongs in DERIVED_FILES as another check of
that shape.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Iterator, NamedTuple

# sys.path bootstrap only (#337): the fixed depth survives just here, where a
# wrong depth is a loud ImportError instead of a silently wrong tree.
SIM_LIB = Path(__file__).resolve().parents[2] / "sim" / "lib"
sys.path.insert(0, str(SIM_LIB))
from repo_root import find_repo_root  # noqa: E402  (path-injected import)

REPO_ROOT = find_repo_root(Path(__file__))

# Top-level directories that must always carry a README.md describing scope.
DELIVERABLE_DIRS = ["design", "sim", "layout", "views", "measurements", "signoff"]

# Directories that hold evidence records (per CLAUDE.md: "sim/ results are
# append-only evidence") and are therefore subject to the raw-artifact check.
EVIDENCE_DIRS = ["sim", "layout", "measurements"]

# Extensions that are raw/scratch simulator output, mirroring the
# *.raw / *.log / *.vcd / *.vvp rules in .gitignore. Every one of them is
# raw run output under check 2, whatever directory it sits in.
RAW_ARTIFACT_EXTENSIONS = {".raw", ".log", ".vcd", ".vvp"}

# Raw run output (issue #262): what a run or its `klt sim` client wrote, as
# opposed to the reduced records git is the append-only keeper of. New raw
# output goes to the fleet artifact store through scripts/store_artifacts.py
# (manifests/README.md); the output already committed when the store was
# adopted is grandfathered by path and content hash in RAW_BASELINE and never
# rewritten. Classified by name, because the name is what each writer fixes:
# `klt sim` names its report, its batch bookkeeping and every unit's streams,
# and the deck-mode minters name their per-corner logs.
RAW_RUN_OUTPUT_NAMES = {
    "klt-sim-report.json": "klt sim report",
    "report.json": "klt sim report",
    "unit.json": "unit tree",
    "stdout.bin": "unit tree",
    "stderr.bin": "unit tree",
    "result-lines.txt": "unit tree",
    "set-manifest.json": "batch bookkeeping",
}
RAW_RUN_OUTPUT_PREFIXES = {
    "batch-": "batch bookkeeping",  # batch-receipt*.json, batch-set*.json, ...
    "shard-map": "batch bookkeeping",
}
# The deck-mode engine's own sweep data file (`wrdata`) inside a unit.
RAW_RUN_OUTPUT_SUFFIX = "_sweep.txt"
# The retired Monte Carlo pool's per-sample log tree (logs and its summary).
MC_RAW_LOGS_DIRS = ("mc", "raw-logs")
RAW_BASELINE = "scripts/ci/raw-run-output-baseline.txt"
# A baseline line, in sha256sum's form: the pinned content hash of the
# grandfathered file, two spaces, its repo-relative path. The hash is what
# keeps a generator that still names a grandfathered path from overwriting it:
# the path alone cannot tell the committed bytes from a re-run's.
RAW_BASELINE_LINE_RE = re.compile(r"^([0-9a-f]{64})  (\S.*)$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

# Markdown/doc files to link-check. Kept to design-relevant docs (not the
# Loom-managed .loom/ or .claude/ trees, which are out of this issue's scope).
LINK_CHECK_GLOBS = [
    "README.md",
    "CLAUDE.md",
    "AGENTS.md",
    "WORK_PLAN.md",
    "WORK_LOG.md",
    "spec/**/*.md",
    "design/**/*.md",
    "sim/**/*.md",
    "layout/**/*.md",
    "views/**/*.md",
    "measurements/**/*.md",
    # The signoff README only (not the vendored upstream tiers doc inside
    # signoff/, whose external cross-references are klayout-tools' to keep
    # current, not this repo's CI to police).
    "signoff/README.md",
]

LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")

# --- "Files in" receipt-table gate (issue #356) -------------------------
# A receipt documents what a run committed via a "## Files in `<dir>/`"
# markdown table whose first (File) column holds backticked paths. Those
# are inline code, not markdown links, so LINK_RE never sees them; the
# checks below resolve them directly against the tracked file list.

# The heading pins the directory the table's paths live under, relative
# to the receipt's own parent directory.
FILES_TABLE_HEADING_RE = re.compile(
    r"^##\s+Files in\s+`([^`]+?)/`\s*$", re.MULTILINE
)
# Every backticked token in the File column is a path (a cell may hold
# more than one, comma-separated). The What column is prose full of
# backticked non-paths (`klt sim`, `--batch-set`, `units/`) and is never
# scanned for paths.
BACKTICKED_TOKEN_RE = re.compile(r"`([^`]+)`")
# A `<...>` placeholder in a File-column token stands for one path
# segment of any name. Note `<family>` expands inconsistently across a
# token (`hold-snm` the directory vs `hold_snm_sweep.txt` the file), so
# placeholders are glob-matched per segment, never literally substituted.
PLACEHOLDER_RE = re.compile(r"<[^<>]*>")
# The exemption token: a row whose What cell contains it describes
# artifacts deliberately not committed, and is accepted with zero
# matches. Documented in sim/deck-parity/README.md's committed-bytes rule.
NONE_COMMITTED_TOKEN = "(none committed)"
# A markdown table separator row such as `|---|---|`.
TABLE_SEPARATOR_RE = re.compile(r"^\|[\s:|-]*$")

# The receipt docs the ungated-table warning scans (issue #372): top-level
# sim/deck-parity/*.md only, README.md excluded. The `| File | What |`
# tables elsewhere (the sim/*/README.md directory listings) are not run
# receipts and must stay outside the warning.
RECEIPT_DOC_RE = re.compile(r"^sim/deck-parity/[^/]+\.md$")


class FilesTableCoverage(NamedTuple):
    """What the receipt "Files in" walk actually looked at (issue #372).

    Counts accumulated by the same walk that produces the unresolved-entry
    errors, so the coverage line in main()'s success message cannot
    disagree with what was checked: a drop to 0 shows up in the CI log
    instead of a fixed assertion reporting green over an ungated receipt.
    """

    tables: int  # "## Files in `<dir>/`" sections parsed
    rows: int  # non-exempt rows walked (each resolved on the success path)
    rows_exempt: int  # rows skipped via the (none committed) token


class DerivedFile(NamedTuple):
    """A committed file that a script re-derives from the append-only records."""

    committed: str
    generator: str
    verb: str  # how the generator's output is described: "renders" / "mints"
    sources: str  # records the generator reads, as worded in error text
    stale_extra: str = ""  # appended inside the "(a newer record ...)" note
    regen_extra: str = ""  # appended after "Regenerate and commit it"


# Derived files, each re-generated from the append-only records under
# sim/*/records/ (see checks 4-6 above).
SIGNOFF_SUMMARY = DerivedFile(
    "sim/signoff-summary.md",  # per-corner PASS/FAIL rollup
    "sim/lib/render_signoff_table.py",
    "renders",
    "sim/*/records/",
)
CHARACTERIZATION_REPORT = DerivedFile(
    "measurements/characterization-report.md",  # aggregated characterization report
    "measurements/generate_report.py",
    "renders",
    "sim/*/records/ and sim/*/mc/records/",
)
# The minted klt-sim-shaped evidence envelope for T1 item 5, minted from the
# same five corner records the signoff summary rolls up (issue #128).
SIM_ENVELOPE = DerivedFile(
    "sim/signoff-sim-envelope.json",
    "sim/lib/mint_sim_envelope.py",
    "mints",
    "sim/*/records/",
    stale_extra=(
        ", which changes its provenance.input.content_hash and with it the "
        "signoff manifest's item-5 pin"
    ),
    regen_extra=", then re-run ./signoff/regenerate.sh",
)
DERIVED_FILES = [SIGNOFF_SUMMARY, CHARACTERIZATION_REPORT, SIM_ENVELOPE]


def tracked_files() -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files"],
        check=True,
        capture_output=True,
        text=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def check_readmes(tracked: set[str], errors: list[str]) -> None:
    for d in DELIVERABLE_DIRS:
        readme = f"{d}/README.md"
        if readme not in tracked or not (REPO_ROOT / readme).is_file():
            errors.append(
                f"missing {readme}: every deliverable directory listed in "
                "the root README's \"Repo layout\" table must carry a "
                "README.md describing its scope"
            )


def raw_run_output_kind(path: str) -> str | None:
    """Which kind of raw run output `path` is, or None if it is not one.

    Only paths under the evidence directories classify; the name decides the
    kind (see RAW_RUN_OUTPUT_NAMES). A `.raw`/`.log`/`.vcd`/`.vvp` is raw run
    output wherever it sits under them, so no directory shape can exempt a
    new one -- the grandfathering that lets the committed logs stand is the
    baseline, not a glob.
    """
    parts = path.split("/")
    if not parts or parts[0] not in EVIDENCE_DIRS:
        return None
    raw_logs = list(MC_RAW_LOGS_DIRS)
    if any(parts[i : i + 2] == raw_logs for i in range(len(parts))):
        return "Monte Carlo raw log tree"
    name = parts[-1]
    if name in RAW_RUN_OUTPUT_NAMES:
        return RAW_RUN_OUTPUT_NAMES[name]
    if name.endswith(".json"):
        for prefix, kind in RAW_RUN_OUTPUT_PREFIXES.items():
            if name.startswith(prefix):
                return kind
    if name.endswith(RAW_RUN_OUTPUT_SUFFIX):
        return "unit tree"
    if Path(name).suffix in RAW_ARTIFACT_EXTENSIONS:
        return "raw/scratch simulator artifact"
    return None


def read_raw_baseline(root: Path = REPO_ROOT) -> dict[str, str]:
    """The grandfathered raw run output as `{path: pinned sha256}`, from RAW_BASELINE.

    A missing baseline reads as empty, which fails closed: every tracked raw
    output is then reported as new, beside a single error naming the file. A
    line that is not `<sha256>  <path>` still yields its path, pinned to
    whatever hash text it carries (none, if the line has only the path), so
    the check reports that line rather than grandfathering the file.
    """
    path = root / RAW_BASELINE
    if not path.is_file():
        return {}
    pins: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = RAW_BASELINE_LINE_RE.match(line)
        if m:
            pins[m.group(2)] = m.group(1)
        else:
            pinned, _, rel = line.rpartition(" ")
            pins[rel] = pinned
    return pins


def new_raw_output_message(path: str, kind: str) -> str:
    return (
        f"new raw run output committed: {path} ({kind}) -- raw run output "
        "is stored in the fleet artifact store, not committed (issue #262): "
        "stage it and run scripts/store_artifacts.py, then commit the "
        "manifest and summary under manifests/artifacts/ (manifests/README.md). "
        "Run output committed before the store was adopted is grandfathered "
        f"by path and content hash in {RAW_BASELINE}; adding a line there is a "
        "decision, not a fix"
    )


def changed_raw_output_message(path: str, pinned: str, found: str) -> str:
    return (
        f"{RAW_BASELINE}: {path} no longer holds the bytes it was "
        f"grandfathered with (pinned {pinned[:12]}, found {found[:12]}): "
        "committed raw run output is never rewritten -- a re-run stores its "
        "output instead (scripts/store_artifacts.py, manifests/README.md). "
        f"Restore the committed bytes (`git checkout -- {path}`); re-pinning "
        "the line is a decision, not a fix"
    )


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_raw_run_outputs(
    tracked: set[str], baseline: dict[str, str], errors: list[str], *, root: Path = REPO_ROOT
) -> None:
    """Fail on any tracked raw run output the baseline does not grandfather.

    Also on a baseline entry that is no longer tracked (committed evidence is
    never removed), that does not classify as raw run output, or whose file no
    longer holds the pinned bytes (never rewritten either: a generator that
    still names a grandfathered path must store its output, not overwrite it),
    so the list cannot rot into a blanket exemption; and on a missing baseline
    file. Only grandfathered files are hashed: the new output reported above
    is refused by name already.
    """
    if not (root / RAW_BASELINE).is_file():
        errors.append(
            f"{RAW_BASELINE} is missing: grandfathered raw run output "
            "cannot be told from new"
        )
    for path in sorted(tracked):
        kind = raw_run_output_kind(path)
        if kind is not None and path not in baseline:
            errors.append(new_raw_output_message(path, kind))
    for path, pinned in sorted(baseline.items()):
        if raw_run_output_kind(path) is None:
            errors.append(
                f"{RAW_BASELINE}: {path} is not raw run output; the baseline "
                "lists grandfathered raw run output only"
            )
        elif path not in tracked:
            errors.append(
                f"{RAW_BASELINE}: {path} is no longer tracked; committed "
                "evidence is append-only -- restore it rather than dropping the line"
            )
        elif not SHA256_RE.match(pinned):
            errors.append(
                f"{RAW_BASELINE}: {path} pins no content hash; a line is "
                "`<sha256>  <path>`"
            )
        else:
            try:
                found = sha256_of(root / path)
            except OSError as exc:
                errors.append(
                    f"{RAW_BASELINE}: {path} is tracked but its bytes cannot be "
                    f"read ({exc}); the pin cannot be checked"
                )
            else:
                if found != pinned:
                    errors.append(changed_raw_output_message(path, pinned, found))


def resolve_glob(pattern: str, tracked: set[str]) -> list[str]:
    matches = []
    for path in tracked:
        if fnmatch.fnmatch(path, pattern):
            matches.append(path)
    return matches


def link_check_docs(tracked: set[str]) -> set[str]:
    """Docs the markdown-link and receipt-table checks scan."""
    doc_paths: set[str] = set()
    for pattern in LINK_CHECK_GLOBS:
        doc_paths.update(resolve_glob(pattern, tracked))
    return doc_paths


class LoadedDoc(NamedTuple):
    """One document of the Markdown scope, read a single time (issue #672).

    Exactly one of the two payload fields is set: ``text`` when the read
    succeeded, ``read_error`` (the diagnostic) when it failed.
    """

    path: str  # repo-relative, as tracked
    text: str | None
    read_error: str | None


def load_link_check_docs(tracked: set[str]) -> list[LoadedDoc]:
    """Enumerate the Markdown scope once and read each document once.

    Every check over these docs -- the link check, the "Files in"
    inventory resolution and the ungated-table warning -- runs on the
    texts returned here (issue #672), so one invocation validates links
    and tables of the same revision of a receipt even when it is edited
    during a local run, and a read failure is reported exactly once (by
    :func:`check_markdown_links`; the receipt walk skips a document that
    has no text). Sorted by path, the order the diagnostics come in.
    """
    docs: list[LoadedDoc] = []
    for doc in sorted(link_check_docs(tracked)):
        try:
            text = (REPO_ROOT / doc).read_text(encoding="utf-8")
        except OSError as exc:
            docs.append(LoadedDoc(doc, None, f"could not read {doc}: {exc}"))
        else:
            docs.append(LoadedDoc(doc, text, None))
    return docs


def check_markdown_links(docs: Iterable[LoadedDoc], errors: list[str]) -> None:
    """Report broken relative links -- and, as the one owner of the read
    error, every document :func:`load_link_check_docs` could not read."""
    for doc in docs:
        if doc.read_error is not None:
            errors.append(doc.read_error)
            continue

        full = REPO_ROOT / doc.path
        for match in LINK_RE.finditer(doc.text):
            target = match.group(1).strip()
            if not target:
                continue
            # Skip external links, mail links, and pure same-file anchors.
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            # Strip an in-file anchor off a relative link, e.g. foo.md#bar.
            target_path = target.split("#", 1)[0]
            if not target_path:
                continue
            resolved = (full.parent / target_path).resolve()
            if not resolved.exists():
                errors.append(
                    f"broken relative link in {doc.path}: target {target!r} "
                    f"does not resolve to an existing file ({resolved})"
                )


def walk_files_table_sections(
    doc_text: str,
) -> Iterator[tuple[str, int, list[list[str]]]]:
    """Walk every "## Files in `<dir>/`" section of a receipt (issue #408).

    Yields one ``(dir_name, header_line, rows)`` triple per heading, where
    ``rows`` is the raw cell rows the section's table contributed (header
    row first, separator rows already dropped -- exactly what
    :func:`parse_files_table_sections` consumes) and ``header_line`` is the
    0-based full-document line index of the table line taken as the
    header row (``-1`` when the section has no table). Sharing this one
    walk is what lets the ungated-table warning (issue #372) and the
    parser agree on which ``| File | What |`` rows are gated, instead of
    re-deriving gated-ness with a second, differently-shaped scan. The
    entry point walks each document once and hands both the parser and
    the warning the result (issue #702).
    """
    headings = list(FILES_TABLE_HEADING_RE.finditer(doc_text))
    for i, heading in enumerate(headings):
        section_end = (
            headings[i + 1].start() if i + 1 < len(headings) else len(doc_text)
        )
        line_offset = doc_text.count("\n", 0, heading.end())
        rows: list[list[str]] = []
        header_line = -1
        in_table = False
        for k, line in enumerate(
            doc_text[heading.end():section_end].splitlines()
        ):
            stripped = line.strip()
            if not stripped.startswith("|"):
                if in_table:
                    break
                continue
            in_table = True
            if TABLE_SEPARATOR_RE.match(stripped):
                continue
            if not rows:
                header_line = line_offset + k
            rows.append([c.strip() for c in stripped.strip("|").split("|")])
        yield heading.group(1), header_line, rows


def consumed_header_lines(
    sections: Iterable[tuple[str, int, list[list[str]]]],
) -> set[int]:
    """The header-row line indices the gate's walk consumed.

    Takes what :func:`walk_files_table_sections` yielded and drops the
    ``-1`` of a section with no table (it gates nothing). The
    ungated-table warning treats exactly these ``| File | What |`` rows
    as gated (issue #702).
    """
    return {header_line for _, header_line, _ in sections if header_line >= 0}


def parse_files_table_sections(
    sections: Iterable[tuple[str, int, list[list[str]]]],
) -> list[tuple[str, list[tuple[list[str], bool]]]]:
    """Parse the sections :func:`walk_files_table_sections` yielded.

    Returns one ``(dir_name, rows)`` pair per section. Each row is
    ``(tokens, exempt)``: the backticked tokens of the File cell (the
    table's first column -- the What column is never scanned, it is full
    of backticked non-paths) and whether the What cell carries the
    ``(none committed)`` exemption token. ``rows[0]`` is the
    ``| File | What |`` header and is not parsed as an entry.
    """
    tables: list[tuple[str, list[tuple[list[str], bool]]]] = []
    for dir_name, _header_line, rows in sections:
        parsed: list[tuple[list[str], bool]] = []
        for cells in rows[1:]:  # rows[0] is the "| File | What |" header
            file_cell = cells[0] if cells else ""
            what_cell = cells[1] if len(cells) > 1 else ""
            parsed.append(
                (
                    BACKTICKED_TOKEN_RE.findall(file_cell),
                    NONE_COMMITTED_TOKEN in what_cell,
                )
            )
        tables.append((dir_name, parsed))
    return tables


def glob_segment_match(pattern: str, path: str) -> bool:
    """fnmatch per path segment, so `*` (a `<...>` placeholder) stays
    inside one directory level -- `<a>/<b>/f.txt` must not be satisfied
    by a deeper `a/b/c/f.txt` that happens to exist."""
    pattern_parts = pattern.split("/")
    path_parts = path.split("/")
    if len(pattern_parts) != len(path_parts):
        return False
    return all(
        fnmatch.fnmatch(segment, pattern_segment)
        for segment, pattern_segment in zip(path_parts, pattern_parts)
    )


GLOB_SYNTAX_CHARS = ("*", "?", "[")


def has_glob_syntax(pattern: str) -> bool:
    """Whether `pattern` carries fnmatch syntax and so needs the segment
    matcher; without a `*`, `?` or `[` it can match only itself."""
    return any(char in pattern for char in GLOB_SYNTAX_CHARS)


def resolve_files_tables(
    tables: Iterable[tuple[str, list[tuple[list[str], bool]]]],
    base_dir: str,
    file_list: Iterable[str],
) -> tuple[list[tuple[str, str]], FilesTableCoverage]:
    """Resolve a receipt's parsed "Files in" tables against committed files.

    Takes what :func:`parse_files_table_sections` returned, the
    repo-relative directory the receipt lives in (its heading dirs
    resolve under it) and the tracked file list. Returns the unresolved
    ``(token, glob_pattern)`` findings -- what
    :func:`check_receipt_files_tables` reports through
    :func:`files_table_error` -- together with the
    :class:`FilesTableCoverage` counted along the way. One pass for both
    so the reported coverage cannot disagree with the errors produced:
    on the success path every non-exempt row counted is a row resolved.

    A token whose whole pattern is a literal path (no fnmatch syntax,
    issue #743) resolves by membership in the tracked set, an exact
    lookup -- which is all the segment matcher's fnmatch amounted to
    for such a pattern on POSIX. Only a glob pattern, placeholders
    included, is walked through :func:`glob_segment_match`, which keeps
    the segment and depth rules. A ``file_list`` that is not already a
    set is materialized into one here, once, so any iterable serves
    every token.
    """
    findings: list[tuple[str, str]] = []
    table_count = rows = rows_exempt = 0
    is_set = isinstance(file_list, (set, frozenset))
    files = file_list if is_set else set(file_list)
    for dir_name, doc_rows in tables:
        table_count += 1
        prefix = f"{base_dir.rstrip('/')}/{dir_name}"
        for tokens, exempt in doc_rows:
            if exempt:
                rows_exempt += 1
                continue
            rows += 1
            for token in tokens:
                pattern = f"{prefix}/{PLACEHOLDER_RE.sub('*', token)}"
                resolved = (
                    any(glob_segment_match(pattern, p) for p in files)
                    if has_glob_syntax(pattern)
                    else pattern in files
                )
                if not resolved:
                    findings.append((token, pattern))
    return findings, FilesTableCoverage(table_count, rows, rows_exempt)


def files_table_error(doc: str, token: str, pattern: str) -> str:
    return (
        f'unresolved "Files in" table entry in {doc}: {token!r} '
        f"matches no committed file (pattern {pattern!r} resolved "
        f"to 0 files); commit the artifact, or annotate the row's "
        f"What cell with {NONE_COMMITTED_TOKEN!r} if nothing is "
        "intentionally committed for it"
    )


def check_receipt_files_tables(
    docs: Iterable[LoadedDoc],
    tracked: set[str],
    errors: list[str],
    warnings: list[str],
) -> FilesTableCoverage:
    """Walk every doc's "Files in" sections once (issue #702).

    Per document, one :func:`walk_files_table_sections` walk feeds both
    table checks: its rows resolve against the tracked files (errors;
    issue #356) and, for a receipt doc, its consumed header positions go
    to the ungated-table scan (warnings; issue #372), which therefore
    never re-walks the receipt. Returns the coverage the walk counted
    (issue #372). Warnings land in their own list, so this loop's order
    of diagnostics is the two separate loops' order: ``errors`` after the
    link check's, ``warnings`` by document.
    """
    tables = rows = rows_exempt = 0
    for doc in docs:
        if doc.text is None:
            # Unreadable: already reported by check_markdown_links.
            continue
        base_dir = Path(doc.path).parent.as_posix()
        sections = list(walk_files_table_sections(doc.text))
        findings, coverage = resolve_files_tables(
            parse_files_table_sections(sections), base_dir, tracked
        )
        tables += coverage.tables
        rows += coverage.rows
        rows_exempt += coverage.rows_exempt
        for token, pattern in findings:
            errors.append(files_table_error(doc.path, token, pattern))
        if is_receipt_doc(doc.path):
            gated_headers = consumed_header_lines(sections)
            for heading, reason in ungated_receipt_headings(doc.text, gated_headers):
                warning = ungated_files_table_warning(doc.path, heading, reason)
                warnings.append(warning)
    return FilesTableCoverage(tables, rows, rows_exempt)


def is_receipt_doc(doc: str) -> bool:
    """Whether a doc is a top-level deck-parity receipt: sim/deck-parity/*.md,
    README.md excluded. The ungated-table warning's scan set (issue #372)."""
    return RECEIPT_DOC_RE.match(doc) is not None and Path(doc).name != "README.md"


def ungated_receipt_headings(
    doc_text: str, gated_headers: set[int]
) -> list[tuple[str, str]]:
    """Headings a ``| File | What |`` table sits under in a receipt doc
    that the receipt files gate does NOT gate (issue #372). The table
    under such a heading is invisible to check 7; the caller warns, it
    does not fail. Returns one ``(heading, reason)`` pair per offending
    table -- the nearest heading line (empty string when the table has no
    preceding heading at all) and why the row is ungated (issue #415):
    :data:`UNGATED_REASON_GRAMMAR` when the heading itself does not match
    the gated grammar, :data:`UNGATED_REASON_CONSUMED` when the heading
    is fine but the section's single table slot is already taken, so the
    row is a second table the parser never consumed.

    ``gated_headers`` are the header-row line indices the gate's walk
    (:func:`walk_files_table_sections`) consumed in this same text, as
    :func:`consumed_header_lines` extracts them. Gated-ness is decided by
    that walk, not re-derived: every ``| File | What |`` header row whose
    line index is in the set is gated, and every other one is ungated
    (issue #408). The scan takes the set from its caller rather than
    walking the receipt again (issue #702), so it can never disagree with
    what the inventory gate resolved. That fixes both shapes where a
    backward heading scan disagreed with the parser -- a ``#`` line
    inside a fence between a gated heading and its table (warned on a
    table the gate gates), and a second table under one heading
    (silently skipped, the exact case #372 exists to surface). The
    backward scan remains only to name a heading in the warning text; it
    is message text, not a gate.

    The forward scan tracks fenced-code-block state (issue #420): a
    ``| File | What |`` header row inside a ``` or ~~~ fence is
    illustrative text, not a table, so it is skipped entirely -- warning
    on a fenced example tells the author to split it under its own
    heading, a no-op for text that is not a table. An unclosed fence
    runs to end of document (CommonMark), suppressing everything after
    it. The gate's own walk (:func:`walk_files_table_sections`) remains
    fence-blind: a fenced ``| File | What |`` row *can* open its
    section's table slot there when no unfenced table precedes the
    fence -- the walk takes the fenced row as the header and feeds it
    to the resolver, a hard check 7 error on a fenced example (issue
    #423). That shape is known but unreachable on the committed tree:
    no receipt carries a fenced ``| File | What |`` row, and making the
    walk fence-aware would change failing-gate behavior, which #420
    deliberately left out of scope. For the rows this warning does
    report, the two scans still agree on which are gated: a fenced row
    the walk consumed lands in ``gated_headers``, so the forward scan
    skips it either way.
    """
    lines = doc_text.splitlines()
    unmatched: list[tuple[str, str]] = []
    fence_char = ""
    fence_len = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if fence_char:
            if (
                stripped
                and set(stripped) == {fence_char}
                and len(stripped) >= fence_len
            ):
                fence_char = ""
            continue
        if stripped.startswith(("```", "~~~")):
            fence_char = stripped[0]
            fence_len = len(stripped) - len(stripped.lstrip(fence_char))
            continue
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if cells != ["File", "What"]:
            continue
        if i in gated_headers:
            continue
        heading = ""
        for j in range(i - 1, -1, -1):
            candidate = lines[j].strip()
            if candidate.startswith("#"):
                heading = candidate
                break
        if FILES_TABLE_HEADING_RE.match(heading):
            reason = UNGATED_REASON_CONSUMED
        else:
            reason = UNGATED_REASON_GRAMMAR
        unmatched.append((heading, reason))
    return unmatched


# Why a "| File | What |" header row is ungated (issue #415): the nearest
# heading does not match the gated heading grammar ("grammar"), or the
# heading is fine but the section's single table slot is already consumed
# ("consumed" -- a second table in one section).
UNGATED_REASON_GRAMMAR = "grammar"
UNGATED_REASON_CONSUMED = "consumed"


def ungated_files_table_warning(doc: str, heading: str, reason: str) -> str:
    if reason == UNGATED_REASON_CONSUMED:
        return (
            f'ungated receipt table in {doc}: a second "| File | What |" '
            f"table sits under heading {heading!r}, which does match the "
            "gated heading grammar -- but only the section's first table "
            "is checked by the receipt files gate, so this one is NOT "
            "checked. Split it under its own '## Files in `<dir>/`' "
            "heading, or document the artifacts in prose if they are not "
            "a committed-bytes inventory"
        )
    return (
        f'ungated receipt table in {doc}: a "| File | What |" table sits '
        f"under heading {heading!r}, which does not match the gated "
        "'## Files in `<dir>/`' heading grammar -- the table is NOT "
        "checked by the receipt files gate. Fix the heading (## Files in "
        "`<receipt-dir>/`) or document the artifacts in prose if they are "
        "not a committed-bytes inventory"
    )


def files_table_coverage_clause(coverage: FilesTableCoverage) -> str:
    """The success-line fragment reporting check 7's coverage (issue #372)."""
    clause = (
        f'({coverage.tables} receipt "Files in" tables gated, '
        f"{coverage.rows} rows resolved"
    )
    if coverage.rows_exempt:
        noun = "row" if coverage.rows_exempt == 1 else "rows"
        clause += f", {coverage.rows_exempt} exempt {noun} skipped"
    return clause + ")"


# --- T1 item-9 testbench-attestation gate (issue #357) ------------------
# The item-9 wrapper ("Testbenches shipped") pins an explicitly enumerated
# path set; nothing else ties that enumeration to what sim/ ships, so every
# new bench silently lands outside the verdict of record while the item
# keeps grading `met`. This check makes the drift a CI failure.

# The wrapper whose pinned set must cover every tracked bench.
TESTBENCH_ATTESTATION = "sim/testbenches.signoff.json"


def is_bench_path(path: str) -> bool:
    """A bench is `sim/<experiment...>/testbench/tb_*`: `sim/` then at
    least one experiment level, a `testbench/` directory, and a `tb_`
    file prefix. The prefix rule deliberately excludes the array-stripped
    DUT netlist copies (`sram_256x32.noarray.spice`) that also live in
    testbench/ dirs -- item 9 attests benches, not derived design
    netlists. Depth is unbounded (#392): the post-layout `sim/pex/`
    family (`sim/pex/<experiment>/testbench/tb_*`) is committed,
    hand-written bench bodies the item-7 runs consume, so the one-level
    #357 shape widened to span levels rather than leave them unattested.
    """
    parts = path.split("/")
    return (
        len(parts) >= 4
        and parts[0] == "sim"
        and parts[-2] == "testbench"
        and parts[-1].startswith("tb_")
    )


def bench_paths(tracked: set[str]) -> set[str]:
    """The tracked files that are benches under the is_bench_path rule."""
    return {p for p in tracked if is_bench_path(p)}


def attestation_gaps(bench_paths: set[str], pinned: set[str]) -> list[str]:
    """Benches the item-9 wrapper fails to pin, sorted.

    Pure helper: takes the tracked bench set and the wrapper's pinned
    paths, so it unit-tests without a repo walk. A pinned path that is not
    a bench (sim/README.md, the DUT netlist copies) is never reported --
    gaps are computed over benches only.
    """
    return sorted(bench_paths - pinned)


def pinned_attestation_paths(wrapper: str) -> list[str]:
    doc = json.loads((REPO_ROOT / wrapper).read_text(encoding="utf-8"))
    return [
        member["path"]
        for member in doc.get("provenance", {}).get("input", {}).get("paths", [])
    ]


def check_testbench_attestation(tracked: set[str], errors: list[str]) -> None:
    if TESTBENCH_ATTESTATION not in tracked:
        # Wrapper not committed in this checkout -- nothing to compare.
        return
    gaps = attestation_gaps(
        bench_paths(tracked), set(pinned_attestation_paths(TESTBENCH_ATTESTATION))
    )
    for path in gaps:
        errors.append(
            f"unattested testbench: {path} is tracked under "
            "sim/**/testbench/ (any depth) but absent from the T1 item-9 "
            f"wrapper {TESTBENCH_ATTESTATION} (provenance.input.paths) -- "
            'add it as {"path": ...} and re-run ./signoff/regenerate.sh '
            "so the verdict of record keeps covering every committed bench"
        )


def check_derived_fresh(
    tracked: set[str], errors: list[str], spec: DerivedFile
) -> None:
    """Assert a committed derived file still matches its generator's output."""
    if spec.committed not in tracked or spec.generator not in tracked:
        # Neither file exists yet in this checkout -- nothing to derive from.
        return

    try:
        rendered = subprocess.run(
            [sys.executable, str(REPO_ROOT / spec.generator), str(REPO_ROOT)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except subprocess.CalledProcessError as exc:
        errors.append(
            f"{spec.generator} failed (exit {exc.returncode}); it must be "
            f"able to re-derive {spec.committed} from the committed records "
            f"under {spec.sources}. stderr:\n{exc.stderr.strip()}"
        )
        return

    committed = (REPO_ROOT / spec.committed).read_text(encoding="utf-8")
    if committed != rendered:
        errors.append(
            f"{spec.committed} is stale: it does not match what "
            f"{spec.generator} {spec.verb} from the records currently under "
            f"{spec.sources} (a newer record probably superseded one of its "
            f"sources{spec.stale_extra}). Regenerate and commit "
            f"it{spec.regen_extra}:\n"
            f"      python3 {spec.generator} > {spec.committed}"
        )


def main() -> int:
    tracked = set(tracked_files())
    errors: list[str] = []
    warnings: list[str] = []

    check_readmes(tracked, errors)
    # Root looked up here, not defaulted in the helpers: the scratch-tree
    # tests patch REPO_ROOT, and a default would bind the real one at import.
    baseline = read_raw_baseline(REPO_ROOT)
    check_raw_run_outputs(tracked, baseline, errors, root=REPO_ROOT)
    docs = load_link_check_docs(tracked)
    check_markdown_links(docs, errors)
    coverage = check_receipt_files_tables(docs, tracked, errors, warnings)
    check_testbench_attestation(tracked, errors)
    for spec in DERIVED_FILES:
        check_derived_fresh(tracked, errors, spec)

    # Warnings are signal, never verdict (issue #372): an ungated
    # receipt-shaped table must not change the exit status.
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)

    if errors:
        print("evidence-format check FAILED:\n", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        print(f"\n{len(errors)} error(s)", file=sys.stderr)
        return 1

    print(
        f"evidence-format check passed: {len(tracked)} tracked files, "
        f"{len(DELIVERABLE_DIRS)} deliverable READMEs present, no new raw "
        f"run output ({len(baseline)} grandfathered, bytes as pinned), no "
        "broken relative doc links, every receipt "
        '"Files in" table entry resolves to committed files '
        + files_table_coverage_clause(coverage)
        + ", "
        + ", ".join(f"{d.committed} in sync with {d.generator}" for d in DERIVED_FILES)
        + ", every tracked sim/**/testbench/tb_* bench (any depth, #392) pinned by "
        + TESTBENCH_ATTESTATION
        + "."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
