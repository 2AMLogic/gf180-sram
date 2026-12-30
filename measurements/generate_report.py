#!/usr/bin/env python3
"""Render the aggregated SRAM macro characterization report.

Closes the gap `sim/README.md` and `spec/sram.md` leave open: no single
document in this repo summarizes per-spec-row performance (read SNM, hold
SNM, write margin, read/write access time) across the ratified 27-corner PVT
matrix *and* the Monte Carlo / yield evidence (issue #26), with every number
traceable to the `sim/` evidence record it rests on. `sim/signoff-summary.md`
already does this for the deterministic 27-corner data alone (issue #25); this
script adds the MC/yield layer on top and combines both into one artifact, per
klayout-tools `docs/design-evidence-tiers.md` item 8.

This script does not run any simulation and does not modify any committed
`sim/` record (the append-only rule stays intact, `sim/README.md`
"Append-only rule"). It only *derives* a report from already-committed
evidence, reusing `sim/lib/render_signoff_table.py`'s own record-selection
and rendering logic so the two documents can never silently disagree about
which record is "latest" for a given claim.

Usage:
    python3 measurements/generate_report.py [repo-root]

Output: a Markdown document on stdout. The repo commits this as
`measurements/characterization-report.md`, regenerated (not hand-edited)
whenever any of the source records below is superseded by a fresh sweep or
campaign:

    python3 measurements/generate_report.py > measurements/characterization-report.md

Freshness / staleness check: `scripts/ci/check_evidence_format.py` re-renders
this report from whatever records are committed and fails CI if
`measurements/characterization-report.md` does not match byte-for-byte --
the same enforcement `sim/signoff-summary.md` already has. The report's own
"Provenance" section below also names every source record's ID and git sha
directly, so a human can spot staleness without running anything.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

SIM_LIB = Path(__file__).resolve().parents[1] / "sim" / "lib"
sys.path.insert(0, str(SIM_LIB))
import render_signoff_table as signoff  # noqa: E402  (path-injected import)
from repo_root import find_repo_root  # noqa: E402  (path-injected import)

REPO_ROOT = find_repo_root(Path(signoff.__file__))  # (#337: via the tested helper, never a fixed depth)

# The three stability-margin measurements that have Monte Carlo / yield
# evidence (issue #26). Access time has no MC campaign -- it is not a
# statistical-margin claim, see spec/sram.md's Characterization section.
MC_MEASUREMENTS = [
    ("read-snm", "read SNM", "Read SNM"),
    ("hold-snm", "hold SNM", "Hold SNM"),
    ("write-margin", "write margin", "Write margin"),
]

# Display labels for the worst-case table rows, keyed by
# render_signoff_table.RECORD_CLAIMS family (#479): the (records dir,
# Claim substring, metric key, unit) bindings and which rows take a
# threshold verdict all come from that single owner, so this report and
# sim/signoff-summary.md can never disagree about which record is "latest"
# or which metric a row reads.
WORST_CASE_ROWS = {
    "read-snm": "Read SNM",
    "hold-snm": "Hold SNM",
    "write-margin": "Write margin (WTV)",
    "read-access": "Read access time (slowest)",
    "write-access": "Write access time (slowest)",
}

FIELD_RE = re.compile(r"^-\s+\*\*(.+?)\*\*:\s*(.*)$")


def record_id_and_sha(path: Path) -> tuple[str, str]:
    """<record-id> = <YYYYMMDD>-<HHMMSS>-<short-sha> (sim/README.md); split
    off the trailing short git sha."""
    record_id = path.stem
    parts = record_id.split("-", 2)
    sha = parts[2] if len(parts) == 3 else "?"
    return record_id, sha


def parse_fields(text: str) -> dict[str, str]:
    """Collect every top-level '- **Label**: value' bullet into a dict, first
    occurrence wins. Used for the small set of scalar metadata fields (Record
    ID, Timestamp / author, Seed, Sample count, ...) each record type carries
    -- not for the per-corner Result rows, which have their own parser."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        m = FIELD_RE.match(line.strip())
        if m:
            fields.setdefault(m.group(1), m.group(2))
    return fields


def field_like(fields: dict[str, str], *substrings: str) -> str | None:
    """Look up a field whose label contains every one of `substrings`
    (case-insensitive) -- tolerates the odd inline backtick/formatting
    variance between record types without requiring an exact label match."""
    for label, value in fields.items():
        lowered = label.lower()
        if all(s.lower() in lowered for s in substrings):
            return value
    return None


