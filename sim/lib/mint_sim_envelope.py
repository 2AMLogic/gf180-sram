#!/usr/bin/env python3
"""Mint sim/signoff-sim-envelope.json, the evidence for T1 item 5, from the
five committed corner records (issue #128).

`klt signoff` grades item 5 only from a `klt sim` report. `klt sim` did run
these sweeps, but sim/lib/deck_adapter.py takes the measurements, so no klt
report holds them. This script copies them from the records into the same shape.
The output's `mint` block says so, and there is no `klt_version`.

The output depends only on the records, so CI compares it with the committed
file (check 6 in scripts/ci/check_evidence_format.py). The signoff manifest pins
`provenance.input.content_hash`, the sha256 of the five records' bytes joined in
RECORD_CLAIMS order.

The verdict rule and the choice of worst corner come from
render_signoff_table.py. A corner with no measurement is kept and makes the
whole envelope `error`.

Usage: python3 sim/lib/mint_sim_envelope.py [repo-root] > sim/signoff-sim-envelope.json
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from corner_matrix import corner_axes  # noqa: E402 (path-injected sibling import)
from render_signoff_table import (  # noqa: E402
    BOUNDED_FAMILIES,
    BOUNDED_LIMIT_MIN,
    RECORD_CLAIMS,
    binding_corner,
    load_evidence,
    verdict_threshold,
)
from repo_root import find_repo_root  # noqa: E402

CORNERS = corner_axes()
NO_ARTIFACTS = dict.fromkeys(("log", "raw", "waveform", "deck"))

DISCLOSURE = (
    "Minted from the committed append-only corner records below, "
    "NOT written by `klt sim`. Each record's Run field says how "
    "its corners were simulated. `klt sim` runs these testbenches "
    "as whole decks and reports only whether each one ran; "
    "sim/lib/deck_adapter.py takes the measurements, so no "
    "`klt sim` report carries them. Every value below is "
    "transcribed verbatim from the named records; retire this "
    "mint once a `klt sim` report itself carries these "
    "measurements."
)
VERDICT_RULE = (
    "spec/sram.md '### Signoff definition' -- the same rule "
    "sim/lib/render_signoff_table.py applies: read SNM, hold SNM, "
    "and write margin PASS iff strictly > 0 V at all 27 corners; "
    "read/write access time are recorded only, never bounded."
)
PROVENANCE_NOTE = (
    "no klt_version here on purpose: no klt invocation produced "
    "this envelope (see the mint block); the input pin is the "
    "sha256 of the five record files' bytes concatenated in "
    "mint.recorded_from order"
)
RECORD_ONLY_NOTE = (
    "spec/sram.md requires this row be recorded, not bounded -- "
    "no pass/fail verdict applies; the slowest corner is "
    "recorded as the binding case"
)


def worst(statuses: list[str]) -> str:
    return next((s for s in ("error", "fail") if s in statuses), "pass")


def graded(family: str, value: float | None) -> dict:
    """A value with its status and, for a bounded family, its margin."""
    if value is None:
        return {"value": None, "status": "error"}
    if family not in BOUNDED_FAMILIES:
        return {"value": value, "status": "reported"}
    return {
        "value": value,
        "status": verdict_threshold(value).lower(),
        "margin": value - BOUNDED_LIMIT_MIN,
    }


def rollup(family: str, values: dict[str, float | None]) -> dict:
    """One family over all corners: its status, and its worst corner if any was measured."""
    bounded = family in BOUNDED_FAMILIES
    case, status = {}, "error"
    if binding := binding_corner(values, bounded):
        worst_value = graded(family, binding[1])
        verdict = worst_value.pop("status")
        case = {"worst_case" if bounded else "slowest_case": {"corner_id": binding[0], **worst_value}}
        if all(values.get(corner) is not None for corner in CORNERS):
            status = verdict
    if bounded:
        return {"limits": {"min": BOUNDED_LIMIT_MIN}, **case, "status": status}
    return {"status": status, **case, "note": RECORD_ONLY_NOTE}


def envelope(repo_root: Path) -> dict:
    # load_evidence() reads each record once. Hash those bytes, not the file again (#675).
    selected, values = load_evidence(repo_root)
    names = {family: {"name": key, "unit": unit} for family, (_, _, key, unit) in RECORD_CLAIMS.items()}

    rows = []
    for corner, (process, temp_c, vdd) in CORNERS.items():
        entries = [{**names[f], **graded(f, values[f].get(corner))} for f in RECORD_CLAIMS]
        rows.append({
            "corner_id": corner,
            "process": process,
            "supply_v": {"vdd": float(vdd)},
            "temperature_c": float(temp_c),
            "status": worst([entry["status"] for entry in entries]),
            "measurements": entries,
            "diagnostics": [],
            "artifacts": dict(NO_ARTIFACTS),
        })

    statuses = [row["status"] for row in rows]
    counts = {
        "passed": statuses.count("pass"),
        "failed": statuses.count("fail"),
        # Counts missing measurements, so one corner can add more than one.
        "errored": sum(entry["status"] == "error" for row in rows for entry in row["measurements"]),
    }
    return {
        "schema_version": 3,
        "status": worst(statuses),
        "corner_count": len(rows),
        **counts,
        "metrics": {
            "sim__corner__count": len(rows),
            **{f"sim__corner__{name}_count": count for name, count in counts.items()},
        },
        "mint": {
            "minted_by": "sim/lib/mint_sim_envelope.py",
            "disclosure": DISCLOSURE,
            "verdict_rule": VERDICT_RULE,
            "recorded_from": [
                {
                    "file": record.path.relative_to(repo_root).as_posix(),
                    "sha256": hashlib.sha256(record.data).hexdigest(),
                }
                for record in selected.values()
            ],
        },
        "provenance": {
            "input": {
                "content_hash": "sha256:"
                + hashlib.sha256(b"".join(record.data for record in selected.values())).hexdigest(),
                "role": "corner-records",
            },
            "note": PROVENANCE_NOTE,
        },
        "measurements": [{**names[f], **rollup(f, values[f])} for f in RECORD_CLAIMS],
        "corners": rows,
    }


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else find_repo_root(Path(__file__))
    print(json.dumps(envelope(root), indent=2))
