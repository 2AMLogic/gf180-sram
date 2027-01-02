#!/usr/bin/env python3
"""Render sim/signoff-summary.md: a verdict per corner and measurement, from
the five committed corner records.

    python3 sim/lib/render_signoff_table.py [repo-root] > sim/signoff-summary.md

It runs no simulation and edits no record. CI re-renders the summary and
compares it with the committed file (scripts/ci/check_evidence_format.py), so
regenerate it whenever a newer record supersedes one of the five.

The rule is `spec/sram.md`'s Signoff definition. Read SNM, hold SNM and write
margin PASS only above 0 V. The two access times have no limit: a measured one
is RECORDED. A missing value is OPEN. A corner passes when its three margins
pass and both access times are recorded.

measurements/generate_report.py, mint_sim_envelope.py, mint_corner_records.py,
compare_corner_records.py and sim/wordline-rc/farcell.py import from here, so
they read the same records, metrics and verdicts.
"""
from __future__ import annotations

import io
import re
import sys
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from corner_matrix import PROCESSES, TEMPS, VDDS, corner_axes, corner_ids  # noqa: E402
from repo_root import find_repo_root  # noqa: E402

CORNER_ORDER = corner_ids()

# One row per measurement. Every field is required, so a new one cannot be
# added without a unit, a label and a choice of verdict rule.
FAMILIES = (
    # family, records under sim/, text in its Claim line, metric, unit, label, must be > 0
    ("read-snm", "read-snm/records", "read SNM", "read_snm_v", "V", "Read SNM", True),
    ("hold-snm", "hold-snm/records", "hold SNM", "hold_snm_v", "V", "Hold SNM", True),
    ("write-margin", "write-margin/records", "write margin", "write_trip_voltage_v", "V", "Write margin", True),
    ("read-access", "access-time/records", "read access time", "read_access_time_s", "s",
     "Single-bitcell read access time", False),
    ("write-access", "access-time/records", "write access time", "write_access_time_s", "s",
     "Single-bitcell write access time", False),
)
RECORD_CLAIMS = {family: (records, claim, metric, unit) for family, records, claim, metric, unit, _, _ in FAMILIES}
FAMILY_LABELS = {family: label for family, *_, label, _ in FAMILIES}
BOUNDED_FAMILIES = frozenset(family for family, *_, bounded in FAMILIES if bounded)
BOUNDED_LIMIT_MIN = 0.0

RESULT_RE = re.compile(r"RESULT:\s*(\w+)\s*=\s*([-+0-9.eE]+)\s*;?")
ROW_RE = re.compile(r"^\s*-\s*\*\*(\S+)\*\*:\s*(.*)$")

fmt_v = "{:.6f}".format
UNIT_FORMATTERS = {"V": fmt_v, "s": "{:.4e}".format}

# Halvings in tb_write_margin.spice's search for the write trip voltage, its
# `let wtv_bits`. The test compares the two.
WTV_BISECTION_BITS = 14


class SelectedRecord(NamedTuple):
    """A record and the bytes that matched its Claim line. Use these bytes
    rather than reading the path again: the file could have changed (#729)."""

    path: Path
    data: bytes


class CornerEvidence(NamedTuple):
    """The record chosen for each family, and its value at each corner."""

    records: dict[str, SelectedRecord]
    values: dict[str, dict[str, float | None]]


def decode_record(data: bytes) -> str:
    """A record's bytes as `Path.read_text()` would return them."""
    return io.TextIOWrapper(io.BytesIO(data)).read()


def latest_records_for_claims(records_dir: Path, claims: list[str]) -> dict[str, SelectedRecord]:
    """The latest record whose Claim line contains each text, reading each file once."""
    latest: dict[str, SelectedRecord] = {}
    for path in sorted(records_dir.glob("*.md")):  # record IDs sort by date
        data = path.read_bytes()
        for line in decode_record(data).splitlines():
            if line.startswith("- **Claim**:"):
                latest.update((claim, SelectedRecord(path, data)) for claim in claims if claim in line)
    for claim in claims:
        if claim not in latest:
            raise SystemExit(f"no record under {records_dir} has a Claim containing {claim!r}")
    return latest


def latest_record_for_claim(records_dir: Path, claim: str) -> SelectedRecord:
    return latest_records_for_claims(records_dir, [claim])[claim]