def rel(p: Path) -> str:
    return str(p.relative_to(REPO_ROOT))


def worst_case_rows(evidence: signoff.CornerEvidence) -> list[dict]:
    """One row per spec-row measurement: the worst value across all 27
    ratified corners, which corner produced it, its verdict, and the exact
    sim/ record it was read from -- the per-number citation acceptance
    criterion #2 asks for, at the granularity that matters (the extreme
    value is what a reviewer checks first). Reads the records and measured
    values main() resolved once for the whole report (#669). A row's record
    is the SelectedRecord the claim chose (#763): its path is what every
    table cites, and its bytes are what the provenance table dates it by."""
    records, values = evidence
    rows = []
    for family, (_records_rel, _claim, _key, unit) in signoff.RECORD_CLAIMS.items():
        record = records[family]
        # A bounded row's worst case is its minimum; a record-only row's
        # binding case is the slowest (maximum) access time -- the one
        # selector the minted sim envelope binds by too (#647).
        bounded = family in signoff.BOUNDED_FAMILIES
        binding = signoff.binding_corner(values[family], bounded)
        best_corner, best_val = binding if binding is not None else (None, None)
        fmt = signoff.UNIT_FORMATTERS[unit]
        verdict_fn = (
            signoff.verdict_threshold if bounded else signoff.verdict_recorded
        )
        rows.append(
            {
                "measurement": WORST_CASE_ROWS[family],
                "value": fmt(best_val) if best_val is not None else "--",
                "unit": unit,
                "corner": best_corner or "--",
                "verdict": verdict_fn(best_val),
                "record": record,
            }
        )
    return rows


def parse_md_table(text: str, heading_prefix: str) -> list[list[str]]:
    """Extract the first Markdown table's rows (including header + separator)
    that appears after a line starting with `heading_prefix`."""
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip().startswith(heading_prefix):
            start = i
            break
    if start is None:
        raise SystemExit(f"heading starting with {heading_prefix!r} not found")
    rows: list[list[str]] = []
    in_table = False
    for line in lines[start:]:
        if line.strip().startswith("|"):
            in_table = True
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
        elif in_table:
            break
    return rows


def select_mc_record(slug: str, claim_substring: str) -> tuple[Path, str]:
    """The campaign's latest record, chosen by the same claim selector the
    Provenance section names, with its text decoded from the bytes that
    selection read (#729). Every Monte Carlo section of the report is
    rendered from this one (path, text) pair, so a record that appears
    under sim/*/mc/records/ while the report is being built cannot leave
    the provenance table and the summary citing one campaign while the
    detail embeds another."""
    records_dir = REPO_ROOT / "sim" / slug / "mc" / "records"
    record = signoff.latest_record_for_claim(records_dir, claim_substring)
    return record.path, signoff.decode_record(record.data)


def mc_summary(record: Path, text: str) -> dict:
    fields = parse_fields(text)

    table = parse_md_table(text, "## Per-corner result")
    data_rows = table[2:]  # skip header + separator
    # Columns: Corner | N | errored | mean | stddev | empirical yield lower
    # bound | Cpk | sigma-to-spec | sample-size verdict | negative control
    cpks = [float(r[6]) for r in data_rows if r[6] not in ("", "-")]
    sigmas = [float(r[7]) for r in data_rows if r[7] not in ("", "-")]
    detected = sum(1 for r in data_rows if r[9] == "detected")

    record_id, sha = record_id_and_sha(record)
    return {
        "record": record,
        "record_id": record_id,
        "sha": sha,
        "timestamp": (field_like(fields, "timestamp") or "?").split()[0].rstrip(","),
        "sample_count": field_like(fields, "sample count") or "?",
        "seed": field_like(fields, "seed") or "?",
        "n_corners": len(data_rows),
        "min_cpk": min(cpks) if cpks else None,
        "min_sigma_to_spec": min(sigmas) if sigmas else None,
        "negative_control_detected": detected,
        "negative_control_total": len(data_rows),
    }


