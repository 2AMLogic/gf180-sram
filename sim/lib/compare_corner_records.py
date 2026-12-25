#!/usr/bin/env python3
"""sim/lib/compare_corner_records.py -- per-corner delta between two corner records.

    compare_corner_records.py <records-dir> <prior-record-id> <corrected-record-id> <metric-key>
                              [--recorded] [--labels PRIOR CORRECTED] [--corners CORNER ...]

Reads two append-only records (sim/README.md "Summary record format") under
<records-dir> and takes each ratified corner's <metric-key> from its
`- **<corner-id>**:` Result row -- the parse sim/lib/render_signoff_table.py
applies to the same rows -- in both. Prints a Markdown table of prior,
corrected and corrected-minus-prior per corner with the relative change,
then the range of the delta, the corners open in at least one record, and
the corners whose verdict changed.

The verdict is the one `spec/sram.md`'s Signoff definition bounds: PASS iff
the value is strictly > 0 (render_signoff_table.verdict_threshold). A
record-only family (access time) passes --recorded, under which a measured
value is RECORDED and anything else OPEN -- the spec states no threshold for
those rows, so none is invented here.

--labels names the two legs where "prior" and "corrected" would mislead
(`--labels schematic extracted`): each record's column is headed by its
label and the delta reads "<corrected> minus <prior>".

A corner open in either record prints OPEN and is counted in the summary,
never dropped. Read-only: it mints, edits and supersedes nothing.

Exit: 0 printed; 2 usage; 1 a record or its directory cannot be read.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from corner_matrix import corner_ids  # noqa: E402
from render_signoff_table import parse_record_text, verdict_recorded, verdict_threshold  # noqa: E402

OPEN = "OPEN"


def load(records_dir, record_id: str) -> dict:
    """One record's per-corner Result rows, keyed by corner id."""
    path = Path(records_dir) / f"{record_id}.md"
    if not path.is_file():
        raise SystemExit(f"no record {path}")
    return parse_record_text(path.read_text(encoding="utf-8"))


def measured(parsed: dict, corner_id: str, key: str) -> float | None:
    """The corner's value for `key`, or None where the row is open or lacks it."""
    values = parsed.get(corner_id)
    if not isinstance(values, dict):
        return None
    return values.get(key)


def compare(prior, corrected, key, corners=None) -> list[tuple]:
    """`(corner_id, prior, corrected, delta, pct)` per corner, in corner order.

    `delta` and `pct` are None wherever either record is open for the
    corner; `pct` is the delta as a percentage of |prior| (None for a prior
    of exactly 0)."""
    rows = []
    for cid in (corner_ids() if corners is None else corners):
        a = measured(prior, cid, key)
        b = measured(corrected, cid, key)
        delta = None if a is None or b is None else b - a
        pct = None if delta is None or a == 0 else 100.0 * delta / abs(a)
        rows.append((cid, a, b, delta, pct))
    return rows


def fmt(value: float | None) -> str:
    return OPEN if value is None else f"{value:.6g}"


def render(rows, key, prior_id, corrected_id, *, recorded: bool, labels=None) -> str:
    prior_head, corrected_head = f"`{prior_id}`", f"`{corrected_id}`"
    minus = "Corrected minus prior"
    if labels:
        prior_label, corrected_label = labels
        prior_head = f"{prior_label} {prior_head}"
        corrected_head = f"{corrected_label} {corrected_head}"
        minus = f"{corrected_label} minus {prior_label}"
        minus = minus[:1].upper() + minus[1:]
    verdict = verdict_recorded if recorded else verdict_threshold
    deltas = [r[3] for r in rows if r[3] is not None]
    is_open = [r[0] for r in rows if r[3] is None]
    moved = [r for r in rows if verdict(r[1]) != verdict(r[2])]
    rule = "recorded" if recorded else "strictly-positive"
    lines = [
        f"| Corner | {prior_head} {key} | {corrected_head} {key} | {minus} | Change |",
        "|---|---|---|---|---|",
    ]
    for cid, a, b, delta, pct in rows:
        change = "n/a" if pct is None else f"{pct:+.2f} %"
        lines.append(f"| `{cid}` | {fmt(a)} | {fmt(b)} | {fmt(delta)} | {change} |")
    lines.append("")
    if deltas:
        lines.append(
            f"{minus} over the {len(deltas)} paired corners: "
            f"{min(deltas):.6g} to {max(deltas):.6g}."
        )
    else:
        lines.append("No corner is measured in both records.")
    if is_open:
        lines.append(
            f"Open in at least one record ({len(is_open)}): "
            + ", ".join(f"`{c}`" for c in is_open) + "."
        )
    if moved:
        lines.append(
            f"{rule.capitalize()} verdict changed at: "
            + ", ".join(f"`{c}` ({verdict(a)} -> {verdict(b)})" for c, a, b, _d, _p in moved)
            + "."
        )
    else:
        lines.append(f"No corner's {rule} verdict changed.")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("records_dir")
    ap.add_argument("prior")
    ap.add_argument("corrected")
    ap.add_argument("key")
    ap.add_argument("--recorded", action="store_true",
                    help="grade by recorded-vs-open (record-only families), not by the > 0 rule")
    ap.add_argument("--labels", nargs=2, metavar=("PRIOR", "CORRECTED"),
                    help="name the two legs in the column headings, e.g. schematic extracted")
    ap.add_argument("--corners", action="append", metavar="CORNER",
                    help="corner id to compare, repeatable (default: the ratified 27; an offline-test hook)")
    args = ap.parse_args(argv)
    rows = compare(load(args.records_dir, args.prior), load(args.records_dir, args.corrected),
                   args.key, args.corners or None)
    print(render(rows, args.key, args.prior, args.corrected,
                 recorded=args.recorded, labels=args.labels))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