def parse_record_text(text: str) -> dict[str, dict[str, float] | str]:
    """A record's Result rows: {corner: {metric: value}}, or "OPEN" for a corner."""
    corners: dict[str, dict[str, float] | str] = {}
    for match in filter(None, map(ROW_RE.match, text.splitlines())):
        corner, rest = match.groups()
        if corner.startswith("Overall"):
            continue
        if rest.startswith("OPEN"):
            corners[corner] = "OPEN"
        elif results := RESULT_RE.findall(rest):
            corners[corner] = {key: float(value) for key, value in results}
    return corners


def parse_record(path: Path) -> dict[str, dict[str, float] | str]:
    return parse_record_text(decode_record(path.read_bytes()))


def measured_values(parsed: dict[str, dict[str, float] | str], key: str) -> dict[str, float | None]:
    """One metric at each parsed corner, None where it has no value."""
    return {corner: row.get(key) if isinstance(row, dict) else None for corner, row in parsed.items()}


def load_evidence(repo_root: Path) -> CornerEvidence:
    """Each family's latest record and its values. A document that cites the
    records in several places should call this once and share the result."""
    claims: dict[str, list[str]] = {}
    for subdir, claim, _, _ in RECORD_CLAIMS.values():
        claims.setdefault(subdir, []).append(claim)
    latest = {subdir: latest_records_for_claims(repo_root / "sim" / subdir, c) for subdir, c in claims.items()}
    records = {family: latest[subdir][claim] for family, (subdir, claim, _, _) in RECORD_CLAIMS.items()}
    return CornerEvidence(records, {
        family: measured_values(parse_record_text(decode_record(records[family].data)), metric)
        for family, (_, _, metric, _) in RECORD_CLAIMS.items()
    })


def binding_corner(values: dict[str, float | None], bounded: bool) -> tuple[str, float] | None:
    """The ratified corner with the smallest margin, or the slowest access time
    if not `bounded`. The first wins a tie. None if nothing was measured."""
    measured = [(c, values[c]) for c in CORNER_ORDER if values.get(c) is not None]
    return (min if bounded else max)(measured, key=lambda item: item[1], default=None)


def verdict_threshold(value: float | None) -> str:
    return "OPEN" if value is None else "PASS" if value > BOUNDED_LIMIT_MIN else "FAIL"


def verdict_recorded(value: float | None) -> str:
    return "OPEN" if value is None else "RECORDED"


def fmt_value(value: float | None, unit: str) -> str:
    fmt = UNIT_FORMATTERS[unit]  # an unknown unit fails even when there is no value
    return "--" if value is None else fmt(value)


def write_margin_resolution_footnote(binding: tuple[str, float] | None) -> str:
    """The search step of the write-margin bench, and the smallest margin in steps."""
    bits = WTV_BISECTION_BITS
    low, high = (f"{float(vdd) / 2 ** bits * 1e3:.2f} mV at {vdd} V" for vdd in (VDDS[0], VDDS[-1]))
    note = f"""\
Footnote on write-margin resolution: `tb_write_margin.spice` finds the write trip voltage (WTV) \
by bisection over the bit-line drive on `[0, VDD]`: {bits} halvings (`wtv_bits = {bits}`), \
a search step of `VDD/2^{bits}` ({low}, {high}). It records the last trial drive that still wrote \
the cell, or one step below zero for a cell that did not write even with the bit line at ground. \
A recorded WTV of zero or more is therefore less than one step below the true trip point: \
the write margin is understated, never overstated, and no corner's PASS verdict turns on the resolution."""
    if binding is None:
        return note
    corner, worst = binding
    note += f" The smallest margin in the table, {fmt_v(worst)} V at `{corner}`,"
    if worst < 0:
        return note + " is that did-not-write value."
    vdd = float(corner_axes()[corner][2])
    return note + f" is about {worst / (vdd / 2 ** bits):,.0f} steps."