def mc_anchor(text: str, sweep: dict[str, float | None]) -> dict:
    """How one campaign sits against the 27-corner record for the same claim.

    `text` is the campaign record, `sweep` that claim's per-corner values
    from the 27-corner record (render_signoff_table's measured_values()).
    Two things a campaign record cannot say about itself:

    * whether its mismatch-off controls equal the sweep. The record's
      `PINNED` verdict only says the control draws agreed with each other
      (`sim/lib/mint_records.py` never reads a corner record), so a campaign
      taken on a different fixture from the sweep still reads `PINNED`.
      `differing` lists the sampled corners whose control is not the
      sweep's value at the six significant figures the record prints
      (`mint_records._fmt`) -- an unpinned control, or a corner the sweep
      left open, differs;
    * whether the sweep's limiting corner is one it sampled. The minimum
      Cpk is a minimum over the sampled corners only."""
    rows = parse_md_table(text, "## Determinism control")[2:]
    corners = [row[0].strip("`") for row in rows]
    differing = [
        corner
        for corner, row in zip(corners, rows)
        if sweep.get(corner) is None or row[3] != f"{sweep[corner]:.6g}"
    ]
    limiting = signoff.binding_corner(sweep, True)
    lowest_sampled = signoff.binding_corner(
        {corner: sweep.get(corner) for corner in corners}, True
    )
    return {
        "corners": corners,
        "differing": differing,
        "limiting": limiting,
        "limiting_sampled": limiting is not None and limiting[0] in corners,
        "lowest_sampled": lowest_sampled,
    }


def mc_anchor_notes(label: str, anchor: dict, sweep_record_id: str) -> list[str]:
    """The sentences mc_anchor()'s result calls for under the summary
    table: one when the controls do not all equal the 27-corner record,
    one when that record's limiting corner was not sampled. An anchored
    campaign that sampled the limiting corner gets none."""
    notes = []
    total = len(anchor["corners"])
    fmt = signoff.fmt_v
    if anchor["differing"]:
        named = ", ".join(f"`{corner}`" for corner in anchor["differing"])
        notes.append(
            f"{label}: the mismatch-off controls equal the 27-corner record"
            f" `{sweep_record_id}` at {total - len(anchor['differing'])} of"
            f" {total} sampled corners (they differ at {named}). The yield and"
            " Cpk in this row were therefore taken on a different fixture"
            " from the 27-corner row for the same measurement."
        )
    if anchor["limiting"] is not None and not anchor["limiting_sampled"]:
        corner, value = anchor["limiting"]
        note = (
            f"{label}: the limiting corner across all 27, `{corner}`"
            f" ({fmt(value)} V), is not one of the {total} sampled corners,"
            " so the minimum Cpk above does not describe it."
        )
        if anchor["lowest_sampled"] is not None:
            low_corner, low_value = anchor["lowest_sampled"]
            note += (
                " The lowest 27-corner value among the sampled corners is"
                f" {fmt(low_value)} V at `{low_corner}`."
            )
        notes.append(note)
    return notes


def embed_mc_record(record: Path, text: str) -> str:
    """Embed the source MC record verbatim through its warnings section
    (metadata + per-corner table + determinism control + negative control +
    klt-yield warnings), dropping the Links/Reproduce/verbatim-text-report
    tail that would otherwise duplicate the same numbers a third time."""
    lines = text.splitlines()

    cut = len(lines)
    for i, line in enumerate(lines):
        if line.strip() == "## Links":
            cut = i
            break

    body_lines = lines[1:cut]  # drop the record's own "# MC/yield record ..." title
    demoted = []
    for line in body_lines:
        if line.startswith("## "):
            demoted.append("#### " + line[3:])
        else:
            demoted.append(line)
    body = "\n".join(demoted).strip("\n")

    return (
        f"Source: `{rel(record)}` (full record; raw per-sample logs,"
        f" sample-set JSON, and the verbatim `klt yield` text report are"
        f" linked from that file, not reproduced here).\n\n{body}\n"
    )


def render_signoff_embed(evidence: signoff.CornerEvidence) -> str:
    """Render sim/lib/render_signoff_table.py's output fresh, in-process,
    and embed it verbatim (headers demoted by one level) -- the exact same
    generator sim/signoff-summary.md is regenerated from, fed the records
    and measured values the rest of this report cites (#669), so the two
    can never silently disagree about the 27-corner data."""
    lines = signoff.render(REPO_ROOT, evidence).splitlines()
    demoted = []
    for line in lines:
        if line.startswith("# "):
            demoted.append("### " + line[2:])
        elif line.startswith("## "):
            demoted.append("#### " + line[3:])
        else:
            demoted.append(line)
    return "\n".join(demoted).strip("\n") + "\n"


def main() -> int:
    global REPO_ROOT
    if len(sys.argv) > 1:
        REPO_ROOT = Path(sys.argv[1]).resolve()

    evidence = signoff.load_evidence(REPO_ROOT)
    worst = worst_case_rows(evidence)
    mc_sources = {
        slug: select_mc_record(slug, claim) for slug, claim, _ in MC_MEASUREMENTS
    }
    mc_stats = {
        slug: mc_summary(record, text) for slug, (record, text) in mc_sources.items()
    }
    # Each campaign against the 27-corner record for the same claim, from
    # the record text and the corner values this report already holds.
    mc_anchors = {
        slug: mc_anchor(text, evidence.values[slug])
        for slug, (_record, text) in mc_sources.items()
    }

    lines: list[str] = []
    lines.append("# SRAM macro characterization report")
    lines.append("")
    lines.append(
        "Auto-generated by `measurements/generate_report.py` -- do not"
        " hand-edit. Regenerate with:"
    )
    lines.append("")
    lines.append(
        "```bash\npython3 measurements/generate_report.py >"
        " measurements/characterization-report.md\n```"
    )
    lines.append("")
    lines.append(
        "This is the single, current, aggregated artifact `spec/sram.md`'s"
        " Characterization section and klayout-tools"
        " `docs/design-evidence-tiers.md` item 8 ask for: per-spec-row"
        " performance (read SNM, hold SNM, write margin, read/write access"
        " time) across every one of the ratified 27-corner"
        " process x temperature x voltage PVT points (`spec/sram.md`,"
        " \"Corner set\"), plus the Monte Carlo / mismatch yield evidence"
        " (issue #26) over a deliberate 9-corner subset of that matrix"
        " (`sim/README.md`, \"Which corners, and why not all of them\")."
        " Every number below is a read-only derivation from the"
        " append-only records already committed under `sim/` -- this"
        " script runs no simulation and edits no record."
    )
    lines.append("")
    lines.append(
        "**Netlist provenance**: All measurement records summarized here use"
        " schematic netlists. The [post-layout bitcell evidence](../sim/pex/README.md)"
        " documents the extraction and compares schematic and extracted results"
        " for read/write access time and write margin across all 27 corners."
        " **Bitcell sizing status**:"
        " `design/README.md` records the current `bitcell_6t` sizing as"
        " \"an independent first cut,\" not yet deliberately optimized for"
        " SNM or write margin -- the margins below are real evidence for"
        " this sizing, not yet informed by any such optimization pass."
    )
    lines.append("")
    lines.append(
        "**PDK variant**: this repo's ratified PDK variant is `gf180mcuD`"
        " (`spec/pdk-variant-decision.md` -- resolves #86). Each source"
        " record in the provenance table below states the variant and"
        " `open_pdks` revision of its own run in its `PDK` field; that"
        " field is where to read a record's PDK."
    )
    lines.append("")
    # Fixed text about records this report no longer selects. Everything it
    # says of `gf180mcuC` stays inside this one paragraph, so the page never
    # names a variant for the selected records that their own `PDK` fields
    # do not (#961; sim/lib/test_generate_report.py holds it to that).
    lines.append(
        "**Historical PDK-variant correction (2026-08-19,"
        " `spec/pdk-variant-decision.md`)**: that decision record changed"
        " this repo's PDK variant from `gf180mcuC` to `gf180mcuD`. It covers"
        " the records committed before that date, which it identifies as"
        " `gf180mcuC` runs and which stay as written under this repo's"
        " append-only evidence convention (`sim/README.md`, \"Append-only"
        " rule\"). Its model-equivalence finding -- the SPICE device model"
        " files those runs sourced are byte-identical between the two"
        " variants, checked at `open_pdks`"
        " `c6d73a35f524070e85faff4a6a9eef49553ebc2b` -- is what lets those"
        " records stand without a re-run. Neither the correction nor the"
        " finding is a statement about the records selected below."
    )
    lines.append("")

    # --- Provenance / staleness check -------------------------------------
    lines.append("## Provenance (staleness check)")
    lines.append("")
    lines.append(
        "Every number in this report traces to exactly one of the source"
        " records below -- the report is a derivation, not a restatement."
        " If a newer record now exists under `sim/*/records/` or"
        " `sim/*/mc/records/` for any of these claims (i.e. the IDs below"
        " no longer match what `sim/lib/render_signoff_table.py`'s own"
        " `latest_record_for_claim` selects), this report is stale --"
        " regenerate it with the command above."
        " `scripts/ci/check_evidence_format.py` enforces this automatically"
        " on every PR, the same way it already enforces"
        " `sim/signoff-summary.md`'s freshness."
    )
    lines.append("")
    lines.append("| Row | Kind | Source record | Record ID | Git sha | Timestamp |")
    lines.append("|---|---|---|---|---|---|")
    for row in worst:
        record = row["record"]
        record_id, sha = record_id_and_sha(record.path)
        fields = parse_fields(signoff.decode_record(record.data))
        ts = (field_like(fields, "timestamp") or "?").split()[0].rstrip(",")
        lines.append(
            f"| {row['measurement']} | 27-corner PVT | `{rel(record.path)}` |"
            f" `{record_id}` | `{sha}` | {ts} |"
        )
    for slug, claim, label in MC_MEASUREMENTS:
        stats = mc_stats[slug]
        lines.append(
            f"| {label} | Monte Carlo / yield (9-corner subset) |"
            f" `{rel(stats['record'])}` | `{stats['record_id']}` |"
            f" `{stats['sha']}` | {stats['timestamp']} |"
        )
    lines.append("")

    # --- Per-spec-row summary -----------------------------------------------
    lines.append("## Per-spec-row summary (worst case across all 27 corners)")
    lines.append("")
    lines.append(
        "The extreme value across the full 27-corner matrix for each"
        " spec-row measurement -- the number a signoff review checks"
        " first. Full per-corner detail is in \"Full 27-corner PVT"
        " results\" below."
    )
    lines.append("")
    lines.append("| Measurement | Extreme value | Corner | Verdict | Source record |")
    lines.append("|---|---|---|---|---|")
    for row in worst:
        lines.append(
            f"| {row['measurement']} | {row['value']} {row['unit']} |"
            f" `{row['corner']}` | {row['verdict']} | `{rel(row['record'].path)}` |"
        )
    lines.append("")

    # --- MC / yield summary ---------------------------------------------
    lines.append("## Monte Carlo / yield summary (9-corner subset)")
    lines.append("")
    lines.append(
        "Device-mismatch statistical evidence (issue #26), combined"
        " with -- not instead of -- the deterministic corner evidence"
        " above, per klayout-tools `docs/design-evidence-tiers.md` item 6."
        " Each campaign draws 200 mismatch samples, 4 determinism-control"
        " samples (mismatch off: they must reproduce the 27-corner record's"
        " value at that corner, and the table counts the corners where they"
        " do), and 100 negative-control samples (a deliberately degraded"
        " variant, which must show a detectably lower yield) per corner."
        " The [ratified yield decision](../spec/target-yield-decision.md)"
        " sets no numeric `target_yield` for these rows. It requires reporting"
        " Cpk, sigma-to-spec, and the exact empirical-yield lower bound, each"
        " with its own confidence interval, against the `> 0` spec limit."
    )
    lines.append("")
    lines.append(
        "| Measurement | Corners sampled | Min Cpk | Min sigma-to-spec |"
        " Negative control | Controls equal to the 27-corner record |"
        " Source record |"
    )
    lines.append("|---|---|---|---|---|---|---|")
    for slug, claim, label in MC_MEASUREMENTS:
        stats = mc_stats[slug]
        cpk = f"{stats['min_cpk']:.4f}" if stats["min_cpk"] is not None else "--"
        sigma = (
            f"{stats['min_sigma_to_spec']:.4f}"
            if stats["min_sigma_to_spec"] is not None
            else "--"
        )
        nc = f"{stats['negative_control_detected']}/{stats['negative_control_total']} detected"
        anchor = mc_anchors[slug]
        sampled = len(anchor["corners"])
        anchored = f"{sampled - len(anchor['differing'])}/{sampled}"
        lines.append(
            f"| {label} | {stats['n_corners']} | {cpk} | {sigma} | {nc} |"
            f" {anchored} | `{rel(stats['record'])}` |"
        )
    lines.append("")

    for slug, _claim, label in MC_MEASUREMENTS:
        for note in mc_anchor_notes(
            label, mc_anchors[slug], evidence.records[slug].path.stem
        ):
            lines.append(note)
            lines.append("")

    for slug, _claim, label in MC_MEASUREMENTS:
        lines.append(f"### {label} -- Monte Carlo / yield detail")
        lines.append("")
        record, text = mc_sources[slug]
        lines.append(embed_mc_record(record, text))

    # --- Full 27-corner PVT detail ------------------------------------------
    lines.append("## Full 27-corner PVT results")
    lines.append("")
    lines.append(
        "Embedded verbatim from `sim/lib/render_signoff_table.py`'s own"
        " output -- the identical generator `sim/signoff-summary.md` is"
        " built from, re-run fresh for this report so the two documents"
        " can never silently disagree."
    )
    lines.append("")
    lines.append(render_signoff_embed(evidence))

    sys.stdout.write("\n".join(lines).rstrip("\n") + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