def render(repo_root: Path, evidence: CornerEvidence | None = None) -> str:
    """The summary as Markdown, from `evidence` if the caller has loaded it."""
    records, values = load_evidence(repo_root) if evidence is None else evidence
    good = {family: "PASS" if family in BOUNDED_FAMILIES else "RECORDED" for family in RECORD_CLAIMS}

    header, rows, failed = ["Corner"], [], dict.fromkeys(RECORD_CLAIMS, 0)
    for family, (_, _, _, unit) in RECORD_CLAIMS.items():
        header += [f"{FAMILY_LABELS[family]} ({unit})", "Verdict"]
    header.append("Row overall (SNM + margin + access times)")
    for corner in CORNER_ORDER:
        row, overall = [corner], "PASS"
        for family, (_, _, _, unit) in RECORD_CLAIMS.items():
            value = values[family].get(corner)
            verdict = (verdict_threshold if family in BOUNDED_FAMILIES else verdict_recorded)(value)
            row += [fmt_value(value, unit), verdict]
            if verdict != good[family]:
                failed[family] += 1
                overall = "FAIL"
        rows.append([*row, overall])

    total = len(CORNER_ORDER)
    sources, aggregate = [], []
    for family, (_, _, _, unit) in RECORD_CLAIMS.items():
        label = FAMILY_LABELS[family]
        sources.append(f"- {label}: `{records[family].path.relative_to(repo_root)}`")
        if family == "write-margin":
            sources[-1] += (" (margin is `write_trip_voltage_v` (WTV) directly -- the minimum"
                            " write-driver drive that still flips the cell)")
        aggregate.append(f"- {label}: {total - failed[family]}/{total} {good[family]}")
        if family in BOUNDED_FAMILIES:
            binding = binding_corner(values[family], True)
            aggregate[-1] += f" (min {fmt_value(binding[1], unit) if binding else 'n/a'} {unit})"
    table = "\n".join("| " + " | ".join(row) + " |" for row in rows)
    sources, aggregate = "\n".join(sources), "\n".join(aggregate)

    return f"""\
# PVT signoff summary (derived, per-corner pass/fail)

Auto-generated by `sim/lib/render_signoff_table.py` -- do not hand-edit. Regenerate with:

```bash
python3 sim/lib/render_signoff_table.py > sim/signoff-summary.md
```

This document derives an explicit **per-corner, per-metric PASS/FAIL verdict** from the five \
append-only evidence records already committed under `sim/*/records/` (see `sim/README.md` for the \
record format and the append-only convention). It does not run any simulation and does not modify \
those records -- it is a read-only rollup, closing the one gap the 2026-08-17 curation pass on issue \
#25 identified: the source records report raw measured values plus a single aggregate \
`Overall: recorded` line, not a per-corner verdict against `spec/sram.md`'s Signoff definition.

## Source records

{sources}

Both access times start when the wordline rises through 50% of VDD. Read timing stops when the bit \
lines differ by 3% of VDD, before sensing. Write timing stops when the cell's storage node rises \
through 50% of VDD. The Liberty views use the macro's \
[clock-to-`Q` delay](../sim/macro-timing/README.md).

## Verdict rule (`spec/sram.md`, "### Signoff definition")

- Read SNM, hold SNM, write margin: **PASS** iff the recorded value is strictly `> 0` V; **FAIL** \
otherwise; **OPEN** if the source record has no valid measurement for that corner (see \
`sim/README.md` "Append-only rule").
- Read and write access times have no numeric threshold. Each time is **RECORDED** when measured and \
**OPEN** when missing.
- A corner passes when all three margins pass and both access times are recorded.

**Note on corner count**: the table below has {total} rows, one per distinct \
`process x temperature x voltage` combination in the ratified corner matrix \
`sim/lib/corner_matrix.py` (`{len(PROCESSES)} x {len(TEMPS)} x {len(VDDS)} = {total}`), matching \
every one of the five source records above (each has exactly this many `- **<corner-id>**:` rows) and \
`spec/sram.md`'s "Corner set" section. How each record's corners were simulated is that record's own \
`Run` field.

## Per-corner results

| {" | ".join(header)} |
|{"---|" * len(header)}
{table}

## Aggregate

{aggregate}

**Overall signoff (all {total} corner points, per `spec/sram.md`'s Signoff definition): \
{"FAIL" if any(failed.values()) else "PASS"}.**

{write_margin_resolution_footnote(binding_corner(values["write-margin"], True))}

"""


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else find_repo_root(Path(__file__))
    sys.stdout.write(render(root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
